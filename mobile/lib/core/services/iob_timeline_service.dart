import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import 'package:mobile/data/models/iob_point.dart';

/// M149+M149b+M149c: Service for IOB timeline.
/// Backend runs calculations in background (202 Accepted).
/// Mutex prevents parallel calculations.
class IOBTimelineService {
  final Dio _dio;

  IOBTimelineService({required Dio dio}) : _dio = dio;

  /// Fetch IOB timeline for the last [hours] hours.
  Future<List<IOBPoint>> getTimeline({int hours = 24}) async {
    try {
      final response = await _dio.get<List<dynamic>>(
        '/api/v1/iob/timeline',
        queryParameters: {'hours': hours},
      );
      return (response.data ?? [])
          .map((j) => IOBPoint.fromJson(j as Map<String, dynamic>))
          .toList();
    } catch (e) {
      debugPrint('[IOB] Timeline fetch error: $e');
      return [];
    }
  }

  /// M149b+c: Trigger IOB recalculation with new dose timestamps.
  /// Backend returns 202 (started) or 200 (already_running). Both OK.
  Future<bool> triggerRecalculation({
    List<DateTime>? newDoseTimestamps,
  }) async {
    try {
      final data = <String, dynamic>{};
      if (newDoseTimestamps != null && newDoseTimestamps.isNotEmpty) {
        data['new_dose_timestamps'] = newDoseTimestamps
            .map((t) => t.toUtc().toIso8601String())
            .toList();
      }
      final response = await _dio.post<Map<String, dynamic>>(
        '/api/v1/iob/recalculate',
        data: data,
        options: Options(
          validateStatus: (s) => s != null && s >= 200 && s < 300,
        ),
      );
      final status = response.data?['status'] as String? ?? '';
      debugPrint('[IOB] Recalc: $status (HTTP ${response.statusCode})');
      return true; // 202 started OR already_running = both OK
    } catch (e) {
      debugPrint('[IOB] Recalculation error: $e');
      return false;
    }
  }

  /// M149b+c: Full retroactive recalculation from oldest dose.
  /// Backend returns 202 (started) or 200 (already_running). Both OK.
  Future<bool> triggerFullRecalculation({
    DateTime? fromTimestamp,
  }) async {
    try {
      final data = <String, dynamic>{};
      if (fromTimestamp != null) {
        data['from_timestamp'] = fromTimestamp.toUtc().toIso8601String();
      }
      final response = await _dio.post<Map<String, dynamic>>(
        '/api/v1/iob/recalculate-full',
        data: data,
        options: Options(
          validateStatus: (s) => s != null && s >= 200 && s < 300,
        ),
      );
      final status = response.data?['status'] as String? ?? '';
      debugPrint('[IOB] Full recalc: $status (HTTP ${response.statusCode})');
      return true;
    } catch (e) {
      debugPrint('[IOB] Full recalculation error: $e');
      return false;
    }
  }
}
