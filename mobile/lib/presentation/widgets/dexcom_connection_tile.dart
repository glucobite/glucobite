// Dexcom Share připojovací dlaždice (2026-07).
//
// Zrcadlí styl [OuraConnectionTile], ale Dexcom se nepřihlašuje přes OAuth —
// potřebuje uživatelské jméno + heslo + region (jako LibreLinkUp). Proto tap na
// „Připojit" otevře dialog s přihlašovacím formulářem (vzor _LluLoginForm ze
// settings_page.dart). Po úspěchu se rozjede real-time polling přes
// [DexcomShareService] (paralelně vedle Libre) — viz service pro detaily.
//
// Stav připojení bereme z [UserSettingsService.isDexcomConnected] (perzistentní
// příznak, přežije vypršení session), region z uložených creds a čas posledního
// čtení z [DexcomShareService.lastReading]. Heslo se NIKDY neloguje.
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/dexcom_chyba_text.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/gb_colors.dart';

/// Dexcom Share dlaždice: ukáže stav a nabídne připojení / odpojení. Sama si
/// resolvuje [DexcomShareService] a [UserSettingsService] přes GetIt.
class DexcomConnectionTile extends StatefulWidget {
  const DexcomConnectionTile({super.key});

  @override
  State<DexcomConnectionTile> createState() => _DexcomConnectionTileState();
}

class _DexcomConnectionTileState extends State<DexcomConnectionTile> {
  bool _loading = true;
  bool _connected = false;
  bool _disconnecting = false;
  String? _region;
  DateTime? _lastSync;
  // AUD8-009 (audit #8, 2026-07): stav SERVEROVÉ 24/7 connection.
  //   null  = nevíme (server nedostupný / starý backend) → NIC netvrdíme
  //   .connected = server pro tenhle účet dál stahuje Dexcom data
  DexcomServerStatus? _server;
  bool _stoppingServer = false;
  String? _serverActionMsg;

  @override
  void initState() {
    super.initState();
    _loadStatus();
  }

