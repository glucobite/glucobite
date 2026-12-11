// 🪤 B2-e (2026-09-21): „načte poslední glykémii z lokální DB" spadl 1× v dávce
// (TimeoutException po 10 s), samostatně zelený. PŘÍČINA (v sandboxu
// reprodukovatelná pokaždé, viz `test/dashboard_bloc_soubeh_2026_09_21c_test.dart`):
//
//   1. SharedPreferences tu NEBYLY namockované ⇒ `getInstance()` šlo na
//      platformní kanál a končilo `MissingPluginException` — ⚠️ AŽ KDYŽ přišla
//      odpověď enginu (na pomalém stroji desítky ms).
//   2. `_onStarted` hned po `emit(loaded)` přidá `DashboardCgmSourceCheckRequested`
//      → `_detectCgmSourceWarning()` → `SharedPreferences.getInstance()`.
//      `blocTest` ale po `act` volá `bloc.close()`, které rozjeté handlery
//      ⛔ NEČEKÁ (jen zruší emitter) ⇒ ten dotaz ŽIL DÁL do dalšího testu.
//   3. `SharedPreferences.getInstance()` sdílí JEDEN statický `Completer`:
//      další test, který zavolal `getInstance()` (`CgmSourcePreference.load()`
//      v `_onStarted`), dostal future předchozího testu.
//   4. `blocTest` běží v `runZonedGuarded` = vlastní error-zóna. ⭐ Dart
//      CHYBY MEZI ERROR-ZÓNAMI NEDORUČUJE: `MissingPluginException` doputovala
//      jen do zóny předchozího testu (už dávno hotového), await v novém testu
//      ⛔ NIKDY nedoběhl → `loaded` nepřišlo → timeout.
//
// Proč to bylo flaky: závisí na tom, jestli odpověď kanálu (bod 1) dorazí
// DŘÍV, než další test zavolá `getInstance()`. Na rychlém stroji skoro vždy
// ano; při vytížení ne. ⛔ Nesouvisí s GetIt ani s timery (ty `close()` ruší).
//
// OPRAVA (tady, v testu — produkční kód se nemění):
//   * `SharedPreferences.setMockInitialValues({})` v `setUp` — bez kanálu
//     žádná chyba, a `setMockInitialValues` zároveň resetuje sdílený completer.
//   * `Dio` s interceptorem, který hned odmítne (dřív `Dio()` = SKUTEČNÁ síť
//     z unit testu; v sandboxu vracela 400).
//   * `tearDown` počká, až doběhnou rozjeté platformní zprávy předchozího
//     blocu (`platformMessagesFinished`), ať nic nepřetéká do dalšího testu.
import 'dart:async';

import 'package:bloc_test/bloc_test.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/domain/entities/meal_event_entity.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_bloc.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_event.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';

import '../../helpers/mock_sync_service.dart';
import '../../helpers/mock_user_settings_service.dart';

// Mocks
class MockProfileRepository extends Mock implements ProfileRepository {}

