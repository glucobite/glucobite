/// Hlídání zásob (insulin + senzory) — REST klient pro /api/v1/supplies.
/// Vzor: ProfileApiClient. Vše user-scoped na serveru (JWT interceptor).
library;
import 'package:dio/dio.dart';

class SuppliesApiClient {
  SuppliesApiClient({required this.dio});

  final Dio dio;

  static const _path = '/api/v1/supplies';

  /// GET /api/v1/supplies → seznam zásob + computed status (is_low, days_left…).
  Future<List<Map<String, dynamic>>> list() async {
    final response = await dio.get<dynamic>(_path);
    final data = response.data;
    if (data is! List) return const [];
    return data
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }

  /// POST /api/v1/supplies → vytvoř zásobu, vrací vytvořenou (s computed status).
  Future<Map<String, dynamic>> create(Map<String, dynamic> fields) async {
    final response = await dio.post<Map<String, dynamic>>(_path, data: fields);
    return Map<String, dynamic>.from(response.data!);
  }

  /// PATCH /api/v1/supplies/{id} → partial update, vrací upravenou.
  Future<Map<String, dynamic>> update(int id, Map<String, dynamic> fields) async {
    final response =
        await dio.patch<Map<String, dynamic>>('$_path/$id', data: fields);
    return Map<String, dynamic>.from(response.data!);
  }

  /// DELETE /api/v1/supplies/{id}
  Future<void> delete(int id) async {
    await dio.delete<dynamic>('$_path/$id');
  }

  /// POST /api/v1/supplies/{id}/consume → −1 (výměna senzoru / výměna náplně).
  ///
  /// ⭐ PA-P5 / V4-9 (server HR07, V4-G, migrace 0092): [idempotencyKey] ⇒
  /// hlavička `Idempotency-Key`. Opakování se STEJNÝM klíčem (ztracená
  /// odpověď ⇒ „Zkusit znovu") server neodečte podruhé, vrátí aktuální stav
  /// (`idempotent_replay: true`). Stejný klíč s jinou operací ⇒ 409.
  /// Bez klíče přesně jako dřív; starý server hlavičku ignoruje.
  Future<Map<String, dynamic>> consume(int id, {String? idempotencyKey}) async {
    final response = await dio.post<dynamic>(
      '$_path/$id/consume',
      options: _options(idempotencyKey),
    );
    return Map<String, dynamic>.from(response.data as Map);
  }

  /// POST /api/v1/supplies/{id}/restock → +amount (Doplnil jsem zásoby).
  /// [idempotencyKey] jako u [consume]; stejný klíč s jiným `amount` ⇒ 409.
  Future<Map<String, dynamic>> restock(
    int id, {
    double amount = 1,
    String? idempotencyKey,
  }) async {
    final response = await dio.post<dynamic>(
      '$_path/$id/restock',
      data: {'amount': amount},
      options: _options(idempotencyKey),
    );
    return Map<String, dynamic>.from(response.data as Map);
  }

  static Options? _options(String? idempotencyKey) => idempotencyKey == null
      ? null
      : Options(
          headers: <String, dynamic>{'Idempotency-Key': idempotencyKey},
        );
}
