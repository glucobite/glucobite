// ⭐ B18.4 (2. 10. 2026, runbook B18.4, M-104): pruh „Čas v rozmezí" ve
// Statistikách = POD CÍLEM + v cíli + nad cílem = 100 %.
//
// Dnes spadne: pruh skládal `tbr1Percent` (fixní 3,9) + TIR + nad cílem ⇒
// u cíle 3,8–7,8 (1 % < 3,8, 3 % = 3,8, 80 % 3,9–7,8, 16 % > 7,8)
// 4 + 83 + 16 = 103 %. Po opravě 1 + 83 + 16 = 100 % a „z toho pod 3,9: 4 %".
//
//     cd mobile && flutter test test/data/models/cgm_stats_pod_cilem_2026_10_02_test.dart
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/statistics_models.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';

Map<String, dynamic> odpoved({Object? belowTarget}) => {
      'period_days': 14,
      'avg_glucose': 6.8,
      'sd_glucose': 1.9,
      'cv_percent': 28.0,
      'gmi_percent': 6.3,
      'gmi_mmolmol': 45.0,
      'tir_percent': 83.0,
      'tbr1_percent': 4.0,
      'tbr2_percent': 0.0,
      'tar1_percent': 16.0,
      'tar2_percent': 0.0,
      'total_readings': 3800,
      'sensor_active_percent': 96.0,
      'tir_low': 3.8,
      'tir_high': 7.8,
      if (belowTarget != null) 'below_target_percent': belowTarget,
    };

void main() {
  test('pruh_je_rozklad_na_100_procent_2026_10_02', () {
    final s = CGMStats.fromJson(odpoved(belowTarget: 1.0));
    expect(s.belowTargetPercent, 1.0);
    expect(s.belowTargetForBar, 1.0);
    expect(s.belowTargetForBar + s.tirPercent + s.tar1Percent, 100.0);
    expect(s.belowTargetForBar, isNot(s.tbr1Percent),
        reason: '⛔ pod cílem (< 3,8) ≠ pod 3,9 (fixní práh)',);
  });

  test('starsi_server_bez_pole_doplnek_do_100_ne_tbr1_2026_10_02', () {
    final s = CGMStats.fromJson(odpoved());
    expect(s.belowTargetPercent, isNull, reason: 'chybějící ≠ 0 (DK11)');
    expect(s.belowTargetForBar, 1.0); // 100 − 83 − 16
  });

  test('bez_dat_pod_cilem_0_2026_10_02', () {
    const s = CGMStats(
      periodDays: 14, avgGlucose: 0, sdGlucose: 0, cvPercent: 0,
      gmiPercent: 0, gmiMmolmol: 0, tirPercent: 0, tbr1Percent: 0,
      tbr2Percent: 0, tar1Percent: 0, tar2Percent: 0, totalReadings: 0,
      sensorActivePercent: 0,
    );
    expect(s.belowTargetForBar, 0);
  });

  test('pod_pruhem_z_toho_pod_3_9_2026_10_02', () {
    final s = CGMStats.fromJson(odpoved(belowTarget: 1.0));
    expect(textZTohoPod39(s), 'z toho pod 3,9: 4,0 %');
  });
}
