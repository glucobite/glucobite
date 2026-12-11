/// ════════════════════════════════════════════════════════════════════════
/// 🪤 „`dashboard_bloc_test.dart` → ‚načte poslední glykémii z lokální DB'
/// spadl 1× v dávce, samostatně zelený" (B2-e, 21. 9. 2026, dávka c)
///
/// PROČ TENHLE TEST EXISTUJE
/// Flaky test v poslední bráně před `flutter build apk` naučí člověka bránu
/// přeskakovat. Tenhle soubor souběh (1) REPRODUKUJE deterministicky, aby
/// diagnóza nebyla jen příběh, (2) ověří, že oprava harnessu ho odstraní,
/// a (3) HLÍDÁ, že oprava v `dashboard_bloc_test.dart` zůstane.
///
/// SOUBĚH (v sandboxu reprodukovatelný pokaždé — test 2 v dávce prošel,
/// test 3 vždy spadl na TimeoutException po 10 s):
///   a) SharedPreferences v testu nebyly namockované ⇒ `getInstance()` šlo na
///      platformní kanál a skončilo `MissingPluginException` — ⚠️ až když
///      přišla odpověď enginu (desítky ms na vytíženém stroji).
///   b) `DashboardBloc._onStarted` hned po `emit(loaded)` přidá
///      `DashboardCgmSourceCheckRequested` → `_detectCgmSourceWarning()` →
///      `SharedPreferences.getInstance()`. `bloc.close()` (bloc 8.1.4)
///      rozjeté handlery ⛔ nečeká — jen zruší emitter ⇒ dotaz ŽIL DÁL po
///      skončení testu.
///   c) `SharedPreferences.getInstance()` sdílí JEDEN statický `Completer`
///      (`shared_preferences_legacy.dart`): další test, který ho zavolal
///      (`CgmSourcePreference.load()` v `_onStarted`), dostal future
///      předchozího testu.
///   d) Každý `blocTest` běží v `runZonedGuarded` = vlastní ERROR-ZÓNA.
///      ⭐ Dart chyby mezi error-zónami NEDORUČUJE (`_Future._propagateToListeners`:
///      „Don't cross zone boundaries with errors"): `MissingPluginException`
///      doputovala jen do zóny předchozího (hotového) testu, `await` v novém
///      testu ⛔ nikdy nedoběhl ⇒ `loaded` nepřišlo ⇒ timeout.
///
/// Proč FLAKY: záleží na tom, jestli odpověď kanálu (a) dorazí DŘÍV, než
/// další test zavolá `getInstance()`. Na rychlém stroji skoro vždy ano.
/// ⛔ VYLOUČENO: sdílený GetIt (bloc ho nepoužívá; stopa
/// `GetIt: LibreLinkUpService is not registered` je z JINÉHO souboru dávky),
/// neukončené timery (`close()` je ruší) a mocktail stuby (per test).
///
/// OPRAVA je v harnessu, ⛔ ne v produkci: `setMockInitialValues({})` v `setUp`
/// (žádný kanál ⇒ žádná chyba; navíc resetuje sdílený completer), Dio bez
/// sítě, `tearDown` čeká na `platformMessagesFinished`.
///
/// CO SE HLÍDÁ
///   1. REPRODUKCE: pomalý kanál (MissingPlugin po 150 ms), dva blocy ve dvou
///      error-zónách za sebou ⇒ druhý ⛔ nikdy nedojde do `loaded`.
///      ⚠️ Když tenhle test zčervená, souběh upstream zmizel (bloc /
///      shared_preferences / Dart) — pak jde hlídač 3 zjednodušit.
///   2. OPRAVA: totéž s `setMockInitialValues({})` ⇒ druhý bloc dojde do
///      `loaded` hned. 🪤 Je v SAMOSTATNÉM souboru
///      `dashboard_bloc_soubeh_oprava_2026_09_21c_test.dart`: jakmile se
///      v izolátu jednou zavolá `setMockInitialValues`, prefs už přes kanál
///      selhat nejdou (bez importu platform interface, který by narazil na
///      lint `depend_on_referenced_packages` — stejný důvod jako u
///      `auth_wearable_intent_cache_cleanup_failopen_test.dart`).
///      ⛔ Do TOHOTO souboru nepřidávat nic, co prefs mockuje.
///   3. HLÍDAČ: `dashboard_bloc_test.dart` má mock prefs v `setUp`, ⛔ nemá
///      `dio: Dio()` (skutečná síť) a v `tearDown` čeká na platformní zprávy.
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * v souboru „oprava" smazán `setMockInitialValues` → 2 (visí jako 1).
///   * v `dashboard_bloc_test.dart` smazán `setMockInitialValues` → 3
///     (a ⚠️ v sandboxu i původní test — deterministicky).
///   * v `dashboard_bloc_test.dart` vráceno `dio: Dio()` → 3.
///
///     cd mobile && flutter test test/dashboard_bloc_soubeh_2026_09_21c_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:io';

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

