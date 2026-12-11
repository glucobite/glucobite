import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_monitor_watchdog.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';

/// POJISTKA MRTVÉHO MUŽE (2026-08-30).
///
/// Hlídá jedinou věc, na které stojí noční bezpečnost: **když se zastaví sběr
/// dat a vyhodnocování alarmů, uživatel se to musí dozvědět** — a to cestou,
/// která NEBĚŽÍ uvnitř toho, co se zastavilo (OS budík, ne timer služby).
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  final t0 = DateTime(2026, 8, 30, 22, 0);

  test('cyklus nasadí budík přesně [timeout] dopředu', () async {
    final prefs = await SharedPreferences.getInstance();
    final gw = _FakeGateway();

    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: t0);

    expect(
      gw.scheduled[BackgroundMonitorWatchdog.notifId],
      t0.add(BackgroundMonitorWatchdog.timeout),
    );
    expect(BackgroundMonitorWatchdog.armedFor(prefs),
        t0.add(BackgroundMonitorWatchdog.timeout),);
  });

  test('další cyklus hned po sobě budík NEpřenasazuje (šetří baterii)',
      () async {
    final prefs = await SharedPreferences.getInstance();
    final gw = _FakeGateway();

    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: t0);
    await BackgroundMonitorWatchdog.heartbeat(
      prefs,
      gateway: gw,
      now: t0.add(const Duration(minutes: 5)),
    );

    expect(gw.scheduleCalls, 1);
    expect(BackgroundMonitorWatchdog.armedFor(prefs),
        t0.add(BackgroundMonitorWatchdog.timeout),);
  });

  test('cyklus blízko výstřelu budík odsune dál', () async {
    final prefs = await SharedPreferences.getInstance();
    final gw = _FakeGateway();

    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: t0);
    final later = t0.add(const Duration(minutes: 30));
    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: later);

    expect(gw.scheduleCalls, 2);
    expect(
      gw.scheduled[BackgroundMonitorWatchdog.notifId],
      later.add(BackgroundMonitorWatchdog.timeout),
    );
  });

  test('když se smyčka zastaví, budík zůstane nasazený a vystřelí', () async {
    final prefs = await SharedPreferences.getInstance();
    final gw = _FakeGateway();

    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: t0);
    // …a od téhle chvíle už žádný cyklus nepřijde (zabitá služba).
    final fireAt = gw.scheduled[BackgroundMonitorWatchdog.notifId];

    expect(fireAt, isNotNull);
    expect(
      fireAt!.isBefore(t0.add(const Duration(hours: 1))),
      isTrue,
      reason: 'upozornění musí dorazit do hodiny, ne až ráno',
    );
    expect(
      BackgroundMonitorWatchdog.spec.body,
      contains('NEVYHODNOCUJÍ'),
      reason: 'text musí říct, že alarmy neběží — ne jen „něco se stalo"',
    );
  });

  test('vypnutý monitoring → budík se sundá (žádný planý poplach)', () async {
    final prefs = await SharedPreferences.getInstance();
    final gw = _FakeGateway();

    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: t0);
    await BackgroundMonitorWatchdog.disarm(prefs, gateway: gw);

    expect(gw.scheduled, isEmpty);
    expect(BackgroundMonitorWatchdog.armedFor(prefs), isNull);
  });

  test('nepovolený přesný budík → značka se NEzapíše (nelžeme si)', () async {
    final prefs = await SharedPreferences.getInstance();
    final gw = _FakeGateway(canSchedule: false);

    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: t0);

    expect(BackgroundMonitorWatchdog.armedFor(prefs), isNull);

    // …a příští cyklus to zkusí ZNOVU (žádné trvalé vzdání se).
    final gw2 = _FakeGateway();
    await BackgroundMonitorWatchdog.heartbeat(
      prefs,
      gateway: gw2,
      now: t0.add(const Duration(minutes: 5)),
    );
    expect(gw2.scheduleCalls, 1);
  });

  test('selhání plánovače nesmí vyhodit výjimku do smyčky', () async {
    final prefs = await SharedPreferences.getInstance();
    final gw = _FakeGateway(throwOnSchedule: true);

    // Nesmí hodit — smyčka (a s ní alarmy) běží dál.
    await BackgroundMonitorWatchdog.heartbeat(prefs, gateway: gw, now: t0);
    expect(BackgroundMonitorWatchdog.armedFor(prefs), isNull);
  });

  test('ID se nesmí srazit s jinou notifikací (41 CGM zdroj, 42 tlak)', () {
    expect(BackgroundMonitorWatchdog.notifId, isNot(41));
    expect(BackgroundMonitorWatchdog.notifId, isNot(42));
    expect(BackgroundMonitorWatchdog.notifId, isNot(3)); // ztráta signálu
  });
}

class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.canSchedule = true, this.throwOnSchedule = false});

  final bool canSchedule;
  final bool throwOnSchedule;

  int scheduleCalls = 0;
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final List<int> shown = <int>[];

  @override
  Future<void> show(int id, NotificationSpec spec) async => shown.add(id);

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    if (throwOnSchedule) throw StateError('plánovač selhal (simulace)');
    scheduleCalls++;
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
