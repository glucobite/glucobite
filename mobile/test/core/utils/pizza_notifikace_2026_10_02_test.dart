import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/utils/pizza_notification_text.dart';
import 'package:mobile/data/models/delayed_absorption.dart';

/// ⭐ B8 — Pizza dávka (medicínský audit 2026-10, implementace 2. 10. 2026).
///
/// Runbook B8.3 (M-042–M-044) + B8.4 (M-045, K3, B2 „dvojí kontrola") +
/// NOC-OTAZKY B24 (záložní varianta: text při naplánování s časem měření),
/// B27 (čas zápisu jídla), B28 (ostatní id ve frontě beze změny), B36 (cs/en/sk).
///
/// „Dnes spadne → po opravě projde": `pizzaNotifikace`, `PizzaTextKontext`,
/// `SecondDoseBasis.aboveUsualMax` a `SecondDoseExplainer.note` před B8
/// neexistovaly; notifikace psala „Doporučeno: X U".
/// ⛔ Žádný test nekontroluje výpočet dávky — číslo je ze serveru.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final jidlo = DateTime(2026, 10, 2, 18, 0);
  final ted = DateTime(2026, 10, 2, 18, 10);

  group('B8.3 — pizzaNotifikace (čistá funkce)', () {
    test('titulek „🍕 Pizza dávka — jídlo (HH:MM)" a „Obvyklá", ne „Doporučeno"',
        () {
      final n = pizzaNotifikace(
        ted: ted,
        jidlo: 'Pizza Margherita',
        casJidla: jidlo,
        obvyklaDavka: 10.0,
        pocetJidel: 5,
      );
      expect(n.title, '🍕 Pizza dávka — Pizza Margherita (18:00)');
      expect(n.body, contains('Obvyklá druhá dávka: 10,0 U (z 5 jídel).'));
      expect(n.body, isNot(contains('Doporučeno')));
      expect(n.title, isNot(contains('Doporučeno')));
    });

    test('„z 1 jídla" (genitiv jednotného čísla)', () {
      final n = pizzaNotifikace(ted: ted, obvyklaDavka: 2.0, pocetJidel: 1);
      expect(n.body, contains('(z 1 jídla)'));
    });

    test('dávky po první dávce: ukázat, odečíst a napsat „odečteno"', () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 10.0,
        pocetJidel: 3,
        podanoPoPrvni: 4.0,
      );
      expect(n.body, contains('Po jídle už podáno 4,0 U → zbývá 6,0 U (odečteno).'));
    });

    test('odečet nikdy pod nulu', () {
      final n = pizzaNotifikace(ted: ted, obvyklaDavka: 3.0, podanoPoPrvni: 5.0);
      expect(n.body, contains('zbývá 0,0 U'));
    });

    test('CGM < 4,5 ⇒ výrazná poznámka jako PRVNÍ řádek', () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 10.0,
        cgm: 4.2,
        sipka: '↘',
        casCgm: ted.subtract(const Duration(minutes: 3)),
        iob: 1.2,
      );
      final radky = n.body.split('\n');
      expect(radky.first, startsWith('⚠️ Glykémie je nízko (4,2).'));
      expect(radky.first, contains('Dávku řídíte vy'));
      expect(n.body, contains('Teď: CGM 4,2 ↘ (18:07), aktivní inzulin 1,2 U.'));
    });

    test('CGM 4,5 a výš ⇒ bez výrazné poznámky (varianta C)', () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 10.0,
        cgm: 4.5,
        casCgm: ted.subtract(const Duration(minutes: 3)),
      );
      expect(n.body, isNot(contains('nízko')));
    });

    test('CGM starší 15 min ⇒ „CGM teď nemám (poslední HH:MM)" a ⛔ bez '
        'poznámky o nízké', () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 10.0,
        cgm: 3.9,
        casCgm: ted.subtract(const Duration(minutes: 40)),
      );
      expect(n.body, contains('CGM teď nemám (poslední 17:30).'));
      expect(n.body, isNot(contains('nízko')));
    });

    test('B24 záložní varianta: text z naplánování to říká a nese čas měření',
        () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 10.0,
        cgm: 6.1,
        sipka: '→',
        casCgm: ted.subtract(const Duration(minutes: 2)),
        iob: 0.8,
        zPlanovani: true,
      );
      expect(
        n.body,
        contains(
          'Při naplánování: CGM 6,1 → (18:08), '
          'aktivní inzulin 0,8 U.',
        ),
      );
      expect(n.body, isNot(contains('Teď:')));
    });

    test('bez stavu z naplánování (starší plán) ⇒ řádek CGM vynechán', () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 10.0,
        zPlanovani: true,
        sCgmRadkem: false,
      );
      expect(n.body, isNot(contains('CGM')));
    });

    test('nad osobním maximem a nad 40 % TDD ⇒ upozornění, číslo zůstává', () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 17.0,
        osobniMax: 12.0,
        nadOsobnimMax: true,
        tddAvg: 40.0,
        nadTdd40: true,
      );
      expect(n.body, contains('Obvyklá druhá dávka: 17,0 U'));
      expect(
        n.body,
        contains(
          '⚠️ Vyšší než vaše dosavadní druhá dávka u '
          'tohoto jídla (max. 12,0 U).',
        ),
      );
      expect(
        n.body,
        contains(
          '⚠️ 17,0 U je víc než 40 % vaší průměrné denní '
          'dávky (40,0 U).',
        ),
      );
    });

    test('bez čísla ⇒ vysvětlení + „Rozhodněte podle glykémie." (U14 E1 vykání)', () {
      final n = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: null,
        vysvetleniBezCisla: '⚠️ Číslo neukazuji — přepočet vyšel nezvykle '
            'vysoko.',
      );
      expect(n.body, contains('Číslo neukazuji'));
      expect(n.body, contains('Rozhodněte podle glykémie.'));
      expect(n.body, isNot(contains('Obvyklá druhá dávka')));
    });

    test('B27: jídlo zapsané zpětně a obvyklý čas uplynul ⇒ věta', () {
      final n = pizzaNotifikace(
        ted: DateTime(2026, 10, 2, 19, 40),
        casJidla: jidlo,
        obvyklaDavka: 10.0,
        casZapisuJidla: DateTime(2026, 10, 2, 19, 40),
        obvyklyCas: DateTime(2026, 10, 2, 19, 30),
      );
      expect(
        n.body,
        contains(
          'Jídlo zapsané zpětně — obvyklý čas druhé dávky '
          '(19:30) už uplynul, zohledněte to.',
        ),
      );
    });

    test('B27: zapsáno včas ⇒ bez věty o zpětném zápisu', () {
      final n = pizzaNotifikace(
        ted: DateTime(2026, 10, 2, 18, 5),
        casJidla: jidlo,
        obvyklaDavka: 10.0,
        casZapisuJidla: DateTime(2026, 10, 2, 18, 5),
        obvyklyCas: DateTime(2026, 10, 2, 19, 30),
      );
      expect(n.body, isNot(contains('zpětně')));
    });

    test('B36: angličtina a slovenština', () {
      final en = pizzaNotifikace(
        ted: ted,
        jidlo: 'Pizza',
        casJidla: jidlo,
        obvyklaDavka: 10.0,
        pocetJidel: 3,
        jazyk: 'en',
      );
      expect(en.title, '🍕 Pizza dose — Pizza (18:00)');
      expect(en.body, contains('Usual second dose: 10.0 U (from 3 meals).'));
      final sk = pizzaNotifikace(
        ted: ted,
        obvyklaDavka: 10.0,
        pocetJidel: 3,
        jazyk: 'sk',
      );
      expect(sk.body, contains('Obvyklá druhá dávka: 10,0 U (z 3 jedál).'));
    });
  });

  group('B8.4 — model a vysvětlení', () {
    test('nová pole ze serveru + aboveUsualMax je „přepočtené"', () {
      final d = DelayedAbsorptionInfo.fromJson(<String, dynamic>{
        'detected': true,
        'avg_second_dose': 17.0,
        'second_dose_basis': 'scaled_above_usual_max',
        'second_dose_sample_count': 4,
        'second_dose_usual_max': 12.0,
        'second_dose_above_usual_max': true,
        'second_dose_tdd_avg': 40.0,
        'second_dose_above_tdd40': true,
      });
      expect(d.secondDoseBasis, SecondDoseBasis.aboveUsualMax);
      expect(SecondDoseBasis.isScaled(d.secondDoseBasis), isTrue);
      expect(SecondDoseBasis.isHidden(d.secondDoseBasis), isFalse);
      expect(d.secondDoseUsualMax, 12.0);
      expect(d.secondDoseAboveUsualMax, isTrue);
      expect(d.secondDoseTddAvg, 40.0);
      expect(d.secondDoseAboveTdd40, isTrue);
      final note = SecondDoseExplainer.note(d)!;
      expect(
        note,
        contains(
          'Vyšší než vaše dosavadní druhá dávka u tohoto '
          'jídla (max. 12,0 U). Zvažte sám/sama.',
        ),
      );
      expect(
        note,
        contains(
          '17,0 U je víc než 40 % vaší průměrné denní dávky '
          '(40,0 U).',
        ),
      );
    });

    test('starší server bez nových polí ⇒ chování jako dřív', () {
      final d = DelayedAbsorptionInfo.fromJson(<String, dynamic>{
        'detected': true,
        'avg_second_dose': 2.0,
        'second_dose_basis': 'scaled_to_portion',
        'second_dose_sample_count': 3,
      });
      expect(d.secondDoseUsualMax, isNull);
      expect(d.secondDoseAboveUsualMax, isFalse);
      expect(d.secondDoseAboveTdd40, isFalse);
      expect(
        SecondDoseExplainer.note(d),
        SecondDoseExplainer.sentence(
          basis: d.secondDoseBasis,
          sampleCount: d.secondDoseSampleCount,
        ),
      );
    });
  });

  group('B8.3 — služba: text při naplánování, fronta jen id 30', () {
    late _FakeGateway gw;
    final zitra = DateTime.now().add(const Duration(days: 1));
    final meal = DateTime(zitra.year, zitra.month, zitra.day, 18);

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      SharedPreferences.resetStatic();
      gw = _FakeGateway();
      PizzaEffectReminderService.gatewayOverride = gw;
    });

    tearDown(() {
      PizzaEffectReminderService.gatewayOverride = null;
    });

    List<Map<String, dynamic>> fronta(SharedPreferences prefs) {
      final raw = prefs.getString(ScheduledNotificationQueue.kQueueKey);
      if (raw == null || raw.isEmpty) return const [];
      return (jsonDecode(raw) as List<dynamic>).cast<Map<String, dynamic>>();
    }

    test('kontext z naplánování ⇒ titulek s jídlem, CGM s časem, upozornění',
        () async {
      await PizzaEffectReminderService.scheduleForTest(
        dose: 17.0,
        delayMin: 90,
        mealTime: meal,
        now: meal.add(const Duration(minutes: 5)),
        mealEventLocalUuid: 'uuid-pizza',
        portion: 1.0,
        mealName: 'Pizza',
        kontext: PizzaTextKontext(
          zachyceno: meal.add(const Duration(minutes: 5)),
          sampleCount: 4,
          usualMax: 12.0,
          aboveUsualMax: true,
          tddAvg: 40.0,
          aboveTdd40: true,
          cgm: 6.1,
          cgmArrow: '→',
          cgmTime: meal.add(const Duration(minutes: 3)),
          iob: 0.8,
          mealCreatedAt: meal.add(const Duration(minutes: 5)),
        ),
      );
      final prefs = await SharedPreferences.getInstance();
      final q = fronta(prefs);
      expect(q.single['id'], 30);
      expect(q.single['title'], '🍕 Pizza dávka — Pizza (18:00)');
      final body = q.single['body'] as String;
      expect(body, contains('Obvyklá druhá dávka: 17,0 U (z 4 jídel).'));
      expect(
        body,
        contains(
          'Při naplánování: CGM 6,1 → (18:03), '
          'aktivní inzulin 0,8 U.',
        ),
      );
      expect(body, contains('max. 12,0 U'));
      expect(body, contains('víc než 40 %'));
      expect(body, isNot(contains('Doporučeno')));
    });

    test('nový plán bez kontextu nepřevezme CGM z předchozího jídla', () async {
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.0,
        delayMin: 90,
        mealTime: meal,
        now: meal.add(const Duration(minutes: 5)),
        kontext: PizzaTextKontext(
          zachyceno: meal.add(const Duration(minutes: 5)),
          cgm: 6.1,
          cgmTime: meal.add(const Duration(minutes: 3)),
        ),
      );
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.0,
        delayMin: 90,
        mealTime: meal,
        now: meal.add(const Duration(minutes: 5)),
      );
      final prefs = await SharedPreferences.getInstance();
      expect(fronta(prefs).single['body'], isNot(contains('6,1')));
      expect(prefs.getDouble('pizza_pending_cgm'), isNull);
    });

    test('⛔ B28: ostatní id ve frontě (42, 11, 22) zůstanou beze změny',
        () async {
      for (final id in <int>[42, 11, 22]) {
        await ScheduledNotificationQueue.enqueue(
          id: id,
          fireAt: meal.add(Duration(hours: 2, minutes: id)),
          title: 'cizí $id',
          body: 'text $id',
          channelId: 'ch$id',
          channelName: 'Kanál $id',
          gateway: gw,
        );
      }
      final prefs = await SharedPreferences.getInstance();
      final pred = {
        for (final p in fronta(prefs)) p['id']: jsonEncode(p),
      };
      final budikyPred = Map<int, DateTime>.of(gw.scheduled);

      await PizzaEffectReminderService.scheduleForTest(
        dose: 4.0,
        delayMin: 90,
        mealTime: meal,
        now: meal.add(const Duration(minutes: 5)),
        mealEventLocalUuid: 'uuid-pizza',
        portion: 1.0,
        kontext: PizzaTextKontext(
          zachyceno: meal.add(const Duration(minutes: 5)),
          cgm: 4.2,
          cgmTime: meal.add(const Duration(minutes: 4)),
        ),
      );
      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-pizza',
        newEventTime: meal.add(const Duration(minutes: 10)),
        newPortion: 1.0,
      );

      final po = fronta(prefs);
      for (final id in <int>[42, 11, 22]) {
        final polozka = po.singleWhere((p) => p['id'] == id);
        expect(jsonEncode(polozka), pred[id], reason: 'id $id beze změny');
        expect(gw.scheduled[id], budikyPred[id], reason: 'budík $id');
      }
      expect(po.where((p) => p['id'] == 30).length, 1);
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
    if (!fireAt.isAfter(DateTime.now())) return false;
    scheduled[id] = fireAt;
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    cancelled.add(id);
    scheduled.remove(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
