/// ════════════════════════════════════════════════════════════════════════
/// T2-A (T1-05 / O2 A / O2b A / O3 A, 30. 9. 2026) — rozvržení přehledu.
///
/// Dnes spadne: `DashboardLayout`, `DashboardLayoutStore`,
/// `GarminMetricKeys` ani klíče v úklidu přepnutí účtu neexistují
/// (dashboard měl natvrdo `ListView(children: [...])`).
///
/// MUTACE, které test chytí:
///   • `defaultOrder` jinak než dnešní pořadí ⇒ test 1,
///   • `canHide` pustí pevnou kartu ⇒ test 2,
///   • `fromJson` zahodí chybějící známé ID ⇒ test 3,
///   • `renderOf` u skryté karty s varováním vrátí `none` ⇒ test 5,
///   • úklid přepnutí účtu vynechá `dashboard_layout_v1` / `pen_unknown_doses`
///     nebo smaže akcent ⇒ skupina „přepnutí účtu".
///
///     cd mobile && flutter test test/core/services/t2a_prehled_rozvrzeni_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/dashboard_layout_store.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/pen_unknown_dose_store.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/theme/accent_store.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';

/// Úložiště v paměti (restart = nový `DashboardLayoutStore` nad týmž).
class PametovyBackend implements DashboardLayoutBackend {
  String? layout;
  String? slots;
  int zapisu = 0;

  @override
  Future<String?> readLayout() async => layout;

  @override
  Future<void> writeLayout(String value) async {
    layout = value;
    zapisu++;
  }

  @override
  Future<String?> readGarminSlots() async => slots;

  @override
  Future<void> writeGarminSlots(String value) async {
    slots = value;
    zapisu++;
  }
}

