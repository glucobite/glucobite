import 'dart:async';
import 'dart:developer' as dev;

import 'package:dio/dio.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/notification_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/api_client.dart';

/// Sprint 11: Drains pending post-meal alerts from the backend and
/// surfaces each one as a local notification.
///
/// Called on CGM-sync ticks and on app-resume. The backend's
/// [PostMealMonitor] task flags each meal_event 2h after the meal;
/// this service polls `GET /api/v1/post-meal-alerts/pending`, shows
/// one local notification per row, and acknowledges each row with
/// `POST /api/v1/post-meal-alerts/{id}/seen` so subsequent polls
/// don't duplicate.
///
/// The service is idempotent — if the server is unreachable or the
/// user turned the feature off we quietly do nothing.
///
/// ⭐ V1-E / C14 (Q14 A, 2026-09-25): řádek, který přišel pozdě (telefon byl
/// offline, server vyhodnotil dávno), se NEvydává za aktuální pokyn —
/// [NotificationService.showPostMealAlert] ho podle času jídla pozná a ukáže
/// jako tichý záznam bez „Snězte…". Rozhodnutí žije na jednom místě
/// ([NotificationService.isPostMealAlertStale]); tady se jen propisuje do logu.
class PostMealCheckService {
  final UserSettingsService _settings;
  final NotificationService _notifications;
  final ApiClient _api;

  DateTime? _lastPoll;
  bool _pollInFlight = false;

  /// Minimum spacing between polls. Keeps us polite even if the caller
  /// wires us to a chatty CGM tick.
  static const Duration _minPollInterval = Duration(minutes: 5);

  PostMealCheckService({
    required UserSettingsService settings,
    required NotificationService notifications,
    required ApiClient api,
  })  : _settings = settings,
        _notifications = notifications,
        _api = api;

  /// One drain cycle. Safe to call frequently — internal throttling +
  /// in-flight guard keep it cheap.
  Future<void> drainPendingAlerts() async {
    if (_pollInFlight) return;
    if (_lastPoll != null &&
        DateTime.now().difference(_lastPoll!) < _minPollInterval) {
      return;
    }
    final enabled = await _settings.isPostMealCheckEnabled();
    if (!enabled) return;

    _pollInFlight = true;
    try {
      // ⭐ V1-E / M47: neodeslaný práh po jídle (PUT selhal offline) se
      // dorovná tady — při každém cyklu kontroly po jídle. Server podle něj
      // vyhodnocuje, takže MUSÍ mít tu hodnotu, kterou uživatel zvolil.
      await _flushPendingThreshold();
      final resp = await _api.dio.get<List<dynamic>>(
        '/api/v1/post-meal-alerts/pending',
        queryParameters: const {'limit': 20},
      );
      final items = resp.data ?? const <dynamic>[];
      _lastPoll = DateTime.now();
      for (final raw in items) {
        if (raw is! Map) continue;
        final map = raw.cast<String, dynamic>();
        final id = map['meal_event_id'] as int?;
        final level = map['alert_level'] as String?;
        if (id == null || level == null || level.isEmpty) continue;

        final mealName = (map['meal_name'] as String?) ?? 'j\u00EDdle';
        final cgm =
            (map['cgm_at_check'] as num?)?.toDouble() ?? 0.0;
        final doseTotal =
            (map['linked_dose_total_u'] as num?)?.toDouble();
        final mealTsRaw = map['meal_timestamp'] as String?;
        final mealTs =
            mealTsRaw != null ? DateTime.tryParse(mealTsRaw) : null;

        final shown = await _notifications.showPostMealAlert(
          mealEventId: id,
          mealName: mealName,
          alertLevel: level,
          cgmAtCheck: cgm,
          linkedDoseTotalU: doseTotal,
          mealTimestamp: mealTs,
        );

        // V1-log fix (audit 2026-07): zaloguj post-meal alert na
        // /notifications/log POUZE když ho TATO (foreground) cesta skutečně
        // zobrazila. `showPostMealAlert` vrací false při dedup-skipu (alert už
        // zobrazil background loop, který si ho zaloguje sám) → tím se vyhneme
        // dvojímu logování. Typ je KONKRÉTNÍ (post_meal_high/_low/_hypo) +
        // alert_level/threshold v extra, ať backend evaluator (čte
        // extra.alert_level) umí klasifikovat hit/miss. Dřív se FG cesta
        // nelogovala vůbec → post-meal alerty chyběly ve statistikách.
        if (shown) {
          final threshold = _postMealThreshold(level);
          // ⭐ V1-E / C14 (Q14 A): starý alert se zobrazil jen jako tichý
          // záznam — přiznáme to i v logu, ať ho evaluator nepočítá jako
          // včas doručené upozornění.
          final deliveredLate = NotificationService.isPostMealAlertStale(
            mealTimestamp: mealTs,
            now: DateTime.now(),
          );
          try {
            await _api.dio.post<void>(
              '/api/v1/notifications/log',
              data: {
                'type': 'post_meal_$level',
                'fired_at': DateTime.now().toUtc().toIso8601String(),
                'cgm_value': cgm,
                if (threshold != null) 'threshold': threshold,
                'extra': {
                  'meal_event_id': id,
                  'alert_level': level,
                  'meal_name': mealName,
                  if (deliveredLate) 'delivered_late': true,
                },
              },
            );
          } on DioException catch (e) {
            dev.log('PostMealCheck notif-log failed ($id): ${e.type}');
          } catch (e) {
            dev.log('PostMealCheck notif-log error ($id): $e');
          }
        }

        // Ack the server so we don't re-fire on the next poll. If the
        // ack fails we silently continue — the next /pending call will
        // return the row again, which simply re-shows the same tile
        // (same notification id → Android just replaces it).
        try {
          await _api.dio.post<void>('/api/v1/post-meal-alerts/$id/seen');
        } on DioException catch (e) {
          dev.log('PostMealCheck mark_seen failed ($id): ${e.type}');
        }
      }
      if (items.isNotEmpty) {
        dev.log('PostMealCheck drained ${items.length} alerts');
      }
    } on DioException catch (e) {
      dev.log('PostMealCheck poll failed: ${e.type} ${e.response?.statusCode}');
    } catch (e) {
      dev.log('PostMealCheck poll error: $e');
    } finally {
      _pollInFlight = false;
    }
  }

  /// V1-E / M47: retry neodeslaného prahu. Nikdy nehází.
  Future<void> _flushPendingThreshold() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final sent = await UserSettingsService.flushPendingPostMealThreshold(
        prefs,
        (fields) => _api.dio.put<dynamic>('/api/v1/profile', data: fields),
      );
      if (sent) dev.log('PostMealCheck: neodeslaný práh po jídle odeslán');
    } catch (e) {
      dev.log('PostMealCheck: retry prahu selhal: $e');
    }
  }

  /// V1-log fix (audit 2026-07): číselný práh odpovídající alert levelu
  /// post-meal kontroly (shodné hranice jako notifikační kanály v
  /// NotificationService: hypo < 3.9, low < 4.5, high > 10). Přiloží se do
  /// logu, ať evaluator má i threshold, ne jen level. Neznámý level → null.
  double? _postMealThreshold(String level) {
    switch (level) {
      case 'hypo':
        return 3.9;
      case 'low':
        return 4.5;
      case 'high':
        return 10.0;
      default:
        return null;
    }
  }
}
