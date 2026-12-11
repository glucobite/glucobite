// AUDIT-FIX 2026-06 v2: odstraněn nepoužívaný import go_router (tlačítko
// „Přidat pero" už nejde přes route /insulin-pens, ale přímo na wizard).
import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:get_it/get_it.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/presentation/utils/pero_texty.dart'; // N13
import 'package:mobile/core/drivers/insulin_pen_driver.dart'; // NFC-PEN-FIX 2026-07: InsulinDose typ
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/iob_timeline_service.dart';
import 'package:mobile/core/services/pen_auto_prime_service.dart'; // PROSTŘIK-AUTO
import 'package:mobile/core/services/pen_unknown_dose_store.dart'; // 🩺 Balík P
// AUD8-024: maskování sériových čísel v logu (sdílené s diagnostikou).
import 'package:mobile/core/utils/log_redaction.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart'; // B11
import 'package:mobile/core/services/korekce_token.dart'; // U2-4
import 'package:mobile/core/services/dvoji_zapis_davky.dart'; // U14 / E4
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/presentation/pages/insulin/add_pen_wizard_page.dart'; // AUDIT-FIX 2026-06 v2
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart'; // 🩺 Balík P
import 'package:mobile/presentation/pages/record_history/record_history_page.dart'
    show potvrditSmazaniDavky, smazatDavkuZHistorie; // U14 / E4: EXISTUJÍCÍ cesta
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// M128+M129: Show pen NFC scan bottom sheet.
/// If no pen configured → shows "add pen first" sheet.
/// If pen exists → shows NFC scan sheet with actual scanning.
Future<void> showPenScanSheet(BuildContext context) async {
  final settingsService = GetIt.instance<UserSettingsService>();
  final pens = await settingsService.getPenConfigs();

  if (!context.mounted) return;

  final l10n = AppLocalizations.of(context)!;

  if (pens.isEmpty) {
    // No pen configured
    await showModalBottomSheet<void>(
      context: context,
      backgroundColor: context.gb.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) => Padding(
        padding: EdgeInsets.only(
          left: 24, right: 24, top: 12,
          bottom: MediaQuery.of(ctx).padding.bottom + 16,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 40, height: 4,
              decoration: BoxDecoration(
                color: context.gb.border2,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            const SizedBox(height: 20),
            Icon(Icons.edit, color: AccentPalette.of(context).accent, size: 48),
            const SizedBox(height: 16),
            Text(l10n.navScan,
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600,
                    color: context.gb.text,),),
            const SizedBox(height: 8),
            Text(l10n.penAddFirstMessage,
                style: TextStyle(fontSize: 14, color: context.gb.text3),
                textAlign: TextAlign.center,),
            const SizedBox(height: 24),
            Row(children: [
              Expanded(
                child: OutlinedButton(
                  onPressed: () => Navigator.pop(ctx),
                  style: OutlinedButton.styleFrom(
                    foregroundColor: context.gb.text3,
                    side: BorderSide(color: context.gb.border2),
                  ),
                  child: Text(l10n.cancel),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: ElevatedButton(
                  // AUDIT-FIX 2026-06 v2: dřív vedlo jen na seznam per
                  // (/insulin-pens) — uživatel musel přidání hledat znovu
                  // (audit §7 „tlačítko přidat pero nepřenese do zadání").
                  // Teď rovnou otevře wizard přidání pera a po úspěchu se
                  // vrátí do skenovacího sheetu.
                  onPressed: () async {
                    Navigator.pop(ctx);
                    final added = await Navigator.push<bool>(
                      context,
                      MaterialPageRoute(
                        builder: (_) => const AddPenWizardPage(),
                      ),
                    );
                    if (added == true && context.mounted) {
                      unawaited(showPenScanSheet(context));
                    }
                  },
                  style: ElevatedButton.styleFrom(
                    backgroundColor: AccentPalette.of(context).accent,
                    foregroundColor: AccentPalette.of(context).onAccent,
                  ),
                  child: Text(l10n.penAddFirstAction),
                ),
              ),
            ],),
          ],
        ),
      ),
    );
    return;
  }

  // Pen exists → show NFC scan sheet with ACTUAL scanning
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: context.gb.surface,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
    ),
    builder: (ctx) => _PenScanSheet(
      penName: pens.first.name,
      penId: pens.first.penId,
      // 🩺 Balík P: některé z per je Echo Plus ⇒ upozornění na postup čtení.
      showEchoWarning: pens.any((p) => p.isEchoPlus),
    ),
  );
}

// ════════════════════════════════════════════════════════════════════════
// 🩺 Balík P (incident 29. 9. 2026) — pravidla čtení pera.
// ════════════════════════════════════════════════════════════════════════

/// Limit na PŘILOŽENÍ pera (dřív 45 s + automatické opakování). Plné čtení
/// 800 dávek trvá podle Novo Nordisk 40–60 s, proto 90 s — a ⛔ běžící
/// přenos se timeoutem NIKDY neutíná (limit platí jen, dokud pero nepřiložíš).
const Duration kPenScanNoTagTimeout = Duration(seconds: 90);

/// Minimální pauza mezi dvěma čteními pera (i po chybě / zrušení).
const Duration kPenScanMinPause = Duration(seconds: 5);

/// Globální hlídač čtení pera: ⛔ nikdy dvě čtení souběžně (sheet, průvodce)
/// a mezi čteními aspoň [kPenScanMinPause].
abstract final class PenScanGate {
  static bool _inProgress = false;
  static DateTime? _lastEndedAt;

  /// Hodiny (přepisují testy).
  @visibleForTesting
  static DateTime Function() now = DateTime.now;

  static bool get inProgress => _inProgress;

  /// Kolik ještě zbývá z pauzy po posledním čtení (0 = může se číst).
  static Duration remainingPause() {
    final last = _lastEndedAt;
    if (last == null) return Duration.zero;
    final left = kPenScanMinPause - now().difference(last);
    return left.isNegative ? Duration.zero : left;
  }

  /// Zabere čtení. false = už běží jiné, nebo ještě neuběhla pauza.
  static bool tryBegin() {
    if (_inProgress || remainingPause() > Duration.zero) return false;
    _inProgress = true;
    return true;
  }

  /// Čtení (NFC) skončilo — jakkoli. Od teď běží pauza.
  static void end() {
    _inProgress = false;
    _lastEndedAt = now();
  }

  @visibleForTesting
  static void reset() {
    _inProgress = false;
    _lastEndedAt = null;
    now = DateTime.now;
  }
}

/// T1-20: krátká vibrace po úspěšném načtení pera (jako Dexcom); při chybě
/// jiný vzorec. Nikdy nevyhazuje.
Future<void> penScanHaptic({required bool success}) async {
  try {
    if (success) {
      await HapticFeedback.mediumImpact();
    } else {
      await HapticFeedback.vibrate();
    }
  } catch (_) {}
}

/// 🩺 Balík P: uloží model pera k [PenConfig] podle skenu (bez migrace).
/// Echo Plus (text „echo" nebo půljednotky) se zapíše vždy; jinak jen když
/// model ještě neznáme. Pořadí per se nemění. Vrací uložený model (nebo null).
/// Nikdy nevyhazuje. ⚠️ Volat až PO odečtu z náplně (čte čerstvé configy).
Future<String?> updatePenModelAfterScan({
  required UserSettingsService settings,
  required String? serial,
  required String? rawModel,
  required Iterable<double> units,
}) async {
  if (serial == null || serial.isEmpty) return null;
  try {
    final detected =
        NovoPen6NfcDriver.detectModel(rawModel: rawModel, units: units);
    final configs = await settings.getPenConfigs();
    final i = configs.indexWhere((c) => c.penId == serial);
    if (i < 0) return null;
    final c = configs[i];
    final model = detected == PenModel.echoPlus || c.model == null
        ? (detected ?? c.model)
        : c.model;
    final raw = (rawModel == null || rawModel.isEmpty) ? c.modelRaw : rawModel;
    if (model == c.model && raw == c.modelRaw) return c.model;
    final updated = [...configs];
    updated[i] = c.copyWith(model: model, modelRaw: raw);
    await settings.setPenConfigs(updated);
    return model;
  } catch (e) {
    debugPrint('[PenScan] uložení modelu pera selhalo: $e');
    return null;
  }
}

/// M129: Bottom sheet that actually performs NFC scan.
/// Reuses the same NovoPen6NfcDriver + dedup logic from dashboard.
class _PenScanSheet extends StatefulWidget {
  const _PenScanSheet({
    required this.penName,
    required this.penId,
    this.showEchoWarning = false,
  });

