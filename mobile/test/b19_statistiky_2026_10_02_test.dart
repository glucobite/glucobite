// ⭐ B19 (2. 10. 2026, runbook B19.1–B19.3, B19.6, M-113–M-115, M-135):
// Statistiky v appce — GMI bez hodnocení a až od dostatku dat, TITR ze
// serveru bez zelené, nápověda jen s uznávanými cíli, mrtvý mobilní PDF pryč.
//
// Dnes spadne:
//  * `CGMStats.fromJson` nezná `titr_percent` / `days_with_data` / `gmi_stav`,
//  * GMI se ukáže i z 5 dní dat (dlaždice „6.8%"),
//  * TirBar barví TITR nad 50 % zeleně,
//  * nápověda „Průměr: 6–8 mmol/L" a „GMI < 7%",
//  * `report_generator_service.dart` (mrtvý kód s „GMI < 7 % = výborná") existuje.
//
//     cd mobile && flutter test test/b19_statistiky_2026_10_02_test.dart
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/data/models/statistics_models.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/widgets/ds/tir_bar.dart';

Map<String, dynamic> odpoved({
  Object? titr,
  Object? dny,
  Object? stav,
}) =>
    {
      'period_days': 14,
      'avg_glucose': 8.0,
      'sd_glucose': 2.4,
      'cv_percent': 30.0,
      'gmi_percent': 6.9,
      'gmi_mmolmol': 52.0,
      'tir_percent': 75.0,
      'tbr1_percent': 3.0,
      'tbr2_percent': 0.5,
      'tar1_percent': 22.0,
      'tar2_percent': 4.0,
      'total_readings': 4000,
      'sensor_active_percent': 95.0,
      if (titr != null) 'titr_percent': titr,
      if (dny != null) 'days_with_data': dny,
      if (stav != null) 'gmi_stav': stav,
    };

void main() {
  group('B19.1 GMI', () {
    test('nova_pole_ze_serveru_2026_10_02', () {
      final s = CGMStats.fromJson(odpoved(titr: 48.0, dny: 14, stav: 'ok'));
      expect(s.titrPercent, 48.0);
      expect(s.daysWithData, 14);
      expect(s.gmiStav, 'ok');
      expect(s.gmiText, '6.9%');
      // 🟡 U4 (11. 10. 2026): vykání (rozhodnutí majitele 8. 10.).
      expect(
        s.gmiPoznamka,
        'GMI 6.9 % (52 mmol/mol) — odhad HbA1c z CGM; porovnejte s cílem HbA1c '
        'od lékaře.',
      );
    });

    test('starsi_server_bez_poli_null_ne_0_2026_10_02', () {
      final s = CGMStats.fromJson(odpoved());
      expect(s.titrPercent, isNull, reason: 'chybějící ≠ 0 (DK11)');
      expect(s.daysWithData, isNull);
      expect(s.gmiStav, isNull);
      expect(s.gmiText, '6.9%');
      expect(s.gmiPoznamka, isNull);
    });

    test('malo_dat_pomlcka_s_vysvetlenim_2026_10_02', () {
      final s = CGMStats.fromJson(odpoved(dny: 5, stav: 'malo_dat'));
      expect(s.gmiSkryte, isTrue);
      expect(s.gmiText, '—');
      expect(s.gmiPoznamka, 'GMI se počítá od 10 dní s ≥ 70 % dat (teď 5).');
    });

    test('orientacni_10_az_13_dni_2026_10_02', () {
      final s = CGMStats.fromJson(odpoved(dny: 12, stav: 'orientacni'));
      expect(s.gmiText, '6.9%');
      expect(s.gmiPoznamka, contains('orientační'));
      expect(s.gmiPoznamka, contains('méně než 14 dní'));
    });
  });

  test('b19_2_cv_jeden_stitek_2026_10_02', () {
    expect(
      CGMStats.fromJson({...odpoved(), 'cv_percent': 36.0}).cvInterpretation,
      'Stabilní',
    );
    expect(
      CGMStats.fromJson({...odpoved(), 'cv_percent': 40.0}).cvInterpretation,
      'Vyšší kolísání',
    );
    expect(
      CGMStats.fromJson({...odpoved(), 'cv_percent': 50.0}).cvInterpretation,
      'Vyšší kolísání',
    );
  });

  test('b19_6_napoveda_jen_uznavane_cile_2026_10_02', () {
    expect(textCiluPrehledu, contains('CV ≤ 36 %'));
    expect(textCiluPrehledu, contains('≥ 70 %'));
    expect(textCiluPrehledu, isNot(contains('GMI')));
    expect(textCiluPrehledu, isNot(contains('6–8')));
    expect(textNapovedyPrehledu, isNot(contains('GMI < 7')));
    expect(textNapovedyPrehledu, contains('cílem HbA1c od lékaře'));
  });

  test('b19_6_mrtvy_mobilni_pdf_smazan_2026_10_02', () {
    expect(
      File('lib/core/services/report_generator_service.dart').existsSync(),
      isFalse,
    );
  });

  testWidgets('b19_3_titr_bez_zelene_2026_10_02', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        locale: Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: TirBar(
            inPct: 75,
            lowPct: 3,
            highPct: 22,
            titrPct: 62,
          ),
        ),
      ),
    );
    await tester.pump();
    expect(find.textContaining('TITR'), findsOneWidget);
    // Zelenou (gluIn) tečku smí mít jen legenda „V cíli" — TITR je neutrální.
    final zelene = tester
        .widgetList<Container>(find.byType(Container))
        .where(
          (c) =>
              c.decoration is BoxDecoration &&
              (c.decoration as BoxDecoration).color == DT.gluIn,
        )
        .length;
    expect(zelene, 1);
  });
}
