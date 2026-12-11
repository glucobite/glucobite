// ⭐ Web 10. kolo (25. 11. 2026, majitel „ano … defaultne ale vypnute“, R1 5 min,
// auditor W5): alarm nízké glykémie volitelně hraje dokola.
// Negativní testy: vypnuto = beze změny, jen nízká glykémie, jen kanál přes
// Nerušit, mez, nečitelné prefs ⇒ vypnuto.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/alarm_dokola.dart';

void main() {
  const dnd = AlarmDndService.bypassLowChannelId;
  const puvodni = AlarmDndService.legacyLowChannelId;

  test('výchozí VYPNUTO (prefs bez klíče)', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    expect(AlarmDokola.vychozi, isFalse);
    expect(AlarmDokola.zapnuto(prefs), isFalse);
  });

  test('zapnuto jen přepínačem', () async {
    SharedPreferences.setMockInitialValues({AlarmDokola.prefKey: true});
    expect(AlarmDokola.zapnuto(await SharedPreferences.getInstance()), isTrue);
  });

  test('dokola JEN: zapnuto + prahový alarm (CATEGORY_ALARM) + kanál přes Nerušit', () {
    expect(AlarmDokola.hratDokola(zapnuto: true, channelId: dnd, asAlarmCategory: true), isTrue);
    // vypnuto = dosavadní chování
    expect(AlarmDokola.hratDokola(zapnuto: false, channelId: dnd, asAlarmCategory: true), isFalse);
    // trendové hlášky („klesá“, rychlý pokles) na stejném kanálu ne
    expect(AlarmDokola.hratDokola(zapnuto: true, channelId: dnd, asAlarmCategory: false), isFalse);
    // původní kanál (Nerušit vypnuté) ne — rozhodnutí auditora W5
    expect(AlarmDokola.hratDokola(zapnuto: true, channelId: puvodni, asAlarmCategory: true), isFalse);
    // jiný kanál (vysoká glykémie) ne
    expect(AlarmDokola.hratDokola(zapnuto: true, channelId: 'cgm_alarm_high', asAlarmCategory: true), isFalse);
  });

  test('příznaky: vypnuto = žádné, zapnuto = jen FLAG_INSISTENT (4)', () {
    expect(AlarmDokola.priznaky(false), isNull);
    expect(AlarmDokola.priznaky(true), [4]);
    expect(AlarmDokola.flagInsistent, 4);
  });

  test('mez 5 minut (R1 majitele)', () {
    expect(AlarmDokola.mezMinut, 5);
    expect(AlarmDokola.mez, const Duration(minutes: 5));
  });

  test('tichý přepis jen pro poslední zobrazení téhož ID', () {
    final a = AlarmDokola.zaznamenej(2);
    expect(AlarmDokola.jePosledni(2, a), isTrue);
    final b = AlarmDokola.zaznamenej(2); // opakování po 15 min
    expect(AlarmDokola.jePosledni(2, a), isFalse);
    expect(AlarmDokola.jePosledni(2, b), isTrue);
  });

  test('Nastavení: přepínač hned pod „přes Nerušit“, výchozí z AlarmDokola.vychozi', () {
    final s = File('lib/presentation/pages/settings/settings_page.dart').readAsStringSync();
    final dnd = s.indexOf('const _DndBypassTile(),');
    expect(dnd, greaterThan(0));
    expect(s.indexOf('const _AlarmDokolaTile(),'), greaterThan(dnd));
    expect(s, contains('bool _zapnuto = AlarmDokola.vychozi;'));
    expect(s, contains('l10n.alarmDokolaDesc(AlarmDokola.mezMinut)'));
  });

  group('zdroj background_cgm_service.dart', () {
    final zdroj = File('lib/core/services/background_cgm_service.dart').readAsStringSync();
    final i = zdroj.indexOf('static Future<void> _showNotification(');
    final telo = zdroj.substring(i, zdroj.indexOf('await NotificationCenter.record(', i));

    test('prefs se čtou jen ve větvi prahový alarm + kanál přes Nerušit', () {
      final vetev = telo.indexOf(
          'if (asAlarmCategory && channelId == AlarmDndService.bypassLowChannelId) {',);
      expect(vetev, greaterThan(0));
      expect(telo.indexOf('SharedPreferences.getInstance()'), greaterThan(vetev));
      expect('SharedPreferences.getInstance()'.allMatches(telo).length, 1);
    });

    test('příznak jen u hlasitého zobrazení, tichý přepis bez příznaku a onlyAlertOnce', () {
      // 1.50.0: bez příznaku i když hraje vlastní přehrávač (upozornění je tiché)
      expect(telo, contains('tise || prehravac ? null : AlarmDokola.priznaky(dokola)'));
      expect(telo, contains('onlyAlertOnce: tise'));
      expect(telo, contains('NotificationDetails(android: detaily(tise: false))'));
      expect(telo, contains('NotificationDetails(android: detaily(tise: true))'));
    });

    test('tichý přepis jen když je upozornění pořád v liště a jde o poslední zobrazení', () {
      expect(telo, contains('Future<void>.delayed(AlarmDokola.mez'));
      expect(telo, contains('AlarmDokola.jePosledni(id, generace)'));
      expect(telo, contains('getActiveNotifications()'));
      expect(telo, contains('!aktivni.any((n) => n.id == id)'));
    });

    test('chyba při čtení přepínače ⇒ vypnuto (dosavadní chování)', () {
      expect(telo, contains('} catch (_) {\n        dokola = false;'));
    });

    test('ID kanálů, ID notifikací a důležitost beze změny', () {
      expect(AlarmDndService.bypassLowChannelId, 'cgm_alarm_low_dnd');
      expect(AlarmDndService.legacyLowChannelId, 'cgm_alarm_low');
      expect(telo, contains('importance: isLowAlarm\n              ? Importance.max'));
      expect(zdroj, contains('static const int testLowAlarmNotificationId = 98;'));
    });
  });

  group('V-1 (1.49.1): po mezi ZRUŠIT a ukázat tiše', () {
    final zdroj = File('lib/core/services/background_cgm_service.dart').readAsStringSync();
    final i = zdroj.indexOf('Future<void>.delayed(AlarmDokola.mez');
    final timer = zdroj.substring(i, zdroj.indexOf('AlarmDokola.zaznamenej(id); // starší', i));

    test('po mezi se upozornění nejdřív zruší (cancel) a teprve pak ukáže znovu', () {
      final c = timer.indexOf('await _notifications.cancel(id);');
      final s = timer.indexOf('await _notifications.show(');
      expect(c, greaterThan(0));
      expect(s, greaterThan(c));
      expect(timer, contains('NotificationDetails(android: detaily(tise: true))'));
    });

    test('tiché zobrazení má silent (bez zvuku i u kanálu se zvukem)', () {
      expect(zdroj, contains('silent: tise || prehravac || doprovodTise,')); // + V5-4 (1.51.0)
    });

    test('zrušení jen pro poslední zobrazení, které je pořád v liště', () {
      final c = timer.indexOf('await _notifications.cancel(id);');
      expect(timer.indexOf('AlarmDokola.jePosledni(id, generace)'), lessThan(c));
      expect(timer.indexOf('!aktivni.any((n) => n.id == id)'), lessThan(c));
    });
  });
}
