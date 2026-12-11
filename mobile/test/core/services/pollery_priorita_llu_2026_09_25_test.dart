/// ════════════════════════════════════════════════════════════════════════
/// V1-B (25. 9. 2026) — POLLERY POPŘEDÍ (Libre / Dexcom) + VÝBĚR ČLOVĚKA
/// V LIBRELINKUP ÚČTU.
///
/// PROČ TENHLE TEST EXISTUJE
///   M04 (Q0 A): popředí počítalo rychlost ze DVOU bodů
///     (`(v − prev) / dtMinutes`), pozadí „3 proti 3" (`trendRateForAlarm`).
///     Tentýž pokles tak dostal v popředí jinou kategorii než v noci.
///   K2-1 / K3-1 / DK2: *„pokud mám data ze dvou CGM → beru ten s prioritou
///     na všechno včetně alarmů"*. Pollery alarmovaly každý sám za sebe.
///     ⭐ DK5: poller, který je JEDINÝM zdrojem s daty, alarmovat nepřestane.
///   M12: přepnutí účtu mezi fetchem a insertem ⇒ zápis/alarm pod cizím
///     účtem; `userId` natvrdo 1.
///   INT01 + NEW06 (Q16 B): LLU účet, který sleduje víc lidí, pouštěl do
///     alarmů i dávky PRVNÍHO člověka v seznamu. Majitel: *„je to celé
///     postavené na tom, že jeden LibreLinkUp účet = jeden člověk, ale pokud
///     to umíme řešit → řešme to"*.
///   MCG02: odpojení nechalo zrcadlo `bg_llu_*` a o selhání serveru mlčelo.
///   MCG04 (Q17 A): volba „Pouze BLE" se schovává.
///
/// PROČ BY TO NA KÓDU PŘED 25. 9. SPADLO — viz záznam
/// `docs/audit-realizace-2026-09-25/vlny/zaznamy/V1-B.md` (u každého testu).
///
///     cd mobile && flutter test test/core/services/pollery_priorita_llu_2026_09_25_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_libre_page.dart';
import 'package:mobile/presentation/pages/settings/settings_cubit.dart';

import '../../helpers/mock_user_settings_service.dart';

// ─── Pomocníci ────────────────────────────────────────────────────────────

/// „Teď" zaokrouhlené na celé sekundy (Abbott i Dexcom posílají sekundy).
DateTime _ted() => DateTime.fromMillisecondsSinceEpoch(
      (DateTime.now().millisecondsSinceEpoch ~/ 1000) * 1000,
    );

GlucoseReadingRow _row(
  String source,
  double value,
  DateTime ts, {
  int userId = 1,
}) =>
    GlucoseReadingRow(
      localId: 0,
      localUuid: '$source-${ts.millisecondsSinceEpoch}',
      userId: userId,
      value: value,
      timestamp: ts,
      source: source,
      isCalibration: false,
      isDeleted: false,
      syncStatus: 'synced',
      createdAtLocal: ts,
      updatedAtLocal: ts,
    );

/// Lokální DB na oko (jen metody, které pollery volají).
class _FakeDao extends Fake implements GlucoseReadingDao {
  _FakeDao([List<GlucoseReadingRow>? seed])
      : rows = <GlucoseReadingRow>[...?seed];

  final List<GlucoseReadingRow> rows;
  final List<GlucoseReadingsTableCompanion> inserted =
      <GlucoseReadingsTableCompanion>[];

  /// Zavolá se PO n-tém insertu (n od 1).
  void Function(int n)? onInsert;

  /// Zavolá se při dotazu na existenci (simulace přepnutí účtu „mezi").
  void Function()? onExists;

  @override
  Future<bool> existsByTimestamp(DateTime timestamp) async {
    onExists?.call();
    return rows.any((r) => r.timestamp.isAtSameMomentAs(timestamp));
  }

  @override
  Future<bool> existsByTimestampAndSource(
    DateTime timestamp,
    String source,
  ) async {
    onExists?.call();
    return rows.any(
      (r) => r.timestamp.isAtSameMomentAs(timestamp) && r.source == source,
    );
  }

  @override
  Future<int> insertReading(GlucoseReadingsTableCompanion entry) async {
    inserted.add(entry);
    rows.add(
      _row(
        entry.source.value,
        entry.value.value,
        entry.timestamp.value,
        userId: entry.userId.value,
      ),
    );
    onInsert?.call(inserted.length);
    return inserted.length;
  }

