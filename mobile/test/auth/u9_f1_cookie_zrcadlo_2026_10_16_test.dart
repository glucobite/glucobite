// 🍪 U9-F1-2 (16. 10. 2026, K-U9-2): cookie jar v popředí zahodí refresh
// cookie po `max_age` z loginu, i když server platnost mezitím posunul
// (obnovy z pozadí jdou mimo jar, `background_cgm_service.dart`).
//
// Modelová situace: telefon 30+ dní bez otevření appky, pozadí obnovuje
// zrcadlem ze secure storage a server platnost posouvá (U9). Pak uživatel
// appku otevře: jar cookie nemá ⇒ obnova bez cookie ⇒ 401 × 2 ⇒
// `forceLogout` ⇒ zastaví se i fungující pozadí (hlasitě, ⛔ ne potichu).
//
// Oprava (varianta B, OPRAVY-U9 „U9-F1"): když jar cookie `refresh_token`
// nemá, `AuthApi.refresh` pošle zrcadlo ze secure storage. Po odhlášení je
// jar prázdný (`deleteAll`) a zrcadlo smazané (`AuthStorage.clearAll`)
// ⇒ ⛔ nic se nepošle.
//
// Dnes (na 746ac739) padá: `AuthApi` nemá `cookieJar` /
// `nactiZrcadloRefreshTokenu` a `AuthStorage.getBackgroundRefreshToken`
// neexistuje (kompilace) — a bez nich obnova cookie nepošle ⇒ 401.
//
//     .\scripts\gb.ps1 mobil

import 'dart:convert';
import 'dart:typed_data';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:dio_cookie_manager/dio_cookie_manager.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/remote/interceptors/auth_interceptor.dart';

const _baseUrl = 'https://gb-test.invalid';
const _platny = 'platny-token-v-db';

class _MockSecure extends Mock implements FlutterSecureStorage {}

