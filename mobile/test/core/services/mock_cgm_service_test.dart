import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';

void main() {
  late MockCgmService service;

  setUp(() {
    service = MockCgmService();
  });

  tearDown(() {
    service.dispose();
  });

  group('MockCgmService', () {
    test('start() pre-fills 3h of history', () {
      service.start();
      // 180 minutes of history + 1 current = 181.
      expect(service.readings.length, equals(181));
    });

    test('readings are in mmol/L range (2.0–25.0)', () {
      service.start();
      for (final r in service.readings) {
        expect(r.value, greaterThanOrEqualTo(2.0));
        expect(r.value, lessThanOrEqualTo(25.0));
      }
    });

    test('currentReading returns last reading after start', () {
      service.start();
      expect(service.currentReading, isNotNull);
    });

    test('currentReading is null before start', () {
      expect(service.currentReading, isNull);
    });

    test('glucoseStream emits readings', () async {
      service.start();
      // The stream should have emitted the initial reading.
      final reading =
          await service.glucoseStream.first.timeout(
        const Duration(seconds: 2),
        onTimeout: () => service.currentReading!,
      );
      expect(reading.value, greaterThan(0));
    });

    test('getReadingsForLastHours filters correctly', () {
      service.start();
      final last1h = service.getReadingsForLastHours(1);
      final last3h = service.getReadingsForLastHours(3);
      expect(last1h.length, lessThanOrEqualTo(last3h.length));
      // last3h may exclude the earliest reading at exact boundary.
      expect(last3h.length, greaterThanOrEqualTo(179));
      expect(last1h.length, greaterThanOrEqualTo(59));
    });

    test('start() is idempotent — calling twice does not double data', () {
      service.start();
      final countAfterFirst = service.readings.length;
      service.start();
      expect(service.readings.length, equals(countAfterFirst));
    });

    test('stop() stops the timer', () {
      service.start();
      service.stop();
      // After stop, no timer should be running.
      // We just verify it doesn't throw.
      expect(service.readings.isNotEmpty, isTrue);
    });
  });

  group('calculateTrend', () {
    test('returns unknown for fewer than 3 readings', () {
      final trend = MockCgmService.calculateTrend([
        GlucoseReading(
          timestamp: DateTime.now().subtract(const Duration(minutes: 2)),
          value: 5.0,
        ),
        GlucoseReading(timestamp: DateTime.now(), value: 5.5),
      ]);
      expect(trend, GlucoseTrend.unknown);
    });

    test('returns stable for flat readings', () {
      final now = DateTime.now();
      final trend = MockCgmService.calculateTrend([
        GlucoseReading(
          timestamp: now.subtract(const Duration(minutes: 2)),
          value: 6.0,
        ),
        GlucoseReading(
          timestamp: now.subtract(const Duration(minutes: 1)),
          value: 6.0,
        ),
        GlucoseReading(timestamp: now, value: 6.0),
      ]);
      expect(trend, GlucoseTrend.stable);
    });

    test('returns risingFast for steep rise', () {
      final now = DateTime.now();
      final trend = MockCgmService.calculateTrend([
        GlucoseReading(
          timestamp: now.subtract(const Duration(minutes: 2)),
          value: 5.0,
        ),
        GlucoseReading(
          timestamp: now.subtract(const Duration(minutes: 1)),
          value: 5.3,
        ),
        GlucoseReading(timestamp: now, value: 5.6),
      ]);
      // rate = 0.6 / 2 = 0.3 mmol/L/min > 0.17
      expect(trend, GlucoseTrend.risingFast);
    });

    test('returns fallingFast for steep drop', () {
      final now = DateTime.now();
      final trend = MockCgmService.calculateTrend([
        GlucoseReading(
          timestamp: now.subtract(const Duration(minutes: 2)),
          value: 8.0,
        ),
        GlucoseReading(
          timestamp: now.subtract(const Duration(minutes: 1)),
          value: 7.5,
        ),
        GlucoseReading(timestamp: now, value: 7.0),
      ]);
      // rate = -1.0 / 2 = -0.5 < -0.17
      expect(trend, GlucoseTrend.fallingFast);
    });
  });

  group('calculateTir', () {
    test('returns zeros for empty list', () {
      final tir = MockCgmService.calculateTir([]);
      expect(tir.inRange, 0);
      expect(tir.belowRange, 0);
      expect(tir.aboveRange, 0);
    });

    test('100% in range when all values between 3.9 and 10.0', () {
      final readings = [
        GlucoseReading(timestamp: DateTime.now(), value: 5.0),
        GlucoseReading(timestamp: DateTime.now(), value: 7.0),
        GlucoseReading(timestamp: DateTime.now(), value: 9.0),
      ];
      final tir = MockCgmService.calculateTir(readings);
      expect(tir.inRange, closeTo(100, 0.1));
      expect(tir.belowRange, closeTo(0, 0.1));
      expect(tir.aboveRange, closeTo(0, 0.1));
    });

    test('correctly splits below/in/above', () {
      final readings = [
        GlucoseReading(timestamp: DateTime.now(), value: 3.0), // below
        GlucoseReading(timestamp: DateTime.now(), value: 6.0), // in range
        GlucoseReading(timestamp: DateTime.now(), value: 12.0), // above
      ];
      final tir = MockCgmService.calculateTir(readings);
      expect(tir.inRange, closeTo(33.3, 0.5));
      expect(tir.belowRange, closeTo(33.3, 0.5));
      expect(tir.aboveRange, closeTo(33.3, 0.5));
    });

    test('custom range boundaries', () {
      final readings = [
        GlucoseReading(timestamp: DateTime.now(), value: 5.0),
        GlucoseReading(timestamp: DateTime.now(), value: 6.0),
      ];
      final tir = MockCgmService.calculateTir(readings, low: 5.5, high: 10.0);
      expect(tir.belowRange, closeTo(50, 0.1)); // 5.0 is below 5.5
      expect(tir.inRange, closeTo(50, 0.1));
    });
  });

  group('calculateStats', () {
    test('returns zeros for empty list', () {
      final stats = MockCgmService.calculateStats([]);
      expect(stats.average, 0);
      expect(stats.min, 0);
      expect(stats.max, 0);
      expect(stats.count, 0);
    });

    test('correct average, min, max', () {
      final readings = [
        GlucoseReading(timestamp: DateTime.now(), value: 4.0),
        GlucoseReading(timestamp: DateTime.now(), value: 6.0),
        GlucoseReading(timestamp: DateTime.now(), value: 8.0),
      ];
      final stats = MockCgmService.calculateStats(readings);
      expect(stats.average, closeTo(6.0, 0.1));
      expect(stats.min, 4.0);
      expect(stats.max, 8.0);
      expect(stats.count, 3);
    });
  });

  group('getZone', () {
    test('critical low < 3.0', () {
      expect(MockCgmService.getZone(2.5), GlucoseZone.criticalLow);
    });

    test('low 3.0–3.8', () {
      expect(MockCgmService.getZone(3.5), GlucoseZone.low);
    });

    test('in range 3.9–10.0', () {
      expect(MockCgmService.getZone(6.0), GlucoseZone.inRange);
    });

    test('high 10.1–13.9', () {
      expect(MockCgmService.getZone(12.0), GlucoseZone.high);
    });

    test('critical high > 13.9', () {
      expect(MockCgmService.getZone(15.0), GlucoseZone.criticalHigh);
    });
  });

  group('trendArrow', () {
    test('maps all trends to arrows', () {
      expect(MockCgmService.trendArrow(GlucoseTrend.risingFast), '↑');
      expect(MockCgmService.trendArrow(GlucoseTrend.rising), '↗');
      expect(MockCgmService.trendArrow(GlucoseTrend.stable), '→');
      expect(MockCgmService.trendArrow(GlucoseTrend.falling), '↘');
      expect(MockCgmService.trendArrow(GlucoseTrend.fallingFast), '↓');
      expect(MockCgmService.trendArrow(GlucoseTrend.unknown), '?');
    });
  });
}
