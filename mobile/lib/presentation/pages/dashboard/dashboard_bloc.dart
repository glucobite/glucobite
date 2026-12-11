import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/background_monitor_watchdog.dart';
import 'package:mobile/core/services/cgm_bez_senzoru.dart'; // U12 / B2
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/syai/syai_do_db.dart'; // vlna Syai F2
import 'package:mobile/core/services/syai/syai_klice.dart'; // MD-1
import 'package:mobile/core/services/syai/syai_nastaveni.dart'; // vlna Syai S1
import 'package:mobile/core/services/syai/syai_texty.dart'; // vlna Syai S1
import 'package:mobile/core/services/syai/syai_varovani.dart'; // vlna Syai S1
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/remote/sync_outcome.dart';
import 'package:mobile/utils/iob_calculator.dart';
import 'package:mobile/domain/entities/meal_event_entity.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/core/services/platnost_prihlaseni.dart' // U9
    show kZnovuPrihlaseniRoute;
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/services/appointment_reminder_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_event.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';

/// 🔴 AUTH-NIGHT (2026-08-30) + U9 (16. 10. 2026): texty červeného pruhu
/// „pozadí nemá použitelný backend token". ⭐ Konstanty, aby pruh poznal,
/// že vede na PŘIHLÁŠENÍ ([cgmVarovaniCil]). ⛔ Text beze změny.
const String kVarovaniPrihlaseniNecitelne =
    'Aplikace nedokázala přečíst zabezpečené přihlášení — na pozadí '
    'se nestahovala data a alarmy (včetně nočního hypo) se '
    'NEVYHODNOCOVALY. Přihlaste se prosím znovu';
const String kVarovaniNeprihlasenoKServeru =
    'Aplikace není přihlášená k serveru — na pozadí se nestahovala '
    'data a alarmy (včetně nočního hypo) se NEVYHODNOCOVALY. '
    'Přihlaste se prosím znovu';

/// 🔴 U9 (incident 16. 10. 2026): kam vede klepnutí na červený pruh.
/// Do 16. 10. VŽDY na stránku senzoru — u „není přihlášená k serveru" tam
/// ale nebylo co opravit (Dexcom přihlášený) a majitel musel přes
/// Nastavení → odhlásit → přihlásit. ⇒ Přihlášení k SERVERU vede na
/// přihlášení; ostatní varování (senzor) dál na senzor. Čistá funkce.
String cgmVarovaniCil(String zprava) =>
    zprava == kVarovaniNeprihlasenoKServeru ||
            zprava == kVarovaniPrihlaseniNecitelne
        ? kZnovuPrihlaseniRoute
        : '/sensor';

/// M88: Dashboard BLoC — uses real DB data + LLU service.
/// No longer depends on MockCgmDriver or MockCgmService for production use.
class DashboardBloc extends Bloc<DashboardEvent, DashboardState> {
  final GlucoseReadingDao _glucoseDao;
  final InsulinDoseDao _insulinDao;
  final MealEventRepository _mealEventRepo;
  final SyncService _syncService;
  final ConnectivityService _connectivityService;
  final LibreLinkUpService _lluService;
  final UserSettingsService _settings;
  final ProfileRepository _profileRepo;
  final Dio _dio; // M142: for Garmin CIQ API calls

  StreamSubscription<GlucoseReading>? _lluGlucoseSub;
  StreamSubscription<List<GlucoseReadingRow>>? _dbReadingsSub;
  StreamSubscription<List<MealEventEntity>>? _mealsSub;
  StreamSubscription<bool>? _syncingSub;
  StreamSubscription<SyncOutcome>? _syncOutcomeSub; // O-02
  StreamSubscription<bool>? _connectivitySub;
  StreamSubscription<List<InsulinDoseRow>>? _insulinIobSub;
  StreamSubscription<List<InsulinDoseRow>>? _dosesSub; // AUD8-M5-007: dřív neuložená → leak
  Timer? _iobRefreshTimer;
  Timer? _garminCIQTimer; // M142
  Timer? _staleTimer; // AUD7-016: přepočet stáří CGM hodnoty
  Timer? _serverSyncTimer; // 2026-07: foreground periodický server pull (graf)

  /// #188 (2026-07): nejnovější čtení per CGM rodina (Libre / Dexcom) z
  /// posledního DB streamu — NEfiltrováno na čerstvost. Drží se mimo state, aby
  /// ho staleness tick (bez přístupu k řádkům) mohl znovu přefiltrovat a duální
  /// UI klidně „sbalit", když jeden zdroj zestárne bez nového čtení.
  List<CgmSourceReading> _perSourceLatest = const [];

  /// 2026-08-25: uživatelova PRIORITA CGM ZDROJE. Načte se jednou při startu
  /// (`_onStarted`) a používá ji JEDINÝ resolver `CgmSourceSelector.select`.
  /// Výchozí hodnota = „nejnovější vyhrává" = chování beze změny, takže i
  /// kdyby načtení selhalo, dashboard se chová jako dřív.
  ///
  /// 🔁 Od K2-1 (25. 9. 2026) tutéž volbu čtou i alarmy — ale samy, přes
  /// `CgmSourceSelector.selectForAlarm` v background službě (DK2 a výjimky
  /// viz hlavička `cgm_source_priority.dart`). Tohle pole řídí jen obrazovku;
  /// alarmy z něj nečtou. (V5-OPRAVY / V1O-2: dřívější text „alarmy tuhle
  /// preferenci nepoužívají" byl od K2-1 nepravdivý.)
  CgmSourcePreference _cgmPreference = CgmSourcePreference.defaults;

  /// 🆕 O1 → c (25. 9. 2026): uživatel právě vybral prioritní senzor ve
  /// výzvě na hlavní obrazovce (`CgmPriorityPromptCard`) ⇒ načti prioritu
  /// znovu, ať se graf a hodnota řídí volbou hned od další aktualizace dat
  /// (ne až po restartu obrazovky). Selhání = beze změny (fail-safe).
  ///
  /// M34 (V4-D, 26. 9. 2026): když se priorita opravdu změnila, rovnou
  /// přepočítej i zobrazenou hodnotu (přes [DashboardSettingsUpdated]) —
  /// nečekej na další bod ze senzoru.
  ///
  /// V4-REVIZE (26. 9. 2026): pole `_cgmPreference` tady ⛔ NEPŘEPISOVAT —
  /// změnu musí „uvidět" až `_onSettingsUpdated` (jinak by jeho
  /// `_reloadCgmPreference` vrátil `false` a hodnota by se nepřepočítala).
  Future<void> reloadCgmPreference() => _checkCgmPreferenceChanged();

  /// M34: znovu načti prioritu z lokálního úložiště. Vrací `true`, když se
  /// změnila. ⛔ Jen ZOBRAZENÍ hlavní obrazovky — alarmy si prioritu čtou
  /// samy (`CgmSourceSelector.selectForAlarm`), tohle na ně nesahá.
  Future<bool> _reloadCgmPreference() async {
    final fresh = await CgmSourcePreference.load();
    if (fresh == _cgmPreference) return false;
    _cgmPreference = fresh;
    return true;
  }

  /// M34: minutová pojistka pro změnu priority v Nastavení → Senzory během
  /// běhu appky (dashboard v `IndexedStack` se neremountuje a Senzory
  /// nic nehlásí) ⇒ nejpozději do minuty ukáže prioritní senzor. Čte jen
  /// SharedPreferences (v paměti); při beze změny nic neemituje.
  Future<void> _checkCgmPreferenceChanged() async {
    try {
      final fresh = await CgmSourcePreference.load();
      if (fresh != _cgmPreference && !isClosed) {
        add(DashboardSettingsUpdated());
      }
    } catch (_) {
      // Fail-safe: nech dosavadní prioritu.
    }
  }

