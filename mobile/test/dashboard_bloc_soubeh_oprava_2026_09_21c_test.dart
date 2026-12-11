/// ════════════════════════════════════════════════════════════════════════
/// 🪤 B2-e (21. 9. 2026, dávka c) — druhá polovina
/// `dashboard_bloc_soubeh_2026_09_21c_test.dart`: OPRAVA harnessu souběh ruší.
///
/// PROČ SAMOSTATNÝ SOUBOR
/// Reprodukce souběhu potřebuje SKUTEČNÝ platformní kanál prefs (pomalý
/// a bez pluginu). Jakmile se v izolátu jednou zavolá
/// `SharedPreferences.setMockInitialValues`, kanál se obejde in-memory storem
/// a už se nedá vrátit (bez importu platform interface, který by narazil na
/// lint `depend_on_referenced_packages`). Reprodukce a oprava proto nemůžou
/// sdílet izolát — stejný důvod, proč existuje
/// `auth_wearable_intent_cache_cleanup_failopen_test.dart`.
///
/// CO SE HLÍDÁ
///   Stejný pomalý kanál (MissingPlugin po 150 ms) je NAINSTALOVANÝ, ale
///   `setMockInitialValues({})` — přesně to, co teď dělá `setUp` v
///   `dashboard_bloc_test.dart` — ho obejde ⇒ dva blocy ve dvou error-zónách
///   za sebou: druhý dojde do `loaded` hned.
///
/// MUTACE, kterou se test ověřoval (zčervenal):
///   * smazán řádek `SharedPreferences.setMockInitialValues(...)` níž ⇒ druhý
///     bloc visí přesně jako v reprodukci (TimeoutException).
///
///     cd mobile && flutter test test/dashboard_bloc_soubeh_oprava_2026_09_21c_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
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

import 'helpers/mock_sync_service.dart';
import 'helpers/mock_user_settings_service.dart';

class MockProfileRepository extends Mock implements ProfileRepository {}

class MockMealEventRepository extends Mock implements MealEventRepository {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class MockGlucoseReadingDao extends Mock implements GlucoseReadingDao {}

class MockInsulinDoseDao extends Mock implements InsulinDoseDao {}

const _prefsKanal = MethodChannel('plugins.flutter.io/shared_preferences');
const _zpozdeniKanalu = Duration(milliseconds: 150);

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

/// Vlastní error-zóna — jako `blocTest`.
Future<void> vErrorZone(Future<void> Function() body) {
  final c = Completer<void>();
  runZonedGuarded(
    () async {
      await body();
      if (!c.isCompleted) c.complete();
    },
    (e, s) {
      if (!c.isCompleted) c.completeError(e, s);
    },
  );
  return c.future;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  DashboardBloc vytvorBloc() {
    final glucoseDao = MockGlucoseReadingDao();
    final insulinDao = MockInsulinDoseDao();
    final mealEventRepo = MockMealEventRepository();
    final connectivity = MockConnectivityService();
    final profileRepo = MockProfileRepository();
    when(() => profileRepo.getProfile()).thenAnswer((_) async => null);
    when(() => mealEventRepo.watchRecent(limit: any(named: 'limit')))
        .thenAnswer((_) => Stream.value([]));
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream.empty());
    when(() => connectivity.isOnline).thenReturn(true);
    when(() => glucoseDao.watchLastHours(any()))
        .thenAnswer((_) => Stream.value(<GlucoseReadingRow>[]));
    when(() => glucoseDao.getLastReading()).thenAnswer((_) async => null);
    when(() => glucoseDao.getRecentForArbitration())
        .thenAnswer((_) async => <GlucoseReadingRow>[]);
    when(() => insulinDao.watchRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
    when(() => insulinDao.getRecentForIob(hoursBack: any(named: 'hoursBack')))
        .thenAnswer((_) async => <InsulinDoseRow>[]);
    when(() => insulinDao.watchRecent(limit: any(named: 'limit')))
        .thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
    return DashboardBloc(
      glucoseDao: glucoseDao,
      insulinDao: insulinDao,
      mealEventRepo: mealEventRepo,
      syncService: createMockSyncService(),
      connectivityService: connectivity,
      lluService: LibreLinkUpService(dio: _offlineDio()),
      settings: createMockUserSettingsService(),
      profileRepository: profileRepo,
      dio: _offlineDio(),
    );
  }

  Future<void> startAWait(DashboardBloc bloc, Duration strop) {
    final loaded = bloc.stream
        .firstWhere((s) => s.status == DashboardStatus.loaded)
        .timeout(strop);
    bloc.add(DashboardStarted());
    return loaded;
  }

  tearDown(() async {
    messenger.setMockMethodCallHandler(_prefsKanal, null);
    try {
      await messenger.platformMessagesFinished
          .timeout(const Duration(seconds: 3));
    } catch (_) {}
  });

  test(
      'OPRAVA: s `setMockInitialValues({})` druhý bloc dojde do `loaded` hned '
      '— bez kanálu není chyba, která by se mezi error-zónami mohla ztratit',
      () async {
    // Pomalý kanál „bez pluginu" je nainstalovaný jako v reprodukci…
    messenger.setMockMethodCallHandler(_prefsKanal, (call) async {
      await Future<void>.delayed(_zpozdeniKanalu);
      throw MissingPluginException('simulace: plugin v testu není');
    });
    // …ale mock prefs (= `setUp` v dashboard_bloc_test.dart) ho obejde.
    SharedPreferences.setMockInitialValues(<String, Object>{});

    await vErrorZone(() async {
      final a = vytvorBloc();
      await startAWait(a, const Duration(seconds: 5));
      await a.close();
    });

    var bDosel = false;
    await vErrorZone(() async {
      final b = vytvorBloc();
      try {
        await startAWait(b, const Duration(seconds: 2));
        bDosel = true;
      } on TimeoutException {
        bDosel = false;
      } finally {
        await b.close();
      }
    });

    expect(bDosel, isTrue);
  }, timeout: const Timeout(Duration(seconds: 20)),);
}
