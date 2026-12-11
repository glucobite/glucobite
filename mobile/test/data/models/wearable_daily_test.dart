// Parsování odpovědi `/api/v1/wearables/daily` + formátování hodnot.
//
// ⛔ NEJDŮLEŽITĚJŠÍ SKUPINA je „nula versus chybějící hodnota". Kdyby tyhle
// testy začaly padat, je rozbité jádro celé obrazovky: „0 kroků" (den
// v posteli) a „kroky neměřeny" jsou dvě různá tvrzení a nesmí splynout.
//
//   cd mobile && flutter test test/data/models/wearable_daily_test.dart
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/wearable_daily.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';

Map<String, dynamic> _value(num v, String source, [String? label]) =>
    <String, dynamic>{
      'value': v,
      'source': source,
      'source_label': label ?? source,
    };

void main() {
  group('WearableValue — hodnota bez zdroje se nepustí dál', () {
    test('hodnota se zdrojem se rozparsuje', () {
      final v = WearableValue.tryParse(_value(8421, 'garmin', 'Garmin'));
      expect(v, isNotNull);
      expect(v!.value, 8421);
      expect(v.source, 'garmin');
      expect(v.sourceLabel, 'Garmin');
    });

    test('⭐ bez `source` se hodnota ZAHODÍ (nezobrazí se holé číslo)', () {
      expect(WearableValue.tryParse(<String, dynamic>{'value': 8421}), isNull);
      expect(
        WearableValue.tryParse(<String, dynamic>{'value': 8421, 'source': ''}),
        isNull,
      );
    });

    test('chybějící `source_label` se nahradí ID zdroje, hodnota zůstane', () {
      final v = WearableValue.tryParse(
        <String, dynamic>{'value': 52, 'source': 'oura'},
      );
      expect(v!.sourceLabel, 'oura');
    });

    test('⛔ nula je platná hodnota, ne „nic"', () {
      final v = WearableValue.tryParse(_value(0, 'garmin'));
      expect(v, isNotNull);
      expect(v!.value, 0);
    });

    test('nesmysl v `value` se zahodí (NaN, text, null, chybí)', () {
      expect(WearableValue.tryParse(_value(double.nan, 'garmin')), isNull);
      expect(
        WearableValue.tryParse(
          <String, dynamic>{'value': 'abc', 'source': 'garmin'},
        ),
        isNull,
      );
      expect(
        WearableValue.tryParse(
          <String, dynamic>{'value': null, 'source': 'garmin'},
        ),
        isNull,
      );
      expect(WearableValue.tryParse(null), isNull);
      expect(WearableValue.tryParse('nope'), isNull);
    });

    test('číslo v textu (s desetinnou čárkou) se přečte', () {
      final v = WearableValue.tryParse(
        <String, dynamic>{'value': '94,2', 'source': 'oura'},
      );
      expect(v!.value, closeTo(94.2, 0.001));
    });
  });

  group('WearableDailyResponse.fromJson', () {
    test('dny se seřadí vzestupně a `latestDay` je ten nejnovější', () {
      final r = WearableDailyResponse.fromJson(<String, dynamic>{
        'days': <dynamic>[
          <String, dynamic>{
            'date': '2026-08-26',
            'metrics': <String, dynamic>{'steps': _value(500, 'garmin')},
          },
          <String, dynamic>{
            'date': '2026-08-24',
            'metrics': <String, dynamic>{'steps': _value(100, 'garmin')},
          },
        ],
      });
      expect(r.days.map((d) => d.date.day), <int>[24, 26]);
      expect(r.latestDay!.date.day, 26);
      expect(r.latestDay!['steps']!.value, 500);
    });

    test('den bez rozeznatelného data se zahodí, zbytek přežije', () {
      final r = WearableDailyResponse.fromJson(<String, dynamic>{
        'days': <dynamic>[
          <String, dynamic>{'date': 'nesmysl', 'metrics': <String, dynamic>{}},
          <String, dynamic>{
            'date': '2026-08-26',
            'metrics': <String, dynamic>{'steps': _value(0, 'garmin')},
          },
        ],
      });
      expect(r.days, hasLength(1));
      expect(r.latestDay!['steps']!.value, 0);
    });

    test('`sources`, `aggregation` a `missing` se přečtou', () {
      final r = WearableDailyResponse.fromJson(<String, dynamic>{
        'days': <dynamic>[],
        'sources': <String, dynamic>{
          'steps': <String, dynamic>{'garmin': 12, 'health_connect': 2},
        },
        'aggregation': <String, dynamic>{'steps': 'maximum čítače za den'},
        'missing': <dynamic>['hrv', 'readiness', 42],
      });
      expect(r.sources['steps'], <String, int>{'garmin': 12, 'health_connect': 2});
      expect(r.aggregation['steps'], 'maximum čítače za den');
      // Nesmysl v seznamu (číslo) se přeskočí, řetězce projdou.
      expect(r.missing, <String>{'hrv', 'readiness'});
    });

    test('prázdné / poškozené tělo neshodí parser', () {
      final r = WearableDailyResponse.fromJson(<String, dynamic>{
        'days': 'ne-seznam',
        'sources': 5,
        'aggregation': null,
        'missing': <String, dynamic>{},
      });
      expect(r.isEmpty, isTrue);
      expect(r.latestDay, isNull);
      expect(r.missing, isEmpty);
    });
  });

  group('formátování hodnot', () {
    test('⛔ nula se formátuje jako nula, NIKDY jako pomlčka', () {
      expect(formatWearableValue('steps', 0), '0');
      expect(formatWearableValue('floors', 0), '0');
      expect(formatWearableValue('distance', 0), '0 m');
      expect(formatWearableValue('active_minutes', 0), '0 min');
      expect(formatWearableValue('sleep_duration', 0), '0 min');
      expect(formatWearableValue('spo2_measurements', 0), '0');
    });

    test('kroky mají NEZLOMITELNOU mezeru po tisících', () {
      // ⚠️ Záměrně `kThousandsSeparator` (U+00A0), ne obyčejná mezera —
      // jinak by se číslo mohlo zlomit přes dva řádky („8" / „421").
      const nb = kThousandsSeparator;
      expect(formatWearableValue('steps', 8421), '8${nb}421');
      expect(formatWearableValue('steps', 421), '421');
      expect(formatWearableValue('calories', 2350), '2${nb}350 kcal');
    });

    test('spánek v sekundách → hodiny a minuty', () {
      expect(formatWearableValue('sleep_duration', 27720), '7 h 42 min');
      expect(formatWearableValue('sleep_duration', 2520), '42 min');
    });

    test('vzdálenost přepne na kilometry až nad 1000 m', () {
      expect(formatWearableValue('distance', 620), '620 m');
      expect(formatWearableValue('distance', 8400), '8,4 km');
    });

    test('desetinná čísla mají českou čárku', () {
      expect(formatWearableValue('spo2_avg', 94.23), '94,2 %');
      expect(formatWearableValue('respiration_avg', 13.4), '13,4 dechů/min');
    });

    test('skóre se zobrazí i s maximem, ať je čitelné', () {
      expect(formatWearableValue('sleep_score', 82), '82 / 100');
      expect(formatWearableValue('readiness', 71), '71 / 100');
    });

    test('metrika, kterou appka nezná, se pořád zobrazí číselně', () {
      // Server může být novější než appka — hodnota se nesmí ztratit.
      expect(formatWearableValue('nova_metrika', 12), '12');
      expect(formatWearableValue('nova_metrika', 12.5), '12,5');
      expect(wearableMetricLabel('nova_metrika'), 'nova_metrika');
    });
  });
}
