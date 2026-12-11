import 'package:dio/dio.dart';

import 'package:mobile/core/utils/async_cache.dart';

/// FB-F (2026-07): Klient pro proaktivní risk endpoint `/api/v1/alerts/proactive`.
///
/// ⚕️ Bezpečnost: čistě INFORMATIVNÍ decision-support pro osobní DM1 nástroj.
/// NIC neupravuje inzulín. Server signály předpočítává + edge-triggeruje
/// (anti-spam) přes notification_log — tady jen ČTEME spočtené hodnoty.
///
/// Používá se ve FOREGROUNDU (bolus kalkulačka → FB-F4 recovery banner) přes
/// autentizované Dio (JWT interceptor). Notifikační surface (F3/F5/F6/F8/F10)
/// běží zvlášť v background isolate (BackgroundCgmService._bgSyncCGM) přes raw
/// `http` — background nesmí tahat Dio/GetIt (vzor ostatních risk pollů).
class ProactiveAlertsApiClient {
  ProactiveAlertsApiClient({required this.dio});
  final Dio dio;
  static const _base = '/api/v1/alerts';

  // TTL cache + in-flight dedup (vzor OuraApiClient) — bolus kalkulačka může
  // recovery status číst opakovaně při rychlém rebuildu sheetu.
  static const _ttl = Duration(seconds: 90);

  /// FB-F4: recovery status (dnešní HRV/readiness vs baseline) pro informativní
  /// banner v bolus kalkulačce. Banner NIKDY nemění dávku — jen upozorní.
  Future<RecoveryStatus> getRecoveryStatus() {
    return AsyncTtlCache.run('proactive:recovery', _ttl, () async {
      // Krátký timeout — banner je jen doplněk; NESMÍ zdržet zobrazení
      // (bezpečnostně kritického) doporučení bolusu, když je endpoint pomalý.
      final r = await dio.get<Map<String, dynamic>>(
        '$_base/proactive',
        options: Options(receiveTimeout: const Duration(seconds: 6)),
      );
      final data = r.data ?? const <String, dynamic>{};
      final rec = data['recovery_status'] as Map<String, dynamic>?;
      return RecoveryStatus.fromJson(rec ?? const <String, dynamic>{});
    });
  }
}

/// FB-F4: recovery status z `/alerts/proactive`.
class RecoveryStatus {
  final String status; // low | normal | good
  final bool available;
  final double? hrvToday;
  final double? hrvBaseline;
  final double? readinessToday;
  final double? readinessBaseline;

  const RecoveryStatus({
    this.status = 'normal',
    this.available = false,
    this.hrvToday,
    this.hrvBaseline,
    this.readinessToday,
    this.readinessBaseline,
  });

  /// Banner FB-F4 se ukáže jen když jsou data dostupná A recovery je nízká.
  bool get isLow => available && status == 'low';

  factory RecoveryStatus.fromJson(Map<String, dynamic> json) => RecoveryStatus(
        status: json['status'] as String? ?? 'normal',
        available: json['available'] as bool? ?? false,
        hrvToday: (json['hrv_today'] as num?)?.toDouble(),
        hrvBaseline: (json['hrv_baseline'] as num?)?.toDouble(),
        readinessToday: (json['readiness_today'] as num?)?.toDouble(),
        readinessBaseline: (json['readiness_baseline'] as num?)?.toDouble(),
      );
}
