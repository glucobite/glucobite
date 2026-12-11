// Rozpor u zdroje dat: „data chodí, ale máte je vypnuté" (2026-09) —
// ČISTÁ rozhodovací logika tiché notifikace (`ContradictionPolicy`).
//
// 🔴 PROTI ŠUMU — v tomhle projektu je varování nad stavem, který uživatele
// netrápí, trénink ignorovat varování. Testy hlídají tři nezávislé brzdy:
//   1. jednou za epizodu (true → true → true ⇒ jedna notifikace),
//   2. strop 30 dní per zdroj (i když epizody blikají),
//   3. noc 22:00–8:00 ⇒ ODLOŽENO, ⛔ ne zahozeno.
// A že se nic z toho neplete s alarmy: policy nezná glykémii, kanály ani
// pozadí — je to čistá funkce nad `bool` + stav + čas.
//
//   cd mobile && flutter test test/core/services/data_source_contradiction_policy_test.dart
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/data_source_contradiction_notifier.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // Pevný DENNÍ čas (10:00 místního), ať testy nezávisí na hodině spuštění.
  final day = DateTime(2026, 9, 10, 10, 0);
  // Pevný NOČNÍ čas (23:30).
  final night = DateTime(2026, 9, 10, 23, 30);

  ContradictionDecision decide(
    bool contradiction,
    ContradictionSourceState prev, {
    DateTime? now,
  }) =>
      ContradictionPolicy.decide(
        contradiction: contradiction,
        prev: prev,
        now: now ?? day,
      );

  group('isNight — okno 22:00–8:00', () {
    test('22:00 a 7:59 je noc; 8:00 a 21:59 není', () {
      expect(ContradictionPolicy.isNight(DateTime(2026, 9, 10, 22, 0)), isTrue);
      expect(ContradictionPolicy.isNight(DateTime(2026, 9, 10, 23, 59)), isTrue);
      expect(ContradictionPolicy.isNight(DateTime(2026, 9, 10, 0, 0)), isTrue);
      expect(ContradictionPolicy.isNight(DateTime(2026, 9, 10, 7, 59)), isTrue);
      expect(ContradictionPolicy.isNight(DateTime(2026, 9, 10, 8, 0)), isFalse);
      expect(ContradictionPolicy.isNight(DateTime(2026, 9, 10, 21, 59)), isFalse);
    });
  });

  group('decide — jednou za epizodu', () {
    test('receiving_anyway=false ⇒ nic, stav prázdný', () {
      final d = decide(false, const ContradictionSourceState());
      expect(d.action, ContradictionAction.none);
      expect(d.next, const ContradictionSourceState());
    });

    test('první true (ve dne) ⇒ notifikace + epizoda oznámená + strop', () {
      final d = decide(true, const ContradictionSourceState());
      expect(d.action, ContradictionAction.notify);
      expect(d.next.episodeActive, isTrue);
      expect(d.next.episodeNotified, isTrue);
      expect(d.next.lastNotifiedAt, day);
      expect(d.next.deferred, isFalse);
    });

    test('druhé true hned po sobě ⇒ ⛔ NIC (táž epizoda)', () {
      final first = decide(true, const ContradictionSourceState());
      final second = decide(
        true,
        first.next,
        now: day.add(const Duration(minutes: 5)),
      );
      expect(second.action, ContradictionAction.none);
      expect(second.next.episodeActive, isTrue);
      expect(second.next.episodeNotified, isTrue);
      // Strop zůstal na PRVNÍ notifikaci — nic se neposouvá.
      expect(second.next.lastNotifiedAt, day);
    });

    test('true trvá 40 dní ⇒ pořád táž epizoda ⇒ ⛔ nic ani po stropu', () {
      final first = decide(true, const ContradictionSourceState());
      final later = decide(
        true,
        first.next,
        now: day.add(const Duration(days: 40)),
      );
      expect(later.action, ContradictionAction.none);
      expect(later.next.lastNotifiedAt, day);
    });

    test('true → false ⇒ epizoda končí, strop (lastNotifiedAt) PŘEŽÍVÁ', () {
      final first = decide(true, const ContradictionSourceState());
      final ended = decide(
        false,
        first.next,
        now: day.add(const Duration(days: 1)),
      );
      expect(ended.action, ContradictionAction.none);
      expect(ended.next.episodeActive, isFalse);
      expect(ended.next.episodeNotified, isFalse);
      expect(ended.next.deferred, isFalse);
      expect(ended.next.lastNotifiedAt, day);
    });
  });

  group('decide — strop 30 dní přes blikající epizody', () {
    test('true → false → true za 2 dny ⇒ nová epizoda, ALE strop ⇒ ⛔ nic', () {
      final first = decide(true, const ContradictionSourceState());
      final ended = decide(
        false,
        first.next,
        now: day.add(const Duration(days: 1)),
      );
      final again = decide(
        true,
        ended.next,
        now: day.add(const Duration(days: 2)),
      );
      expect(again.action, ContradictionAction.none);
      // Epizoda běží, ale NENÍ označená jako oznámená — strop je brzda, ne
      // guma: až vyprší, má se o trvajícím rozporu dozvědět.
      expect(again.next.episodeActive, isTrue);
      expect(again.next.episodeNotified, isFalse);
      expect(again.next.lastNotifiedAt, day);
    });

    test('…a po vypršení stropu (31 dní) se táž trvající epizoda oznámí', () {
      final first = decide(true, const ContradictionSourceState());
      final ended = decide(
        false,
        first.next,
        now: day.add(const Duration(days: 1)),
      );
      final capped = decide(
        true,
        ended.next,
        now: day.add(const Duration(days: 2)),
      );
      expect(capped.action, ContradictionAction.none);
      final t31 = day.add(const Duration(days: 31));
      final afterCap = decide(true, capped.next, now: t31);
      expect(afterCap.action, ContradictionAction.notify);
      expect(afterCap.next.episodeNotified, isTrue);
      expect(afterCap.next.lastNotifiedAt, t31);
    });

    test('true → false → true po 31 dnech ⇒ nová epizoda ⇒ notifikace', () {
      final first = decide(true, const ContradictionSourceState());
      final ended = decide(
        false,
        first.next,
        now: day.add(const Duration(days: 10)),
      );
      final t31 = day.add(const Duration(days: 31));
      final again = decide(true, ended.next, now: t31);
      expect(again.action, ContradictionAction.notify);
      expect(again.next.lastNotifiedAt, t31);
    });

    test('přesně 30 dní ⇒ strop už NEDRŽÍ (< cap, ne <=)', () {
      final first = decide(true, const ContradictionSourceState());
      final ended = decide(
        false,
        first.next,
        now: day.add(const Duration(days: 1)),
      );
      final d = decide(
        true,
        ended.next,
        now: day.add(ContradictionPolicy.cap),
      );
      expect(d.action, ContradictionAction.notify);
    });

    test('🪤 hodiny posunuté ZPĚT (lastNotifiedAt v budoucnu) ⇒ bezpečná strana = nic',
        () {
      final prev = ContradictionSourceState(
        lastNotifiedAt: day.add(const Duration(days: 3)),
      );
      final d = decide(true, prev);
      expect(d.action, ContradictionAction.none);
    });
  });

  group('decide — noc: odložit, ⛔ ne zahodit', () {
    test('první true v noci ⇒ defer, epizoda NEoznámená, deferred=true', () {
      final d = decide(true, const ContradictionSourceState(), now: night);
      expect(d.action, ContradictionAction.defer);
      expect(d.next.episodeActive, isTrue);
      expect(d.next.episodeNotified, isFalse);
      expect(d.next.deferred, isTrue);
      expect(d.next.lastNotifiedAt, isNull);
    });

    test('odložená v noci → ráno (8:30) ⇒ notifikace', () {
      final atNight = decide(true, const ContradictionSourceState(), now: night);
      final morning = DateTime(2026, 9, 11, 8, 30);
      final d = decide(true, atNight.next, now: morning);
      expect(d.action, ContradictionAction.notify);
      expect(d.next.deferred, isFalse);
      expect(d.next.episodeNotified, isTrue);
      expect(d.next.lastNotifiedAt, morning);
    });

    test('odložená v noci → rozpor do rána ZMIZEL ⇒ nic, bez stropu', () {
      final atNight = decide(true, const ContradictionSourceState(), now: night);
      final d = decide(
        false,
        atNight.next,
        now: DateTime(2026, 9, 11, 8, 30),
      );
      expect(d.action, ContradictionAction.none);
      expect(d.next, const ContradictionSourceState());
    });

    test('už oznámená epizoda v noci ⇒ nic (ne defer)', () {
      final first = decide(true, const ContradictionSourceState());
      final d = decide(true, first.next, now: night);
      expect(d.action, ContradictionAction.none);
      expect(d.next.deferred, isFalse);
    });

    test('strop má přednost před nocí (v noci + strop ⇒ nic, ne defer)', () {
      final prev = ContradictionSourceState(
        lastNotifiedAt: night.subtract(const Duration(days: 5)),
      );
      final d = decide(true, prev, now: night);
      expect(d.action, ContradictionAction.none);
      expect(d.next.deferred, isFalse);
    });
  });

  group('acknowledge — viděno v hubu', () {
    test('rozpor viděný v hubu ⇒ epizoda oznámená BEZ stropu', () {
      final s = ContradictionPolicy.acknowledge(
        contradiction: true,
        prev: const ContradictionSourceState(),
      );
      expect(s.episodeActive, isTrue);
      expect(s.episodeNotified, isTrue);
      expect(s.lastNotifiedAt, isNull);
      expect(s.deferred, isFalse);
    });

    test('po viděné epizodě další true ⇒ ⛔ žádná notifikace', () {
      final seen = ContradictionPolicy.acknowledge(
        contradiction: true,
        prev: const ContradictionSourceState(),
      );
      final d = decide(true, seen);
      expect(d.action, ContradictionAction.none);
    });

    test('viděno → false → true ⇒ nová epizoda ⇒ notifikace (strop se nepočítal)',
        () {
      final seen = ContradictionPolicy.acknowledge(
        contradiction: true,
        prev: const ContradictionSourceState(),
      );
      final ended = decide(false, seen);
      final again = decide(
        true,
        ended.next,
        now: day.add(const Duration(days: 1)),
      );
      expect(again.action, ContradictionAction.notify);
    });

    test('acknowledge bez rozporu ⇒ reset, strop přežívá', () {
      final s = ContradictionPolicy.acknowledge(
        contradiction: false,
        prev: ContradictionSourceState(
          episodeActive: true,
          episodeNotified: true,
          lastNotifiedAt: day,
          deferred: true,
        ),
      );
      expect(s, ContradictionSourceState(lastNotifiedAt: day));
    });
  });

  group('ContradictionSourceState — JSON round-trip, tolerantní čtení', () {
    test('toJson → fromJson zachová vše', () {
      final s = ContradictionSourceState(
        episodeActive: true,
        episodeNotified: true,
        lastNotifiedAt: day,
        deferred: true,
      );
      expect(ContradictionSourceState.fromJson(s.toJson()), s);
    });

    test('poškozený záznam ⇒ výchozí stav, ⛔ žádná výjimka', () {
      expect(
        ContradictionSourceState.fromJson('nesmysl'),
        const ContradictionSourceState(),
      );
      expect(
        ContradictionSourceState.fromJson(null),
        const ContradictionSourceState(),
      );
      expect(
        ContradictionSourceState.fromJson(const <String, dynamic>{
          'episode_active': 'true', // řetězec, ne bool ⇒ false
          'last_notified_ms': 'včera', // ne číslo ⇒ null
        }),
        const ContradictionSourceState(),
      );
    });
  });

  group('shouldCheckNow — brzda GETu z dashboardu', () {
    test('nikdy neběželo ⇒ ano', () {
      expect(
        DataSourceContradictionNotifier.shouldCheckNow(
          lastCheckAt: null,
          states: const {},
          now: day,
        ),
        isTrue,
      );
    });

    test('před 1 h ⇒ ne; před 6 h ⇒ ano', () {
      expect(
        DataSourceContradictionNotifier.shouldCheckNow(
          lastCheckAt: day.subtract(const Duration(hours: 1)),
          states: const {},
          now: day,
        ),
        isFalse,
      );
      expect(
        DataSourceContradictionNotifier.shouldCheckNow(
          lastCheckAt: day.subtract(DataSourceContradictionNotifier.checkInterval),
          states: const {},
          now: day,
        ),
        isTrue,
      );
    });

    test('odložená noční notifikace obejde brzdu ve dne, ⛔ ne v noci', () {
      const states = <String, ContradictionSourceState>{
        'oura': ContradictionSourceState(episodeActive: true, deferred: true),
      };
      expect(
        DataSourceContradictionNotifier.shouldCheckNow(
          lastCheckAt: day.subtract(const Duration(minutes: 30)),
          states: states,
          now: day,
        ),
        isTrue,
      );
      expect(
        DataSourceContradictionNotifier.shouldCheckNow(
          lastCheckAt: night.subtract(const Duration(minutes: 30)),
          states: states,
          now: night,
        ),
        isFalse,
      );
    });

    test('🪤 hodiny posunuté zpět (lastCheckAt v budoucnu) ⇒ ano', () {
      expect(
        DataSourceContradictionNotifier.shouldCheckNow(
          lastCheckAt: day.add(const Duration(days: 2)),
          states: const {},
          now: day,
        ),
        isTrue,
      );
    });
  });

  group('readStates / writeStates — jeden JSON klíč v prefs', () {
    test('round-trip přes SharedPreferences', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      final states = <String, ContradictionSourceState>{
        'garmin': ContradictionSourceState(
          episodeActive: true,
          episodeNotified: true,
          lastNotifiedAt: day,
        ),
      };
      await DataSourceContradictionNotifier.writeStates(prefs, states);
      expect(
        prefs.getString(PrefKeys.dataSourceContradictionState),
        isNotNull,
      );
      expect(DataSourceContradictionNotifier.readStates(prefs), states);
      // ⛔ Nic jiného se nezapsalo.
      expect(prefs.getKeys(), {PrefKeys.dataSourceContradictionState});
    });

    test('poškozený JSON ⇒ prázdná mapa, ⛔ žádná výjimka', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.dataSourceContradictionState: '{nesmysl',
      });
      final prefs = await SharedPreferences.getInstance();
      expect(DataSourceContradictionNotifier.readStates(prefs), isEmpty);
    });
  });

  test('notifIdFor — deterministické, v pásmu 5400–5499', () {
    final a = DataSourceContradictionNotifier.notifIdFor('oura');
    expect(a, DataSourceContradictionNotifier.notifIdFor('oura'));
    expect(a, greaterThanOrEqualTo(5400));
    expect(a, lessThan(5500));
  });
}