  final String penName;
  final String penId;
  final bool showEchoWarning;

  @override
  State<_PenScanSheet> createState() => _PenScanSheetState();
}

class _PenScanSheetState extends State<_PenScanSheet> {
  bool _scanning = false;
  bool _done = false;
  String? _error;
  int _newDoses = 0;
  int _duplicates = 0;
  Timer? _scanTimeout;
  // 🩺 Balík P: pero přiloženo, běží přenos ⇒ timeout ho ⛔ neutne.
  bool _transferring = false;
  // 🩺 Balík P: odpočet pauzy mezi čteními (tlačítko „Zkusit znovu").
  Timer? _pauseTicker;
  int _pauseLeftS = 0;
  bool _waitingForPause = false;
  // 🩺 Balík P: právě běžící pokus (timeout na něj počká, než ukáže chybu).
  Future<void>? _inflight;
  // 🩺 Balík P: otevřené „dávky neznámé velikosti" tohoto pera (DK11).
  List<PenUnknownDose> _unknownOpen = const <PenUnknownDose>[];
  int _unknownOld = 0;
  final PenUnknownDoseStore _unknownStore = PenUnknownDoseStore();
  late bool _showEchoWarning = widget.showEchoWarning;
  // NFC-PEN-FIX 2026-07: jméno pera vyřešené z NAskenovaného serialu (ne vždy
  // pens.first). null = ještě nenaskenováno → zobraz widget.penName.
  String? _resolvedPenName;
  // M09 (Q7 B): sken uložil dva stejné záznamy těsně po sobě ⇒ hláška.
  bool _primeHint = false;
  // 💉 PROSTŘIK-AUTO (29. 9. 2026): záznamy, které pravidlo pera po skenu
  // označilo jako prostřik — hláška s „Vrátit" (DK11: nic potichu).
  List<AutoPrimeMarked> _autoPrimes = const <AutoPrimeMarked>[];
  final Set<int> _autoPrimeUndone = <int>{};
  final Set<int> _autoPrimeUndoing = <int>{};
  bool _autoPrimeUndoFailed = false;

  // M10: JEDEN driver po celou dobu života sheetu — jen tak jde nativní sken
  // v dispose()/timeoutu zrušit (`stopNovoPenScan`).
  late final NovoPen6NfcDriver _driver = NovoPen6NfcDriver(
    settingsService: GetIt.instance<UserSettingsService>(),
    logSource: 'sheet',
  );

