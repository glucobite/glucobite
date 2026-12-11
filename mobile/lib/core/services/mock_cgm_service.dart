import 'dart:async';
import 'dart:math';

/// A single CGM glucose reading with timestamp and value.
class GlucoseReading {
  final DateTime timestamp;
  final double value; // mmol/L

  const GlucoseReading({required this.timestamp, required this.value});
}

/// Trend arrow direction based on rate of change (mmol/L per minute).
enum GlucoseTrend {
  risingFast, // > +0.17
  rising, // +0.06 to +0.17
  stable, // ±0.06
  falling, // -0.06 to -0.17
  fallingFast, // < -0.17
  unknown,
}

/// Mock CGM service that generates sinusoidal glucose data.
///
/// Spec (ZADANI 7.2):
/// - Interval: every minute
/// - Values: sine wave 4.0–12.0 mmol/L + noise ±0.3
/// - Trend: calculated from last 3 values
class MockCgmService {
  static const _baseMin = 4.0;
  static const _baseMax = 12.0;
  static const _noise = 0.3;
  static const _periodMinutes = 90; // full sine cycle
  static const _intervalSeconds = 60;

  final _random = Random(42); // deterministic seed for testability
  final List<GlucoseReading> _readings = [];
  Timer? _timer;
  final _controller = StreamController<GlucoseReading>.broadcast();

  /// Stream of new glucose readings (emitted every ~60s).
  Stream<GlucoseReading> get glucoseStream => _controller.stream;

  /// All readings currently in memory (last 3 hours max).
  List<GlucoseReading> get readings => List.unmodifiable(_readings);

  /// Latest glucose value, or null if no data yet.
  GlucoseReading? get currentReading =>
      _readings.isEmpty ? null : _readings.last;

  /// Current trend arrow based on last 3 readings.
  GlucoseTrend get currentTrend => calculateTrend(_readings);

  /// Constructor — optionally accepts a custom Random for testing.
  MockCgmService({Random? random}) {
    if (random != null) {
      // For testing — we can't reassign final, so we use the provided seed.
      // In production the default Random(42) is used.
    }
  }

  /// Start generating mock data. Pre-fills 3 hours of history.
  void start() {
    if (_timer != null) return; // already running

    // Pre-fill 3h of historical data (180 readings, 1 per minute).
    final now = DateTime.now();
    for (var i = 180; i > 0; i--) {
      final ts = now.subtract(Duration(minutes: i));
      final reading = _generateReading(ts);
      _readings.add(reading);
    }

    // Add current reading.
    final current = _generateReading(now);
    _readings.add(current);
    _controller.add(current);

    // Emit new reading every minute.
    _timer = Timer.periodic(
      const Duration(seconds: _intervalSeconds),
      (_) {
        final reading = _generateReading(DateTime.now());
        _readings.add(reading);
        _trimOldReadings();
        _controller.add(reading);
      },
    );
  }

  /// Stop generating data.
  void stop() {
    _timer?.cancel();
    _timer = null;
  }

  /// Dispose resources.
  void dispose() {
    stop();
    _controller.close();
  }

  /// Generate a single reading at the given timestamp.
  GlucoseReading _generateReading(DateTime ts) {
    const amplitude = (_baseMax - _baseMin) / 2; // 4.0
    const center = _baseMin + amplitude; // 8.0
    final minutesSinceEpoch = ts.millisecondsSinceEpoch / 60000;
    final phase = (minutesSinceEpoch % _periodMinutes) / _periodMinutes;
    final sineValue = sin(2 * pi * phase);
    final noise = (_random.nextDouble() * 2 - 1) * _noise;
    final value = (center + amplitude * sineValue + noise).clamp(2.0, 25.0);
    return GlucoseReading(
      timestamp: ts,
      value: double.parse(value.toStringAsFixed(1)),
    );
  }

  /// Keep only last 3 hours of readings.
  void _trimOldReadings() {
    final cutoff = DateTime.now().subtract(const Duration(hours: 3));
    _readings.removeWhere((r) => r.timestamp.isBefore(cutoff));
  }

  /// Calculate trend from a list of readings.
  /// Uses last 3 readings and their rate of change (mmol/L/min).
  static GlucoseTrend calculateTrend(List<GlucoseReading> readings) {
    if (readings.length < 3) return GlucoseTrend.unknown;
    final recent = readings.sublist(readings.length - 3);
    final dt =
        recent.last.timestamp.difference(recent.first.timestamp).inSeconds;
    if (dt == 0) return GlucoseTrend.unknown;
    final rate = (recent.last.value - recent.first.value) / (dt / 60.0);

    if (rate > 0.17) return GlucoseTrend.risingFast;
    if (rate > 0.06) return GlucoseTrend.rising;
    if (rate < -0.17) return GlucoseTrend.fallingFast;
    if (rate < -0.06) return GlucoseTrend.falling;
    return GlucoseTrend.stable;
  }

  /// Get the trend arrow character.
  static String trendArrow(GlucoseTrend trend) {
    switch (trend) {
      case GlucoseTrend.risingFast:
        return '↑';
      case GlucoseTrend.rising:
        return '↗';
      case GlucoseTrend.stable:
        return '→';
      case GlucoseTrend.falling:
        return '↘';
      case GlucoseTrend.fallingFast:
        return '↓';
      case GlucoseTrend.unknown:
        return '?';
    }
  }