  /// M34: přepočítej „aktuální glykémii" podle (nové) priority — stejný
  /// resolver a stejný zdroj řádků jako `_onStarted`. Když v okně arbitráže
  /// nic není, stav se nemění (hodnota nezmizí).
  Future<void> _reselectCurrentGlucose(Emitter<DashboardState> emit) async {
    final selection = CgmSourceSelector.select(
      _toRowLike(await _glucoseDao.getRecentForArbitration()),
      preference: _cgmPreference,
    );
    final chosen = selection.chosen;
    if (chosen == null) return;
    final current =
        GlucoseReading(timestamp: chosen.timestamp, value: chosen.value);
    emit(
      state.copyWith(
        currentGlucose: current,
        zone: MockCgmService.getZone(
          current.value,
          targetLow: state.targetLow,
          targetHigh: state.targetHigh,
        ),
        isDataStale: _isDataStale(current),
        cgmSource: chosen.rawSource,
        cgmDiscrepancy: selection.discrepancy,
        clearCgmDiscrepancy: selection.discrepancy == null,
        cgmPreferenceFellBack: selection.fellBack,
        cgmPreferenceFellBackFrom: selection.fellBackFromLabel,
      ),
    );
  }

  DashboardBloc({
    required GlucoseReadingDao glucoseDao,
    required InsulinDoseDao insulinDao,
    required MealEventRepository mealEventRepo,
    required SyncService syncService,
    required ConnectivityService connectivityService,
    required LibreLinkUpService lluService,
    required UserSettingsService settings,
    required ProfileRepository profileRepository,
    required Dio dio,
  })  : _glucoseDao = glucoseDao,
        _insulinDao = insulinDao,
        _mealEventRepo = mealEventRepo,
        _syncService = syncService,
        _connectivityService = connectivityService,
        _lluService = lluService,
        _settings = settings,
        _profileRepo = profileRepository,
        _dio = dio,
        super(const DashboardState()) {
    on<DashboardStarted>(_onStarted);
    on<DashboardCgmUpdated>(_onCgmUpdated);
    on<DashboardDbReadingsUpdated>(_onDbReadingsUpdated);
    on<DashboardMealsUpdated>(_onMealsUpdated);
    on<DashboardSyncStatusChanged>(_onSyncStatusChanged);
    on<DashboardSyncOutcomeChanged>(_onSyncOutcomeChanged); // O-02
    on<DashboardConnectivityChanged>(_onConnectivityChanged);
    on<DashboardRefreshRequested>(_onRefreshRequested);
    on<DashboardPeriodChanged>(_onPeriodChanged);
    on<DashboardIobUpdated>(_onIobUpdated);
    on<DashboardDosesUpdated>(_onDosesUpdated);
    on<DashboardSettingsUpdated>(_onSettingsUpdated);
    on<DashboardStalenessTick>(_onStalenessTick); // AUD7-016
    on<DashboardCgmSourceCheckRequested>(_onCgmSourceCheck); // 2026-07-29
    on<DashboardHRTimelineUpdated>(_onHRTimelineUpdated);
    on<DashboardGarminCIQUpdated>(_onGarminCIQUpdated);
    on<DashboardGarminCIQRefreshRequested>(_onGarminCIQRefresh);
    on<DashboardForegroundPaused>(_onForegroundPaused); // T1.5 baterie
    on<DashboardForegroundResumed>(_onForegroundResumed); // T1.5 baterie
  }

