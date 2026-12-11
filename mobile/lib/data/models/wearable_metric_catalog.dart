// Katalog wearable metrik — názvy, jednotky, formátování a rodiny zdrojů.
//
// ⚠️ TENHLE SOUBOR ZRCADLÍ SERVER. Zdrojem pravdy je
// `backend/services/wearable_source_priority.py` (registr `_REGISTRY`,
// `PREF_KEY_MAP`, `_ZERO_IS_REAL`). Server žádný introspekční endpoint
// registru nemá, takže se seznam musí držet ručně — při přidání metriky na
// serveru přidej řádek i sem, jinak ji appka dostane, ale nepojmenuje.
//
// ⛔ CO TENHLE SOUBOR NEDĚLÁ: nic nepočítá a nic nerozhoduje. Kdo u které
// metriky vyhrává, rozhoduje VÝHRADNĚ server; tady jsou jen popisky, aby šlo
// uživateli vysvětlit, proč to tak je.
library;

import 'package:flutter/material.dart';

import 'package:mobile/data/models/health_data_source.dart';

/// ID zdrojů tak, jak je vrací `/api/v1/wearables/daily` v poli `source`.
/// ⚠️ NEJSOU totožná s klíči, pod kterými se ukládá PREFERENCE
/// (`HealthDataSource.key` = `garmin_ciq` / `oura_ring` / `health_connect`).
/// Server rozumí obojímu (`SOURCE_KEY_MAP`), appka je proto překládá.
class WearableSourceIds {
  WearableSourceIds._();

  static const String oura = 'oura';
  static const String garmin = 'garmin';
  static const String healthConnect = 'health_connect';

  /// Krátký název zdroje pro odznak u hodnoty. Neznámý zdroj (server je
  /// novější než appka) se zobrazí tak, jak přišel — ⛔ nikdy se nezamlčí.
  static String label(String source) {
    switch (source) {
      case oura:
        return 'Oura';
      case garmin:
        return 'Garmin';
      case healthConnect:
        return 'Health Connect';
      default:
        return source;
    }
  }

  /// Překlad ID zdroje na hodnotu preference ukládanou do profilu.
  static HealthDataSource? toPreference(String source) {
    switch (source) {
      case oura:
        return HealthDataSource.ouraRing;
      case garmin:
        return HealthDataSource.garminCiq;
      case healthConnect:
        return HealthDataSource.healthConnect;
      default:
        return null;
    }
  }
}

/// Způsob, jakým se hodnota převede na text.
enum WearableFormat {
  /// Celé číslo (kroky, patra, počet měření).
  integer,

  /// Celé číslo + jednotka (kcal, bpm, min).
  integerUnit,

  /// Jedno desetinné místo + jednotka (SpO₂, dechy).
  decimalUnit,

  /// Sekundy → „7 h 42 min".
  durationSeconds,

  /// Metry → „8,4 km" / „620 m".
  distanceMeters,

  /// Skóre 0–100 → „82 / 100".
  score,
}

/// Skupina metrik na obrazovce. Skupina, ve které nic není, se NEVYKRESLÍ.
enum WearableGroup { movement, heart, sleep, breathing }

extension WearableGroupLabel on WearableGroup {
  String get title {
    switch (this) {
      case WearableGroup.movement:
        return 'Pohyb';
      case WearableGroup.heart:
        return 'Srdce a energie';
      case WearableGroup.sleep:
        return 'Spánek';
      case WearableGroup.breathing:
        return 'Dýchání a okysličení';
    }
  }
}

/// Popis jedné metriky.
class WearableMetricDef {
  const WearableMetricDef({
    required this.key,
    required this.label,
    required this.group,
    required this.format,
    required this.icon,
    this.unit = '',
  });

  final String key;
  final String label;
  final WearableGroup group;
  final WearableFormat format;
  final IconData icon;
  final String unit;
}

