import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/data/models/delayed_absorption.dart';

/// Pizza efekt — KOTVA ČASU + VAZBA NA ZÁZNAM JÍDLA (2026-09-02).
///
/// Dvě podezření majitele:
///  A) připomínka chodí později, než je nastaveno → čas se počítal od
///     POTVRZENÍ doporučení, ne od JÍDLA (jídlo smí být zadané až 60 min
///     zpětně). Teď je kotvou čas jídla.
///  B) po úpravě jídla zůstává staré číslo → připomínka neměla žádnou vazbu
///     na záznam jídla. Teď: úprava času → přeplánování, změna porce →
///     číslo se ZAHODÍ („ověřte dávku"), smazání → zrušení.
///
/// ⛔ Ani jeden test nekontroluje výši dávky — číslo přichází ze serveru a
/// tenhle soubor ho nikdy nepřepočítává.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  const fireAtKey = 'pizza_pending_fire_at_ms';
  const doseKey = 'pizza_pending_dose';
  const delayKey = 'pizza_pending_delay_min';
  const uuidKey = 'pizza_pending_meal_uuid';
  const portionChangedKey = 'pizza_pending_portion_changed';
  const portionKey = 'pizza_pending_portion';
  const rescaledKey = 'pizza_pending_portion_rescaled';

  late _FakeGateway gw;

  /// Všechna data v BUDOUCNU (brána jako plugin odmítá minulost a test běží
  /// v reálném čase): zítřek, 12:00 = „jídlo".
  final tomorrow = DateTime.now().add(const Duration(days: 1));
  final meal0 = DateTime(tomorrow.year, tomorrow.month, tomorrow.day, 12, 0);
  final now0 = meal0.add(const Duration(minutes: 40));

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    gw = _FakeGateway();
    PizzaEffectReminderService.gatewayOverride = gw;
    // Testy nesmí reálně čekat 4 s; produkční hodnota se vrací v tearDown.
    PizzaEffectReminderService.serverLookupTimeout =
        const Duration(milliseconds: 120);
  });

  tearDown(() {
    PizzaEffectReminderService.gatewayOverride = null;
    PizzaEffectReminderService.secondDoseLookupOverride = null;
    PizzaEffectReminderService.serverLookupTimeout =
        PizzaEffectReminderService.defaultServerLookupTimeout;
  });

  List<Map<String, dynamic>> queue(SharedPreferences prefs) {
    final raw = prefs.getString(ScheduledNotificationQueue.kQueueKey);
    if (raw == null || raw.isEmpty) return const [];
    return (jsonDecode(raw) as List<dynamic>).cast<Map<String, dynamic>>();
  }

  group('computeFireAt — kotva je čas JÍDLA, jednotky minuty', () {
    final now = now0;

    test('od času jídla, ne od „teď"', () {
      final meal = meal0;
      final fireAt = PizzaEffectReminderService.computeFireAt(
        mealTime: meal,
        delayMin: 60,
        now: now,
      );
      // Jídlo 12:00 + 60 min = 13:00 — i když se potvrzuje ve 12:40.
      expect(fireAt, meal0.add(const Duration(minutes: 60)));
      expect(fireAt.difference(meal).inMinutes, 60, reason: 'žádný násobič');
    });

    test('bez času jídla → od „teď" (chování jako dřív)', () {
      final fireAt = PizzaEffectReminderService.computeFireAt(
        mealTime: null,
        delayMin: 45,
        now: now,
      );
      expect(fireAt, now.add(const Duration(minutes: 45)));
    });

    test('termín už uplynul (jídlo zpětně) → co nejdřív, ne nikdy', () {
      final meal = now.subtract(const Duration(minutes: 50));
      final fireAt = PizzaEffectReminderService.computeFireAt(
        mealTime: meal,
        delayMin: 30,
        now: now,
      );
      expect(fireAt, now.add(PizzaEffectReminderService.minLead));
    });
  });

  group('naplánování — stav + fronta + budík', () {
    test('fireAt = jídlo + zpoždění; jedna položka id 30; budík nasazený',
        () async {
      final now = now0;
      final meal = meal0;
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.5,
        delayMin: 60,
        mealTime: meal,
        now: now,
        mealEventLocalUuid: 'uuid-A',
        portion: 1.0,
        source: 'declared',
      );
      final prefs = await SharedPreferences.getInstance();
      final expected =
          meal0.add(const Duration(minutes: 60)).millisecondsSinceEpoch;
      expect(prefs.getInt(fireAtKey), expected);
      expect(prefs.getInt(delayKey), 60);
      expect(prefs.getDouble(doseKey), 2.5);
      expect(prefs.getString(uuidKey), 'uuid-A');

      final q = queue(prefs);
      expect(q.length, 1);
      expect(q.single['id'], 30);
      expect(q.single['fireAt'], expected);
      expect(gw.scheduled[30]?.millisecondsSinceEpoch, expected);
    });
  });

  group('úprava jídla → přeplánování', () {
    Future<void> planA() => PizzaEffectReminderService.scheduleForTest(
          dose: 2.5,
          delayMin: 60,
          mealTime: meal0,
          now: now0,
          mealEventLocalUuid: 'uuid-A',
          portion: 1.0,
          source: 'detected',
        );

    test('jiné jídlo → nic se nemění', () async {
      await planA();
      final prefs = await SharedPreferences.getInstance();
      final before = prefs.getInt(fireAtKey);
      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-JINE',
        newEventTime: meal0.add(const Duration(hours: 1)),
        newPortion: 3.0,
      );
      expect(prefs.getInt(fireAtKey), before);
      expect(prefs.getDouble(doseKey), 2.5);
      expect(queue(prefs).length, 1);
    });

    test('změna ČASU → nový termín od nového času jídla, stále JEDNA položka',
        () async {
      await planA();
      final prefs = await SharedPreferences.getInstance();
      // Uživatel opraví čas jídla na 12:20 → připomínka má být ve 13:20.
      final newMeal = meal0.add(const Duration(minutes: 20));
      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: newMeal,
        newPortion: 1.0,
      );
      final stored = prefs.getInt(fireAtKey)!;
      expect(
        stored,
        newMeal.add(const Duration(minutes: 60)).millisecondsSinceEpoch,
      );
      // Dedup: pořád jediná položka id 30 a budík na tentýž okamžik.
      final q = queue(prefs);
      expect(q.length, 1, reason: 'přeplánování = náhrada, ne druhá připomínka');
      expect(q.single['fireAt'], stored);
      expect(gw.scheduled.length, 1);
      expect(gw.scheduled[30]?.millisecondsSinceEpoch, stored);
      // Porce se nezměnila → číslo zůstává (nepřepočítává se, jen se drží).
      expect(prefs.getDouble(doseKey), 2.5);
      expect(prefs.getBool(portionChangedKey), isNull);
      // B8.3 (2. 10. 2026): nový text — česká desetinná čárka.
      expect(q.single['body'], contains('2,5 U'));
    });

    test('změna PORCE → číslo se ZAHODÍ, text říká „ověřte", termín stejný',
        () async {
      await planA();
      final prefs = await SharedPreferences.getInstance();
      final before = prefs.getInt(fireAtKey);
      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
      );
      expect(prefs.getInt(fireAtKey), before, reason: 'čas jídla stejný');
      expect(prefs.getDouble(doseKey), isNull,
          reason: 'číslo pro jinou porci se nesmí ukázat',);
      expect(prefs.getBool(portionChangedKey), isTrue);
      final q = queue(prefs);
      expect(q.length, 1);
      // B8.3 (2. 10. 2026): titulek „🍕 Pizza dávka — …" i bez čísla;
      // bez čísla ⛔ žádná „Obvyklá druhá dávka".
      expect(q.single['title'], contains('Pizza dávka'));
      expect(q.single['body'], isNot(contains('Obvyklá druhá dávka')));
      expect(q.single['body'], contains('Porce jídla se po naplánování změnila'));
      expect(q.single['body'], isNot(contains(' U\n')));
    });

    test('po termínu (už doručeno) → úprava jídla nic nepřeplánuje', () async {
      // Připomínka naplánovaná v minulosti.
      final past = DateTime.now().subtract(const Duration(hours: 3));
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.5,
        delayMin: 60,
        mealTime: past,
        now: past,
        mealEventLocalUuid: 'uuid-A',
        portion: 1.0,
      );
      final prefs = await SharedPreferences.getInstance();
      final before = prefs.getInt(fireAtKey);
      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: DateTime.now(),
        newPortion: 5.0,
      );
      expect(prefs.getInt(fireAtKey), before);
      expect(prefs.getDouble(doseKey), 2.5);
    });

    test('odklad (snooze) nepřepíše zpoždění od jídla', () async {
      await planA();
      await PizzaEffectReminderService.snooze();
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(delayKey), 60);
      expect(prefs.getString(uuidKey), 'uuid-A', reason: 'vazba přežije');
      expect(queue(prefs).length, 1);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // 2026-09-22 — PO ZMĚNĚ PORCE SE SERVERU ZNOVU ZEPTÁME
  //
  // Rozhodnutí majitele 16. 9. 2026. ⛔ Matematika se NEMĚNÍ — mobil si dávku
  // nepočítá, jen se ptá TÉHOŽ serveru toutéž cestou jako při zadání jídla.
  // Mění se jen KDY se ptá.
  //
  // Tenhle blok hlídá TŘI POJISTKY, na kterých to stojí:
  //   1. server neodpoví / odpoví nepoužitelně ⇒ ⛔ ŽÁDNÉ číslo + „ověřte"
  //   2. offline / timeout ⛔ nezdrží ani neshodí naplánování připomínky
  //   3. notifikace je ve frontě UŽ PŘED tím, než se jde na síť
  // ⛔ Žádný z nich nekontroluje VÝŠI dávky — ta je serverová.
  // ═══════════════════════════════════════════════════════════════════════
  group('změna porce → dotaz na server', () {
    /// Odpověď serveru. [basis] je `second_dose_basis` — ⭐ právě on rozhoduje,
    /// jestli je číslo PRO TUHLE porci, nebo jen starý průměr.
    DelayedAbsorptionInfo view({required String basis, double? dose}) =>
        DelayedAbsorptionInfo.fromJson(
          <String, dynamic>{
            'detected': true,
            'suggested_notification_delay_min': 60,
            'source': 'detected',
            'avg_second_dose': dose,
            'second_dose_basis': basis,
            'second_dose_sample_count': 4,
            'second_dose_portion_multiplier': 2.0,
          },
        );

    Future<void> planA() => PizzaEffectReminderService.scheduleForTest(
          dose: 2.5,
          delayMin: 60,
          mealTime: meal0,
          now: now0,
          mealEventLocalUuid: 'uuid-A',
          portion: 1.0,
          source: 'detected',
        );

    /// Zaznamená, s čím se server volal, a vrátí připravenou odpověď.
    ({List<double> portions, List<int> mealIds}) spy(
      DelayedAbsorptionInfo? Function() answer, {
      Duration delay = Duration.zero,
      Object? failWith,
      Future<void> Function()? onCall,
    }) {
      final portions = <double>[];
      final mealIds = <int>[];
      PizzaEffectReminderService.secondDoseLookupOverride = ({
        required int mealId,
        required double portion,
      }) async {
        portions.add(portion);
        mealIds.add(mealId);
        if (onCall != null) await onCall();
        if (delay > Duration.zero) await Future<void>.delayed(delay);
        final boom = failWith;
        if (boom != null) throw boom;
        return answer();
      };
      return (portions: portions, mealIds: mealIds);
    }

    test('⭐ POJISTKA 1 — server NEODPOVĚDĚL ⇒ v připomínce NENÍ žádné číslo '
        'a stojí tam „ověřte dávku"', () async {
      await planA();
      final calls = spy(() => null, failWith: Exception('offline'));

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      expect(calls.portions, <double>[2.0], reason: 'zeptat se MUSÍ');
      final prefs = await SharedPreferences.getInstance();
      // ⛔ Stav: žádné číslo. Ani staré, ani vymyšlené.
      expect(prefs.getDouble(doseKey), isNull);
      expect(prefs.getBool(portionChangedKey), isTrue);
      expect(prefs.getBool(rescaledKey), isNull);
      // ⛔ Notifikace: žádné jednotky, výzva ke kontrole.
      final q = queue(prefs);
      expect(q.length, 1);
      // B8.3 (2. 10. 2026): nový text (desetinná čárka; U14 E1: vykání).
      expect(q.single['title'], contains('Pizza dávka'));
      expect(q.single['body'], isNot(contains('Obvyklá druhá dávka')));
      expect(q.single['body'], contains('Porce jídla se po naplánování změnila'));
      expect(q.single['body'], contains('Rozhodněte podle glykémie'));
      expect(q.single['body'], isNot(contains(' U')));
      expect(q.single['body'], isNot(contains('2,5')));
      expect(q.single['body'], isNot(contains('2.5')));
    });

    test('⚠️ POJISTKA 2 — timeout (pomalá odpověď) ⇒ nespadne to a připomínka '
        'zůstává naplánovaná bez čísla', () async {
      await planA();
      // Odpověď by BYLA použitelná — jen dorazí pozdě. ⛔ Nesmí se použít.
      final calls = spy(
        () => view(basis: SecondDoseBasis.scaledToPortion, dose: 5.0),
        delay: const Duration(milliseconds: 600),
      );

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      expect(calls.portions.length, 1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(doseKey), isNull,
          reason: 'pozdní číslo se nepoužije',);
      final q = queue(prefs);
      expect(q.length, 1, reason: 'připomínka drží, jen bez čísla');
      expect(q.single['fireAt'], prefs.getInt(fireAtKey));
      // B8.3 (2. 10. 2026): bez čísla ⛔ „Obvyklá druhá dávka".
      expect(q.single['title'], contains('Pizza dávka'));
      expect(q.single['body'], isNot(contains('Obvyklá druhá dávka')));
    });

    test('⛔ POJISTKA 3 — připomínka je ve frontě UŽ PŘED dotazem na server '
        '(notifikace na síť nečeká)', () async {
      await planA();
      List<Map<String, dynamic>> queueAtCallTime = const [];
      double? doseAtCallTime;
      final calls = spy(
        () => view(basis: SecondDoseBasis.scaledToPortion, dose: 5.0),
        onCall: () async {
          // Stav v OKAMŽIKU, kdy se teprve začíná mluvit se serverem.
          final prefs = await SharedPreferences.getInstance();
          await prefs.reload();
          queueAtCallTime = queue(prefs);
          doseAtCallTime = prefs.getDouble(doseKey);
        },
      );

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      expect(calls.portions.length, 1);
      expect(queueAtCallTime.length, 1,
          reason: 'notifikace naplánovaná DŘÍV, než se šlo na síť',);
      expect(queueAtCallTime.single['id'], 30);
      // B8.3 (2. 10. 2026): bez čísla ⛔ „Obvyklá druhá dávka".
      expect(queueAtCallTime.single['title'], contains('Pizza dávka'));
      expect(
        queueAtCallTime.single['body'],
        isNot(contains('Obvyklá druhá dávka')),
      );
      expect(doseAtCallTime, isNull,
          reason: 'v mezičase nesmí ležet staré číslo',);
    });

    test('⛔ server vrátí NEPŘEPOČTENÝ průměr (unscaled_*) ⇒ číslo se NEPŘIJME',
        () async {
      await planA();
      // Přesně ta chyba, kvůli které zahazování vzniklo: číslo existuje,
      // ale platí pro jinou porci.
      spy(() => view(basis: SecondDoseBasis.noPortionContext, dose: 2.5));

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(doseKey), isNull);
      expect(queue(prefs).single['body'], isNot(contains('2.5')));
      expect(queue(prefs).single['body'], isNot(contains('2,5'))); // B8.3
    });

    test('⛔ server číslo VĚDOMĚ nevydal (hidden_*) ⇒ zůstává bez čísla',
        () async {
      for (final basis in <String>[
        SecondDoseBasis.outOfMeasuredRange,
        SecondDoseBasis.aboveAbsoluteMax,
        SecondDoseBasis.belowMinimum,
      ]) {
        SharedPreferences.setMockInitialValues(<String, Object>{});
        SharedPreferences.resetStatic();
        gw = _FakeGateway();
        PizzaEffectReminderService.gatewayOverride = gw;
        await planA();
        // `hidden_*` chodí s `avg_second_dose: null`, ale i kdyby server
        // omylem poslal číslo, basis ho diskvalifikuje.
        spy(() => view(basis: basis, dose: 9.9));

        await PizzaEffectReminderService.onMealEventEdited(
          localUuid: 'uuid-A',
          newEventTime: meal0,
          newPortion: 2.0,
          mealId: 77,
        );

        final prefs = await SharedPreferences.getInstance();
        expect(prefs.getDouble(doseKey), isNull, reason: basis);
        expect(queue(prefs).single['body'], isNot(contains('9.9')), reason: basis);
        // B8.3 (2. 10. 2026): text nově s desetinnou čárkou.
        expect(queue(prefs).single['body'], isNot(contains('9,9')), reason: basis);
      }
    });

    test('⭐ server vydal číslo PRO TUHLE porci ⇒ nahradí prázdno a řekne, '
        'že je přepočtené', () async {
      await planA();
      final calls = spy(
        () => view(basis: SecondDoseBasis.scaledToPortion, dose: 5.0),
      );

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      expect(calls.mealIds, <int>[77]);
      expect(calls.portions, <double>[2.0], reason: 'ptá se na NOVOU porci');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(doseKey), 5.0);
      expect(prefs.getBool(portionChangedKey), isNull,
          reason: 'číslo už pro tuhle porci platí',);
      expect(prefs.getBool(rescaledKey), isTrue);
      // Vazba na jídlo přežila (jinak by další úprava připomínku minula).
      expect(prefs.getString(uuidKey), 'uuid-A');
      expect(prefs.getDouble(portionKey), 2.0);
      final q = queue(prefs);
      expect(q.length, 1, reason: 'náhrada, ne druhá připomínka');
      // B8.3 (2. 10. 2026): „🍕 Pizza dávka — …", „Obvyklá druhá dávka",
      // desetinná čárka; ⛔ slovo „Doporučeno" už ne.
      expect(q.single['title'], contains('Pizza dávka'));
      expect(q.single['body'], contains('Obvyklá druhá dávka: 5,0 U'));
      expect(q.single['body'], isNot(contains('Doporučeno')));
      expect(q.single['body'], contains('přepočteno'));
      expect(gw.scheduled.length, 1);
      expect(gw.scheduled[30]?.millisecondsSinceEpoch, prefs.getInt(fireAtKey));
    });

    test('⭐ B8.4 (2026-10-02): číslo NAD osobním maximem (scaled_above_usual_'
        'max) je přepočtené ⇒ přijme se a text upozorní', () async {
      await planA();
      spy(
        () => DelayedAbsorptionInfo.fromJson(
          <String, dynamic>{
            'detected': true,
            'suggested_notification_delay_min': 60,
            'source': 'detected',
            'avg_second_dose': 5.0,
            'second_dose_basis': SecondDoseBasis.aboveUsualMax,
            'second_dose_sample_count': 4,
            'second_dose_usual_max': 4.0,
            'second_dose_above_usual_max': true,
          },
        ),
      );

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(doseKey), 5.0);
      final body = queue(prefs).single['body'] as String;
      expect(body, contains('Obvyklá druhá dávka: 5,0 U (z 4 jídel).'));
      expect(body, contains('(max. 4,0 U)'));
    });

    test('⛔ jen posun ČASU (porce stejná) ⇒ server se NEPTÁ', () async {
      await planA();
      final calls = spy(
        () => view(basis: SecondDoseBasis.scaledToPortion, dose: 5.0),
      );

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0.add(const Duration(minutes: 20)),
        newPortion: 1.0,
        mealId: 77,
      );

      expect(calls.portions, isEmpty, reason: 'není se na co ptát');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(doseKey), 2.5, reason: 'číslo dál platí');
    });

    test('⛔ bez mealId ⇒ chování jako do 2026-09-22 (jen se zahodí)', () async {
      await planA();
      final calls = spy(
        () => view(basis: SecondDoseBasis.scaledToPortion, dose: 5.0),
      );

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
      );

      expect(calls.portions, isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(doseKey), isNull);
      expect(prefs.getBool(portionChangedKey), isTrue);
    });

    test('⛔ mezitím se porce změnila ZNOVU ⇒ odpověď na starou porci se zahodí',
        () async {
      await planA();
      PizzaEffectReminderService.secondDoseLookupOverride = ({
        required int mealId,
        required double portion,
      }) async {
        // Uživatel během dotazu uloží další úpravu (bez serveru).
        await PizzaEffectReminderService.onMealEventEdited(
          localUuid: 'uuid-A',
          newEventTime: meal0,
          newPortion: 3.0,
        );
        return view(basis: SecondDoseBasis.scaledToPortion, dose: 5.0);
      };

      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(portionKey), 3.0);
      expect(prefs.getDouble(doseKey), isNull,
          reason: 'číslo pro 2,0 se nesmí ukázat u porce 3,0',);
      expect(queue(prefs).single['body'], isNot(contains('5.0')));
      expect(queue(prefs).single['body'], isNot(contains('5,0'))); // B8.3
    });

    test('⛔ číslo přežije restart appky i s vysvětlením (bez dalšího dotazu)',
        () async {
      await planA();
      final calls = spy(
        () => view(basis: SecondDoseBasis.scaledToPortion, dose: 5.0),
      );
      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-A',
        newEventTime: meal0,
        newPortion: 2.0,
        mealId: 77,
      );

      await PizzaEffectReminderService.checkPendingOnStartup();

      expect(calls.portions.length, 1, reason: 'start appky se neptá znovu');
      final prefs = await SharedPreferences.getInstance();
      final q = queue(prefs);
      expect(q.length, 1);
      expect(q.single['body'], contains('5,0 U')); // B8.3: desetinná čárka
      expect(q.single['body'], contains('přepočteno'),
          reason: 'restart nesmí ztratit, PROČ je tam jiné číslo',);
    });
  });

  group('smazání jídla → zrušení', () {
    test('smazané jídlo → stav pryč, fronta prázdná, budík zrušený', () async {
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.5,
        delayMin: 60,
        mealTime: meal0,
        now: meal0.add(const Duration(minutes: 5)),
        mealEventLocalUuid: 'uuid-A',
        portion: 1.0,
      );
      await PizzaEffectReminderService.onMealEventDeleted('uuid-A');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(fireAtKey), isNull);
      expect(prefs.getDouble(doseKey), isNull);
      expect(prefs.getString(uuidKey), isNull);
      expect(queue(prefs), isEmpty);
      expect(gw.scheduled, isEmpty);
      expect(gw.cancelled, contains(30));
      expect(prefs.getInt('${ExactAlarmScheduler.armedPrefix}30'), isNull);
    });

    test('smazání JINÉHO jídla → připomínka zůstává', () async {
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.5,
        delayMin: 60,
        mealTime: meal0,
        now: meal0.add(const Duration(minutes: 5)),
        mealEventLocalUuid: 'uuid-A',
        portion: 1.0,
      );
      await PizzaEffectReminderService.onMealEventDeleted('uuid-B');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(fireAtKey), isNotNull);
      expect(queue(prefs).length, 1);
      expect(gw.cancelled, isEmpty);
    });
  });

  group('regrese — dedup a alarmová cesta', () {
    test('dvojí naplánování téhož jídla = jedna položka (id 30 se nahradí)',
        () async {
      final now = meal0.add(const Duration(minutes: 5));
      final meal = meal0;
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.5, delayMin: 60, mealTime: meal, now: now,
        mealEventLocalUuid: 'uuid-A', portion: 1.0,
      );
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.5, delayMin: 60, mealTime: meal, now: now,
        mealEventLocalUuid: 'uuid-A', portion: 1.0,
      );
      final prefs = await SharedPreferences.getInstance();
      expect(queue(prefs).length, 1);
      expect(gw.scheduled.length, 1);
    });

    test('pizza fronta nesahá na nic jiného než id 30', () async {
      // Cizí naplánovaná notifikace (např. připomínka tlaku) musí přežít
      // plánování i zrušení pizza připomínky.
      await ScheduledNotificationQueue.enqueue(
        id: 42,
        fireAt: meal0.add(const Duration(hours: 20)),
        title: 'tlak',
        body: 'změřte tlak',
        channelId: 'bp',
        channelName: 'Tlak',
        gateway: gw,
      );
      await PizzaEffectReminderService.scheduleForTest(
        dose: null, delayMin: 60,
        mealTime: meal0,
        now: meal0.add(const Duration(minutes: 5)),
        mealEventLocalUuid: 'uuid-A', portion: 1.0,
      );
      await PizzaEffectReminderService.onMealEventDeleted('uuid-A');
      final prefs = await SharedPreferences.getInstance();
      final q = queue(prefs);
      expect(q.length, 1);
      expect(q.single['id'], 42);
      expect(gw.scheduled.keys, <int>[42]);
    });
  });
}

class _FakeGateway implements NotificationGateway {
  final List<int> shown = <int>[];
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final List<int> cancelled = <int>[];

  @override
  Future<void> show(int id, NotificationSpec spec) async => shown.add(id);

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    // Jako plugin: minulost odmítne.
    if (!fireAt.isAfter(DateTime.now())) return false;
    scheduled[id] = fireAt;
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    scheduled.remove(id);
    cancelled.add(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
