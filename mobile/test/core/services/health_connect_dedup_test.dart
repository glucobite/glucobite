import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/health_connect_dedup.dart';

/// AUD8-042: deduplikace více zdrojů v Health Connect.
///
/// Health Connect čte data ze VŠECH připojených aplikací naráz. Když hodinky
/// i telefon měří tutéž procházku, naivní součet ji započítá dvakrát — a ta
/// čísla jdou do modelu.
///
/// Sada hlídá obě strany té mince:
///   • překryv se NEsčítá dvakrát (to je oprava),
///   • mezera se NEZAHAZUJE (to je pojistka, aby oprava nesnědla reálná data).
void main() {
  final t0 = DateTime.utc(2026, 8, 4, 12);

  SourceSample sample(
    String source,
    int fromMin,
    int toMin,
    double value, {
    String metric = 'steps',
  }) =>
      SourceSample(
        source: source,
        from: t0.add(Duration(minutes: fromMin)),
        to: t0.add(Duration(minutes: toMin)),
        value: value,
        metric: metric,
      );

  group('sumWithoutOverlap', () {
    test('jeden zdroj se sečte beze změny', () {
      final result = sumWithoutOverlap([
        sample('Watch', 0, 10, 500),
        sample('Watch', 10, 20, 300),
      ]);
      expect(result, 800);
    });

    test('tatáž aktivita ze dvou zdrojů se NEzdvojí', () {
      final result = sumWithoutOverlap([
        sample('Watch', 0, 10, 500),
        sample('Watch', 10, 30, 900), // hodinky měří souvisle → vyšší priorita
        sample('Phone', 0, 10, 480), // stejné okno = tatáž procházka
      ]);
      expect(result, 1400, reason: 'překryv se počítá jednou, ne 1880');
    });

    test('mezera, kterou pokryl jen druhý zdroj, se NEZTRATÍ', () {
      // Hodinky odložené přes oběd — kroky 12:20–12:40 měřil jen telefon.
      final result = sumWithoutOverlap([
        sample('Watch', 0, 20, 1000),
        sample('Watch', 40, 60, 1000),
        sample('Phone', 20, 40, 400),
      ]);
      expect(result, 2400);
    });

    test('částečný překryv se započítá poměrnou částí', () {
      // Hodinky pokryjí 12:00–12:10 a 12:20–12:30 (mají vyšší prioritu).
      // Telefon hlásí 12:05–12:15 → polovina jeho okna je nová → polovina kroků.
      final result = sumWithoutOverlap([
        sample('Watch', 0, 10, 600),
        sample('Watch', 20, 30, 600),
        sample('Phone', 5, 15, 200),
      ]);
      expect(result, 1300);
    });

    test('při naprosté shodě rozhoduje abeceda — ale VŽDY stejně', () {
      // Dva zdroje se stejným pokrytím i počtem záznamů: pořadí nesmí záviset
      // na tom, jak je zrovna vrátil Health Connect.
      final points = [
        sample('Zeta', 0, 10, 900),
        sample('Alfa', 0, 10, 100),
      ];
      expect(sumWithoutOverlap(points), 100);
      expect(sumWithoutOverlap(points.reversed.toList()), 100);
    });

    test('výsledek nezávisí na pořadí vstupu', () {
      final points = [
        sample('Phone', 0, 10, 480),
        sample('Watch', 0, 10, 500),
        sample('Watch', 10, 30, 900),
        sample('Phone', 25, 35, 200),
      ];
      final forward = sumWithoutOverlap(points);
      final backward = sumWithoutOverlap(points.reversed.toList());
      expect(forward, backward);
    });

    test('prázdný vstup = 0', () {
      expect(sumWithoutOverlap(const []), 0);
    });
  });

  group('orderBySourcePriority', () {
    test('nejdéle měřící zdroj jde první (hlavní zařízení)', () {
      final ordered = orderBySourcePriority([
        sample('Phone', 0, 1, 10),
        sample('Watch', 0, 30, 100),
      ]);
      expect(ordered.first.source, 'Watch');
    });

    test('při shodě rozhoduje počet záznamů, pak abeceda', () {
      final ordered = orderBySourcePriority([
        sample('Bravo', 0, 10, 1),
        sample('Alfa', 0, 5, 1),
        sample('Alfa', 5, 10, 1),
      ]);
      // Alfa má stejné pokrytí (10 min) ale víc záznamů → jde první.
      expect(ordered.first.source, 'Alfa');
    });
  });

  group('dedupInstant', () {
    SourceSample instant(String source, int second, String metric) {
      final at = t0.add(Duration(seconds: second));
      return SourceSample(
        source: source,
        from: at,
        to: at,
        value: 60,
        metric: metric,
      );
    }

    test('tentýž okamžik a metrika = jeden vzorek', () {
      final out = dedupInstant([
        instant('Watch', 0, 'hr'),
        instant('Phone', 0, 'hr'),
      ]);
      expect(out.length, 1);
    });

    test('různé metriky ve stejnou vteřinu zůstanou obě', () {
      final out = dedupInstant([
        instant('Watch', 0, 'hr'),
        instant('Watch', 0, 'resting_hr'),
      ]);
      expect(out.length, 2);
    });

    test('vzorek o vteřinu vedle se NIKDY nesloučí', () {
      final out = dedupInstant([
        instant('Watch', 0, 'hr'),
        instant('Watch', 1, 'hr'),
        instant('Watch', 2, 'hr'),
      ]);
      expect(out.length, 3);
    });

    test('výstup je seřazený v čase', () {
      final out = dedupInstant([
        instant('Watch', 20, 'hr'),
        instant('Watch', 0, 'hr'),
        instant('Watch', 10, 'hr'),
      ]);
      expect(
        out.map((s) => s.from).toList(),
        [t0, t0.add(const Duration(seconds: 10)), t0.add(const Duration(seconds: 20))],
      );
    });
  });

  group('IntervalCoverage', () {
    test('druhé zabrání téhož intervalu vrátí 0', () {
      final coverage = IntervalCoverage();
      final first = coverage.claimSeconds(t0, t0.add(const Duration(minutes: 30)));
      final second = coverage.claimSeconds(t0, t0.add(const Duration(minutes: 30)));
      expect(first, 1800);
      expect(second, 0);
    });

    test('vrátí jen nepokrytou část', () {
      final coverage = IntervalCoverage();
      coverage.claimSeconds(t0, t0.add(const Duration(minutes: 10)));
      final rest = coverage.claimSeconds(
        t0.add(const Duration(minutes: 5)),
        t0.add(const Duration(minutes: 15)),
      );
      expect(rest, 300);
    });

    test('fáze spánku ze dvou zdrojů přes tutéž půlhodinu = jedna půlhodina',
        () {
      // Garmin říká DEEP, Samsung o téže půlhodině LIGHT — je to jedna spaná
      // půlhodina, ne dvě.
      final coverage = IntervalCoverage();
      final deep = coverage.claimSeconds(t0, t0.add(const Duration(minutes: 30)));
      final light =
          coverage.claimSeconds(t0, t0.add(const Duration(minutes: 30)));
      expect(deep + light, 1800);
    });

    test('nulový a obrácený interval vrátí 0', () {
      final coverage = IntervalCoverage();
      expect(coverage.claimSeconds(t0, t0), 0);
      expect(coverage.claimSeconds(t0.add(const Duration(minutes: 5)), t0), 0);
    });
  });
}
