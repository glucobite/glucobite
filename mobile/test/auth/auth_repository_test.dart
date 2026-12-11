import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';

class MockAuthApi extends Mock implements AuthApi {}

class MockAuthStorage extends Mock implements AuthStorage {}

class MockCookieJar extends Mock implements PersistCookieJar {}

void main() {
  late MockAuthApi mockApi;
  late MockAuthStorage mockStorage;
  late MockCookieJar mockCookieJar;
  late AuthRepositoryImpl repo;

  setUp(() {
    mockApi = MockAuthApi();
    mockStorage = MockAuthStorage();
    mockCookieJar = MockCookieJar();
    repo = AuthRepositoryImpl(
      authApi: mockApi,
      authStorage: mockStorage,
      cookieJar: mockCookieJar,
    );
  });

  group('login', () {
    test('calls API and saves token on success', () async {
      when(() => mockApi.login(email: 'a@b.c', password: 'p'))
          .thenAnswer((_) async => 'tok123');
      when(() => mockStorage.saveAccessToken('tok123'))
          .thenAnswer((_) async {});

      await repo.login(email: 'a@b.c', password: 'p');

      verify(() => mockApi.login(email: 'a@b.c', password: 'p')).called(1);
      verify(() => mockStorage.saveAccessToken('tok123')).called(1);
    });

    test('throws DioException on invalid credentials', () async {
      when(() => mockApi.login(email: 'a@b.c', password: 'bad')).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/login'),
          response: Response(
            statusCode: 401,
            requestOptions: RequestOptions(path: '/login'),
          ),
        ),
      );

      expect(
        () => repo.login(email: 'a@b.c', password: 'bad'),
        throwsA(isA<DioException>()),
      );
    });
  });

  group('tryAutoLogin', () {
    test('returns false if last login > 7 days ago', () async {
      when(() => mockStorage.isLoggedInWithin(const Duration(days: 7)))
          .thenAnswer((_) async => false);

      final result = await repo.tryAutoLogin();

      expect(result, isFalse);
      verifyNever(() => mockApi.refresh());
    });

    test('returns true if within 7 days and refresh succeeds', () async {
      when(() => mockStorage.isLoggedInWithin(const Duration(days: 7)))
          .thenAnswer((_) async => true);
      when(() => mockApi.refresh()).thenAnswer((_) async => 'new_tok');
      when(() => mockStorage.saveAccessToken('new_tok'))
          .thenAnswer((_) async {});

      final result = await repo.tryAutoLogin();

      expect(result, isTrue);
      verify(() => mockStorage.saveAccessToken('new_tok')).called(1);
    });

    test('retries once then cleans up on double failure', () async {
      when(() => mockStorage.isLoggedInWithin(const Duration(days: 7)))
          .thenAnswer((_) async => true);
      // M28 / Q0 A: úklid jen při 401/403 — server session prokazatelně
      // odmítl. (Dřív tu byla DioException bez odpovědi = dočasná chyba,
      // která po M28 úklid spouštět NESMÍ; viz sesterský test níž.)
      when(() => mockApi.refresh()).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/refresh'),
          type: DioExceptionType.badResponse,
          response: Response(
            statusCode: 401,
            requestOptions: RequestOptions(path: '/refresh'),
          ),
        ),
      );
      when(() => mockStorage.clearAll()).thenAnswer((_) async {});
      when(() => mockCookieJar.deleteAll()).thenAnswer((_) async {});

      final result = await repo.tryAutoLogin();

      expect(result, isFalse);
      verify(() => mockApi.refresh()).called(2);
      verify(() => mockStorage.clearAll()).called(1);
      verify(() => mockCookieJar.deleteAll()).called(1);
    });

    test('timeout na obou pokusech → false, ale ⛔ BEZ úklidu (M28 / Q0 A)',
        () async {
      // Noc bez signálu: obnova dvakrát vyprší. Uživatel NESMÍ přijít
      // o přihlášení, CGM napojení ani monitoring na pozadí.
      when(() => mockStorage.isLoggedInWithin(const Duration(days: 7)))
          .thenAnswer((_) async => true);
      when(() => mockApi.refresh()).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/refresh'),
          type: DioExceptionType.connectionTimeout,
        ),
      );
      when(() => mockStorage.clearAll()).thenAnswer((_) async {});
      when(() => mockCookieJar.deleteAll()).thenAnswer((_) async {});

      final result = await repo.tryAutoLogin();

      expect(result, isFalse);
      verify(() => mockApi.refresh()).called(2);
      verifyNever(() => mockStorage.clearAll());
      verifyNever(() => mockCookieJar.deleteAll());
    });
  });

  group('logout', () {
    test('calls server then cleans up', () async {
      when(() => mockStorage.getAccessToken())
          .thenAnswer((_) async => 'tok');
      when(() => mockApi.logout('tok')).thenAnswer((_) async {});
      when(() => mockStorage.clearAll()).thenAnswer((_) async {});
      when(() => mockCookieJar.deleteAll()).thenAnswer((_) async {});

      await repo.logout();

      verify(() => mockApi.logout('tok')).called(1);
      verify(() => mockStorage.clearAll()).called(1);
      verify(() => mockCookieJar.deleteAll()).called(1);
    });

    test('cleans up even if server is unreachable', () async {
      when(() => mockStorage.getAccessToken())
          .thenAnswer((_) async => 'tok');
      when(() => mockApi.logout('tok')).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/logout'),
        ),
      );
      when(() => mockStorage.clearAll()).thenAnswer((_) async {});
      when(() => mockCookieJar.deleteAll()).thenAnswer((_) async {});

      await repo.logout();

      verify(() => mockStorage.clearAll()).called(1);
      verify(() => mockCookieJar.deleteAll()).called(1);
    });
  });

  group('isAuthenticated', () {
    test('returns true when token exists', () async {
      when(() => mockStorage.getAccessToken())
          .thenAnswer((_) async => 'tok');

      expect(await repo.isAuthenticated, isTrue);
    });

    test('returns false when no token', () async {
      when(() => mockStorage.getAccessToken())
          .thenAnswer((_) async => null);

      expect(await repo.isAuthenticated, isFalse);
    });
  });
}
