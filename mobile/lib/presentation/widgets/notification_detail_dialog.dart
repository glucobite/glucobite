// N-READ (2026-08): dialog s PLNÝM textem notifikace.
//
// Proč existuje: Android v centru notifikací ukáže jen ořezaný text a
// klepnutí dosud jen otevřelo appku — edukační obsah notifikace se ztrácel.
// Tenhle dialog se otevře po klepnutí na tělo notifikace (i při cold startu)
// a je zároveň detailem řádku v Historii notifikací.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Ikona podle typu / channelId notifikace (drží se semaforu DT).
IconData notificationIconForType(String type) {
  switch (type) {
    case 'cgm_alarm_low':
    case 'rescue_prompt':
    case 'hypo_prediction_alert':
    case 'post_meal_hypo':
      return Icons.trending_down;
    case 'cgm_alarm_high':
    case 'post_meal_high':
      return Icons.trending_up;
    case 'cgm_signal_lost':
      return Icons.sensors_off;
    case 'night_hypo_pattern_alert':
      return Icons.nightlight_round;
    case 'proactive_gentle':
    case 'proactive_hypo_window':
      return Icons.lightbulb_outline;
    case 'post_meal_low':
      return Icons.restaurant_outlined;
    case 'sick_day_alerts':
      return Icons.thermostat;
    case 'insulin_low':
    case 'insulin_dose_reminder':
      return Icons.vaccines_outlined;
    case 'insulin_needle':
      return Icons.colorize_outlined;
    case 'bp_reminder':
      return Icons.monitor_heart_outlined;
    case 'appointment_reminder':
      return Icons.event_outlined;
    case 'supply_low':
      return Icons.inventory_2_outlined;
    case 'pizza_effect_reminder':
      return Icons.local_pizza_outlined;
    default:
      return Icons.notifications_outlined;
  }
}

/// Barva ikony podle závažnosti typu.
Color notificationColorForType(String type, {GbColors barvy = GbColors.dark}) {
  switch (type) {
    case 'cgm_alarm_low':
    case 'rescue_prompt':
    case 'hypo_prediction_alert':
    case 'post_meal_hypo':
      return barvy.gluLow;
    case 'cgm_alarm_high':
    case 'post_meal_high':
    case 'proactive_hypo_window':
    case 'sick_day_alerts':
      return barvy.warn;
    case 'cgm_signal_lost':
      return barvy.text2;
    default:
      return barvy.copper.accent;
  }
}

/// Formát „01.08. 14:35" (bez intl — nevyžaduje inicializaci locale dat).
String formatNotificationTime(DateTime dt) {
  String two(int v) => v.toString().padLeft(2, '0');
  return '${two(dt.day)}.${two(dt.month)}. ${two(dt.hour)}:${two(dt.minute)}';
}

class NotificationDetailDialog extends StatelessWidget {
  const NotificationDetailDialog({
    super.key,
    required this.entry,
    this.showHistoryLink = true,
  });

  final NotifHistoryEntry entry;

  /// Na obrazovce Historie by odkaz „Historie notifikací" byl smyčka.
  final bool showHistoryLink;

  /// Otevři dialog. Bezpečné volat i když je [context] mezitím odmountovaný.
  static Future<void> show(
    BuildContext context,
    NotifHistoryEntry entry, {
    bool showHistoryLink = true,
  }) async {
    if (!context.mounted) return;
    await showDialog<void>(
      context: context,
      useRootNavigator: true,
      barrierColor: SemanticColors.dialogZatemneni.withValues(alpha: 0.62),
      builder: (_) => NotificationDetailDialog(
        entry: entry,
        showHistoryLink: showHistoryLink,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final color = notificationColorForType(entry.type, barvy: context.gb);
    return Dialog(
      backgroundColor: context.gb.surface,
      insetPadding: const EdgeInsets.symmetric(horizontal: 22, vertical: 40),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(DT.rCard),
        side: BorderSide(color: context.gb.border2),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(DT.s5, DT.s5, DT.s5, DT.s3),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 40,
                  height: 40,
                  decoration: BoxDecoration(
                    color: context.gb.surface2,
                    borderRadius: BorderRadius.circular(DT.rChip),
                  ),
                  child: Icon(
                    notificationIconForType(entry.type),
                    size: 21,
                    color: color,
                  ),
                ),
                const SizedBox(width: DT.s3),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        NotificationCenter.labelForType(entry.type),
                        style: DT.font(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: color,
                          letterSpacing: 0.4,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        formatNotificationTime(entry.firedAt),
                        style: DT.font(fontSize: 12.5, color: context.gb.text3),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: DT.s4),
            Text(
              entry.title,
              style: DT.title(color: context.gb.text, fontSize: 18),
            ),
            const SizedBox(height: DT.s2),
            // Plné tělo — scrollovatelné, ať se vejde i dlouhý edukační text.
            Flexible(
              child: SingleChildScrollView(
                child: SelectableText(
                  entry.body,
                  style: DT.font(fontSize: 14.5, color: context.gb.text2, height: 1.45),
                ),
              ),
            ),
            const SizedBox(height: DT.s3),
            Row(
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                if (showHistoryLink)
                  TextButton(
                    onPressed: () {
                      // Router si vezmi PŘED popem — po popu je element
                      // dialogu neplatný a `context.push` by spadl.
                      final router = GoRouter.of(context);
                      Navigator.of(context, rootNavigator: true).pop();
                      router.push('/notification-history');
                    },
                    child: Text(
                      l10n.notifDetailHistory,
                      style: DT.font(fontSize: 14, color: context.gb.text2),
                    ),
                  ),
                TextButton(
                  onPressed: () =>
                      Navigator.of(context, rootNavigator: true).pop(),
                  child: Text(
                    l10n.notifDetailClose,
                    style: DT.font(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: context.gb.copper.accent,
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
