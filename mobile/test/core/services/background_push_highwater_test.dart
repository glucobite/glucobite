import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/background_cgm_service.dart';

/// A4-2 (baterie, 2026-08-26): high-water mark pro push CGM na server.
///
/// ⛔ SMĚR JE FAIL-OPEN K POSÍLÁNÍ VÍC — při jakékoli nejistotě musí jít CELÉ
/// okno jako dosud. Tyhle testy hlídají hlavně TO (ne úsporu): lepší pár
/// hodnot navíc než jedna ztracená.
void main() {
  final now = DateTime.utc(2026, 8, 26, 22);

  List<Map<String, dynamic>> window({int points = 140, int stepMin = 5}) {
    // Nejstarší → nejnovější, poslední bod = `now` (jako LLU /graph ~12 h).
    return List.generate(points, (i) {
      final ts = now.subtract(Duration(minutes: (points - 1 - i) * stepMin));
      return <String, dynamic>{
        'value': 6.0,
        'timestamp': ts.toIso8601String(),
        'source': 'libre_api',
        'idempotency_key': 'libre_api_${ts.millisecondsSinceEpoch ~/ 1000}',
      };
    });
  }

  int msAgo(Duration d) => now.subtract(d).millisecondsSinceEpoch;

  group('selectReadingsToPush — při nejistotě CELÉ okno', () {
    test('chybí značka (čerstvá instalace / po aktualizaci)', () {
      final w = window();
      expect(
        BackgroundCgmService.selectReadingsToPush(w,
            hwmMs: null, lastFullPushMs: msAgo(const Duration(minutes: 5)),
            now: now,),
        hasLength(w.length),
      );
    });

    test('chybí značka posledního plného pushe', () {
      final w = window();
      expect(
        BackgroundCgmService.selectReadingsToPush(w,
            hwmMs: msAgo(const Duration(minutes: 5)),
            lastFullPushMs: null,
            now: now,),
        hasLength(w.length),
      );
    });

    test('značka je stará (byl výpadek) → hoj díry celým oknem', () {
      final w = window();
      expect(
        BackgroundCgmService.selectReadingsToPush(w,
            hwmMs: msAgo(const Duration(hours: 3)),
            lastFullPushMs: msAgo(const Duration(minutes: 5)),
            now: now,),
        hasLength(w.length),
      );
    });

    test('celé okno neslo déle než hodinu → pošli ho znovu', () {
      final w = window();
      expect(
        BackgroundCgmService.selectReadingsToPush(w,
            hwmMs: msAgo(const Duration(minutes: 5)),
            lastFullPushMs: msAgo(const Duration(hours: 2)),
            now: now,),
        hasLength(w.length),
      );
    });

    test('značka z budoucnosti (přenastavené hodiny) → celé okno', () {
      final w = window();
      expect(
        BackgroundCgmService.selectReadingsToPush(w,
            hwmMs: now.add(const Duration(hours: 1)).millisecondsSinceEpoch,
            lastFullPushMs: msAgo(const Duration(minutes: 5)),
            now: now,),
        hasLength(w.length),
      );
    });

    test('nerozparsovatelný timestamp → celé okno (nic se nezahodí)', () {
      final w = window()
        ..add(<String, dynamic>{'value': 5.0, 'timestamp': 'nesmysl'});
      expect(
        BackgroundCgmService.selectReadingsToPush(w,
            hwmMs: msAgo(const Duration(minutes: 5)),
            lastFullPushMs: msAgo(const Duration(minutes: 5)),
            now: now,),
        hasLength(w.length),
      );
    });

    test('timestamp není string → celé okno', () {
      final w = window()..add(<String, dynamic>{'value': 5.0, 'timestamp': 42});
      expect(
        BackgroundCgmService.selectReadingsToPush(w,
            hwmMs: msAgo(const Duration(minutes: 5)),
            lastFullPushMs: msAgo(const Duration(minutes: 5)),
            now: now,),
        hasLength(w.length),
      );
    });
  });

  group('selectReadingsToPush — běžný provoz', () {
    test('posílá jen body nad značkou + 15min překryv', () {
      final w = window(); // 140 bodů po 5 min = ~11,6 h
      final hwm = msAgo(const Duration(minutes: 10));
      final selected = BackgroundCgmService.selectReadingsToPush(
        w,
        hwmMs: hwm,
        lastFullPushMs: msAgo(const Duration(minutes: 20)),
        now: now,
      );
      // Práh = značka − 15 min = 25 min zpět; bere se OSTŘE novější, takže
      // body 20/15/10/5/0 min zpět (bod přesně na prahu už server potvrdil).
      expect(selected, hasLength(5));
      // Nejnovější bod tam MUSÍ být vždy (jinak by chyběl alarmový bod v datech).
      expect(selected.last['timestamp'], w.last['timestamp']);
      // A pod prahem se nic nevybere.
      final oldest = DateTime.parse(selected.first['timestamp'] as String);
      expect(
        oldest.millisecondsSinceEpoch >
            hwm - const Duration(minutes: 15).inMilliseconds,
        isTrue,
      );
    });

    test('překryv zahrne i bod TĚSNĚ pod značkou (raději víc než míň)', () {
      final justUnder = now.subtract(const Duration(minutes: 7));
      final w = <Map<String, dynamic>>[
        {'value': 5.5, 'timestamp': justUnder.toIso8601String()},
        {'value': 5.6, 'timestamp': now.toIso8601String()},
      ];
      final selected = BackgroundCgmService.selectReadingsToPush(
        w,
        hwmMs: msAgo(const Duration(minutes: 5)),
        lastFullPushMs: msAgo(const Duration(minutes: 30)),
        now: now,
      );
      expect(selected, hasLength(2));
    });

    test('nic nového nad značkou → prázdný výběr (POST se přeskočí)', () {
      final w = <Map<String, dynamic>>[
        {
          'value': 5.5,
          'timestamp': now.subtract(const Duration(minutes: 40)).toIso8601String(),
        },
      ];
      final selected = BackgroundCgmService.selectReadingsToPush(
        w,
        hwmMs: msAgo(const Duration(minutes: 5)),
        lastFullPushMs: msAgo(const Duration(minutes: 30)),
        now: now,
      );
      expect(selected, isEmpty);
    });

    test('prázdný vstup zůstane prázdný', () {
      expect(
        BackgroundCgmService.selectReadingsToPush(
          const <Map<String, dynamic>>[],
          hwmMs: msAgo(const Duration(minutes: 5)),
          lastFullPushMs: msAgo(const Duration(minutes: 5)),
          now: now,
        ),
        isEmpty,
      );
    });
  });
}