/// ⭐ Registr metrik v pořadí, v jakém se mají zobrazovat.
/// Zrcadlí `_REGISTRY` v `wearable_source_priority.py` (migrace 0078 přidala
/// kalorie, patra, aktivní minuty, vzdálenost, respiraci a SpO₂ s počtem měření).
const List<WearableMetricDef> kWearableMetrics = <WearableMetricDef>[
  // ── Pohyb ────────────────────────────────────────────────────────────
  WearableMetricDef(
    key: 'steps',
    label: 'Kroky',
    group: WearableGroup.movement,
    format: WearableFormat.integer,
    icon: Icons.directions_walk,
  ),
  WearableMetricDef(
    key: 'calories',
    label: 'Kalorie',
    group: WearableGroup.movement,
    format: WearableFormat.integerUnit,
    unit: 'kcal',
    icon: Icons.local_fire_department_outlined,
  ),
  WearableMetricDef(
    key: 'distance',
    label: 'Vzdálenost',
    group: WearableGroup.movement,
    format: WearableFormat.distanceMeters,
    icon: Icons.route_outlined,
  ),
  WearableMetricDef(
    key: 'floors',
    label: 'Vyšlapaná patra',
    group: WearableGroup.movement,
    format: WearableFormat.integer,
    icon: Icons.stairs_outlined,
  ),
  WearableMetricDef(
    key: 'active_minutes',
    label: 'Aktivní minuty',
    group: WearableGroup.movement,
    format: WearableFormat.integerUnit,
    unit: 'min',
    icon: Icons.timer_outlined,
  ),
  // ── Srdce a energie ──────────────────────────────────────────────────
  WearableMetricDef(
    key: 'resting_hr',
    label: 'Klidový tep',
    group: WearableGroup.heart,
    format: WearableFormat.integerUnit,
    unit: 'bpm',
    icon: Icons.favorite_outline,
  ),
  WearableMetricDef(
    key: 'hrv',
    label: 'HRV (variabilita tepu)',
    group: WearableGroup.heart,
    format: WearableFormat.integerUnit,
    unit: 'ms',
    icon: Icons.monitor_heart_outlined,
  ),
  WearableMetricDef(
    key: 'stress',
    label: 'Stres',
    group: WearableGroup.heart,
    format: WearableFormat.integer,
    icon: Icons.bolt_outlined,
  ),
  WearableMetricDef(
    key: 'body_battery_high',
    label: 'Body Battery — nejvíc za den',
    group: WearableGroup.heart,
    format: WearableFormat.integerUnit,
    unit: '%',
    icon: Icons.battery_charging_full_outlined,
  ),
  WearableMetricDef(
    key: 'body_battery_low',
    label: 'Body Battery — nejmíň za den',
    group: WearableGroup.heart,
    format: WearableFormat.integerUnit,
    unit: '%',
    icon: Icons.battery_2_bar_outlined,
  ),
  // ── Spánek ───────────────────────────────────────────────────────────
  WearableMetricDef(
    key: 'sleep_duration',
    label: 'Délka spánku',
    group: WearableGroup.sleep,
    format: WearableFormat.durationSeconds,
    icon: Icons.bedtime_outlined,
  ),
  WearableMetricDef(
    key: 'sleep_score',
    label: 'Skóre spánku',
    group: WearableGroup.sleep,
    format: WearableFormat.score,
    icon: Icons.nightlight_outlined,
  ),
  WearableMetricDef(
    key: 'readiness',
    label: 'Připravenost',
    group: WearableGroup.sleep,
    format: WearableFormat.score,
    icon: Icons.spa_outlined,
  ),
  // ── Dýchání a okysličení ─────────────────────────────────────────────
  WearableMetricDef(
    key: 'spo2_avg',
    label: 'SpO₂ — průměr',
    group: WearableGroup.breathing,
    format: WearableFormat.decimalUnit,
    unit: '%',
    icon: Icons.air,
  ),
  WearableMetricDef(
    key: 'spo2_min',
    label: 'SpO₂ — nejnižší',
    group: WearableGroup.breathing,
    format: WearableFormat.decimalUnit,
    unit: '%',
    icon: Icons.arrow_downward,
  ),
  WearableMetricDef(
    key: 'spo2_measurements',
    label: 'SpO₂ — počet měření',
    group: WearableGroup.breathing,
    format: WearableFormat.integer,
    icon: Icons.numbers,
  ),
  WearableMetricDef(
    key: 'respiration_avg',
    label: 'Dechová frekvence — průměr',
    group: WearableGroup.breathing,
    format: WearableFormat.decimalUnit,
    unit: 'dechů/min',
    icon: Icons.waves,
  ),
  WearableMetricDef(
    key: 'respiration_min',
    label: 'Dechová frekvence — nejnižší',
    group: WearableGroup.breathing,
    format: WearableFormat.decimalUnit,
    unit: 'dechů/min',
    icon: Icons.waves_outlined,
  ),
];

final Map<String, WearableMetricDef> _byKey = <String, WearableMetricDef>{
  for (final m in kWearableMetrics) m.key: m,
};

/// Popis metriky, nebo `null` u metriky, kterou tahle verze appky nezná
/// (server může být novější). Volající ji pak zobrazí pod syrovým klíčem.
WearableMetricDef? wearableMetricDef(String key) => _byKey[key];

/// Název metriky pro zobrazení; neznámou metriku vrátí tak, jak přišla —
/// ⛔ raději syrový klíč než zamlčená hodnota.
String wearableMetricLabel(String key) => _byKey[key]?.label ?? key;

