/// Katalog „Čím léčím hypoglykémii" — REST klient pro `/api/v1/rescue/items`.
///
/// Vzor: [PenConfigsApiClient] — hloupý klient (mapování RescueItem ⇄ JSON dělá
/// `RescueCatalogService`), vše user-scoped na serveru přes JWT interceptor.
library;

import 'package:dio/dio.dart';

class RescueItemsApiClient {
  RescueItemsApiClient({required this.dio});

  final Dio dio;

  static const _path = '/api/v1/rescue/items';

  /// GET → `{items: [...], suggestions: [...]}`.
  ///
  /// `items` = co si uživatel uložil, `suggestions` = předvyplněné návrhy,
  /// které se na serveru NESEEDUJÍ (řádek vznikne až uložením). Odpověď v
  /// jiném tvaru (starší server) → prázdné seznamy, ne výjimka.
  Future<({List<Map<String, dynamic>> items, List<Map<String, dynamic>> suggestions})>
      list() async {
    final response = await dio.get<dynamic>(_path);
    final data = response.data;
    if (data is! Map) return (items: const <Map<String, dynamic>>[], suggestions: const <Map<String, dynamic>>[]);
    return (
      items: _rows(data['items']),
      suggestions: _rows(data['suggestions']),
    );
  }

  /// PUT → upsert celé sady (idempotentně dle `item_key`).
  /// Položka, která v těle chybí, se NEMAŽE (mazání jen přes [delete]).
  Future<List<Map<String, dynamic>>> putAll(
    List<Map<String, dynamic>> items,
  ) async {
    final response = await dio.put<dynamic>(_path, data: {'items': items});
    return _rows(response.data);
  }

  /// DELETE `{item_key}` → soft delete. Historické záznamy léčby se NEMĚNÍ
  /// (mají vlastní snapshot gramáže i typu cukru).
  Future<void> delete(String itemKey) async {
    await dio.delete<dynamic>('$_path/${Uri.encodeComponent(itemKey)}');
  }

  static List<Map<String, dynamic>> _rows(dynamic data) {
    if (data is! List) return const <Map<String, dynamic>>[];
    return data
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }
}