  @override
  Future<List<GlucoseReadingRow>> getRecentForArbitration({
    Duration lookback = const Duration(minutes: 45),
    int limit = 200,
  }) async {
    final cutoff = DateTime.now().subtract(lookback);
    final out = rows.where((r) => !r.timestamp.isBefore(cutoff)).toList();
    out.sort((a, b) => b.timestamp.compareTo(a.timestamp));
    return out.take(limit).toList();
  }
}

typedef _Route = (int, Object?) Function(RequestOptions o);

/// HTTP na oko (Abbott / Dexcom / náš server).
class _FakeHttp implements HttpClientAdapter {
  _FakeHttp(this.route);

  final _Route route;
  final List<String> calls = <String>[];
  final List<Object?> bodies = <Object?>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    calls.add('${options.method} ${options.path}');
    bodies.add(options.data);
    final (status, body) = route(options);
    final text = body is String ? body : jsonEncode(body);
    return ResponseBody.fromString(
      text,
      status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

Dio _dio(_FakeHttp http, {String baseUrl = 'https://api-eu.libreview.io'}) {
  final dio = Dio(BaseOptions(baseUrl: baseUrl));
  dio.httpClientAdapter = http;
  return dio;
}

/// Záznam volání alarmu.
class _Alarm {
  _Alarm(this.value, this.trend, this.ts, this.sourceId);
  final double value;
  final double? trend;
  final DateTime? ts;
  final String? sourceId;
}

CgmAlarmSink _recorder(List<_Alarm> into) => (
      double value, {
      double? trendMmolPerMin,
      DateTime? readingTimestamp,
      String? sourceId,
    }) async {
      into.add(_Alarm(value, trendMmolPerMin, readingTimestamp, sourceId));
    };

// ─── Abbott na oko ────────────────────────────────────────────────────────

Map<String, dynamic> _gm(double mmol, DateTime ts) => <String, dynamic>{
      'GlucoseUnits': 0,
      'Value': mmol,
      'ValueInMgPerDl': mmol * 18.0, // 18,0: majitel 27. 10. 2026
      // UTC ISO ⇒ parser vrátí absolutní okamžik (nezávisle na zóně stroje).
      'Timestamp': ts.toUtc().toIso8601String(),
      'TrendArrow': 3,
    };

Map<String, dynamic> _conn(
  String id,
  String first,
  String last,
  double mmol,
  DateTime ts,
) =>
    <String, dynamic>{
      'patientId': id,
      'firstName': first,
      'lastName': last,
      'glucoseMeasurement': _gm(mmol, ts),
    };

final RegExp _graphRe = RegExp(r'/llu/connections/([^/]+)/graph');

/// Abbott: login + seznam lidí + graf podle `patientId`.
_Route _abbott(List<Map<String, dynamic>> connections) => (RequestOptions o) {
      if (o.path.endsWith('/llu/auth/login')) {
        return (
          200,
          <String, dynamic>{
            'data': <String, dynamic>{
              'authTicket': <String, dynamic>{'token': 'tok'},
              'user': <String, dynamic>{'id': 'llu-user-1'},
            },
          },
        );
      }
      if (o.path.endsWith('/llu/connections')) {
        return (200, <String, dynamic>{'data': connections});
      }
      final m = _graphRe.firstMatch(o.path);
      if (m != null) {
        final id = m.group(1);
        for (final c in connections) {
          if (c['patientId'] == id) {
            return (
              200,
              <String, dynamic>{
                'data': <String, dynamic>{
                  'connection': <String, dynamic>{
                    'glucoseMeasurement': c['glucoseMeasurement'],
                  },
                  'graphData': <dynamic>[],
                },
              },
            );
          }
        }
        return (404, <String, dynamic>{'message': 'not found'});
      }
      return (404, <String, dynamic>{});
    };

const String _email = 'pacient-a@example.test';
const String _ty = 'ty-0001';
const String _kamarad = 'kamarad-0002';

// ─── Dexcom na oko ────────────────────────────────────────────────────────

const String _dexAccount = '12345678-1234-1234-1234-123456789abc';

_Route _dexcom(List<(DateTime, int)> points) => (RequestOptions o) {
      if (o.path.contains('LoginPublisherAccountById')) {
        return (200, '"aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"');
      }
      if (o.path.contains('ReadPublisherLatestGlucoseValues')) {
        return (
          200,
          jsonEncode(<Map<String, dynamic>>[
            for (final p in points)
              <String, dynamic>{
                'WT': 'Date(${p.$1.millisecondsSinceEpoch})',
                'Value': p.$2,
              },
          ]),
        );
      }
      return (404, '');
    };

// ─── Nastavení na oko (cubit) ─────────────────────────────────────────────

class _MockAuthRepository extends Mock implements AuthRepository {}

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

/// Kategorie trendového alarmu — jen „rychlé" větve `checkGlucoseAlarm`
/// (výchozí prahy z [PrefKeys]).
String _kategorie(double? trend) {
  if (trend == null) return 'nic';
  if (trend > PrefKeys.defaultRapidRiseThreshold) return 'rychlý vzestup';
  if (trend < -PrefKeys.defaultRapidFallThreshold) return 'rychlý pokles';
  return 'pomalu';
}

/// Libre po 60 s, od nejnovějšího: 5,0 · 5,0 · 5,3 · … · 7,1.
/// ⚠️ Poslední dva body jsou stejné ⇒ dvoubodový výpočet řekne 0.
const List<double> _pokles = <double>[
  5.0,
  5.0,
  5.3,
  5.6,
  5.9,
  6.2,
  6.5,
  6.8,
  7.1,
];

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  // ═════════════════════════════════════════════════════════════════════
  group('M04 (Q0 A) — popředí počítá rychlost stejně jako pozadí', () {
    test('kontrola testu: dvoubodový výpočet (do 25. 9.) o tomtéž poklesu '
        'mlčí', () {
      // Přesně vzorec, který stál v obou pollerech:
      // trend = (reading.value − prevReading.value) / dtMinutes
      final stary = (_pokles[0] - _pokles[1]) / 1;
      expect(_kategorie(stary), 'pomalu');
    });

    test('⭐ tentýž pokles v popředí i na pozadí ⇒ ⏬ rychlý pokles v obou',
        () {
      final t0 = _ted().subtract(const Duration(seconds: 30));
      final times = <DateTime>[
        for (var i = 0; i < _pokles.length; i++)
          t0.subtract(Duration(minutes: i)),
      ];

      // Pozadí (`_bgSyncCGM`): trendRateForAlarm nad řadou vybraného zdroje.
      final pozadi = trendRateForAlarm(times, _pokles);

      // Popředí: stejné body, první je „právě stažený".
      final popredi = ForegroundCgmAlarm.decide(
        pollerSourceId: LibreLinkUpService.alarmSourceId,
        pollerSourceValue: LibreLinkUpService.sourceValue,
        readingValue: _pokles[0],
        readingTimestamp: times[0],
        recentRows: <CgmRowLike>[
          for (var i = 1; i < _pokles.length; i++)
            CgmRowLike(
              source: LibreLinkUpService.sourceValue,
              value: _pokles[i],
              timestamp: times[i],
            ),
        ],
        now: t0.add(const Duration(seconds: 30)),
      );

      expect(popredi.drives, isTrue);
      expect(pozadi, isNotNull);
      expect(popredi.trend, closeTo(pozadi!, 1e-9));
      expect(_kategorie(pozadi), 'rychlý pokles');
      expect(_kategorie(popredi.trend), 'rychlý pokles');
    });

    test('⭐ NOC/popředí: Libre poller (čerstvě spuštěný) ⇒ alarm dostane '
        'rychlost „3 proti 3" z řady v DB', () async {
      final t0 = _ted().subtract(const Duration(seconds: 30));
      final dao = _FakeDao(<GlucoseReadingRow>[
        for (var i = 1; i < _pokles.length; i++)
          _row('libre_api', _pokles[i], t0.subtract(Duration(minutes: i))),
      ]);
      final http = _FakeHttp(
        _abbott(<Map<String, dynamic>>[
          _conn(_ty, 'Jana', 'Č', _pokles[0], t0),
        ]),
      );
      final svc = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      expect(await svc.login(_email, 'x'), isTrue);
      expect(await svc.fetchConnections(), isTrue);
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(alarmy, hasLength(1));
      expect(alarmy.single.trend, isNotNull);
      expect(_kategorie(alarmy.single.trend), 'rychlý pokles');
      expect(alarmy.single.sourceId, 'libre_linkup');
    });

    test('Dexcom (řídký, 5 min): popředí = pozadí', () {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final hodnoty = <double>[4.5, 6.0, 7.5];
      final times = <DateTime>[
        for (var i = 0; i < hodnoty.length; i++)
          t0.subtract(Duration(minutes: 5 * i)),
      ];
      final pozadi = trendRateForAlarm(times, hodnoty);
      final popredi = ForegroundCgmAlarm.decide(
        pollerSourceId: DexcomShareService.alarmSourceId,
        pollerSourceValue: 'dexcom_share',
        readingValue: hodnoty[0],
        readingTimestamp: times[0],
        recentRows: <CgmRowLike>[
          for (var i = 1; i < hodnoty.length; i++)
            CgmRowLike(
              source: 'dexcom_share',
              value: hodnoty[i],
              timestamp: times[i],
            ),
        ],
        now: t0,
      );
      expect(popredi.trend, closeTo(pozadi!, 1e-9));
      expect(_kategorie(popredi.trend), 'rychlý pokles');
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('K2-1 / K3-1 / DK2 — poller alarmuje jen za vybraný senzor', () {
    Future<void> prioritaDexcom() async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.cgmPriorityMode: 'prefer',
        PrefKeys.cgmPreferredSource: 'dexcom_share',
      });
    }

    test('⭐ priorita Dexcom (5,5 před 2 min), Libre poller dostane 3,2 ⇒ '
        'z Libre alarm NEVZNIKNE (vědomý důsledek K3-1)', () async {
      await prioritaDexcom();
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final dao = _FakeDao(<GlucoseReadingRow>[
        _row('dexcom_share', 5.5, t0.subtract(const Duration(minutes: 1))),
      ]);
      final http = _FakeHttp(
        _abbott(<Map<String, dynamic>>[_conn(_ty, 'L', 'C', 3.2, t0)]),
      );
      final svc = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      await svc.login(_email, 'x');
      await svc.fetchConnections();
      await svc.debugPollOnce();
      svc.stopPolling();

      // Data se ULOŽÍ (nic nezmizí potichu) — jen se podle nich nealarmuje.
      expect(dao.inserted.map((e) => e.value.value), <double>[3.2]);
      expect(alarmy, isEmpty);
    });

    test('⭐ priorita Dexcom, Dexcom poller dostane 3,2 ⇒ alarm (dexcom_share)',
        () async {
      await prioritaDexcom();
      final t0 = _ted().subtract(const Duration(minutes: 1));
      // Libre má NOVĚJŠÍ bod 6,0 — v režimu priority to nevadí.
      final dao = _FakeDao(<GlucoseReadingRow>[
        _row('libre_api', 6.0, t0.add(const Duration(seconds: 30))),
      ]);
      final http = _FakeHttp(
        _dexcom(<(DateTime, int)>[
          (t0, 58), // 3,2 mmol/L
          (t0.subtract(const Duration(minutes: 5)), 62),
        ]),
      );
      final svc = DexcomShareService(
        dio: _dio(http, baseUrl: ''),
        glucoseDao: dao,
      );
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      expect(await svc.login(_dexAccount, 'x'), isTrue);
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(alarmy, hasLength(1));
      expect(alarmy.single.value, closeTo(58 / 18.0, 1e-9));
      expect(alarmy.single.sourceId, 'dexcom_share');
    });

    test('⭐ DK5 NOC: priorita Dexcom, ale Dexcom 40 min mlčí ⇒ Libre 3,2 '
        'ALARMUJE (K3-1)', () async {
      await prioritaDexcom();
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final dao = _FakeDao(<GlucoseReadingRow>[
        _row('dexcom_share', 5.5, t0.subtract(const Duration(minutes: 40))),
      ]);
      final http = _FakeHttp(
        _abbott(<Map<String, dynamic>>[_conn(_ty, 'L', 'C', 3.2, t0)]),
      );
      final svc = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      await svc.login(_email, 'x');
      await svc.fetchConnections();
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(alarmy, hasLength(1));
      expect(alarmy.single.value, 3.2);
      expect(alarmy.single.sourceId, 'libre_linkup');
    });

    test('⭐ DK5: Libre je JEDINÝ zdroj (priorita Dexcom nastavená, Dexcom '
        'nikdy nic) ⇒ Libre 3,2 alarmuje', () async {
      await prioritaDexcom();
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final dao = _FakeDao();
      final http = _FakeHttp(
        _abbott(<Map<String, dynamic>>[_conn(_ty, 'L', 'C', 3.2, t0)]),
      );
      final svc = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      await svc.login(_email, 'x');
      await svc.fetchConnections();
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(alarmy.map((a) => a.value), <double>[3.2]);
    });

    test('⭐ DK5: Dexcom jediný zdroj, priorita Libre ⇒ Dexcom alarmuje',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.cgmPriorityMode: 'prefer',
        PrefKeys.cgmPreferredSource: 'libre_linkup',
      });
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final dao = _FakeDao();
      final http = _FakeHttp(_dexcom(<(DateTime, int)>[(t0, 58)]));
      final svc = DexcomShareService(
        dio: _dio(http, baseUrl: ''),
        glucoseDao: dao,
      );
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      await svc.login(_dexAccount, 'x');
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(alarmy, hasLength(1));
      expect(alarmy.single.sourceId, 'dexcom_share');
    });

    test('fail-open: rozbitá DB ⇒ výběr jen z bodu pollera ⇒ alarmuje', () {
      final t0 = _ted();
      final d = ForegroundCgmAlarm.decide(
        pollerSourceId: LibreLinkUpService.alarmSourceId,
        pollerSourceValue: LibreLinkUpService.sourceValue,
        readingValue: 3.2,
        readingTimestamp: t0,
        preference: const CgmSourcePreference(
          mode: CgmPriorityMode.prefer,
          preferredId: 'dexcom_share',
        ),
        now: t0,
      );
      expect(d.drives, isTrue);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('M12 — generace účtu a userId', () {
    test('⭐ Dexcom: přepnutí účtu po 5. insertu ⇒ zbytek se nezapíše, '
        'stream ani alarm se nespustí', () async {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final body = <(DateTime, int)>[
        for (var i = 0; i < 8; i++)
          (t0.subtract(Duration(minutes: 5 * i)), 100 + i),
      ];
      final dao = _FakeDao()
        ..onInsert = (n) {
          if (n == 5) AccountScope.bumpGeneration('test_prepnuti');
        };
      final svc = DexcomShareService(
        dio: _dio(_FakeHttp(_dexcom(body)), baseUrl: ''),
        glucoseDao: dao,
      );
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);
      final stream = <double>[];
      final sub = svc.glucoseStream.listen((r) => stream.add(r.value));

      await svc.login(_dexAccount, 'x');
      await svc.debugPollOnce();
      svc.stopPolling();
      await sub.cancel();

      expect(dao.inserted, hasLength(5));
      expect(alarmy, isEmpty);
      expect(stream, isEmpty);
    });

    test('⭐ Libre: přepnutí účtu mezi fetchem a insertem ⇒ nic se nezapíše '
        'a nealarmuje', () async {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final dao = _FakeDao()
        ..onExists = () => AccountScope.bumpGeneration('test_prepnuti');
      final svc = LibreLinkUpService(
        dio: _dio(
          _FakeHttp(
            _abbott(<Map<String, dynamic>>[_conn(_ty, 'L', 'C', 3.2, t0)]),
          ),
        ),
        glucoseDao: dao,
      );
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      await svc.login(_email, 'x');
      await svc.fetchConnections();
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dao.inserted, isEmpty);
      expect(alarmy, isEmpty);
    });

    test('⭐ zápis nese userId AKTIVNÍHO účtu (ne natvrdo 1)', () async {
      final scope = AccountScope();
      await scope.setActiveAccountUserId(42);
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final dao = _FakeDao();
      final svc = LibreLinkUpService(
        dio: _dio(
          _FakeHttp(
            _abbott(<Map<String, dynamic>>[_conn(_ty, 'L', 'C', 7.0, t0)]),
          ),
        ),
        glucoseDao: dao,
        accountScope: scope,
      );
      svc.alarmSink = _recorder(<_Alarm>[]);
      await svc.login(_email, 'x');
      await svc.fetchConnections();
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dao.inserted.single.userId.value, 42);

      final dex = DexcomShareService(
        dio: _dio(_FakeHttp(_dexcom(<(DateTime, int)>[(t0, 120)])),
            baseUrl: '',),
        glucoseDao: dao,
        accountScope: scope,
      );
      dex.alarmSink = _recorder(<_Alarm>[]);
      await dex.login(_dexAccount, 'x');
      await dex.debugPollOnce();
      dex.stopPolling();
      expect(dao.inserted.last.userId.value, 42);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('INT01 (Q16 B) — jeden LLU účet = jeden člověk', () {
    test('pickLluConnection: pořadí nerozhoduje, zmizelý se nenahradí', () {
      final t = _ted();
      final lidi = <Map<String, dynamic>>[
        _conn(_kamarad, 'Karel', 'Novák', 3.2, t),
        _conn(_ty, 'Jana', 'Černá', 9.0, t),
      ];
      final ok = pickLluConnection(lidi, storedPatientId: _ty);
      expect(ok.status, LluPatientStatus.ok);
      expect(ok.connection!['patientId'], _ty);

      expect(
        pickLluConnection(lidi, storedPatientId: 'zmizely').status,
        LluPatientStatus.missing,
      );
      expect(pickLluConnection(lidi).status, LluPatientStatus.selectionRequired);
      expect(
        pickLluConnection(lidi, explicitPatientId: 'nikdo').status,
        LluPatientStatus.notFound,
      );
      expect(
        pickLluConnection(<Map<String, dynamic>>[lidi.last]).connection!['patientId'],
        _ty,
      );
      expect(lluInitials('Jana', 'Černá'), 'J. Č.');
      expect(lluInitials('', ''), '?');
    });

    test('⭐ NOC: Abbott vrátí [kamarád 3,2, ty 9,0], uložený jsi ty ⇒ '
        'uloží se 9,0, žádný hypo alarm, uložené ID se nepřepíše', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        LibreLinkUpService.prefBgPatientId: _ty,
      });
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final http = _FakeHttp(
        _abbott(<Map<String, dynamic>>[
          _conn(_kamarad, 'Karel', 'Novák', 3.2, t0),
          _conn(_ty, 'Jana', 'Černá', 9.0, t0),
        ]),
      );
      final dao = _FakeDao();
      final svc = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      await svc.login(_email, 'x');
      expect(await svc.fetchConnections(), isTrue);
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dao.inserted.map((e) => e.value.value), <double>[9.0]);
      expect(alarmy.where((a) => a.value < 3.9), isEmpty);
      expect(http.calls.where((c) => c.contains(_kamarad)), isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(LibreLinkUpService.prefBgPatientId), _ty);
      expect(svc.lastReading!.value, 9.0);
    });

    test('⭐ uložený člověk v účtu chybí ⇒ nic se neuloží, stav „chybí", '
        'ID se nepřepíše, Libre není živý zdroj', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        LibreLinkUpService.prefBgPatientId: 'zmizely-0009',
      });
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final http = _FakeHttp(
        _abbott(<Map<String, dynamic>>[
          _conn(_kamarad, 'Karel', 'Novák', 3.2, t0),
          _conn(_ty, 'Jana', 'Černá', 9.0, t0),
        ]),
      );
      final dao = _FakeDao();
      final svc = LibreLinkUpService(dio: _dio(http), glucoseDao: dao);
      final alarmy = <_Alarm>[];
      svc.alarmSink = _recorder(alarmy);

      await svc.login(_email, 'x');
      expect(await svc.fetchConnections(), isFalse);
      expect(svc.patientStatus, LluPatientStatus.missing);
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dao.inserted, isEmpty);
      expect(alarmy, isEmpty);
      expect(http.calls.where((c) => c.contains('/graph')), isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(LibreLinkUpService.prefBgPatientId), 'zmizely-0009');
      expect(prefs.getBool(CgmSourceRegistry.prefLluPatientMissingKey), isTrue);
      final zive = await CgmSourceRegistry.liveSourceLabels(
        settings: createMockUserSettingsService(),
        prefs: prefs,
      );
      expect(zive, isNot(contains('Libre')));
    });

    test('⭐ připojení účtu se 2 lidmi bez volby ⇒ výběr, NIC se neuloží '
        'ani nepošle na server', () async {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final abbott = _FakeHttp(
        _abbott(<Map<String, dynamic>>[
          _conn(_kamarad, 'Karel', 'Novák', 3.2, t0),
          _conn(_ty, 'Jana', 'Černá', 9.0, t0),
        ]),
      );
      final server = _FakeHttp((o) => (200, <String, dynamic>{}));
      final svc = LibreLinkUpService(dio: _dio(abbott))
        ..serverDio = _dio(server, baseUrl: 'https://server.test');

      final r = await svc.connectWithResult(_email, 'x');

      expect(r.outcome, LluConnectOutcome.selectionRequired);
      expect(r.needsPatientChoice, isTrue);
      expect(r.patients.map((p) => p.patientId), <String>[_kamarad, _ty]);
      expect(r.patients.map((p) => p.initials), <String>['K. N.', 'J. Č.']);
      expect(svc.isPolling, isFalse);
      expect(server.calls, isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(LibreLinkUpService.prefBgPatientId), isNull);
    });

    test('⭐ připojení se zvoleným člověkem ⇒ jen on + patient_id na server',
        () async {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final abbott = _FakeHttp(
        _abbott(<Map<String, dynamic>>[
          _conn(_kamarad, 'Karel', 'Novák', 3.2, t0),
          _conn(_ty, 'Jana', 'Černá', 9.0, t0),
        ]),
      );
      final server = _FakeHttp((o) => (200, <String, dynamic>{}));
      final svc = LibreLinkUpService(dio: _dio(abbott))
        ..serverDio = _dio(server, baseUrl: 'https://server.test');

      final r = await svc.connectWithResult(_email, 'x', patientId: _ty);
      svc.stopPolling();

      expect(r.ok, isTrue);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(LibreLinkUpService.prefBgPatientId), _ty);
      expect(prefs.getString(LibreLinkUpService.prefPatientConfirmedId), _ty);
      final push = server.bodies.first as Map;
      expect(push['patient_id'], _ty);
      expect(svc.lastReading!.value, 9.0);
    });

    test('server 409 LLU_MULTIPLE_PATIENTS se pozná podle body.error, '
        'ne podle HTTP kódu', () {
      expect(
        lluServerErrorCode(<String, dynamic>{
          'error': 'LLU_MULTIPLE_PATIENTS',
          'patients': <dynamic>[],
          'status_code': 409,
        }),
        'LLU_MULTIPLE_PATIENTS',
      );
      expect(
        lluServerErrorCode('{"error":"VALIDATION_ERROR","status_code":422}'),
        'VALIDATION_ERROR',
      );
      expect(
        lluServerErrorCode(<String, dynamic>{
          'detail': <String, dynamic>{'error': 'LLU_PATIENT_NOT_FOUND'},
        }),
        'LLU_PATIENT_NOT_FOUND',
      );
      expect(lluServerErrorCode('<html>'), isNull);
      final p = LluPatientOption.fromServer(
        const <String, dynamic>{'patient_id': _ty, 'initials': 'J. Č.'},
      );
      expect(p.label, 'J. Č.');
    });

    test('⭐ Nastavení: bez výběru se NEULOŽÍ ani e-mail/heslo; po výběru '
        'ano a jen zvolený člověk', () async {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final svc = LibreLinkUpService(
        dio: _dio(
          _FakeHttp(
            _abbott(<Map<String, dynamic>>[
              _conn(_kamarad, 'Karel', 'Novák', 3.2, t0),
              _conn(_ty, 'Jana', 'Černá', 9.0, t0),
            ]),
          ),
        ),
      );
      final settings = createMockUserSettingsService();
      final profile = _MockProfileRepository();
      when(() => profile.updateProfile(any()))
          .thenAnswer((_) async => <String, dynamic>{});
      final cubit = SettingsCubit(
        settingsService: settings,
        authRepository: _MockAuthRepository(),
        appSettingsNotifier: _MockAppSettingsNotifier(),
        lluService: svc,
        profileRepository: profile,
      );

      final r1 = await cubit.lluLogin(_email, 'heslo');
      expect(r1.needsPatientChoice, isTrue);
      verifyNever(() => settings.setLluEmail(any()));
      verifyNever(() => settings.setLluPassword(any()));

      final r2 = await cubit.lluChoosePatient(_ty);
      svc.stopPolling();
      expect(r2.ok, isTrue);
      verify(() => settings.setLluEmail(_email)).called(1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(LibreLinkUpService.prefBgPatientId), _ty);
      await cubit.close();
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('MCG02 — odpojení uklidí zrcadlo a řekne pravdu o serveru', () {
    Future<LibreLinkUpService> pripojeny(_FakeHttp server) async {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final svc = LibreLinkUpService(
        dio: _dio(
          _FakeHttp(
            _abbott(<Map<String, dynamic>>[_conn(_ty, 'L', 'C', 7.0, t0)]),
          ),
        ),
      )..serverDio = _dio(server, baseUrl: 'https://server.test');
      await svc.login(_email, 'x');
      await svc.fetchConnections();
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(BackgroundCgmService.prefLluAccountIdKey, 'acc');
      return svc;
    }

    test('⭐ disconnect ⇒ všechny bg_llu_* pryč, Libre není živý', () async {
      final svc = await pripojeny(_FakeHttp((o) => (200, <String, dynamic>{})));
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('bg_llu_auth_token'), isNotNull);
      expect(prefs.getString('bg_llu_patient_id'), _ty);

      final serverOk = await svc.disconnect();

      expect(serverOk, isTrue);
      for (final k in <String>[
        'bg_llu_auth_token',
        'bg_llu_region',
        'bg_llu_patient_id',
        BackgroundCgmService.prefLluAccountIdKey,
      ]) {
        expect(prefs.containsKey(k), isFalse, reason: k);
      }
      final zive = await CgmSourceRegistry.liveSourceLabels(
        settings: createMockUserSettingsService(),
        prefs: prefs,
      );
      expect(zive, isNot(contains('Libre')));
    });

    test('⭐ server DELETE 500 ⇒ disconnect vrátí false; znovu OK ⇒ true',
        () async {
      var kod = 500;
      final svc = await pripojeny(
        _FakeHttp((o) => (kod, <String, dynamic>{'error': 'X'})),
      );
      expect(await svc.disconnect(), isFalse);
      kod = 200;
      expect(await svc.retryServerDisconnect(), isTrue);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('UI — MCG04 + NEW06 + výběr člověka + MCG02', () {
    Widget app(Widget child) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: SingleChildScrollView(child: child)),
        );

    SettingsCubit cubitPro(LibreLinkUpService svc) => SettingsCubit(
          settingsService: createMockUserSettingsService(),
          authRepository: _MockAuthRepository(),
          appSettingsNotifier: _MockAppSettingsNotifier(),
          lluService: svc,
          profileRepository: _MockProfileRepository(),
        );

    testWidgets('⭐ připojování: upozornění „jeden účet = jeden člověk", '
        'volba BLE není', (tester) async {
      final cubit = cubitPro(LibreLinkUpService());
      await tester.runAsync(cubit.loadSettings);
      await tester.pumpWidget(
        app(
          BlocProvider<SettingsCubit>.value(
            value: cubit,
            child: const LibreConnectionSection(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(
        find.text(
          lookupAppLocalizations(const Locale('cs'))
              .sensorLibreOnePersonWarning,
        ),
        findsOneWidget,
      );
      expect(find.textContaining('BLE'), findsNothing);
      expect(
        find.text('Libre přes LibreLinkUp (potřebuje internet)'),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox.shrink());
      await cubit.close();
    });

    testWidgets('⭐ výběr člověka: bez volby nejde potvrdit, zrušit = null, '
        'volba = patientId', (tester) async {
      String? vysledek = 'nezavolano';
      final lidi = <LluPatientOption>[
        const LluPatientOption(
          patientId: _kamarad,
          initials: 'K. N.',
          displayName: 'Karel Novák',
        ),
        const LluPatientOption(
          patientId: _ty,
          initials: 'J. Č.',
          displayName: 'Jana Černá',
        ),
      ];
      await tester.pumpWidget(
        app(
          Builder(
            builder: (context) => TextButton(
              onPressed: () async {
                vysledek = await showLluPatientChoiceDialog(context, lidi);
              },
              child: const Text('otevřít'),
            ),
          ),
        ),
      );

      await tester.tap(find.text('otevřít'));
      await tester.pumpAndSettle();
      expect(
        find.text(
          lookupAppLocalizations(const Locale('cs'))
              .sensorLibreOnePersonWarning,
        ),
        findsOneWidget,
      );
      expect(find.text('Karel Novák'), findsOneWidget);
      // Bez volby je „Sledovat" vypnuté.
      await tester.tap(find.text('Sledovat'));
      await tester.pumpAndSettle();
      expect(find.text('Karel Novák'), findsOneWidget);
      await tester.tap(find.text('Zrušit'));
      await tester.pumpAndSettle();
      expect(vysledek, isNull);

      await tester.tap(find.text('otevřít'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey<String>('llu_patient_$_ty')));
      await tester.pump();
      await tester.tap(find.text('Sledovat'));
      await tester.pumpAndSettle();
      expect(vysledek, _ty);
    });

    testWidgets('⭐ MCG02: server se nepodaří odpojit ⇒ hláška + Zkusit znovu',
        (tester) async {
      final t0 = _ted().subtract(const Duration(minutes: 1));
      final svc = LibreLinkUpService(
        dio: _dio(
          _FakeHttp(
            _abbott(<Map<String, dynamic>>[_conn(_ty, 'L', 'C', 7.0, t0)]),
          ),
        ),
      )..serverDio = _dio(
          _FakeHttp((o) => (500, <String, dynamic>{'error': 'X'})),
          baseUrl: 'https://server.test',
        );
      await tester.runAsync(() => svc.login(_email, 'x'));
      final cubit = cubitPro(svc);
      await tester.runAsync(cubit.loadSettings);

      await tester.pumpWidget(
        app(
          BlocProvider<SettingsCubit>.value(
            value: cubit,
            child: const LibreConnectionSection(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final odhlasit =
          lookupAppLocalizations(const Locale('cs')).settingsLluLogout;
      await tester.tap(find.text(odhlasit));
      await tester.pumpAndSettle();

      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(find.text(cs.sensorLibreServerDisconnectFailed), findsOneWidget);
      expect(find.text(cs.sensorLibreRetry), findsOneWidget);

      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump(const Duration(seconds: 11));
      await cubit.close();
    });
  });
}
