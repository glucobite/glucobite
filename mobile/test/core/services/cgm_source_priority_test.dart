// Priorita CGM zdroje — arbitráž „která hodnota je ta aktuální" (2026-08-25).
//
// 🔁 SKUPINA „ALARMY vs preference" PŘEPSÁNA 25. 9. 2026 — rozhodnutí
// majitele K2-1 / K3-1: *„pokud mám data ze dvou CGM → beru ten s prioritou
// na všechno včetně alarmů"*. Do 25. 9. tu testy tvrdily opak („preference
// NEUMÍ schovat hypo z druhého senzoru"). Teď ověřují, že alarm bere
// TENTÝŽ zdroj jako obrazovka, včetně vědomého důsledku (DK2): prioritní
// Dexcom 5,0 + Libre 3,2 ⇒ alarm podle Dexcomu (hypo z Libre nepřijde).
//
// Testy jsou ČISTĚ FUNKČNÍ (žádný Drift, žádné `libsqlite3`), takže běží
// i tam, kde DAO testy padají na chybějící nativní knihovně.
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';

final DateTime now = DateTime(2026, 8, 25, 12);

CgmRowLike libre(double value, {int minutesAgo = 0, bool calibration = false}) =>
    CgmRowLike(
      source: 'libre_api',
      value: value,
      timestamp: now.subtract(Duration(minutes: minutesAgo)),
      isCalibration: calibration,
    );

CgmRowLike dexcom(double value, {int minutesAgo = 0}) => CgmRowLike(
      source: 'dexcom_share',
      value: value,
      timestamp: now.subtract(Duration(minutes: minutesAgo)),
    );

const preferDexcom = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'dexcom_share',
);
const preferLibre = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'libre_linkup',
);

