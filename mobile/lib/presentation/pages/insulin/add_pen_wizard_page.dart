import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:get_it/get_it.dart';

import 'dart:async';

import 'package:mobile/presentation/utils/pero_texty.dart'; // N13
import 'package:mobile/core/drivers/insulin_pen_driver.dart'; // NFC-PEN-FIX 2026-07: InsulinDose typ
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/iob_timeline_service.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/pen_auto_prime_service.dart'; // 🩺 Balík P / O11
import 'package:mobile/core/services/pen_auto_prime_settings.dart'; // 🩺 Balík P / O11
import 'package:mobile/core/services/pen_unknown_dose_store.dart'; // 🩺 Balík P
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/pen_subtype_api_client.dart'; // M236b
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/pen_auto_prime_section.dart'; // O11
import 'package:mobile/presentation/pages/insulin/pen_color_selector.dart';
import 'package:mobile/presentation/pages/supplies/supply_stock_prompt.dart'; // ZÁSOBY v2
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/presentation/utils/pen_scan_helper.dart'
    show
        PenScanGate,
        importPenScanDoses, // M09 dedup (V2a-Z)
        penScanHaptic,
        undoAutoPrimeAndResync;

/// 💉 O11 (🗣️ majitel 29. 9. 2026, varianta A): pravidlo automatického
/// prostřiku zvolené v průvodci přidáním pera se uloží k peru a použije se
/// i na PRVNÍ načtení. ⛔ Vypnuté pravidlo = nic (výchozí stav). Nikdy
/// nevyhazuje. Vrací, co pravidlo označilo (pro „Vrátit celé načtení").
Future<List<AutoPrimeMarked>> applyAutoPrimeForFirstImport({
  required InsulinDoseDao dao,
  required UserSettingsService settings,
  required String penSerial,
  required PenAutoPrimeSettings rule,
  required List<InsulinDose> inserted,
}) async {
  if (!rule.enabled || penSerial.isEmpty || inserted.isEmpty) {
    return const <AutoPrimeMarked>[];
  }
  try {
    await settings.setPenAutoPrimeSettings(penSerial, rule);
    return await applyAutoPrimeAfterScan(
      dao: dao,
      settings: settings,
      inserted: inserted,
    );
  } catch (e) {
    debugPrint('[AddPenWizard] auto-prime error (ignored): $e');
    return const <AutoPrimeMarked>[];
  }
}

/// 💉 O11: „Vrátit" v průvodci vrací CELÉ načtení — všechna označení
/// prostřiku z prvního importu (záznamy se znovu počítají jako dávky).
/// Vrací počet vrácených záznamů. Nikdy nevyhazuje.
Future<int> undoWholeAutoPrimeImport(
  List<AutoPrimeMarked> marks, {
  required Future<bool> Function(AutoPrimeMarked mark) undo,
}) async {
  var n = 0;
  for (final m in marks) {
    try {
      if (await undo(m)) n++;
    } catch (e) {
      debugPrint('[AddPenWizard] Vrátit prostřik selhalo: $e');
    }
  }
  return n;
}

/// U3-3 / PA-5 (2026-10-08): proč je pod prahem nápověda. Ve stavu se drží
/// jen DŮVOD (ne přeložený text) — text se skládá až v `build`, takže po
/// přepnutí jazyka se nápověda přeloží taky.
enum AddPenThresholdHint { lowData, error }

/// Text nápovědy pod prahem podle [hint] (null = žádná nápověda).
String? addPenThresholdHintText(
  AppLocalizations l10n,
  AddPenThresholdHint? hint,
) =>
    switch (hint) {
      AddPenThresholdHint.lowData => l10n.addPenThresholdHintLowData,
      AddPenThresholdHint.error => l10n.addPenThresholdHintError,
      null => null,
    };

/// M115: 5-step wizard for adding a new NovoPen.
/// Steps: 1) Name, 2) Insulin type, 3) Color, 4) Cartridge & needle, 5) NFC scan
class AddPenWizardPage extends StatefulWidget {
  const AddPenWizardPage({
    super.key,
    this.initialPenId,
    this.initialDoses,
    this.initialModelRaw,
  });

  /// 🩺 Balík P: model, jak ho pero nahlásilo při předchozím skenu (seed).
  final String? initialModelRaw;

  /// NFC-PEN-FIX 2026-07: předvyplněný serial pera z právě naskenovaného,
  /// ale neznámého pera (route z [showPenScanSheet]). Když je nastaven,
  /// uloží se rovnou jako penId (bez „manual-…") a krok 5 už znovu neskenuje.
  final String? initialPenId;

  /// NFC-PEN-FIX 2026-07: dávky přečtené během předchozího skenu neznámého
  /// pera. Když nejsou null, krok 5 je naimportuje se SPRÁVNÝM typem inzulínu
  /// vybraným v kroku 2 (místo dalšího NFC skenu), takže žádná dávka
  /// nezůstane nesprávně označená jako rapid.
  final List<InsulinDose>? initialDoses;

  @override
  State<AddPenWizardPage> createState() => _AddPenWizardPageState();
}

class _AddPenWizardPageState extends State<AddPenWizardPage> {
  final _nameController = TextEditingController(text: 'NovoPen 6');
  int _currentStep = 0;
  String _insulinType = '';
  String? _insulinSubtype; // Sprint 6 FIX-1: rapid insulin subtype
  String _penColor = 'blue';
  bool _scanning = false;
  bool _scanDone = false;
  int _newDoses = 0;
  int _duplicates = 0;
  String? _scanError;
  String? _scannedPenId;
  bool _finishing = false; // M259b: Guard against double-tap → dialog loop

  // 🩺 Balík P: model pera (NovoPen 6 × Echo Plus). null = nevybráno (jako
  // dřív); sken ho doplní (Echo Plus pozná podle půljednotek).
  String? _penModel;
  String? _modelRaw;
  // 🩺 Balík P: dávky neznámé velikosti z tohoto skenu (DK11 — uloží se jako
  // „doplň" a ukážou se v seznamu per / u návrhu dávky).
  int _unknownCount = 0;
  // 🩺 Balík P: průvodce drží driver, ať jde čtení při odchodu zrušit.
  NovoPen6NfcDriver? _driver;
  bool _transferring = false;
  // 💉 O11 (🗣️ majitel 29. 9., A): automatický prostřik nabídnout už tady —
  // ⛔ výchozí VYPNUTO; zapnutý platí i pro první načtení.
  PenAutoPrimeSettings _autoPrime = PenAutoPrimeSettings.off;
  List<AutoPrimeMarked> _autoPrimes = const <AutoPrimeMarked>[];
  bool _autoPrimesUndone = false;
  bool _autoPrimeUndoing = false;

