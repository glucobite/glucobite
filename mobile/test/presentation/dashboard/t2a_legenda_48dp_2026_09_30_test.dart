/// ════════════════════════════════════════════════════════════════════════
/// T2-A (T1-A otázka 5, 30. 9. 2026) — ⓘ „Vyhlazeno" pod grafem má 48dp
/// plochu dotyku, ⛔ ale graf se nezmenší.
///
/// Dnes spadne: `ExpandedHitArea` neexistuje; ťuknutí 15 px nad popiskem
/// (v pásu popisků osy X) nic neudělá.
///
/// MUTACE: `hitTest` bez rozšíření ⇒ test 1; rozšíření přes layout (vyšší
/// řádek) ⇒ test 2 (graf by byl nižší).
///
///     cd mobile && flutter test test/presentation/dashboard/t2a_legenda_48dp_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/chart_smoothing_legend.dart';

const _grafKey = ValueKey<String>('graf');
const _legendaRadek = ValueKey<String>('radek');

/// Stejná stavba jako v `CgmCombinedCard`: graf `Expanded`, pod ním mezera 4,
/// řádek legendy v `ExpandedHitArea` a spodní okraj 10 uvnitř sloupce.
Widget _karta({required bool rozsireno}) {
  const radek = Row(
    key: _legendaRadek,
    children: [
      IgnorePointer(child: Text('Inzulín  Jídlo')),
      Spacer(),
      ChartSmoothingLegend(
        text: 'Cíl 3.9–10.0 · Vyhlazeno',
        style: TextStyle(fontSize: 11, color: Colors.grey),
      ),
    ],
  );
  return MaterialApp(
    locale: const Locale('cs'),
    localizationsDelegates: AppLocalizations.localizationsDelegates,
    supportedLocales: AppLocalizations.supportedLocales,
    home: Scaffold(
      body: Center(
        child: SizedBox(
          // REVIZE 30. 9.: testovací font má znaky 1 em ⇒ řádek ≈ 485 px;
          // při 360 px by Row přetekl (RenderFlex overflow = pád testu).
          width: 780,
          height: 312,
          child: Column(
            children: [
              Expanded(
                child: GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTap: () {},
                  child: const SizedBox.expand(key: _grafKey),
                ),
              ),
              const SizedBox(height: 4),
              if (rozsireno)
                const ExpandedHitArea(extendBelow: 10, child: radek)
              else
                radek,
              const SizedBox(height: 10),
            ],
          ),
        ),
      ),
    ),
  );
}

void main() {
  testWidgets('1) ťuknutí 15 px NAD popiskem (pás osy X) otevře vysvětlení',
      (tester) async {
    await tester.pumpWidget(_karta(rozsireno: true));
    await tester.pumpAndSettle();

    final legenda = tester.getRect(
      find.byKey(const Key('t1a_legenda_vyhlazeni')),
    );
    await tester.tapAt(Offset(legenda.center.dx, legenda.top - 15));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    await tester.tap(find.byType(TextButton));
    await tester.pumpAndSettle();

    // Dolů do okraje karty taky.
    await tester.tapAt(Offset(legenda.center.dx, legenda.bottom + 6));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    await tester.tap(find.byType(TextButton));
    await tester.pumpAndSettle();

    // Nad legendou inzulínu / jídla (IgnorePointer) ⇒ dotyk jde grafu,
    // ⛔ dialog ne.
    final vlevo = tester.getTopLeft(find.byKey(_legendaRadek));
    await tester.tapAt(Offset(vlevo.dx + 10, vlevo.dy - 15));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
  });

  testWidgets('2) ⛔ graf má stejnou výšku s rozšířením i bez něj',
      (tester) async {
    await tester.pumpWidget(_karta(rozsireno: false));
    await tester.pumpAndSettle();
    final bez = tester.getSize(find.byKey(_grafKey));

    await tester.pumpWidget(_karta(rozsireno: true));
    await tester.pumpAndSettle();
    final s = tester.getSize(find.byKey(_grafKey));
    expect(s, bez);

    // Plocha dotyku ≥ 48 dp (řádek sám je nižší).
    final radek = tester.getSize(find.byKey(_legendaRadek));
    expect(radek.height, lessThan(48));
    final ro = tester.renderObject<RenderBox>(find.byType(ExpandedHitArea));
    final r = BoxHitTestResult();
    // 20 px nad horní hranou řádku ještě patří legendě (48 − výška − 10 dolů).
    final nahoru = 48 - radek.height - 10;
    expect(
      ro.hitTest(
        r,
        position: Offset(ro.size.width - 20, -(nahoru - 1)),
      ),
      isTrue,
    );
  });
}
