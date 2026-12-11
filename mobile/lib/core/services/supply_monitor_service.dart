import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Hlídání zásob (insulin + senzory) — low-stock notifikace.
///
/// Vzor = edge-triggered kontroly v [BackgroundCgmService] (prahová notifikace
/// „fire once při přechodu" + `supply_low_notified_<id>` SharedPreferences flag
/// proti spamu).
///
/// Data: obrazovka Zásob + dashboard po každém úspěšném fetchi zrcadlí computed
/// stav zásob do SharedPreferences ([saveMirror]) jako JSON. Background loop
/// ([BackgroundCgmService._bgSyncCGM]) + startup pak čtou tohle zrcadlo přes
/// [checkAndNotify] — bez čerstvého síťového fetchu. ŽÁDNÁ Drift tabulka.
///
/// Kanál `supply_low`, notif ID = [notifIdBase] + (supplyId % 100) → nekoliduje
/// s pizza=30, bp=42, appointment=50/51, dose=4500, proaktivní 320–323.
class SupplyMonitorService {
  SupplyMonitorService._();

  /// Klíč zrcadla stavu zásob (JSON list) ve SharedPreferences.
  static const String kMirrorKey = 'supply_status_mirror';

  /// Prefix edge-trigger flagu „už jsem notifikoval, že tahle zásoba je nízká".
  static const String kNotifiedFlagPrefix = 'supply_low_notified_';

  /// Jazyk (mirror ze secure storage → plain prefs) — aby background isolate
  /// (bez GetIt/secure storage) uměl lokalizovat notifikaci. Zapisuje
  /// [saveMirror] (běží v hlavním isolatu). Default 'cs'.
  static const String kLangKey = 'supply_lang';

  static const String channelId = 'supply_low';
  static const String channelName = 'Docházející zásoby';
  static const String channelDesc =
      'Upozornění, když dochází inzulín nebo senzory';

  /// Base notif ID. Konkrétní id = base + (supplyId % 100).
  static const int notifIdBase = 5200;

  /// Zrcadli computed stav zásob do SharedPreferences. Volá HLAVNÍ isolate
  /// (obrazovka Zásob + dashboard) po úspěšném fetchi ze serveru. `supplies`
  /// = surové odpovědi z /api/v1/supplies (obsahují is_low, days_left, kind,
  /// quantity, label, id).
  static Future<void> saveMirror(List<Map<String, dynamic>> supplies) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    final entries = <Map<String, dynamic>>[];
    for (final s in supplies) {
      final id = (s['id'] as num?)?.toInt();
      if (id == null) continue;
      final kind = (s['kind'] as String?) ?? '';
      final isLow = s['is_low'] == true;
      // „count" = významné číslo pro tělo notifikace:
      //   sensor  → zbývající počet senzorů,
      //   insulin → počet dní do dojití (floor).
      int count;
      if (kind == 'sensor') {
        count = ((s['quantity'] as num?)?.toDouble() ?? 0).round();
      } else {
        final dl = (s['days_left'] as num?)?.toDouble();
        count = dl != null ? dl.floor() : 0;
      }
      entries.add(<String, dynamic>{
        'id': id,
        'kind': kind,
        'label': s['label'],
        'is_low': isLow,
        'count': count,
      });
    }
    await prefs.setString(kMirrorKey, jsonEncode(entries));

