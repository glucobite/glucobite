import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';

import '../../helpers/mock_user_settings_service.dart';

/// V4-20 (26. 9. 2026) — provedení schválených rozhodnutí V4 (mobil).
///
/// 🗣️ Majitel 26. 9.: *„jj otazky V4 dle tvych doporuceni"*.
///
/// * **O105 → B** — klepnutí na pizza notifikaci („Doporučeno 4 U — klikněte
///   pro záznam dávky") otevře rovnou **zápis dávky** (dřív jen dialog
///   s textem ⇒ zavřít ⇒ „+" ⇒ Inzulín). ⛔ Nic se samo neuloží, číslo se
///   nepředvyplňuje (bolusová matematika beze změny).
/// * **O110 → C** — ranní predikce z Oury se **neukáže**, když chybí víc než
///   jedna složka (server od V4-20 vrací `available: false`; tady pojistka
///   pro starší server, který skóre z půlky dat ještě pošle).
///
/// ⭐ Každý test popisuje SPRÁVNÉ chování a na kódu před V4-20 by spadl —
/// proč, je u testu. Flutter se v běhu auditu nespouští ⇒ ověří majitel
/// přes `gb.ps1 mobil`.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(registerUserSettingsFallbacks);

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  tearDown(() async {
    PizzaEffectReminderService.gatewayOverride = null;
    await GetIt.instance.reset();
  });

  // ─────────────────────────────────────────────────────────────────────────
  // O105 → B — pizza notifikace ⇒ zápis dávky
  // ─────────────────────────────────────────────────────────────────────────
  group('⭐ O105 — klepnutí na pizza notifikaci ⇒ zápis dávky', () {
    String p(Map<String, Object> m) => jsonEncode(m);

    // Dnes by spadl: `tapTargetFor` zná jen insulin_dose/low/needle ⇒ pizza
    // vrací null ⇒ jen dialog s textem.
    test('payload pizza ⇒ zápis dávky (i v režimu „dávka přes NFC")', () {
      expect(
        NotificationCenter.tapTargetFor(p({'kind': 'pizza_effect'})),
        NotifTapTarget.zapisDavky,
      );
      // Režim NFC patří jen připomínce dlouhého inzulinu, ne pizze.
      expect(
        NotificationCenter.tapTargetFor(
          p({'kind': 'pizza_effect'}),
          doseAfter: 'nfc',
        ),
        NotifTapTarget.zapisDavky,
      );
      // Ostatní beze změny (stráž).
      expect(NotificationCenter.tapTargetFor(p({'kind': 'post_meal'})), isNull);
      expect(NotificationCenter.tapTargetForType('glucose_alerts'), isNull);
    });

    // Dnes by spadl: budík i smyčka pizzy nesly payload jen s `histId`
    // (bez `kind`) ⇒ klepnutí na doručenou notifikaci nikam nevedlo.
    Future<DateTime> naplanovat(_FakeGateway gw) async {
      PizzaEffectReminderService.gatewayOverride = gw;
      final d = DateTime.now().add(const Duration(days: 1));
      final meal = DateTime(d.year, d.month, d.day, 20);
      await PizzaEffectReminderService.scheduleForTest(
        dose: 4.0,
        delayMin: 90,
        mealTime: meal,
        now: meal.subtract(const Duration(hours: 1)),
        mealName: 'Pizza',
      );
      return DateTime(d.year, d.month, d.day, 21, 30);
    }

    test('OS budík nese kind ⇒ klepnutí vede na zápis dávky', () async {
      final gw = _FakeGateway();
      final fire = await naplanovat(gw);
      expect(gw.scheduled[30], fire);
      expect(
        NotificationCenter.tapTargetFor(gw.scheduledSpecs[30]!.payload),
        NotifTapTarget.zapisDavky,
      );
    });

    test('bez budíku (chybí oprávnění) doručí smyčka — i ta nese kind',
        () async {
      final gw = _FakeGateway(canSchedule: false);
      final fire = await naplanovat(gw);
      expect(gw.scheduled, isEmpty);
      final prefs = await SharedPreferences.getInstance();
      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fire.add(const Duration(minutes: 1)),
      );
      expect(gw.shown, contains(30));
      expect(
        NotificationCenter.tapTargetFor(gw.shownSpecs[30]!.payload),
        NotifTapTarget.zapisDavky,
      );
    });

    // Dnes by spadl: `tapTargetForType` neexistuje a `consumePendingTap`
    // pizzu ze staršího buildu (payload bez `kind`) poslal do dialogu.
    test('pizza ze STARŠÍHO buildu (payload bez kind) ⇒ podle kanálu '
        'také zápis dávky', () async {
      final now = DateTime.now();
      SharedPreferences.setMockInitialValues(<String, Object>{
        NotificationCenter.kHistoryKey: jsonEncode(<Map<String, Object>>[
          <String, Object>{
            'i': 'h-pizza',
            't': now.millisecondsSinceEpoch,
            'y': 'pizza_effect_reminder',
            'h': '🍕 Pizza efekt — čas na druhou dávku!',
            'b': 'Doporučeno: 4.0 U\nKlikněte pro záznam dávky.',
            'p': jsonEncode(<String, Object>{'histId': 'h-pizza'}),
          },
        ]),
        NotificationCenter.kPendingIdKey: 'h-pizza',
        NotificationCenter.kPendingTsKey: now.millisecondsSinceEpoch,
      });
      SharedPreferences.resetStatic();

      final tap = await NotificationCenter.consumePendingTap();
      expect(tap, isNotNull);
      expect(tap!.target, NotifTapTarget.zapisDavky);
      expect(
        NotificationCenter.tapTargetForType('pizza_effect_reminder'),
        NotifTapTarget.zapisDavky,
      );
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // O110 → C — víc než jedna chybějící složka ⇒ ranní predikce se neukáže
  // Modelová situace: prsten v noci neměřil teplotu a připravenost ještě
  // není ⇒ dřív „Ranní predikce 25/100 — nízké riziko" + „Chybí: teplota,
  // připravenost".
  // ─────────────────────────────────────────────────────────────────────────
  group('⭐ O110 — ranní predikce z půlky dat', () {
    final now = DateTime(2026, 9, 26, 8, 15);

    Map<String, dynamic> vysledek(List<String> unknown) => <String, dynamic>{
          'available': true,
          'score': 25,
          'risk_level': 'mild',
          'date': '2026-09-26',
          'unknown_components': unknown,
        };

    Widget app(MorningStrainResult data) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: MorningStrainBadgeView(data: data, now: now)),
        );

    // Dnes by spadl: badge chybějící složky jen vypsal a skóre ukázal.
    testWidgets('starší server pošle skóre se 2 chybějícími ⇒ badge není',
        (tester) async {
      await tester.pumpWidget(
        app(
          MorningStrainResult.fromJson(
            vysledek(const <String>['temperature', 'readiness']),
          ),
        ),
      );
      expect(find.textContaining('Ranní predikce'), findsNothing);
      expect(find.textContaining('25/100'), findsNothing);
    });

    testWidgets('jedna chybějící složka ⇒ badge + „Chybí: teplota"',
        (tester) async {
      await tester.pumpWidget(
        app(
          MorningStrainResult.fromJson(
            vysledek(const <String>['temperature']),
          ),
        ),
      );
      expect(find.text('Ranní predikce: 25/100'), findsOneWidget);
      expect(find.text('Chybí: teplota'), findsOneWidget);
    });

    testWidgets('nový server: available false + too_many_unknown_components '
        '⇒ badge není, nic nespadne', (tester) async {
      final r = MorningStrainResult.fromJson(<String, dynamic>{
        'available': false,
        'reason': 'too_many_unknown_components',
        'date': '2026-09-26',
        'unknown_components': <String>['temperature', 'readiness'],
      });
      expect(r.reason, 'too_many_unknown_components');
      expect(r.score, isNull);
      await tester.pumpWidget(app(r));
      expect(find.textContaining('Ranní predikce'), findsNothing);
    });

    test('práh je jedna složka', () {
      expect(kMorningStrainMaxUnknown, 1);
    });
  });
}

class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.canSchedule = true});

  final bool canSchedule;
  final List<int> shown = <int>[];
  final Map<int, NotificationSpec> shownSpecs = <int, NotificationSpec>{};
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final Map<int, NotificationSpec> scheduledSpecs = <int, NotificationSpec>{};

  @override
  Future<void> show(int id, NotificationSpec spec) async {
    shown.add(id);
    shownSpecs[id] = spec;
  }

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    if (!canSchedule) return false;
    scheduled[id] = fireAt;
    scheduledSpecs[id] = spec;
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    scheduled.remove(id);
    scheduledSpecs.remove(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
