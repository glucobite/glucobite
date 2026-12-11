import 'dart:developer' as dev;

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';

/// M310h: Blood pressure measurement reminder service.
/// Schedules periodic reminders based on user settings.
///
/// N-ALARM2 (2026-08-24): [checkAndReschedule] se do teď volalo VÝHRADNĚ ze
/// stránky nastavení notifikací. Připomínka se tedy naplánovala jednou, po
/// prvním cinknutí se z fronty spotřebovala — a další už nikdy nepřišla,
/// dokud uživatel nezašel do nastavení. Nově ji přeplánovává i
/// `BackgroundCgmService.reconcileScheduledNotifications()` (start appky /
/// návrat do popředí), takže je připomínka skutečně opakovaná.
class BpReminderService {
  static const int notifId = 42;
  static const String channelId = 'bp_reminder';
  static const String channelName = 'Připomínky měření tlaku'; // U14 / E2
  static const String channelDesc =
      'Pravidelná připomínka měření krevního tlaku';

  /// ⭐ M63 (V4-A): kdy byla připomínka zapnutá (ms). Kotva intervalu, když
  /// zatím není žádné měření — dřív se kotvilo na „teď", takže každé otevření
  /// appky termín posunulo.
  static const String kEnabledAtMs = 'bp_reminder_enabled_at_ms';

  final FlutterLocalNotificationsPlugin _plugin;
  final NotificationGateway? _gateway;
  final Future<DateTime?> Function()? _lastMeasurementLoader;

  BpReminderService({
    FlutterLocalNotificationsPlugin? plugin,
    NotificationGateway? gateway,
    Future<DateTime?> Function()? lastMeasurementLoader,
  })  : _plugin = plugin ?? FlutterLocalNotificationsPlugin(),
        _gateway = gateway,
        _lastMeasurementLoader = lastMeasurementLoader;

  /// ⭐ M63: termín příští připomínky (čistá funkce kvůli testům).
  ///
  /// * kotva = poslední měření, bez něj čas zapnutí připomínky [enabledAt],
  ///   bez obojího [now],
  /// * termín = kotva + [intervalDays] dní v nastavenou hodinu,
  /// * termín už minul ⇒ NEJBLIŽŠÍ budoucí výskyt nastavené hodiny — tedy
  ///   ještě DNES, pokud dnešní hodina nenastala (dřív vždy zítra, takže
  ///   ranní otevření před 8:00 připomínku posunulo o den, a tak pořád dokola).
  static DateTime nextFireAt({
    required DateTime? lastMeasurement,
    required DateTime? enabledAt,
    required DateTime now,
    required int intervalDays,
    required int hour,
    required int minute,
  }) {
    final anchor = lastMeasurement ?? enabledAt ?? now;
    final due = DateTime(
      anchor.year,
      anchor.month,
      anchor.day + intervalDays,
      hour,
      minute,
    );
    if (due.isAfter(now)) return due;
    final today = DateTime(now.year, now.month, now.day, hour, minute);
    if (today.isAfter(now)) return today;
    return DateTime(now.year, now.month, now.day + 1, hour, minute);
  }

  /// ⭐ M63: text připomínky vztažený k okamžiku DORUČENÍ ([fireAt]).
  /// Bez měření ⇒ žádné „před 0 dny".
  ///
  /// 🟡 RUN5-NAL N11 (31. 10. 2026): texty s diakritikou (dřív
  /// „Posledni mereni…"). Notifikace jsou česky jako ostatní připomínky.
  static String bodyFor({
    required DateTime? lastMeasurement,
    required DateTime fireAt,
  }) {
    if (lastMeasurement == null) {
      return 'Zatím nemáte žádné měření tlaku.';
    }
    final days = DateTime(fireAt.year, fireAt.month, fireAt.day)
        .difference(
          DateTime(
            lastMeasurement.year,
            lastMeasurement.month,
            lastMeasurement.day,
          ),
        )
        .inDays;
    if (days <= 0) return 'Poslední měření bylo dnes.';
    if (days == 1) return 'Poslední měření bylo včera.';
    return 'Poslední měření bylo před $days dny.';
  }

  Future<DateTime?> _loadLastMeasurement() async {
    final loader = _lastMeasurementLoader;
    if (loader != null) return loader();
    final bpDao = GetIt.instance<BloodPressureDao>();
    final latest = await bpDao.getLatest();
    return latest?.timestamp;
  }

  /// Check state and schedule next reminder if enabled.
  Future<void> checkAndReschedule({DateTime? now}) async {
    final prefs = await SharedPreferences.getInstance();
    final enabled = prefs.getBool('bp_reminder_enabled') ?? false;

    if (!enabled) {
      await prefs.remove(kEnabledAtMs);
      await cancelReminders();
      return;
    }
    final at = now ?? DateTime.now();

    // M63: kotva „bez měření" = čas zapnutí (zapíše se jednou).
    var enabledAtMs = prefs.getInt(kEnabledAtMs);
    if (enabledAtMs == null) {
      enabledAtMs = at.millisecondsSinceEpoch;
      await prefs.setInt(kEnabledAtMs, enabledAtMs);
    }

    final intervalDays = prefs.getInt('bp_reminder_interval') ?? 14;
    final reminderHour = prefs.getInt('bp_reminder_hour') ?? 8;
    // BUG: `bp_reminder_minute` obrazovka nastavení UKLÁDÁ (time picker), ale
    // plánovač ho ignoroval a jel natvrdo na celou → nastavení „8:30" cinklo
    // v 8:00. (N-ALARM2, 2026-08-24)
    final reminderMinute = prefs.getInt('bp_reminder_minute') ?? 0;

    // Find last BP reading (chyba čtení = neznámo ⇒ kotva čas zapnutí, DK11).
    DateTime? lastDate;
    try {
      lastDate = await _loadLastMeasurement();
    } catch (_) {
      lastDate = null;
    }

    final nextTime = nextFireAt(
      lastMeasurement: lastDate,
      enabledAt: DateTime.fromMillisecondsSinceEpoch(enabledAtMs),
      now: at,
      intervalDays: intervalDays,
      hour: reminderHour,
      minute: reminderMinute,
    );

    // N-ALARM2 + M63: idempotence. Tahle metoda se volá i při startu appky
    // a při návratu do popředí; stejný vstup ⇒ stejný termín ⇒ nic.
    if (ScheduledNotificationQueue.isQueuedFor(prefs, notifId, nextTime)) {
      return;
    }

    try {
      // 2026-06-18: p\u0159es jednotnou frontu (background loop), ne zonedSchedule
      // (Samsung/Android 16 ho zab\u00EDj\u00ED i ve foregroundu).
      await ScheduledNotificationQueue.enqueue(
        id: notifId,
        fireAt: nextTime,
        title: '\uD83E\uDE7A Čas změřit tlak',
        body: bodyFor(lastMeasurement: lastDate, fireAt: nextTime),
        channelId: channelId,
        channelName: channelName,
        channelDesc: channelDesc,
        importance: 'default',
        vibrate: false,
        gateway: _gateway,
      );
      dev.log('BP reminder enqueued for $nextTime');
    } catch (e) {
      dev.log('BP reminder scheduling failed: $e');
    }
  }

  /// Cancel all BP reminders.
  Future<void> cancelReminders() async {
    await ScheduledNotificationQueue.cancel(
      notifId,
      plugin: _plugin,
      gateway: _gateway,
    );
    dev.log('BP reminders cancelled');
  }
}