  // M10: pořadové číslo pokusu. Výsledek zrušeného (přeběhnutého) pokusu —
  // typicky `SCAN_CANCELLED` po timeoutu — se zahodí.
  int _scanGeneration = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _startScanWithTimeout();
    });
  }

  @override
  void dispose() {
    _scanTimeout?.cancel();
    _pauseTicker?.cancel();
    // M10: zavření sheetu během čtení ⇒ zruš i nativní sken. 🩺 Balík P:
    // běžící přenos nativní strana korektně ukončí (RLRQ), pole neutne.
    _scanGeneration++;
    unawaited(_driver.cancelScan());
    super.dispose();
  }

  /// Spustí čtení (po otevření sheetu nebo „Zkusit znovu"). 🩺 Balík P:
  /// ⛔ žádné automatické opakování; dodrží pauzu mezi čteními a nikdy
  /// nečte souběžně s jiným čtením.
  void _startScanWithTimeout() {
    if (!mounted) return;
    _scanTimeout?.cancel();
    final wait = PenScanGate.remainingPause();
    if (wait > Duration.zero) {
      _startPauseCountdown(startWhenDone: true);
      return;
    }
    if (!PenScanGate.tryBegin()) {
      final l10n = AppLocalizations.of(context)!;
      setState(() {
        _scanning = false;
        _done = true;
        _error = l10n.penReadAlreadyRunning;
      });
      return;
    }
    _inflight = _startScan();
    _scanTimeout = Timer(kPenScanNoTagTimeout, () {
      unawaited(_onScanTimeout());
    });
  }

  /// Odpočet pauzy mezi čteními. [startWhenDone] = čtení, o které uživatel
  /// požádal (otevření sheetu / tlačítko), se spustí po uplynutí pauzy.
  void _startPauseCountdown({bool startWhenDone = false}) {
    _pauseTicker?.cancel();
    int secondsLeft() {
      // REVIZE 30. 9.: mikrosekundy — zbytek < 1 ms by dal 0 s, zatímco
      // remainingPause() > 0 ⇒ rekurze přes _startScanWithTimeout.
      final us = PenScanGate.remainingPause().inMicroseconds;
      return us <= 0 ? 0 : (us + 999999) ~/ 1000000;
    }

    final left = secondsLeft();
    if (left == 0) {
      setState(() {
        _pauseLeftS = 0;
        _waitingForPause = false;
      });
      if (startWhenDone) _startScanWithTimeout();
      return;
    }
    setState(() {
      _pauseLeftS = left;
      _waitingForPause = startWhenDone;
      if (startWhenDone) {
        _scanning = true;
        _done = false;
        _error = null;
      }
    });
    _pauseTicker = Timer.periodic(const Duration(seconds: 1), (t) {
      if (!mounted) {
        t.cancel();
        return;
      }
      final l = secondsLeft();
      setState(() => _pauseLeftS = l);
      if (l == 0) {
        t.cancel();
        setState(() => _waitingForPause = false);
        if (startWhenDone) _startScanWithTimeout();
      }
    });
  }

  /// 🩺 Balík P: limit na přiložení pera. Běží-li přenos, ⛔ nic neruší.
  /// Jinak zruší čekání na pero a ukáže jen „Zkusit znovu" (⛔ žádný
  /// automatický nový pokus).
  Future<void> _onScanTimeout() async {
    if (!mounted || _done || _transferring) return;
    // l10n PŘED awaitem — po něm už `context` nemusí být živý.
    final l10n = AppLocalizations.of(context)!;
    _scanGeneration++; // výsledek starého pokusu už nás nezajímá
    await _driver.cancelScan(reason: 'timeout');
    try {
      await _inflight?.timeout(const Duration(seconds: 3));
    } catch (_) {}
    if (!mounted || _done) return;
    setState(() {
      _scanning = false;
      _done = true;
      _error = l10n.penReadTimeoutNoPen;
    });
    _startPauseCountdown();
  }

  void _onTransferStarted() {
    if (!mounted) return;
    setState(() => _transferring = true);
  }

  Future<void> _startScan() async {
    // l10n PŘED awaitem — po něm už `context` nemusí být živý.
    final l10n = AppLocalizations.of(context)!;
    // PROSTŘIK-AUTO: pro hlášku s „Vrátit", kdyby uživatel sheet zavřel
    // dřív, než import doběhne (sheet pak už nemá kde hlášku ukázat).
    final rootMessenger = ScaffoldMessenger.maybeOf(context);
    final languageCode = Localizations.localeOf(context).languageCode;
    final generation = ++_scanGeneration;
    setState(() {
      _scanning = true;
      _done = false;
      _error = null;
      _transferring = false;
      _primeHint = false;
      _unknownOpen = const <PenUnknownDose>[];
      _unknownOld = 0;
      _autoPrimes = const <AutoPrimeMarked>[];
      _autoPrimeUndone.clear();
      _autoPrimeUndoing.clear();
      _autoPrimeUndoFailed = false;
    });

    try {
      final driver = _driver;
      try {
        await driver.readDoses(onTransferStarted: _onTransferStarted);
      } finally {
        // NFC skončilo (jakkoli) ⇒ od teď běží pauza mezi čteními.
        PenScanGate.end();
      }
      final scan = driver.lastScanResult;

      if (!mounted || generation != _scanGeneration) return;
      _scanTimeout?.cancel();

      // 🩺 Balík P (DK11): záznamy „bez velikosti" se uloží HNED (i u
      // neznámého pera) — ⛔ nikdy potichu nezmizí, ⛔ nejsou dávkou 0 U.
      final unknownRecords = scan != null && scan.error == null
          ? scan.unknownSizeDoses
          : const <PenUnknownRecord>[];
      final hasUnknown = unknownRecords.isNotEmpty;
      var unknownImport = PenUnknownImportResult.none;
      if (hasUnknown) {
        unknownImport = await _unknownStore.addFromScan([
          for (final u in unknownRecords)
            (penSerial: u.penSerial, timestamp: u.timestamp),
        ]);
      }

      // NFC-PEN-FIX 2026-07: NEZNÁMÉ pero — naskenovaný serial neodpovídá
      // žádnému uloženému PenConfig. Dávky NEIMPORTUJEME jako rapid; pošleme
      // uživatele do průvodce přidáním pera, předvyplněného naskenovaným
      // serialem a už přečtenými dávkami.
      if (scan != null &&
          scan.error == null &&
          scan.doses.isNotEmpty &&
          scan.serialMatchedConfig == false) {
        if (!mounted) return;
        // Zachyť navigator/messenger PŘED zavřením sheetu (jeho context po
        // popu už není použitelný).
        final rootNavigator = Navigator.of(context, rootNavigator: true);
        final messenger = ScaffoldMessenger.of(context);
        final scannedSerial = scan.penId;
        final scannedDoses = List<InsulinDose>.from(scan.doses);

        _scanTimeout?.cancel();
        unawaited(penScanHaptic(success: true)); // T1-20
        Navigator.pop(context); // zavři skenovací sheet

        messenger.showSnackBar(
          SnackBar(
            content: Text(l10n.penScanUnknownPen),
            duration: const Duration(seconds: 5),
          ),
        );

        await rootNavigator.push<bool>(
          MaterialPageRoute(
            builder: (_) => AddPenWizardPage(
              initialPenId: scannedSerial,
              initialDoses: scannedDoses,
              initialModelRaw: scan.model,
            ),
          ),
        );
        return;
      }

      // 🩺 Balík P: přenos jen se záznamy „bez velikosti" ⛔ nesmí skončit
      // hláškou „nic nového" — jde stejnou cestou jako dávky.
      if (scan != null &&
          scan.error == null &&
          (scan.doses.isNotEmpty || hasUnknown)) {
        // NFC-PEN-FIX 2026-07: pero rozpoznáno → uprav hlavičku na jeho
        // skutečné jméno (dřív se ukazovalo vždy pens.first.name).
        await _resolveHeaderFromScan(scan.penId);
        if (!mounted) return;
        final dao = GetIt.instance<InsulinDoseDao>();

        // ⭐ U2-4 (7. 10. 2026): token KOREKCE („Dám si X U") se páruje
        // podle času dávky v peru (okno −2/+10 min, jen první píchnutí) až po
        // importu — viz `core/services/korekce_token.dart`. Token JÍDLA jde
        // beze změny cestou F1 níž (⛔ zmrazené měření do 31. 10.).
        final korekceToken = await _nactiKorekceToken();

        // F1: propoj bolus doporučení (pending_bolus_suggestion_id, 30min TTL)
        // s NEJNOVĚJŠÍ novou rapid dávkou tohoto skenu. Peek bez konzumace —
        // token dál konzumuje _confirmPendingSuggestion.
        final pendingSuggestionId =
            korekceToken == null ? await _peekPendingSuggestionId() : null;

        // M09 (Q7 B / K2-6): dedup + vložení je v [importPenScanDoses] —
        // záznamy TÉHOŽ skenu se mezi sebou nikdy neslučují, porovnává se jen
        // s řádky z DŘÍVĚJŠÍCH skenů.
        final imported = await importPenScanDoses(
          dao: dao,
          doses: scan.doses,
          userId: GetIt.instance<AccountScope>().userId, // P-01
          pendingSuggestionId: pendingSuggestionId,
        );
        // ⛔ Tady se na `mounted` NEvrací: dávky jsou uložené a sync, přepočet
        // IOB i odečet náplně níž musí proběhnout, i když uživatel sheet
        // mezitím zavřel. `mounted` se hlídá až před setState.
        final newCount = imported.newCount;
        final dupCount = imported.dupCount;

        // 💉 PROSTŘIK-AUTO (29. 9. 2026): pero se zapnutým „Automaticky
        // rozpoznat prostřik" ⇒ malý záznam, po kterém do okna následuje
        // další záznam téhož pera, se označí jako prostřik (isPrime). ⛔ Před
        // syncem, ať odejde rovnou s `is_prime`. Nikdy nevyhazuje; výchozí
        // stav pera = vypnuto ⇒ nic se neděje (chování jako dřív).
        final autoPrimes = await applyAutoPrimeAfterScan(
          dao: dao,
          settings: GetIt.instance<UserSettingsService>(),
          inserted: imported.inserted,
        );
        final autoPrimeInsertedKeys = <String>{
          for (final m in autoPrimes)
            if (!m.fromEarlierScan) m.idempotencyKey,
        };

        // ⭐ U2-4: korekce → PRVNÍ nová rychlá dávka v okně (⛔ prostřik).
        // ⛔ Před syncem níž — odkaz na návrh odejde v prvním pushi dávky.
        // „Skutečně podáno" = JEN přiřazená dávka (⛔ ne součet skenu).
        KorekcePrirazeni? korekcePrirazeni;
        if (korekceToken != null) {
          try {
            korekcePrirazeni = await priraditKorekciPoSkenu(
              prefs: await SharedPreferences.getInstance(),
              token: korekceToken,
              dao: dao,
              noveDavky: imported.inserted,
              prostrikKlice: autoPrimeInsertedKeys,
              potvrdit: (sid, units) =>
                  GetIt.instance<BolusCalculatorApiClient>().confirmSuggestion(
                suggestionId: sid,
                actualDose: units,
              ),
            );
          } catch (e) {
            debugPrint('[PenScan] Přiřazení korekce selhalo: $e');
          }
        }
        // DK11: appka řekne, jestli dávku ke korekci přiřadila (nebo proč ne).
        final korekceText =
            _korekceHlaska(l10n, korekcePrirazeni, languageCode);
        if (korekceText != null) {
          rootMessenger?.showSnackBar(
            SnackBar(
              key: const ValueKey<String>('pen_scan_korekce'),
              content: Text(korekceText),
              duration: const Duration(seconds: 6),
            ),
          );
        }

        double totalDoseAmount = 0; // M264b: for override tracking
        final newDoseTimestamps = <DateTime>[]; // M149b
        // PROSTŘIK-AUTO: označený záznam z DŘÍVĚJŠÍHO skenu mění IOB taky ⇒
        // jeho čas patří do přepočtu (kotva M149b).
        for (final m in autoPrimes) {
          if (m.fromEarlierScan) newDoseTimestamps.add(m.timestamp);
        }
        // #232: NOVĚ vložené dávky per pero → odečet náplně sleduje TÝŽ
        // dedup jako řádky, ne RAW-ts watermark. DK3: prostřik se do odečtu
        // zásoby pera započítává (jediná výjimka „prostřik nikam").
        final insertedBySerial =
            <String, List<({double amount, DateTime timestamp})>>{};
        for (final dose in imported.inserted) {
          newDoseTimestamps.add(dose.timestamp); // M149b
          final insSer = dose.penSerial;
          if (insSer != null && insSer.isNotEmpty) {
            (insertedBySerial[insSer] ??= [])
                .add((amount: dose.amount, timestamp: dose.timestamp));
          }
          // PROSTŘIK-AUTO: prostřik není „skutečná dávka" k návrhu (server
          // ho na návrh nikdy neváže — C18/DK3).
          if (dose.insulinType == 'rapid' &&
              !autoPrimeInsertedKeys.contains(dose.idempotencyKey)) {
            totalDoseAmount += dose.amount; // M264b
          }
        }

        // M133: Trigger background sync after NFC scan
        if (newCount > 0) {
          unawaited(GetIt.instance<SyncService>().sync().then(
              (_) {}, onError: (e) => debugPrint('[PenScan] Background sync error: $e'),),);
          // M149b: IOB recalculation with new dose timestamps (anchor logic)
          unawaited(IOBTimelineService(
                  dio: GetIt.instance<ApiClient>().dio,)
              .triggerRecalculation(
                newDoseTimestamps: newDoseTimestamps,
              )
              .then((_) {},
                  onError: (e) =>
                      debugPrint('[PenScan] IOB recalc error: $e'),),);
          // M264b: Override tracking — confirm pending bolus suggestion
          // ⭐ U2-4: token korekce už vyřídil [priraditKorekciPoSkenu]
          // (jen přiřazená dávka) ⇒ ⛔ součet skenu se k němu neposílá.
          if (korekceToken == null) {
            unawaited(_confirmPendingSuggestion(totalDoseAmount).then(
                (_) {}, onError: (e) => debugPrint('[PenScan] Override track error: $e'),),);
          }
        }

        // I11 + AUD7-013 (oprava 2026-07-27, dokončení 2026-08): odečet z náplně
        // za NOVĚ vložené dávky tohoto skenu + DOOČTENÍ „dluhu" z minulého
        // neúspěšného skenu — účtování je v
        // InsulinCartridgeService.applyNfcDeductWithDebt.
        // Watermark níž = JEN rychlost NFC čtení (#169 stopCondition), NE rozhodování
        // o odečtu → posouvá se vždy (monotonic přes setPenDoseWatermark).
        // 🩺 Balík P: watermark se počítá jen z dávek se ZNÁMOU velikostí —
        // záznam „bez velikosti" ho neposouvá (příští čtení ho zopakuje, dedup
        // v PenUnknownDoseStore ho nezdvojí) ⇒ rychlost čtení beze změny.
        if (scan.serialMatchedConfig == true) {
          final settings = GetIt.instance<UserSettingsService>();
          final cartridge = GetIt.instance<InsulinCartridgeService>();
          final reminder = GetIt.instance<InsulinCartridgeReminderService>();

          final maxTsBySerial = <String, int>{};
          for (final d in scan.doses) {
            final ser = d.penSerial;
            if (ser == null || ser.isEmpty) continue;
            final ms = d.timestamp.millisecondsSinceEpoch;
            final curMax = maxTsBySerial[ser];
            if (curMax == null || ms > curMax) maxTsBySerial[ser] = ms;
          }

          for (final serial in maxTsBySerial.keys) {
            final inserted = insertedBySerial[serial] ?? const [];
            // Odečet + účtování dluhu na JEDNOM místě (viz service). Sama
            // metoda nevyhazuje — výsledek říká, jestli se odečetlo.
            final result = await cartridge.applyNfcDeductWithDebt(
              penSerial: serial,
              insertedDoses: inserted,
            );
            if (!result.debtSettled) {
              // AUD8-024: sérii pera nelogovat doslova (device ID / PHI).
              debugPrint('[PenScan] Odečet náplně neproběhl '
                  '(${maskSerial(serial)}, ${result.outcome.name}) — '
                  'dlužné jednotky se doočtou při příštím skenu.');
            }
            // Připomínky AŽ PO vyřízení dluhu a ve vlastním try: spadlá
            // notifikace nesmí ovlivnit účtování odečtu.
            final updatedPen = result.pen;
            if (updatedPen != null) {
              try {
                await reminder.evaluateAfterDose(updatedPen);
                // I15: vyhodnoť i limit jehly.
                await reminder.evaluateNeedleAfterDose(updatedPen);
              } catch (e) {
                debugPrint('[PenScan] Cartridge reminder error '
                    '(${maskSerial(serial)}): $e');
              }
            }
            // Watermark = jen rychlost čtení (#169) → posuň vždy (monotonic v setteru).
            try {
              await settings.setPenDoseWatermark(serial, maxTsBySerial[serial]!);
            } catch (e) {
              debugPrint('[PenScan] watermark update error '
                  '(${maskSerial(serial)}): $e');
            }
          }

          // 🩺 Balík P: model pera (NovoPen 6 × Echo Plus) — AŽ PO odečtu
          // z náplně (čte čerstvé configy, nic nepřepíše).
          final model = await updatePenModelAfterScan(
            settings: settings,
            serial: scan.penId,
            rawModel: scan.model,
            units: scan.doses.map((d) => d.amount),
          );
          if (model == PenModel.echoPlus) _showEchoWarning = true;
        }

        // 🩺 Balík P: otevřené dávky neznámé velikosti tohoto pera.
        final unknownOpen = scan.penId == null
            ? unknownImport.added
            : await _unknownStore.open(penSerial: scan.penId);

        if (!mounted) {
          // PROSTŘIK-AUTO: sheet je zavřený ⇒ hláška s „Vrátit" jako SnackBar.
          if (autoPrimes.isNotEmpty && rootMessenger != null) {
            showAutoPrimeSnackBar(
              messenger: rootMessenger,
              l10n: l10n,
              marks: autoPrimes,
              languageCode: languageCode,
            );
          }
          return;
        }
        unawaited(penScanHaptic(success: true)); // T1-20
        setState(() {
          _scanning = false;
          _transferring = false;
          _done = true;
          _newDoses = newCount;
          _duplicates = dupCount;
          _unknownOpen = unknownOpen;
          _unknownOld = unknownImport.tooOld;
          // PROSTŘIK-AUTO: když pravidlo pera prostřik už označilo, výzva
          // „…označ ho" by mátla — místo ní je vidět seznam s „Vrátit".
          _primeHint = imported.showPrimeHint && autoPrimes.isEmpty;
          _autoPrimes = autoPrimes;
        });
        // ⭐ U14 / E4 A (D3): nová dávka z pera do 30 min od RUČNĚ zapsané
        // podobné dávky ⇒ dotaz „Je to tatáž dávka…?". ⛔ Nic se nesmaže ani
        // nesloučí samo; zavřený dialog = obě zůstanou (historie je zvýrazní).
        // ⛔ Výpočet IOB / dávky beze změny. Nikdy nehází.
        await zeptatSeNaDvojiZapisyPoSkenu(
          context: context,
          dao: dao,
          noveZPera: imported.inserted,
          vyloucitKlice: autoPrimeInsertedKeys,
          messenger: rootMessenger,
        );
      } else if (scan != null && scan.error == null) {
        unawaited(penScanHaptic(success: true)); // T1-20: přečteno, nic nového
        setState(() {
          _scanning = false;
          _transferring = false;
          _done = true;
        });
      } else {
        // BUG-021: User-friendly NFC error messages
        final rawError = scan?.error ?? 'Pero nenalezeno';
        final code = scan?.errorCode;
        final lc = rawError.toLowerCase();
        // 🟡 RUN5-NAL N13: chybějící / vypnuté NFC česky s radou.
        final nfcText = textChybyNfcPera(l10n, code, zprava: rawError);
        final friendlyError = nfcText ??
            (code == 'PEN_ENDED'
            ? l10n.penReadPenEnded
            : code == 'ALREADY_SCANNING'
                ? l10n.penReadAlreadyRunning
                : lc.contains('tag') && lc.contains('lost')
                    ? l10n.penScanTagLost
                    : (lc.contains('dial') || lc.contains('dose'))
                        ? l10n.penScanDialToZero
                        : l10n.penScanReadFailed);
        unawaited(penScanHaptic(success: false)); // T1-20
        setState(() {
          _scanning = false;
          _transferring = false;
          _done = true;
          _error = friendlyError;
        });
        // 🩺 Balík P: po chybě jen „Zkusit znovu" (s pauzou), nic samo.
        _startPauseCountdown();
      }
    } catch (e) {
      if (mounted && generation == _scanGeneration) {
        _scanTimeout?.cancel();
        setState(() {
          _scanning = false;
          _transferring = false;
          _done = true;
          _error = e.toString();
        });
        _startPauseCountdown();
      }
    }
  }

  /// 🩺 Balík P: „Doplnit" u dávky neznámé velikosti ⇒ ruční zápis s časem
  /// z pera (po uložení je záznam vyřešený).
  Future<void> _fillUnknown(PenUnknownDose d) async {
    await Navigator.of(context, rootNavigator: true).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => InsulinEntryPage(
          initialTime: d.timestamp,
          unknownDoseId: d.id,
        ),
      ),
    );
    await _reloadUnknown(d.penSerial);
  }

  Future<void> _dismissUnknown(PenUnknownDose d) async {
    await _unknownStore.markDismissed(d.id);
    await _reloadUnknown(d.penSerial);
  }

  Future<void> _reloadUnknown(String serial) async {
    final list = await _unknownStore.open(penSerial: serial);
    if (mounted) setState(() => _unknownOpen = list);
  }

  /// PROSTŘIK-AUTO: „Vrátit" u jednoho automaticky označeného záznamu.
  Future<void> _undoAutoPrime(AutoPrimeMarked mark) async {
    setState(() {
      _autoPrimeUndoing.add(mark.localId);
      _autoPrimeUndoFailed = false;
    });
    var ok = false;
    try {
      ok = await undoAutoPrimeAndResync(mark);
    } catch (e) {
      debugPrint('[PenScan] Vrátit prostřik selhalo: $e');
    }
    if (!mounted) return;
    setState(() {
      _autoPrimeUndoing.remove(mark.localId);
      if (ok) {
        _autoPrimeUndone.add(mark.localId);
      } else {
        _autoPrimeUndoFailed = true;
      }
    });
  }

  /// NFC-PEN-FIX 2026-07: podle naskenovaného serialu dohledej jméno pera
  /// z uložených PenConfig a ukaž ho v hlavičce (místo natvrdo pens.first).
  Future<void> _resolveHeaderFromScan(String? serial) async {
    if (serial == null || serial.isEmpty) return;
    try {
      final configs =
          await GetIt.instance<UserSettingsService>().getPenConfigs();
      final match = configs.where((c) => c.penId == serial);
      if (match.isNotEmpty && mounted) {
        setState(() {
          _resolvedPenName = match.first.name;
          if (match.first.isEchoPlus) _showEchoWarning = true;
        });
      }
    } catch (e) {
      debugPrint('[PenScan] resolve header error: $e');
    }
  }

  // 🎨 RUN9d (majitel 10. 11.: „kontrasty - ano uprav prosim"): ve SVĚTLÉM
  // režimu je žlutá #FBBF24 na bílé ~1,7 : 1 ⇒ text varování bere tmavou
  // jantarovou z tématu (`gb.warn`, jako IOB varování). Tmavý režim beze změny.
  Color get _varovaniText =>
      context.gb.isDark ? SemanticColors.penSkenVarovani : context.gb.warn;

  Widget _echoWarning() => Container(
        key: const ValueKey<String>('pen_echo_plus_warning'),
        width: double.infinity,
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: SemanticColors.penSkenVarovaniTint,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Text(
          AppLocalizations.of(context)!.penReadEchoPlusWarning,
          style: TextStyle(fontSize: 12, color: _varovaniText),
        ),
      );

  Widget _unknownBlock(AppLocalizations l10n) => Container(
        key: const ValueKey<String>('pen_unknown_block'),
        width: double.infinity,
        margin: const EdgeInsets.only(top: 12),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: SemanticColors.penSkenVarovaniTint,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.penReadUnknownTitle(_unknownOpen.length),
              style: TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.w600,
                color: _varovaniText,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              l10n.penReadUnknownBody,
              style: TextStyle(fontSize: 12, color: context.gb.text),
            ),
            for (final d in _unknownOpen.take(6))
              Row(
                children: [
                  Expanded(
                    child: Text(
                      l10n.penReadUnknownItem(_hhmm(d.timestamp)),
                      style: TextStyle(
                        fontSize: 13,
                        color: context.gb.text,
                      ),
                    ),
                  ),
                  TextButton(
                    key: ValueKey<String>('pen_unknown_fill_${d.id}'),
                    onPressed: () => _fillUnknown(d),
                    child: Text(l10n.penReadUnknownFill),
                  ),
                  TextButton(
                    key: ValueKey<String>('pen_unknown_dismiss_${d.id}'),
                    onPressed: () => _dismissUnknown(d),
                    child: Text(l10n.penReadUnknownDismiss),
                  ),
                ],
              ),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final languageCode = Localizations.localeOf(context).languageCode;

    return Padding(
      padding: EdgeInsets.only(
        left: 24, right: 24, top: 12,
        bottom: MediaQuery.of(context).padding.bottom + 16,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            // Handle bar
            Container(
              width: 40, height: 4,
              decoration: BoxDecoration(
                color: context.gb.border2,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            const SizedBox(height: 20),
            // Pen info header
            Row(children: [
              Icon(Icons.medication, color: AccentPalette.of(context).accent, size: 24),
              const SizedBox(width: 8),
              // NFC-PEN-FIX 2026-07: po skenu ukaž jméno pera vyřešené ze
              // serialu; do té doby (a když se nenajde) widget.penName.
              Text(_resolvedPenName ?? widget.penName,
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600,
                      color: context.gb.text,),),
              if (widget.penId.isNotEmpty) ...[
                const SizedBox(width: 8),
                Text('· ${zobrazitelneIdPera(AppLocalizations.of(context)!, widget.penId)}',
                    style: TextStyle(fontSize: 12, color: context.gb.text3),),
              ],
            ],),
            const SizedBox(height: 16),
            // 🩺 Balík P: Echo Plus — upozornění na postup čtení.
            if (_showEchoWarning) _echoWarning(),

            // Scanning state
            if (_scanning && !_done) ...[
              Text(
                _waitingForPause
                    ? l10n.penReadWaitBeforeNext(_pauseLeftS)
                    : _transferring
                        ? l10n.penReadTransferring
                        : l10n.nfcScanHoldPenExtended,
                style: TextStyle(fontSize: 14, color: context.gb.text3),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 24),
              Icon(Icons.nfc, size: 64, color: AccentPalette.of(context).accent),
              const SizedBox(height: 16),
              LinearProgressIndicator(color: AccentPalette.of(context).accent),
            ],

            // Done — success
            if (_done && _error == null) ...[
              // 🎨 17. 11. 2026: světlá zelená #4ADE80 má na světlé ploše
              // kontrast ≈ 1,7 : 1 ⇒ světlý režim `gb.good`, tmavý beze změny.
              Icon(
                Icons.check_circle,
                size: 48,
                color: context.gb.isDark
                    ? SemanticColors.penSkenHotovo
                    : context.gb.good,
              ),
              const SizedBox(height: 12),
              Text(
                _newDoses > 0
                    ? l10n.penScanLoadedDoses(_newDoses)
                    : _unknownOpen.isNotEmpty
                        ? l10n.penReadNoKnownSizeDoses
                        : l10n.addPenScanNoDoses,
                style: TextStyle(fontSize: 16, color: context.gb.text),
                textAlign: TextAlign.center,
              ),
              // BUG-021v2: Helpful tips when no new doses
              if (_newDoses == 0 && _unknownOpen.isEmpty && _error == null)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    l10n.penScanNoDosesTip,
                    style: TextStyle(fontSize: 11, color: context.gb.text3),
                    textAlign: TextAlign.center,
                  ),
                ),
              if (_duplicates > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    l10n.penScanDuplicatesSkipped(_duplicates),
                    style: TextStyle(fontSize: 12, color: context.gb.text3),
                  ),
                ),
              // 🩺 Balík P (DK11): dávky neznámé velikosti — viditelně + doplnit.
              if (_unknownOpen.isNotEmpty) _unknownBlock(l10n),
              if (_unknownOld > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    l10n.penReadUnknownOld(_unknownOld),
                    style: TextStyle(fontSize: 11, color: context.gb.text3),
                    textAlign: TextAlign.center,
                  ),
                ),
              // M09 (Q7 B): oba záznamy se uložily — upozorni, že jeden bývá
              // prostřik (isPrime se dál označuje ručně v historii).
              if (_primeHint)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                    l10n.penScanPrimeHint,
                    style: TextStyle(fontSize: 13, color: _varovaniText),
                    textAlign: TextAlign.center,
                  ),
                ),
              // 💉 PROSTŘIK-AUTO: co pravidlo pera označilo + „Vrátit".
              if (_autoPrimes.isNotEmpty) ...[
                const SizedBox(height: 12),
                for (final m in _autoPrimes)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            _autoPrimeUndone.contains(m.localId)
                                ? l10n.penScanAutoPrimeUndone(
                                    formatAutoPrimeUnits(m.amount, languageCode),
                                  )
                                : autoPrimeMarkedText(l10n, m, languageCode),
                            key: ValueKey<String>('auto_prime_${m.localId}'),
                            style: TextStyle(
                              fontSize: 13,
                              color: context.gb.text,
                            ),
                          ),
                        ),
                        if (!_autoPrimeUndone.contains(m.localId))
                          TextButton(
                            key: ValueKey<String>('auto_prime_undo_${m.localId}'),
                            onPressed: _autoPrimeUndoing.contains(m.localId)
                                ? null
                                : () => _undoAutoPrime(m),
                            child: Text(l10n.penScanAutoPrimeUndo),
                          ),
                      ],
                    ),
                  ),
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    l10n.penScanAutoPrimeFootnote,
                    style: TextStyle(fontSize: 11, color: context.gb.text3),
                    textAlign: TextAlign.center,
                  ),
                ),
                if (_autoPrimeUndoFailed)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text(
                      l10n.penScanAutoPrimeUndoFailed,
                      style: TextStyle(
                        fontSize: 12,
                        color: Theme.of(context).colorScheme.error,
                      ),
                      textAlign: TextAlign.center,
                    ),
                  ),
              ],
            ],

            // Done — error
            if (_done && _error != null) ...[
              Icon(Icons.error_outline, size: 48,
                  color: Theme.of(context).colorScheme.error,),
              const SizedBox(height: 12),
              Text(_error!,
                  style: TextStyle(fontSize: 14,
                      color: Theme.of(context).colorScheme.error,),
                  textAlign: TextAlign.center,),
              const SizedBox(height: 12),
              // 🩺 Balík P: jen ruční „Zkusit znovu", až po pauze mezi čteními.
              OutlinedButton(
                key: const ValueKey<String>('pen_scan_retry'),
                onPressed: _pauseLeftS > 0 ? null : _startScanWithTimeout,
                child: Text(
                  _pauseLeftS > 0
                      ? l10n.penReadRetryIn(_pauseLeftS)
                      : l10n.addPenRetryScan,
                ),
              ),
            ],

            const SizedBox(height: 24),
            // Close / cancel button
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: Text(
                _done ? l10n.nfcScanClose : l10n.cancel,
                style: TextStyle(color: context.gb.text3),
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// ⭐ U2-4: čekající token KOREKCE (`null` = žádný / token jídla).
  static Future<KorekceToken?> _nactiKorekceToken() async {
    try {
      return KorekceToken.nacti(await SharedPreferences.getInstance());
    } catch (_) {
      return null;
    }
  }

  /// ⭐ U2-4 (DK11): text hlášky po skenu — přiřazeno / okno prošlo bez
  /// dávky. `null` = nic neříkat (žádná korekce, nebo okno ještě běží).
  static String? _korekceHlaska(
    AppLocalizations l10n,
    KorekcePrirazeni? p,
    String languageCode,
  ) {
    if (p == null) return null;
    final d = p.davka;
    switch (p.stav) {
      case KorekcePrirazeniStav.prirazeno:
        if (d == null) return null;
        return l10n.korekceDavkaPrirazena(
          formatAutoPrimeUnits(d.amount, languageCode),
          _hhmm(d.timestamp),
        );
      case KorekcePrirazeniStav.oknoProslo:
        final t = p.token;
        return t == null ? null : l10n.korekceDavkaNenalezena(_hhmm(t.tuknuti));
      case KorekcePrirazeniStav.cekame:
        return null;
    }
  }

  /// F1: přečti (bez konzumace) pending bolus_suggestion_id v 30min TTL,
  /// aby ho šlo uložit na dávku a poslat serveru pro FK link. Konzumaci
  /// (remove) dělá až _confirmPendingSuggestion.
  static Future<int?> _peekPendingSuggestionId() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final sid = prefs.getInt('pending_bolus_suggestion_id');
      final ts = prefs.getInt('pending_bolus_suggestion_ts') ?? 0;
      if (sid == null) return null;
      if (DateTime.now().millisecondsSinceEpoch - ts > 30 * 60 * 1000) {
        return null;
      }
      return sid;
    } catch (_) {
      return null;
    }
  }

  /// M264b: Confirm pending bolus suggestion with actual dose.
  static Future<void> _confirmPendingSuggestion(double actualDose) async {
    if (actualDose <= 0) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      // Check for recent suggestion (stored by MealInsightCard)
      final pendingSuggestionId = prefs.getInt('pending_bolus_suggestion_id');
      final pendingTs = prefs.getInt('pending_bolus_suggestion_ts') ?? 0;
      if (pendingSuggestionId == null) return;
      // Only match within 30 min
      final elapsed = DateTime.now().millisecondsSinceEpoch - pendingTs;
      if (elapsed > 30 * 60 * 1000) {
        await prefs.remove('pending_bolus_suggestion_id');
        await prefs.remove('pending_bolus_suggestion_ts');
        return;
      }
      final api = GetIt.instance<BolusCalculatorApiClient>();
      await api.confirmSuggestion(
        suggestionId: pendingSuggestionId,
        actualDose: actualDose,
      );
      await prefs.remove('pending_bolus_suggestion_id');
      await prefs.remove('pending_bolus_suggestion_ts');
      debugPrint('[M264b] Confirmed suggestion $pendingSuggestionId with $actualDose U');
    } catch (e) {
      debugPrint('[M264b] Confirm suggestion error: $e');
    }
  }
}

