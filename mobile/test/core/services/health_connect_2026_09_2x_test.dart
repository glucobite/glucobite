// Health Connect — balík V4-E (audit 2026-09-23): souběh, neznámo ≠ 0, spánek.
//
// ⭐ Každá skupina popisuje SPRÁVNÉ chování a na kódu před V4-E spadne:
//   * M08  — tři souběžná zdravá volání se počítala jako „pád" ⇒ pojistka
//            zavřela Health Connect na 6 h.
//   * M13  — bez oprávnění READ_STEPS (tep ano) odcházela „0 kroků" jako
//            naměřená hodnota a na serveru přepsala Garmin.
//   * M14  — den, jehož čtení selhalo (plugin vrátí prázdno), se označil za
//            doplněný a díra zůstala napořád.
//   * INT14 — krátký „obecný spánek" + zbytek noci jako fáze = noc 30 min.
//
// ⛔ Žádný plugin, žádné zařízení: nativní kanál je mock, parser dostává
// datové struktury, jaké by vrátila nativní vrstva.
//
//     cd mobile && flutter test test/core/services/health_connect_2026_09_2x_test.dart
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:health/health.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/health_connect_foreground_sync.dart';
import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/data/models/health_connect_data.dart';

const _channel = MethodChannel('com.glucobite.mobile/health_connect');

const _all = [
  'android.permission.health.READ_STEPS',
  'android.permission.health.READ_SLEEP',
  'android.permission.health.READ_HEART_RATE',
  'android.permission.health.READ_RESTING_HEART_RATE',
  'android.permission.health.READ_OXYGEN_SATURATION',
  'android.permission.health.READ_TOTAL_CALORIES_BURNED',
];

