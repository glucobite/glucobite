/// ════════════════════════════════════════════════════════════════════════
/// „CACHE OPRÁVNĚNÍ PRO TEP SE OBNOVOVALA JEN PŘI STARTU APPKY" (backlog,
/// balíček B2, 21. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// Provozní tep hlásí dohledu tři oprávnění, na kterých stojí doručení
/// hypo alarmu: notifikace, baterie bez omezení, přesné budíky. Background
/// isolát je zjistit neumí (plugin kanály), tak je čte z cache, kterou plní
/// HLAVNÍ isolát. Jenže `_cachePermissionsForHeartbeat` měla JEDINÉ volání —
/// `BackgroundCgmService.initialize()`, tedy start appky. Oprávnění se ale
/// mění v SYSTÉMOVÉM nastavení, vždycky mimo appku ⇒ tep hlásil hodnotu
/// z posledního startu, klidně dny starou. Falešný poplach je nepříjemný;
/// falešná zelená (oprávnění odebráno, dohled to neví) je nebezpečná.
///
/// Oprava: `refreshPermissionCacheForHeartbeat()` volaná při návratu appky
/// do popředí (`MainScaffold.didChangeAppLifecycleState`), která píše JEN ta
/// tři runtime oprávnění přes `cacheRuntimePermissions` — ⛔ Nerušit
/// nechává na `AlarmDndService.refresh()`, protože ten most dorovnává sám.
///
/// CO SE HLÍDÁ
///   1. `cacheRuntimePermissions` zapíše tři klíče a ⛔ NESAHÁ na `mh_dnd_*`.
///   2. `null` („nevím") se ukládá jako CHYBĚJÍCÍ klíč, ne jako `false`.
///   3. `refreshPermissionCacheForHeartbeat` skutečně čte plugin
///      (mock kanálu `permission_handler`) a výsledek uloží — vč. `false`.
///   4. Bez pluginu (MissingPluginException) nic nehodí a klíče smaže
///      („nevím"), místo aby nechal starý stav nebo vymyslel `false`.
///   5. Návrat do popředí je na to napojený (zdrojový text `main_scaffold`).
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `cacheRuntimePermissions` píše i `prefPermDndPolicy: null` → test 1.
///   * `_put` s `null` zapíše `false` → test 2.
///   * `refreshPermissionCacheForHeartbeat` nevolá probe (vždy `null`) → test 3.
///   * z `main_scaffold.dart` smazané volání → test 5.
///
///     cd mobile && flutter test test/tep_opravneni_resume_2026_09_21_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';

/// Kanál pluginu `permission_handler` (platform interface 4.x).
const _kanal = MethodChannel('flutter.baseflow.com/permissions/methods');

/// Hodnoty `Permission.value` z `permission_handler_platform_interface`.
const _permNotification = 17;
const _permBattery = 16;
const _permExactAlarm = 34;

