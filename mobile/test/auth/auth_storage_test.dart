import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/data/remote/auth_storage.dart';

class MockFlutterSecureStorage extends Mock implements FlutterSecureStorage {}

void main() {
  // GB-017: SharedPreferences se používají jen k odstranění/migraci legacy
  // plaintext tokenů; aktivní tokeny žijí výhradně v secure storage.
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockFlutterSecureStorage mockStorage;
  late AuthStorage authStorage;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    mockStorage = MockFlutterSecureStorage();
    when(() => mockStorage.read(key: any(named: 'key')))
        .thenAnswer((_) async => null);
    when(
      () => mockStorage.write(
        key: any(named: 'key'),
        value: any(named: 'value'),
      ),
    ).thenAnswer((_) async {});
    when(() => mockStorage.delete(key: any(named: 'key')))
        .thenAnswer((_) async {});
    authStorage = AuthStorage(storage: mockStorage);
  });

  group('AuthStorage', () {
    test('saveAccessToken writes token and timestamp', () async {
      when(
        () => mockStorage.write(key: any(named: 'key'), value: any(named: 'value')),
      )
          .thenAnswer((_) async {});

      await authStorage.saveAccessToken('test_token');

      verify(() => mockStorage.write(key: 'access_token', value: 'test_token'))
          .called(1);
      verify(
        () => mockStorage.write(
          key: 'last_login_timestamp',
          value: any(named: 'value'),
        ),
      ).called(1);
    });

    test('getAccessToken returns stored token', () async {
      when(() => mockStorage.read(key: 'access_token'))
          .thenAnswer((_) async => 'my_token');

      final result = await authStorage.getAccessToken();

      expect(result, 'my_token');
    });

    test('getAccessToken returns null when empty', () async {
      when(() => mockStorage.read(key: 'access_token'))
          .thenAnswer((_) async => null);

      final result = await authStorage.getAccessToken();

      expect(result, isNull);
    });

    test('getLastLoginTime parses stored ISO timestamp', () async {
      final now = DateTime.utc(2026, 3, 24, 12, 0, 0);
      when(() => mockStorage.read(key: 'last_login_timestamp'))
          .thenAnswer((_) async => now.toIso8601String());

      final result = await authStorage.getLastLoginTime();

      expect(result, now);
    });

    test('getLastLoginTime returns null when no timestamp', () async {
      when(() => mockStorage.read(key: 'last_login_timestamp'))
          .thenAnswer((_) async => null);

      final result = await authStorage.getLastLoginTime();

      expect(result, isNull);
    });

    test('isLoggedInWithin returns true when within window', () async {
      final recent = DateTime.now().toUtc().subtract(const Duration(days: 1));
      when(() => mockStorage.read(key: 'last_login_timestamp'))
          .thenAnswer((_) async => recent.toIso8601String());

      final result =
          await authStorage.isLoggedInWithin(const Duration(days: 7));

      expect(result, isTrue);
    });

    test('isLoggedInWithin returns false when outside window', () async {
      final old = DateTime.now().toUtc().subtract(const Duration(days: 10));
      when(() => mockStorage.read(key: 'last_login_timestamp'))
          .thenAnswer((_) async => old.toIso8601String());

      final result =
          await authStorage.isLoggedInWithin(const Duration(days: 7));

      expect(result, isFalse);
    });

    test('isLoggedInWithin returns false when no login', () async {
      when(() => mockStorage.read(key: 'last_login_timestamp'))
          .thenAnswer((_) async => null);

      final result =
          await authStorage.isLoggedInWithin(const Duration(days: 7));

      expect(result, isFalse);
    });

    test('clearAll deletes both keys', () async {
      when(() => mockStorage.delete(key: any(named: 'key')))
          .thenAnswer((_) async {});

      await authStorage.clearAll();

      verify(() => mockStorage.delete(key: 'access_token')).called(1);
      verify(() => mockStorage.delete(key: 'last_login_timestamp')).called(1);
      verify(() => mockStorage.delete(key: 'background_refresh_token')).called(1);
    });

    test('background refresh token is stored securely, never in prefs',
        () async {
      await authStorage.saveBackgroundRefreshToken('refresh_secret');

      verify(
        () => mockStorage.write(
          key: 'background_refresh_token',
          value: 'refresh_secret',
        ),
      ).called(1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('bg_refresh_token'), isNull);
      expect(prefs.getString('bg_backend_token'), isNull);
    });

    test('legacy plaintext mirrors migrate once and are deleted', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'bg_backend_token': 'legacy_access',
        'bg_refresh_token': 'legacy_refresh',
      });

      final result = await authStorage.getAccessToken();

      expect(result, 'legacy_access');
      verify(
        () => mockStorage.write(
          key: 'access_token',
          value: 'legacy_access',
        ),
      ).called(1);
      verify(
        () => mockStorage.write(
          key: 'background_refresh_token',
          value: 'legacy_refresh',
        ),
      ).called(1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('bg_backend_token'), isNull);
      expect(prefs.getString('bg_refresh_token'), isNull);
    });

    // ⛔ AUTH-NIGHT (2026-08-30): nečitelné secure storage smaže i BACKGROUND
    // REFRESH TOKEN — tedy jedinou věc, kterou se noční smyčka umí sama
    // zotavit. Bez trvalého příznaku byl tenhle stav NĚMÝ: uživatel se
    // o ztrátě alarmů dozvěděl až po probdělé noci.
    //
    // ⚠️ ZMĚNA 14. 9. 2026 (AUD-04): test tu simuloval poruchu **obyčejnou**
    // `Exception`. To dřív nevadilo, protože úklid se spouštěl na `catch (e)`
    // — na cokoli. ⭐ Teď na TYPU záleží: úklid (a tedy i příznak) patří jen
    // k PROKÁZANÉ poruše trezoru, ⛔ ne k chybě, kterou neumíme zařadit.
    // ⇒ Simulace je nově `PlatformException`, jak to chodí ve skutečnosti.
    test('nečitelné úložiště → TRVALÝ příznak (banner + notifikace), ne ticho',
        () async {
      when(() => mockStorage.read(key: 'access_token'))
          .thenThrow(PlatformException(code: 'BadPaddingException'));
      when(() => mockStorage.delete(key: any(named: 'key')))
          .thenAnswer((_) async {});

      final result = await authStorage.getAccessToken();

      expect(result, isNull);
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(PrefKeys.secureStorageResetAt),
        isNotNull,
        reason: 'příznak musí přežít vyprázdněné secure storage (leží '
            'v SharedPreferences) a rozjet banner i notifikaci',
      );
      verifyNever(() => mockStorage.deleteAll());
    });

    // 🔴 AUD-04 (14. 9. 2026): druhá strana téhož rozhodnutí.
    test('⛔ NEZAŘADITELNÁ chyba ⇒ ⛔ žádný úklid a ⛔ žádný příznak', () async {
      when(() => mockStorage.read(key: 'access_token'))
          .thenThrow(Exception('neco prechodneho'));

      expect(await authStorage.getAccessToken(), isNull);

      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(PrefKeys.secureStorageResetAt),
        isNull,
        reason: '⭐ Příznak rozjede banner „bezpečné úložiště bylo '
            'resetováno". Vyvěsit ho kvůli přechodné chybě, po které se '
            'nic nesmazalo, je ⛔ planý poplach — a varování nad stavem, '
            'který nenastal, je výcvik varování přehlížet.',
      );
      verifyNever(() => mockStorage.deleteAll());
      verifyNever(() => mockStorage.delete(key: any(named: 'key')));
    });

    test('clearAll also removes legacy plaintext token mirrors',
        () async {
      SharedPreferences.setMockInitialValues(
        <String, Object>{'bg_backend_token': 'stale_tok'},
      );
      when(() => mockStorage.delete(key: any(named: 'key')))
          .thenAnswer((_) async {});

      // Sanity: zrcadlo je před odhlášením přítomné.
      final before = await SharedPreferences.getInstance();
      expect(before.getString('bg_backend_token'), 'stale_tok');

      await authStorage.clearAll();

      final after = await SharedPreferences.getInstance();
      expect(after.getString('bg_backend_token'), isNull);
    });
  });
}
