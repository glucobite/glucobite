/// M148: Statistics data models for CGM analytics and correlation charts.
library;

import 'package:flutter/widgets.dart' show Locale;

import 'package:mobile/l10n/app_localizations.dart';

class CGMStats {
  final int periodDays;
  final double avgGlucose;
  final double sdGlucose;
  final double cvPercent;
  final double gmiPercent;
  final double gmiMmolmol;
  final double tirPercent;
  final double tbr1Percent;
  final double tbr2Percent;
  final double tar1Percent;
  final double tar2Percent;
  final int totalReadings;
  final double sensorActivePercent;

  /// ⭐ Prahy, ze kterých `tirPercent` / `tar1Percent` na serveru VZNIKLY.
  ///
  /// ⚠️ Od 18. 9. 2026 už to NENÍ vždycky 3,9–10,0 — TIR se počítá z cíle
  /// PACIENTA (`/statistics/cgm-stats` posílá `tir_low` / `tir_high`).
  /// ⛔ TIR bez uvedeného rozmezí je nesdělitelné číslo, proto se rozsah
  /// tahá odsud a ⛔ nikdy se nepíše natvrdo do popisku.
  ///
  /// Výchozí 3,9 / 10,0 jsou tu jen pro STARŠÍ SERVER, který pole ještě
  /// neposílá — ⛔ ne jako „správná" hodnota.
  final double tirLow;
  final double tirHigh;

  /// ⭐ B18.4 (2. 10. 2026, M-104): % času POD CÍLEM PACIENTA (< `tirLow`).
  ///
  /// Pruh „Čas v rozmezí" = pod cílem + v cíli + nad cílem = 100 %.
  /// ⛔ Nezaměňovat s `tbr1Percent` (fixní 3,9) — ten se u cíle od 3,8
  /// s TIR překrývá (dřív 4 + 83 + 16 = 103 %). `null` = starší server
  /// pole neposílá ⇒ viz [belowTargetForBar].
  final double? belowTargetPercent;

  /// ⭐ B19.3 (2. 10. 2026, M-115): TITR 3,9–7,8 ze SERVERU — stejná funkce
  /// a filtry jako report (dřív appka počítala sama z lokální DB s jinými
  /// filtry). `null` = starší server pole neposílá ⇒ TITR se neukáže.
  final double? titrPercent;

  /// ⭐ B19.1 (2. 10. 2026, M-113): počet 24h úseků období s ≥ 70 % dat
  /// (server `gs.dny_s_daty_okna`). `null` = starší server.
  final int? daysWithData;

  /// ⭐ B19.1: stav GMI ze serveru — `ok` (≥ 14 dní s ≥ 70 % dat),
  /// `orientacni` (10–13), `malo_dat` (< 10 ⇒ „—" s vysvětlením).
  /// `null` = starší server ⇒ GMI jako dřív (bez štítku).
  final String? gmiStav;

  const CGMStats({
    required this.periodDays, required this.avgGlucose,
    required this.sdGlucose, required this.cvPercent,
    required this.gmiPercent, required this.gmiMmolmol,
    required this.tirPercent, required this.tbr1Percent,
    required this.tbr2Percent, required this.tar1Percent,
    required this.tar2Percent, required this.totalReadings,
    required this.sensorActivePercent,
    this.tirLow = 3.9, this.tirHigh = 10.0,
    this.belowTargetPercent,
    this.titrPercent,
    this.daysWithData,
    this.gmiStav,
  });

  /// ⭐ B19.1: GMI se při `malo_dat` NEUKAZUJE — „—" (DK11: ⛔ ne číslo
  /// z 1 dne, ⛔ ne 0). Bez hodnocení a bez barvy (GMI nemá uznávaný cíl).
  bool get gmiSkryte => gmiStav == 'malo_dat';

  /// ⭐ B19.1: text dlaždice GMI — „6.8%" nebo „—".
  String get gmiText => gmiSkryte ? '—' : '${gmiPercent.toStringAsFixed(1)}%';