// ════════════════════════════════════════════════════════════════════════
// 💉 PROSTŘIK-AUTO (29. 9. 2026) — hláška a „Vrátit" po skenu.
// Pravidlo samo je v `core/services/pen_auto_prime_service.dart`.
// ════════════════════════════════════════════════════════════════════════

/// Množství pro hlášku: „2", „1,5" (cs/sk) / „1.5" (en).
String formatAutoPrimeUnits(double units, String languageCode) {
  final s = units == units.roundToDouble()
      ? units.toStringAsFixed(0)
      : units.toStringAsFixed(1);
  return languageCode == 'en' ? s : s.replaceAll('.', ',');
}

String _hhmm(DateTime t) {
  final l = t.toLocal();
  return '${l.hour.toString().padLeft(2, '0')}:'
      '${l.minute.toString().padLeft(2, '0')}';
}

/// „První záznam (2 U, 12:59) označen jako prostřik."
String autoPrimeMarkedText(
  AppLocalizations l10n,
  AutoPrimeMarked mark,
  String languageCode,
) =>
    l10n.penScanAutoPrimeMarked(
      formatAutoPrimeUnits(mark.amount, languageCode),
      _hhmm(mark.timestamp),
    );

/// „Vrátit": dávka se znovu počítá do IOB, změna odejde syncem a server
/// přepočítá IOB. Top-level (ne State) ⇒ funguje i ze SnackBaru po zavření
/// sheetu. Vrací `true`, když se řádek změnil.
Future<bool> undoAutoPrimeAndResync(AutoPrimeMarked mark) async {
  final ok = await undoAutoPrime(
    dao: GetIt.instance<InsulinDoseDao>(),
    settings: GetIt.instance<UserSettingsService>(),
    mark: mark,
  );
  if (ok) {
    unawaited(
      GetIt.instance<SyncService>().sync().then(
            (_) {},
            onError: (e) => debugPrint('[PenScan] sync po Vrátit: $e'),
          ),
    );
    unawaited(
      IOBTimelineService(dio: GetIt.instance<ApiClient>().dio)
          .triggerRecalculation(newDoseTimestamps: [mark.timestamp]).then(
        (_) {},
        onError: (e) => debugPrint('[PenScan] IOB po Vrátit: $e'),
      ),
    );
  }
  return ok;
}

