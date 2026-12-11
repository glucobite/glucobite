// ════════════════════════════════════════════════════════════════════════
// T2-C / T1-34 (29. 9. 2026) — Katalog → ⋮ → „Import z AI" (+ export)
//
// 🗣️ Majitel: „…příprava takového souboru by probíhala třeba skrze AI mimo
// aplikaci -> naše aplikace bude mít předpřipravený ‚prompt'… fotky už ať si
// každý doplní sám." Rozhodnutí: náhled se zaškrtávátky + žluté varování,
// duplicity přeskočit a ukázat v souhrnu (ruční zaškrtnutí = doplnit prázdná
// pole), položky nesou značku „z importu", i export do stejného JSON.
//
// Tok: soubor / schránka ⇒ LOKÁLNÍ validace (stejná pravidla jako server,
// jen JSON — ⛔ nic se nespouští) ⇒ NÁHLED ⇒ `dry_run` na serveru ⇒ import ⇒
// SOUHRN po položkách (DK11 — každá položka souboru má řádek) ⇒ sync stáhne
// nová jídla do telefonu.
// ⛔ Offline import nejde (hláška). ⛔ Telefon sám nic nezapisuje ⇒ „napůl"
//    nic nezůstane; import dělá server, telefon si výsledek jen stáhne.
// ⚠️ Sacharidy z importu vstupují do návrhu dávky jako každé katalogové ⇒
//    náhled je povinný krok (nejde ho přeskočit).
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/nutrition/nutrition_values.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/meal_catalog_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/json_file_picker.dart';

/// Asset vzorového souboru (kopie `docs/tester1/katalog-vzor.json`).
const String kVzorKataloguAsset = 'assets/katalog/katalog-vzor.json';

/// Jídla v telefonu pro kontrolu duplicit.
typedef JidlaVTelefonu = ({List<String> vsechna, List<String> bezServeru});

Future<JidlaVTelefonu> _jidlaZDb() async {
  final jidla = await getIt<AppDatabase>().mealDao.getAll();
  return (
    vsechna: [for (final j in jidla) j.name],
    bezServeru: [
      for (final j in jidla)
        if (j.serverId == null) j.name,
    ],
  );
}

bool _jeOnlineVychozi() => getIt.isRegistered<ConnectivityService>()
    ? getIt<ConnectivityService>().isOnline
    : true;

MealCatalogApiClient _apiVychozi() =>
    MealCatalogApiClient(dio: getIt<ApiClient>().dio);

// ─── texty důvodů a stavů (sdílí náhled i souhrn) ─────────────────────────

/// Text důvodu odmítnutí / přeskočení podle kódu. Neznámý kód ⇒ text ze
/// serveru, jinak obecný.
String textDuvodu(
  AppLocalizations l10n,
  String? kod, {
  String? pole,
  String? zeServeru,
}) {
  final p = pole ?? '?';
  switch (kod) {
    case 'item_invalid':
      return l10n.t2cReasonItemInvalid;
    case 'unknown_field':
      return l10n.t2cReasonUnknownField(p);
    case 'missing_field':
      return l10n.t2cReasonMissingField(p);
    case 'name_invalid':
      return l10n.t2cReasonNameInvalid;
    case 'name_length':
      return l10n.t2cReasonNameLength;
    case 'name_forbidden_chars':
      return l10n.t2cReasonNameForbidden;
    case 'unit_invalid':
      return l10n.t2cReasonUnit;
    case 'number_invalid':
      return l10n.t2cReasonNumber(p);
    case 'out_of_range':
      return l10n.t2cReasonRange(p);
    case 'exceeds_portion_grams':
      return l10n.t2cReasonExceeds(p);
    case 'macros_exceed_portion':
      return l10n.t2cReasonMacrosExceed;
    case 'portion_grams_mismatch':
      return l10n.t2cReasonGramsMismatch;
    case 'duplicate_in_file':
      return l10n.t2cReasonDupFile(p);
    case 'duplicate_existing':
      return l10n.t2cReasonDupExisting;
    case 'duplicate_unsynced':
      return l10n.t2cReasonDupUnsynced;
    case 'nothing_to_fill':
      return l10n.t2cReasonNothingToFill;
    case 'fill_portion_mismatch':
      return l10n.t2cReasonFillPortion;
    case 'carbs_over_user_limit':
      return l10n.t2cReasonCarbsLimit;
  }
  return zeServeru ?? l10n.t2cReasonGeneric;
}