  Future<void> _loadStatus() async {
    try {
      final settings = GetIt.instance<UserSettingsService>();
      final connected = await settings.isDexcomConnected();
      String? region;
      if (connected) {
        region = await settings.getDexcomRegion();
      }
      // Čas posledního staženého čtení (může být null, dokud první poll
      // nedoběhne) — jen pro zobrazení, sync getter na service.
      final lastSync =
          GetIt.instance<DexcomShareService>().lastReading?.timestamp;
      // AUD8-009: doptej se SERVERU. Lokální příznak nic neříká o serverové
      // 24/7 cestě — ta přežije odhlášení, přepnutí účtu i výměnu telefonu
      // (secure storage se nepřenáší). Bez tohohle dotazu dlaždice tvrdila
      // „nepřipojeno", i když backend data dál stahoval.
      final server =
          await GetIt.instance<DexcomShareService>().fetchServerStatus();
      if (mounted) {
        setState(() {
          _connected = connected;
          _region = region;
          _lastSync = lastSync;
          _server = server;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _openConnectDialog() async {
    final ok = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => const _DexcomConnectDialog(),
    );
    if (ok == true) {
      await _loadStatus(); // obnov na „připojeno"
    }
  }

  Future<void> _disconnect() async {
    setState(() {
      _disconnecting = true;
      _serverActionMsg = null;
    });
    DexcomServerStatus? fresh;
    try {
      await GetIt.instance<DexcomShareService>().disconnect();
      // AUD8-009: `disconnect()` sice volá i server, ale best-effort. Pravdu
      // proto ber z DOTAZU na server (null = NEVÍME) — dlaždice nesmí tvrdit
      // „odpojeno", když serverová 24/7 cesta běží dál.
      fresh = await GetIt.instance<DexcomShareService>().fetchServerStatus();
    } catch (_) {
      fresh = null; // neznámý stav — nic netvrdíme
    }
    if (!mounted) return;
    setState(() {
      _connected = false;
      _region = null;
      _lastSync = null;
      _disconnecting = false;
      _server = fresh;
      _serverActionMsg = (fresh?.connected ?? false)
          ? 'Serverové stahování 24/7 se nepodařilo zastavit — zkuste to prosím '
              'tlačítkem níž.'
          : null;
    });
  }

  /// AUD8-009: zastav VÝHRADNĚ serverovou 24/7 connection (telefonní cesta
  /// zůstává, jak je). Používá se, když lokálně připojeno není, ale server
  /// pro tenhle účet dál stahuje — typicky po přepnutí účtu / novém telefonu.
  Future<void> _stopServerConnection() async {
    setState(() {
      _stoppingServer = true;
      _serverActionMsg = null;
    });
    var ok = false;
    try {
      ok = await GetIt.instance<DexcomShareService>().stopServerConnection();
    } catch (_) {
      ok = false;
    }
    // Pravda se bere z DOTAZU na server, ne z návratovky akce.
    final fresh =
        await GetIt.instance<DexcomShareService>().fetchServerStatus();
    if (!mounted) return;
    setState(() {
      _stoppingServer = false;
      _server = fresh;
      _serverActionMsg = (fresh != null && !fresh.connected)
          ? 'Serverové stahování zastaveno.'
          : (ok
              ? 'Server hlásí, že stahování ještě běží — zkuste to prosím znovu.'
              : 'Nepodařilo se zastavit — zkontrolujte připojení a zkuste to znovu.');
    });
  }

  /// Region → čitelný český popisek.
  static String _regionLabel(String? region) => switch (region) {
        'us' => 'USA',
        'jp' => 'Japonsko',
        _ => 'EU (mimo USA)',
      };

  /// Čas posledního čtení jako HH:mm (jen pro dnešek jednoduchý formát).
  static String _fmtTime(DateTime dt) =>
      '${dt.hour.toString().padLeft(2, '0')}:'
      '${dt.minute.toString().padLeft(2, '0')}';

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const ListTile(
        leading: CircularProgressIndicator(strokeWidth: 2),
        title: Text('Načítám Dexcom...'),
      );
    }

    if (_connected) {
      final subtitle = StringBuffer('Region: ${_regionLabel(_region)}');
      if (_lastSync != null) {
        subtitle.write(' · poslední čtení ${_fmtTime(_lastSync!)}');
      }
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const Text('🟢', style: TextStyle(fontSize: 20)),
                  const SizedBox(width: 8),
                  const Expanded(
                    child: Text(
                      'Dexcom',
                      style: TextStyle(fontWeight: FontWeight.bold),
                    ),
                  ),
                  Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    decoration: BoxDecoration(
                      color: context.gb.good.withValues(alpha: 0.15),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Text(
                      '✅ Připojeno',
                      style: TextStyle(fontSize: 11, color: context.gb.good),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              Text(
                subtitle.toString(),
                style: TextStyle(
                  fontSize: 12,
                  color: Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.6),
                ),
              ),
              // AUD8-009: pravdivě řekni, co „Odpojit" udělá — Dexcom běží ve
              // DVOU nezávislých cestách (telefon + serverová 24/7).
              _serverNote(context),
              const SizedBox(height: 12),
              Row(
                mainAxisAlignment: MainAxisAlignment.end,
                children: [
                  TextButton(
                    onPressed: _disconnecting ? null : _disconnect,
                    child: _disconnecting
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : Text(
                            'Odpojit',
                            style: TextStyle(color: context.gb.bad),
                          ),
                  ),
                ],
              ),
              if (_serverActionMsg != null)
                Text(
                  _serverActionMsg!,
                  style: const TextStyle(fontSize: 11),
                ),
            ],
          ),
        ),
      );
    }

