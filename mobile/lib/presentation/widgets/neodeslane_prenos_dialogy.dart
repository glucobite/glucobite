/// ════════════════════════════════════════════════════════════════════════
/// 📤 Neodeslané záznamy — dialogy exportu (c1), importu (c2), karantény
/// (c3) a pruh karantény (vlna „Tvůj server", runbook §3.7, 27. 10. 2026).
///
/// ⭐ DK11: každá cesta řekne POČET podle druhu a co se se záznamy stane;
/// nic nezmizí potichu. Logika je v `data/local/neodeslane_prenos.dart`.
/// ⛔ Výpočet dávky / IOB se tu nemění — pruh o dávkách je jen text.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:io' show Directory; // V-3

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/server_pole.dart'
    show ZahoditNeodeslaneDialog;
import 'package:mobile/presentation/pages/auth/server_pole_logika.dart'
    show kSlovoZahodit, slovoZahoditOpsano;
import 'package:mobile/presentation/pages/meals_catalog/json_file_picker.dart';
import 'package:mobile/presentation/widgets/karantena_davky_iob_varovani.dart'
    show kLimitNacitaniKaranteny; // MD-5

AppDatabase? get _dbZDi => GetIt.instance.isRegistered<AppDatabase>()
    ? GetIt.instance<AppDatabase>()
    : null;

/// `d. M. HH:mm` (místní čas) — pro náhled a karanténu.
String casNeodeslanych(DateTime? d) {
  if (d == null) return '?';
  final l = d.toLocal();
  final mm = l.minute.toString().padLeft(2, '0');
  return '${l.day}. ${l.month}. ${l.hour}:$mm';
}

/// Uložené id účtu (AccountScope) — `null` = nevíme.
Future<int?> ulozeneIdUctu({SharedPreferences? prefs}) async {
  try {
    final p = prefs ?? await SharedPreferences.getInstance();
    return p.getInt(AccountScope.prefKeyActiveAccountUserId);
  } catch (_) {
    return null;
  }
}

/// Zdroj neodeslaných v telefonu: server uloženého účtu (nebo aktuální) +
/// uložené id.
Future<ZdrojNeodeslanych> zdrojVTelefonu({SharedPreferences? prefs}) async {
  String? server;
  int? id;
  try {
    final p = prefs ?? await SharedPreferences.getInstance();
    server = ServerConfig.ulozenyServerUctu(p);
    id = p.getInt(AccountScope.prefKeyActiveAccountUserId);
  } catch (_) {}
  return ZdrojNeodeslanych(server: server ?? ServerConfig.origin, userId: id);
}

// ─── (c1) Export ────────────────────────────────────────────────────────

/// Připravený export (soubory + co se nepřenese).
@immutable
class PripravaExportu {
  const PripravaExportu({
    required this.soubory,
    required this.prenositelne,
    required this.nepreneseno,
    this.chyba,
  });

  /// Soubory k uložení (každý ≤ 1 MiB).
  final List<Uint8List> soubory;

  /// Co se přenáší (podle druhu).
  final PocetNeodeslanych prenositelne;

  /// Co se nepřenese.
  final NeprenesitelneNeodeslane nepreneseno;

  /// [ExportNadLimit] při sestavení (⛔ uložit nepoužitelný soubor).
  final ExportNadLimit? chyba;

  bool get maCoUlozit => chyba == null && prenositelne.blokujici > 0;
}

/// ⭐ Export ŽIVÝCH neodeslaných (odmítnutá změna serveru / účtu). Vrací
/// `true`, když se po OVĚŘENÉ trvalé kopii záznamy uvolnily (smazaly
/// z telefonu) ⇒ změna smí pokračovat.
Future<bool> showExportNeodeslanychDialog(
  BuildContext context, {
  AppDatabase? db,
  UlozeniSouboruJson ulozeni = const KanalUlozeniSouboruJson(),
}) async {
  final d = db ?? _dbZDi;
  if (d == null) return false;
  SberNeodeslanych? sber;
  final ok = await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    builder: (_) => ExportNeodeslanychDialog(
      ulozeni: ulozeni,
      priprav: () async {
        final s = await seberNeodeslane(d);
        sber = s;
        final hlavni = pripravExport(
          zaznamy: s.zaznamy,
          zdroj: await zdrojVTelefonu(),
          nepreneseno: s.nepreneseno,
        );
        // ⭐ V-3 (27. 10. 2026): odložená fronta Syai z DŘÍVĚJŠÍHO účtu jde
        // do souboru taky — s NEZNÁMÝM zdrojem (⛔ vydávat za tento účet).
        // Uvolnění (níž) ji ⛔ maže — zůstává v telefonu.
        return pripojZachranuSyai(hlavni, zachranaSyaiKExportu());
      },
      uvolnit: (_) async {
        final pred = sber;
        if (pred == null) return false;
        final ted = await d.pocetNeodeslanych();
        // ⭐ Mezitím nic nepřibylo? Jinak by se smazalo i neuložené.
        if (!stejnyPocet(pred.pocet, ted)) return false;
        await d.zahodNeodeslane();
        debugPrint('[Neodeslane] export overen -> uvolneno '
            '${pred.pocet.blokujici} zaznamu');
        return true;
      },
    ),
  );
  return ok ?? false;
}

/// ⭐ V-3: k [hlavni] exportu připojí měření odložené fronty Syai jako
/// samostatné části se zdrojem „neznámý účet" (patří dřívějšímu účtu).
/// Prázdná záchrana ⇒ [hlavni] beze změny.
PripravaExportu pripojZachranuSyai(
  PripravaExportu hlavni,
  List<NeodeslanyZaznam> zachrana,
) {
  if (zachrana.isEmpty) return hlavni;
  final z = pripravExport(
    zaznamy: zachrana,
    zdroj: const ZdrojNeodeslanych(server: null, userId: null),
  );
  final chyba = hlavni.chyba ?? z.chyba;
  final podleDruhu = <String, int>{...hlavni.prenositelne.podleDruhu};
  z.prenositelne.podleDruhu.forEach((k, v) {
    podleDruhu[k] = (podleDruhu[k] ?? 0) + v;
  });
  return PripravaExportu(
    soubory: chyba == null
        ? <Uint8List>[...hlavni.soubory, ...z.soubory]
        : const <Uint8List>[],
    prenositelne: PocetNeodeslanych(
      podleDruhu: podleDruhu,
      fronta: const <String, int>{},
      fotky: 0,
      telemetrie: 0,
    ),
    nepreneseno: hlavni.nepreneseno,
    chyba: chyba,
  );
}