// ─── formátování ─────────────────────────────────────────────────────────

/// Oddělovač tisíců = NEZLOMITELNÁ mezera. Obyčejná mezera by dovolila zlom
/// řádku uprostřed čísla — „8" na konci řádku a „421" na začátku dalšího.
const String kThousandsSeparator = '\u{00A0}';

/// Celé číslo s mezerou po tisících („8 421").
String _int(double value) {
  final rounded = value.round();
  final sign = rounded < 0 ? '-' : '';
  final digits = rounded.abs().toString();
  final buffer = StringBuffer();
  for (var i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 == 0) {
      buffer.write(kThousandsSeparator);
    }
    buffer.write(digits[i]);
  }
  return '$sign$buffer';
}

String _decimal(double value, {int places = 1}) =>
    value.toStringAsFixed(places).replaceAll('.', ',');

/// Sekundy → „7 h 42 min" (0 s → „0 min", ⛔ ne pomlčka).
String _duration(double seconds) {
  final total = seconds.round();
  final h = total ~/ 3600;
  final m = (total % 3600) ~/ 60;
  if (h == 0) return '$m min';
  return '$h h $m min';
}

/// Metry → „8,4 km" nad kilometr, jinak „620 m". ⛔ 0 zůstává „0 m".
String _distance(double meters) {
  if (meters.abs() >= 1000) return '${_decimal(meters / 1000)} km';
  return '${_int(meters)} m';
}

/// ⭐ Formátování hodnoty. ⛔ NIKDY nevrací pomlčku ani prázdný řetězec —
/// chybějící hodnota se sem vůbec nedostane (řeší ji volající textem
/// „neměřeno"), takže `0` se tu vždy vykreslí jako `0`.
String formatWearableValue(String metricKey, double value) {
  final def = _byKey[metricKey];
  if (def == null) {
    // Neznámá metrika: ukaž číslo, ať se hodnota neztratí.
    return value == value.roundToDouble() ? _int(value) : _decimal(value);
  }
  switch (def.format) {
    case WearableFormat.integer:
      return _int(value);
    case WearableFormat.integerUnit:
      return '${_int(value)} ${def.unit}';
    case WearableFormat.decimalUnit:
      return '${_decimal(value)} ${def.unit}';
    case WearableFormat.durationSeconds:
      return _duration(value);
    case WearableFormat.distanceMeters:
      return _distance(value);
    case WearableFormat.score:
      return '${_int(value)} / 100';
  }
}

// ─── rodiny zdrojů (obrazovka „Zdroje dat – priorita") ───────────────────

/// Jedna volitelná rodina metrik.
///
/// ⭐ Volí se PER METRIKU (resp. per rodinu), NE per zařízení: spánek z Oury
/// a tep z Garminu je běžný a správný stav.
///
/// ⛔ Rodina bez volby ([choosable] == false) se v UI zobrazí jako informace
/// „jediný možný zdroj" + DŮVOD, ne jako zašedlý přepínač. Uživatel nemá
/// hledat chybu tam, kde žádná není.
class WearableSourceFamily {
  const WearableSourceFamily({
    required this.prefKey,
    required this.title,
    required this.covers,
    required this.defaultOrder,
    required this.reason,
    this.mirrorPrefKeys = const <String>[],
    this.caveat,
  });

  /// Plochý klíč v `user_profiles.data_source_preferences`
  /// (`PREF_KEY_MAP` na serveru).
  final String prefKey;

  final String title;

  /// Co všechno rodina pokrývá — ať je vidět, že „Pohyb" není jen kroky.
  final String covers;

  /// ⭐ VÝCHOZÍ pořadí zdrojů podle serverového registru. První = ten, kdo
  /// vyhrává, pokud si uživatel nezvolí jinak.
  final List<String> defaultOrder;

  /// Proč je výchozí pořadí takové. U jednozdrojových rodin = proč jiná
  /// možnost neexistuje.
  final String reason;

  /// Další lokální klíče SharedPreferences, které se mají přepsat stejnou
  /// volbou. ⚠️ `health_connect_service` čte kalorie pod vlastním klíčem;
  /// bez zrcadlení by rodina „Pohyb" změnila kroky, ale ne kalorie.
  final List<String> mirrorPrefKeys;

  /// Doplňující varování zobrazené pod volbou (např. že minimum SpO₂ dodává
  /// stejně jen Garmin).
  final String? caveat;

  /// Má smysl nabízet volbu? ⛔ Jeden možný zdroj = žádná volba.
  bool get choosable => defaultOrder.length > 1;

  /// Zdroj, který vyhraje bez uživatelské volby.
  String get defaultSource => defaultOrder.first;
}

