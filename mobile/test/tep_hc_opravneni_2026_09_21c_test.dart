/// ════════════════════════════════════════════════════════════════════════
/// 🩺 „`hc_permissions_granted` v provozním tepu" (B2-a, 21. 9. 2026, dávka c)
///
/// PROČ TENHLE TEST EXISTUJE
/// Dohled do dneška ⛔ nevěděl, jestli má appka oprávnění k Health Connectu.
/// Když ho uživatel odebral, data přestala chodit a dohled to řekl až po
/// prahu čerstvosti — bez příčiny. Backend pole přijímá od 1.24.0 (migrace
/// 0085, nasazeno 21. 9.); do té doby by ho `extra="forbid"` shodil na 422,
/// proto šel mobil jako POSLEDNÍ krok.
///
/// ⭐⭐ TŘI STAVY: `true` / `false` / `null` = ❔ nevíme. ⛔ `null` NENÍ
/// `false` — reporter klíč s `null` vůbec nepošle a dohled ukáže ❔.
/// Oprávnění HC se ⛔ nedá číst z background isolátu (kanál tam není) ⇒
/// zjišťuje ho HLAVNÍ isolát a ukládá do mostu v SharedPreferences, tep čte
/// jen ten klíč — stejný vzor jako u Nerušit a runtime oprávnění.
///
/// CO SE HLÍDÁ
///   1. `buildPayload` pošle `hc_permissions_granted` jen pro `true`/`false`;
///      pro `null` klíč CHYBÍ (⛔ nikdy `false`).
///   2. Pole je v `fingerprint` — jinak by se změna projevila až za 30 min
///      místo změnovou cestou (≤ 5 min).
///   3. Mapování `HealthConnectPermissionStatus.heartbeatValue`: vše → `true`,
///      nic i ČÁST → `false`, ❔ → `null`.
///   4. `cacheRuntimePermissions` píše i HC klíč; `null` = chybějící klíč;
///      ⛔ nesahá na `mh_dnd_*`.
///   5. `cacheHealthConnectState` píše JEN HC klíč.
///   6. `HealthConnectService.checkPermissions()` most dorovná sám —
///      i ze `true` na `false` a ze `true` na „nevíme" (klíč smazán).
///   7. `refreshPermissionCacheForHeartbeat` (návrat do popředí) čte HC přes
///      nativní kanál; bez kanálu (= MissingPluginException) uloží ❔.
///   8. Snímek tepu v `background_cgm_service.dart` klíč skutečně ČTE
///      (zdrojový text — bez toho by pole existovalo na obou koncích a nikdo
///      by do něj nic nedal; přesně to se stalo `cgm_source_connected`).
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `put('hc_permissions_granted', s.hcPermissionsGranted ?? false)` → 1.
///   * `s.hcPermissionsGranted` vyhozeno z `fingerprint` → 2.
///   * `heartbeatValue => isGranted` (❔ jako `false`) → 3, 6.
///   * `cacheRuntimePermissions` bez `_put(prefHcPermissionsGranted)` → 4
///     (7 přežije — `checkPermissions()` most dorovná sám, viz bod 6).
///   * `checkPermissions()` bez zápisu mostu → 6.
///   * `hcPermissionsGranted: null` natvrdo ve snímku tepu → 8.
///
///     cd mobile && flutter test test/tep_hc_opravneni_2026_09_21c_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';

/// Náš nativní kanál pro Health Connect (`MainActivity.kt`).
const _hcKanal = MethodChannel('com.glucobite.mobile/health_connect');

/// Kanál pluginu `permission_handler` (platform interface 4.x).
const _permKanal = MethodChannel('flutter.baseflow.com/permissions/methods');

const _vsech6 = [
  'android.permission.health.READ_STEPS',
  'android.permission.health.READ_SLEEP',
  'android.permission.health.READ_HEART_RATE',
  'android.permission.health.READ_RESTING_HEART_RATE',
  'android.permission.health.READ_OXYGEN_SATURATION',
  'android.permission.health.READ_TOTAL_CALORIES_BURNED',
];

