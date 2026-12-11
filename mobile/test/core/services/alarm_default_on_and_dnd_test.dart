import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/background_monitor_watchdog.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';

/// ════════════════════════════════════════════════════════════════════════
/// PRVNÍ TESTER: „PO INSTALACI NEJSOU ALARMY ZAPNUTÉ" (2026-08-31)
///
/// Dvě nezávislé díry, obě končí tichem v noci:
///
///  1. `bgcgm_enabled` bylo výchozí `false` a wizard službu nezapínal →
///     tester dojel onboarding a usnul s appkou, která hypo alarm vůbec
///     NEVYHODNOCUJE.
///  2. Žádný `bypassDnd` → i vyhodnocený alarm režim Nerušit umlčel.
///
/// Testy níž hlídají obojí — a hlavně hlídají, že oprava NEPŘEBIJE vůli
/// uživatele, který si monitoring vědomě vypnul.
/// ════════════════════════════════════════════════════════════════════════
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  Future<SharedPreferences> prefsWith(Map<String, Object> values) async {
    SharedPreferences.setMockInitialValues(values);
    SharedPreferences.resetStatic();
    return SharedPreferences.getInstance();
  }

  // ───────────────────────────────────────────────────────────────────────
  group('monitoring na pozadí — výchozí ZAPNUTO', () {
    test('čerstvá instalace: monitoring MÁ být zapnutý', () async {
      final prefs = await prefsWith(<String, Object>{});

      expect(
        BackgroundCgmService.hasEnabledDecision(prefs),
        isFalse,
        reason: 'nikdo o monitoringu ještě nerozhodl',
      );
      expect(
        BackgroundCgmService.isEnabledIn(prefs),
        isTrue,
        reason: 'nerozhodnutý uživatel musí skončit se zapnutými alarmy',
      );
      expect(
        BackgroundCgmService.shouldEnableByDefault(prefs, hasSession: true),
        isTrue,
      );
    });

    test(
        '⛔ uživatel monitoring VYPNUL → zapnuté se to nesmí vrátit '
        '(ani po restartu, ani po přihlášení)', () async {
      final prefs = await prefsWith(<String, Object>{'bgcgm_enabled': false});

      expect(BackgroundCgmService.hasEnabledDecision(prefs), isTrue);
      expect(BackgroundCgmService.isEnabledIn(prefs), isFalse);
      expect(BackgroundCgmService.isMonitoringOn(prefs), isFalse);
      expect(
        BackgroundCgmService.shouldEnableByDefault(prefs, hasSession: true),
        isFalse,
        reason: 'explicitní „ne" je rozhodnutí uživatele, ne chybějící údaj',
      );

      // A doopravdy: cesta, která zapíná, se klíče ani nedotkne.
      final changed = await BackgroundCgmService.enableByDefaultIfUndecided();
      expect(changed, isFalse);
      await prefs.reload();
      expect(prefs.getBool('bgcgm_enabled'), isFalse);
    });

    test('uživatel monitoring ZAPNUL → běží dál', () async {
      final prefs = await prefsWith(<String, Object>{'bgcgm_enabled': true});

      expect(BackgroundCgmService.isEnabledIn(prefs), isTrue);
      expect(BackgroundCgmService.isMonitoringOn(prefs), isTrue);
      expect(
        BackgroundCgmService.shouldEnableByDefault(prefs, hasSession: true),
        isFalse,
        reason: 'už je zapnuto — není co zapínat',
      );
    });

    test(
        'bez session se služba NEROZBĚHNE (jinak by na přihlašovací '
        'obrazovce hlásila chyby a spustila planý poplach pojistky)',
        () async {
      final prefs = await prefsWith(<String, Object>{});

      expect(
        BackgroundCgmService.shouldEnableByDefault(prefs, hasSession: false),
        isFalse,
      );

      // V testu není zabezpečené úložiště → token se nenačte → no-op.
      final changed = await BackgroundCgmService.enableByDefaultIfUndecided();
      expect(changed, isFalse);
      await prefs.reload();
      expect(
        prefs.containsKey('bgcgm_enabled'),
        isFalse,
        reason: 'nesmí se zapsat ŽÁDNÉ rozhodnutí — jen se to zkusí znovu '
            'po přihlášení',
      );
    });

    test(
        'runtime brány čtou SKUTEČNOST, ne přání — nerozhodnuto ⇒ vypnuto '
        '(jinak by službu nahodil boot receiver ještě před přihlášením)',
        () async {
      final prefs = await prefsWith(<String, Object>{});

      expect(BackgroundCgmService.isEnabledIn(prefs), isTrue); // přání
      expect(BackgroundCgmService.isMonitoringOn(prefs), isFalse); // skutečnost
    });

    test(
        'pojistka mrtvého muže se nenasadí, dokud monitoring reálně neběží '
        '(žádný planý poplach na čerstvé instalaci)', () async {
      final prefs = await prefsWith(<String, Object>{});
      final gw = _FakeGateway();

      await BackgroundCgmService.armWatchdogOnDelivery(
        prefs,
        <Map<String, dynamic>>[
          <String, dynamic>{'timestamp': '2026-08-31T02:15:00Z', 'value': 5.0},
        ],
        gateway: gw,
        now: DateTime(2026, 8, 31, 2, 15),
      );

      expect(gw.scheduleCalls, 0);
      expect(BackgroundMonitorWatchdog.armedFor(prefs), isNull);
    });

    test('zapnutý monitoring pojistku nasadí (regrese)', () async {
      final prefs = await prefsWith(<String, Object>{'bgcgm_enabled': true});
      final gw = _FakeGateway();

      await BackgroundCgmService.armWatchdogOnDelivery(
        prefs,
        <Map<String, dynamic>>[
          <String, dynamic>{'timestamp': '2026-08-31T02:15:00Z', 'value': 5.0},
        ],
        gateway: gw,
        now: DateTime(2026, 8, 31, 2, 15),
      );

      expect(gw.scheduleCalls, 1);
    });
  });

  // ───────────────────────────────────────────────────────────────────────
  group('hypo alarm × režim Nerušit', () {
    test('zapnuto + kanál prokazatelně bypassuje → použije se bypass kanál',
        () {
      expect(
        AlarmDndService.resolveLowChannelId(wanted: true, bypassReady: true),
        AlarmDndService.bypassLowChannelId,
      );
    });

    test(
        'zapnuto, ale kanál bypass NEMÁ → původní kanál '
        '(alarm se pořád zobrazí, jen Nerušit nepřebije)', () {
      expect(
        AlarmDndService.resolveLowChannelId(wanted: true, bypassReady: false),
        AlarmDndService.legacyLowChannelId,
      );
    });

    test('vypnuto → původní kanál, i když bypass kanál existuje', () {
      expect(
        AlarmDndService.resolveLowChannelId(wanted: false, bypassReady: true),
        AlarmDndService.legacyLowChannelId,
      );
    });

    test('výchozí stav přepínače je ZAPNUTO', () async {
      final prefs = await prefsWith(<String, Object>{});
      expect(AlarmDndService.wantsBypass(prefs), isTrue);
    });

    test('background isolate čte kanál z prefs; nesmysl ⇒ původní kanál',
        () async {
      expect(
        AlarmDndService.lowAlarmChannelId(
          await prefsWith(<String, Object>{
            'alarm_low_channel_id': AlarmDndService.bypassLowChannelId,
            'alarm_bypass_dnd': true,
          }),
        ),
        AlarmDndService.bypassLowChannelId,
      );

      expect(
        AlarmDndService.lowAlarmChannelId(
          await prefsWith(<String, Object>{
            'alarm_low_channel_id': AlarmDndService.bypassLowChannelId,
            'alarm_bypass_dnd': false,
          }),
        ),
        AlarmDndService.legacyLowChannelId,
        reason: 'přání uživatele má přednost před zbytkem v prefs',
      );

      expect(
        AlarmDndService.lowAlarmChannelId(
          await prefsWith(<String, Object>{'alarm_low_channel_id': 'nesmysl'}),
        ),
        AlarmDndService.legacyLowChannelId,
      );

      expect(
        AlarmDndService.lowAlarmChannelId(await prefsWith(<String, Object>{})),
        AlarmDndService.legacyLowChannelId,
      );
    });

    test(
        '⛔ Nerušit smí přebít VÝHRADNĚ hypoglykémie — nic jiného '
        '(připomínka dávky ve tři ráno je obtěžování)', () {
      expect(
        AlarmDndService.dndBypassChannels,
        <String>{AlarmDndService.bypassLowChannelId},
      );
      for (final id in <String>[
        'insulin_dose_reminder', // připomínka dávky
        'insulin_low', // docházející inzulín
        'appointment_reminder', // kontrola u lékaře
        'supply_low', // zásoby
        'pizza_effect_reminder',
        'cgm_alarm_high', // VYSOKÁ glykémie — v noci budit nemá
        'cgm_signal_lost',
        'hypo_prediction_alert', // predikce, ne fakt
        'proactive_gentle',
        AlarmDndService.legacyLowChannelId, // původní kanál bypass nikdy nemá
      ]) {
        expect(
          AlarmDndService.dndBypassChannels.contains(id),
          isFalse,
          reason: '$id nesmí přebíjet režim Nerušit',
        );
      }
    });

    test(
        '⛔ varování „hypo riziko" NESMÍ chodit na tichý kanál trvalé '
        'notifikace (2026-09-01)', () {
      // Do 9/2026 šlo skóre ≥ 70 na `cgm_foreground` — kanál TRVALÉ
      // notifikace služby, založený s `Importance.low`. Varování před
      // hypoglykémií se tedy nedalo SLYŠET ani při vypnutém Nerušit, a kdo
      // si tu otravnou trvalou notifikaci vypnul, umlčel si i tohle.
      expect(
        BackgroundCgmService.hypoRiskChannelId,
        isNot('cgm_foreground'),
        reason: 'tichý kanál trvalé notifikace = varování, které nikdo '
            'neuslyší',
      );
      // Kanál musí být jeden z těch, které se zakládají s `Importance.high`
      // a zvukem (viz `createNotificationChannel` v BackgroundCgmService).
      expect(BackgroundCgmService.hypoRiskChannelId, 'hypo_prediction_alert');
    });

    test(
        '⛔ ...ale hypo RIZIKO (predikce) taky nesmí přebíjet Nerušit — '
        'to smí jen NAMĚŘENÁ hypoglykémie', () {
      // Falešně pozitivní predikce budící přes Nerušit = uživatel odebere
      // systémové oprávnění → umlčí i skutečný alarm. Proto zůstává mimo.
      expect(
        AlarmDndService.dndBypassChannels
            .contains(BackgroundCgmService.hypoRiskChannelId),
        isFalse,
      );
      expect(
        AlarmDndService.isLowAlarmChannel(
          BackgroundCgmService.hypoRiskChannelId,
        ),
        isFalse,
        reason: 'predikce se nesmí tvářit jako naměřený hypo alarm '
            '(jinak by zdědila i Importance.max/CATEGORY_ALARM cestu)',
      );
    });

    test('kanál hypo alarmu se pozná pod OBĚMA ID (jinak by ztratil hlasitost)',
        () {
      expect(
        AlarmDndService.isLowAlarmChannel(AlarmDndService.legacyLowChannelId),
        isTrue,
      );
      expect(
        AlarmDndService.isLowAlarmChannel(AlarmDndService.bypassLowChannelId),
        isTrue,
      );
      expect(
        AlarmDndService.isLowAlarmChannel('insulin_dose_reminder'),
        isFalse,
      );
    });

    test('přepínač funguje OBĚMA směry', () async {
      await prefsWith(<String, Object>{});
      final platform = _FakeDndPlatform(granted: true);

      final on = await AlarmDndService.setEnabled(true, platform: platform);
      expect(on.active, isTrue);
      expect(on.lowChannelId, AlarmDndService.bypassLowChannelId);

      final off = await AlarmDndService.setEnabled(false, platform: platform);
      expect(off.active, isFalse);
      expect(off.lowChannelId, AlarmDndService.legacyLowChannelId);

      final again = await AlarmDndService.setEnabled(true, platform: platform);
      expect(again.lowChannelId, AlarmDndService.bypassLowChannelId);
    });

    test(
        '⛔ bez oprávnění se kanál NEZAKLÁDÁ (vzniklý bez bypassu už by ho '
        'nikdy nezískal — vlastnosti kanálu jsou neměnné)', () async {
      await prefsWith(<String, Object>{});
      final platform = _FakeDndPlatform(granted: false);

      final s = await AlarmDndService.refresh(platform: platform);

      expect(platform.created, isFalse);
      // ⭐ 2026-09-01: pořadí „nejdřív oprávnění, pak kanál" se od téhle změny
      // drží i v Dartu — zakládání se bez oprávnění ⛔ ani NEZKUSÍ. Nativní
      // strážce zůstává poslední instancí, ale onboarding wizard teď volá
      // `refresh()` z další cesty a nesmí být na jediné pojistce.
      expect(
        platform.ensureCalls,
        0,
        reason: 'ensureBypassChannel se bez oprávnění nesmí ani zavolat',
      );
      expect(s.policyGranted, isFalse);
      expect(s.channelReady, isFalse);
      expect(s.needsPermission, isTrue);
      expect(s.lowChannelId, AlarmDndService.legacyLowChannelId);
    });

    test('vypnutý přepínač kanál nezakládá vůbec', () async {
      await prefsWith(<String, Object>{'alarm_bypass_dnd': false});
      final platform = _FakeDndPlatform(granted: true);

      await AlarmDndService.refresh(platform: platform);

      expect(platform.ensureCalls, 0);
      expect(platform.created, isFalse);
    });

    test('výsledek se ukládá do prefs pro background isolate', () async {
      final prefs = await prefsWith(<String, Object>{});
      await AlarmDndService.refresh(platform: _FakeDndPlatform(granted: true));

      await prefs.reload();
      expect(
        prefs.getString('alarm_low_channel_id'),
        AlarmDndService.bypassLowChannelId,
      );
    });

    test('selhání nativní strany nesmí vyhodit výjimku ani ztratit alarm',
        () async {
      await prefsWith(<String, Object>{});
      final s = await AlarmDndService.refresh(platform: _ThrowingDndPlatform());

      expect(s.channelReady, isFalse);
      expect(
        s.lowChannelId,
        AlarmDndService.legacyLowChannelId,
        reason: 'fail-safe: alarm se pořád zobrazí na původním kanálu',
      );
    });
  });
}

