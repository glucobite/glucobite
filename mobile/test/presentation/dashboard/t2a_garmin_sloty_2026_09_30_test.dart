/// ════════════════════════════════════════════════════════════════════════
/// T2-A (T1-06 / T1-07 / O3 A, 30. 9. 2026) — Garmin karta se 4 sloty.
///
/// Kontrakt: `docs/tester1/KONTRAKT-GARMIN-METRIKY.md` (`dashboard_metrics`).
///
/// Dnes spadne: `GarminCiqDashboardCard`, `GarminCIQData.metric` ani blok
/// `dashboard_metrics` neexistují; karta měla natvrdo TF / „🔋 Body Battery" /
/// stres / kroky a stáří „⚠ před 54min".
///
/// MUTACE, které test chytí:
///   • `null` hodnota ⇒ 0 (místo „—") ⇒ test 2,
///   • `day_total` bez kontroly dne ⇒ test 3 (ukázalo by včerejších 8123),
///   • fallback na starý backend vypnutý ⇒ test 4,
///   • poškozená položka shodí kartu ⇒ test 5,
///   • zpátky „🔋" / „před Nmin" ⇒ testy 1 a 6.
///
///     cd mobile && flutter test test/presentation/dashboard/t2a_garmin_sloty_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/garmin_slots_card.dart';

/// „Teď" v MÍSTNÍM čase — všechny časy se odvozují od něj, takže test
/// nezávisí na časové zóně stroje.
final DateTime _now = DateTime(2026, 9, 29, 12, 0);

String _iso(DateTime local) => local.toUtc().toIso8601String();

Map<String, dynamic> _m(
  num? value, {
  Duration ago = const Duration(minutes: 2),
  DateTime? at,
  String unit = '',
  String kind = 'sample',
}) {
  final measured = at ?? _now.subtract(ago);
  return <String, dynamic>{
    'value': value,
    'measured_at': value == null ? null : _iso(measured),
    'age_seconds':
        value == null ? null : _now.difference(measured).inSeconds,
    'unit': unit,
    'kind': kind,
  };
}

/// Odpověď nového serveru (kontrakt kap. 7), upravená na [_now].
Map<String, dynamic> _novyServer({
  Map<String, dynamic> override = const <String, dynamic>{},
  Duration newest = const Duration(minutes: 2),
}) {
  final dm = <String, dynamic>{
    'heart_rate': _m(64, unit: 'bpm'),
    'body_battery': _m(55, ago: const Duration(minutes: 90), unit: 'score'),
    'stress': _m(22, ago: const Duration(minutes: 12), unit: 'score'),
    'steps': _m(8123, unit: 'steps', kind: 'day_total'),
    'resting_heart_rate': _m(
      52,
      ago: const Duration(hours: 5),
      unit: 'bpm',
      kind: 'avg_7d',
    ),
    'calories': _m(1834, unit: 'kcal', kind: 'day_total'),
    'floors': _m(0, unit: 'floors', kind: 'day_total'),
    'active_minutes': _m(42, unit: 'min', kind: 'day_total'),
    'respiration': _m(14.5, unit: 'breaths/min'),
    'spo2': _m(null, unit: '%'),
    'distance': _m(6120, unit: 'm', kind: 'day_total'),
    'neznama_budouci_metrika': _m(1),
    ...override,
  };
  return <String, dynamic>{
    'timestamp': _iso(_now.subtract(newest)),
    'heart_rate': 64,
    'body_battery': null,
    'stress': 22,
    'steps': 8123,
    'source': 'garmin_ciq',
    'dashboard_metrics': dm,
    'dashboard_metrics_as_of': _iso(_now),
  };
}

GarminCIQData _data(Map<String, dynamic> json) =>
    GarminCIQData.fromJson(json, receivedAt: _now);

Widget _host(
  GarminCIQData data, {
  List<String> slots = GarminMetricKeys.defaultSlots,
  bool paused = false,
}) =>
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: Padding(
          padding: const EdgeInsets.all(16),
          child: GarminCiqDashboardCard(
            data: data,
            slots: slots,
            paused: paused,
            now: () => _now,
          ),
        ),
      ),
    );