/// Sestav [PripravaExportu] (chybu limitu nevyhazuje — vrátí ji).
PripravaExportu pripravExport({
  required List<NeodeslanyZaznam> zaznamy,
  required ZdrojNeodeslanych zdroj,
  NeprenesitelneNeodeslane nepreneseno = const NeprenesitelneNeodeslane(),
  int limitBajtu = kLimitSouboruNeodeslanych,
}) {
  try {
    return PripravaExportu(
      soubory: zaznamy.isEmpty
          ? const <Uint8List>[]
          : sestavExport(
              zaznamy: zaznamy,
              zdroj: zdroj,
              nepreneseno: nepreneseno,
              limitBajtu: limitBajtu,
            ),
      prenositelne: pocetPodleDruhu(zaznamy),
      nepreneseno: nepreneseno,
    );
  } on ExportNadLimit catch (e) {
    return PripravaExportu(
      soubory: const <Uint8List>[],
      prenositelne: pocetPodleDruhu(zaznamy),
      nepreneseno: nepreneseno,
      chyba: e,
    );
  }
}

/// Dialog exportu (vydělený kvůli testům). [uvolnit] `null` = jen uložit
/// (bez uvolnění); vrací `false`, když se mezitím něco změnilo.
class ExportNeodeslanychDialog extends StatefulWidget {
  const ExportNeodeslanychDialog({
    super.key,
    required this.priprav,
    required this.ulozeni,
    this.uvolnit,
  });

  final Future<PripravaExportu> Function() priprav;
  final UlozeniSouboruJson ulozeni;
  final Future<bool> Function(PripravaExportu priprava)? uvolnit;

  @override
  State<ExportNeodeslanychDialog> createState() =>
      _ExportNeodeslanychDialogState();
}

class _ExportNeodeslanychDialogState extends State<ExportNeodeslanychDialog> {
  PripravaExportu? _priprava;
  bool _pracuji = false;
  int _overeno = 0;
  String? _zprava;

  bool get _vseOvereno {
    final p = _priprava;
    return p != null && p.soubory.isNotEmpty && _overeno == p.soubory.length;
  }

  @override
  void initState() {
    super.initState();
    unawaited(_nacti());
  }

  Future<void> _nacti() async {
    try {
      final p = await widget.priprav();
      if (mounted) setState(() => _priprava = p);
    } catch (e) {
      if (mounted) {
        setState(() {
          _zprava = AppLocalizations.of(context)!.vs2ExportNejde('$e');
        });
      }
    }
  }

  Future<void> _ulozit() async {
    final p = _priprava;
    if (p == null || !p.maCoUlozit) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() {
      _pracuji = true;
      _zprava = null;
      _overeno = 0;
    });
    final ted = DateTime.now();
    String? zprava;
    var overeno = 0;
    for (var i = 0; i < p.soubory.length; i++) {
      VybranySoubor? zpet;
      try {
        zpet = await widget.ulozeni.ulozit(
          nazev: nazevSouboruExportu(
            ted: ted,
            cast: i + 1,
            casti: p.soubory.length,
          ),
          bajty: p.soubory[i],
        );
      } on ChybaVyberuSouboru catch (e) {
        zprava = l10n.vs2ExportNejde(e.kod);
        break;
      }
      if (zpet == null) {
        zprava = l10n.vs2ExportZruseno;
        break;
      }
      // ⭐ O-2: ověřuje se TRVALÁ kopie — obsah zpětně přečtený z disku.
      if (!overTrvalouKopii(ulozeno: p.soubory[i], zpetne: zpet.bajty)) {
        zprava = l10n.vs2ExportNeovereno;
        break;
      }
      overeno++;
    }
    if (!mounted) return;
    setState(() {
      _pracuji = false;
      _overeno = overeno;
      _zprava = zprava ??
          (overeno == p.soubory.length ? l10n.vs2ExportOvereno(overeno) : null);
    });
  }

  Future<void> _uvolnit() async {
    final f = widget.uvolnit;
    final p = _priprava;
    if (f == null || p == null || !_vseOvereno) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() => _pracuji = true);
    bool ok;
    try {
      ok = await f(p);
    } catch (_) {
      ok = false;
    }
    if (!mounted) return;
    if (ok) {
      Navigator.pop(context, true);
      return;
    }
    setState(() {
      _pracuji = false;
      _overeno = 0;
      _zprava = l10n.vs2ExportMezitimPribylo;
    });
    unawaited(_nacti());
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final p = _priprava;
    return AlertDialog(
      icon: const Icon(Icons.save_alt),
      title: Text(l10n.vs2ExportTitulek),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (p == null && _zprava == null)
              const Center(child: CircularProgressIndicator()),
            if (p != null) ...[
              Text(
                p.prenositelne.blokujici > 0
                    ? l10n.vs2ExportCo(p.prenositelne.popisCs())
                    : l10n.vs2ExportNicKUlozeni,
                key: const ValueKey('export-co'),
              ),
              const SizedBox(height: 8),
              Text(
                l10n.vs2ExportZdravotni,
                style: theme.textTheme.bodyMedium
                    ?.copyWith(fontWeight: FontWeight.w600),
              ),
              if (p.nepreneseno.fotky > 0) ...[
                const SizedBox(height: 8),
                Text(
                  l10n.vs2ExportFotky(p.nepreneseno.fotky),
                  key: const ValueKey('export-fotky'),
                ),
              ],
              if (p.nepreneseno.upravy + p.nepreneseno.operace > 0) ...[
                const SizedBox(height: 8),
                Text(
                  l10n.vs2ExportNeprenosne(
                    p.nepreneseno.upravy + p.nepreneseno.operace,
                  ),
                  key: const ValueKey('export-neprenosne'),
                ),
              ],
              // ⭐ N-4 (3. 11. 2026): neodeslaná změna senzoru — DK11 věta
              // proč se nepřenese a co s tím (⛔ zmizet potichu).
              if (p.nepreneseno.senzory > 0) ...[
                const SizedBox(height: 8),
                Text(
                  l10n.vs2ExportSenzory,
                  key: const ValueKey('export-senzory'),
                ),
              ],
              if (p.nepreneseno.telemetrie > 0) ...[
                const SizedBox(height: 8),
                Text(l10n.vsZahoditTelemetrie(p.nepreneseno.telemetrie)),
              ],
              if (p.chyba != null) ...[
                const SizedBox(height: 8),
                Text(
                  l10n.vs2ExportNadLimit(kMaxCastiExportu),
                  key: const ValueKey('export-nad-limit'),
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ],
              if (_vseOvereno && widget.uvolnit != null) ...[
                const SizedBox(height: 12),
                Text(l10n.vs2ExportUvolnitText),
              ],
            ],
            if (_zprava != null) ...[
              const SizedBox(height: 12),
              Text(
                _zprava!,
                key: const ValueKey('export-zprava'),
                style: theme.textTheme.bodyMedium,
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _pracuji ? null : () => Navigator.pop(context, false),
          child: Text(l10n.vs2Zavrit),
        ),
        if (p != null && p.maCoUlozit && !_vseOvereno)
          FilledButton(
            key: const ValueKey('export-ulozit'),
            onPressed: _pracuji ? null : _ulozit,
            child: Text(l10n.vs2ExportUlozit),
          ),
        if (_vseOvereno && widget.uvolnit != null)
          FilledButton(
            key: const ValueKey('export-uvolnit'),
            onPressed: _pracuji ? null : _uvolnit,
            child: Text(l10n.vs2ExportUvolnit),
          ),
      ],
    );
  }
}