class MockMealEventRepository extends Mock implements MealEventRepository {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class MockGlucoseReadingDao extends Mock implements GlucoseReadingDao {}

class MockInsulinDoseDao extends Mock implements InsulinDoseDao {}

/// Dio bez sítě: každý request hned odmítne jako 404 („hodinky zatím nic
/// neposlaly" — `_onGarminCIQRefresh` to tiše ignoruje). ⛔ Žádné spojení,
/// žádný timer, nic, co by přežilo test.
Dio offlineDio() => Dio()
  ..interceptors.add(
    InterceptorsWrapper(
      onRequest: (o, handler) => handler.reject(
        DioException.badResponse(
          statusCode: 404,
          requestOptions: o,
          response: Response<Object?>(requestOptions: o, statusCode: 404),
        ),
        true,
      ),
    ),
  );

void main() {
  // DashboardBloc sahá při startu na SharedPreferences (detekce odpojeného CGM
  // zdroje) a na plugin kanály (Health Connect). Bez inicializovaného bindingu
  // by to házelo „Binding has not yet been initialized".
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockGlucoseReadingDao glucoseDao;
  late LibreLinkUpService lluService;
  late MockMealEventRepository mealEventRepo;
  late MockSyncService syncService;
  late MockConnectivityService connectivityService;
  late MockUserSettingsService settingsService;
  late MockInsulinDoseDao insulinDao;
  late MockProfileRepository profileRepo;

  setUp(() {
    // B2-e: viz hlavička. ⛔ Bez tohohle jde `getInstance()` na kanál, který
    // v testu neexistuje, a jeho chyba se mezi testy (error-zónami) ztratí.
    SharedPreferences.setMockInitialValues(<String, Object>{});
    glucoseDao = MockGlucoseReadingDao();
    insulinDao = MockInsulinDoseDao();
    lluService = LibreLinkUpService();
    mealEventRepo = MockMealEventRepository();
    // Defaulty (streamy, lastOutcome, lastSyncAttempt…) žijí ve sdílených
    // helperech — nový getter ve službě už nerozbije tenhle soubor.
    syncService = createMockSyncService();
    connectivityService = MockConnectivityService();
    settingsService = createMockUserSettingsService();
    profileRepo = MockProfileRepository();

    // Default stubs.
    when(() => profileRepo.getProfile()).thenAnswer((_) async => null);
    when(() => mealEventRepo.watchRecent(limit: any(named: 'limit')))
        .thenAnswer((_) => Stream.value([]));
    when(() => connectivityService.onConnectivityChanged)
        .thenAnswer((_) => const Stream.empty());
    when(() => connectivityService.isOnline).thenReturn(true);

    // GlucoseReadingDao stubs.
    when(() => glucoseDao.watchLastHours(any()))
        .thenAnswer((_) => Stream.value(<GlucoseReadingRow>[]));
    when(() => glucoseDao.getLastReading()).thenAnswer((_) async => null);
    // 2026-08-25: „aktuální glykémie" se vybírá přes JEDINÝ resolver
    // (priorita CGM zdroje) — ten čte tímhle dotazem, ne getLastReading().
    when(() => glucoseDao.getRecentForArbitration()).thenAnswer((_) async => <GlucoseReadingRow>[]);

    // M119: InsulinDoseDao stubs for IOB.
    when(() => insulinDao.watchRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
    when(() => insulinDao.getRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) async => <InsulinDoseRow>[]);
    // M130 / AUD8-M5-007: značky dávek v grafu (bloc si drží subscription).
    when(() => insulinDao.watchRecent(limit: any(named: 'limit')))
        .thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
  });

  tearDown(() async {
    // B2-e: `bloc.close()` rozjeté handlery nečeká — `_loadHRTimeline`
    // (Health Connect kanál) a spol. by dobíhaly do dalšího testu. Počkej,
    // až platformní zprávy tohohle testu doběhnou; chyby jsou věcí volajícího.
    try {
      await TestDefaultBinaryMessengerBinding
          .instance.defaultBinaryMessenger.platformMessagesFinished
          .timeout(const Duration(seconds: 5));
    } catch (_) {}
  });

  DashboardBloc createBloc() => DashboardBloc(
        glucoseDao: glucoseDao,
        insulinDao: insulinDao,
        mealEventRepo: mealEventRepo,
        syncService: syncService,
        connectivityService: connectivityService,
        lluService: lluService,
        settings: settingsService,
        profileRepository: profileRepo,
        dio: offlineDio(), // M142 / B2-e: ⛔ ne `Dio()` — to je skutečná síť
      );

  GlucoseReadingRow reading(double value) => GlucoseReadingRow(
        localId: 1,
        localUuid: 'reading-uuid',
        userId: 1,
        value: value,
        timestamp: DateTime.now(),
        source: 'libre_api',
        isCalibration: false,
        isDeleted: false,
        syncStatus: 'synced',
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      );

  /// Čtení z konkrétního CGM zdroje v konkrétním stáří (dva senzory naráz).
  GlucoseReadingRow sourceReading(
    double value,
    String source, {
    int minutesAgo = 0,
  }) =>
      GlucoseReadingRow(
        localId: value.hashCode,
        localUuid: '$source-$value',
        userId: 1,
        value: value,
        timestamp: DateTime.now().subtract(Duration(minutes: minutesAgo)),
        source: source,
        isCalibration: false,
        isDeleted: false,
        syncStatus: 'synced',
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      );

  // ⭐ 2026-09-04: ČEKÁ SE NA VÝSLEDEK, ⛔ NE NA STOPKY.
  //
  // 🪤 Do dneška tu bylo 5× `wait: const Duration(milliseconds: 100)` —
  // `blocTest` po té době prostě usnul a pak se podíval. ⛔ Netestovalo se
  // „došel bloc do `loaded`?", ale „**stihl to za 100 ms?**".
  // ⚠️ 4. 9. 2026 to poprvé spadlo (`Expected loaded, Actual loading`,
  // 759 ✅ / 1 ⛔) na běhu, kdy byl stroj skoro 2× pomalejší
  // (`flutter analyze` 342,9 s proti 184,8 s téhož dne). ⭐ Chyba to nebyla —
  // samostatný běh téhož souboru prošel 11/11.
  //
  // ⛔⛔ Proč se to muselo opravit: tenhle soubor je součástí **poslední brány
  // před `flutter build apk`**, tedy před předáním appky diabetikovi. Brána,
  // která červená náhodně podle vytížení notebooku, ⭐ **naučí člověka ji
  // přeskakovat** — a to je přesně ten den, kdy bude červená právem.
  //
  // ⭐ Timeout tu zůstává schválně: kdyby se bloc do `loaded` opravdu nikdy
  // nedostal, test ⛔ **nesmí viset donekonečna** — má spadnout.
  //
  // 🪤🪤 A JEŠTĚ JEDNA PAST, na kterou se naletělo při psaní téhle opravy:
  // ⛔ **čekat se MUSÍ v `act`, ⛔ NE ve `verify`.** `blocTest` totiž volá
  // `await bloc.close()` **ještě předtím**, než pustí `verify`
  // (`bloc_test/src/bloc_test.dart`). Ve `verify` je tedy stream **zavřený**
  // a `firstWhere` na něm skončí `Bad state: No element` — spadlo tak
  // všech 5 testů naráz. ⭐ V `act` je bloc ještě živý.
  //
  // ⭐ Odběr se zakládá PŘED `add()`, ⛔ ne po něm: jinak by mezi odesláním
  // události a přihlášením k odběru mohla emise proklouznout a test by čekal
  // na něco, co už proběhlo.
  Future<void> startAndAwaitLoaded(DashboardBloc bloc) {
    final loaded = bloc.stream
        .firstWhere((s) => s.status == DashboardStatus.loaded)
        .timeout(const Duration(seconds: 10));
    bloc.add(DashboardStarted());
    return loaded;
  }

  group('DashboardBloc', () {
    test('initial state is loading', () {
      final bloc = createBloc();
      expect(bloc.state.status, DashboardStatus.loading);
      bloc.close();
    });

    blocTest<DashboardBloc, DashboardState>(
      'emits loaded state after DashboardStarted',
      build: createBloc,
      act: startAndAwaitLoaded,
      verify: (bloc) {
        expect(bloc.state.status, DashboardStatus.loaded);
      },
    );

    // 2026-08-04: dřív se tenhle test jmenoval „DashboardStarted starts CGM
    // driver" a čekal `isMockMode == true` z `MockCgmService`. Dashboard ale
    // mock driver nepoužívá (bloc si ho ani nebere v konstruktoru) a
    // `_onStarted` nastavuje `isMockMode: false` — test hlídal chování, které
    // v aplikaci neexistuje. Nová verze ověřuje, co se dít MÁ: poslední
    // hodnota se načte z lokální DB a zóna se spočítá dle pacientova cíle.
    blocTest<DashboardBloc, DashboardState>(
      'DashboardStarted načte poslední glykémii z lokální DB',
      build: () {
        final row = reading(7.5);
        when(() => glucoseDao.getLastReading()).thenAnswer((_) async => row);
        when(() => glucoseDao.getRecentForArbitration()).thenAnswer((_) async => <GlucoseReadingRow>[row]);
        when(() => glucoseDao.watchLastHours(any()))
            .thenAnswer((_) => Stream.value(<GlucoseReadingRow>[row]));
        return createBloc();
      },
      act: startAndAwaitLoaded,
      verify: (bloc) {
        expect(bloc.state.currentGlucose?.value, 7.5);
        expect(bloc.state.zone, GlucoseZone.inRange);
        expect(bloc.state.isMockMode, isFalse);
        expect(bloc.state.hasAnyData, isTrue);
      },
    );

    // 2026-08-25: DVA CGM ZDROJE NARÁZ. Bez nastavené priority se dashboard
    // musí chovat PŘESNĚ jako dřív — vyhraje nejnovější hodnota.
    blocTest<DashboardBloc, DashboardState>(
      'výchozí chování se dvěma zdroji = nejnovější vyhrává (beze změny)',
      build: () {
        final rows = [
          sourceReading(9.0, 'libre_api', minutesAgo: 0),
          sourceReading(5.0, 'dexcom_share', minutesAgo: 3),
        ];
        when(() => glucoseDao.getRecentForArbitration()).thenAnswer((_) async => rows);
        when(() => glucoseDao.watchLastHours(any()))
            .thenAnswer((_) => Stream.value(rows));
        return createBloc();
      },
      act: startAndAwaitLoaded,
      verify: (bloc) {
        expect(bloc.state.currentGlucose?.value, 9.0);
        expect(bloc.state.cgmSource, 'libre_api');
      },
    );

    // Rozpor mezi senzory MUSÍ být vidět — dřív appka druhý názor tiše
    // schovala. (Libre 3,2 vs Dexcom 5,0 = příklad ze zadání.)
    blocTest<DashboardBloc, DashboardState>(
      'výrazný rozpor mezi senzory se propíše do stavu',
      build: () {
        final rows = [
          sourceReading(3.2, 'libre_api', minutesAgo: 0),
          sourceReading(5.0, 'dexcom_share', minutesAgo: 1),
        ];
        when(() => glucoseDao.getRecentForArbitration()).thenAnswer((_) async => rows);
        when(() => glucoseDao.watchLastHours(any()))
            .thenAnswer((_) => Stream.value(rows));
        return createBloc();
      },
      act: startAndAwaitLoaded,
      verify: (bloc) {
        expect(bloc.state.cgmDiscrepancy, isNotNull);
        expect(bloc.state.cgmDiscrepancy!.lower.value, 3.2);
        expect(bloc.state.cgmDiscrepancy!.higher.value, 5.0);
      },
    );

    // BĚŽNÝ rozdíl dvou CGM (desetiny až ~1,5 mmol/L) strašit NESMÍ.
    blocTest<DashboardBloc, DashboardState>(
      'běžný rozdíl mezi senzory rozpor NEHLÁSÍ',
      build: () {
        final rows = [
          sourceReading(7.0, 'libre_api', minutesAgo: 0),
          sourceReading(8.0, 'dexcom_share', minutesAgo: 1),
        ];
        when(() => glucoseDao.getRecentForArbitration()).thenAnswer((_) async => rows);
        when(() => glucoseDao.watchLastHours(any()))
            .thenAnswer((_) => Stream.value(rows));
        return createBloc();
      },
      act: startAndAwaitLoaded,
      verify: (bloc) {
        expect(bloc.state.cgmDiscrepancy, isNull);
      },
    );

    blocTest<DashboardBloc, DashboardState>(
      'DashboardMealsUpdated updates recent meals',
      build: createBloc,
      seed: () => const DashboardState(status: DashboardStatus.loaded),
      act: (bloc) => bloc.add(DashboardMealsUpdated([
        MealEventEntity(
          localId: 1,
          localUuid: 'uuid1',
          userId: 1,
          mealId: 1,
          mealNameSnapshot: 'Test Meal',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: DateTime.now(),
          isDeleted: false,
          syncStatus: 'synced',
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      ],),),
      expect: () => [
        isA<DashboardState>()
            .having((s) => s.recentMeals.length, 'meals count', 1),
      ],
    );

    blocTest<DashboardBloc, DashboardState>(
      'DashboardSyncStatusChanged updates isSyncing',
      build: createBloc,
      seed: () => const DashboardState(status: DashboardStatus.loaded),
      act: (bloc) => bloc.add(DashboardSyncStatusChanged(true)),
      expect: () => [
        isA<DashboardState>().having((s) => s.isSyncing, 'isSyncing', true),
      ],
    );

    blocTest<DashboardBloc, DashboardState>(
      'DashboardConnectivityChanged updates isOnline',
      build: createBloc,
      seed: () => const DashboardState(status: DashboardStatus.loaded),
      act: (bloc) => bloc.add(DashboardConnectivityChanged(false)),
      expect: () => [
        isA<DashboardState>().having((s) => s.isOnline, 'isOnline', false),
      ],
    );

    blocTest<DashboardBloc, DashboardState>(
      'DashboardCgmUpdated updates glucose and recalculates zone',
      build: createBloc,
      seed: () => const DashboardState(status: DashboardStatus.loaded),
      act: (bloc) => bloc.add(DashboardCgmUpdated(
        GlucoseReading(timestamp: DateTime.now(), value: 7.5),
      ),),
      expect: () => [
        isA<DashboardState>()
            .having((s) => s.currentGlucose?.value, 'glucose', 7.5)
            .having((s) => s.zone, 'zone', GlucoseZone.inRange),
      ],
    );

    // 2026-08-04: dřív test čekal, že `DashboardRefreshRequested` přepočítá
    // statistiky (`stats.count > 0`). `_onRefreshRequested` ale dnes NIC
    // neemituje — jen (pokud je LibreLinkUp přihlášený) dotáhne historii;
    // statistiky jdou z Drift streamu. Test proto pinuje SKUTEČNÉ chování.
    // ⚠️ NÁLEZ k rozhodnutí (viz report): bez přihlášeného LLU je „obnovit"
    // no-op — netriggeruje ani serverový sync. Chování aplikace neměním.
    blocTest<DashboardBloc, DashboardState>(
      'DashboardRefreshRequested bez LLU nic neemituje (dnešní chování)',
      build: createBloc,
      seed: () => const DashboardState(status: DashboardStatus.loaded),
      act: (bloc) => bloc.add(DashboardRefreshRequested()),
      expect: () => <DashboardState>[],
    );
  });
}
