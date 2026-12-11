/// M150: Report data model — mirrors backend ReportDataResponse.
library;

class ReportData {
  final int periodDays;
  final String periodFrom;
  final String periodTo;
  final String generatedAt;
  final ReportCGMData cgm;
  final ReportInsulinData insulin;
  final ReportDataQuality quality;
  final String patientName;

  const ReportData({
    required this.periodDays, required this.periodFrom,
    required this.periodTo, required this.generatedAt,
    required this.cgm, required this.insulin, required this.quality,
    this.patientName = 'Pacient',
  });

  factory ReportData.fromJson(Map<String, dynamic> j) => ReportData(
    periodDays: j['period_days'] as int,
    periodFrom: j['period_from'] as String,
    periodTo: j['period_to'] as String,
    generatedAt: j['generated_at'] as String,
    patientName: j['patient_name'] as String? ?? 'Pacient',
    cgm: ReportCGMData.fromJson(j['cgm'] as Map<String, dynamic>),
    insulin: ReportInsulinData.fromJson(j['insulin'] as Map<String, dynamic>),
    quality: ReportDataQuality.fromJson(j['quality'] as Map<String, dynamic>),
  );
}

class ReportCGMData {
  final double avgGlucose, sdGlucose, cvPercent, gmiPercent, gmiMmolmol;
  final double tirPercent, tbr1Percent, tbr2Percent, tar1Percent, tar2Percent;
  final int totalReadings;
  final double sensorActivePercent;
  final List<Map<String, dynamic>> dailyTir;

  const ReportCGMData({
    required this.avgGlucose, required this.sdGlucose, required this.cvPercent,
    required this.gmiPercent, required this.gmiMmolmol, required this.tirPercent,
    required this.tbr1Percent, required this.tbr2Percent, required this.tar1Percent,
    required this.tar2Percent, required this.totalReadings,
    required this.sensorActivePercent, required this.dailyTir,
  });

  factory ReportCGMData.fromJson(Map<String, dynamic> j) => ReportCGMData(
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
    dailyTir: (j['daily_tir'] as List).cast<Map<String, dynamic>>(),
  );

  String get cvInterpretation =>
      cvPercent <= 36 ? 'Stabilni' : cvPercent <= 45 ? 'Mirna variabilita' : 'Vysoka variabilita';
}

class ReportInsulinData {
  final double avgTdd, avgRapidDaily, avgSlowDaily;
  final int totalRapidDoses, totalSlowDoses;
  final List<Map<String, dynamic>> dailyTdd;
  final double? avgBolusTiming;
  final int mealsWith, mealsWithout;
  final List<Map<String, dynamic>> isfEstimates;

  const ReportInsulinData({
    required this.avgTdd, required this.avgRapidDaily, required this.avgSlowDaily,
    required this.totalRapidDoses, required this.totalSlowDoses,
    required this.dailyTdd, this.avgBolusTiming,
    required this.mealsWith, required this.mealsWithout, required this.isfEstimates,
  });

  factory ReportInsulinData.fromJson(Map<String, dynamic> j) => ReportInsulinData(
    avgTdd: (j['avg_tdd'] as num).toDouble(),
    avgRapidDaily: (j['avg_rapid_daily'] as num).toDouble(),
    avgSlowDaily: (j['avg_slow_daily'] as num).toDouble(),
    totalRapidDoses: j['total_rapid_doses'] as int,
    totalSlowDoses: j['total_slow_doses'] as int,
    dailyTdd: (j['daily_tdd'] as List).cast<Map<String, dynamic>>(),
    avgBolusTiming: j['avg_bolus_timing_min'] != null
        ? (j['avg_bolus_timing_min'] as num).toDouble() : null,
    mealsWith: j['meals_with_bolus'] as int,
    mealsWithout: j['meals_without_bolus'] as int,
    isfEstimates: (j['isf_estimates'] as List).cast<Map<String, dynamic>>(),
  );
}

class ReportDataQuality {
  final int periodDays, validDays;
  final double completenessPct, cgmCoveragePct;
  final bool hasInsulinData, hasSlowInsulin, hasMealData, hasIobData, hasGarminData;
  final List<String> warnings;
  final String dataFrom, dataTo;

  const ReportDataQuality({
    required this.periodDays, required this.validDays,
    required this.completenessPct, required this.cgmCoveragePct,
    required this.hasInsulinData, required this.hasSlowInsulin,
    required this.hasMealData, required this.hasIobData, required this.hasGarminData,
    required this.warnings, required this.dataFrom, required this.dataTo,
  });

  factory ReportDataQuality.fromJson(Map<String, dynamic> j) => ReportDataQuality(
    periodDays: j['period_days'] as int,
    validDays: j['valid_days'] as int,
    completenessPct: (j['completeness_pct'] as num).toDouble(),
    cgmCoveragePct: (j['cgm_coverage_pct'] as num).toDouble(),
    hasInsulinData: j['has_insulin_data'] as bool,
    hasSlowInsulin: j['has_slow_insulin'] as bool,
    hasMealData: j['has_meal_data'] as bool,
    hasIobData: j['has_iob_data'] as bool,
    hasGarminData: j['has_garmin_data'] as bool,
    warnings: (j['warnings'] as List).cast<String>(),
    dataFrom: j['data_from'] as String,
    dataTo: j['data_to'] as String,
  );
}
