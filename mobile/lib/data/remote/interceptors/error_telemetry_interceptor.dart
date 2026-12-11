import 'dart:async';

import 'package:dio/dio.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/data/remote/interceptors/http_conflict_policy.dart';

/// Diagnostická telemetrie (2026-08): zachyť KAŽDOU chybu API vrstvy.
///
/// PROČ: nejdražší nedávná ztráta času bylo HTTP 422, které vidělo jen oko
/// uživatele na displeji — nikam se nelogovalo. Interceptor visí na Dio, takže
/// se to nedá „zapomenout" na jednotlivých voláních: co projde přes
/// `ApiClient.dio`, je pokryté.
///
/// ŽELEZNÁ PRAVIDLA
///  * **Nic nezdrží ani nezmění.** `onError` VŽDY zavolá `handler.next(err)`
///    a zápis do telemetrie je fire-and-forget do lokální fronty (žádná síť).
///  * **Nezacyklí se.** Vlastní ingest telemetrie neposílá Dio (jde přes
///    balíček `http`), ale pro jistotu se cesta telemetrie i crash-reportu
///    přeskakuje explicitně.
///  * **Bez PHI.** Odesílá se jen šablona cesty, metoda, stavový kód a
///    REDAGOVANÝ výřez těla odpovědi (kde je česká hláška). Redakci dělá
///    `ErrorTelemetry` (a server ji dělá ještě jednou).
///  * **401 se nezaznamenává** — vyprší token, `AuthInterceptor` ho obnoví a
///    request zopakuje. Byl by to nejčastější a nejméně užitečný záznam.
///  * **Očekávaný 409 (duplicitní push) se ZAPÍŠE, ale do vlastního kbelíku.**
///    ⛔ Nezahazuje se. Rozhoduje se podle ENDPOINTU, ⛔ ne podle čísla kódu —
///    celé pravidlo i inventura endpointů je v `http_conflict_policy.dart`
///    (⛔ `/api/v1/consents` zůstává VŽDY plnou chybou).
///
/// ⚠️ Pořadí: přidávat AŽ ZA `AuthInterceptor`, aby se do telemetrie
/// nedostaly 401, které se úspěšně vyřešily refreshem.
class ErrorTelemetryInterceptor extends Interceptor {
  ErrorTelemetryInterceptor({ErrorTelemetry? telemetry})
      : _telemetry = telemetry ?? ErrorTelemetry.instance;

  final ErrorTelemetry _telemetry;

  /// Cesty, které se NIKDY nelogují (prevence smyčky a šumu).
  static const _skipPaths = <String>{
    ApiConstants.appErrorsPath,
    ApiConstants.crashReportPath,
    ApiConstants.refreshPath,
  };

  /// Kolik znaků těla odpovědi si vezmeme (server má vlastní strop).
  static const int _maxBodyChars = 600;

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    try {
      _maybeRecord(err);
    } catch (_) {
      // Telemetrie se nikdy nesmí stát důvodem, proč request selže jinak.
    }
    handler.next(err);
  }

  void _maybeRecord(DioException err) {
    final path = err.requestOptions.path;
    for (final skip in _skipPaths) {
      if (path.contains(skip)) return;
    }
    final status = err.response?.statusCode;
    // 401 řeší AuthInterceptor refreshem; 426 je force-update (má vlastní UI).
    if (status == 401 || status == 426) return;

    // ⭐ Očekávaný duplicitní push (409 z jmenovitě povoleného endpointu).
    // ⛔ Rozhoduje ENDPOINT, ⛔ ne stavový kód — `/consents` a bolus jsou
    // v `neverExpectedPrefixes` a zůstávají plnou chybou. Fail-safe: cokoli
    // neurčitelného vrací `false`, tedy „chyba jako dosud".
    final expectedDuplicate = HttpConflictPolicy.isExpectedDuplicate(
      statusCode: status,
      method: err.requestOptions.method,
      path: path,
    );

    // Bez odpovědi = síťová chyba (offline, timeout). Ty logujeme taky —
    // „appka nejde" je nejčastější hlášení a tohle je jeho otisk.
    final kind = expectedDuplicate
        ? HttpConflictPolicy.duplicateErrorKind
        : status == null
            ? 'DioException.${err.type.name}'
            : 'DioException.${err.type.name}.$status';

    // Fire-and-forget: zápis jde do SharedPreferences fronty, ne na síť.
    // `unawaited` je tu VĚDOMÉ — interceptor nesmí čekat na I/O.
    unawaited(_telemetry.recordHttpError(
      errorKind: kind,
      method: err.requestOptions.method,
      endpoint: path,
      statusCode: status,
      message: err.message ?? err.error?.toString(),
      responseBody: _bodyExcerpt(err.response?.data),
      stack: err.stackTrace.toString(),
      // `null` = odvoď z kódu jako dosud (⛔ žádná regrese u 400/404/500).
      errorCode:
          expectedDuplicate ? HttpConflictPolicy.duplicateErrorCode : null,
      severity:
          expectedDuplicate ? HttpConflictPolicy.duplicateSeverity : null,
    ),);
  }

  /// Výřez těla odpovědi. Bere se JEN pole s hláškou (`detail` / `message` /
  /// `error`) — zbytek těla může být cokoli, a u zdravotnické appky je
  /// „cokoli" potenciálně PHI.
  ///
  /// ⚠️ **422 z FastAPI je past.** Pydantic v2 vrací
  /// `detail: [{type, loc, msg, input}]` — a `input` je DOSLOVA to, co appka
  /// poslala, tedy klidně glykémie nebo dávka. Proto se z validační chyby
  /// bere jen **`loc` + `type`** (= „které pole a proč"), NIKDY `input` ani
  /// `ctx`. Pro hledání příčiny 422 to stačí a PHI to strukturálně vylučuje.
  static String? _bodyExcerpt(dynamic data) {
    try {
      if (data == null) return null;
      if (data is String) return _clip(data);
      if (data is Map) {
        final detail = data['detail'];
        // Validační chyba (list položek) → jen lokace + typ chyby.
        if (detail is List) {
          final parts = <String>[];
          for (final item in detail) {
            if (item is Map) {
              final loc = item['loc'];
              final type = item['type'];
              final locStr = loc is List ? loc.join('.') : '${loc ?? '?'}';
              parts.add('$locStr:${type ?? '?'}');
            }
          }
          return _clip('validation ${parts.join(" | ")}');
        }
        final msg = detail ?? data['message'] ?? data['error'];
        if (msg is String) return _clip(msg);
        if (msg != null) {
          // Neznámý tvar hlášky → jen klíče, žádné hodnoty.
          return _clip(msg is Map ? 'keys: ${msg.keys.join(",")}' : msg.runtimeType.toString());
        }
        // Neznámý tvar těla → jen KLÍČE, žádné hodnoty (ty by mohly nést data).
        return _clip('keys: ${data.keys.join(",")}');
      }
      // Neznámý typ (List, bytes…) → NEposílat obsah, jen typ.
      return _clip('body type: ${data.runtimeType}');
    } catch (_) {
      return null;
    }
  }

  static String _clip(String s) =>
      s.length <= _maxBodyChars ? s : s.substring(0, _maxBodyChars);
}
