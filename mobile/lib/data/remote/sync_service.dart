import 'dart:async';
import 'dart:convert';
import 'dart:developer' as dev;
import 'dart:math';

import 'package:dio/dio.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:flutter/foundation.dart';
import 'package:drift/drift.dart';
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart'; // T2-C
import 'package:mobile/core/nutrition/nutrition_values.dart'; // T2-C
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart'; // NEW22
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart'; // B11
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/meal_catalog_photo_sync_service.dart'; // 2026-09-23
import 'package:mobile/core/services/meal_event_photo_service.dart';
import 'package:mobile/core/services/meal_photo_upload_service.dart';
import 'package:mobile/core/services/meal_restore_decision_service.dart'; // 2026-09-23
import 'package:mobile/core/services/notification_center.dart'; // V4-OPRAVY
import 'package:mobile/core/services/pen_config_sync_service.dart'; // M3-003 Vlna D
import 'package:mobile/core/services/post_meal_check_service.dart';
import 'package:mobile/core/services/sensor_reminder_service.dart'; // životnost senzoru
import 'package:mobile/core/services/sensor_session_service.dart'; // životnost senzoru
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_dao.dart'; // NEW-MOB-05
import 'package:mobile/data/local/dao/sync_queue_dao.dart'; // V2b-M1 (M30)
import 'package:mobile/data/remote/generace_uctu_pozadavku.dart'; // NEW-MOB-01
import 'package:mobile/data/remote/sync_outcome.dart';
import 'package:shared_preferences/shared_preferences.dart'; // Q11 i) (V2b-M1)
import 'package:uuid/uuid.dart';

/// Result of a single sync cycle.
class SyncResult {
  final int pushed;
  final int pulled;
  final bool skipped;
  final String? error;
  final String details;

  // O-02 (Codex audit 2026-07): agregovaný per-doména výsledek. `fullSuccess`
  // je true JEN když všechny domény prošly (žádná spolknutá dílčí chyba).
  // `partial` = doběhlo, ale ≥1 doména selhala. `blockedCount` = dead-letter
  // položky (L-04), které vyžadují pozornost. `outcome` nese detail per doména
  // (null u skipped/offline). Zpětně kompatibilní — starší volání beze změny.
  final SyncOutcome? outcome;
  final bool fullSuccess;
  final bool partial;
  final int blockedCount;

  const SyncResult({
    this.pushed = 0,
    this.pulled = 0,
    this.skipped = false,
    this.error,
    this.details = '',
    this.outcome,
    this.fullSuccess = false,
    this.partial = false,
    this.blockedCount = 0,
  });

  const SyncResult.skipped()
      : pushed = 0,
        pulled = 0,
        skipped = true,
        error = null,
        details = 'Another sync in progress',
        outcome = null,
        fullSuccess = false,
        partial = false,
        blockedCount = 0;
}

/// ⭐ U2-2 (7. 10. 2026): jak dopadlo „Zkusit odeslat znovu".
enum StavOdeslaniZnovu {
  /// Sync proběhl (i částečně) — počty níž platí.
  hotovo,

  /// Synchronizace už běží ⇒ tenhle pokus se nespustil (výsledek přinese
  /// běžící sync).
  bezi,

  /// Bez připojení ⇒ položky jsou zpátky ve frontě a odejdou po připojení.
  offline,

  /// Sync skončil chybou (síť / server) ⇒ nic se nesmazalo.
  chyba,
}

/// ⭐ U2-2 (7. 10. 2026): výsledek „Zkusit odeslat znovu" pro hlášku
/// „odesláno N / blokováno: důvod" (DK11 — tlačítko dřív nedalo odezvu).
class VysledekOdeslaniZnovu {
  const VysledekOdeslaniZnovu({
    required this.stav,
    this.vraceno = 0,
    this.odeslano = 0,
    this.blokovano = 0,
    this.duvodBlokace,
    this.ceka = 0,
    this.duvodCekani,
    this.chyba,
  });

  final StavOdeslaniZnovu stav;

  /// Kolik trvale odmítnutých (dead-letter) položek se vrátilo do fronty.
  final int vraceno;

  /// Kolik z vrácených položek a čekajících vazeb dávek po syncu z fronty
  /// zmizelo (= server je přijal).
  final int odeslano;

  /// Kolik položek je po syncu pořád trvale odmítnutých (mimo rozdíly
  /// katalogu, které čekají na rozhodnutí).
  final int blokovano;

  /// `last_error` první blokované položky (panel ho přeloží lidsky).
  final String? duvodBlokace;

  /// Kolik záměrů vazby dávky k jídlu pořád čeká.
  final int ceka;

  /// `last_error` (kód důvodu) prvního čekajícího záměru.
  final String? duvodCekani;

  /// Text chyby syncu (jen [StavOdeslaniZnovu.chyba]).
  final String? chyba;
}

/// ⭐ Q11 i) (V2b-M1, MU01): položka katalogu, u které se při JEDNORÁZOVÉM
/// porovnání telefon × server našel rozdíl. U starých položek nejde poznat,
/// jestli v telefonu leží neodeslaná úprava, nebo jestli se mezitím změnil
/// server ⇒ ⛔ nerozhoduje se potichu, uživatel dostane otázku „co platí?".
/// Čeká v `sync_queue` (`entity_type = 'meal_rozdil'`, serverové hodnoty
/// v `last_error` jako JSON) — ⛔ bez změny schématu Drift.
class RozdilKatalogu {
  const RozdilKatalogu({
    required this.queueId,
    required this.localMealId,
    required this.nazev,
    required this.telefon,
    required this.server,
  });

  /// `sync_queue.id` řádku s rozdílem.
  final int queueId;

  /// `meals.id` položky katalogu.
  final int localMealId;

  /// Název položky v telefonu (pro titulek otázky).
  final String nazev;

  /// Hodnoty v telefonu (klíče viz [SyncService.hodnotyJidlaKatalogu]).
  final Map<String, Object?> telefon;

  /// Hodnoty na serveru (stejné klíče).
  final Map<String, Object?> server;

  /// Klíče polí, ve kterých se telefon a server liší.
  List<String> get lisiciSePole =>
      SyncService.rozdilnaPoleKatalogu(telefon, server);
}

/// ⭐ PA-P1 (O48 / O138 B, 27. 9. 2026): jedna položka `rejected_items`
/// z dávkového příjmu glykémií / dávek inzulinu.
///
///  * `duvod` — `reason` (může chybět ⇒ `''`); speciální důvody oprav
///    (`dose_deleted`, `edited_amount_exceeds_100_units`) beze změny,
///  * `kod` — `code` (`out_of_range`, `future_timestamp`, `invalid_item`,
///    `unknown_source`); starý server ho neposílá ⇒ `null`,
///  * `trvale` — `permanent == true` (opakované odeslání nepomůže) ⇒
///    položka se přestane posílat a ukáže se (⚠), ⛔ nemaže se. Chybí /
///    `false` ⇒ zůstává ve frontě jako dřív.
typedef OdmitnutaPolozka = ({String duvod, String? kod, bool trvale});

/// Push-then-pull sync engine with mutex, retry, and cursor-based pull.
///
/// Sync safety rules (ZADANI 6.2):
/// - One sync at a time (mutex)
/// - Reentrant (safe to call again at any time)
/// - Crash-safe (idempotency_key on server prevents duplicates)
/// - Uses server time, not device clock
///
/// Conflict handling:
/// - Každý záznam má local_uuid + idempotency_key
/// - Server: duplicate idempotency_key → HTTP 200 (idempotentní)
/// - Editace stejného záznamu z více zařízení → server wins
/// - Paralelní použití PWA + Android → dva různé záznamy (různé UUID) → OK
///
/// Push ordering (CRITICAL):
/// 1. await pushLocalMeals()    — MUST complete first (assigns server_id)
/// 2. await pushMealEvents()    — needs meal.serverId from step 1
/// 3. await pushGlucose()
/// 4. await pushInsulin()
/// 5. pullAll()
class SyncService {
  /// Surové Dio (sdílené s appkou). ⛔ V syncu volat přes [_dio] — ten
  /// každý požadavek váže na účet (NEW-MOB-01).
  final Dio _dioSurovy;

  /// ⭐ NEW-MOB-01 (Q1 B): všechny HTTP požadavky syncu jdou přes tenhle
  /// obal. Před odesláním i po odpovědi ověří generaci účtu; změnil-li se
  /// účet, vyhodí `DioException(cancel)` ⇒ odpověď předchozího účtu se ⛔
  /// nezapíše do DB a záznam zůstane čekat. Zápisy (POST/PUT/PATCH/DELETE)
  /// navíc nesou generaci v `extra` ⇒ `AuthInterceptor` je po načtení
  /// tokenu jiného účtu zastaví.
  late final _DioVazanyNaUcet _dio =
      _DioVazanyNaUcet(_dioSurovy, () => _generaceBehu);

  /// ⭐ NEW-MOB-01: generace účtu zachycená na začátku [sync] (`null` mimo
  /// běh — pak se požadavek váže na generaci v okamžiku odeslání).
  int? _generaceBehu;
  final AppDatabase _db;
  final ConnectivityService _connectivity;
  final UserSettingsService _settings;
  final GlucoseReadingDao _glucoseDao;
  final InsulinDoseDao _insulinDao;

  // 2026-09-23: čekárna „obnovit dřív smazané jídlo?". Sync sem řádek jen
  // ODLOŽÍ (na pozadí se není koho zeptat) — rozhoduje uživatel z katalogu.
  final MealRestoreDecisionService _mealRestore;

  // 2026-09-23: fotky POLOŽEK KATALOGU — fronta uploadu + stažení při pullu
  // (stejný vzor jako fotky meal_eventů). Fotka je bonus, položka je data:
  // každé volání je best-effort a ⛔ nikdy neshodí sync.
  final MealCatalogPhotoSyncService _catalogPhotos;

  bool _isSyncing = false;

  /// ⭐ U2-2: kdy naposledy proběhlo samo-dohledání serverových id dávek
  /// pro čekající vazby (strop [_vazbyDohledatJednouZa]; „Zkusit odeslat
  /// znovu" ho nuluje).
  DateTime? _posledniDohledaniVazeb;
  // AUD7-010 (Codex audit #7): TŘI oddělené značky freshness.
  // `_lastSyncTime` = lastCompleted — poslední DOKONČENÝ cyklus (i částečný).
  // Persistováno v `last_sync_timestamp`; pohání „čas synchronizace" badge na
  // dashboardu (+ pending_sync_indicator). Posouvá se po KAŽDÉM doběhu, i když
  // klinická doména selhala — proto NESMÍ řídit klinickou čerstvost.
  DateTime? _lastSyncTime;
  // `_lastFullSyncTime` = lastFullSuccess — poslední cyklus, kde VŠECHNY domény
  // prošly. Persistováno ZVLÁŠŤ v `last_full_sync_timestamp` (AUD7-010). Pohání
  // 48h okno pull jídel (_pullMealEvents) + detekci prvního syncu (klinická
  // čerstvost). Po restartu se NIKDY neodvozuje z lastCompleted — načítá se z
  // vlastního klíče, nebo je null (→ deep-backfill). Bez toho by částečný sync
  // po restartu vypadal jako plný a zkrátil opakovací okno editací jídla.
  DateTime? _lastFullSyncTime;
  // O-02: „poslední pokus" (bez ohledu na výsledek) — pro debounce dashboardu,
  // aby throttle fungoval i po částečném selhání (lastSyncTime se tehdy
  // NEposune, tak by se jinak sync spouštěl při každém re-mountu).
  DateTime? _lastSyncAttempt;
  // AUD8-007 (audit #8, 2026-07): umí tenhle server v2 change-feed?
  //   null  = v tomto běhu procesu ještě netestováno
  //   true  = poslední pokus prošel (celá historie + tombstones)
  //   false = server/proxy v2 nemá (404) nebo vrací nesmysl
  // Legacy okénkové pully NEJSOU náhrada: mají 90denní okno a NENESOU
  // tombstones (smazané záznamy). Dokud je tohle false, věta „mám kompletní
  // historii" NEPLATÍ a cyklus NESMÍ posunout lastFullSuccess.
  bool? _serverSupportsChangeFeedV2;
  StreamSubscription<bool>? _connectivitySub;

  final _syncingController = StreamController<bool>.broadcast();
  final _lastSyncController = StreamController<DateTime?>.broadcast();

  // O-02: agregovaný per-doména výsledek posledního běhu + stream pro UI.
  // `_activeOutcome` žije JEN po dobu jednoho běhu `sync()`. Reentrancy je
  // vyloučena mutexem `_isSyncing` (viz sync()) → sdílené pole je bezpečné a
  // šetří protahování parametru přes ~20 push/pull metod (stejný vzor jako
  // `log` StringBuffer). Dílčí kroky hlásí stav přes `_domainOk`/`_domainFail`.
  final _outcomeController = StreamController<SyncOutcome>.broadcast();
  SyncOutcome? _activeOutcome;
  SyncOutcome? _lastOutcome;

  /// In-memory sync log — last 20 entries for debug screen.
  final List<String> _syncLog = [];
  static const _maxLogEntries = 20;

  /// Access to sync log for debug screen.
  List<String> get syncLog => List.unmodifiable(_syncLog);

  void _addLog(String entry) {
    final timestamp = DateTime.now().toIso8601String().substring(11, 19);
    _syncLog.add('[$timestamp] $entry');
    if (_syncLog.length > _maxLogEntries) {
      _syncLog.removeAt(0);
    }
  }

  /// Max retry attempts per push item.
  static const int _maxRetries = 3;

  /// Base delay for exponential backoff.
  static const Duration _baseDelay = Duration(seconds: 1);

  static const _uuid = Uuid();

  SyncService({
    required Dio dio,
    required AppDatabase db,
    required ConnectivityService connectivity,
    required UserSettingsService settings,
    required GlucoseReadingDao glucoseDao,
    required InsulinDoseDao insulinDao,
    MealRestoreDecisionService? mealRestore,
    MealCatalogPhotoSyncService? catalogPhotos,
  })  : _dioSurovy = dio,
        _db = db,
        _connectivity = connectivity,
        _settings = settings,
        _glucoseDao = glucoseDao,
        _insulinDao = insulinDao,
        _mealRestore =
            mealRestore ?? MealRestoreDecisionService(dio: dio, db: db),
        _catalogPhotos =
            catalogPhotos ?? MealCatalogPhotoSyncService(dio: dio);

  /// Whether a sync is currently running.
  bool get isSyncing => _isSyncing;

  /// Stream that emits true/false when sync starts/stops.
  Stream<bool> get syncingStream => _syncingController.stream;

  /// Timestamp POSLEDNÍ DOKONČENÉ synchronizace (foreground; plný i částečný
  /// úspěch; null = nikdy). BUG2 (2026-07): tohle čte dashboard badge „čas od
  /// poslední synchronizace" (+ pending_sync_indicator) a je persistováno do
  /// `last_sync_timestamp`. Dřív (O-02) se posouvalo JEN při plném úspěchu,
  /// jenže nově přidaný v2 change-feed při nedostupném endpointu shazoval
  /// fullSuccess každý cyklus → badge zmizel. Kurzor PLNÉHO úspěchu (okno pull
  /// jídel) je nyní `_lastFullSyncTime`.
  DateTime? get lastSyncTime => _lastSyncTime;

  /// Stream of last (full-success) sync time updates.
  Stream<DateTime?> get lastSyncStream => _lastSyncController.stream;

  /// O-02: čas posledního POKUSU o sync (bez ohledu na výsledek; null = nikdy).
  /// Vhodné pro debounce/throttle (na rozdíl od [lastSyncTime], které nese jen
  /// poslední PLNÝ úspěch a po částečném selhání se neposune).
  DateTime? get lastSyncAttempt => _lastSyncAttempt;

  /// AUD7-010: true když poslední DOKONČENÝ cyklus NEBYL plný úspěch (některá
  /// doména — např. klinická glukóza/inzulín — selhala; nebo ještě žádný plný
  /// úspěch nenastal, ale už něco doběhlo). Odolné vůči restartu — porovnává
  /// PERSISTOVANÉ značky lastCompleted vs lastFullSuccess (ne jen in-memory
  /// [lastOutcome], které je po restartu null). Dashboard badge to používá k
  /// signalizaci „synchronizováno, ale ne úplně".
  bool get lastCompletedWasPartial {
    final completed = _lastSyncTime;
    if (completed == null) return false; // nikdy nedoběhlo
    final full = _lastFullSyncTime;
    return full == null || completed.isAfter(full);
  }

  /// O-02: per-doména výsledek posledního běhu (null = ještě neběžel).
  SyncOutcome? get lastOutcome => _lastOutcome;

  /// AUD8-007: stav schopnosti serveru „v2 change-feed" (viz pole).
  /// `false` znamená, že poslední cyklus jel JEN na legacy oknech — bez
  /// tombstones a jen ~90 dní zpět. UI to smí použít k pravdivé hlášce
  /// „historie nemusí být úplná"; sync sám kvůli tomu neselže (fail-open).
  bool? get serverSupportsChangeFeedV2 => _serverSupportsChangeFeedV2;

  /// AUD8-007: v2 change-feed není k dispozici → doména SELHALA.
  ///
  /// Proč failem a ne tichým OK: legacy since-pully těchto streamů sice běží
  /// dál (uživatel data VIDÍ — fail-open na čtení), ale nesou jen 90denní
  /// okno a NEUMÍ tombstones. Kdyby se cyklus označil za plný úspěch, posunul
  /// by se `lastFullSuccess` a appka by tvrdila „mám kompletní historii",
  /// přestože smazané záznamy se nikdy nepropsaly. Fail zde NEZASTAVÍ sync —
  /// jen sundá značku plného úspěchu (badge „čas synchronizace" jede dál z
  /// `lastCompleted`, viz AUD7-010).
  void _changeFeedUnavailable(String reason, {int pulled = 0}) {
    _serverSupportsChangeFeedV2 = false;
    _domainFail('change_feed', reason, pulled: pulled);
  }

  /// O-02: stream agregovaných výsledků — UI umí varovat „část syncu selhala".
  Stream<SyncOutcome> get outcomeStream => _outcomeController.stream;

  /// O-02: doména hlásí ÚSPĚCH do agregátoru (no-op mimo běh sync()).
  void _domainOk(String domain, {int pushed = 0, int pulled = 0}) {
    _activeOutcome?.recordOk(domain, pushed: pushed, pulled: pulled);
  }

  /// O-02: doména hlásí CHYBU do agregátoru (místo tichého spolknutí + return
  /// 0). Jeden neúspěšný krok NEZASTAVÍ ostatní — jen se poctivě zaznamená.
  void _domainFail(String domain, String error, {int pushed = 0, int pulled = 0}) {
    _activeOutcome?.recordFail(domain, error, pushed: pushed, pulled: pulled);
  }

  /// ⭐ V2b-OPRAVY (revize V2b bod 4, DK11): izolace jednoho kroku syncu.
  ///
  /// Nové kroky V2b (úpravy katalogu, úpravy záznamů jídel, porovnání Q11 i),
  /// vazby dávek) chytaly jen `DioException`. Jiná výjimka (SQLite,
  /// `TypeError`/`FormatException` v JSON, `StateError`) propadla do vrchního
  /// `catch` a PŘESKOČILA zbytek cyklu — včetně odeslání glukózy a inzulinu.
  /// Teď se chyba kroku jen poctivě zaznamená (`_domainFail`, sync je pak
  /// částečný) a sync pokračuje dalším krokem.
  Future<int> _izolovanyKrok(
    String domena,
    StringBuffer log,
    Future<int> Function() krok,
  ) async {
    try {
      return await krok();
    } catch (e) {
      dev.log('Sync krok $domena selhal (izolováno): $e');
      log.writeln('$domena: krok selhal (izolováno): $e');
      _addLog('$domena step error (isolated): $e');
      _domainFail(domena, 'step error: $e');
      return 0;
    }
  }

  /// O-02: finalizace outcome při TVRDÉM přerušení syncu (top-level výjimka).
  /// Publikuje snapshot i „poslední částečný úspěch", ať UI nezůstane bez
  /// signálu. `lastSyncTime` se NEmění (to je jen pro plný úspěch).
  Future<SyncOutcome> _finalizeAbortedOutcome(SyncOutcome outcome) async {
    try {
      outcome.blockedCount = await _db.syncQueueDao.countDead();
    } catch (_) {
      // DB nedostupná — ponech 0.
    }
    outcome.finishedAt = DateTime.now().toUtc();
    _lastOutcome = outcome;
    try {
      await _settings.setLastPartialSync(outcome.finishedAt!);
    } catch (_) {}
    _outcomeController.add(outcome);
    return outcome;
  }

  /// Start listening to connectivity changes.
  /// Triggers sync when connectivity is restored.
  void startListening() {
    _connectivitySub = _connectivity.onConnectivityChanged.listen((online) {
      if (online) {
        dev.log('Connectivity restored — triggering sync');
        sync();
      }
    });
  }

  /// Load persisted last sync timestamp.
  Future<void> loadLastSync() async {
    _lastSyncTime = await _settings.getLastSyncTimestamp(); // lastCompleted
    // AUD7-010: lastFullSuccess se načítá z VLASTNÍHO klíče (nebo null). NIKDY
    // se neodvozuje z lastCompleted — jinak by částečný sync před restartem
    // vypadal jako plný a zkrátil 48h okno pull jídel / falešně tvrdil čerstvá
    // klinická data. null = zatím žádný plný úspěch → meal pull jede deep-backfill.
    _lastFullSyncTime = await _settings.getLastFullSync();
    _lastSyncAttempt = await _settings.getLastSyncAttempt(); // O-02 (lastAttempt)
    _lastSyncController.add(_lastSyncTime);
  }

