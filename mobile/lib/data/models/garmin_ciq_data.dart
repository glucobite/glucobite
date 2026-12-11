import 'package:flutter/foundation.dart';

/// M142: Garmin Connect IQ realtime data from watch widget.
/// Fetched from GET /api/v1/garmin-ciq/latest.
///
/// ⭐ 2026-09-21: `/latest` má vedle plochých klíčů (`heart_rate`, …) aditivní
/// blok `metrics` s ČASEM KAŽDÉ METRIKY ZVLÁŠŤ:
///
///     "metrics": {"heart_rate": {"value": 64, "timestamp": "…"}, …}
///
/// Widget v2 posílá vzorky per metriku s vlastními časy, takže tep může být
/// z před minuty a Body Battery z před hodiny. Ploché klíče server ořízne
/// na jeden okamžik (metriky starší než pár minut od nejnovější pošle jako
/// `null`) — proto karta dřív ukazovala „—“ u hodnoty, kterou server měl,
/// jen starší. 🪤 Appka blok `metrics` do 21. 9. vůbec nečetla
/// (grep `'metrics'` v `data/remote/garmin*` = 0).
///
/// Pravidlo: **hodnota se ukáže vždy s poctivým stářím** — blok `metrics` má
/// přednost, ploché klíče jsou fallback pro starší server. ⛔ Nikdy se
/// nevymýšlí čas: metrika bez vlastního razítka má `*At == null`.
class GarminCIQData {
  final DateTime timestamp;
  final int? heartRate;
  final int? bodyBattery;
  final int? stress;
  final int? steps;

  /// Čas KAŽDÉ metriky zvlášť (blok `metrics`). `null` = server ho neposlal.
  final DateTime? heartRateAt;
  final DateTime? bodyBatteryAt;
  final DateTime? stressAt;
  final DateTime? stepsAt;

  /// T2-A (O3 A, 29. 9. 2026): blok `dashboard_metrics` z `/latest` —
  /// kontrakt `docs/tester1/KONTRAKT-GARMIN-METRIKY.md`. Prázdné, když ho
  /// server neposlal (starší backend) ⇒ viz [hasDashboardMetrics] a [metric].
  final Map<String, GarminMetricValue> dashboardMetrics;

  /// `true` = server poslal blok `dashboard_metrics` (i kdyby byl celý `null`).
  final bool hasDashboardMetrics;

  /// Kdy appka odpověď dostala (hodiny telefonu). K `age_seconds` se přičte
  /// čas od načtení, ať stáří mezi 5min obnovami „nezamrzne".
  final DateTime? receivedAt;

  const GarminCIQData({
    required this.timestamp,
    this.heartRate,
    this.bodyBattery,
    this.stress,
    this.steps,
    this.heartRateAt,
    this.bodyBatteryAt,
    this.stressAt,
    this.stepsAt,
    this.dashboardMetrics = const <String, GarminMetricValue>{},
    this.hasDashboardMetrics = false,
    this.receivedAt,
  });

  /// Hodnota metriky pro slot na dashboardu (O3 A).
  ///
  /// * nový server ⇒ položka z `dashboard_metrics` (chybějící / poškozená
  ///   = [GarminMetricValue.missing], ⛔ nikdy 0),
  /// * starý server (blok chybí) ⇒ 4 historické metriky z plochých klíčů
  ///   a bloku `metrics` (dnešní logika), zbylých 7 = chybí („—").
  GarminMetricValue metric(String key) {
    if (hasDashboardMetrics) {
      return dashboardMetrics[key] ?? GarminMetricValue.missing(key);
    }
    final (num? v, DateTime? at) = switch (key) {
      GarminMetricKeys.heartRate => (heartRate, heartRateAt),
      GarminMetricKeys.bodyBattery => (bodyBattery, bodyBatteryAt),
      GarminMetricKeys.stress => (stress, stressAt),
      GarminMetricKeys.steps => (steps, stepsAt),
      _ => (null, null),
    };
    if (v == null) return GarminMetricValue.missing(key);
    return GarminMetricValue(
      key: key,
      value: v,
      // ⛔ Čas se nevymýšlí: plochý klíč bez vlastního razítka má `null`.
      measuredAt: at,
      unit: GarminMetricKeys.units[key] ?? '',
      kind: GarminMetricKeys.kinds[key] ?? GarminMetricKeys.kindSample,
    );
  }

