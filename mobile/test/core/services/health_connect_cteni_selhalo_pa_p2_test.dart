// Health Connect — balík PA-P2 (PREDAT V4-11; M13/M14):
// ⭐ SELHÁNÍ ČTENÍ ≠ PRÁZDNÁ DATA.
//
// Fork `health` (`HealthDataReader.getData`) dřív při výjimce vracel PRÁZDNÝ
// seznam ⇒ Dart nerozeznal „nic nebylo" od „čtení spadlo":
//   (a) READ_STEPS uděleno, čtení kroků spadne, tep projde ⇒ na server
//       odešlo „0 kroků" jako měření (a přepsalo Garmin),
//   (b) den, kde selže jen ČÁST typů (např. spánek), se bral jako úplný a
//       marker doplňování ho přeskočil ⇒ díra napořád.
// Nově fork vrací `PlatformException(HEALTH_CONNECT_NATIVE)` a služba ho
// převede per skupina na „neznámo" (`null`) + `hcReadFailures`.
//
// ⛔ Žádný plugin, žádné zařízení: čtení typů podstrkuje
// `HealthConnectService.debugTypesReader` (výjimka = to, co od PA-P2 posílá
// Kotlin), nativní kanál appky je mock.
//
//     cd mobile && flutter test test/core/services/health_connect_cteni_selhalo_pa_p2_test.dart
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:health/health.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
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

var _poradi = 0;

/// Všechny typy, které služba čte (pro test „selže všechno").
const _vsechnyTypy = <HealthDataType>{
  HealthDataType.STEPS,
  HealthDataType.SLEEP_ASLEEP,
  HealthDataType.SLEEP_DEEP,
  HealthDataType.SLEEP_REM,
  HealthDataType.SLEEP_LIGHT,
  HealthDataType.HEART_RATE,
  HealthDataType.RESTING_HEART_RATE,
  HealthDataType.BLOOD_OXYGEN,
  HealthDataType.TOTAL_CALORIES_BURNED,
};

HealthDataPoint _bod({
  required HealthDataType typ,
  required HealthDataUnit jednotka,
  required num hodnota,
  required DateTime od,
  required DateTime doCasu,
}) =>
    HealthDataPoint(
      uuid: 'pa-p2-${_poradi++}',
      value: NumericHealthValue(numericValue: hodnota),
      type: typ,
      unit: jednotka,
      dateFrom: od,
      dateTo: doCasu,
      sourcePlatform: HealthPlatformType.googleHealthConnect,
      sourceDeviceId: 'hodinky',
      sourceId: 'zdroj',
      sourceName: 'com.garmin.android.apps.connectmobile',
    );