/// Text chyby celého souboru / požadavku.
String textChybySouboru(AppLocalizations l10n, ChybaSouboruKatalogu e) {
  switch (e.kod) {
    case 'json_invalid':
      return l10n.t2cFileErrJson;
    case 'unknown_field':
      return l10n.t2cFileErrUnknownField(e.detail ?? '?');
    case 'version_unsupported':
      return l10n.t2cFileErrVersion;
    case 'too_many_items':
      return l10n.t2cFileErrTooMany(e.detail ?? '?');
    case 'payload_too_large':
      return l10n.t2cFileErrTooLarge;
    case 'rate_limited':
      return l10n.t2cFileErrRateLimited;
    case 'server_old':
      return l10n.t2cFileErrServerOld;
    case 'offline':
      return l10n.t2cImportOfflineError;
    case 'server_error':
    case 'server_invalid':
      return l10n.t2cFileErrServer;
    case 'not_json_file':
      return l10n.t2cImportNotJson;
    // ⭐ U15 / B9 B: víc bloků kódu = celá konverzace.
    case 'multiple_code_blocks':
      return l10n.u15ImportMultipleBlocks;
  }
  return l10n.t2cFileErrFormat;
}

String _textVarovani(AppLocalizations l10n, String kod) => switch (kod) {
      'makra_nad_gramy' => l10n.t2cWarnMacrosOverGrams,
      'sacharidy_skoro_cela_porce' => l10n.t2cWarnCarbsNearlyAll,
      'kcal_nesedi' => l10n.t2cWarnKcalMismatch,
      'ks_bez_gramu' => l10n.t2cWarnNoGrams,
      'chybi_sacharidy' => l10n.t2cWarnNoCarbs,
      'odhad_ai' => l10n.t2cWarnAiEstimate, // U4-K (11. 10. 2026)
      'zdroj_ai' => l10n.t2cWarnAiSource, // U5-2 (12. 10. 2026)
      _ => kod,
    };

/// Hodnoty položky na jeden řádek („1 ks (43 g) · S 24,5 g · 125 kcal …").
String _popisPolozky(AppLocalizations l10n, PolozkaKatalogu p) {
  final casti = <String>[
    '${cisloVyzivy(p.porce)} ${p.jednotka}'
        '${p.gramyPorce != null ? ' (${cisloVyzivy(p.gramyPorce!)} g)' : ''}',
    p.sacharidy != null
        ? l10n.t2cCarbsShort(cisloVyzivy(p.sacharidy!))
        : l10n.t2cCarbsShort('?'),
    if (p.kcal != null) l10n.t2cKcalShort(cisloVyzivy(p.kcal!)),
    if (p.bilkoviny != null) l10n.t2cProteinShort(cisloVyzivy(p.bilkoviny!)),
    if (p.tuky != null) l10n.t2cFatShort(cisloVyzivy(p.tuky!)),
    if (p.vlaknina != null) l10n.t2cFiberShort(cisloVyzivy(p.vlaknina!)),
  ];
  return casti.join(' · ');
}

// ─── export (⋮ → „Exportovat katalog") ───────────────────────────────────