String _iso(DateTime d) => '${d.year.toString().padLeft(4, '0')}-'
    '${d.month.toString().padLeft(2, '0')}-'
    '${d.day.toString().padLeft(2, '0')}';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  void mockNative(Future<Object?> Function(MethodCall call)? handler) {
    messenger.setMockMethodCallHandler(_channel, handler);
  }

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    HealthConnectService.clock = DateTime.now;
    HealthConnectService.debugResetGuardProcess();
  });

  tearDown(() {
    mockNative(null);
    HealthConnectService.clock = DateTime.now;
    HealthConnectService.debugResetGuardProcess();
  });

  /// Nech proběhnout mikroúlohy, dokud [done] neplatí (nejvýš 200 kol).
  Future<void> settle(bool Function() done) async {
    for (var i = 0; i < 200 && !done(); i++) {
      await Future<void>.delayed(Duration.zero);
    }
  }

  // ───────────────────── M08: souběh ≠ pád ─────────────────────

  group('M08 — souběžná volání nejsou pád Health Connectu', () {
    test('⭐ tři souběžná zdravá volání ⇒ žádný strike, žádná pojistka',
        () async {
      // Modelová situace: otevřeš appku — dashboard čte HC, foreground sync
      // dohání včerejšek a karta kontroluje oprávnění. Nic nespadlo.
      final gate = Completer<void>();
      var entered = 0;
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') {
          entered++;
          await gate.future;
          return _all;
        }
        return null;
      });

      final pending = <Future<HealthConnectPermissionStatus>>[
        HealthConnectService().checkPermissions(),
        HealthConnectService().checkPermissions(),
        HealthConnectService().checkPermissions(),
      ];
      await settle(() => entered >= 3);

      expect(entered, 3,
          reason: 'všechna tři volání se musí dostat do HC — '
              'dřív třetí narazilo na „opakovaný pád" a vůbec nevstoupilo',);

      gate.complete();
      final results = await Future.wait(pending);

      for (final r in results) {
        expect(r.isGranted, isTrue, reason: 'souběh ⛔ není „nevíme"');
      }
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('hc_guard_breaker_until'), isNull,
          reason: 'pojistka se po souběhu ⛔ nesmí zavřít',);
      expect(prefs.getInt('hc_guard_strikes') ?? 0, 0);
      expect(prefs.getInt('hc_guard_inflight_since'), isNull,
          reason: 'po doběhnutí všech volání značka zmizí',);
      expect(prefs.getString('hc_guard_inflight_token'), isNull);
    });

    test('⭐ značka „jsem uvnitř HC" zmizí až po POSLEDNÍM volání', () async {
      // Kdyby ji smazalo první doběhnuvší volání, pád uprostřed druhého by
      // po restartu nikdo nepoznal.
      final gates = <Completer<void>>[Completer<void>(), Completer<void>()];
      var entered = 0;
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') {
          final myGate = gates[entered];
          entered++;
          await myGate.future;
          return _all;
        }
        return null;
      });

      // 🪤 V4-TESTY-OPRAVA (26. 9. 2026): pořadí VSTUPU do HC ⛔ není pořadí
      // v kódu. `SharedPreferences.getInstance()` pustí dřív toho, kdo na
      // instanci jen čekal, než toho, kdo ji načítal ⇒ do HC vstoupí první
      // DRUHÉ volání a `gates[0]` patří jemu. Dřívější `await first` tak
      // čekal na `gates[1]`, který se otevírá až po něm ⇒ timeout 30 s.
      // ⭐ Proto: otevři bránu PRVNÍHO VSTOUPIVŠÍHO a počkej na to volání,
      // které doběhne (`Future.any`), ať je to kterékoli.
      final calls = <Future<HealthConnectPermissionStatus>>[
        HealthConnectService().checkPermissions(),
        HealthConnectService().checkPermissions(),
      ];
      await settle(() => entered >= 2);
      expect(entered, 2);

      gates[0].complete();
      await Future.any(calls);

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('hc_guard_inflight_since'), isNotNull,
          reason: 'druhé volání pořád běží ⇒ značka musí zůstat',);
      expect(prefs.getString('hc_guard_inflight_token'), isNotNull,
          reason: 'značka bez tokenu by po restartu vypadala jako pád',);

      gates[1].complete();
      await Future.wait(calls);
      expect(prefs.getInt('hc_guard_inflight_since'), isNull);
      expect(prefs.getString('hc_guard_inflight_token'), isNull);
    });

    test('⛔ skutečný pád (značka z JINÉHO běhu appky) se pořád počítá',
        () async {
      // Regresní pojistka: M08 nesmí vypnout detekci pádu.
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_guard_inflight_since': 1000,
        'hc_guard_inflight_token': 'predchozi-beh-appky',
        'hc_guard_strikes': 1,
      });
      var nativeCalls = 0;
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        nativeCalls++;
        return _all;
      });

      final status = await HealthConnectService().checkPermissions();

      expect(status.isUnknown, isTrue);
      expect(nativeCalls, 0, reason: 'druhý pád po sobě ⇒ do HC se nesahá');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('hc_guard_breaker_until'), isNotNull);
    });

    test('značka po restartu appky (nový běh) = strike, ⛔ ne souběh',
        () async {
      // Běh A vstoupí do HC a „zemře" (volání se nikdy nevrátí). Běh B pak
      // značku najde ⇒ strike 1, ale první strike HC ještě nevypíná.
      final gate = Completer<void>();
      var entered = 0;
      mockNative((call) async {
        if (call.method == 'isAvailable') return true;
        if (call.method == 'getGrantedPermissions') {
          entered++;
          if (entered == 1) await gate.future;
          return _all;
        }
        return null;
      });

      final zombie = HealthConnectService().checkPermissions();
      await settle(() => entered >= 1);
      expect(entered, 1);

      HealthConnectService.debugResetGuardProcess(); // „nový proces"
      final status = await HealthConnectService().checkPermissions();

      expect(status.isGranted, isTrue, reason: 'první strike HC nevypíná');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('hc_guard_breaker_until'), isNull);

      // Úklid: nech „mrtvé" volání doběhnout, ať nic nevisí do dalšího testu.
      gate.complete();
      await zombie;
    });
  });

  // ─────────────── společné: body z Health Connectu pro parser ───────────────

  var poradi = 0;

  HealthDataPoint bod({
    required HealthDataType typ,
    required HealthDataUnit jednotka,
    required num hodnota,
    required DateTime od,
    required DateTime doCasu,
    String zdroj = 'com.garmin.android.apps.connectmobile',
  }) =>
      HealthDataPoint(
        uuid: 'v4e-${poradi++}',
        value: NumericHealthValue(numericValue: hodnota),
        type: typ,
        unit: jednotka,
        dateFrom: od,
        dateTo: doCasu,
        sourcePlatform: HealthPlatformType.googleHealthConnect,
        sourceDeviceId: 'hodinky',
        sourceId: 'zdroj',
        sourceName: zdroj,
      );

  // ───────────────── M13: bez oprávnění ke krokům ⇒ null ─────────────────

  group('M13 — kroky bez oprávnění jsou „nevíme", ⛔ ne 0', () {
    final den = DateTime(2026, 9, 17);
    final tep = bod(
      typ: HealthDataType.HEART_RATE,
      jednotka: HealthDataUnit.BEATS_PER_MINUTE,
      hodnota: 72,
      od: den.add(const Duration(hours: 8)),
      doCasu: den.add(const Duration(hours: 8)),
    );

    Future<HealthConnectData> parse({required bool stepsReadGranted}) async {
      final prefs = await SharedPreferences.getInstance();
      return HealthConnectService().parseData(
        steps: const [],
        sleep: const [],
        hr: [tep],
        spo2: const [],
        cal: const [],
        date: den,
        prefs: prefs,
        stepsReadGranted: stepsReadGranted,
      );
    }

    test('⭐ READ_STEPS chybí, tep je ⇒ kroky null (dřív 0)', () async {
      // Modelová situace: v HC povolen tep, kroky odebrané. Garmin má za den
      // 9 000 kroků. Dřív HC cesta poslala 0 a serverový upsert s ne-null
      // hodnotou přepsal den na „nehybný".
      final d = await parse(stepsReadGranted: false);
      expect(d.steps, isNull);
      expect(d.avgHeartRate, 72, reason: 'tep se dál posílá normálně');
    });

    test('READ_STEPS udělené, tep je, kroky žádné ⇒ 0 (naměřená nula zůstává)',
        () async {
      final d = await parse(stepsReadGranted: true);
      expect(d.steps, 0);
    });
  });

  // ─────────────── M14: prázdný den ⇒ marker se neposune ───────────────

  group('M14 — prázdné čtení dne ⛔ neoznačí den za doplněný', () {
    test('hcDayHasAnyMeasurement: 0 kroků JE údaj, všude null NENÍ', () {
      final den = DateTime(2026, 9, 4);
      expect(hcDayHasAnyMeasurement(HealthConnectData(date: den)), isFalse);
      expect(
        hcDayHasAnyMeasurement(HealthConnectData(date: den, steps: 0)),
        isTrue,
      );
      expect(
        hcDayHasAnyMeasurement(
          HealthConnectData(
            date: den,
            hrTimeline: [HRDataPoint(timestamp: den, heartRate: 60)],
          ),
        ),
        isTrue,
      );
    });

    test('⭐ D-3 přečten prázdně (selhání HC), D-2 a D-1 OK ⇒ marker stojí '
        'na D-4; po obnově HC se D-3 doplní', () async {
      // Modelová situace: telefon 3 dny bez appky. Při doplňování selže čtení
      // pondělí (HC restart) — plugin vrátí prázdno. Úterý a středa projdou.
      var now = DateTime(2026, 9, 7, 10);
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-03', // D-4
      });
      final emptyDays = <String>{'2026-09-04'}; // D-3
      final uploaded = <String>[];

      final sync = HealthConnectForegroundSync(
        fetchDay: (day) async {
          final d = DateTime(day.year, day.month, day.day);
          if (emptyDays.contains(_iso(d))) return HealthConnectData(date: d);
          return HealthConnectData(date: d, steps: 1000);
        },
        uploadDaily: (data) async {
          uploaded.add(_iso(data.date));
          return true;
        },
        uploadHr: (_) async => true,
        clock: () => now,
      );

      expect(await sync.maybeSync(), HcSyncOutcome.synced);

      expect(uploaded, ['2026-09-07', '2026-09-03', '2026-09-05', '2026-09-06'],
          reason: 'prázdný den se ⛔ neposílá, pozdější dny ano',);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('hc_backfilled_through_day'), '2026-09-03',
          reason: 'marker ⛔ nesmí přeskočit den, který se nepodařilo přečíst',);

      // HC se vzpamatoval; další doplnění (po brzdě 6 h) den D-3 doplní.
      emptyDays.clear();
      uploaded.clear();
      now = now.add(const Duration(hours: 6, minutes: 1));
      await sync.maybeSync();

      expect(uploaded, contains('2026-09-04'));
      expect(prefs.getString('hc_backfilled_through_day'), '2026-09-06');
    });
  });

  // ─────────────── INT14: spánek = sjednocení všech intervalů ───────────────

  group('INT14 — obecný spánek + fáze = celá noc', () {
    final den = DateTime(2026, 9, 23);
    DateTime t(int hodina, [int minuta = 0]) => hodina >= 18
        ? DateTime(2026, 9, 22, hodina, minuta)
        : DateTime(2026, 9, 23, hodina, minuta);

    HealthDataPoint spanek(
      HealthDataType typ,
      DateTime od,
      DateTime doCasu, {
      String zdroj = 'com.garmin.android.apps.connectmobile',
    }) =>
        bod(
          typ: typ,
          jednotka: HealthDataUnit.MINUTE,
          hodnota: 0,
          od: od,
          doCasu: doCasu,
          zdroj: zdroj,
        );

    Future<HealthConnectData> parse(List<HealthDataPoint> sleep) async {
      final prefs = await SharedPreferences.getInstance();
      return HealthConnectService().parseData(
        steps: const [],
        sleep: sleep,
        hr: const [],
        spo2: const [],
        cal: const [],
        date: den,
        prefs: prefs,
      );
    }

    test('⭐ 23:00–23:30 obecný spánek, pak LIGHT/DEEP/REM/LIGHT do 07:00 '
        '⇒ 8 h (dřív 30 min)', () async {
      final d = await parse([
        spanek(HealthDataType.SLEEP_ASLEEP, t(23), t(23, 30)),
        spanek(HealthDataType.SLEEP_LIGHT, t(23, 30), t(1)),
        spanek(HealthDataType.SLEEP_DEEP, t(1), t(3)),
        spanek(HealthDataType.SLEEP_REM, t(3), t(5)),
        spanek(HealthDataType.SLEEP_LIGHT, t(5), t(7)),
      ]);
      expect(d.sleepDurationSeconds, 28800);
      expect(d.deepSleepSeconds, 7200);
      expect(d.remSleepSeconds, 7200);
      expect(d.lightSleepSeconds, 12600);
    });

    test('kontrola: tytéž intervaly, první úsek LIGHT ⇒ 8 h', () async {
      final d = await parse([
        spanek(HealthDataType.SLEEP_LIGHT, t(23), t(23, 30)),
        spanek(HealthDataType.SLEEP_LIGHT, t(23, 30), t(1)),
        spanek(HealthDataType.SLEEP_DEEP, t(1), t(3)),
        spanek(HealthDataType.SLEEP_REM, t(3), t(5)),
        spanek(HealthDataType.SLEEP_LIGHT, t(5), t(7)),
      ]);
      expect(d.sleepDurationSeconds, 28800);
      expect(d.lightSleepSeconds, 14400);
    });

    test('kontrola: jediný obecný spánek 23:00–07:00 ⇒ 8 h, fáze null',
        () async {
      final d = await parse([
        spanek(HealthDataType.SLEEP_ASLEEP, t(23), t(7)),
      ]);
      expect(d.sleepDurationSeconds, 28800);
      expect(d.deepSleepSeconds, isNull);
      expect(d.remSleepSeconds, isNull);
      expect(d.lightSleepSeconds, isNull);
    });

    test('⛔ dva zdroje o téže noci se ⛔ nesčítají (překryv jednou)',
        () async {
      final d = await parse([
        spanek(HealthDataType.SLEEP_ASLEEP, t(23), t(7),
            zdroj: 'com.sec.android.app.shealth',),
        spanek(HealthDataType.SLEEP_LIGHT, t(23), t(1)),
        spanek(HealthDataType.SLEEP_DEEP, t(1), t(3)),
        spanek(HealthDataType.SLEEP_REM, t(3), t(7)),
      ]);
      expect(d.sleepDurationSeconds, 28800);
    });

    test('žádný spánek ⇒ null („nevíme"), ⛔ ne 0', () async {
      final d = await parse(const []);
      expect(d.sleepDurationSeconds, isNull);
    });
  });
}
