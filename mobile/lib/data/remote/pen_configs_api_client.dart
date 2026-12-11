/// M3-003 Vlna D: serverová ZÁLOHA konfigurace per — REST klient pro
/// `/api/v1/pens/configs`.
///
/// Vzor: [SuppliesApiClient] — hloupý klient (mapování PenConfig ⇄ JSON dělá
/// `PenConfigSyncService`), vše user-scoped na serveru přes JWT interceptor.
library;

import 'package:dio/dio.dart';

class PenConfigsApiClient {
  PenConfigsApiClient({required this.dio});

  final Dio dio;

  static const _path = '/api/v1/pens/configs';

  /// GET /api/v1/pens/configs → poslední nahlášený stav per (bez smazaných).
  Future<List<Map<String, dynamic>>> list() async {
    final response = await dio.get<dynamic>(_path);
    final data = response.data;
    if (data is! List) return const [];
    return data
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }

  /// PUT /api/v1/pens/configs → upsert celé sady (idempotentně dle `pen_id`).
  /// Pero, které v těle chybí, server NEMAŽE (mazání jen přes [delete]).
  Future<List<Map<String, dynamic>>> putAll(
    List<Map<String, dynamic>> pens,
  ) async {
    final response = await dio.put<dynamic>(_path, data: {'pens': pens});
    final data = response.data;
    if (data is! List) return const [];
    return data
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }

  /// DELETE /api/v1/pens/configs/{pen_id} → soft delete (tombstone).
  Future<void> delete(String penId) async {
    await dio.delete<dynamic>('$_path/${Uri.encodeComponent(penId)}');
  }
}
