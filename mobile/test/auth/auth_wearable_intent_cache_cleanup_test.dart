// W-5 (audit 2026-09): cache záměrů u wearables (`data_source_intents_cache`)
// je vázaná na ÚČET — tenhle test hlídá, že ji AuthRepositoryImpl DOOPRAVDY
// maže při ODHLÁŠENÍ i při PŘEPNUTÍ účtu.
//
// 🔴 PROČ TENHLE TEST EXISTUJE: `WearableIntentCache.clear()` má svůj test
// (wearable_intent_gate_test.dart), ale ten neříká nic o tom, JESTLI ho auth
// repo volá. Kdyby někdo ten řádek z `_forceCleanup` / `_reconcileAccount`
// odstranil („vždyť to nic nedělá"), žádný test by nepadl — a další účet na
// stejném telefonu by zdědil cizí `dont_use` a přišel o Garmin kartu.
// ⛔ V tomhle projektu platí: nikdo nesmí přijít o kartu kvůli cizímu záměru.
//
// ⭐ Tvrdí se PŘESNÉ hodnoty (`isFalse`, `isNull`, `2`), ne „něco jiného".
//
// 🪤 Souběh s `..._failopen_test.dart`: tam se prefs ZÁMĚRNĚ nemockují
// (simulace „prefs nedostupné"). Jakmile se v izolátu jednou zavolá
// `setMockInitialValues`, nejde to vrátit bez importu platform interface
// (lint `depend_on_referenced_packages`) — proto jsou to dva soubory.
//
//   cd mobile && flutter test test/auth/auth_wearable_intent_cache_cleanup_test.dart
import 'dart:convert';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/auth_state_notifier.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

class MockAuthApi extends Mock implements AuthApi {}

class MockAuthStorage extends Mock implements AuthStorage {}

class MockCookieJar extends Mock implements PersistCookieJar {}

/// Klíč, který v prefs NESMÍ zmizet — úklid maže JEN cache záměrů, ne celé
/// prefs (jinak by odhlášení smazalo i prahy alarmů apod.).
const String _unrelatedKey = 'w5_test_unrelated_key';

