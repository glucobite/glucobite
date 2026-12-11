// Odpověď serverového endpointu `GET /api/v1/wearables/daily` (2026-08).
//
// PROČ TENHLE MODEL
// -----------------
// Do 8/2026 si appka tahala data z náramků ze tří míst zvlášť
// (`/garmin-ciq/latest`, `/oura/latest`, lokální Health Connect) a sama si
// rozhodovala, co zobrazí. To byla ČTVRTÁ definice pravidla „kdo vyhrává"
// vedle reportu, alertů a pipeline modelu. Server to teď rozhoduje na jednom
// místě (`backend/services/wearable_source_priority.py`) a sem posílá hodnoty
// UŽ ROZHODNUTÉ. Appka jen kreslí.
//
// ⭐ INVARIANT: hodnota BEZ ZDROJE se sem nepustí.
// `WearableValue.tryParse` vrátí `null`, když v JSONu chybí `source`. Bez
// zdroje nejde vysvětlit skok v řadě po výměně náramku (Oura hlásí u klidového
// tepu nejnižší noční tep, Garmin sedmidenní klouzavý průměr — jiné veličiny),
// a holé číslo, o kterém nevíme, odkud je, umí lhát.
//
// ⛔ NULA NENÍ CHYBĚJÍCÍ HODNOTA. Model nikde nepřevádí 0 na „nic" ani `null`
// na 0. „0 kroků" (den v posteli) a „kroky neměřeny" jsou dvě různá tvrzení
// a rozlišuje je pouze přítomnost klíče v `metrics`.
library;

/// Jedna denní hodnota jedné metriky — ⭐ VŽDY se zdrojem.
class WearableValue {
  const WearableValue({
    required this.value,
    required this.source,
    required this.sourceLabel,
  });

  /// Číselná hodnota tak, jak ji vrátil server. ⛔ `0` je platná hodnota.
  final double value;

  /// ID zdroje: `oura` / `garmin` / `health_connect` (viz `SOURCE_LABELS`
  /// v `wearable_source_priority.py`).
  final String source;

  /// Lidský název zdroje k zobrazení („Garmin", „Oura Ring", …).
  final String sourceLabel;

  /// FAIL-SAFE parser. Vrací `null`, když hodnota chybí, není číslo, **nebo
  /// nemá zdroj** — v takovém případě se raději nezobrazí nic než číslo, u
  /// kterého by uživatel nezjistil, odkud je.
  static WearableValue? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final rawValue = raw['value'];
    final double? value;
    if (rawValue is num) {
      value = rawValue.toDouble();
    } else if (rawValue is String) {
      value = double.tryParse(rawValue.replaceAll(',', '.'));
    } else {
      value = null;
    }
    if (value == null || !value.isFinite) return null;

    final source = raw['source'];
    if (source is! String || source.isEmpty) return null;

    final label = raw['source_label'];
    return WearableValue(
      value: value,
      source: source,
      sourceLabel: (label is String && label.isNotEmpty) ? label : source,
    );
  }

  @override
  String toString() => 'WearableValue($value, $source)';
}

/// Jeden den se všemi metrikami, které pro něj nějaký zdroj dodal.
class WearableDay {
  const WearableDay({required this.date, required this.metrics});

  /// Datum dne. Nepodařilo-li se ISO datum rozparsovat, den se zahodí už
  /// v [WearableDailyResponse.fromJson].
  final DateTime date;

  /// Metrika → hodnota. ⭐ Klíč CHYBÍ = ten den to nikdo neměřil.
  /// ⛔ Nikdy tu není `null` ani dopočtená nula.
  final Map<String, WearableValue> metrics;

  bool has(String metric) => metrics.containsKey(metric);

  WearableValue? operator [](String metric) => metrics[metric];

  static WearableDay? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final date = DateTime.tryParse('${raw['date']}');
    if (date == null) return null;
    final rawMetrics = raw['metrics'];
    final metrics = <String, WearableValue>{};
    if (rawMetrics is Map) {
      rawMetrics.forEach((key, value) {
        if (key is! String) return;
        final parsed = WearableValue.tryParse(value);
        if (parsed != null) metrics[key] = parsed;
      });
    }
    return WearableDay(date: date, metrics: metrics);
  }
}

/// Celá odpověď `/api/v1/wearables/daily`.
class WearableDailyResponse {
  const WearableDailyResponse({
    required this.days,
    required this.sources,
    required this.aggregation,
    required this.missing,
  });

  static const WearableDailyResponse empty = WearableDailyResponse(
    days: <WearableDay>[],
    sources: <String, Map<String, int>>{},
    aggregation: <String, String>{},
    missing: <String>{},
  );

  /// Dny vzestupně (server je tak posílá).
  final List<WearableDay> days;

  /// Metrika → {zdroj: počet dnů}. Proveniencie pro detail hodnoty
  /// („tep: Garmin 12 dní, Oura 2 dny").
  final Map<String, Map<String, int>> sources;

  /// Metrika → slovní popis agregace. ⭐ Zobrazuje se v detailu hodnoty —
  /// číslo, u kterého není poznat, jak vzniklo, umí lhát.
  final Map<String, String> aggregation;

  /// Metriky, které v celém okně NEDODAL žádný připojený zdroj.
  /// ⭐ POZITIVNÍ DETEKCE: server to říká výslovně, ať se v UI neobjeví
  /// prázdné místo, které vypadá jako chyba.
  final Set<String> missing;

  /// Poslední (nejnovější) den s daty.
  WearableDay? get latestDay => days.isEmpty ? null : days.last;

  bool get isEmpty => days.isEmpty;

  factory WearableDailyResponse.fromJson(Map<String, dynamic> json) {
    final days = <WearableDay>[];
    final rawDays = json['days'];
    if (rawDays is List) {
      for (final item in rawDays) {
        final day = WearableDay.tryParse(item);
        if (day != null) days.add(day);
      }
      days.sort((a, b) => a.date.compareTo(b.date));
    }

    final sources = <String, Map<String, int>>{};
    final rawSources = json['sources'];
    if (rawSources is Map) {
      rawSources.forEach((metric, breakdown) {
        if (metric is! String || breakdown is! Map) return;
        final counts = <String, int>{};
        breakdown.forEach((source, count) {
          if (source is String && count is num) counts[source] = count.toInt();
        });
        if (counts.isNotEmpty) sources[metric] = counts;
      });
    }

    final aggregation = <String, String>{};
    final rawAggregation = json['aggregation'];
    if (rawAggregation is Map) {
      rawAggregation.forEach((metric, text) {
        if (metric is String && text is String) aggregation[metric] = text;
      });
    }

    final missing = <String>{};
    final rawMissing = json['missing'];
    if (rawMissing is List) {
      for (final item in rawMissing) {
        if (item is String && item.isNotEmpty) missing.add(item);
      }
    }

    return WearableDailyResponse(
      days: days,
      sources: sources,
      aggregation: aggregation,
      missing: missing,
    );
  }
}