// ─── (c3) „Odeslat až na nový server" ───────────────────────────────────

/// ⭐ §3.7 c3: potvrzení odložení do karantény při změně SERVERU. Co se
/// nepřenáší, se zahodí ⇒ tehdy navíc opsání slova ZAHODIT (vzor c4).
Future<bool> showOdeslatNaNovyServerDialog(
  BuildContext context, {
  required SberNeodeslanych sber,
  required String puvodniServer,
}) async {
  final ok = await showDialog<bool>(
    context: context,
    builder: (_) => OdeslatNaNovyServerDialog(
      sber: sber,
      puvodniServer: puvodniServer,
    ),
  );
  return ok ?? false;
}

class OdeslatNaNovyServerDialog extends StatefulWidget {
  const OdeslatNaNovyServerDialog({
    super.key,
    required this.sber,
    required this.puvodniServer,
  });

  final SberNeodeslanych sber;
  final String puvodniServer;

  @override
  State<OdeslatNaNovyServerDialog> createState() =>
      _OdeslatNaNovyServerDialogState();
}

class _OdeslatNaNovyServerDialogState extends State<OdeslatNaNovyServerDialog> {
  final _ctrl = TextEditingController();

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final n = widget.sber.nepreneseno;
    final zahazuje = n.blokujici > 0;
    final smi = widget.sber.zaznamy.isNotEmpty &&
        (!zahazuje || slovoZahoditOpsano(_ctrl.text));
    return AlertDialog(
      icon: const Icon(Icons.move_to_inbox_outlined),
      title: Text(l10n.vs2NovyServerTitulek),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.vs2NovyServerText(
                widget.sber.prenositelne.popisCs(),
                widget.puvodniServer,
              ),
            ),
            if (n.telemetrie > 0) ...[
              const SizedBox(height: 8),
              Text(l10n.vsZahoditTelemetrie(n.telemetrie)),
            ],
            if (n.senzory > 0) ...[
              const SizedBox(height: 8),
              Text(
                l10n.vs2ExportSenzory, // N-4
                key: const ValueKey('novy-server-senzory'),
              ),
            ],
            if (zahazuje) ...[
              const SizedBox(height: 8),
              Text(
                l10n.vs2NovyServerNeprenosne(n.fotky, n.upravy + n.operace),
                key: const ValueKey('novy-server-neprenosne'),
              ),
              const SizedBox(height: 8),
              TextField(
                key: const ValueKey('novy-server-slovo'),
                controller: _ctrl,
                autocorrect: false,
                decoration: const InputDecoration(hintText: kSlovoZahodit),
                onChanged: (_) => setState(() {}),
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, false),
          child: Text(l10n.cancel),
        ),
        FilledButton(
          key: const ValueKey('novy-server-potvrdit'),
          onPressed: smi ? () => Navigator.pop(context, true) : null,
          child: Text(l10n.vs2NovyServerPotvrdit),
        ),
      ],
    );
  }
}

// ─── (c2) Náhled importu — stejný pro soubor i karanténu ─────────────────

/// Rozhodnutí v náhledu.
@immutable
class RozhodnutiNahledu {
  const RozhodnutiNahledu({
    required this.potvrzeno,
    this.vynechatDuplicity = true,
    this.nepatri = false,
  });

  final bool potvrzeno;
  final bool vynechatDuplicity;

  /// Karanténa: „nepatří mně" (⛔ odeslat, jen export / zahodit).
  final bool nepatri;
}

/// Náhled importu. [karantena] `true` ⇒ blokující (bez „Zrušit", jen
/// přenést / „nepatří mně") a slovo MOJE vždy.
class NahledImportuDialog extends StatelessWidget {
  const NahledImportuDialog({
    super.key,
    required this.nahled,
    this.karantena = false,
  });

  final NahledImportu nahled;
  final bool karantena;

  @override
  Widget build(BuildContext context) {
    return _NahledImportuObsah(nahled: nahled, karantena: karantena);
  }
}

class _NahledImportuObsah extends StatefulWidget {
  const _NahledImportuObsah({required this.nahled, required this.karantena});

  final NahledImportu nahled;
  final bool karantena;

  @override
  State<_NahledImportuObsah> createState() => _NahledImportuObsahState();
}