/// Nativní strana bez Androidu: pamatuje si, jestli by kanál doopravdy vznikl.
class _FakeDndPlatform implements AlarmDndPlatform {
  _FakeDndPlatform({required this.granted});

  final bool granted;
  bool created = false;
  int ensureCalls = 0;

  @override
  Future<bool> isPolicyAccessGranted() async => granted;

  @override
  Future<bool> openPolicyAccessSettings() async => true;

  @override
  Future<bool> ensureBypassChannel() async {
    ensureCalls++;
    // Zrcadlí AlarmDndChannel.kt: bez oprávnění se kanál NEZAKLÁDÁ.
    if (granted) created = true;
    return created;
  }

  @override
  Future<bool> isBypassChannelReady() async => created;
}

class _ThrowingDndPlatform implements AlarmDndPlatform {
  @override
  Future<bool> isPolicyAccessGranted() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool> openPolicyAccessSettings() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool> ensureBypassChannel() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool> isBypassChannelReady() async =>
      throw StateError('nativní strana selhala (simulace)');
}

class _FakeGateway implements NotificationGateway {
  int scheduleCalls = 0;
  final Map<int, DateTime> scheduled = <int, DateTime>{};

  @override
  Future<void> show(int id, NotificationSpec spec) async {}

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    scheduleCalls++;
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
