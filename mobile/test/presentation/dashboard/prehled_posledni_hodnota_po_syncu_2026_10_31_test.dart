// 🔴 RUN5-NAL-2 / N4 (31. 10. 2026): Přehled po přihlášení ukazoval
// „Poslední hodnota: před 33 dny · Libre", ačkoli server měl hodnotu z dneška.
//
// Cesta chyby: `_onStarted` přečte záložní „poslední známou hodnotu"
// (`getLastReading`) JEDNOU — v době, kdy první sync po přihlášení teprve
// stahuje historii od NEJSTARŠÍCH záznamů. Novější řádky pak vidí jen DB
// stream okna grafu (výchozí 3 h). Leží-li nejnovější hodnota MIMO okno
// grafu, zůstala na Přehledu stará hodnota až do restartu appky.
//
// Dnes (před opravou) spadne: po doběhnutí syncu zůstane hodnota 33 dní stará.
// Po opravě projde: `_onSyncStatusChanged(false)` dorovná nejnovější řádek.
// ⛔ Jen zobrazení Přehledu — alarmy ani výpočet dávky se netestují/nemění.
import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_bloc.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_event.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';

import '../../helpers/mock_sync_service.dart';
import '../../helpers/mock_user_settings_service.dart';

class MockProfileRepository extends Mock implements ProfileRepository {}