class _NahledImportuObsahState extends State<_NahledImportuObsah> {
  final _ctrl = TextEditingController();
  bool _vynechat = true;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  bool get _chceMoje => widget.karantena || widget.nahled.ciziZdroj;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final n = widget.nahled;
    final kVlozeni = n.nove + (_vynechat ? 0 : n.duplicity);
    final smi = kVlozeni > 0 && (!_chceMoje || slovoMojeOpsano(_ctrl.text));
    final duplicity = n.polozky
        .where((p) => p.stav == StavPolozkyImportu.moznaDuplicita)
        .take(20)
        .toList();
    return PopScope(
      canPop: !widget.karantena,
      child: AlertDialog(
        icon: const Icon(Icons.fact_check_outlined),
        title: Text(l10n.vs2NahledTitulek),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(l10n.vs2NahledCo(n.podleDruhu.popisCs())),
              const SizedBox(height: 4),
              Text(
                l10n.vs2NahledRozsah(
                  casNeodeslanych(n.od),
                  casNeodeslanych(n.doCasu),
                ),
              ),
              const SizedBox(height: 4),
              Text(
                l10n.vs2NahledZdroj(
                  n.zdroj.server ?? '?',
                  n.zdroj.userId?.toString() ?? '?',
                ),
              ),
              const SizedBox(height: 8),
              Text(
                l10n.vs2NahledNove(n.nove),
                key: const ValueKey('nahled-nove'),
              ),
              if (n.existujici > 0)
                Text(
                  l10n.vs2NahledExistuji(n.existujici),
                  key: const ValueKey('nahled-existuji'),
                ),
              if (n.neplatne > 0)
                Text(
                  l10n.vs2NahledNeplatne(n.neplatne),
                  key: const ValueKey('nahled-neplatne'),
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              if (n.duplicity > 0) ...[
                const SizedBox(height: 8),
                Text(
                  l10n.vs2NahledDuplicity(n.duplicity),
                  key: const ValueKey('nahled-duplicity'),
                  style: theme.textTheme.bodyMedium
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
                for (final p in duplicity)
                  Text(
                    '• ${pocetPodleDruhu([p.zaznam]).popisCs()} · '
                    '${casNeodeslanych(p.zaznam.cas)}',
                    style: theme.textTheme.bodySmall,
                  ),
                CheckboxListTile(
                  key: const ValueKey('nahled-vynechat'),
                  contentPadding: EdgeInsets.zero,
                  value: _vynechat,
                  onChanged: (v) => setState(() => _vynechat = v ?? true),
                  title: Text(l10n.vs2NahledVynechat),
                ),
              ],
              if (kVlozeni == 0) ...[
                const SizedBox(height: 8),
                Text(l10n.vs2NahledNicNoveho),
              ],
              if (_chceMoje) ...[
                const SizedBox(height: 12),
                Text(
                  l10n.vs2NahledMojeOtazka,
                  style: theme.textTheme.bodyMedium
                      ?.copyWith(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 8),
                TextField(
                  key: const ValueKey('nahled-moje'),
                  controller: _ctrl,
                  autocorrect: false,
                  decoration: const InputDecoration(hintText: kSlovoMoje),
                  onChanged: (_) => setState(() {}),
                ),
              ],
            ],
          ),
        ),
        actions: [
          if (widget.karantena)
            TextButton(
              key: const ValueKey('nahled-nepatri'),
              onPressed: () => Navigator.pop(
                context,
                const RozhodnutiNahledu(potvrzeno: false, nepatri: true),
              ),
              child: Text(l10n.vs2KarantenaNe),
            )
          else
            TextButton(
              onPressed: () => Navigator.pop(
                context,
                const RozhodnutiNahledu(potvrzeno: false),
              ),
              child: Text(l10n.cancel),
            ),
          FilledButton(
            key: const ValueKey('nahled-importovat'),
            onPressed: smi
                ? () => Navigator.pop(
                      context,
                      RozhodnutiNahledu(
                        potvrzeno: true,
                        vynechatDuplicity: _vynechat,
                      ),
                    )
                : null,
            child: Text(l10n.vs2NahledImportovat),
          ),
        ],
      ),
    );
  }
}

/// Chyba souboru ⇒ lidská věta.
String textChybyImportu(AppLocalizations l10n, Object e) {
  final kod = e is ChybaBaliku
      ? e.kod
      : (e is ChybaVyberuSouboru ? e.kod : 'error');
  switch (kod) {
    case 'too_large':
      return l10n.vs2ImportChyba(l10n.vs2ChybaVelky);
    case 'version':
      return l10n.vs2ImportChyba(l10n.vs2ChybaVerze);
    case 'format':
    case 'not_json':
    case 'empty':
      return l10n.vs2ImportChyba(l10n.vs2ChybaFormat);
    default:
      return l10n.vs2ImportChyba(l10n.vs2ChybaNelze);
  }
}

/// ⭐ (c2) Nastavení → „Importovat neodeslané záznamy": soubor ⇒ kontrola
/// ⇒ náhled ⇒ potvrzení ⇒ fronta k odeslání na AKTUÁLNÍ server a účet.
/// Vrací větu výsledku (pro snackbar), `null` = zrušeno.
Future<String?> importovatNeodeslaneZeSouboru(
  BuildContext context, {
  AppDatabase? db,
  VyberSouboruJson vyber = const KanalVyberSouboruJson(),
}) async {
  final l10n = AppLocalizations.of(context)!;
  final d = db ?? _dbZDi;
  if (d == null) return null;
  final userId = await ulozeneIdUctu();
  final server = ServerConfig.origin;
  if (userId == null || server == null) return l10n.vs2ImportBezUctu;
  final BalikNeodeslanych balik;
  try {
    final soubor = await vyber.vybrat();
    if (soubor == null) return null;
    balik = parsujBalik(soubor.bajty);
  } catch (e) {
    return textChybyImportu(l10n, e);
  }
  final nahled = await pripravNahledImportu(
    d,
    zaznamy: balik.zaznamy,
    zdroj: balik.zdroj,
    aktualniServer: server,
    aktualniUcet: userId,
  );
  if (!context.mounted) return null;
  final r = await showDialog<RozhodnutiNahledu>(
    context: context,
    builder: (_) => NahledImportuDialog(nahled: nahled),
  );
  if (r == null || !r.potvrzeno) return null;
  final v = await provedImport(
    d,
    nahled: nahled,
    userId: userId,
    aktualniServer: server,
    vynechatDuplicity: r.vynechatDuplicity,
  );
  _spustitSync();
  return l10n.vs2ImportHotovo(v.vlozeno, v.preskoceno, v.neplatne);
}

void _spustitSync() {
  if (!GetIt.instance.isRegistered<SyncService>()) return;
  unawaited(() async {
    try {
      await GetIt.instance<SyncService>().sync();
    } catch (e) {
      debugPrint('[Neodeslane] sync po importu selhal: $e');
    }
  }());
}

// ─── (c3) Po přihlášení: „Patří to vám?" ─────────────────────────────────

