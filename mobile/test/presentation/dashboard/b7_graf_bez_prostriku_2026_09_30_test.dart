/// ════════════════════════════════════════════════════════════════════════
/// 💉 B7 (M6, 30. 9. 2026) — graf glykémie na Přehledu ⛔ bez prostřiku.
///
/// 🗣️ Majitel: svislá čára prostřiku pera („test průtoku") v grafu
/// *„tam nepatří, nevypadá to dobře"*. Skutečné dávky se kreslí dál.
///
/// Test pumpuje SKUTEČNOU kartu `CgmCombinedCard` a čte svislé čáry přímo
/// z vykresleného `LineChart` (⛔ ne z modelu).
///
/// „Dnes spadne": do 1.20.0 se prostřik kreslil šedou čárou s popiskem
/// „2U test průtoku" ⇒ čáry 2 místo 1.
///
///     cd mobile && flutter test test/presentation/dashboard/b7_graf_bez_prostriku_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';

InsulinDoseRow _davka(int id, double u, DateTime t, {bool prostrik = false}) =>
    InsulinDoseRow(
      localId: id,
      localUuid: 'uuid-$id',
      userId: 1,
      amount: u,
      insulinType: 'rapid',
      insulinName: 'NovoRapid',
      timestamp: t,
      source: 'novopen6',
      idempotencyKey: 'idem-$id',
      insulinSubtype: 'novorapid',
      isPrime: prostrik,
      isDeleted: false,
      syncStatus: 'synced',
      createdAtLocal: t,
      updatedAtLocal: t,
    );

void main() {
  test('dashboardChartDoses: prostřik ven, skutečné dávky zůstávají', () {
    final t = DateTime(2026, 9, 30, 8);
    final vysledek = dashboardChartDoses(<InsulinDoseRow>[
      _davka(1, 2, t, prostrik: true),
      _davka(2, 6, t),
    ]).toList();
    expect(vysledek.map((d) => d.localId), <int>[2]);
  });

  testWidgets('⭐ v grafu je čára jen skutečné dávky (6U), prostřik ⛔',
      (tester) async {
    final ted = DateTime.now();
    final state = DashboardState(
      status: DashboardStatus.loaded,
      currentGlucose: GlucoseReading(timestamp: ted, value: 6.1),
      cgmSource: 'libre_api',
      hasAnyData: true,
      chartReadings: <GlucoseReading>[
        for (var m = 150; m >= 0; m -= 5)
          GlucoseReading(
            timestamp: ted.subtract(Duration(minutes: m)),
            value: 6 + (m % 20) / 10,
          ),
      ],
      recentDoses: <InsulinDoseRow>[
        _davka(1, 2, ted.subtract(const Duration(minutes: 40)), prostrik: true),
        _davka(2, 6, ted.subtract(const Duration(minutes: 38))),
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: CgmCombinedCard(state: state)),
      ),
    );
    await tester.pump();

    final graf = tester.widget<LineChart>(find.byType(LineChart));
    final cary = graf.data.extraLinesData.verticalLines;
    expect(cary, hasLength(1), reason: 'jen dávka 6 U, prostřik se nekreslí');
    final cara = cary.single;
    expect(cara.label.labelResolver(cara), '6U');
    for (final c in cary) {
      expect(c.label.labelResolver(c).contains('test průtoku'), isFalse);
    }
  });
}