/// Náhrada `Health.getHealthDataFromTypes`: typy v [selze] hodí přesně to,
/// co od PA-P2 posílá Kotlin (`safeReplyError` ⇒ `PlatformException`).
HcTypesReader _ctecka({
  required Map<HealthDataType, List<HealthDataPoint>> data,
  Set<HealthDataType> selze = const <HealthDataType>{},
}) {
  return ({
    required List<HealthDataType> types,
    required DateTime startTime,
    required DateTime endTime,
  }) async {
    final out = <HealthDataPoint>[];
    for (final t in types) {
      if (selze.contains(t)) {
        throw PlatformException(
          code: 'HEALTH_CONNECT_NATIVE',
          message: 'getData(${t.name}): RemoteException: HC restartován',
        );
      }
      out.addAll(data[t] ?? const <HealthDataPoint>[]);
    }
    return out;
  };
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  // „Dnes" = 27. 9. 2026 10:00 ⇒ 26. 9. je uzavřený den (bez cache).
  final dnes = DateTime(2026, 9, 27, 10);
  final vcera = DateTime(2026, 9, 26);
  final tep = _bod(
    typ: HealthDataType.HEART_RATE,
    jednotka: HealthDataUnit.BEATS_PER_MINUTE,
    hodnota: 72,
    od: vcera.add(const Duration(hours: 8)),
    doCasu: vcera.add(const Duration(hours: 8)),
  );
  final kroky = _bod(
    typ: HealthDataType.STEPS,
    jednotka: HealthDataUnit.COUNT,
    hodnota: 1234,
    od: vcera.add(const Duration(hours: 9)),
    doCasu: vcera.add(const Duration(hours: 10)),
  );
  final klidovy = _bod(
    typ: HealthDataType.RESTING_HEART_RATE,
    jednotka: HealthDataUnit.BEATS_PER_MINUTE,
    hodnota: 55,
    od: vcera.add(const Duration(hours: 7)),
    doCasu: vcera.add(const Duration(hours: 7)),
  );

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    HealthConnectService.clock = () => dnes;
    HealthConnectService.debugResetGuardProcess();
    messenger.setMockMethodCallHandler(_channel, (call) async {
      if (call.method == 'isAvailable') return true;
      if (call.method == 'getGrantedPermissions') return _all;
      return null;
    });
  });

  tearDown(() {
    messenger.setMockMethodCallHandler(_channel, null);
    HealthConnectService.debugTypesReader = null;
    HealthConnectService.clock = DateTime.now;
    HealthConnectService.debugResetGuardProcess();
  });

  // ─────────────── (a) M13: selhané čtení kroků ⛔ není 0 ───────────────

  group('PA-P2 (a) — čtení kroků selže, tep projde ⇒ kroky null', () {
    test('⭐ READ_STEPS uděleno, kroky hodí výjimku, tep je ⇒ steps null '
        '(dřív 0)', () async {
      // Modelová situace: včera 9 000 kroků v Garminu. Health Connect se
      // při čtení kroků restartoval (výjimka), tep se přečetl. Dřív fork
      // vrátil prázdné kroky, tep byl „svědek" ⇒ odešlo 0 a přepsalo Garmin.
      HealthConnectService.debugTypesReader = _ctecka(
        data: {
          HealthDataType.HEART_RATE: [tep],
        },
        selze: {HealthDataType.STEPS},
      );

      final d = await HealthConnectService().fetchDayData(vcera);

      expect(d, isNotNull,
          reason: 'selhání JEDNÉ skupiny ⛔ nesmí zahodit celý den',);
      expect(d!.steps, isNull, reason: 'selhané čtení = neznámo, ⛔ ne 0');
      expect(d.avgHeartRate, 72, reason: 'tep se přečetl a posílá se');
      expect(d.hrTimeline, hasLength(1));
      expect(hcReadFailures(d), {HcReadGroup.steps});
    });

    test('kontrola: kroky se přečetly prázdné, tep je ⇒ 0 zůstává měření',
        () async {
      // Regrese „nula kroků je naměřená hodnota" (18. 9.): prázdné, ale
      // ÚSPĚŠNÉ čtení s oprávněním a svědkem dál dává 0.
      HealthConnectService.debugTypesReader = _ctecka(
        data: {
          HealthDataType.HEART_RATE: [tep],
        },
      );

      final d = await HealthConnectService().fetchDayData(vcera);

      expect(d!.steps, 0);
      expect(hcReadFailures(d), isEmpty);
    });

    test('parseData: readFailed {steps} + tep + READ_STEPS ⇒ null', () async {
      final prefs = await SharedPreferences.getInstance();
      final d = HealthConnectService().parseData(
        steps: const [],
        sleep: const [],
        hr: [tep],
        spo2: const [],
        cal: const [],
        date: vcera,
        prefs: prefs,
        readFailed: {HcReadGroup.steps},
      );
      expect(d.steps, isNull);
      expect(hcReadFailures(d), {HcReadGroup.steps});
    });
  });

  // ─────────────── (b) M14: částečné selhání dne ───────────────

  group('PA-P2 (b) — selže jen část typů ⇒ den je neúplný', () {
    test('⭐ selže spánek ⇒ kroky/tep platí, spánek null, den nese '
        'readFailed {sleep}', () async {
      HealthConnectService.debugTypesReader = _ctecka(
        data: {
          HealthDataType.STEPS: [kroky],
          HealthDataType.HEART_RATE: [tep],
        },
        selze: {HealthDataType.SLEEP_ASLEEP},
      );

      final d = await HealthConnectService().fetchDayData(vcera);

      expect(d, isNotNull);
      expect(d!.steps, 1234);
      expect(d.sleepDurationSeconds, isNull);
      expect(hcReadFailures(d), {HcReadGroup.sleep});
    });

    test('selže klidový tep ⇒ řada tepu a průměr zůstávají', () async {
      HealthConnectService.debugTypesReader = _ctecka(
        data: {
          HealthDataType.HEART_RATE: [tep],
          HealthDataType.RESTING_HEART_RATE: [klidovy],
        },
        selze: {HealthDataType.RESTING_HEART_RATE},
      );

      final d = await HealthConnectService().fetchDayData(vcera);

      expect(d!.restingHeartRate, isNull);
      expect(d.avgHeartRate, 72);
      expect(d.hrTimeline, hasLength(1));
      expect(hcReadFailures(d), {HcReadGroup.restingHeartRate});
    });

    test('selže VŠECHNO ⇒ den null (doplňování se zastaví jako dřív)',
        () async {
      HealthConnectService.debugTypesReader = _ctecka(
        data: const {},
        selze: _vsechnyTypy,
      );

      final d = await HealthConnectService().fetchDayData(vcera);

      expect(d, isNull);
    });

    test('kontrola: nic neselže ⇒ readFailed prázdné', () async {
      HealthConnectService.debugTypesReader = _ctecka(
        data: {
          HealthDataType.STEPS: [kroky],
          HealthDataType.HEART_RATE: [tep],
          HealthDataType.RESTING_HEART_RATE: [klidovy],
        },
      );

      final d = await HealthConnectService().fetchDayData(vcera);

      expect(d!.steps, 1234);
      expect(d.restingHeartRate, 55);
      expect(hcReadFailures(d), isEmpty);
    });
  });

  // ─────────────── foreground sync: marker u neúplného dne ───────────────

  group('PA-P2 (b) — doplňování: neúplný den drží marker', () {
    test('⭐ D-3 se spánkem, který selhal: pošle se (bez nuly), marker stojí '
        'na D-4; po obnově HC jde dál', () async {
      // Modelová situace: doplňování 7. 9. Čtení pondělí (D-3) projde
      // u kroků, ale spánek spadne. Dřív: den „úplný", marker skočil na D-1
      // a spánek za pondělí chyběl napořád.
      var now = DateTime(2026, 9, 7, 10);
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.hcBackfilledThroughDay: '2026-09-03', // D-4
      });
      var spanekSelhava = true;
      final nahrano = <String, HealthConnectData>{};

      final sync = HealthConnectForegroundSync(
        fetchDay: (day) async {
          final d = DateTime(day.year, day.month, day.day);
          if (spanekSelhava && _iso(d) == '2026-09-04') {
            return hcWithReadFailures(
              HealthConnectData(date: d, steps: 800),
              {HcReadGroup.sleep},
            );
          }
          return HealthConnectData(
            date: d,
            steps: 1000,
            sleepDurationSeconds: 28800,
          );
        },
        uploadDaily: (data) async {
          nahrano[_iso(data.date)] = data;
          return true;
        },
        uploadHr: (_) async => true,
        clock: () => now,
      );
      final prefs = await SharedPreferences.getInstance();

      expect(await sync.maybeSync(), HcSyncOutcome.synced);

      expect(nahrano['2026-09-04']?.steps, 800,
          reason: 'co se přečetlo, se pošle (server slučuje COALESCE)',);
      expect(nahrano['2026-09-04']?.sleepDurationSeconds, isNull,
          reason: 'selhaný spánek ⛔ nesmí odejít jako 0',);
      expect(nahrano.keys, containsAll(<String>['2026-09-05', '2026-09-06']));
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-03',
          reason: 'marker ⛔ nesmí přeskočit den, jehož čtení částečně '
              'selhalo',);

      // HC se vzpamatoval; další doplnění (po brzdě 6 h) D-3 dočte.
      spanekSelhava = false;
      nahrano.clear();
      now = now.add(const Duration(hours: 6, minutes: 1));
      await sync.maybeSync();

      expect(nahrano['2026-09-04']?.sleepDurationSeconds, 28800);
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-06');
      expect(prefs.getString(PrefKeys.hcEmptyDayAttempts), isNull,
          reason: 'úplně přečtený den se počítadla zbaví',);
    });

    test('⭐ selhává POKAŽDÉ ⇒ po 3 pokusech (O-V4O-1) marker jde dál — '
        'žádný nekonečný cyklus', () async {
      var now = DateTime(2026, 9, 7, 10);
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.hcBackfilledThroughDay: '2026-09-03',
      });
      final sync = HealthConnectForegroundSync(
        fetchDay: (day) async {
          final d = DateTime(day.year, day.month, day.day);
          if (_iso(d) == '2026-09-04') {
            return hcWithReadFailures(
              HealthConnectData(date: d, steps: 800),
              {HcReadGroup.sleep},
            );
          }
          return HealthConnectData(date: d, steps: 1000);
        },
        uploadDaily: (_) async => true,
        uploadHr: (_) async => true,
        clock: () => now,
      );
      final prefs = await SharedPreferences.getInstance();

      await sync.maybeSync();
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-03');
      now = now.add(const Duration(hours: 6, minutes: 1));
      await sync.maybeSync();
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-03',
          reason: '2 neúplná čtení — pořád se zkouší znovu',);

      now = now.add(const Duration(hours: 6, minutes: 1));
      await sync.maybeSync();
      expect(HealthConnectForegroundSync.prazdnyDenPokusu, 3);
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-06',
          reason: '3. neúplné čtení ⇒ strop O-V4O-1, marker jde dál',);
    });
  });

  // ─────────────── Kotlin kontrakt (čte zdroják forku) ───────────────

  test('⭐ fork: HealthDataReader.getData při výjimce odpovídá CHYBOU '
      '(safeReplyError), ⛔ ne prázdným seznamem', () {
    final kt = File(
      'third_party/health/android/src/main/kotlin/cachet/plugins/health/'
      'HealthDataReader.kt',
    ).readAsStringSync();
    // Hranice podle signatur (⛔ ne podle konců řádků — OneDrive/CRLF).
    final start = kt.indexOf('fun getData(call: MethodCall, result: Result)');
    final end = kt.indexOf('fun getDataByUUID(');
    expect(start, greaterThan(-1), reason: 'getData() ve forku zmizela');
    expect(end, greaterThan(start));
    final telo = kt.substring(start, end);

    expect(telo, contains('safeReplyError(result, "getData('),
        reason: 'Dart musí dostat PlatformException(HEALTH_CONNECT_NATIVE)',);
    expect(telo, isNot(contains('result.success(emptyList')),
        reason: 'prázdný seznam při výjimce = „nic nebylo" místo „nevíme"',);
  });
}
