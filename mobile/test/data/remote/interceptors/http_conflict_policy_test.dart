import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/data/remote/interceptors/error_telemetry_interceptor.dart';
import 'package:mobile/data/remote/interceptors/http_conflict_policy.dart';

/// ⭐⭐ **Chybový log je MĚŘIDLO. ⛔ Když do něj teče očekávaný provoz,
/// přestane měřit.**
///
/// 10. 9. 2026 zapadl poplach „1× nová chyba — `_TypeError`" mezi ~40 řádků
/// `DioException.badResponse.409` z duplicitního pushe. Tahle sada hlídá, že
/// se očekávaný duplikát odstěhoval do vlastního kbelíku — a hlavně že se tím
/// ⛔ **nezticha nezahodilo nic, co je skutečná porucha**.
///
/// 🔴🔴 NEJDŮLEŽITĚJŠÍ TEST V SOUBORU: `/api/v1/consents` s 409
/// (`text_hash_mismatch` = uživatel nemůže udělit souhlas) ⛔ MUSÍ zůstat
/// plnou chybou. Kdyby tenhle test zčervenal, ⛔ neupravuj test — vrať kód.
///
///     cd mobile && flutter test test/data/remote/interceptors/http_conflict_policy_test.dart
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ── A) Rozhodovací pravidlo (čistá funkce, bez I/O) ──────────────────────
  group('HttpConflictPolicy.isExpectedDuplicate — rozhoduje ENDPOINT', () {
    bool expected(String method, String path, [int? status = 409]) =>
        HttpConflictPolicy.isExpectedDuplicate(
          statusCode: status,
          method: method,
          path: path,
        );

    test('⭐ POST /api/v1/meals/ + 409 = očekávaný duplikát', () {
      // meal_service.py:110 vrací v těle `id` existujícího jídla PRÁVĚ PROTO,
      // aby si ho klient navázal. Sync to dělá a považuje to za úspěch.
      expect(expected('POST', '/api/v1/meals/'), isTrue);
      expect(expected('POST', '/api/v1/meals'), isTrue, reason: 'bez lomítka');
      expect(expected('post', '/API/v1/Meals/'), isTrue, reason: 'velikost');
      expect(
        expected('POST', 'https://glucobite.example/api/v1/meals/?x=1'),
        isTrue,
        reason: 'absolutní URL + query se normalizují',
      );
    });

    test('🔴🔴 /api/v1/consents + 409 NIKDY není očekávané', () {
      // text_hash_mismatch / stale_or_unknown_version → uživatel NEMŮŽE dát
      // souhlas. To je porucha, ne provoz.
      expect(expected('POST', '/api/v1/consents'), isFalse);
      expect(expected('POST', '/api/v1/consents/'), isFalse);
      expect(expected('POST', '/api/v1/consents/care_analytics/revoke'), isFalse);
      expect(expected('GET', '/api/v1/consents/active'), isFalse);
    });

    test('🔴 /api/v1/bolus-calculator + 409 NIKDY není očekávané', () {
      // expired / inputs_changed / revalidation_required = klinické.
      expect(expected('POST', '/api/v1/bolus-calculator/confirm'), isFalse);
      expect(expected('POST', '/api/v1/bolus-calculator'), isFalse);
    });

    test('⚠️ neznámý endpoint s 409 = CHYBA (fail-safe)', () {
      expect(expected('POST', '/api/v1/neco-noveho'), isFalse);
      expect(expected('POST', '/api/v1/garmin/connect'), isFalse);
      expect(expected('POST', '/api/v1/meal-categories/'), isFalse);
      expect(expected('PUT', '/api/v1/meal-categories/7'), isFalse);
    });

    test('🪤 /api/v1/meal-events/ NENÍ na allowlistu (kontrakt je idempotentní)',
        () {
      // routers/meal_events.py:43 — duplicitní idempotency_key vrátí existující
      // záznam, NE 409. Kdyby 409 přišel, změnil se kontrakt ⇒ chceme to vidět.
      expect(expected('POST', '/api/v1/meal-events/'), isFalse);
    });

    test('⛔ jiná metoda na povolené cestě = chyba', () {
      expect(expected('GET', '/api/v1/meals/'), isFalse);
      expect(expected('DELETE', '/api/v1/meals/'), isFalse);
      expect(expected('POST', '/api/v1/meals/search'), isFalse);
      expect(expected('POST', '/api/v1/meals/12'), isFalse);
    });

    test('⛔ jiný stavový kód na povolené cestě = chyba', () {
      for (final code in <int?>[400, 404, 422, 500, 503, null]) {
        expect(
          expected('POST', '/api/v1/meals/', code),
          isFalse,
          reason: 'status $code nesmí být duplikát',
        );
      }
    });

    test('prázdná / nečitelná cesta = chyba (fail-safe)', () {
      expect(expected('POST', ''), isFalse);
      expect(expected('POST', '   '), isFalse);
    });
  });

  group('HttpConflictPolicy.normalizePath', () {
    test('query, fragment, host a koncové lomítko jdou pryč', () {
      expect(HttpConflictPolicy.normalizePath('/api/v1/meals/'), '/api/v1/meals');
      expect(
        HttpConflictPolicy.normalizePath('/api/v1/meals/?q=a#b'),
        '/api/v1/meals',
      );
      expect(
        HttpConflictPolicy.normalizePath('https://host.tld/api/v1/meals/'),
        '/api/v1/meals',
      );
      expect(HttpConflictPolicy.normalizePath('api/v1/meals'), '/api/v1/meals');
      expect(HttpConflictPolicy.normalizePath(null), '');
    });
  });

  // ── B) Zapojení v interceptoru (celá cesta až do fronty telemetrie) ───────
  group('ErrorTelemetryInterceptor — co skutečně skončí ve frontě', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('⭐ 409 z duplicitního push endpointu → vlastní kbelík, NEZAHOZENO',
        () async {
      final entry = await _recordOne(
        method: 'POST',
        path: '/api/v1/meals/',
        status: 409,
        body: <String, dynamic>{'id': 42, 'is_active': true},
      );

      expect(entry, isNotNull, reason: '⛔ záznam se NESMÍ ztratit potichu');
      expect(entry!['error_kind'], 'SyncDuplicate.409');
      expect(entry['error_code'], 'sync_duplicate');
      expect(entry['severity'], 'warning');
      expect(entry['http_status'], 409);
      expect(entry['endpoint'], '/api/v1/meals/');
      expect(entry['source'], 'http');
    });

    test('🔴🔴 409 z /api/v1/consents ZŮSTÁVÁ plnou chybou', () async {
      final entry = await _recordOne(
        method: 'POST',
        path: '/api/v1/consents',
        status: 409,
        body: <String, dynamic>{
          'detail': 'consent_version_invalid:text_hash_mismatch:care_analytics',
        },
      );

      expect(entry, isNotNull);
      // ⛔ Přesně to, co se logovalo PŘED touhle změnou — žádný jiný kbelík.
      expect(entry!['error_kind'], 'DioException.badResponse.409');
      expect(entry['error_code'], 'http_409');
      expect(entry['severity'], 'warning');
      expect(entry['http_status'], 409);
      // ⛔ A hlavně: NESMÍ spadnout do kbelíku duplicit.
      expect(entry['error_kind'], isNot(HttpConflictPolicy.duplicateErrorKind));
      expect(entry['error_code'], isNot(HttpConflictPolicy.duplicateErrorCode));
    });

    test('⚠️ 409 z neznámého endpointu → chyba (fail-safe)', () async {
      final entry = await _recordOne(
        method: 'POST',
        path: '/api/v1/neco-noveho',
        status: 409,
        body: <String, dynamic>{'detail': 'conflict'},
      );

      expect(entry, isNotNull);
      expect(entry!['error_kind'], 'DioException.badResponse.409');
      expect(entry['error_code'], 'http_409');
    });

    test('401 a 426 se NEZAZNAMENÁVAJÍ (jako dosud)', () async {
      expect(
        await _recordOne(
          method: 'GET',
          path: '/api/v1/profile/',
          status: 401,
          body: <String, dynamic>{'detail': 'unauthorized'},
        ),
        isNull,
        reason: '401 řeší AuthInterceptor refreshem',
      );
      expect(
        await _recordOne(
          method: 'GET',
          path: '/api/v1/profile/',
          status: 426,
          body: <String, dynamic>{'detail': 'upgrade required'},
        ),
        isNull,
        reason: '426 = force-update, má vlastní UI',
      );
    });

    test('400 / 404 / 500 beze změny', () async {
      final e400 = await _recordOne(
        method: 'POST',
        path: '/api/v1/meals/',
        status: 400,
        body: <String, dynamic>{'detail': 'bad'},
      );
      expect(e400!['error_kind'], 'DioException.badResponse.400');
      expect(e400['error_code'], 'http_400');
      expect(e400['severity'], 'warning');

      final e404 = await _recordOne(
        method: 'POST',
        path: '/api/v1/meal-events/',
        status: 404,
        body: <String, dynamic>{'detail': 'not found'},
      );
      expect(e404!['error_kind'], 'DioException.badResponse.404');
      expect(e404['error_code'], 'http_404');
      expect(e404['severity'], 'warning');

      final e500 = await _recordOne(
        method: 'POST',
        path: '/api/v1/meals/',
        status: 500,
        body: <String, dynamic>{'detail': 'boom'},
      );
      expect(e500!['error_kind'], 'DioException.badResponse.500');
      expect(e500['error_code'], 'http_500');
      expect(e500['severity'], 'error');
    });
  });
}

