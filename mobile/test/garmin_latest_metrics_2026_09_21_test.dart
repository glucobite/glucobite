/// ════════════════════════════════════════════════════════════════════════
/// „`/latest` má blok `metrics` s časem každé metriky — appka čte jen ploché
/// klíče" (backlog, balíček B2, 21. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// Garmin widget v2 posílá vzorky PER METRIKU s vlastními časy. Server
/// (`backend/routers/garmin_ciq.py::get_latest_ciq`) proto vrací vedle
/// plochých klíčů aditivní blok `metrics` — a ploché klíče ořezává na jeden
/// okamžik (metriku starší než pár minut od nejnovější pošle jako `null`).
/// Appka blok nečetla ⇒ karta ukazovala „—" u hodnoty, kterou server měl,
/// jen starší, a u ostatních hodnot tvrdila stáří té nejnovější.
///
/// Pravidlo: hodnota se ukáže VŽDY s poctivým stářím; ⛔ čas se nevymýšlí.
///
/// CO SE HLÍDÁ
///   1. Blok `metrics` má přednost: hodnota i čas per metrika.
///   2. Metrika, kterou server v plochém klíči ořízl na `null`, se z bloku
///      vezme i s vlastním (starším) časem.
///   3. Bez bloku (starší server) se čtou ploché klíče a `*At` je `null`.
///   4. Poškozený blok (ne-mapa, nečitelný čas, `value` ne-číslo) NESMÍ
///      shodit parsování — chová se, jako by tam nebyl.
///   5. `metricAgeLabel`: nic pro `null`; nic, když je metrika ≈ stejně
///      stará jako hlavička (< 5 min); jinak „před Xmin / Xh / Xd";
///      nic pro čas v budoucnosti (hodiny hodinek napřed).
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `pick` čte nejdřív plochý klíč → test 1/2.
///   * `pick` vrací `at: null` vždy → test 1.
///   * `metricAgeLabel` bez prahu 5 min (`lag < 0`) → test 5.
///   * `metricAgeLabel` vrací minuty i nad 60 → test 5.
///
///     cd mobile && flutter test test/garmin_latest_metrics_2026_09_21_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/garmin_ciq_data.dart';

