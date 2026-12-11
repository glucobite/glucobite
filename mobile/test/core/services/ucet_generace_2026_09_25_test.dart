import 'dart:async';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';

/// V1-C (audit 2026-09-25): generace účtu, auto-login, pull nastavení.
///
/// ⭐ M28 — `tryAutoLogin` smí uklízet (smazat přihlášení, zastavit
///   monitoring) JEN když server obnovu prokazatelně odmítl (401/403).
///   Timeout / síť / 5xx ⇒ `false` bez mazání. Pozdě doběhnutý pokus po
///   ručním přihlášení ⇒ ⛔ nic neuklidí ani nepřepíše token.
/// ⭐ M42 — pull nastavení zachycený pro účet A se po přepnutí na účet B
///   ⛔ nesmí zapsat (Petrův vypnutý hypo alarm by se tiše vypnul Janě).
/// ⭐ `AccountScope.generation` se zvýší při login / logout / přepnutí.
///
///     cd mobile && flutter test test/core/services/ucet_generace_2026_09_25_test.dart
class _MockAuthApi extends Mock implements AuthApi {}

class _MockAuthStorage extends Mock implements AuthStorage {}

class _MockCookieJar extends Mock implements PersistCookieJar {}

class _MockDio extends Mock implements Dio {}

class _MockUserSettings extends Mock implements UserSettingsService {}

const _okno = Duration(days: 7);

DioException _odmitnuto(int kod) => DioException(
      requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
      type: DioExceptionType.badResponse,
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
        statusCode: kod,
      ),
    );

DioException _timeout() => DioException(
      requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
      type: DioExceptionType.connectionTimeout,
    );