  Future<void> _onStarted(
    DashboardStarted event,
    Emitter<DashboardState> emit,
  ) async {
    // M131: Load saved period preference before dashboard sync so the
    // glucose pull can use the visible window plus a small buffer.
    final savedHours = await _settings.getDefaultChartRangeHours();

    // M97: Trigger server sync when dashboard opens (non-blocking).
    // AUDIT-FIX 2026-06: debounce — dashboard se re-mountuje při KAŽDÉM
    // návratu na tab (ShellRoute + context.go), což pálilo plný sync (vč.
    // těžkých pull dotazů) pokaždé → přetížení serveru. Sync spustíme jen
    // pokud poslední proběhl před >20 s; jinak data už máme čerstvá z DB.
    // O-02: debounce dle posledního POKUSU (ne posledního plného úspěchu) —
    // jinak by se po částečném selhání (kdy se lastSyncTime NEposune) spouštěl
    // plný sync při KAŽDÉM re-mountu dashboardu. lastSyncAttempt se posune vždy.
    final lastAttempt = _syncService.lastSyncAttempt;
    final syncIsFresh = lastAttempt != null &&
        DateTime.now().toUtc().difference(lastAttempt) <
            const Duration(seconds: 20);
    if (!syncIsFresh) {
      // AUDIT-FIX 2026-06: B3 glucoseLookback ZRUŠEN — zařezával fresh-install
      // backfill a po reinstalaci zmizela CGM křivka (90denní pull bez
      // stránkování vracel jen staré záznamy). Plný `sync()` paginuje a stáhne
      // i posledních pár hodin. Rychlost řeší StatefulShellRoute + debounce.
      unawaited(
        _syncService
            .sync()
            .catchError((_) => const SyncResult(error: 'sync-failed')),
      );
    }

    // Check if LLU is connected → sync history if needed
    if (_lluService.isLoggedIn && _lluService.isConnected) {
      await _lluService.syncHistoryIfNeeded();
    }

    // 2026-08-25: „aktuální glykémie" jde přes JEDINÝ resolver
    // (`CgmSourceSelector.select`), který respektuje uživatelovu prioritu
    // zdroje. Dřív tady bylo `getLastReading()` (nejnovější napříč zdroji) —
    // jedna ze TŘÍ různých implementací téhož v této třídě.
    _cgmPreference = await CgmSourcePreference.load();
    final selection = CgmSourceSelector.select(
      _toRowLike(await _glucoseDao.getRecentForArbitration()),
      preference: _cgmPreference,
    );
    GlucoseReading? current;
    if (selection.chosen != null) {
      current = GlucoseReading(
        timestamp: selection.chosen!.timestamp,
        value: selection.chosen!.value,
      );
    }
    // Fallback pro úplně prázdné okno arbitráže (starší data než 45 min) —
    // ať dashboard po dlouhém výpadku pořád ukáže poslední známou hodnotu
    // (označenou jako zastaralou), místo aby zůstal prázdný.
    GlucoseReadingRow? lastRow;
    if (current == null) {
      lastRow = await _glucoseDao.getLastReading();
      if (lastRow != null) {
        current =
            GlucoseReading(timestamp: lastRow.timestamp, value: lastRow.value);
      }
    }

    // Determine CGM source info
    final hasLlu = _lluService.isLoggedIn;
    final hasData = current != null;
    final cgmSource = selection.chosen?.rawSource ?? lastRow?.source ?? '';

    // M114: Load user glucose target thresholds for chart zones.
    // M217: sync from backend — backend is SSOT, SecureStorage is offline fallback.
    var targetLow = await _settings.getGlucoseTargetLow();
    var targetHigh = await _settings.getGlucoseTargetHigh();
    // C3: přepínač vyhlazování CGM křivky (jen vizuální).
    final cgmSmoothing = await _settings.isCgmSmoothingEnabled();
    // ⭐ B9: načte vypínač „Upozornění při korekci" do živé hodnoty
    // (`UserSettingsService.upozorneniKorekceZapnuto`). Chyba ⇒ výchozí
    // zapnuto (jen text v appce, nic neblokuje).
    try {
      await _settings.isUpozorneniKorekceEnabled();
    } catch (_) {
      // výchozí zapnuto
    }
    // Termín příští kontroly — offline fallback z UserSettings; níže přepíše
    // backend (SSOT), pokud je profil dostupný.
    var nextAppointmentAt = await _settings.getNextAppointmentAt();
    // ⭐ B9: korekční cíl z profilu (`target_postmeal`); `null` = záložní
    // střed rozmezí (viz `korekcniCilProUpozorneni`).
    double? korekcniCilProfil;
    try {
      final profile = await _profileRepo.getProfile();
      if (profile != null) {
        korekcniCilProfil = (profile['target_postmeal'] as num?)?.toDouble();
        final backendLow = (profile['target_low'] as num?)?.toDouble();
        final backendHigh = (profile['target_high'] as num?)?.toDouble();
        if (backendLow != null) {
          targetLow = backendLow;
          await _settings.setGlucoseTargetLow(backendLow);
        }
        if (backendHigh != null) {
          targetHigh = backendHigh;
          await _settings.setGlucoseTargetHigh(backendHigh);
        }
        // Termín příští kontroly — backend je SSOT (jako cíle glykémie).
        // ISO 8601 aware string → toLocal(); null v profilu = žádný termín
        // (vyčistí mirror i skryje kartu).
        final apptRaw = profile['next_appointment_at'] as String?;
        final parsedAppt = apptRaw != null ? DateTime.tryParse(apptRaw) : null;
        nextAppointmentAt = parsedAppt?.toLocal();
        await _settings.setNextAppointmentAt(nextAppointmentAt);
        // Udrž připomínky (−14 d / −2 d) v souladu s backendem i po změně
        // termínu na jiném zařízení (idempotentní; enqueue nahradí dle ID).
        unawaited(AppointmentReminderService().checkAndReschedule());
      }
    } catch (_) {
      // Offline — use SecureStorage values
    }

    emit(
      state.copyWith(
        status: DashboardStatus.loaded,
        currentGlucose: current,
        // AUDIT-FIX 2026-07 (3.6): zóna (barva) aktuální hodnoty respektuje
        // pacientský cíl — stejný zdroj jako TIR (profil/nastavení výše).
        zone: current != null
            ? MockCgmService.getZone(
                current.value,
                targetLow: targetLow,
                targetHigh: targetHigh,
              )
            : GlucoseZone.inRange,
        isOnline: _connectivityService.isOnline,
        isSyncing: _syncService.isSyncing,
        isMockMode: false,
        isDataStale: _isDataStale(current),
        cgmSource: cgmSource,
        cgmDiscrepancy: selection.discrepancy,
        clearCgmDiscrepancy: selection.discrepancy == null,
        cgmPreferenceFellBack: selection.fellBack,
        cgmPreferenceFellBackFrom: selection.fellBackFromLabel,
        hasLluConnection: hasLlu,
        hasAnyData: hasData,
        targetLow: targetLow,
        targetHigh: targetHigh,
        cgmSmoothingEnabled: cgmSmoothing,
        nextAppointmentAt: nextAppointmentAt,
        korekcniCilProfil: korekcniCilProfil,
        selectedHours: savedHours,
        // O-02: inicializuj stav syncu z posledního známého výsledku.
        syncPartialFailure: _syncService.lastOutcome != null &&
            !_syncService.lastOutcome!.fullSuccess,
        syncFailedDomainCount: _syncService.lastOutcome?.failedCount ?? 0,
        syncBlockedCount: _syncService.lastOutcome?.blockedCount ?? 0,
      ),
    );

    // Subscribe to LLU glucose stream (new live readings).
    _lluGlucoseSub = _lluService.glucoseStream.listen((reading) {
      add(DashboardCgmUpdated(reading));
    });

    // Subscribe to DB glucose readings stream (for chart from DB).
    // M131: Use savedHours (loaded from settings) for initial subscription.
    _dbReadingsSub = _glucoseDao.watchLastHours(savedHours).listen((rows) {
      add(DashboardDbReadingsUpdated(rows));
    });

    // Subscribe to meal events.
    // AUDIT-FIX 2026-06: limit 5 byl málo — na 24h grafu pak chyběly svislé
    // čáry jídla (5 posledních jídel mohlo být celé mimo okno). 50 pokryje
    // i 24h okno; graf si je stejně filtruje podle cutoffu.
    _mealsSub = _mealEventRepo.watchRecent(limit: 50).listen((meals) {
      add(DashboardMealsUpdated(meals));
    });

    // Subscribe to sync status.
    _syncingSub = _syncService.syncingStream.listen((syncing) {
      add(DashboardSyncStatusChanged(syncing));
    });

    // O-02: Subscribe to aggregated sync outcome (partial-failure signal).
    _syncOutcomeSub = _syncService.outcomeStream.listen((outcome) {
      add(DashboardSyncOutcomeChanged(
        partialFailure: !outcome.fullSuccess,
        failedDomainCount: outcome.failedCount,
        blockedCount: outcome.blockedCount,
      ),);
    });

    // Subscribe to connectivity.
    _connectivitySub =
        _connectivityService.onConnectivityChanged.listen((online) {
      add(DashboardConnectivityChanged(online));
    });

    // M119: Subscribe to insulin doses for IOB calculation.
    // ⭐ B7 / A8: okno = max(DIA) aktivních parametrů ([IobCalculator.oknoMin]);
    // po změně parametrů (načtení ze serveru, uložení, přepnutí účtu) se
    // odběr obnoví a IOB přepočítá ([_onIobParametryZmena]).
    _prihlasOdberIob();
    IobCalculator.zmenaParametru
      ..removeListener(_onIobParametryZmena) // pojistka proti 2× Started
      ..addListener(_onIobParametryZmena);

    // M130: Subscribe to recent doses for chart markers (last 24h).
    // AUD8-M5-007: uložit subscription (dřív JEDINÁ neuložená → přežila close()
    // → bloc nešel GC + add() na zavřeném blocu = StateError po logout/login).
    _dosesSub = _insulinDao.watchRecent(limit: 30).listen((doses) {
      add(DashboardDosesUpdated(doses));
    });

    // M139: Load HR timeline from Health Connect (fire-and-forget).
    _loadHRTimeline();

    // 🔌 ZK-6 (27. 10. 2026, schváleno majitelem): fronta Syai → DB HNED při
    // načtení Přehledu (dřív až první 5min sync) ⇒ karta i kalkulačka mají
    // nejnovější hodnotu. Nehází; vypnuté Syai = okamžitý návrat.
    unawaited(
      SyaiDoDb.preved(dao: _glucoseDao)
          .catchError((_) => const SyaiDoDbVysledek(chyba: 'syai')),
    );

    // M119: Periodic IOB refresh every 5 minutes (IOB decays over time
    // even without new doses, so we need to recalculate periodically).
    _iobRefreshTimer = Timer.periodic(const Duration(minutes: 5), (_) async {
      final doses = await _insulinDao.getRecentForIob(); // A8: okno max DIA
      if (isClosed) return;
      add(_iobUdalost(doses));
    });

    // M142: Fetch Garmin CIQ data from backend (initial + every 5 min).
    add(DashboardGarminCIQRefreshRequested());
    _garminCIQTimer = Timer.periodic(const Duration(minutes: 5), (_) {
      add(DashboardGarminCIQRefreshRequested());
    });

    // AUD7-016: přepočet stáří AKTUÁLNÍ CGM hodnoty (isDataStale) každou
    // minutu. Bez časovače by hodnota, která zestárla bez nového CGM čtení
    // ani syncu, zůstala vizuálně „čerstvá" (stale indikátor u hodnoty by
    // nikdy nenaskočil). 1 min = dost jemné vůči 15min prahu.
    _staleTimer = Timer.periodic(const Duration(minutes: 1), (_) {
      add(DashboardStalenessTick());
      // 2026-07-29: spolu se stárnutím kontroluj i „živý CGM zdroj odpojen".
      add(DashboardCgmSourceCheckRequested());
      // M34 (V4-D): změna priority v Nastavení za běhu appky.
      unawaited(_checkCgmPreferenceChanged());
      // 🔌 ZK-6: podnět Syai v popředí — nová hodnota ve frontě ⇒ do DB do
      // ~1 min (jen `stat` souboru, když se nic nezměnilo). Nehází.
      unawaited(
        SyaiDoDb.podnetPopredi(dao: _glucoseDao)
            .catchError((_) => false),
      );
    });
    // Hned po otevření (ne až za minutu).
    add(DashboardCgmSourceCheckRequested());

    // 2026-07 FIX: periodický foreground server sync → graf se aktualizuje SÁM
    // i bez ručního tlačítka. Dexcom (server-pull) nemá v popředí jiný zápis do
    // lokální DB, na které visí graf, takže bez tohohle ožil jen po ručním
    // syncu. Jen v popředí (T1.5 vzor: ruší se v _onForegroundPaused, obnovuje
    // v _onForegroundResumed). Debounce v _maybeServerSync chrání server.
    _serverSyncTimer = Timer.periodic(const Duration(minutes: 5), (_) {
      _maybeServerSync();
    });
  }

