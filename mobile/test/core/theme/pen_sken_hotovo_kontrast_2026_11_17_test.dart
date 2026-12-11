// ════════════════════════════════════════════════════════════════════════
// 🎨 17. 11. 2026 — kontrast ikony „hotovo" po načtení pera ve SVĚTLÉM
// režimu (stejný vzor jako RUN9d `p5d_kontrast_svetly_rezim_…`).
//
// `SemanticColors.penSkenHotovo` (#4ADE80) je na světlé ploše ≈ 1,7 : 1.
// Světlý režim ⇒ `gb.good`, tmavý režim beze změny (token hlídá
// `p5_barvy_z_tematu_2026_11_10_test.dart`). Cíl ≥ 4,5 : 1 (WCAG AA text;
// pro ikonu stačí 3 : 1, držíme přísnější hranici).
//
// Před opravou padá zdrojová kontrola (ikona brala světlou zelenou
// v obou režimech).
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

double _k(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final hi = la > lb ? la : lb;
  final lo = la > lb ? lb : la;
  return (hi + 0.05) / (lo + 0.05);
}

void main() {
  const light = GbColors.light;
  final plochySvetle = <String, Color>{
    'surface': light.surface,
    'surface2': light.surface2,
    'surface3': light.surface3,
    'bg': light.bg,
  };

  test('původní #4ADE80 na světlé ploše < 4,5 : 1 (důvod opravy)', () {
    expect(_k(SemanticColors.penSkenHotovo, light.surface), lessThan(4.5));
  });

  for (final p in plochySvetle.entries) {
    test('světlý: gb.good na ${p.key} ≥ 4,5 : 1', () {
      expect(_k(light.good, p.value), greaterThanOrEqualTo(4.5));
    });
  }

  test('odstín zůstává zelený (HSV 90–160°)', () {
    expect(HSVColor.fromColor(light.good).hue, inInclusiveRange(90, 160));
  });

  test('zdroj: světlý gb.good, tmavý původní token', () {
    final s =
        File('lib/presentation/utils/pen_scan_helper.dart').readAsStringSync();
    expect(
      RegExp(
        r'context\.gb\.isDark\s*\?\s*SemanticColors\.penSkenHotovo\s*:\s*'
        r'context\.gb\.good',
      ).hasMatch(s),
      isTrue,
    );
    expect(
      RegExp(r'color: SemanticColors\.penSkenHotovo\b').hasMatch(s),
      isFalse,
    );
  });
}