/// ⭐ §3.7 c3 bod 3: hned po přihlášení k NOVÉMU serveru. První účet si
/// karanténu zamluví; dialog je blokující. ⛔ Nic se neodešle bez náhledu
/// a opsání slova MOJE. „Nepatří mně" ⇒ jen export / zahodit (pruh).
Future<void> nabidnoutPrenosKaranteny(
  BuildContext context, {
  AppDatabase? db,
}) async {
  final d = db ?? _dbZDi;
  final server = ServerConfig.origin;
  if (d == null || server == null) return;
  final userId = await ulozeneIdUctu();
  if (userId == null) return;
  final klic = klicUctu(server, userId);
  KarantenaSouhrn souhrn;
  try {
    await d.priradKarantenuUctu(origin: server, klicUctu: klic);
    souhrn = await nactiKarantenu(d);
  } catch (e) {
    debugPrint('[Neodeslane] karantena nejde nacist: $e');
    return;
  }
  final radky = souhrn.prenositelneUctem(klic);
  if (radky.isEmpty || !context.mounted) return;
  final zdroj = radky.first.zdroj;
  final nahled = await pripravNahledImportu(
    d,
    zaznamy: [for (final r in radky) r.zaznam],
    zdroj: zdroj,
    aktualniServer: server,
    aktualniUcet: userId,
  );
  if (!context.mounted) return;
  final l10n = AppLocalizations.of(context)!;
  final ano = await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    builder: (ctx) => PopScope(
      canPop: false,
      child: AlertDialog(
        key: const ValueKey('karantena-otazka'),
        icon: const Icon(Icons.help_outline),
        title: Text(l10n.vs2KarantenaTitulek),
        content: Text(
          l10n.vs2KarantenaOtazka(
            pocetPodleDruhu(radky.map((r) => r.zaznam)).popisCs(),
            casNeodeslanych(nahled.od),
            casNeodeslanych(nahled.doCasu),
            zdroj.server ?? '?',
            zdroj.userId?.toString() ?? '?',
          ),
        ),
        actions: [
          TextButton(
            key: const ValueKey('karantena-ne'),
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.vs2KarantenaNe),
          ),
          FilledButton(
            key: const ValueKey('karantena-ano'),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(l10n.vs2KarantenaAno),
          ),
        ],
      ),
    ),
  );
  if (!context.mounted) return;
  RozhodnutiNahledu? r;
  if (ano == true) {
    r = await showDialog<RozhodnutiNahledu>(
      context: context,
      barrierDismissible: false,
      builder: (_) => NahledImportuDialog(nahled: nahled, karantena: true),
    );
  }
  if (!context.mounted) return;
  final messenger = ScaffoldMessenger.maybeOf(context);
  if (r == null || !r.potvrzeno) {
    // Odmítnutí / „nepatří mně" ⇒ ⛔ odeslat; karanténa zůstává (pruh).
    await d.odmitniPrenosKaranteny();
    messenger?.showSnackBar(
      SnackBar(content: Text(l10n.vs2KarantenaOdmitnuto)),
    );
    return;
  }
  final v = await prenesZKaranteny(
    d,
    radky: radky,
    nahled: nahled,
    userId: userId,
    aktualniServer: server,
    vynechatDuplicity: r.vynechatDuplicity,
  );
  _spustitSync();
  messenger?.showSnackBar(
    SnackBar(content: Text(l10n.vs2KarantenaPreneseno(v.vlozeno))),
  );
}

/// Export KARANTÉNY (pruh, smazání účtu). Po ověřené kopii se uložené řádky
/// z karantény smažou (jen když [uvolnit]).
Future<bool> showExportKaranteny(
  BuildContext context, {
  AppDatabase? db,
  UlozeniSouboruJson ulozeni = const KanalUlozeniSouboruJson(),
  bool uvolnit = true,
  bool vcetneZachranySyai = false, // V-3: jen při smazání účtu
}) async {
  final d = db ?? _dbZDi;
  if (d == null) return false;
  KarantenaSouhrn? souhrn;
  final ok = await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    builder: (_) => ExportNeodeslanychDialog(
      ulozeni: ulozeni,
      priprav: () async {
        final k = await nactiKarantenu(d);
        souhrn = k;
        // Víc zdrojů (dvě změny serveru) ⇒ části jdou po sobě.
        final soubory = <Uint8List>[];
        ExportNadLimit? chyba;
        for (final s in skupinyKaranteny(k)) {
          final p = pripravExport(zaznamy: s.zaznamy, zdroj: s.zdroj);
          chyba ??= p.chyba;
          soubory.addAll(p.soubory);
        }
        // ⭐ V-3: i odložená fronta Syai (smazání účtu ⇒ nabídnout export).
        // Uvolnění karantény (níž) ji ⛔ maže.
        return pripojZachranuSyai(
          PripravaExportu(
            soubory: chyba == null ? soubory : const <Uint8List>[],
            prenositelne: k.podleDruhu,
            nepreneseno: const NeprenesitelneNeodeslane(),
            chyba: chyba,
          ),
          vcetneZachranySyai
              ? zachranaSyaiKExportu()
              : const <NeodeslanyZaznam>[],
        );
      },
      uvolnit: !uvolnit
          ? null
          : (_) async {
              final k = souhrn;
              if (k == null) return false;
              final ted = await nactiKarantenu(d);
              if (ted.pocet != k.pocet) return false;
              await d.smazZKaranteny(idcka: [for (final r in k.radky) r.id]);
              return true;
            },
    ),
  );
  return ok ?? false;
}

/// ⭐ O-3 (d): před smazáním účtu s neprázdnou karanténou nabídnout export.
/// Vrací `true` = pokračovat ke smazání.
Future<bool> nabidnoutExportKarantenyPredSmazanim(
  BuildContext context, {
  AppDatabase? db,
  UlozeniSouboruJson ulozeni = const KanalUlozeniSouboruJson(),
  Directory? zachranaSyaiDir, // V-3: jen testy (výchozí = `filesDir/syai`)
}) async {
  final d = db ?? _dbZDi;
  if (d == null) return true;
  KarantenaSouhrn k;
  try {
    k = await nactiKarantenu(d);
  } catch (_) {
    return true;
  }
  // ⭐ V-3 (27. 10. 2026): odložená fronta Syai (`zachrana_*`) by po smazání
  // účtu zůstala v telefonu, kam se nikdo nedostane ⇒ nabídnout i ji.
  final zachrana = zachranaSyaiKExportu(dir: zachranaSyaiDir);
  if ((k.jePrazdna && zachrana.isEmpty) || !context.mounted) return true;
  final l10n = AppLocalizations.of(context)!;
  // ⭐ 28. 10. 2026: fronta Syai se jmenuje zvlášť („hodnot Syai ve
  // frontě"), ⛔ nesplývá s glykémiemi z karantény.
  final popis = zachrana.isEmpty
      ? k.podleDruhu.popisCs()
      : PocetNeodeslanych(
          podleDruhu: k.podleDruhu.podleDruhu,
          fronta: const <String, int>{},
          fotky: 0,
          telemetrie: 0,
          syaiFronta: zachrana.length,
        ).popisCs();
  final volba = await showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      key: const ValueKey('smazani-karantena'),
      icon: const Icon(Icons.save_alt),
      title: Text(l10n.vs2KarantenaTitulek),
      content: Text(l10n.vs2SmazaniKarantenaText(popis)),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx, 'zpet'),
          child: Text(l10n.cancel),
        ),
        TextButton(
          key: const ValueKey('smazani-karantena-pokracovat'),
          onPressed: () => Navigator.pop(ctx, 'pokracovat'),
          child: Text(l10n.vs2SmazaniPokracovat),
        ),
        FilledButton(
          key: const ValueKey('smazani-karantena-export'),
          onPressed: () => Navigator.pop(ctx, 'export'),
          child: Text(l10n.vs2ExportTlacitko),
        ),
      ],
    ),
  );
  if (volba == 'pokracovat') return true;
  if (volba != 'export' || !context.mounted) return false;
  // Jen uložit — karanténa smazáním účtu nezmizí (DK11).
  await showExportKaranteny(
    context,
    db: d,
    ulozeni: ulozeni,
    uvolnit: false,
    vcetneZachranySyai: true,
  );
  return context.mounted;
}

