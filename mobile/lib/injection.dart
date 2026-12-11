import 'package:dio/dio.dart';
import 'package:dio_cookie_manager/dio_cookie_manager.dart';
import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:injectable/injectable.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/ai/asistent/asistent_katalogu.dart'; // U5-6
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart'; // U5-3
import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server"
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/drivers/mock_cgm_driver.dart';
import 'package:mobile/core/drivers/mock_nfc_pen_driver.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart'; // F3
import 'package:mobile/core/services/pen_config_sync_service.dart'; // M3-003 Vlna D
import 'package:mobile/core/services/sensor_session_service.dart'; // životnost senzoru
import 'package:mobile/core/services/sensor_reminder_service.dart'; // životnost senzoru
import 'package:mobile/core/services/app_event_logger.dart'; // F4
import 'package:mobile/core/services/auth_state_notifier.dart';
import 'package:mobile/core/services/cgm_start_po_prihlaseni.dart'; // VINT-01 R1
import 'package:mobile/core/services/crash_reporter.dart'; // O-03
import 'package:mobile/core/services/diagnostics_service.dart';
import 'package:mobile/core/services/error_telemetry.dart'; // diagnostika chyb 2026-08
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/meal_photo_upload_service.dart';
import 'package:mobile/core/services/meal_restore_decision_service.dart'; // 2026-09-23
import 'package:mobile/core/services/meal_catalog_photo_sync_service.dart'; // 2026-09-23
import 'package:mobile/core/services/notification_service.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/post_meal_check_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart'; // katalog léčby hypo
import 'package:mobile/core/services/permission_service.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/local/dao/meal_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/local/dao/app_event_log_dao.dart'; // F4
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/remote/data_sources_api_client.dart'; // „Moje zdroje dat"
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/data/remote/garmin_pair_api_client.dart'; // widget v2
import 'package:mobile/data/remote/wearables_api_client.dart'; // /wearables/daily
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/data/remote/proactive_alerts_api_client.dart'; // FB-F
import 'package:mobile/data/local/dao/food_cache_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/remote/profile_api_client.dart'; // M213
import 'package:mobile/data/repositories/profile_repository.dart'; // M213
import 'package:mobile/data/remote/account_api_client.dart'; // U4/D1 účet/identita
import 'package:mobile/data/remote/pen_configs_api_client.dart'; // M3-003 Vlna D
import 'package:mobile/data/remote/rescue_items_api_client.dart'; // katalog léčby hypo
import 'package:mobile/data/remote/sensor_sessions_api_client.dart'; // životnost senzoru
import 'package:mobile/data/remote/supplies_api_client.dart'; // hlídání zásob
import 'package:mobile/data/repositories/supplies_repository.dart'; // hlídání zásob
import 'package:mobile/data/remote/labs_api_client.dart'; // karta pacienta (Fáze B)
import 'package:mobile/data/repositories/labs_repository.dart'; // karta pacienta (Fáze B)
import 'package:mobile/data/remote/consents_api_client.dart'; // Consent (D-01)
import 'package:mobile/data/repositories/consents_repository.dart'; // Consent (D-01)
import 'package:mobile/data/remote/data_subject_api_client.dart'; // D-04 export/výmaz
import 'package:mobile/data/remote/donation_api_client.dart'; // F9 darování dat
import 'package:mobile/data/remote/interceptors/auth_interceptor.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/garmin_token_service.dart';
import 'package:mobile/core/services/health_connect_foreground_sync.dart';
import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';
import 'package:mobile/data/repositories/meal_event_repository_impl.dart';
import 'package:mobile/data/repositories/meal_repository_impl.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/domain/repositories/meal_repository.dart';
import 'package:mobile/injection.config.dart';

final getIt = GetIt.instance;

@InjectableInit()
void _initGenerated() => getIt.init();