const _hcKlic = MonitorHeartbeatReporter.prefHcPermissionsGranted;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  Future<SharedPreferences> prefsWith(Map<String, Object> values) async {
    SharedPreferences.setMockInitialValues(values);
    return SharedPreferences.getInstance();
  }

  /// `null` handler = kanál v tomhle isolate neexistuje (MissingPlugin).
  void mockHc(Future<Object?> Function(MethodCall call)? handler) {
    messenger.setMockMethodCallHandler(_hcKanal, handler);
  }

  /// HC odpoví daným seznamem udělených oprávnění.
  void hcUdeleno(List<String> udelene) => mockHc((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') return udelene;
        return null;
      });

  /// permission_handler: všechna tři runtime oprávnění udělena
  /// (`PermissionStatus.granted.index == 1`).
  void mockRuntimeVseUdeleno() {
    messenger.setMockMethodCallHandler(_permKanal, (call) async {
      if (call.method == 'checkPermissionStatus') return 1;
      return null;
    });
  }

  tearDown(() {
    mockHc(null);
    messenger.setMockMethodCallHandler(_permKanal, null);
  });

  // ─────────────────────────── 1 + 2: reporter ────────────────────────────

  group('buildPayload / fingerprint', () {
    Map<String, Object?> payload(bool? hc) => MonitorHeartbeatReporter
        .buildPayload(
      MonitorHeartbeatSnapshot(hcPermissionsGranted: hc),
      deviceId: 'itest',
      now: DateTime.utc(2026, 9, 21, 12),
    );

    test('`true` a `false` se pošlou pod klíčem, který zná backend (0085)',
        () {
      expect(payload(true)['hc_permissions_granted'], isTrue);
      expect(payload(false)['hc_permissions_granted'], isFalse);
    });

    test('⛔ `null` = ❔ nevíme ⇒ klíč v payloadu CHYBÍ, ⛔ není `false`', () {
      final p = payload(null);
      expect(p.containsKey('hc_permissions_granted'), isFalse,
          reason: 'dohled by z vymyšleného `false` udělal nález '
              '„appka nemá oprávnění k HC" — a to nemáme čím doložit',);
    });

    test('pole je v otisku: změna projde změnovou cestou (5 min), ne za 30',
        () {
      String otisk(bool? hc) => MonitorHeartbeatReporter.fingerprint(
            MonitorHeartbeatSnapshot(
              monitoringEnabled: true,
              hcPermissionsGranted: hc,
            ),
          );
      expect(otisk(true), isNot(equals(otisk(false))));
      // I přechod do „nevíme" je změna stavu — dohled má vidět ❔ hned.
      expect(otisk(true), isNot(equals(otisk(null))));
      expect(otisk(true), equals(otisk(true)), reason: 'stabilní stav = týž otisk');
    });
  });

  // ────────────────────────────── 3: mapování ─────────────────────────────

  group('HealthConnectPermissionStatus.heartbeatValue', () {
    test('všech šest uděleno → true', () {
      final s = HealthConnectPermissionStatus.fromAndroidPermissions(
          _vsech6.toSet(),);
      expect(s.isGranted, isTrue);
      expect(s.heartbeatValue, isTrue);
    });

    test('nic uděleno → false (doloženo systémem)', () {
      final s = HealthConnectPermissionStatus.fromAndroidPermissions(const {});
      expect(s.heartbeatValue, isFalse);
    });

    test('ČÁST uděleno → false: ten typ dat nechodí a dohled má znát příčinu',
        () {
      final s = HealthConnectPermissionStatus.fromAndroidPermissions(
          _vsech6.take(3).toSet(),);
      expect(s.isPartial, isTrue);
      expect(s.heartbeatValue, isFalse);
    });

    test('❔ nevíme → null, ⛔ ne false', () {
      final s = HealthConnectPermissionStatus.unknown('kanál neodpověděl');
      expect(s.heartbeatValue, isNull);
    });
  });

  // ─────────────────────────── 4 + 5: most v prefs ────────────────────────

  group('most v SharedPreferences', () {
    test('cacheRuntimePermissions píše HC klíč a ⛔ nesahá na Nerušit',
        () async {
      final prefs = await prefsWith(<String, Object>{
        MonitorHeartbeatReporter.prefPermDndPolicy: true,
        MonitorHeartbeatReporter.prefDndBypassActive: true,
      });

      await MonitorHeartbeatReporter.cacheRuntimePermissions(
        prefs,
        notifications: true,
        batteryUnrestricted: true,
        exactAlarms: true,
        hcPermissionsGranted: false,
      );

      expect(prefs.getBool(_hcKlic), isFalse);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermDndPolicy), isTrue);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive),
          isTrue,);
    });

    test('cacheRuntimePermissions: `null` SMAŽE starý stav (❔, ⛔ ne false)',
        () async {
      final prefs = await prefsWith(<String, Object>{_hcKlic: true});

      await MonitorHeartbeatReporter.cacheRuntimePermissions(
        prefs,
        notifications: true,
        batteryUnrestricted: true,
        exactAlarms: true,
        hcPermissionsGranted: null,
      );

      expect(prefs.containsKey(_hcKlic), isFalse,
          reason: '„nevím" nesmí nechat žít starou zelenou',);
    });

    test('cacheHealthConnectState píše JEN HC klíč', () async {
      final prefs = await prefsWith(<String, Object>{
        MonitorHeartbeatReporter.prefPermNotifications: true,
        MonitorHeartbeatReporter.prefPermDndPolicy: false,
      });

      await MonitorHeartbeatReporter.cacheHealthConnectState(
        prefs,
        granted: true,
      );
      expect(prefs.getBool(_hcKlic), isTrue);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermNotifications),
          isTrue,);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermDndPolicy),
          isFalse,);

      await MonitorHeartbeatReporter.cacheHealthConnectState(
        prefs,
        granted: null,
      );
      expect(prefs.containsKey(_hcKlic), isFalse);
    });
  });

  // ───────────────── 6: checkPermissions() most dorovná sám ───────────────

  group('HealthConnectService.checkPermissions() → most', () {
    test('vše uděleno → true v mostu', () async {
      final prefs = await prefsWith(<String, Object>{});
      hcUdeleno(_vsech6);

      final status = await HealthConnectService().checkPermissions();

      expect(status.isGranted, isTrue);
      await prefs.reload();
      expect(prefs.getBool(_hcKlic), isTrue);
    });

    test('odebrané oprávnění PŘEPÍŠE starou zelenou na false', () async {
      // Scénář ze zadání: uživatel oprávnění v Health Connectu odebral.
      final prefs = await prefsWith(<String, Object>{_hcKlic: true});
      hcUdeleno(_vsech6.take(2).toList());

      await HealthConnectService().checkPermissions();

      await prefs.reload();
      expect(prefs.getBool(_hcKlic), isFalse,
          reason: 'tep musí dohledu říct, PROČ data z HC nechodí',);
    });

    test('chyba dotazu → ❔: starý `true` se SMAŽE, ⛔ nezapíše se false',
        () async {
      final prefs = await prefsWith(<String, Object>{_hcKlic: true});
      mockHc((call) async {
        if (call.method == 'isAvailable') return true;
        throw PlatformException(code: 'HC_ERROR', message: 'boom');
      });

      final status = await HealthConnectService().checkPermissions();

      expect(status.isUnknown, isTrue);
      await prefs.reload();
      expect(prefs.containsKey(_hcKlic), isFalse,
          reason: 'chyba dotazu NENÍ odebrané oprávnění — a není ani '
              'důkaz, že stará zelená pořád platí',);
    });

    test('bez kanálu (background isolát) → ❔, nic nehodí', () async {
      final prefs = await prefsWith(<String, Object>{_hcKlic: false});
      // Žádný mock ⇒ MissingPluginException uvnitř služby.

      await expectLater(HealthConnectService().checkPermissions(), completes);

      await prefs.reload();
      expect(prefs.containsKey(_hcKlic), isFalse);
    });
  });

  // ──────────────── 7: návrat do popředí (refresh hook) ───────────────────

  group('refreshPermissionCacheForHeartbeat — hlavní isolát', () {
    test('přečte HC přes nativní kanál a uloží doložené `false`', () async {
      final prefs = await prefsWith(<String, Object>{_hcKlic: true});
      mockRuntimeVseUdeleno();
      hcUdeleno(const <String>[]);

      await BackgroundCgmService.refreshPermissionCacheForHeartbeat();

      await prefs.reload();
      expect(prefs.getBool(_hcKlic), isFalse);
      // Runtime oprávnění se zapsala taky — HC je nezdržel ani nezahodil.
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermNotifications),
          isTrue,);
    });

    test('vše uděleno → true', () async {
      final prefs = await prefsWith(<String, Object>{});
      mockRuntimeVseUdeleno();
      hcUdeleno(_vsech6);

      await BackgroundCgmService.refreshPermissionCacheForHeartbeat();

      await prefs.reload();
      expect(prefs.getBool(_hcKlic), isTrue);
    });

    test('bez HC kanálu → ❔ (klíč smazán), runtime oprávnění se zapíšou dál',
        () async {
      final prefs = await prefsWith(<String, Object>{_hcKlic: true});
      mockRuntimeVseUdeleno();
      // HC kanál bez mocku ⇒ MissingPluginException.

      await expectLater(
        BackgroundCgmService.refreshPermissionCacheForHeartbeat(),
        completes,
      );

      await prefs.reload();
      expect(prefs.containsKey(_hcKlic), isFalse,
          reason: 'co nejde zjistit, je null — ne stará hodnota, ne false',);
      expect(prefs.getBool(MonitorHeartbeatReporter.prefPermExactAlarms),
          isTrue,);
    });
  });

  // ───────────────── 8: snímek tepu klíč skutečně čte ─────────────────────

  group('napojení snímku tepu', () {
    test('_bgSendHeartbeat čte `prefHcPermissionsGranted` z mostu', () {
      // Zdrojový test: `_bgSendHeartbeat` je privátní a končí HTTP voláním,
      // které se v unit testu nedá sledovat bez tokenu. Hlídá se aspoň to,
      // že pole ve snímku NENÍ natvrdo `null` (přesně tak `cgm_source_connected`
      // do 16. 9. existovalo na obou koncích a nikdo do něj nic nedal).
      final zdroj = File('lib/core/services/background_cgm_service.dart')
          .readAsStringSync();
      final zacatek = zdroj.indexOf('final snapshot = MonitorHeartbeatSnapshot(');
      expect(zacatek, greaterThan(0));
      final konec = zdroj.indexOf('MonitorHeartbeatReporter.reportIfDue', zacatek);
      final telo = zdroj.substring(zacatek, konec);
      expect(
        telo.replaceAll(RegExp(r'\s+'), ' '),
        contains(
          'hcPermissionsGranted: cachedBool(MonitorHeartbeatReporter.prefHcPermissionsGranted)',
        ),
        reason: 'pole musí číst most, ne natvrdo null',
      );
    });
  });
}
