// Reusable Oura Ring connection content.
//
// Extracted (2026-07) from settings_page.dart's private `_OuraRingTile` (M287)
// so the exact same connect / sync / disconnect UI can be reused in the Health
// hub — no duplicated logic.
//
// U1 (2026-07): dřív se vykresloval jako VŽDY rozbalená samostatná `Card`, což
// v Health hubu vypadalo jinak než sbalené položky Garmin / Health Connect.
// Nově vrací POUZE obsah (bez vlastní karty), takže ho hub může vložit do
// sdílené sbalené/rozbalovací dlaždice (stejný vzor jako ostatní zařízení) a
// „Oura Ring" nadpis dodává hlavička dlaždice.
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/config/server_config.dart'; // VV-S7
import 'package:mobile/core/utils/poll_until.dart';
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// ⭐ VV-S7 (29. 10. 2026): server odmítl připojení Oury, protože ji správce
/// nenastavil (`503` + `reason_code: oura_not_configured`, `oura.py`).
///
/// 🟡 R3-10 (3. 11. 2026): skutečný tvar odpovědi je
/// `{"error": {"reason_code": …, "message": …}, "status_code": 503}` —
/// `main.http_exception_handler` balí `detail` bez textového `error` do pole
/// `error`. Dřív se četlo jen `detail` ⇒ záložní cesta (moduly nenačtené +
/// 503) ukázala syrovou chybu. Čte se `error` i `detail` (starší tvar).
bool jeChybaOuraNenastavena(Object? e) {
  if (e is! DioException) return false;
  final data = e.response?.data;
  if (data is! Map) return false;
  for (final klic in const ['error', 'detail']) {
    final obal = data[klic];
    if (obal is Map && obal['reason_code'] == 'oura_not_configured') {
      return true;
    }
  }
  return data['reason_code'] == 'oura_not_configured';
}

/// ⭐ VV-S7 (29. 10. 2026, DK11): Oura na TOMTO serveru není nastavená ⇒
/// appka řekne proč (místo obecné chyby). Modul `oura` z `version-info`
/// (`false`), nebo odmítnutí serveru ([jeChybaOuraNenastavena]). Starší
/// server (modul neznámý, `null`) ⇒ `false` ⇒ beze změny.
bool ouraNenastavenaNaServeru({
  required VersionInfoModuly moduly,
  Object? chyba,
}) =>
    moduly.oura == false || jeChybaOuraNenastavena(chyba);

/// Oura Ring connection content: shows status and offers connect / sync /
/// disconnect actions. Self-contained — resolves [OuraApiClient] via GetIt.
/// Vrací jen obsah (žádná vlastní `Card`) — určeno k vložení do rozbalovací
/// dlaždice v Health hubu.
class OuraConnectionTile extends StatefulWidget {
  const OuraConnectionTile({super.key});

  @override
  State<OuraConnectionTile> createState() => _OuraConnectionTileState();
}