void main() {
  final newest = DateTime.utc(2026, 9, 21, 10, 0);
  String iso(DateTime t) => t.toIso8601String();

  group('fromJson — blok metrics', () {
    test('blok má přednost a nese čas KAŽDÉ metriky zvlášť', () {
      final j = <String, dynamic>{
        'timestamp': iso(newest),
        // Ploché klíče — server je ořezal na jeden okamžik.
        'heart_rate': 64,
        'body_battery': null,
        'stress': 30,
        'steps': null,
        'source': 'garmin_ciq',
        'metrics': {
          'heart_rate': {'value': 64, 'timestamp': iso(newest)},
          'body_battery': {
            'value': 55,
            'timestamp': iso(newest.subtract(const Duration(minutes: 47))),
          },
          'stress': {
            'value': 31, // schválně jiné než plochý klíč, ať je poznat zdroj
            'timestamp': iso(newest.subtract(const Duration(minutes: 1))),
          },
          'steps': {
            'value': 4210,
            'timestamp': iso(newest.subtract(const Duration(hours: 3))),
          },
        },
      };

      final d = GarminCIQData.fromJson(j);

      expect(d.timestamp, newest);
      expect(d.heartRate, 64);
      expect(d.heartRateAt, newest);
      // ⭐ Tohle je ten nález z backlogu: plochý klíč je null, blok má hodnotu.
      expect(d.bodyBattery, 55, reason: 'oříznutá metrika se vezme z bloku');
      expect(d.bodyBatteryAt, newest.subtract(const Duration(minutes: 47)));
      expect(d.stress, 31, reason: 'blok má přednost před plochým klíčem');
      expect(d.stressAt, newest.subtract(const Duration(minutes: 1)));
      expect(d.steps, 4210);
      expect(d.stepsAt, newest.subtract(const Duration(hours: 3)));
    });

    test('bez bloku (starší server) čte ploché klíče, čas metriky je null', () {
      final j = <String, dynamic>{
        'timestamp': iso(newest),
        'heart_rate': 70,
        'body_battery': 80,
        'stress': null,
        'steps': 100,
      };

      final d = GarminCIQData.fromJson(j);

      expect(d.heartRate, 70);
      expect(d.bodyBattery, 80);
      expect(d.stress, isNull);
      expect(d.steps, 100);
      expect(d.heartRateAt, isNull, reason: 'čas se ⛔ nevymýšlí');
      expect(d.bodyBatteryAt, isNull);
      expect(d.stepsAt, isNull);
    });

    test('blok bez některé metriky ⇒ pro ni fallback na plochý klíč', () {
      final j = <String, dynamic>{
        'timestamp': iso(newest),
        'heart_rate': 72,
        'metrics': {
          'steps': {'value': 9, 'timestamp': iso(newest)},
        },
      };

      final d = GarminCIQData.fromJson(j);

      expect(d.steps, 9);
      expect(d.stepsAt, newest);
      expect(d.heartRate, 72);
      expect(d.heartRateAt, isNull);
    });

    test('poškozený blok neshodí kartu', () {
      final j = <String, dynamic>{
        'timestamp': iso(newest),
        'heart_rate': 60,
        'metrics': {
          'heart_rate': 'nesmysl', // ne-mapa
          'body_battery': {'value': 'abc', 'timestamp': 'včera'}, // rozbité
          'stress': {'value': 20.0, 'timestamp': 12345}, // num ok, čas ne
        },
      };

      late GarminCIQData d;
      expect(() => d = GarminCIQData.fromJson(j), returnsNormally);
      expect(d.heartRate, 60, reason: 'ne-mapa v bloku ⇒ plochý klíč');
      expect(d.bodyBattery, isNull);
      expect(d.bodyBatteryAt, isNull);
      expect(d.stress, 20, reason: 'num (i double) se přijme jako int');
      expect(d.stressAt, isNull, reason: 'nečitelný čas ⇒ null, ne pád');
    });
  });

  group('metricAgeLabel — poctivé stáří per metrika', () {
    final d = GarminCIQData(timestamp: newest);
    final now = newest.add(const Duration(minutes: 2));

    test('bez razítka ⇒ nic (čas se nevymýšlí)', () {
      expect(d.metricAgeLabel(null, now: now), isNull);
    });

    test('metrika ≈ stejně stará jako hlavička ⇒ nic (neruší)', () {
      expect(d.metricAgeLabel(newest, now: now), isNull);
      expect(
        d.metricAgeLabel(newest.subtract(const Duration(minutes: 4)), now: now),
        isNull,
      );
    });

    test('výrazně starší metrika ⇒ „před Xmin"', () {
      expect(
        d.metricAgeLabel(newest.subtract(const Duration(minutes: 5)), now: now),
        'před 7min',
      );
      expect(
        d.metricAgeLabel(newest.subtract(const Duration(minutes: 47)), now: now),
        'před 49min',
      );
    });

    test('hodiny a dny', () {
      expect(
        d.metricAgeLabel(newest.subtract(const Duration(hours: 3)), now: now),
        'před 3h',
      );
      expect(
        d.metricAgeLabel(newest.subtract(const Duration(days: 3)), now: now),
        'před 3d',
      );
    });

    test('čas v budoucnosti (hodinky napřed) ⇒ nic', () {
      final budoucnost = GarminCIQData(
        timestamp: newest.add(const Duration(hours: 2)),
      );
      // Metrika je o 2 h starší než hlavička (⇒ práh splněn), ale proti
      // `now` je v budoucnosti — radši nic než záporné číslo.
      expect(budoucnost.metricAgeLabel(newest.add(const Duration(minutes: 30)), now: newest), isNull);
    });
  });
}