  /// Run a full syncAll cycle.
  /// Returns [SyncResult.skipped] if another sync is already running.
  Future<SyncResult> sync({Duration? glucoseLookback}) async {
    debugPrint(
        '=== SYNC CALLED (isSyncing=$_isSyncing, online=${_connectivity.isOnline}) ===',);
    if (_isSyncing) return const SyncResult.skipped();
    if (!_connectivity.isOnline) {
      debugPrint('=== SYNC ABORTED: offline ===');
      return const SyncResult(error: 'offline');
    }

    _isSyncing = true;
    _syncingController.add(true);
    // ⭐ NEW-MOB-01 (Q1 B): generace účtu pro celý běh. Změní-li se účet
    // (odhlášení / přihlášení jiného), další kroky ⛔ neodejdou a běh skončí
    // dřív, než zapíše značky syncu do úložiště nového účtu.
    final generaceBehu = AccountScope.currentGeneration;
    _generaceBehu = generaceBehu;

    // O-02: založ agregátor pro tento běh (mutex výše zaručuje 1 běh naráz).
    final outcome = SyncOutcome();
    _activeOutcome = outcome;
    final stopwatch = Stopwatch()..start();
    final log = StringBuffer();
    _addLog('Sync started');
    debugPrint('=== SYNC STARTED ===');
    // O-02: „poslední pokus" zaznamenej hned na začátku (nezávisle na výsledku).
    _lastSyncAttempt = outcome.startedAt;
    await _settings.setLastSyncAttempt(outcome.startedAt);
    try {
      // Load persisted markers if not loaded yet (lazy-init pojistka).
      _lastSyncTime ??= await _settings.getLastSyncTimestamp(); // lastCompleted
      // AUD7-010: lastFullSuccess z VLASTNÍHO klíče (nebo null) — NIKDY z
      // lastCompleted (viz loadLastSync), jinak by se full odvodil z partial.
      _lastFullSyncTime ??= await _settings.getLastFullSync();

      var totalPushed = 0;
      var totalPulled = 0;

      // ⭐ M65 (V4-F1): položky, které starší verze vyřadila jen kvůli
      // výpadku serveru, zpátky do fronty (idempotentní, levné).
      await _vratitObetiVypadku(log);
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // CRITICAL: Push ordering matters! Meals MUST complete before meal_events
      // because meal_events reference meal.serverId which is only available
      // after the meal has been pushed and the server assigns an ID.
      // Using sequential await — NEVER Future.wait() for steps 1+2.

      // Sprint 7 FIX-3: Retry server DELETE for locally soft-deleted meals
      // BEFORE pull, otherwise pull would resurrect them with isActive=true.
      final mlDeleted = await _pushDeletedMeals(log);
      totalPushed += mlDeleted;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 1. Push local meals FIRST — wait for server_id assignment
      final mlPushed = await _pushLocalMeals(log);
      totalPushed += mlPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 1a. ⭐ MU01 / Q11 (V2b-M1): ÚPRAVY položek katalogu (sacharidy, porce,
      // název, oblíbené) z trvalé fronty — PO založení (potřebuje serverId)
      // a PŘED pullem katalogu, ať ho pull nepřepíše starou serverovou verzí.
      // V2b-OPRAVY (revize V2b bod 4, DK11): izolováno — výjimka mimo Dio
      // (SQLite, JSON…) ⛔ nesmí přeskočit zbytek syncu (glukóza, inzulin).
      final mlUpdated = await _izolovanyKrok(
        'meals',
        log,
        () => _pushUpravyJidelKatalogu(log),
      );
      totalPushed += mlUpdated;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 1b. 2026-09-23: fotky POLOŽEK KATALOGU (přání majitele: „katalog ať
      // se synchronizuje CELÝ, i s fotkami"). MUSÍ běžet AŽ po _pushLocalMeals
      // (potřebuje meal.serverId) a PŘED _pullMealsCatalog (ať pull nestáhne
      // zpět fotku, která se má právě smazat). Best-effort + fronta v
      // SharedPreferences (retry) — ⭐ selhání fotky NIKDY nerozbije sync
      // jídel ani nesáhne na položku samotnou.
      try {
        final catalogPhotosUp =
            await _catalogPhotos.processPending(_db.mealDao);
        if (catalogPhotosUp > 0) {
          log.writeln('Uploaded $catalogPhotosUp catalog photo(s)');
          _addLog('Uploaded $catalogPhotosUp catalog photo(s)');
        }
        _domainOk('catalog_photos', pushed: catalogPhotosUp);
      } catch (e) {
        dev.log('Catalog photo sync error (ignored): $e');
        _domainFail('catalog_photos', 'upload error: $e');
      }

      // 2-. ⭐ M29 / Q2f (V2a-M2): smazání záznamů jídel z historie (i offline)
      // PŘED pushem záznamů — smazaný záznam se nemá nejdřív založit.
      final meDeleted = await _pushDeletedMealEvents(log);
      totalPushed += meDeleted;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 2. Push meal events AFTER meals — now meal.serverId is available
      // V2b-OPRAVY bod 4: izolováno (nové DB kroky FOOD04 uvnitř).
      final mePushed = await _izolovanyKrok(
        'meal_events',
        log,
        () => _pushMealEvents(log),
      );
      totalPushed += mePushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 2b. Foto k jídlu (2026-07): nahraj lokální fotky jídel k právě
      // synchronizovaným meal_eventům (per-event foto logging na server).
      // MUSÍ běžet AŽ po _pushMealEvents (potřebuje event.serverId). Best-effort
      // + retry přes SharedPreferences frontu — selhání NIKDY nerozbije sync
      // jídel. Lokální foto chování (FoodPhotoService) zůstává beze změny.
      try {
        if (getIt.isRegistered<MealPhotoUploadService>()) {
          final photosUp = await getIt<MealPhotoUploadService>()
              .uploadPending(_db.mealEventDao);
          if (photosUp > 0) {
            log.writeln('Uploaded $photosUp meal-event photo(s)');
            _addLog('Uploaded $photosUp meal-event photo(s)');
          }
          _domainOk('photos', pushed: photosUp);
        }
      } catch (e) {
        dev.log('Meal photo upload error (ignored): $e');
        // O-02: dřív tiché spolknutí → zaznamenej (best-effort, nerozbije sync).
        _domainFail('photos', 'upload error: $e');
      }

      // 3. Push glucose readings
      final glPushed = await _pushGlucoseReadings(log);
      totalPushed += glPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01
      // ⭐ RUN8 B11: úpravy / smazání ruční glykémie z Deníku (až PO
      // založení — nově založený záznam už server zná).
      totalPushed += await _pushRucniGlykemieZmeny(log);
      _hlidatUcetBehu(generaceBehu);

      // 4. Push insulin doses
      final inPushed = await _pushInsulinDoses(log);
      totalPushed += inPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 4a. GB-012 (S1): v2 change-feed pull (glucose + insulin + meal_events).
      // Cursor-based, paginates through has_more, INCLUDES tombstones → the
      // full-history + delete-propagation pull that guarantees
      // "new phone + login = same data" (fresh login has an empty cursor → the
      // server streams EVERYTHING from the start). Runs AFTER the glucose/
      // insulin pushes (so just-pushed rows exist server-side and get linked by
      // idempotency_key, not duplicated) and BEFORE the legacy since-pulls of
      // these 3 streams, so those become cheap no-ops (rows found by serverId).
      // The legacy pulls are kept as a recent-window safety net (see rule 7).
      final v2Pulled = await _pullChangesV2(log);
      totalPulled += v2Pulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 4. Pull meal events (since last_sync)
      final mePulled = await _pullMealEvents(log);
      totalPulled += mePulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 5-. Pull categories — ⭐ PA-P5 / V5-7: PŘED katalogem jídel (dřív
      // krok 6 až po něm). Pull katalogu překládá serverové `category_id`
      // na lokální id kategorie; bez stažených kategorií by nový telefon
      // dostal jídla bez kategorie až do dalšího syncu. Izolováno jako
      // katalog: výjimka mimo Dio ⛔ nesmí přeskočit zbytek syncu.
      final catPulled = await _izolovanyKrok(
        'meals',
        log,
        () => _pullCategories(log),
      );
      totalPulled += catPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 5. Pull meals catalog
      // V2b-OPRAVY bod 4: izolováno (porovnání Q11 i) s jsonEncode/DB).
      final mlPulled = await _izolovanyKrok(
        'meals',
        log,
        () => _pullMealsCatalog(log),
      );
      totalPulled += mlPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 5a. ⭐ FOOD05 (V2a-M2): katalog je stažený ⇒ záznamy jídel, které
      // dorazily dřív než jejich katalogové jídlo (záporná značka), dostanou
      // lokální PK. Best-effort — nesmí shodit sync.
      try {
        final zhojeno = await _dohojitMealIdZaznamu();
        if (zhojeno > 0) log.writeln('Meal events: $zhojeno meal_id healed');
      } catch (e) {
        dev.log('meal_id heal error (ignored): $e');
      }

      // 6. (Pull categories — přesunuto před krok 5, PA-P5 / V5-7.)

      // 7. Pull glucose readings (since last_sync)
      final glPulled = await _pullGlucoseReadings(
        log,
        glucoseLookback: glucoseLookback,
      );
      totalPulled += glPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 8. Pull insulin doses (since last_sync)
      final inPulled = await _pullInsulinDoses(log);
      totalPulled += inPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 8a. ⭐ M30 / Q4 A (V2b-M1): ruční přiřazení dávky k jídlu z fronty.
      // AŽ po pullech: dávka odeslaná batchem dostane serverové id teprve
      // navázáním z pullu (idempotency_key) a jídlo po pushi záznamů.
      // V2b-OPRAVY bod 4: izolováno.
      final linkPushed = await _izolovanyKrok(
        'insulin_link',
        log,
        () => _pushVazbyDavek(log),
      );
      totalPushed += linkPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 9. M257b: Push pending rescue events + pull from server
      final rescPushed = await _pushRescueEvents(log);
      totalPushed += rescPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01
      final rescPulled = await _pullRescueEvents(log);
      totalPulled += rescPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 10. M295: Push blood pressure readings
      final bpPushed = await _pushBloodPressure(log);
      totalPushed += bpPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 10b. PHASE 2: Push HbA1c + weight readings
      final hba1cPushed = await _pushHba1c(log);
      totalPushed += hba1cPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01
      final weightPushed = await _pushWeight(log);
      totalPushed += weightPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 10d. V3 fix (audit 2026-07): PULL BP/HbA1c/weight ZPĚT ze serveru.
      // Dřív existoval jen push → po reinstalaci / na jiném zařízení / při
      // zápisu z jiného klienta se data nikdy nevrátila do mobilu. Server-wins
      // jen pro už-'synced' řádky (lokální pending edity vyhrávají), upsert dle
      // serverId, kurzor v UserSettingsService — stejně jako rescue/glukóza.
      final bpPulled = await _pullBloodPressure(log);
      totalPulled += bpPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01
      final hba1cPulled = await _pullHba1c(log);
      totalPulled += hba1cPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01
      final weightPulled = await _pullWeight(log);
      totalPulled += weightPulled;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 10c. F4 (logging feature): push generic app-event log (batch).
      final evPushed = await _pushAppEvents(log);
      totalPushed += evPushed;
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // 11. M106: Fill CGM gaps from LLU API if available.
      await _syncCgmHistoryGaps(log);
      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // F3 (logging feature): push local settings cluster (debounced —
      // throttled to once / 5 min unless a settings change forced it).
      // Runs after login (sync() is called post-login) + periodic reconcile.
      // NEVER sends secrets (see AppSettingsSyncService._buildSettingsMap).
      try {
        if (getIt.isRegistered<AppSettingsSyncService>()) {
          final svc = getIt<AppSettingsSyncService>();
          // ⭐ 2026-09-02: DRUHÁ ŠANCE na stažení profilu. Do dneška se
          // `pull()` volal JEDINĚ z průvodce — když ten proběhl offline
          // (letadlo, špatná wifi v ordinaci), prahy alarmů se neobnovily
          // NIKDY a tiše zůstaly výchozí. Tady dostane pull opakovaný pokus
          // po přihlášení i při periodickém syncu; jakmile jednou uspěje, je
          // to no-op (žádná síť navíc). ⛔ Musí být PŘED pushem, aby se
          // ve stejném cyklu odblokovala i záloha nastavení.
          await svc.pullIfNeverRestored();
          await svc.push();
        }
      } catch (e) {
        dev.log('AppSettings push error (ignored): $e');
      }

      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // M3-003 Vlna D: záloha konfigurace per (vč. STAVU NÁPLNĚ) na server.
      // 1) pullIfEmpty — jen když lokálně NENÍ žádné pero (nový telefon /
      //    reinstalace); jinak okamžitě no-op (lokální stav je zdroj pravdy,
      //    protože náplň se odečítá offline z NFC).
      // 2) push — reconcile (throttled 5 min), aby se dohnaly změny, které se
      //    nepovedlo poslat hned (offline při skenu pera).
      try {
        if (getIt.isRegistered<PenConfigSyncService>()) {
          final svc = getIt<PenConfigSyncService>();
          await svc.pullIfEmpty();
          await svc.push();
        }
      } catch (e) {
        dev.log('PenConfig sync error (ignored): $e');
      }

      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // Životnost senzoru — STEJNÝ vzor jako pera výše:
      // 1) pullIfEmpty — jen do prázdna (nový telefon / reinstalace), aby se
      //    neztratilo „senzor nasazen 30. 7., životnost 15 dní",
      // 2) push — reconcile (throttled 5 min) pro změny zadané offline.
      try {
        if (getIt.isRegistered<SensorSessionService>()) {
          final svc = getIt<SensorSessionService>();
          final restored = await svc.pullIfEmpty();
          await svc.push();
          if (restored > 0 && getIt.isRegistered<SensorReminderService>()) {
            // Nový telefon: session se obnovila ze serveru, ale fronta
            // připomínek je prázdná (SharedPreferences se taky nepřenáší) →
            // naplánuj je znovu. Jinak by upozornění „senzoru zbývají 2 dny"
            // po přenosu telefonu tiše zmizelo.
            // ⚠️ VŠECHNY běžící, ne jen „ten poslední" — po obnově na novém
            // telefonu můžou běžet dva senzory a druhý by zůstal bez
            // připomínky.
            await getIt<SensorReminderService>()
                .rescheduleAll(await svc.getActive());
          }
        }
      } catch (e) {
        dev.log('SensorSession sync error (ignored): $e');
      }

      _hlidatUcetBehu(generaceBehu); // NEW-MOB-01

      // Sprint 11: Post-meal smart notifications. Drained at the end of
      // each sync so the user learns about high/hypo CGM 2h after a meal
      // even if they never open the app between meals. The service is
      // registered as a GetIt singleton and self-throttles + no-ops when
      // the toggle is off, so this call is cheap.
      try {
        if (getIt.isRegistered<PostMealCheckService>()) {
          await getIt<PostMealCheckService>().drainPendingAlerts();
        }
      } catch (e) {
        dev.log('PostMealCheck drain error (ignored): $e');
      }

      // ⭐ NEW-MOB-01: poslední kontrola před zápisem značek syncu.
      _hlidatUcetBehu(generaceBehu);

      // O-02: spočti dead-letter (L-04) položky, které vyžadují pozornost.
      outcome.blockedCount = await _db.syncQueueDao.countDead();
      outcome.finishedAt = DateTime.now().toUtc();

      // AUD7-010 (Codex audit #7): TŘI oddělené značky, každá do svého klíče:
      //  • lastCompleted (`_lastSyncTime` → last_sync_timestamp) — posuň VŽDY po
      //    doběhu (i částečném). Pohání „čas synchronizace" badge; jinak by ho
      //    flaky v2 change-feed shazoval každý cyklus a badge by zmizel.
      //  • lastFullSuccess (`_lastFullSyncTime` → last_full_sync_timestamp) —
      //    posuň JEN při plném úspěchu. Pohání 48h okno pull jídel + klinickou
      //    čerstvost; po restartu se čte z vlastního klíče (ne z lastCompleted).
      //  • lastAttempt (`_lastSyncAttempt`) — posunuto na začátku sync() (výše).
      //
      // AUD8-007: druhá, NEZÁVISLÁ pojistka na značku „mám kompletní historii".
      // Hlídá STAV (umí server v2?), ne jen to, jestli někdo nahlásil chybu —
      // kdyby se change_feed kdykoli v budoucnu označil za OK i bez v2 (jako
      // to dělal tichý 404 fallback), značka plného úspěchu se stejně
      // NEPOSUNE. Legacy okno (90 dní, bez tombstones) NIKDY není ekvivalent
      // v2. `null` = ještě netestováno → nechává se projít (fail-open).
      final bool v2CapabilityOk = _serverSupportsChangeFeedV2 != false;
      final bool fullSuccess = outcome.fullSuccess && v2CapabilityOk;
      if (outcome.fullSuccess && !v2CapabilityOk) {
        // Nemá nastat (viz _changeFeedUnavailable → _domainFail), ale kdyby
        // ano, je to nález — ne tichá degradace.
        _addLog('Sync: full success ZAMÍTNUT — server nemá v2 change-feed');
        log.writeln('Sync: fullSuccess withheld — no v2 change-feed');
      }
      // lastCompleted: posuň A PERSISTUJ VŽDY po doběhu (i částečném) — pohání
      // „čas synchronizace" badge (viz komentář u pole).
      _lastSyncTime = outcome.finishedAt;
      await _settings.setLastSyncTimestamp(_lastSyncTime!);
      _lastSyncController.add(_lastSyncTime);
      if (fullSuccess) {
        // AUD7-010: lastFullSuccess — posuň A PERSISTUJ do VLASTNÍHO klíče, ať
        // po restartu přežije odděleně od lastCompleted (48h okno pull jídel +
        // klinická čerstvost). Jen tady, JEN při plném úspěchu.
        _lastFullSyncTime = outcome.finishedAt;
        await _settings.setLastFullSync(_lastFullSyncTime!);
        // Čistý běh → smaž zastaralou chybu (blocked se hlásí zvlášť).
        await _settings.setLastSyncError('');
      } else {
        // Částečný doběh: lastFullSuccess se NEPOSOUVÁ → 48h okno pull jídel se
        // příště zopakuje z posledního PLNÉHO úspěchu (editace jídla se
        // neodloží) a klinická čerstvost zůstane u posledního úplného cyklu.
        await _settings.setLastPartialSync(outcome.finishedAt!);
        await _settings.setLastSyncError(
          'Partial sync: failed=[${outcome.failedDomains.join(",")}] '
          'blocked=${outcome.blockedCount}',
        );
      }
      _lastOutcome = outcome;
      _outcomeController.add(outcome);

      stopwatch.stop();
      final statusWord = fullSuccess
          ? 'completed'
          : 'PARTIAL (${outcome.failedCount} domain(s) failed)';
      final msg = 'Sync $statusWord: pushed=$totalPushed pulled=$totalPulled '
          'blocked=${outcome.blockedCount} '
          'duration=${stopwatch.elapsedMilliseconds}ms '
          '[${outcome.summary()}]';
      debugPrint(
          '=== SYNC $statusWord: pushed=$totalPushed pulled=$totalPulled ===',);
      dev.log(msg);
      log.writeln(msg);
      _addLog(msg);

      return SyncResult(
        pushed: totalPushed,
        pulled: totalPulled,
        details: log.toString(),
        outcome: outcome,
        fullSuccess: fullSuccess,
        partial: !fullSuccess,
        blockedCount: outcome.blockedCount,
      );
    } on _BehZrusenZmenouUctu {
      return _zrusenoZmenouUctu(log, stopwatch);
    } on DioException catch (e) {
      // ⭐ NEW-MOB-01: požadavek zrušený kvůli změně účtu ⛔ není selhání
      // syncu nového účtu — nic do jeho úložiště nezapisovat.
      if (GeneraceUctuPozadavku.jeZmenaUctu(e) ||
          !AccountScope.isCurrent(generaceBehu)) {
        return _zrusenoZmenouUctu(log, stopwatch);
      }
      stopwatch.stop();
      final hasAuth = e.requestOptions.headers.containsKey('Authorization');
      final msg =
          'Sync failed: error=${e.type} status=${e.response?.statusCode} '
          'message=${e.message} url=${e.requestOptions.uri} '
          'hasAuth=$hasAuth '
          'duration=${stopwatch.elapsedMilliseconds}ms';
      dev.log(msg);
      log.writeln(msg);
      _addLog(
          'FAIL: ${e.type} HTTP ${e.response?.statusCode} ${e.requestOptions.uri} auth=$hasAuth',);
      await _settings.setLastSyncError(msg);
      // O-02: top-level abort = tvrdé selhání, NEposouvej lastSyncTime; finalizuj
      // outcome, ať UI dostane signál i při hard failu.
      _domainFail('sync', 'top-level DioException: ${e.type}');
      final failOutcome = await _finalizeAbortedOutcome(outcome);
      return SyncResult(
        error: e.type.toString(),
        details: log.toString(),
        outcome: failOutcome,
        partial: true,
        blockedCount: failOutcome.blockedCount,
      );
    } catch (e) {
      if (!AccountScope.isCurrent(generaceBehu)) {
        return _zrusenoZmenouUctu(log, stopwatch);
      }
      stopwatch.stop();
      final msg = 'Sync failed: error=$e '
          'duration=${stopwatch.elapsedMilliseconds}ms';
      dev.log(msg);
      log.writeln(msg);
      _addLog('FAIL: $e');
      await _settings.setLastSyncError(msg);
      _domainFail('sync', 'top-level error: $e');
      final failOutcome = await _finalizeAbortedOutcome(outcome);
      return SyncResult(
        error: e.toString(),
        details: log.toString(),
        outcome: failOutcome,
        partial: true,
        blockedCount: failOutcome.blockedCount,
      );
    } finally {
      _generaceBehu = null;
      _isSyncing = false;
      _syncingController.add(false);
      _activeOutcome = null;
    }
  }

  /// ⭐ NEW-MOB-01 (Q1 B): účet se od začátku běhu změnil ⇒ ukončit běh
  /// (výjimka [_BehZrusenZmenouUctu] doletí do [sync]).
  void _hlidatUcetBehu(int generaceBehu) {
    if (!AccountScope.isCurrent(generaceBehu)) {
      throw const _BehZrusenZmenouUctu();
    }
  }

  /// ⭐ NEW-MOB-01: běh syncu přerušený změnou účtu. ⛔ Nezapisuje značky
  /// syncu ani chybu do úložiště (to už patří NOVÉMU účtu) a nepublikuje
  /// výsledek do UI nového účtu. Rozpracované záznamy zůstaly ve frontě
  /// (při přepnutí na jiný účet je stejně smazal wipe); další sync začne
  /// načisto.
  SyncResult _zrusenoZmenouUctu(StringBuffer log, Stopwatch stopwatch) {
    stopwatch.stop();
    const msg = 'Sync přerušen: účet se během synchronizace změnil';
    dev.log(msg);
    log.writeln(msg);
    _addLog('ABORT: account changed during sync');
    return SyncResult(
      error: 'account_changed',
      details: log.toString(),
      partial: true,
    );
  }

  // ─── PUSH: Meal events ──────────────────────────────────────────

  Future<int> _pushMealEvents(StringBuffer log) async {
    // Foto k jídlu (2026-07): volitelný uploader (best-effort). Po úspěšném
    // pushi eventu (kdy je mealId jednoznačně LOKÁLNÍ katalogové id) sem
    // zaregistrujeme intent nahrát foto katalogového jídla pro tento event.
    final photoUploader = getIt.isRegistered<MealPhotoUploadService>()
        ? getIt<MealPhotoUploadService>()
        : null;

    // H1 FIX (2026-06): self-heal orphaned meal events. Some meals were
    // inserted locally without a matching sync_queue entry (older
    // NutritionCard path) and would otherwise never be pushed — the user
    // saw them "appear only after a 2nd launch". Re-enqueue any pending
    // meal_event that has no serverId yet and isn't already queued.
    final orphans = await _db.mealEventDao.getUnsyncedWithoutServerId();
    if (orphans.isNotEmpty) {
      // L-04: použij getAllQueued (VČETNĚ dead-letter/backoff položek), jinak by
      // orphan-healer položku skrytou filtrem považoval za „nezařazenou" a
      // znovu ji enqueoval → duplikát + reset dead-letteru.
      final queued = await _db.syncQueueDao.getAllQueued(limit: 500);
      final queuedUuids = queued
          .where((q) => q.entityType == 'meal_event')
          .map((q) => q.entityLocalUuid)
          .toSet();
      var healed = 0;
      for (final ev in orphans) {
        if (queuedUuids.contains(ev.localUuid)) continue;
        await _db.syncQueueDao.enqueue(
          entityType: 'meal_event',
          entityLocalUuid: ev.localUuid,
          operation: 'create',
        );
        healed++;
      }
      if (healed > 0) {
        log.writeln('Push meal_events: re-enqueued $healed orphan(s)');
        _addLog('Healed $healed orphan meal_event(s)');
      }
    }

    // ⭐ FOOD04 / Q11 (V2b-M1): neodeslané ÚPRAVY záznamů jídel (porce, čas)
    // bez položky ve frontě — hlavně úpravy ze starší verze appky, které
    // zkusily jen jednorázový PUT (offline se ztratil) a nechaly řádek
    // `pending` se `serverId`. Zařadí se jako `update`.
    await _zaraditNeodeslaneUpravyZaznamu(log);

    final pending = await _db.syncQueueDao.getPending(limit: 500);
    final mealEvents =
        pending.where((p) => p.entityType == 'meal_event').toList();
    log.writeln('Push meal_events: ${mealEvents.length} pending');
    var count = 0;
    var anyFailed = false; // O-02

    for (final item in mealEvents) {
      final event = await _db.mealEventDao.getByLocalUuid(item.entityLocalUuid);
      if (event == null) {
        await _db.syncQueueDao.deleteById(item.id);
        continue;
      }
      // ⭐ M29 (V2a-M2): čekající smazání řeší [_pushDeletedMealEvents] —
      // smazaný záznam ⛔ nezakládat.
      if (event.isDeleted && event.syncStatus == _stavCekaSmazaniJidla) {
        continue;
      }

      // ⭐ FOOD04 / Q11 (V2b-M1): záznam, který server už má (`serverId`),
      // se ⛔ nezakládá znovu — jeho neodeslaná úprava jde přes PUT.
      if (event.serverId != null) {
        final vysledek = await _pushUpravaZaznamuJidla(item, event, log);
        if (vysledek == true) count++;
        if (vysledek == false) anyFailed = true;
        continue;
      }

      final payload = await _eventToPayload(event);
      final success = await _pushWithRetry(
        path: ApiConstants.mealEventsPath,
        data: payload,
        onSuccess: (serverId) =>
            _potvrditZalozeniZaznamuJidla(event, serverId),
        onDuplicate: (serverId) =>
            _potvrditZalozeniZaznamuJidla(event, serverId),
        queueItem: item,
        log: log,
      );
      if (success) {
        count++;
        // Foto k jídlu (2026-07): event je pushnutý a má serverId → má-li jeho
        // katalogové jídlo lokální foto, zaregistruj intent na upload. Bez
        // fotky = no-op. Vlastní nahrání proběhne v uploadPending (krok 2b).
        if (photoUploader != null) {
          await photoUploader.registerPendingPhotoForMeal(
            localUuid: event.localUuid,
            catalogMealId: event.mealId,
          );
        }
      } else {
        // O-02: push selhal (přechodně zůstal ve frontě, nebo dead-letter).
        anyFailed = true;
      }
    }
    // O-02: hlas výsledek domény do agregátoru (místo tichého return count).
    if (anyFailed) {
      _domainFail('meal_events', 'one or more meal_event pushes failed',
          pushed: count,);
    } else {
      _domainOk('meal_events', pushed: count);
    }
    return count;
  }

  /// ⭐ M29 (V2a-M2): `meal_events.sync_status` záznamu smazaného v historii,
  /// jehož smazání ještě neodešlo (tombstone, `is_deleted = true`).
  static const String _stavCekaSmazaniJidla = 'deleted';

  // ─── ⭐ FOOD04 / Q11 (V2b-M1): úpravy záznamů jídel přes trvalou frontu ───
  //
  // Dřív historie po úpravě porce/času zapsala lokálně `pending` a zkusila
  // JEDEN PUT „fire-and-forget". Bez signálu propadl, nic ho neopakovalo
  // a další pull (server-wins) vrátil 1 porci místo 2 ⇒ historie jídla
  // tvrdila „na 1 porci 6 U" (návrh 6 U místo 3 U). Teď:
  //  * řádek se `serverId` dostane `sync_status = 'pending_update'` a ve
  //    frontě položku `meal_event` / `update`,
  //  * sync ji pošle `PUT /meal-events/{id}` (server po úpravě sám přestaví
  //    historii jídla, V2b-A2),
  //  * potvrdí se JEN tehdy, když se řádek od odeslání nezměnil,
  //  * pull neodeslanou úpravu ⛔ nepřepíše.

  /// `meal_events.sync_status`: úprava záznamu, který server už má, čeká na
  /// odeslání. (Legacy: `pending` se `serverId` znamená totéž.)
  static const String stavCekaUpravaJidla = 'pending_update';

  /// `sync_queue.operation` úpravy (záznamu jídla i položky katalogu).
  static const String operaceUprava = 'update';

  /// Má záznam jídla neodeslanou úpravu (a server ho už zná)?
  static bool jeNeodeslanaUpravaJidla(MealEventRow e) =>
      !e.isDeleted &&
      e.serverId != null &&
      (e.syncStatus == stavCekaUpravaJidla || e.syncStatus == 'pending');

  /// Tělo `PUT /meal-events/{id}` (backend `MealEventUpdate`).
  static Map<String, dynamic> upravaZaznamuJidlaPayload(MealEventRow e) =>
      <String, dynamic>{
        'portion_value': e.portionValue,
        if (e.portionUnit.trim().isNotEmpty) 'portion_unit': e.portionUnit,
        'timestamp': e.eventTime.toUtc().toIso8601String(),
        if (e.note != null) 'note': e.note,
      };

  /// Úpravy se `serverId`, které ve frontě nemají položku ⇒ zařadit.
  Future<void> _zaraditNeodeslaneUpravyZaznamu(StringBuffer log) async {
    final radky = await (_db.select(_db.mealEventsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.serverId.isNotNull() &
                t.syncStatus.isIn(const ['pending', stavCekaUpravaJidla]),
          )
          ..limit(500))
        .get();
    if (radky.isEmpty) return;
    final zarazene = (await (_db.select(_db.syncQueueTable)
              ..where(
                (t) =>
                    t.entityType.equals('meal_event') &
                    t.entityLocalUuid.isIn(radky.map((r) => r.localUuid)),
              ))
            .get())
        .map((q) => q.entityLocalUuid)
        .toSet();
    var pocet = 0;
    for (final r in radky) {
      if (zarazene.contains(r.localUuid)) continue;
      await _db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: r.localUuid,
        operation: operaceUprava,
      );
      pocet++;
    }
    if (pocet > 0) {
      log.writeln('Push meal_events: $pocet neodeslaných úprav zařazeno');
      _addLog('Meal events: $pocet unsent edit(s) re-queued');
    }
  }

  /// Odeslání úpravy záznamu, který server už má.
  /// `true` = odesláno, `false` = selhalo (čeká / trvale odmítnuto),
  /// `null` = nebylo co posílat.
  Future<bool?> _pushUpravaZaznamuJidla(
    SyncQueueRow item,
    MealEventRow event,
    StringBuffer log,
  ) async {
    final sid = event.serverId;
    if (sid == null || !jeNeodeslanaUpravaJidla(event)) {
      // Už potvrzené (nebo smazané serverem) — položka fronty je navíc.
      await _db.syncQueueDao.deleteById(item.id);
      return null;
    }
    final generace = AccountScope.currentGeneration;
    try {
      final resp = await _dio.put(
        '${ApiConstants.mealEventsPath}$sid',
        data: upravaZaznamuJidlaPayload(event),
      );
      final code = resp.statusCode ?? 0;
      if (code == 200 || code == 201 || code == 204) {
        if (!AccountScope.isCurrent(generace)) return false;
        await _potvrditUpravuZaznamuJidla(event);
        _addLog('PUT meal_event $sid → $code');
        return true;
      }
      log.writeln('  PUT meal_event $sid unexpected $code');
      await _db.syncQueueDao.markAttempt(id: item.id, error: 'HTTP $code');
      return false;
    } on DioException catch (e) {
      final code = e.response?.statusCode;
      if (code == 404) {
        // Server záznam nemá (smazaný jinde) ⇒ úpravu nejde doručit;
        // smazání dorazí change feedem. ⛔ Neopakovat donekonečna.
        if (!AccountScope.isCurrent(generace)) return false;
        await _db.transaction(() async {
          await _db.syncQueueDao.deleteById(item.id);
          await (_db.update(_db.mealEventsTable)
                ..where(
                  (t) =>
                      t.localId.equals(event.localId) &
                      t.syncStatus.isIn(const ['pending', stavCekaUpravaJidla]),
                ))
              .write(
            MealEventsTableCompanion(
              syncStatus: const Value('synced'),
              updatedAtLocal: Value(DateTime.now()),
            ),
          );
        });
        log.writeln('  PUT meal_event $sid → 404 (na serveru není)');
        return null;
      }
      if (code == 400 || code == 422) {
        // Trvalá chyba: ⛔ neopakovat, ale ani nezahodit (DK11) — řádek
        // zůstává v telefonu s úpravou a položka svítí jako blokovaná.
        await _db.syncQueueDao.markDeadLetter(
          id: item.id,
          error: 'HTTP $code (permanent): ${e.response?.data}',
        );
        log.writeln('  PUT meal_event $sid → $code (trvale odmítnuto)');
        return false;
      }
      await _zaznamenatChybuFronty(
        item.id,
        code,
        '${e.type}: ${e.message}',
      );
      log.writeln('  PUT meal_event $sid failed: ${e.type} $code');
      return false;
    }
  }

  /// Potvrzení úpravy JEN když se řádek od odeslaného snímku nezměnil
  /// (jinak zůstává ve frontě a další sync pošle novou verzi).
  Future<void> _potvrditUpravuZaznamuJidla(MealEventRow snapshot) {
    return _db.transaction(() async {
      final potvrzeno = await (_db.update(_db.mealEventsTable)
            ..where(
              (t) =>
                  t.localId.equals(snapshot.localId) &
                  t.isDeleted.equals(false) &
                  t.syncStatus.equals(snapshot.syncStatus) &
                  t.portionValue.equals(snapshot.portionValue) &
                  t.portionUnit.equals(snapshot.portionUnit) &
                  t.eventTime.equals(snapshot.eventTime),
            ))
          .write(
        MealEventsTableCompanion(
          syncStatus: const Value('synced'),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      if (potvrzeno > 0) {
        await _db.syncQueueDao.deleteByEntity(
          entityType: 'meal_event',
          entityLocalUuid: snapshot.localUuid,
        );
      }
    });
  }

  /// Potvrzení ZALOŽENÍ záznamu (POST). Když uživatel záznam během letu
  /// požadavku upravil nebo smazal, ⛔ nesmí se to ztratit:
  ///  * upraveno ⇒ `serverId` + `pending_update` + položka `update`,
  ///  * smazáno ⇒ `serverId` + stav smazání zůstává ⇒ odejde DELETE
  ///    (dřív `synced` + smazáno ⇒ pull záznam vzkřísil).
  Future<void> _potvrditZalozeniZaznamuJidla(
    MealEventRow snapshot,
    int? serverId,
  ) {
    return _db.transaction(() async {
      final ted = await _db.mealEventDao.getByLocalUuid(snapshot.localUuid);
      await _db.syncQueueDao.deleteByEntity(
        entityType: 'meal_event',
        entityLocalUuid: snapshot.localUuid,
      );
      if (serverId == null || ted == null) return;
      final smazano = ted.isDeleted;
      final upraveno = !smazano &&
          (ted.portionValue != snapshot.portionValue ||
              ted.portionUnit != snapshot.portionUnit ||
              ted.eventTime != snapshot.eventTime ||
              ted.note != snapshot.note);
      final String stav;
      if (smazano) {
        stav = _stavCekaSmazaniJidla;
      } else if (upraveno) {
        stav = stavCekaUpravaJidla;
      } else {
        stav = 'synced';
      }
      await (_db.update(_db.mealEventsTable)
            ..where((t) => t.localUuid.equals(snapshot.localUuid)))
          .write(
        MealEventsTableCompanion(
          serverId: Value(serverId),
          syncStatus: Value(stav),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      if (upraveno) {
        await _db.syncQueueDao.enqueue(
          entityType: 'meal_event',
          entityLocalUuid: snapshot.localUuid,
          operation: operaceUprava,
        );
      }
    });
  }

  /// ⭐ M29 / Q2f (V2a-M2): odeslání smazaných záznamů jídel z historie.
  /// Dřív historie volala DELETE jen jednou „fire-and-forget" — bez signálu
  /// propadl a další pull záznam VZKŘÍSIL (server-wins přepsal `is_deleted`).
  ///  * se `serverId` ⇒ DELETE; 204/200/404 = hotovo,
  ///  * bez `serverId` ⇒ server ho nikdy nepotvrdil ⇒ jen zrušit čekající
  ///    založení ve frontě,
  ///  * chyba ⇒ čeká dál (⛔ nic nezmizí potichu).
  Future<int> _pushDeletedMealEvents(StringBuffer log) async {
    final tombstones = await (_db.select(_db.mealEventsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(true) &
                t.syncStatus.equals(_stavCekaSmazaniJidla),
          )
          ..limit(200))
        .get();
    if (tombstones.isEmpty) return 0;
    log.writeln('Push deleted meal_events: ${tombstones.length}');
    final generace = AccountScope.currentGeneration;
    var count = 0;
    var anyFailed = false;

    Future<void> hotovo(MealEventRow ev) async {
      await _db.transaction(() async {
        await _db.syncQueueDao.deleteByEntity(
          entityType: 'meal_event',
          entityLocalUuid: ev.localUuid,
        );
        await (_db.update(_db.mealEventsTable)
              ..where(
                (t) =>
                    t.localId.equals(ev.localId) &
                    t.syncStatus.equals(_stavCekaSmazaniJidla),
              ))
            .write(
          MealEventsTableCompanion(
            syncStatus: const Value('synced'),
            updatedAtLocal: Value(DateTime.now()),
          ),
        );
      });
      count++;
    }

    for (final ev in tombstones) {
      if (!AccountScope.isCurrent(generace)) return count;
      final sid = ev.serverId;
      if (sid == null) {
        await hotovo(ev);
        continue;
      }
      try {
        final resp = await _dio.delete('${ApiConstants.mealEventsPath}$sid');
        final code = resp.statusCode ?? 0;
        if (code == 204 || code == 200 || code == 404) {
          if (!AccountScope.isCurrent(generace)) return count;
          await hotovo(ev);
        } else {
          log.writeln('  DELETE meal_event $sid unexpected $code');
          anyFailed = true;
        }
      } on DioException catch (e) {
        final code = e.response?.statusCode ?? 0;
        if (code == 404) {
          if (!AccountScope.isCurrent(generace)) return count;
          await hotovo(ev);
        } else {
          log.writeln('  DELETE meal_event $sid failed: ${e.type} $code');
          anyFailed = true;
        }
      }
    }
    if (anyFailed) {
      _domainFail('meal_events', 'meal_event delete pending', pushed: count);
    } else {
      _domainOk('meal_events', pushed: count);
    }
    return count;
  }

  /// Testovací vstup do odeslání smazaných záznamů jídel (M29).
  @visibleForTesting
  Future<int> pushDeletedMealEventsForTest() =>
      _pushDeletedMealEvents(StringBuffer());

  // ─── PUSH: Deleted meals (Sprint 7 FIX-3) ──────────────────────
  // Retry server-side DELETE for meals that user soft-deleted locally
  // (isActive=false) but the original DELETE call failed silently.
  // After server confirms (204/404), hard-delete the local row so it
  // doesn't reappear via _pullMealsCatalog → _upsertMealFromServer.
  Future<int> _pushDeletedMeals(StringBuffer log) async {
    final tombstones = await _db.mealDao.getDeletedWithServerId();
    if (tombstones.isEmpty) return 0;
    log.writeln('Push deleted meals: ${tombstones.length} tombstones');
    var count = 0;
    var anyFailed = false; // O-02
    for (final meal in tombstones) {
      try {
        final response = await _dio.delete(
          '${ApiConstants.mealsPath}${meal.serverId}',
        );
        final code = response.statusCode ?? 0;
        if (code == 204 || code == 200 || code == 404) {
          await _db.mealDao.hardDeleteMeal(meal.id);
          count++;
        } else {
          log.writeln('  DELETE meal ${meal.serverId} unexpected $code');
        }
      } on DioException catch (e) {
        final code = e.response?.statusCode ?? 0;
        if (code == 404) {
          // Already gone on server — finalize local hard delete.
          await _db.mealDao.hardDeleteMeal(meal.id);
          count++;
        } else {
          log.writeln(
            '  DELETE meal ${meal.serverId} failed: ${e.type} $code',
          );
          anyFailed = true; // O-02
        }
      }
    }
    // O-02: hlas výsledek domény katalogu jídel.
    if (anyFailed) {
      _domainFail('meals', 'deleted-meal DELETE failed', pushed: count);
    } else {
      _domainOk('meals', pushed: count);
    }
    return count;
  }

  // ─── PUSH: Local meals (without server_id) ─────────────────────

  /// Lokální Drift id kategorie → server_id (nebo null, když ho ještě nemá).
  ///
  /// Kategorie na server nepusheme (mobil na `/meal-categories` umí jen GET),
  /// takže lokálně vzniklá kategorie server_id nemá — pak je správně poslat
  /// null než cizí číslo.
  Future<int?> _resolveCategoryServerId(int? localCategoryId) async {
    if (localCategoryId == null) return null;
    final cat = await _db.mealCategoryDao.getById(localCategoryId);
    return cat?.serverId;
  }

  /// ⭐ PA-P5 / V5-7 (= V2b-6): serverové id kategorie pro `PUT /meals/{id}`
  /// — ⛔ jen když je JEDNOZNAČNÉ, jinak `null` (pole se nepošle a hlídání
  /// [neodeslanaPoleKatalogu] dál porovná obě čtení).
  ///
  /// Proč: starší verze appky zapisovaly do `meals.category_id` z pullu
  /// SERVEROVÉ id, dialog lokální. Položka s čekající úpravou z té doby může
  /// mít kteroukoli hodnotu. Když číslo sedí jako lokální id jedné kategorie
  /// a zároveň jako serverové id JINÉ kategorie, nevíme, kterou uživatel
  /// myslel ⇒ ⛔ neposílat (poslat špatnou by přepsalo správnou na serveru).
  ///
  /// Modelová situace: kategorie „Pečivo" (lokální 3, serverová 7) a
  /// „Ovoce" (lokální 7, serverová 12); jídlo má `categoryId` 7 ⇒ nevíme,
  /// jestli „Ovoce" (nové čtení) nebo „Pečivo" (staré čtení) ⇒ nic.
  Future<int?> _kategorieJednoznacneNaServeru(int? categoryId) async {
    if (categoryId == null) return null;
    final dao = _db.mealCategoryDao;
    final jakoLokalni = await dao.getById(categoryId);
    final jakoServerova = await dao.findByServerId(categoryId);
    if (jakoLokalni == null) {
      // Lokální kategorie s tímto id není ⇒ může to být jen staré serverové
      // id z pullu (a tu kategorii telefon zná).
      return jakoServerova?.serverId;
    }
    if (jakoServerova == null || jakoServerova.id == jakoLokalni.id) {
      return jakoLokalni.serverId;
    }
    return null; // obě čtení možná a liší se
  }

  Future<int> _pushLocalMeals(StringBuffer log) async {
    // Find all local meals that have no server_id (locally created, not from server).
    final allMeals = await _db.mealDao.getAll();
    // 2026-09-23: řádky, které čekají na rozhodnutí uživatele („obnovit dřív
    // smazané jídlo?"), se ⛔ NEPOSÍLAJÍ znovu — dostaly by tentýž 409 a
    // jen by tloukly na server. Rozhodne se z katalogu jídel, ne tady.
    final waiting = await _mealRestore.pendingLocalIds();
    final localOnly = allMeals
        .where((m) => m.serverId == null && !waiting.contains(m.id))
        .toList();
    log.writeln(
      'Push local meals: ${localOnly.length} without server_id'
      '${waiting.isEmpty ? '' : ' (${waiting.length} waiting for user decision)'}',
    );
    if (localOnly.isEmpty) return 0;

    var count = 0;
    var anyFailed = false; // O-02
    for (final meal in localOnly) {
      try {
        // Server MealCreate requires 'key' (^[a-z0-9_]+$) — generate from name
        final key = _mealNameToKey(meal.name);
        // BUG „den 1" (2026-08-31): posílalo se LOKÁLNÍ Drift id kategorie.
        // Server podle meal_service.py cizí/neexistující category_id TIŠE
        // zahodí na None (nevrací chybu) → kategorie přiřazená v appce se na
        // serveru ztratila, nebo se trefila do CIZÍ kategorie se stejným id.
        // Posíláme server_id; když ho kategorie ještě nemá, radši null.
        final serverCategoryId = await _resolveCategoryServerId(meal.categoryId);
        final response = await _dio.post(
          ApiConstants.mealsPath,
          data: {
            'name': meal.name,
            'key': key,
            'category_id': serverCategoryId,
            'default_portion_value': meal.defaultPortionValue,
            'default_portion_unit': meal.defaultPortionUnit,
            if (meal.carbsGrams != null) 'carbs_grams': meal.carbsGrams,
            // ⭐ T2-C (T1-09): makra + původ ADITIVNĚ (starý server je
            // ignoruje). Neznámé se neposílá (= null na serveru).
            ...makraJidlaProServer(meal, vcetneNeznamych: false),
            if (zdrojJidlaProServer(meal.source) != null)
              'source': zdrojJidlaProServer(meal.source),
          },
        );

        if (response.statusCode == 200 || response.statusCode == 201) {
          final serverId = response.data['id'] as int?;
          if (serverId != null) {
            await _db.mealDao.updateByLocalId(
              meal.id,
              MealsTableCompanion(serverId: Value(serverId)),
            );
          }
          count++;
        }
      } on DioException catch (e) {
        final statusCode = e.response?.statusCode;
        if (statusCode == 409) {
          // M255: Duplicate — meal already on server. Extract server_id.
          //
          // 🔴🔴 23. 9. 2026 — TENHLE ROZBALOVAČ ⛔ NEČETL SKUTEČNÝ TVAR.
          //
          // Komentář tu tvrdil: `{"detail": {...}}` nebo `{"id": N}`.
          // ⛔ Ani jedno. Server má v `main.py:609` VLASTNÍ handler, který
          // `HTTPException` přebalí:
          //     detail má klíč "error" (str)  → {...detail, "status_code": N}
          //     jinak                          → {"error": detail, "status_code": N}
          // A `MealService.create` posílá detail s klíčem **"message"**,
          // ⛔ ne "error" ⇒ spadne do druhé větve a po drátě přijde:
          //     {"error": {"message": …, "id": N, "is_active": false},
          //      "status_code": 409}
          //
          // ⇒ `responseData['id']` bylo null, `responseData['detail']` taky
          //   ⇒ `serverIsActive` zůstalo null ⇒ celá Sprint 8 P1 větev
          //   („ctím dřívější smazání") se ⛔ NIKDY nespustila.
          //
          // ⭐⭐ Komentář popisoval, jak to MĚLO vypadat, ⛔ ne jak to po
          //     drátě opravdu chodí. A protože se nikdo nezeptal serveru,
          //     lež přežila od Sprintu 8.
          // ⭐ Našel to až test z 23. 9. (`KeyError: 'detail'`) — ⛔ ne provoz.
          //
          // ⇒ Teď se čtou VŠECHNY tři tvary. ⭐ Fail-safe: když se `is_active`
          //   nepodaří přečíst, zůstane null a řádek se ⛔ NEMAŽE ani
          //   neodkládá — chová se jako dřív (jen se nalinkuje serverId).
          final responseData = e.response?.data;
          int? serverId;
          // Sprint 8 P1: also extract is_active so we can honour an earlier
          // deletion that happened on a different install.
          bool? serverIsActive;
          if (responseData is Map<String, dynamic>) {
            // 1) plochý tvar: {"id": N, "is_active": …}
            serverId = responseData['id'] as int?;
            serverIsActive = responseData['is_active'] as bool?;
            // 2) a 3) zanořený — `error` je dnešní skutečnost, `detail`
            //    zůstává kvůli starším serverům a přímému FastAPI tvaru.
            for (final klic in const ['error', 'detail']) {
              if (serverId != null && serverIsActive != null) break;
              final vnitrek = responseData[klic];
              if (vnitrek is Map<String, dynamic>) {
                serverId ??= vnitrek['id'] as int?;
                serverIsActive ??= vnitrek['is_active'] as bool?;
              }
            }
          }
          // Sprint 8 P1 ROOT CAUSE for "deleted meals come back":
          // If the server's existing meal is is_active=false, the user
          // deleted it on a previous install (or another device).
          // Re-linking would create a "phantom alive" local row that
          // /meals/ filtering can never correct (server hides it from pull).
          //
          // 2026-09-23 (rozhodnutí majitele): dřív se tu lokální řádek rovnou
          // tvrdě smazal. Jenže tentýž signál nese i opačný úmysl — „zadal
          // jsem si to znovu, protože to zase chci" (klíč je bez diakritiky
          // a velikosti písmen, takže „Zmrzlina" = „zmrzlina") — a sync mu
          // to mazal pod rukama. Sync běží na pozadí, kde se není koho
          // zeptat ⇒ řádek ⛔ NEMAŽEME, ⛔ neposíláme znovu (viz `waiting`
          // výše) a jen ho ODLOŽÍME do čekárny. Zeptá se katalog jídel:
          // „Obnovit" → PUT is_active=true + link serverId; „Nechat smazané"
          // → teprve pak hardDelete. ⭐ Fail-safe = nechat řádek ležet.
          if (serverId != null && serverIsActive == false) {
            log.writeln(
              '  Push meal "${meal.name}" → 409 with is_active=false; '
              'parked for user decision (local id=${meal.id}, '
              'server id=$serverId) — NOT deleted, NOT re-sent',
            );
            await _mealRestore.markPending(
              localId: meal.id,
              serverId: serverId,
              name: meal.name,
            );
            continue;
          }
          if (serverId != null) {
            await _db.mealDao.updateByLocalId(
              meal.id,
              MealsTableCompanion(serverId: Value(serverId)),
            );
          } else {
            // Fallback: search by name to find server ID
            try {
              final searchResp = await _dio.get(
                '${ApiConstants.mealsPath}search',
                queryParameters: {'q': meal.name},
              );
              if (searchResp.statusCode == 200 && searchResp.data is List) {
                for (final item in searchResp.data as List) {
                  if (item is Map<String, dynamic> &&
                      item['name'] == meal.name) {
                    final foundId = item['id'] as int?;
                    if (foundId != null) {
                      await _db.mealDao.updateByLocalId(
                        meal.id,
                        MealsTableCompanion(serverId: Value(foundId)),
                      );
                      break;
                    }
                  }
                }
              }
            } catch (_) {
              // Search fallback failed — meal stays without serverId
            }
          }
          count++;
        } else {
          if (statusCode == 422) {
            dev.log(
              '[Sync] 422 on POST meals\n'
              '  Response body: ${e.response?.data}',
            );
            _addLog('422 meals: ${e.response?.data}');
          }
          log.writeln(
            '  Push meal "${meal.name}" failed: ${e.type} $statusCode',
          );
          anyFailed = true; // O-02
        }
      }
    }
    // O-02: hlas výsledek domény katalogu jídel (merge s _pushDeletedMeals).
    if (anyFailed) {
      _domainFail('meals', 'local-meal POST failed', pushed: count);
    } else {
      _domainOk('meals', pushed: count);
    }
    return count;
  }

  // ─── ⭐ MU01 / Q11 (V2b-M1): úpravy položek KATALOGU přes trvalou frontu ───
  //
  // Dřív detail jídla úpravu (knedlík 20 → 30 g sacharidů) uložil JEN
  // lokálně: appka řekla „Uloženo", na server nešlo nic a další pull vrátil
  // 20 g (1 knedlík: 2 U místo 3 U). Tabulka `meals` nemá `sync_status`
  // (⛔ schéma Drift se nemění) ⇒ „neodeslaná úprava" = položka ve frontě
  // `sync_queue` (`entity_type = 'meal'`, `entity_local_uuid` = `meals.id`).

  /// `sync_queue.entity_type`: úprava položky katalogu čeká na odeslání.
  static const String frontaJidloKatalogu = 'meal';

  /// `sync_queue.entity_type`: Q11 i) — rozdíl telefon × server čeká na
  /// rozhodnutí uživatele (serverové hodnoty v `last_error` jako JSON).
  static const String frontaRozdilKatalogu = 'meal_rozdil';

  /// Prefix klíče SharedPreferences „porovnání telefon × server už proběhlo"
  /// (+ id účtu). Q11 i): porovnává se JEN JEDNOU (staré položky); pak už
  /// platí fronta úprav a server-wins pro vše ostatní.
  static const String kKatalogPorovnaniHotovoPrefix =
      'katalog_porovnani_telefon_server_v1_u';

  /// Zařadí úpravu položky katalogu [localMealId] k odeslání. Novější úprava
  /// nahradí starší (i trvale odmítnutou) a rozhodne i čekající rozdíl Q11 i)
  /// — uživatel právě řekl, co platí v telefonu. Volá detail jídla
  /// (a má volat i dialog úpravy v katalogu, viz záznam V2b-M1 „Předat").
  ///
  /// ⭐ U5-2 (rozhodnutí majitele 11. 10. 2026, 2 + 5): [potvrzeniAi] = člověk
  /// právě vědomě potvrdil / upravil makroživiny položky navržené AI ⇒
  /// položka fronty nese [operacePotvrzeniAi] a PUT pošle `source: 'manual'`
  /// (server `ai` → `manual`). Nahrazuje-li se starší potvrzení, které ještě
  /// neodešlo, potvrzení se ⛔ neztratí.
  static Future<void> zaraditUpravuJidlaKatalogu(
    AppDatabase db,
    int localMealId, {
    bool potvrzeniAi = false,
  }) {
    final uuid = '$localMealId';
    return db.transaction(() async {
      final drivePotvrzeno = (await (db.select(db.syncQueueTable)
                ..where(
                  (t) =>
                      t.entityType.equals(frontaJidloKatalogu) &
                      t.entityLocalUuid.equals(uuid) &
                      t.operation.equals(operacePotvrzeniAi),
                ))
              .get())
          .isNotEmpty;
      await db.syncQueueDao.deleteByEntity(
        entityType: frontaJidloKatalogu,
        entityLocalUuid: uuid,
      );
      await db.syncQueueDao.deleteByEntity(
        entityType: frontaRozdilKatalogu,
        entityLocalUuid: uuid,
      );
      await db.syncQueueDao.enqueue(
        entityType: frontaJidloKatalogu,
        entityLocalUuid: uuid,
        operation: potvrzeniAi || drivePotvrzeno
            ? operacePotvrzeniAi
            : operaceUprava,
      );
    });
  }

  /// ⭐ U5-2: `sync_queue.operation` úpravy položky katalogu, u které člověk
  /// potvrdil / upravil makroživiny navržené AI (PUT nese `source: 'manual'`).
  static const String operacePotvrzeniAi = 'update_ai_potvrzeno';

  /// Tělo `PUT /meals/{id}` (backend `MealUpdate`). Pole, která by server
  /// odmítl celým požadavkem (název < 2 znaky, porce mimo 0,01–2000,
  /// prázdná jednotka), se vynechají.
  ///
  /// ⭐ PA-P5 / V5-8 (= V2b-7): sacharidy se posílají VŽDY — i „nevím" jako
  /// výslovné `"carbs_grams": null` a 0 g jako `0` (server od V5-Z2 / 1.31.0
  /// `null` = „nevím", vynechané = beze změny; `ge=0` od V4-F1). Starý
  /// server `null` bere jako „beze změny" ⇒ to pozná
  /// [neodeslanaPoleKatalogu] z odpovědi a úpravu ⛔ nepotvrdí (DK11).
  ///
  /// ⭐ PA-P5 / V5-7 (= V2b-6): kategorie se pošle jen jako SERVEROVÉ id
  /// ([kategorieNaServeru], dopočítá volající); `null` ⇒ pole se vynechá
  /// (server kategorii přes PUT stejně neumí vymazat).
  ///
  /// ⭐ U5-2 (majitel 11. 10. 2026 „synch ok"): [potvrzeniAi] ⇒ navíc
  /// `source: 'manual'` (člověk potvrdil / upravil AI položku). Jinak se
  /// `source` ⛔ neposílá. Server bez U5-1 klíč ignoruje.
  static Map<String, dynamic> upravaJidlaKataloguPayload(
    MealsTableData m, {
    int? kategorieNaServeru,
    bool potvrzeniAi = false,
  }) {
    final nazev = m.name.trim();
    final jednotka = m.defaultPortionUnit.trim();
    final porce = m.defaultPortionValue;
    final sacharidy = m.carbsGrams;
    return <String, dynamic>{
      if (nazev.length >= 2) 'name': nazev,
      if (porce >= 0.01 && porce <= 2000) 'default_portion_value': porce,
      if (jednotka.isNotEmpty) 'default_portion_unit': jednotka,
      if (sacharidy == null || sacharidy >= 0) 'carbs_grams': sacharidy,
      if (kategorieNaServeru != null) 'category_id': kategorieNaServeru,
      'is_favorite': m.isFavorite,
      // ⭐ T2-C (T1-09): makra se posílají VŽDY (i „nevím" = výslovné
      // `null`, jako sacharidy) — server 1.35 bere null jako „nevím",
      // vynechané = beze změny; starší server pole ignoruje. Hodnota mimo
      // meze serveru se vynechá (a [neodeslanaPoleKatalogu] to přizná).
      ...makraJidlaProServer(m, vcetneNeznamych: true),
      if (potvrzeniAi) 'source': 'manual',
    };
  }

  /// ⭐ T2-C: klíče maker v API katalogu (`MealCreate` / `MealUpdate`).
  static const List<String> klicMakerKatalogu = [
    'kcal',
    'protein_g',
    'fat_g',
    'fiber_g',
    'portion_grams',
  ];

  /// ⭐ T2-C: makra položky pro server. [vcetneNeznamych] ⇒ neznámé jako
  /// výslovné `null` (PUT: „nevím"); jinak se neznámé vynechá (POST).
  /// Hodnota mimo meze serveru (by vrátil 422 a fronta by se zasekla) se
  /// ⛔ neposílá — UI takovou uložit nedovolí, tohle je pojistka.
  static Map<String, dynamic> makraJidlaProServer(
    MealsTableData m, {
    required bool vcetneNeznamych,
  }) {
    final hodnoty = <String, (double?, double, bool)>{
      'kcal': (m.kcal, kKcalMax, true),
      'protein_g': (m.proteinG, kMakroMax, true),
      'fat_g': (m.fatG, kMakroMax, true),
      'fiber_g': (m.fiberG, kMakroMax, true),
      'portion_grams': (m.portionGrams, kGramyPorceMax, false),
    };
    final vysledek = <String, dynamic>{};
    hodnoty.forEach((klic, h) {
      final (v, max, nula) = h;
      if (v == null) {
        if (vcetneNeznamych) vysledek[klic] = null;
        return;
      }
      final platne = !v.isNaN && v <= max && (nula ? v >= 0 : v > 0);
      if (platne) vysledek[klic] = v;
    });
    return vysledek;
  }

  /// ⭐ T2-C: `meals.source` jen z výčtu serveru. `import` se ⛔ neposílá
  /// (spustilo by přísná pravidla importu na běžné cestě) — importovanou
  /// položku zakládá server sám.
  static String? zdrojJidlaProServer(String? zdroj) =>
      const ['manual', 'barcode', 'food_db'].contains(zdroj) ? zdroj : null;

  /// Začátek `last_error` u úpravy katalogu, kterou server neumí přijmout
  /// (V2b-OPRAVY bod 3). // TODO l10n
  static const String kNeodeslanoServerNeumi =
      'Neodesláno — server tuhle změnu neumí';

  /// ⭐ V2b-OPRAVY (revize V2b bod 3): pole úpravy položky katalogu, která
  /// payload `PUT /meals` VYNECHAL a server je má JINAK než telefon
  /// (klíče jako v [hodnotyJidlaKatalogu] + `category_id`).
  ///
  /// Porovnává se s odpovědí serveru na PUT (`MealRead` = stav na serveru po
  /// úpravě). Klíč, který odpověď nenese, se neporovnává (nevíme ⇒ ⛔ nic se
  /// nevymýšlí). Kategorie: lokální `categoryId` je buď serverové id (z
  /// pullu), nebo lokální id kategorie ([kategorieTelefonuNaServeru] = jeho
  /// serverové id); shoda s kterýmkoli = beze změny. Server bez kategorie
  /// (`null`) pull lokální kategorii nepřepíše ⇒ nic se neztratí.
  static List<String> neodeslanaPoleKatalogu({
    required MealsTableData telefon,
    required Map<String, dynamic> odeslano,
    required Object? odpovedServeru,
    int? kategorieTelefonuNaServeru,
  }) {
    if (odpovedServeru is! Map) return const <String>[];
    final server = Map<String, dynamic>.from(odpovedServeru);
    final t = hodnotyJidlaKatalogu(telefon);
    final s = hodnotyJidlaZeServeru(server);
    final vysledek = <String>[];
    for (final k in const [
      'name',
      'carbs_grams',
      'default_portion_value',
      'default_portion_unit',
    ]) {
      if (odeslano.containsKey(k) || !server.containsKey(k)) continue;
      if (rozdilnaPoleKatalogu(
        <String, Object?>{k: t[k]},
        <String, Object?>{k: s[k]},
      ).isNotEmpty) {
        vysledek.add(k);
      }
    }
    // ⭐ PA-P5 / V5-8: sacharidy se posílají vždy (i „nevím" = null). Server
    // starší než 1.31.0 výslovné null ignoruje („beze změny") a vrátí staré
    // gramy ⇒ potvrzení by pak pull přepsal „nevím" zpět na číslo (tichá
    // ztráta úpravy). Proto porovnat i ODESLANOU hodnotu s tím, co server
    // opravdu uložil; nesedí ⇒ neodesláno (fronta, pull nepřepíše).
    if (odeslano.containsKey('carbs_grams') &&
        server.containsKey('carbs_grams')) {
      final poslano = (odeslano['carbs_grams'] as num?)?.toDouble();
      final ulozeno = (server['carbs_grams'] as num?)?.toDouble();
      final shoda = (poslano == null && ulozeno == null) ||
          (poslano != null &&
              ulozeno != null &&
              (poslano - ulozeno).abs() <= 1e-6);
      if (!shoda) vysledek.add('carbs_grams');
    }
    // ⭐ T2-C: makra — totéž co sacharidy: odesláno ≠ uloženo ⇒ neodesláno
    // (server starší než 1.35 pole nezná a v odpovědi je nevrátí ⇒ nic se
    // neporovnává, telefon si hodnotu nechá; na server dojdou až s 1.35).
    for (final k in klicMakerKatalogu) {
      if (!odeslano.containsKey(k) || !server.containsKey(k)) continue;
      final poslano = (odeslano[k] as num?)?.toDouble();
      final ulozeno = (server[k] as num?)?.toDouble();
      final shoda = (poslano == null && ulozeno == null) ||
          (poslano != null &&
              ulozeno != null &&
              (poslano - ulozeno).abs() <= 1e-6);
      if (!shoda) vysledek.add(k);
    }
    if (!odeslano.containsKey('category_id') &&
        server.containsKey('category_id')) {
      final serverKat = server['category_id'];
      final lokalni = telefon.categoryId;
      final shoda = serverKat == null ||
          serverKat == lokalni ||
          (kategorieTelefonuNaServeru != null &&
              serverKat == kategorieTelefonuNaServeru);
      if (!shoda) vysledek.add('category_id');
    }
    return vysledek;
  }

  /// Vysvětlení do `sync_queue.last_error` (vidí ho přehled blokovaných
  /// položek). // TODO l10n
  static String textNeodeslanePoleKatalogu(List<String> pole) {
    const nazvy = <String, String>{
      'name': 'název (kratší než 2 znaky)',
      'carbs_grams': 'sacharidy („nevím"/0 g — server je neuložil)',
      'default_portion_value': 'výchozí porce (mimo 0,01–2000)',
      'default_portion_unit': 'jednotka (prázdná)',
      'category_id': 'kategorie',
      'kcal': 'kcal',
      'protein_g': 'bílkoviny',
      'fat_g': 'tuky',
      'fiber_g': 'vláknina',
      'portion_grams': 'hmotnost porce',
    };
    return '$kNeodeslanoServerNeumi: '
        '${pole.map((k) => nazvy[k] ?? k).join(', ')}. '
        'V telefonu zůstává vaše hodnota.';
  }

  /// Odešle úpravy položek katalogu z fronty (`PUT /meals/{serverId}`).
  Future<int> _pushUpravyJidelKatalogu(StringBuffer log) async {
    final fronta = await _db.syncQueueDao.getPending(limit: 500);
    final polozky =
        fronta.where((p) => p.entityType == frontaJidloKatalogu).toList();
    if (polozky.isEmpty) return 0;
    log.writeln('Push meal edits: ${polozky.length} pending');
    final generace = AccountScope.currentGeneration;
    var count = 0;
    var anyFailed = false;
    for (final item in polozky) {
      if (!AccountScope.isCurrent(generace)) return count;
      final localId = int.tryParse(item.entityLocalUuid);
      final meal = localId == null ? null : await _db.mealDao.getById(localId);
      if (meal == null || !meal.isActive) {
        // Položka je smazaná — úprava nemá kam; smazání řeší tombstone.
        await _db.syncQueueDao.deleteById(item.id);
        continue;
      }
      final sid = meal.serverId;
      // Bez serverId čeká na založení (`_pushLocalMeals` / čekárna 409).
      if (sid == null) continue;
      try {
        final odeslano = upravaJidlaKataloguPayload(
          meal,
          kategorieNaServeru:
              await _kategorieJednoznacneNaServeru(meal.categoryId),
          potvrzeniAi: item.operation == operacePotvrzeniAi, // U5-2
        );
        final resp = await _dio.put(
          '${ApiConstants.mealsPath}$sid',
          data: odeslano,
        );
        final code = resp.statusCode ?? 0;
        if (code == 200 || code == 201 || code == 204) {
          if (!AccountScope.isCurrent(generace)) return count;
          count++;
          // ⭐ V2b-OPRAVY (revize V2b bod 3, DK11): potvrdit jen to, co se
          // opravdu odeslalo. Pole, které payload vynechal (sacharidy
          // „nevím"/0 g, porce mimo limit, krátký název, kategorie) a server
          // má jinak, by po potvrzení přepsal pull ⇒ úprava by se ztratila
          // potichu. Takovou položku ⛔ nepotvrdit: zůstane ve frontě jako
          // trvale blokovaná s vysvětlením (pull ji pak nepřepíše).
          final neodeslano = neodeslanaPoleKatalogu(
            telefon: meal,
            odeslano: odeslano,
            odpovedServeru: resp.data,
            kategorieTelefonuNaServeru:
                await _resolveCategoryServerId(meal.categoryId),
          );
          if (neodeslano.isNotEmpty) {
            await _db.syncQueueDao.markDeadLetter(
              id: item.id,
              error: textNeodeslanePoleKatalogu(neodeslano),
            );
            log.writeln(
              '  PUT meal $sid → $code, neodesláno (server neumí): '
              '${neodeslano.join(', ')}',
            );
            _addLog('Meal $sid: unsendable edit kept: ${neodeslano.join(',')}');
            continue;
          }
          // Jen TUHLE položku: když uživatel mezitím upravil znovu,
          // `zaraditUpravuJidlaKatalogu` ji už nahradila novou (jiné id),
          // která zůstane a odejde příště.
          await _db.syncQueueDao.deleteById(item.id);
        } else {
          log.writeln('  PUT meal $sid unexpected $code');
          await _db.syncQueueDao.markAttempt(id: item.id, error: 'HTTP $code');
          anyFailed = true;
        }
      } on DioException catch (e) {
        final code = e.response?.statusCode;
        if (code == 404) {
          // Server položku nemá (smazaná jinde) — úpravu nejde doručit.
          await _db.syncQueueDao.deleteById(item.id);
          log.writeln('  PUT meal $sid → 404 (na serveru není)');
        } else if (code == 400 || code == 422) {
          // Trvalá chyba: neopakovat, ⛔ nezahodit (DK11) — telefon si
          // hodnotu nechá a položka svítí jako blokovaná.
          await _db.syncQueueDao.markDeadLetter(
            id: item.id,
            error: 'HTTP $code (permanent): ${e.response?.data}',
          );
          log.writeln('  PUT meal $sid → $code (trvale odmítnuto)');
          anyFailed = true;
        } else {
          await _zaznamenatChybuFronty(
            item.id,
            code,
            '${e.type}: ${e.message}',
          );
          log.writeln('  PUT meal $sid failed: ${e.type} $code');
          anyFailed = true;
        }
      }
    }
    if (anyFailed) {
      _domainFail('meals', 'catalog edit PUT failed', pushed: count);
    } else {
      _domainOk('meals', pushed: count);
    }
    return count;
  }

  /// Čeká u položky katalogu neodeslaná úprava (i trvale odmítnutá)?
  /// Pak ji pull ⛔ nepřepíše.
  Future<bool> _maNeodeslanouUpravuKatalogu(int localMealId) async {
    final r = await (_db.select(_db.syncQueueTable)
          ..where(
            (t) =>
                t.entityType.equals(frontaJidloKatalogu) &
                t.entityLocalUuid.equals('$localMealId'),
          )
          ..limit(1))
        .getSingleOrNull();
    return r != null;
  }

  // ─── Q11 i): jednorázové porovnání telefon × server ───────────────────

  /// Hodnoty položky katalogu v telefonu (klíče = pole serveru).
  static Map<String, Object?> hodnotyJidlaKatalogu(MealsTableData m) =>
      <String, Object?>{
        'name': _normalizovatNazev(m.name),
        'carbs_grams': _normalizovatSacharidy(m.carbsGrams),
        'default_portion_value': m.defaultPortionValue,
        'default_portion_unit': m.defaultPortionUnit.trim(),
        'is_favorite': m.isFavorite,
      };

  /// Hodnoty položky katalogu ze serveru (stejné výchozí hodnoty jako
  /// [_upsertMealFromServer]).
  static Map<String, Object?> hodnotyJidlaZeServeru(Map<String, dynamic> s) =>
      <String, Object?>{
        'name': _normalizovatNazev(s['name'] as String? ?? ''),
        'carbs_grams':
            _normalizovatSacharidy((s['carbs_grams'] as num?)?.toDouble()),
        'default_portion_value':
            (s['default_portion_value'] as num?)?.toDouble() ?? 1.0,
        'default_portion_unit':
            (s['default_portion_unit'] as String? ?? 'ks').trim(),
        'is_favorite': s['is_favorite'] as bool? ?? false,
      };

  // `&amp;` ze starých serverových dat (V2b-B) není uživatelův rozdíl.
  static String _normalizovatNazev(String n) =>
      n.replaceAll('&amp;', '&').trim();

  // ⭐ NEW-MOB-04 (audit 2026-09-27, rozhodnutí 28. 9. — Q4 A): 0 g ≠
  // „nevím". Server obojí rozlišuje od V4-F1 (`ge=0`) a V5-Z2 / 1.31.0
  // (`null` = „nevím"); dřívější komentář „server neodliší (> 0)" už
  // neplatí. „Nevím" ⇒ kalkulačka se na sacharidy zeptá, 0 g ⇒ počítá
  // s nulou — jde o VSTUP výpočtu, proto telefon „nevím" × server 0 g (nebo
  // naopak) JE rozdíl (Q11 i) se zeptá, pull ⛔ tiše nepřevezme server).
  // Jen nesmysl (záporné / NaN) se bere jako „nevím".
  static double? _normalizovatSacharidy(double? g) =>
      (g == null || g.isNaN || g < 0) ? null : g;

  /// Klíče polí, ve kterých se [a] a [b] liší (čísla s tolerancí).
  static List<String> rozdilnaPoleKatalogu(
    Map<String, Object?> a,
    Map<String, Object?> b,
  ) {
    final vysledek = <String>[];
    for (final k in const [
      'name',
      'carbs_grams',
      'default_portion_value',
      'default_portion_unit',
      'is_favorite',
    ]) {
      final x = a[k];
      final y = b[k];
      if (x is num && y is num) {
        if ((x - y).abs() > 1e-6) vysledek.add(k);
      } else if (x != y) {
        vysledek.add(k);
      }
    }
    return vysledek;
  }

  String _klicPorovnaniKatalogu() {
    final uid = getIt.isRegistered<AccountScope>()
        ? getIt<AccountScope>().activeAccountUserId
        : null;
    return '$kKatalogPorovnaniHotovoPrefix${uid ?? 0}';
  }

  /// Proběhlo už jednorázové porovnání? Když úložiště nejde přečíst,
  /// chová se jako dřív (server-wins) — ⛔ neptat se při každém pullu.
  Future<bool> _porovnaniKataloguHotovo() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getBool(_klicPorovnaniKatalogu()) ?? false;
    } catch (_) {
      return true;
    }
  }

  Future<void> _oznacitPorovnaniKataloguHotovo() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(_klicPorovnaniKatalogu(), true);
    } catch (e) {
      dev.log('katalog: porovnání nešlo označit ($e)');
    }
  }

  /// Čekající rozdíl Q11 i) položky [localMealId], nebo `null`.
  Future<SyncQueueRow?> _cekajiciRozdilKatalogu(int localMealId) {
    return (_db.select(_db.syncQueueTable)
          ..where(
            (t) =>
                t.entityType.equals(frontaRozdilKatalogu) &
                t.entityLocalUuid.equals('$localMealId'),
          )
          ..limit(1))
        .getSingleOrNull();
  }

  /// Odloží rozdíl k rozhodnutí. `attempts = max` ⇒ položka se nikdy
  /// neposílá a svítí jako „vyžaduje pozornost" (L-04), dokud uživatel
  /// nerozhodne.
  Future<void> _odlozitRozdilKatalogu(
    int localMealId,
    Map<String, Object?> serverove,
  ) async {
    final id = await _db.syncQueueDao.enqueue(
      entityType: frontaRozdilKatalogu,
      entityLocalUuid: '$localMealId',
      operation: 'porovnat',
    );
    await _db.syncQueueDao.markDeadLetter(
      id: id,
      error: jsonEncode(serverove),
    );
  }

  /// Rozdíly Q11 i), které čekají na rozhodnutí (pro dialog v UI).
  /// Rozdíl smazané nebo mezitím srovnané položky se sám uklidí.
  static Future<List<RozdilKatalogu>> nacistRozdilyKatalogu(
    AppDatabase db, {
    int? jenJidlo,
  }) async {
    final radky = await (db.select(db.syncQueueTable)
          ..where((t) => t.entityType.equals(frontaRozdilKatalogu))
          ..orderBy([(t) => OrderingTerm.asc(t.createdAt)]))
        .get();
    final vysledek = <RozdilKatalogu>[];
    for (final r in radky) {
      final localId = int.tryParse(r.entityLocalUuid);
      if (jenJidlo != null && localId != jenJidlo) continue;
      final meal = localId == null ? null : await db.mealDao.getById(localId);
      Map<String, Object?>? server;
      try {
        final raw = jsonDecode(r.lastError ?? '');
        if (raw is Map) server = Map<String, Object?>.from(raw);
      } catch (_) {
        server = null;
      }
      if (meal == null || !meal.isActive || server == null) {
        await db.syncQueueDao.deleteById(r.id);
        continue;
      }
      final telefon = hodnotyJidlaKatalogu(meal);
      if (rozdilnaPoleKatalogu(telefon, server).isEmpty) {
        await db.syncQueueDao.deleteById(r.id);
        continue;
      }
      vysledek.add(
        RozdilKatalogu(
          queueId: r.id,
          localMealId: meal.id,
          nazev: meal.name,
          telefon: telefon,
          server: server,
        ),
      );
    }
    return vysledek;
  }

  /// Rozhodnutí uživatele k rozdílu Q11 i):
  ///  * [platiTelefon] ⇒ úprava do fronty ⇒ další sync ji pošle na server,
  ///  * jinak ⇒ do telefonu se zapíšou serverové hodnoty.
  static Future<void> vyresitRozdilKatalogu(
    AppDatabase db,
    RozdilKatalogu rozdil, {
    required bool platiTelefon,
  }) async {
    if (platiTelefon) {
      await zaraditUpravuJidlaKatalogu(db, rozdil.localMealId);
      return;
    }
    final s = rozdil.server;
    await db.transaction(() async {
      await db.syncQueueDao.deleteById(rozdil.queueId);
      await db.mealDao.updateMealById(
        rozdil.localMealId,
        MealsTableCompanion(
          name: Value(s['name'] as String? ?? rozdil.nazev),
          carbsGrams: Value((s['carbs_grams'] as num?)?.toDouble()),
          defaultPortionValue: Value(
            (s['default_portion_value'] as num?)?.toDouble() ?? 1.0,
          ),
          defaultPortionUnit:
              Value(s['default_portion_unit'] as String? ?? 'ks'),
          isFavorite: Value(s['is_favorite'] as bool? ?? false),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
    });
  }

  // ─── PUSH: Glucose readings ─────────────────────────────────────

  Future<int> _pushGlucoseReadings(StringBuffer log) async {
    // NEW22 (O2, 26. 9. 2026): historické řádky zrušeného mostu Juggluco
    // zůstávají v telefonu, ale na server se neposílají (server zdroj nezná —
    // starý by odmítl celou dávku 422 a zablokoval i ostatní glykémie, DK11).
    final pending = await _glucoseDao.getPending(
      bezZdroju: CgmSourceRegistry.historickeZdrojeBezOdesilani,
    );
    log.writeln('Push glucose: ${pending.length} pending');
    if (pending.isEmpty) return 0;

    // Batch push
    final items = pending
        .map(
          (r) => {
            'value': r.value,
            'timestamp': r.timestamp.toUtc().toIso8601String(),
            'source': r.source,
            'sensor_serial': r.sensorSerial,
            // V4 fix (audit 2026-07): raw_value + is_calibration jsou v lokální
            // DB i serverovém schématu; dřív se při pushi zahazovaly →
            // kalibrační příznak a raw CGM metadata se ztrácely.
            'raw_value': r.rawValue,
            'is_calibration': r.isCalibration,
            'idempotency_key': r.localUuid,
          },
        )
        .toList();

    try {
      final response = await _dio.post(
        ApiConstants.glucoseReadingsPath,
        data: {'readings': items},
      );

      if (response.statusCode == 200 || response.statusCode == 201) {
        final accepted = response.data['accepted_count'] as int? ?? 0;
        final duplicates = response.data['duplicate_count'] as int? ?? 0;
        // AUDIT-FIX 2026-07 (3.2): server může část batche odmítnout
        // (rejected_items s indexem do odeslaného pole). Dřív se markSynced
        // dělal na CELÝ batch → odmítnuté položky se tiše ztratily.
        // ⭐ PA-P1 (O138 B): položka nese i `code` + `permanent`.
        final odmitnute = _parseRejectedItems(response.data);
        final rejectedIdx = odmitnute.keys.toSet();
        final indexyVRozsahu =
            rejectedIdx.every((i) => i >= 0 && i < pending.length);
        log.writeln('  accepted=$accepted duplicates=$duplicates '
            'rejected=${rejectedIdx.length}');

        if (accepted + duplicates == pending.length) {
          // Celý batch přijat/duplikát → bezpečné označit vše.
          for (final r in pending) {
            await _glucoseDao.markSynced(localUuid: r.localUuid, serverId: 0);
          }
        } else if (rejectedIdx.isNotEmpty &&
            indexyVRozsahu &&
            accepted + duplicates + rejectedIdx.length == pending.length) {
          // Částečné odmítnutí — synced jen položky, které server přijal.
          // ⭐ PA-P1 (O138 B, DK11): TRVALE odmítnutá (`permanent == true` —
          // hodnota mimo rozsah, hodiny o dny napřed, vadný záznam, neznámý
          // zdroj) se označí `rejected` ⇒ neposílá se dokola, ⛔ NEMAŽE se
          // a ukáže se v ikoně „vyžaduje pozornost". Přechodně odmítnutá
          // (`permanent == false`, např. čas pár minut z budoucnosti, nebo
          // starý server bez pole) zůstává pending a zkusí se znovu.
          var trvale = 0;
          for (var i = 0; i < pending.length; i++) {
            final odm = odmitnute[i];
            if (odm == null) {
              await _glucoseDao.markSynced(
                localUuid: pending[i].localUuid,
                serverId: 0,
              );
            } else if (odm.trvale) {
              trvale +=
                  await _glucoseDao.markRejectedIfPending(pending[i].localUuid);
            }
          }
          final ceka = rejectedIdx.length - trvale;
          log.writeln('  rejected ${rejectedIdx.length} item(s): '
              '$trvale marked rejected, $ceka kept pending');
          _addLog(
            'Push glucose: ${rejectedIdx.length} odmítnuto '
            '(${_kodyOdmitnuti(odmitnute.values)}) → $trvale trvale '
            '(neopakuje se, vidět v ⚠), $ceka čeká',
          );
        } else {
          // Počty nesedí (změna kontraktu / neúplná odpověď) → konzervativně
          // nechat vše pending; idempotency_key zajistí, že re-push nevyrobí
          // duplicity.
          log.writeln(
            '  count mismatch (sent=${pending.length}) — kept all pending',
          );
          _addLog('Push glucose: count mismatch → kept all pending');
        }
        _domainOk('glucose', pushed: accepted + duplicates); // O-02
        // BUG1 (2026-07): foreground push glukózy proběhl (HTTP 200/201; batch
        // NEBYL prázdný — 0 readings má early-return `pending.isEmpty` výše).
        // Posuň sdílený heartbeat „poslední odeslání" (bg_last_push_success_at),
        // který dřív zapisoval JEN background isolate → čistě foreground push
        // ukazoval v Nastavení/dashboardu „--".
        await BackgroundCgmService.recordForegroundPushSuccess();
        return accepted + duplicates;
      }
    } on DioException catch (e) {
      log.writeln('  Push glucose failed: ${e.type} ${e.response?.statusCode}');
      // O-02: dřív tiché spolknutí + return 0 → zaznamenej chybu domény.
      _domainFail(
        'glucose',
        'push failed: ${e.type} ${e.response?.statusCode}',
      );
    }
    return 0;
  }

  // ─── PUSH: ⭐ RUN8 B11 — úprava / smazání RUČNÍ glykémie ─────────
  //
  // Kontrakt (backend `routers/glucose.py`, RUN8 B11):
  //   * `PATCH  /glucose/readings/manual/{localUuid}` `{"value": …}`
  //     200 ⇒ hotovo (compare-and-set — úprava během letu počká),
  //     404 ⇒ server záznam nezná (neodeslané založení) ⇒ zpět na `pending`
  //           ⇒ příští push ho POSTne už s novou hodnotou,
  //     409 ⇒ na serveru mezitím smazán (jiný telefon) ⇒ smazání přijmout,
  //     403 / 422 ⇒ trvale odmítnuto ⇒ `rejected` (⛔ dokola, zůstává vidět).
  //   * `DELETE …` 204 / 404 ⇒ hotovo; 403 ⇒ `rejected`.
  //   * síť / 5xx / jiné ⇒ zůstává ve frontě (příští sync).
  // ⛔ Výpočet dávky, IOB ani uložené návrhy se tu nemění.

  static String _cestaRucniGlykemie(String localUuid) =>
      '${ApiConstants.glucoseReadingsPath}manual/'
      '${Uri.encodeComponent(localUuid)}';

  Future<int> _pushRucniGlykemieZmeny(StringBuffer log) async {
    var hotovo = 0;
    List<GlucoseReadingRow> upravy;
    List<GlucoseReadingRow> smazani;
    try {
      upravy = await _glucoseDao.getRucniCekajiciOprava();
      smazani = await _glucoseDao.getRucniCekajiciSmazani();
    } catch (e) {
      log.writeln('Push manual glucose changes: read failed: $e');
      return 0;
    }
    if (upravy.isEmpty && smazani.isEmpty) return 0;
    log.writeln('Push manual glucose: ${upravy.length} edit(s), '
        '${smazani.length} delete(s)');
    var chyba = false;
    for (final r in upravy) {
      try {
        await _dio.patch<dynamic>(
          _cestaRucniGlykemie(r.localUuid),
          data: <String, dynamic>{'value': r.value},
        );
        if (await _glucoseDao.potvrditOdeslaniUpravy(r)) hotovo++;
      } on DioException catch (e) {
        final kod = e.response?.statusCode;
        if (kod == 404) {
          await _glucoseDao.vratitNaZalozeni(r.localUuid);
          log.writeln('  manual edit 404 → will be created as new');
        } else if (kod == 409) {
          await _glucoseDao.prijmoutSmazaniZeServeru(r.localUuid);
          _addLog('Ruční glykémie: úprava se neuložila — záznam byl mezitím '
              'smazán na jiném zařízení');
        } else if (kod == 403 || kod == 422) {
          await _glucoseDao.oznacitZmenuOdmitnutou(r.localUuid);
          _addLog('Ruční glykémie: server úpravu odmítl ($kod) — zůstává '
              'jen v telefonu');
        } else {
          chyba = true;
          log.writeln('  manual edit failed: ${e.type} $kod (kept queued)');
        }
      }
    }
    for (final r in smazani) {
      try {
        await _dio.delete<dynamic>(_cestaRucniGlykemie(r.localUuid));
        hotovo += await _glucoseDao.potvrditSmazani(r.localUuid);
      } on DioException catch (e) {
        final kod = e.response?.statusCode;
        if (kod == 404) {
          hotovo += await _glucoseDao.potvrditSmazani(r.localUuid);
        } else if (kod == 403) {
          await _glucoseDao.oznacitZmenuOdmitnutou(r.localUuid);
          _addLog('Ruční glykémie: server smazání odmítl ($kod)');
        } else {
          chyba = true;
          log.writeln('  manual delete failed: ${e.type} $kod (kept queued)');
        }
      }
    }
    if (chyba) {
      _domainFail('glucose_manual', 'manual glucose edit/delete not sent');
    }
    return hotovo;
  }

  /// RUN8 B11: odeslání úprav / smazání ruční glykémie bez celého syncu.
  @visibleForTesting
  Future<int> pushRucniGlykemieZmenyForTest() =>
      _pushRucniGlykemieZmeny(StringBuffer());

  // ─── PUSH: Insulin doses ────────────────────────────────────────

  /// ⭐ V2a-M2 (M05/M19, Q2a): push dávek = nové dávky I opravy z trvalé fronty.
  ///
  /// Kontrakt V2a-A1 (`POST /api/v1/insulin/doses/`):
  ///  * oprava (`pending_update`, nebo legacy `pending` se známým `serverId`)
  ///    jde se stejným `idempotency_key` a `update_existing: true` — server
  ///    přepíše `amount` / `insulin_type` / `timestamp` / `is_prime`,
  ///  * odpověď se bere vážně jen když `accepted + duplicate + počet unikátních
  ///    odmítnutých indexů == počet odeslaných` a indexy leží v rozsahu,
  ///  * ⭐ oprava se potvrdí JEN při `mutation_ack_version == 1` (starý server
  ///    pole nevrací a opravu NEAPLIKUJE — `duplicate_count` od něj nic
  ///    neznamená) ⇒ jinak zůstává ve frontě,
  ///  * potvrzení je „compare-and-set" ([InsulinDoseDao.markSyncedIfUnchanged])
  ///    — oprava udělaná během letu požadavku (M19) zůstane čekat.
  ///
  /// Po dávkách se odešlou smazání ([_pushInsulinDeletes], M29).
  Future<int> _pushInsulinDoses(StringBuffer log) async {
    final pushed = await _pushInsulinUpserts(log);
    final deleted = await _pushInsulinDeletes(log);
    await _hlasitNeodeslatelneDavky(log);
    return pushed + deleted;
  }

  /// 🟠 V2a-OPRAVY (DK11 „nic nezmizí potichu"): důvody odmítnutí dávky,
  /// které server vrátí POKAŽDÉ (opakování nic nezmění) ⇒ položka se označí
  /// [InsulinDoseDao.stavOdmitnuto] a přestane se posílat. Ostatní důvody
  /// (obecná chyba `str(exc)`) se berou jako přechodné ⇒ čeká ve frontě.
  static const Set<String> kTrvalaOdmitnutiDavky = <String>{
    'edited_amount_exceeds_100_units',
  };

  /// 🟠 V2a-OPRAVY (DK11): dávky, které se na server TRVALE nedostaly
  /// (odmítnutá oprava, nedohledatelné smazání), se už neopakují — ale sync
  /// je hlásí KAŽDÝ cyklus jako vlastní doménu `insulin_neodeslano`. Doména
  /// `insulin` tím nepadá (nové dávky dál tečou), jen se sundá značka plného
  /// úspěchu ⇒ dashboard ukáže „synchronizováno, ale ne úplně".
  Future<void> _hlasitNeodeslatelneDavky(StringBuffer log) async {
    var pocet = 0;
    try {
      pocet = await _insulinDao.countNeodeslatelne();
    } catch (e) {
      log.writeln('  count of rejected doses failed: $e');
      return;
    }
    if (pocet == 0) return;
    log.writeln('  $pocet dose(s) permanently not synced (rejected/unresolved)');
    _domainFail(
      'insulin_neodeslano',
      // ⭐ PA-P1 (O48): patří sem i NOVÁ dávka trvale odmítnutá serverem.
      '$pocet dávek se na server nedostalo (odmítnutá dávka, oprava nebo '
          'smazání) — zkontrolujte je v historii',
    );
  }

  /// Má se položka poslat jako OPRAVA (`update_existing: true`)?
  static bool _jeOpravaDavky(InsulinDoseRow d) =>
      d.syncStatus == InsulinDoseDao.stavCekaOprava ||
      (d.syncStatus == 'pending' && d.serverId != null);

  Future<int> _pushInsulinUpserts(StringBuffer log) async {
    final pending = await _insulinDao.getPending();
    log.writeln('Push insulin: ${pending.length} pending');
    if (pending.isEmpty) return 0;

    final opravy = pending.map(_jeOpravaDavky).toList();
    final items = <Map<String, dynamic>>[
      for (var i = 0; i < pending.length; i++)
        {
          'amount': pending[i].amount,
          'insulin_type': pending[i].insulinType,
          'insulin_name': pending[i].insulinName,
          'timestamp': pending[i].timestamp.toUtc().toIso8601String(),
          'source': pending[i].source,
          'pen_serial': pending[i].penSerial,
          'idempotency_key': pending[i].idempotencyKey,
          'note': pending[i].note,
          'is_prime': pending[i].isPrime,
          // M236c: IOB subtype per-dávka (null = backend doplní z pen_subtypes)
          'insulin_subtype': pending[i].insulinSubtype,
          // F1 (logging feature): železný link návrh↔dávka. Server nastaví
          // FK insulin_doses.bolus_suggestion_id (schema má volitelné pole).
          if (pending[i].bolusSuggestionId != null)
            'bolus_suggestion_id': pending[i].bolusSuggestionId,
          // ⭐ V2a-M2 (M05): výslovná oprava existující dávky (V2a-A1).
          'update_existing': opravy[i],
        },
    ];

    // V1-C: odpověď patří účtu, pod kterým se posílalo.
    final generace = AccountScope.currentGeneration;
    try {
      final response = await _dio.post(
        ApiConstants.insulinDosesPath,
        data: {'doses': items},
      );

      if (response.statusCode == 200 || response.statusCode == 201) {
        if (!AccountScope.isCurrent(generace)) {
          log.writeln('  account changed during push — ACK ignored');
          return 0;
        }
        final data = response.data;
        final accepted =
            data is Map ? (data['accepted_count'] as int? ?? 0) : 0;
        final duplicates =
            data is Map ? (data['duplicate_count'] as int? ?? 0) : 0;
        final Object? ackVersion =
            data is Map ? data['mutation_ack_version'] : null;
        // ⛔ Jen přesně 1 (int). Chybějící pole = starý server = oprava NEPROŠLA.
        final opravyPotvrzene = ackVersion == 1;
        // AUDIT-FIX 2026-07 (3.2): stejně jako u glukózy — markSynced jen
        // na položky, které server skutečně přijal. Manuální inzulín NEMÁ
        // druhý zdroj (na rozdíl od CGM z LLU) → tichá ztráta by byla trvalá.
        // ⭐ PA-P1 (O48): položka nese i `code` + `permanent`.
        final rejected = _parseRejectedItems(data);
        final indexyVRozsahu =
            rejected.keys.every((i) => i >= 0 && i < pending.length);
        log.writeln('  accepted=$accepted duplicates=$duplicates '
            'rejected=${rejected.length} ack=$ackVersion');

        if (!indexyVRozsahu ||
            accepted + duplicates + rejected.length != pending.length) {
          log.writeln(
            '  count mismatch (sent=${pending.length}) — kept all pending',
          );
          _addLog('Push insulin: count mismatch → kept all pending');
          // 🟠 V2a-OPRAVY (DK11): řádky zůstaly ve frontě ⇒ doména NENÍ OK
          // (dřív `_domainOk` ⇒ sync svítil zeleně a nic se neodeslalo).
          _domainFail(
            'insulin',
            'dávky čekají — odpověď serveru nesedí (${pending.length})',
          );
          return 0;
        }

        var potvrzeno = 0;
        var opravyCekaji = 0;
        var odmitnutoCeka = 0;
        var odmitnutoTrvale = 0;
        for (var i = 0; i < pending.length; i++) {
          final d = pending[i];
          final odm = rejected[i];
          if (odm != null) {
            final duvod = odm.duvod;
            if (duvod == 'dose_deleted') {
              // Server dávku SMAZAL ⇒ oprava nemá kam. Server je autorita
              // pro smazání (stejně jako tombstone z change feedu).
              final smazano = await _insulinDao.markDeletedFromServerIfPending(
                localUuid: d.localUuid,
                expectedSyncStatus: d.syncStatus,
              );
              // ⭐ OPR-1 bod 2 (NOC-B11-01): smazaná dávka mohla zrušit
              // dnešní připomínku ⇒ vrátit. ⛔ Nehází, sync neovlivní.
              if (smazano > 0) {
                await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(
                  _insulinDao,
                  d,
                );
              }
              _addLog('Push insulin: oprava smazané dávky → smazáno i lokálně');
            } else if (odm.trvale || kTrvalaOdmitnutiDavky.contains(duvod)) {
              // 🟠 V2a-OPRAVY: server to odmítne pokaždé ⇒ neposílat dokola.
              // ⭐ PA-P1 (O48): totéž pro `permanent == true` (dávka mimo
              // rozsah, neznámý typ, čas o dny napřed, vadná položka).
              // Řádek zůstává vidět (historie, lokální IOB, GB-001 ledger
              // „nesynchronizováno") a sync ho dál hlásí + ikona ⚠.
              odmitnutoTrvale +=
                  await _insulinDao.markRejectedIfUnchanged(d);
              _addLog('Push insulin: položka trvale odmítnuta '
                  '(${odm.kod ?? duvod}) → označena, neopakuje se');
            } else {
              // Obecná / přechodná chyba serveru (i `future_timestamp` s
              // `permanent == false` — hodiny telefonu napřed): zůstává ve
              // frontě, ⛔ nic nezmizí potichu (DK11).
              odmitnutoCeka++;
              _addLog('Push insulin: položka odmítnuta '
                  '(${odm.kod ?? duvod}) → čeká');
            }
            continue;
          }
          if (opravy[i] && !opravyPotvrzene) {
            opravyCekaji++;
            continue;
          }
          potvrzeno += await _insulinDao.markSyncedIfUnchanged(d);
        }
        if (opravyCekaji > 0) {
          log.writeln('  $opravyCekaji correction(s) kept pending — server '
              'did not confirm mutation_ack_version=1');
          _addLog('Push insulin: $opravyCekaji oprav čeká (starý server)');
        }
        if (rejected.isNotEmpty) {
          log.writeln('  rejected ${rejected.length} item(s): '
              '$odmitnutoCeka kept pending, $odmitnutoTrvale marked rejected');
        }
        // 🟠 V2a-OPRAVY (DK11): čekající nebo odmítnutá oprava ⇒ doména
        // hlásí chybu (dřív vždy `_domainOk` ⇒ zelený sync, oprava visela).
        if (opravyCekaji > 0 || odmitnutoCeka > 0 || odmitnutoTrvale > 0) {
          _domainFail(
            'insulin',
            [
              if (opravyCekaji > 0)
                '$opravyCekaji oprav čeká (server je nepotvrdil)',
              if (odmitnutoCeka > 0) '$odmitnutoCeka dávek odmítnuto — čeká',
              if (odmitnutoTrvale > 0)
                '$odmitnutoTrvale dávek trvale odmítnuto',
            ].join(', '),
            pushed: potvrzeno,
          );
        } else {
          _domainOk('insulin', pushed: potvrzeno); // O-02
        }
        return potvrzeno;
      }
    } on DioException catch (e) {
      log.writeln(
        '  Push insulin failed: ${e.type} ${e.response?.statusCode}',
      );
      // O-02: manuální inzulín NEMÁ druhý zdroj (na rozdíl od CGM) → tichá
      // ztráta by byla trvalá. Zaznamenej chybu domény.
      _domainFail(
        'insulin',
        'push failed: ${e.type} ${e.response?.statusCode}',
      );
    }
    return 0;
  }

  /// ⭐ V2a-M2 (M29, Q2f): odeslání lokálně smazaných dávek (tombstone
  /// `isDeleted = true`, `syncStatus = 'deleted'`).
  ///
  ///  * se `serverId > 0` ⇒ `DELETE /api/v1/insulin/doses/{id}`; 204/200/404
  ///    = hotovo (404 = server ji nemá),
  ///  * bez serverového id (0 = batch push id nevrací, `null` = server ji
  ///    nikdy nepotvrdil) ⇒ id se dohledá stránkovaným
  ///    `GET /insulin/doses/?since=` podle `idempotency_key`. Server ji jako
  ///    aktivní nemá ⇒ není co mazat ⇒ hotovo. Nejde projít celé okno ⇒
  ///    označit „nelze dohledat" a hlásit (V2a-OPRAVY, DK11).
  ///  * chyba sítě / 5xx ⇒ čeká dál (⛔ nic nezmizí potichu).
  Future<int> _pushInsulinDeletes(StringBuffer log) async {
    final tombstones = await _insulinDao.getPendingDeletes();
    if (tombstones.isEmpty) return 0;
    log.writeln('Push insulin deletes: ${tombstones.length}');
    final generace = AccountScope.currentGeneration;

    // 1) Dohledání serverových id pro tombstony bez nich.
    //
    // 🟠 V2a-OPRAVY (revize V2a, nález 5): dřív JEDEN GET s limitem 1440.
    // Server řadí vzestupně, takže při > 1440 dávkách v okně chyběly právě
    // ty nejnovější ⇒ seznam „neúplný" ⇒ tombstone čekal navždy, doména
    // `insulin` byla trvale failed a smazaná dávka zůstala na serveru v IOB.
    // Backend filtr podle `idempotency_key` nemá ⇒ teď se STRÁNKUJE přes
    // `since` (čas poslední dávky stránky). Když by ani to nestačilo
    // (pojistka stránek / tisíce dávek se stejným časem), tombstone se
    // označí „nelze dohledat" — přestane se opakovat, ale sync ho dál hlásí
    // (`_hlasitNeodeslatelneDavky`, DK11).
    final bezId = tombstones
        .where((t) => t.serverId == null || t.serverId! <= 0)
        .toList();
    final dohledani = bezId.isEmpty
        ? null
        : await _dohledatIdDavekProSmazani(bezId, log);
    final nalezene = dohledani?.nalezene;
    final seznamUplny = dohledani?.uplny ?? false;

    var hotovo = 0;
    var anyFailed = false;
    for (final t in tombstones) {
      if (!AccountScope.isCurrent(generace)) return hotovo;
      var sid = (t.serverId != null && t.serverId! > 0) ? t.serverId : null;
      if (sid == null) {
        if (nalezene == null) {
          anyFailed = true; // dohledání neproběhlo (síť) ⇒ zkusit příště
          continue;
        }
        sid = nalezene[t.idempotencyKey];
        if (sid == null) {
          if (seznamUplny) {
            // Server ji jako aktivní nemá ⇒ smazání je hotové.
            await _insulinDao.finalizeDeleted(localUuid: t.localUuid);
            hotovo++;
          } else {
            // Celé okno se projít nepodařilo ani stránkováním ⇒ ⛔ nepadat
            // celou doménou dokola; označit a hlásit (DK11).
            await _insulinDao.markDeleteUnresolved(t.localUuid);
            log.writeln('  dose delete ${t.idempotencyKey}: server id '
                'not resolvable — marked unresolved');
            _addLog('Push insulin: smazání dávky nejde dohledat na serveru '
                '→ označeno, hlásí se');
          }
          continue;
        }
      }
      try {
        final resp = await _dio.delete('${ApiConstants.insulinDosesPath}$sid');
        final code = resp.statusCode ?? 0;
        if (code == 204 || code == 200 || code == 404) {
          if (!AccountScope.isCurrent(generace)) return hotovo;
          await _insulinDao.finalizeDeleted(
            localUuid: t.localUuid,
            serverId: sid,
          );
          hotovo++;
        } else {
          log.writeln('  DELETE dose $sid unexpected $code');
          anyFailed = true;
        }
      } on DioException catch (e) {
        final code = e.response?.statusCode ?? 0;
        if (code == 404) {
          if (!AccountScope.isCurrent(generace)) return hotovo;
          await _insulinDao.finalizeDeleted(
            localUuid: t.localUuid,
            serverId: sid,
          );
          hotovo++;
        } else {
          log.writeln('  DELETE dose $sid failed: ${e.type} $code');
          anyFailed = true;
        }
      }
    }
    if (anyFailed) {
      _domainFail('insulin', 'dose delete pending', pushed: hotovo);
    } else {
      _domainOk('insulin', pushed: hotovo);
    }
    return hotovo;
  }

  /// Velikost stránky dohledání (= max. `limit` backendu `GET /insulin/doses/`).
  static const int _stranaDohledani = 1440;

  /// Pojistka proti nekonečné smyčce: nejvýš tolik stránek (~72 000 dávek).
  static const int _maxStranDohledani = 50;

  /// 🟠 V2a-OPRAVY: dohledá serverová id dávek podle `idempotency_key`
  /// stránkováním `GET /insulin/doses/?since=&limit=` (backend řadí
  /// vzestupně podle času, `since` je ostře „po"). Vrací `null`, když
  /// dohledání selhalo (síť / 5xx ⇒ zkusit příště). `uplny == true` =
  /// prošlo se celé okno až do současnosti (co v mapě není, server jako
  /// aktivní nemá).
  Future<({Map<String, int> nalezene, bool uplny})?>
      _dohledatIdDavekProSmazani(
    List<InsulinDoseRow> bezId,
    StringBuffer log,
  ) async {
    // Čas na serveru se může lišit od lokálního (neodeslaná oprava času,
    // editor dovolí ±7 dní) ⇒ okno o 8 dní dřív.
    var since = bezId
        .map((t) => t.timestamp)
        .reduce((a, b) => a.isBefore(b) ? a : b)
        .toUtc()
        .subtract(const Duration(days: 8));
    final hledane = bezId.map((t) => t.idempotencyKey).toSet();
    final nalezene = <String, int>{};
    try {
      for (var strana = 0; strana < _maxStranDohledani; strana++) {
        final resp = await _dio.get(
          ApiConstants.insulinDosesPath,
          queryParameters: <String, dynamic>{
            'since': since.toIso8601String(),
            'limit': _stranaDohledani,
          },
        );
        if (resp.statusCode != 200) {
          log.writeln('  lookup for deletes: HTTP ${resp.statusCode}');
          return null;
        }
        final data = resp.data;
        final List<dynamic> polozky = data is Map
            ? ((data['items'] as List<dynamic>?) ?? const <dynamic>[])
            : (data is List ? data : const <dynamic>[]);
        DateTime? posledni;
        for (final p in polozky) {
          if (p is! Map) continue;
          final klic = p['idempotency_key'];
          final id = p['id'];
          if (klic is String && id is int) nalezene[klic] = id;
          final ts = p['timestamp'];
          final cas = ts is String ? DateTime.tryParse(ts)?.toUtc() : null;
          if (cas != null && (posledni == null || cas.isAfter(posledni))) {
            posledni = cas;
          }
        }
        if (polozky.length < _stranaDohledani) {
          return (nalezene: nalezene, uplny: true);
        }
        // Všechno hledané je nalezené ⇒ dál listovat nemá smysl.
        if (hledane.every(nalezene.containsKey)) {
          return (nalezene: nalezene, uplny: false);
        }
        // Další stránka od času poslední dávky (−1 µs, ať se neztratí
        // dávky se STEJNÝM časem na hranici stránky; duplicity nevadí).
        final dalsi = posledni?.subtract(const Duration(microseconds: 1));
        if (dalsi == null || !dalsi.isAfter(since)) {
          // Stránka se neposunula (tisíce dávek se stejným časem / bez
          // času) ⇒ dál to nejde.
          log.writeln('  lookup for deletes: paging stuck at $since');
          return (nalezene: nalezene, uplny: false);
        }
        since = dalsi;
      }
      log.writeln('  lookup for deletes: page limit reached');
      return (nalezene: nalezene, uplny: false);
    } on DioException catch (e) {
      log.writeln('  lookup for deletes failed: ${e.type}');
      return null;
    }
  }

  /// ⭐ V2a-M2 (M05) + ⭐ PA-P1 (O48 / O138 B): `rejected_items` jako
  /// index → odmítnutí. Index míří do odeslaného pole (kontrakt V2a-A1);
  /// důvod může chybět (pak `''`). `code` / `permanent` jsou aditivní —
  /// starý server je neposílá ⇒ `kod == null`, `trvale == false` (⇒ čeká,
  /// jako dřív). `trvale` jen při výslovném `permanent: true`.
  @visibleForTesting
  static Map<int, OdmitnutaPolozka> parseRejectedItemsForTest(
    dynamic responseData,
  ) =>
      _parseRejectedItems(responseData);

  static Map<int, OdmitnutaPolozka> _parseRejectedItems(dynamic responseData) {
    final result = <int, OdmitnutaPolozka>{};
    if (responseData is Map) {
      final raw = responseData['rejected_items'];
      if (raw is List) {
        for (final r in raw) {
          if (r is Map) {
            final idx = r['index'];
            if (idx is int) {
              final reason = r['reason'];
              final code = r['code'];
              result[idx] = (
                duvod: reason is String ? reason : '',
                kod: code is String ? code : null,
                trvale: r['permanent'] == true,
              );
            }
          }
        }
      }
    }
    return result;
  }

  /// Kódy odmítnutí do logu (`out_of_range×2, future_timestamp`) — ⛔ bez
  /// hodnot (PHI), jen strojové kódy.
  static String _kodyOdmitnuti(Iterable<OdmitnutaPolozka> odmitnute) {
    final pocty = <String, int>{};
    for (final o in odmitnute) {
      final k = o.kod ?? 'bez_kodu';
      pocty[k] = (pocty[k] ?? 0) + 1;
    }
    return pocty.entries
        .map((e) => e.value > 1 ? '${e.key}×${e.value}' : e.key)
        .join(', ');
  }

  /// ⭐ PA-P1 (O138 B): testovací vstup do pushe glykémií bez celého syncu.
  @visibleForTesting
  Future<int> pushGlucoseReadingsForTest() =>
      _pushGlucoseReadings(StringBuffer());

  /// Testovací vstup do pushe dávek (nové + opravy + smazání) bez celého syncu.
  @visibleForTesting
  Future<int> pushInsulinDosesForTest() => _pushInsulinDoses(StringBuffer());

  /// V2a-OPRAVY: totéž jako [pushInsulinDosesForTest], ale vrátí i výsledek
  /// domén (co by sync nahlásil — OK / chyba), ať jde ověřit DK11.
  @visibleForTesting
  Future<SyncOutcome> pushInsulinDosesOutcomeForTest() async {
    final outcome = SyncOutcome();
    final predchozi = _activeOutcome;
    _activeOutcome = outcome;
    try {
      await _pushInsulinDoses(StringBuffer());
    } finally {
      _activeOutcome = predchozi;
    }
    return outcome;
  }

  /// Testovací vstup do aplikace jedné položky v2 change feedu (inzulín).
  @visibleForTesting
  Future<bool> applyInsulinChangeV2ForTest(Map<String, dynamic> item) =>
      _applyInsulinChangeV2(item);

  /// Testovací vstup do legacy pullu jedné dávky.
  @visibleForTesting
  Future<String> upsertInsulinFromServerForTest(Map<String, dynamic> item) =>
      _upsertInsulinFromServer(item);

  /// Testovací vstup do upsertu záznamu jídla ze serveru (FOOD05).
  @visibleForTesting
  Future<void> upsertMealEventFromServerForTest(Map<String, dynamic> item) =>
      _upsertMealEventFromServer(item);

  /// Testovací vstup do dohojení záporných `meal_id` po stažení katalogu.
  @visibleForTesting
  Future<int> dohojitMealIdZaznamuForTest() => _dohojitMealIdZaznamu();

  // ─── V2b-M1: testovací vstupy (FOOD04, MU01, Q11 i, M30) ───────────────

  /// Push záznamů jídel (založení i úpravy) bez celého syncu.
  @visibleForTesting
  Future<int> pushMealEventsForTest() => _pushMealEvents(StringBuffer());

  /// Push úprav položek katalogu bez celého syncu.
  @visibleForTesting
  Future<int> pushUpravyJidelKataloguForTest() =>
      _pushUpravyJidelKatalogu(StringBuffer());

  /// Pull katalogu (včetně jednorázového porovnání Q11 i) bez celého syncu.
  @visibleForTesting
  Future<int> pullMealsCatalogForTest() => _pullMealsCatalog(StringBuffer());

  /// T2-C: testovací vstup do založení lokálních jídel na serveru.
  @visibleForTesting
  Future<int> pushLocalMealsForTest() => _pushLocalMeals(StringBuffer());

  /// Odeslání ručních vazeb dávka ↔ jídlo bez celého syncu.
  @visibleForTesting
  Future<int> pushVazbyDavekForTest() => _pushVazbyDavek(StringBuffer());

  // ─── ⭐ M30 / Q4 A (V2b-M1): ruční vazba dávka ↔ jídlo z fronty ─────────

  /// ⭐ M65 (V4-F1, audit 2026-09-23): chyba odeslání položky `sync_queue`,
  /// která NENÍ trvalé odmítnutí (to řeší volající přes `markDeadLetter`).
  ///
  /// * VÝPADEK ([jePrechodnaChybaVazby]: bez odpovědi, 5xx, 401/408/429)
  ///   ⇒ [SyncQueueDao.zaznamenatVypadek] — roste backoff, ale položka
  ///   ⛔ nikdy nevypadne z fronty jen kvůli délce výpadku;
  /// * ostatní (např. 403) ⇒ [SyncQueueDao.markAttempt] jako dřív
  ///   (po 8 pokusech dead-letter, vidět jako blokovaná).
  ///
  /// Stejné rozdělení jako vazby dávek (V2b-OPRAVY bod 7).
  Future<void> _zaznamenatChybuFronty(
    int queueId,
    int? statusCode,
    String error,
  ) {
    if (jePrechodnaChybaVazby(statusCode)) {
      return _db.syncQueueDao.zaznamenatVypadek(id: queueId, error: error);
    }
    return _db.syncQueueDao.markAttempt(id: queueId, error: error);
  }

  /// ⭐ M65 (V4-F1): položky, které do dead-letter dostal jen výpadek ve
  /// starší verzi appky, vrátí do fronty. Vazby dávek a rozdíly katalogu
  /// mají vlastní pravidla ⇒ ⛔ nesahat. Chyba ⛔ nesmí shodit sync.
  Future<void> _vratitObetiVypadku(StringBuffer log) async {
    try {
      final n = await _db.syncQueueDao.vratitObetiVypadku(
        vynechatTypy: const [
          InsulinDoseDao.frontaVazbaDavky,
          frontaRozdilKatalogu,
        ],
      );
      if (n > 0) {
        log.writeln('Sync queue: $n položek vráceno po výpadku (M65)');
        _addLog('Sync queue: $n items revived after outage (M65)');
      }
    } catch (e) {
      dev.log('[Sync] M65 revive failed (ignored): $e');
    }
  }

  /// Testovací vstup do generického pushe s opakováním (M65).
  @visibleForTesting
  Future<bool> pushWithRetryForTest({
    required String path,
    required Map<String, dynamic> data,
    required SyncQueueRow queueItem,
  }) =>
      _pushWithRetry(
        path: path,
        data: data,
        onSuccess: (_) async {
          await _db.syncQueueDao.deleteById(queueItem.id);
        },
        onDuplicate: (_) async {
          await _db.syncQueueDao.deleteById(queueItem.id);
        },
        queueItem: queueItem,
        log: StringBuffer(),
      );

  /// Testovací vstup do vrácení obětí výpadku (M65).
  @visibleForTesting
  Future<void> vratitObetiVypadkuForTest() =>
      _vratitObetiVypadku(StringBuffer());

  /// Testovací vstup do pushe léčby hypa (M20).
  @visibleForTesting
  Future<int> pushRescueEventsForTest() => _pushRescueEvents(StringBuffer());

  /// NEW-MOB-02: testovací vstupy do pushe tlaku / HbA1c / váhy.
  @visibleForTesting
  Future<int> pushBloodPressureForTest() => _pushBloodPressure(StringBuffer());

  @visibleForTesting
  Future<int> pushHba1cForTest() => _pushHba1c(StringBuffer());

  @visibleForTesting
  Future<int> pushWeightForTest() => _pushWeight(StringBuffer());

  /// Testovací vstup do upsertu léčby hypa ze serveru (M20).
  @visibleForTesting
  Future<void> upsertRescueFromServerForTest(Map<String, dynamic> item) =>
      _upsertRescueFromServer(item);

  /// V2b-OPRAVY bod 7: přechodná chyba odeslání vazby (nepočítá se do
  /// dead-letter): bez odpovědi (síť, timeout), 5xx, 401, 408, 429.
  static bool jePrechodnaChybaVazby(int? statusCode) =>
      statusCode == null ||
      statusCode >= 500 ||
      statusCode == 401 ||
      statusCode == 408 ||
      statusCode == 429;

  /// Odešle nevyřízené záměry vazby (`PATCH /insulin/doses/{id}/link`),
  /// jakmile mají dávka i jídlo serverové id. Server po změně vazby sám
  /// přestaví historii obou jídel (V2b-A2). Do té doby záměr čeká —
  /// ⛔ nic se nezahodí potichu.
  Future<int> _pushVazbyDavek(StringBuffer log) async {
    final zamery = await _insulinDao.getZameryVazby();
    final aktivni = zamery
        .where((z) => z.attempts < SyncQueueDao.maxSyncAttempts)
        .toList();
    if (aktivni.isEmpty) return 0;
    log.writeln('Push dose links: ${aktivni.length} pending');
    final generace = AccountScope.currentGeneration;
    // ⭐ U2-2 Ⓐ samooprava: dávka „odeslaná, ale bez serverového id"
    // (batch push id nevrací — `serverId = 0` — a pull ji nenavázal) ⇒
    // dohledat id podle `idempotency_key` jako u tombstonů.
    final naServeruNeni = await _dohledatIdDavekProVazby(aktivni, log);
    if (!AccountScope.isCurrent(generace)) return 0;
    var count = 0;
    var cekaji = 0;
    var anyFailed = false;
    for (final z in aktivni) {
      if (!AccountScope.isCurrent(generace)) return count;
      final davka = await _insulinDao.findByLocalUuid(z.entityLocalUuid);
      if (davka == null || davka.isDeleted) {
        // Dávka je pryč (smazaná) — vazba nemá smysl.
        await _db.syncQueueDao.deleteById(z.id);
        continue;
      }
      final davkaSid = davka.serverId;
      if (davkaSid == null || davkaSid <= 0) {
        // dávka ještě není na serveru / nemá navázané id
        // ⭐ U2-2 Ⓑ: ⛔ nečekat potichu — zapsat proč (panel po 2 h).
        cekaji++;
        await _db.syncQueueDao.zapsatDuvodCekani(
          id: z.id,
          duvod: _duvodCekaniNaDavku(davka, naServeruNeni),
        );
        continue;
      }
      final jidloUuid = InsulinDoseDao.jidloZeZameru(z.operation);
      int? jidloSid;
      if (jidloUuid != null) {
        final jidlo = await _db.mealEventDao.getByLocalUuid(jidloUuid);
        if (jidlo == null || jidlo.isDeleted) {
          // Cílové jídlo uživatel mezitím smazal ⇒ vazbu nejde doručit.
          // ⛔ Tiše nezahodit: položka zůstane jako blokovaná.
          await _db.syncQueueDao.markDeadLetter(
            id: z.id,
            error: duvodJidloSmazano,
          );
          anyFailed = true;
          continue;
        }
        jidloSid = jidlo.serverId;
        if (jidloSid == null) {
          // jídlo ještě není na serveru
          // ⭐ U2-2 Ⓑ: proč — server ho odmítl (dead-letter), nebo čeká.
          cekaji++;
          await _db.syncQueueDao.zapsatDuvodCekani(
            id: z.id,
            duvod: await _duvodCekaniNaJidlo(jidloUuid),
          );
          continue;
        }
      }
      try {
        final resp = await _dio.patch(
          '${ApiConstants.insulinDosesPath}$davkaSid/link',
          data: <String, dynamic>{'meal_event_id': jidloSid},
        );
        final code = resp.statusCode ?? 0;
        if (code == 200 || code == 204) {
          if (!AccountScope.isCurrent(generace)) return count;
          await _insulinDao.uzavritZamerVazby(
            queueId: z.id,
            doseLocalUuid: davka.localUuid,
            mealEventServerId: jidloSid,
          );
          count++;
        } else {
          // V2b-OPRAVY bod 7: neočekávaný kód bez výjimky = přechodné,
          // ⛔ nepočítat do pokusů (dead-letter jen trvalá 4xx).
          await _db.syncQueueDao.zaznamenatPrechodnouChybu(
            id: z.id,
            error: 'HTTP $code',
          );
          anyFailed = true;
        }
      } on DioException catch (e) {
        final code = e.response?.statusCode;
        if (code == 404 || code == 400 || code == 422) {
          // Dávka nebo jídlo na serveru není (smazané jinde) ⇒ neopakovat,
          // ale nechat vidět jako blokované (DK11).
          await _db.syncQueueDao.markDeadLetter(
            id: z.id,
            error: 'HTTP $code (permanent): ${e.response?.data}',
          );
        } else if (jePrechodnaChybaVazby(code)) {
          // ⭐ V2b-OPRAVY (revize V2b bod 6/zadání bod 7): výpadek sítě,
          // timeout, 5xx, 401/408/429 ⛔ NEpočítat do 8 pokusů. Dřív 8
          // syncí při výpadku serveru (pár minut) ⇒ záměr spadl do „⚠ zadej
          // znovu" a uživatelovo přiřazení se zahodilo. Záměr teď počká,
          // dokud server nepřijme nebo trvale neodmítne (4xx výše).
          await _db.syncQueueDao.zaznamenatPrechodnouChybu(
            id: z.id,
            error: '${e.type}: ${e.message}',
          );
        } else {
          await _db.syncQueueDao.markAttempt(
            id: z.id,
            error: '${e.type}: ${e.message}',
          );
        }
        log.writeln('  PATCH link dávky $davkaSid failed: ${e.type} $code');
        anyFailed = true;
      }
    }
    if (cekaji > 0) {
      log.writeln('Push dose links: $cekaji čeká na serverové id');
    }
    if (anyFailed) {
      _domainFail('insulin_link', 'dose link PATCH failed', pushed: count);
    } else {
      _domainOk('insulin_link', pushed: count);
    }
    return count;
  }

  // ─── ⭐ U2-2 (7. 10. 2026): proč záměr vazby čeká + samooprava id dávky ──

  /// Kódy důvodu čekání záměru vazby v `sync_queue.last_error`
  /// (⛔ strojové, bez hodnot; panel „Vyžaduje pozornost" je přeloží).
  static const String duvodCekaPrefix = 'ceka:';
  static const String duvodCekaJidloOdmitnuto = 'ceka:jidlo_odmitnuto';
  static const String duvodCekaJidloNeodeslano = 'ceka:jidlo_neodeslano';
  static const String duvodCekaDavkaNeodeslana = 'ceka:davka_neodeslana';
  static const String duvodCekaDavkaOdmitnuta = 'ceka:davka_odmitnuta';
  static const String duvodCekaDavkaBezId = 'ceka:davka_bez_id';
  static const String duvodCekaDavkaNaServeruNeni =
      'ceka:davka_na_serveru_neni';

  /// `last_error` záměru, jehož cílové jídlo bylo v telefonu smazáno.
  static const String duvodJidloSmazano = 'meal_event smazán lokálně';

  /// Za jak dlouho po založení záměru se smí dohledávat id dávky (dřív ho
  /// obvykle naváže pull change feedu sám).
  static const Duration _vazbyDohledatPo = Duration(minutes: 10);

  /// Dohledání (stránkovaný GET) nejvýš jednou za tuto dobu.
  static const Duration _vazbyDohledatJednouZa = Duration(minutes: 30);

  /// Dávka „odeslaná, ale bez serverového id" (`synced` s `serverId`
  /// 0 / null) — jen ta se dohledává; neodeslaná (`pending*`) počká na push.
  static bool _davkaCekaNaId(InsulinDoseRow d) =>
      !d.isDeleted &&
      d.syncStatus == 'synced' &&
      (d.serverId == null || d.serverId! <= 0);

  String _duvodCekaniNaDavku(InsulinDoseRow d, Set<String> naServeruNeni) {
    if (d.syncStatus == InsulinDoseDao.stavOdmitnuto) {
      return duvodCekaDavkaOdmitnuta;
    }
    if (d.syncStatus != 'synced') return duvodCekaDavkaNeodeslana;
    if (naServeruNeni.contains(d.localUuid)) {
      return duvodCekaDavkaNaServeruNeni;
    }
    return duvodCekaDavkaBezId;
  }

  Future<String> _duvodCekaniNaJidlo(String jidloUuid) async {
    final polozky = await (_db.select(_db.syncQueueTable)
          ..where(
            (t) =>
                t.entityType.equals('meal_event') &
                t.entityLocalUuid.equals(jidloUuid),
          ))
        .get();
    final odmitnuto =
        polozky.any((q) => q.attempts >= SyncQueueDao.maxSyncAttempts);
    return odmitnuto ? duvodCekaJidloOdmitnuto : duvodCekaJidloNeodeslano;
  }

  /// ⭐ U2-2 Ⓐ: dávky čekajících záměrů, které server má, ale telefon nezná
  /// jejich id (`serverId = 0` po batch pushi, pull je nenavázal), se
  /// dohledají stránkovaným `GET /insulin/doses/` podle `idempotency_key`
  /// (stejné dohledání jako u tombstonů, [_dohledatIdDavekProSmazani]).
  /// Nalezené ⇒ [InsulinDoseDao.updateServerId] (záměr hned odejde).
  /// Vrací lokální UUID dávek, které server jako aktivní PROKAZATELNĚ nemá
  /// (celé okno prošlé) — typicky `duplicate` na dřív smazanou dávku se
  /// stejným klíčem pera; ty appka sama nenaváže ⇒ důvod
  /// [duvodCekaDavkaNaServeruNeni] (hlásí se, ⛔ nic se nemaže).
  /// Chyba sítě ⇒ prázdná množina, zkusí se příště. ⛔ Nehází.
  Future<Set<String>> _dohledatIdDavekProVazby(
    List<SyncQueueRow> aktivni,
    StringBuffer log,
  ) async {
    final ted = DateTime.now();
    final posledni = _posledniDohledaniVazeb;
    if (posledni != null &&
        ted.difference(posledni) < _vazbyDohledatJednouZa) {
      return const <String>{};
    }
    final kandidati = <InsulinDoseRow>[];
    for (final z in aktivni) {
      if (ted.difference(z.createdAt) < _vazbyDohledatPo) continue;
      final d = await _insulinDao.findByLocalUuid(z.entityLocalUuid);
      if (d != null && _davkaCekaNaId(d)) kandidati.add(d);
    }
    if (kandidati.isEmpty) return const <String>{};
    _posledniDohledaniVazeb = ted;
    try {
      final dohledani = await _dohledatIdDavekProSmazani(kandidati, log);
      if (dohledani == null) return const <String>{};
      final neni = <String>{};
      var navazano = 0;
      for (final d in kandidati) {
        final sid = dohledani.nalezene[d.idempotencyKey];
        if (sid != null && sid > 0) {
          await _insulinDao.updateServerId(d.localUuid, sid);
          navazano++;
        } else if (dohledani.uplny) {
          neni.add(d.localUuid);
        }
      }
      if (navazano > 0) {
        log.writeln('Push dose links: $navazano id dávek dohledáno (U2-2)');
        _addLog('Dose links: $navazano dose id(s) resolved by key');
      }
      if (neni.isNotEmpty) {
        log.writeln('Push dose links: ${neni.length} dávek server nemá');
        _addLog('Dose links: ${neni.length} dose(s) not on server');
      }
      return neni;
    } catch (e) {
      log.writeln('  dose id lookup for links failed: $e');
      return const <String>{};
    }
  }

  /// ⭐ U2-2 Ⓒ: „Zkusit odeslat znovu" z panelu „Vyžaduje pozornost".
  ///
  /// Dřív tlačítko jen spustilo [sync] — trvale odmítnuté (dead-letter)
  /// položky [SyncQueueDao.getPending] dál vynechával, při běžícím syncu /
  /// offline se nestalo nic a uživatel neviděl žádnou odezvu (⛔ DK11).
  /// Teď:
  ///  1. sync už běží ⇒ [StavOdeslaniZnovu.bezi] (nic se nemění),
  ///  2. dead-letter položky (mimo rozdíly katalogu — ty čekají na
  ///     rozhodnutí) se VÝSLOVNĚ vrátí do fronty
  ///     ([SyncQueueDao.vratitDeadLetterDoFronty]); ⛔ obsah se nemění,
  ///  3. offline ⇒ [StavOdeslaniZnovu.offline] (odejdou po připojení),
  ///  4. jinak sync, počká se na výsledek a spočítá „odesláno N /
  ///     blokováno: důvod / čeká: důvod".
  /// Co server znovu trvale odmítne, spadne zpátky do dead-letter
  /// (⛔ nic se nemaže).
  Future<VysledekOdeslaniZnovu> zkusitOdeslatZnovu() async {
    if (_isSyncing) {
      return const VysledekOdeslaniZnovu(stav: StavOdeslaniZnovu.bezi);
    }
    var vracene = const <int>[];
    var sledovane = const <int>{};
    try {
      vracene = await _db.syncQueueDao.vratitDeadLetterDoFronty(
        vynechatTypy: const [frontaRozdilKatalogu],
      );
      final vazby = await _insulinDao.getZameryVazby();
      sledovane = <int>{
        ...vracene,
        for (final z in vazby)
          if (z.attempts < SyncQueueDao.maxSyncAttempts) z.id,
      };
    } catch (e) {
      return VysledekOdeslaniZnovu(
        stav: StavOdeslaniZnovu.chyba,
        chyba: '$e',
      );
    }
    _posledniDohledaniVazeb = null; // samo-dohledání id hned
    if (vracene.isNotEmpty) {
      _addLog('Retry: ${vracene.length} dead-letter item(s) back in queue');
    }
    if (!_connectivity.isOnline) {
      return VysledekOdeslaniZnovu(
        stav: StavOdeslaniZnovu.offline,
        vraceno: vracene.length,
      );
    }
    final r = await sync();
    if (r.skipped) {
      return VysledekOdeslaniZnovu(
        stav: StavOdeslaniZnovu.bezi,
        vraceno: vracene.length,
      );
    }
    if (r.error == 'offline') {
      return VysledekOdeslaniZnovu(
        stav: StavOdeslaniZnovu.offline,
        vraceno: vracene.length,
      );
    }
    final fronta = await _db.syncQueueDao.getAllQueued(limit: 2000);
    final zbyva = fronta.map((q) => q.id).toSet();
    final blokovane = fronta
        .where(
          (q) =>
              q.attempts >= SyncQueueDao.maxSyncAttempts &&
              q.entityType != frontaRozdilKatalogu,
        )
        .toList();
    final cekajici = fronta
        .where(
          (q) =>
              q.entityType == InsulinDoseDao.frontaVazbaDavky &&
              q.attempts < SyncQueueDao.maxSyncAttempts,
        )
        .toList();
    return VysledekOdeslaniZnovu(
      stav: r.error == null
          ? StavOdeslaniZnovu.hotovo
          : StavOdeslaniZnovu.chyba,
      vraceno: vracene.length,
      odeslano: sledovane.where((id) => !zbyva.contains(id)).length,
      blokovano: blokovane.length,
      duvodBlokace: blokovane.isEmpty ? null : blokovane.first.lastError,
      ceka: cekajici.length,
      duvodCekani: cekajici.isEmpty ? null : cekajici.first.lastError,
      chyba: r.error,
    );
  }

  /// AUDIT-FIX 2026-07 (3.2): vytáhne indexy odmítnutých položek z odpovědi
  /// batch endpointů (`rejected_items: [{index, reason}, …]` — index míří
  /// do odeslaného pole, viz backend schemas/glucose.py + insulin.py).
  static Set<int> _parseRejectedIndexes(dynamic responseData) {
    final result = <int>{};
    if (responseData is Map) {
      final raw = responseData['rejected_items'];
      if (raw is List) {
        for (final r in raw) {
          if (r is Map) {
            final idx = r['index'];
            if (idx is int) result.add(idx);
          }
        }
      }
    }
    return result;
  }

  // ─── PULL: Meal events ──────────────────────────────────────────

  // H2: how far back the periodic DEEP backfill of meal events reaches.
  // ~6 měsíců historie jídel pro vyhledávání v Deníku offline.
  static const Duration _mealBackfillWindow = Duration(days: 180);

  // H2: how often the deep backfill re-runs (stejně jako glukóza/insulin = 7 d).
  static const int _mealBackfillIntervalDays = 7;

  Future<int> _pullMealEvents(StringBuffer log) async {
    // H2 FIX (2026-06): dříve jediný GET /meal-events/ bez paginace →
    // server vrátil jen page 1 (20 nejnovějších) a navíc IGNOROVAL `since`
    // (ten endpoint zná jen from/to/page). Důsledek: starší historie se do
    // lokální DB nikdy nestáhla → hledání v Deníku „vidělo" jen ~poslední
    // měsíc. Nyní stránkujeme přes VŠECHNY stránky (jako katalog jídel).
    //
    // H2 (2026-06, rozšíření): tři režimy okna `from`:
    //  • DEEP backfill — první sync (last_sync == null) NEBO poslední deep
    //    backfill byl > 7 dní zpět: stáhne ~180 dní (6 měsíců) historie,
    //    aby Deník měl půlroční historii jídel lokálně i po čase (ne jen po
    //    úplně prvním syncu). Stránkováno po 100 → výkonově OK.
    //  • inkrementální sync — okno `from` = last_sync − 48 h (malý překryv
    //    kvůli editacím), ať netaháme měsíce při každém běžném syncu.
    var pulled = 0;
    // AUD7-010: okno staví z lastFullSuccess (NE lastCompleted). null = zatím
    // žádný plný úspěch → deep-backfill; jinak inkrement 48h od posledního
    // ÚPLNÉHO cyklu (po částečném selhání se okno zopakuje, editace se neodloží).
    final bool firstSync = _lastFullSyncTime == null;
    final lastBackfill = await _settings.getLastMealEventBackfill();
    final bool needsDeepBackfill = firstSync ||
        lastBackfill == null ||
        DateTime.now().toUtc().difference(lastBackfill).inDays >
            _mealBackfillIntervalDays;

    // DEEP: ~180 dní zpět (omezené okno → bounded, rychlé stránkování).
    // INCREMENTAL: 48h překryv stejně jako u glukózy/insulinu.
    final DateTime fromDt = needsDeepBackfill
        ? DateTime.now().toUtc().subtract(_mealBackfillWindow)
        : _lastFullSyncTime!.toUtc().subtract(const Duration(hours: 48));
    final String fromIso = fromDt.toIso8601String();

    try {
      var page = 1;
      const pageSize = 100; // max povolený API
      var hasMore = true;
      var deletedCount = 0;

      while (hasMore) {
        final queryParams = <String, dynamic>{
          'page': page,
          'page_size': pageSize,
          'from': fromIso,
        };

        final response = await _dio.get(
          ApiConstants.mealEventsPath,
          queryParameters: queryParams,
        );

        if (response.statusCode != 200) {
          log.writeln('Pull meal_events: HTTP ${response.statusCode}');
          _domainFail('meal_events', 'pull HTTP ${response.statusCode}',
              pulled: pulled,); // O-02
          break;
        }

        final data = response.data;
        final List<dynamic> items;
        int total = 0;
        if (data is Map<String, dynamic>) {
          items = (data['results'] as List<dynamic>?) ??
              (data['items'] as List<dynamic>?) ??
              <dynamic>[];
          total = (data['total'] as int?) ?? items.length;
        } else if (data is List) {
          items = data;
          total = items.length;
        } else {
          items = [];
        }

        for (final item in items) {
          if (item is! Map<String, dynamic>) continue;
          final isDeleted = item['is_deleted'] as bool? ?? false;
          await _upsertMealEventFromServer(item);
          if (isDeleted) deletedCount++;
          pulled++;
        }

        hasMore = pulled < total && items.isNotEmpty;
        page++;
        if (page > 200) break; // Safety: max 20 000 events
      }

      log.writeln('Pull meal_events: $pulled items (deleted: $deletedCount, '
          'deepBackfill=$needsDeepBackfill, from=$fromIso)');
      if (deletedCount > 0) {
        _addLog('Deleted $deletedCount meal_events from server');
      }
      // H2: po úspěšném deep backfillu posuň kurzor → další proběhne až za
      // ~7 dní (běžné inkrementální syncy mezitím jedou na 48h okně).
      if (needsDeepBackfill) {
        await _settings.setLastMealEventBackfill(DateTime.now().toUtc());
        _addLog('Meal events deep backfill done (~180d)');
      }
      _domainOk('meal_events', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln(
        'Pull meal_events failed: ${e.type} ${e.response?.statusCode}',
      );
      _domainFail('meal_events', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  // ─── PULL: Meals catalog ────────────────────────────────────────

  Future<int> _pullMealsCatalog(StringBuffer log) async {
    var pulled = 0;
    // ⭐ Q11 i) (V2b-M1): první pull po aktualizaci porovná staré položky
    // telefon × server; rozdíl ⛔ nepřepíše, odloží ho k otázce.
    final porovnat = !(await _porovnaniKataloguHotovo());
    var uplne = true;
    var odlozeno = 0;
    try {
      // M255: Paginate through ALL pages (server default page_size=20 is too low)
      var page = 1;
      const pageSize = 100; // max allowed by API
      var hasMore = true;
      var deletedCount = 0;

      while (hasMore) {
        final response = await _dio.get(
          ApiConstants.mealsPath,
          queryParameters: {'page': page, 'page_size': pageSize},
        );
        if (response.statusCode != 200) {
          log.writeln('Pull meals: HTTP ${response.statusCode}');
          _domainFail('meals', 'pull HTTP ${response.statusCode}',
              pulled: pulled,); // O-02
          uplne = false;
          break;
        }

        final data = response.data;
        final List<dynamic> items;
        int total = 0;
        if (data is Map<String, dynamic>) {
          items = (data['results'] as List<dynamic>?) ??
              (data['items'] as List<dynamic>?) ??
              <dynamic>[];
          total = (data['total'] as int?) ?? items.length;
        } else if (data is List) {
          items = data;
          total = items.length;
        } else {
          items = [];
        }

        for (final item in items) {
          if (item is! Map<String, dynamic>) continue;
          final isActive = item['is_active'] as bool? ?? true;
          final isDeleted = item['is_deleted'] as bool? ?? false;
          if (await _upsertMealFromServer(item, porovnat: porovnat)) {
            odlozeno++;
          }
          if (!isActive || isDeleted) deletedCount++;
          pulled++;
        }

        // Check if there are more pages
        hasMore = pulled < total && items.isNotEmpty;
        page++;
        if (page > 50) break; // Safety: max 5000 meals
      }

      log.writeln('Pull meals: $pulled items (deleted: $deletedCount)');
      if (deletedCount > 0) {
        _addLog('Deleted $deletedCount meals from server');
      }
      if (odlozeno > 0) {
        log.writeln(
          'Pull meals: $odlozeno rozdílů telefon × server čeká '
          'na rozhodnutí (Q11 i)',
        );
        _addLog('Catalog: $odlozeno phone/server difference(s) to decide');
      }
      // Q11 i): „jednou" = po prvním ÚPLNĚ doběhlém pullu katalogu.
      if (porovnat && uplne) await _oznacitPorovnaniKataloguHotovo();
      _domainOk('meals', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln('Pull meals failed: ${e.type} ${e.response?.statusCode}');
      _domainFail('meals', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  // ─── PULL: Categories ───────────────────────────────────────────

  Future<int> _pullCategories(StringBuffer log) async {
    var pulled = 0;
    try {
      final response = await _dio.get(ApiConstants.mealCategoriesPath);
      if (response.statusCode != 200) {
        log.writeln('Pull categories: HTTP ${response.statusCode}');
        _domainFail('meals', 'categories HTTP ${response.statusCode}'); // O-02
        return 0;
      }

      final data = response.data;
      final List<dynamic> items;
      if (data is Map<String, dynamic>) {
        items = (data['results'] as List<dynamic>?) ??
            (data['items'] as List<dynamic>?) ??
            <dynamic>[];
      } else if (data is List) {
        items = data;
      } else {
        items = [];
      }

      for (final item in items) {
        if (item is! Map<String, dynamic>) continue;
        await _upsertCategoryFromServer(item);
        pulled++;
      }
      log.writeln('Pull categories: $pulled items');
      _domainOk('meals', pulled: pulled); // O-02 (merge s meals push/pull)
    } on DioException catch (e) {
      log.writeln(
        'Pull categories failed: ${e.type} ${e.response?.statusCode}',
      );
      _domainFail('meals', 'categories pull failed: ${e.type}');
    }
    return pulled;
  }

  // ─── PULL: Glucose readings ─────────────────────────────────────

  // M106: Separate glucose pull timestamp + periodic full sync (7 days).
  // M107: 48h buffer on incremental pull — backend filters by `timestamp`
  // (not `updated_at`), so records added on another device with older
  // timestamps would be missed without the overlap window.
  Future<int> _pullGlucoseReadings(
    StringBuffer log, {
    Duration? glucoseLookback,
  }) async {
    var pulled = 0;

    try {
      final lastPull = await _settings.getLastGlucosePull();
      final needsFullSync = lastPull == null ||
          DateTime.now().toUtc().difference(lastPull).inDays > 7;
      // M107: Subtract 48h buffer so records with older timestamps
      // (e.g. entered on another device) are not missed.
      // M111: When lastPull is null (first sync), use 90 days ago instead
      // of null to avoid unbounded query hitting backend limit cap.
      DateTime sinceTime;
      if (needsFullSync) {
        sinceTime = DateTime.now().toUtc().subtract(const Duration(days: 90));
      } else {
        sinceTime = lastPull.toUtc().subtract(const Duration(hours: 48));
      }
      // AUDIT-FIX 2026-06: dashboard lookback (úzké okno) zužuje JEN inkrementální
      // sync. Na čerstvé instalaci / po >7 dnech (needsFullSync) se MUSÍ stáhnout
      // celých 90 dní — jinak appka po reinstalaci ukáže jen pár hodin historie
      // (regrese z B3). Proto clamp NEaplikujeme při plném syncu.
      if (glucoseLookback != null && !needsFullSync) {
        final dashboardSince = DateTime.now().toUtc().subtract(glucoseLookback);
        if (sinceTime.isBefore(dashboardSince)) {
          sinceTime = dashboardSince;
        }
      }
      final since = sinceTime.toIso8601String();
      // M112: Request max 1440 items (was backend default 500 → data loss).
      const pullLimit = 1440;
      debugPrint(
        'PULL GLUCOSE: needsFullSync=$needsFullSync '
        'lastPull=$lastPull since=$since limit=$pullLimit '
        'lookback=$glucoseLookback',
      );

      // AUDIT-FIX 2026-06: newest_first=true → backend vrátí NEJNOVĚJŠÍCH 1440
      // (DESC). Dřív ASC vracelo nejstarších 1440 → po reinstalaci se recent
      // data (graf) vůbec nestáhla, i když server má měsíce historie. Lokální
      // DB potřebuje jen recent (~24 h) pro graf; statistiky čtou ze serveru.
      final queryParams = <String, dynamic>{
        'since': since,
        'limit': pullLimit,
        'newest_first': true,
      };

      final response = await _dio.get(
        ApiConstants.glucoseReadingsPath,
        queryParameters: queryParams,
      );

      if (response.statusCode != 200) {
        log.writeln('Pull glucose: HTTP ${response.statusCode}');
        _domainFail('glucose', 'pull HTTP ${response.statusCode}'); // O-02
        return 0;
      }

      final data = response.data;
      final List<dynamic> items;
      if (data is Map<String, dynamic>) {
        items = (data['items'] as List<dynamic>?) ??
            (data['results'] as List<dynamic>?) ??
            <dynamic>[];
      } else if (data is List) {
        items = data;
      } else {
        items = [];
      }

      for (final item in items) {
        if (item is! Map<String, dynamic>) continue;
        await _upsertGlucoseFromServer(item);
        pulled++;
      }
      log.writeln('Pull glucose: $pulled items');

      // AUDIT-FIX 2026-06: s newest_first=true dostáváme vždy NEJNOVĚJŠÍ data,
      // takže kurzor = teď. Deep historii lokálně nepotřebujeme (graf max 24 h,
      // statistiky/report čtou přímo ze serveru). Dřívější ASC kurzor zrušen.
      await _settings.setLastGlucosePull(DateTime.now().toUtc());
      _domainOk('glucose', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln('Pull glucose failed: ${e.type} ${e.response?.statusCode}');
      _domainFail('glucose', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  // ─── PULL: Insulin doses ────────────────────────────────────────

  // M106: Separate insulin pull timestamp + periodic full sync (7 days).
  // M107: 48h buffer on incremental pull — backend filters by `timestamp`
  // (not `updated_at`), so records added on another device with older
  // timestamps would be missed without the overlap window.
  Future<int> _pullInsulinDoses(StringBuffer log) async {
    var pulled = 0;

    try {
      final lastPull = await _settings.getLastInsulinPull();
      // Full sync if: never pulled OR last pull > 7 days ago.
      final needsFullSync = lastPull == null ||
          DateTime.now().toUtc().difference(lastPull).inDays > 7;
      // M107: Subtract 48h buffer so records with older timestamps
      // (e.g. entered on another device) are not missed.
      // M111: When lastPull is null (first sync), use 90 days ago instead
      // of null to avoid unbounded query hitting backend limit cap.
      final DateTime sinceTime;
      if (needsFullSync) {
        sinceTime = DateTime.now().toUtc().subtract(const Duration(days: 90));
      } else {
        sinceTime = lastPull.toUtc().subtract(const Duration(hours: 48));
      }
      final since = sinceTime.toIso8601String();
      // M112: Request max 1440 items (was backend default 500 → data loss).
      const pullLimit = 1440;
      debugPrint(
        'PULL INSULIN: needsFullSync=$needsFullSync '
        'lastPull=$lastPull since=$since limit=$pullLimit',
      );

      final queryParams = <String, dynamic>{
        'since': since,
        'limit': pullLimit,
      };

      final response = await _dio.get(
        ApiConstants.insulinDosesPath,
        queryParameters: queryParams,
      );

      if (response.statusCode != 200) {
        log.writeln('Pull insulin: HTTP ${response.statusCode}');
        _domainFail('insulin', 'pull HTTP ${response.statusCode}'); // O-02
        return 0;
      }

      final data = response.data;
      final List<dynamic> items;
      if (data is Map<String, dynamic>) {
        items = (data['items'] as List<dynamic>?) ??
            (data['results'] as List<dynamic>?) ??
            <dynamic>[];
      } else if (data is List) {
        items = data;
      } else {
        items = [];
      }

      debugPrint('PULL INSULIN: received ${items.length} items from server');
      int inserted = 0, updatedSid = 0, skipped = 0;
      DateTime? lastItemTimestamp;

      for (final item in items) {
        if (item is! Map<String, dynamic>) continue;
        final result = await _upsertInsulinFromServer(item);
        pulled++;
        switch (result) {
          case 'inserted':
            inserted++;
          case 'updated-sid':
            updatedSid++;
          default:
            skipped++;
        }
        // Track timestamp of last item for smart cursor.
        final ts = item['timestamp'] as String?;
        if (ts != null) {
          final parsed = DateTime.tryParse(ts);
          if (parsed != null) lastItemTimestamp = parsed;
        }
      }
      debugPrint(
        'PULL INSULIN: done — inserted=$inserted '
        'updatedSid=$updatedSid skipped=$skipped',
      );
      log.writeln(
        'Pull insulin: $pulled items '
        '(new=$inserted sid=$updatedSid skip=$skipped)',
      );

      // M112: If we hit the limit, more data may exist on server.
      // Save last item's timestamp so next pull continues from there.
      if (pulled >= pullLimit && lastItemTimestamp != null) {
        debugPrint(
            'PULL INSULIN: hit limit $pullLimit — cursor at $lastItemTimestamp',);
        await _settings.setLastInsulinPull(lastItemTimestamp);
      } else {
        await _settings.setLastInsulinPull(DateTime.now().toUtc());
      }
      _domainOk('insulin', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln(
        'Pull insulin failed: ${e.type} ${e.response?.statusCode}',
      );
      _domainFail('insulin', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  // ─── M257b: PUSH + PULL rescue events ───────────────────────────

  /// Gramová část těla pro `/rescue/log` a `/rescue/{id}` (migrace 0071).
  ///
  /// ⚠️ POZOR NA PŮVOD GRAMÁŽE. Server bere `carbs_grams` v těle jako
  /// „uživatel gramáž deklaroval" (`carbs_source='declared'`, nejvyšší
  /// důvěra). Proto ho posíláme **jen když je lokální původ taky `declared`**
  /// (uživatel gramáž opsal z obalu nebo zadal ručně). U položky, jejíž
  /// gramáž je pořád jen náš předvyplněný NÁVRH, posíláme `item_key` +
  /// `amount` a gramy si dopočítá server z uživatelova katalogu → zůstane
  /// poctivé `catalog`. Jinak by se z odhadu stalo „ověřené" číslo, na
  /// kterém pak stojí vyhodnocení léčby hypoglykémie.
  ///
  /// Gramy tudy putují VÝHRADNĚ k retrospektivnímu vyhodnocení; do výpočtu
  /// dávky ani do COB NIKDY nevstupují.
  static Map<String, dynamic> _rescueCarbsPayload(RescueEventRow ev) {
    return <String, dynamic>{
      if (ev.rescueItemKey != null) 'item_key': ev.rescueItemKey,
      if (ev.carbType != null) 'carb_type': ev.carbType,
      if (ev.carbsGrams != null && ev.carbsSource == 'declared')
        'carbs_grams': ev.carbsGrams,
    };
  }

  /// ⭐ M20 (V4-F1, audit 2026-09-23): stabilní klíč události léčby hypa pro
  /// `POST /rescue/log` (`idempotency_key`, server migrace 0091).
  ///
  /// Hypo 3,2, zapíšeš 15 g hroznového cukru, síť vypadne těsně po odeslání
  /// ⇒ server uložil, telefon odpověď nedostal ⇒ příští sync pošle totéž
  /// znovu. Se stejným klíčem server vrátí PŮVODNÍ záznam (dřív 2× 15 g
  /// ⇒ v deníku a reportu 30 g).
  ///
  /// Lokální tabulka nemá UUID a ⛔ schéma Driftu se kvůli tomu nemění ⇒
  /// klíč je z NEMĚNNÝCH polí řádku: účet, lokální id, čas založení
  /// (sekundy). Tentýž řádek ⇒ vždy tentýž klíč (i po restartu appky);
  /// jiný řádek / jiná instalace ⇒ jiný klíč. Tvar `rescue:<u>:<id>:<s>`
  /// umí [_sparovatZachranuPodleKlice] rozebrat zpátky.
  static String klicZachrany(RescueEventRow ev) =>
      'rescue:${ev.userId}:${ev.localId}:'
      '${ev.createdAtLocal.toUtc().millisecondsSinceEpoch ~/ 1000}';

  /// ⭐ M20 (V4-F1): server vrátil záznam, který u něj už byl (pull ho přinesl
  /// dřív, než se telefon dozvěděl serverové id) ⇒ spáruj ho s lokálním
  /// řádkem podle klíče místo založení DRUHÉ kopie. Vrací `true`, když se
  /// spárovalo. Lokální stav vyhrává: čekající založení (`pending`) se změní
  /// na `pending_update` ⇒ push pošle PATCH s tím, co je v telefonu (třeba
  /// mezitím doplněnou poznámku); čekající smazání (`deleted`) teď konečně
  /// dostane serverové id a odejde jako DELETE.
  Future<bool> _sparovatZachranuPodleKlice(Object? klic, int serverId) async {
    if (klic is! String) return false;
    final casti = klic.split(':');
    if (casti.length != 4 || casti.first != 'rescue') return false;
    final localId = int.tryParse(casti[2]);
    if (localId == null) return false;
    final dao = _db.rescueEventDao;
    final radek = await dao.findByLocalId(localId);
    if (radek == null || radek.serverId != null) return false;
    if (klicZachrany(radek) != klic) return false;
    await dao.updateByLocalId(
      localId,
      RescueEventsTableCompanion(
        serverId: Value(serverId),
        syncStatus: radek.syncStatus == 'pending'
            ? const Value('pending_update')
            : const Value.absent(),
      ),
    );
    return true;
  }

  /// ⭐ V4-OPRAVY (revize V4, nález 3): text 404 z `PATCH /rescue/{id}`, když
  /// záznam neexistuje nebo je smazaný (`routers/rescue.py`, hlídá backend
  /// test `test_patch_smazaneho_vraci_404_s_textem`).
  static const String textZachranaNenalezena = 'Rescue event not found';

  /// `true` = odpověď routeru „záznam na serveru není" (404 + přesný text
  /// v `error` / `detail`). ⛔ 404 z proxy nebo špatné cesty sem nepatří —
  /// ta se opakuje dál jako dřív (nic se nesmaže naslepo).
  @visibleForTesting
  static bool jeZachranaNaServeruPryc(DioException e) {
    if (e.response?.statusCode != 404) return false;
    final data = e.response?.data;
    if (data is! Map) return false;
    return data['error'] == textZachranaNenalezena ||
        data['detail'] == textZachranaNenalezena;
  }

  /// ⭐ V4-OPRAVY (revize V4, nález 3): záznam léčby hypa byl na serveru
  /// smazán (web / jiný telefon), zatímco telefon čekal na odpověď nebo měl
  /// neodeslanou úpravu. Stejný výsledek jako tombstone z v2 feedu
  /// ([_applyRescueChangeV2] ⇒ `hardDeleteByServerId`): řádek z telefonu
  /// pryč. ⭐ DK11: ⛔ ne potichu — do historie notifikací se zapíše
  /// informace, co zmizelo a proč (bez vyskakovací notifikace).
  Future<void> _ukoncitZachranuSmazanouNaServeru(
    RescueEventRow ev,
    int serverId,
    StringBuffer log,
  ) async {
    final dao = _db.rescueEventDao;
    await dao.hardDelete(ev.localId);
    // Kopie z pullu se stejným serverovým id (pokud ji feed ještě nesmazal).
    await dao.hardDeleteByServerId(serverId);
    log.writeln(
      '  Push rescue #${ev.localId}: na serveru smazáno (#$serverId) '
      '⇒ odstraněno i z telefonu',
    );
    try {
      final t = ev.timestamp.toLocal();
      final kdy = '${t.day}. ${t.month}. ${t.hour}:'
          '${t.minute.toString().padLeft(2, '0')}';
      final gramy = ev.carbsGrams != null
          ? ' (${ev.carbsGrams!.toStringAsFixed(0)} g)'
          : '';
      final histId = NotificationCenter.newId();
      final l = await l10nProNotifikace();
      await NotificationCenter.record(
        id: histId,
        type: 'rescue_sync',
        title: l.rescueDeletedElsewhereTitle,
        body: l.rescueDeletedElsewhereBody(kdy, gramy),
        payload: NotificationCenter.payloadFor(histId),
      );
    } catch (e) {
      dev.log('[Sync] info o smazané léčbě selhalo: $e');
    }
  }

  /// ⭐ PA-P5 / V4O-3 (revize V4, nález 18): serverové id záznamu léčby hypa,
  /// který server zná pod klíčem [klicZachrany] — nebo `null`, když ho server
  /// nemá (POST nikdy nedorazil / už je smazaný / starý server klíč nenese).
  ///
  /// Hledá se v `GET /rescue/list` v okně ±2 dny kolem času léčby i času
  /// založení řádku (klíč je unikátní, okno jen šetří data). Neznámá odpověď
  /// (ne seznam, např. přihlašovací stránka Wi-Fi) ⇒ výjimka ⇒ řádek počká
  /// na další sync (⛔ nic se nemaže naslepo).
  Future<int?> _najitZachranuNaServeruPodleKlice(RescueEventRow ev) async {
    final klic = klicZachrany(ev);
    final a = ev.timestamp.toUtc();
    final b = ev.createdAtLocal.toUtc();
    final od = (a.isBefore(b) ? a : b).subtract(const Duration(days: 2));
    final doCasu = (a.isAfter(b) ? a : b).add(const Duration(days: 2));
    final response = await _dio.get(
      '/api/v1/rescue/list',
      queryParameters: {
        'start_date': od.toIso8601String(),
        'end_date': doCasu.toIso8601String(),
      },
    );
    final data = response.data;
    if (response.statusCode != 200 || data is! List) {
      throw StateError(
        'rescue/list: neznámá odpověď (HTTP ${response.statusCode})',
      );
    }
    for (final item in data) {
      if (item is! Map) continue;
      if (item['idempotency_key'] == klic) {
        final id = item['id'];
        if (id is int) return id;
      }
    }
    return null;
  }

  Future<int> _pushRescueEvents(StringBuffer log) async {
    var count = 0;
    var anyFailed = false; // O-02
    // ⭐ NEW-MOB-01 (Q1 B): generace účtu, pod kterou se načetla fronta.
    // Kontrola PŘED každým HTTP a PO každém `await` před zápisem do DB —
    // léčba hypa účtu A ⛔ nesmí odejít pod účtem B (ani se zapsat do jeho
    // DB). Zastavené položky zůstanou `pending` (nic se neztratí).
    final generace = _generaceBehu ?? AccountScope.currentGeneration;
    try {
      final dao = _db.rescueEventDao;
      final pending = await dao.getPending();
      log.writeln('Push rescue: ${pending.length} pending');

      for (final ev in pending) {
        if (!AccountScope.isCurrent(generace)) {
          log.writeln('Push rescue: účet se změnil ⇒ zbytek fronty počká');
          break;
        }
        try {
          // ⭐ PA-P5 (stejná třída chyby jako V4O-3): `pending_update` BEZ
          // serverId (řádky z doby před opravou 2026-08-06 v
          // `record_history_cubit.updateRescue`) neměl žádnou větev ⇒ léčba
          // hypa zůstala jen v telefonu navždy. Pošle se jako založení —
          // klíč idempotence zajistí, že ji server nezdvojí.
          if (ev.syncStatus == 'pending' ||
              (ev.syncStatus == 'pending_update' && ev.serverId == null)) {
            // New local event → POST to server
            final response = await _dio.post(
              '/api/v1/rescue/log',
              data: {
                'timestamp': ev.timestamp.toUtc().toIso8601String(),
                if (ev.unitType != null) 'unit_type': ev.unitType,
                if (ev.amount != null) 'amount': ev.amount,
                if (ev.note != null) 'note': ev.note,
                ..._rescueCarbsPayload(ev),
                // ⭐ M20 (V4-F1): opakovaný POST server nezdvojí. Starý
                // server neznámé pole ignoruje (chování jako dřív).
                'idempotency_key': klicZachrany(ev),
              },
            );
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            final serverId = response.data?['id'] as int?;
            // M20: server nic nezaložil, vrátil DŘÍVE uložený záznam (jeho
            // stav, ⛔ ne toto tělo) ⇒ lokální verzi dorovnat PATCHem.
            final opakovani = response.data?['idempotent_replay'] == true;
            // ⭐ V4-OPRAVY (revize V4, nález 3): replay záznamu, který byl
            // mezitím SMAZÁN na serveru (web / jiný telefon) ⇒ ⛔ žádný PATCH
            // (dostával by 404 navždy) — ukončit jako smazaný na serveru.
            if (opakovani &&
                serverId != null &&
                response.data?['is_deleted'] == true) {
              await _ukoncitZachranuSmazanouNaServeru(ev, serverId, log);
              count++;
              continue;
            }
            if (serverId != null) {
              // M20: pull mohl serverovou kopii téhož záznamu přinést dřív,
              // než telefon znal její id (v2 feed klíč nenese) ⇒ ta kopie
              // je DRUHÝ řádek téže léčby. Čistou kopii (`synced`) smaž,
              // platí lokální řádek. Rozpracovanou ⛔ nemazat (DK11).
              final dvojnik = await dao.findByServerId(serverId);
              if (dvojnik != null &&
                  dvojnik.localId != ev.localId &&
                  dvojnik.syncStatus == 'synced') {
                await dao.hardDelete(dvojnik.localId);
              }
              if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
              // ⭐ NEW-MOB-02 (rozhodnutí 28. 9.): potvrzení jako
              // compare-and-set (vzor M19). Dřív se tu BEZPODMÍNEČNĚ psalo
              // `synced` (jen s výjimkou změněné poznámky) ⇒ oprava 15 → 25 g
              // nebo smazání uložené během letu POSTu se ztratily (smazaná
              // léčba se v historii vrátila). Teď: serverId jen kde je NULL,
              // `synced` jen při shodě stavu i obsahu (vč. poznámky doplněné
              // „Přidat poznámku") se snímkem; jinak `pending_update`
              // (příště PATCH), `deleted` zůstává (příště DELETE). Replay
              // (server vrátil dřívější stav) ⇒ vždy dorovnat PATCHem.
              await dao.potvrditOdeslaniPokudNezmeneno(
                ev,
                serverId: serverId,
                vynutitDorovnani: opakovani,
              );
            }
            count++;
          } else if (ev.syncStatus == 'pending_update' && ev.serverId != null) {
            // Updated local event → PATCH on server
            try {
              await _dio.patch(
                '/api/v1/rescue/${ev.serverId}',
                data: {
                  'timestamp': ev.timestamp.toUtc().toIso8601String(),
                  'unit_type': ev.unitType,
                  'amount': ev.amount,
                  'note': ev.note,
                  ..._rescueCarbsPayload(ev),
                },
              );
            } on DioException catch (e) {
              // ⭐ V4-OPRAVY (revize V4, nález 3): server záznam nezná (smazán
              // jinde) ⇒ PATCH by 404 dostával navždy a řádek by visel jako
              // „neodeslaný". ⛔ Jen PŘESNĚ odpověď routeru (ne 404 z proxy).
              if (!jeZachranaNaServeruPryc(e)) rethrow;
              if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
              await _ukoncitZachranuSmazanouNaServeru(ev, ev.serverId!, log);
              count++;
              continue;
            }
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            // ⭐ NEW-MOB-02: oprava / smazání během letu PATCHe se ⛔
            // nepřepíše na `synced` (compare-and-set se snímkem).
            await dao.potvrditOdeslaniPokudNezmeneno(ev);
            count++;
          } else if (ev.syncStatus == 'deleted' && ev.serverId != null) {
            // Deleted local event → DELETE on server
            try {
              await _dio.delete('/api/v1/rescue/${ev.serverId}');
            } on DioException catch (e) {
              if (e.response?.statusCode != 404) rethrow;
              // 404 = already deleted on server — OK
            }
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            await dao.hardDelete(ev.localId);
            count++;
          } else if (ev.syncStatus == 'deleted' && ev.serverId == null) {
            // ⭐ PA-P5 / V4O-3 (revize V4, nález 18): smazaná léčba, která
            // serverové id nikdy nedostala (smazáno dřív, než se odeslalo,
            // nebo se ztratila odpověď na POST). Dřív pro ni nebyla větev ⇒
            // visela ve frontě navždy a sync léčby byl trvale „neúplný".
            // Teď: zeptat se serveru podle klíče. Zná ho ⇒ DELETE (jinak by
            // na serveru a na webu zůstal záznam, který uživatel smazal).
            // Nezná ⇒ na serveru nic není ⇒ smazat jen z telefonu. Uživatel
            // ho smazal sám ⇒ nejde o tichou ztrátu (DK11).
            final serverId = await _najitZachranuNaServeruPodleKlice(ev);
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            if (serverId != null) {
              try {
                await _dio.delete('/api/v1/rescue/$serverId');
              } on DioException catch (e) {
                if (e.response?.statusCode != 404) rethrow;
              }
            }
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            await dao.hardDelete(ev.localId);
            log.writeln(
              '  Push rescue #${ev.localId}: smazaná bez serverId ⇒ '
              '${serverId != null ? 'DELETE #$serverId' : 'na serveru není'}',
            );
            count++;
          }
        } catch (e) {
          log.writeln('  Push rescue #${ev.localId} failed: $e');
          anyFailed = true; // O-02
        }
      }
    } catch (e) {
      log.writeln('Push rescue error: $e');
      anyFailed = true; // O-02
    }
    if (anyFailed) {
      _domainFail('rescue', 'push failed', pushed: count);
    } else {
      _domainOk('rescue', pushed: count);
    }
    return count;
  }

  // ── M295: Push blood pressure readings ──────────────────────────
  Future<int> _pushBloodPressure(StringBuffer log) async {
    var count = 0;
    var anyFailed = false; // O-02
    // ⭐ NEW-MOB-01 (Q1 B): generace účtu, pod kterou se načetla fronta.
    final generace = _generaceBehu ?? AccountScope.currentGeneration;
    try {
      final dao = _db.bloodPressureDao;
      final pending = await dao.getPending();
      log.writeln('Push BP: ${pending.length} pending');

      for (final bp in pending) {
        if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
        try {
          if (bp.syncStatus == 'pending') {
            final response = await _dio.post(
              '/api/v1/blood-pressure/',
              data: {
                'timestamp': bp.timestamp.toUtc().toIso8601String(),
                'systolic': bp.systolic,
                'diastolic': bp.diastolic,
                if (bp.pulse != null) 'pulse': bp.pulse,
                if (bp.arm != null) 'arm': bp.arm,
                if (bp.position != null) 'position': bp.position,
                if (bp.note != null) 'note': bp.note,
                'idempotency_key': bp.idempotencyKey,
              },
            );
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            final serverId = response.data?['id'] as int?;
            if (serverId != null) {
              // ⭐ NEW-MOB-02 (sourozenec léčby hypa): compare-and-set —
              // oprava / smazání během letu POSTu se ⛔ nepřepíše na
              // `synced` (serverId jen kde je NULL; jinak pending_update,
              // `deleted` zůstává ⇒ příště PATCH / DELETE).
              await dao.potvrditOdeslaniPokudNezmeneno(
                bp,
                serverId: serverId,
              );
            }
            count++;
          } else if (bp.syncStatus == 'pending_update' && bp.serverId != null) {
            await _dio.patch(
              '/api/v1/blood-pressure/${bp.serverId}',
              data: {
                'timestamp': bp.timestamp.toUtc().toIso8601String(),
                'systolic': bp.systolic,
                'diastolic': bp.diastolic,
                'pulse': bp.pulse,
                'arm': bp.arm,
                'position': bp.position,
                'note': bp.note,
              },
            );
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            // ⭐ NEW-MOB-02: ACK PATCHe jako compare-and-set.
            await dao.potvrditOdeslaniPokudNezmeneno(bp);
            count++;
          } else if (bp.syncStatus == 'deleted' && bp.serverId != null) {
            try {
              await _dio.delete('/api/v1/blood-pressure/${bp.serverId}');
            } on DioException catch (e) {
              if (e.response?.statusCode != 404) rethrow;
            }
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            await dao.hardDelete(bp.localId);
            count++;
          }
        } catch (e) {
          log.writeln('  Push BP #${bp.localId} failed: $e');
          anyFailed = true; // O-02
        }
      }
    } catch (e) {
      log.writeln('Push BP error: $e');
      anyFailed = true; // O-02
    }
    if (anyFailed) {
      _domainFail('bp', 'push failed', pushed: count);
    } else {
      _domainOk('bp', pushed: count);
    }
    return count;
  }

  // ── PHASE 2: Push HbA1c readings ────────────────────────────────
  Future<int> _pushHba1c(StringBuffer log) async {
    var count = 0;
    var anyFailed = false; // O-02
    // ⭐ NEW-MOB-01 (Q1 B): generace účtu, pod kterou se načetla fronta.
    final generace = _generaceBehu ?? AccountScope.currentGeneration;
    try {
      final dao = _db.hba1cDao;
      final pending = await dao.getPending();
      log.writeln('Push HbA1c: ${pending.length} pending');

      for (final r in pending) {
        if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
        try {
          if (r.syncStatus == 'pending') {
            final response = await _dio.post(
              '/api/v1/hba1c/',
              data: {
                'measured_at': r.measuredAt.toUtc().toIso8601String(),
                'value': r.value,
                if (r.note != null) 'note': r.note,
                'idempotency_key': r.idempotencyKey,
              },
            );
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            final serverId = response.data?['id'] as int?;
            if (serverId != null) {
              // ⭐ NEW-MOB-02 (sourozenec léčby hypa): compare-and-set —
              // oprava / smazání během letu POSTu se ⛔ nepřepíše na
              // `synced` (serverId jen kde je NULL; jinak pending_update,
              // `deleted` zůstává ⇒ příště PATCH / DELETE).
              await dao.potvrditOdeslaniPokudNezmeneno(
                r,
                serverId: serverId,
              );
            }
            count++;
          } else if (r.syncStatus == 'pending_update' && r.serverId != null) {
            await _dio.patch(
              '/api/v1/hba1c/${r.serverId}',
              data: {
                'measured_at': r.measuredAt.toUtc().toIso8601String(),
                'value': r.value,
                'note': r.note,
              },
            );
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            // ⭐ NEW-MOB-02: ACK PATCHe jako compare-and-set.
            await dao.potvrditOdeslaniPokudNezmeneno(r);
            count++;
          } else if (r.syncStatus == 'deleted' && r.serverId != null) {
            try {
              await _dio.delete('/api/v1/hba1c/${r.serverId}');
            } on DioException catch (e) {
              if (e.response?.statusCode != 404) rethrow;
            }
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            await dao.hardDelete(r.localId);
            count++;
          }
        } catch (e) {
          log.writeln('  Push HbA1c #${r.localId} failed: $e');
          anyFailed = true; // O-02
        }
      }
    } catch (e) {
      log.writeln('Push HbA1c error: $e');
      anyFailed = true; // O-02
    }
    if (anyFailed) {
      _domainFail('hba1c', 'push failed', pushed: count);
    } else {
      _domainOk('hba1c', pushed: count);
    }
    return count;
  }

  // ── PHASE 2: Push weight readings ───────────────────────────────
  Future<int> _pushWeight(StringBuffer log) async {
    var count = 0;
    var anyFailed = false; // O-02
    // ⭐ NEW-MOB-01 (Q1 B): generace účtu, pod kterou se načetla fronta.
    final generace = _generaceBehu ?? AccountScope.currentGeneration;
    try {
      final dao = _db.weightDao;
      final pending = await dao.getPending();
      log.writeln('Push weight: ${pending.length} pending');

      for (final r in pending) {
        if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
        try {
          if (r.syncStatus == 'pending') {
            final response = await _dio.post(
              '/api/v1/weight/',
              data: {
                'measured_at': r.measuredAt.toUtc().toIso8601String(),
                'value': r.value,
                if (r.note != null) 'note': r.note,
                'idempotency_key': r.idempotencyKey,
              },
            );
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            final serverId = response.data?['id'] as int?;
            if (serverId != null) {
              // ⭐ NEW-MOB-02 (sourozenec léčby hypa): compare-and-set —
              // oprava / smazání během letu POSTu se ⛔ nepřepíše na
              // `synced` (serverId jen kde je NULL; jinak pending_update,
              // `deleted` zůstává ⇒ příště PATCH / DELETE).
              await dao.potvrditOdeslaniPokudNezmeneno(
                r,
                serverId: serverId,
              );
            }
            count++;
          } else if (r.syncStatus == 'pending_update' && r.serverId != null) {
            await _dio.patch(
              '/api/v1/weight/${r.serverId}',
              data: {
                'measured_at': r.measuredAt.toUtc().toIso8601String(),
                'value': r.value,
                'note': r.note,
              },
            );
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            // ⭐ NEW-MOB-02: ACK PATCHe jako compare-and-set.
            await dao.potvrditOdeslaniPokudNezmeneno(r);
            count++;
          } else if (r.syncStatus == 'deleted' && r.serverId != null) {
            try {
              await _dio.delete('/api/v1/weight/${r.serverId}');
            } on DioException catch (e) {
              if (e.response?.statusCode != 404) rethrow;
            }
            if (!AccountScope.isCurrent(generace)) break; // NEW-MOB-01
            await dao.hardDelete(r.localId);
            count++;
          }
        } catch (e) {
          log.writeln('  Push weight #${r.localId} failed: $e');
          anyFailed = true; // O-02
        }
      }
    } catch (e) {
      log.writeln('Push weight error: $e');
      anyFailed = true; // O-02
    }
    if (anyFailed) {
      _domainFail('weight', 'push failed', pushed: count);
    } else {
      _domainOk('weight', pushed: count);
    }
    return count;
  }

  // ─── F4: PUSH generic app-event log (batch + idempotency) ──────
  // Mirror _pushGlucoseReadings: POST batch, parse accepted/duplicate/
  // rejected, markSynced only the items the server accepted.
  Future<int> _pushAppEvents(StringBuffer log) async {
    final dao = _db.appEventLogDao;
    final pending = await dao.getPending();
    log.writeln('Push app_events: ${pending.length} pending');
    if (pending.isEmpty) return 0;

    final items = pending
        .map(
          (e) => {
            'event_type': e.eventType,
            'event_ts': e.eventTs.toUtc().toIso8601String(),
            'idempotency_key': e.idempotencyKey,
            // payload uložen lokálně jako JSON string → pošli jako objekt
            // (server JSONB). Nevalidní/null → vynech.
            if (e.payload != null && e.payload!.isNotEmpty)
              'payload': _tryDecodePayload(e.payload!),
          },
        )
        .toList();

    try {
      final response = await _dio.post(
        '/api/v1/app-events',
        data: {'events': items},
      );

      if (response.statusCode == 200 || response.statusCode == 201) {
        final accepted = response.data['accepted_count'] as int? ?? 0;
        final duplicates = response.data['duplicate_count'] as int? ?? 0;
        final rejectedIdx = _parseRejectedIndexes(response.data);
        log.writeln('  accepted=$accepted duplicates=$duplicates '
            'rejected=${rejectedIdx.length}');

        if (accepted + duplicates == pending.length) {
          for (final e in pending) {
            await dao.markSynced(localId: e.localId);
          }
        } else if (rejectedIdx.isNotEmpty &&
            accepted + duplicates + rejectedIdx.length == pending.length) {
          for (var i = 0; i < pending.length; i++) {
            if (rejectedIdx.contains(i)) continue;
            await dao.markSynced(localId: pending[i].localId);
          }
          log.writeln('  kept ${rejectedIdx.length} rejected item(s) pending');
        } else {
          // Counts mismatch → keep all pending; idempotency_key brání dublům.
          log.writeln(
            '  count mismatch (sent=${pending.length}) — kept all pending',
          );
        }

        // Údržba: smaž staré synced events (ocas nemá růst bez omezení).
        try {
          await dao.pruneSyncedOlderThan(
            DateTime.now().toUtc().subtract(const Duration(days: 14)),
          );
        } catch (_) {}

        _domainOk('app_events', pushed: accepted + duplicates); // O-02
        return accepted + duplicates;
      }
    } on DioException catch (e) {
      log.writeln(
        '  Push app_events failed: ${e.type} ${e.response?.statusCode}',
      );
      _domainFail(
        'app_events',
        'push failed: ${e.type} ${e.response?.statusCode}',
      );
    }
    return 0;
  }

  /// F4: bezpečné dekódování JSON payloadu (string → Map/List). Nevalidní
  /// JSON → null (událost se pošle bez payloadu, ať batch neselže).
  static dynamic _tryDecodePayload(String raw) {
    try {
      return jsonDecode(raw);
    } catch (_) {
      return null;
    }
  }

  Future<int> _pullRescueEvents(StringBuffer log) async {
    var pulled = 0;
    try {
      final now = DateTime.now().toUtc();
      // M3-003 Vlna C: DŘÍV pevné 30denní okno → na nový telefon nedorazila
      // starší historie léčby hypo. Nyní stejný vzor jako BP/HbA1c/váha:
      // první (fresh) sync nebo >7 dní staré kurzor = CELÁ historie, jinak
      // inkrementálně od kurzoru s 48h překryvem. Server má strop (limit),
      // takže odpověď nemůže růst bez omezení. Tombstones jdou přes v2 feed —
      // tento okénkový pull zůstává jen jako safety net.
      final cursor = await _settings.getLastRescuePull();
      final needsFullSync =
          cursor == null || now.difference(cursor).inDays > 7;
      final DateTime from;
      if (needsFullSync) {
        from = now.subtract(const Duration(days: 3650)); // ~10 let = vše
      } else {
        from = cursor.subtract(const Duration(hours: 48));
      }
      final response = await _dio.get(
        '/api/v1/rescue/list',
        queryParameters: {
          'start_date': from.toIso8601String(),
          'end_date': now.toIso8601String(),
        },
      );
      if (response.statusCode != 200) {
        log.writeln('Pull rescue: HTTP ${response.statusCode}');
        _domainFail('rescue', 'pull HTTP ${response.statusCode}'); // O-02
        return 0;
      }
      final items = response.data as List? ?? [];
      for (final item in items) {
        if (item is! Map<String, dynamic>) continue;
        await _upsertRescueFromServer(item);
        pulled++;
      }
      await _settings.setLastRescuePull(now);
      log.writeln('Pull rescue: $pulled items (full=$needsFullSync)');
      _domainOk('rescue', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln('Pull rescue failed: ${e.type} ${e.response?.statusCode}');
      _domainFail('rescue', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  /// M3-003 Vlna C: jediné místo, kde se serverový rescue event zapisuje
  /// lokálně — volá ho okénkový `/rescue/list` pull i v2 change-feed.
  /// Server-wins JEN pro už-'synced' řádky (lokální pending edit nepřepisuj).
  Future<void> _upsertRescueFromServer(Map<String, dynamic> serverData) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return;
    final ts = DateTime.tryParse(serverData['timestamp'] as String? ?? '');
    if (ts == null) return;
    final hypoEventId = serverData['hypo_event_id'] as int?;
    // `paired` posílá jen legacy list endpoint; v2 feed nese jen hypo_event_id
    // → derivuj (server ho počítá stejně: hypo_event_id != null).
    final paired = serverData['paired'] as bool? ?? (hypoEventId != null);

    // Gramová doména (migrace 0071). Server dopočítá gramy i ke STARÝM
    // řádkům („kostky"/„lzicky" → `estimated`), takže se historie zpřístupní,
    // aniž by se lokálně cokoliv přepisovalo.
    final carbsGrams = (serverData['carbs_grams'] as num?)?.toDouble();
    final carbsSource = serverData['carbs_source'] as String?;
    final carbType = serverData['carb_type'] as String?;
    final itemKey = serverData['rescue_item_key'] as String?;

    final dao = _db.rescueEventDao;
    final existing = await dao.findByServerId(serverId);
    // ⭐ M20 (V4-F1): serverový záznam, který vznikl z NAŠEHO POSTu, jehož
    // odpověď se ztratila ⇒ spárovat s lokálním řádkem, ⛔ nezakládat druhý.
    if (existing == null &&
        await _sparovatZachranuPodleKlice(
          serverData['idempotency_key'],
          serverId,
        )) {
      return;
    }
    if (existing != null) {
      if (existing.syncStatus == 'synced') {
        await dao.updateByServerId(
          serverId,
          RescueEventsTableCompanion(
            timestamp: Value(ts),
            unitType: Value(serverData['unit_type'] as String?),
            amount: Value((serverData['amount'] as num?)?.toDouble()),
            note: Value(serverData['note'] as String?),
            hypoEventId: Value(hypoEventId),
            paired: Value(paired),
            // ⚠️ Server, který gramáž NEZNÁ (starší build, nebo položka
            // katalogu, kterou ještě nedostal), nesmí lokálně známé gramy
            // VYNULOVAT — to by byla tichá ztráta zdravotního údaje. Stejné
            // pravidlo má i backend v PATCH /rescue/{id}. `Value.absent()`
            // = sloupec se v UPDATE vůbec neobjeví.
            carbsGrams: carbsGrams != null
                ? Value(carbsGrams)
                : const Value.absent(),
            carbsSource: carbsGrams != null
                ? Value(carbsSource)
                : const Value.absent(),
            carbType:
                carbType != null ? Value(carbType) : const Value.absent(),
            rescueItemKey:
                itemKey != null ? Value(itemKey) : const Value.absent(),
            updatedAtLocal: Value(DateTime.now()),
          ),
        );
      }
    } else {
      await dao.insertRescue(
        RescueEventsTableCompanion.insert(
          serverId: Value(serverId),
          userId: getIt<AccountScope>().userId, // P-01
          timestamp: ts,
          unitType: Value(serverData['unit_type'] as String?),
          amount: Value((serverData['amount'] as num?)?.toDouble()),
          note: Value(serverData['note'] as String?),
          hypoEventId: Value(hypoEventId),
          paired: Value(paired),
          carbsGrams: Value(carbsGrams),
          carbsSource: Value(carbsSource),
          carbType: Value(carbType),
          rescueItemKey: Value(itemKey),
          syncStatus: const Value('synced'),
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      );
    }
  }

  // ─── V3 (audit 2026-07): PULL blood pressure / HbA1c / weight ───
  // Backend má list endpointy (blood_pressure.py, health_readings.py), ale
  // mobil je dřív jen pushoval. Doplňujeme pull + upsert dle serverId, aby se
  // data vrátila po reinstalaci / na jiném zařízení. Vzor = _pullRescueEvents
  // (server-wins JEN pro 'synced' řádky → nepřepíšeme rozdělané lokální edity).
  // Kurzor per-entita v UserSettingsService (mirror glukóza/insulin).

  Future<int> _pullBloodPressure(StringBuffer log) async {
    var pulled = 0;
    try {
      final now = DateTime.now().toUtc();
      final cursor = await _settings.getLastBpPull();
      // Periodický full re-sync (jako glukóza/insulin): první pull NEBO >7 dní
      // → široké okno 1 rok (zachytí i zpětně zadané záznamy z jiného klienta,
      // které by úzké inkrementální okno minulo). Jinak inkrementálně od
      // kurzoru s 48h překryvem.
      final needsFullSync =
          cursor == null || now.difference(cursor).inDays > 7;
      final DateTime from;
      if (needsFullSync) {
        from = now.subtract(const Duration(days: 365));
      } else {
        from = cursor.subtract(const Duration(hours: 48));
      }
      final response = await _dio.get(
        '/api/v1/blood-pressure/',
        queryParameters: {
          'from_date': from.toIso8601String(),
          'to_date': now.toIso8601String(),
        },
      );
      if (response.statusCode != 200) {
        log.writeln('Pull BP: HTTP ${response.statusCode}');
        _domainFail('bp', 'pull HTTP ${response.statusCode}'); // O-02
        return 0;
      }
      final items = response.data as List? ?? [];
      for (final item in items) {
        if (item is! Map<String, dynamic>) continue;
        await _upsertBloodPressureFromServer(item);
        pulled++;
      }
      await _settings.setLastBpPull(now);
      log.writeln('Pull BP: $pulled items');
      _domainOk('bp', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln('Pull BP failed: ${e.type} ${e.response?.statusCode}');
      _domainFail('bp', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  Future<void> _upsertBloodPressureFromServer(
    Map<String, dynamic> serverData,
  ) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return;
    final ts = DateTime.tryParse(serverData['timestamp'] as String? ?? '');
    if (ts == null) return;
    final systolic = (serverData['systolic'] as num?)?.toInt();
    final diastolic = (serverData['diastolic'] as num?)?.toInt();
    if (systolic == null || diastolic == null) return;

    final dao = _db.bloodPressureDao;
    final existing = await dao.findByServerId(serverId);
    if (existing != null) {
      // Server-wins jen pro už-synced řádky (nepřepisuj lokální pending edity).
      if (existing.syncStatus == 'synced') {
        await dao.updateByLocalId(
          existing.localId,
          BloodPressureTableCompanion(
            timestamp: Value(ts),
            systolic: Value(systolic),
            diastolic: Value(diastolic),
            pulse: Value((serverData['pulse'] as num?)?.toInt()),
            arm: Value(serverData['arm'] as String?),
            position: Value(serverData['position'] as String?),
            note: Value(serverData['note'] as String?),
            updatedAtLocal: Value(DateTime.now()),
          ),
        );
      }
    } else {
      await dao.insertReading(
        BloodPressureTableCompanion.insert(
          serverId: Value(serverId),
          userId: serverData['user_id'] as int? ?? getIt<AccountScope>().userId, // P-01
          timestamp: ts,
          systolic: systolic,
          diastolic: diastolic,
          pulse: Value((serverData['pulse'] as num?)?.toInt()),
          arm: Value(serverData['arm'] as String?),
          position: Value(serverData['position'] as String?),
          note: Value(serverData['note'] as String?),
          // BPRead (legacy list) nevrací idempotency_key → deterministický
          // náhradní klíč (řádek je 'synced', klíč se pro push už nepoužije).
          // M3-003 Vlna B: v2 change-feed ho VRACÍ → použij ten pravý, ať se
          // řádek dá spárovat i po reinstalaci a nevznikne duplikát.
          idempotencyKey:
              (serverData['idempotency_key'] as String?) ?? 'srv-bp-$serverId',
          syncStatus: const Value('synced'),
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      );
    }
  }

  Future<int> _pullHba1c(StringBuffer log) async {
    var pulled = 0;
    try {
      final now = DateTime.now().toUtc();
      final cursor = await _settings.getLastHba1cPull();
      // Full re-sync jako u BP (lab HbA1c bývá zadán se zpětným datem).
      final needsFullSync =
          cursor == null || now.difference(cursor).inDays > 7;
      final DateTime from;
      if (needsFullSync) {
        from = now.subtract(const Duration(days: 365));
      } else {
        from = cursor.subtract(const Duration(hours: 48));
      }
      final response = await _dio.get(
        '/api/v1/hba1c/',
        queryParameters: {
          'from_date': from.toIso8601String(),
          'to_date': now.toIso8601String(),
        },
      );
      if (response.statusCode != 200) {
        log.writeln('Pull HbA1c: HTTP ${response.statusCode}');
        _domainFail('hba1c', 'pull HTTP ${response.statusCode}'); // O-02
        return 0;
      }
      final items = response.data as List? ?? [];
      for (final item in items) {
        if (item is! Map<String, dynamic>) continue;
        await _upsertHba1cFromServer(item);
        pulled++;
      }
      await _settings.setLastHba1cPull(now);
      log.writeln('Pull HbA1c: $pulled items');
      _domainOk('hba1c', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln('Pull HbA1c failed: ${e.type} ${e.response?.statusCode}');
      _domainFail('hba1c', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  Future<void> _upsertHba1cFromServer(Map<String, dynamic> serverData) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return;
    final ts = DateTime.tryParse(serverData['measured_at'] as String? ?? '');
    if (ts == null) return;
    final value = (serverData['value'] as num?)?.toDouble();
    if (value == null) return;

    final dao = _db.hba1cDao;
    final existing = await dao.findByServerId(serverId);
    if (existing != null) {
      if (existing.syncStatus == 'synced') {
        await dao.updateByLocalId(
          existing.localId,
          Hba1cTableCompanion(
            measuredAt: Value(ts),
            value: Value(value),
            note: Value(serverData['note'] as String?),
            updatedAtLocal: Value(DateTime.now()),
          ),
        );
      }
    } else {
      await dao.insertReading(
        Hba1cTableCompanion.insert(
          serverId: Value(serverId),
          userId: serverData['user_id'] as int? ?? getIt<AccountScope>().userId, // P-01
          measuredAt: ts,
          value: value,
          note: Value(serverData['note'] as String?),
          // M3-003 Vlna B: v2 feed nese pravý ikey; legacy list ne → fallback.
          idempotencyKey: (serverData['idempotency_key'] as String?) ??
              'srv-hba1c-$serverId',
          syncStatus: const Value('synced'),
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      );
    }
  }

  Future<int> _pullWeight(StringBuffer log) async {
    var pulled = 0;
    try {
      final now = DateTime.now().toUtc();
      final cursor = await _settings.getLastWeightPull();
      // Full re-sync jako u BP/HbA1c.
      final needsFullSync =
          cursor == null || now.difference(cursor).inDays > 7;
      final DateTime from;
      if (needsFullSync) {
        from = now.subtract(const Duration(days: 365));
      } else {
        from = cursor.subtract(const Duration(hours: 48));
      }
      final response = await _dio.get(
        '/api/v1/weight/',
        queryParameters: {
          'from_date': from.toIso8601String(),
          'to_date': now.toIso8601String(),
        },
      );
      if (response.statusCode != 200) {
        log.writeln('Pull weight: HTTP ${response.statusCode}');
        _domainFail('weight', 'pull HTTP ${response.statusCode}'); // O-02
        return 0;
      }
      final items = response.data as List? ?? [];
      for (final item in items) {
        if (item is! Map<String, dynamic>) continue;
        await _upsertWeightFromServer(item);
        pulled++;
      }
      await _settings.setLastWeightPull(now);
      log.writeln('Pull weight: $pulled items');
      _domainOk('weight', pulled: pulled); // O-02 (merge s push)
    } on DioException catch (e) {
      log.writeln('Pull weight failed: ${e.type} ${e.response?.statusCode}');
      _domainFail('weight', 'pull failed: ${e.type}', pulled: pulled);
    }
    return pulled;
  }

  Future<void> _upsertWeightFromServer(Map<String, dynamic> serverData) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return;
    final ts = DateTime.tryParse(serverData['measured_at'] as String? ?? '');
    if (ts == null) return;
    final value = (serverData['value'] as num?)?.toDouble();
    if (value == null) return;

    final dao = _db.weightDao;
    final existing = await dao.findByServerId(serverId);
    if (existing != null) {
      if (existing.syncStatus == 'synced') {
        await dao.updateByLocalId(
          existing.localId,
          WeightTableCompanion(
            measuredAt: Value(ts),
            value: Value(value),
            note: Value(serverData['note'] as String?),
            updatedAtLocal: Value(DateTime.now()),
          ),
        );
      }
    } else {
      await dao.insertReading(
        WeightTableCompanion.insert(
          serverId: Value(serverId),
          userId: serverData['user_id'] as int? ?? getIt<AccountScope>().userId, // P-01
          measuredAt: ts,
          value: value,
          note: Value(serverData['note'] as String?),
          // M3-003 Vlna B: v2 feed nese pravý ikey; legacy list ne → fallback.
          idempotencyKey: (serverData['idempotency_key'] as String?) ??
              'srv-weight-$serverId',
          syncStatus: const Value('synced'),
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      );
    }
  }

  // ─── M106: CGM history gap fill from LLU ────────────────────────

  Future<void> _syncCgmHistoryGaps(StringBuffer log) async {
    try {
      final lastReading = await _glucoseDao.getLastReading();
      if (lastReading == null) {
        log.writeln('CGM gaps: no local data, skipping');
        return;
      }

      final gap = DateTime.now().difference(lastReading.timestamp);
      debugPrint('CGM gaps: last reading ${gap.inMinutes}min ago');

      // Only fill if gap > 15 min and LLU is available
      if (gap.inMinutes > 15) {
        final lluService = getIt<LibreLinkUpService>();
        if (lluService.isLoggedIn && lluService.isConnected) {
          debugPrint(
              'CGM gaps: detected ${gap.inMinutes}min gap, fetching LLU history',);
          final saved = await lluService.fetchAndSaveHistory();
          log.writeln('CGM gaps: LLU history fetched, saved=$saved');
        }
      }
    } catch (e) {
      debugPrint('CGM gaps error: $e');
      log.writeln('CGM gaps: error=$e');
    }
  }

  // ─── GB-012 (S1): v2 change-feed pull ───────────────────────────
  //
  // Cursor-based pull of glucose + insulin + meal_events INCLUDING tombstones,
  // ordered per-stream by change-time (updated_at, id). Guarantees a fresh
  // login pulls the COMPLETE history (empty cursor → server streams everything,
  // paginating until has_more==false) and that edits/deletes/late-offline
  // writes made elsewhere propagate. Contract (locked, backend live):
  //   GET /api/v1/sync/pull/v2?cursor=<opaque>&limit=500
  //   • omit `cursor` on the very first pull; then echo back next_cursor verbatim
  //   • response: {meal_events[], glucose_readings[], insulin_doses[],
  //                server_time, next_cursor, has_more}
  //   • meal tombstone = deleted_at!=null; glucose/insulin tombstone = is_deleted
  //   • invalid cursor → HTTP 400 → drop cursor + restart from zero (once)
  //
  // Idempotency + crash-safety: every item is applied by SERVER id (upsert /
  // delete-if-exists), and the cursor is persisted ONLY after a page is fully
  // processed. A crash before persisting just replays that page harmlessly.
  static const int _changeFeedLimit = 500;
  static const int _changeFeedMaxPages = 1000; // safety cap (~1.5M items)

  // M3-003 Vlna B/C: streamy nad rámec původních 3 si klient musí VÝSLOVNĚ
  // vyžádat (`streams=`). Server nevyžádaný stream ani nečte, ani neposune jeho
  // pozici v kurzoru → starší APK nemůže „vyzobat" historii, kterou tato verze
  // ještě potřebuje (a po updatu ji dostane celou). Starý server tento
  // parametr ignoruje a vrátí jen původní 3 kolekce → degradace bez chyby
  // (legacy okénkové pully těchto domén zůstávají jako safety net).
  static const String _changeFeedStreams =
      'blood_pressure,hba1c_readings,weight_readings,rescue_events';

  Future<int> _pullChangesV2(StringBuffer log) async {
    var applied = 0;
    var tombstones = 0;
    var page = 0;
    var retriedFromZero = false;
    // AUD8-007: feed skončil DŘÍV, než server řekl „has_more=false" → ještě
    // NEMÁME celou historii. Neprázdný důvod = doména se nesmí označit za OK.
    String? incompleteReason;
    try {
      var cursor = await _settings.getSyncPullV2Cursor();
      var hasMore = true;

      while (hasMore) {
        final query = <String, dynamic>{
          'limit': _changeFeedLimit,
          'streams': _changeFeedStreams, // M3-003: opt-in vedlejší domény
        };
        // First pull (or post-400 restart): omit cursor entirely → full history.
        if (cursor != null && cursor.isNotEmpty) {
          query['cursor'] = cursor;
        }

        late final Response<dynamic> response;
        try {
          response = await _dio.get(
            ApiConstants.syncPullV2Path,
            queryParameters: query,
          );
        } on DioException catch (e) {
          final status = e.response?.statusCode;
          // Invalid/garbled cursor → 400. Drop it and restart from zero ONCE
          // (retriedFromZero guards against an infinite reset loop).
          if (status == 400 && cursor != null && !retriedFromZero) {
            log.writeln('Pull v2: cursor rejected (400) → restart from zero');
            _addLog('Pull v2: 400 invalid cursor → reset');
            await _settings.clearSyncPullV2Cursor();
            cursor = null;
            retriedFromZero = true;
            continue; // re-enter loop with no cursor
          }
          // Endpoint not deployed on this server (older backend / proxy) →
          // degrade to legacy-only for READING (the legacy since-pulls of these
          // streams still run this cycle, so the user keeps seeing data), but
          // AUD8-007: this is NOT a success. Legacy = 90denní okno BEZ
          // tombstones, tedy ani plná historie, ani propsání smazání. Tichý
          // `_domainOk` tu dřív dovolil posunout lastFullSuccess a appka pak
          // tvrdila „mám kompletní historii" na neúplných datech.
          if (status == 404) {
            log.writeln('Pull v2: endpoint unavailable (404) — legacy je jen '
                'ČTECÍ záplata (90 dní, bez tombstones), NE ekvivalent');
            _addLog('Pull v2: 404 → legacy fallback (NENÍ plný úspěch)');
            _changeFeedUnavailable(
              'v2 change-feed unavailable (404) — legacy fallback has no '
              'tombstones and only a ~90d window',
              pulled: applied,
            );
            return applied;
          }
          rethrow; // transient/other → outer catch → domainFail (surfaced)
        }

        if (response.statusCode != 200) {
          log.writeln('Pull v2: HTTP ${response.statusCode}');
          // AUD8-007: 404 se sem dostane, když je Dio nakonfigurované s
          // benevolentním `validateStatus` (výjimka pak nevznikne) — musí
          // vést na STEJNÝ závěr jako 404 z DioException výše.
          if (response.statusCode == 404) {
            _changeFeedUnavailable(
              'v2 change-feed unavailable (404) — legacy fallback has no '
              'tombstones and only a ~90d window',
              pulled: applied,
            );
          } else {
            _domainFail('change_feed', 'pull HTTP ${response.statusCode}',
                pulled: applied,);
          }
          return applied;
        }

        final data = response.data;
        if (data is! Map<String, dynamic>) {
          // The live endpoint always returns a JSON object; a non-object 200 is
          // a misconfig (e.g. a captive proxy returning HTML). Legacy pulls
          // still cover these streams, so we degrade gracefully instead of
          // aborting the sync — AUD8-007: ale STEJNĚ jako u 404 to není plný
          // úspěch, protože tombstones ani plnou historii jsme nedostali.
          log.writeln('Pull v2: non-object payload ${data.runtimeType} — skip');
          _addLog('Pull v2: non-object payload → skip (NENÍ plný úspěch)');
          _changeFeedUnavailable(
            'v2 change-feed returned a non-object payload '
            '(${data.runtimeType}) — legacy fallback only',
            pulled: applied,
          );
          return applied;
        }

        final meals = (data['meal_events'] as List<dynamic>?) ?? const [];
        final glucose =
            (data['glucose_readings'] as List<dynamic>?) ?? const [];
        final insulin = (data['insulin_doses'] as List<dynamic>?) ?? const [];
        // M3-003 Vlna B/C — nové kolekce. Starý (nenasazený) backend je
        // neposílá → prázdné listy → žádná změna chování.
        final bp = (data['blood_pressure'] as List<dynamic>?) ?? const [];
        final hba1c = (data['hba1c_readings'] as List<dynamic>?) ?? const [];
        final weight = (data['weight_readings'] as List<dynamic>?) ?? const [];
        final rescue = (data['rescue_events'] as List<dynamic>?) ?? const [];

        // Process every stream. Order within a page is irrelevant — each item
        // is applied by SERVER id (idempotent upsert / delete-if-exists), so a
        // replay of this page (crash before cursor persist) is harmless.
        for (final item in meals) {
          if (item is! Map<String, dynamic>) continue;
          if (await _applyMealEventChangeV2(item)) tombstones++;
          applied++;
        }
        for (final item in glucose) {
          if (item is! Map<String, dynamic>) continue;
          if (await _applyGlucoseChangeV2(item)) tombstones++;
          applied++;
        }
        for (final item in insulin) {
          if (item is! Map<String, dynamic>) continue;
          if (await _applyInsulinChangeV2(item)) tombstones++;
          applied++;
        }
        // M3-003 Vlna B/C: vedlejší domény. Per-item try/catch — jeden vadný
        // řádek (např. neočekávaný typ) nesmí shodit celou stránku ani sync
        // klinických streamů výše (fail-open). Kurzor se posune až po celé
        // stránce; replay je idempotentní (upsert dle serverId / ikey).
        for (final item in bp) {
          if (item is! Map<String, dynamic>) continue;
          try {
            if (await _applyBloodPressureChangeV2(item)) tombstones++;
            applied++;
          } catch (e) {
            dev.log('[SyncV2] bp change item skipped: $e');
          }
        }
        for (final item in hba1c) {
          if (item is! Map<String, dynamic>) continue;
          try {
            if (await _applyHba1cChangeV2(item)) tombstones++;
            applied++;
          } catch (e) {
            dev.log('[SyncV2] hba1c change item skipped: $e');
          }
        }
        for (final item in weight) {
          if (item is! Map<String, dynamic>) continue;
          try {
            if (await _applyWeightChangeV2(item)) tombstones++;
            applied++;
          } catch (e) {
            dev.log('[SyncV2] weight change item skipped: $e');
          }
        }
        for (final item in rescue) {
          if (item is! Map<String, dynamic>) continue;
          try {
            if (await _applyRescueChangeV2(item)) tombstones++;
            applied++;
          } catch (e) {
            dev.log('[SyncV2] rescue change item skipped: $e');
          }
        }

        // ATOMIC cursor persistence — ONLY after the whole page is processed.
        final nextCursor = data['next_cursor'] as String?;
        final more = data['has_more'] as bool? ?? false;
        if (nextCursor != null && nextCursor.isNotEmpty) {
          await _settings.setSyncPullV2Cursor(nextCursor);
          cursor = nextCursor;
        } else if (more) {
          // Defensive: server says more but gave no cursor → stop and resume
          // next sync from the last persisted cursor (avoids an infinite loop).
          log.writeln('Pull v2: has_more but empty next_cursor — stop (safety)');
          _addLog('Pull v2: missing next_cursor w/ has_more');
          incompleteReason =
              'v2 change-feed stopped early: has_more=true without next_cursor';
          break;
        }
        hasMore = more;

        page++;
        if (page >= _changeFeedMaxPages) {
          log.writeln('Pull v2: hit page cap ($_changeFeedMaxPages) — stop');
          _addLog('Pull v2: page cap hit');
          if (hasMore) {
            incompleteReason =
                'v2 change-feed hit the page cap ($_changeFeedMaxPages) '
                'with has_more=true — resumes next cycle';
          }
          break;
        }
      }

      log.writeln('Pull v2: $applied change(s) applied '
          '(tombstones=$tombstones, pages=$page)');
      if (tombstones > 0) _addLog('Pull v2: applied $tombstones tombstone(s)');
      // AUD8-007: OK hlásíme JEN když feed doběhl do konce (has_more=false).
      // Kurzor je persistovaný, takže nedobraná historie se dotáhne příště —
      // ale DOKUD nedoběhla, nesmí se cyklus tvářit jako plná historie.
      // Endpoint samotný funguje (odpověděl validním payloadem) → schopnost
      // serveru je potvrzená; neúplnost je stav TOHOTO cyklu, ne schopnosti.
      _serverSupportsChangeFeedV2 = true;
      if (incompleteReason != null) {
        _domainFail('change_feed', incompleteReason, pulled: applied);
      } else {
        _domainOk('change_feed', pulled: applied);
      }
    } on DioException catch (e) {
      log.writeln('Pull v2 failed: ${e.type} ${e.response?.statusCode}');
      _domainFail('change_feed', 'pull failed: ${e.type}', pulled: applied);
    } catch (e) {
      log.writeln('Pull v2 error: $e');
      _domainFail('change_feed', 'pull error: $e', pulled: applied);
    }
    return applied;
  }

  /// GB-012 (S1): apply one meal_event change-feed item. Tombstone =
  /// deleted_at!=null. Returns true iff this was a delete. Reuses the existing
  /// [_upsertMealEventFromServer] (insert + server-wins update + is_deleted
  /// soft-delete) by normalizing deleted_at → is_deleted so one code path
  /// serves both pull endpoints. Delete-if-exists is a no-op when the row is
  /// absent locally (the shared upsert skips inserting a deleted row).
  Future<bool> _applyMealEventChangeV2(Map<String, dynamic> item) async {
    final isDeleted = item['deleted_at'] != null;
    // The shared upsert reads 'is_deleted'; the v2 meal stream carries
    // 'deleted_at' → normalize in place so the same helper handles both.
    item['is_deleted'] = isDeleted;
    await _upsertMealEventFromServer(item);
    return isDeleted;
  }

  /// GB-012 (S1): apply one glucose change-feed item. Tombstone = is_deleted.
  /// Returns true iff delete. Upsert by SERVER id, with an idempotency_key
  /// fallback (batch-pushed rows carry serverId=0 locally until linked) so a
  /// reading this device created isn't inserted twice. Server-wins edits are
  /// applied ONLY to already-'synced' rows (un-pushed local edits win).
  Future<bool> _applyGlucoseChangeV2(Map<String, dynamic> item) async {
    final serverId = item['id'] as int?;
    if (serverId == null) return false;
    final isDeleted = item['is_deleted'] as bool? ?? false;

    if (isDeleted) {
      // Primary: the row is normally already linked by server id.
      final deleted = await _glucoseDao.markDeletedByServerId(serverId);
      if (deleted == 0) {
        // AUD7-006 FALLBACK: a reading THIS device batch-pushed may still carry
        // serverId=0 (batch push doesn't return per-item ids; the real id is
        // backfilled later from this same change feed). Its tombstone can
        // arrive BEFORE it is linked → markDeletedByServerId matches nothing
        // and the row would wrongly stay ACTIVE in IOB / history. Re-use the
        // SAME idempotency_key (== localUuid) link the non-deleted branch uses
        // and soft-delete it (markDeletedByLocalUuid also links serverId, so a
        // page replay short-circuits on markDeletedByServerId above).
        final iKey = item['idempotency_key'] as String?;
        if (iKey != null && iKey.isNotEmpty) {
          final recovered = await _glucoseDao.markDeletedByLocalUuid(
            localUuid: iKey,
            serverId: serverId,
          );
          if (recovered > 0) {
            dev.log('[SyncV2] glucose tombstone recovered an unlinked '
                'local reading via idempotency_key (serverId=$serverId)');
          }
          // recovered == 0 → the device genuinely never had this reading =
          // a legitimate no-op, distinct from the miss recovered above.
        }
      }
      // The row is now soft-deleted (matched by serverId OR idempotency_key) or
      // is genuinely absent locally — both are a fully-processed tombstone, so
      // it is safe for the caller to advance the cursor. Replaying this page is
      // idempotent (a re-run matches by the now-linked serverId).
      return true;
    }

    var existing = await _glucoseDao.findByServerId(serverId);
    if (existing == null) {
      // Link a locally batch-pushed row (serverId=0) by its idempotency_key
      // (== localUuid, see _pushGlucoseReadings) BEFORE deciding to insert →
      // prevents a duplicate of a reading this device itself created.
      final iKey = item['idempotency_key'] as String?;
      if (iKey != null && iKey.isNotEmpty) {
        final byUuid = await _glucoseDao.findByLocalUuid(iKey);
        if (byUuid != null) {
          await _glucoseDao.markSynced(localUuid: iKey, serverId: serverId);
          existing = await _glucoseDao.findByServerId(serverId);
        }
      }
    }

    if (existing == null) {
      await _upsertGlucoseFromServer(item); // truly new → insert
      return false;
    }

    // Existing row: server-wins edit ONLY when there are no un-pushed local
    // edits (syncStatus=='synced'). Skip the write when nothing changed (the
    // change feed is already change-filtered, so this only guards a full
    // re-pull after cursor loss).
    if (existing.syncStatus != 'synced') return false;
    final newValue = (item['value'] as num?)?.toDouble() ?? existing.value;
    final newTs = item['timestamp'] != null
        ? DateTime.parse(item['timestamp'] as String)
        : existing.timestamp;
    final newSource = item['source'] as String? ?? existing.source;
    final newSensor = item['sensor_serial'] as String?;
    final newRaw = (item['raw_value'] as num?)?.toInt();
    final newCalib = item['is_calibration'] as bool? ?? false;
    final changed = existing.isDeleted ||
        existing.value != newValue ||
        !existing.timestamp.isAtSameMomentAs(newTs) ||
        existing.source != newSource ||
        existing.sensorSerial != newSensor ||
        existing.rawValue != newRaw ||
        existing.isCalibration != newCalib;
    if (changed) {
      await _glucoseDao.applyServerEditByServerId(
        serverId: serverId,
        value: newValue,
        timestamp: newTs,
        source: newSource,
        sensorSerial: newSensor,
        rawValue: newRaw,
        isCalibration: newCalib,
      );
    }
    return false;
  }

  /// GB-012 (S1): apply one insulin change-feed item. Tombstone = is_deleted.
  /// Returns true iff delete. Non-deleted items reuse [_upsertInsulinFromServer]
  /// (serverId + idempotency_key mapping, insert, type/meal_event refresh); this
  /// wrapper additionally propagates server-wins amount/timestamp/note/isPrime
  /// edits (+undelete) onto already-'synced' rows, which the shared upsert does
  /// not touch.
  Future<bool> _applyInsulinChangeV2(Map<String, dynamic> item) async {
    final serverId = item['id'] as int?;
    if (serverId == null) return false;
    final isDeleted = item['is_deleted'] as bool? ?? false;

    if (isDeleted) {
      // Primary: the row is normally already linked by server id.
      final deleted = await _insulinDao.markDeletedByServerId(serverId);
      if (deleted > 0) {
        // ⭐ OPR-1 bod 2 (NOC-B11-01): smazání ze synchronizace ⇒ případně
        // vrátit zrušení dnešní připomínky. Smazání čas ani jednotky nemění
        // ⇒ řádek nese původní hodnoty. ⛔ Nehází, kurzor neovlivní.
        final smazana = await _insulinDao.findByServerId(serverId);
        if (smazana != null) {
          await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(
            _insulinDao,
            smazana,
          );
        }
      }
      if (deleted == 0) {
        // AUD7-006 FALLBACK: a dose THIS device batch-pushed may still carry
        // serverId=0 (batch push doesn't return per-item ids; the real id is
        // backfilled later from this same change feed). Its tombstone can
        // arrive BEFORE it is linked → markDeletedByServerId matches nothing
        // and the dose would wrongly stay ACTIVE in IOB / history. Re-use the
        // SAME idempotency_key link the non-deleted branch uses and soft-delete
        // it (markDeletedByIdempotencyKey also links serverId, so a page replay
        // short-circuits on markDeletedByServerId above).
        final iKey = item['idempotency_key'] as String?;
        if (iKey != null && iKey.isNotEmpty) {
          final recovered = await _insulinDao.markDeletedByIdempotencyKey(
            idempotencyKey: iKey,
            serverId: serverId,
          );
          if (recovered > 0) {
            dev.log('[SyncV2] insulin tombstone recovered an unlinked '
                'local dose via idempotency_key (serverId=$serverId)');
            // ⭐ OPR-1 bod 2: totéž jako u smazání podle server id.
            final smazana = await _insulinDao.findByIdempotencyKey(iKey);
            if (smazana != null) {
              await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(
                _insulinDao,
                smazana,
              );
            }
          }
          // recovered == 0 → the device genuinely never had this dose =
          // a legitimate no-op, distinct from the miss recovered above.
        }
      }
      // The dose is now soft-deleted (matched by serverId OR idempotency_key)
      // or is genuinely absent locally — both are a fully-processed tombstone,
      // so it is safe for the caller to advance the cursor. Replaying this page
      // is idempotent (a re-run matches by the now-linked serverId).
      return true;
    }

    // Insert / link / type+meal_event refresh via the shared rich upsert.
    await _upsertInsulinFromServer(item);

    // Then apply the clinical-field edits the shared upsert leaves untouched,
    // but only on rows with no pending local edits (server-wins for 'synced').
    final row = await _insulinDao.findByServerId(serverId);
    if (row == null || row.syncStatus != 'synced') return false;
    final newAmount = (item['amount'] as num?)?.toDouble() ?? row.amount;
    final newTs = item['timestamp'] != null
        ? DateTime.parse(item['timestamp'] as String)
        : row.timestamp;
    final newNote = item['note'] as String?;
    final newPrime = item['is_prime'] as bool? ?? false;
    final changed = row.isDeleted ||
        row.amount != newAmount ||
        !row.timestamp.isAtSameMomentAs(newTs) ||
        row.note != newNote ||
        row.isPrime != newPrime;
    if (changed) {
      await _insulinDao.refreshClinicalFieldsFromServer(
        localId: row.localId,
        amount: newAmount,
        timestamp: newTs,
        note: newNote,
        isPrime: newPrime,
      );
      // ⭐ OPR-1 bod 2 (NOC-B11-01): oprava dávky ze serveru (čas, jednotky)
      // ⇒ případně vrátit zrušení dnešní připomínky. ⛔ Nehází.
      await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(
        _insulinDao,
        row,
      );
    }
    return false;
  }

  // ─── M3-003 Vlna B/C: apply helpers vedlejších domén ────────────
  //
  // Stejný kontrakt jako u glukózy/inzulínu: tombstone = is_deleted, jinak
  // upsert dle SERVER id. Rozdíl: tyto lokální tabulky NEMAJÍ sloupec
  // isDeleted (syncStatus 'deleted' = pending push smazání), takže serverový
  // tombstone = fyzické smazání lokálního řádku. Server je autorita → mazání
  // vyhrává i nad lokálním pending editem (jinak by push edit vzkřísil řádek,
  // který už na serveru neexistuje).
  //
  // AUD7-006 analogie: pokud řádek nemá navázané serverId (push proběhl, ale
  // odpověď s id nedorazila), páruje se přes idempotency_key. Feed ho proto
  // nese (viz schemas/sync.py::SyncBloodPressureChange).

  Future<bool> _applyBloodPressureChangeV2(Map<String, dynamic> item) async {
    final serverId = item['id'] as int?;
    if (serverId == null) return false;
    final isDeleted = item['is_deleted'] as bool? ?? false;
    final iKey = item['idempotency_key'] as String?;
    final dao = _db.bloodPressureDao;

    if (isDeleted) {
      final removed = await dao.hardDeleteByServerId(serverId);
      if (removed == 0 && iKey != null && iKey.isNotEmpty) {
        final recovered = await dao.hardDeleteByIdempotencyKey(iKey);
        if (recovered > 0) {
          dev.log('[SyncV2] bp tombstone recovered an unlinked local row '
              'via idempotency_key (serverId=$serverId)');
        }
      }
      return true;
    }

    if (iKey != null && iKey.isNotEmpty) {
      final linked = await dao.findByServerId(serverId);
      if (linked == null) {
        final byKey = await dao.findByIdempotencyKey(iKey);
        if (byKey != null) {
          // Naváž id, ale NEMĚŇ syncStatus — případný pending edit musí dál
          // doputovat na server.
          await dao.linkServerId(localId: byKey.localId, serverId: serverId);
        }
      }
    }
    await _upsertBloodPressureFromServer(item);
    return false;
  }

  Future<bool> _applyHba1cChangeV2(Map<String, dynamic> item) async {
    final serverId = item['id'] as int?;
    if (serverId == null) return false;
    final isDeleted = item['is_deleted'] as bool? ?? false;
    final iKey = item['idempotency_key'] as String?;
    final dao = _db.hba1cDao;

    if (isDeleted) {
      final removed = await dao.hardDeleteByServerId(serverId);
      if (removed == 0 && iKey != null && iKey.isNotEmpty) {
        final recovered = await dao.hardDeleteByIdempotencyKey(iKey);
        if (recovered > 0) {
          dev.log('[SyncV2] hba1c tombstone recovered an unlinked local row '
              'via idempotency_key (serverId=$serverId)');
        }
      }
      return true;
    }

    if (iKey != null && iKey.isNotEmpty) {
      final linked = await dao.findByServerId(serverId);
      if (linked == null) {
        final byKey = await dao.findByIdempotencyKey(iKey);
        if (byKey != null) {
          await dao.linkServerId(localId: byKey.localId, serverId: serverId);
        }
      }
    }
    await _upsertHba1cFromServer(item);
    return false;
  }

  Future<bool> _applyWeightChangeV2(Map<String, dynamic> item) async {
    final serverId = item['id'] as int?;
    if (serverId == null) return false;
    final isDeleted = item['is_deleted'] as bool? ?? false;
    final iKey = item['idempotency_key'] as String?;
    final dao = _db.weightDao;

    if (isDeleted) {
      final removed = await dao.hardDeleteByServerId(serverId);
      if (removed == 0 && iKey != null && iKey.isNotEmpty) {
        final recovered = await dao.hardDeleteByIdempotencyKey(iKey);
        if (recovered > 0) {
          dev.log('[SyncV2] weight tombstone recovered an unlinked local row '
              'via idempotency_key (serverId=$serverId)');
        }
      }
      return true;
    }

    if (iKey != null && iKey.isNotEmpty) {
      final linked = await dao.findByServerId(serverId);
      if (linked == null) {
        final byKey = await dao.findByIdempotencyKey(iKey);
        if (byKey != null) {
          await dao.linkServerId(localId: byKey.localId, serverId: serverId);
        }
      }
    }
    await _upsertWeightFromServer(item);
    return false;
  }

  /// Rescue eventy (léčba hypo). Párování dle serverId; ⭐ M20 (V4-F1): když
  /// položka nese `idempotency_key` (server 0091+), spáruje se i s lokálním
  /// řádkem, jehož odpověď na POST se ztratila ([_upsertRescueFromServer]).
  Future<bool> _applyRescueChangeV2(Map<String, dynamic> item) async {
    final serverId = item['id'] as int?;
    if (serverId == null) return false;
    final isDeleted = item['is_deleted'] as bool? ?? false;

    if (isDeleted) {
      await _db.rescueEventDao.hardDeleteByServerId(serverId);
      return true;
    }
    await _upsertRescueFromServer(item);
    return false;
  }

  // ─── Upsert helpers ─────────────────────────────────────────────

  Future<void> _upsertMealEventFromServer(
    Map<String, dynamic> serverData,
  ) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return;

    final isDeleted = serverData['is_deleted'] as bool? ?? false;

    // ⭐ FOOD05 / Q12 (V2a-M2): server posílá SERVEROVÉ `meal_id`, ale lokálně
    // `meal_events.meal_id` = lokální PK katalogu (tak ho zakládá appka
    // a tak ho čte celá appka — `_eventToPayload`, detail jídla, fotky,
    // pizza efekt). Dřív se sem zapsalo serverové číslo ⇒ rýže (lokálně 1,
    // server 7) a pizza (lokálně 7, server 1) se zaměnily.
    final lokalniMealId = await _lokalniMealIdZeServeru(
      serverData['meal_id'] as int?,
    );

    final existing = await _findMealEventByServerId(serverId);

    // ⭐ T2-C (O4b A): snímek výživy ze serveru. Starý server pole neposílá
    // ⇒ lokální snímek zůstane (`Value.absent()`), ⛔ nepřepsat na „nevím".
    final posilaSnimek = NutritionValues.serverPosilaSnimek(serverData);
    final snimek = NutritionValues.zeServeru(serverData);
    Value<double?> sn(double? v) =>
        posilaSnimek ? Value(v) : const Value.absent();

    // ⭐ FOOD04 (V2b-M1, revize V2a nález 11): server záznam má, ale telefon
    // se to nedozvěděl (odpověď na POST se ztratila) ⇒ lokální řádek nemá
    // `serverId`. Dřív se tu serverová kopie vložila jako NOVÝ řádek:
    // smazaný záznam se tak vzkřísil a upravený zdvojil. Klíč záznamu na
    // serveru (`idempotency_key`) = lokální UUID ⇒ navázat na něj.
    if (existing == null &&
        await _navazatZaznamJidlaPodleKlice(serverData, serverId, isDeleted)) {
      return;
    }

    // ⭐ M29 (V2a-M2): záznam smazaný v historii, jehož smazání ještě
    // neodešlo, ⛔ pull nevzkřísí (lokální smazání vyhrává, dokud server
    // nepotvrdí; serverový tombstone projde normálně).
    if (existing != null &&
        existing.isDeleted &&
        existing.syncStatus == _stavCekaSmazaniJidla &&
        !isDeleted) {
      return;
    }

    // ⭐ FOOD04 / Q11 (V2b-M1): neodeslanou úpravu (porce, čas) pull
    // ⛔ nepřepíše — vyhrává telefon, dokud server úpravu nepotvrdí.
    // Serverové SMAZÁNÍ (jinde) projde normálně.
    if (existing != null && !isDeleted && jeNeodeslanaUpravaJidla(existing)) {
      return;
    }

    if (existing != null) {
      // Server wins — update local record (including is_deleted flag).
      await _db.mealEventDao.updateEvent(
        MealEventsTableCompanion(
          localId: Value(existing.localId),
          localUuid: Value(existing.localUuid),
          serverId: Value(serverId),
          userId: Value(serverData['user_id'] as int? ?? existing.userId),
          mealId: Value(lokalniMealId ?? existing.mealId),
          mealNameSnapshot: Value(
            serverData['meal_name_snapshot'] as String? ??
                existing.mealNameSnapshot,
          ),
          categorySnapshot: Value(
            serverData['category_snapshot'] as String? ??
                existing.categorySnapshot,
          ),
          portionValue: Value(
            (serverData['portion_value'] as num?)?.toDouble() ??
                existing.portionValue,
          ),
          portionUnit: Value(
            serverData['portion_unit'] as String? ?? existing.portionUnit,
          ),
          // M124: Backend field is 'timestamp' (not 'event_time')
          eventTime: Value(
            serverData['timestamp'] != null
                ? DateTime.parse(serverData['timestamp'] as String)
                : existing.eventTime,
          ),
          note: Value(serverData['note'] as String? ?? existing.note),
          isDeleted: Value(isDeleted),
          syncStatus: const Value('synced'),
          createdAtLocal: Value(existing.createdAtLocal),
          updatedAtLocal: Value(DateTime.now()),
          // `updateEvent` = replace ⇒ bez snímku ze serveru se musí vrátit
          // ten lokální (jinak by `replace` sloupce vynuloval).
          nutritionCarbsG: posilaSnimek
              ? Value(snimek.carbsG)
              : Value(existing.nutritionCarbsG),
          nutritionKcal: posilaSnimek
              ? Value(snimek.kcal)
              : Value(existing.nutritionKcal),
          nutritionProteinG: posilaSnimek
              ? Value(snimek.proteinG)
              : Value(existing.nutritionProteinG),
          nutritionFatG: posilaSnimek
              ? Value(snimek.fatG)
              : Value(existing.nutritionFatG),
          nutritionFiberG: posilaSnimek
              ? Value(snimek.fiberG)
              : Value(existing.nutritionFiberG),
        ),
      );
    } else if (!isDeleted) {
      // New event from server (e.g. added from PWA) — insert locally.
      // Skip insert if server says it's deleted (no point adding deleted events).
      final localUuid = _uuid.v4();
      await _db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: localUuid,
          serverId: Value(serverId),
          userId: serverData['user_id'] as int? ?? getIt<AccountScope>().userId, // P-01
          mealId: lokalniMealId ?? 0,
          mealNameSnapshot:
              serverData['meal_name_snapshot'] as String? ?? 'Unknown',
          categorySnapshot: Value(
            serverData['category_snapshot'] as String?,
          ),
          portionValue:
              (serverData['portion_value'] as num?)?.toDouble() ?? 1.0,
          portionUnit: serverData['portion_unit'] as String? ?? 'ks',
          // M124: Backend field is 'timestamp' (not 'event_time')
          eventTime: serverData['timestamp'] != null
              ? DateTime.parse(serverData['timestamp'] as String)
              : DateTime.now(),
          note: Value(serverData['note'] as String?),
          syncStatus: const Value('synced'),
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
          nutritionCarbsG: sn(snimek.carbsG), // T2-C
          nutritionKcal: sn(snimek.kcal),
          nutritionProteinG: sn(snimek.proteinG),
          nutritionFatG: sn(snimek.fatG),
          nutritionFiberG: sn(snimek.fiberG),
        ),
      );
    }

    // V5 fix (audit 2026-07): stáhni serverovou fotku meal_eventu do lokální
    // cache (SharedPreferences mapování dle serverId), ať se zobrazí v detailu
    // výskytu / historii i po reinstalaci nebo na jiném zařízení. Lokální
    // katalogová fotka (FoodPhotoService) zůstává beze změny jako fallback.
    // Best-effort — ensureCached NIKDY nevyhazuje, selhání nerozbije sync.
    final photoPath = serverData['photo_path'] as String?;
    if (!isDeleted && photoPath != null && photoPath.isNotEmpty) {
      await MealEventPhotoService.ensureCached(
        serverEventId: serverId,
        dio: _dioSurovy,
      );
    }
  }

  /// ⭐ FOOD04 (V2b-M1): serverový záznam, který lokálně nemá `serverId`,
  /// ale jeho `idempotency_key` = lokální UUID řádku bez `serverId`
  /// (založení doletělo, odpověď ne). Naváže `serverId` a:
  ///  * lokálně smazaný ⇒ smazání odejde na server (`deleted`), ⛔ nevzkřísit,
  ///  * lokálně živý ⇒ telefon vyhrává: `pending_update` + položka `update`
  ///    (PUT pošle případnou úpravu; bez úpravy je idempotentní),
  ///  * na serveru smazaný ⇒ smazat i lokálně.
  /// Vrací `true`, když se záznam takto vyřídil (volající už nic nedělá).
  Future<bool> _navazatZaznamJidlaPodleKlice(
    Map<String, dynamic> serverData,
    int serverId,
    bool smazanoNaServeru,
  ) async {
    final klic = serverData['idempotency_key'];
    if (klic is! String || klic.isEmpty) return false;
    final lokalni = await _db.mealEventDao.getByLocalUuid(klic);
    if (lokalni == null || lokalni.serverId != null) return false;

    final String stav;
    if (smazanoNaServeru) {
      stav = 'synced';
    } else if (lokalni.isDeleted) {
      stav = _stavCekaSmazaniJidla;
    } else {
      stav = stavCekaUpravaJidla;
    }
    await _db.transaction(() async {
      await _db.syncQueueDao.deleteByEntity(
        entityType: 'meal_event',
        entityLocalUuid: lokalni.localUuid,
      );
      await (_db.update(_db.mealEventsTable)
            ..where((t) => t.localId.equals(lokalni.localId)))
          .write(
        MealEventsTableCompanion(
          serverId: Value(serverId),
          isDeleted: Value(lokalni.isDeleted || smazanoNaServeru),
          syncStatus: Value(stav),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      if (stav == stavCekaUpravaJidla) {
        await _db.syncQueueDao.enqueue(
          entityType: 'meal_event',
          entityLocalUuid: lokalni.localUuid,
          operation: operaceUprava,
        );
      }
    });
    return true;
  }

  /// ⭐ FOOD05 (V2a-M2): serverové `meal_id` → hodnota pro lokální
  /// `meal_events.meal_id`.
  ///  * `null` ⇒ `null` (volající nechá původní hodnotu / 0),
  ///  * `≤ 0` ⇒ `0` (jídlo bez katalogu),
  ///  * katalog jídlo má ⇒ jeho lokální PK,
  ///  * katalog ho ještě nemá (první sync: change feed běží před stažením
  ///    katalogu) ⇒ ZÁPORNÉ serverové id. ⛔ Nikdy ne kladné serverové číslo —
  ///    to by se četlo jako lokální PK jiného jídla. Po stažení katalogu to
  ///    srovná [_dohojitMealIdZaznamu]; `_eventToPayload` i pizza efekt
  ///    (`PizzaEffectReminderService.serverMealIdProZaznam`) zápornou značku
  ///    umí přečíst.
  Future<int?> _lokalniMealIdZeServeru(int? serverMealId) =>
      lokalniMealIdZeServeru(_db.mealDao, serverMealId);

  /// ⭐ NEW-MOB-05 (audit 2026-09-27, rozhodnutí 28. 9. — Q5 A): JEDEN
  /// sdílený převod serverového `meal_id` na lokální hodnotu
  /// `meal_events.meal_id` — pro sync i pro import z hledání v historii
  /// (`RecordHistoryCubit`). Pravidla viz [_lokalniMealIdZeServeru].
  /// [mealDao] `null` (volající katalog nemá) ⇒ jídlo se bere jako „mimo
  /// katalog" = záporná značka (⛔ nikdy kladné serverové číslo).
  static Future<int?> lokalniMealIdZeServeru(
    MealDao? mealDao,
    int? serverMealId,
  ) async {
    if (serverMealId == null) return null;
    if (serverMealId <= 0) return 0;
    if (mealDao == null) return -serverMealId;
    final meal = await mealDao.findByServerId(serverMealId);
    return meal?.id ?? -serverMealId;
  }

  /// ⭐ FOOD05 (V2a-M2): záznamy jídel se zápornou značkou (serverové id,
  /// jehož katalogové jídlo v době stažení lokálně nebylo) převede na lokální
  /// PK, jakmile katalog jídlo má. Idempotentní; vrací počet opravených řádků.
  Future<int> _dohojitMealIdZaznamu() {
    return _db.customUpdate(
      'UPDATE meal_events SET meal_id = '
      '(SELECT m.id FROM meals m WHERE m.server_id = -meal_events.meal_id '
      'ORDER BY m.id LIMIT 1) '
      'WHERE meal_id < 0 AND EXISTS '
      '(SELECT 1 FROM meals m2 WHERE m2.server_id = -meal_events.meal_id)',
      updates: {_db.mealEventsTable},
      updateKind: UpdateKind.update,
    );
  }

  /// Vrací `true`, když se právě ODLOŽIL nový rozdíl Q11 i) k rozhodnutí.
  Future<bool> _upsertMealFromServer(
    Map<String, dynamic> serverData, {
    bool porovnat = false,
  }) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return false;
    var odlozeno = false;

    final name = serverData['name'] as String? ?? '';
    // ⭐ PA-P5 / V5-7 (= V2b-6): `meals.category_id` v telefonu = VŽDY
    // lokální id kategorie (to čte UI i dialog). Dřív se sem zapisovalo
    // serverové id ⇒ sloupec míchal dva významy. Serverové id se přeloží
    // přes `meal_categories.server_id`; kategorii, kterou telefon ještě
    // nemá, pull nevymýšlí (`null` ⇒ u existující položky zůstane, co je).
    // Už uložené serverové hodnoty tím přepíše další úplný pull podle
    // serveru (⛔ žádný odhad „co to asi bylo").
    final serverCategoryId = serverData['category_id'] as int?;
    final categoryId = serverCategoryId == null
        ? null
        : (await _db.mealCategoryDao.findByServerId(serverCategoryId))?.id;
    final isFavorite = serverData['is_favorite'] as bool? ?? false;
    final defaultPortion =
        (serverData['default_portion_value'] as num?)?.toDouble() ?? 1.0;
    final defaultUnit = serverData['default_portion_unit'] as String? ?? 'ks';
    final carbsGrams = (serverData['carbs_grams'] as num?)?.toDouble(); // M281
    // ⭐ T2-C (T1-09): makra + původ. Starý server klíče neposílá ⇒
    // `Value.absent()` ⇒ lokální hodnota zůstane (⛔ nepřepsat na „nevím").
    Value<double?> makro(String k) => serverData.containsKey(k)
        ? Value(platneCislo(serverData[k]))
        : const Value.absent();
    final zdrojRaw = serverData['source'];
    final Value<String?> zdroj = serverData.containsKey('source')
        ? Value(zdrojRaw is String ? zdrojRaw : null)
        : const Value.absent();

    // M21: Handle deleted meals from server.
    // Server may send is_active=false or is_deleted=true for soft-deleted meals.
    final isActive = serverData['is_active'] as bool? ?? true;
    final isDeleted = serverData['is_deleted'] as bool? ?? false;
    final shouldBeActive = isActive && !isDeleted;

    // Try to find existing by serverId
    final existing = await _db.mealDao.findByServerId(serverId);
    // 2026-09-23: lokální id řádku, ke kterému patří případná fotka katalogu.
    int? localMealId;
    if (existing != null) {
      // Sprint 7 FIX-3: If user has soft-deleted this meal locally,
      // do NOT resurrect it just because the server still says is_active=true.
      // _pushDeletedMeals will retry the server-side DELETE on next sync.
      if (existing.isActive == false && shouldBeActive) {
        return false;
      }
      // ⭐ MU01 / Q11 (V2b-M1): kdy telefon VYHRÁVÁ (server nepřepíše).
      // Serverové SMAZÁNÍ (`shouldBeActive == false`) projde vždy.
      var ponechatTelefon = false;
      if (shouldBeActive) {
        if (await _maNeodeslanouUpravuKatalogu(existing.id)) {
          // (a) neodeslaná úprava v telefonu.
          ponechatTelefon = true;
        } else {
          final serverove = hodnotyJidlaZeServeru(serverData);
          final lisiSe = rozdilnaPoleKatalogu(
            hodnotyJidlaKatalogu(existing),
            serverove,
          ).isNotEmpty;
          final cekajici = await _cekajiciRozdilKatalogu(existing.id);
          if (cekajici != null) {
            // (b) rozdíl už čeká na otázku: jen obnovit serverové hodnoty.
            // Srovnalo-li se to mezitím samo, rozdíl zmizí.
            if (lisiSe) {
              await _db.syncQueueDao.markDeadLetter(
                id: cekajici.id,
                error: jsonEncode(serverove),
              );
              ponechatTelefon = true;
            } else {
              await _db.syncQueueDao.deleteById(cekajici.id);
            }
          } else if (porovnat && lisiSe) {
            // (c) Q11 i): jednorázové porovnání staré položky — rozdíl
            // ⛔ nerozhodovat potichu, zeptat se.
            await _odlozitRozdilKatalogu(existing.id, serverove);
            ponechatTelefon = true;
            odlozeno = true;
          }
        }
      }
      if (!ponechatTelefon) {
        await _db.mealDao.updateByServerId(
          serverId,
          MealsTableCompanion(
            name: Value(name),
            categoryId: Value(categoryId ?? existing.categoryId),
            isFavorite: Value(isFavorite),
            isActive: Value(shouldBeActive),
            defaultPortionValue: Value(defaultPortion),
            defaultPortionUnit: Value(defaultUnit),
            carbsGrams: Value(carbsGrams), // M281
            kcal: makro('kcal'), // T2-C
            proteinG: makro('protein_g'),
            fatG: makro('fat_g'),
            fiberG: makro('fiber_g'),
            portionGrams: makro('portion_grams'),
            source: zdroj,
          ),
        );
      }
      localMealId = existing.id;
    } else if (shouldBeActive) {
      // Only insert if the meal is active (skip deleted meals from server).
      localMealId = await _db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          serverId: Value(serverId),
          name: name,
          categoryId: Value(categoryId),
          isFavorite: Value(isFavorite),
          defaultPortionValue: Value(defaultPortion),
          defaultPortionUnit: Value(defaultUnit),
          carbsGrams: Value(carbsGrams), // M281
          kcal: makro('kcal'), // T2-C
          proteinG: makro('protein_g'),
          fatG: makro('fat_g'),
          fiberG: makro('fiber_g'),
          portionGrams: makro('portion_grams'),
          source: zdroj,
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      );
    }

    // 2026-09-23: má-li položka katalogu na serveru fotku (`photo_path`) a
    // lokálně žádná není, stáhni ji do FoodPhotoService (totéž úložiště, které
    // čte UI) — ať se fotky katalogu po přihlášení na novém telefonu VRÁTÍ.
    // Stejný vzor jako MealEventPhotoService.ensureCached u meal_eventů.
    // Best-effort — ensureCached NIKDY nevyhazuje; položka je už uložená.
    final photoPath = serverData['photo_path'] as String?;
    if (shouldBeActive &&
        localMealId != null &&
        photoPath != null &&
        photoPath.isNotEmpty) {
      await _catalogPhotos.ensureCached(
        localMealId: localMealId,
        serverMealId: serverId,
      );
    }
    return odlozeno;
  }

  Future<void> _upsertCategoryFromServer(
    Map<String, dynamic> serverData,
  ) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return;

    final name = serverData['name'] as String? ?? '';

    final existing = await _db.mealCategoryDao.findByServerId(serverId);
    if (existing != null) {
      await _db.mealCategoryDao.updateByServerId(
        serverId,
        MealCategoriesTableCompanion(name: Value(name)),
      );
    } else {
      await _db.mealCategoryDao.insertCategory(
        MealCategoriesTableCompanion.insert(
          serverId: Value(serverId),
          name: name,
          nameNormalized: name.toLowerCase(),
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      );
    }
  }

  Future<void> _upsertGlucoseFromServer(
    Map<String, dynamic> serverData,
  ) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return;

    final existing = await _glucoseDao.findByServerId(serverId);
    if (existing != null) return; // Already have it

    final localUuid = _uuid.v4();
    await _glucoseDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: localUuid,
        serverId: Value(serverId),
        userId: serverData['user_id'] as int? ?? getIt<AccountScope>().userId, // P-01
        value: (serverData['value'] as num?)?.toDouble() ?? 0.0,
        timestamp: serverData['timestamp'] != null
            ? DateTime.parse(serverData['timestamp'] as String)
            : DateTime.now(),
        source: serverData['source'] as String? ?? 'manual',
        sensorSerial: Value(serverData['sensor_serial'] as String?),
        // V4 fix (audit 2026-07): round-trip raw_value + is_calibration; dřív
        // se ze serveru netahaly → kalibrační body se lokálně uložily jako
        // běžné čtení (server je v reportu/evaluátorech filtruje).
        rawValue: Value((serverData['raw_value'] as num?)?.toInt()),
        isCalibration: Value(serverData['is_calibration'] as bool? ?? false),
        syncStatus: const Value('synced'),
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      ),
    );
  }

  /// M105: Upsert insulin dose from server — lookup by serverId first,
  /// then fallback to idempotencyKey to prevent duplicates when local dose
  /// was pushed with serverId=0.
  Future<String> _upsertInsulinFromServer(
    Map<String, dynamic> serverData,
  ) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return 'skip-no-id';

    // Sprint 10 D: server now surfaces meal_event_id in InsulinDoseRead.
    // We need to accept it both when inserting a brand-new dose AND when
    // the server has added a link to a dose we already have locally
    // (e.g. after admin/link-doses backfill).
    final serverMealEventId = serverData['meal_event_id'] as int?;

    // Sync-fix 2026-07: propagate SERVER-side type corrections (e.g. a basal
    // dose relabelled 'rapid' → 'long' on the server) back onto an existing
    // local dose. Previously we only synced meal_event_id, so a corrected
    // insulin_type never reached the phone (Deník/statistics kept the old
    // type). We refresh insulin_type/name/subtype (+pen_serial) whenever the
    // server value differs.
    //
    // SAFETY: only touch doses that are already 'synced' locally. A dose still
    // 'pending' has un-uploaded local edits — the push (getPending → server)
    // must win, so we leave those alone and never clobber the user's changes.
    final serverInsulinType = serverData['insulin_type'] as String? ?? 'rapid';
    final serverInsulinName = serverData['insulin_name'] as String? ?? '';
    final serverInsulinSubtype = serverData['insulin_subtype'] as String?;
    final serverPenSerial = serverData['pen_serial'] as String?;

    Future<void> refreshTypeIfSynced(InsulinDoseRow row) async {
      if (row.syncStatus != 'synced') return; // pending local edits win
      final changed = row.insulinType != serverInsulinType ||
          row.insulinName != serverInsulinName ||
          row.insulinSubtype != serverInsulinSubtype ||
          row.penSerial != serverPenSerial;
      if (!changed) return;
      await _insulinDao.updateTypeFields(
        localId: row.localId,
        insulinType: serverInsulinType,
        insulinName: serverInsulinName,
        insulinSubtype: serverInsulinSubtype,
        penSerial: serverPenSerial,
      );
      // ⭐ OPR-1 bod 2 (NOC-B11-01): změna typu / pera ze serveru ⇒
      // případně vrátit zrušení dnešní připomínky. ⛔ Nehází.
      await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(
        _insulinDao,
        row,
      );
    }

    // Step 1: Lookup by serverId
    var existing = await _insulinDao.findByServerId(serverId);
    if (existing != null) {
      // Sprint 10 D: keep the local meal_event_id in sync with the server.
      // ⭐ M30 (V2b-M1): ⛔ ne přes nevyřízený ruční záměr vazby.
      if (existing.mealEventId != serverMealEventId &&
          !await _insulinDao.maZamerVazby(existing.localUuid)) {
        await _insulinDao.updateMealEventId(
          existing.localId,
          serverMealEventId,
        );
      }
      // Sync-fix 2026-07: also pull server type corrections onto this dose.
      await refreshTypeIfSynced(existing);
      return 'skip-by-sid';
    }

    // Step 2: Fallback lookup by idempotencyKey (for locally-pushed doses
    // that have serverId=0 because batch push doesn't return per-item IDs).
    final iKey = serverData['idempotency_key'] as String?;
    if (iKey != null && iKey.isNotEmpty) {
      existing = await _insulinDao.findByIdempotencyKey(iKey);
      if (existing != null) {
        // Found locally by iKey → update serverId and (Sprint 10 D) meal link.
        // ⭐ V2a-M2: updateServerId přepne na 'synced' jen dosud nepotvrzenou
        // novou dávku; neodeslaná oprava ('pending_update') ani smazání
        // ('deleted') zůstávají ve frontě. Re-read the row before
        // deciding whether to apply the server type refresh, otherwise we'd
        // still see the stale pre-update syncStatus on `existing`.
        await _insulinDao.updateServerId(existing.localUuid, serverId);
        if (existing.mealEventId != serverMealEventId &&
            !await _insulinDao.maZamerVazby(existing.localUuid)) {
          await _insulinDao.updateMealEventId(
            existing.localId,
            serverMealEventId,
          );
        }
        final refreshed =
            await _insulinDao.findByLocalUuid(existing.localUuid);
        if (refreshed != null) {
          await refreshTypeIfSynced(refreshed);
        }
        return 'updated-sid';
      }
    }

    // Step 3: Truly new dose from server → insert
    final localUuid = _uuid.v4();
    await _insulinDao.insertDose(
      InsulinDosesTableCompanion.insert(
        localUuid: localUuid,
        serverId: Value(serverId),
        userId: serverData['user_id'] as int? ?? getIt<AccountScope>().userId, // P-01
        amount: (serverData['amount'] as num?)?.toDouble() ?? 0.0,
        insulinType: serverData['insulin_type'] as String? ?? 'rapid',
        insulinName: serverData['insulin_name'] as String? ?? '',
        timestamp: serverData['timestamp'] != null
            ? DateTime.parse(serverData['timestamp'] as String)
            : DateTime.now(),
        source: serverData['source'] as String? ?? 'manual',
        penSerial: Value(serverData['pen_serial'] as String?),
        idempotencyKey: iKey ?? localUuid,
        note: Value(serverData['note'] as String?),
        // M236c: IOB subtype per-dávka (z backendu — může být null pro staré dávky)
        insulinSubtype: Value(serverData['insulin_subtype'] as String?),
        // Sprint 10 D: carry the server pairing through on first insert.
        mealEventId: Value(serverMealEventId),
        isPrime: Value(serverData['is_prime'] as bool? ?? false),
        syncStatus: const Value('synced'),
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      ),
    );
    // ⭐ B11 (M-089): nová dávka ze serveru (jiné zařízení / pero přes
    // server) ⇒ případné zrušení dnešní připomínky dávky. Best-effort,
    // ⛔ nehází, ⛔ sync neovlivní.
    if (serverData['timestamp'] != null) {
      await InsulinDoseReminderService.poUlozeniDavkyBezpecne(
        typ: serverData['insulin_type'] as String? ?? 'rapid',
        pero: serverData['pen_serial'] as String?,
        cas: DateTime.parse(serverData['timestamp'] as String),
        jednotky: (serverData['amount'] as num?)?.toDouble() ?? 0.0,
        idDavky: iKey ?? localUuid, // OPR-1 bod 2: = idempotencyKey řádku
      );
    }
    return 'inserted';
  }

  // ✅ M106 (vyřešeno): starý incremental pull filtroval podle `timestamp`
  // místo `updated_at`, takže úprava staré dávky se nestáhla. Dnes inzulín
  // (i glykémie a jídla) chodí v2 change-feedem s kurzorem
  // ([_pullChangesV2], GB-012 / AUD8-007) — změny i tombstony starých
  // záznamů dorazí podle pořadí změn, ne podle času dávky.

  // ─── Helpers ────────────────────────────────────────────────────

  Future<MealEventRow?> _findMealEventByServerId(int serverId) {
    // GB-012 (S1): indexed lookup by server id. Replaces the previous
    // getRecent(limit:500) scan, which (a) missed events beyond the 500 newest
    // and (b) filtered out isDeleted rows — so an edit/tombstone to an OLD or
    // already-deleted event could insert a DUPLICATE during the full-history v2
    // pull. `firstByServerId` covers all rows incl. soft-deleted and is
    // duplicate-safe. Benefits the legacy meal-event pull too (same helper).
    return _db.mealEventDao.firstByServerId(serverId);
  }

  /// Generic push with retry + 409 handling.
  Future<bool> _pushWithRetry({
    required String path,
    required Map<String, dynamic> data,
    required Future<void> Function(int?) onSuccess,
    required Future<void> Function(int?) onDuplicate,
    required SyncQueueRow queueItem,
    required StringBuffer log,
  }) async {
    for (var attempt = 0; attempt < _maxRetries; attempt++) {
      try {
        final response = await _dio.post(path, data: data);
        _addLog('POST $path → ${response.statusCode}');
        if (response.statusCode == 201 || response.statusCode == 200) {
          final serverId = response.data['id'] as int?;
          await onSuccess(serverId);
          return true;
        }
      } on DioException catch (e) {
        // ⭐ NEW-MOB-01: zrušeno kvůli změně účtu ⇒ ⛔ nepočítat jako chybu
        // položky (žádný dead-letter / backoff); počká na další sync.
        if (GeneraceUctuPozadavku.jeZmenaUctu(e)) return false;
        final statusCode = e.response?.statusCode;
        _addLog('POST $path → ERR ${e.type} $statusCode');

        // Log full 404/422 errors for debugging
        if (statusCode == 404) {
          dev.log(
            '[Sync] 404 on POST $path\n'
            '  Request body: $data\n'
            '  Response body: ${e.response?.data}\n'
            '  Likely cause: meal_id does not exist on server',
          );
          _addLog('404: $path — meal_id not found on server');
          log.writeln('  404 request: $data');
          log.writeln('  404 response: ${e.response?.data}');
        }
        if (statusCode == 422) {
          dev.log(
            '[Sync] 422 on POST $path\n'
            '  Request body: $data\n'
            '  Response body: ${e.response?.data}',
          );
          _addLog('422 body: ${e.response?.data}');
          log.writeln('  422 request: $data');
          log.writeln('  422 response: ${e.response?.data}');
        }

        if (statusCode == 409) {
          final duplicateId = e.response?.data?['id'] as int?;
          await onDuplicate(duplicateId);
          return true;
        }

        // L-04 (Codex audit 2026-07): TRVALÁ chyba (permanent 4xx —
        // 400/404/422) se opakováním NIKDY nespraví (vadný payload / neexistující
        // zdroj / schema). Dřív se jen zalogovala a položka retryovala věčně
        // (a zdržovala novější sync). Nyní ji rovnou dead-letterujeme
        // (`attempts = maxSyncAttempts`) → vypadne z `getPending` a přestane se
        // opakovat. (409 = duplikát má vlastní větev výše.)
        if (statusCode == 400 || statusCode == 404 || statusCode == 422) {
          await _db.syncQueueDao.markDeadLetter(
            id: queueItem.id,
            error: 'HTTP $statusCode (permanent): ${e.response?.data}',
          );
          log.writeln(
            '  DEAD-LETTER ${queueItem.entityType} queueId=${queueItem.id} '
            'after permanent HTTP $statusCode',
          );
          _addLog('DEAD-LETTER $path HTTP $statusCode');
          return false;
        }

        // Přechodná chyba (síť / 5xx / timeout) → inkrementuj + backoff + retry.
        // ⭐ M65 (V4-F1): výpadek už položku do dead-letter NEDOSTANE
        // (dřív 3 syncy × 3 pokusy = 9 ≥ 8 ⇒ jídlo se na server nikdy
        // nedostalo) — viz [_zaznamenatChybuFronty].
        await _zaznamenatChybuFronty(
          queueItem.id,
          statusCode,
          '${e.type}: ${e.message} body=${e.response?.data}',
        );

        if (attempt < _maxRetries - 1) {
          final delay = _baseDelay * pow(2, attempt);
          await Future<void>.delayed(delay);
        }
      }
    }

    log.writeln(
      '  Push failed after $_maxRetries attempts: '
      'entityType=${queueItem.entityType} queueId=${queueItem.id}',
    );
    return false;
  }

  /// Convert a local meal event row to API payload.
  ///
  /// Server MealEventCreate expects:
  ///   meal_id (server ID!), timestamp (ISO8601 UTC), portion_value,
  ///   portion_unit, note, idempotency_key (UUID), source
  ///
  /// BUG FIX M20: ONLY use meal.serverId (never local Drift PK).
  /// If serverId is null → use meal_name_override instead of meal_id.
  Future<Map<String, dynamic>> _eventToPayload(MealEventRow event) async {
    // Resolve local mealId → server meal ID (ONLY serverId, never local PK!)
    // ⭐ FOOD05 (V2a-M2): záporné `mealId` = serverové id jídla, které ještě
    // není v lokálním katalogu (značka z `_lokalniMealIdZeServeru`).
    final int? serverMealId;
    if (event.mealId < 0) {
      serverMealId = -event.mealId;
    } else {
      final meal = await _db.mealDao.getById(event.mealId);
      serverMealId = meal?.serverId;
    }

    if (serverMealId == null) {
      dev.log(
        '[Sync] meal_event ${event.localUuid}: meal has no server_id '
        '(mealId=${event.mealId}, mealName="${event.mealNameSnapshot}"), '
        'using meal_name_override. '
        'This can happen if pushLocalMeals failed or meal was not pushed yet.',
      );
      _addLog(
        'meal_event: no server_id for meal ${event.mealId} '
        '"${event.mealNameSnapshot}", using name override',
      );
    }

    return {
      if (serverMealId != null) 'meal_id': serverMealId,
      if (serverMealId == null) 'meal_name_override': event.mealNameSnapshot,
      'portion_value': event.portionValue,
      'portion_unit': event.portionUnit,
      'timestamp': event.eventTime.toUtc().toIso8601String(),
      'note': event.note,
      'idempotency_key': event.localUuid,
      'source': 'mobile',
      // ⭐ T2-C (O4b A): snímek výživy za snědenou porci — všech pět
      // najednou (null = nevím), ale JEN když telefon aspoň něco ví. Jinak
      // se nepošle nic a server snímek dopočítá z katalogu sám (má-li
      // makra, která telefon ještě nestáhl). Starý server pole ignoruje.
      ...snimekVyzivyProServer(event),
    };
  }

  /// ⭐ T2-C: `nutrition_*` pro `POST /meal-events/` (prázdné = nic).
  static Map<String, double?> snimekVyzivyProServer(MealEventRow e) {
    final snimek = NutritionValues.zeZaznamu(e);
    return snimek.jePrazdne ? const <String, double?>{} : snimek.doPayloadu();
  }

  /// Generate a server-compatible meal key from name.
  /// Server requires: ^[a-z0-9_]+$, min 2 chars.
  static String _mealNameToKey(String name) {
    // Transliterate common Czech/Slovak diacritics
    const diacriticMap = {
      'á': 'a',
      'č': 'c',
      'ď': 'd',
      'é': 'e',
      'ě': 'e',
      'í': 'i',
      'ň': 'n',
      'ó': 'o',
      'ř': 'r',
      'š': 's',
      'ť': 't',
      'ú': 'u',
      'ů': 'u',
      'ý': 'y',
      'ž': 'z',
      'ä': 'a',
      'ľ': 'l',
      'ĺ': 'l',
      'ŕ': 'r',
      'ô': 'o',
    };
    var key = name.toLowerCase();
    diacriticMap.forEach((from, to) {
      key = key.replaceAll(from, to);
    });
    // Replace spaces/hyphens with underscore, strip everything else
    key = key.replaceAll(RegExp(r'[\s\-]+'), '_');
    key = key.replaceAll(RegExp(r'[^a-z0-9_]'), '');
    // Ensure min 2 chars
    if (key.length < 2) key = '${key}meal';
    return key;
  }

  void dispose() {
    _connectivitySub?.cancel();
    _syncingController.close();
    _lastSyncController.close();
    _outcomeController.close();
  }
}

/// ⭐ NEW-MOB-01 (audit 2026-09-27, rozhodnutí majitele 28. 9. — Q1 B):
/// obal sdíleného `Dio`, přes který jdou VŠECHNY požadavky syncu.
///
/// * Před odesláním: generace účtu (běhu syncu, jinak aktuální) už neplatí
///   ⇒ ⛔ neodeslat.
/// * Zápisy (POST/PUT/PATCH/DELETE) nesou generaci v `extra` ⇒
///   `AuthInterceptor` je zastaví i v úzkém okně „kontrola prošla → login
///   uložil token jiného účtu" (a neopakuje je po 401).
/// * Po odpovědi (i chybové): účet se mezitím změnil ⇒ výsledek se zahodí
///   (⛔ zápis dat předchozího účtu do DB nového účtu) a volající dostane
///   `DioException(cancel)` = dočasná chyba ⇒ záznam zůstane ve frontě.
///   Nejhůř se odeslání odloží na další sync; server ho podle
///   `idempotency_key` nezdvojí.
///
/// Čtení (GET) generaci v `extra` nenese schválně: odpověď se zahodí po
/// návratu a GET nic nezapisuje na server.
class _DioVazanyNaUcet {
  _DioVazanyNaUcet(this._dio, this._generaceBehu);

  final Dio _dio;
  final int? Function() _generaceBehu;

  Future<Response<T>> get<T>(
    String path, {
    Map<String, dynamic>? queryParameters,
  }) =>
      _hlidat<T>(
        path,
        (_) => _dio.get<T>(path, queryParameters: queryParameters),
      );

  Future<Response<T>> post<T>(String path, {Object? data}) => _hlidat<T>(
        path,
        (g) => _dio.post<T>(
          path,
          data: data,
          options: GeneraceUctuPozadavku.oznacit(g),
        ),
      );

  Future<Response<T>> put<T>(String path, {Object? data}) => _hlidat<T>(
        path,
        (g) => _dio.put<T>(
          path,
          data: data,
          options: GeneraceUctuPozadavku.oznacit(g),
        ),
      );

  Future<Response<T>> patch<T>(String path, {Object? data}) => _hlidat<T>(
        path,
        (g) => _dio.patch<T>(
          path,
          data: data,
          options: GeneraceUctuPozadavku.oznacit(g),
        ),
      );

  Future<Response<T>> delete<T>(String path) => _hlidat<T>(
        path,
        (g) => _dio.delete<T>(
          path,
          options: GeneraceUctuPozadavku.oznacit(g),
        ),
      );

  Future<Response<T>> _hlidat<T>(
    String path,
    Future<Response<T>> Function(int generace) pozadavek,
  ) async {
    final g = _generaceBehu() ?? AccountScope.currentGeneration;
    if (!AccountScope.isCurrent(g)) {
      throw GeneraceUctuPozadavku.chyba(RequestOptions(path: path));
    }
    final Response<T> odpoved;
    try {
      odpoved = await pozadavek(g);
    } on DioException catch (e) {
      if (!AccountScope.isCurrent(g)) {
        throw GeneraceUctuPozadavku.chyba(e.requestOptions);
      }
      rethrow;
    }
    if (!AccountScope.isCurrent(g)) {
      throw GeneraceUctuPozadavku.chyba(odpoved.requestOptions);
    }
    return odpoved;
  }
}

/// ⭐ NEW-MOB-01: interní signál „účet se během běhu syncu změnil".
class _BehZrusenZmenouUctu implements Exception {
  const _BehZrusenZmenouUctu();
}