class _OuraConnectionTileState extends State<OuraConnectionTile>
    with WidgetsBindingObserver {
  bool _loading = true;
  bool _connected = false;
  bool _syncing = false;
  bool _connecting = false;

  /// AUD8-027: celý stav ze serveru (scopes!), ne jen `connected`.
  OuraStatus? _status;

  /// AUD8-027: výsledek posledního syncu — ať „částečně selhalo" nezmizí
  /// spolu se snackbarem. `null` = zatím nesynchronizováno v této session.
  String? _lastSyncNote;
  bool _lastSyncOk = true;

  /// AUD8-027: nepodařilo se zjistit stav (offline / chyba serveru).
  /// Pravidlo projektu: **appka nesmí vypadat zdravě, když není.**
  bool _statusUnknown = false;

  /// E1 (2026-08): hláška pod tlačítkem během ověřování po návratu z OAuth
  /// („ověřuji připojení…" / „zatím se nepotvrdilo"). `null` = neukazuj nic.
  String? _connectNote;

  /// E1: `true` = poslední ověření skončilo bez potvrzení (oranžová hláška).
  bool _connectNoteWarn = false;

  /// E1: interval a strop pollingu po návratu z prohlížeče. Server dopisuje
  /// token v callbacku OAuth — u pomalejšího přihlášení to trvá vteřiny.
  static const _connectPollInterval = Duration(seconds: 1);
  static const _connectPollTimeout = Duration(seconds: 15);

  /// HUB01: stav před spuštěním OAuth (jen když bylo připojeno) — proti
  /// němu se posuzuje, jestli se připojení opravdu obnovilo.
  OuraStatus? _predOAuth;

  /// ⭐ VV-S7: server při pokusu o připojení řekl „Oura tu není nastavená".
  bool _nenastavenaChybou = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _loadStatus();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  /// ⭐ HUB01: návrat z prohlížeče po OAuth, když ověřování mezitím skončilo
  /// bez potvrzení (uživatel se přihlašoval déle než strop) ⇒ ověř znovu.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) return;
    if (!mounted || _connecting || !_connectNoteWarn) return;
    _refreshStatus();
  }

  Future<void> _loadStatus() async {
    try {
      final api = GetIt.instance<OuraApiClient>();
      final status = await api.getStatus();
      if (mounted) {
        setState(() {
          _status = status;
          _connected = status.connected;
          _statusUnknown = false;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _statusUnknown = true;
          _loading = false;
        });
      }
    }
  }

  /// AUD8-027: české popisky scopes (co uživateli reálně chybí).
  static const _scopeLabels = <String, String>{
    'daily': 'denní souhrny (spánek, readiness)',
    'heartrate': 'tepová frekvence',
    'personal': 'základní profil',
    'spo2': 'okysličení krve (SpO2)',
    'workout': 'tréninky',
    'session': 'relaxace',
    'tag': 'štítky',
    // Klíče chyb syncu (`errors` z `POST /oura/sync`, V4-H přidal
    // `daily_sleep`) — ať se v hlášce neobjeví syrový anglický klíč.
    'daily_sleep': 'skóre spánku',
    'sleep': 'spánek',
    'readiness': 'připravenost',
  };

  static String _scopeLabel(String scope) {
    final bare = scope.contains(':') ? scope.split(':').last : scope;
    return _scopeLabels[bare.toLowerCase()] ?? bare;
  }

  Future<void> _connect() async {
    // Zapamatuj stav před connectem → potvrzení ukážeme jen při PŘECHODU na
    // připojeno (ne když už připojeno bylo).
    final wasConnected = _connected;
    _predOAuth = _connected ? _status : null;
    setState(() {
      _connecting = true;
      _connectNote = null;
      _connectNoteWarn = false;
    });
    try {
      final url = await GetIt.instance<OuraApiClient>().createLoginUrl();
      final otevreno = await launchUrl(
        Uri.parse(url),
        mode: LaunchMode.externalApplication,
      );
      // ⭐ HUB01: prohlížeč se neotevřel ⇒ ⛔ nic neověřovat (starý stav by
      // se jinak mohl „potvrdit" sám) a říct to.
      if (!otevreno) {
        if (mounted) {
          setState(() {
            _connectNote = 'Prohlížeč pro přihlášení do Oura se nepodařilo '
                'otevřít. Zkuste to znovu.';
            _connectNoteWarn = true;
          });
        }
        return;
      }
      // E1 (2026-08): dřív se po návratu z prohlížeče čekaly natvrdo 3 s a stav
      // se načetl JEDNOU. Když se uživatel přihlašoval pomaleji (nebo server
      // dopisoval token déle), tvářilo se úspěšné připojení jako selhání.
      // Teď se ptáme opakovaně až do [_connectPollTimeout].
      if (mounted) {
        setState(() {
          _connectNote = 'Ověřuji připojení…';
          _connectNoteWarn = false;
        });
      }
      final confirmed = await _pollUntilConnected();
      // B2 (2026-07): po úspěšném připojení dřív appka nedala žádnou zpětnou
      // vazbu. Když se stav po návratu z OAuth přepnul na připojeno, potvrď to
      // uživateli (stejný zelený styl jako „Oprávnění uděleno ✅" u Health
      // Connect). Scope OAuth řeší backend — tady jen mobilní potvrzení.
      if (!mounted) return;
      if (confirmed) {
        _predOAuth = null;
        setState(() {
          _connectNote = null;
          _connectNoteWarn = false;
        });
        if (!wasConnected) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('Oura připojena ✅'),
              backgroundColor: SemanticColors.snackUspech,
            ),
          );
        }
      } else {
        // Fail-open: vypršelý strop NEZNAMENÁ selhání — token se mohl dopsat
        // o vteřinu později. Neříkej „selhalo", řekni, co dál.
        setState(() {
          _connectNote = 'Připojení se zatím nepotvrdilo. Pokud jste ho v '
              'Oura dokončili, zkuste obnovit za pár vteřin.';
          _connectNoteWarn = true;
        });
      }
    } catch (e) {
      // ⭐ VV-S7: „Oura na tomto serveru není nastavená" ⇒ vlastní hláška
      // (build), ⛔ ne obecná chyba se syrovou výjimkou.
      if (jeChybaOuraNenastavena(e)) {
        if (mounted) {
          setState(() {
            _nenastavenaChybou = true;
            _connectNote = null;
            _connectNoteWarn = false;
          });
        }
        return;
      }
      if (mounted) {
        setState(() {
          _connectNote = 'Připojení se nepovedlo spustit: $e';
          _connectNoteWarn = true;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Oura připojení selhalo: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _connecting = false);
    }
  }

  /// E1: ptej se serveru na stav po návratu z OAuth, dokud nepotvrdí připojení
  /// (nebo dokud nevyprší [_connectPollTimeout]). Vrací `true` jen při
  /// PROKAZATELNÉM potvrzení — „nevím" je `false` a volající o něm mluví jako
  /// o nepotvrzeném, ne o selhání.
  Future<bool> _pollUntilConnected() => pollUntil(
        probe: () async {
          await _loadStatus();
          final ted = _status;
          // Chyba GET ⇒ „zatím ne" (⛔ ne starý stav z paměti).
          if (_statusUnknown || ted == null) return false;
          return ouraPripojeniPotvrzeno(pred: _predOAuth, ted: ted);
        },
        interval: _connectPollInterval,
        timeout: _connectPollTimeout,
        isActive: () => mounted,
      );

  /// E1: obnovení stavu na vyžádání (tlačítko u nepotvrzeného připojení).
  Future<void> _refreshStatus() async {
    setState(() {
      _connectNote = 'Ověřuji připojení…';
      _connectNoteWarn = false;
    });
    await _loadStatus();
    if (!mounted) return;
    final ted = _status;
    final potvrzeno = !_statusUnknown &&
        ted != null &&
        ouraPripojeniPotvrzeno(pred: _predOAuth, ted: ted);
    if (potvrzeno) _predOAuth = null;
    setState(() {
      _connectNote = potvrzeno
          ? null
          : 'Připojení se zatím nepotvrdilo. Dokončete přihlášení v Oura '
              'a zkuste obnovit znovu.';
      _connectNoteWarn = !potvrzeno;
    });
  }

  Future<void> _sync() async {
    setState(() => _syncing = true);
    try {
      final api = GetIt.instance<OuraApiClient>();
      final result = await api.triggerSync();
      // AUD8-027: backend vrací `status` + `errors`. Dřív se četly jen počty,
      // takže „partial" (např. spadlý HR endpoint) vypadalo jako úspěch.
      final counts = '${result.sleep} spánek, ${result.readiness} readiness, '
          '${result.heartrate} HR, ${result.spo2} SpO2';
      String note;
      bool ok;
      if (result.isError) {
        ok = false;
        note = 'Sync se nepovedl: ${result.message ?? "neznámá chyba"}. '
            'Zkuste Ouru připojit znovu.';
      } else if (result.isSkipped) {
        ok = true;
        note = 'Sync přeskočen (${result.message ?? "nedávno proběhl"}).';
      } else if (result.isPartial) {
        ok = false;
        final failed = result.errors.entries
            .map((e) => '${_scopeLabel(e.key)} (${e.value})')
            .join(', ');
        note = 'Sync proběhl ČÁSTEČNĚ — staženo: $counts. '
            'Nepovedlo se: $failed. Zkuste to znovu; když to potrvá, '
            'odpojte a znovu připojte Ouru.';
      } else {
        ok = true;
        note = 'Sync OK — $counts.';
      }
      if (mounted) {
        setState(() {
          _lastSyncNote = note;
          _lastSyncOk = ok;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(note),
            backgroundColor: ok ? null : SemanticColors.snackVarovani,
            duration: Duration(seconds: ok ? 4 : 8),
          ),
        );
      }
      // Po syncu se mohl změnit i stav scopes/tokenu → přenačti pravdu.
      await _loadStatus();
    } catch (e) {
      if (mounted) {
        setState(() {
          _lastSyncNote = 'Sync selhal: $e';
          _lastSyncOk = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Oura sync chyba: $e')),
        );
      }
    }
    if (mounted) setState(() => _syncing = false);
  }

  Future<void> _disconnect() async {
    try {
      final api = GetIt.instance<OuraApiClient>();
      await api.disconnect();
      if (mounted) setState(() => _connected = false);
    } catch (_) {}
  }

  /// 🔴 Spojení s Ourou je MRTVÉ — server to říká přes `needs_reconnect`.
  ///
  /// ⭐ Proč vlastní vykreslení a ⛔ ne jen jiná barva odznáčku: když spojení
  /// neplatí, ⛔ **nestahuje se vůbec nic**. Ukazovat vedle toho „Povoleno:
  /// spánek, tep…" nebo tlačítko „Synchronizovat" by uklidňovalo nad stavem,
  /// kde ⛔ není co synchronizovat.
  ///
  /// ⭐ Text říká, CO SE STALO, CO TO ZNAMENÁ a CO S TÍM — v tomhle pořadí.
  /// ⛔ Slovo „chyba" tu schválně není: nic se nerozbilo, ⭐ jen vypršelo
  /// oprávnění, které Oura vydává na omezenou dobu.
  Widget _mrtveSpojeni(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
          decoration: BoxDecoration(
            color: context.gb.bad.withValues(alpha: 0.15),
            borderRadius: BorderRadius.circular(12),
          ),
          child: Text(
            '🔴 Připojení vypršelo',
            style: TextStyle(fontSize: 11, color: context.gb.bad),
          ),
        ),
        const SizedBox(height: 6),
        Text(
          'Oura Ring se přestal stahovat — oprávnění vypršelo a samo se '
          'neobnoví. Data z prstýnku do aplikace zatím nechodí.',
          style: TextStyle(fontSize: 11, color: context.gb.bad),
        ),
        const SizedBox(height: 10),
        // ⚠️ Pořadí tlačítek: nejdřív ODPOJIT. Server v komentáři
        // (`routers/oura.py:266`) říká výslovně, že jediná náprava je
        // „Odpojit → Připojit" — ⛔ samotné „Připojit" na mrtvém tokenu
        // nemusí stačit.
        Row(
          children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: _connecting ? null : _disconnect,
                icon: const Icon(Icons.link_off, size: 18),
                label: const Text('Odpojit'),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: FilledButton.icon(
                onPressed: _connecting ? null : _connect,
                icon: const Icon(Icons.link, size: 18),
                label: const Text('Připojit znovu'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  /// „Stav se nepodařilo zjistit" — v připojené i odpojené větvi (HUB01).
  List<Widget> _stavNeznamy() => <Widget>[
        Text(
          '⚠️ Stav Oura se nepodařilo zjistit (server neodpověděl). '
          'Zobrazený stav nemusí odpovídat skutečnosti.',
          style: TextStyle(fontSize: 11, color: context.gb.warn),
        ),
        const SizedBox(height: 8),
      ];

  /// HUB01: průběh ověřování i v připojené větvi („Připojit znovu" /
  /// „Znovu udělit oprávnění" se spouští odtud). Dřív byla hláška vidět jen
  /// v odpojené větvi, takže u obnovy nebylo vidět nic.
  List<Widget> _poznamkaPripojeni(BuildContext context) {
    final note = _connectNote;
    if (note == null) return const <Widget>[];
    return <Widget>[
      const SizedBox(height: 8),
      Text(
        note,
        style: TextStyle(
          fontSize: 11,
          color: _connectNoteWarn
              ? context.gb.warn
              : Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.6),
        ),
      ),
      if (_connectNoteWarn) ...[
        const SizedBox(height: 4),
        OutlinedButton.icon(
          onPressed: _connecting ? null : _refreshStatus,
          icon: const Icon(Icons.refresh, size: 16),
          label: const Text('Obnovit stav'),
        ),
      ],
    ];
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 6),
        child: Row(
          children: [
            SizedBox(
              width: 16,
              height: 16,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            SizedBox(width: 10),
            Text('Načítám Oura Ring...'),
          ],
        ),
      );
    }

    if (_connected) {
      // AUD8-027: PRAVDIVÝ stav místo paušálního „✅ Připojeno".
      final st = _status;

      // 🔴 2026-09-11: MRTVÉ SPOJENÍ MÁ PŘEDNOST PŘED VŠÍM OSTATNÍM.
      //
      // Server to hlásí od 4. 9. (`needs_reconnect`), ⛔ ale dlaždice to
      // do dneška nečetla a mohla nad mrtvým spojením ukazovat „✅ Připojeno".
      //
      // ⭐ Ta podmínka stojí ZÁMĚRNĚ jako první — dřív, než se vůbec sáhne
      // na `spo2Authorized`: když spojení neplatí, ⛔ nestahuje se NIC
      // a detail „chybí SpO2 scope" by byl matoucí.
      // ⚠️ Porovnává se `== true`, ⛔ ne `?? false`: `null` (starý backend)
      // je ❔ **nevíme** a padá do běžné větve, ⛔ nedělá z toho poruchu.
      if (st?.needsReconnect == true) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (_statusUnknown) ..._stavNeznamy(),
            _mrtveSpojeni(context),
            ..._poznamkaPripojeni(context),
          ],
        );
      }

      final spo2 = st?.spo2Authorized;
      final scopesKnown = st?.scopesKnown ?? false;
      final degraded = spo2 == false || !scopesKnown;
      final badgeColor = degraded ? context.gb.warn : context.gb.good;
      final badgeText = !scopesKnown
          ? '⚠️ Připojeno — rozsah oprávnění neznámý'
          : (spo2 == false
              ? '⚠️ Připojeno částečně — chybí SpO2'
              : '✅ Připojeno');
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // ⭐ HUB01: poslední načtení stavu selhalo ⇒ zelený odznak níž je
          // STARÝ. Dřív se tohle varování ukazovalo jen v odpojené větvi.
          if (_statusUnknown) ..._stavNeznamy(),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: badgeColor.withValues(alpha: 0.15),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Text(
              badgeText,
              style: TextStyle(fontSize: 11, color: badgeColor),
            ),
          ),
          if (scopesKnown) ...[
            const SizedBox(height: 6),
            Text(
              'Povoleno: '
              '${st!.grantedScopes.map(_scopeLabel).join(', ')}',
              style: TextStyle(
                fontSize: 11,
                color: Theme.of(context)
                    .colorScheme
                    .onSurface
                    .withValues(alpha: 0.6),
              ),
            ),
          ],
          if (spo2 == false) ...[
            const SizedBox(height: 6),
            Text(
              'Chybí oprávnění SpO2 → okysličení krve se nestahuje '
              '(server ho tiše přeskočí). Klepněte na „Znovu udělit '
              'oprávnění" a v Oura zaškrtněte i SpO2.',
              style: TextStyle(fontSize: 11, color: context.gb.warn),
            ),
            const SizedBox(height: 6),
            OutlinedButton.icon(
              onPressed: _connecting ? null : _connect,
              icon: const Icon(Icons.refresh, size: 16),
              label: const Text('Znovu udělit oprávnění'),
            ),
          ],
          ..._poznamkaPripojeni(context),
          if (!scopesKnown) ...[
            const SizedBox(height: 6),
            Text(
              'Server neposlal seznam povolených oprávnění — nedá se ověřit, '
              'jestli se stahuje všechno (např. SpO2).',
              style: TextStyle(fontSize: 11, color: context.gb.warn),
            ),
          ],
          if (_lastSyncNote != null) ...[
            const SizedBox(height: 8),
            Text(
              _lastSyncNote!,
              style: TextStyle(
                fontSize: 11,
                color: _lastSyncOk
                    ? Theme.of(context)
                        .colorScheme
                        .onSurface
                        .withValues(alpha: 0.6)
                    : context.gb.warn,
              ),
            ),
          ],
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: _syncing ? null : _sync,
                  icon: _syncing
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.sync, size: 18),
                  label: const Text('Synchronizovat'),
                ),
              ),
              const SizedBox(width: 8),
              TextButton(
                onPressed: _disconnect,
                child: Text(
                  'Odpojit',
                  style: TextStyle(color: context.gb.bad),
                ),
              ),
            ],
          ),
        ],
      );
    }

    // Not connected
    // ⭐ VV-S7 (29. 10. 2026): server Ouru nemá nastavenou ⇒ říct proč
    // a ⛔ nenabízet připojení, které nejde. Starší server ⇒ jako dřív.
    return ValueListenableBuilder<VersionInfoModuly>(
      valueListenable: ServerConfig.moduly,
      builder: (context, moduly, _) {
        if (_nenastavenaChybou || ouraNenastavenaNaServeru(moduly: moduly)) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (_statusUnknown) ..._stavNeznamy(),
              Text(
                AppLocalizations.of(context)!.ouraNotConfiguredOnServer,
                key: const ValueKey<String>('oura_not_configured'),
                style: TextStyle(fontSize: 12, color: context.gb.warn),
              ),
            ],
          );
        }
        return _nepripojeno(context);
      },
    );
  }

  Widget _nepripojeno(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // AUD8-027: rozliš „opravdu nepřipojeno" od „nepodařilo se zjistit".
        // Druhé se dřív tvářilo jako první → uživatel mohl zbytečně řešit
        // připojení, které ve skutečnosti běží.
        if (_statusUnknown) ..._stavNeznamy(),
        Text(
          'Oura měří noční HRV, teplotu a '
          'kvalitu spánku — cenné pro diabetes management.',
          style: TextStyle(
            fontSize: 12,
            color: Theme.of(context)
                .colorScheme
                .onSurface
                .withValues(alpha: 0.6),
          ),
        ),
        const SizedBox(height: 10),
        SizedBox(
          width: double.infinity,
          child: FilledButton.icon(
            onPressed: _connecting ? null : _connect,
            icon: _connecting
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.link, size: 18),
            label: Text(
              _connecting ? 'Připojuji Oura Ring...' : 'Připojit Oura Ring',
            ),
          ),
        ),
        // E1: průběh/výsledek ověřování po návratu z OAuth. „Nepotvrzeno" NENÍ
        // „selhalo" → oranžová hláška + tlačítko Obnovit, ne červená chyba.
        if (_connectNote != null) ...[
          const SizedBox(height: 8),
          Text(
            _connectNote!,
            style: TextStyle(
              fontSize: 11,
              color: _connectNoteWarn
                  ? context.gb.warn
                  : Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.6),
            ),
          ),
          if (_connectNoteWarn) ...[
            const SizedBox(height: 4),
            OutlinedButton.icon(
              onPressed: _connecting ? null : _refreshStatus,
              icon: const Icon(Icons.refresh, size: 16),
              label: const Text('Obnovit stav'),
            ),
          ],
        ],
      ],
    );
  }
}