class _TrezorVPameti implements FlutterSecureStorage {
  final Map<String, String> data = {};

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      data[key];

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    data.remove(key);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _Brana implements NotificationGateway {
  @override
  Future<void> cancel(int id) async {}

  @override
  Future<void> show(int id, NotificationSpec spec) async {}

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async =>
      false;

  @override
  Future<Set<int>?> pendingAlarmIds() async => <int>{};

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('DashboardLayout — výchozí stav a pravidla O2 A', () {
    test('1) ⭐ výchozí pořadí = DNEŠNÍ pořadí karet, nic skryté', () {
      // Pořadí `dashboard_page.dart` před T2-A (bez pevných karet):
      // IOB → náplň → senzor → zásoby → Garmin → Oura → ranní zátěž →
      // TIR → kontrola u lékaře → poslední záznamy.
      expect(DashboardLayout.defaults.order, <String>[
        'iob',
        'cartridge',
        'sensor',
        'supplies',
        'garmin',
        'oura',
        'morning_strain',
        'tir',
        'appointment',
        'recent',
      ]);
      expect(DashboardLayout.defaults.hidden, isEmpty);
      expect(DashboardLayout.defaults.isDefault, isTrue);
      for (final id in DashboardLayout.defaults.order) {
        expect(
          DashboardLayout.defaults.renderOf(id),
          DashboardCardRender.normal,
        );
      }
      // Nic uloženo / nečitelné ⇒ výchozí.
      expect(DashboardLayout.decode(null), DashboardLayout.defaults);
      expect(DashboardLayout.decode('{rozbite'), DashboardLayout.defaults);
      expect(DashboardLayout.decode('[1,2]'), DashboardLayout.defaults);
    });

    test('2) ⛔ pevné karty (glykémie, hypo, pruh, nemoc) nejdou skrýt', () {
      expect(DashboardCardIds.fixedTop, <String>[
        'cgm',
        'app_not_running',
        'rescue',
        'sick_day',
      ]);
      for (final id in DashboardCardIds.fixedTop) {
        expect(DashboardLayout.canHide(id), isFalse, reason: id);
        final l = DashboardLayout.defaults.setHidden(id, hide: true);
        expect(l.hidden, isEmpty, reason: '$id se nesmí dát skrýt');
        expect(DashboardLayout.defaults.order, isNot(contains(id)));
      }
      // Ani podvržený JSON pevnou kartu neskryje / nepřesune.
      final z = DashboardLayout.decode(
        '{"order":["cgm","tir","iob"],"hidden":["cgm","rescue","sick_day"]}',
      );
      expect(z.hidden, isEmpty);
      expect(z.order, isNot(contains('cgm')));
    });

    test('3) neznámé ID se ignoruje, chybějící známé se doplní (DK11)', () {
      // Uloženo starší verzí (bez „supplies") + ID z budoucnosti „foo".
      final l = DashboardLayout.decode(
        '{"v":1,"order":["tir","foo","iob","cartridge","sensor","garmin",'
        '"oura","morning_strain","appointment","recent","iob"],'
        '"hidden":["foo","oura"]}',
      );
      expect(l.order, isNot(contains('foo')));
      expect(l.order.toSet().length, l.order.length, reason: 'duplicity');
      expect(l.order.length, DashboardCardIds.defaultOrder.length);
      // „supplies" hned za „sensor" (jeho předchůdce ve výchozím pořadí).
      expect(
        l.order.indexOf('supplies'),
        l.order.indexOf('sensor') + 1,
      );
      expect(l.order.first, 'tir', reason: 'uživatelovo pořadí zůstává');
      expect(l.hidden, <String>{'oura'});
    });

    test('4) přesun má sémantiku ReorderableListView.onReorder', () {
      var l = DashboardLayout.defaults;
      // Garmin (index 4) hned pod glykémii = na začátek (tester).
      l = l.move(4, 0);
      expect(l.order.take(2).toList(), <String>['garmin', 'iob']);
      // IOB (index 1) na konec: newIndex = length (před odebráním).
      l = l.move(1, l.order.length);
      expect(l.order.last, 'iob');
      expect(l.order.length, DashboardCardIds.defaultOrder.length);
      // Kolo tam a zpět přes JSON.
      expect(DashboardLayout.decode(l.encode()), l);
    });

    test('5) O2b A: skrytá karta s varováním ⇒ onlyWhenWarning, jiná ⇒ none',
        () {
      var l = DashboardLayout.defaults;
      for (final id in DashboardCardIds.defaultOrder) {
        l = l.setHidden(id, hide: true);
      }
      expect(l.hiddenCount, DashboardCardIds.defaultOrder.length);
      for (final id in <String>['iob', 'cartridge', 'sensor', 'supplies']) {
        expect(l.renderOf(id), DashboardCardRender.onlyWhenWarning, reason: id);
      }
      for (final id in <String>[
        'garmin',
        'oura',
        'morning_strain',
        'tir',
        'appointment',
        'recent',
      ]) {
        expect(l.renderOf(id), DashboardCardRender.none, reason: id);
      }
      // Zobrazit zpět.
      l = l.setHidden('tir', hide: false);
      expect(l.renderOf('tir'), DashboardCardRender.normal);
      expect(l.hiddenCount, DashboardCardIds.defaultOrder.length - 1);
    });
  });

  group('DashboardLayoutStore — uložení přežije restart', () {
    test('6) uložit ⇒ nová instance (restart) načte totéž', () async {
      final backend = PametovyBackend();
      final a = DashboardLayoutStore(backend: backend);
      await a.ensureLoaded();
      expect(a.layout.value, DashboardLayout.defaults);
      expect(a.garminSlots.value, GarminMetricKeys.defaultSlots);

      final upraveno = DashboardLayout.defaults
          .move(4, 0)
          .setHidden('oura', hide: true);
      await a.saveLayout(upraveno);
      await a.saveGarminSlots(<String>[
        'resting_heart_rate',
        'body_battery',
        'floors',
        'steps',
      ]);

      final b = DashboardLayoutStore(backend: backend); // „restart"
      await b.ensureLoaded();
      expect(b.layout.value, upraveno);
      expect(b.garminSlots.value, <String>[
        'resting_heart_rate',
        'body_battery',
        'floors',
        'steps',
      ]);
    });

    test('7) obnovit výchozí + úklid paměti při přepnutí účtu', () async {
      final backend = PametovyBackend();
      final s = DashboardLayoutStore(backend: backend);
      await s.saveLayout(DashboardLayout.defaults.setHidden('tir', hide: true));
      s.resetInMemory();
      expect(s.layout.value, DashboardLayout.defaults);
      await s.ensureLoaded(); // znovu z úložiště
      expect(s.layout.value.isHidden('tir'), isTrue);
      await s.resetToDefaults();
      expect(s.layout.value, DashboardLayout.defaults);
      expect(DashboardLayout.decode(backend.layout), DashboardLayout.defaults);
      expect(
        DashboardLayoutStore.decodeGarminSlots(backend.slots),
        GarminMetricKeys.defaultSlots,
      );
    });

    test('8) Garmin sloty: výchozí = dnešní 4, nesmysl ⇒ výchozí slotu', () {
      expect(GarminMetricKeys.defaultSlots, <String>[
        'heart_rate',
        'body_battery',
        'stress',
        'steps',
      ]);
      expect(GarminMetricKeys.all, hasLength(11));
      expect(
        DashboardLayoutStore.decodeGarminSlots('["spo2","xyz",7]'),
        <String>['spo2', 'body_battery', 'stress', 'steps'],
      );
      expect(
        DashboardLayoutStore.decodeGarminSlots('neni json'),
        GarminMetricKeys.defaultSlots,
      );
    });
  });

  group('přepnutí účtu (AccountSwitchCleanup)', () {
    late _TrezorVPameti trezor;
    late _Brana brana;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.appAccentColor: 'teal',
      });
      trezor = _TrezorVPameti()
        ..data.addAll(<String, String>{
          UserSettingsService.dashboardLayoutKey: '{"order":["tir"]}',
          UserSettingsService.dashboardGarminSlotsKey: '["spo2"]',
          PenUnknownDoseStore.storageKey: '[{"id":"x"}]',
        });
      brana = _Brana();
      PizzaEffectReminderService.gatewayOverride = brana;
    });

    tearDown(() async {
      PizzaEffectReminderService.gatewayOverride = null;
      DashboardLayoutStore.instance.debugUseBackend(null);
      await GetIt.instance.reset();
    });

    test('9) rozvržení + dávky „bez velikosti" pryč, akcent (vzhled) zůstává',
        () async {
      DashboardLayoutStore.instance.debugUseBackend(PametovyBackend());
      await DashboardLayoutStore.instance.saveLayout(
        DashboardLayout.defaults.setHidden('iob', hide: true),
      );

      await AccountSwitchCleanup.smazOsobniNastaveni(
        trezor: trezor,
        brana: brana,
      );

      expect(trezor.data[UserSettingsService.dashboardLayoutKey], isNull);
      expect(trezor.data[UserSettingsService.dashboardGarminSlotsKey], isNull);
      expect(
        trezor.data[PenUnknownDoseStore.storageKey],
        isNull,
        reason: 'Dávky pera účtu A by účtu B ukazovaly „IOB podhodnocené".',
      );
      expect(
        DashboardLayoutStore.instance.layout.value,
        DashboardLayout.defaults,
        reason: 'Paměť přehledu účtu A se musí vynulovat.',
      );
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(PrefKeys.appAccentColor), 'teal');
    });

    test('10) klíč akcentu = AccentStore.prefKey a je zařazený (zařízení)', () {
      expect(PrefKeys.appAccentColor, AccentStore.prefKey);
      expect(AccountSwitchCleanup.prefsZarizeni, contains('app_accent_color'));
      expect(
        AccountSwitchCleanup.prefsOsobni,
        isNot(contains('app_accent_color')),
      );
      expect(
        AccountSwitchCleanup.trezorOsobni,
        containsAll(<String>[
          'pen_unknown_doses',
          'dashboard_layout_v1',
          'dashboard_garmin_slots_v1',
        ]),
      );
    });
  });
}