  /// 2026-07-29: zjisti, jestli je TELEFONNÍ (živý) CGM zdroj odpojený, i když
  /// data tečou (ze serveru). Tenhle stav byl dřív ÚPLNĚ neviditelný: server
  /// dodával čerstvá data (<15 min), takže se nespustil ani „stará data" banner,
  /// a uživatel nevěděl, že mu chybí živý zdroj + real-time alarmy v popředí.
  /// Vrací text varování, nebo null když je vše OK. Nikdy nehází.
  Future<String?> _detectCgmSourceWarning() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      // 🔌 ZK-7 (27. 10. 2026): zrcátko „Dexcom přihlášený v telefonu" pro
      // pozadí (trezor nevidí) — aby u zapnutého Syai umělo samo zapsat
      // „žádný živý zdroj" (notifikace id 41 v noci). Vlastní try: ⛔ smí
      // shodit detekci. Zapisuje se jen ZMĚNA.
      try {
        final dex = await _settings.isDexcomConnected();
        if (prefs.getBool(PrefKeys.cgmDexcomLiveMirror) != dex) {
          await prefs.setBool(PrefKeys.cgmDexcomLiveMirror, dex);
        }
      } catch (_) {}
      // (a) Secure storage byla resetována (nový telefon / korupce) → přihlášení
      // k CGM je pryč. Přežívá v SharedPreferences právě pro tenhle případ.
      if (prefs.getInt(PrefKeys.secureStorageResetAt) != null) {
        return 'Zabezpečené úložiště bylo resetováno — přihlaste se znovu '
            'k senzoru (Menu → Senzor)';
      }
      // ⭐ (a2) AUTH-NIGHT (2026-08-30): background smyčka nemá použitelný
      // backend token. Pro uživatele bez Libre creds (jen Dexcom) je
      // `GET /glucose/readings/` JEDINÝM zdrojem nočních alarmů — bez tokenu
      // se smyčka otočila naprázdno a NEVYHODNOTILA ANI JEDEN práh. Žádná
      // z ostatních kontrol tenhle stav nezachytí (senzor je „přihlášený",
      // data na serveru jsou, jen si k nim telefon nesáhne). Přednost před
      // (b)/(c): je to přísně horší stav.
      if (prefs.getInt(PrefKeys.bgBackendTokenUnavailableAt) != null) {
        return prefs.getString(PrefKeys.bgBackendTokenFaultCode) ==
                'secure_storage_unreadable'
            ? kVarovaniPrihlaseniNecitelne
            : kVarovaniNeprihlasenoKServeru;
      }
      // (b) Auto-login k Dexcomu selhal (dřív tichý no-op v injection.dart).
      if (prefs.getInt(PrefKeys.dexcomLoginFailedAt) != null) {
        return 'Dexcom není přihlášen na tomto telefonu — data jdou jen ze '
            'serveru (zpoždění). Přihlaste se: Menu → Senzor';
      }
      // (c) 2026-07-30 KLÍČOVÁ OPRAVA (smoke test majitele 30. 7.):
      // Podmínky (a)+(b) jsou příznaky SELHÁNÍ — vzniknou jen když přihlášení
      // existovalo a rozbilo se. Při čerstvé instalaci / novém telefonu žádné
      // creds nejsou, auto-login se ani nezkusí → žádný příznak → banner se
      // NIKDY neukázal. Přesně ten stav majitel testoval (Libre i Dexcom
      // „nepřipojeno") a pojistka mlčela.
      //
      // Proto POZITIVNÍ kontrola invariantu:
      //     „MINIMÁLNĚ JEDEN CGM ZDROJ MUSÍ BÝT VŽDY ŽIVÝ."
      // Vyhodnocuje ho CgmSourceRegistry — jediné místo, kam se přidává nový
      // CGM zdroj. Díky tomu pojistka pokryje i budoucí zdroje (Juggluco,
      // přímé BLE…) automaticky a nemůže se rozejít s obrazovkou Senzory.
      // Nezávisí na `sensor_type` — dřív se hlídal jen `== 'dexcom'`, takže
      // uživatel s Libre nedostal nic.
      final liveSources = await CgmSourceRegistry.liveSourceLabels(
        settings: _settings,
        prefs: prefs,
      );

      if (liveSources.isEmpty) {
        // Zrcátko pro background isolát (ten do secure storage nevidí) →
        // rozjede i NOTIFIKACI, ne jen banner.
        // 🔌 R-1 (29. 10. 2026): zapsat jen PRVNÍ čas (jako pozadí, ZK-7)
        // — id 41 se ukáže, až příznak trvá ≥ 10 min; přepisování každým
        // obnovením Přehledu by ho věčně omlazovalo.
        if (prefs.getInt(PrefKeys.cgmNoLiveSourceAt) == null) {
          await prefs.setInt(
            PrefKeys.cgmNoLiveSourceAt,
            DateTime.now().millisecondsSinceEpoch,
          );
        }
        // 🔌 Vlna Syai (S1, 27. 10. 2026, DK11): zapnuté Syai, které mlčí,
        // je PŘESNÝ důvod „žádného živého zdroje" ⇒ říct to konkrétně (co
        // zkontrolovat v aplikaci Syai), ne obecné „přihlaste se".
        // ⭐ U12 / B2 (zkušebna U11): „alarmy nefungují" JEN když nechodí
        // žádné hodnoty. Hodnoty ze serveru (DB Přehledu nebo poslední
        // měření, které šlo do alarmů) ⇒ pravdivý, žlutý text.
        final posledni = novejsiMereniMs(
          state.currentGlucose?.timestamp.millisecondsSinceEpoch,
          prefs.getInt(BackgroundCgmService.prefLastReadingTsKey),
        );
        final nedavnaData = maNedavnaCgmData(
          posledniMereniMs: posledni,
          ted: DateTime.now(),
        );
        // D-6 (27. 10. 2026): i u Syai se zohlední, že hodnoty CHODÍ
        // (např. ze serveru) ⇒ informativní žlutá věta, ⛔ poplašná červená.
        // 🔌 MD-1 (29. 10. 2026, DK11): jen hodnoty z JINÉHO zdroje než
        // Syai, čerstvé v kadenci CGM (⛔ 30 min ani hodnota Syai samotná).
        final jineNezSyai = jineHodnotyNezSyaiChodi(
          posledniMereniMs: posledni,
          syaiPosledniMs: prefs.getInt(SyaiKlice.prefPosledniHodnotaTs),
          ted: DateTime.now(),
        );
        final syaiText = textSyaiNedodava(
          SyaiNastaveni.stav(prefs, DateTime.now()),
          jineHodnotyChodi: jineNezSyai,
        );
        if (syaiText != null) return syaiText;
        // 🌐 Z6: jazyk aplikace (bez kontextu), jinak čeština.
        final l10nZ6 = l10nBezKontextu();
        final known = spojZdrojeDoVety(
          CgmSourceRegistry.allLabels(
            settings: _settings,
            prefs: prefs,
          ),
          l10n: l10nZ6,
        );
        return textPruhuBezSenzoru(
          zdroje: known,
          nedavnaData: nedavnaData,
          l10n: l10nZ6,
        );
      }
      // Aspoň jeden zdroj žije → zrcátko zruš (jinak by notifikace strašila).
      await prefs.remove(PrefKeys.cgmNoLiveSourceAt);

      // ── (c2) 2026-08-30: BĚŽÍ VŮBEC SBĚR NA POZADÍ? ────────────────────────
      //
      // Body (a)–(c) hlídají „je zdroj PŘIHLÁŠENÝ". Přihlášený Dexcom ale
      // nezaručuje vůbec nic: když OS zabije foreground službu (nebo ji uspí),
      // appka data nesbírá a alarmy nevyhodnocuje — a přesto všechny hlídky
      // výše mlčí. Přesně to hlásil majitel 8/2026 („nechodí notifikace, a jak
      // apku zapnu, dorazí se zpožděním").
      //
      // Pozitivní kontrola STAVU: kdy naposledy doběhl cyklus SLUŽBY nebo
      // WorkManager pojistky. Značka POPŘEDÍ (`lastCycleFgAt`) se ZÁMĚRNĚ
      // ignoruje — tu si otevřená appka obnoví sama a zamaskovala by přesně
      // ten stav, který hledáme.
      //
      // `null` (ještě nikdy neběželo — čerstvě zapnuto) NEhlásíme; hlásí se jen
      // prokazatelné ticho. Notifikační protějšek = `BackgroundMonitorWatchdog`.
      if (BackgroundCgmService.isMonitoringOn(prefs)) {
        final health = await BackgroundCgmService.getHealthSnapshot();
        final lastBg = [health.lastCycleFgsAt, health.lastCycleWmAt]
            .whereType<DateTime>()
            .fold<DateTime?>(
              null,
              (acc, t) => acc == null || t.isAfter(acc) ? t : acc,
            );
        if (lastBg != null &&
            DateTime.now().difference(lastBg) >
                BackgroundMonitorWatchdog.timeout) {
          return 'Sledování na pozadí neběželo už ${_agoShort(lastBg)} — alarmy '
              '(včetně nočního hypo) se nevyhodnocovaly. Zkontrolujte '
              'Nastavení → Monitoring na pozadí a vypnutí optimalizace baterie';
        }
      }