/// Secure storage v paměti (mocktail) — čte / zapisuje / maže klíče.
_MockSecure _secure(Map<String, String> data) {
  final s = _MockSecure();
  when(() => s.read(key: any(named: 'key')))
      .thenAnswer((i) async => data[i.namedArguments[#key] as String]);
  when(
    () => s.write(key: any(named: 'key'), value: any(named: 'value')),
  ).thenAnswer((i) async {
    final v = i.namedArguments[#value] as String?;
    final k = i.namedArguments[#key] as String;
    if (v == null) {
      data.remove(k);
    } else {
      data[k] = v;
    }
  });
  when(() => s.delete(key: any(named: 'key'))).thenAnswer((i) async {
    data.remove(i.namedArguments[#key] as String);
  });
  return s;
}

/// Server: obnova projde JEN s cookie `refresh_token=<_platny>` (token
/// v DB platí, server platnost posunul) ⇒ 200 + `Set-Cookie`; jinak 401.
/// Chráněný `GET /api/v1/x` ⇒ 401 se starým access tokenem.
class _Server implements HttpClientAdapter {
  final List<String?> cookieObnovy = <String?>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    final json = <String, List<String>>{
      Headers.contentTypeHeader: <String>[Headers.jsonContentType],
    };
    if (options.path == ApiConstants.refreshPath) {
      final cookie = options.headers['cookie'] as String?;
      cookieObnovy.add(cookie);
      if (cookie != null && cookie.contains('refresh_token=$_platny')) {
        return ResponseBody.fromString(
          jsonEncode(<String, Object?>{
            'access_token': 'novy-access',
            'token_type': 'bearer',
          }),
          200,
          headers: <String, List<String>>{
            ...json,
            'set-cookie': <String>[
              'refresh_token=$_platny; Max-Age=2592000; Path=/; '
                  'HttpOnly; Secure; SameSite=Strict',
            ],
          },
        );
      }
      return ResponseBody.fromString(
        '{"detail":"TOKEN_INVALID"}',
        401,
        headers: json,
      );
    }
    return ResponseBody.fromString('{"detail":"x"}', 401, headers: json);
  }

  @override
  void close({bool force = false}) {}
}

/// Jar, ve kterém cookie z loginu „prošla" na straně klienta: uloží se
/// s `expires` v minulosti ⇒ jar ji zahodí (stejně jako po `max_age`).
Future<CookieJar> _jarSProslouCookie() async {
  final jar = CookieJar();
  await jar.saveFromResponse(Uri.parse(_baseUrl), <Cookie>[
    Cookie('refresh_token', _platny)
      ..expires = DateTime.utc(2026, 9, 16, 9, 27)
      ..secure = true
      ..httpOnly = true
      ..path = '/',
  ]);
  return jar;
}

Dio _dio(CookieJar jar, _Server server) {
  final dio = Dio(BaseOptions(baseUrl: _baseUrl));
  dio.httpClientAdapter = server;
  dio.interceptors.add(CookieManager(jar));
  return dio;
}

Future<bool> _jarMaRefresh(CookieJar jar) async {
  final uri = Uri.parse('$_baseUrl${ApiConstants.refreshPath}');
  final cookies = await jar.loadForRequest(uri);
  return cookies.any((c) => c.name == 'refresh_token');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test('prosla_cookie_obnova_posle_zrcadlo_bez_odhlaseni_2026_10_16', () async {
    final jar = await _jarSProslouCookie();
    expect(await _jarMaRefresh(jar), isFalse, reason: 'jar cookie zahodil');

    final secure = <String, String>{
      AuthSecureKeys.accessToken: 'stary-access',
      AuthSecureKeys.backgroundRefreshToken: _platny,
    };
    final authStorage = AuthStorage(storage: _secure(secure));
    final server = _Server();
    final authApi = AuthApi(
      dio: _dio(jar, server),
      cookieJar: jar,
      nactiZrcadloRefreshTokenu: authStorage.getBackgroundRefreshToken,
    );

    var odhlaseno = 0;
    final apiDio = _dio(jar, server);
    apiDio.interceptors.add(
      AuthInterceptor(
        authStorage: authStorage,
        onRefresh: authApi.refresh,
        onLogout: () async => odhlaseno++,
      ),
    );

    // Chráněný požadavek ⇒ 401 ⇒ interceptor obnoví (zopakovaný požadavek
    // jde mimo náš falešný server, jeho výsledek tu nehraje roli).
    try {
      await apiDio.get<dynamic>('/api/v1/x');
    } on DioException catch (_) {}

    expect(server.cookieObnovy, isNotEmpty);
    expect(server.cookieObnovy.first, contains('refresh_token=$_platny'));
    expect(secure[AuthSecureKeys.accessToken], 'novy-access');
    expect(odhlaseno, 0, reason: '⛔ žádný forceLogout');
    // Odpověď s Set-Cookie jar opravila.
    expect(await _jarMaRefresh(jar), isTrue);
  });

  test('cookie_v_jaru_je_zrcadlo_se_neposila_2026_10_16', () async {
    final jar = CookieJar();
    await jar.saveFromResponse(Uri.parse(_baseUrl), <Cookie>[
      Cookie('refresh_token', _platny)
        ..maxAge = 3600
        ..secure = true
        ..path = '/',
    ]);
    final server = _Server();
    final authApi = AuthApi(
      dio: _dio(jar, server),
      cookieJar: jar,
      nactiZrcadloRefreshTokenu: () async => 'jine-zrcadlo',
    );
    expect(await authApi.refresh(), 'novy-access');
    expect(server.cookieObnovy.single, isNot(contains('jine-zrcadlo')));
    expect(server.cookieObnovy.single, contains('refresh_token=$_platny'));
  });

  test('po_odhlaseni_se_zadna_cookie_neposle_2026_10_16', () async {
    final jar = CookieJar();
    await jar.saveFromResponse(Uri.parse(_baseUrl), <Cookie>[
      Cookie('refresh_token', _platny)
        ..maxAge = 3600
        ..secure = true
        ..path = '/',
    ]);
    final secure = <String, String>{
      AuthSecureKeys.accessToken: 'stary-access',
      AuthSecureKeys.backgroundRefreshToken: _platny,
    };
    final authStorage = AuthStorage(storage: _secure(secure));
    final server = _Server();
    final authApi = AuthApi(
      dio: _dio(jar, server),
      cookieJar: jar,
      nactiZrcadloRefreshTokenu: authStorage.getBackgroundRefreshToken,
    );

    // Odhlášení: server `delete_cookie` (Max-Age=0) + lokální úklid
    // (`_forceCleanup`: `AuthStorage.clearAll` a `_cookieJar.deleteAll`).
    await jar.saveFromResponse(Uri.parse(_baseUrl), <Cookie>[
      Cookie('refresh_token', '')
        ..maxAge = 0
        ..path = '/',
    ]);
    await authStorage.clearAll();
    await jar.deleteAll();

    expect(secure.containsKey(AuthSecureKeys.backgroundRefreshToken), isFalse);
    await expectLater(
      authApi.refresh(),
      throwsA(
        isA<DioException>()
            .having((e) => e.response?.statusCode, 'status', 401),
      ),
    );
    final poslano = server.cookieObnovy.single;
    expect(poslano == null || !poslano.contains('refresh_token'), isTrue);
  });

  test('zrcadlo_s_nebezpecnymi_znaky_se_neposle_2026_10_16', () async {
    final server = _Server();
    final jar = CookieJar();
    final authApi = AuthApi(
      dio: _dio(jar, server),
      cookieJar: jar,
      nactiZrcadloRefreshTokenu: () async => 'x; admin=1',
    );
    await expectLater(authApi.refresh(), throwsA(isA<DioException>()));
    final poslano = server.cookieObnovy.single;
    expect(poslano == null || !poslano.contains('admin'), isTrue);
  });

  test('bez_jaru_a_zrcadla_obnova_jako_drive_2026_10_16', () async {
    final server = _Server();
    final jar = CookieJar();
    final authApi = AuthApi(dio: _dio(jar, server));
    await expectLater(authApi.refresh(), throwsA(isA<DioException>()));
    expect(server.cookieObnovy.single, isNull);
  });
}
