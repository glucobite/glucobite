import 'dart:developer' as dev;

import 'package:dio/dio.dart';

import 'package:mobile/core/utils/async_cache.dart';

/// M193 — Rescue Service: záznam léčby hypoglykémie.
///
/// Volá backend POST /api/v1/rescue/log.
/// Pseudojednotky: kostky cukru nebo lžičky medu/džemu — NIKDY gramy.
/// AUDIT-FIX 2026-06 v2: zápis z UI (RescueDialog) už NEJDE přes tuto
/// service, ale offline-first přes RescueEventDao + sync queue (audit §4.2).
/// Tato service zůstává pro čtení (listRescue na dashboardu) a jako přímý
/// API klient; logRescue už z produkčního UI nikdo nevolá.
class RescueService {
  final Dio _dio;

  RescueService({required Dio dio}) : _dio = dio;

  /// Zaznamenat léčbu hypo.
  ///
  /// [timestamp] — čas léčby (default = nyní)
  /// [unitType] — "kostky" | "lzicky" | null
  /// [amount] — množství v pseudojednotkách (0.5, 1, 1.5, 2, 3)
  /// [note] — volitelná poznámka (max 200 znaků)
  Future<RescueResponse> logRescue({
    DateTime? timestamp,
    String? unitType,
    double? amount,
    String? note,
  }) async {
    final body = <String, dynamic>{
      if (timestamp != null) 'timestamp': timestamp.toIso8601String(),
      if (unitType != null) 'unit_type': unitType,
      if (amount != null) 'amount': amount,
      if (note != null && note.isNotEmpty) 'note': note,
    };

    final response = await _dio.post<Map<String, dynamic>>(
      '/api/v1/rescue/log',
      data: body,
    );

    dev.log('RescueService.logRescue: ${response.data}');
    return RescueResponse.fromJson(response.data!);
  }

  /// Načíst seznam rescue eventů pro dané období.
  ///
  /// AUDIT-FIX 2026-06: dashboard feed + sync pull volaly tento endpoint
  /// opakovaně (i při každém návratu na tab). TTL cache + in-flight dedup;
  /// klíč zaokrouhlen na minuty, ať `now` posun v ms netříští cache.
  Future<List<RescueResponse>> listRescue({
    DateTime? startDate,
    DateTime? endDate,
  }) {
    String bucket(DateTime? d) => d == null
        ? '-'
        : '${d.toUtc().year}${d.month}${d.day}${d.hour}${d.minute}';
    final key = 'rescue:list:${bucket(startDate)}:${bucket(endDate)}';

    return AsyncTtlCache.run(key, const Duration(seconds: 30), () async {
      final params = <String, String>{
        if (startDate != null) 'start_date': startDate.toIso8601String(),
        if (endDate != null) 'end_date': endDate.toIso8601String(),
      };

      final response = await _dio.get<List<dynamic>>(
        '/api/v1/rescue/list',
        queryParameters: params.isEmpty ? null : params,
      );

      return (response.data as List)
          .map((e) => RescueResponse.fromJson(e as Map<String, dynamic>))
          .toList();
    });
  }

  /// M257b: Update a rescue event on server.
  Future<RescueResponse> updateRescue({
    required int id,
    DateTime? timestamp,
    String? unitType,
    double? amount,
    String? note,
  }) async {
    final body = <String, dynamic>{
      if (timestamp != null) 'timestamp': timestamp.toIso8601String(),
      if (unitType != null) 'unit_type': unitType,
      if (amount != null) 'amount': amount,
      if (note != null) 'note': note,
    };
    final response = await _dio.patch<Map<String, dynamic>>(
      '/api/v1/rescue/$id',
      data: body,
    );
    return RescueResponse.fromJson(response.data!);
  }

  /// M257b: Delete a rescue event on server.
  Future<void> deleteRescue(int id) async {
    await _dio.delete('/api/v1/rescue/$id');
  }
}

class RescueResponse {
  final int id;
  final String timestamp;
  final String? unitType;
  final double? amount;
  final String? note;
  final int? hypoEventId;
  final bool paired;

  const RescueResponse({
    required this.id,
    required this.timestamp,
    this.unitType,
    this.amount,
    this.note,
    this.hypoEventId,
    required this.paired,
  });

  factory RescueResponse.fromJson(Map<String, dynamic> json) {
    return RescueResponse(
      id: json['id'] as int,
      timestamp: json['timestamp'] as String,
      unitType: json['unit_type'] as String?,
      amount: (json['amount'] as num?)?.toDouble(),
      note: json['note'] as String?,
      hypoEventId: json['hypo_event_id'] as int?,
      paired: json['paired'] as bool? ?? false,
    );
  }
}
