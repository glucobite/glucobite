// W-5 (audit 2026-09): selhání úklidu cache záměrů ⛔ NESMÍ shodit odhlášení.
//
// Simulace „prefs nedostupné": v tomhle souboru se ZÁMĚRNĚ NEVOLÁ
// `SharedPreferences.setMockInitialValues` — bez mocku hodí
// `SharedPreferences.getInstance()` v testu `MissingPluginException`, tj.
// `WearableIntentCache.clear()` nemůže klíč z prefs smazat. Přesně tenhle
// stav musí `AuthRepositoryImpl._forceCleanup` přežít: uživatel MUSÍ skončit
// odhlášený (token + cookies pryč, router na /login) a paměťová cache MUSÍ
// být „cache není" (fail-open — paměť se maže PŘED prefs, viz `clear()`).
//
// 🪤 Proto je to samostatný soubor: jakmile se v izolátu jednou zavolá
// `setMockInitialValues`, prefs už selhat nejdou (bez importu platform
// interface, který by narazil na lint `depend_on_referenced_packages`).
// ⛔ Do tohoto souboru NEPŘIDÁVAT žádný test, který prefs mockuje.
//
// ⭐ Tvrdí se PŘESNÉ hodnoty, ne „něco jiného".
//
//   cd mobile && flutter test test/auth/auth_wearable_intent_cache_cleanup_failopen_test.dart
import 'package:cookie_jar/cookie_jar.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/auth_state_notifier.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

class MockAuthApi extends Mock implements AuthApi {}

class MockAuthStorage extends Mock implements AuthStorage {}

class MockCookieJar extends Mock implements PersistCookieJar {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final cache = WearableIntentCache.instance;

  late MockAuthApi mockApi;
  late MockAuthStorage mockStorage;
  late MockCookieJar mockCookieJar;
  late AuthStateNotifier authState;
  late AuthRepositoryImpl repo;

  setUp(() {
    mockApi = MockAuthApi();
    mockStorage = MockAuthStorage();
    mockCookieJar = MockCookieJar();
    authState = AuthStateNotifier()..setAuthenticated(true);
    repo = AuthRepositoryImpl(
      authApi: mockApi,
      authStorage: mockStorage,
      cookieJar: mockCookieJar,
      authStateNotifier: authState,
    );
    when(() => mockStorage.clearAll()).thenAnswer((_) async {});
    when(() => mockCookieJar.deleteAll()).thenAnswer((_) async {});
    when(() => mockStorage.getAccessToken()).thenAnswer((_) async => 'tok');
    when(() => mockApi.logout('tok')).thenAnswer((_) async {});
    // Cache účtu A jen V PAMĚTI (do prefs se bez mocku zapsat nedá).
    cache.debugSet(<String, String?>{'garmin': 'dont_use'});
    expect(cache.isDontUse('garmin'), isTrue);
  });

  tearDown(() => cache.debugSet(null));

  test('⭐ předpoklad simulace: prefs v tomhle souboru opravdu selhávají',
      () async {
    // Pozitivní detekce: kdyby prefs někdy začaly v testu fungovat samy od
    // sebe, ostatní testy tady by tiše netestovaly selhání → radši spadnout.
    await expectLater(
      SharedPreferences.getInstance(),
      throwsA(isA<Exception>()),
    );
  });

  test('🔴 logout() doběhne, i když prefs selžou; paměť cache je vyčištěná',
      () async {
    await expectLater(repo.logout(), completes);

    // Odhlášení proběhlo celé.
    verify(() => mockApi.logout('tok')).called(1);
    verify(() => mockStorage.clearAll()).called(1);
    verify(() => mockCookieJar.deleteAll()).called(1);
    expect(authState.isAuthenticated, isFalse);
    // Paměť se maže PŘED prefs → i při selhání prefs je stav fail-open.
    expect(cache.hasCache, isFalse);
    expect(cache.isDontUse('garmin'), isFalse);
    expect(cache.intentFor('garmin'), isNull);
  });

  test('🔴 forceLogout() (interceptor) totéž', () async {
    await expectLater(repo.forceLogout(), completes);

    verify(() => mockStorage.clearAll()).called(1);
    verify(() => mockCookieJar.deleteAll()).called(1);
    expect(authState.isAuthenticated, isFalse);
    expect(cache.hasCache, isFalse);
    expect(cache.isDontUse('garmin'), isFalse);
  });
}