    // Nepřipojeno
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Row(
              children: [
                Text('🟢', style: TextStyle(fontSize: 20)),
                SizedBox(width: 8),
                Text(
                  'Dexcom',
                  style: TextStyle(fontWeight: FontWeight.bold),
                ),
              ],
            ),
            const SizedBox(height: 8),
            // 🟡 RUN5-NAL N14 (31. 10. 2026): dřív natvrdo „jako druhý CGM
            // zdroj vedle Libre" i u toho, kdo má Dexcom jako jediný senzor.
            Text(
              AppLocalizations.of(context)!.run5DexcomPopis,
              key: const Key('dexcom_tile_popis'),
              style: TextStyle(
                fontSize: 12,
                color: Theme.of(context)
                    .colorScheme
                    .onSurface
                    .withValues(alpha: 0.6),
              ),
            ),
            // AUD8-009: v telefonu odpojeno NEZNAMENÁ, že server přestal
            // stahovat. Tenhle stav nastane po přepnutí účtu, po reinstalaci
            // i na novém telefonu (creds v secure storage se nepřenášejí).
            _serverStillRunningBox(context),
            const SizedBox(height: 8),
            FilledButton.icon(
              onPressed: _openConnectDialog,
              icon: const Icon(Icons.link, size: 18),
              label: const Text('Připojit Dexcom'),
            ),
          ],
        ),
      ),
    );
  }

  /// AUD8-009: jednořádková pravda o serverové cestě u PŘIPOJENÉ dlaždice.
  Widget _serverNote(BuildContext context) {
    final muted = TextStyle(
      fontSize: 11,
      color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.6),
    );
    final srv = _server;
    if (srv == null) {
      // Nevíme → netvrdíme ani „běží", ani „neběží".
      return Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Text(
          'Stav serverového (24/7) stahování se teď nepodařilo zjistit.',
          style: muted,
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Text(
        srv.connected
            ? 'Běží i serverové stahování 24/7 (funguje, i když je telefon '
                'vypnutý). „Odpojit" zastaví obě cesty.'
            : 'Serverové stahování 24/7 pro tento účet neběží — data chodí '
                'jen přes telefon.',
        style: muted,
      ),
    );
  }

  /// AUD8-009: hlavní náprava nálezu — když je telefon odpojený, ale server
  /// pro PŘIHLÁŠENÝ účet dál stahuje, řekni to nahlas a nabídni zastavení.
  ///
  /// Proč to není automatika při přepnutí účtu: `DELETE /dexcom/disconnect`
  /// pracuje s účtem, kterým je klient PRÁVĚ přihlášený. Při přepnutí A→B už
  /// appka nosí token B, takže by zrušila napojení B, ne A (a při odhlášení
  /// se creds ZÁMĚRNĚ drží — #190, same-user logout→login). Server proto smí
  /// zastavit jen ten, komu connection patří — tady, po přihlášení.
  Widget _serverStillRunningBox(BuildContext context) {
    final srv = _server;
    if (srv == null || !srv.connected) {
      if (_serverActionMsg == null) return const SizedBox.shrink();
      return Padding(
        padding: const EdgeInsets.only(top: 8),
        child: Text(_serverActionMsg!, style: const TextStyle(fontSize: 11)),
      );
    }
    final lastSyncNote = srv.lastSync == null
        ? ''
        : ' Poslední stažení: ${_fmtTime(srv.lastSync!)}.';
    return Container(
      margin: const EdgeInsets.only(top: 10),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: context.gb.warn.withValues(alpha: 0.20),
        border: Border.all(color: context.gb.warn),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            '⚠️ Na serveru pořád běží stahování z Dexcomu',
            style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Text(
            'V telefonu Dexcom připojený není, ale server pro tento účet dál '
            'stahuje data 24/7 (zapnulo se to při připojení Dexcomu). '
            'Odhlášení ani přepnutí účtu ho nezastaví — musíte to udělat tady.'
            '$lastSyncNote',
            style: const TextStyle(fontSize: 11),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              OutlinedButton(
                onPressed: _stoppingServer ? null : _stopServerConnection,
                child: _stoppingServer
                    ? const SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Text('Zastavit na serveru'),
              ),
            ],
          ),
          if (_serverActionMsg != null) ...[
            const SizedBox(height: 6),
            Text(_serverActionMsg!, style: const TextStyle(fontSize: 11)),
          ],
        ],
      ),
    );
  }
}

/// Krátká nápověda v rámečku — dvě odrážky, žádná učebnice.
class _HintBox extends StatelessWidget {
  const _HintBox({required this.lines});