  // W9 (2026-06-18): náplň + jehla rovnou ve wizardu přidání pera.
  bool _cartridgeTracking = true; // hlídat zbývající inzulín (default ON)
  final _cartridgeFullController = TextEditingController(text: '300');
  // W9 (2026-06-18): aktuálně zbývá (U) — default = plná náplň (předpoklad
  // nové plné náplně, dokud uživatel nezmění).
  final _cartridgeRemainingController = TextEditingController(text: '300');
  // W9 (2026-06-18): práh upozornění (U) — lze vyplnit přes „Doporučit".
  final _lowThresholdController = TextEditingController(text: '50');
  // U3-3 / PA-5: důvod hintu pod prahem; text až v build (přepnutí jazyka).
  AddPenThresholdHint? _thresholdHint;
  bool _recommendingThreshold = false; // guard proti dvojímu klepnutí
  bool _needleTracking = false; // hlídat výměnu jehly (default OFF)
  final _needleMaxController = TextEditingController(text: '4');

  @override
  void initState() {
    super.initState();
    // NFC-PEN-FIX 2026-07: když průvodce otevřel scan-dose flow s naskenovaným
    // (ale neznámým) serialem, předvyplň ho, ať se pero uloží pod svým reálným
    // serialem (ne „manual-…") a naimportované dávky sedí na pen_serial.
    _scannedPenId = widget.initialPenId;
    _modelRaw = widget.initialModelRaw;
    _penModel = NovoPen6NfcDriver.detectModel(
      rawModel: widget.initialModelRaw,
      units: [for (final d in widget.initialDoses ?? const <InsulinDose>[]) d.amount],
    );
  }

  String _insulinNameForDose(String insulinType, String penName) {
    if (insulinType == 'rapid') return penName;
    if (insulinType == 'long') return 'Baz\u00E1ln\u00ED';
    return 'Sm\u00ED\u0161en\u00FD';
  }

  @override
  void dispose() {
    // 🩺 Balík P (incident kap. 3.3): odchod z průvodce během čtení ⇒ zrušit
    // i nativní čtení (dřív zůstalo „nabité" ⇒ ALREADY_SCANNING). Běžící
    // přenos nativní strana korektně ukončí (RLRQ).
    if (_scanning) unawaited(_driver?.cancelScan());
    _nameController.dispose();
    _cartridgeFullController.dispose();
    _cartridgeRemainingController.dispose();
    _lowThresholdController.dispose();
    _needleMaxController.dispose();
    super.dispose();
  }

  bool get _canGoNext {
    switch (_currentStep) {
      case 0:
        return _nameController.text.trim().isNotEmpty;
      case 1:
        if (_insulinType.isEmpty) return false;
        // Sprint 6 FIX-1: For rapid insulin, subtype must also be selected
        if (_insulinType == 'rapid' && _insulinSubtype == null) return false;
        return true;
      case 2:
        return _penColor.isNotEmpty;
      case 3:
        // W9: náplň/jehla. Když je hlídání zapnuté, vyžaduj platná čísla.
        if (_cartridgeTracking) {
          final full = double.tryParse(
            _cartridgeFullController.text.replaceAll(',', '.'),
          );
          if (full == null || full <= 0) return false;
          // W9: aktuálně zbývá — musí být kladné číslo a ≤ plný objem.
          final remaining = double.tryParse(
            _cartridgeRemainingController.text.replaceAll(',', '.'),
          );
          if (remaining == null || remaining <= 0 || remaining > full) {
            return false;
          }
          // W9: práh — validuj jen když je vyplněn (prázdné neblokuj).
          final thresholdText =
              _lowThresholdController.text.replaceAll(',', '.').trim();
          if (thresholdText.isNotEmpty) {
            final threshold = double.tryParse(thresholdText);
            if (threshold == null || threshold < 0) return false;
          }
        }
        if (_needleTracking) {
          final mx = int.tryParse(_needleMaxController.text);
          if (mx == null || mx <= 0) return false;
        }
        return true;
      case 4:
        return true; // Can always skip scan
      default:
        return false;
    }
  }

  void _next() {
    if (_currentStep < 4) {
      setState(() => _currentStep++);
    }
  }

  void _back() {
    if (_currentStep > 0) {
      setState(() => _currentStep--);
    }
  }

  Future<void> _startScan() async {
    // 🩺 Balík P: ⛔ nikdy dvě čtení souběžně a mezi čteními pauza.
    if (!PenScanGate.tryBegin()) {
      final l10n = AppLocalizations.of(context)!;
      final wait = PenScanGate.remainingPause();
      setState(() {
        _scanDone = true;
        _scanError = wait > Duration.zero
            ? l10n.penReadWaitBeforeNext((wait.inMilliseconds + 999) ~/ 1000)
            : l10n.penReadAlreadyRunning;
      });
      return;
    }
    setState(() {
      _scanning = true;
      _scanDone = false;
      _scanError = null;
      _newDoses = 0;
      _duplicates = 0;
      _unknownCount = 0;
      _transferring = false;
    });

    try {
      final driver = _driver ??= NovoPen6NfcDriver(
        settingsService: GetIt.instance<UserSettingsService>(),
        logSource: 'wizard',
      );
      List<InsulinDose> doses;
      try {
        doses = await driver.readDoses(
          onTransferStarted: () {
            if (mounted) setState(() => _transferring = true);
          },
        );
      } finally {
        PenScanGate.end();
      }
      final scan = driver.lastScanResult;

      if (!mounted) return;

      final unknown = scan?.error == null
          ? (scan?.unknownSizeDoses ?? const <PenUnknownRecord>[])
          : const <PenUnknownRecord>[];
      if (scan != null && scan.error == null) {
        _modelRaw = scan.model ?? _modelRaw;
        final detected = NovoPen6NfcDriver.detectModel(
          rawModel: scan.model,
          units: doses.map((d) => d.amount),
        );
        if (detected == PenModel.echoPlus || _penModel == null) {
          _penModel = detected ?? _penModel;
        }
      }
      // 🩺 Balík P (DK11): záznamy „bez velikosti" ⇒ úkol „doplň".
      if (unknown.isNotEmpty) {
        await PenUnknownDoseStore().addFromScan([
          for (final u in unknown)
            (penSerial: u.penSerial, timestamp: u.timestamp),
        ]);
        if (!mounted) return;
      }

      if (scan != null && scan.error == null && doses.isNotEmpty) {
        _scannedPenId = scan.penId;
        // NFC-PEN-FIX 2026-07: import sdílený s předvyplněnou (seed) cestou,
        // pořád se stampuje typem z kroku 2 — chování živého skenu beze změny.
        final (newCount, dupCount) = await _importDosesWithSelectedType(doses);
        if (!mounted) return;
        unawaited(penScanHaptic(success: true)); // T1-20
        setState(() {
          _scanning = false;
          _transferring = false;
          _scanDone = true;
          _newDoses = newCount;
          _duplicates = dupCount;
          _unknownCount = unknown.length;
        });
      } else if (scan != null && scan.penId != null && scan.error == null) {
        _scannedPenId = scan.penId;
        unawaited(penScanHaptic(success: true)); // T1-20
        setState(() {
          _scanning = false;
          _transferring = false;
          _scanDone = true;
          _newDoses = 0;
          _duplicates = 0;
          _unknownCount = unknown.length;
        });
      } else {
        final l10n = AppLocalizations.of(context)!;
        unawaited(penScanHaptic(success: false)); // T1-20
        setState(() {
          _scanning = false;
          _transferring = false;
          _scanDone = true;
          // 🟡 RUN5-NAL N13: chybějící / vypnuté NFC česky s radou.
          _scanError = scan?.errorCode == 'PEN_ENDED'
              ? l10n.penReadPenEnded
              : textChybyNfcPera(
                    l10n,
                    scan?.errorCode,
                    zprava: scan?.error,
                  ) ??
                  scan?.error ??
                  'Pero nenalezeno';
        });
      }
    } on PlatformException catch (e) {
      if (mounted) {
        setState(() {
          _scanning = false;
          _transferring = false;
          _scanDone = true;
          _scanError = textChybyNfcPera(
                AppLocalizations.of(context)!,
                e.code,
                zprava: e.message,
              ) ??
              e.message ??
              'Chyba NFC';
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _scanning = false;
          _transferring = false;
          _scanDone = true;
          _scanError = 'Chyba: $e';
        });
      }
    }
  }