/// Hláška s „Vrátit" jako SnackBar (když skenovací sheet už není otevřený).
void showAutoPrimeSnackBar({
  required ScaffoldMessengerState messenger,
  required AppLocalizations l10n,
  required List<AutoPrimeMarked> marks,
  required String languageCode,
}) {
  if (marks.isEmpty) return;
  final text = marks.length == 1
      ? autoPrimeMarkedText(l10n, marks.first, languageCode)
      : l10n.penScanAutoPrimeMarkedMany(marks.length);
  messenger.showSnackBar(
    SnackBar(
      content: Text(text),
      duration: const Duration(seconds: 10),
      action: SnackBarAction(
        label: l10n.penScanAutoPrimeUndo,
        onPressed: () {
          for (final m in marks) {
            unawaited(
              undoAutoPrimeAndResync(m).then(
                (_) {},
                onError: (e) => debugPrint('[PenScan] Vrátit: $e'),
              ),
            );
          }
        },
      ),
    ),
  );
}

// ════════════════════════════════════════════════════════════════════════
// M09 (audit 2026-09-25) — import jednoho skenu pera do lokální DB.
//
// Rozhodnutí Q7 B + K2-6 (ROZHODNUTI-FINAL.md): pero ukládá každou dávku
// zvlášť a se SEKUNDAMI (vyjasneni/R1.md bod 2) ⇒
//   * záznamy z TÉHOŽ skenu se mezi sebou ⛔ NIKDY neslučují (prostřik 2 U
//     a dávka 2 U v jedné minutě = dva řádky),
//   * deduplikuje se jen proti řádkům z DŘÍVĚJŠÍCH skenů,
//   * ⭐ opakovaný sken téže paměti (jitter času o sekundy, i přes hranici
//     minuty) nic nezdvojí — i u dávek uložených STARÝM klíčem.
//
// Jak: každý řádek z dřívějšího skenu smí „spárovat" nejvýš JEDEN záznam
// skenu (množina `claimed`). Kandidáti = řádek se stejným klíčem (i smazaný
// — smazaná dávka se re-skenem nevzkřísí) + řádky téhož pera a množství
// v okně ±90 s (⭐ K-RUN-1 29. 10. 2026: typ se neporovnává). Vybere se nejbližší v čase; řádek, ke kterému má
// jiný, ještě nezpracovaný záznam skenu BLÍŽ, se nechá jemu. Řádky vložené
// tímto skenem se za kandidáty nikdy nepovažují.
//
// ⛔ M16 (konec po 5 známých záznamech za sebou) je záměr majitele
// („čtení celé paměti trvá hrozně dlouho") — zachováno beze změny.
// ════════════════════════════════════════════════════════════════════════