// ── Nářadí ────────────────────────────────────────────────────────────────

/// Pošle jeden request přes Dio s ostrým `ErrorTelemetryInterceptor`em
/// a vrátí JEDINÝ záznam, který se objevil ve frontě telemetrie
/// (`null` = nezaznamenalo se nic, což je u 401/426 správně).
Future<Map<String, dynamic>?> _recordOne({
  required String method,
  required String path,
  required int status,
  required Object body,
}) async {
  // ⚠️ Fronta je SDÍLENÁ (singleton + prefs) → před každým requestem ji
  // vynulujeme, jinak by druhé volání v témže testu vidělo i ten předchozí
  // záznam a tvrzení „právě jeden" by lhalo.
  SharedPreferences.setMockInitialValues(<String, Object>{});

  final dio = Dio(BaseOptions(baseUrl: ''))
    ..httpClientAdapter = _CannedAdapter(status, body)
    ..interceptors.add(ErrorTelemetryInterceptor());

  try {
    await dio.request<dynamic>(
      path,
      options: Options(method: method),
      data: method == 'GET' ? null : <String, dynamic>{},
    );
  } on DioException catch (_) {
    // očekávané — celý test je o tom, co se při chybě zapíše
  }

  // Zápis je fire-and-forget (`unawaited`) → chvíli počkáme. Nejde o čas, jen
  // o pár otoček event loopu; strop je štědrý, ať to neflakuje pod zátěží.
  final prefs = await SharedPreferences.getInstance();
  for (var i = 0; i < 200; i++) {
    await prefs.reload();
    final raw = prefs.getStringList(ErrorTelemetry.kQueueKey) ?? const <String>[];
    if (raw.isNotEmpty) {
      expect(raw.length, 1, reason: 'test očekává právě jeden záznam');
      return jsonDecode(raw.first) as Map<String, dynamic>;
    }
    await Future<void>.delayed(const Duration(milliseconds: 5));
  }
  return null;
}

/// Adaptér, který na cokoli odpoví předem daným stavem a tělem.
class _CannedAdapter implements HttpClientAdapter {
  _CannedAdapter(this.status, this.body);

  final int status;
  final Object body;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async =>
      ResponseBody.fromString(
        jsonEncode(body),
        status,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>[Headers.jsonContentType],
        },
      );

  @override
  void close({bool force = false}) {}
}
