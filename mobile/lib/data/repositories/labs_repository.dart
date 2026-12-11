/// Karta pacienta / Labs — repozitář nad LabsApiClient. Vzor: SuppliesRepository.
/// Server-authoritative (žádná Drift cache); UI fetchuje přímo z API.
library;
import 'package:mobile/data/remote/labs_api_client.dart';

class LabsRepository {
  LabsRepository({required this.apiClient});

  final LabsApiClient apiClient;

  Future<List<Map<String, dynamic>>> catalog() => apiClient.catalog();

  Future<List<Map<String, dynamic>>> listResults({String? testCode}) =>
      apiClient.listResults(testCode: testCode);

  Future<Map<String, dynamic>> createResult(Map<String, dynamic> fields) =>
      apiClient.createResult(fields);

  Future<Map<String, dynamic>> updateResult(int id, Map<String, dynamic> fields) =>
      apiClient.updateResult(id, fields);

  Future<void> deleteResult(int id) => apiClient.deleteResult(id);

  Future<List<Map<String, dynamic>>> listDocuments() => apiClient.listDocuments();

  Future<Map<String, dynamic>> uploadDocument({
    required String filePath,
    required String kind,
    String? takenAt,
    int? linkedLabId,
  }) =>
      apiClient.uploadDocument(
        filePath: filePath,
        kind: kind,
        takenAt: takenAt,
        linkedLabId: linkedLabId,
      );

  Future<List<int>> downloadDocument(int id) => apiClient.downloadDocument(id);

  Future<void> deleteDocument(int id) => apiClient.deleteDocument(id);
}