  /// NFC-PEN-FIX 2026-07: import už naskenovaných dávek neznámého pera (bez
  /// dalšího NFC skenu). Volá se z kroku 5, když průvodce dostal
  /// [AddPenWizardPage.initialDoses] z [showPenScanSheet]. Dávky se uloží se
  /// SPRÁVNÝM typem inzulínu vybraným v kroku 2 — tím se opraví původní bug,
  /// kdy neznámé pero importovalo dávky natvrdo jako rapid.
  Future<void> _importSeededDoses() async {
    final seeded = widget.initialDoses;
    if (seeded == null || seeded.isEmpty) return;
    setState(() {
      _scanning = true;
      _scanDone = false;
      _scanError = null;
      _newDoses = 0;
      _duplicates = 0;
    });
    try {
      final (newCount, dupCount) = await _importDosesWithSelectedType(seeded);
      if (!mounted) return;
      setState(() {
        _scanning = false;
        _scanDone = true;
        _newDoses = newCount;
        _duplicates = dupCount;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _scanning = false;
          _scanDone = true;
          _scanError = 'Chyba: $e';
        });
      }
    }
  }

  /// NFC-PEN-FIX 2026-07: sdílená importní smyčka pro živý sken i seed cestu.
  /// Vloží nové dávky (dedup přes idempotencyKey) se stampem typu z kroku 2,
  /// spustí sync + plný IOB přepočet a odečte z náplně. Vrací (newCount,
  /// dupCount). Chování živého skenu je zachované — jen vytaženo do metody.
  Future<(int, int)> _importDosesWithSelectedType(
    List<InsulinDose> doses,
  ) async {
    // M115: Save doses with insulin type from step 2
    final dao = GetIt.instance<InsulinDoseDao>();
    final insulinName =
        _insulinNameForDose(_insulinType, _nameController.text.trim());
    final typedDoses = [
      for (final dose in doses)
        InsulinDose(
          amount: dose.amount,
          insulinType: _insulinType,
          insulinName: insulinName,
          insulinSubtype: _insulinType == 'rapid' ? _insulinSubtype : null,
          timestamp: dose.timestamp,
          source: dose.source,
          penSerial: dose.penSerial,
          idempotencyKey: dose.idempotencyKey,
          note: dose.note,
        ),
    ];

    // ⭐ M09 (Q7 B / K2-6; V2a-Z podle V2a-M1 „Předat"): stejný dedup jako
    // běžný sken pera — [importPenScanDoses] páruje i záznam z dřívějšího
    // skenu, jehož čas přeskočil hranici minuty (dřív jen přesný klíč ⇒
    // dávka se uložila podruhé). Záznamy TÉHOŽ skenu se mezi sebou nikdy
    // neslučují; stop po 5 duplicitách za sebou (M115/M16) zůstává.
    final imported = await importPenScanDoses(
      dao: dao,
      doses: typedDoses,
      userId: GetIt.instance<AccountScope>().userId, // P-01
    );
    final newCount = imported.newCount;
    final dupCount = imported.dupCount;

    // 💉 O11 (🗣️ majitel 29. 9., A): pravidlo prostřiku zapnuté v průvodci se
    // použije i na TOTO první načtení. ⛔ Před syncem (dávky odejdou rovnou
    // s `is_prime`). Výchozí stav = vypnuto ⇒ nic se neděje (jako dřív).
    final serialForRule = _scannedPenId;
    if (_autoPrime.enabled &&
        serialForRule != null &&
        serialForRule.isNotEmpty &&
        imported.inserted.isNotEmpty) {
      final marks = await applyAutoPrimeForFirstImport(
        dao: dao,
        settings: GetIt.instance<UserSettingsService>(),
        penSerial: serialForRule,
        rule: _autoPrime,
        inserted: imported.inserted,
      );
      if (mounted) {
        setState(() {
          _autoPrimes = marks;
          _autoPrimesUndone = false;
        });
      }
    }
    // I11: nově vložené dávky pro odečet z náplně (po výměně).
    final newCartridgeDoses = <({double amount, DateTime timestamp})>[
      for (final dose in imported.inserted)
        (amount: dose.amount, timestamp: dose.timestamp),
    ];

    // M149b: Sync + FULL IOB recalculation (covers all history)
    if (newCount > 0) {
      unawaited(
        GetIt.instance<SyncService>().sync().then(
              (_) {},
              onError: (e) => debugPrint('[AddPenWizard] Sync error: $e'),
            ),
      );
      // Full recalculation — may cover months of history
      unawaited(
        IOBTimelineService(
          dio: GetIt.instance<ApiClient>().dio,
        ).triggerFullRecalculation().then(
              (_) {},
              onError: (e) => debugPrint('[AddPenWizard] IOB full error: $e'),
            ),
      );
    }

    // I11: odečet z náplně pera za NOVĚ importované dávky (jen po
    // poslední výměně). Vyhodnoť práh docházejícího inzulínu.
    final penSerial = _scannedPenId;
    if (penSerial != null &&
        penSerial.isNotEmpty &&
        newCartridgeDoses.isNotEmpty) {
      var deductOk = true;
      try {
        final result = await GetIt.instance<InsulinCartridgeService>()
            .onNfcDosesImported(
          penSerial: penSerial,
          doses: newCartridgeDoses,
        );
        // AUD7-013 (2026-08): `debtSettled == false` = odečet se NEPROVEDL
        // (pero se nenašlo) — dřív to `null` nešlo odlišit od „nebylo co
        // odečítat" a watermark se posunul, jako by se odečetlo.
        deductOk = result.debtSettled;
        final updated = result.pen;
        if (updated != null) {
          final reminder = GetIt.instance<InsulinCartridgeReminderService>();
          await reminder.evaluateAfterDose(updated);
          // I15: vyhodnoť i limit jehly.
          await reminder.evaluateNeedleAfterDose(updated);
        }
      } catch (e) {
        deductOk = false;
        debugPrint('[AddPenWizard] Cartridge deduct error: $e');
      }
      // AUD7-013 (audit Codex #7): watermark = „naimportováno I odečteno až
      // sem". Nastav ho po ÚSPĚŠNÉM odečtu, ať pozdější inkrementální sken v
      // pen_scan_helper tyhle (už odečtené) dávky NEODEČTE ZNOVU — pen_scan
      // odečítá dávky s ts > watermark, takže bez tohohle (watermark by zůstal
      // 0) by je odečetl podruhé (dvojitý odečet). Při CHYBĚ odečtu watermark
      // nenastavuj → sken je pak (správně) odečte při dalším čtení.
      if (deductOk) {
        try {
          final maxMs = newCartridgeDoses
              .map((d) => d.timestamp.millisecondsSinceEpoch)
              .reduce((a, b) => a > b ? a : b);
          await GetIt.instance<UserSettingsService>()
              .setPenDoseWatermark(penSerial, maxMs);
        } catch (e) {
          debugPrint('[AddPenWizard] watermark update error: $e');
        }
      }
    }

    return (newCount, dupCount);
  }

  /// ZÁSOBY v2: modal „Naskladnit do zásob" pro právě přidané pero. Typ
  /// inzulínu bereme z kroku 2 (uživatel ho vybral): rapid/long napřímo, mixed
  /// → null (server fallbackne na celkový avg TDD). [unitsPerItem] = plná náplň
  /// pera (IU/pero). Nikdy nevyhazuje ven (own try/catch ve volajícím).
  Future<void> _offerStockForPen(double unitsPerItem) async {
    final type = _insulinType == 'rapid'
        ? 'rapid'
        : _insulinType == 'long'
            ? 'long'
            // mixed / neurčeno → zkus odhadnout typ z názvu (Fiasp→rapid,
            // Tresiba→long). Když ani to nevyjde, nech null (server fallback).
            : guessInsulinTypeFromName(
                _insulinSubtype ?? _nameController.text,
              );
    await showSupplyStockPrompt(
      context,
      kind: 'insulin',
      insulinType: type,
      suggestedLabel: _suggestedInsulinLabel(),
      unitsPerItem: unitsPerItem,
    );
  }

  /// Návrh štítku zásoby dle typu/subtypu (Fiasp, NovoRapid…) — hezčí než název
  /// pera („NovoPen 6"), který identifikuje pero, ne inzulín.
  String _suggestedInsulinLabel() {
    if (_insulinType == 'rapid') {
      switch (_insulinSubtype) {
        case 'fiasp':
          return 'Fiasp';
        case 'novorapid':
          return 'NovoRapid';
        case 'humalog':
          return 'Humalog';
        case 'apidra':
          return 'Apidra';
      }
      final n = _nameController.text.trim();
      return n.isNotEmpty ? n : 'Rychlý inzulín';
    }
    if (_insulinType == 'long') return 'Bazální inzulín';
    return _nameController.text.trim();
  }

  Future<void> _finish({bool skippedScan = false}) async {
    // Sprint 9 FIX-2: bulletproof finish. 5× reported, 5× "fixed".
    // Guarantees:
    //   * Navigator.pop runs unless addPenConfig throws — the backend
    //     subtype upsert has its own try/catch and cannot block pop.
    //   * `_finishing` is reset in finally, never in catch, so a silent
    //     exception can never leave the flag stuck at true.
    //   * Each step logs, so production logcat shows exactly where a
    //     failure occurs.
    debugPrint(
        '[AddPenWizard] _finish START (skippedScan=$skippedScan, finishing=$_finishing)',);
    if (_finishing) {
      debugPrint('[AddPenWizard] _finish ABORT — already in progress');
      return;
    }
    _finishing = true;

    final navigator = Navigator.of(context); // capture before any awaits
    final messenger = ScaffoldMessenger.of(context);
    final l10n = AppLocalizations.of(context)!;

    try {
      final name = _nameController.text.trim();
      final penId =
          _scannedPenId ?? 'manual-${DateTime.now().millisecondsSinceEpoch}';
      debugPrint('[AddPenWizard] _finish name="$name" penId=$penId '
          'type=$_insulinType subtype=$_insulinSubtype color=$_penColor');

      final settings = GetIt.instance<UserSettingsService>();
      debugPrint('[AddPenWizard] addPenConfig START');
      // W9: náplň + jehla z kroku 4. Náplň nemusí být nová/plná — uživatel
      // může zadat aktuálně zbývající množství.
      final cartridgeFull = double.tryParse(
            _cartridgeFullController.text.replaceAll(',', '.'),
          ) ??
          300.0;
      // W9: aktuálně zbývá — default = plný objem; ořízni na <0; full>.
      final cartridgeRemaining = (double.tryParse(
                _cartridgeRemainingController.text.replaceAll(',', '.'),
              ) ??
              cartridgeFull)
          .clamp(0.0, cartridgeFull)
          .toDouble();
      // W9: práh upozornění — prázdné/neplatné → default 50 U.
      final lowThreshold = double.tryParse(
            _lowThresholdController.text.replaceAll(',', '.').trim(),
          ) ??
          50.0;
      final needleMax = int.tryParse(_needleMaxController.text) ?? 4;
      await settings.addPenConfig(
        PenConfig(
          penId: penId,
          name: name,
          insulinType: _insulinType,
          color: _penColor,
          // Sprint 6 FIX-1: pass subtype for IOB model (only for rapid)
          insulinSubtype: _insulinType == 'rapid' ? _insulinSubtype : null,
          // W9: náplň — plný objem, aktuálně zbývá (může < full) a práh.
          trackingEnabled: _cartridgeTracking,
          cartridgeFullU: _cartridgeTracking ? cartridgeFull : null,
          cartridgeRemainingU: _cartridgeTracking ? cartridgeRemaining : null,
          lowThresholdU: _cartridgeTracking ? lowThreshold : null,
          cartridgeChangedAt: _cartridgeTracking ? DateTime.now() : null,
          // W9: jehla.
          needleTrackingEnabled: _needleTracking,
          needleMaxInjections: _needleTracking ? needleMax : null,
          needleChangedAt: _needleTracking ? DateTime.now() : null,
          // 🩺 Balík P: model pera (bez migrace; null = nevybráno).
          model: _penModel,
          modelRaw: _modelRaw,
        ),
      );
      debugPrint('[AddPenWizard] addPenConfig OK');
      // 💉 O11: pravidlo prostřiku zvolené v průvodci (výchozí vypnuto).
      if (_autoPrime.enabled) {
        try {
          await settings.setPenAutoPrimeSettings(penId, _autoPrime);
        } catch (e) {
          debugPrint('[AddPenWizard] auto-prime settings error (ignored): $e');
        }
      }

      // ZÁSOBY v2: nabídni naskladnit inzulín do zásob (volitelné). Pero je už
      // uloženo lokálně (výše) → i když uživatel sheet zavře, pero zůstává
      // přidané. Sheet je user-driven (uživatel ho ovládá) — žádný TICHÝ síťový
      // await před popem, takže bulletproof-finish zůstává zachován: pop se
      // provede hned po zavření sheetu. Typ inzulínu se předává z kroku 2.
      if (mounted) {
        try {
          await _offerStockForPen(cartridgeFull);
        } catch (e) {
          debugPrint('[AddPenWizard] stock offer error (ignored): $e');
        }
      }

      // AUDIT-FIX 2026-06 v6 (E14): zavři wizard HNED po lokálním uložení.
      // Pero je tím přidané (PenConfig vč. subtypu je uloženo lokálně), takže
      // backend upsert subtypu pustíme na pozadí (unawaited). Dřív `await` na
      // síť běžel PŘED popem → při pomalém/nedostupném backendu se wizard
      // nezavřel a „OK nešlo odsouhlasit".
      debugPrint('[AddPenWizard] Navigator.pop(true)');
      navigator.pop(true); // true = pen added

      // Backend subtype upsert — fire-and-forget pro IOB výpočet na serveru.
      if (_insulinType == 'rapid' &&
          _insulinSubtype != null &&
          _insulinSubtype != 'other') {
        debugPrint('[AddPenWizard] upsertSubtype START (background)');
        unawaited(
          PenSubtypeApiClient(dio: GetIt.instance<ApiClient>().dio)
              .upsertSubtype(
                insulinName: _insulinNameForDose(_insulinType, name),
                insulinSubtype: _insulinSubtype!,
              )
              .then(
                (_) => debugPrint('[AddPenWizard] upsertSubtype OK'),
                onError: (e) => debugPrint(
                    '[AddPenWizard] upsertSubtype error (ignored): $e',),
              ),
        );
      }
    } catch (e, st) {
      debugPrint('[AddPenWizard] _finish ERROR: $e');
      debugPrint('[AddPenWizard] $st');
      if (mounted) {
        messenger.showSnackBar(
          SnackBar(
              content: Text(l10n.addPenSaveError('$e')),),
        );
      }
    } finally {
      _finishing = false; // Sprint 9 FIX-2: ALWAYS reset in finally
      debugPrint('[AddPenWizard] _finish END (finishing reset to false)');
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.addPenWizardTitle),
        leading: IconButton(
          icon: const Icon(Icons.close),
          onPressed: () => Navigator.pop(context, false),
        ),
      ),
      body: Column(
        children: [
          // Step indicator
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 8),
            child: Row(
              children: List.generate(5, (i) {
                final isActive = i == _currentStep;
                final isDone = i < _currentStep;
                return Expanded(
                  child: Container(
                    margin: const EdgeInsets.symmetric(horizontal: 2),
                    height: 4,
                    decoration: BoxDecoration(
                      color: isDone
                          ? theme.colorScheme.primary
                          : (isActive
                              ? theme.colorScheme.primary.withValues(alpha: 0.5)
                              : theme.colorScheme.surfaceContainerHighest),
                      borderRadius: BorderRadius.circular(2),
                    ),
                  ),
                );
              }),
            ),
          ),
          // Step content — Sprint 7 FIX-1: scrollable so subtype list fits
          Expanded(
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 200),
              child: SingleChildScrollView(
                key: ValueKey('step-scroll-$_currentStep'),
                padding: const EdgeInsets.fromLTRB(24, 24, 24, 100),
                child: _buildStep(l10n, theme),
              ),
            ),
          ),
          // M116: Navigation buttons with SafeArea for Android nav bar
          Padding(
            padding: EdgeInsets.fromLTRB(
              24,
              0,
              24,
              MediaQuery.of(context).padding.bottom + 16,
            ),
            child: _buildNavButtons(l10n),
          ),
        ],
      ),
    );
  }

  Widget _buildStep(AppLocalizations l10n, ThemeData theme) {
    switch (_currentStep) {
      case 0:
        return _buildNameStep(l10n, theme);
      case 1:
        return _buildTypeStep(l10n, theme);
      case 2:
        return _buildColorStep(l10n, theme);
      case 3:
        return _buildCartridgeNeedleStep(l10n, theme);
      case 4:
        return _buildScanStep(l10n, theme);
      default:
        return const SizedBox.shrink();
    }
  }

  // ─── Step 1: Name ──────────────────────────────────────────────

  Widget _buildNameStep(AppLocalizations l10n, ThemeData theme) {
    return Column(
      key: const ValueKey('step-name'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Icon(Icons.edit, size: 48, color: theme.colorScheme.primary),
        const SizedBox(height: 16),
        Text(
          l10n.addPenStepName,
          style: theme.textTheme.titleMedium,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 24),
        TextField(
          controller: _nameController,
          maxLength: 50,
          decoration: InputDecoration(
            labelText: l10n.settingsPenConfigName,
            hintText: 'NovoPen 6',
            border: const OutlineInputBorder(),
            prefixIcon: const Icon(Icons.medication),
          ),
          onChanged: (_) => setState(() {}),
        ),
        // 🩺 Balík P / O9: model pera (NovoPen 6 × Echo Plus). Nepovinné —
        // bez volby se chová jako dřív; sken Echo Plus pozná i sám.
        const SizedBox(height: 8),
        Text(l10n.penReadModelLabel, style: theme.textTheme.labelLarge),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          children: [
            for (final m in const [PenModel.novoPen6, PenModel.echoPlus])
              ChoiceChip(
                key: ValueKey<String>('add_pen_model_$m'),
                label: Text(PenModel.displayName(m)),
                selected: _penModel == m,
                onSelected: (on) => setState(() {
                  _penModel = on ? m : null;
                  // Jméno předvyplněné „NovoPen 6" přepiš podle modelu.
                  final name = _nameController.text.trim();
                  if (on &&
                      (name == PenModel.displayName(PenModel.novoPen6) ||
                          name == PenModel.displayName(PenModel.echoPlus))) {
                    _nameController.text = PenModel.displayName(m);
                  }
                }),
              ),
          ],
        ),
        if (_penModel == PenModel.echoPlus) ...[
          const SizedBox(height: 12),
          _echoPlusWarning(l10n, theme),
        ],
      ],
    );
  }

  /// 🩺 Balík P: upozornění u Echo Plus (ověřená podpora jen NovoPen 6).
  Widget _echoPlusWarning(AppLocalizations l10n, ThemeData theme) => Card(
        key: const ValueKey<String>('add_pen_echo_plus_warning'),
        color: theme.colorScheme.tertiaryContainer,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                Icons.info_outline,
                color: theme.colorScheme.onTertiaryContainer,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  l10n.penReadEchoPlusWarning,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onTertiaryContainer,
                  ),
                ),
              ),
            ],
          ),
        ),
      );

  /// 💉 O11: „Vrátit celé načtení" — vrátí VŠECHNA označení prostřiku
  /// z prvního načtení (záznamy se znovu počítají jako dávky).
  Future<void> _undoAllAutoPrimes() async {
    if (_autoPrimeUndoing || _autoPrimes.isEmpty) return;
    setState(() => _autoPrimeUndoing = true);
    await undoWholeAutoPrimeImport(_autoPrimes, undo: undoAutoPrimeAndResync);
    if (!mounted) return;
    setState(() {
      _autoPrimeUndoing = false;
      _autoPrimesUndone = true;
    });
  }

  // ─── Step 2: Insulin type ──────────────────────────────────────

  Widget _buildTypeStep(AppLocalizations l10n, ThemeData theme) {
    return Column(
      key: const ValueKey('step-type'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          l10n.addPenStepType,
          style: theme.textTheme.titleMedium,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 24),
        _typeCard(
          theme,
          icon: Icons.flash_on,
          color: SemanticColors.pruvodcePeraRychly,
          title: l10n.settingsPenConfigTypeRapid,
          subtitle: 'Novorapid, Humalog, Fiasp...',
          value: 'rapid',
        ),
        const SizedBox(height: 12),
        _typeCard(
          theme,
          icon: Icons.nights_stay,
          color: SemanticColors.pruvodcePeraDlouhy,
          title: l10n.settingsPenConfigTypeLong,
          subtitle: 'Lantus, Levemir, Tresiba...',
          value: 'long',
        ),
        const SizedBox(height: 12),
        _typeCard(
          theme,
          icon: Icons.merge_type,
          color: SemanticColors.pruvodcePeraMix,
          title: l10n.addPenTypeMixed,
          subtitle: l10n.addPenTypeMixedDesc,
          value: 'mixed',
        ),
        // Sprint 6 FIX-1: Subtype selector for rapid insulin (inline, no popup)
        if (_insulinType == 'rapid') ...[
          const SizedBox(height: 24),
          const Divider(),
          const SizedBox(height: 12),
          Text(
            l10n.addPenRapidSubtypeTitle,
            style: theme.textTheme.titleSmall
                ?.copyWith(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 4),
          Text(
            l10n.addPenRapidSubtypeHint,
            style: TextStyle(fontSize: 12, color: context.gb.text3),
          ),
          const SizedBox(height: 12),
          _subtypeCard(
            theme,
            value: 'fiasp',
            title: 'Fiasp (faster aspart)',
            subtitle: l10n.addPenSubtypeFiaspDesc,
            icon: Icons.flash_on,
            color: SemanticColors.podtypFiasp,
          ),
          const SizedBox(height: 8),
          _subtypeCard(
            theme,
            value: 'novorapid',
            title: 'NovoRapid (aspart)',
            subtitle: l10n.addPenSubtypeStandardDesc,
            icon: Icons.medical_services,
            color: SemanticColors.podtypNovorapid,
          ),
          const SizedBox(height: 8),
          _subtypeCard(
            theme,
            value: 'humalog',
            title: 'Humalog (lispro)',
            subtitle: l10n.addPenSubtypeStandardDesc,
            icon: Icons.medical_services,
            color: SemanticColors.podtypHumalog,
          ),
          const SizedBox(height: 8),
          _subtypeCard(
            theme,
            value: 'apidra',
            title: 'Apidra (glulisine)',
            subtitle: l10n.addPenSubtypeStandardDesc,
            icon: Icons.medical_services,
            color: SemanticColors.podtypApidra,
          ),
          const SizedBox(height: 8),
          _subtypeCard(
            theme,
            value: 'other',
            title: l10n.addPenSubtypeOther,
            subtitle: l10n.addPenSubtypeOtherDesc,
            icon: Icons.help_outline,
            color: SemanticColors.podtypJiny,
          ),
        ],
      ],
    );
  }

  Widget _subtypeCard(
    ThemeData theme, {
    required String value,
    required String title,
    required String subtitle,
    required IconData icon,
    required Color color,
  }) {
    final selected = _insulinSubtype == value;
    return InkWell(
      onTap: () => setState(() => _insulinSubtype = value),
      borderRadius: BorderRadius.circular(8),
      child: Container(
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: selected ? color.withValues(alpha: 0.12) : null,
          border: Border.all(
            color: selected ? color : context.gb.border2,
            width: selected ? 2 : 1,
          ),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Row(
          children: [
            Icon(icon, color: color, size: 24),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title,
                      style: const TextStyle(
                          fontWeight: FontWeight.w600, fontSize: 14,),),
                  Text(subtitle,
                      style: TextStyle(
                        fontSize: 11,
                        // U3-4: barva z tématu (tmavý režim), ne natvrdo šedá.
                        color: theme.colorScheme.onSurfaceVariant,
                      ),),
                ],
              ),
            ),
            if (selected) Icon(Icons.check_circle, color: color, size: 20),
          ],
        ),
      ),
    );
  }

  Widget _typeCard(
    ThemeData theme, {
    required IconData icon,
    required Color color,
    required String title,
    required String subtitle,
    required String value,
  }) {
    final isSelected = _insulinType == value;
    return Card(
      elevation: isSelected ? 4 : 1,
      color: isSelected
          ? color.withValues(alpha: 0.12)
          : theme.colorScheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: isSelected ? BorderSide(color: color, width: 2) : BorderSide.none,
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => setState(() => _insulinType = value),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              Icon(icon, size: 36, color: color),
              const SizedBox(width: 16),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: theme.textTheme.titleSmall
                          ?.copyWith(fontWeight: FontWeight.bold),
                    ),
                    Text(
                      subtitle,
                      style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurface
                              .withValues(alpha: 0.6),),
                    ),
                  ],
                ),
              ),
              if (isSelected) Icon(Icons.check_circle, color: color),
            ],
          ),
        ),
      ),
    );
  }

  // ─── Step 3: Color ─────────────────────────────────────────────

  Widget _buildColorStep(AppLocalizations l10n, ThemeData theme) {
    return Column(
      key: const ValueKey('step-color'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          l10n.addPenStepColor,
          style: theme.textTheme.titleMedium,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 8),
        // Preview pen icon in selected color
        Icon(
          Icons.medication,
          size: 64,
          color: PenColorSelector.parseColor(_penColor, theme),
        ),
        const SizedBox(height: 16),
        PenColorSelector(
          selected: _penColor,
          onChanged: (v) => setState(() => _penColor = v),
        ),
      ],
    );
  }

  // ─── Step 4: Náplň & jehla (W9) ────────────────────────────────

  /// W9: vyplní práh upozornění doporučenou hodnotou ze spotřeby (typ z
  /// kroku 2 = [_insulinType]). 0/nedostupné → ponech 50 a ukaž hint.
  Future<void> _recommendThreshold() async {
    if (_recommendingThreshold) return;
    setState(() {
      _recommendingThreshold = true;
      _thresholdHint = null;
    });
    try {
      final rec = await GetIt.instance<InsulinCartridgeService>()
          .recommendThresholdU(_insulinType);
      if (!mounted) return;
      setState(() {
        if (rec > 0) {
          // Bez desetinné nuly, pokud je to celé číslo.
          _lowThresholdController.text =
              rec == rec.roundToDouble() ? rec.toStringAsFixed(0) : '$rec';
          _thresholdHint = null;
        } else {
          // Málo dat → nech default 50 a krátký hint.
          _thresholdHint = AddPenThresholdHint.lowData;
        }
      });
    } catch (e) {
      debugPrint('[AddPenWizard] recommendThreshold error: $e');
      if (!mounted) return;
      setState(() {
        _thresholdHint = AddPenThresholdHint.error;
      });
    } finally {
      if (mounted) {
        setState(() => _recommendingThreshold = false);
      } else {
        _recommendingThreshold = false;
      }
    }
  }

  Widget _buildCartridgeNeedleStep(AppLocalizations l10n, ThemeData theme) {
    return Column(
      key: const ValueKey('step-cartridge'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Icon(Icons.opacity, size: 48, color: theme.colorScheme.primary),
        const SizedBox(height: 12),
        Text(
          l10n.addPenCartridgeNeedleTitle,
          style: theme.textTheme.titleMedium,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 4),
        Text(
          l10n.addPenCartridgeNeedleSubtitle,
          style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
          ),
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 20),
        // Náplň ──────────────────────────────────────────────
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(l10n.addPenCartridgeTracking),
          subtitle: Text(l10n.addPenCartridgeTrackingDesc),
          value: _cartridgeTracking,
          onChanged: (v) => setState(() => _cartridgeTracking = v),
        ),
        if (_cartridgeTracking) ...[
          TextField(
            controller: _cartridgeFullController,
            keyboardType:
                const TextInputType.numberWithOptions(decimal: true),
            decoration: InputDecoration(
              labelText: l10n.addPenCartridgeFull,
              hintText: '300',
              helperText: l10n.addPenCartridgeFullHelper,
              border: const OutlineInputBorder(),
              prefixIcon: const Icon(Icons.water_drop_outlined),
            ),
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 12),
          // W9: aktuálně zbývá — default = plná náplň, lze snížit.
          TextField(
            controller: _cartridgeRemainingController,
            keyboardType:
                const TextInputType.numberWithOptions(decimal: true),
            decoration: InputDecoration(
              labelText: l10n.addPenCartridgeRemaining,
              hintText: '300',
              helperText: l10n.addPenCartridgeRemainingHelper,
              border: const OutlineInputBorder(),
              prefixIcon: const Icon(Icons.opacity_outlined),
            ),
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 12),
          // W9: práh upozornění + tlačítko „Doporučit".
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: TextField(
                  controller: _lowThresholdController,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(
                    labelText: l10n.addPenLowThreshold,
                    hintText: '50',
                    helperText: addPenThresholdHintText(l10n, _thresholdHint),
                    border: const OutlineInputBorder(),
                    prefixIcon: const Icon(Icons.notifications_outlined),
                  ),
                  onChanged: (_) => setState(() {
                    _thresholdHint = null;
                  }),
                ),
              ),
              const SizedBox(width: 8),
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: TextButton(
                  onPressed:
                      _recommendingThreshold ? null : _recommendThreshold,
                  child: Text(l10n.addPenRecommend),
                ),
              ),
            ],
          ),
        ],
        const Divider(height: 28),
        // Jehla ──────────────────────────────────────────────
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(l10n.addPenNeedleTracking),
          subtitle: Text(l10n.addPenNeedleTrackingDesc),
          value: _needleTracking,
          onChanged: (v) => setState(() => _needleTracking = v),
        ),
        if (_needleTracking)
          TextField(
            controller: _needleMaxController,
            keyboardType: TextInputType.number,
            decoration: InputDecoration(
              labelText: l10n.addPenNeedleMax,
              hintText: '4',
              border: const OutlineInputBorder(),
              prefixIcon: const Icon(Icons.colorize_outlined),
            ),
            onChanged: (_) => setState(() {}),
          ),
      ],
    );
  }

  // ─── Step 5: NFC Scan ──────────────────────────────────────────

  Widget _buildScanStep(AppLocalizations l10n, ThemeData theme) {
    // NFC-PEN-FIX 2026-07: když průvodce dostal už naskenované dávky
    // neznámého pera (seed z showPenScanSheet), krok 5 už znovu neskenuje —
    // jen je naimportuje se správným typem z kroku 2.
    final hasSeededDoses =
        (widget.initialDoses != null && widget.initialDoses!.isNotEmpty);
    return Column(
      key: const ValueKey('step-scan'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // 🩺 Balík P: Echo Plus — postup čtení.
        if (_penModel == PenModel.echoPlus) ...[
          _echoPlusWarning(l10n, theme),
          const SizedBox(height: 12),
        ],
        // 💉 O11: automatický prostřik rovnou v průvodci (⛔ výchozí vypnuto),
        // platí i pro první načtení. Jen před čtením / importem.
        if (!_scanning && !_scanDone) ...[
          PenAutoPrimeSection(
            value: _autoPrime,
            onChanged: (v) => setState(() => _autoPrime = v),
          ),
          if (_autoPrime.enabled)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Text(
                l10n.penReadAutoPrimeWizardHint,
                style: theme.textTheme.bodySmall,
              ),
            ),
        ],
        if (!_scanning && !_scanDone && hasSeededDoses) ...[
          Icon(Icons.download_done, size: 64, color: theme.colorScheme.primary),
          const SizedBox(height: 16),
          Text(
            l10n.addPenSeededDosesTitle,
            style: theme.textTheme.titleMedium,
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 8),
          Text(
            l10n.addPenSeededDosesDesc,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
            ),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 24),
          FilledButton.icon(
            onPressed: _importSeededDoses,
            icon: const Icon(Icons.save_alt),
            label: Text(l10n.addPenSaveSeededDoses(widget.initialDoses!.length)),
          ),
        ],
        if (!_scanning && !_scanDone && !hasSeededDoses) ...[
          Icon(Icons.nfc, size: 64, color: theme.colorScheme.primary),
          const SizedBox(height: 16),
          Text(
            l10n.addPenStepScan,
            style: theme.textTheme.titleMedium,
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 8),
          Text(
            l10n.nfcScanHoldPenExtended,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
            ),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 24),
          FilledButton.icon(
            onPressed: _startScan,
            icon: const Icon(Icons.nfc),
            label: Text(l10n.addPenStartScan),
          ),
        ],
        if (_scanning) ...[
          const SizedBox(height: 32),
          const Center(child: CircularProgressIndicator()),
          const SizedBox(height: 16),
          Text(
            // 🩺 Balík P: pero přiloženo ⇒ „držte, čtu".
            _transferring
                ? l10n.penReadTransferring
                : l10n.nfcScanHoldPenExtended,
            style: theme.textTheme.bodyLarge,
            textAlign: TextAlign.center,
          ),
        ],
        if (_scanDone && _scanError == null) ...[
          const Icon(Icons.check_circle, size: 64, color: SemanticColors.pruvodcePeraHotovo),
          const SizedBox(height: 16),
          Text(
            _newDoses > 0
                ? '${l10n.addPenScanDone} $_newDoses ${l10n.addPenNewDoses}'
                : l10n.addPenScanNoDoses,
            style: theme.textTheme.titleMedium,
            textAlign: TextAlign.center,
          ),
          if (_duplicates > 0)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                '($_duplicates ${l10n.addPenDuplicateSkipped})',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
                ),
                textAlign: TextAlign.center,
              ),
            ),
          // 🩺 Balík P (DK11): dávky bez velikosti — viditelně, doplnit jde
          // v seznamu per (Nastavení → Pera) a hlídá je návrh dávky.
          if (_unknownCount > 0)
            Card(
              key: const ValueKey<String>('add_pen_unknown_doses'),
              color: theme.colorScheme.tertiaryContainer,
              margin: const EdgeInsets.only(top: 12),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      l10n.penReadUnknownTitle(_unknownCount),
                      style: theme.textTheme.titleSmall,
                    ),
                    const SizedBox(height: 4),
                    Text(
                      l10n.penReadUnknownBody,
                      style: theme.textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ),
          // 💉 O11: co pravidlo označilo + „Vrátit celé načtení".
          if (_autoPrimes.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Column(
                children: [
                  Text(
                    _autoPrimesUndone
                        ? l10n.penReadAutoPrimeWizardUndone
                        : l10n.penReadAutoPrimeWizardMarked(_autoPrimes.length),
                    key: const ValueKey<String>('add_pen_auto_prime_result'),
                    style: theme.textTheme.bodyMedium,
                    textAlign: TextAlign.center,
                  ),
                  if (!_autoPrimesUndone)
                    TextButton(
                      key: const ValueKey<String>('add_pen_auto_prime_undo_all'),
                      onPressed: _autoPrimeUndoing ? null : _undoAllAutoPrimes,
                      child: Text(l10n.penReadAutoPrimeUndoAll),
                    ),
                ],
              ),
            ),
        ],
        if (_scanDone && _scanError != null) ...[
          Icon(Icons.error_outline, size: 64, color: theme.colorScheme.error),
          const SizedBox(height: 16),
          Text(
            _scanError!,
            style: theme.textTheme.bodyMedium
                ?.copyWith(color: theme.colorScheme.error),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 16),
          OutlinedButton(
            // NFC-PEN-FIX 2026-07: v seed režimu opakuj import, ne NFC sken.
            onPressed: hasSeededDoses ? _importSeededDoses : _startScan,
            child: Text(l10n.addPenRetryScan),
          ),
        ],
      ],
    );
  }

  // ─── Navigation buttons ────────────────────────────────────────

  Widget _buildNavButtons(AppLocalizations l10n) {
    return Row(
      children: [
        if (_currentStep > 0 && !_scanning)
          TextButton(
            onPressed: _back,
            child: Text(l10n.addPenBack),
          ),
        const Spacer(),
        if (_currentStep < 4)
          FilledButton(
            onPressed: _canGoNext ? _next : null,
            child: Text(l10n.addPenNext),
          ),
        if (_currentStep == 4 && !_scanning) ...[
          if (!_scanDone)
            TextButton(
              onPressed: () => _finish(skippedScan: true),
              child: Text(l10n.addPenSkipScan),
            ),
          if (_scanDone)
            FilledButton(
              // Sprint 9 FIX-2: wrap in closure to make the async signature
              // unambiguous; `onPressed: _finish` relied on implicit
              // coercion of Future<void> Function() to VoidCallback.
              onPressed: () => _finish(),
              child: Text(l10n.addPenFinish),
            ),
        ],
      ],
    );
  }
}
