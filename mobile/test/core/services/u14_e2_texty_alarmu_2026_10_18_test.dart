// ════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E2 A (B13) + E1 A (B9) — TEXTY alarmů a české názvy kanálů.
// Rozhodnutí majitele 18. 10. 2026: „nad X a stoupá", „(práh X)",
// desetinná čárka, české názvy kanálů — ⛔ kdy a jak alarm zazvoní beze změny.
//
// Dnes (před U14) by padlo: `texty_alarmu.dart` neexistuje, „📈 Glykémie
// stoupá" + „7.8 mmol/L (nad 6.5)", „(pod práh 3.9)", kanál „High Glucose
// Alarm". Po U14 projde.
//
// ⛔ Hlídá zároveň, že se NEZMĚNILA ID kanálů, důležitost, ID notifikací
// ani podmínky alarmů (zdrojový text `background_cgm_service.dart`).
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/texty_alarmu.dart';

const String _zdroj = 'lib/core/services/background_cgm_service.dart';

String _src() => File(_zdroj).readAsStringSync().replaceAll('\r\n', '\n');

void main() {
  group('⭐ E2 — texty (jen to, co uživatel čte)', () {
    test('stoupá: „📈 Glykémie nad 6,5 a stoupá" + „7,8 mmol/L"', () {
      final t = TextyAlarmu.stoupa(value: 7.8, threshold: 6.5);
      expect(t.title, '📈 Glykémie nad 6,5 a stoupá');
      expect(t.body, '7,8 mmol/L');
    });

    test('klesá: „📉 Glykémie pod 4,5 a klesá" + „4,2 mmol/L"', () {
      final t = TextyAlarmu.klesa(value: 4.2, threshold: 4.5);
      expect(t.title, '📉 Glykémie pod 4,5 a klesá');
      expect(t.body, '4,2 mmol/L');
    });

    test('prahový alarm: „(práh X)" místo „(pod práh X)" / „(překročen práh X)"',
        () {
      final nizka = TextyAlarmu.prahovy(isLow: true, value: 4.0, threshold: 4.0);
      expect(nizka.title, '⬇️ Nízká glykémie');
      expect(nizka.body, 'Aktuální hodnota: 4,0 mmol/L (práh 4,0)');
      final vysoka =
          TextyAlarmu.prahovy(isLow: false, value: 13.26, threshold: 10.0);
      expect(vysoka.title, '⬆️ Vysoká glykémie');
      expect(vysoka.body, 'Aktuální hodnota: 13,3 mmol/L (práh 10,0)');
      for (final b in [nizka.body, vysoka.body]) {
        expect(b, isNot(contains('pod práh')));
        expect(b, isNot(contains('překročen')));
      }
    });

    test('rychlý vzestup / pokles: titulky beze změny, jen čárka', () {
      final v = TextyAlarmu.rychlyVzestup(value: 9.1, trend: 0.234);
      expect(v.title, '⏫ Rychlý vzestup glykémie');
      expect(v.body, '9,1 mmol/L (+0,23/min)');
      final p = TextyAlarmu.rychlyPokles(value: 5.0, trend: -0.18);
      expect(p.title, '⏬ Rychlý pokles glykémie');
      expect(p.body, '5,0 mmol/L (-0,18/min)');
    });

    test('E1: výzva k léčbě vyká, číslo s čárkou', () {
      final t = TextyAlarmu.zachrannaVyzva(value: 3.4);
      expect(t.title, '🔴 Glykémie 3,4 mmol/L');
      expect(t.body, 'Léčíte hypoglykémii? Klikněte a zaznamenejte léčbu 🩹');
    });

    test('žádný text alarmu nemá desetinnou TEČKU', () {
      final vse = <TextAlarmu>[
        TextyAlarmu.stoupa(value: 7.8, threshold: 6.5),
        TextyAlarmu.klesa(value: 4.2, threshold: 4.5),
        TextyAlarmu.prahovy(isLow: true, value: 3.2, threshold: 3.9),
        TextyAlarmu.prahovy(isLow: false, value: 12.1, threshold: 10.0),
        TextyAlarmu.rychlyVzestup(value: 9.1, trend: 0.2),
        TextyAlarmu.rychlyPokles(value: 5.0, trend: -0.2),
        TextyAlarmu.zachrannaVyzva(value: 3.4),
      ];
      for (final t in vse) {
        expect(RegExp(r'\d\.\d').hasMatch('${t.title} ${t.body}'), isFalse,
            reason: '${t.title} / ${t.body}',);
      }
    });
  });

  group('⭐ E2 — české NÁZVY kanálů, ⛔ ID beze změny', () {
    test('názvy podle ID', () {
      expect(NazvyKanalu.nazev('cgm_alarm_high'), 'Vysoká glykémie — alarm');
      expect(NazvyKanalu.nazev('cgm_alarm_low'), 'Nízká glykémie — alarm');
      expect(NazvyKanalu.nazev('cgm_signal_lost'), 'Ztráta signálu');
      expect(NazvyKanalu.nazev('cgm_foreground'), 'Monitorování glykémie');
      // neznámé ID ⇒ jako dřív (název = ID)
      expect(NazvyKanalu.nazev('cgm_alarm_low_dnd'), 'cgm_alarm_low_dnd');
    });

    test('⛔ ID kanálů ve zdroji beze změny', () {
      final s = _src();
      for (final r in const <String>[
        "_foregroundChannelId = 'cgm_foreground'",
        "_alarmHighChannelId = 'cgm_alarm_high'",
        "_alarmLowChannelId = 'cgm_alarm_low'",
        "_signalLostChannelId = 'cgm_signal_lost'",
        "_rescuePromptChannelId = 'rescue_prompt'",
      ]) {
        expect(s, contains(r), reason: r);
      }
      for (final anglicky in const <String>[
        "'High Glucose Alarm'",
        "'Low Glucose Alarm'",
        "'Signal Lost'",
        "'CGM Monitoring'",
      ]) {
        expect(s, isNot(contains(anglicky)), reason: anglicky);
      }
    });

    test('⛔ důležitost kanálů v definicích beze změny', () {
      final s = _src();
      String blok(String nazev) {
        final od = s.indexOf(nazev);
        expect(od, greaterThan(-1), reason: nazev);
        return s.substring(od, s.indexOf('),', od));
      }

      expect(blok('NazvyKanalu.monitorovaniNazev,'),
          contains('importance: Importance.low'),);
      expect(blok('NazvyKanalu.vysokaNazev,'),
          contains('importance: Importance.high'),);
      expect(blok('NazvyKanalu.nizkaNazev,'),
          contains('importance: Importance.max'),);
      expect(blok('NazvyKanalu.ztrataSignaluNazev,'),
          contains('importance: Importance.defaultImportance'),);
    });

    test('⛔ důležitost při zobrazení (show) se odvozuje z ID jako dřív', () {
      final s = _src();
      expect(
        s,
        contains('importance: isLowAlarm\n'
            '              ? Importance.max\n'
            '              : channelId == _alarmHighChannelId\n'
            '                  ? Importance.high\n'
            '                  : Importance.defaultImportance,'),
      );
      expect(s, contains('          channelId,\n'
          '          // ⭐ U14 / E2: český NÁZEV'),);
    });
  });

  test('⛔ seznam ID kanálů v CELÉM lib/ = stav commitu 262e54c4 (auditor U14)',
      () {
    // Vytaženo stejnými vzory z `git show 262e54c4:mobile/lib/**` (jen čtení).
    // `alarm_low_channel_id` je klíč prefs se jménem kanálu — vzor ho chytí
    // také, v obou stavech stejně.
    const ocekavane = <String>{
      'alarm_low_channel_id', 'appointment_reminder', 'bp_reminder',
      'cgm_alarm_high', 'cgm_alarm_low', 'cgm_alarm_low_dnd',
      'cgm_foreground', 'cgm_monitor_watchdog', 'cgm_signal_lost',
      'data_source_contradiction', 'glucose_alerts', 'hypo_prediction_alert',
      'insulin_dose_reminder', 'insulin_low', 'insulin_needle',
      'night_hypo_pattern_alert', 'pizza_effect_reminder', 'post_meal_high',
      'post_meal_hypo', 'post_meal_late', 'post_meal_low', 'proactive_gentle',
      'proactive_hypo_window', 'reconsent_lhuta', 'rescue_prompt',
      'sensor_expiry', 'sick_day_alerts', 'supply_low', 'ucet_odhlasen',
    };
    final vzory = <RegExp>[
      RegExp(r"[cC]hannelId\s*=\s*'([a-z0-9_]+)'"),
      RegExp(r"AndroidNotificationChannel\(\s*'([a-z0-9_]+)'"),
      RegExp(r"\bid:\s*'(post_meal_[a-z]+)'"),
      RegExp(r"AndroidNotificationDetails\(\s*'([a-z0-9_]+)'"),
    ];
    final nalezene = <String>{};
    for (final f in Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart'))
        .where((f) => !f.path.replaceAll(r'\', '/').contains('/l10n/'))) {
      final t = f.readAsStringSync();
      for (final v in vzory) {
        nalezene.addAll(v.allMatches(t).map((m) => m.group(1)!));
      }
    }
    expect(nalezene, ocekavane);
  });

  group('⛔ E2 — podmínky alarmů beze změny (zdroj)', () {
    test('trend, rychlé změny a prahy: podmínky a ID notifikací', () {
      final s = _src();
      for (final podminka in const <String>[
        'if (rapidRiseEnabled && trendMmolPerMin > rapidRiseThreshold) {',
        'else if (rapidFallEnabled && trendMmolPerMin < -rapidFallThreshold) {',
        'value > risingThreshold &&\n'
            '          trendMmolPerMin > 0 &&\n'
            '          trendMmolPerMin <= rapidRiseThreshold &&',
        'value < fallingThreshold &&\n'
            '          trendMmolPerMin < 0 &&\n'
            '          trendMmolPerMin >= -rapidFallThreshold) {',
        'prevValue < highThreshold &&\n        value >= highThreshold) {',
        'prevValue > lowThreshold &&\n        value <= lowThreshold) {',
        '_crossSourceAlarmWindow = Duration(seconds: 90)',
        'static const Duration _trendAlarmCooldown = Duration(minutes: 30);',
        'id: isLow ? 2 : 1,',
        'asAlarmCategory: isLow,',
        '? AlarmDndService.lowAlarmChannelId(prefs)\n          : _alarmHighChannelId,',
        'if (value < 3.9) {',
      ]) {
        expect(s, contains(podminka), reason: podminka);
      }
      for (final id in const <String>[
        'id: 4,', 'id: 5,', 'id: 6,', 'id: 7,', 'id: 21,', 'id: 3,',
      ]) {
        expect(s, contains(id), reason: id);
      }
    });

    test('staré texty alarmů ve zdroji už nejsou', () {
      final s = _src();
      expect(s, isNot(contains("'(pod práh'")));
      expect(s, isNot(contains("'(překročen práh'")));
      expect(s, isNot(contains(r"'(nad ${risingThreshold")));
      expect(s, isNot(contains(r"'(pod ${fallingThreshold")));
    });
  });
}
