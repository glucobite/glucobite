import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';

/// N-ALARM (2026-08-07): „opasek i kšandy" — přesný OS budík JAKO PRIMÁRNÍ
/// cesta + background smyčka JAKO POJISTKA.
///
/// Testujeme čtyři věci, na kterých to celé stojí:
///   1. budík doručil → smyčka MLČÍ (žádný duplikát),
///   2. budík selhal / OEM ho zabil → smyčka DORUČÍ (žádné ticho),
///   3. v „grace" okně smyčka počká, aby budíku nebrala přednost,
///   4. dva isolaty současně → právě JEDNA notifikace.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  /// Druhá „isolate-like" instance nad TÝMŽ úložištěm: vlastní cache,
  /// společná data — přesně jako FGS × hlavní isolate.
  Future<SharedPreferences> secondIsolatePrefs() async {
    SharedPreferences.resetStatic();
    return SharedPreferences.getInstance();
  }

  group('ScheduledNotificationQueue — budík × smyčka', () {
    late _FakeGateway gw;
    final fireAt = DateTime(2026, 8, 7, 8, 0);

    Future<void> enqueueOne({bool canSchedule = true}) async {
      gw = _FakeGateway(canSchedule: canSchedule);
      await ScheduledNotificationQueue.enqueue(
        id: 30,
        fireAt: fireAt,
        title: '🍕 Pizza efekt',
        body: 'Čas na druhou dávku.',
        channelId: 'pizza_effect_reminder',
        channelName: 'Pizza efekt',
        gateway: gw,
      );
    }

    test('budík doručil → smyčka jen dopíše historii, nic nezobrazí', () async {
      await enqueueOne();
      final prefs = await SharedPreferences.getInstance();
      expect(gw.scheduled.containsKey(30), isTrue, reason: 'budík se nasadil');

      // OS budík vystřelí v 8:00 → zmizí ze seznamu „pending".
      gw.simulateAlarmFired(30);

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(minutes: 30)),
      );

      expect(gw.shown, isEmpty, reason: 'smyčka nesmí duplikovat budík');
      expect(gw.deliveredByAlarm, <int>[30]);
      // Fronta je vyčištěná → příští cyklus už nic nefírne.
      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(hours: 2)),
      );
      expect(gw.shown, isEmpty);
    });

    test('budík se nenasadil (bez oprávnění) → doručí smyčka', () async {
      await enqueueOne(canSchedule: false);
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt('${ExactAlarmScheduler.armedPrefix}30'),
        isNull,
        reason: 'bez budíku se marker nesmí zapsat',
      );

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        // BEZ budíku se nečeká ani vteřinu — chování jako před opravou.
        now: fireAt.add(const Duration(seconds: 1)),
      );

      expect(gw.shown, <int>[30]);
    });

    test('budík nasazený, ale nevystřelil (OEM) → po grace doručí smyčka',
        () async {
      await enqueueOne();
      final prefs = await SharedPreferences.getInstance();
      // Alarm zůstal „pending" = nedoručil se.
      expect(gw.scheduled.containsKey(30), isTrue);

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt
            .add(ExactAlarmScheduler.fallbackGrace)
            .add(const Duration(seconds: 1)),
      );

      expect(gw.shown, <int>[30], reason: 'ticho je horší než duplikát');
    });

    test('v grace okně smyčka počká a nechá přednost budíku', () async {
      await enqueueOne();
      final prefs = await SharedPreferences.getInstance();

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(seconds: 30)),
      );

      expect(gw.shown, isEmpty);
      // Položka zůstala ve frontě — pojistka se nezahodila.
      expect(
        prefs.getString(ScheduledNotificationQueue.kQueueKey),
        contains('"id":30'),
      );
    });

    test('fail-open: nezjistitelné budíky → smyčka raději doručí', () async {
      await enqueueOne();
      final prefs = await SharedPreferences.getInstance();
      gw.pendingUnknown = true; // platform channel selhal

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(minutes: 30)),
      );

      expect(gw.shown, <int>[30]);
    });

    test('souběh dvou isolatů → právě JEDNA notifikace', () async {
      await enqueueOne(canSchedule: false); // bez budíku → obě cesty by fírly
      final prefsA = await SharedPreferences.getInstance();
      final prefsB = await secondIsolatePrefs();
      await prefsA.reload();
      await prefsB.reload();

      final gwA = _FakeGateway();
      final gwB = _FakeGateway();
      final at = fireAt.add(const Duration(minutes: 1));

      await Future.wait<void>(<Future<void>>[
        ScheduledNotificationQueue.drain(prefsA, null,
            gateway: gwA, now: at,),
        ScheduledNotificationQueue.drain(prefsB, null,
            gateway: gwB, now: at,),
      ]);

      expect(gwA.shown.length + gwB.shown.length, 1);
    });
  });

  group('Denní připomínka dávky — budík × smyčka', () {
    const kEnabled = InsulinDoseReminderService.kEnabled;
    final at8 = DateTime(2026, 8, 7, 8, 0);

    Future<SharedPreferences> enabledPrefs() async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(kEnabled, true);
      await prefs.setInt(InsulinDoseReminderService.kHour, 8);
      await prefs.setInt(InsulinDoseReminderService.kMinute, 0);
      await prefs.setDouble(InsulinDoseReminderService.kUnits, 22);
      await prefs.setString(InsulinDoseReminderService.kType, 'long');
      return prefs;
    }

    test('ensureAlarmArmed nasadí budík na dnešek, dokud čas nenastal',
        () async {
      final prefs = await enabledPrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 7, 6, 30),
      );
      expect(gw.scheduled[InsulinDoseReminderService.notifId], at8);
      expect(
        ExactAlarmScheduler.isArmedFor(
          prefs,
          InsulinDoseReminderService.notifId,
          at8.millisecondsSinceEpoch,
        ),
        isTrue,
      );
    });

    test('po dnešním cinknutí se budík posune na zítřek', () async {
      final prefs = await enabledPrefs();
      await prefs.setString(
        InsulinDoseReminderService.kLastFiredDate,
        InsulinDoseReminderService.dayKey(at8),
      );
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: at8.add(const Duration(minutes: 5)),
      );
      expect(
        gw.scheduled[InsulinDoseReminderService.notifId],
        at8.add(const Duration(days: 1)),
      );
    });

    test('budík doručil → smyčka mlčí, ale den označí za vyřízený', () async {
      final prefs = await enabledPrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 7, 6, 30),
      );
      gw.simulateAlarmFired(InsulinDoseReminderService.notifId);

      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at8.add(const Duration(minutes: 30)),
      );

      expect(gw.shown, isEmpty, reason: 'žádný duplikát k budíku');
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(at8),
      );
      // A rovnou je nasazený budík na zítřek.
      expect(
        gw.scheduled[InsulinDoseReminderService.notifId],
        at8.add(const Duration(days: 1)),
      );
    });

    test('budík selhal → doručí smyčka (a nečeká na grace)', () async {
      final prefs = await enabledPrefs();
      final gw = _FakeGateway(canSchedule: false);

      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at8.add(const Duration(seconds: 30)),
      );

      expect(gw.shown, <int>[InsulinDoseReminderService.notifId]);
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(at8),
      );
    });

    test('budík nasazený, ale nevystřelil → po grace doručí smyčka', () async {
      final prefs = await enabledPrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 7, 6, 30),
      );

      // V grace okně ještě mlčí…
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at8.add(const Duration(minutes: 1)),
      );
      expect(gw.shown, isEmpty);
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        isNull,
      );

      // …po grace doručí.
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at8
            .add(ExactAlarmScheduler.fallbackGrace)
            .add(const Duration(seconds: 1)),
      );
      expect(gw.shown, <int>[InsulinDoseReminderService.notifId]);
    });

    test('opakované cykly téhož dne cinknou právě jednou', () async {
      final prefs = await enabledPrefs();
      final gw = _FakeGateway(canSchedule: false);
      for (var i = 0; i < 5; i++) {
        await BackgroundCgmService.checkDailyDoseReminderForTest(
          prefs,
          gateway: gw,
          now: at8.add(Duration(minutes: 5 * i)),
        );
      }
      expect(gw.shown.length, 1);
    });

    test('souběh dvou isolatů → právě JEDNA připomínka', () async {
      await enabledPrefs();
      final prefsA = await SharedPreferences.getInstance();
      final prefsB = await secondIsolatePrefs();
      await prefsA.reload();
      await prefsB.reload();

      final gwA = _FakeGateway(canSchedule: false);
      final gwB = _FakeGateway(canSchedule: false);
      final at = at8.add(const Duration(minutes: 1));

      await Future.wait<void>(<Future<void>>[
        BackgroundCgmService.checkDailyDoseReminderForTest(prefsA,
            gateway: gwA, now: at,),
        BackgroundCgmService.checkDailyDoseReminderForTest(prefsB,
            gateway: gwB, now: at,),
      ]);

      expect(gwA.shown.length + gwB.shown.length, 1);
    });

    test('selhalo-li zobrazení, den se NEoznačí a příští cyklus to zkusí znovu',
        () async {
      final prefs = await enabledPrefs();
      final gw = _FakeGateway(canSchedule: false)..showThrows = true;

      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at8.add(const Duration(minutes: 1)),
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        isNull,
        reason: 'marker se musí vrátit zpět — ticho je horší než duplikát',
      );

      gw.showThrows = false;
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at8.add(const Duration(minutes: 6)),
      );
      expect(gw.shown, <int>[InsulinDoseReminderService.notifId]);
    });

    test('vypnutá připomínka nefíruje nic', () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(kEnabled, false);
      final gw = _FakeGateway();
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at8.add(const Duration(hours: 3)),
      );
      expect(gw.shown, isEmpty);
      expect(gw.scheduled, isEmpty);
    });
  });
}

/// Fake nad [NotificationGateway] — plugin sám podědit nejde (privátní
/// konstruktor), proto ten seam vůbec existuje.
class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.canSchedule = true});

  /// false = `zonedSchedule` selže (chybí oprávnění na přesné budíky apod.).
  final bool canSchedule;

  /// true = `pendingNotificationRequests()` hodí chybu → fail-open.
  bool pendingUnknown = false;

  /// true = `show()` selže (platform channel, plná fronta notifikací…).
  bool showThrows = false;

  final List<int> shown = <int>[];
  final List<NotificationSpec> shownSpecs = <NotificationSpec>[];
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final List<int> deliveredByAlarm = <int>[];

  /// Simuluje, že OS budík vystřelil: notifikace se ukázala (mimo Dart) a
  /// zmizela ze seznamu naplánovaných.
  void simulateAlarmFired(int id) {
    scheduled.remove(id);
    deliveredByAlarm.add(id);
  }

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
  Future<Set<int>?> pendingAlarmIds() async {
    if (pendingUnknown) return null;
    return scheduled.keys.toSet();
  }
}
