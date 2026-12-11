// ════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E3 B (N1) — alarm NÍZKÉ glykémie se opakuje à 15 min, dokud je
// ČERSTVÁ hodnota ≤ práh (rozhodnutí majitele 18. 10. 2026 + podmínky
// auditora U14).
//
// Dnes (před U14) by tyhle testy padly: `lowAlarmRepeatDue` neexistuje a
// `checkGlucoseAlarm` při trvale nízké hodnotě (bez nového překročení)
// alarm id 2 už nikdy znovu neukáže.
//
// Testy pouštějí SKUTEČNÝ `checkGlucoseAlarm` (jediný evaluátor prahů —
// volá ho popředí, FGS i WorkManager); místo Androidu je podvržený
// MethodChannel pluginu notifikací, takže je vidět, co by telefon ukázal.
// Uplynulý čas se simuluje razítkem posledního cinknutí v SharedPreferences.
// ⛔ Výpočet dávky ani prahy se tu nemění — jen kdy se zopakuje id 2.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';

const MethodChannel _kanalPluginu =
    MethodChannel('dexterous.com/flutter/local_notifications');

const String _zdroj = 'libre_linkup';
const double _prah = 4.0;
const double _vysokyPrah = 10.0;

final List<Map<Object?, Object?>> _ukazano = <Map<Object?, Object?>>[];

List<Map<Object?, Object?>> _sId(int id) =>
    _ukazano.where((m) => m['id'] == id).toList();

int _predMin(int minuty) => DateTime.now()
    .subtract(Duration(minutes: minuty))
    .millisecondsSinceEpoch;

Map<String, Object> _zaklad({
  bool nizkaZapnuta = true,
  Map<String, Object> navic = const <String, Object>{},
}) =>
    <String, Object>{
      PrefKeys.notifLowThreshold: _prah,
      PrefKeys.notifHighThreshold: _vysokyPrah,
      PrefKeys.notifLowEnabled: nizkaZapnuta,
      // výzva k léčbě (id 21) má vlastní 60min cooldown — tady „utlumená",
      // ať test sleduje jen id 2. ⛔ Její logika se nemění.
      'bgcgm_last_rescue_prompt_ts': DateTime.now().millisecondsSinceEpoch,
      ...navic,
    };

Future<void> _mereni(double hodnota, {int staroMin = 0, String? zdroj}) =>
    BackgroundCgmService.checkGlucoseAlarm(
      hodnota,
      readingTimestamp: DateTime.now().subtract(Duration(minutes: staroMin)),
      sourceId: zdroj ?? _zdroj,
    );

