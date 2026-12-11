/// ════════════════════════════════════════════════════════════════════════
/// T2-A (PŘEDAT T1-F č. 1, 30. 9. 2026) — akcent v aktivní záložce spodní
/// lišty a na Garmin kartě; ⛔ barvy glykémie / IOB se s akcentem nemění.
///
/// Dnes spadne: `V3NavBar` byl privátní `_V3NavBar` a aktivní záložka měla
/// natvrdo `DT.accent` ⇒ pod tyrkysovým akcentem zůstala měděná.
///
/// MUTACE: `_item` zpět na `DT.accent` ⇒ test 1; Garmin karta s natvrdo
/// měděným rámečkem ⇒ test 2.
///
///     cd mobile && flutter test test/presentation/t2a_akcent_zalozka_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/garmin_slots_card.dart';
import 'package:mobile/presentation/widgets/main_scaffold.dart' show V3NavBar;

Widget _app(Widget child, {AccentPalette? accent}) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      theme: ThemeData(
        extensions: <ThemeExtension<dynamic>>[
          if (accent != null) accent,
        ],
      ),
      home: Scaffold(body: child),
    );

Color? _barvaIkony(WidgetTester tester, IconData icon) =>
    tester.widget<Icon>(find.byIcon(icon)).color;

void main() {
  const labels = <String>['Přehled', 'Deník', 'Statistiky', 'Menu'];

  testWidgets('1) ⭐ aktivní záložka = akcent z tématu, neaktivní šedá',
      (tester) async {
    // Výchozí (bez rozšíření) ⇒ měděná = dnešní DT.accent.
    await tester.pumpWidget(
      _app(V3NavBar(currentIndex: 0, onTap: (_) {}, labels: labels)),
    );
    expect(_barvaIkony(tester, Icons.grid_view_rounded), DT.accent);
    expect(_barvaIkony(tester, Icons.menu_book_outlined), DT.text3);

    // Tyrkysová ⇒ aktivní záložka tyrkysová.
    await tester.pumpWidget(
      _app(
        V3NavBar(currentIndex: 0, onTap: (_) {}, labels: labels),
        accent: AccentPalette.teal,
      ),
    );
    await tester.pumpAndSettle();
    expect(
      _barvaIkony(tester, Icons.grid_view_rounded),
      AccentPalette.teal.accent,
    );
    expect(_barvaIkony(tester, Icons.menu_book_outlined), DT.text3);
    final text = tester.widget<Text>(find.text('Přehled'));
    expect(text.style?.color, AccentPalette.teal.accent);
  });

  testWidgets('2) Garmin karta: měděná 1:1 jako dřív, jiný akcent = jeho nádech',
      (tester) async {
    final now = DateTime(2026, 9, 29, 12);
    final data = GarminCIQData(
      timestamp: now.subtract(const Duration(minutes: 1)),
      heartRate: 64,
    );
    BoxDecoration dekorace() => tester
        .widget<Container>(
          find
              .descendant(
                of: find.byType(GarminCiqDashboardCard),
                matching: find.byType(Container),
              )
              .first,
        )
        .decoration! as BoxDecoration;

    await tester.pumpWidget(
      _app(GarminCiqDashboardCard(data: data, now: () => now)),
    );
    expect(dekorace().color, const Color(0xFF1A1208));
    expect((dekorace().border! as Border).top.color, const Color(0xFF3A2A14));

    await tester.pumpWidget(
      _app(
        GarminCiqDashboardCard(data: data, now: () => now),
        accent: AccentPalette.rose,
      ),
    );
    // ⭐ Změna tématu se v MaterialApp ANIMUJE (AnimatedTheme, ~200 ms) a první
    // snímek je ještě staré téma (Tween při t = 0 vrací `begin`). Test 1 to
    // dělá stejně; bez tohohle řádku by test měřil přechod, ⛔ ne výsledek.
    await tester.pumpAndSettle();
    expect(
      (dekorace().border! as Border).top.color,
      AccentPalette.rose.accentTint2,
    );
  });

  test('3) ⛔ IOB a dávky inzulínu v grafu zůstávají pevné (data, ne akcent)',
      () {
    // Zdrojová pojistka: v dashboardu zůstává `DT.accent` JEN u dat inzulínu
    // (IOB karta, marker / legenda / řádek dávky). Všechno ostatní čte
    // `AccentPalette.of`.
    final zdroj = File(
      'lib/presentation/pages/dashboard/dashboard_page.dart',
    ).readAsLinesSync();
    final radky = <String>[
      for (final r in zdroj)
        // 🔁 RUN8 B9 (5. 11. 2026) — VĚDOMĚ: pevná měď je teď
        // `gb.copper.accent` (tmavý = dnešní `DT.accent`, světlý = tmavší měď).
        if ((r.contains('DT.accent') || r.contains('copper.accent')) &&
            !r.trimLeft().startsWith('//'))
          r.trim(),
    ];
    // 🔁 U14 / E7 C (UX4, 18. 10. 2026) — VĚDOMĚ 5 → 4: hodnota IOB je
    // teď neutrální (`DT.text`), ⛔ ne měď. Marker / legenda dávek beze změny.
    expect(radky, hasLength(4), reason: radky.join('\n'));
    for (final r in radky) {
      expect(
        r.contains('dashboardLegendInsulin') ||
            r.contains('kPrimeDoseColor') ||
            r.contains('dose.isPrime') ||
            r == 'color: DT.accent,' ||
            r == 'color: context.gb.copper.accent,',
        isTrue,
        reason: 'nečekané DT.accent: $r',
      );
    }
    expect(
      File('lib/presentation/widgets/main_scaffold.dart')
          .readAsStringSync()
          .contains('DT.accent'),
      isFalse,
    );
  });
}