/// ⭐ T2-C (T1-34): `GET /meals/export` ⇒ soubor
/// `glucobite-katalog-YYYY-MM-DD.json` ⇒ systémové sdílení.
Future<void> exportovatKatalog(
  BuildContext context, {
  MealCatalogApiClient? api,
  bool? online,
}) async {
  final l10n = AppLocalizations.of(context)!;
  final messenger = ScaffoldMessenger.of(context);
  if (!(online ?? _jeOnlineVychozi())) {
    messenger.showSnackBar(SnackBar(content: Text(l10n.t2cExportOffline)));
    return;
  }
  messenger.showSnackBar(
    SnackBar(
      content: Text(l10n.t2cExportRunning),
      duration: const Duration(seconds: 2),
    ),
  );
  try {
    final text = await (api ?? _apiVychozi()).exportovat();
    final dir = await getTemporaryDirectory();
    final soubor = File('${dir.path}/${nazevSouboruExportu(DateTime.now())}');
    await soubor.writeAsString(text);
    await Share.shareXFiles(
      [XFile(soubor.path, mimeType: 'application/json')],
      subject: l10n.t2cExportSubject,
    );
  } on ChybaSouboruKatalogu catch (e) {
    messenger.showSnackBar(
      SnackBar(content: Text(l10n.t2cExportError(textChybySouboru(l10n, e)))),
    );
  } catch (e) {
    messenger.showSnackBar(
      SnackBar(content: Text(l10n.t2cExportError('$e'))),
    );
  }
}

// ─── obrazovka importu ───────────────────────────────────────────────────

enum _Faze { uvod, nahled, prace, souhrn }

/// ⭐ U5-2: odkud jsou položky importu.
enum ZdrojImportu {
  /// Soubor / schránka (i JSON vložený z ChatGPT ručně, U4-K — ten nese
  /// „(odhad)" v názvu) ⇒ `source='import'`.
  soubor,

  /// Návrh AI asistenta v appce (U5-6/7) ⇒ `?source=ai`, varování
  /// `zdroj_ai`, duplicity jen přeskočit.
  ai,
}

class MealCatalogImportPage extends StatefulWidget {
  const MealCatalogImportPage({
    super.key,
    this.api,
    this.vyberSouboru,
    this.jidlaVTelefonu,
    this.jeOnline,
    this.poImportu,
    this.pocatecniDokument,
    this.zdroj = ZdrojImportu.soubor,
  });

  /// ⭐ U5-2: dokument (obálka v1) k rovnou zobrazenému náhledu — bez úvodu.
  /// `null` = dnešní chování (úvod, výběr souboru / schránka).
  final Object? pocatecniDokument;

  /// ⭐ U5-2: původ položek (výchozí soubor = dnešní chování).
  final ZdrojImportu zdroj;

  /// Testy: náhrady závislostí (výchozí = GetIt / kanál / Drift).
  final MealCatalogApiClient? api;
  final VyberSouboruJson? vyberSouboru;
  final Future<JidlaVTelefonu> Function()? jidlaVTelefonu;
  final bool Function()? jeOnline;

  /// Po úspěšném importu (výchozí: spustit sync ⇒ nová jídla do telefonu).
  final Future<void> Function()? poImportu;

  @override
  State<MealCatalogImportPage> createState() => _MealCatalogImportPageState();
}

class _MealCatalogImportPageState extends State<MealCatalogImportPage> {
  _Faze _faze = _Faze.uvod;
  List<RadekNahledu> _radky = const [];
  final Set<int> _vybrane = <int>{};
  List<VysledekPolozky> _souhrn = const [];
  String? _chyba;
  String? _textPrace;
  bool _nejisty = false;

  MealCatalogApiClient get _api => widget.api ?? _apiVychozi();
  bool get _online => (widget.jeOnline ?? _jeOnlineVychozi)();
  bool get _zAi => widget.zdroj == ZdrojImportu.ai;
  String get _zdrojProServer => _zAi ? kZdrojImportuAi : kZdrojImportu;