/// ⭐ HUB01 (audit 2026-09-23, V4-C): potvrdil server OPRAVDU nové připojení?
///
/// [pred] = stav PŘED spuštěním OAuth, jen když appka tehdy ukazovala
/// připojeno (jinak `null`). [ted] = čerstvá odpověď `GET /oura/status`.
///
/// 🪤 Dřív stačilo `connected == true`. Jenže server vrací `connected: true`
/// i u MRTVÉHO spojení (`needs_reconnect: true`) a u připojení bez SpO2 —
/// ověřování po „Připojit znovu" / „Znovu udělit oprávnění" tak „potvrdilo"
/// hned první, STARÝ stav, dřív než se uživatel v prohlížeči vůbec přihlásil.
///
/// Potvrzeno je jen:
///   • `connected` a ⛔ ne `needs_reconnect == true`, A ZÁROVEŇ
///   • buď předtím připojeno nebylo, nebo se stav prokazatelně změnil:
///     nový token (jiné `expires_at`), mrtvé spojení ožilo, nebo přibylo SpO2.
/// „Nevím" (`needs_reconnect == null`, starý backend) potvrzení neblokuje —
/// rozhoduje změna tokenu.
bool ouraPripojeniPotvrzeno({
  required OuraStatus? pred,
  required OuraStatus ted,
}) {
  if (!ted.connected) return false;
  if (ted.needsReconnect == true) return false;
  if (pred == null || !pred.connected) return true;
  final novyToken = ted.expiresAt != null && ted.expiresAt != pred.expiresAt;
  final ozilo = pred.needsReconnect == true;
  final pribyloSpo2 =
      pred.spo2Authorized == false && ted.spo2Authorized == true;
  return novyToken || ozilo || pribyloSpo2;
}