/// `PermissionStatus.index`: 0 = denied, 1 = granted.
const _denied = 0;
const _granted = 1;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<SharedPreferences> prefsWith(Map<String, Object> values) async {
    SharedPreferences.setMockInitialValues(values);
    SharedPreferences.resetStatic();
    return SharedPreferences.getInstance();
  }

  void mockPermissions(Map<int, int> odpovedi) {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_kanal, (call) async {
      if (call.method == 'checkPermissionStatus') {
        final perm = call.arguments as int;
        if (!odpovedi.containsKey(perm)) {
          throw PlatformException(code: 'unknown', message: 'perm $perm');
        }
        return odpovedi[perm];
      }
      return null;
    });
  }

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_kanal, null);
  });

  group('cacheRuntimePermissions — úzký zápis mostu', () {
    test('zapíše tři runtime klíče a ⛔ NESAHÁ na stav Nerušit', () async {
      final prefs = await prefsWith(<String, Object>{
        // Stav Nerušit, který tam uložil `AlarmDndService.refresh()`.
        MonitorHeartbeatReporter.prefPermDndPolicy: true,
        MonitorHeartbeatReporter.prefDndBypassActive: true,
        // Starý stav ze startu appky — má se přepsat.
        MonitorHeartbeatReporter.prefPermNotifications: true,
      });

      await MonitorHeartbeatReporter.cacheRuntimePermissions(
        prefs,
        notifications: false,
        batteryUnrestricted: true,
        exactAlarms: false,
        // B2-a (21. 9. odpoledne): čtvrtý klíč mostu; jeho vlastní testy
        // jsou v `tep_hc_opravneni_2026_09_21c_test.dart`.
        hcPermissionsGranted: null,
      );

      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermNotifications),
          isFalse,);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermBattery), isTrue);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermExactAlarms),
          isFalse,);
      // ⛔ Tohle je ten důležitý řádek: kdyby se použil široký
      // `cachePermissions` s `null` pro DND, smazal by platný stav Nerušit.
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermDndPolicy), isTrue,
          reason: 'Nerušit patří AlarmDndService.refresh(), ne resume hooku',);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive),
          isTrue,);
      expect(prefs.getInt(MonitorHeartbeatReporter.prefPermCachedAtMs),
          isNotNull,);
    });

    test('`null` („nevím") = CHYBĚJÍCÍ klíč, ⛔ ne `false`', () async {
      final prefs = await prefsWith(<String, Object>{
        MonitorHeartbeatReporter.prefPermExactAlarms: true,
      });

      await MonitorHeartbeatReporter.cacheRuntimePermissions(
        prefs,
        notifications: null,
        batteryUnrestricted: null,
        exactAlarms: null,
        hcPermissionsGranted: null,
      );

      expect(prefs.containsKey(MonitorHeartbeatReporter.prefPermNotifications),
          isFalse,);
      expect(prefs.containsKey(MonitorHeartbeatReporter.prefPermBattery),
          isFalse,);
      // Starý `true` se smazal — „nevím" nesmí nechat žít starou zelenou.
      expect(prefs.containsKey(MonitorHeartbeatReporter.prefPermExactAlarms),
          isFalse,);
    });
  });

  group('refreshPermissionCacheForHeartbeat — hlavní isolát', () {
    test('přečte plugin a uloží skutečný stav (vč. doloženého `false`)',
        () async {
      final prefs = await prefsWith(<String, Object>{
        MonitorHeartbeatReporter.prefPermDndPolicy: true,
        MonitorHeartbeatReporter.prefDndBypassActive: false,
      });
      mockPermissions({
        _permNotification: _granted,
        _permBattery: _denied,
        _permExactAlarm: _granted,
      });

      await BackgroundCgmService.refreshPermissionCacheForHeartbeat();
      await prefs.reload();

      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermNotifications),
          isTrue,);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermBattery), isFalse,
          reason: 'odebraná optimalizace baterie je DOLOŽENÝ nález, má se poslat',);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermExactAlarms),
          isTrue,);
      // Nerušit zůstal, jak ho nechal AlarmDndService.
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermDndPolicy), isTrue);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive),
          isFalse,);
    });

    test('odebrané oprávnění po návratu do popředí PŘEPÍŠE starou zelenou',
        () async {
      // Scénář z backlogu: při startu appky bylo všechno uděleno, pak
      // uživatel v systému notifikace vypnul a vrátil se do appky.
      final prefs = await prefsWith(<String, Object>{
        MonitorHeartbeatReporter.prefPermNotifications: true,
        MonitorHeartbeatReporter.prefPermBattery: true,
        MonitorHeartbeatReporter.prefPermExactAlarms: true,
      });
      mockPermissions({
        _permNotification: _denied,
        _permBattery: _granted,
        _permExactAlarm: _granted,
      });

      await BackgroundCgmService.refreshPermissionCacheForHeartbeat();
      await prefs.reload();

      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermNotifications),
          isFalse, reason: 'tep musí serveru říct, že alarm nemá jak doručit',);
    });

    test('bez pluginu nic nehodí a uloží „nevím" (chybějící klíč)', () async {
      final prefs = await prefsWith(<String, Object>{
        MonitorHeartbeatReporter.prefPermNotifications: true,
      });
      // Žádný mock kanálu ⇒ MissingPluginException uvnitř probe.

      await expectLater(
        BackgroundCgmService.refreshPermissionCacheForHeartbeat(),
        completes,
      );
      await prefs.reload();

      expect(prefs.containsKey(MonitorHeartbeatReporter.prefPermNotifications),
          isFalse, reason: 'co nejde zjistit, je null — ne stará hodnota, ne false',);
      expect(prefs.containsKey(MonitorHeartbeatReporter.prefPermBattery),
          isFalse,);
      expect(prefs.containsKey(MonitorHeartbeatReporter.prefPermExactAlarms),
          isFalse,);
    });
  });

  group('napojení na návrat do popředí', () {
    test('MainScaffold volá refresh při `resumed`', () {
      // Zdrojový test: MainScaffold potřebuje StatefulNavigationShell z
      // go_routeru, což se v unit testu skládá špatně. Hlídá se aspoň to,
      // že volání je v `didChangeAppLifecycleState` — tam, kde se řeší
      // `resumed` — a ne někde, kde by neproběhlo.
      final zdroj = File('lib/presentation/widgets/main_scaffold.dart')
          .readAsStringSync();
      final zacatek = zdroj.indexOf('void didChangeAppLifecycleState(');
      expect(zacatek, greaterThan(0));
      final konec = zdroj.indexOf('Future<void> _showPendingNotification', zacatek);
      final telo = zdroj.substring(zacatek, konec);
      expect(telo, contains('AppLifecycleState.resumed'));
      expect(
        telo,
        contains('BackgroundCgmService.refreshPermissionCacheForHeartbeat()'),
        reason: 'bez tohohle se cache oprávnění obnoví zase jen při startu appky',
      );
    });
  });
}
