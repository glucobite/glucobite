/// ════════════════════════════════════════════════════════════════════════
/// T1-24 (29. 9. 2026) — „Vyhlazeno" pod grafem má vysvětlení.
///
/// PROČ: tester se ptal, co „vyhlazeno" vedle cílového rozmezí znamená.
/// Dashboard teď místo holého `Text` používá [ChartSmoothingLegend]; po
/// ťuknutí se ukáže vysvětlení (jen vizuální vyhlazení; data, statistiky
/// i upozornění pracují s naměřenými hodnotami — ověřeno v kódu).
///
/// MUTACE: `onTap` pryč ⇒ test 1; dashboard zpátky na holý `Text` ⇒ kontrola
/// `grep ChartSmoothingLegend dashboard_page.dart` v záznamu T1-A.
///
///     cd mobile && flutter test test/presentation/dashboard/t1a_legenda_vyhlazeni_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/chart_smoothing_legend.dart';

void main() {
  Widget host(String locale) => MaterialApp(
        locale: Locale(locale),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const Scaffold(
          body: Center(
            child: ChartSmoothingLegend(
              text: 'Cíl 3.9–10.0 · Vyhlazeno',
              style: TextStyle(fontSize: 11, color: Colors.grey),
            ),
          ),
        ),
      );

  testWidgets('1) popisek zůstal a ťuknutí ukáže vysvětlení', (tester) async {
    await tester.pumpWidget(host('cs'));
    await tester.pumpAndSettle();

    expect(find.text('Cíl 3.9–10.0 · Vyhlazeno'), findsOneWidget);
    expect(find.byIcon(Icons.info_outline), findsOneWidget);

    await tester.tap(find.byKey(const Key('t1a_legenda_vyhlazeni')));
    await tester.pumpAndSettle();

    expect(find.byType(AlertDialog), findsOneWidget);
    // Jádro vysvětlení: jen vzhled, upozornění a statistiky s naměřenými.
    expect(find.textContaining('jen pro oko'), findsOneWidget);
    expect(find.textContaining('naměřenými hodnotami'), findsOneWidget);

    await tester.tap(find.byType(TextButton));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
  });

  test('2) EN / CS / SK: vysvětlení neprázdné a různé', () async {
    final cs = await AppLocalizations.delegate.load(const Locale('cs'));
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    final sk = await AppLocalizations.delegate.load(const Locale('sk'));
    for (final l in [cs, en, sk]) {
      expect(l.t1aChartSmoothingInfoTitle.trim(), isNotEmpty);
      expect(l.t1aChartSmoothingInfoBody.trim(), isNotEmpty);
    }
    expect(en.t1aChartSmoothingInfoBody, isNot(cs.t1aChartSmoothingInfoBody));
    expect(sk.t1aChartSmoothingInfoBody, isNot(cs.t1aChartSmoothingInfoBody));
  });
}