/// ⭐ Rodiny přesně podle `PREF_KEY_MAP` + `_REGISTRY` na serveru.
///
/// ⛔ Spánek a HRV: HRV umí JEN Oura — Connect IQ ji nevystavuje (ověřeno,
/// nezkoušet znovu). Proto u HRV není co volit a je u ní napsáno proč.
const List<WearableSourceFamily> kWearableSourceFamilies =
    <WearableSourceFamily>[
  WearableSourceFamily(
    prefKey: 'sleep',
    title: 'Spánek',
    covers: 'Délka a fáze spánku, skóre spánku, připravenost',
    defaultOrder: <String>[
      WearableSourceIds.oura,
      WearableSourceIds.garmin,
      WearableSourceIds.healthConnect,
    ],
    reason: 'Oura měří spánek jako svou hlavní úlohu a hlásí i fáze. '
        'Garmin spánek posílá jen tehdy, když má připojený účet Garmin Connect.',
    caveat: 'Skóre spánku a připravenost umí jen Oura — u nich se volba '
        'neprojeví.',
  ),
  WearableSourceFamily(
    prefKey: 'hrv',
    title: 'HRV (variabilita tepu)',
    covers: 'Průměrná HRV přes noc',
    defaultOrder: <String>[WearableSourceIds.oura],
    reason: 'HRV umí jen Oura. Aplikace na hodinkách Garmin (Connect IQ) ji '
        'nevystavuje, takže ji hodinky nemají jak poslat, a Health Connect ji '
        'od nich nedostane. Není tedy z čeho vybírat.',
  ),
  WearableSourceFamily(
    prefKey: 'hr',
    title: 'Klidový tep',
    covers: 'Klidová tepová frekvence',
    defaultOrder: <String>[
      WearableSourceIds.oura,
      WearableSourceIds.garmin,
      WearableSourceIds.healthConnect,
    ],
    reason: 'Oura ho měří ve spánku, tedy v nejklidnějších podmínkách.',
    caveat: '⚠️ Každý zdroj tím myslí trochu něco jiného: Garmin posílá svůj '
        'sedmidenní klouzavý průměr, Oura nejnižší noční tep. Po přepnutí '
        'zdroje se proto hodnota skokem změní — není to chyba měření.',
  ),
  WearableSourceFamily(
    prefKey: 'steps',
    title: 'Pohyb',
    covers: 'Kroky, kalorie, vzdálenost, vyšlapaná patra, aktivní minuty',
    defaultOrder: <String>[
      WearableSourceIds.garmin,
      WearableSourceIds.healthConnect,
    ],
    reason: 'Garmin je první proto, že jeho číslo pochází z jednoho zařízení. '
        'Health Connect může tutéž chůzi dostat od hodinek i od telefonu '
        'zároveň, a pak ji nadhodnotí.',
    mirrorPrefKeys: <String>[HealthDataSourceKeys.calories],
    caveat: 'Vzdálenost, patra a aktivní minuty dodává jen Garmin — u nich se '
        'volba neprojeví.',
  ),
  WearableSourceFamily(
    prefKey: 'stress',
    title: 'Stres',
    covers: 'Průměrná úroveň stresu za den',
    defaultOrder: <String>[WearableSourceIds.garmin],
    reason: 'Stres počítá ze svého senzoru jen Garmin. Oura ani Health Connect '
        'takovou hodnotu nemají.',
  ),
  WearableSourceFamily(
    prefKey: 'bb',
    title: 'Body Battery',
    covers: 'Nejvyšší a nejnižší denní hodnota',
    defaultOrder: <String>[WearableSourceIds.garmin],
    reason: 'Body Battery je vlastní ukazatel Garminu — jinde neexistuje.',
  ),
  WearableSourceFamily(
    prefKey: 'spo2',
    title: 'Okysličení krve (SpO₂)',
    covers: 'Průměr, nejnižší hodnota a počet měření',
    defaultOrder: <String>[
      WearableSourceIds.oura,
      WearableSourceIds.garmin,
      WearableSourceIds.healthConnect,
    ],
    reason: 'Oura měří celou noc souvisle, Garmin jen občas — proto má Oura '
        'věrohodnější průměr.',
    caveat: 'Nejnižší hodnotu a počet měření dodává jen Garmin. Ty tedy '
        'zůstanou z Garminu i tehdy, když si pro průměr zvolíte Ouru.',
  ),
  WearableSourceFamily(
    prefKey: 'respiration',
    title: 'Dechová frekvence',
    covers: 'Průměrná a nejnižší frekvence dechů',
    defaultOrder: <String>[WearableSourceIds.garmin],
    reason: 'Dechovou frekvenci posílá do aplikace jen Garmin. Oura ji sice '
        'měří, ale svým rozhraním nám ji nepředává.',
  ),
];