  final List<String> lines;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final line in lines)
            Padding(
              padding: EdgeInsets.only(bottom: line == lines.last ? 0 : 6),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('• ', style: TextStyle(fontSize: 11)),
                  Expanded(
                    child: Text(line, style: const TextStyle(fontSize: 11)),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// Přihlašovací dialog Dexcom Share. Vrací přes Navigator.pop:
/// true = úspěšně připojeno, jinak null/false. Heslo se NIKDY neloguje.
class _DexcomConnectDialog extends StatefulWidget {
  const _DexcomConnectDialog();

  @override
  State<_DexcomConnectDialog> createState() => _DexcomConnectDialogState();
}

class _DexcomConnectDialogState extends State<_DexcomConnectDialog> {
  final _usernameController = TextEditingController();
  final _passwordController = TextEditingController();
  String _region = 'ous'; // default EU / mimo USA
  bool _showAdvanced = false;
  bool _loading = false;
  String? _error;

  // Regiony Dexcom Share (mapuje se na host v service). Default 'ous'.
  static const _regions = <String, String>{
    'ous': 'EU (mimo USA)',
    'us': 'USA',
    'jp': 'Japonsko',
  };

  @override
  void dispose() {
    _usernameController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  /// Vypadá to jako Account ID (UUID) z `uam2.dexcom.com`?
  /// Používá se jen pro RADU v chybové hlášce — ať appka neposílá člověka
  /// hledat Account ID, když ho už zadaný má.
  static final _uuidRe = RegExp(
    r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-'
    r'[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
  );

  /// Rada, která pomůže právě uživatelům G7: účet založený e-mailem nebo
  /// telefonem přes klasické „uživatelské jméno" přihlásit NEJDE.
  String get _accountIdHint => _uuidRe.hasMatch(_usernameController.text.trim())
      ? 'Ověřte heslo a to, že máte v Dexcom aplikaci zapnuté sdílení (Share) '
          'a aspoň jednoho sledujícího.'
      : 'Máte účet založený e-mailem nebo telefonem (běžné u G7)? Přihlášení '
          'jménem pak neprojde ani se správným heslem. Přihlaste se na '
          'uam2.dexcom.com (Evropa; USA má uam1.dexcom.com), zkopírujte '
          'Account ID (dlouhý kód s pomlčkami) a vložte ho sem místo '
          'uživatelského jména. Heslo zůstává stejné.';

  Future<void> _submit() async {
    final username = _usernameController.text.trim();
    final password = _passwordController.text; // NIKDY neloguj
    if (username.isEmpty || password.isEmpty) {
      setState(() => _error = 'Vyplňte uživatelské jméno i heslo.');
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      // ⭐ Z-3: připojení předběhla novější akce (přepnutí účtu, odpojení)
      // ⇒ služba ⛔ nemění lastError ⇒ bez tohohle by dialog radil Account ID.
      var predbehnuto = false;
      final ok = await GetIt.instance<DexcomShareService>().connect(
        username,
        password,
        region: _region,
        priPredbehnuti: () {
          predbehnuto = true;
        },
      );
      if (!mounted) return;
      if (ok) {
        Navigator.of(context).pop(true);
      } else if (predbehnuto ||
          GetIt.instance<DexcomShareService>().lastError ==
              DexcomShareService.chybaZmenaUctu) {
        // ⭐ VINT-01 (Q-C1 A): během připojování se změnil účet ⇒ nic se
        // neuložilo pod nový účet — řekni to (⛔ ne „špatné heslo").
        // ⭐ Z-3: totéž, když připojení předběhla novější akce (jako Libre
        // `accountChanged`).
        setState(() {
          _error = AppLocalizations.of(context)!.cgmConnectAccountChanged;
          _loading = false;
        });
      } else {
        // ⭐ 1.52.0 (N-1, Zkušebna 1.51.0): bez internetu / vypršelý čas
        // spojení ⛔ není „špatné údaje“ ⇒ věta o síti (cs / en / sk), ne rada
        // o Account ID. Chyba serveru (HTTP) zůstává u rady — Dexcom hlásí
        // špatné heslo i jako HTTP 500.
        final syrova = GetIt.instance<DexcomShareService>().lastError ?? '';
        final druh = DexcomChybaText.druh(syrova);
        final sit = druh == DexcomChybaDruh.sit || druh == DexcomChybaDruh.casovac;
        setState(() {
          // Nejčastější důvod NENÍ překlep v heslu — je to způsob, jakým je
          // účet založený. Řekni to rovnou tady, ne až v nápovědě.
          _error = sit
              ? DexcomChybaText.text(AppLocalizations.of(context)!, syrova)
              : 'Přihlášení neprošlo. $_accountIdHint';
          _loading = false;
        });
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Připojení selhalo. Zkontrolujte internet a údaje. '
            '$_accountIdHint';
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Row(
        children: [
          Text('🟢', style: TextStyle(fontSize: 20)),
          SizedBox(width: 8),
          Text('Připojit Dexcom'),
        ],
      ),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Přihlaste se stejnými údaji jako do aplikace Dexcom (ta vaše, '
              'ne Follow). Platí pro G6, G7 i ONE+.',
              style: TextStyle(
                fontSize: 12,
                color: Theme.of(context)
                    .colorScheme
                    .onSurface
                    .withValues(alpha: 0.6),
              ),
            ),
            const SizedBox(height: 8),
            // Dvě věci, na kterých to reálně padá (tester s G7, 2026-08-06):
            // Share bez sledujícího se nespustí · účet založený e-mailem
            // nebo telefonem se jménem přihlásit nedá.
            const _HintBox(
              lines: [
                'V Dexcom aplikaci musíte mít zapnuté sdílení (Share) '
                    'a aspoň jednoho sledujícího — jinak se sdílení '
                    'nespustí a není se kam připojit.',
                'Zakládali jste účet e-mailem nebo telefonem? Pak jméno '
                    'nefunguje: přihlaste se na uam2.dexcom.com (Evropa) '
                    'a zkopírujte odtud Account ID do políčka níž.',
              ],
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _usernameController,
              enabled: !_loading,
              decoration: const InputDecoration(
                labelText: 'Uživatelské jméno',
                helperText: 'nebo Account ID z uam2.dexcom.com',
                helperStyle: TextStyle(fontSize: 11),
                border: OutlineInputBorder(),
                isDense: true,
              ),
              autocorrect: false,
              enableSuggestions: false,
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _passwordController,
              enabled: !_loading,
              decoration: const InputDecoration(
                labelText: 'Heslo',
                border: OutlineInputBorder(),
                isDense: true,
              ),
              obscureText: true,
            ),
            const SizedBox(height: 4),
            // Region jako nenápadné „pokročilé" nastavení — default EU stačí.
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(
                onPressed: _loading
                    ? null
                    : () => setState(() => _showAdvanced = !_showAdvanced),
                style: TextButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  minimumSize: Size.zero,
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                child: Text(
                  _showAdvanced
                      ? 'Region: ${_regions[_region]}'
                      : 'Region: ${_regions[_region]} (pokročilé)',
                  style: const TextStyle(fontSize: 12),
                ),
              ),
            ),
            if (_showAdvanced)
              DropdownButton<String>(
                value: _region,
                isExpanded: true,
                onChanged: _loading
                    ? null
                    : (v) {
                        if (v != null) setState(() => _region = v);
                      },
                items: _regions.entries
                    .map((e) => DropdownMenuItem<String>(
                          value: e.key,
                          child: Text(e.value),
                        ),)
                    .toList(),
              ),
            if (_error != null) ...[
              const SizedBox(height: 8),
              Text(
                _error!,
                style: TextStyle(color: context.gb.bad, fontSize: 12),
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _loading ? null : () => Navigator.of(context).pop(false),
          child: const Text('Zrušit'),
        ),
        FilledButton(
          onPressed: _loading ? null : _submit,
          child: _loading
              ? const SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Text('Připojit'),
        ),
      ],
    );
  }
}