/// JWT s daným `sub` (serverové user_id) — podpis se v repu neověřuje, čte
/// se jen payload (viz `AuthRepositoryImpl._userIdFromJwt`).
String _jwtWithSub(String sub) {
  String enc(Map<String, Object> m) =>
      base64Url.encode(utf8.encode(jsonEncode(m))).replaceAll('=', '');
  return '${enc({'alg': 'HS256', 'typ': 'JWT'})}.${enc({'sub': sub})}.sig';
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final cache = WearableIntentCache.instance;

  late MockAuthApi mockApi;
  late MockAuthStorage mockStorage;
  late MockCookieJar mockCookieJar;
  late AuthStateNotifier authState;

  /// Prefs, jako by je zapsal `DataSourcesApiClient.cacheIntents` pro účet A:
  /// Garmin „nepoužívám". [storedAccountId] = poslední přihlášený účet
  /// (`AccountScope`), null = featura ještě nikdy id neuložila.
  Future<void> seedPrefs({int? storedAccountId}) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      PrefKeys.dataSourceIntentsCache:
          jsonEncode(<String, String>{'garmin': 'dont_use'}),
      _unrelatedKey: 'keep-me',
      if (storedAccountId != null) 'active_account_user_id': storedAccountId,
    });
    await cache.reload(force: true);
    // Výchozí stav: cache účtu A je v paměti i v prefs.
    expect(cache.hasCache, isTrue);
    expect(cache.isDontUse('garmin'), isTrue);
  }

  AuthRepositoryImpl buildRepo() => AuthRepositoryImpl(
        authApi: mockApi,
        authStorage: mockStorage,
        cookieJar: mockCookieJar,
        authStateNotifier: authState,
        // Reálný AccountScope nad mock prefs — právě jeho porovnání id
        // rozhoduje o „přepnutí účtu".
        accountScope: AccountScope(),
      );

  /// Cache po úklidu: paměť „cache není" (fail-open), klíč v prefs pryč,
  /// nesouvisející klíč nedotčen.
  Future<void> expectCacheCleared() async {
    expect(cache.hasCache, isFalse);
    expect(cache.isDontUse('garmin'), isFalse); // účet B kartu NEZTRATÍ
    expect(cache.intentFor('garmin'), isNull);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString(PrefKeys.dataSourceIntentsCache), isNull);
    expect(prefs.getString(_unrelatedKey), 'keep-me');
    // Ani další čtení z prefs starou volbu nevzkřísí.
    await cache.reload(force: true);
    expect(cache.hasCache, isFalse);
  }

  setUp(() {
    mockApi = MockAuthApi();
    mockStorage = MockAuthStorage();
    mockCookieJar = MockCookieJar();
    authState = AuthStateNotifier()..setAuthenticated(true);
    when(() => mockStorage.clearAll()).thenAnswer((_) async {});
    when(() => mockCookieJar.deleteAll()).thenAnswer((_) async {});
    when(() => mockStorage.getAccessToken()).thenAnswer((_) async => 'tok');
    when(() => mockApi.logout('tok')).thenAnswer((_) async {});
  });

  tearDown(() => cache.debugSet(null));

  group('🔴 W-5: odhlášení maže cache záměrů', () {
    test('logout() → paměť i klíč v prefs pryč, ostatní prefs zůstávají',
        () async {
      await seedPrefs();

      await buildRepo().logout();

      await expectCacheCleared();
      // Odhlášení samotné proběhlo celé (nic z úklidu ho nepřeskočilo).
      verify(() => mockStorage.clearAll()).called(1);
      verify(() => mockCookieJar.deleteAll()).called(1);
      expect(authState.isAuthenticated, isFalse);
    });

    test('forceLogout() (interceptor po selhání refreshe) → totéž', () async {
      await seedPrefs();

      await buildRepo().forceLogout();

      await expectCacheCleared();
      verify(() => mockStorage.clearAll()).called(1);
      expect(authState.isAuthenticated, isFalse);
    });

    test('purgeLocalAccountData() (smazání účtu) → totéž', () async {
      await seedPrefs();

      await buildRepo().purgeLocalAccountData();

      await expectCacheCleared();
      verify(() => mockStorage.clearAll()).called(1);
      expect(authState.isAuthenticated, isFalse);
    });
  });

  group('🔴 W-5: přepnutí účtu maže cache záměrů', () {
    test('login() jiného účtu (uložené id 1, JWT sub 2) → cache pryč',
        () async {
      await seedPrefs(storedAccountId: 1);
      final tokenB = _jwtWithSub('2');
      when(() => mockApi.login(email: 'b@b.c', password: 'p'))
          .thenAnswer((_) async => tokenB);
      when(() => mockStorage.saveAccessToken(tokenB)).thenAnswer((_) async {});

      await buildRepo().login(email: 'b@b.c', password: 'p');

      await expectCacheCleared();
      // Přihlášení doběhlo: token uložen, aktivní účet je teď 2.
      verify(() => mockStorage.saveAccessToken(tokenB)).called(1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('active_account_user_id'), 2);
      expect(authState.isAuthenticated, isTrue);
    });

    test('⭐ login() TÉHOŽ účtu (id 1 → sub 1) cache NEMAŽE', () async {
      // Vlastní volba uživatele se nesmí ztratit jen tím, že se znovu
      // přihlásil (auto-login / obnova session bez logoutu).
      await seedPrefs(storedAccountId: 1);
      final tokenA = _jwtWithSub('1');
      when(() => mockApi.login(email: 'a@b.c', password: 'p'))
          .thenAnswer((_) async => tokenA);
      when(() => mockStorage.saveAccessToken(tokenA)).thenAnswer((_) async {});

      await buildRepo().login(email: 'a@b.c', password: 'p');

      expect(cache.hasCache, isTrue);
      expect(cache.isDontUse('garmin'), isTrue);
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getString(PrefKeys.dataSourceIntentsCache),
        jsonEncode(<String, String>{'garmin': 'dont_use'}),
      );
      expect(prefs.getInt('active_account_user_id'), 1);
    });

    test('první běh featury (uložené id null) NEWIPUJE — jen uloží id',
        () async {
      // Zrcadlí kontrakt `_reconcileAccount`: chráníme stávajícího jediného
      // uživatele; bez uloženého id se přepnutí nedá poznat → nic nemazat.
      await seedPrefs();
      final tokenA = _jwtWithSub('1');
      when(() => mockApi.login(email: 'a@b.c', password: 'p'))
          .thenAnswer((_) async => tokenA);
      when(() => mockStorage.saveAccessToken(tokenA)).thenAnswer((_) async {});

      await buildRepo().login(email: 'a@b.c', password: 'p');

      expect(cache.hasCache, isTrue);
      expect(cache.isDontUse('garmin'), isTrue);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('active_account_user_id'), 1);
    });
  });
}