// ─── Varování před smazáním účtu (majitel 28. 10. 2026) ──────────────────

/// ⭐ Majitel 28. 10. 2026: *„mazani uctu bez exportu ok -> ale dat tam
/// upozorneni ze se to deje a moznost aby si lidi data vyexportovali"*.
///
/// Co je v telefonu a ještě NENÍ na serveru — pro varování před smazáním
/// účtu. ⭐ DK11: `null` = **nevíme** (čtení selhalo) ⇒ dialog to řekne,
/// ⛔ tiché nic ani „0".
@immutable
class SouhrnPredSmazanimUctu {
  const SouhrnPredSmazanimUctu({
    this.neodeslane,
    this.karantena,
    this.zachranaSyai,
  });

  /// Živé neodeslané záznamy tohoto účtu (`pocetNeodeslanych`).
  final PocetNeodeslanych? neodeslane;

  /// Záznamy z jiného serveru (karanténa) — počet.
  final int? karantena;

  /// Hodnoty v odložené frontě Syai (`zachrana_*`).
  final int? zachranaSyai;

  /// Je co uložit (nebo to nevíme)? ⇒ nabídnout „Uložit neodeslané".
  bool get maCoUlozit =>
      neodeslane == null ||
      neodeslane!.blokujici > 0 ||
      karantena == null ||
      karantena! > 0 ||
      zachranaSyai == null ||
      zachranaSyai! > 0;
}

/// Načte [SouhrnPredSmazanimUctu]. Nehází — co nejde přečíst, je `null`.
Future<SouhrnPredSmazanimUctu> nactiSouhrnPredSmazanimUctu({
  AppDatabase? db,
  Directory? zachranaSyaiDir,
}) async {
  final d = db ?? _dbZDi;
  final dir = zachranaSyaiDir ?? SyaiNastaveni.slozkaZnama;
  PocetNeodeslanych? neodeslane;
  int? karantena;
  int? zachrana;
  if (d != null) {
    try {
      neodeslane = await d.pocetNeodeslanych(syaiSlozka: dir);
    } catch (e) {
      debugPrint('[SmazaniUctu] pocet neodeslanych nejde: $e');
    }
    try {
      karantena = (await nactiKarantenu(d)).pocet;
    } catch (e) {
      debugPrint('[SmazaniUctu] karantena nejde precist: $e');
    }
  }
  if (dir != null) {
    try {
      // ⭐ R2-14 (29. 10. 2026): nečitelný soubor fronty ⇒ počet NEVÍME
      // (null ⇒ „nevíme"), ⛔ ne tiše menší číslo.
      final z = SyaiNastaveni.nactiZachranuSNecitelnymi(dir);
      if (z.necitelne.isEmpty) {
        zachrana = zachranaSyaiJakoZaznamy(z.polozky).length;
      } else {
        debugPrint(
          '[SmazaniUctu] fronta Syai: ${z.necitelne.length} soubor(u) '
          'nejde precist',
        );
      }
    } catch (e) {
      debugPrint('[SmazaniUctu] fronta Syai nejde precist: $e');
    }
  }
  return SouhrnPredSmazanimUctu(
    neodeslane: neodeslane,
    karantena: karantena,
    zachranaSyai: zachrana,
  );
}

/// Spojí několik [PripravaExportu] do jednoho (části jdou po sobě; chyba
/// limitu kdekoli ⇒ ⛔ žádný soubor, jako `showExportKaranteny`).
PripravaExportu spojPripravyExportu(List<PripravaExportu> casti) {
  ExportNadLimit? chyba;
  final soubory = <Uint8List>[];
  final podleDruhu = <String, int>{};
  for (final c in casti) {
    chyba ??= c.chyba;
    soubory.addAll(c.soubory);
    c.prenositelne.podleDruhu.forEach((k, v) {
      podleDruhu[k] = (podleDruhu[k] ?? 0) + v;
    });
  }
  return PripravaExportu(
    soubory: chyba == null ? soubory : const <Uint8List>[],
    prenositelne: PocetNeodeslanych(
      podleDruhu: podleDruhu,
      fronta: const <String, int>{},
      fotky: 0,
      telemetrie: 0,
    ),
    nepreneseno: casti.isEmpty
        ? const NeprenesitelneNeodeslane()
        : casti.first.nepreneseno,
    chyba: chyba,
  );
}

/// ⭐ Export (M5) VŠEHO neodeslaného před smazáním účtu: živé neodeslané +
/// karanténa + odložená fronta Syai — existující formát a dialog.
/// ⛔ JEN ULOŽIT: nic se z telefonu nemaže (smazání se ještě může zrušit).
Future<void> ulozitNeodeslanePredSmazanimUctu(
  BuildContext context, {
  AppDatabase? db,
  UlozeniSouboruJson ulozeni = const KanalUlozeniSouboruJson(),
  Directory? zachranaSyaiDir,
}) async {
  final d = db ?? _dbZDi;
  await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    builder: (_) => ExportNeodeslanychDialog(
      key: const ValueKey('smazani-export-neodeslanych'),
      ulozeni: ulozeni,
      priprav: () async {
        // Bez databáze ⇒ dialog řekne „uložit nejde" (⛔ tiché nic).
        if (d == null) throw StateError('databaze neni k dispozici');
        final s = await seberNeodeslane(d);
        final casti = <PripravaExportu>[
          pripravExport(
            zaznamy: s.zaznamy,
            zdroj: await zdrojVTelefonu(),
            nepreneseno: s.nepreneseno,
          ),
        ];
        final k = await nactiKarantenu(d);
        for (final g in skupinyKaranteny(k)) {
          casti.add(pripravExport(zaznamy: g.zaznamy, zdroj: g.zdroj));
        }
        return pripojZachranuSyai(
          spojPripravyExportu(casti),
          zachranaSyaiKExportu(dir: zachranaSyaiDir),
        );
      },
    ),
  );
}