  /// ⭐ B19.1: vysvětlení pod GMI (nebo `null`, když není co říct) — česky
  /// (zachováno pro testy a volající bez kontextu; UI používá [gmiPoznamkaText]).
  String? get gmiPoznamka => gmiPoznamkaText(lookupAppLocalizations(const Locale('cs')));

  /// ⭐ 1.51.0 („Názvy sjednotit“): text pod GMI v jazyce aplikace (dřív natvrdo
  /// česky). Číslo mmol/mol posílá server už ze ZAOKROUHLENÉHO % (jako report).
  String? gmiPoznamkaText(AppLocalizations l10n) {
    final procenta = gmiPercent.toStringAsFixed(1);
    final mmolmol = gmiMmolmol.toStringAsFixed(0);
    switch (gmiStav) {
      case 'malo_dat':
        return daysWithData != null
            ? l10n.gmiPoznamkaMaloDatDny('$daysWithData')
            : l10n.gmiPoznamkaMaloDat;
      case 'orientacni':
        return l10n.gmiPoznamkaOrientacni(procenta, mmolmol);
      case 'ok':
        return l10n.gmiPoznamkaOk(procenta, mmolmol);
      default:
        return null;
    }
  }

  /// ⭐ B18.4: „pod cílem" pro pruh. Starší server pole neposílá ⇒ doplněk
  /// do 100 % (TIR a „nad cílem" jsou ze stejných prahů pacienta, rozklad
  /// je přesný). ⛔ Nikdy `tbr1Percent` — to je jiné měřítko (3,9).
  double get belowTargetForBar {
    final v = belowTargetPercent;
    if (v != null) return v;
    if (totalReadings <= 0) return 0;
    final zbytek = 100 - tirPercent - tar1Percent;
    return zbytek < 0 ? 0.0 : double.parse(zbytek.toStringAsFixed(1));
  }

  /// Popisek rozmezí pro UI — „3.9–10.0 mmol/L".
  /// ⭐ Jedno místo, ať se to nikde nepíše znovu ručně.
  String get tirRangeLabel =>
      '${tirLow.toStringAsFixed(1)}–${tirHigh.toStringAsFixed(1)} mmol/L';

  factory CGMStats.fromJson(Map<String, dynamic> j) => CGMStats(
    periodDays: j['period_days'] as int,
    avgGlucose: (j['avg_glucose'] as num).toDouble(),
    sdGlucose: (j['sd_glucose'] as num).toDouble(),
    cvPercent: (j['cv_percent'] as num).toDouble(),
    gmiPercent: (j['gmi_percent'] as num).toDouble(),
    gmiMmolmol: (j['gmi_mmolmol'] as num).toDouble(),
    tirPercent: (j['tir_percent'] as num).toDouble(),
    tbr1Percent: (j['tbr1_percent'] as num).toDouble(),
    tbr2Percent: (j['tbr2_percent'] as num).toDouble(),
    tar1Percent: (j['tar1_percent'] as num).toDouble(),
    tar2Percent: (j['tar2_percent'] as num).toDouble(),
    totalReadings: j['total_readings'] as int,
    sensorActivePercent: (j['sensor_active_percent'] as num).toDouble(),
    // ⚠️ FAIL-SAFE: starší server pole neposílá → `?? ` na klinický default.
    // ⛔ Nikdy `as num` bez `?`, appka by spadla na starém backendu.
    tirLow: (j['tir_low'] as num?)?.toDouble() ?? 3.9,
    tirHigh: (j['tir_high'] as num?)?.toDouble() ?? 10.0,
    // B18.4: přídavné pole; starší server ho neposílá ⇒ null (⛔ ne 0).
    belowTargetPercent: (j['below_target_percent'] as num?)?.toDouble(),
    // B19.1 / B19.3: přídavná pole; starší server je neposílá ⇒ null.
    titrPercent: (j['titr_percent'] as num?)?.toDouble(),
    daysWithData: (j['days_with_data'] as num?)?.toInt(),
    gmiStav: j['gmi_stav'] as String?,
  );