/// Okno, ve kterém se záznam skenu páruje s řádkem z dřívějšího skenu
/// (jitter času pera mezi skeny, i přes hranici minuty). Stejné jako dřív
/// (#232b), jen už se ⛔ nepoužívá proti řádkům TÉHOŽ skenu.
const Duration kPenScanMatchWindow = Duration(seconds: 90);

/// M16 (záměr majitele, ⛔ neměnit): po tolika známých záznamech za sebou
/// (od nejnovějšího) se zpracování skenu ukončí.
const int kPenScanStopAfterConsecutiveDuplicates = 5;

// ═══════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E4 A (D3, majitel 18. 10. 2026): „Je to tatáž dávka, kterou jste
// zapsal(a) ručně v HH:MM?" — viz `core/services/dvoji_zapis_davky.dart`.
// ═══════════════════════════════════════════════════════════════════════════

/// Odpověď na dotaz o dvojím zápisu. `null` = dialog zavřen bez volby.
enum DvojiZapisOdpoved { tataz, dveDavky }

String _hhmmDvoji(DateTime t) {
  final l = t.toLocal();
  return '${l.hour.toString().padLeft(2, '0')}:'
      '${l.minute.toString().padLeft(2, '0')}';
}

String _jednotkyDvoji(double u) => u == u.roundToDouble()
    ? u.toStringAsFixed(0)
    : u.toStringAsFixed(1).replaceAll('.', ',');

