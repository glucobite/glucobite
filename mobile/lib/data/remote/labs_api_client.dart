/// Karta pacienta / Labs — REST klient pro /api/v1/labs.
/// Vzor: SuppliesApiClient / ProfileApiClient. Vše user-scoped na serveru
/// (JWT interceptor sdíleného Dia). Hodnoty = JSON, dokumenty = multipart
/// upload / bytes download (server soubory drží ŠIFROVANĚ).
library;
import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;

class LabsApiClient {
  LabsApiClient({required this.dio});

  final Dio dio;

  static const _base = '/api/v1/labs';

  // ---- katalog markerů (jednotky + ref. rozmezí pro formulář) ----
  /// GET /api/v1/labs/catalog → seznam markerů {code,label,unit,ref_low,
  /// ref_high,category,decimals}. Statická reference (bez PHI).
  Future<List<Map<String, dynamic>>> catalog() async {
    final r = await dio.get<dynamic>('$_base/catalog');
    return _asList(r.data);
  }

  // ---- lab hodnoty ----
  /// GET /api/v1/labs/results (volitelně ?test_code=) → hodnoty (nejnovější první).
  Future<List<Map<String, dynamic>>> listResults({String? testCode}) async {
    final r = await dio.get<dynamic>(
      '$_base/results',
      queryParameters:
          (testCode == null || testCode.isEmpty) ? null : {'test_code': testCode},
    );
    return _asList(r.data);
  }

  /// POST /api/v1/labs/results → vytvoř hodnotu, vrací vytvořenou.
  Future<Map<String, dynamic>> createResult(Map<String, dynamic> fields) async {
    final r = await dio.post<Map<String, dynamic>>('$_base/results', data: fields);
    return Map<String, dynamic>.from(r.data!);
  }

  /// PATCH /api/v1/labs/results/{id} → partial update, vrací upravenou.
  Future<Map<String, dynamic>> updateResult(
      int id, Map<String, dynamic> fields,) async {
    final r = await dio.patch<Map<String, dynamic>>(
        '$_base/results/$id', data: fields,);
    return Map<String, dynamic>.from(r.data!);
  }

  /// DELETE /api/v1/labs/results/{id}
  Future<void> deleteResult(int id) async {
    await dio.delete<dynamic>('$_base/results/$id');
  }

  // ---- dokumenty (šifrované na serveru) ----
  /// GET /api/v1/labs/documents → metadata dokumentů (nejnovější první).
  Future<List<Map<String, dynamic>>> listDocuments() async {
    final r = await dio.get<dynamic>('$_base/documents');
    return _asList(r.data);
  }

  /// POST /api/v1/labs/documents (multipart) → nahraj dokument. Server ho uloží
  /// ŠIFROVANĚ. `filePath` = lokální soubor (foto/PDF); `kind` =
  /// lab_report|discharge|imaging|other; `takenAt` = 'YYYY-MM-DD' (volitelné);
  /// `linkedLabId` = volitelné spojení s lab hodnotou.
  Future<Map<String, dynamic>> uploadDocument({
    required String filePath,
    required String kind,
    String? takenAt,
    int? linkedLabId,
  }) async {
    final formMap = <String, dynamic>{
      'kind': kind,
      'file': await MultipartFile.fromFile(filePath, filename: p.basename(filePath)),
    };
    if (takenAt != null && takenAt.isNotEmpty) formMap['taken_at'] = takenAt;
    if (linkedLabId != null) formMap['linked_lab_id'] = linkedLabId;

    // Dio při FormData sám nastaví multipart/form-data + boundary (přebije
    // application/json z BaseOptions). Auth Bearer + cookies doplní interceptory.
    final r = await dio.post<Map<String, dynamic>>(
      '$_base/documents',
      data: FormData.fromMap(formMap),
    );
    return Map<String, dynamic>.from(r.data!);
  }

  /// GET /api/v1/labs/documents/{id}/download → syrové (dešifrované) bytes.
  Future<List<int>> downloadDocument(int id) async {
    final r = await dio.get<List<int>>(
      '$_base/documents/$id/download',
      options: Options(responseType: ResponseType.bytes),
    );
    return r.data ?? const <int>[];
  }

  /// DELETE /api/v1/labs/documents/{id}
  Future<void> deleteDocument(int id) async {
    await dio.delete<dynamic>('$_base/documents/$id');
  }

  static List<Map<String, dynamic>> _asList(dynamic data) {
    if (data is! List) return const [];
    return data
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
  }
}
