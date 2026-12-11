import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/bp_reminder_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/notification_service.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_pens_page.dart';

import '../../helpers/mock_user_settings_service.dart';

/// V4-A (audit 2026-09-25) — notifikace BEZ akčních tlačítek + připomínky.
///
/// 🗣️ K3-4: „odstraň všechna tlačítka v appce → ať mě prostě notifikace pošle
/// do appky, případně do appky na příslušné relevantní místo, kde akce mohu
/// provést… ať je to jednoznačné."
///
/// ⭐ Každý test popisuje SPRÁVNÉ chování a na kódu před V4-A by spadl —
/// proč přesně, viz `docs/audit-realizace-2026-09-25/vlny/zaznamy/V4-A.md`.
/// ⛔ Alarmy glykémie (BackgroundCgmService) tudy nejdou a nemění se.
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

  List<Map<String, dynamic>> queue(SharedPreferences prefs) {
    final raw = prefs.getString(ScheduledNotificationQueue.kQueueKey);
    if (raw == null || raw.isEmpty) return const [];
    return (jsonDecode(raw) as List<dynamic>).cast<Map<String, dynamic>>();
  }

  bool bezTlacitek(NotificationSpec spec) =>
      spec.toDetails().android?.actions == null;

  // ─────────────────────────────────────────────────────────────────────────
  // NEW19 / K3-4 — žádná notifikace nemá akční tlačítka
  // ─────────────────────────────────────────────────────────────────────────
  group('⭐ NEW19 / K3-4 — žádná notifikace nemá akční tlačítka', () {
    test('připomínka dávky: všech 7 nasazených budíků je BEZ tlačítek '
        '(dnes „Uložit dávku" + „Odložit")', () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(InsulinDoseReminderService.kEnabled, true);
      await prefs.setString(InsulinDoseReminderService.kAfter, 'auto');
      final gw = _FakeGateway();

      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 9, 26, 6, 30),
      );

      expect(gw.scheduledSpecs, hasLength(7));
      for (final spec in gw.scheduledSpecs.values) {
        expect(bezTlacitek(spec), isTrue, reason: 'K3-4: žádná tlačítka');
        // Klepnutí musí mít kam vést.
        expect(
          NotificationCenter.tapTargetFor(spec.payload),
          NotifTapTarget.zapisDavky,
        );
      }
    });

    test('režim NFC: ani „Načíst přes NFC" není tlačítko', () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(InsulinDoseReminderService.kAfter, 'nfc');
      final spec = InsulinDoseReminderService.buildSpec(prefs);
      expect(bezTlacitek(spec), isTrue);
    });

    test('dochází náplň + výměna jehly: BEZ tlačítek, kanál a důležitost '
        'beze změny', () async {
      final gw = _FakeGateway();
      final cartridge = _MockCartridge();
      when(() => cartridge.averageDoseU(any())).thenAnswer((_) async => 0.0);
      final svc = InsulinCartridgeReminderService(
        settings: createMockUserSettingsService(),
        cartridge: cartridge,
        gateway: gw,
      );
      const pen = PenConfig(
        penId: 'P1',
        name: 'Fiasp',
        insulinType: 'rapid',
        trackingEnabled: true,
        cartridgeRemainingU: 10,
        lowThresholdU: 50,
        needleTrackingEnabled: true,
        needleInjectionCount: 5,
        needleMaxInjections: 4,
      );

      await svc.evaluateAfterDose(pen);
      await svc.evaluateNeedleAfterDose(pen);

      final low = gw.shownSpecs[InsulinCartridgeReminderService.notifIdFor('P1')]!;
      final needle =
          gw.shownSpecs[InsulinCartridgeReminderService.notifIdForNeedle('P1')]!;
      expect(bezTlacitek(low), isTrue);
      expect(bezTlacitek(needle), isTrue);
      // Beze změny proti dřívějšku: náplň = high + vibrace, jehla = default
      // bez vibrací, stejné kanály.
      final lowAndroid = low.toDetails().android!;
      expect(lowAndroid.channelId, InsulinCartridgeReminderService.channelId);
      expect(lowAndroid.importance, Importance.high);
      expect(lowAndroid.priority, Priority.high);
      expect(lowAndroid.enableVibration, isTrue);
      final needleAndroid = needle.toDetails().android!;
      expect(
        needleAndroid.channelId,
        InsulinCartridgeReminderService.needleChannelId,
      );
      expect(needleAndroid.importance, Importance.defaultImportance);
      expect(needleAndroid.enableVibration, isFalse);
      // Klepnutí ⇒ obrazovka per.
      expect(
        NotificationCenter.tapTargetFor(low.payload),
        NotifTapTarget.peroNaplin,
      );
      expect(
        NotificationCenter.tapTargetFor(needle.payload),
        NotifTapTarget.peroJehla,
      );
      expect(NotificationCenter.penIdFromPayload(low.payload), 'P1');
    });

    test('položka fronty ze STARÉHO buildu (s tlačítky) se přenasadí bez nich',
        () async {
      final prefs = await SharedPreferences.getInstance();
      final fireAt = DateTime(2026, 9, 27, 19);
      await prefs.setString(
        ScheduledNotificationQueue.kQueueKey,
        jsonEncode(<Map<String, Object>>[
          <String, Object>{
            'id': 4123,
            'fireAt': fireAt.millisecondsSinceEpoch,
            'title': '🛢 Dochází Fiasp',
            'body': 'Zbývá vám jen 10 U.',
            'channelId': 'insulin_low',
            'channelName': 'Docházející inzulín',
            'histId': 'h1',
            'payload': '{"kind":"insulin_low","penId":"P1"}',
            'actions': <Map<String, Object>>[
              <String, Object>{
                'id': 'cartridge_changed',
                'title': 'Vyměnil jsem náplň',
                'opensUi': false,
              },
            ],
          },
        ]),
      );
      // Starý budík „visí" v OS a marker sedí — dřív by se nechal být.
      await ExactAlarmScheduler.setArmed(prefs, 4123, fireAt);
      final gw = _FakeGateway()..scheduled[4123] = fireAt;

      final n = await ScheduledNotificationQueue.reconcileAlarms(
        prefs,
        gateway: gw,
        now: DateTime(2026, 9, 26, 12),
      );

      expect(n, 1, reason: 'budík s tlačítky se musí přenasadit');
      expect(bezTlacitek(gw.scheduledSpecs[4123]!), isTrue);
      expect(queue(prefs).single.containsKey('actions'), isFalse);
    });

    test('zdroják: nikde v lib/ už není AndroidNotificationAction', () {
      final hits = <String>[];
      for (final f in Directory('lib').listSync(recursive: true)) {
        if (f is! File || !f.path.endsWith('.dart')) continue;
        if (f.readAsStringSync().contains('AndroidNotificationAction(')) {
          hits.add(f.path);
        }
      }
      expect(hits, isEmpty, reason: 'K3-4: odstranit VŠECHNA tlačítka');
    });

    test('NotificationSpec.toDetails: kanál / důležitost / vibrace / rozbalitelný '
        'text beze změny (alarmová cesta přes budík se nemění)', () {
      const spec = NotificationSpec(
        title: 'T',
        body: 'B',
        channelId: 'x',
        channelName: 'X',
        importance: 'max',
      );
      final a = spec.toDetails().android!;
      expect(a.importance, Importance.max);
      expect(a.priority, Priority.max);
      expect(a.enableVibration, isTrue);
      expect(a.styleInformation, isA<BigTextStyleInformation>());
      expect(a.actions, isNull);
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // NEW19 / M17 — starý příznak „Uložit dávku" ⇒ ŽÁDNÁ dávka
  // Modelová situace: klik „Uložit dávku" v 8:00 (10 U pomalého), appka se
  // otevře v 10:15 ⇒ dřív se vložilo 10 U „v 10:15" (čas „teď", AKTUÁLNÍ
  // nastavení) ⇒ špatné IOB k obědu.
  // ─────────────────────────────────────────────────────────────────────────
  group('⭐ NEW19 / M17 — starý příznak insulin_dose_pending_save', () {
    test('po startu se ŽÁDNÁ dávka nevloží, příznak zmizí a uživatel dostane '
        'informaci (DK11)', () async {
      final dao = _FakeDoseDao();
      GetIt.instance
        ..registerSingleton<InsulinDoseDao>(dao)
        ..registerSingleton<AccountScope>(AccountScope());
      SharedPreferences.setMockInitialValues(<String, Object>{
        InsulinDoseReminderService.kPendingSave: true,
        InsulinDoseReminderService.kAfter: 'auto',
        InsulinDoseReminderService.kUnits: 10.0,
        InsulinDoseReminderService.kType: 'long',
      });
      final gw = _FakeGateway();
      final svc = InsulinDoseReminderService(gateway: gw);

      final openNfc = await svc.checkPendingOnStartup();

      expect(dao.inserts, 0, reason: 'K3-4/Q2c: nikdy tichá dávka z notifikace');
      expect(openNfc, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.get(InsulinDoseReminderService.kPendingSave), isNull);
      final info = gw.shownSpecs[InsulinDoseReminderService.notSavedInfoNotifId];
      expect(info, isNotNull, reason: 'DK11: nic nezmizí potichu');
      expect(info!.title, contains('NEULOŽILA'));
      expect(bezTlacitek(info), isTrue);
      expect(
        NotificationCenter.tapTargetFor(info.payload),
        NotifTapTarget.zapisDavky,
      );
    });

    test('ani v režimu NFC se neotevírá sken sám od sebe; staré „Odložit" '
        '⇒ připomínka o hodinu později (navíc, nic se neztiší)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        InsulinDoseReminderService.kPendingSave: true,
        InsulinDoseReminderService.kPendingSnooze: true,
        InsulinDoseReminderService.kAfter: 'nfc',
      });
      final prefs = await SharedPreferences.getInstance();
      final gw = _FakeGateway();
      final now = DateTime(2026, 9, 26, 10, 15);

      final bylo = await InsulinDoseReminderService.uklidStarychPriznaku(
        prefs,
        gateway: gw,
        now: now,
      );

      expect(bylo, isTrue);
      expect(prefs.get(InsulinDoseReminderService.kPendingSave), isNull);
      expect(prefs.get(InsulinDoseReminderService.kPendingSnooze), isNull);
      expect(
        prefs.getInt(InsulinDoseReminderService.kSnoozeUntilMs),
        now.add(const Duration(hours: 1)).millisecondsSinceEpoch,
      );
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // Klepnutí ⇒ příslušné místo; staré tlačítko = jen klepnutí
  // ─────────────────────────────────────────────────────────────────────────
  group('klepnutí na notifikaci ⇒ příslušné místo v appce', () {
    test('cíle podle druhu notifikace', () {
      String p(Map<String, Object> m) => jsonEncode(m);
      expect(
        NotificationCenter.tapTargetFor(p({'kind': 'insulin_dose'})),
        NotifTapTarget.zapisDavky,
      );
      expect(
        NotificationCenter.tapTargetFor(
          p({'kind': 'insulin_dose'}),
          doseAfter: 'nfc',
        ),
        NotifTapTarget.nfcSken,
      );
      expect(
        NotificationCenter.tapTargetFor(p({'kind': 'insulin_low', 'penId': 'A'})),
        NotifTapTarget.peroNaplin,
      );
      expect(
        NotificationCenter.tapTargetFor(
          p({'kind': 'insulin_needle', 'penId': 'A'}),
        ),
        NotifTapTarget.peroJehla,
      );
      // Alarmy / po jídle: beze změny (dialog s textem). Pizza od V4-20
      // (O105 → B) vede na zápis dávky — hlídá v4_20_rozhodnuti_2026_09_26_test.
      expect(NotificationCenter.tapTargetFor(p({'kind': 'post_meal'})), isNull);
      expect(NotificationCenter.tapTargetFor(p({'kind': 'rescue_prompt'})), isNull);
      expect(NotificationCenter.tapTargetFor(null), isNull);
      expect(NotificationCenter.tapTargetFor('nejson'), isNull);
    });

    test('klíč režimu dávky je týž jako v připomínce', () {
      expect(
        NotificationCenter.kDoseAfterPrefKey,
        InsulinDoseReminderService.kAfter,
      );
    });

    test('staré tlačítko „Uložit dávku" ⇒ ŽÁDNÝ pending příznak, jen klepnutí '
        '⇒ zápis dávky', () async {
      final payload = NotificationCenter.payloadFor(
        'h-1',
        base: <String, dynamic>{'kind': 'insulin_dose'},
      );
      await NotificationCenter.record(
        id: 'h-1',
        type: 'insulin_dose_reminder',
        title: '💉 Čas na dávku inzulínu',
        body: 'Aplikuj 10 U (pomalý inzulín).',
        payload: payload,
      );

      await handleNotificationTap(payload, actionId: 'dose_save');

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.get(InsulinDoseReminderService.kPendingSave), isNull);
      final tap = await NotificationCenter.consumePendingTap();
      expect(tap?.target, NotifTapTarget.zapisDavky);
      expect(tap?.entry?.id, 'h-1');
      expect(await NotificationCenter.consumePendingTap(), isNull,
          reason: 'klepnutí se spotřebuje jen jednou',);
    });

    test('staré „Vyměnil jsem náplň" ⇒ nic se nevymění, jen obrazovka per',
        () async {
      final payload = jsonEncode(<String, Object>{
        'kind': 'insulin_low',
        'penId': 'P1',
      });

      await handleNotificationTap(payload, actionId: 'cartridge_changed');

      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getKeys().where((k) => k.contains('pending_action')),
        isEmpty,
      );
      final tap = await NotificationCenter.consumePendingTap();
      expect(tap?.target, NotifTapTarget.peroNaplin);
      expect(tap?.penId, 'P1');
    });

    test('alarm glykémie: klepnutí dál ukáže plný text (beze změny)', () async {
      final payload = NotificationCenter.payloadFor(
        'h-alarm',
        base: <String, dynamic>{'kind': 'cgm_alarm_low'},
      );
      await NotificationCenter.record(
        id: 'h-alarm',
        type: 'cgm_alarm_low',
        title: '🔴 3,1',
        body: 'Nízká glykémie',
        payload: payload,
      );
      await handleNotificationTap(payload);
      final tap = await NotificationCenter.consumePendingTap();
      expect(tap?.target, isNull);
      expect(tap?.entry?.title, '🔴 3,1');
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // NEW19 — staré příznaky náplně / jehly
  // ─────────────────────────────────────────────────────────────────────────
  test('⭐ NEW19: starý „Vyměnil jsem náplň" se NEPROVEDE (náplň se nenuluje), '
      'uživatel dostane informaci; staré „Odložit" jehly se zahodí', () async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      '${InsulinCartridgeReminderService.legacyLowActionPrefix}P1': 'changed',
      '${InsulinCartridgeReminderService.legacyNeedleActionPrefix}P1':
          'snooze_tomorrow',
    });
    final settings = createMockUserSettingsService();
    when(() => settings.getPenConfigs()).thenAnswer(
      (_) async => const <PenConfig>[
        PenConfig(penId: 'P1', name: 'Fiasp', insulinType: 'rapid'),
      ],
    );
    final cartridge = _MockCartridge();
    final gw = _FakeGateway();
    final svc = InsulinCartridgeReminderService(
      settings: settings,
      cartridge: cartridge,
      gateway: gw,
    );

    await svc.checkPendingOnStartup();

    verifyNever(() => cartridge.changeCartridge(any()));
    verifyNever(() => cartridge.changeNeedle(any()));
    final prefs = await SharedPreferences.getInstance();
    expect(
      prefs.getKeys().where((k) => k.contains('pending_action')),
      isEmpty,
    );
    expect(prefs.getInt('insulin_needle_snooze_P1'), isNull);
    // V4-OPRAVY (revize V4, nález 7): informace má VLASTNÍ ID (dřív
    // `notifIdFor('P1')` = „Dochází…", které ji hned přepsalo).
    final info =
        gw.shownSpecs[InsulinCartridgeReminderService.infoNaplnNotifId];
    expect(info?.title, contains('NEZAPSALA'));
    expect(NotificationCenter.tapTargetFor(info?.payload),
        NotifTapTarget.peroNaplin,);
  });

  // ─────────────────────────────────────────────────────────────────────────
  // M22 — změna dávky série 6 → 7,5 ⇒ všech 7 výskytů „7,5 U"
  // ─────────────────────────────────────────────────────────────────────────
  group('⭐ M22 — obsah série budíků', () {
    Future<SharedPreferences> arm6(_FakeGateway gw) async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(InsulinDoseReminderService.kEnabled, true);
      await prefs.setInt(InsulinDoseReminderService.kHour, 8);
      await prefs.setInt(InsulinDoseReminderService.kMinute, 0);
      await prefs.setDouble(InsulinDoseReminderService.kUnits, 6);
      await prefs.setString(InsulinDoseReminderService.kType, 'long');
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 9, 26, 6, 30),
      );
      return prefs;
    }

    test('6 U → 7,5 U rychlého: všech 7 budíků má nový text „7,5 U" '
        '(dnes 6 z nich zůstane „6 U" a primární ukáže „8 U")', () async {
      final gw = _FakeGateway();
      final prefs = await arm6(gw);
      // ⭐ B11 (2. 10. 2026): číslo je v titulku, text bez „Aplikuj".
      expect(gw.scheduledSpecs.values.first.title, contains('6 U pomalého'));

      await prefs.setDouble(InsulinDoseReminderService.kUnits, 7.5);
      await prefs.setString(InsulinDoseReminderService.kType, 'rapid');
      gw.scheduledSpecs.clear();
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 9, 26, 6, 31),
      );

      expect(gw.scheduledSpecs, hasLength(7));
      for (final spec in gw.scheduledSpecs.values) {
        // ⭐ B11 (2. 10. 2026): číslo v titulku, text bez příkazu.
        expect(spec.title, '💉 Připomínka: 7,5 U rychlého inzulinu');
        expect(spec.body, isNot(contains('Aplikuj')));
      }
    });

    test('beze změny ⇒ žádné plánování navíc (baterie)', () async {
      final gw = _FakeGateway();
      final prefs = await arm6(gw);
      final calls = gw.scheduleCalls;
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: DateTime(2026, 9, 26, 6, 40),
      );
      expect(gw.scheduleCalls, calls);
    });

    test('formát jednotek', () {
      expect(InsulinDoseReminderService.formatUnits(7.5), '7,5');
      expect(InsulinDoseReminderService.formatUnits(10), '10');
      expect(InsulinDoseReminderService.formatUnits(7.25), '7,25');
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // M49 — Q15 A: vypnutí pizza notifikací zruší i naplánovanou připomínku
  // Modelová situace: připomínka potvrzená na 21:30, ve 20:00 vypnu
  // „Pizza efekt připomínky" ⇒ ve 21:30 NIC (dnes přijde).
  // ─────────────────────────────────────────────────────────────────────────
  group('⭐ M49 — vypnutí pizza notifikací', () {
    final d = DateTime.now().add(const Duration(days: 1));
    final meal = DateTime(d.year, d.month, d.day, 20);
    final fire = DateTime(d.year, d.month, d.day, 21, 30);

    Future<(_FakeGateway, SharedPreferences)> naplanovat() async {
      final gw = _FakeGateway();
      PizzaEffectReminderService.gatewayOverride = gw;
      await PizzaEffectReminderService.scheduleForTest(
        dose: 4.0,
        delayMin: 90,
        mealTime: meal,
        now: meal.subtract(const Duration(hours: 1)),
        mealName: 'Pizza',
      );
      final prefs = await SharedPreferences.getInstance();
      expect(gw.scheduled[30], fire);
      return (gw, prefs);
    }

    test('vypnutí ve 20:00 ⇒ fronta i budík pryč, ve 21:30 nic, appka '
        'řekne „Zrušena i dnešní připomínka ve 21:30"', () async {
      final (gw, prefs) = await naplanovat();

      await prefs.setBool('pizza_effect_notifications', false);
      final zrusena = await PizzaEffectReminderService.onNotificationsDisabled();

      expect(zrusena, fire);
      expect(gw.scheduled.containsKey(30), isFalse);
      expect(queue(prefs), isEmpty);

      final po = fire.add(const Duration(minutes: 1));
      await ScheduledNotificationQueue.drain(prefs, null, gateway: gw, now: po);
      await PizzaEffectReminderService.checkPendingOnStartup(now: po);
      expect(gw.shown, isEmpty);

      expect(
        PizzaEffectReminderService.textZrusenePripominky(
          fire,
          meal,
        ),
        'Zrušena i dnešní připomínka ve 21:30.',
      );
    });

    test('preference vypnutá jinudy (bez zrušení) ⇒ při doručení se znovu '
        'zkontroluje a nic nepřijde', () async {
      final (gw, prefs) = await naplanovat();
      await prefs.setBool('pizza_effect_notifications', false);

      // Návrat do popředí před termínem ⇒ budík se zruší, nepřenasadí.
      await ScheduledNotificationQueue.reconcileAlarms(
        prefs,
        gateway: gw,
        now: fire.subtract(const Duration(minutes: 30)),
      );
      expect(gw.scheduled.containsKey(30), isFalse);

      final po = fire.add(const Duration(minutes: 1));
      await ScheduledNotificationQueue.drain(prefs, null, gateway: gw, now: po);
      await PizzaEffectReminderService.checkPendingOnStartup(now: po);
      expect(gw.shown, isEmpty);
    });

    test('⭐ O4 (P8, D007): OS budík nese čas plánu a větu o opožděném '
        'doručení (po restartu telefonu ho Android pustí pozdě)', () async {
      final (gw, _) = await naplanovat();
      final body = gw.scheduledSpecs[30]!.body;
      // B8.3 (2. 10. 2026): „Obvyklá druhá dávka" místo „Doporučeno".
      expect(body, contains('Obvyklá druhá dávka: 4,0 U'),
          reason: 'D007: číslo zůstává',);
      expect(body, isNot(contains('Doporučeno')));
      expect(body, contains('Plán na'));
      expect(body, contains('21:30'));
      expect(body, contains('NEJDE o aktuální doporučení'));
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // M54 — reset náplně ruší i odložené upozornění ve frontě
  // ─────────────────────────────────────────────────────────────────────────
  test('⭐ M54: po výměně náplně odložené „Zbývá vám jen 10 U" NEPŘIJDE',
      () async {
    final gw = _FakeGateway(canSchedule: false);
    final id = InsulinCartridgeReminderService.notifIdFor('P1');
    final fireAt = DateTime(2026, 9, 26, 19);
    await ScheduledNotificationQueue.enqueue(
      id: id,
      fireAt: fireAt,
      title: '🛢 Dochází Fiasp',
      body: 'Zbývá vám jen 10 U.',
      channelId: InsulinCartridgeReminderService.channelId,
      channelName: InsulinCartridgeReminderService.channelName,
      gateway: gw,
    );
    final svc = InsulinCartridgeReminderService(
      settings: createMockUserSettingsService(),
      cartridge: _MockCartridge(),
      gateway: gw,
    );

    await svc.resetForPen('P1');

    final prefs = await SharedPreferences.getInstance();
    expect(queue(prefs).where((e) => e['id'] == id), isEmpty);
    await ScheduledNotificationQueue.drain(
      prefs,
      null,
      gateway: gw,
      now: fireAt.add(const Duration(minutes: 5)),
    );
    expect(gw.shown, isEmpty);
  });

  // ─────────────────────────────────────────────────────────────────────────
  // M63 — připomínka tlaku
  // Modelová situace: zapnuto 1. 9. 7:00, interval 14 dní, 8:00, žádné
  // měření. 23. 9. v 7:00 otevřu appku ⇒ připomínka 23. 9. v 8:00 (dnes
  // 7. 10. — kotva „teď" + 14 dní); 24. 9. v 7:00 znovu ⇒ 24. 9. 8:00.
  // ─────────────────────────────────────────────────────────────────────────
  group('⭐ M63 — připomínka tlaku', () {
    test('čistý výpočet termínu', () {
      DateTime next(DateTime now, {DateTime? last}) =>
          BpReminderService.nextFireAt(
            lastMeasurement: last,
            enabledAt: DateTime(2026, 9, 1, 7),
            now: now,
            intervalDays: 14,
            hour: 8,
            minute: 0,
          );
      expect(next(DateTime(2026, 9, 23, 7)), DateTime(2026, 9, 23, 8));
      expect(next(DateTime(2026, 9, 23, 9)), DateTime(2026, 9, 24, 8));
      expect(next(DateTime(2026, 9, 10, 7)), DateTime(2026, 9, 15, 8));
      expect(
        next(DateTime(2026, 9, 23, 7), last: DateTime(2026, 9, 20, 18)),
        DateTime(2026, 10, 4, 8),
      );
    });

    test('opakované otevírání appky termín neposouvá', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'bp_reminder_enabled': true,
        'bp_reminder_interval': 14,
        'bp_reminder_hour': 8,
        'bp_reminder_minute': 0,
        BpReminderService.kEnabledAtMs:
            DateTime(2026, 9, 1, 7).millisecondsSinceEpoch,
      });
      final gw = _FakeGateway();
      final svc = BpReminderService(
        gateway: gw,
        lastMeasurementLoader: () async => null,
      );

      await svc.checkAndReschedule(now: DateTime(2026, 9, 23, 7));
      expect(gw.scheduled[BpReminderService.notifId], DateTime(2026, 9, 23, 8));
      final calls = gw.scheduleCalls;
      await svc.checkAndReschedule(now: DateTime(2026, 9, 23, 7, 30));
      expect(gw.scheduleCalls, calls, reason: 'beze změny nic nepřeplánovat');

      // 23. 9. v 8:00 doručeno, měření pořád žádné ⇒ 24. 9. v 7:00 ⇒ 8:00.
      final prefs = await SharedPreferences.getInstance();
      await ScheduledNotificationQueue.drain(
        prefs,
        null,
        gateway: gw,
        now: DateTime(2026, 9, 23, 8, 5),
      );
      await svc.checkAndReschedule(now: DateTime(2026, 9, 24, 7));
      expect(gw.scheduled[BpReminderService.notifId], DateTime(2026, 9, 24, 8));
    });

    test('bez měření žádné „před 0 dny"', () {
      final t = BpReminderService.bodyFor(
        lastMeasurement: null,
        fireAt: DateTime(2026, 9, 23, 8),
      );
      expect(t, isNot(contains('0 dny')));
      expect(
        BpReminderService.bodyFor(
          lastMeasurement: DateTime(2026, 9, 9, 20),
          fireAt: DateTime(2026, 9, 23, 8),
        ),
        contains('14 dny'),
      );
    });
  });

  // ─────────────────────────────────────────────────────────────────────────
  // O45 (PREDAT V2a-6) — „Upravit zbývající" ⇒ dluh odečtu vynulovat
  // Modelová situace: dluh 8 U, ruční oprava na 120 U, sken bez nových dávek
  // ⇒ dnes 112 U, po opravě 120 U.
  // ─────────────────────────────────────────────────────────────────────────
  testWidgets('⭐ O45: „Upravit zbývající" ⇒ po Uložit se vynuluje dluh',
      (tester) async {
    const pen = PenConfig(
      penId: 'P1',
      name: 'Fiasp',
      insulinType: 'rapid',
      trackingEnabled: true,
      cartridgeFullU: 300,
      cartridgeRemainingU: 100,
    );
    final draft = PenCartridgeEditState(pen);
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: PenCartridgeSection(
              penId: 'P1',
              insulinType: 'rapid',
              state: draft,
              onChanged: () {},
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Upravit zbývající'));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.descendant(
        of: find.byType(AlertDialog),
        matching: find.byType(TextField),
      ),
      '120',
    );
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();

    expect(draft.remainingU, 120);
    expect(draft.replacedInDraft, isFalse, reason: 'není to výměna náplně');
    expect(draft.nulovatDluhPoUlozeni, isTrue);

    final vynulovano = <String>[];
    final ok = await commitPenEdit(
      updatedPen: pen,
      cartridgeReplaced: draft.nulovatDluhPoUlozeni,
      savePen: (_) async {},
      onCartridgeReplaced: (id) async {
        vynulovano.add(id);
        return true;
      },
    );
    expect(ok, isTrue);
    expect(vynulovano, <String>['P1']);

    await tester.pumpWidget(const SizedBox.shrink());
  });
}

// ───────────────────────────────────────────────────────────────────────────

class _MockCartridge extends Mock implements InsulinCartridgeService {}

/// Počítá vložené dávky — nic víc test nepotřebuje.
class _FakeDoseDao extends Mock implements InsulinDoseDao {
  int inserts = 0;

  @override
  Future<int> insertDose(InsulinDosesTableCompanion entry) async {
    inserts++;
    return inserts;
  }
}

/// Podvrh brány (plugin má privátní konstruktor).
class _FakeGateway implements NotificationGateway {
  _FakeGateway({this.canSchedule = true});

  final bool canSchedule;

  final List<int> shown = <int>[];
  final Map<int, NotificationSpec> shownSpecs = <int, NotificationSpec>{};
  final Map<int, DateTime> scheduled = <int, DateTime>{};
  final Map<int, NotificationSpec> scheduledSpecs = <int, NotificationSpec>{};
  int scheduleCalls = 0;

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
    scheduleCalls++;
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