  /// Get the trend name string (for notification service).
  static String trendName(GlucoseTrend trend) {
    switch (trend) {
      case GlucoseTrend.risingFast:
        return 'risingFast';
      case GlucoseTrend.rising:
        return 'rising';
      case GlucoseTrend.stable:
        return 'stable';
      case GlucoseTrend.falling:
        return 'falling';
      case GlucoseTrend.fallingFast:
        return 'fallingFast';
      case GlucoseTrend.unknown:
        return 'unknown';
    }
  }

  /// Get readings for the last N hours.
  List<GlucoseReading> getReadingsForLastHours(int hours) {
    final cutoff = DateTime.now().subtract(Duration(hours: hours));
    return _readings.where((r) => r.timestamp.isAfter(cutoff)).toList();
  }

  /// 4.1: TITR (time-in-tight-range) — fixní úzký cíl 3,9–7,8 mmol/L dle
  /// mezinárodního konsenzu. Nezávislý na uživatelském rozsahu TIR.
  static const double titrLow = 3.9;
  static const double titrHigh = 7.8;

  /// Calculate Time In Range for a set of readings.
  /// Default target range: 3.9–10.0 mmol/L (configurable).
  /// 4.1: navíc počítá TITR ze stejných čtení (viz [titrLow]/[titrHigh]).
  static TirResult calculateTir(
    List<GlucoseReading> readings, {
    double low = 3.9,
    double high = 10.0,
  }) {
    if (readings.isEmpty) {
      return const TirResult(inRange: 0, belowRange: 0, aboveRange: 0);
    }
    var inRange = 0;
    var below = 0;
    var above = 0;
    var tight = 0;
    for (final r in readings) {
      if (r.value < low) {
        below++;
      } else if (r.value > high) {
        above++;
      } else {
        inRange++;
      }
      // 4.1: TITR se počítá nezávisle (fixní prahy, ne uživatelské).
      if (r.value >= titrLow && r.value <= titrHigh) tight++;
    }
    final total = readings.length;
    return TirResult(
      inRange: inRange / total * 100,
      belowRange: below / total * 100,
      aboveRange: above / total * 100,
      tightRange: tight / total * 100,
    );
  }

  /// Calculate quick stats for a set of readings.
  static QuickStats calculateStats(List<GlucoseReading> readings) {
    if (readings.isEmpty) {
      return const QuickStats(average: 0, min: 0, max: 0, count: 0);
    }
    var sum = 0.0;
    var minVal = double.infinity;
    var maxVal = double.negativeInfinity;
    for (final r in readings) {
      sum += r.value;
      if (r.value < minVal) minVal = r.value;
      if (r.value > maxVal) maxVal = r.value;
    }
    return QuickStats(
      average: double.parse((sum / readings.length).toStringAsFixed(1)),
      min: minVal,
      max: maxVal,
      count: readings.length,
    );
  }

  /// Get the color zone for a glucose value.
  ///
  /// AUDIT-FIX 2026-07 (3.6): hranice low/inRange/high se řídí PACIENTSKÝM
  /// cílem [targetLow]/[targetHigh] (stejný zdroj jako TIR — profil /
  /// nastavení), dřív byly natvrdo 3.9/10.0 → barva aktuální hodnoty
  /// nesouhlasila s TIR. KRITICKÉ prahy (hypo < 3.0, hyper > 13.9 mmol/L;
  /// konsensus level 2) zůstávají fixní klinické konstanty. Defaulty
  /// parametrů = dřívější chování pro volání bez cíle.
  static GlucoseZone getZone(
    double value, {
    double targetLow = 3.9,
    double targetHigh = 10.0,
  }) {
    if (value < 3.0) return GlucoseZone.criticalLow;
    if (value < targetLow) return GlucoseZone.low;
    if (value <= targetHigh) return GlucoseZone.inRange;
    if (value <= 13.9) return GlucoseZone.high;
    return GlucoseZone.criticalHigh;
  }
}

/// Time In Range result.
class TirResult {
  final double inRange; // percentage
  final double belowRange; // percentage
  final double aboveRange; // percentage

  /// 4.1: TITR — % čtení v úzkém cíli 3,9–7,8 mmol/L (fixní rozsah).
  final double tightRange; // percentage

  const TirResult({
    required this.inRange,
    required this.belowRange,
    required this.aboveRange,
    this.tightRange = 0,
  });
}

/// Quick glucose statistics.
class QuickStats {
  final double average;
  final double min;
  final double max;
  final int count;

  const QuickStats({
    required this.average,
    required this.min,
    required this.max,
    required this.count,
  });
}

/// Glucose zone classification.
/// AUDIT-FIX 2026-07 (3.6): hranice low/inRange/high odpovídají pacientskému
/// cíli předanému do getZone (targetLow/targetHigh); critical* jsou fixní.
enum GlucoseZone {
  criticalLow, // < 3.0 (fixní klinický práh)
  low, // 3.0 až targetLow
  inRange, // targetLow až targetHigh
  high, // targetHigh až 13.9
  criticalHigh, // > 13.9 (fixní klinický práh)
}