// ─── ⭐ RUN8 B2: úklid po smazání účtu (majitel 5. 11. 2026 „B2 a“) ───────

/// Co po smazání účtu zůstalo v telefonu a NENÍ na žádném serveru:
/// karanténa (záznamy z jiného serveru) a soubory odložené fronty Syai
/// (`zachrana_*`, i nečitelné). (RUN2B-1, K-RUN3-4, K-RUN-3)
/// ⭐ DK11: [karantena] `null` = počet NEVÍME (čtení selhalo) ⇒ dialog to
/// řekne a ⛔ netváří se, že nic nezbylo.
@immutable
class ZbytekPoSmazaniUctu {
  const ZbytekPoSmazaniUctu({
    this.karantena,
    this.zachranaCitelna = const <String>[],
    this.zachranaNecitelna = const <String>[],
  });

  final int? karantena;
  final List<String> zachranaCitelna;
  final List<String> zachranaNecitelna;

  List<String> get zachranaVse => <String>[
        ...zachranaCitelna,
        ...zachranaNecitelna,
      ];

  bool get nicNezbylo => karantena == 0 && zachranaVse.isEmpty;
}

/// Načte [ZbytekPoSmazaniUctu]. Nehází.
Future<ZbytekPoSmazaniUctu> nactiZbytekPoSmazaniUctu({
  AppDatabase? db,
  Directory? zachranaSyaiDir,
}) async {
  final d = db ?? _dbZDi;
  // Bez databáze (není zaregistrovaná) karanténa existovat nemůže ⇒ 0;
  // `null` (nevíme) jen když čtení existující databáze selže.
  int? karantena = d == null ? 0 : null;
  if (d != null) {
    try {
      karantena = (await nactiKarantenu(d)).pocet;
    } catch (e) {
      debugPrint('[PoSmazaniUctu] karantena nejde precist: $e');
    }
  }
  final dir = zachranaSyaiDir ?? SyaiNastaveni.slozkaZnama;
  var citelna = const <String>[];
  var necitelna = const <String>[];
  if (dir != null) {
    try {
      final vse = SyaiNastaveni.seznamZachranySync(dir);
      final spatne = SyaiNastaveni.nactiZachranuSNecitelnymi(dir).necitelne;
      citelna = [for (final j in vse) if (!spatne.contains(j)) j];
      necitelna = [for (final j in vse) if (spatne.contains(j)) j];
    } catch (e) {
      debugPrint('[PoSmazaniUctu] fronta Syai nejde precist: $e');
    }
  }
  return ZbytekPoSmazaniUctu(
    karantena: karantena,
    zachranaCitelna: citelna,
    zachranaNecitelna: necitelna,
  );
}

/// ⭐ RUN8 B2 (majitel 5. 11. 2026 „B2 a“): PO smazání účtu nabídne, co
/// s daty, která zůstala jen v telefonu: „Uložit kopii“ (existující export
/// do souboru — nic nemaže, vrátí se sem), „Nechat v telefonu“ (jako dřív),
/// „Smazat…“ ⇒ potvrzení ⇒ smaže karanténu a VŠECHNY soubory `zachrana_*`
/// (i nečitelné — dialog řekne, kolik jich nejde uložit). ⛔ Nikdy bez
/// ptaní (DK11). Vrací `true`, když se mazalo.
Future<bool> nabidnoutUklidPoSmazaniUctu(
  BuildContext context, {
  AppDatabase? db,
  Directory? zachranaSyaiDir,
  UlozeniSouboruJson ulozeni = const KanalUlozeniSouboruJson(),
}) async {
  final d = db ?? _dbZDi;
  final dir = zachranaSyaiDir ?? SyaiNastaveni.slozkaZnama;
  while (true) {
    final z = await nactiZbytekPoSmazaniUctu(db: d, zachranaSyaiDir: dir);
    if (z.nicNezbylo || !context.mounted) return false;
    final l10n = AppLocalizations.of(context)!;
    final casti = <String>[
      if (z.karantena == null)
        l10n.poSmazaniKarantenaNevime
      else if (z.karantena! > 0)
        l10n.poSmazaniKarantena(z.karantena!),
      if (z.zachranaVse.isNotEmpty) l10n.poSmazaniSyai(z.zachranaVse.length),
      if (z.zachranaNecitelna.isNotEmpty)
        l10n.poSmazaniSyaiNecitelne(z.zachranaNecitelna.length),
    ];
    final volba = await showDialog<String>(
      context: context,
      barrierDismissible: false,
      builder: (ctx) => AlertDialog(
        key: const ValueKey('po-smazani-zbytek'),
        icon: const Icon(Icons.save_alt),
        title: Text(l10n.poSmazaniZbytekTitulek),
        content: Text(l10n.poSmazaniZbytekText(casti.join('; '))),
        actions: [
          TextButton(
            key: const ValueKey('po-smazani-nechat'),
            onPressed: () => Navigator.pop(ctx, 'nechat'),
            child: Text(l10n.poSmazaniNechat),
          ),
          TextButton(
            key: const ValueKey('po-smazani-smazat'),
            onPressed: () => Navigator.pop(ctx, 'smazat'),
            style: TextButton.styleFrom(
              foregroundColor: Theme.of(ctx).colorScheme.error,
            ),
            child: Text(l10n.poSmazaniSmazat),
          ),
          FilledButton(
            key: const ValueKey('po-smazani-ulozit'),
            onPressed: () => Navigator.pop(ctx, 'ulozit'),
            child: Text(l10n.poSmazaniUlozit),
          ),
        ],
      ),
    );
    if (!context.mounted) return false;
    if (volba == 'ulozit') {
      // Jen ULOŽIT (živé neodeslané už nejsou + karanténa + fronta Syai).
      await ulozitNeodeslanePredSmazanimUctu(
        context,
        db: d,
        ulozeni: ulozeni,
        zachranaSyaiDir: dir,
      );
      continue;
    }
    if (volba != 'smazat') return false;
    final potvrzeno = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (ctx) => AlertDialog(
        key: const ValueKey('po-smazani-potvrzeni'),
        icon: Icon(
          Icons.delete_forever,
          color: Theme.of(ctx).colorScheme.error,
        ),
        title: Text(l10n.poSmazaniPotvrzeniTitulek),
        content: Text(l10n.poSmazaniPotvrzeniText),
        actions: [
          TextButton(
            key: const ValueKey('po-smazani-potvrzeni-zpet'),
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.cancel),
          ),
          FilledButton(
            key: const ValueKey('po-smazani-potvrzeni-smazat'),
            onPressed: () => Navigator.pop(ctx, true),
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(ctx).colorScheme.error,
              foregroundColor: Theme.of(ctx).colorScheme.onError,
            ),
            child: Text(l10n.poSmazaniPotvrdit),
          ),
        ],
      ),
    );
    if (!context.mounted) return false;
    if (potvrzeno != true) continue;
    var nesmazano = 0;
    if (d != null) {
      try {
        await d.smazZKaranteny();
      } catch (e) {
        debugPrint('[PoSmazaniUctu] karantenu nejde smazat: $e');
        nesmazano++;
      }
    }
    if (dir != null) {
      nesmazano += SyaiNastaveni.smazZachranu(dir, z.zachranaVse);
    }
    if (context.mounted) {
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(
        SnackBar(
          content: Text(
            nesmazano == 0
                ? l10n.poSmazaniHotovo
                : l10n.poSmazaniNejdeSmazat(nesmazano),
          ),
        ),
      );
    }
    return true;
  }
}

