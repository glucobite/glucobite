// Denní přehled z náramků — co se smí a co se NESMÍ objevit na obrazovce.
//
// ⛔ TŘI VĚCI, KTERÉ TYHLE TESTY HLÍDAJÍ A KTERÉ SE NESMÍ „ZJEDNODUŠIT":
//   1. nula se vykreslí jako nula (den v posteli = 0 kroků je platný údaj),
//   2. chybějící hodnota se NIKDY nevykreslí jako pomlčka ani jako nula,
//   3. průměr SpO₂ se nikdy neukáže bez informace o počtu měření.
//
//   cd mobile && flutter test test/presentation/wearables/wearable_daily_section_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/wearable_daily.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/wearable_daily_section.dart';

Map<String, dynamic> _v(num value, String source) => <String, dynamic>{
      'value': value,
      'source': source,
      'source_label': source,
    };

/// Odpověď serveru s jedním dnem.
WearableDailyResponse _response({
  required Map<String, dynamic> metrics,
  Set<String> missing = const <String>{},
  Map<String, Map<String, int>> sources = const <String, Map<String, int>>{},
  Map<String, String> aggregation = const <String, String>{},
  String date = '2026-08-26',
}) {
  return WearableDailyResponse.fromJson(<String, dynamic>{
    'days': <dynamic>[
      <String, dynamic>{'date': date, 'metrics': metrics},
    ],
    'sources': sources,
    'aggregation': aggregation,
    'missing': missing.toList(),
  });
}

Future<void> _pump(WidgetTester tester, WearableDailyResponse response) async {
  await tester.pumpWidget(
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: SingleChildScrollView(
          child: WearableDailyList(response: response),
        ),
      ),
    ),
  );
  await tester.pump();
}

