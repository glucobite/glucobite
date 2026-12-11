// 🌐 APK 1.48.0 (19. 11. 2026) — texty appky sladěné s webem
// (`docs/BACKLOG.md` › „🌐 Návod aplikace × web“, R1–R5, R9, R11).
//
// „Dnes padá“ (1.47.0+63): obrazovka „Notifikace“, průvodce „alarmy vám
// přijdou“, párování „otevřete aplikaci GlucoBite“, popisky obrazovky
// Upozornění natvrdo v kódu („Riziko hypoglykémie (AI)“, „2h po jídle“,
// „7 dni“), Syai text jmenuje jiný systém jménem, mrtvé nastavení
// `alarm_snooze_minutes` v UserSettingsService. Po opravě projde.
// ⛔ Hlídá i to, co se měnit NESMĚLO: klíče předvoleb, „alarm“ jako název
// funkce alarmu nízké glykémie, texty alarmů v `texty_alarmu.dart`.
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';

String _src(String cesta) => File(cesta).readAsStringSync();

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final sk = lookupAppLocalizations(const Locale('sk'));
  final en = lookupAppLocalizations(const Locale('en'));

  group('R1 — zprávy GlucoBite = „upozornění“', () {
    test('r1_obrazovka_a_pruvodce_rikaji_upozorneni_2026_11_19', () {
      expect(cs.notificationsTitle, 'Upozornění');
      expect(cs.notifHistoryTitle, 'Historie upozornění');
      expect(cs.notifCgmAlarmsSection, 'Upozornění z CGM');
      expect(cs.menuNotificationsSub, 'Glykémie, trendy, předpovědi');
      expect(cs.wizardV2PermNotifLabel, 'Upozornění');
      expect(cs.wizardV2PermNotifGranted, 'Povoleno — upozornění vám přijdou');
      expect(
        cs.wizardV2PermNotifMissing,
        'Nepovoleno — žádné upozornění vám nepřijde',
      );
      expect(cs.settingsTestNotificationTitle, 'Vyzkoušet upozornění');
      for (final t in [
        cs.notificationsTitle,
        cs.notifHistoryTitle,
        cs.notifCgmAlarmsSection,
        cs.menuNotificationsSub,
        cs.wizardV2PermNotifLabel,
        cs.wizardV2PermNotifGranted,
        cs.wizardV2PermNotifMissing,
        cs.wizardV2SummaryNotifMissing,
      ]) {
        expect(t.toLowerCase(), isNot(contains('notifikac')), reason: t);
        expect(t.toLowerCase(), isNot(contains('alarm')), reason: t);
      }
    });

    test('r1_alarm_zustava_jako_nazev_funkce_2026_11_19', () {
      // Funkce, která zní i přes Nerušit, se jmenuje dál „alarm“ (web ji
      // cituje doslova).
      expect(cs.notifLowGlucose, 'Alarm nízké glykémie');
      expect(cs.notifHighGlucose, 'Alarm vysoké glykémie');
      expect(cs.settingsTestLowAlarmTitle, 'Vyzkoušet alarm nízké glykémie');
      expect(cs.settingsDndTitle, 'Hypo alarm přebije režim Nerušit');
    });
  });

  test('r2_parovani_garmin_rika_widget_2026_11_19', () {
    expect(cs.garminPairStep1, 'Na hodinkách otevřete widget GlucoBite.');
    expect(cs.garminPairNeedWidget, contains('widget GlucoBite v hodinkách'));
    expect(cs.garminPairNeedWidget, contains('NENÍ v obchodě Connect IQ'));
    expect(sk.garminPairStep1, contains('widget GlucoBite'));
    expect(en.garminPairStep1, contains('GlucoBite widget'));
    final page = _src('lib/presentation/pages/garmin/garmin_pair_page.dart');
    expect(page, contains('l10n.garminPairStep1'));
    expect(page, isNot(contains("'Na hodinkách otevřete aplikaci")));
    expect(page, isNot(contains("'Nejdřív musí být aplikace")));
  });

  group('R3 / R4 / R5 — obrazovka Upozornění', () {
    final page =
        _src('lib/presentation/pages/notifications/notifications_page.dart');

    test('r3_popisky_nejsou_natvrdo_2026_11_19', () {
      for (final stary in [
        "'Riziko hypoglykémie (AI)'",
        "'Noční hypo vzorec'",
        "'Pizza efekt p",
        "'Prediktivn",
        'Kontrola CGM 2h',
        "Text('7 dni')",
        "'Cas pripominky:'",
        "'Připomínka dávky inzulínu'",
        "'Denní připomínka dávky'",
      ]) {
        expect(page, isNot(contains(stary)), reason: stary);
      }
      for (final klic in [
        'l10n.notifHypoRiskTitle',
        'l10n.notifNightHypoPatternTitle',
        'l10n.notifPizzaTitle',
        'l10n.notifHypoPredictionTitle',
        'l10n.notifPostMealTitle',
        'l10n.notifBpIntervalDays',
        'l10n.notifDoseReminderTitle',
      ]) {
        expect(page, contains(klic), reason: klic);
      }
      expect(cs.notifBpIntervalDays(7), '7 dní');
      expect(en.notifBpIntervalDays(30), '30 days');
    });

    test('r4_r5_nazvy_jako_titulky_upozorneni_2026_11_19', () {
      expect(cs.notifPostMealTitle, '🍽 Kontrola CGM 2 h po jídle');
      expect(cs.notifHypoRiskTitle, 'Riziko hypoglykémie');
      expect(cs.notifRapidFall, 'Rychlý pokles');
      expect(cs.notifRising, 'Glykémie nad prahem a stoupá');
      expect(cs.notifFalling, 'Glykémie pod prahem a klesá');
      for (final l in [cs, sk, en]) {
        expect(l.notifHypoRiskTitle, isNot(contains('AI')));
      }
    });

    test('r5_klice_predvoleb_beze_zmeny_2026_11_19', () {
      // ⛔ Měnily se jen texty — klíče, které čte alarmová cesta, zůstávají.
      for (final klic in [
        "prefs.setBool('hypo_risk_notifications', v)",
        "prefs.setBool('night_hypo_pattern_notifications', v)",
        "prefs.setBool('pizza_effect_notifications', v)",
        "prefs.setBool('hypo_prediction_notifications', v)",
        "p.setInt('bp_reminder_interval', v.first)",
        'PrefKeys.notifRapidFallThreshold',
      ]) {
        expect(page, contains(klic), reason: klic);
      }
      // Texty notifikací alarmů zůstávají v texty_alarmu.dart (jen česky).
      final texty = _src('lib/core/services/texty_alarmu.dart');
      expect(texty, contains("'⏬ Rychlý pokles glykémie'"));
      expect(texty, contains("'📉 Glykémie pod \${alarmMmol(threshold)} a klesá'"));
    });
  });

  test('r9_syai_bez_jmena_jineho_systemu_2026_11_19', () {
    for (final l in [cs, sk, en]) {
      expect(l.sensorSyaiHcInfo, isNot(contains('AndroidAPS')));
      expect(l.sensorSyaiHcInfo, contains('open-source'));
    }
    expect(
      cs.sensorSyaiHcInfo,
      contains('jiného open-source systému pro řízení inzulinu'),
    );
  });

  test('r11_mrtve_nastaveni_odkladu_smazano_2026_11_19', () {
    final settings = _src('lib/core/services/user_settings_service.dart');
    expect(settings, isNot(contains('getAlarmSnoozeMinutes')));
    expect(settings, isNot(contains('setAlarmSnoozeMinutes')));
    expect(
      _src('lib/presentation/pages/settings/settings_state.dart'),
      isNot(contains('alarmSnoozeMinutes')),
    );
    // Mock CGM: stejný interval jako dřívější výchozí hodnota (15 min).
    expect(
      _src('lib/core/services/notification_service.dart'),
      contains('_mockCheckInterval = Duration(minutes: 15)'),
    );
    // Server: klíč dál v PUT s pevnou 15 (kompatibilita, historie).
    final sync = _src('lib/core/services/app_settings_sync_service.dart');
    expect(sync, contains('const int kAlarmSnoozeMinutesServer = 15;'));
    expect(sync, contains("'alarm_snooze_minutes': kAlarmSnoozeMinutesServer,"));
  });
}