/// Async init — must be awaited before runApp.
Future<void> configureDependencies() async {
  _initGenerated();

  // --- Local database ---
  final db = AppDatabase();
  getIt.registerSingleton<AppDatabase>(db);

  final mealRepo = MealRepositoryImpl(db: db);
  getIt.registerSingleton<MealRepository>(mealRepo);

  final mealEventRepo = MealEventRepositoryImpl(db: db);
  getIt.registerSingleton<MealEventRepository>(mealEventRepo);

  // Sprint 15 FIX-1: Seed jídla DISABLED.
  // Po každé instalaci APK se do katalogu vkládala dummy jídla (Chléb
  // s máslem, Džus, Ovesná kaše, Dextro Energy...) která uživatel
  // nechce — a 409 handler ze Sprintu 8 sice řeší jejich vzkříšení
  // při reinstallu, ale původní seed je stále tvoří v čistě lokální DB.
  // SeedData class i seedIfEmpty() metoda zůstávají v kódu pro budoucí
  // onboarding flow; jen se neprovolá.
  //
  // if (AppConfig.seedDatabase || AppConfig.isDebugMode) {
  //   await mealRepo.seedIfEmpty();
  // }

  // --- User settings (wizard + settings screen) ---
  final userSettings = UserSettingsService();
  getIt.registerSingleton<UserSettingsService>(userSettings);

  // O-03 (Codex audit 2026-07): crash reporter — respektuje consent přepínač
  // „Hlášení chyb", sanitizuje payload, offline fronta. Registrujeme TÝŽ
  // singleton, jaký používají globální error handlery v main.dart, aby
  // background/sync služby mohly ručně hlásit přes getIt<CrashReporter>().
  getIt.registerSingleton<CrashReporter>(CrashReporter.instance);

  // Diagnostika: log ring-buffer + export. Registrujeme TÝŽ singleton, jaký
  // plní override `debugPrint` v `main.dart` (nastavený JEŠTĚ PŘED DI), ať k
  // němu přes getIt sáhne i diagnostická obrazovka a případné další služby.
  getIt.registerSingleton<DiagnosticsService>(DiagnosticsService.instance);

  // Diagnostická telemetrie chyb (2026-08): TÝŽ singleton, jaký používají
  // globální error handlery v main.dart, Dio interceptor i background isolát
  // (statika je per-isolát, ale stav žije ve SharedPreferences — sdílené).
  // Registrace je jen pro pohodlí (`getIt<ErrorTelemetry>().recordError(...)`);
  // služba na DI NEZÁVISÍ a funguje i bez něj.
  getIt.registerSingleton<ErrorTelemetry>(ErrorTelemetry.instance);

  // P-01 (Codex audit 2026-07): scope aktivního účtu (serverové user_id z JWT).
  // Registrujeme brzy — nahrazuje natvrdo `userId: 1` v lokálních zápisech a
  // slouží wipe-on-switch v AuthRepositoryImpl. `load()` naplní synchronní
  // cache z perzistence, ať `userId` getter funguje hned od startu.
  final accountScope = AccountScope();
  await accountScope.load();
  getIt.registerSingleton<AccountScope>(accountScope);

  // ⭐ Vlna „Tvůj server" (Q2, 27. 10. 2026): adresa serveru + migrace
  // z 1.36 (převezme adresu z buildu, zapíše zrcadlo `bg_backend_url`
  // a klíč účtu `origin|id`; ⛔ odhlášení, ⛔ smazání). MUSÍ běžet PŘED
  // vytvořením Dio a před prvním `_reconcileAccount` (auto-login z
  // přihlašovací obrazovky) — jinak by identita „server|id" neseděla.
  await ServerConfig.nacti();

  // AUDIT-FIX 2026-06 #4: jednorázová migrace starých klíčů notifikačních
  // prahů (alarm_*/alert_*/bgcgm_*) na kanonické PrefKeys.notif* klíče.
  await userSettings.migrateLegacyThresholdKeys();

  // --- App-level locale + theme notifier ---
  final appSettingsNotifier =
      AppSettingsNotifier(settingsService: userSettings);
  await appSettingsNotifier.load();
  getIt.registerSingleton<AppSettingsNotifier>(appSettingsNotifier);

  // --- Auth ---
  final authStorage = AuthStorage();
  getIt.registerSingleton<AuthStorage>(authStorage);

  // AUDIT-FIX 2026-06 #5: globální auth-state signál pro GoRouter
  // (refreshListenable v app_router.dart). Seed z přítomnosti tokenu.
  final authStateNotifier = AuthStateNotifier();
  getIt.registerSingleton<AuthStateNotifier>(authStateNotifier);
  authStateNotifier
      .setAuthenticated(await authStorage.getAccessToken() != null);

  // AuthApi needs Dio, but Dio needs AuthInterceptor,
  // and AuthInterceptor needs AuthApi for refresh.
  // Break the cycle: create a bare Dio for AuthApi first,
  // then wire the interceptor.

  late final AuthRepositoryImpl authRepo;

  final authInterceptor = AuthInterceptor(
    authStorage: authStorage,
    onRefresh: () async {
      final authApi = getIt<AuthApi>();
      return authApi.refresh();
    },
    onLogout: () async {
      // AUDIT-FIX 2026-06 #5: jen LOKÁLNÍ cleanup (žádný server call).
      // Plný authRepo.logout() volal POST /auth/logout přes totéž Dio
      // s QueuedInterceptorem, ZEVNITŘ jeho onError → request se zařadil
      // za běžící handler → deadlock celé pipeline („appka zamrzne,
      // nejde se ani odhlásit"). forceLogout navíc shodí AuthStateNotifier
      // → router okamžitě přesměruje na /login.
      await authRepo.forceLogout();
    },
  );

  final apiClient = await ApiClient.create(
    authInterceptor: authInterceptor,
  );
  getIt.registerSingleton<ApiClient>(apiClient);

  // AUDIT-FIX 2026-06 #5: AuthApi dostává VLASTNÍ Dio — sdílí cookie jar
  // (refresh_token cookie), ale NEMÁ AuthInterceptor. Refresh volaný
  // zevnitř interceptoru (QueuedInterceptor = jediná fronta pro
  // onRequest/onError) by se jinak zafrontoval za právě běžící onError
  // a nikdy nedoběhl → trvalé zamrznutí všech requestů po prvním 401.
  final authDio = Dio(
    BaseOptions(
      baseUrl: ServerConfig.baseUrlProDio,
      connectTimeout: ApiConstants.connectTimeout,
      receiveTimeout: ApiConstants.receiveTimeout,
      contentType: 'application/json',
    ),
  );
  // ⭐ „Tvůj server": změna adresy přepne i tohle Dio (jedno místo).
  ServerConfig.pripojDio(authDio);
  authDio.interceptors.add(CookieManager(apiClient.cookieJar));

  // 🍪 U9-F1-2 (K-U9-2): jar + zrcadlo ⇒ když jar refresh cookie zahodil
  // (po `max_age` z loginu), obnova pošle zrcadlo ze secure storage.
  final authApi = AuthApi(
    dio: authDio,
    cookieJar: apiClient.cookieJar,
    nactiZrcadloRefreshTokenu: authStorage.getBackgroundRefreshToken,
    // ⭐ N-7: jazyk appky ⇒ `Accept-Language` u přihlášení / registrace.
    jazykAplikace: () => getIt.isRegistered<AppSettingsNotifier>()
        ? getIt<AppSettingsNotifier>().locale.languageCode
        : null,
  );
  getIt.registerSingleton<AuthApi>(authApi);

  authRepo = AuthRepositoryImpl(
    authApi: authApi,
    authStorage: authStorage,
    cookieJar: apiClient.cookieJar,
    authStateNotifier: authStateNotifier, // AUDIT-FIX 2026-06 #5
    // P-01 (Codex audit 2026-07): závislosti pro wipe-on-switch izolaci účtů.
    accountScope: accountScope,
    database: db,
    userSettings: userSettings,
  );
  getIt.registerSingleton<AuthRepository>(authRepo);

  // --- Connectivity ---
  final connectivityService = ConnectivityService();
  await connectivityService.init();
  getIt.registerSingleton<ConnectivityService>(connectivityService);

  // --- Mock CGM ---
  final mockCgmService = MockCgmService();
  getIt.registerSingleton<MockCgmService>(mockCgmService);

  // --- Notification service ---
  final notificationService = NotificationService();
  await notificationService.init();
  getIt.registerSingleton<NotificationService>(notificationService);

  // Sprint 11: Post-meal alert poller. Registered here so the CGM
  // background service, app-resume hooks and settings screen all pull
  // the same singleton. The service is idempotent and self-throttles.
  final postMealCheckService = PostMealCheckService(
    settings: userSettings,
    notifications: notificationService,
    api: apiClient,
  );
  getIt.registerSingleton<PostMealCheckService>(postMealCheckService);

  // --- CGM + Pen DAOs and Drivers (M9+M10) ---
  final glucoseReadingDao = GlucoseReadingDao(db);
  getIt.registerSingleton<GlucoseReadingDao>(glucoseReadingDao);

  // NEW22 (O2, 26. 9. 2026): most Juggluco odstraněn (backlog ⏸️ „Juggluco
  // most — možná někdy"). Historická data se zdrojem `juggluco_bridge` v DB
  // zůstávají (štítek na dashboardu, rodina Libre v `CgmSourceCatalog`).

  final insulinDoseDao = InsulinDoseDao(db);
  getIt.registerSingleton<InsulinDoseDao>(insulinDoseDao);

  // I11: hlídání zbývajícího inzulínu v náplni pera (vše lokální).
  final insulinCartridgeService = InsulinCartridgeService(
    settings: userSettings,
    doseDao: insulinDoseDao,
  );
  getIt.registerSingleton<InsulinCartridgeService>(
    insulinCartridgeService,
  );
  final insulinCartridgeReminder = InsulinCartridgeReminderService(
    settings: userSettings,
    cartridge: insulinCartridgeService,
  );
  getIt.registerSingleton<InsulinCartridgeReminderService>(
    insulinCartridgeReminder,
  );
  // N7: denní připomínka dávky.
  getIt.registerSingleton<InsulinDoseReminderService>(
    InsulinDoseReminderService(),
  );

  // M310a: MealDao for NutritionCard + food DB integration
  final mealDao = db.mealDao;
  getIt.registerSingleton<MealDao>(mealDao);

  // M257: MealEventDao for RecordHistoryPage
  final mealEventDao = db.mealEventDao;
  getIt.registerSingleton<MealEventDao>(mealEventDao);

  // M257b: RescueEventDao for offline-first rescue
  final rescueEventDao = db.rescueEventDao;
  getIt.registerSingleton<RescueEventDao>(rescueEventDao);

  // F4 (logging feature): generic app-event log DAO + logger.
  getIt.registerSingleton<AppEventLogDao>(db.appEventLogDao);
  getIt.registerSingleton<AppEventLogger>(AppEventLogger(db));

  // M295: BloodPressureDao
  final bpDao = db.bloodPressureDao;
  getIt.registerSingleton<BloodPressureDao>(bpDao);

  // PHASE 2: HbA1c + Weight DAOs
  getIt.registerSingleton<Hba1cDao>(db.hba1cDao);
  getIt.registerSingleton<WeightDao>(db.weightDao);

  // M263: Bolus Calculator API client
  final bolusCalcApi = BolusCalculatorApiClient(dio: apiClient.dio);
  getIt.registerSingleton<BolusCalculatorApiClient>(bolusCalcApi);

  // V6-Z (PREDAT V2b-13): `InsulinDoseApiClient.updateLink` (ruční vazba
  // dávka↔jídlo přes PATCH) nikdo nevolal ⇒ klient i registrace smazány.
  // Vazbu dnes nese sync (`sync_service.dart`).

  // M287: Oura Ring API client
  final ouraApi = OuraApiClient(dio: apiClient.dio);
  getIt.registerSingleton<OuraApiClient>(ouraApi);

  // Widget v2 (2026-08): párování hodinek Garmin párovacím kódem
  // (`/garmin-ciq/pair-code`) + správa vydaných device tokenů.
  final garminPairApi = GarminPairApiClient(dio: apiClient.dio);
  getIt.registerSingleton<GarminPairApiClient>(garminPairApi);

  // 2026-08: sjednocené denní metriky z náramků (`/wearables/daily`).
  // Nahrazuje skládání hodnot ze tří zdrojů v UI — server je vrací už
  // rozhodnuté a KAŽDOU SE ZDROJEM.
  final wearablesApi = WearablesApiClient(dio: apiClient.dio);
  getIt.registerSingleton<WearablesApiClient>(wearablesApi);

  // 2026-09: „Moje zdroje dat" (`/data-sources`) — záměr uživatele per
  // wearable (používám / pauza / nepoužívám) + stav ze serveru. ⭐ Seznam
  // zdrojů drží SERVER, ne appka. ⛔ Popisná vrstva — alarmů se netýká.
  final dataSourcesApi = DataSourcesApiClient(dio: apiClient.dio);
  getIt.registerSingleton<DataSourcesApiClient>(dataSourcesApi);

  // FB-F (2026-07): Proactive alerts API client — recovery status pro bolus
  // kalkulačku (FB-F4 informativní banner). Read-only, NIC nemění dávku.
  final proactiveAlertsApi = ProactiveAlertsApiClient(dio: apiClient.dio);
  getIt.registerSingleton<ProactiveAlertsApiClient>(proactiveAlertsApi);

  // M306: Food database API client + cache DAO
  final foodApi = FoodApiClient(dio: apiClient.dio);
  getIt.registerSingleton<FoodApiClient>(foodApi);
  final foodCacheDao = db.foodCacheDao;
  getIt.registerSingleton<FoodCacheDao>(foodCacheDao);

  // --- M88: LibreLinkUp service ---
  final lluService = LibreLinkUpService(glucoseDao: glucoseReadingDao);
  // AUDIT-FIX 2026-06 v2: provider credentials pro auto re-login při 401
  // v polling smyčce (audit §4.4) — čte z secure storage přes UserSettings.
  lluService.credentialsProvider = () async {
    final email = await userSettings.getLluEmail();
    final password = await userSettings.getLluPassword();
    if (email == null || email.isEmpty ||
        password == null || password.isEmpty) {
      return null;
    }
    return (email, password);
  };
  // AUD7-001-residual (audit Codex #7): cleaner pro clearCredentials() — smaže
  // LLU creds ze secure storage při logout/přepnutí účtu (mirror Dexcom
  // credentialsCleaner). Bez toho by injection na příštím startu pollery
  // auto-nastartoval bez ohledu na účet.
  lluService.credentialsCleaner = userSettings.clearLluCredentials;
  // Server push (mirror Dexcom): jedno přihlášení v UI provisní i serverovou
  // 24/7 LLU zálohu. connect()/disconnect() posílají creds přes toto
  // autentizované Dio (JWT interceptor + cookies) — stejné, co dostává
  // DexcomShareService a co používá Sync.
  lluService.serverDio = apiClient.dio;
  getIt.registerSingleton<LibreLinkUpService>(lluService);

  // Auto-login LLU if credentials exist
  final lluEmail = await userSettings.getLluEmail();
  final lluPassword = await userSettings.getLluPassword();
  if (lluEmail != null && lluEmail.isNotEmpty &&
      lluPassword != null && lluPassword.isNotEmpty) {
    // ⭐ VINT-01 (audit 2026-09-27, Q-C1 A) + revize R1 (29. 9.) — 🪤 PAST:
    // samotná generace účtu start ⛔ NEzastaví (obnova session téhož účtu ji
    // smí legitimně zvednout — `account_id_changed`) a samotné „údaje
    // zmizely" taky ne: `UserSettingsService._safeRead` chybu čtení spolkne
    // a vrátí `null` ⇒ vypadá to jako zmizelé údaje. Po každém `await` se
    // proto rozhoduje přes `rozhodnoutStartCgm` (cgm_start_po_prihlaseni.dart):
    //  * zmizely A ZÁROVEŇ se od začátku auto-loginu změnila generace
    //    (odhlášení / přepnutí účtu) ⇒ zahodit přihlášení v paměti i zrcadlo
    //    `bg_llu_*`, které login právě zapsal (⛔ poller pod novým účtem),
    //  * jiné (mezitím ruční připojení) ⇒ nic neměnit, službu vlastní ono,
    //  * cokoli jiného (stejné, `null` / chyba čtení bez změny generace)
    //    ⇒ přesně jako před VINT-01: poller spustit, zrcadlo nechat
    //    (⛔ GlucoBite falešně bez CGM).
    final generaceStartuLlu = AccountScope.currentGeneration;
    Future<RozhodnutiStartuCgm> lluRozhodnuti() async {
      var stav = StavUlozenychUdajuCgm.stejne;
      try {
        stav = stavUlozenychUdajuLlu(
          email: await userSettings.getLluEmail(),
          heslo: await userSettings.getLluPassword(),
          ocekavanyEmail: lluEmail,
          ocekavaneHeslo: lluPassword,
        );
      } catch (_) {
        // Chyba čtení ⇒ „stejné" ⇒ pokračovat (⛔ nezastavit CGM).
      }
      return rozhodnoutStartCgm(
        stav: stav,
        ucetSeZmenil: !AccountScope.isCurrent(generaceStartuLlu),
      );
    }

    // Fire-and-forget login attempt
    lluService.login(lluEmail, lluPassword).then((success) async {
      if (!success) return;
      var rozhodnuti = await lluRozhodnuti();
      if (rozhodnuti == RozhodnutiStartuCgm.zahodit) {
        await lluService.zahoditPoZmizelychUdajich();
        return;
      }
      if (rozhodnuti == RozhodnutiStartuCgm.nechat) return;
      final hasConn = await lluService.fetchConnections();
      rozhodnuti = await lluRozhodnuti();
      if (rozhodnuti == RozhodnutiStartuCgm.zahodit) {
        await lluService.zahoditPoZmizelychUdajich();
        return;
      }
      if (rozhodnuti == RozhodnutiStartuCgm.nechat) return;
      if (hasConn) lluService.syncHistoryIfNeeded();
      // ⭐ P2 (V5-Z1): i když uložený člověk z účtu zmizel, poller běží
      // a každých 5 min ověří, jestli se vrátil (⛔ jiného nepřebere).
      if (lluSpustitPollerPoStartu(
        maSpojeni: hasConn,
        stav: lluService.patientStatus,
      )) {
        lluService.startPolling();
      }
    });
  }

  // --- Dexcom Share service (2026-07) — 2. CGM zdroj VEDLE Libre (paralelně) ---
  // Mirror LLU: real-time polling na telefonu (primární cesta pro alarmy).
  // connect() ZÁROVEŇ pošle creds na server (apiClient.dio = autentizovaný JWT)
  // → serverová 24/7 záloha. Obě cesty sdílí idempotency_key dexcom_{epoch}.
  final dexcomService = DexcomShareService(
    glucoseDao: glucoseReadingDao,
    serverDio: apiClient.dio,
  );
  // Auto re-login při vypršení session (mirror LLU credentialsProvider) — čte
  // z secure storage přes UserSettings, aby service nezávisela na UserSettings.
  dexcomService.credentialsProvider = () async {
    final u = await userSettings.getDexcomUsername();
    final p = await userSettings.getDexcomPassword();
    if (u == null || u.isEmpty || p == null || p.isEmpty) return null;
    final r = await userSettings.getDexcomRegion();
    return (u, p, r);
  };
  // connect()/disconnect() persistují creds přes tyto callbacky (stejná
  // dekapling filozofie jako LLU — service nezná UserSettingsService).
  dexcomService.credentialsSaver = (u, p, r) async {
    await userSettings.setDexcomUsername(u);
    await userSettings.setDexcomPassword(p);
    await userSettings.setDexcomRegion(r);
    await userSettings.setDexcomConnected(true);
  };
  dexcomService.credentialsCleaner = userSettings.clearDexcomCredentials;
  getIt.registerSingleton<DexcomShareService>(dexcomService);

  // Lifecycle start: pokud je Dexcom připojen, rozjeď real-time polling
  // (mirror LLU auto-login on startup). Gated on „dexcom connected" flag.
  final dexcomConnected = await userSettings.isDexcomConnected();
  if (dexcomConnected) {
    final dexUser = await userSettings.getDexcomUsername();
    final dexPass = await userSettings.getDexcomPassword();
    final dexRegion = await userSettings.getDexcomRegion();
    if (dexUser != null && dexUser.isNotEmpty &&
        dexPass != null && dexPass.isNotEmpty) {
      // Fire-and-forget login → polling (server záloha byla provisována už
      // při původním connect(), tady jen rozjedeme telefonní cestu).
      // ⭐ R1: generace se zachytí PŘED přihlášením (viz LLU výš).
      final generaceStartuDex = AccountScope.currentGeneration;
      // ⭐ B8-CGM (nález 1): epocha relace služby zachycená PŘED přihlášením
      // (⛔ ne generace účtu — past R1). Změní ji jen explicitní akce nad
      // relací (přepnutí účtu ⇒ clearCredentials, nové připojení, odpojení).
      final epochaStartuDex = dexcomService.epochaRelace;
      dexcomService.login(dexUser, dexPass, region: dexRegion).then((ok) async {
        // ⭐ B8-CGM: mezitím akce nad relací ⇒ výsledek startovního přihlášení
        // je zastaralý (služba ho zahodila) ⇒ ⛔ poller, ⛔ červený banner
        // „Dexcom není přihlášen" (relace patří té novější akci).
        if (!ok && !dexcomService.epochaPlati(epochaStartuDex)) {
          debugPrint('[Dexcom] startovní přihlášení zahozeno (akce nad '
              'relací) — bez banneru');
          return;
        }
        if (ok) {
          // ⭐ VINT-01 (Q-C1 A) + revize R1 — 🪤 PAST (viz LLU výš): zahodit
          // session v paměti a ⛔ nespouštět poller JEN když údaje zmizely
          // A ZÁROVEŇ se změnila generace účtu (odhlášení / přepnutí během
          // přihlašování). Jiné (mezitím ruční připojení) ⇒ nic neměnit.
          // `false` / `null` z `_safeRead` (i chyba čtení) bez změny
          // generace ⇒ poller spustit jako dřív (⛔ nezastavit CGM).
          var stav = StavUlozenychUdajuCgm.stejne;
          try {
            stav = stavUlozenychUdajuDexcom(
              pripojen: await userSettings.isDexcomConnected(),
              uzivatel: await userSettings.getDexcomUsername(),
              ocekavanyUzivatel: dexUser,
            );
          } catch (_) {
            // Chyba čtení ⇒ „stejné" ⇒ pokračovat (⛔ nezastavit CGM).
          }
          final rozhodnuti = rozhodnoutStartCgm(
            stav: stav,
            ucetSeZmenil: !AccountScope.isCurrent(generaceStartuDex),
          );
          if (rozhodnuti == RozhodnutiStartuCgm.zahodit) {
            dexcomService.zahoditRelaciVPameti();
            return;
          }
          if (rozhodnuti == RozhodnutiStartuCgm.nechat) return;
          dexcomService.startPolling();
          // Úspěch → zahoď příznak selhání (banner zmizí).
          try {
            final prefs = await SharedPreferences.getInstance();
            await prefs.remove(PrefKeys.dexcomLoginFailedAt);
          } catch (_) {}
        } else {
          // 2026-07-29: DŘÍV TICHÝ NO-OP → uživatel nevěděl, že telefonní
          // (živá) Dexcom cesta je mrtvá; server data dál dodával, takže se
          // ani nespustil „stará data" banner. Teď to zaznamenáme →
          // dashboard ukáže červený banner „Dexcom není přihlášen".
          debugPrint('[Dexcom] auto-login selhal → příznak pro banner');
          try {
            final prefs = await SharedPreferences.getInstance();
            await prefs.setInt(
              PrefKeys.dexcomLoginFailedAt,
              DateTime.now().millisecondsSinceEpoch,
            );
          } catch (_) {}
        }
      });
    }
  }

  final mockCgmDriver = MockCgmDriver(
    cgmService: mockCgmService,
    dao: glucoseReadingDao,
    notificationService: notificationService,
  );
  getIt.registerSingleton<MockCgmDriver>(mockCgmDriver);

  final mockNfcPenDriver = MockNfcPenDriver(dao: insulinDoseDao);
  getIt.registerSingleton<MockNfcPenDriver>(mockNfcPenDriver);

  // --- M12: Real BT/NFC spike drivers ---
  final permissionService = PermissionService();
  getIt.registerSingleton<PermissionService>(permissionService);

  final novoPen6NfcDriver = NovoPen6NfcDriver(
    settingsService: userSettings,
  );
  getIt.registerSingleton<NovoPen6NfcDriver>(novoPen6NfcDriver);

  // --- M144: Garmin CIQ token service ---
  final garminTokenService = GarminTokenService(dio: apiClient.dio);
  getIt.registerSingleton<GarminTokenService>(garminTokenService);

  // --- M135: Health Connect service (replaces Garmin SSO M134) ---
  final healthConnectService = HealthConnectService();
  getIt.registerSingleton<HealthConnectService>(healthConnectService);

  // 2026-09-07: Health Connect se posílal na server JEN z obrazovky Garmin/Zdraví
  // a jen po ručním stažení prstem → na dohledu „Health Connect před 149,8 h".
  // Nově se čte při každém probuzení appky do POPŘEDÍ (brzda uvnitř služby).
  // ⛔ VÝHRADNĚ popředí — nativní vrstva balíčku `health` umí shodit celý proces
  //    a v tom procesu běží monitorování s hypo alarmem.
  getIt.registerSingleton<HealthConnectForegroundSync>(
    HealthConnectForegroundSync(
      fetchDay: healthConnectService.fetchDayData,
      uploadDaily: (data) =>
          healthConnectService.syncDailyToServer(data, apiClient.dio),
      uploadHr: (points) =>
          healthConnectService.syncHRTimelineToServer(points, apiClient.dio),
    ),
  );

  // Foto k jídlu (2026-07): upload lokálních fotek jídel k meal_eventům na
  // server (POST /api/v1/meal-events/{id}/photo). Stejné autentizované Dio
  // jako ostatní API volání (JWT interceptor + cookies). Registrováno PŘED
  // sync enginem — SyncService si ho lazy vytáhne přes getIt při pushi.
  getIt.registerSingleton<MealPhotoUploadService>(
    MealPhotoUploadService(dio: apiClient.dio),
  );

  // 2026-09-23: čekárna „obnovit dřív smazané jídlo?". Sync (pozadí) sem
  // po 409 + is_active=false řádek jen odloží; ptá se katalog jídel (UI).
  // Sdílená instance pro sync i UI — musí vidět tentýž seznam.
  final mealRestore = MealRestoreDecisionService(dio: apiClient.dio, db: db);
  getIt.registerSingleton<MealRestoreDecisionService>(mealRestore);

  // 2026-09-23: fotky POLOŽEK KATALOGU — fronta uploadu (UI ji plní po
  // výběru fotky) + stažení při pullu (sync). Sdílená instance pro sync i UI.
  final catalogPhotos = MealCatalogPhotoSyncService(dio: apiClient.dio);
  getIt.registerSingleton<MealCatalogPhotoSyncService>(catalogPhotos);

  // --- Sync engine ---
  final syncService = SyncService(
    dio: apiClient.dio,
    db: db,
    connectivity: connectivityService,
    settings: userSettings,
    glucoseDao: glucoseReadingDao,
    insulinDao: insulinDoseDao,
    mealRestore: mealRestore,
    catalogPhotos: catalogPhotos,
  );
  syncService.startListening();
  await syncService.loadLastSync();
  getIt.registerSingleton<SyncService>(syncService);

  // M213: Profile — API client + repository
  final profileApiClient = ProfileApiClient(dio: apiClient.dio);
  getIt.registerSingleton<ProfileApiClient>(profileApiClient);
  getIt.registerSingleton<ProfileRepository>(
      ProfileRepository(apiClient: profileApiClient),);

  // U4/D1 (2026-07): Account/identita — /auth/me + změna hesla. Stejné
  // autentizované Dio jako profil (JWT interceptor + cookies).
  getIt.registerSingleton<AccountApiClient>(
      AccountApiClient(dio: apiClient.dio),);

  // Hlídání zásob (insulin + senzory) — API client + repository.
  final suppliesApiClient = SuppliesApiClient(dio: apiClient.dio);
  getIt.registerSingleton<SuppliesApiClient>(suppliesApiClient);
  getIt.registerSingleton<SuppliesRepository>(
      SuppliesRepository(apiClient: suppliesApiClient),);

  // Karta pacienta / Labs (Fáze B) — API client + repository. Server-authoritative
  // (žádná Drift cache); obrazovka fetchuje přímo z /api/v1/labs.
  final labsApiClient = LabsApiClient(dio: apiClient.dio);
  getIt.registerSingleton<LabsApiClient>(labsApiClient);
  getIt.registerSingleton<LabsRepository>(
      LabsRepository(apiClient: labsApiClient),);

  // Consent (D-01) — souhlasy se zpracováním dat. API client + repository
  // (repo normalizuje stav per účel). Stejné autentizované Dio jako profil.
  final consentsApiClient = ConsentsApiClient(dio: apiClient.dio);
  getIt.registerSingleton<ConsentsApiClient>(consentsApiClient);
  getIt.registerSingleton<ConsentsRepository>(
      ConsentsRepository(apiClient: consentsApiClient),);

  // D-04 (2026-08-31) — práva subjektu údajů: export všech dat, vratná
  // deaktivace a nevratné smazání účtu. Server to uměl, ale v appce na to
  // nevedlo nic (přitom zásady ochrany dat obojí uživateli slibují).
  getIt.registerSingleton<DataSubjectApiClient>(
      DataSubjectApiClient(dio: apiClient.dio),);

  // F9 (2026-10-23) — darování dat pro výzkum (`/api/v1/donation/*`).
  // Stejné autentizované Dio. ⛔ Nic z alarmové cesty ani výpočtu dávky.
  getIt.registerSingleton<DonationApiClient>(
      DonationApiClient(dio: apiClient.dio),);

  // F3 (logging feature): settings sync — push local non-secret settings
  // cluster to PUT /api/v1/app-settings. Same authenticated Dio as profile
  // (JWT interceptor). Pushed on app-start-after-login + on settings change.
  getIt.registerSingleton<AppSettingsSyncService>(
    AppSettingsSyncService(dio: apiClient.dio, settings: userSettings),
  );

  // M3-003 Vlna D: serverová ZÁLOHA konfigurace per (vč. stavu náplně/jehly).
  // Secure storage se nepřenáší na nový telefon → bez tohohle uživatel ztratí
  // „zbývá 120 U, jehla 3. vpich". Hooky na `setPenConfigs`/`removePenConfig`
  // se registrují tady (jediné místo, kde je k dispozici autentizované Dio).
  // Konfliktní pravidlo: pull JEN do prázdna, lokál (živý NFC odečet) vyhrává.
  // Katalog „Čím léčím hypoglykémii" (migrace 0071). Kanonicky na SERVERU,
  // lokálně jen cache — aby šel záznam léčby pořídit offline a bez čekání.
  // ⛔ Gramy odsud NEVSTUPUJÍ do výpočtu dávky ani do COB (viz
  // docs/DESIGN-lecba-hypoglykemie-2026-08-05.md).
  final rescueItemsApiClient = RescueItemsApiClient(dio: apiClient.dio);
  getIt.registerSingleton<RescueItemsApiClient>(rescueItemsApiClient);
  getIt.registerSingleton<RescueCatalogService>(
    RescueCatalogService(
      api: rescueItemsApiClient,
      accountScope: accountScope, // P-01: cache se váže na účet
    ),
  );

  final penConfigsApiClient = PenConfigsApiClient(dio: apiClient.dio);
  getIt.registerSingleton<PenConfigsApiClient>(penConfigsApiClient);
  final penConfigSync = PenConfigSyncService(
    api: penConfigsApiClient,
    settings: userSettings,
    // P-01: pera v secure storage nejsou account-scoped → guard proti pushi
    // per účtu A do účtu B na sdíleném telefonu.
    accountScope: accountScope,
  );
  getIt.registerSingleton<PenConfigSyncService>(penConfigSync);
  UserSettingsService.onPenConfigsChanged = penConfigSync.onLocalChange;
  UserSettingsService.onPenConfigRemoved = penConfigSync.onLocalRemove;

  // Životnost CGM senzoru („kolik dní zbývá"). Stejný vzor jako pera:
  // lokál = zdroj pravdy, server = záloha pro nový telefon. Do zásob ani do
  // CGM pipeline tahle služba NIKDY nesahá.
  final sensorSessionsApi = SensorSessionsApiClient(dio: apiClient.dio);
  getIt.registerSingleton<SensorSessionsApiClient>(sensorSessionsApi);
  getIt.registerSingleton<SensorSessionService>(
    SensorSessionService(
      api: sensorSessionsApi,
      // P-01: sessions v SharedPreferences nejsou account-scoped → guard proti
      // pushi senzoru účtu A do účtu B na sdíleném telefonu.
      accountScope: accountScope,
    ),
  );
  getIt.registerSingleton<SensorReminderService>(
    const SensorReminderService(),
  );

  // 🤖 U5-3 (12. 10. 2026): „Sign in with ChatGPT" — přihlášení k plánu
  // ChatGPT uživatele pro AI asistenta katalogu. Líně: nic neběží při startu.
  // ⛔ Vlastní `package:http` klient — NIKDY `apiClient.dio` (tokeny OpenAI
  // ⛔ na náš server, token GlucoBite ⛔ k OpenAI). ⛔ Alarmů se netýká.
  getIt.registerLazySingleton<SiwcSluzba>(SiwcSluzba.new);
  // 🤖 U5-6 (12. 10. 2026): AI asistent katalogu (Responses API přes plán
  // ChatGPT). Líně, vlastní `package:http` klient; ⛔ nic neukládá.
  getIt.registerLazySingleton<AsistentKatalogu>(
    () => AsistentKatalogu(siwc: getIt<SiwcSluzba>()),
  );
}
