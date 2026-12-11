// R8-C2 (KONTROLA-RUN8, 6. 11. 2026) — ruční zadání glykémie a detail
// senzoru Libre / Dexcom braly barvu glykémie natvrdo (Colors.red / orange /
// green) ⇒ ve světlém režimu 2,2–2,8 : 1. Teď z tématu (`context.gb.forGlucose`,
// stejný semafor a prahy). Barvy tématu mají vlastní test kontrastu
// (`svetly_rezim_kontrast_2026_11_05_test.dart`).
//
// „Dnes spadne": `_glucoseColor` vrací Colors.red / orange / green.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/gb_colors.dart';

String _telo(String src) {
  final i = src.indexOf('Color _glucoseColor(');
  expect(i, isNot(-1));
  final konec = src.indexOf('\n  }', i);
  return src.substring(i, konec);
}

void main() {
  for (final soubor in const [
    'lib/presentation/pages/cgm/manual_glucose_entry_page.dart',
    'lib/presentation/pages/cgm/sensor_libre_page.dart',
    'lib/presentation/pages/cgm/sensor_dexcom_page.dart',
  ]) {
    test('$soubor: barva glykémie z tématu', () {
      final telo = _telo(File(soubor).readAsStringSync());
      expect(telo, contains('context.gb.forGlucose('));
      expect(telo, isNot(contains('Colors.')));
    });
  }

  test('semafor tématu: prahy 3,9 / 10,0 beze změny', () {
    for (final c in [GbColors.light, GbColors.dark]) {
      expect(c.forGlucose(3.8, low: 3.9, high: 10.0), c.gluLow);
      expect(c.forGlucose(3.9, low: 3.9, high: 10.0), c.gluIn);
      expect(c.forGlucose(10.0, low: 3.9, high: 10.0), c.gluIn);
      expect(c.forGlucose(10.1, low: 3.9, high: 10.0), c.gluHigh);
      expect(c.gluLow, isNot(Colors.red));
    }
  });
}
