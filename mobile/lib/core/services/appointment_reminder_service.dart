import 'dart:developer' as dev;

import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Odpočet k příští kontrole u lékaře — naplánuje dvě připomínky:
///   ID 50 = 14 dní předem, ID 51 = 2 dny předem.
///
/// Zdroj termínu: [UserSettingsService.getNextAppointmentAt] (mirror profilu
/// `next_appointment_at`). Vzor služby = [BpReminderService]: spočítej budoucí
/// [DateTime] a zařaď přes [ScheduledNotificationQueue] (background loop pak
/// notifikaci vystřelí — Samsung/Android 16 zabíjí `zonedSchedule`).
///
/// Notif ID 50/51 jsou vyhrazená (pizza=30, bp=42, dose=4500, proaktivní
/// 321/322 — nekolidují). Kanál `appointment_reminder`.
class AppointmentReminderService {
  static const int notifId14 = 50; // −14 dní
  static const int notifId2 = 51; // −2 dny
  static const String channelId = 'appointment_reminder';
  static const String channelName = 'Připomínky kontrol';
  static const String channelDesc =
      'Připomínky blížící se kontroly u lékaře';

  final FlutterLocalNotificationsPlugin _plugin;

  AppointmentReminderService({FlutterLocalNotificationsPlugin? plugin})
      : _plugin = plugin ?? FlutterLocalNotificationsPlugin();

  /// Přečti termín a přeplánuj obě připomínky. Volá se z profilového uložení,
  /// startup háku ([BackgroundCgmService.initialize]) a při refreshi dashboardu.
  Future<void> checkAndReschedule() async {
    final settings = GetIt.instance<UserSettingsService>();
    final appt = await settings.getNextAppointmentAt();

    // Bez termínu → zruš obě připomínky a skonči.
    if (appt == null) {
      await cancelReminders();
      return;
    }

    // Lokalizované znění bez BuildContextu — dle jazyka uživatele.
    final lang = await settings.getLanguage();
    const supported = {'cs', 'en', 'sk'};
    final l10n = lookupAppLocalizations(
      Locale(supported.contains(lang) ? lang : 'cs'),
    );

    final now = DateTime.now();
    final fireAt14 = appt.subtract(const Duration(days: 14));
    final fireAt2 = appt.subtract(const Duration(days: 2));

    // −14 dní: naplánuj jen když je v budoucnu, jinak zruš (odstraní i starou
    // naplánovanou instanci, když se termín posunul blíž).
    if (fireAt14.isAfter(now)) {
      await ScheduledNotificationQueue.enqueue(
        id: notifId14,
        fireAt: fireAt14,
        title: l10n.appointmentReminderTitle,
        body: l10n.appointmentReminder14Body,
        channelId: channelId,
        channelName: channelName,
        channelDesc: channelDesc,
        importance: 'default',
        vibrate: false,
      );
    } else {
      await ScheduledNotificationQueue.cancel(notifId14, plugin: _plugin);
    }

    // −2 dny: totéž.
    if (fireAt2.isAfter(now)) {
      await ScheduledNotificationQueue.enqueue(
        id: notifId2,
        fireAt: fireAt2,
        title: l10n.appointmentReminderTitle,
        body: l10n.appointmentReminder2Body,
        channelId: channelId,
        channelName: channelName,
        channelDesc: channelDesc,
        importance: 'default',
        vibrate: false,
      );
    } else {
      await ScheduledNotificationQueue.cancel(notifId2, plugin: _plugin);
    }

    dev.log('Appointment reminders rescheduled for $appt '
        '(14d=$fireAt14, 2d=$fireAt2)');
  }

  /// Zruš obě připomínky (ID 50 + 51).
  Future<void> cancelReminders() async {
    await ScheduledNotificationQueue.cancel(notifId14, plugin: _plugin);
    await ScheduledNotificationQueue.cancel(notifId2, plugin: _plugin);
    dev.log('Appointment reminders cancelled');
  }
}