    // Zrcadli i jazyk do plain prefs — background isolate nemá GetIt ani secure
    // storage, kde UserSettingsService jazyk drží. Best-effort (běžíme v hlavním
    // isolatu, kde GetIt existuje).
    try {
      final lang = await GetIt.instance<UserSettingsService>().getLanguage();
      await prefs.setString(kLangKey, lang);
    } catch (_) {
      // GetIt/secure storage nedostupné → background použije fallback 'cs'.
    }
  }

  /// Vyhodnoť zrcadlo a fírni low-stock notifikace edge-triggerem. Volatelné
  /// z OBOU isolatů (background předá svůj [plugin]). Bez zrcadla = no-op.
  ///
  /// - `is_low` && flag NEnastaven → fírni + nastav flag.
  /// - !`is_low` && flag nastaven → vyresetuj flag (ať příště zase cinkne).
  static Future<void> checkAndNotify({
    FlutterLocalNotificationsPlugin? plugin,
  }) async {
    final notifications = plugin ?? FlutterLocalNotificationsPlugin();
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final raw = prefs.getString(kMirrorKey);
      if (raw == null || raw.isEmpty) return;

      List<dynamic> mirror;
      try {
        mirror = jsonDecode(raw) as List<dynamic>;
      } catch (_) {
        return;
      }
      if (mirror.isEmpty) return;

      await _ensureChannel(notifications);

      // Lokalizované znění bez BuildContextu — dle jazyka uživatele (mirror do
      // plain prefs přes saveMirror; secure-storage 'user_language' není z
      // background isolatu čitelný). Fallback 'cs'.
      final lang = prefs.getString(kLangKey) ?? 'cs';
      const supported = {'cs', 'en', 'sk'};
      final l10n = lookupAppLocalizations(
        Locale(supported.contains(lang) ? lang : 'cs'),
      );

      for (final e in mirror) {
        if (e is! Map) continue;
        final id = (e['id'] as num?)?.toInt();
        if (id == null) continue;
        final isLow = e['is_low'] == true;
        final flagKey = '$kNotifiedFlagPrefix$id';

        if (isLow) {
          if (prefs.getBool(flagKey) ?? false) continue; // už cinklo
          final kind = (e['kind'] as String?) ?? '';
          final rawLabel = (e['label'] as String?)?.trim();
          final label = (rawLabel != null && rawLabel.isNotEmpty)
              ? rawLabel
              : (kind == 'sensor' ? l10n.supplySensor : l10n.supplyInsulin);
          final count = (e['count'] as num?)?.toInt() ?? 0;

          // N-READ (2026-08): rozbalitelný text + histId v payloadu + historie.
          final title = l10n.supplyLowNotifTitle;
          final body = l10n.supplyLowNotifBody(label, count);
          final histId = NotificationCenter.newId();
          final payload = NotificationCenter.payloadFor(
            histId,
            base: <String, dynamic>{'kind': 'supply_low', 'supply_id': id},
          );
          await notifications.show(
            notifIdBase + (id % 100),
            title,
            body,
            NotificationDetails(
              android: AndroidNotificationDetails(
                channelId,
                channelName,
                channelDescription: channelDesc,
                importance: Importance.high,
                priority: Priority.high,
                styleInformation: NotificationCenter.bigText(title, body),
              ),
            ),
            payload: payload,
          );
          await NotificationCenter.record(
            id: histId,
            type: channelId,
            title: title,
            body: body,
            payload: payload,
          );
          await prefs.setBool(flagKey, true);
        } else {
          // Zpátek edge: zásoba se doplnila → vyresetuj flag.
          if (prefs.getBool(flagKey) ?? false) {
            await prefs.remove(flagKey);
          }
        }
      }
    } catch (e) {
      debugPrint('[SupplyMonitor] checkAndNotify error: $e');
    }
  }

  /// Vyčisti edge-trigger flag pro smazanou zásobu (volá obrazovka po delete).
  static Future<void> clearFlag(int id) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('$kNotifiedFlagPrefix$id');
  }

  /// Idempotentní založení kanálu (defensivní; hlavní registrace je v
  /// [BackgroundCgmService.initialize]).
  static Future<void> _ensureChannel(
    FlutterLocalNotificationsPlugin plugin,
  ) async {
    try {
      final android = plugin.resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin>();
      await android?.createNotificationChannel(
        const AndroidNotificationChannel(
          channelId,
          channelName,
          description: channelDesc,
          importance: Importance.high,
        ),
      );
    } catch (_) {
      // best-effort — na iOS / při chybě jen nevytvoříme kanál.
    }
  }
}
