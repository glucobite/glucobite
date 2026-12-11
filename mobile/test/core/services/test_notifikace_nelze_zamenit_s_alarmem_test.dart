// 🔬 POJISTKA: testovací notifikace ⛔ NESMÍ sáhnout na ostrý alarm
//
// PROČ VZNIKLA
// ------------
// 16. 9. 2026 se `sendTestNotification()` zpřístupnilo uživateli v Nastavení
// (do té doby ho volala jen `/debug`, která je v release zablokovaná).
// ⭐ Než se to udělalo, diagnostika našla DVĚ věci, kvůli kterým by naivní
// provedení uškodilo:
//
//   1. 🔴 Test jde kanálem `cgm_alarm_high` — ⛔ JINÝM, než jde hypo alarm.
//      ⇒ Může projít zeleně i tehdy, když by noční alarm nezazněl.
//      Proto se tlačítko jmenuje „Vyzkoušet notifikaci", ⛔ ne „Test alarmu".
//   2. 🔴 Kdyby někdo test přesměroval na `cgm_alarm_low_dnd` dřív, než ho
//      legálně založí `AlarmDndService`, Android ho vytvoří s
//      `bypassDnd = false` — a to je NEVRATNÉ. Noční alarm by od té chvíle
//      ⛔ nikdy nepřebil Nerušit.
//
// ⭐⭐ PRAVIDLO: *Zkouška, která jde jinou cestou než to zkoušené, ⛔ není
// zkouška — je to ujištění.*
//
// 🪤 A POZOR NA SAMOTNÝ TENHLE TEST: zdrojový soubor ty zakázané řetězce
// **zmiňuje v komentářích** (právě proto, aby varoval). ⇒ Hledání v holém
// textu by spadlo na vlastní dokumentaci.
// ⭐⭐ PRAVIDLO (poučení z 16. 9. ráno): *Měřidlo musí měřit KÓD, ⛔ ne
// komentář, který ho vysvětluje.* Proto `_bezKomentaru()` + pozitivní
// kontrola, že ten ořez opravdu něco nechal.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/background_monitor_watchdog.dart';

/// Zahodí `//` i `///` komentáře. ⭐ Ořez je BEZPEČNÝ SMĚR — po něm zbude
/// MÍŇ textu, takže test může leda přehlédnout, ⛔ nikdy ne obvinit nevinného.
String _bezKomentaru(String zdroj) => zdroj
    .split('\n')
    .where((r) => !r.trimLeft().startsWith('//'))
    .join('\n');

String _telo() {
  final f = File('lib/core/services/background_cgm_service.dart');
  if (!f.existsSync()) {
    fail('⛔ Nenašel jsem background_cgm_service.dart — test měří něco jiného, '
        'než si myslí.');
  }
  return _bezKomentaru(f.readAsStringSync());
}

/// Vyřízne tělo `sendTestNotification()` — od jeho hlavičky po první
/// následující `  static `, což je začátek další metody.
String _telSendTest(String zdroj) {
  final zacatek = zdroj.indexOf('static Future<void> sendTestNotification()');
  if (zacatek < 0) {
    fail('⛔ `sendTestNotification()` v souboru není. Buď se přejmenovala, '
        'nebo zmizela — obojí chce ruční kontrolu, ⛔ ne zelený test.');
  }
  final zbytek = zdroj.substring(zacatek + 10);
  final konec = zbytek.indexOf('\n  static ');
  return konec < 0 ? zbytek : zbytek.substring(0, konec);
}