class MockMealEventRepository extends Mock implements MealEventRepository {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class MockGlucoseReadingDao extends Mock implements GlucoseReadingDao {}

class MockInsulinDoseDao extends Mock implements InsulinDoseDao {}

Dio _offlineDio() => Dio()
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

/// Vymyšlený řádek glykémie (syntetická data testu).
GlucoseReadingRow _radek(double hodnota, DateTime cas, {String zdroj = 'libre3'}) =>
    GlucoseReadingRow(
      localId: cas.millisecondsSinceEpoch,
      localUuid: 'test-$zdroj-${cas.millisecondsSinceEpoch}',
      userId: 1,
      value: hodnota,
      timestamp: cas,
      source: zdroj,
      isCalibration: false,
      isDeleted: false,
      syncStatus: 'synced',
      createdAtLocal: cas,
      updatedAtLocal: cas,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockGlucoseReadingDao glucoseDao;
  late MockInsulinDoseDao insulinDao;
  late MockMealEventRepository mealEventRepo;
  late MockSyncService syncService;
  late MockConnectivityService connectivity;
  late MockProfileRepository profileRepo;
  late StreamController<bool> syncing;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    glucoseDao = MockGlucoseReadingDao();
    insulinDao = MockInsulinDoseDao();
    mealEventRepo = MockMealEventRepository();
    syncService = createMockSyncService();
    connectivity = MockConnectivityService();
    profileRepo = MockProfileRepository();
    syncing = StreamController<bool>.broadcast();

    when(() => syncService.syncingStream).thenAnswer((_) => syncing.stream);
    when(() => profileRepo.getProfile()).thenAnswer((_) async => null);
    when(() => mealEventRepo.watchRecent(limit: any(named: 'limit')))
        .thenAnswer((_) => Stream.value([]));
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream.empty());
    when(() => connectivity.isOnline).thenReturn(true);
    // Okno grafu (3 h) i okno arbitráže (45 min) jsou PRÁZDNÉ — nejnovější
    // hodnota na serveru je starší než okno grafu.
    when(() => glucoseDao.watchLastHours(any()))
        .thenAnswer((_) => Stream.value(<GlucoseReadingRow>[]));
    when(() => glucoseDao.getRecentForArbitration())
        .thenAnswer((_) async => <GlucoseReadingRow>[]);
    when(() => insulinDao.watchRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
    when(() => insulinDao.getRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) async => <InsulinDoseRow>[]);
    when(() => insulinDao.watchRecent(limit: any(named: 'limit')))
        .thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
  });

  tearDown(() async {
    await syncing.close();
    try {
      await TestDefaultBinaryMessengerBinding
          .instance.defaultBinaryMessenger.platformMessagesFinished
          .timeout(const Duration(seconds: 5));
    } catch (_) {}
  });

  DashboardBloc vytvorBloc() => DashboardBloc(
        glucoseDao: glucoseDao,
        insulinDao: insulinDao,
        mealEventRepo: mealEventRepo,
        syncService: syncService,
        connectivityService: connectivity,
        lluService: LibreLinkUpService(dio: _offlineDio()),
        settings: createMockUserSettingsService(),
        profileRepository: profileRepo,
        dio: _offlineDio(),
      );

  test(
      'po doběhnutí prvního syncu Přehled ukáže nejnovější hodnotu z telefonu, '
      'ne nejstarší kus stažený před ním _2026_10_31', () async {
    final ted = DateTime.now();
    // Při startu Přehledu je v DB jen začátek historie (stahuje se od nejstarších).
    final nejstarsi = _radek(6.1, ted.subtract(const Duration(days: 33)));
    // Po syncu je v DB i dnešní hodnota — 4 h stará (mimo okno grafu 3 h).
    final dnesni = _radek(8.4, ted.subtract(const Duration(hours: 4)));

    var posledniVDb = nejstarsi;
    when(() => glucoseDao.getLastReading()).thenAnswer((_) async => posledniVDb);

    final bloc = vytvorBloc();
    final loaded = bloc.stream
        .firstWhere((s) => s.status == DashboardStatus.loaded)
        .timeout(const Duration(seconds: 10));
    bloc.add(DashboardStarted());
    await loaded;
    expect(bloc.state.currentGlucose?.timestamp, nejstarsi.timestamp,
        reason: 'výchozí stav: záložní hodnota z doby před syncem',);

    // Sync stáhl zbytek historie a doběhl.
    posledniVDb = dnesni;
    final dorovnano = bloc.stream
        .firstWhere((s) => s.currentGlucose?.timestamp == dnesni.timestamp)
        .timeout(const Duration(seconds: 5));
    syncing
      ..add(true)
      ..add(false);
    try {
      await dorovnano;
    } on TimeoutException {
      // spadne níž s čitelnou hláškou
    }

    expect(bloc.state.currentGlucose?.timestamp, dnesni.timestamp,
        reason: 'po syncu musí Přehled ukázat nejnovější hodnotu v telefonu',);
    expect(bloc.state.currentGlucose?.value, 8.4);
    expect(bloc.state.cgmSource, 'libre3');
    expect(bloc.state.isDataStale, isTrue);
    await bloc.close();
  });

  test(
      'starší řádek po syncu zobrazenou novější hodnotu NEPŘEPÍŠE _2026_10_31',
      () async {
    final ted = DateTime.now();
    final novejsi = _radek(7.0, ted.subtract(const Duration(hours: 5)));
    final starsi = _radek(5.0, ted.subtract(const Duration(days: 2)));

    var posledniVDb = novejsi;
    when(() => glucoseDao.getLastReading()).thenAnswer((_) async => posledniVDb);

    final bloc = vytvorBloc();
    final loaded = bloc.stream
        .firstWhere((s) => s.status == DashboardStatus.loaded)
        .timeout(const Duration(seconds: 10));
    bloc.add(DashboardStarted());
    await loaded;

    posledniVDb = starsi;
    final konecSyncu = bloc.stream
        .firstWhere((s) => !s.isSyncing)
        .timeout(const Duration(seconds: 5));
    syncing
      ..add(true)
      ..add(false);
    await konecSyncu;
    // Dej handleru čas dočíst DB (asynchronní dotaz po emitu isSyncing).
    await Future<void>.delayed(const Duration(milliseconds: 50));

    expect(bloc.state.currentGlucose?.timestamp, novejsi.timestamp);
    await bloc.close();
  });
}
