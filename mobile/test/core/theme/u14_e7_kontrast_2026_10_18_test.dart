// ════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E7 C (majitel 18. 10. 2026: „vzhled odložen, jen kontrast") —
// UX1 karta dávky, UX2 vybraný čip, UX4 „vysoko" ≠ měď + IOB neutrálně,
// UX6 modré info pruhy. ⛔ Jen barvy a styly (čísla, pořadí, rozpis beze
// změny). Kontrast WCAG 2.x ≥ 4,5 : 1 pro text.
//
// Dnes (před U14) by padlo: primaryContainer = akcent (text 2,12 : 1),
// vybraný čip text2 na akcentu (1,1 : 1), tertiaryContainer = info #5AA6E0
// (text 2,3 : 1), gluHigh #E6A93E vs. akcent 1,18 : 1, žádné ▲ ani ✓.
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/presentation/widgets/ds/app_chip.dart';
import 'package:mobile/presentation/widgets/ds/big_glucose_readout.dart';

double _k(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final hi = la > lb ? la : lb;
  final lo = la > lb ? lb : la;
  return (hi + 0.05) / (lo + 0.05);
}

void main() {
  for (final preset in AccentPreset.values) {
    final t = AppTheme.dark(accent: preset.palette);
    final cs = t.colorScheme;

    test('UX1 ${preset.id}: karta dávky — text na primaryContainer ≥ 4,5', () {
      expect(cs.primaryContainer, isNot(cs.primary));
      expect(_k(cs.onPrimaryContainer, cs.primaryContainer),
          greaterThanOrEqualTo(4.5),);
      expect(_k(DT.text, cs.primaryContainer), greaterThanOrEqualTo(4.5));
      expect(_k(DT.text2, cs.primaryContainer), greaterThanOrEqualTo(4.5));
      // rámeček v akcentu je vidět (netextový prvek ≥ 3 : 1)
      expect(_k(cs.primary, cs.primaryContainer), greaterThanOrEqualTo(3.0));
    });

    test('UX2 ${preset.id}: vybraný čip — text i ✓ na akcentu ≥ 4,5', () {
      final chip = t.chipTheme;
      final barva = chip.labelStyle!.color!;
      final vybrany = WidgetStateProperty.resolveAs<Color?>(
        barva,
        <WidgetState>{WidgetState.selected},
      )!;
      final nevybrany =
          WidgetStateProperty.resolveAs<Color?>(barva, <WidgetState>{})!;
      expect(_k(vybrany, chip.selectedColor!), greaterThanOrEqualTo(4.5));
      expect(_k(chip.checkmarkColor!, chip.selectedColor!),
          greaterThanOrEqualTo(4.5),);
      expect(chip.showCheckmark, isTrue);
      expect(_k(nevybrany, chip.backgroundColor!), greaterThanOrEqualTo(4.5));
    });

    test('UX6 ${preset.id}: info pruh (tertiaryContainer) ≥ 4,5', () {
      expect(_k(cs.onTertiaryContainer, cs.tertiaryContainer),
          greaterThanOrEqualTo(4.5),);
      expect(_k(DT.text, cs.tertiaryContainer), greaterThanOrEqualTo(4.5));
      expect(_k(Colors.white, cs.tertiaryContainer),
          greaterThanOrEqualTo(4.5),);
    });
  }

  test('UX6: tokeny info pruhu', () {
    expect(_k(DT.infoText, DT.infoBg), greaterThanOrEqualTo(4.5));
    expect(_k(DT.infoLine, DT.infoBg), greaterThanOrEqualTo(4.5));
  });

  test('UX4: „vysoko" = žlutá, čitelná a odlišná od mědi', () {
    expect(DT.gluHigh, const Color(0xFFF2D35B));
    for (final plocha in [DT.bg, DT.surface, DT.surface2, DT.surface3]) {
      expect(_k(DT.gluHigh, plocha), greaterThanOrEqualTo(4.5));
    }
    expect(_k(DT.gluHigh, DT.accent), greaterThan(1.5),
        reason: 'dřív 1,18 : 1 (splývaly)',);
  });

  test('UX4: IOB neutrálně (⛔ měď, ⛔ zelená „v cíli")', () {
    final s = File('lib/presentation/pages/dashboard/dashboard_page.dart')
        .readAsStringSync()
        .replaceAll('\r\n', '\n');
    // 🔁 RUN8 B9 (5. 11. 2026) — VĚDOMĚ: barva z tématu
    // (`context.gb.text` = v tmavém dnešní `DT.text`), getter → metoda.
    final od = s.indexOf('Color _valueColor(BuildContext context) {');
    final blok = s.substring(od, s.indexOf('}', od));
    expect(blok, isNot(contains('accent')));
    expect(blok, isNot(contains('gluIn')));
    expect(blok, contains('return context.gb.text;'));
    expect(_k(DT.text, DT.surface), greaterThanOrEqualTo(4.5));
  });

  testWidgets('UX4: hodnota nad cílem má ▲, v cíli ani stará ne',
      (tester) async {
    Future<void> ukaz(double v, {Color? barva}) => tester.pumpWidget(
          MaterialApp(
            home: Scaffold(body: BigGlucoseReadout(value: v, color: barva)),
          ),
        );
    await ukaz(12.4);
    expect(find.byKey(const Key('u14_readout_nad_cilem')), findsOneWidget);
    await ukaz(6.0);
    expect(find.byKey(const Key('u14_readout_nad_cilem')), findsNothing);
    await ukaz(12.4, barva: DT.text3);
    expect(find.byKey(const Key('u14_readout_nad_cilem')), findsNothing);
  });

  testWidgets('UX2: AppChip — vybraný má ✓, nevybraný ne', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: Row(
            children: [
              AppChip(label: 'Inzulin', active: true),
              AppChip(label: 'Jídla'),
            ],
          ),
        ),
      ),
    );
    expect(find.byIcon(Icons.check), findsOneWidget);
  });
}