void main() {
  group('🪤 pojistka pod tímhle testem', () {
    test('⭐ ořez komentářů něco NECHAL (jinak by vše prošlo naprázdno)', () {
      final t = _telo();
      expect(t.contains('sendTestNotification'), isTrue,
          reason: '⛔ Po ořezu nezbyl ani název metody — ořez je moc hladový '
              'a všechny asserty níž by byly bezcenné.',);
      expect(t.length, greaterThan(10000),
          reason: '⛔ Ze souboru zbylo podezřele málo textu.',);
    });

    test('⭐ ořez opravdu MAŽE komentáře (negativní kontrola)', () {
      expect(_bezKomentaru('  // tajemství\n  kod();'), isNot(contains('tajemství')));
      expect(_bezKomentaru('  // tajemství\n  kod();'), contains('kod();'));
    });
  });

  group('🔴 ID testovací notifikace se ⛔ nesmí krýt s ostrým alarmem', () {
    test('⛔ ID 43 patří POJISTCE MRTVÉHO MUŽE — a nikomu jinému', () {
      expect(BackgroundCgmService.testNotificationId,
          isNot(BackgroundMonitorWatchdog.notifId),
          reason: '🔴🔴 Kdyby se ta dvě ID srovnala, testovací notifikace by '
              'PŘEPSALA nebo ZRUŠILA hlášku „sledování neběží — alarmy se '
              'NEVYHODNOCUJÍ". ⇒ Uživatel by si otestoval notifikace a tím '
              'si umlčel jedinou pojistku, která mu o výpadku řekne.',);
    });

    test('⛔ ID se nekryje s žádným ostrým alarmem ani hláškou', () {
      // Jmenovitý seznam z `background_cgm_service.dart` (hyper=1, hypo=2,
      // ztráta signálu=3/41, trendy=4-7, dávka/ostatní, FGS=888).
      const obsazena = <int>{1, 2, 3, 4, 5, 6, 7, 10, 11, 21, 22, 30, 31, 33,
          41, 42, 43, 44, 50, 888,};
      expect(obsazena.contains(BackgroundCgmService.testNotificationId), isFalse,
          reason: '🔴 ID ${BackgroundCgmService.testNotificationId} už někdo '
              'používá. Dvě notifikace se stejným ID se na Androidu PŘEPISUJÍ.',);
    });
  });

  group('🔴 test ⛔ NESAHÁ na vyhodnocování alarmů', () {
    test('⛔ nedotýká se dedup značek prahových alarmů', () {
      expect(_telSendTest(_telo()).contains('bgcgm_alarm_shown_'), isFalse,
          reason: '🔴 Test by přepsal značku „tenhle alarm už jsem ukázal" ⇒ '
              'skutečný hypo alarm by se pak mohl PŘESKOČIT.',);
    });

    test('⛔ nezapisuje se do serverového logu notifikací', () {
      expect(_telSendTest(_telo()).contains('_logNotification'), isFalse,
          reason: '⚠️ Test v serverovém logu by zkreslil zpětné vyhodnocení '
              'noci — vypadal by jako doručený alarm.',);
    });

    test('⛔ nesahá na frontu budíků ani na plánovač', () {
      final telo = _telSendTest(_telo());
      expect(telo.contains('ScheduledNotificationQueue'), isFalse);
      expect(telo.contains('ExactAlarmScheduler'), isFalse,
          reason: '🔴 Zásah do fronty by mohl odzbrojit nasazený budík.',);
    });

    test('🔴🔴 ⛔ NEPOSÍLÁ se kanálem hypo alarmu', () {
      final telo = _telSendTest(_telo());
      expect(telo.contains('lowAlarmChannelId'), isFalse,
          reason: '🔴🔴 NEVRATNÁ PAST: když `cgm_alarm_low_dnd` ještě '
              'neexistuje, Android ho založí SÁM s `bypassDnd = false` — a '
              'vlastnosti kanálu už NIKDY nejdou změnit. Hypo alarm by od té '
              'chvíle ⛔ nepřebil Nerušit. Kdo tohle mění, musí nejdřív zavolat '
              '`AlarmDndService.refresh()`.',);
      expect(telo.contains('_alarmLowChannelId'), isFalse);
    });

    test('⭐ do historie se zapíše jako TEST, ⛔ ne jako glykémie', () {
      expect(_telSendTest(_telo()).contains("type: 'test_notification'"), isTrue,
          reason: '🪤 Bez toho se test uloží pod `cgm_alarm_high` a v Centru '
              'notifikací se tváří jako „Vysoká glykémie" ⇒ falešná stopa při '
              'zpětné rekonstrukci noci.',);
    });
  });

  group('📡 CGM zdroj: „nevíme" ⛔ NENÍ „připojeno"', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('🔴 doložený nález (žádný živý zdroj) ⇒ false', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.cgmNoLiveSourceAt: 1756600000000,
      });
      final prefs = await SharedPreferences.getInstance();
      expect(BackgroundCgmService.reportedCgmSourceConnected(prefs), isFalse);
    });

    test('⛔⛔ chybějící značka ⛔ NENÍ důkaz připojení ⇒ null, NIKDY true',
        () async {
      final prefs = await SharedPreferences.getInstance();
      expect(
        BackgroundCgmService.reportedCgmSourceConnected(prefs),
        isNull,
        reason: '🔴 Kdyby to vracelo `true`, dohled by hlásil „✅ zdroj '
            'připojen" i na čerstvé instalaci, kde popředí nikdy neběželo. '
            '⭐ Absence značky ⛔ NENÍ důkaz opaku — `_detectCgmSourceWarning` '
            'se dřív otočí na reset trezoru / chybějící token / selhaný '
            'Dexcom login a značky se vůbec nedotkne.',
      );
    });

    test('⭐ ⛔ NEVRACÍ true za ŽÁDNÉHO stavu prefs', () async {
      // Pozitivní kontrola doktríny: projdeme pár realistických kombinací.
      for (final stav in <Map<String, Object>>[
        <String, Object>{},
        <String, Object>{PrefKeys.secureStorageResetAt: 1756600000000},
        <String, Object>{PrefKeys.cgmNoLiveSourceAt: 1756600000000},
        <String, Object>{'bgcgm_enabled': true},
      ]) {
        SharedPreferences.setMockInitialValues(stav);
        final prefs = await SharedPreferences.getInstance();
        expect(BackgroundCgmService.reportedCgmSourceConnected(prefs),
            isNot(isTrue),
            reason: '⛔ Pro stav $stav vyšlo `true` — to helper ⛔ nesmí umět.',);
      }
    });
  });
}