/// „Uplynulo [min] minut od posledního cinknutí."
Future<void> _posunCas(int min) async {
  final prefs = await SharedPreferences.getInstance();
  await prefs.setInt(BackgroundCgmService.lowAlarmShownTsKey, _predMin(min));
  // nový čas měření musí být novější než minulý (brána per zdroj)
  await Future<void>.delayed(const Duration(milliseconds: 5));
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    _ukazano.clear();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_kanalPluginu, (call) async {
      if (call.method == 'show') {
        _ukazano.add(Map<Object?, Object?>.from(call.arguments as Map));
      }
      return null;
    });
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_kanalPluginu, null);
  });

  group('⭐ E3 B — čisté rozhodnutí lowAlarmRepeatDue', () {
    final ted = DateTime(2026, 10, 18, 3).millisecondsSinceEpoch;
    int pred(int min) => ted - min * 60 * 1000;
    bool due({
      double? prev = 3.8,
      double value = 3.6,
      int posledni = 15,
      int? mereniPred = 0,
    }) =>
        BackgroundCgmService.lowAlarmRepeatDue(
          prevValue: prev,
          value: value,
          lowThreshold: _prah,
          lastShownMs: pred(posledni),
          nowMs: ted,
          readingMs: mereniPred == null ? null : pred(mereniPred),
        );

    test('interval je přesně 15 min (majitel 18. 10.)', () {
      expect(BackgroundCgmService.lowAlarmRepeatInterval,
          const Duration(minutes: 15),);
    });

    test('14 min ⇒ NE; 15 min ⇒ ANO', () {
      expect(due(posledni: 14), isFalse);
      expect(due(posledni: 15), isTrue);
    });

    // ⭐ 1.52.0 (N-4, Zkušebna 1.51.0): kontrola à 5 min přišla 14:59,56 po
    // prvním alarmu ⇒ dřív NE (opakování až za ~20 min). Tolerance 30 s.
    test('N-4: hranice tolerance 30 s (14:59,56 ⇒ ANO; 14:30 ⇒ ANO; 14:29 ⇒ NE; 14:00 ⇒ NE)', () {
      bool dueMs(int odstupMs) => BackgroundCgmService.lowAlarmRepeatDue(
            prevValue: 3.8,
            value: 3.6,
            lowThreshold: _prah,
            lastShownMs: ted - odstupMs,
            nowMs: ted,
            readingMs: ted,
          );
      expect(BackgroundCgmService.lowAlarmRepeatTolerance, const Duration(seconds: 30));
      expect(dueMs(14 * 60 * 1000 + 59560), isTrue);
      expect(dueMs(14 * 60 * 1000 + 30000), isTrue);
      expect(dueMs(14 * 60 * 1000 + 29000), isFalse);
      expect(dueMs(14 * 60 * 1000), isFalse);
    });

    test('hodnota přesně na prahu (≤ jako první alarm) ⇒ dál opakuje', () {
      expect(due(prev: 4.0, value: 4.0), isTrue);
    });

    test('hodnota nad prahem ⇒ NE; překročení (prev nad prahem) ⇒ NE (hrana)',
        () {
      expect(due(value: 4.1), isFalse);
      expect(due(prev: 4.5), isFalse);
    });

    test('stará (> 15 min) / chybějící hodnota ⇒ NE', () {
      expect(due(mereniPred: 20), isFalse);
      expect(due(mereniPred: null), isFalse);
      expect(due(mereniPred: 15), isTrue);
    });

    test('nikdy necinklo ⇒ NE (opakuje se jen alarm, který zazněl)', () {
      expect(
        BackgroundCgmService.lowAlarmRepeatDue(
          prevValue: 3.8,
          value: 3.6,
          lowThreshold: _prah,
          lastShownMs: 0,
          nowMs: ted,
          readingMs: ted,
        ),
        isFalse,
      );
    });
  });

  group('⭐ E3 B — skutečný checkGlucoseAlarm (podmínky auditora)', () {
    test('4,0 ⇒ alarm; 5 min potom 3,6 ⇒ NIC; 15 min potom 3,6 ⇒ 2. alarm '
        'se stejným id, kanálem a kategorií', () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 4.6,
        },
      ),);
      final prefs = await SharedPreferences.getInstance();
      final kanal = AlarmDndService.lowAlarmChannelId(prefs);

      await _mereni(4.0); // překročení = hrana jako dřív
      expect(_sId(2), hasLength(1));
      expect(_sId(2).single['body'], 'Aktuální hodnota: 4,0 mmol/L (práh 4,0)');

      await _posunCas(5);
      await _mereni(3.6);
      expect(_sId(2), hasLength(1), reason: '5 min ⇒ ještě ne');

      await _posunCas(15);
      await _mereni(3.6);
      expect(_sId(2), hasLength(2), reason: '15 min ⇒ opakování');
      final druhy = _sId(2).last;
      expect(druhy['title'], '⬇️ Nízká glykémie');
      expect(druhy['body'], 'Aktuální hodnota: 3,6 mmol/L (práh 4,0)');
      final android = druhy['platformSpecifics']! as Map;
      expect(android['channelId'], kanal);
      expect(android['category'], 'alarm');
    });

    test('Nerušit: opakování jde přes TENTÝŽ bypass kanál', () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 3.8,
          BackgroundCgmService.lowAlarmShownTsKey: _predMin(20),
          AlarmDndService.prefLowChannelId: AlarmDndService.bypassLowChannelId,
        },
      ),);
      await _mereni(3.5);
      final android = _sId(2).single['platformSpecifics']! as Map;
      expect(android['channelId'], AlarmDndService.bypassLowChannelId);
    });

    test('4,5 ⇒ reset; další pokles = nové překročení HNED (i 5 min po '
        'posledním alarmu)', () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 3.6,
          BackgroundCgmService.lowAlarmShownTsKey: _predMin(30),
        },
      ),);
      await _mereni(4.5);
      expect(_sId(2), isEmpty, reason: 'nad prahem ⇒ žádné opakování');
      await _posunCas(5);
      await _mereni(3.7);
      expect(_sId(2), hasLength(1), reason: 'nové překročení jako dřív');
    });

    test('hodnota 20 min stará ⇒ NIC', () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 3.6,
          BackgroundCgmService.lowAlarmShownTsKey: _predMin(30),
        },
      ),);
      await _mereni(3.4, staroMin: 20);
      expect(_sId(2), isEmpty);
    });

    test('dva isoláty těsně po sobě (FGS + WorkManager / popředí) ⇒ 1 alarm',
        () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 3.6,
          '${PrefKeys.cgmAlarmPrevValuePrefix}dexcom_share': 3.6,
          BackgroundCgmService.lowAlarmShownTsKey: _predMin(16),
        },
      ),);
      await _mereni(3.5);
      await Future<void>.delayed(const Duration(milliseconds: 5));
      await _mereni(3.5, zdroj: 'dexcom_share');
      await Future<void>.delayed(const Duration(milliseconds: 5));
      await _mereni(3.4);
      expect(_sId(2), hasLength(1));
    });

    test('lowEnabled = false ⇒ NIC', () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        nizkaZapnuta: false,
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 3.6,
          BackgroundCgmService.lowAlarmShownTsKey: _predMin(40),
        },
      ),);
      await _mereni(3.1);
      expect(_sId(2), isEmpty);
    });

    test('⛔ VYSOKÁ glykémie se NEopakuje (trvale nad prahem 30 min)', () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 12.0,
          'bgcgm_alarm_shown_high_ts': _predMin(30),
        },
      ),);
      await _mereni(12.4);
      expect(_sId(1), isEmpty);
      expect(_sId(2), isEmpty);
    });

    test('vysoká glykémie: překročení cinkne jako dřív (beze změny)', () async {
      SharedPreferences.setMockInitialValues(_zaklad(
        navic: <String, Object>{
          '${PrefKeys.cgmAlarmPrevValuePrefix}$_zdroj': 9.5,
        },
      ),);
      await _mereni(10.6);
      expect(_sId(1), hasLength(1));
      expect(_sId(1).single['title'], '⬆️ Vysoká glykémie');
      expect(_sId(1).single['body'], 'Aktuální hodnota: 10,6 mmol/L (práh 10,0)');
      final android = _sId(1).single['platformSpecifics']! as Map;
      expect(android['channelId'], 'cgm_alarm_high');
      expect(android['category'], isNull);
    });
  });
}