      // ── (c3) Můžou alarmy vůbec dorazit? ───────────────────────────────────
      // Oprávnění notifikací se kontrolovalo JEN ve wizardu; Android ho ale umí
      // odebrat i později. Bez něj se vyhodnocený hypo alarm zobrazí — nikomu.
      // Vlastní try/catch: chybějící plugin (unit testy) nesmí shodit celou
      // detekci a tím umlčet i varování výše.
      try {
        if (!await BackgroundCgmService.isNotificationPermissionGranted()) {
          return 'Aplikace nemá povolené notifikace — žádný alarm (ani hypo) '
              'se nezobrazí. Povolte je v nastavení telefonu';
        }
      } catch (_) {
        // Nezjistitelné → nestraš (fail-open k tichu jen u TÉHLE kontroly).
      }

      // (d) Nakonfigurovaný Dexcom, ale telefon není připojený, přesto tečou
      // dexcom_share data → jede jen serverová (pomalejší) cesta.
      // D-6 (27. 10. 2026): (d) PŘED Syai — dřív ho varování Syai zakrylo.
      final sensorType = await _settings.getSensorType();
      final dexConnected = await _settings.isDexcomConnected();
      if (sensorType == 'dexcom' && !dexConnected) {
        return 'Dexcom není přihlášen na tomto telefonu — data jdou jen ze '
            'serveru (zpoždění). Přihlaste se: Menu → Senzor';
      }