  @override
  void initState() {
    super.initState();
    final dokument = widget.pocatecniDokument;
    if (dokument != null) {
      // Lokalizace je dostupná až po prvním snímku.
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) unawaited(_zpracovat(() => dokument));
      });
    }
  }

  void _snack(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _kopirovatPrompt() async {
    final l10n = AppLocalizations.of(context)!;
    await Clipboard.setData(const ClipboardData(text: kPromptProAi));
    _snack(l10n.t2cImportPromptCopied);
  }

  Future<void> _sdiletVzor() async {
    final l10n = AppLocalizations.of(context)!;
    try {
      final text = await rootBundle.loadString(kVzorKataloguAsset);
      final dir = await getTemporaryDirectory();
      final soubor = File('${dir.path}/glucobite-katalog-vzor.json');
      await soubor.writeAsString(text);
      await Share.shareXFiles(
        [XFile(soubor.path, mimeType: 'application/json')],
        subject: l10n.t2cSampleSubject,
      );
    } catch (e) {
      _snack(l10n.t2cExportError('$e'));
    }
  }

  Future<void> _vybratSoubor() async {
    final l10n = AppLocalizations.of(context)!;
    final VybranySoubor? soubor;
    try {
      soubor = await (widget.vyberSouboru ?? const KanalVyberSouboruJson())
          .vybrat();
    } on ChybaVyberuSouboru catch (e) {
      _snack(
        switch (e.kod) {
          'unavailable' => l10n.t2cImportPickerUnavailable,
          'too_large' => l10n.t2cFileErrTooLarge,
          _ => l10n.t2cImportReadError,
        },
      );
      return;
    }
    if (soubor == null || !mounted) return; // zrušeno
    if (!jeJsonSoubor(soubor.nazev)) {
      setState(() => _chyba = l10n.t2cImportNotJson);
      return;
    }
    final bajty = soubor.bajty;
    await _zpracovat(() => nacistJson(bajty));
  }

  Future<void> _vlozitZeSchranky() async {
    final l10n = AppLocalizations.of(context)!;
    final data = await Clipboard.getData(Clipboard.kTextPlain);
    final text = data?.text;
    if (!mounted) return;
    if (text == null || text.trim().isEmpty) {
      _snack(l10n.t2cImportClipboardEmpty);
      return;
    }
    await _zpracovat(() => nacistJsonText(text));
  }

  /// Načtení + lokální validace ⇒ náhled (nebo chyba celého souboru).
  Future<void> _zpracovat(Object? Function() nacist) async {
    final l10n = AppLocalizations.of(context)!;
    try {
      final doc = nacist();
      final jidla = await (widget.jidlaVTelefonu ?? _jidlaZDb)();
      final radky = sestavitNahled(
        doc,
        existujiciNazvy: jidla.vsechna,
        nesynchronizovaneNazvy: jidla.bezServeru,
        zdrojAi: _zAi, // U5-2
      );
      if (!mounted) return;
      setState(() {
        _radky = radky;
        _vybrane
          ..clear()
          ..addAll([
            for (final r in radky)
              if (r.vychoziVybrano) r.index,
          ]);
        _chyba = null;
        _faze = _Faze.nahled;
      });
    } on ChybaSouboruKatalogu catch (e) {
      if (!mounted) return;
      setState(() => _chyba = textChybySouboru(l10n, e));
    }
  }

  /// Import vybraných: nejdřív `dry_run` (kontrola serverem), pak ostře.
  Future<void> _importovat() async {
    final l10n = AppLocalizations.of(context)!;
    if (!_online) {
      _snack(l10n.t2cImportOfflineError);
      return;
    }
    final poz = pozadavekImportu(_radky, _vybrane);
    if (poz.puvodniIndexy.isEmpty) return;

    setState(() {
      _faze = _Faze.prace;
      _textPrace = l10n.t2cImportChecking;
    });

    // 1) Kontrola serverem (nic se nezapíše).
    final VysledekImportu kontrola;
    try {
      kontrola = await _api.importovat(
        poz.soubor,
        dryRun: true,
        doplnit: poz.doplnit,
        zdroj: _zdrojProServer, // U5-2
      );
    } on ChybaSouboruKatalogu catch (e) {
      if (!mounted) return;
      setState(() => _faze = _Faze.nahled);
      _snack(textChybySouboru(l10n, e));
      return;
    }
    if (!mounted) return;

    final nepujde = kontrola.polozky
        .where((v) => v.stav != 'created' && v.stav != 'filled')
        .toList();
    final pujde = kontrola.polozky.length - nepujde.length;
    if (pujde == 0) {
      // Nic by se nezapsalo ⇒ souhrn z kontroly (⛔ žádný zápis).
      setState(() {
        _souhrn = souhrnImportu(
          radky: _radky,
          puvodniIndexy: poz.puvodniIndexy,
          zeServeru: kontrola.polozky,
        );
        _nejisty = false;
        _faze = _Faze.souhrn;
      });
      _snack(l10n.t2cServerNothing);
      return;
    }
    if (nepujde.isNotEmpty) {
      // ⭐ Kontrola doběhla ⇒ točící se kolečko pryč DŘÍV, než se zeptáme.
      // Do 30. 9. zůstávalo za dialogem „Kontroluji…", i když appka už jen
      // čekala na člověka (a `pumpAndSettle` v testu se nikdy neustálil).
      setState(() => _faze = _Faze.nahled);
      final pokracovat = await _potvrditPoKontrole(nepujde);
      if (!mounted) return;
      if (pokracovat != true) return;
    }

    // 2) Import naostro — stejné položky; co server odmítne, ukáže souhrn.
    setState(() {
      _faze = _Faze.prace;
      _textPrace = l10n.t2cImportRunning;
    });
    try {
      final vysledek = await _api.importovat(
        poz.soubor,
        dryRun: false,
        doplnit: poz.doplnit,
        zdroj: _zdrojProServer, // U5-2
      );
      if (!mounted) return;
      setState(() {
        _souhrn = souhrnImportu(
          radky: _radky,
          puvodniIndexy: poz.puvodniIndexy,
          zeServeru: vysledek.polozky,
        );
        _nejisty = false;
        _faze = _Faze.souhrn;
      });
      // Nová jídla do telefonu (pull katalogu) — na pozadí.
      unawaited(
        (widget.poImportu ?? _syncPoImportu)().catchError(
          (Object e) => debugPrint('[T2-C import] sync: $e'),
        ),
      );
    } on ChybaSouboruKatalogu catch (e) {
      if (!mounted) return;
      if (e.kod == 'offline' || e.kod == 'server_error') {
        // ❔ Požadavek odešel, odpověď ne ⇒ NEVÍME, jestli proběhl.
        setState(() {
          _souhrn = const [];
          _nejisty = true;
          _faze = _Faze.souhrn;
        });
        unawaited(
          (widget.poImportu ?? _syncPoImportu)().catchError(
            (Object e) => debugPrint('[T2-C import] sync: $e'),
          ),
        );
      } else {
        setState(() => _faze = _Faze.nahled);
        _snack(textChybySouboru(l10n, e));
      }
    }
  }

  static Future<void> _syncPoImportu() async {
    if (!getIt.isRegistered<SyncService>()) return;
    await getIt<SyncService>().sync();
  }

  Future<bool?> _potvrditPoKontrole(List<VysledekPolozky> nepujde) {
    final l10n = AppLocalizations.of(context)!;
    return showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('t2c_kontrola_serverem'),
        title: Text(l10n.t2cServerCheckTitle),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(l10n.t2cServerCheckBody('${nepujde.length}')),
              const SizedBox(height: 8),
              for (final v in nepujde)
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text(
                    '• ${v.nazev ?? '#${v.index + 1}'}: '
                    '${textDuvodu(l10n, v.kodDuvodu, pole: v.pole, zeServeru: v.duvod)}',
                    style: const TextStyle(fontSize: 13),
                  ),
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.t2cPreviewCancel),
          ),
          FilledButton(
            key: const Key('t2c_kontrola_pokracovat'),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(l10n.t2cServerCheckContinue),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return PopScope(
      // Během práce se serverem se neodchází (výsledek by se ztratil).
      canPop: _faze != _Faze.prace,
      child: Scaffold(
        appBar: AppBar(
          title: Text(
            _faze == _Faze.nahled
                ? l10n.t2cPreviewTitle
                : _faze == _Faze.souhrn
                    ? l10n.t2cSummaryTitle
                    : l10n.t2cImportTitle,
          ),
        ),
        body: SafeArea(
          child: switch (_faze) {
            _Faze.uvod => _uvod(l10n),
            _Faze.nahled => _nahled(l10n),
            _Faze.prace => _prace(),
            _Faze.souhrn => _souhrnView(l10n),
          },
        ),
      ),
    );
  }

  Widget _uvod(AppLocalizations l10n) {
    // ⭐ U5-7: návrh AI nemá úvod se souborem — buď se právě zpracovává,
    // nebo neprošel (DK11: řekneme proč) a cesta vede zpět k asistentovi.
    if (_zAi) {
      return ListView(
        key: const Key('u5_import_ai_uvod'),
        padding: const EdgeInsets.all(16),
        children: [
          if (_chyba == null)
            const Center(child: CircularProgressIndicator())
          else ...[
            Text(
              _chyba!,
              key: const Key('t2c_chyba_souboru'),
              style: DT.font(fontSize: 13.5, color: context.gb.bad),
            ),
            const SizedBox(height: 16),
            OutlinedButton(
              onPressed: () => Navigator.pop(context),
              child: Text(l10n.t2cPreviewCancel),
            ),
          ],
        ],
      );
    }
    return ListView(
      key: const Key('t2c_import_uvod'),
      padding: const EdgeInsets.all(16),
      children: [
        Text(l10n.t2cImportIntro, style: DT.font(color: context.gb.text, fontSize: 14)),
        const SizedBox(height: 12),
        Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: context.gb.warn.withValues(alpha: 0.12),
            borderRadius: BorderRadius.circular(DT.rCard),
            border: Border.all(color: context.gb.warn.withValues(alpha: 0.5)),
          ),
          child: Text(l10n.t2cImportWarning, style: DT.font(color: context.gb.text, fontSize: 13)),
        ),
        const SizedBox(height: 20),
        FilledButton.icon(
          key: const Key('t2c_kopirovat_prompt'),
          onPressed: _kopirovatPrompt,
          icon: const Icon(Icons.copy),
          label: Text(l10n.t2cImportCopyPrompt),
        ),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          key: const Key('t2c_sdilet_vzor'),
          onPressed: _sdiletVzor,
          icon: const Icon(Icons.share),
          label: Text(l10n.t2cImportShareSample),
        ),
        const Divider(height: 32),
        FilledButton.icon(
          key: const Key('t2c_vybrat_soubor'),
          onPressed: _vybratSoubor,
          icon: const Icon(Icons.file_open),
          label: Text(l10n.t2cImportPickFile),
        ),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          key: const Key('t2c_vlozit_schranka'),
          onPressed: _vlozitZeSchranky,
          icon: const Icon(Icons.content_paste),
          label: Text(l10n.t2cImportPaste),
        ),
        if (_chyba != null) ...[
          const SizedBox(height: 16),
          Text(
            _chyba!,
            key: const Key('t2c_chyba_souboru'),
            style: DT.font(fontSize: 13.5, color: context.gb.bad),
          ),
        ],
      ],
    );
  }

  Widget _nahled(AppLocalizations l10n) {
    final vybrano = _radky
        .where((r) => r.lzeVybrat && _vybrane.contains(r.index))
        .length;
    return Column(
      key: const Key('t2c_import_nahled'),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                l10n.t2cPreviewCounts('${_radky.length}', '$vybrano'),
                key: const Key('t2c_nahled_pocty'),
                style: DT.font(color: context.gb.text, fontSize: 13.5, fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 4),
              Text(
                l10n.t2cImportWarning,
                style: DT.font(fontSize: 12, color: context.gb.text2),
              ),
              // ⭐ U5-2: návrh AI asistenta — výrazný pruh nad seznamem.
              if (_zAi) ...[
                const SizedBox(height: 8),
                Container(
                  key: const Key('u5_nahled_ai_pruh'),
                  width: double.infinity,
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: context.gb.warn.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(DT.rCard),
                    border: Border.all(color: context.gb.warn.withValues(alpha: 0.5)),
                  ),
                  child: Text(
                    l10n.u5PreviewAiBanner,
                    style: DT.font(color: context.gb.text, fontSize: 13, fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ],
          ),
        ),
        Expanded(
          child: ListView.builder(
            itemCount: _radky.length,
            itemBuilder: (_, i) => _radekNahledu(l10n, _radky[i]),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: Row(
            children: [
              TextButton(
                key: const Key('t2c_nahled_zrusit'),
                // ⭐ U5-7: z návrhu AI „Zrušit" = zpět do konverzace
                // s asistentem (nic se nezapsalo), ne na úvod souboru.
                onPressed: () => _zAi
                    ? Navigator.pop(context)
                    : setState(() => _faze = _Faze.uvod),
                child: Text(l10n.t2cPreviewCancel),
              ),
              const Spacer(),
              FilledButton(
                key: const Key('t2c_importovat'),
                onPressed: vybrano == 0 ? null : _importovat,
                // ⭐ U5-7 (návrh §3.3 e): u návrhu AI „Uložit do katalogu".
                child: Text(
                  _zAi
                      ? l10n.u5SaveToCatalogButton('$vybrano')
                      : l10n.t2cPreviewImportButton('$vybrano'),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _radekNahledu(AppLocalizations l10n, RadekNahledu r) {
    // ⛔ Název se ukazuje VÝHRADNĚ jako prostý text (Text), nikdy HTML.
    final nazev = r.nazevZeSouboru ?? '#${r.index + 1}';
    final p = r.polozka;
    final podrobnosti = <Widget>[
      if (p != null)
        Text(
          _popisPolozky(l10n, p),
          style: DT.font(fontSize: 12.5, color: context.gb.text2),
        ),
      if (r.stav == StavRadku.duplicita)
        Text(
          l10n.t2cPreviewDuplicate(r.existujiciNazev ?? nazev),
          key: Key('t2c_duplicita_${r.index}'),
          style: DT.font(fontSize: 12.5, color: context.gb.text2),
        ),
      if (r.stav == StavRadku.odmitnuta)
        Text(
          l10n.t2cPreviewRejected(
            textDuvodu(l10n, r.chyba?.kod, pole: r.chyba?.pole),
          ),
          key: Key('t2c_odmitnuto_${r.index}'),
          style: DT.font(fontSize: 12.5, color: context.gb.bad),
        ),
      for (final v in r.varovani)
        Padding(
          padding: const EdgeInsets.only(top: 2),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.warning_amber, size: 15, color: context.gb.warn),
              const SizedBox(width: 4),
              Expanded(
                child: Text(
                  _textVarovani(l10n, v),
                  key: Key('t2c_varovani_${r.index}_$v'),
                  style: DT.font(fontSize: 12, color: context.gb.warn),
                ),
              ),
            ],
          ),
        ),
    ];
    return CheckboxListTile(
      key: Key('t2c_radek_${r.index}'),
      value: r.lzeVybrat && _vybrane.contains(r.index),
      onChanged: r.lzeVybrat
          ? (v) => setState(() {
                if (v == true) {
                  _vybrane.add(r.index);
                } else {
                  _vybrane.remove(r.index);
                }
              })
          : null,
      controlAffinity: ListTileControlAffinity.leading,
      title: Text(
        nazev,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: DT.font(color: context.gb.text, fontSize: 14.5, fontWeight: FontWeight.w600),
      ),
      subtitle: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: podrobnosti,
      ),
    );
  }

  Widget _prace() {
    return Center(
      key: const Key('t2c_import_prace'),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const CircularProgressIndicator(),
          const SizedBox(height: 12),
          Text(_textPrace ?? ''),
        ],
      ),
    );
  }

  Widget _souhrnView(AppLocalizations l10n) {
    if (_nejisty) {
      return ListView(
        key: const Key('t2c_import_nejisty'),
        padding: const EdgeInsets.all(16),
        children: [
          Text(l10n.t2cImportUncertain, style: DT.font(color: context.gb.text, fontSize: 14)),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: () => Navigator.pop(context),
            child: Text(l10n.t2cSummaryDone),
          ),
        ],
      );
    }
    final pocty = poctySouhrnu(_souhrn);
    return Column(
      key: const Key('t2c_import_souhrn'),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                l10n.t2cSummaryCounts(
                  '${pocty.vytvoreno}',
                  '${pocty.doplneno}',
                  '${pocty.preskoceno}',
                  '${pocty.odmitnuto}',
                ),
                key: const Key('t2c_souhrn_pocty'),
                style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w700),
              ),
              if (pocty.vytvoreno + pocty.doplneno > 0) ...[
                const SizedBox(height: 4),
                Text(
                  l10n.t2cSummarySyncNote,
                  style: DT.font(fontSize: 12.5, color: context.gb.text2),
                ),
              ],
            ],
          ),
        ),
        Expanded(
          child: ListView.builder(
            itemCount: _souhrn.length,
            itemBuilder: (_, i) => _radekSouhrnu(l10n, _souhrn[i]),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: SizedBox(
            width: double.infinity,
            child: FilledButton(
              key: const Key('t2c_souhrn_hotovo'),
              onPressed: () => Navigator.pop(context),
              child: Text(l10n.t2cSummaryDone),
            ),
          ),
        ),
      ],
    );
  }

  Widget _radekSouhrnu(AppLocalizations l10n, VysledekPolozky v) {
    final (IconData ikona, Color barva, String stav) = switch (v.stav) {
      'created' => (Icons.check_circle, context.gb.good, l10n.t2cStatusCreated),
      'filled' => (
          Icons.playlist_add_check,
          context.gb.good,
          l10n.t2cStatusFilled(v.doplnenaPole.join(', ')),
        ),
      'skipped_duplicate' => (Icons.skip_next, context.gb.text2, l10n.t2cStatusSkipped),
      'not_selected' => (
          Icons.remove_circle_outline,
          context.gb.text2,
          l10n.t2cStatusNotSelected,
        ),
      'unknown' => (Icons.help_outline, context.gb.warn, l10n.t2cStatusUnknown),
      _ => (Icons.block, context.gb.bad, l10n.t2cStatusRejected),
    };
    final duvod = v.stav == 'created' ||
            v.stav == 'filled' ||
            v.stav == 'not_selected' ||
            v.stav == 'unknown'
        ? null
        : textDuvodu(l10n, v.kodDuvodu, pole: v.pole, zeServeru: v.duvod);
    return ListTile(
      key: Key('t2c_souhrn_${v.index}'),
      dense: true,
      leading: Icon(ikona, color: barva),
      title: Text(
        v.nazev ?? '#${v.index + 1}',
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
      ),
      subtitle: Text(duvod == null ? stav : '$stav — $duvod'),
    );
  }
}
