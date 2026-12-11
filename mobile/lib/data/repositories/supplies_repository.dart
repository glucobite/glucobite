/// Hlídání zásob — repozitář nad SuppliesApiClient. Vzor: ProfileRepository.
library;
import 'package:mobile/data/remote/supplies_api_client.dart';
import 'package:uuid/uuid.dart';

/// PA-P5 / V4-9: nový klíč idempotence JEDNÉ operace se zásobou
/// (`<druh>:<uuid v4>`, ≤ 100 znaků = strop serveru). Vzniká jednou pro
/// ťuknutí / výměnu; „Zkusit znovu" posílá TENTÝŽ klíč ⇒ server při
/// ztracené odpovědi neodečte ani nepřičte podruhé.
String novyKlicZasob(String druh) => 'supply-$druh:${const Uuid().v4()}';

class SuppliesRepository {
  SuppliesRepository({required this.apiClient});

  final SuppliesApiClient apiClient;

  Future<List<Map<String, dynamic>>> list() => apiClient.list();

  Future<Map<String, dynamic>> create(Map<String, dynamic> fields) =>
      apiClient.create(fields);

  Future<Map<String, dynamic>> update(int id, Map<String, dynamic> fields) =>
      apiClient.update(id, fields);

  Future<void> delete(int id) => apiClient.delete(id);

  /// PA-P5 / V4-9: [idempotencyKey] viz [SuppliesApiClient.consume].
  Future<Map<String, dynamic>> consume(int id, {String? idempotencyKey}) =>
      apiClient.consume(id, idempotencyKey: idempotencyKey);

  /// PA-P5 / V4-9: [idempotencyKey] viz [SuppliesApiClient.restock].
  Future<Map<String, dynamic>> restock(
    int id, {
    double amount = 1,
    String? idempotencyKey,
  }) =>
      apiClient.restock(id, amount: amount, idempotencyKey: idempotencyKey);
}
