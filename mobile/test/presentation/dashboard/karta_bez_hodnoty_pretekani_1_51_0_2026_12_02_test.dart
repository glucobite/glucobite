// ⭐ 1.51.0 (Zkušebna 1. 12. 2026): „BOTTOM OVERFLOWED BY 1.00 PIXELS“ na Přehledu —
// karta glykémie s panelem „Nemáme aktuální glykémii“ + pruh „Není přihlášený žádný
// senzor“ se do pevných 312 px nevešla. Hlídá: rezerva jen ve stavu bez hodnoty,
// běžný stav (velké číslo) beze změny.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  final s = File('lib/presentation/pages/dashboard/dashboard_page.dart').readAsStringSync();

  test('karta bez hodnoty má rezervu, běžná výška 312 beze změny', () {
    expect(s, contains('height: tooOldToShow ? 312 + _rezervaKartyBezHodnoty : 312,'));
    expect(s, contains('const double _rezervaKartyBezHodnoty = 40;'));
  });

  test('graf dál vyplňuje zbytek karty (Expanded), nic jiného se nemění', () {
    final i = s.indexOf('height: tooOldToShow ? 312 + _rezervaKartyBezHodnoty : 312,');
    final karta = s.substring(i, s.indexOf('const SizedBox(height: 10),', i));
    expect(karta, contains('Expanded(\n              child: _CgmZoneChart('));
    expect(karta, contains('CgmValueTooOldPanel('));
  });
}
