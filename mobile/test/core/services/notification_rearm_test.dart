import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';

/// N-ALARM2 (2026-08-24): budík se musí nasadit i BEZ běhu background smyčky.
///
/// Předchozí oprava (N-ALARM) přidala manifest receivery, takže `zonedSchedule`
/// konečně doručuje. Jenže budík se nasazoval prakticky jen z background
/// smyčky — a ta je v Doze přiškrcená. Opasek si tedy zapínal ty samé kšandy,
/// které povoluje: v Doze smyčka neproběhla → budík se nenasadil → připomínka
/// zase čekala na smyčku.
///
/// Testujeme proto ČTYŘI věci, na kterých ta oprava stojí:
///   1. budíky se nasadí bez jediného běhu smyčky (a rovnou na týden dopředu),
///   2. nasazení přežije restart telefonu (fronta + markery v prefs → budík),
///   3. deduplikace pořád doručí PRÁVĚ JEDNU notifikaci,
///   4. smyčka zůstává funkční pojistkou.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  Future<SharedPreferences> enabledDosePrefs({
    int hour = 8,
    int minute = 0,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(InsulinDoseReminderService.kEnabled, true);
    await prefs.setInt(InsulinDoseReminderService.kHour, hour);
    await prefs.setInt(InsulinDoseReminderService.kMinute, minute);
    await prefs.setDouble(InsulinDoseReminderService.kUnits, 22);
    await prefs.setString(InsulinDoseReminderService.kType, 'long');
    return prefs;
  }

  // ── 1) BUDÍK BEZ SMYČKY ────────────────────────────────────────────────
  group('Budík se nasadí BEZ běhu background smyčky', () {
    test('připomínka dávky: 7 výskytů dopředu (týden bez otevření appky)',
        () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();

      // Tohle je přesně to, co dělá start appky / návrat do popředí —
      // žádný `_bgSyncCGM`, žádný cyklus smyčky.
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );

      expect(
        gw.scheduled.length,
        InsulinDoseReminderService.armWindowOccurrences,
        reason: 'primární + 6 následných = celý týden',
      );
      // Primární výskyt jede pod stabilním ID (na něm visí dedup smyčky).
      expect(
        gw.scheduled[InsulinDoseReminderService.notifId],
        DateTime(2026, 8, 24, 8),
      );
      // Následné výskyty = tentýž čas v dalších dnech, každý na vlastním ID.
      for (var i = 1; i < InsulinDoseReminderService.armWindowOccurrences; i++) {
        expect(
          gw.scheduled[InsulinDoseReminderService.followUpNotifId(i)],
          DateTime(2026, 8, 24 + i, 8),
          reason: 'výskyt +$i dní musí být nasazený UŽ TEĎ',
        );
      }
      // Následná ID musí být MIMO obsazená pásma: 4000–4999 náplň pera
      // (a v něm i 4500/4502/4503 dávky), 5000–5999 jehla, 6100+ senzor.
      // Kolize = jedna notifikace přepíše druhou = zmeškaná připomínka.
      for (var i = 1; i < InsulinDoseReminderService.armWindowOccurrences; i++) {
        final id = InsulinDoseReminderService.followUpNotifId(i);
        expect(id, greaterThanOrEqualTo(7000));
        expect(id, isNot(InsulinDoseReminderService.notifId));
      }
    });

    test('opakované volání nedělá žádný platform call navíc', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      final at = DateTime(2026, 8, 24, 6, 30);

      await InsulinDoseReminderService.ensureAlarmArmed(prefs, gateway: gw, now: at);
      final callsAfterFirst = gw.scheduleCalls;
      await InsulinDoseReminderService.ensureAlarmArmed(prefs, gateway: gw, now: at);
      await InsulinDoseReminderService.ensureAlarmArmed(prefs, gateway: gw, now: at);

      expect(gw.scheduleCalls, callsAfterFirst, reason: 'baterie: nic navíc');
    });

    test('okno se posouvá po dnech, ne po celém týdnu naráz', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );
      // Den 1 cinkl (dedup marker) → okno se posune o jeden den.
      await prefs.setString(
        InsulinDoseReminderService.kLastFiredDate,
        InsulinDoseReminderService.dayKey(DateTime(2026, 8, 24)),
      );
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 5),
      );

      expect(
        gw.scheduled[InsulinDoseReminderService.notifId],
        DateTime(2026, 8, 25, 8),
      );
      expect(
        gw.scheduled.length,
        InsulinDoseReminderService.armWindowOccurrences,
        reason: 'pořád držíme týden dopředu, ne víc a ne míň',
      );
      // Žádný nasazený budík nesmí zůstat v minulosti.
      for (final at in gw.scheduled.values) {
        expect(at.isAfter(DateTime(2026, 8, 24, 8, 5)), isTrue);
      }
    });

    test('vypnutí připomínky zruší VŠECHNY budíky včetně následných', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );
      expect(gw.scheduled, isNotEmpty);

      await prefs.setBool(InsulinDoseReminderService.kEnabled, false);
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 31),
      );

      expect(gw.scheduled, isEmpty, reason: 'nesmí zbýt visící budík');
      expect(
        ExactAlarmScheduler.armedSeries(
          prefs,
          InsulinDoseReminderService.notifId,
        ),
        isEmpty,
      );
    });

    test('fronta: chybějící budík se nasadí PŘED termínem, bez smyčky',
        () async {
      final fireAt = DateTime(2026, 8, 24, 20, 0);
      // Zařazeno ve chvíli, kdy přesné alarmy NEBYLY povolené → budík nevznikl.
      final denied = _FakeGateway(canSchedule: false);
      await ScheduledNotificationQueue.enqueue(
        id: 6102,
        fireAt: fireAt,
        title: '🩹 Senzoru zbývají 2 dny',
        body: 'Vezměte si náhradní senzor.',
        channelId: 'sensor_expiry',
        channelName: 'Konec životnosti senzoru',
        gateway: denied,
      );
      final prefs = await SharedPreferences.getInstance();
      expect(denied.scheduled, isEmpty);

      // Uživatel oprávnění povolil a otevřel appku → reconcile (ne smyčka!).
      final gw = _FakeGateway();
      final rearmed = await ScheduledNotificationQueue.reconcileAlarms(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 9, 0),
      );

      expect(rearmed, 1);
      expect(gw.scheduled[6102], fireAt);
      expect(ExactAlarmScheduler.isArmedFor(prefs, 6102, fireAt.millisecondsSinceEpoch), isTrue);
    });

    test('fronta: OEM zabil budík → reconcile ho vrátí (a nesahá na dedup)',
        () async {
      final fireAt = DateTime(2026, 8, 24, 20, 0);
      final gw = _FakeGateway();
      await ScheduledNotificationQueue.enqueue(
        id: 30,
        fireAt: fireAt,
        title: '🍕 Pizza efekt',
        body: 'Čas na druhou dávku.',
        channelId: 'pizza_effect_reminder',
        channelName: 'Pizza efekt',
        gateway: gw,
      );
      final prefs = await SharedPreferences.getInstance();
      // Samsung „Sleeping apps": alarm zmizel, marker v prefs zůstal.
      gw.scheduled.remove(30);

      final rearmed = await ScheduledNotificationQueue.reconcileAlarms(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 9, 0),
      );

      expect(rearmed, 1, reason: 'mezera se má najít PŘED termínem');
      expect(gw.scheduled[30], fireAt);
      // Fronta (pojistka) zůstala nedotčená.
      expect(
        prefs.getString(ScheduledNotificationQueue.kQueueKey),
        contains('"id":30'),
      );
    });

    test('fronta: co sedí, se znovu nenasazuje (baterie)', () async {
      final gw = _FakeGateway();
      await ScheduledNotificationQueue.enqueue(
        id: 42,
        fireAt: DateTime(2026, 8, 25, 8, 30),
        title: '🩺 Čas změřit tlak',
        body: 'Poslední měření bylo před 14 dny.',
        channelId: 'bp_reminder',
        channelName: 'Připomínky měření tlaku',
        gateway: gw,
      );
      final prefs = await SharedPreferences.getInstance();
      final callsAfterEnqueue = gw.scheduleCalls;

      final rearmed = await ScheduledNotificationQueue.reconcileAlarms(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 9, 0),
      );

      expect(rearmed, 0);
      expect(gw.scheduleCalls, callsAfterEnqueue);
    });

    test('fronta: reconcile NESAHÁ na položky, kterým už nastal čas', () async {
      final gw = _FakeGateway(canSchedule: false);
      await ScheduledNotificationQueue.enqueue(
        id: 30,
        fireAt: DateTime(2026, 8, 24, 8, 0),
        title: '🍕 Pizza efekt',
        body: 'Čas na druhou dávku.',
        channelId: 'pizza_effect_reminder',
        channelName: 'Pizza efekt',
        gateway: gw,
      );
      final prefs = await SharedPreferences.getInstance();

      final rearmed = await ScheduledNotificationQueue.reconcileAlarms(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 9, 0), // termín už minul
      );

      expect(rearmed, 0, reason: 'doručení propadlých je práce drain()');
      expect(gw.shown, isEmpty);
    });
  });

  // ── 2) RESTART TELEFONU ────────────────────────────────────────────────
  group('Nasazení přežije restart telefonu', () {
    test('fronta i markery přežijí a budíky se po startu obnoví', () async {
      final fireAt = DateTime(2026, 8, 26, 8, 0);
      final beforeReboot = _FakeGateway();
      await ScheduledNotificationQueue.enqueue(
        id: 50,
        fireAt: fireAt,
        title: 'Blíží se kontrola',
        body: 'Za 14 dní máte kontrolu.',
        channelId: 'appointment_reminder',
        channelName: 'Připomínky kontrol',
        gateway: beforeReboot,
      );
      final prefs = await SharedPreferences.getInstance();

      // Restart: procesní paměť (a v nejhorším i AlarmManager) je pryč,
      // SharedPreferences ale přežijí. Nový gateway = prázdný AlarmManager.
      final afterReboot = _FakeGateway();
      final rearmed = await ScheduledNotificationQueue.reconcileAlarms(
        prefs,
        gateway: afterReboot,
        now: DateTime(2026, 8, 24, 10, 0),
      );

      expect(rearmed, 1);
      expect(afterReboot.scheduled[50], fireAt);
    });

    test('připomínka dávky se po restartu nasadí znovu na celý týden',
        () async {
      final prefs = await enabledDosePrefs();
      final beforeReboot = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: beforeReboot,
        now: DateTime(2026, 8, 24, 6, 30),
      );

      // Po restartu markery v prefs sedí, ale alarmy nemusí existovat →
      // `checkAndReschedule` (start appky) je nasadí znovu (force).
      final afterReboot = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: afterReboot,
        now: DateTime(2026, 8, 24, 6, 31),
        force: true,
      );

      expect(
        afterReboot.scheduled.length,
        InsulinDoseReminderService.armWindowOccurrences,
      );
      expect(
        afterReboot.scheduled[InsulinDoseReminderService.notifId],
        DateTime(2026, 8, 24, 8),
      );
    });
  });

  // ── 3) DEDUPLIKACE ─────────────────────────────────────────────────────
  group('Dedup pořád doručí PRÁVĚ JEDNU notifikaci', () {
    test('budík vystřelil + návrat do popředí + smyčka = jedna notifikace',
        () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );

      // 8:00 — OS budík doručil notifikaci (Dart u toho neběžel).
      gw.simulateAlarmFired(InsulinDoseReminderService.notifId);

      // 8:05 — uživatel otevře appku. Tohle je ta past: kdyby se nejdřív
      // přeplánovalo, marker by ukazoval na zítřek a smyčka by dnešek
      // doručila ZNOVU.
      final at805 = DateTime(2026, 8, 24, 8, 5);
      await InsulinDoseReminderService.reconcileDeliveredAlarm(
        prefs,
        gateway: gw,
        now: at805,
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(DateTime(2026, 8, 24)),
        reason: 'stopa „budík doručil" se musí zapsat do EXISTUJÍCÍHO markeru',
      );
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: at805,
      );

      // 9:30 — konečně proběhne background smyčka.
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 9, 30),
      );

      expect(gw.shown, isEmpty, reason: 'žádný duplikát k budíku');
      expect(
        gw.scheduled[InsulinDoseReminderService.notifId],
        DateTime(2026, 8, 25, 8),
        reason: 'a zítřek je nasazený',
      );
    });

    // ⭐ 2026-08-26: REPRO z reálného zařízení.
    // Test výš minul chybu jen proto, že simuluje otevření v 8:05 — tedy
    // 5 minut po budíku, MIMO tříminutové `fallbackGrace`. Uvnitř toho okna
    // se `reconcileDeliveredAlarm` odmítl rozhodnout, ale `ensureAlarmArmed`
    // marker klidně přepsal na zítřek → důkaz o dnešním doručení zmizel
    // a smyčka připomínku poslala PODRUHÉ.
    test('otevření appky UVNITŘ grace okna NESMÍ vyrobit duplikát', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );

      // 8:00 — budík doručil, Dart u toho neběžel.
      gw.simulateAlarmFired(InsulinDoseReminderService.notifId);

      // 8:01 — otevření appky UVNITŘ grace okna (dřív past).
      final at801 = DateTime(2026, 8, 24, 8, 1);
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: at801,
        force: true,
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(DateTime(2026, 8, 24)),
        reason: 'dorovnání MUSÍ proběhnout dřív, než se marker přepíše',
      );

      // 8:02 — druhé otevření (v reálu po smazání notifikace).
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 2),
      );
      // 8:06 — a ještě běžný cyklus smyčky.
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 6),
      );

      expect(gw.shown, isEmpty, reason: 'duplikát po otevření v grace okně');
    });

    // Párový test proti PŘEHNANÉ opravě: když budík NEvystřelil, den se nesmí
    // označit za odbavený — jinak by při zabitém budíku (OEM uspávač) nepřišla
    // připomínka na dlouhý inzulín vůbec. To je horší než duplikát.
    test('budík NEvystřelil → smyčka musí doručit (nic se neumlčí)', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );

      // ŽÁDNÉ simulateAlarmFired — budík pořád visí mezi pending.
      final at801 = DateTime(2026, 8, 24, 8, 1);
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: at801,
        force: true,
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        isNot(InsulinDoseReminderService.dayKey(DateTime(2026, 8, 24))),
        reason: 'nedoručený budík se NESMÍ vydávat za doručený',
      );

      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 6),
      );
      expect(
        gw.shown,
        contains(InsulinDoseReminderService.notifId),
        reason: 'smyčka je pojistka — musí doručit, když budík selhal',
      );
    });

    test('doručil NÁSLEDNÝ budík ze série → smyčka mlčí (týden bez smyčky)',
        () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );

      // Smyčka NEBĚŽELA vůbec. Den +2 doručil budík ze série.
      final followUpId = InsulinDoseReminderService.followUpNotifId(2);
      expect(gw.scheduled[followUpId], DateTime(2026, 8, 26, 8));
      gw.simulateAlarmFired(followUpId);

      // Teprve teď se smyčka probudí — primární marker pořád ukazuje na 24. 8.
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 26, 9, 0),
      );

      expect(
        gw.shown,
        isEmpty,
        reason: 'budík ze série doručil → smyčka nesmí duplikovat',
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(DateTime(2026, 8, 26)),
      );
    });

    test('reconcile NIKDY neumlčí připomínku, když budík ještě visí', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );

      // Budík je nasazený, ale NEVYSTŘELIL (OEM ho drží / zabil).
      await InsulinDoseReminderService.reconcileDeliveredAlarm(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 30),
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        isNull,
        reason: 'nesmí se tvářit, že cinklo — jinak by dnešek propadl',
      );

      // Smyčka to tedy doručí sama (pojistka).
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 30),
      );
      expect(gw.shown, <int>[InsulinDoseReminderService.notifId]);
    });

    test('fail-open: nezjistitelné budíky → reconcile radši nedělá nic',
        () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );
      gw.simulateAlarmFired(InsulinDoseReminderService.notifId);
      gw.pendingUnknown = true; // platform channel selhal

      await InsulinDoseReminderService.reconcileDeliveredAlarm(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 30),
      );

      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        isNull,
        reason: 'pochybnost nesmí vést k umlčení připomínky',
      );
    });

    test('snooze doručený budíkem NEoznačí den (snooze přes půlnoc)', () async {
      final prefs = await enabledDosePrefs(hour: 23, minute: 30);
      final gw = _FakeGateway();
      // „Odložit" v 23:35 → 0:35 dalšího dne.
      final until = DateTime(2026, 8, 25, 0, 35);
      await prefs.setInt(
        InsulinDoseReminderService.kSnoozeUntilMs,
        until.millisecondsSinceEpoch,
      );
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 23, 35),
        force: true,
      );
      expect(gw.scheduled[InsulinDoseReminderService.notifId], until);

      gw.simulateAlarmFired(InsulinDoseReminderService.notifId);
      await InsulinDoseReminderService.reconcileDeliveredAlarm(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 25, 0, 45),
      );

      expect(
        prefs.getInt(InsulinDoseReminderService.kSnoozeUntilMs),
        isNull,
        reason: 'snooze je vyřízený',
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        isNull,
        reason: 'označit 25. 8. by umlčelo připomínku CELÉHO dalšího dne',
      );
    });

    test('reconcile je idempotentní — dvakrát po sobě nic nerozbije', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );
      gw.simulateAlarmFired(InsulinDoseReminderService.notifId);

      final at = DateTime(2026, 8, 24, 8, 30);
      await InsulinDoseReminderService.reconcileDeliveredAlarm(prefs, gateway: gw, now: at);
      await InsulinDoseReminderService.reconcileDeliveredAlarm(prefs, gateway: gw, now: at);
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: at,
      );

      expect(gw.shown, isEmpty);
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(DateTime(2026, 8, 24)),
      );
    });
  });

  // ── 4) SMYČKA JAKO POJISTKA ────────────────────────────────────────────
  group('Smyčka zůstává funkční pojistkou', () {
    test('budíky vůbec nejdou nasadit → doručí smyčka (jako dosud)', () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway(canSchedule: false);

      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 0, 30),
      );

      expect(gw.shown, <int>[InsulinDoseReminderService.notifId]);
      expect(
        prefs.getString(InsulinDoseReminderService.kLastFiredDate),
        InsulinDoseReminderService.dayKey(DateTime(2026, 8, 24)),
      );
    });

    test('smyčka spotřebuje jen SVŮJ výskyt, zbytek týdne zůstane nasazený',
        () async {
      final prefs = await enabledDosePrefs();
      final gw = _FakeGateway();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 6, 30),
      );
      final seriesBefore = ExactAlarmScheduler.armedSeries(
        prefs,
        InsulinDoseReminderService.notifId,
      );
      expect(seriesBefore.length, 6);

      // Budík dnešek nedoručil → po grace ho doručí smyčka.
      await BackgroundCgmService.checkDailyDoseReminderForTest(
        prefs,
        gateway: gw,
        now: DateTime(2026, 8, 24, 8, 5),
      );
      expect(gw.shown, <int>[InsulinDoseReminderService.notifId]);

      // Následné výskyty se doručením dneška zrušit NESMĚLY.
      for (var i = 1; i < InsulinDoseReminderService.armWindowOccurrences; i++) {
        expect(
          gw.scheduled[InsulinDoseReminderService.followUpNotifId(i)],
          isNotNull,
          reason: 'výskyt +$i dní musí zůstat nasazený',
        );
      }
    });

    test('souběh smyčky a návratu do popředí → právě JEDNA notifikace',
        () async {
      await enabledDosePrefs();
      final prefsA = await SharedPreferences.getInstance();
      SharedPreferences.resetStatic();
      final prefsB = await SharedPreferences.getInstance();
      await prefsA.reload();
      await prefsB.reload();

      final gwA = _FakeGateway(canSchedule: false);
      final gwB = _FakeGateway(canSchedule: false);
      final at = DateTime(2026, 8, 24, 8, 1);

      await Future.wait<void>(<Future<void>>[
        BackgroundCgmService.checkDailyDoseReminderForTest(prefsA,
            gateway: gwA, now: at,),
        BackgroundCgmService.checkDailyDoseReminderForTest(prefsB,
            gateway: gwB, now: at,),
      ]);

      expect(gwA.shown.length + gwB.shown.length, 1);
    });

    test('drain pořád doručí propadlou položku, které chybí budík', () async {
      final fireAt = DateTime(2026, 8, 24, 8, 0);
      final gw = _FakeGateway(canSchedule: false);
      await ScheduledNotificationQueue.enqueue(
        id: 30,
        fireAt: fireAt,
        title: '🍕 Pizza efekt',
        body: 'Čas na druhou dávku.',
        channelId: 'pizza_effect_reminder',
        channelName: 'Pizza efekt',
        gateway: gw,
      );
      final prefs = await SharedPreferences.getInstance();

      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: fireAt.add(const Duration(seconds: 1)),
      );

      expect(gw.shown, <int>[30]);
    });
  });
}

/// Fake nad [NotificationGateway] — plugin sám podědit nejde (privátní
/// konstruktor), proto ten seam vůbec existuje. [scheduled] je „AlarmManager".
class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.canSchedule = true});

  /// false = `zonedSchedule` selže (chybí oprávnění na přesné budíky apod.).
  final bool canSchedule;

  /// true = `pendingNotificationRequests()` hodí chybu → fail-open.
  bool pendingUnknown = false;

  final List<int> shown = <int>[];
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final List<int> deliveredByAlarm = <int>[];
  int scheduleCalls = 0;

  /// Simuluje, že OS budík vystřelil: notifikace se ukázala (mimo Dart) a
  /// zmizela ze seznamu naplánovaných.
  void simulateAlarmFired(int id) {
    scheduled.remove(id);
    deliveredByAlarm.add(id);
  }

  @override
  Future<void> show(int id, NotificationSpec spec) async {
    shown.add(id);
  }

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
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
  Future<Set<int>?> pendingAlarmIds() async {
    if (pendingUnknown) return null;
    return scheduled.keys.toSet();
  }
}