/// Dialog k jedné dvojici. Zavření mimo dialog / zpět ⇒ `null`.
@visibleForTesting
Future<DvojiZapisOdpoved?> ukazDotazDvojiZapis(
  BuildContext context,
  DvojiZapisKandidat k,
) {
  final l10n = AppLocalizations.of(context)!;
  return showDialog<DvojiZapisOdpoved>(
    context: context,
    builder: (ctx) => AlertDialog(
      key: const Key('u14_dvoji_zapis_dialog'),
      title: Text(l10n.u14DvojiZapisTitle),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            l10n.u14DvojiZapisOtazka(_hhmmDvoji(k.rucni.timestamp)),
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 8),
          Text(
            l10n.u14DvojiZapisDetail(
              _jednotkyDvoji(k.rucni.amount),
              _hhmmDvoji(k.rucni.timestamp),
              _jednotkyDvoji(k.pero.amount),
              _hhmmDvoji(k.pero.timestamp),
            ),
          ),
          const SizedBox(height: 8),
          Text(
            l10n.u14DvojiZapisVysvetleni,
            style: Theme.of(ctx).textTheme.bodySmall,
          ),
        ],
      ),
      actions: [
        TextButton(
          key: const Key('u14_dvoji_zapis_ne'),
          onPressed: () => Navigator.pop(ctx, DvojiZapisOdpoved.dveDavky),
          child: Text(l10n.u14DvojiZapisNe),
        ),
        FilledButton(
          key: const Key('u14_dvoji_zapis_ano'),
          onPressed: () => Navigator.pop(ctx, DvojiZapisOdpoved.tataz),
          child: Text(l10n.u14DvojiZapisAno),
        ),
      ],
    ),
  );
}

/// ⭐ U14 / E4 (majitel 18. 10. „E4 - A“): JEDINÉ místo, co dělá „Ano, je
/// to tatáž“ — otevře EXISTUJÍCÍ potvrzení smazání ([potvrditSmazaniDavky])
/// pro RUČNÍ záznam; teprve po „Smazat“ ho smaže EXISTUJÍCÍ cestou
/// ([smazatDavkuZHistorie]: tombstone + vrácení připomínky). Záznam z pera
/// zůstává (má přesný čas i množství). Zrušit ⇒ nic. Vrací `true` = smazáno.
Future<bool> akceTatazDavka({
  required InsulinDoseDao dao,
  required InsulinDoseRow rucni,
  required Future<bool> Function() potvrditSmazani,
}) async {
  if (!await potvrditSmazani()) return false;
  await smazatDavkuZHistorie(dao: dao, dose: rucni);
  return true;
}

/// Provede VÝSLOVNOU volbu uživatele. Vrací `true`, když se ruční záznam
/// smazal (⇒ volající spustí sync).
///  * [DvojiZapisOdpoved.tataz] ⇒ [akceTatazDavka] (potvrzení → smazání
///    ruční; Zrušit ⇒ nic),
///  * [DvojiZapisOdpoved.dveDavky] ⇒ zapamatovat (jen aby se appka neptala
///    znovu), ⛔ nic nemazat,
///  * `null` ⇒ ⛔ nic (obě zůstanou, historie dvojici zvýrazní).
@visibleForTesting
Future<bool> provedOdpovedDvojiZapisu({
  required InsulinDoseDao dao,
  required SharedPreferences prefs,
  required DvojiZapisKandidat kandidat,
  required DvojiZapisOdpoved? odpoved,
  required Future<bool> Function() potvrditSmazani,
}) async {
  switch (odpoved) {
    case DvojiZapisOdpoved.tataz:
      return akceTatazDavka(
        dao: dao,
        rucni: kandidat.rucni,
        potvrditSmazani: potvrditSmazani,
      );
    case DvojiZapisOdpoved.dveDavky:
      await DvojiZapisVolby.ulozDveDavky(prefs, kandidat.klic);
      return false;
    case null:
      return false;
  }
}

/// Po skenu: najdi dvojice „ruční + pero" a ke každé se zeptej. ⛔ Nikdy
/// nehází (sken i uložené dávky z pera zůstávají, ať se stane cokoli).
Future<void> zeptatSeNaDvojiZapisyPoSkenu({
  required BuildContext context,
  required InsulinDoseDao dao,
  required List<InsulinDose> noveZPera,
  Set<String> vyloucitKlice = const <String>{},
  ScaffoldMessengerState? messenger,
}) async {
  if (noveZPera.isEmpty) return;
  final l10n = AppLocalizations.of(context)!;
  try {
    final prefs = await SharedPreferences.getInstance();
    final kandidati = await najdiDvojiZapisy(
      dao: dao,
      noveZPera: noveZPera,
      vyloucitKlice: vyloucitKlice,
      dveDavky: DvojiZapisVolby.dveDavky(prefs),
    );
    for (final k in kandidati) {
      // Sheet zavřený ⇒ už se neptáme; dvojice zůstane zvýrazněná v historii.
      if (!context.mounted) return;
      final odpoved = await ukazDotazDvojiZapis(context, k);
      if (!context.mounted) return;
      final potvrzeniContext = context;
      try {
        final smazano = await provedOdpovedDvojiZapisu(
          dao: dao,
          prefs: prefs,
          kandidat: k,
          odpoved: odpoved,
          potvrditSmazani: () => potvrditSmazaniDavky(potvrzeniContext),
        );
        if (smazano) {
          messenger?.showSnackBar(
            SnackBar(content: Text(l10n.u14DvojiZapisSmazano)),
          );
          // Jako smazání z historie: smazání odejde při syncu (i později).
          if (GetIt.instance.isRegistered<SyncService>()) {
            unawaited(
              GetIt.instance<SyncService>().sync().then<void>(
                    (_) {},
                    onError: (Object e) => debugPrint('[PenScan] sync: $e'),
                  ),
            );
          }
        }
      } catch (e) {
        debugPrint('[PenScan] U14 E4: volba dvojího zápisu selhala: $e');
        messenger?.showSnackBar(
          SnackBar(content: Text(l10n.u14DvojiZapisSmazaniSelhalo)),
        );
      }
    }
  } catch (e) {
    debugPrint('[PenScan] U14 E4: kontrola dvojího zápisu selhala: $e');
  }
}

/// Výsledek [importPenScanDoses].
class PenScanImportResult {
  const PenScanImportResult({
    required this.newCount,
    required this.dupCount,
    required this.inserted,
    required this.suspectedPrimeCount,
  });

  /// Počet nově uložených řádků.
  final int newCount;

  /// Počet záznamů skenu, které už v DB byly (z dřívějších skenů).
  final int dupCount;

  /// Nově uložené dávky (s klíčem, pod kterým se skutečně uložily) —
  /// pro odečet náplně, přepočet IOB a M264b.
  final List<InsulinDose> inserted;

  /// Kolik nově uložených dávek má „dvojče" (stejné pero i množství
  /// do [kPenScanMatchWindow]), které ještě není označené jako prostřik.
  final int suspectedPrimeCount;

  /// M09 (Q7 B): zobrazit hlášku `penScanPrimeHint` (ARB — „dva stejné
  /// záznamy během minuty — jeden je nejspíš prostřik, označ ho")?
  bool get showPrimeHint => suspectedPrimeCount > 0;
}