      // ── (c4) 🔌 Vlna Syai (S1, 27. 10. 2026) ───────────────────────────────
      // Zapnuté Syai mlčí, i když jiný zdroj žije (jinak by to (c) neřeklo)
      // — DK11: uživatel Syai zapnul, musí vědět, že z něj nic nechodí.
      // D-6: hodnoty z jiného zdroje prokazatelně CHODÍ ⇒ alarmy z nich
      // běží ⇒ informativní (žlutá) věta; jinak dnešní (červená).
      // 🔌 MD-1 (29. 10. 2026): jen čerstvé hodnoty z JINÉHO zdroje.
      final syaiMlci = textSyaiNedodava(
        SyaiNastaveni.stav(prefs, DateTime.now()),
        jineHodnotyChodi: jineHodnotyNezSyaiChodi(
          posledniMereniMs: novejsiMereniMs(
            state.currentGlucose?.timestamp.millisecondsSinceEpoch,
            prefs.getInt(BackgroundCgmService.prefLastReadingTsKey),
          ),
          syaiPosledniMs: prefs.getInt(SyaiKlice.prefPosledniHodnotaTs),
          ted: DateTime.now(),
        ),
      );
      if (syaiMlci != null) return syaiMlci;
      // Ověření odesílatele = JEN VAROVÁNÍ (rozhodnutí majitele 25. 10.):
      // hodnoty se berou dál, pruh jen řekne „prověřte to prosím" (D-6:
      // žlutě — `jeSyaiPruhInformativni`).
      if (SyaiVarovaniStav.svitiVarovani(prefs)) {
        return kSyaiVarovaniOdesilatel;
      }
      return null;
    } catch (e) {
      debugPrint('[Dashboard] detekce CGM zdroje selhala: $e');
      return null; // fail-open: nestraš uživatele kvůli chybě čtení
    }
  }

  /// „před 3 h" / „před 40 min" do textu varování (bez sekund a dnů navíc).
  static String _agoShort(DateTime t) {
    final d = DateTime.now().difference(t);
    if (d.inHours >= 24) return '${d.inDays} d';
    if (d.inHours >= 1) return '${d.inHours} h';
    return '${d.inMinutes} min';
  }

  /// 2026-07 FIX (Dexcom graf se sám neaktualizoval): dashboard graf žije z
  /// Drift `watch` streamu nad lokální DB → ožije jen po FOREGROUND zápisu do
  /// DB. Pro Dexcom/server-pull je jediný takový zápis `SyncService.sync()`
  /// (pull ze serveru → Drift → graf). Voláme ho proto i při návratu z pozadí a
  /// periodicky v popředí (ne jen z ručního tlačítka a mountu). Debounce 20 s
  /// (dle lastSyncAttempt) + vlastní mutex/offline guard v sync() = server se
  /// nepřetíží. Alarmy/Libre/baterie beze změny.
  void _maybeServerSync() {
    final lastAttempt = _syncService.lastSyncAttempt;
    final fresh = lastAttempt != null &&
        DateTime.now().toUtc().difference(lastAttempt) <
            const Duration(seconds: 20);
    if (!fresh) {
      unawaited(
        _syncService
            .sync()
            .catchError((_) => const SyncResult(error: 'sync-failed')),
      );
      // 🔌 Vlna Syai (fáze 2, 27. 10. 2026): fronta Syai → Drift (graf /
      // Přehled i bez serveru). Souběžně se syncem (⛔ zdržet ho); nové
      // řádky jsou `pending` a odejdou příštím syncem (server dedupuje
      // `syai_{epoch_s}` s kopií z pozadí). Nehází; vypnuté Syai = návrat.
      unawaited(
        SyaiDoDb.preved(dao: _glucoseDao)
            .catchError((_) => const SyaiDoDbVysledek(chyba: 'syai')),
      );
    }
  }

  void _onCgmUpdated(
    DashboardCgmUpdated event,
    Emitter<DashboardState> emit,
  ) {
    // ⚠️ 2026-08-25: tenhle stream je ŽIVÝ PUSH JEN Z LIBRE (LibreLinkUp).
    // Dřív bezpodmínečně přepsal zobrazenou hodnotu A nastavil
    // `cgmSource: 'libre_api'` natvrdo — takže i čerstvější DEXCOM hodnota se
    // po nejbližším LLU pushi přeznačila na „Libre". To byl jeden ze zdrojů
    // té „pily" v zobrazené glykémii.
    //
    // Nově: když uživatel preferuje JINÝ zdroj a ten dodává čerstvá data,
    // Libre push zobrazenou hodnotu NEPŘEPÍŠE. Data se stejně ukládají do DB,
    // takže se o ně nepřijde — a `_onDbReadingsUpdated` (jediný resolver)
    // hodnotu dorovná. V režimu „nejnovější" je chování beze změny.
    if (!_cgmPreference.isLatest &&
        _cgmPreference.preferredId != 'libre_linkup') {
      final preferred = _latestFor(_cgmPreference.preferredId);
      if (preferred != null &&
          DateTime.now().difference(preferred.timestamp) <=
              kCgmPreferredStaleAfter) {
        return; // preferovaný zdroj je živý → nech zobrazenou hodnotu být
      }
    }
    emit(
      state.copyWith(
        currentGlucose: event.reading,
        // AUDIT-FIX 2026-07 (3.6): zóna dle pacientského cíle (jako TIR).
        zone: MockCgmService.getZone(
          event.reading.value,
          targetLow: state.targetLow,
          targetHigh: state.targetHigh,
        ),
        isDataStale: false,
        hasAnyData: true,
        cgmSource: 'libre_api',
      ),
    );
  }

  /// Nejnovější čtení daného zdroje z poslední dávky DB řádků (viz
  /// [_perSourceLatest]). `null` = zdroj v okně nic neposlal.
  /// `CgmSourceReading.source` je od 2026-08-25 přímo ID z registru.
  CgmSourceReading? _latestFor(String? sourceId) {
    if (sourceId == null) return null;
    for (final s in _perSourceLatest) {
      if (s.source == sourceId) return s;
    }
    return null;
  }

  void _onDbReadingsUpdated(
    DashboardDbReadingsUpdated event,
    Emitter<DashboardState> emit,
  ) {
    // Convert DB rows to GlucoseReading for chart/TIR/stats.
    final readings = event.rows
        .map(
          (r) => GlucoseReading(timestamp: r.timestamp, value: r.value),
        )
        .toList();

    // AUDIT-FIX 2026-06: TIR/stats počítat pro VYBRANÉ okno (3/12/24 h), ne
    // natvrdo 24 h — jinak ukazatel „čas v rozmezí" neodpovídal zobrazenému
    // grafu (tvrdil „trvale v normě"). + použít uživatelské prahy z profilu.
    final windowCutoff =
        DateTime.now().subtract(Duration(hours: state.selectedHours));
    final windowReadings =
        readings.where((r) => r.timestamp.isAfter(windowCutoff)).toList();

    // #188 (2026-07): duální CGM — spočti nejnovější čtení per rodina zdroje
    // (Libre / Dexcom) z aktuálních řádků a jejich ČERSTVOU podmnožinu (≤15 min).
    // Dashboard ukáže dva readouty jen když jsou čerstvé ≥2 rodiny.
    _perSourceLatest = _computePerSourceLatest(event.rows);
    final freshSources = _freshFrom(_perSourceLatest);

    // 2026-08-25: „aktuální glykémie" přes JEDINÝ resolver, který respektuje
    // prioritu zdroje. Dřív tu bylo `readings.last` (nejnovější napříč zdroji)
    // + `event.rows.last.source` jako popisek — druhá ze tří různých
    // implementací téhož v této třídě, a hlavní zdroj té „pily": při dvou
    // senzorech se zobrazená hodnota střídala podle toho, čí bod dorazil
    // poslední. V režimu „nejnovější" (výchozí) je výsledek IDENTICKÝ s dřívějším.
    final selection = CgmSourceSelector.select(
      _toRowLike(event.rows),
      preference: _cgmPreference,
    );
    GlucoseReading? current;
    if (selection.chosen != null) {
      current = GlucoseReading(
        timestamp: selection.chosen!.timestamp,
        value: selection.chosen!.value,
      );
    } else if (readings.isNotEmpty) {
      // Fallback: v okně nejsou žádná SENZOROVÁ data (jen ruční zadání /
      // neznámý zdroj) → chovej se jako dřív, ať hodnota nezmizí.
      current = readings.last;
    }

    // ⭐ B9 (N2): rychlost pro upozornění při korekci — `trendRateForAlarm`
    // (stejná funkce jako alarmy, ⛔ beze změny alarmové cesty) nad řadou
    // VYBRANÉHO senzoru. Jen zobrazení.
    final rychlost = rychlostProUpozorneniKorekce(
      event.rows,
      zvolenyZdroj: selection.chosen?.rawSource,
    );

    emit(
      state.copyWith(
        chartReadings: readings,
        freshSourceReadings: freshSources,
        rychlostProUpozorneni: rychlost,
        clearRychlostProUpozorneni: rychlost == null,
        tir: MockCgmService.calculateTir(
          windowReadings,
          low: state.targetLow,
          high: state.targetHigh,
        ),
        stats: MockCgmService.calculateStats(windowReadings),
        currentGlucose: current ?? state.currentGlucose,
        // AUDIT-FIX 2026-07 (3.6): zóna dle pacientského cíle (jako TIR).
        zone: current != null
            ? MockCgmService.getZone(
                current.value,
                targetLow: state.targetLow,
                targetHigh: state.targetHigh,
              )
            : state.zone,
        trend: MockCgmService.calculateTrend(readings),
        hasAnyData: readings.isNotEmpty,
        isDataStale: _isDataStale(current ?? state.currentGlucose),
        cgmSource: selection.chosen?.rawSource ??
            (event.rows.isNotEmpty ? event.rows.last.source : state.cgmSource),
        cgmDiscrepancy: selection.discrepancy,
        clearCgmDiscrepancy: selection.discrepancy == null,
        cgmPreferenceFellBack: selection.fellBack,
        cgmPreferenceFellBackFrom: selection.fellBackFromLabel,
      ),
    );
  }

  /// ⭐ B9 (N2, NOC-OTAZKY B10): rychlost CGM pro upozornění při korekci.
  ///
  /// [trendRateForAlarm] (sjednocená „3 proti 3" + pojistka — STEJNÁ funkce
  /// jako alarmy a B12.6/B14.3) nad řadou zdroje [zvolenyZdroj] (rodina
  /// senzoru z registru), od nejnovějšího, nejvýš 40 bodů (jako alarmová
  /// smyčka), bez kalibrací. ⛔ Alarmovou cestu nevolá ani nemění — jen
  /// sdílí čistou funkci. `null` = nevíme (zdroj neznámý / málo bodů).
  @visibleForTesting
  static double? rychlostProUpozorneniKorekce(
    List<GlucoseReadingRow> rows, {
    required String? zvolenyZdroj,
  }) {
    if (zvolenyZdroj == null) return null;
    final rodina = _cgmFamily(zvolenyZdroj);
    final rada = rows
        .where((r) => !r.isCalibration && _cgmFamily(r.source) == rodina)
        .toList()
      ..sort((a, b) => b.timestamp.compareTo(a.timestamp));
    if (rada.length < 2) return null;
    const maxBodu = 40;
    final pocet = rada.length < maxBodu ? rada.length : maxBodu;
    return trendRateForAlarm(
      [for (var i = 0; i < pocet; i++) rada[i].timestamp],
      [for (var i = 0; i < pocet; i++) rada[i].value],
    );
  }

  /// Adaptér Drift řádků na tvar, se kterým pracuje arbitráž. Existuje proto,
  /// aby `cgm_source_priority.dart` nemusel znát Drift — a šel testovat bez DB.
  static List<CgmRowLike> _toRowLike(List<GlucoseReadingRow> rows) => rows
      .map((r) => CgmRowLike(
            source: r.source,
            value: r.value,
            timestamp: r.timestamp,
            isCalibration: r.isCalibration,
          ),)
      .toList();

  /// #188: seskup DB řádky do jednoho „nejnovějšího čtení" per CGM rodina
  /// (Libre / Dexcom) + spočti jejich trend z jejich vlastních čtení. Vstup je
  /// vzestupně dle času ([GlucoseReadingDao.watchLastHours]), takže poslední
  /// prvek každé rodiny je nejnovější a [MockCgmService.calculateTrend] dostane
  /// vzestupnou řadu. Řadí Libre → Dexcom → ostatní pro klidné, stabilní UI.
  List<CgmSourceReading> _computePerSourceLatest(
    List<GlucoseReadingRow> rows,
  ) {
    final byFamily = <String, List<GlucoseReading>>{};
    final latestRow = <String, GlucoseReadingRow>{};
    for (final r in rows) {
      final family = _cgmFamily(r.source);
      if (family.isEmpty) continue;
      (byFamily[family] ??= <GlucoseReading>[])
          .add(GlucoseReading(timestamp: r.timestamp, value: r.value));
      final cur = latestRow[family];
      if (cur == null || r.timestamp.isAfter(cur.timestamp)) {
        latestRow[family] = r;
      }
    }

    final out = <CgmSourceReading>[];
    latestRow.forEach((family, row) {
      out.add(CgmSourceReading(
        source: family,
        value: row.value,
        timestamp: row.timestamp,
        trend: MockCgmService.calculateTrend(byFamily[family]!),
      ),);
    });
    out.sort((a, b) => _familyOrder(a.source).compareTo(_familyOrder(b.source)));
    return out;
  }

  /// #188: ponech jen ČERSTVÉ zdroje (stejný 15min práh jako [_isDataStale]) —
  /// duální UI se ukáže jen pro zdroje, které fakt právě teď chodí.
  List<CgmSourceReading> _freshFrom(List<CgmSourceReading> all) {
    final now = DateTime.now();
    return all
        .where((s) => now.difference(s.timestamp).inMinutes <= 15)
        .toList();
  }

  /// #188: normalizace surového `source` na rodinu čidla. Sloučí všechny Libre
  /// cesty (libre_api / ble / nfc / juggluco_bridge) do jedné, takže duál
  /// naskočí jen při DVOU různých čidlech (Libre vs Dexcom), ne mezi dvěma
  /// Libre režimy. Neznámý zdroj = vlastní rodina (bezpečný fallback).
  ///
  /// 2026-08-25: mapování už NENÍ natvrdo tady — bere se z registru
  /// `CgmSourceRegistry` a vrací přímo jeho ID (`'libre_linkup'` /
  /// `'dexcom_share'`). Díky tomu je to STEJNÝ klíč, jaký používá priorita
  /// zdroje, a nový senzor stačí přidat do registru.
  static String _cgmFamily(String source) =>
      CgmSourceRegistry.forSourceValue(source)?.id ?? source;

  /// #188: stabilní pořadí rodin v duálním readoutu — dle pořadí v registru.
  static int _familyOrder(String family) {
    final i = CgmSourceRegistry.catalog.indexWhere((d) => d.id == family);
    return i < 0 ? CgmSourceRegistry.catalog.length : i;
  }

  /// #188: shodná ČERSTVÁ množina zdrojů? (levné porovnání pro staleness tick —
  /// emituj jen při reálné změně duálního zobrazení, ne každou minutu).
  static bool _sameFreshSet(
    List<CgmSourceReading> a,
    List<CgmSourceReading> b,
  ) {
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i].source != b[i].source ||
          a[i].timestamp != b[i].timestamp ||
          a[i].value != b[i].value) {
        return false;
      }
    }
    return true;
  }

  void _onMealsUpdated(
    DashboardMealsUpdated event,
    Emitter<DashboardState> emit,
  ) {
    final meals = event.meals.cast<MealEventEntity>();
    emit(state.copyWith(recentMeals: meals));
  }

  Future<void> _onSyncStatusChanged(
    DashboardSyncStatusChanged event,
    Emitter<DashboardState> emit,
  ) async {
    emit(state.copyWith(isSyncing: event.isSyncing));
    // 🔴 RUN5-NAL-2 / N4 (31. 10. 2026): sync DOBĚHL ⇒ dorovnej „poslední
    // známou hodnotu" (viz [_dorovnejPosledniZnamouHodnotu]).
    if (!event.isSyncing) {
      await _dorovnejPosledniZnamouHodnotu(emit);
    }
  }

  /// 🔴 RUN5-NAL-2 / N4 (31. 10. 2026): „Poslední hodnota: před 33 dny" po
  /// přihlášení, ačkoli server měl hodnotu z dneška.
  ///
  /// Záložní „poslední známá hodnota" (prázdné okno arbitráže) se dřív četla
  /// JEN JEDNOU v `_onStarted` — a to ve chvíli, kdy první sync po přihlášení
  /// teprve běží (`unawaited`). Plné stažení historie (v2 change-feed) jde od
  /// NEJSTARŠÍCH záznamů ⇒ v DB je zrovna jen začátek historie. Pozdější
  /// novější řádky vidí jen DB stream okna grafu (`watchLastHours`, výchozí
  /// 3 h). Je-li nejnovější hodnota na serveru STARŠÍ než okno grafu
  /// (pauza senzoru, výměna, vypnutý telefon…), Přehled ukazoval stáří
  /// nejstaršího staženého kusu až do restartu appky.
  ///
  /// ⭐ Po každém doběhnutém syncu se proto znovu přečte nejnovější řádek
  /// v telefonu; je-li NOVĚJŠÍ než zobrazený a leží MIMO okno grafu (v okně
  /// rozhoduje [_onDbReadingsUpdated] s prioritou zdroje), nahradí ho.
  /// ⛔ Jen zobrazení Přehledu — alarmy (background služba) ani výpočet
  /// dávky (vlastní dotaz) z tohohle stavu nečtou. Chyba čtení ⇒ beze změny.
  Future<void> _dorovnejPosledniZnamouHodnotu(
    Emitter<DashboardState> emit,
  ) async {
    GlucoseReadingRow? row;
    try {
      row = await _glucoseDao.getLastReading();
    } catch (_) {
      return; // fail-safe: nech zobrazenou hodnotu
    }
    if (row == null || isClosed || emit.isDone) return;
    final zobrazena = state.currentGlucose;
    if (zobrazena != null && !row.timestamp.isAfter(zobrazena.timestamp)) {
      return; // zobrazená je stejná nebo novější
    }
    final oknoGrafu =
        DateTime.now().subtract(Duration(hours: state.selectedHours));
    if (!row.timestamp.isBefore(oknoGrafu)) {
      return; // v okně grafu ⇒ řeší DB stream (priorita zdroje)
    }
    final current = GlucoseReading(timestamp: row.timestamp, value: row.value);
    emit(
      state.copyWith(
        currentGlucose: current,
        zone: MockCgmService.getZone(
          current.value,
          targetLow: state.targetLow,
          targetHigh: state.targetHigh,
        ),
        isDataStale: _isDataStale(current),
        hasAnyData: true,
        cgmSource: row.source,
      ),
    );
  }

  // O-02: promítni agregovaný výsledek syncu do stavu (UI umí varovat).
  void _onSyncOutcomeChanged(
    DashboardSyncOutcomeChanged event,
    Emitter<DashboardState> emit,
  ) {
    emit(state.copyWith(
      syncPartialFailure: event.partialFailure,
      syncFailedDomainCount: event.failedDomainCount,
      syncBlockedCount: event.blockedCount,
    ),);
  }

  void _onConnectivityChanged(
    DashboardConnectivityChanged event,
    Emitter<DashboardState> emit,
  ) {
    emit(state.copyWith(isOnline: event.isOnline));
  }

  Future<void> _onRefreshRequested(
    DashboardRefreshRequested event,
    Emitter<DashboardState> emit,
  ) async {
    // Trigger LLU fetch if connected
    if (_lluService.isLoggedIn && _lluService.isConnected) {
      await _lluService.fetchAndSaveHistory();
    }
  }

  // M99: Re-subscribe to DB stream with new period.
  Future<void> _onPeriodChanged(
    DashboardPeriodChanged event,
    Emitter<DashboardState> emit,
  ) async {
    emit(state.copyWith(selectedHours: event.hours));

    // M131: Save period preference so it persists across restarts.
    await _settings.setDefaultChartRangeHours(event.hours);

    // Cancel existing DB subscription and re-subscribe with new hours.
    await _dbReadingsSub?.cancel();
    _dbReadingsSub = _glucoseDao.watchLastHours(event.hours).listen((rows) {
      add(DashboardDbReadingsUpdated(rows));
    });
  }

  // M119: IOB updated from insulin dose stream or periodic refresh.
  void _onIobUpdated(
    DashboardIobUpdated event,
    Emitter<DashboardState> emit,
  ) {
    emit(
      state.copyWith(
        iob: event.iob,
        iobParametryNenactene: event.parametryNenactene,
      ),
    );
  }

  // M130: Recent doses updated (for chart markers).
  void _onDosesUpdated(
    DashboardDosesUpdated event,
    Emitter<DashboardState> emit,
  ) {
    emit(state.copyWith(recentDoses: event.doses));
  }

  // M139: HR timeline updated from Health Connect.
  void _onHRTimelineUpdated(
    DashboardHRTimelineUpdated event,
    Emitter<DashboardState> emit,
  ) {
    emit(state.copyWith(hrTimeline: event.hrTimeline));
  }

  // M139: Load HR timeline from Health Connect (async, fire-and-forget).
  Future<void> _loadHRTimeline() async {
    try {
      final hcService = HealthConnectService();
      final hasPerms = await hcService.hasPermissions();
      if (!hasPerms) return;

      final data = await hcService.getCachedData();
      if (data != null && data.hrTimeline.isNotEmpty) {
        add(DashboardHRTimelineUpdated(data.hrTimeline));
      } else {
        // Try fresh fetch
        final fresh = await hcService.fetchTodayData();
        if (fresh != null && fresh.hrTimeline.isNotEmpty) {
          add(DashboardHRTimelineUpdated(fresh.hrTimeline));
        }
      }
    } catch (e) {
      // Silently fail — HR chart is optional
    }
  }

  // M133: Reload settings (e.g. after user changes glucose targets).
  Future<void> _onSettingsUpdated(
    DashboardSettingsUpdated event,
    Emitter<DashboardState> emit,
  ) async {
    final targetLow = await _settings.getGlucoseTargetLow();
    final targetHigh = await _settings.getGlucoseTargetHigh();
    final savedHours = await _settings.getDefaultChartRangeHours();
    // C3: přepínač vyhlazování CGM křivky se mohl změnit v Nastavení.
    final cgmSmoothing = await _settings.isCgmSmoothingEnabled();
    // M34 (V4-D, 26. 9. 2026): priorita CGM se mohla změnit v Nastavení →
    // Senzory. Dřív se načítala jen v `_onStarted` ⇒ hlavní obrazovka dál
    // ukazovala starý zdroj až do restartu. Chodí sem i návrat do popředí
    // (`resumed` posílá tuhle událost před `DashboardForegroundResumed`).
    var preferenceChanged = false;
    try {
      preferenceChanged = await _reloadCgmPreference();
    } catch (_) {
      // Fail-safe: nech dosavadní prioritu.
    }
    // ⭐ B9: korekční cíl se mohl změnit v profilu — best-effort (offline
    // nechá poslední známou hodnotu).
    double? korekcniCilProfil;
    var korekcniCilNacten = false;
    try {
      final profile = await _profileRepo
          .getProfile()
          .timeout(const Duration(seconds: 5));
      if (profile != null) {
        korekcniCilProfil = (profile['target_postmeal'] as num?)?.toDouble();
        korekcniCilNacten = true;
      }
    } catch (_) {
      // Offline / chyba ⇒ beze změny.
    }
    final current = state.currentGlucose;
    emit(
      state.copyWith(
        targetLow: targetLow,
        targetHigh: targetHigh,
        korekcniCilProfil: korekcniCilProfil,
        clearKorekcniCilProfil:
            korekcniCilNacten && korekcniCilProfil == null,
        // AUDIT-FIX 2026-07 (3.6): po změně cíle přepočítej i zónu aktuální
        // hodnoty — barva se přizpůsobí hned, ne až s dalším CGM čtením.
        zone: current != null
            ? MockCgmService.getZone(
                current.value,
                targetLow: targetLow,
                targetHigh: targetHigh,
              )
            : state.zone,
        cgmSmoothingEnabled: cgmSmoothing,
        selectedHours: savedHours,
      ),
    );
    if (preferenceChanged) {
      try {
        await _reselectCurrentGlucose(emit);
      } catch (_) {
        // DB nedostupná ⇒ hodnotu dorovná nejbližší `_onDbReadingsUpdated`.
      }
    }
  }

  // M142: Garmin CIQ data updated.
  void _onGarminCIQUpdated(
    DashboardGarminCIQUpdated event,
    Emitter<DashboardState> emit,
  ) {
    emit(state.copyWith(garminCIQ: event.data));
  }

  // M142: Fetch latest Garmin CIQ data from backend.
  Future<void> _onGarminCIQRefresh(
    DashboardGarminCIQRefreshRequested event,
    Emitter<DashboardState> emit,
  ) async {
    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/api/v1/garmin-ciq/latest',
      );
      if (response.data != null) {
        final data = GarminCIQData.fromJson(response.data!);
        emit(state.copyWith(garminCIQ: data));
      }
    } on DioException catch (e) {
      // 404 = no data from watch yet — silently ignore
      if (e.response?.statusCode != 404) {
        debugPrint(
            '[Dashboard] Garmin CIQ fetch error: ${e.response?.statusCode}',);
      }
    } catch (e) {
      debugPrint('[Dashboard] Garmin CIQ error: $e');
    }
  }

  // T1.5 (baterie): appka na pozadí → zruš síťový Garmin poll (data pro zobrazení
  // nemá smysl tahat, když se na dashboard nikdo nedívá; sběr z hodinek jede
  // nezávisle). Hypo alarmy běží v BackgroundCgmService, tohle se jich netýká.
  void _onForegroundPaused(
    DashboardForegroundPaused event,
    Emitter<DashboardState> emit,
  ) {
    _garminCIQTimer?.cancel();
    _garminCIQTimer = null;
    _serverSyncTimer?.cancel();
    _serverSyncTimer = null;
  }

  // T1.5: zpět v popředí → hned obnov Garmin + restartuj 5min poll (jen když neběží).
  void _onForegroundResumed(
    DashboardForegroundResumed event,
    Emitter<DashboardState> emit,
  ) {
    add(DashboardGarminCIQRefreshRequested());
    _garminCIQTimer ??= Timer.periodic(const Duration(minutes: 5), (_) {
      add(DashboardGarminCIQRefreshRequested());
    });
    // 2026-07 FIX: graf hned po návratu z pozadí (Dexcom/server-pull) + obnov
    // periodický foreground sync.
    _maybeServerSync();
    // 2026-07-29: překontroluj i stav živého CGM zdroje (mohl se odhlásit).
    add(DashboardCgmSourceCheckRequested());
    _serverSyncTimer ??= Timer.periodic(const Duration(minutes: 5), (_) {
      _maybeServerSync();
    });
  }

  // AUD7-016: přepočítej stáří aktuální CGM hodnoty (nezávisle na příchodu
  // nových dat — čte se ze stávajícího state.currentGlucose). Emit jen při
  // ZMĚNĚ, ať nevzniká zbytečný rebuild dashboardu každou minutu.
  void _onStalenessTick(
    DashboardStalenessTick event,
    Emitter<DashboardState> emit,
  ) {
    final stale = _isDataStale(state.currentGlucose);
    // #188: duální UI musí „sbalit", když jeden zdroj zestárne bez nového čtení
    // (mezitím se nespustil žádný DB stream) — přefiltruj poslední známé
    // per-source hodnoty na čerstvost. Emit jen při reálné změně (stáří NEBO
    // množiny čerstvých zdrojů), ať dashboard nerebuilduje zbytečně každou minutu.
    final freshSources = _freshFrom(_perSourceLatest);
    final freshChanged =
        !_sameFreshSet(freshSources, state.freshSourceReadings);
    if (stale != state.isDataStale || freshChanged) {
      emit(state.copyWith(
        isDataStale: stale,
        freshSourceReadings: freshSources,
      ),);
    }
  }

  /// 2026-07-29: vyhodnoť varování „telefonní CGM zdroj odpojen" (viz
  /// [_detectCgmSourceWarning]). Emit jen při ZMĚNĚ, ať nerebuilduje zbytečně.
  Future<void> _onCgmSourceCheck(
    DashboardCgmSourceCheckRequested event,
    Emitter<DashboardState> emit,
  ) async {
    final warning = await _detectCgmSourceWarning();
    if (warning == state.cgmSourceWarning) return;
    if (warning == null) {
      emit(state.copyWith(clearCgmSourceWarning: true));
    } else {
      emit(state.copyWith(cgmSourceWarning: warning));
    }
  }

  bool _isDataStale(GlucoseReading? reading) {
    if (reading == null) return true;
    return DateTime.now().difference(reading.timestamp).inMinutes > 15;
  }

  /// ⭐ B7: IOB + příznak „parametry nenačtené ze serveru" (nic potichu).
  DashboardIobUpdated _iobUdalost(List<InsulinDoseRow> doses) =>
      DashboardIobUpdated(
        IobCalculator.calculateIob(doses),
        parametryNenactene: !IobCalculator.parametryNactene,
      );

  /// ⭐ B7 / A8: (znovu) přihlásit odběr dávek s aktuálním oknem IOB.
  void _prihlasOdberIob() {
    unawaited(_insulinIobSub?.cancel());
    _insulinIobSub = _insulinDao.watchRecentForIob().listen((doses) {
      if (isClosed) return;
      add(_iobUdalost(doses));
    });
  }

  /// ⭐ B7: aktivní parametry IOB se změnily ⇒ nové okno + přepočet.
  void _onIobParametryZmena() {
    if (isClosed) return;
    _prihlasOdberIob();
  }

  @override
  Future<void> close() {
    IobCalculator.zmenaParametru.removeListener(_onIobParametryZmena);
    _lluGlucoseSub?.cancel();
    _dbReadingsSub?.cancel();
    _mealsSub?.cancel();
    _syncingSub?.cancel();
    _syncOutcomeSub?.cancel(); // O-02
    _connectivitySub?.cancel();
    _insulinIobSub?.cancel();
    _dosesSub?.cancel(); // AUD8-M5-007
    _iobRefreshTimer?.cancel();
    _garminCIQTimer?.cancel();
    _staleTimer?.cancel(); // AUD7-016
    _serverSyncTimer?.cancel();
    return super.close();
  }
}
