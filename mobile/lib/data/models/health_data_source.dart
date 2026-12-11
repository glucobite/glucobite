/// M145/M293: Preferred data source for health metrics.
///
/// Sources: Health Connect, Garmin CIQ, Oura Ring.
/// `auto` resolves per D-OURA-003: Oura=night, Garmin=day.
enum HealthDataSource {
  auto,
  healthConnect,
  garminCiq,
  ouraRing; // M293

  String get displayName {
    switch (this) {
      case HealthDataSource.auto:
        return 'Automaticky';
      case HealthDataSource.healthConnect:
        return 'Health Connect';
      case HealthDataSource.garminCiq:
        return 'Garmin Widget';
      case HealthDataSource.ouraRing:
        return 'Oura Ring';
    }
  }

  String get key {
    switch (this) {
      case HealthDataSource.auto:
        return 'auto';
      case HealthDataSource.healthConnect:
        return 'health_connect';
      case HealthDataSource.garminCiq:
        return 'garmin_ciq';
      case HealthDataSource.ouraRing:
        return 'oura_ring';
    }
  }

  static HealthDataSource fromKey(String? key) {
    switch (key) {
      case 'health_connect':
        return HealthDataSource.healthConnect;
      case 'garmin_ciq':
        return HealthDataSource.garminCiq;
      case 'oura_ring':
        return HealthDataSource.ouraRing;
      default:
        return HealthDataSource.auto;
    }
  }
}

/// SharedPreferences keys for data source preferences.
class HealthDataSourceKeys {
  static const String steps = 'health_data_source_steps';
  static const String sleep = 'health_data_source_sleep';
  static const String heartRate = 'health_data_source_hr';
  static const String calories = 'health_data_source_calories';
  // M293: New metrics
  static const String hrv = 'health_data_source_hrv';
  static const String stress = 'health_data_source_stress';
  static const String temperature = 'health_data_source_temp';
  static const String spo2 = 'health_data_source_spo2';
  static const String bodyBattery = 'health_data_source_bb';
}

// ⛔ 2026-08: `MetricSources` (tabulka „které zdroje umí kterou metriku"
// + `resolveAuto`) ODSTRANĚNA. Byla to DRUHÁ, ROZEŠLÁ definice téhož pravidla,
// které rozhoduje server ve `services/wearable_source_priority.py`:
//   * nabízela HRV z Garminu, ačkoli Connect IQ HRV nevystavuje (ověřeno) —
//     uživatel si mohl zvolit zdroj, který tu hodnotu nikdy nepošle,
//   * znala „teplotu", kterou serverový resolver vůbec nemá,
//   * neznala dechovou frekvenci ani SpO₂ z Garminu (migrace 0078),
//   * u spánku vynechávala Garmin, který ho posílat umí.
// Náhrada: `kWearableSourceFamilies` ve `data/models/wearable_metric_catalog.dart`,
// které serverový registr zrcadlí a mají u sebe napsané PROČ.
