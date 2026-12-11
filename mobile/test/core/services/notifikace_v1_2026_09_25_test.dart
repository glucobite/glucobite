import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_service.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/notifications/notifications_page.dart';

/// V1-E (audit 2026-09-25) — notifikace: fronta (M23), pizza plán (M46 / D007),
/// práh po jídle (M47 / Q0 A), stav povolení (M48 / D006), staré upozornění
/// po jídle (C14 / Q14 A).
///
/// ⭐ Každý test popisuje SPRÁVNÉ chování a na kódu před V1-E by spadl
/// (proč přesně — viz `docs/audit-realizace-2026-09-25/vlny/zaznamy/V1-E.md`).
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  List<Map<String, dynamic>> queue(SharedPreferences prefs) {
    final raw = prefs.getString(ScheduledNotificationQueue.kQueueKey);
    if (raw == null || raw.isEmpty) return const [];
    return (jsonDecode(raw) as List<dynamic>).cast<Map<String, dynamic>>();
  }

  // ─────────────────────────────────────────────────────────────────────────
  // M23 — fronta: marker a odebrání AŽ PO úspěšném show()
  // ─────────────────────────────────────────────────────────────────────────
  group('M23 — show() selže ⇒ položka zůstane ve frontě', () {
    final fireAt = DateTime(2026, 9, 25, 3, 0); // noc, telefon zamčený

    Future<_FakeGateway> enqueueOne({bool canSchedule = false}) async {
      final gw = _FakeGateway(canSchedule: canSchedule);
      await ScheduledNotificationQueue.enqueue(
        id: 30,
        fireAt: fireAt,
        title: 'Připomínka',
        body: 'Text',
        channelId: 'pizza_effect_reminder',
        channelName: 'Pizza efekt',
        gateway: gw,
      );
      return gw;
    }

    test('show hodí ⇒ fronta položku drží, fired marker NENÍ; další drain '
        'zobrazí právě 1×', () async {
      final gw = await enqueueOne();
      final prefs = await SharedPreferences.getInstance();
      gw.showThrows = true;

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(minutes: 1)),
      );

      expect(gw.shown, isEmpty);
      expect(
        queue(prefs).map((e) => e['id']),
        contains(30),
        reason: 'M23: selhané zobrazení nesmí položku zahodit (tiché ztracení)',
      );
      expect(
        prefs.getInt('${ScheduledNotificationQueue.kFiredPrefix}30'),
        isNull,
        reason: 'M23: marker „doručeno" se píše AŽ PO úspěšném show()',
      );
      expect(
        prefs.getString('${ExactAlarmScheduler.claimPrefix}sched_30'),
        isNull,
        reason: 'nárok se musí uvolnit, jinak by příští cyklus mlčel',
      );

      // Další cyklus smyčky (za 5 min) — show už projde.
      gw.showThrows = false;
      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(minutes: 6)),
      );
      expect(gw.shown, <int>[30]);
      expect(queue(prefs), isEmpty);

      // A třetí cyklus už nic neduplikuje.
      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(minutes: 11)),
      );
      expect(gw.shown, <int>[30], reason: 'zobrazeno právě jednou');
    });

    test('budík nasazený, nevystřelil, show hodí ⇒ příští cyklus NEMLČÍ '
        '(zrušený budík se nesmí vyložit jako „doručil budík")', () async {
      final gw = await enqueueOne(canSchedule: true);
      final prefs = await SharedPreferences.getInstance();
      gw.showThrows = true;

      final afterGrace = fireAt
          .add(ExactAlarmScheduler.fallbackGrace)
          .add(const Duration(seconds: 1));
      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: afterGrace,
      );
      expect(gw.shown, isEmpty);
      expect(queue(prefs).map((e) => e['id']), contains(30));

      gw.showThrows = false;
      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: afterGrace.add(const Duration(minutes: 5)),
      );
      expect(gw.shown, <int>[30], reason: 'ticho je horší než duplikát');
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // M46 — pizza plán (D007): číslo zůstává, opožděné doručení jasně označit
  // ─────────────────────────────────────────────────────────────────────────
  group('M46 / D007 — opožděně doručený plán druhé dávky', () {
    late _FakeGateway gw;
    final tomorrow = DateTime.now().add(const Duration(days: 1));
    final meal = DateTime(tomorrow.year, tomorrow.month, tomorrow.day, 12, 0);
    final planned = meal.add(const Duration(minutes: 60)); // 13:00

    setUp(() {
      gw = _FakeGateway(canSchedule: false); // bez budíku → doručí smyčka
      PizzaEffectReminderService.gatewayOverride = gw;
    });

    tearDown(() {
      PizzaEffectReminderService.gatewayOverride = null;
    });

    Future<void> plan() => PizzaEffectReminderService.scheduleForTest(
          dose: 4.0,
          delayMin: 60,
          mealTime: meal,
          now: meal.add(const Duration(minutes: 5)),
          mealEventLocalUuid: 'uuid-pizza',
          portion: 1.0,
          mealName: 'Pizza Margherita',
        );

    void expectLateText(String title, String body) {
      expect(body, contains('doručeno opožděně'));
      expect(body, contains('NEJDE o aktuální doporučení'));
      // N10 kolo 2: čárka (cs).
      expect(body, contains('4,0 U'), reason: 'D007: číslo plánu zůstává');
      expect(body, contains('Pizza Margherita'));
      expect(body, contains('v 12:00'), reason: 'čas jídla = kotva plánu');
      expect(body, contains('13:00'), reason: 'den a čas plánu');
      expect(body, isNot(contains('Doporučeno')),
          reason: 'starý plán se nesmí vydávat za „teď doporučeno"',);
      expect(title, isNot(contains('čas na druhou dávku')));
    }

    test('drain 3 h po plánu ⇒ „doručeno opožděně", čas jídla, číslo '
        'zachováno', () async {
      await plan();
      final prefs = await SharedPreferences.getInstance();

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: planned.add(const Duration(hours: 3)),
      );

      expect(gw.shown, <int>[30]);
      expectLateText(gw.shownSpecs.single.title, gw.shownSpecs.single.body);
    });

    test('⛔ žádná pevná expirace: 48 h po plánu se plán pořád doručí '
        's číslem', () async {
      await plan();
      final prefs = await SharedPreferences.getInstance();

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: planned.add(const Duration(hours: 48)),
      );

      expect(gw.shown, <int>[30]);
      expectLateText(gw.shownSpecs.single.title, gw.shownSpecs.single.body);
    });

    test('drain 10 min po plánu ⇒ text beze změny (běžné zpoždění smyčky)',
        () async {
      await plan();
      final prefs = await SharedPreferences.getInstance();

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: planned.add(const Duration(minutes: 10)),
      );

      expect(gw.shown, <int>[30]);
      // B8.3 (2. 10. 2026): „Obvyklá druhá dávka" místo „Doporučeno".
      expect(
        gw.shownSpecs.single.body,
        contains('Obvyklá druhá dávka: 4,0 U'),
      );
      expect(gw.shownSpecs.single.body, isNot(contains('opožděně')));
    });

    test('checkPendingOnStartup 3 h po plánu ⇒ opožděný text, číslo '
        'zachováno', () async {
      await plan();

      await PizzaEffectReminderService.checkPendingOnStartup(
        now: planned.add(const Duration(hours: 3)),
      );

      expect(gw.shown, <int>[30]);
      expectLateText(gw.shownSpecs.single.title, gw.shownSpecs.single.body);
    });

    test('checkPendingOnStartup 10 min po plánu ⇒ beze změny', () async {
      await plan();

      await PizzaEffectReminderService.checkPendingOnStartup(
        now: planned.add(const Duration(minutes: 10)),
      );

      expect(gw.shown, <int>[30]);
      // B8.3 (2. 10. 2026): „Obvyklá druhá dávka" místo „Doporučeno".
      expect(
        gw.shownSpecs.single.body,
        contains('Obvyklá druhá dávka: 4,0 U'),
      );
    });

    test('plán bez naměřeného čísla ⇒ opožděný text si číslo nevymyslí', () {
      final body = PizzaEffectReminderService.lateNotificationBody(
        dose: null,
        fireAt: planned,
        mealTime: meal,
      );
      expect(body, contains('bez naměřeného čísla'));
      expect(body, isNot(contains(' U ')));
      expect(body, contains('doručeno opožděně'));
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // C14 — Q14 A: upozornění po jídle starší než 30 min ⇒ tichý záznam
  // ─────────────────────────────────────────────────────────────────────────
  group('C14 / Q14 A — staré upozornění po jídle', () {
    final now = DateTime(2026, 9, 25, 9, 0);

    test('hypo alert 48 h starý ⇒ bez „Snězte", jen záznam', () {
      final t = NotificationService.buildPostMealAlertText(
        mealName: 'oběd',
        alertLevel: 'hypo',
        cgmAtCheck: 3.1,
        linkedDoseTotalU: 6.0,
        mealTimestamp: now.subtract(const Duration(hours: 48)),
        now: now,
      );
      expect(t.isStale, isTrue);
      expect(t.body, isNot(contains('Snězte')));
      expect(t.title, isNot(contains('Snězte')));
      expect(t.body, contains('předevčírem'));
      expect(t.body, contains('3,1'));
      expect(t.body, contains('NEJDE o aktuální stav'));
    });

    test('high alert 48 h starý ⇒ bez „Zvažte korekci"', () {
      final t = NotificationService.buildPostMealAlertText(
        mealName: 'oběd',
        alertLevel: 'high',
        cgmAtCheck: 13.4,
        mealTimestamp: now.subtract(const Duration(hours: 48)),
        now: now,
      );
      expect(t.isStale, isTrue);
      expect(t.body, isNot(contains('Zvažte korekci')));
      expect(t.body, isNot(contains('korekci')));
    });

    test('čerstvý hypo alert (jídlo před 2 h) ⇒ beze změny', () {
      final t = NotificationService.buildPostMealAlertText(
        mealName: 'oběd',
        alertLevel: 'hypo',
        cgmAtCheck: 3.1,
        linkedDoseTotalU: 6.0,
        mealTimestamp: now.subtract(const Duration(hours: 2)),
        now: now,
      );
      expect(t.isStale, isFalse);
      // N10 kolo 3: čárka (text jen česky).
      expect(t.body, 'Dali jste 6,0 U. Snězte záchranné sacharidy.');
      expect(t.title, contains('hypo po oběd'));
    });

    test('hranice: 2 h 45 min + 30 min od jídla', () {
      final meal = now.subtract(const Duration(hours: 3, minutes: 15));
      expect(
        NotificationService.isPostMealAlertStale(
          mealTimestamp: meal,
          now: now.subtract(const Duration(minutes: 1)),
        ),
        isFalse,
      );
      expect(
        NotificationService.isPostMealAlertStale(
          mealTimestamp: meal,
          now: now.add(const Duration(minutes: 1)),
        ),
        isTrue,
      );
    });

    test('bez času jídla stáří neznáme ⇒ alert se neztiší (DK5)', () {
      final t = NotificationService.buildPostMealAlertText(
        mealName: 'oběd',
        alertLevel: 'hypo',
        cgmAtCheck: 3.1,
        now: now,
      );
      expect(t.isStale, isFalse);
      expect(t.body, contains('Snězte'));
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // M47 — neodeslaný práh po jídle (Q0 A, varianta b)
  // ─────────────────────────────────────────────────────────────────────────
  group('M47 — práh po jídle: pending + retry, loader nepřepíše', () {
    test('PUT selže ⇒ pending; další sync pošle 7,5; loader s pending '
        'nevezme serverových 10', () async {
      final prefs = await SharedPreferences.getInstance();
      final sent = <Map<String, dynamic>>[];

      final ok = await UserSettingsService.pushPostMealThreshold(
        prefs,
        7.5,
        (_) async => throw StateError('offline'),
      );
      expect(ok, isFalse);
      expect(UserSettingsService.isPostMealThresholdPending(prefs), isTrue);
      expect(prefs.getDouble(UserSettingsService.postMealThresholdKey), 7.5);

      // Loader: server pořád hlásí starých 10 → NEsmí přepsat 7,5.
      expect(
        UserSettingsService.resolvePostMealThreshold(prefs, serverValue: 10.0),
        7.5,
      );

      // Další sync — síť je zpátky.
      final flushed = await UserSettingsService.flushPendingPostMealThreshold(
        prefs,
        (fields) async {
          sent.add(fields);
        },
      );
      expect(flushed, isTrue);
      expect(sent, <Map<String, dynamic>>[
        <String, dynamic>{'post_meal_threshold': 7.5},
      ]);
      expect(UserSettingsService.isPostMealThresholdPending(prefs), isFalse);

      // Bez pending už platí server (změna z jiného zařízení se propíše).
      expect(
        UserSettingsService.resolvePostMealThreshold(prefs, serverValue: 9.0),
        9.0,
      );
    });

    test('bez pending se nic neposílá', () async {
      final prefs = await SharedPreferences.getInstance();
      var calls = 0;
      final flushed = await UserSettingsService.flushPendingPostMealThreshold(
        prefs,
        (_) async {
          calls++;
        },
      );
      expect(flushed, isFalse);
      expect(calls, 0);
    });

    test('novější hodnota zvolená během odesílání zůstane pending', () async {
      final prefs = await SharedPreferences.getInstance();
      await UserSettingsService.pushPostMealThreshold(
        prefs,
        7.5,
        (_) async => throw StateError('offline'),
      );
      await UserSettingsService.flushPendingPostMealThreshold(
        prefs,
        (_) async {
          // uživatel mezitím posunul slider
          await prefs.setDouble(UserSettingsService.postMealThresholdKey, 8.0);
        },
      );
      expect(UserSettingsService.isPostMealThresholdPending(prefs), isTrue,
          reason: '8,0 ještě na serveru není',);
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // M48 — D006: skutečný stav systémového povolení
  // ─────────────────────────────────────────────────────────────────────────
  group('M48 / D006 — stav Permission.notification', () {
    test('mapování stavu; „neznámý" ≠ „povoleno"', () {
      expect(
        notificationPermissionUiState(PermissionStatus.granted),
        NotificationPermissionUiState.granted,
      );
      expect(
        notificationPermissionUiState(PermissionStatus.denied),
        NotificationPermissionUiState.deniedCanAsk,
      );
      expect(
        notificationPermissionUiState(PermissionStatus.permanentlyDenied),
        NotificationPermissionUiState.deniedGoToSettings,
      );
      expect(
        notificationPermissionUiState(PermissionStatus.restricted),
        NotificationPermissionUiState.deniedGoToSettings,
      );
      expect(
        notificationPermissionUiState(null),
        NotificationPermissionUiState.unknown,
      );
    });

    // Texty dlaždice jsou v ARB (l10n) ⇒ host musí mít překlady a češtinu.
    Widget host(Widget child) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: child),
        );

    testWidgets('systémově zakázáno ⇒ červený řádek + „Povolit"',
        (tester) async {
      await tester.pumpWidget(
        host(
          NotificationPermissionTile(
            statusReader: () async => PermissionStatus.denied,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('notif-permission-denied')),
          findsOneWidget,);
      expect(find.text('Povolit'), findsOneWidget);
      expect(find.text('Povoleno systémem.'), findsNothing);
    });

    testWidgets('stav nejde zjistit ⇒ „nezjištěno", NIKDY „povoleno"',
        (tester) async {
      await tester.pumpWidget(
        host(
          NotificationPermissionTile(
            statusReader: () async => throw StateError('platform channel'),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('notif-permission-unknown')),
          findsOneWidget,);
      expect(find.text('Povoleno systémem.'), findsNothing);
    });

    testWidgets('návrat do popředí ⇒ stav se znovu načte', (tester) async {
      var status = PermissionStatus.permanentlyDenied;
      await tester.pumpWidget(
        host(
          NotificationPermissionTile(statusReader: () async => status),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Otevřít nastavení'), findsOneWidget);

      // Uživatel povolil notifikace v systémovém nastavení a vrátil se.
      status = PermissionStatus.granted;
      // ignore: invalid_use_of_protected_member
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      // ignore: invalid_use_of_protected_member
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();

      expect(find.text('Povoleno systémem.'), findsOneWidget);
    });
  });
}

/// Podvrh brány (plugin má privátní konstruktor). Kopie vzoru
/// z `exact_alarm_belt_and_braces_test.dart`.
class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.canSchedule = true});

  final bool canSchedule;
  bool showThrows = false;

  final List<int> shown = <int>[];
  final List<NotificationSpec> shownSpecs = <NotificationSpec>[];
  final Map<int, DateTime> scheduled = <int, DateTime>{};

  @override
  Future<void> show(int id, NotificationSpec spec) async {
    if (showThrows) throw StateError('show selhalo (simulace)');
    shown.add(id);
    shownSpecs.add(spec);
  }

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    if (!canSchedule) return false;
    scheduled[id] = fireAt;
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    scheduled.remove(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
