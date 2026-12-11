// ════════════════════════════════════════════════════════════════════════
// 🎨 RUN9d (10. 11. 2026) — kontrast ve SVĚTLÉM režimu u tří míst z RUN9c.
// Majitel 10. 11. doslova: „kontrasty - ano uprav prosim".
//
//   1. žlutá #FBBF24 — varování při načítání pera (`pen_scan_helper.dart`)
//      ⇒ světlý režim `gb.warn` (tmavá jantarová), tmavý beze změny;
//   2. světle zelená #81C784 (+ titulek #4CAF50) — „ideální hodnoty"
//      v ❔ dialogu (`info_button.dart`) ⇒ světlý režim `gb.good`;
//   3. bílý text zvolené záložky „Z historie / Z gramů" na 35% oranžové /
//      modré (`meal_insight_card.dart`) ⇒ světlý režim `gb.text`.
//
// WCAG 2.x: text ≥ 4,5 : 1. ⛔ Barvy alarmů, hypo / hyper, glykémie ani
// výpočet dávky se nemění (jen barva textu). Tmavý režim = původní hodnoty
// (hlídá i `p5_barvy_z_tematu_2026_11_10_test.dart`).
//
// Před opravou padá: zdrojové kontroly (soubory braly významovou barvu
// v obou režimech) a kontrast původních hodnot je pod 4,5 : 1.
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

double _k(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final hi = la > lb ? la : lb;
  final lo = la > lb ? lb : la;
  return (hi + 0.05) / (lo + 0.05);
}

String _src(String cesta) => File(cesta).readAsStringSync();

void main() {
  const light = GbColors.light;
  const dark = GbColors.dark;
  final plochySvetle = <String, Color>{
    'surface': light.surface,
    'surface2': light.surface2,
    'surface3': light.surface3,
    'bg': light.bg,
  };

  group('1. načítání pera (žlutá #FBBF24)', () {
    test('původní žlutá na světlé ploše < 4,5 : 1 (důvod opravy)', () {
      final podklad = Color.alphaBlend(
          SemanticColors.penSkenVarovaniTint, light.surface,);
      expect(_k(SemanticColors.penSkenVarovani, podklad), lessThan(4.5));
    });

    for (final p in plochySvetle.entries) {
      test('světlý: gb.warn na podkladu varování (${p.key}) ≥ 4,5 : 1', () {
        final podklad =
            Color.alphaBlend(SemanticColors.penSkenVarovaniTint, p.value);
        expect(_k(light.warn, podklad), greaterThanOrEqualTo(4.5));
      });
    }

    test('odstín zůstává jantarový (HSV 25–50°)', () {
      final h = HSVColor.fromColor(light.warn).hue;
      expect(h, inInclusiveRange(25, 50));
    });

    test('zdroj: světlý gb.warn, tmavý původní token', () {
      final s = _src('lib/presentation/utils/pen_scan_helper.dart');
      expect(
        s.contains('context.gb.isDark ? SemanticColors.penSkenVarovani : '
            'context.gb.warn'),
        isTrue,
      );
      // Text už nikde nebere žlutou napevno v obou režimech.
      expect(RegExp(r'color: SemanticColors\.penSkenVarovani\b').hasMatch(s),
          isFalse,);
    });
  });

  group('2. ❔ dialog „ideální hodnoty" (#81C784 / #4CAF50)', () {
    test('původní zelené na bílé < 4,5 : 1 (důvod opravy)', () {
      final podklad = Color.alphaBlend(
          SemanticColors.idealniHodnoty.withValues(alpha: 0.08),
          light.surface,);
      expect(_k(SemanticColors.idealniHodnotyText, podklad), lessThan(4.5));
      expect(_k(SemanticColors.idealniHodnoty, podklad), lessThan(4.5));
    });

    for (final p in plochySvetle.entries) {
      test('světlý: gb.good v rámečku (${p.key}) ≥ 4,5 : 1', () {
        final podklad = Color.alphaBlend(
            SemanticColors.idealniHodnoty.withValues(alpha: 0.08), p.value,);
        expect(_k(light.good, podklad), greaterThanOrEqualTo(4.5));
      });
    }

    test('odstín zůstává zelený (HSV 90–160°)', () {
      final h = HSVColor.fromColor(light.good).hue;
      expect(h, inInclusiveRange(90, 160));
    });

    test('zdroj: titulek i text ve světlém gb.good, v tmavém původní', () {
      final s = _src('lib/presentation/widgets/info_button.dart');
      expect(
        RegExp(r'ctx\.gb\.isDark\s*\?\s*SemanticColors\.idealniHodnotyText\s*'
                r':\s*ctx\.gb\.good')
            .hasMatch(s),
        isTrue,
      );
      expect(
        RegExp(r'ctx\.gb\.isDark\s*\?\s*SemanticColors\.idealniHodnoty\s*'
                r':\s*ctx\.gb\.good')
            .hasMatch(s),
        isTrue,
      );
    });
  });

  group('3. záložka „Z historie / Z gramů" (karta dávky)', () {
    final zalozky = <String, Color>{
      'Z historie (oranžová)': SemanticColors.davkaZalozkaHistorie,
      'Z gramů (modrá)': SemanticColors.davkaZalozkaGramy,
    };
    for (final preset in AccentPreset.values) {
      final karta = AppTheme.light(accent: preset.palette)
          .colorScheme
          .primaryContainer;
      for (final z in zalozky.entries) {
        final plocha = Color.alphaBlend(z.value.withValues(alpha: 0.35), karta);
        test('světlý ${preset.id}: ${z.key} — bílá < 4,5, gb.text ≥ 4,5', () {
          expect(_k(Colors.white, plocha), lessThan(4.5));
          expect(_k(light.text, plocha), greaterThanOrEqualTo(4.5));
        });
      }
    }

    test('zdroj: zvolená záložka ve světlém gb.text, v tmavém bílá', () {
      final s = _src('lib/presentation/widgets/meal_insight_card.dart');
      expect(
        s.contains('context.gb.isDark ? Colors.white : context.gb.text'),
        isTrue,
      );
    });
  });

  test('tmavý režim beze změny: původní hodnoty tokenů', () {
    expect(SemanticColors.penSkenVarovani, const Color(0xFFFBBF24));
    expect(SemanticColors.idealniHodnotyText, const Color(0xFF81C784));
    expect(SemanticColors.idealniHodnoty, Colors.green);
    expect(SemanticColors.davkaZalozkaHistorie, Colors.orange);
    expect(SemanticColors.davkaZalozkaGramy, Colors.blue);
    expect(dark.isDark, isTrue);
  });
}
