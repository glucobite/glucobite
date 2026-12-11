/// ════════════════════════════════════════════════════════════════════════
/// RUN5-NAL N3 (31. 10. 2026) — senzor účtu A ⛔ nesmí po přepnutí účtu
/// zůstat účtu B (Přehled, připomínky, záloha na server).
///
/// ⭐ Modelová situace: na sdíleném telefonu Eva zapíše senzor Libre 2,
/// odhlásí se a přihlásí se Jan. Dřív Jan na Přehledu viděl Evin senzor,
/// své senzory ze serveru nedostal (obnova jen „do prázdna") a když přidal
/// senzor, záloha poslala do JEHO účtu i Evin senzor.
///
/// Dnes spadne: úklid přepnutí `sensor_sessions_v1` nemaže a služba čte
/// seznam bez ohledu na vlastníka. Po opravě projde.
///
///     cd mobile && flutter test test/core/services/run5_nal_n3_senzor_po_prepnuti_uctu_2026_10_31_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/data/remote/sensor_sessions_api_client.dart';

class _MockSensorApi extends Mock implements SensorSessionsApiClient {}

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

const int _eva = 501;
const int _jan = 502;

/// Evin senzor uložený v telefonu (vymyšlená data).
String _evinSeznam() => jsonEncode(<Map<String, dynamic>>[
      SensorSession(
        id: 'eva-libre2',
        startedAt: DateTime.now().subtract(const Duration(days: 1)),
        durationDays: 14,
        sensorType: 'libre2',
      ).toJson(),
    ]);

/// Janův senzor na serveru (vymyšlená data).
Map<String, dynamic> _januvNaServeru() => <String, dynamic>{
      'client_session_id': 'jan-libre3',
      'started_at': DateTime.now()
          .subtract(const Duration(days: 2))
          .toUtc()
          .toIso8601String(),
      'expected_duration_days': 14,
      'sensor_type': 'libre3',
      'source': 'manual',
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(() {
    registerFallbackValue(<Map<String, dynamic>>[]);
  });

  test(
      '🔴 úklid přepnutí účtu maže senzory účtu A i jejich vlastníka '
      '(_2026_10_31)', () async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      SensorSessionService.storageKey: _evinSeznam(),
      SensorSessionService.ownerKey: _eva,
    });
    PizzaEffectReminderService.gatewayOverride = _Brana();
    addTearDown(() => PizzaEffectReminderService.gatewayOverride = null);

    await AccountSwitchCleanup.smazOsobniNastaveni(
      trezor: _TrezorVPameti(),
      brana: _Brana(),
    );

    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString(SensorSessionService.storageKey), isNull);
    expect(prefs.getInt(SensorSessionService.ownerKey), isNull);
    expect(
      AccountSwitchCleanup.prefsOsobni,
      contains(SensorSessionService.storageKey),
    );
  });

  group('🔴 pojistka vlastníka (když úklid neproběhl / selhal)', () {
    late _MockSensorApi api;
    late List<List<Map<String, dynamic>>> odeslano;
    late SensorSessionService svc;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        SensorSessionService.storageKey: _evinSeznam(),
        SensorSessionService.ownerKey: _eva,
      });
      final scope = AccountScope();
      await scope.setActiveAccountUserId(_jan); // přihlášen je Jan
      api = _MockSensorApi();
      odeslano = <List<Map<String, dynamic>>>[];
      when(() => api.list(limit: any(named: 'limit')))
          .thenAnswer((_) async => <Map<String, dynamic>>[_januvNaServeru()]);
      when(() => api.list()).thenAnswer(
        (_) async => <Map<String, dynamic>>[_januvNaServeru()],
      );
      when(() => api.putAll(any())).thenAnswer((inv) async {
        odeslano.add(
          List<Map<String, dynamic>>.from(
            inv.positionalArguments.first as List,
          ),
        );
        return const <Map<String, dynamic>>[];
      });
      svc = SensorSessionService(api: api, accountScope: scope);
    });

    test('Jan ⛔ nevidí Evin senzor (Přehled bere getActive)', () async {
      expect(await svc.getActive(), isEmpty);
    });

    test('Jan dostane SVOJE senzory ze serveru', () async {
      final obnoveno = await svc.pullIfEmpty(force: true);
      expect(obnoveno, 1);
      final ids = (await svc.getAll()).map((s) => s.id).toList();
      expect(ids, <String>['jan-libre3']);
    });

    test('Jan přidá senzor ⇒ záloha ⛔ nenese Evin senzor', () async {
      await svc.addSensor(
        startedAt: DateTime.now().subtract(const Duration(hours: 1)),
        durationDays: 14,
        sensorType: 'dexcom_g7',
      );
      await svc.push(force: true);
      final vse = odeslano.expand((d) => d).map((r) => r['client_session_id']);
      expect(vse, isNot(contains('eva-libre2')));
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(SensorSessionService.ownerKey), _jan);
    });
  });

  test('regrese: vlastní senzor téhož účtu zůstává', () async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      SensorSessionService.storageKey: _evinSeznam(),
      SensorSessionService.ownerKey: _eva,
    });
    final scope = AccountScope();
    await scope.setActiveAccountUserId(_eva);
    final svc = SensorSessionService(api: _MockSensorApi(), accountScope: scope);
    expect((await svc.getActive()).map((s) => s.id), <String>['eva-libre2']);
  });
}