/// ⭐ K-RUN-1 (29. 10. 2026, majitel „za me ano"): stejné pero + stejné
/// jednotky (+ okno [kPenScanMatchWindow] u volajícího) = TATÁŽ fyzická
/// dávka. ⛔ Typ inzulinu se už neporovnává — po přepnutí typu pera (výměna
/// náplně rychlý ↔ bazál) by se stará dávka přečtená přes hranici minuty
/// nepoznala a uložila se ZNOVU s novým typem (dvojí zápis ⇒ IOB).
bool _samePenRecord(
  InsulinDose dose, {
  required String? penSerial,
  required double amount,
}) =>
    penSerial != null && penSerial == dose.penSerial && amount == dose.amount;

Duration _absDiff(DateTime a, DateTime b) => a.difference(b).abs();

/// M09 (Q7 B / K2-6): dedup + vložení dávek jednoho skenu pera.
///
/// Zpracovává od nejnovější dávky (kvůli M16 a F1 — návrh bolusu se
/// přiřadí NEJNOVĚJŠÍ nové rapid dávce). Viz blokový komentář výše.
Future<PenScanImportResult> importPenScanDoses({
  required InsulinDoseDao dao,
  required List<InsulinDose> doses,
  required int userId,
  int? pendingSuggestionId,
}) async {
  final sorted = [...doses]
    ..sort((a, b) => b.timestamp.compareTo(a.timestamp));

  final insertedIds = <int>{}; // localId řádků vložených TÍMTO skenem
  final claimedIds = <int>{}; // localId řádků z dřívějších skenů už spárované
  final inserted = <InsulinDose>[];
  // Pro hlášku: ke každé nově uložené dávce, jestli má blízké „dvojče"
  // z dřívějšího skenu, které ještě není označené jako prostřik.
  final hasEarlierTwin = <bool>[];

  var newCount = 0;
  var dupCount = 0;
  var consecutiveDups = 0;
  var suggestionAssigned = false;

  for (var i = 0; i < sorted.length; i++) {
    final dose = sorted[i];
    final ser = dose.penSerial;

    // Kandidáti z dřívějších skenů.
    final candidates = <InsulinDoseRow>[];
    final byKey = await dao.findByIdempotencyKey(dose.idempotencyKey);
    if (byKey != null) candidates.add(byKey);
    if (ser != null && ser.isNotEmpty) {
      final near = await dao.getByTimeRange(
        from: dose.timestamp.subtract(kPenScanMatchWindow),
        to: dose.timestamp.add(kPenScanMatchWindow),
      );
      for (final r in near) {
        // ⭐ K-RUN-1 (29. 10. 2026): ⛔ bez porovnání typu — stará dávka si
        // nechá svůj původní typ (řádek se jen spáruje, nepřepisuje se).
        if (r.penSerial == ser &&
            r.amount == dose.amount &&
            !candidates.any((c) => c.localId == r.localId)) {
          candidates.add(r);
        }
      }
    }
    final earlierTwin = candidates.any(
      (r) =>
          !insertedIds.contains(r.localId) &&
          !r.isDeleted &&
          !r.isPrime &&
          r.penSerial == ser &&
          r.amount == dose.amount, // ⭐ K-RUN-1: ⛔ bez typu
    );
    candidates
      ..removeWhere(
        (r) =>
            insertedIds.contains(r.localId) || claimedIds.contains(r.localId),
      )
      ..sort(
        (a, b) => _absDiff(a.timestamp, dose.timestamp)
            .compareTo(_absDiff(b.timestamp, dose.timestamp)),
      );

    InsulinDoseRow? match;
    for (final c in candidates) {
      final dist = _absDiff(c.timestamp, dose.timestamp);
      // Řádek, ke kterému má jiný (ještě nezpracovaný) záznam skenu blíž,
      // patří jemu — jinak by se při re-skenu dvě dávky „prohodily" a jedna
      // by se uložila podruhé.
      final reservedForOther = sorted.skip(i + 1).any(
            (o) =>
                _samePenRecord(
                  o,
                  penSerial: c.penSerial,
                  amount: c.amount,
                ) &&
                _absDiff(c.timestamp, o.timestamp) < dist,
          );
      if (!reservedForOther) {
        match = c;
        break;
      }
    }

    if (match != null) {
      claimedIds.add(match.localId);
      dupCount++;
      consecutiveDups++;
      // ⛔ M16 — záměr majitele, neměnit.
      if (consecutiveDups >= kPenScanStopAfterConsecutiveDuplicates) break;
      continue;
    }
    consecutiveDups = 0;

    // Klíč je v DB `unique()`. Obsazený (patří jinému, nespárovanému řádku —
    // např. přírůstkové čtení bez staršího záznamu téže minuty) ⇒ další
    // volný rozlišený klíč téhož pero+minuta+U.
    var key = dose.idempotencyKey;
    if (byKey != null) {
      key = await _nextFreePenKey(dao, dose);
    }
    final storedDose = key == dose.idempotencyKey
        ? dose
        : InsulinDose(
            amount: dose.amount,
            insulinType: dose.insulinType,
            insulinName: dose.insulinName,
            insulinSubtype: dose.insulinSubtype,
            timestamp: dose.timestamp,
            source: dose.source,
            penSerial: dose.penSerial,
            idempotencyKey: key,
            note: dose.note,
          );

    // F1: přiřaď suggestion id jen první (nejnovější) nové rapid dávce.
    final int? attachSuggestionId =
        (!suggestionAssigned && dose.insulinType == 'rapid')
            ? pendingSuggestionId
            : null;
    if (attachSuggestionId != null) suggestionAssigned = true;
    final now = DateTime.now();
    final localId = await dao.insertDose(
      InsulinDosesTableCompanion.insert(
        localUuid: const Uuid().v4(),
        userId: userId,
        amount: dose.amount,
        insulinType: dose.insulinType,
        insulinName: dose.insulinName,
        insulinSubtype: Value(dose.insulinSubtype),
        timestamp: dose.timestamp,
        source: 'novopen6',
        penSerial: Value(dose.penSerial),
        idempotencyKey: key,
        syncStatus: const Value('pending'),
        createdAtLocal: now,
        updatedAtLocal: now,
        // F1: server nastaví FK insulin_doses.bolus_suggestion_id.
        bolusSuggestionId: Value(attachSuggestionId),
      ),
    );
    insertedIds.add(localId);
    inserted.add(storedDose);
    hasEarlierTwin.add(earlierTwin);
    newCount++;
  }

  // Hláška (Q7 B): nová dávka s dvojčetem z dřívějšího skenu nebo z téhož
  // skenu (stejné pero a množství do kPenScanMatchWindow; K-RUN-1 bez typu).
  var suspected = 0;
  for (var a = 0; a < inserted.length; a++) {
    final d = inserted[a];
    var twin = hasEarlierTwin[a];
    for (var b = 0; !twin && b < inserted.length; b++) {
      if (a == b) continue;
      final o = inserted[b];
      twin = _samePenRecord(
            o,
            penSerial: d.penSerial,
            amount: d.amount,
          ) &&
          _absDiff(o.timestamp, d.timestamp) <= kPenScanMatchWindow;
    }
    if (twin) suspected++;
  }

  // ⭐ B11 (M-089): nově uložené dávky ze skenu pera ⇒ případné zrušení
  // dnešní připomínky dávky (stejný typ a pero, okno 3 h před ní).
  // Best-effort, ⛔ nehází, ⛔ uložení dávek neovlivní.
  for (final d in inserted) {
    await InsulinDoseReminderService.poUlozeniDavkyBezpecne(
      typ: d.insulinType,
      pero: d.penSerial,
      cas: d.timestamp,
      jednotky: d.amount,
      idDavky: d.idempotencyKey, // OPR-1 bod 2: = idempotencyKey řádku
    );
  }

  return PenScanImportResult(
    newCount: newCount,
    dupCount: dupCount,
    inserted: inserted,
    suspectedPrimeCount: suspected,
  );
}

/// Další volný rozlišený klíč (`…#2`, `…#3`, …) téhož pero+minuta+U.
/// Pojistka: nenajde-li se do 50, náhodný UUID (řádek se radši uloží, než
/// aby se dávka tiše ztratila — DK11 „nic nezmizí potichu").
Future<String> _nextFreePenKey(InsulinDoseDao dao, InsulinDose dose) async {
  final ser = dose.penSerial ?? '';
  for (var n = 2; n <= 50; n++) {
    final k = NovoPen6NfcDriver.idempotencyKeyFor(
      penSerial: ser,
      timestamp: dose.timestamp,
      units: dose.amount,
      occurrence: n,
    );
    if (k != dose.idempotencyKey &&
        await dao.findByIdempotencyKey(k) == null) {
      return k;
    }
  }
  return const Uuid().v4();
}
