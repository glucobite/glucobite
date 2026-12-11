/// ════════════════════════════════════════════════════════════════════════
/// T1-23 (29. 9. 2026) — „Naskladnit do zásob" (inzulín): srozumitelný text.
///
/// PROČ: tester nad „Počet per / náplní navíc" řekl „teď to nechápu".
/// Nový text říká, CO se počítá (náplně nebo jednorázová pera doma navíc)
/// a CO NE (ta, kterou máte právě v peru). Logika zásob beze změny.
///
/// MUTACE: v `supply_stock_prompt.dart` zpátky `supplyStockInsulinQuantity`
/// ⇒ test 1 (najde starý text).
///
///     cd mobile && flutter test test/presentation/supplies/t1a_zasoby_text_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/supplies/supply_stock_prompt.dart';

void main() {
  testWidgets('1) inzulín: nový text, ⛔ „Počet per / náplní navíc"',
      (tester) async {
    tester.view.physicalSize = const Size(1200, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: Builder(
            builder: (ctx) => Center(
              child: ElevatedButton(
                onPressed: () => showSupplyStockPrompt(ctx, kind: 'insulin'),
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('otevřít'));
    await tester.pumpAndSettle();

    final l10n = await AppLocalizations.delegate.load(const Locale('cs'));
    expect(find.text(l10n.t1aSupplyStockInsulinQuestion), findsOneWidget);
    expect(find.text(l10n.t1aSupplyStockInsulinQuantity), findsOneWidget);
    expect(find.text('Počet per / náplní navíc'), findsNothing);
    expect(l10n.t1aSupplyStockInsulinQuestion, contains('kromě'));
  });
}