/// Kanál balíčku `shared_preferences` (legacy API, které appka používá).
const _prefsKanal = MethodChannel('plugins.flutter.io/shared_preferences');

/// Jak dlouho „engine" mlčí, než odpoví, že plugin není. Delší než cokoli,
/// co mezi dvěma blocy proběhne, kratší než trpělivost testu.
const _zpozdeniKanalu = Duration(milliseconds: 150);

/// Dio bez sítě — každý request hned 404.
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

/// Spustí [body] ve VLASTNÍ error-zóně — přesně jako `blocTest`
/// (`_runZonedGuarded` v `bloc_test/src/bloc_test.dart`).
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

  /// Kanál prefs, který odpoví „plugin není" až po [_zpozdeniKanalu] —
  /// tedy to, co v čistém `flutter test` dělá engine, jen deterministicky
  /// pomalu. ⚠️ Funguje jen dokud v izolátu nikdo nezavolal
  /// `setMockInitialValues` (ta kanál obejde in-memory storem).
  void pomalyKanalBezPluginu() {
    SharedPreferences.resetStatic();
    messenger.setMockMethodCallHandler(_prefsKanal, (call) async {
      await Future<void>.delayed(_zpozdeniKanalu);
      throw MissingPluginException('simulace: plugin v testu není');
    });
  }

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

  /// Start blocu a čekání na `loaded` — odběr PŘED `add()`, jako v originálu.
  Future<void> startAWait(DashboardBloc bloc, Duration strop) {
    final loaded = bloc.stream
        .firstWhere((s) => s.status == DashboardStatus.loaded)
        .timeout(strop);
    bloc.add(DashboardStarted());
    return loaded;
  }

  /// Přesně to, co udělala dávka: `blocTest` A doběhl do `loaded` a zavřel
  /// bloc (rozjetý `_onCgmSourceCheck` žije dál), `blocTest` B ve VLASTNÍ
  /// error-zóně startuje další bloc. Vrací, jestli B došel do `loaded`.
  Future<bool> dvaBlocyZaSebou() async {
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
    return bDosel;
  }

  tearDown(() async {
    messenger.setMockMethodCallHandler(_prefsKanal, null);
    // Ať rozjeté zprávy tohohle testu nepřetečou dál.
    try {
      await messenger.platformMessagesFinished
          .timeout(const Duration(seconds: 3));
    } catch (_) {}
  });

  test(
      '1. REPRODUKCE: bez mocku prefs + pomalý kanál ⇒ druhý bloc '
      '⛔ NIKDY nedojde do `loaded` (chyba se mezi error-zónami ztratí)',
      () async {
    pomalyKanalBezPluginu();

    final bDosel = await dvaBlocyZaSebou();

    expect(bDosel, isFalse,
        reason: '⚠️ Když tohle projde, souběh zmizel upstream (bloc / '
            'shared_preferences / Dart) — pak lze hlídač (test 3) zjednodušit. '
            'Do té doby je tohle důkaz, že diagnóza v hlavičce platí.',);
  }, timeout: const Timeout(Duration(seconds: 20)),);

  test('3. HLÍDAČ: dashboard_bloc_test.dart drží opravu harnessu', () {
    final zdroj = File('test/presentation/dashboard/dashboard_bloc_test.dart')
        .readAsStringSync();

    final setUpZacatek = zdroj.indexOf('setUp(() {');
    expect(setUpZacatek, greaterThan(0));
    final setUpKonec = zdroj.indexOf('});', setUpZacatek);
    final setUpTelo = zdroj.substring(setUpZacatek, setUpKonec);
    expect(setUpTelo, contains('SharedPreferences.setMockInitialValues('),
        reason: 'bez mocku prefs jde getInstance() na kanál a jeho chyba se '
            'mezi testy (error-zónami) ztratí — viz test 1',);

    expect(zdroj, isNot(contains('dio: Dio()')),
        reason: '`Dio()` v unit testu = skutečná síť (v sandboxu vracela 400)',);

    final tearDownZacatek = zdroj.indexOf('tearDown(');
    expect(tearDownZacatek, greaterThan(0));
    final tearDownKonec = zdroj.indexOf('});', tearDownZacatek);
    expect(
      zdroj.substring(tearDownZacatek, tearDownKonec),
      contains('platformMessagesFinished'),
      reason: 'rozjeté platformní zprávy zavřeného blocu nesmí přetéct '
          'do dalšího testu',
    );
  });
}