void main() {
  group('view-model: nula versus „neměřeno"', () {
    test('⭐ nula se ZOBRAZÍ jako nula (den v posteli má 0 kroků)', () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{'steps': _v(0, 'garmin')},
          sources: <String, Map<String, int>>{
            'steps': <String, int>{'garmin': 1},
          },
        ),
      );
      final row = view.groups
          .expand((g) => g.rows)
          .firstWhere((r) => r.metricKey == 'steps');
      expect(row.isMeasured, isTrue);
      expect(row.valueText, '0');
    });

    test('⛔ metriku, kterou nikdo nedodává, NEUKÁŽE jako řádek', () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{'steps': _v(4200, 'garmin')},
          missing: <String>{'hrv', 'readiness'},
          sources: <String, Map<String, int>>{
            'steps': <String, int>{'garmin': 1},
          },
        ),
      );
      final keys = view.groups.expand((g) => g.rows).map((r) => r.metricKey);
      expect(keys, isNot(contains('hrv')));
      expect(keys, isNot(contains('readiness')));
      // ⭐ ale POZITIVNÍ DETEKCE: řekne se to v patičce.
      expect(view.notMeasuredLabels, contains('HRV (variabilita tepu)'));
      expect(view.notMeasuredLabels, contains('Připravenost'));
    });

    test('metrika, kterou zdroj běžně dodává, ale tenhle den ne → „neměřeno"',
        () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{'steps': _v(4200, 'garmin')},
          // Kroky i klidový tep server historicky vyřešil, dnes je jen tep pryč.
          sources: <String, Map<String, int>>{
            'steps': <String, int>{'garmin': 3},
            'resting_hr': <String, int>{'oura': 2},
          },
        ),
      );
      final row = view.groups
          .expand((g) => g.rows)
          .firstWhere((r) => r.metricKey == 'resting_hr');
      expect(row.isMeasured, isFalse);
      // ⛔ Žádná hodnota — ani nula, ani pomlčka.
      expect(row.valueText, isNull);
    });

    test('skupina bez jediného řádku se vůbec nevykreslí', () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{'steps': _v(4200, 'garmin')},
          missing: <String>{
            'resting_hr', 'hrv', 'stress', 'body_battery_high',
            'body_battery_low', 'sleep_duration', 'sleep_score', 'readiness',
            'spo2_avg', 'spo2_min', 'spo2_measurements', 'respiration_avg',
            'respiration_min',
          },
          sources: <String, Map<String, int>>{
            'steps': <String, int>{'garmin': 1},
          },
        ),
      );
      expect(view.groups.map((g) => g.group), <dynamic>[
        anything,
      ]); // jen jedna skupina (Pohyb)
      expect(view.groups, hasLength(1));
    });

    test('neznámou metriku appka nezamlčí — zobrazí ji pod syrovým klíčem', () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{'nova_metrika': _v(7, 'garmin')},
        ),
      );
      final row = view.groups
          .expand((g) => g.rows)
          .firstWhere((r) => r.metricKey == 'nova_metrika');
      expect(row.valueText, '7');
      expect(row.source, 'garmin');
    });
  });

  group('view-model: zdroj u každé hodnoty', () {
    test('⭐ každá naměřená hodnota nese zdroj', () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{
            'steps': _v(4200, 'garmin'),
            'sleep_duration': _v(27720, 'oura'),
            'resting_hr': _v(52, 'oura'),
          },
        ),
      );
      final measured =
          view.groups.expand((g) => g.rows).where((r) => r.isMeasured);
      expect(measured, isNotEmpty);
      for (final row in measured) {
        expect(row.source, isNotNull, reason: row.metricKey);
        expect(row.sourceLabel, isNotNull, reason: row.metricKey);
        expect(row.sourceLabel, isNotEmpty, reason: row.metricKey);
      }
      expect(
        view.groups
            .expand((g) => g.rows)
            .firstWhere((r) => r.metricKey == 'sleep_duration')
            .sourceLabel,
        'Oura',
      );
    });
  });

  group('view-model: SpO₂ nikdy bez počtu měření', () {
    test('⭐ s počtem měření se počet ukáže u průměru', () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{
            'spo2_avg': _v(94.2, 'garmin'),
            'spo2_measurements': _v(128, 'garmin'),
          },
        ),
      );
      final rows = view.groups.expand((g) => g.rows).toList();
      final avg = rows.firstWhere((r) => r.metricKey == 'spo2_avg');
      expect(avg.note, contains('128'));
      expect(avg.noteIsWarning, isFalse);
      // Počet je vidět u průměru → samostatný řádek by byl duplicita.
      expect(rows.map((r) => r.metricKey), isNot(contains('spo2_measurements')));
    });

    test('⛔ bez počtu měření se průměr NEZOBRAZÍ jako holé číslo', () {
      final view = WearableDailyView.fromResponse(
        _response(metrics: <String, dynamic>{'spo2_avg': _v(94.2, 'garmin')}),
      );
      final avg = view.groups
          .expand((g) => g.rows)
          .firstWhere((r) => r.metricKey == 'spo2_avg');
      expect(avg.note, isNotNull);
      expect(avg.note, isNotEmpty);
      expect(avg.noteIsWarning, isTrue,
          reason: 'chybějící počet měření se musí zvýraznit',);
    });

    test('u Oury se místo počtu vysvětlí, proč ho nehlásí', () {
      final view = WearableDailyView.fromResponse(
        _response(metrics: <String, dynamic>{'spo2_avg': _v(96.0, 'oura')}),
      );
      final avg = view.groups
          .expand((g) => g.rows)
          .firstWhere((r) => r.metricKey == 'spo2_avg');
      expect(avg.note, contains('Oura'));
    });

    test('počet měření beze zbytku (0) je platná hodnota a ukáže se', () {
      final view = WearableDailyView.fromResponse(
        _response(
          metrics: <String, dynamic>{'spo2_measurements': _v(0, 'garmin')},
        ),
      );
      final row = view.groups
          .expand((g) => g.rows)
          .firstWhere((r) => r.metricKey == 'spo2_measurements');
      expect(row.valueText, '0');
    });
  });

  group('popisek dne', () {
    test('dnes / včera / datum', () {
      final now = DateTime(2026, 8, 27, 9);
      // Texty „dnes" / „včera" jsou v ARB (l10n) — test běží v češtině.
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(
        formatWearableDayLabel(cs, DateTime(2026, 8, 27), now: now),
        'dnes',
      );
      expect(
        formatWearableDayLabel(cs, DateTime(2026, 8, 26), now: now),
        'včera',
      );
      expect(
        formatWearableDayLabel(cs, DateTime(2026, 8, 20), now: now),
        '20. 8.',
      );
    });
  });

  group('vykreslení', () {
    testWidgets('⛔ na obrazovce se nikde neobjeví pomlčka místo hodnoty',
        (tester) async {
      await _pump(
        tester,
        _response(
          metrics: <String, dynamic>{
            'steps': _v(0, 'garmin'),
            'sleep_duration': _v(27720, 'oura'),
          },
          missing: <String>{'hrv'},
          sources: <String, Map<String, int>>{
            'steps': <String, int>{'garmin': 1},
            'sleep_duration': <String, int>{'oura': 1},
            'resting_hr': <String, int>{'oura': 1},
          },
        ),
      );

      for (final dash in <String>['–', '—', '-']) {
        expect(find.text(dash), findsNothing, reason: 'pomlčka místo hodnoty');
      }
      // Nula se vykreslí.
      expect(find.text('0'), findsOneWidget);
      // Chybějící hodnota se pojmenuje slovem.
      expect(find.text('neměřeno'), findsWidgets);
    });

    testWidgets('⭐ zdroj je u hodnoty vidět', (tester) async {
      await _pump(
        tester,
        _response(
          metrics: <String, dynamic>{
            'steps': _v(4200, 'garmin'),
            'sleep_duration': _v(27720, 'oura'),
          },
        ),
      );
      expect(find.text('Garmin'), findsWidgets);
      expect(find.text('Oura'), findsWidgets);
    });

    testWidgets('klepnutí na hodnotu ukáže způsob výpočtu i rozpis zdrojů',
        (tester) async {
      await _pump(
        tester,
        _response(
          metrics: <String, dynamic>{'steps': _v(4200, 'garmin')},
          aggregation: <String, String>{
            'steps': 'maximum kumulativního čítače za den',
          },
          sources: <String, Map<String, int>>{
            'steps': <String, int>{'garmin': 12, 'health_connect': 2},
          },
        ),
      );

      await tester.tap(find.text('Kroky'));
      await tester.pumpAndSettle();

      expect(find.text('maximum kumulativního čítače za den'), findsOneWidget);
      expect(find.textContaining('Garmin: 12'), findsOneWidget);
      expect(find.textContaining('Health Connect: 2'), findsOneWidget);
    });

    testWidgets('bez dat se ukáže vysvětlení, ne prázdná obrazovka',
        (tester) async {
      await _pump(tester, WearableDailyResponse.empty);
      expect(find.textContaining('Zatím žádná data'), findsOneWidget);
    });

    testWidgets('metriky, které nikdo nedodává, jsou v patičce jednou větou',
        (tester) async {
      await _pump(
        tester,
        _response(
          metrics: <String, dynamic>{'steps': _v(4200, 'garmin')},
          missing: <String>{'hrv', 'respiration_avg'},
          sources: <String, Map<String, int>>{
            'steps': <String, int>{'garmin': 1},
          },
        ),
      );
      expect(find.text('Neměřeno'), findsOneWidget);
      expect(find.textContaining('HRV (variabilita tepu)'), findsOneWidget);
    });
  });
}
