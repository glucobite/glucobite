// ⭐ F1-5 (K-U2-3, 7. 10. 2026): věta „historie tohoto jídla se tady
// neukazuje" byla v `lib/core/utils/vyskyty_jidla.dart` natvrdo česky a
// VYKALA („Najdete je v historii záznamů."), zbytek appky tehdy tykal a šel
// přes ARB. 🟡 U3-5 (8. 10. 2026): majitel rozhodl, že appka VYKÁ ⇒ skupina B
// teď hlídá vykání.
//
// Dnes (HEAD 78abb528) spadne: klíč `historieJidlaNedostupna` neexistuje
// (test nejde přeložit) a zdroják obsahuje „Najdete" (skupina C).
//
// ⛔ Jen text — historie, výpočet ani návrh dávky se tím nemění.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';

const _jazyky = ['cs', 'en', 'sk'];

String _text(String kod) =>
    lookupAppLocalizations(Locale(kod)).historieJidlaNedostupna;

void main() {
  group('F1-5 A — text je v ARB ve 3 jazycích a sedí s Dartem', () {
    for (final kod in _jazyky) {
      test('$kod: ARB = generovaný Dart, neprázdné_2026_10_07', () {
        final soubor = File('lib/l10n/app_$kod.arb');
        expect(soubor.existsSync(), isTrue, reason: 'chybí ${soubor.path}');
        final arb =
            jsonDecode(soubor.readAsStringSync()) as Map<String, dynamic>;
        final zArb = arb['historieJidlaNedostupna'];
        expect(zArb, isA<String>(), reason: '$kod: klíč v ARB chybí');
        expect((zArb as String).trim(), isNotEmpty);
        expect(_text(kod), zArb,
            reason: '$kod: `app_localizations_$kod.dart` ⛔ neodpovídá ARB',);
      });
    }
  });

  // 🟡 U3-5 (8. 10. 2026): skupina dřív hlídala rozhodnutí F1-5 „CZ tyká"
  // (assert „Najdeš", zákaz „Najdete"). Majitel 8. 10. 2026 rozhodl opak —
  // appka VYKÁ (jako report) ⇒ test hlídá nové rozhodnutí, pojistka (text
  // z ARB, en/sk nejsou čeština) zůstává beze změny.
  group('F1-5 B — CZ vyká (U3-5), EN bez češtiny', () {
    test('cs vyká (žádné „Najdeš" ani jiné tykání)_2026_10_08', () {
      final cs = _text('cs');
      expect(cs, contains('Najdete'));
      for (final re in [
        RegExp(r'Najdeš'),
        RegExp(r'(?<![\wá-ž])(tě|ti|tvůj|tvoje|tvé|tvá|jsi|máš)(?![\wá-ž])'),
      ]) {
        expect(cs, isNot(matches(re)), reason: 'tykání: ${re.pattern}');
      }
    });

    test('en a sk nejsou zkopírovaná čeština_2026_10_07', () {
      final cs = _text('cs');
      expect(_text('en'), isNot(cs));
      expect(_text('sk'), isNot(cs));
      expect(_text('en'), isNot(matches(RegExp('[ěščřžýáíéůúňťďľĺôä]'))));
      expect(_text('sk'), isNot(matches(RegExp(r'Najdete'))));
    });
  });

  group('F1-5 C — žádný natvrdo český text ve zdrojáku', () {
    test('vyskyty_jidla.dart ani karta nemají „Najdete je"_2026_10_07', () {
      for (final cesta in [
        'lib/core/utils/vyskyty_jidla.dart',
        'lib/presentation/widgets/meal_insight_card.dart',
      ]) {
        final zdroj = File(cesta).readAsStringSync();
        expect(zdroj, isNot(contains('Najdete je')), reason: cesta);
        expect(zdroj, isNot(contains('kHistorieJidlaNedostupnaText')),
            reason: '$cesta: konstanta natvrdo nahrazena ARB',);
      }
    });
  });
}