  factory GarminCIQData.fromJson(
    Map<String, dynamic> j, {
    DateTime? receivedAt,
  }) {
    final metrics = j['metrics'];
    // Blok `metrics` má přednost; když pro klíč chybí, spadne se na plochý
    // klíč (starší server / kompatibilita). ⚠️ Poškozený záznam v bloku
    // (ne-mapa, nečitelný čas) NESMÍ shodit celou kartu — chová se, jako by
    // tam nebyl.
    (int? value, DateTime? at) pick(String key) {
      if (metrics is Map) {
        final m = metrics[key];
        if (m is Map) {
          final raw = m['value'];
          final ts = m['timestamp'];
          return (
            raw is num ? raw.toInt() : null,
            ts is String ? DateTime.tryParse(ts) : null,
          );
        }
      }
      final flat = j[key];
      return (flat is num ? flat.toInt() : null, null);
    }

    final hr = pick('heart_rate');
    final bb = pick('body_battery');
    final st = pick('stress');
    final sp = pick('steps');

    // T2-A: `dashboard_metrics` (kontrakt kap. 3–6). Neznámé klíče se
    // ignorují, chybějící = null, poškozená položka = null (⛔ nesmí shodit
    // kartu).
    final dm = j['dashboard_metrics'];
    final parsed = <String, GarminMetricValue>{};
    if (dm is Map) {
      for (final key in GarminMetricKeys.all) {
        parsed[key] = GarminMetricValue.fromJson(key, dm[key]);
      }
    }
    return GarminCIQData(
      timestamp: DateTime.parse(j['timestamp'] as String),
      heartRate: hr.$1,
      bodyBattery: bb.$1,
      stress: st.$1,
      steps: sp.$1,
      heartRateAt: hr.$2,
      bodyBatteryAt: bb.$2,
      stressAt: st.$2,
      stepsAt: sp.$2,
      dashboardMetrics: parsed,
      hasDashboardMetrics: dm is Map,
      receivedAt: receivedAt ?? DateTime.now(),
    );
  }

  /// Minutes since this reading was recorded.
  int get minutesSinceLastSync =>
      DateTime.now().toUtc().difference(timestamp.toUtc()).inMinutes;

  /// Data older than 15 minutes = stale.
  bool get isStale => minutesSinceLastSync > 15;

  /// Od kolika minut rozdílu proti hlavičce karty se u metriky ukáže
  /// vlastní stáří. Pod tím je to „tentýž okamžik“ a text by jen rušil.
  static const int metricAgeThresholdMinutes = 5;

  /// Stáří jedné metriky pro UI — `null` = nic neukazovat.
  ///
  /// Ukáže se jen, když je metrika o [metricAgeThresholdMinutes]+ minut
  /// STARŠÍ než hlavička karty ([timestamp] = nejnovější metrika). Metrika
  /// bez vlastního razítka (`null`) nemá co ukázat — ⛔ čas se nevymýšlí.
  String? metricAgeLabel(DateTime? at, {DateTime? now}) {
    if (at == null) return null;
    final lag = timestamp.toUtc().difference(at.toUtc()).inMinutes;
    if (lag < metricAgeThresholdMinutes) return null;
    final minutes =
        (now ?? DateTime.now()).toUtc().difference(at.toUtc()).inMinutes;
    if (minutes < 0) return null; // hodiny hodinek napřed → radši nic
    if (minutes < 60) return 'před ${minutes}min';
    final hours = minutes ~/ 60;
    if (hours < 48) return 'před ${hours}h';
    return 'před ${hours ~/ 24}d';
  }

  /// Stress zone label.
  String get stressZone {
    if (stress == null) return '—';
    if (stress! <= 25) return 'Klidný';
    if (stress! <= 50) return 'Nízký';
    if (stress! <= 75) return 'Střední';
    return 'Vysoký';
  }
}

/// Single historical reading from GET /api/v1/garmin-ciq/history.
/// Used for Body Battery and Stress 24h charts.
class GarminCIQReading {
  final DateTime timestamp;
  final int? heartRate;
  final int? bodyBattery;
  final int? stress;
  final int? steps;

  const GarminCIQReading({
    required this.timestamp,
    this.heartRate,
    this.bodyBattery,
    this.stress,
    this.steps,
  });

  factory GarminCIQReading.fromJson(Map<String, dynamic> j) =>
      GarminCIQReading(
        timestamp: DateTime.parse(j['timestamp'] as String).toLocal(),
        heartRate: j['heart_rate'] as int?,
        bodyBattery: j['body_battery'] as int?,
        stress: j['stress'] as int?,
        steps: j['steps'] as int?,
      );
}

/// T2-A (O3 A): klíče 11 metrik z kontraktu `dashboard_metrics`
/// (`docs/tester1/KONTRAKT-GARMIN-METRIKY.md`, kap. 4) — pořadí = pořadí
/// v odpovědi serveru i v nabídce slotů.
abstract final class GarminMetricKeys {
  static const String heartRate = 'heart_rate';
  static const String bodyBattery = 'body_battery';
  static const String stress = 'stress';
  static const String steps = 'steps';
  static const String restingHeartRate = 'resting_heart_rate';
  static const String calories = 'calories';
  static const String floors = 'floors';
  static const String activeMinutes = 'active_minutes';
  static const String respiration = 'respiration';
  static const String spo2 = 'spo2';
  static const String distance = 'distance';

  static const List<String> all = <String>[
    heartRate,
    bodyBattery,
    stress,
    steps,
    restingHeartRate,
    calories,
    floors,
    activeMinutes,
    respiration,
    spo2,
    distance,
  ];