void main() {
  group('registr zdrojů (žádné natvrdo libre vs dexcom)', () {
    test('mapuje všechny Libre cesty na jeden zdroj', () {
      for (final s in ['libre_api', 'ble', 'nfc', 'juggluco_bridge']) {
        expect(CgmSourceRegistry.forSourceValue(s)?.id, 'libre_linkup',
            reason: s,);
      }
    });

    test('Dexcom je vlastní zdroj', () {
      expect(CgmSourceRegistry.forSourceValue('dexcom_share')?.id,
          'dexcom_share',);
    });

    test('ruční zadání ani neznámý zdroj nejsou senzor', () {
      expect(CgmSourceRegistry.forSourceValue('manual'), isNull);
      expect(CgmSourceRegistry.forSourceValue('mock'), isNull);
      expect(CgmSourceRegistry.forSourceValue(''), isNull);
    });

    test('ID zdrojů se shodují se serverovým registrem cgm_ingest_guard', () {
      // Pod těmihle ID se preference ukládá do
      // user_profiles.data_source_preferences["cgm"]["preferred"] a čte ji
      // OBĚ strany. Přejmenování = tichá ztráta nastavení uživatele.
      expect(
        CgmSourceRegistry.catalog.map((d) => d.id).toList(),
        // 🔌 Vlna Syai (S1, 27. 10. 2026): ID `syai` = server `CgmSourceGuard.id`.
        ['libre_linkup', 'dexcom_share', 'syai'],
      );
    });
  });

  group('preference — parsování je fail-safe', () {
    test('nesmysl ze serveru → dnešní chování', () {
      for (final raw in <Object?>[
        null,
        'nope',
        <String, dynamic>{},
        {'mode': 'prefer'}, // bez zdroje
        {'mode': 'prefer', 'preferred': 'neexistuje'},
        {'mode': 'wat', 'preferred': 'dexcom_share'},
      ]) {
        expect(CgmSourcePreference.fromJson(raw).isLatest, isTrue,
            reason: '$raw',);
      }
    });

    test('platná preference projde a serializuje se zpět', () {
      final p = CgmSourcePreference.fromJson(
        {'mode': 'prefer', 'preferred': 'dexcom_share'},
      );
      expect(p.isLatest, isFalse);
      expect(p.preferredId, 'dexcom_share');
      expect(p.preferredLabel, 'Dexcom');
      expect(p.toJson(), {'mode': 'prefer', 'preferred': 'dexcom_share'});
    });

    test('výchozí se serializuje jako latest', () {
      expect(CgmSourcePreference.defaults.toJson(), {'mode': 'latest'});
    });
  });

  group('výběr hodnoty', () {
    test('BEZ NASTAVENÍ je chování TOTOŽNÉ s dnešním (nejnovější vyhrává)', () {
      final s = CgmSourceSelector.select(
        [libre(9.0), dexcom(5.0, minutesAgo: 3)],
        now: now,
      );
      expect(s.chosen!.sourceId, 'libre_linkup');
      expect(s.value, 9.0);
      expect(s.fellBack, isFalse);
    });

    test('opačně taky — vyhrává prostě to nejnovější', () {
      final s = CgmSourceSelector.select(
        [libre(9.0, minutesAgo: 4), dexcom(5.0)],
        now: now,
      );
      expect(s.chosen!.sourceId, 'dexcom_share');
    });

    test('PREFEROVANÝ zdroj vyhraje i se STARŠÍ hodnotou', () {
      // Jádro zadání: Libre chodí 1×/min, Dexcom 1×/5 min → bez priority by
      // Libre vyhrál prakticky vždy.
      final s = CgmSourceSelector.select(
        [libre(9.0), dexcom(5.0, minutesAgo: 4)],
        preference: preferDexcom,
        now: now,
      );
      expect(s.chosen!.sourceId, 'dexcom_share');
      expect(s.value, 5.0);
      expect(s.fellBack, isFalse);
    });

    test('preferovaný zdroj na hraně čerstvosti (15 min) ještě vyhrává', () {
      final s = CgmSourceSelector.select(
        [libre(9.0), dexcom(5.0, minutesAgo: 15)],
        preference: preferDexcom,
        now: now,
      );
      expect(s.chosen!.sourceId, 'dexcom_share');
    });

    test('VÝPADEK preferovaného → sáhne se na druhý zdroj', () {
      final s = CgmSourceSelector.select(
        [libre(9.0, minutesAgo: 1), dexcom(5.0, minutesAgo: 40)],
        preference: preferDexcom,
        now: now,
      );
      expect(s.chosen!.sourceId, 'libre_linkup');
      expect(s.fellBack, isTrue);
      expect(s.fellBackFromLabel, 'Dexcom');
    });

    test('preferovaný zdroj vůbec neměří → fallback, ne prázdno', () {
      final s = CgmSourceSelector.select(
        [libre(9.0)],
        preference: preferDexcom,
        now: now,
      );
      expect(s.value, 9.0);
      expect(s.fellBack, isTrue);
    });

    test('kalibrace ani ruční zadání nepřebijou CGM', () {
      // Kalibrace a prst z glukometru nejsou průběžné měření senzoru — nesmí
      // se stát „aktuální glykémií" jen proto, že mají nejnovější razítko.
      final s = CgmSourceSelector.select(
        [
          libre(9.0, calibration: true),
          CgmRowLike(source: 'manual', value: 3.0, timestamp: now),
        ],
        now: now,
      );
      expect(s.chosen, isNull);
    });

    test('kalibrace nepřebije platné CGM čtení téhož zdroje', () {
      final s = CgmSourceSelector.select(
        [libre(3.0, calibration: true), libre(9.0, minutesAgo: 2)],
        now: now,
      );
      expect(s.value, 9.0);
    });

    test('bez dat je výsledek prázdný, ne výjimka', () {
      final s = CgmSourceSelector.select(const <CgmRowLike>[], now: now);
      expect(s.chosen, isNull);
      expect(s.value, isNull);
    });

    test('per-source se hlásí i pro nevybraný zdroj (duální readout)', () {
      final s = CgmSourceSelector.select(
        [libre(9.0), dexcom(5.0, minutesAgo: 2)],
        now: now,
      );
      expect(s.perSource.map((c) => c.sourceId),
          containsAll(['libre_linkup', 'dexcom_share']),);
    });

    test('pořadí per-source je stabilní (registr), ne dle času', () {
      final a = CgmSourceSelector.select([libre(9.0), dexcom(5.0)], now: now);
      final b = CgmSourceSelector.select([dexcom(5.0), libre(9.0)], now: now);
      expect(a.perSource.map((c) => c.sourceId).toList(),
          b.perSource.map((c) => c.sourceId).toList(),);
    });
  });

  group('🔁 K2-1: ALARMY berou PRIORITNÍ senzor (selectForAlarm)', () {
    test(
        'K2-1/K3-1 VĚDOMÝ DŮSLEDEK: prioritní Dexcom 5,0 (čerstvý) + Libre 3,2 '
        '⇒ alarm podle Dexcomu', () {
      // Majitel K2-1: „beru ten s prioritou na všechno včetně alarmů";
      // K3-1: „ANO". Do 25. 9. 2026 tenhle test tvrdil opak (alarm musí
      // vidět nejhorší hodnotu ze všech senzorů) — pravidlo #2 je zrušené.
      final rows = [libre(3.2), dexcom(5.0, minutesAgo: 1)];
      final shown = CgmSourceSelector.select(
        rows,
        preference: preferDexcom,
        now: now,
      );
      final alarm = CgmSourceSelector.selectForAlarm(
        rows,
        preference: preferDexcom,
        now: now,
      );
      expect(shown.value, 5.0, reason: 'zobrazí se prioritní Dexcom');
      expect(alarm.sourceId, 'dexcom_share');
      expect(alarm.newest!.value, 5.0,
          reason: 'alarm hodnotí TUTÉŽ hodnotu jako obrazovka (K2-1)',);
      expect(alarm.series.map((r) => r.value), isNot(contains(3.2)),
          reason: 'body neprioritního senzoru do alarmu nevstupují (DK2)',);
      expect(alarm.fellBack, isFalse);
    });

    test('a naopak — prioritní Libre 6,0 ⇒ alarm podle Libre, ne Dexcom 3,1',
        () {
      final rows = [libre(6.0), dexcom(3.1, minutesAgo: 2)];
      final alarm = CgmSourceSelector.selectForAlarm(
        rows,
        preference: preferLibre,
        now: now,
      );
      expect(alarm.sourceId, 'libre_linkup');
      expect(alarm.newest!.value, 6.0);
    });

    test('K3-1: prioritní mlčí > 15 min ⇒ alarm podle druhého senzoru', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [libre(3.2, minutesAgo: 1), dexcom(5.0, minutesAgo: 16)],
        preference: preferDexcom,
        now: now,
      );
      expect(alarm.sourceId, 'libre_linkup');
      expect(alarm.newest!.value, 3.2);
      expect(alarm.fellBack, isTrue);
      expect(alarm.fellBackFromLabel, 'Dexcom');
    });

    test('data jen z jednoho senzoru ⇒ ten jeden, bez ohledu na prioritu', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [libre(3.2)],
        preference: preferDexcom,
        now: now,
      );
      expect(alarm.sourceId, 'libre_linkup');
      expect(alarm.newest!.value, 3.2);
    });

    test('výběr pro alarm == výběr obrazovky (jedno pravidlo, žádná kopie)',
        () {
      final cases = <List<CgmRowLike>>[
        [libre(9.0), dexcom(5.0, minutesAgo: 3)],
        [libre(9.0, minutesAgo: 4), dexcom(5.0)],
        [libre(9.0, minutesAgo: 1), dexcom(5.0, minutesAgo: 40)],
        [libre(3.2), dexcom(5.0, minutesAgo: 15)],
      ];
      for (final pref in [
        CgmSourcePreference.defaults,
        preferDexcom,
        preferLibre,
      ]) {
        for (final rows in cases) {
          final shown =
              CgmSourceSelector.select(rows, preference: pref, now: now);
          final alarm = CgmSourceSelector.selectForAlarm(
            rows,
            preference: pref,
            now: now,
          );
          expect(alarm.sourceId, shown.chosen!.sourceId,
              reason: '${pref.toJson()} / $rows',);
          expect(alarm.newest!.value, shown.value);
        }
      }
    });

    test('řada pro trend je z JEDNOHO zdroje, od nejnovějšího, bez duplicit',
        () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [
          libre(5.0, minutesAgo: 2),
          dexcom(4.0, minutesAgo: 3),
          libre(5.2, minutesAgo: 1),
          libre(5.2, minutesAgo: 1), // tentýž bod z LLU i ze serveru
          libre(4.0, calibration: true),
        ],
        now: now,
      );
      expect(alarm.sourceId, 'libre_linkup');
      expect(alarm.series.map((r) => r.value).toList(), [5.2, 5.0]);
    });

    test('bez CGM zdroje z registru ⇒ legacy řada (nic se neztiší)', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [
          CgmRowLike(
            source: 'server',
            value: 3.0,
            timestamp: now.subtract(const Duration(minutes: 1)),
          ),
        ],
        now: now,
      );
      expect(alarm.sourceId, isNull);
      expect(alarm.newest!.value, 3.0);
      expect(alarm.drivesAlarm('libre_linkup'), isTrue,
          reason: 'fail-open: bez výběru se alarmuje',);
    });

    test('drivesAlarm: jen vybraný zdroj řídí alarm (pro pollery V1-B)', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [libre(3.2), dexcom(5.0, minutesAgo: 1)],
        preference: preferDexcom,
        now: now,
      );
      expect(alarm.drivesAlarm('dexcom_share'), isTrue);
      expect(alarm.drivesAlarm('libre_linkup'), isFalse);
    });
  });

  // 🆕 O1 → c (25. 9. 2026, majitel *„jednoznačně C"*): priorita NENÍ
  // nastavená + ≥ 2 čerstvé senzory ⇒ alarmuje KAŽDÝ čerstvý senzor.
  group('🆕 O1 → c: priorita nenastavená + dva čerstvé senzory', () {
    test('⭐ Libre 5,0 (1 min) + Dexcom 3,2 (4 min) ⇒ oba řídí alarm', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [libre(5.0, minutesAgo: 1), dexcom(3.2, minutesAgo: 4)],
        now: now,
      );
      // Obrazovka dál ukazuje nejnovější (Libre) — výběr obrazovky beze změny.
      expect(alarm.sourceId, 'libre_linkup');
      expect(alarm.evaluatesAll, isTrue);
      expect(alarm.drivesAlarm('libre_linkup'), isTrue);
      expect(alarm.drivesAlarm('dexcom_share'), isTrue,
          reason: 'dnes (V1) by Dexcom 3,2 alarm neřídil ⇒ hypo propadne',);
      expect(alarm.seriesFor('dexcom_share').map((r) => r.value).toList(), [3.2]);
      expect(alarm.seriesFor('libre_linkup').map((r) => r.value).toList(), [5.0]);
      expect(
        alarm.alarmTargets.map((t) => t.newest!.value).toList(),
        [5.0, 3.2],
        reason: 'od nejvyšší k nejnižší',
      );
    });

    test('jen jeden čerstvý (Dexcom 16 min) ⇒ jen Libre (DK2 bod 3)', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [libre(5.0, minutesAgo: 1), dexcom(3.2, minutesAgo: 16)],
        now: now,
      );
      expect(alarm.evaluatesAll, isFalse);
      expect(alarm.drivesAlarm('dexcom_share'), isFalse);
      expect(alarm.alarmTargets.single.sourceId, 'libre_linkup');
    });

    test('s NASTAVENOU prioritou beze změny (K2-1 / DK2)', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [libre(3.2), dexcom(5.5, minutesAgo: 1)],
        preference: preferDexcom,
        now: now,
      );
      expect(alarm.evaluatesAll, isFalse);
      expect(alarm.drivesAlarm('libre_linkup'), isFalse);
      expect(alarm.seriesFor('libre_linkup').map((r) => r.value).toList(), [5.5],
          reason: 'mimo režim „oba" vrací řadu vybraného zdroje',);
    });

    test('⭐ N1 zůstává: bod „z budoucnosti" se do režimu „oba" nedostane', () {
      final alarm = CgmSourceSelector.selectForAlarm(
        [libre(5.0, minutesAgo: 1), dexcom(3.2, minutesAgo: -60)],
        now: now,
      );
      expect(alarm.evaluatesAll, isFalse);
      expect(alarm.drivesAlarm('dexcom_share'), isFalse);
    });
  });

  group('🆕 O1 → c: výzva „který senzor je hlavní?" (CgmPriorityPrompt)', () {
    const oba = <String>['libre_linkup', 'dexcom_share'];

    test('dva čerstvé + priorita nenastavená ⇒ zeptat se', () {
      expect(
        CgmPriorityPrompt.decide(
          preference: CgmSourcePreference.defaults,
          freshSourceIds: oba,
          now: now,
        ),
        CgmPriorityPromptMode.ask,
      );
    });

    test('priorita nastavená ⇒ nic', () {
      expect(
        CgmPriorityPrompt.decide(
          preference: preferDexcom,
          freshSourceIds: oba,
          now: now,
        ),
        CgmPriorityPromptMode.hidden,
      );
    });

    test('jen jeden čerstvý / neznámé zdroje / duplicita ⇒ nic', () {
      for (final ids in <List<String>>[
        <String>['libre_linkup'],
        <String>['libre_linkup', 'libre_linkup'],
        <String>['libre_linkup', 'mock'],
        <String>[],
      ]) {
        expect(
          CgmPriorityPrompt.decide(
            preference: CgmSourcePreference.defaults,
            freshSourceIds: ids,
            now: now,
          ),
          CgmPriorityPromptMode.hidden,
          reason: '$ids',
        );
      }
    });

    test('„Později" ⇒ 24 h jen řádek, potom znovu otázka', () {
      final until = now.add(CgmPriorityPrompt.snoozeFor);
      expect(CgmPriorityPrompt.snoozeFor, const Duration(hours: 24));
      expect(
        CgmPriorityPrompt.decide(
          preference: CgmSourcePreference.defaults,
          freshSourceIds: oba,
          snoozedUntil: until,
          now: now.add(const Duration(hours: 23, minutes: 59)),
        ),
        CgmPriorityPromptMode.reminder,
      );
      expect(
        CgmPriorityPrompt.decide(
          preference: CgmSourcePreference.defaults,
          freshSourceIds: oba,
          snoozedUntil: until,
          now: now.add(const Duration(hours: 24)),
        ),
        CgmPriorityPromptMode.ask,
      );
    });
  });

  group('rozpor mezi zdroji', () {
    CgmDiscrepancy? detect(List<CgmRowLike> rows) =>
        CgmSourceSelector.select(rows, now: now).discrepancy;

    test('BĚŽNÝ rozdíl dvou CGM NEhlásí (jinak se hláška znecitliví)', () {
      for (final delta in [0.2, 0.6, 1.0, 1.4, 1.6]) {
        expect(detect([libre(7.0), dexcom(7.0 + delta, minutesAgo: 1)]), isNull,
            reason: 'delta=$delta',);
      }
    });

    test('Libre 3,2 vs Dexcom 5,0 (příklad ze zadání) SE hlásí', () {
      final d = detect([libre(3.2), dexcom(5.0, minutesAgo: 1)]);
      expect(d, isNotNull);
      expect(d!.lower.label, 'Libre');
      expect(d.lower.value, 3.2);
      expect(d.higher.label, 'Dexcom');
      expect(d.higher.value, 5.0);
      expect(d.delta, 1.8);
    });

    test('při vysokých hodnotách rozhoduje relativní práh', () {
      // 16,0 vs 18,2 = 2,2 mmol/L (nad podlahou 1,7), ale jen 13,75 %
      // → v mezích obou přístrojů, nehlásíme.
      expect(detect([libre(16.0), dexcom(18.2, minutesAgo: 1)]), isNull);
      // 16,0 vs 20,0 = 25 % → hlásíme.
      expect(detect([libre(16.0), dexcom(20.0, minutesAgo: 1)]), isNotNull);
    });

    test('měření daleko od sebe v čase NENÍ rozpor (glykémie se pohnula)', () {
      expect(detect([libre(3.2), dexcom(5.0, minutesAgo: 12)]), isNull);
    });

    test('zastaralý zdroj NENÍ rozpor (ten jen nechodí)', () {
      expect(detect([libre(3.2), dexcom(9.0, minutesAgo: 40)]), isNull);
    });

    test('jediný zdroj nikdy nehlásí rozpor', () {
      expect(detect([libre(3.2), libre(9.0, minutesAgo: 1)]), isNull);
    });
  });
}