// ─── Pruh karantény (DK11 — dokud se nerozhodne) ─────────────────────────

/// ⭐ §3.7 c3 bod 4–5: karanténa nikdy nezmizí potichu. Pruh ukazuje počet
/// podle druhu, u dávek větu „IOB je nemusí obsahovat" (jen text, ⛔
/// výpočet) a cesty: přenést (jen první účet po změně), uložit, zahodit.
class KarantenaPruh extends StatefulWidget {
  const KarantenaPruh({super.key, this.db, this.nactiProTest});

  final AppDatabase? db;

  /// Jen pro testy (MD-5): náhrada čtení karantény (`null` = z [db]).
  @visibleForTesting
  final Future<KarantenaSouhrn> Function()? nactiProTest;

  @override
  State<KarantenaPruh> createState() => _KarantenaPruhState();
}

class _KarantenaPruhState extends State<KarantenaPruh> {
  KarantenaSouhrn _k = KarantenaSouhrn.prazdna;
  String? _klicUctu;

  /// ⭐ D-4 (a) (28. 10. 2026): karanténu nejde přečíst ⇒ pruh řekne
  /// „nevíme" (pravidlo O-6 „karanténa nikdy nezmizí potichu").
  bool _chybaCteni = false;

  /// ⭐ MD-5 (29. 10. 2026): první čtení trvá déle než
  /// [kLimitNacitaniKaranteny] (3 s, jako karta dávky) ⇒ „nevíme"
  /// (⛔ mlčet bez konce). Přijde-li výsledek později, nahradí to.
  Timer? _limit;
  bool _nacteno = false;

  AppDatabase? get _db => widget.db ?? _dbZDi;

  @override
  void initState() {
    super.initState();
    if (widget.nactiProTest != null || _db != null) {
      _limit = Timer(kLimitNacitaniKaranteny, () {
        if (!mounted || _nacteno) return;
        debugPrint('[Neodeslane] pruh karanteny se cte prilis dlouho');
        setState(() => _chybaCteni = true);
      });
    }
    unawaited(_nacti());
  }

  @override
  void dispose() {
    _limit?.cancel();
    super.dispose();
  }

  Future<void> _nacti() async {
    final test = widget.nactiProTest;
    final d = _db;
    if (test == null && d == null) return;
    try {
      final k = test != null ? await test() : await nactiKarantenu(d!);
      final id = test != null ? null : await ulozeneIdUctu();
      final server = ServerConfig.origin;
      _nacteno = true;
      _limit?.cancel();
      if (!mounted) return;
      setState(() {
        _k = k;
        _chybaCteni = false;
        _klicUctu =
            server == null || id == null ? null : klicUctu(server, id);
      });
    } catch (e) {
      debugPrint('[Neodeslane] pruh karanteny: $e');
      _nacteno = true;
      _limit?.cancel();
      // DK11 / O-6: ⛔ zmizet potichu ⇒ „nevíme".
      if (mounted) setState(() => _chybaCteni = true);
    }
  }

  Future<void> _zahodit() async {
    final d = _db;
    if (d == null) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (_) => ZahoditNeodeslaneDialog(pocet: _k.podleDruhu),
    );
    if (ok != true) return;
    final n = await d.smazZKaranteny(idcka: [for (final r in _k.radky) r.id]);
    debugPrint('[Neodeslane] karantena zahozena: $n zaznamu');
    if (!mounted) return;
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
      SnackBar(
        content: Text(AppLocalizations.of(context)!.vs2KarantenaZahozeno),
      ),
    );
    await _nacti();
  }

  Future<void> _ulozit() async {
    await showExportKaranteny(context, db: _db);
    await _nacti();
  }

  Future<void> _prenest() async {
    await nabidnoutPrenosKaranteny(context, db: _db);
    await _nacti();
  }

  @override
  Widget build(BuildContext context) {
    if (_chybaCteni) {
      final l10n = AppLocalizations.of(context)!;
      final error = Theme.of(context).colorScheme.error;
      return Card(
        key: const ValueKey('karantena-pruh-nevime'),
        margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        color: error.withValues(alpha: 0.08),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Text(l10n.vzkKarantenaPruhNevime),
        ),
      );
    }
    if (_k.jePrazdna) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final error = theme.colorScheme.error;
    return Card(
      key: const ValueKey('karantena-pruh'),
      margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      color: error.withValues(alpha: 0.08),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.vs2KarantenaPruh(_k.podleDruhu.popisCs()),
              style: theme.textTheme.bodyMedium
                  ?.copyWith(fontWeight: FontWeight.w600),
            ),
            if (_k.davky > 0) ...[
              const SizedBox(height: 6),
              Text(
                l10n.vs2KarantenaPruhDavky(_k.davky),
                key: const ValueKey('karantena-pruh-davky'),
                style: TextStyle(color: error),
              ),
            ],
            Wrap(
              spacing: 8,
              children: [
                if (_k.lzePrenest(_klicUctu))
                  TextButton(
                    key: const ValueKey('karantena-pruh-prenest'),
                    onPressed: _prenest,
                    child: Text(l10n.vs2KarantenaPrenest),
                  ),
                TextButton(
                  key: const ValueKey('karantena-pruh-ulozit'),
                  onPressed: _ulozit,
                  child: Text(l10n.vs2ExportTlacitko),
                ),
                TextButton(
                  key: const ValueKey('karantena-pruh-zahodit'),
                  onPressed: _zahodit,
                  style: TextButton.styleFrom(foregroundColor: error),
                  child: Text(l10n.vsZahoditTlacitko),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
