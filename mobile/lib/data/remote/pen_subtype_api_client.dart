// M236b: Pen subtype API client — GET/PUT/DELETE /api/v1/pens/subtypes
// Per-pero mapování insulin_name → IOB subtype (fiasp/novorapid/humalog/…)
import 'package:dio/dio.dart';

/// Jedno per-pero mapování z insulin_pen_subtypes tabulky.
class PenSubtypeMapping {
  const PenSubtypeMapping({
    required this.insulinName,
    required this.insulinSubtype,
  });

  final String insulinName;
  final String insulinSubtype;

  factory PenSubtypeMapping.fromJson(Map<String, dynamic> json) =>
      PenSubtypeMapping(
        insulinName: json['insulin_name'] as String,
        insulinSubtype: json['insulin_subtype'] as String,
      );

  Map<String, dynamic> toJson() => {
        'insulin_name': insulinName,
        'insulin_subtype': insulinSubtype,
      };
}

class PenSubtypeApiClient {
  PenSubtypeApiClient({required this.dio});

  final Dio dio;

  static const _basePath = '/api/v1/pens/subtypes';

  /// GET /api/v1/pens/subtypes → seznam všech mapování pro aktuálního uživatele
  Future<List<PenSubtypeMapping>> getSubtypes() async {
    final response = await dio.get<List<dynamic>>(_basePath);
    final list = response.data ?? [];
    return list
        .map((j) => PenSubtypeMapping.fromJson(j as Map<String, dynamic>))
        .toList();
  }

  /// PUT /api/v1/pens/subtypes/{insulin_name} → upsert mapování
  Future<PenSubtypeMapping> upsertSubtype({
    required String insulinName,
    required String insulinSubtype,
  }) async {
    final encoded = Uri.encodeComponent(insulinName);
    final response = await dio.put<Map<String, dynamic>>(
      '$_basePath/$encoded',
      data: {'insulin_subtype': insulinSubtype},
    );
    return PenSubtypeMapping.fromJson(response.data!);
  }

  /// DELETE /api/v1/pens/subtypes/{insulin_name} → smazat mapování
  Future<void> deleteSubtype(String insulinName) async {
    final encoded = Uri.encodeComponent(insulinName);
    await dio.delete('$_basePath/$encoded');
  }
}
