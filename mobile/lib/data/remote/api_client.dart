import 'dart:io';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:dio_cookie_manager/dio_cookie_manager.dart';
import 'package:path_provider/path_provider.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/data/remote/interceptors/auth_interceptor.dart';
import 'package:mobile/data/remote/interceptors/error_telemetry_interceptor.dart';

class ApiClient {
  ApiClient._({
    required this.dio,
    required this.cookieJar,
  });

  final Dio dio;
  final PersistCookieJar cookieJar;

  static Future<ApiClient> create({
    required AuthInterceptor authInterceptor,
  }) async {
    final dir = await getApplicationDocumentsDirectory();
    final cookiePath = '${dir.path}/.cookies/';
    await Directory(cookiePath).create(recursive: true);

    final cookieJar = PersistCookieJar(
      storage: FileStorage(cookiePath),
    );

    final dio = Dio(
      BaseOptions(
        baseUrl: ServerConfig.baseUrlProDio,
        connectTimeout: ApiConstants.connectTimeout,
        receiveTimeout: ApiConstants.receiveTimeout,
        contentType: 'application/json',
      ),
    );

    // ⭐ „Tvůj server“: změna adresy přepne i tohle Dio (jedno místo).
    ServerConfig.pripojDio(dio);
    dio.interceptors.add(CookieManager(cookieJar));
    dio.interceptors.add(authInterceptor);
    // Diagnostická telemetrie (2026-08): zachytávej HTTP 4xx/5xx a síťová
    // selhání. ZÁMĚRNĚ AŽ ZA AuthInterceptorem — 401, které se vyřeší
    // refreshem, se tak do telemetrie vůbec nedostanou. Jen zapisuje do
    // lokální fronty (žádná síť v onError) a chybu vždy propustí dál.
    dio.interceptors.add(ErrorTelemetryInterceptor());

    return ApiClient._(dio: dio, cookieJar: cookieJar);
  }

  /// Test-only constructor — no file I/O.
  static ApiClient createForTest({
    required Dio dio,
    required PersistCookieJar cookieJar,
  }) {
    return ApiClient._(dio: dio, cookieJar: cookieJar);
  }
}
