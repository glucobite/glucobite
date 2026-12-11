// 16. 11. 2026: karta „Chcete pomoci výzkumu?“ byla uvnitř CgmCombinedCard
// (pevná výška 312) ⇒ přetékala o 27 px (Zkušebna, debug), v release by
// uřízla tlačítka i graf. Hlídá, že je v seznamu Přehledu, ne v kartě glykémie.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  test('DarovaniKarta není uvnitř CgmCombinedCard_2026_11_16', () {
    final s = File('lib/presentation/pages/dashboard/dashboard_page.dart')
        .readAsStringSync();
    final od = s.indexOf('class CgmCombinedCard');
    expect(od, greaterThan(0));
    final dalsi = s.indexOf(RegExp(r'\nclass '), od + 10);
    final hero = s.substring(od, dalsi < 0 ? s.length : dalsi);
    expect(hero.contains('DarovaniKarta('), isFalse);
    // a v seznamu Přehledu hned za kartou glykémie
    final i = s.indexOf('CgmCombinedCard(state: state),');
    final j = s.indexOf('const DarovaniKarta(),');
    expect(i, greaterThan(0));
    expect(j, greaterThan(i));
    expect(j - i, lessThan(600));
  });
}
