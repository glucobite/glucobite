/// M139: Single heart rate data point for timeline graph.
class HRDataPoint {
  final DateTime timestamp;
  final int heartRate;
  final String source;

  const HRDataPoint({
    required this.timestamp,
    required this.heartRate,
    this.source = '',
  });

  Map<String, dynamic> toJson() => {
    // D1 (audit 2026-07): posílej UTC s 'Z', ne naivní lokální čas. Dřív
    // `timestamp.toIso8601String()` u lokálního DateTime vracel ISO BEZ offsetu
    // (např. "2026-07-09T08:00:00.000"), backend to bral jako naive datetime a
    // uložil jako UTC → HR timeline posunutý o lokální offset (v Praze +2 h).
    // `.toUtc()` zaručí koncové 'Z', backend (nově AwareDatetime) hodnotu
    // normalizuje správně.
    'timestamp': timestamp.toUtc().toIso8601String(),
    'heart_rate': heartRate,
    'source': source,
  };
}

/// Jedna skupina čtení Health Connectu = jedno volání pluginu (PA-P2).
///
/// ⭐ SELHÁNÍ ČTENÍ ≠ PRÁZDNÁ DATA. Od PA-P2 nativní vrstva (fork `health`,
/// `HealthDataReader.getData`) při výjimce vrací `PlatformException
/// (HEALTH_CONNECT_NATIVE)`, ⛔ ne prázdný seznam. `HealthConnectService`
/// ji chytí PER SKUPINA, hodnoty té skupiny nechá `null` (neznámo) a skupinu
/// zapíše do [HealthConnectData.readFailed] — ostatní skupiny dne se použijí.
/// (PA-1, 28. 10. 2026: přesunuto sem z `health_connect_foreground_sync.dart`,
/// který ho dál re-exportuje.)
enum HcReadGroup { steps, sleep, heartRate, restingHeartRate, spo2, calories }

/// M135: Health Connect daily data model.
/// Universal — works with Garmin, Samsung, Fitbit, Google Fit etc.
class HealthConnectData {
  final DateTime date;
  final int? steps;
  final int? restingHeartRate;
  final int? avgHeartRate;
  final double? avgSpo2;
  final int? calories;
  final int? sleepDurationSeconds;
  final int? deepSleepSeconds;
  final int? remSleepSeconds;
  final int? lightSleepSeconds;
  // Garmin-only (not available via Health Connect)
  final int? bodyBatteryHigh;
  final int? bodyBatteryLow;
  final int? avgStress;
  final List<String> dataSources;
  // M139: Minutové TF záznamy pro graf
  final List<HRDataPoint> hrTimeline;

  /// ⭐ PA-1 (28. 10. 2026, dřív `Expando` ve foreground sync): skupiny, které
  /// se při čtení dne NEPODAŘILO přečíst. Prázdné = vše přečteno (nebo data
  /// nepřišla z HC čtení). ⛔ Do JSON / cache se nedostane (jen pro sync).
  final Set<HcReadGroup> readFailed;

  const HealthConnectData({
    required this.date,
    this.steps,
    this.restingHeartRate,
    this.avgHeartRate,
    this.avgSpo2,
    this.calories,
    this.sleepDurationSeconds,
    this.deepSleepSeconds,
    this.remSleepSeconds,
    this.lightSleepSeconds,
    this.bodyBatteryHigh,
    this.bodyBatteryLow,
    this.avgStress,
    this.dataSources = const [],
    this.hrTimeline = const [],
    this.readFailed = const <HcReadGroup>{},
  });

  /// Kopie se selhanými skupinami čtení [failed] (PA-1). Ostatní pole beze
  /// změny.
  HealthConnectData withReadFailed(Set<HcReadGroup> failed) =>
      HealthConnectData(
        date: date,
        steps: steps,
        restingHeartRate: restingHeartRate,
        avgHeartRate: avgHeartRate,
        avgSpo2: avgSpo2,
        calories: calories,
        sleepDurationSeconds: sleepDurationSeconds,
        deepSleepSeconds: deepSleepSeconds,
        remSleepSeconds: remSleepSeconds,
        lightSleepSeconds: lightSleepSeconds,
        bodyBatteryHigh: bodyBatteryHigh,
        bodyBatteryLow: bodyBatteryLow,
        avgStress: avgStress,
        dataSources: dataSources,
        hrTimeline: hrTimeline,
        readFailed: failed.isEmpty
            ? const <HcReadGroup>{}
            : Set<HcReadGroup>.unmodifiable(failed),
      );

  String get sleepFormatted {
    if (sleepDurationSeconds == null) return '—';
    final h = sleepDurationSeconds! ~/ 3600;
    final m = (sleepDurationSeconds! % 3600) ~/ 60;
    return '${h}h ${m}min';
  }

  bool get hasAnyData =>
      steps != null ||
      restingHeartRate != null ||
      sleepDurationSeconds != null ||
      avgSpo2 != null ||
      calories != null;

  factory HealthConnectData.fromJson(Map<String, dynamic> j) =>
      HealthConnectData(
        date: DateTime.parse(j['date'] as String),
        steps: j['steps'] as int?,
        restingHeartRate: j['resting_heart_rate'] as int?,
        avgHeartRate: j['avg_heart_rate'] as int?,
        avgSpo2: (j['avg_spo2'] as num?)?.toDouble(),
        calories: j['calories'] as int?,
        sleepDurationSeconds: j['sleep_duration_seconds'] as int?,
        deepSleepSeconds: j['deep_sleep_seconds'] as int?,
        remSleepSeconds: j['rem_sleep_seconds'] as int?,
        lightSleepSeconds: j['light_sleep_seconds'] as int?,
        dataSources:
            (j['data_sources'] as List<dynamic>?)?.cast<String>() ?? [],
      );

  Map<String, dynamic> toJson() => {
        'date': date.toIso8601String(),
        'steps': steps,
        'resting_heart_rate': restingHeartRate,
        'avg_heart_rate': avgHeartRate,
        'avg_spo2': avgSpo2,
        'calories': calories,
        'sleep_duration_seconds': sleepDurationSeconds,
        'deep_sleep_seconds': deepSleepSeconds,
        'rem_sleep_seconds': remSleepSeconds,
        'light_sleep_seconds': lightSleepSeconds,
        'data_sources': dataSources,
      };
}