void main() {
  testWidgets('1) ⭐ výchozí 4 sloty = dnešní TF, Body Battery, stres, kroky',
      (tester) async {
    await tester.pumpWidget(_host(_data(_novyServer())));
    await tester.pumpAndSettle();

    expect(find.textContaining('TF (tep)'), findsOneWidget);
    expect(find.textContaining('Body Battery (energie těla)'), findsOneWidget);
    expect(find.textContaining('Stres'), findsOneWidget);
    expect(find.textContaining('Kroky'), findsOneWidget);
    expect(find.text('64 bpm'), findsOneWidget);
    expect(find.text('55'), findsOneWidget, reason: 'index, ⛔ ne „55%"');
    expect(find.text('22 (Klidný)'), findsOneWidget);
    expect(find.text('8123'), findsOneWidget);
    // T1-07: ⛔ žádná baterie.
    expect(find.textContaining('🔋'), findsNothing);
    // Body Battery je o 88 min starší než hlavička ⇒ stáří u hodnoty.
    expect(find.text('před 1 h'), findsOneWidget);
    // Hlavička — čerstvá data.
    expect(find.text('před 2 min'), findsOneWidget);
  });

  testWidgets('2) ⛔ chybějící hodnota = „—", naměřená 0 = „0"',
      (tester) async {
    await tester.pumpWidget(
      _host(
        _data(_novyServer()),
        slots: const <String>['spo2', 'floors', 'respiration', 'distance'],
      ),
    );
    await tester.pumpAndSettle();

    final spo2 = find.byKey(const ValueKey<String>('garmin_slot_spo2'));
    expect(
      find.descendant(of: spo2, matching: find.text('—')),
      findsOneWidget,
    );
    expect(find.textContaining('0 %'), findsNothing);
    final floors = find.byKey(const ValueKey<String>('garmin_slot_floors'));
    expect(
      find.descendant(of: floors, matching: find.text('0')),
      findsOneWidget,
    );
    expect(find.text('14,5 /min'), findsOneWidget);
    expect(find.text('6,1 km'), findsOneWidget);
  });

  testWidgets('3) ⛔ včerejší day_total se nevydává za dnešní', (tester) async {
    final vcera = DateTime(_now.year, _now.month, _now.day - 1, 22, 30);
    await tester.pumpWidget(
      _host(
        _data(
          _novyServer(
            override: <String, dynamic>{
              'steps': _m(8123, at: vcera, unit: 'steps', kind: 'day_total'),
            },
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    final steps = find.byKey(const ValueKey<String>('garmin_slot_steps'));
    expect(
      find.descendant(of: steps, matching: find.text('8123')),
      findsNothing,
    );
    expect(
      find.descendant(of: steps, matching: find.text('—')),
      findsOneWidget,
    );
    expect(
      find.descendant(of: steps, matching: find.text('včera')),
      findsOneWidget,
    );
  });

  testWidgets('4) starý backend bez dashboard_metrics ⇒ ploché klíče, zbytek —',
      (tester) async {
    final json = <String, dynamic>{
      'timestamp': _iso(_now.subtract(const Duration(minutes: 3))),
      'heart_rate': 64,
      'body_battery': null,
      'stress': 22,
      'steps': 8123,
      'source': 'garmin_ciq',
      'metrics': <String, dynamic>{
        'body_battery': <String, dynamic>{
          'value': 55,
          'timestamp': _iso(_now.subtract(const Duration(minutes: 90))),
        },
      },
    };
    final data = _data(json);
    expect(data.hasDashboardMetrics, isFalse);
    expect(data.metric('heart_rate').value, 64);
    expect(data.metric('body_battery').value, 55);
    expect(data.metric('resting_heart_rate').isMissing, isTrue);

    await tester.pumpWidget(
      _host(
        data,
        slots: const <String>[
          'heart_rate',
          'body_battery',
          'resting_heart_rate',
          'steps',
        ],
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('64 bpm'), findsOneWidget);
    expect(find.text('55'), findsOneWidget);
    expect(find.text('8123'), findsOneWidget);
    final rhr =
        find.byKey(const ValueKey<String>('garmin_slot_resting_heart_rate'));
    expect(
      find.descendant(of: rhr, matching: find.text('—')),
      findsOneWidget,
    );
  });

  testWidgets('5) poškozená položka ⛔ neshodí kartu (= chybí)',
      (tester) async {
    final json = _novyServer(
      override: <String, dynamic>{
        'heart_rate': 'nesmysl',
        'stress': <String, dynamic>{
          'value': 30,
          'measured_at': 'včera odpoledne',
          'age_seconds': 60,
          'unit': 'score',
          'kind': 'sample',
        },
      },
    );
    final data = _data(json);
    expect(data.metric('heart_rate').isMissing, isTrue);
    expect(data.metric('stress').isMissing, isTrue);
    expect(data.metric('neznama_budouci_metrika').isMissing, isTrue);

    await tester.pumpWidget(_host(data));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('—'), findsNWidgets(2));
  });

  testWidgets('6) T1-07: hodinky 54 min mlčí ⇒ řekne proč, ne „před 54min"',
      (tester) async {
    await tester.pumpWidget(
      _host(_data(_novyServer(newest: const Duration(minutes: 54)))),
    );
    await tester.pumpAndSettle();
    expect(
      find.textContaining('hodinky neposlaly data 54 min'),
      findsOneWidget,
    );
    expect(find.textContaining('nejsou na ruce?'), findsOneWidget);

    // Pozastaveno ⇒ bez varování (M-05 beze změny).
    await tester.pumpWidget(
      _host(
        _data(_novyServer(newest: const Duration(minutes: 54))),
        paused: true,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('hodinky neposlaly data'), findsNothing);
  });

  test('7) záporné / chybějící stáří: nikdy záporné, bez času ⇒ chybí', () {
    final v = GarminMetricValue.fromJson('heart_rate', <String, dynamic>{
      'value': 70,
      'measured_at': _iso(_now),
      'age_seconds': -30,
      'unit': 'bpm',
      'kind': 'sample',
    });
    expect(v.ageSeconds, 0);
    final bezCasu = GarminMetricValue.fromJson('floors', const <String, dynamic>{
      'value': 3,
      'measured_at': null,
      'age_seconds': null,
      'unit': 'floors',
      'kind': 'day_total',
    });
    expect(bezCasu.isMissing, isTrue);
    expect(bezCasu.kind, 'day_total');
  });
}