Response<Map<String, dynamic>> _nastaveni(Map<String, dynamic> s) =>
    Response<Map<String, dynamic>>(
      requestOptions: RequestOptions(path: '/api/v1/app-settings'),
      statusCode: 200,
      data: <String, dynamic>{'settings': s},
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ M28 — tryAutoLogin uklízí jen při 401/403', () {
    late _MockAuthApi api;
    late _MockAuthStorage storage;
    late _MockCookieJar jar;
    late AuthRepositoryImpl repo;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      api = _MockAuthApi();
      storage = _MockAuthStorage();
      jar = _MockCookieJar();
      repo = AuthRepositoryImpl(
        authApi: api,
        authStorage: storage,
        cookieJar: jar,
      );
      when(() => storage.isLoggedInWithin(_okno)).thenAnswer((_) async => true);
      when(() => storage.clearAll()).thenAnswer((_) async {});
      when(() => storage.saveAccessToken(any())).thenAnswer((_) async {});
      when(() => jar.deleteAll()).thenAnswer((_) async {});
    });

    /// Svědek „monitoring se zastavil": `_forceCleanup` →
    /// `BackgroundCgmService.rememberEnabledAndStop` zapíše tenhle klíč.
    Future<bool> monitoringZastaven() async {
      final prefs = await SharedPreferences.getInstance();
      return prefs.containsKey(BackgroundCgmService.prefKeyReenableAfterLogin);
    }

    test('⭐ 2× timeout ⇒ false, přihlášení i monitoring ZŮSTANOU', () async {
      // Modelová situace M28: po aktualizaci telefonu appka skončí na
      // přihlášení, síť zrovna nejde ⇒ dnes odhlášení + zastavený CGM.
      when(() => api.refresh()).thenThrow(_timeout());

      final ok = await repo.tryAutoLogin();

      expect(ok, isFalse);
      verify(() => api.refresh()).called(2);
      verifyNever(() => storage.clearAll());
      verifyNever(() => jar.deleteAll());
      expect(
        await monitoringZastaven(),
        isFalse,
        reason: '⛔ Dočasná chyba sítě nesmí zastavit hlídání glykémie.',
      );
    });

    test('⭐ 2× 503 ⇒ false bez úklidu (5xx je dočasné)', () async {
      when(() => api.refresh()).thenThrow(_odmitnuto(503));

      final ok = await repo.tryAutoLogin();

      expect(ok, isFalse);
      verifyNever(() => storage.clearAll());
      verifyNever(() => jar.deleteAll());
    });

    test('⭐ 401 a pak timeout ⇒ bez úklidu (odmítnutí není prokázané 2×)',
        () async {
      var volani = 0;
      when(() => api.refresh()).thenAnswer((_) {
        volani++;
        return Future<String>.error(volani == 1 ? _odmitnuto(401) : _timeout());
      });

      final ok = await repo.tryAutoLogin();

      expect(ok, isFalse);
      verifyNever(() => storage.clearAll());
    });

    test('2× 401 ⇒ úklid proběhne (pozitivní kontrola — měřidlo umí zčervenat)',
        () async {
      when(() => api.refresh()).thenThrow(_odmitnuto(401));

      final ok = await repo.tryAutoLogin();

      expect(ok, isFalse);
      verify(() => storage.clearAll()).called(1);
      verify(() => jar.deleteAll()).called(1);
      expect(await monitoringZastaven(), isTrue);
    });

    test('2× 403 ⇒ úklid proběhne', () async {
      when(() => api.refresh()).thenThrow(_odmitnuto(403));

      await repo.tryAutoLogin();

      verify(() => storage.clearAll()).called(1);
    });

    test('⭐ pozdní 2× 401 PO ručním přihlášení ⇒ nová session zůstane',
        () async {
      // LoginPage má na tryAutoLogin `.timeout(10 s)`, který Future
      // nezruší ⇒ člověk se mezitím přihlásí ručně a starý pokus doběhne.
      final drzena = Completer<String>();
      final zavolano = Completer<void>();
      var volani = 0;
      when(() => api.refresh()).thenAnswer((_) {
        volani++;
        if (volani == 1) {
          zavolano.complete();
          return drzena.future;
        }
        return Future<String>.error(_odmitnuto(401));
      });
      when(
        () => api.login(
          email: any(named: 'email'),
          password: any(named: 'password'),
        ),
      ).thenAnswer((_) async => 'novy_tok');

      final pokus = repo.tryAutoLogin();
      await zavolano.future;
      await repo.login(email: 'a@b.c', password: 'x');
      drzena.completeError(_odmitnuto(401));

      expect(await pokus, isFalse);
      verify(() => storage.saveAccessToken('novy_tok')).called(1);
      verifyNever(() => storage.clearAll());
      verifyNever(() => jar.deleteAll());
    });

    test('⭐ pozdní ÚSPĚCH obnovy po ručním přihlášení ⇒ ⛔ nepřepíše token',
        () async {
      final drzena = Completer<String>();
      final zavolano = Completer<void>();
      when(() => api.refresh()).thenAnswer((_) {
        zavolano.complete();
        return drzena.future;
      });
      when(
        () => api.login(
          email: any(named: 'email'),
          password: any(named: 'password'),
        ),
      ).thenAnswer((_) async => 'novy_tok');

      final pokus = repo.tryAutoLogin();
      await zavolano.future;
      await repo.login(email: 'a@b.c', password: 'x');
      drzena.complete('stary_tok');

      expect(await pokus, isFalse);
      verifyNever(() => storage.saveAccessToken('stary_tok'));
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ AccountScope.generation', () {
    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
    });

    test('login() zvýší generaci', () async {
      final api = _MockAuthApi();
      final storage = _MockAuthStorage();
      final repo = AuthRepositoryImpl(
        authApi: api,
        authStorage: storage,
        cookieJar: _MockCookieJar(),
      );
      when(() => api.login(email: 'a@b.c', password: 'p'))
          .thenAnswer((_) async => 'tok');
      when(() => storage.saveAccessToken('tok')).thenAnswer((_) async {});

      final pred = AccountScope.currentGeneration;
      await repo.login(email: 'a@b.c', password: 'p');

      expect(AccountScope.currentGeneration, greaterThan(pred));
    });

    test('logout() zvýší generaci', () async {
      final storage = _MockAuthStorage();
      final jar = _MockCookieJar();
      final repo = AuthRepositoryImpl(
        authApi: _MockAuthApi(),
        authStorage: storage,
        cookieJar: jar,
      );
      when(() => storage.getAccessToken()).thenAnswer((_) async => null);
      when(() => storage.clearAll()).thenAnswer((_) async {});
      when(() => jar.deleteAll()).thenAnswer((_) async {});

      final pred = AccountScope.currentGeneration;
      await repo.logout();

      expect(AccountScope.currentGeneration, greaterThan(pred));
    });

    test('přepnutí id zvýší generaci, stejné id ne', () async {
      final scope = AccountScope();
      await scope.setActiveAccountUserId(1);
      final g = scope.generation;

      await scope.setActiveAccountUserId(1);
      expect(scope.generation, g, reason: '⛔ Týž účet nesmí rušit sám sebe.');

      await scope.setActiveAccountUserId(2);
      expect(scope.generation, g + 1);
      expect(scope.isCurrentGeneration(g), isFalse);
      expect(AccountScope.isCurrent(g + 1), isTrue);
    });

    test('generace je sdílená mezi instancemi a hlásí změnu posluchačům', () {
      final a = AccountScope();
      final b = AccountScope();
      var hlaseni = 0;
      void posluchac() => hlaseni++;
      AccountScope.generationListenable.addListener(posluchac);
      addTearDown(
        () => AccountScope.generationListenable.removeListener(posluchac),
      );

      final nova = AccountScope.bumpGeneration('test');

      expect(a.generation, nova);
      expect(b.generation, nova);
      expect(AccountScope.currentGeneration, nova);
      expect(hlaseni, 1);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ M42 — pull nastavení neprojde do cizího účtu', () {
    late _MockDio dio;
    late _MockUserSettings settings;
    late AppSettingsSyncService service;

    setUp(() {
      dio = _MockDio();
      settings = _MockUserSettings();
      // Secure-storage větev ať se tváří „už vyplněno" — test hlídá prahy.
      // V6-Z (PREDAT V4-5): `pull` od M41 čte `get…Raw` (bez výchozí hodnoty)
      // ⇒ stubovat Raw varianty, jinak by stub pro pull nic nedělal. Varianty
      // s výchozí hodnotou zůstávají — čte je `push` (`_buildSettingsMap`).
      when(settings.getSensorType).thenAnswer((_) async => 'libre2plus');
      when(settings.getPenType).thenAnswer((_) async => 'novopen6');
      when(settings.getGlucoseUnit).thenAnswer((_) async => 'mmol/L');
      when(settings.getSensorTypeRaw).thenAnswer((_) async => 'libre2plus');
      when(settings.getPenTypeRaw).thenAnswer((_) async => 'novopen6');
      when(settings.getGlucoseUnitRaw).thenAnswer((_) async => 'mmol/L');
      service = AppSettingsSyncService(dio: dio, settings: settings);
    });

    /// Přepnutí účtu tak, jak ho dělá appka: `login()` zvýší generaci,
    /// `AccountSwitchCleanup` nastaví příznak mezičasu a `_reconcileAccount`
    /// uloží nové id.
    Future<void> prepniNaJanu() async {
      AccountScope.bumpGeneration('test: login Jany');
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(PrefKeys.accountSwitchedAt, 111);
      await AccountScope().setActiveAccountUserId(2);
    }

    test(
        '⭐ Petrova odpověď dorazí po přepnutí na Janu ⇒ Janě se nic nezapíše, '
        'banner zůstane, další pull Jany proběhne', () async {
      // Petr (id 1) má hypo alarm VYPNUTÝ a práh 3,0.
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 1,
      });
      final drzena = Completer<Response<Map<String, dynamic>>>();
      final zavolano = Completer<void>();
      final odpovedi = <Future<Response<Map<String, dynamic>>> Function()>[
        () {
          zavolano.complete();
          return drzena.future;
        },
        () async => _nastaveni(<String, dynamic>{
              'notif_low_enabled': true,
              'notif_low_threshold': 4.2,
            }),
      ];
      when(() => dio.get<Map<String, dynamic>>(any()))
          .thenAnswer((_) => odpovedi.removeAt(0)());

      final pullPetr = service.pull();
      await zavolano.future;
      await prepniNaJanu();
      drzena.complete(
        _nastaveni(<String, dynamic>{
          'notif_low_enabled': false,
          'notif_low_threshold': 3.0,
        }),
      );

      expect(await pullPetr, 0);
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getBool(PrefKeys.notifLowEnabled),
        isNull,
        reason: '⛔ Petrův vypnutý hypo alarm se NESMÍ zapsat Janě.',
      );
      expect(prefs.getDouble(PrefKeys.notifLowThreshold), isNull);
      expect(
        prefs.getInt(PrefKeys.accountSwitchedAt),
        111,
        reason: '⛔ Banner „po přepnutí účtu" nesmí zhasnout kvůli cizímu '
            'stažení.',
      );
      expect(prefs.getInt(AppSettingsSyncService.prefLastOkAtMs), isNull);
      expect(
        AppSettingsSyncService.readStatus(prefs).thresholdsMayBeDefaults,
        isTrue,
      );

      // Další pull už patří Janě a proběhne.
      final applied = await service.pull();

      expect(applied, 2);
      expect(prefs.getBool(PrefKeys.notifLowEnabled), isTrue);
      expect(prefs.getDouble(PrefKeys.notifLowThreshold), 4.2);
      expect(prefs.getInt(PrefKeys.accountSwitchedAt), isNull);
      expect(prefs.getInt(AppSettingsSyncService.prefLastOkUserId), 2);
      expect(AppSettingsSyncService.readStatus(prefs).isKnownGood, isTrue);
    });

    test('⭐ visící pull Petra NEBLOKUJE pull Jany (single-flight per účet)',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 1,
      });
      final drzena = Completer<Response<Map<String, dynamic>>>();
      final zavolano = Completer<void>();
      final odpovedi = <Future<Response<Map<String, dynamic>>> Function()>[
        () {
          zavolano.complete();
          return drzena.future;
        },
        () async => _nastaveni(<String, dynamic>{'notif_low_threshold': 4.2}),
      ];
      when(() => dio.get<Map<String, dynamic>>(any()))
          .thenAnswer((_) => odpovedi.removeAt(0)());

      final pullPetr = service.pull();
      await zavolano.future;
      await prepniNaJanu();

      // Dnes: `if (_pulling) return 0;` ⇒ Jana nedostane nic.
      final appliedJana = await service.pull();
      expect(appliedJana, 1);

      drzena.complete(
        _nastaveni(<String, dynamic>{'notif_low_threshold': 3.0}),
      );
      expect(await pullPetr, 0);

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(PrefKeys.notifLowThreshold), 4.2);
      expect(prefs.getInt(AppSettingsSyncService.prefLastOkUserId), 2);
      verify(() => dio.get<Map<String, dynamic>>(any())).called(2);
    });

    test('chyba Petrova pullu po přepnutí ⇒ ⛔ žádný marker chyby Janě',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 1,
      });
      final drzena = Completer<Response<Map<String, dynamic>>>();
      final zavolano = Completer<void>();
      when(() => dio.get<Map<String, dynamic>>(any())).thenAnswer((_) {
        zavolano.complete();
        return drzena.future;
      });

      final pullPetr = service.pull();
      await zavolano.future;
      await prepniNaJanu();
      drzena.completeError(
        DioException(
          requestOptions: RequestOptions(path: '/api/v1/app-settings'),
          type: DioExceptionType.receiveTimeout,
        ),
      );

      expect(await pullPetr, 0);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(AppSettingsSyncService.prefFailures), isNull);
      expect(prefs.getString(AppSettingsSyncService.prefLastErrorCode), isNull);
    });

    test('bez přepnutí účtu pull zapisuje jako dřív (kontrola, že guard '
        'neblokuje vše)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 1,
      });
      when(() => dio.get<Map<String, dynamic>>(any())).thenAnswer(
        (_) async => _nastaveni(<String, dynamic>{'notif_low_threshold': 3.5}),
      );

      final applied = await service.pull();

      final prefs = await SharedPreferences.getInstance();
      expect(applied, 1);
      expect(prefs.getDouble(PrefKeys.notifLowThreshold), 3.5);
      expect(prefs.getInt(AppSettingsSyncService.prefLastOkUserId), 1);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ M42 — marker „stáhlo se" platí jen pro svůj účet', () {
    test('marker účtu 1 ⛔ neplatí pro aktivní účet 2', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AppSettingsSyncService.prefLastOkAtMs: 1000,
        AppSettingsSyncService.prefLastAttemptAtMs: 1000,
        AppSettingsSyncService.prefLastOkUserId: 1,
        AccountScope.prefKeyActiveAccountUserId: 2,
      });
      final prefs = await SharedPreferences.getInstance();

      final stav = AppSettingsSyncService.readStatus(prefs);

      expect(stav.isKnownGood, isFalse);
      expect(stav.state, AppSettingsRestoreState.problem);
      expect(stav.lastOkAt, isNull);
    });

    test('marker téhož účtu platí', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AppSettingsSyncService.prefLastOkAtMs: 1000,
        AppSettingsSyncService.prefLastOkUserId: 2,
        AccountScope.prefKeyActiveAccountUserId: 2,
      });
      final prefs = await SharedPreferences.getInstance();

      expect(AppSettingsSyncService.readStatus(prefs).isKnownGood, isTrue);
    });

    test('starší instalace bez účtu u markeru ⇒ marker platí (kompatibilita)',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AppSettingsSyncService.prefLastOkAtMs: 1000,
        AccountScope.prefKeyActiveAccountUserId: 2,
      });
      final prefs = await SharedPreferences.getInstance();

      expect(AppSettingsSyncService.readStatus(prefs).isKnownGood, isTrue);
    });
  });
}
