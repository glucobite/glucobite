/// Životnost CGM senzoru — REST klient pro `/api/v1/sensors/sessions`.
///
/// Vzor: [PenConfigsApiClient] — hloupý klient (mapování `SensorSession` ⇄ JSON
/// dělá `SensorSessionService`), vše user-scoped na serveru přes JWT interceptor.
library;

import 'package:dio/dio.dart';

class SensorSessionsApiClient {
  SensorSessionsApiClient({required this.dio});

  final Dio dio;

  static const _path = '/api/v1/sensors/sessions';

  /// GET /api/v1/sensors/sessions → sessions (nejnovější první, bez smazaných).
  Future<List<Map<String, dynamic>>> list({int limit = 20}) async {
    final response = await dio.get<dynamic>(
      _path,
      queryParameters: <String, dynamic>{'limit': limit},
    );
    final data = response.data;
    if (data is! List) return const [];
    return data
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }

  /// PUT /api/v1/sensors/sessions → upsert sady (idempotentně dle
  /// `client_session_id`). Session, která v těle chybí, se NEMAŽE.
  Future<List<Map<String, dynamic>>> putAll(
    List<Map<String, dynamic>> sessions,
  ) async {
    final response = await dio.put<dynamic>(
      _path,
      data: <String, dynamic>{'sessions': sessions},
    );
    final data = response.data;
    if (data is! List) return const [];
    return data
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }

  /// DELETE /api/v1/sensors/sessions/{client_session_id} → soft delete.
  Future<void> delete(String clientSessionId) async {
    await dio.delete<dynamic>(
      '$_path/${Uri.encodeComponent(clientSessionId)}',
    );
  }

  /// GET /api/v1/sensors/sessions/detected → NÁVRH z LibreLinkUp.
  /// Server jen čte, co poller zapsal do `libre_connections` — nic nezakládá.
  Future<Map<String, dynamic>?> detected() async {
    final response = await dio.get<dynamic>('$_path/detected');
    final data = response.data;
    if (data is! Map) return null;
    return Map<String, dynamic>.from(data);
  }
}