  /// ⭐ B19.2 (M-114): jeden štítek CV — ≤ 36 % „stabilní", nad 36 %
  /// „vyšší kolísání" (dřív ještě „mírná / vysoká variabilita" bez zdroje).
  String get cvInterpretation =>
      cvPercent <= 36 ? 'Stabilní' : 'Vyšší kolísání';
}

class DailyTIR {
  final DateTime date;
  final double tirPercent;
  final double avgGlucose;
  final int readingCount;

  const DailyTIR({
    required this.date, required this.tirPercent,
    required this.avgGlucose, required this.readingCount,
  });

  factory DailyTIR.fromJson(Map<String, dynamic> j) => DailyTIR(
    date: DateTime.parse(j['date'] as String),
    tirPercent: (j['tir_percent'] as num).toDouble(),
    avgGlucose: (j['avg_glucose'] as num).toDouble(),
    readingCount: j['reading_count'] as int,
  );
}

class IOBCGMPoint {
  final DateTime timestamp;
  final double iobValue;
  final double? cgmValue;

  const IOBCGMPoint({
    required this.timestamp, required this.iobValue, this.cgmValue,
  });

  factory IOBCGMPoint.fromJson(Map<String, dynamic> j) => IOBCGMPoint(
    timestamp: DateTime.parse(j['timestamp'] as String).toLocal(),
    iobValue: (j['iob_value'] as num).toDouble(),
    cgmValue: j['cgm_value'] != null ? (j['cgm_value'] as num).toDouble() : null,
  );
}

class StressCGMPoint {
  final DateTime timestamp;
  final int stress;
  final double cgmValue;

  const StressCGMPoint({
    required this.timestamp, required this.stress, required this.cgmValue,
  });

  factory StressCGMPoint.fromJson(Map<String, dynamic> j) => StressCGMPoint(
    timestamp: DateTime.parse(j['timestamp'] as String).toLocal(),
    stress: j['stress'] as int,
    cgmValue: (j['cgm_value'] as num).toDouble(),
  );
}

/// Sprint 12: one row of "average dose per meal category" statistics.
class MealDoseCategoryStat {
  final String category;
  final int mealCount;
  final double avgDose;
  final double minDose;
  final double maxDose;
  final double totalInsulin;

  const MealDoseCategoryStat({
    required this.category,
    required this.mealCount,
    required this.avgDose,
    required this.minDose,
    required this.maxDose,
    required this.totalInsulin,
  });

  factory MealDoseCategoryStat.fromJson(Map<String, dynamic> j) =>
      MealDoseCategoryStat(
        category: (j['category'] as String?) ?? 'Ostatn\u00ED',
        mealCount: (j['meal_count'] as num?)?.toInt() ?? 0,
        avgDose: (j['avg_dose'] as num?)?.toDouble() ?? 0,
        minDose: (j['min_dose'] as num?)?.toDouble() ?? 0,
        maxDose: (j['max_dose'] as num?)?.toDouble() ?? 0,
        totalInsulin: (j['total_insulin'] as num?)?.toDouble() ?? 0,
      );
}

/// Sprint 12: GET /api/v1/statistics/meal-dose-stats response.
class MealDoseStats {
  final int periodDays;
  final List<MealDoseCategoryStat> categories;
  final int totalMealsWithDose;
  final double totalInsulinU;

  const MealDoseStats({
    required this.periodDays,
    required this.categories,
    required this.totalMealsWithDose,
    required this.totalInsulinU,
  });

  factory MealDoseStats.fromJson(Map<String, dynamic> j) => MealDoseStats(
        periodDays: (j['period_days'] as num?)?.toInt() ?? 0,
        categories: ((j['categories'] as List?) ?? const [])
            .map((e) => MealDoseCategoryStat.fromJson(
                  (e as Map).cast<String, dynamic>(),
                ),)
            .toList(growable: false),
        totalMealsWithDose:
            (j['total_meals_with_dose'] as num?)?.toInt() ?? 0,
        totalInsulinU: (j['total_insulin_u'] as num?)?.toDouble() ?? 0,
      );
}