  /// ⭐ Výchozí 4 sloty = dnešní karta (TF, Body Battery, stres, kroky).
  static const List<String> defaultSlots = <String>[
    heartRate,
    bodyBattery,
    stress,
    steps,
  ];

  static const int slotCount = 4;

  static const String kindSample = 'sample';
  static const String kindDayTotal = 'day_total';
  static const String kindAvg7d = 'avg_7d';

  /// `kind` podle kontraktu — pro starší server, který ho neposílá.
  static const Map<String, String> kinds = <String, String>{
    heartRate: kindSample,
    bodyBattery: kindSample,
    stress: kindSample,
    steps: kindDayTotal,
    restingHeartRate: kindAvg7d,
    calories: kindDayTotal,
    floors: kindDayTotal,
    activeMinutes: kindDayTotal,
    respiration: kindSample,
    spo2: kindSample,
    distance: kindDayTotal,
  };

  /// `unit` podle kontraktu.
  static const Map<String, String> units = <String, String>{
    heartRate: 'bpm',
    bodyBattery: 'score',
    stress: 'score',
    steps: 'steps',
    restingHeartRate: 'bpm',
    calories: 'kcal',
    floors: 'floors',
    activeMinutes: 'min',
    respiration: 'breaths/min',
    spo2: '%',
    distance: 'm',
  };

  /// Uložené sloty → přesně [slotCount] známých klíčů. Neznámý / chybějící
  /// slot ⇒ výchozí metrika toho slotu (⛔ nic nespadne, nic nezmizí potichu:
  /// slot vždy něco ukazuje).
  static List<String> sanitizeSlots(Object? raw) {
    final out = List<String>.of(defaultSlots);
    if (raw is List) {
      for (var i = 0; i < slotCount && i < raw.length; i++) {
        final v = raw[i];
        if (v is String && all.contains(v)) out[i] = v;
      }
    }
    return List<String>.unmodifiable(out);
  }
}

/// T2-A: jedna položka `dashboard_metrics.<klíč>`.
///
/// Pravidlo kontraktu: `value`, `measured_at` a `age_seconds` jsou buď
/// všechny vyplněné, nebo všechny `null`. Porušení (hodnota bez čitelného
/// času) se bere jako **chybějící** — ⛔ hodnota bez stáří se neukazuje.
@immutable
class GarminMetricValue {
  const GarminMetricValue({
    required this.key,
    this.value,
    this.measuredAt,
    this.ageSeconds,
    required this.unit,
    required this.kind,
  });

  /// Chybějící hodnota („—", ⛔ nikdy 0).
  factory GarminMetricValue.missing(String key) => GarminMetricValue(
        key: key,
        unit: GarminMetricKeys.units[key] ?? '',
        kind: GarminMetricKeys.kinds[key] ?? GarminMetricKeys.kindSample,
      );

  /// Poškozená položka (není mapa, nečitelný čas) ⇒ [GarminMetricValue.missing].
  factory GarminMetricValue.fromJson(String key, Object? raw) {
    if (raw is! Map) return GarminMetricValue.missing(key);
    final unit = raw['unit'];
    final kind = raw['kind'];
    final base = GarminMetricValue.missing(key);
    final unitS = unit is String && unit.isNotEmpty ? unit : base.unit;
    final kindS = kind is String && kind.isNotEmpty ? kind : base.kind;
    final v = raw['value'];
    final at = raw['measured_at'];
    final age = raw['age_seconds'];
    final atParsed = at is String ? DateTime.tryParse(at) : null;
    if (v is! num || !v.isFinite || atParsed == null) {
      return GarminMetricValue(key: key, unit: unitS, kind: kindS);
    }
    return GarminMetricValue(
      key: key,
      value: v,
      measuredAt: atParsed,
      // Kontrakt: nikdy záporné; pro jistotu ořez na 0.
      ageSeconds: age is num && age.isFinite ? (age < 0 ? 0 : age.toInt()) : null,
      unit: unitS,
      kind: kindS,
    );
  }

  final String key;

  /// `null` = chybí („—"). Naměřená 0 = 0.
  final num? value;
  final DateTime? measuredAt;
  final int? ageSeconds;
  final String unit;
  final String kind;

  bool get isMissing => value == null;

  /// Stáří hodnoty. Přednost má `age_seconds` (nezávisí na hodinách
  /// telefonu) + čas od načtení; bez něj z `measured_at`. `null` = neznámé.
  Duration? age({required DateTime now, DateTime? receivedAt}) {
    if (value == null) return null;
    final a = ageSeconds;
    if (a != null) {
      var extra = Duration.zero;
      if (receivedAt != null) {
        final d = now.difference(receivedAt);
        if (!d.isNegative) extra = d;
      }
      return Duration(seconds: a) + extra;
    }
    final at = measuredAt;
    if (at == null) return null;
    final d = now.toUtc().difference(at.toUtc());
    return d.isNegative ? Duration.zero : d;
  }
}
