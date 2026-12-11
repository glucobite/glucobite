// B8 (POTRAVINY-BLS, 1. 10. 2026) — mobil: zdroj potravin `bls`.
//
// Server od backendu 1.35.0 vrací v hledání i položky z obecné tabulky
// BLS 4.0 (`source: "bls"`). Mobil je dřív neznal:
//  * karta potraviny ukázala holé „bls" a ikonu 📊,
//  * štítek důvěryhodnosti B psal „Etiketove" — u BLS jde o recept /
//    hotové jídlo (průměr), ne o etiketu,
//  * chyběla povinná atribuce CC BY 4.0 vedle Open Food Facts.
//
// ⛔ Číslo sacharidů ani přepočet na porci se nemění — testuje se jen text.
//
// Dnes spadne: karta ukáže „bls" (ne „Obecná tabulka (BLS)"), u B
// „Etiketove", upozornění `nutrition_card_bls_prumer` chybí, nastavení
// atribuci BLS nemá. Po opravě projde.
//
//     cd mobile && flutter test test/presentation/b8_potraviny_bls_2026_10_test.dart
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';

const PublicFood _knedlik = PublicFood(
  name: 'Knedlík houskový (český), vařený',
  nameCz: 'Knedlík houskový (český), vařený',
  carbsPer100g: 25.33,
  source: 'bls',
  sourceId: 'bls:E608032',
  confidence: 'A',
  carbsIncludeFiber: false,
);

const PublicFood _gulas = PublicFood(
  name: 'Guláš hovězí',
  nameCz: 'Guláš hovězí',
  carbsPer100g: 4.2,
  source: 'bls',
  sourceId: 'bls:Y1A1000',
  confidence: 'B',
  carbsIncludeFiber: false,
);

const PublicFood _jogurtOff = PublicFood(
  barcode: '8590000000001',
  name: 'Jogurt bílý',
  carbsPer100g: 5,
  confidence: 'B',
);

Future<void> _pumpKarta(WidgetTester tester, PublicFood food) async {
  await tester.pumpWidget(
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: NutritionCard(food: food)),
    ),
  );
  await tester.pump();
}

void main() {
  group('B8 BLS — karta potraviny', () {
    testWidgets('⭐ zdroj bls ⇒ „Obecná tabulka (BLS)", ne holé „bls"',
        (tester) async {
      await _pumpKarta(tester, _knedlik);

      // Dnes: řádek zdroje = „bls".
      expect(find.text('Obecná tabulka (BLS)'), findsOneWidget);
      expect(find.text('bls'), findsNothing);
      // Ikona: ⛔ obecná 📊 (neznámý zdroj).
      expect(find.text('📊'), findsNothing);
      expect(find.text('📗'), findsOneWidget);
    });

    testWidgets('⭐ bls ⇒ upozornění „průměrná hodnota — ověřte"',
        (tester) async {
      await _pumpKarta(tester, _knedlik);

      // Dnes: karta žádné upozornění nemá.
      expect(
        find.byKey(const Key('nutrition_card_bls_prumer')),
        findsOneWidget,
      );
      // ⚠️ „Ověřte" je i v obecné patičce karty („Ověřte na etiketě") ⇒
      // hledat jen uvnitř upozornění BLS.
      final upozorneni = find.byKey(const Key('nutrition_card_bls_prumer'));
      expect(
        find.descendant(
          of: upozorneni,
          matching: find.textContaining('Průměrná hodnota'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(of: upozorneni, matching: find.textContaining('Ověřte')),
        findsOneWidget,
      );
      // Číslo sacharidů beze změny (porce 100 g ⇒ 25.3 g).
      expect(find.text('25,3 g'), findsOneWidget);
    });

    testWidgets('⭐ bls + confidence B ⇒ „Průměr (recept)", ne „Etiketove"',
        (tester) async {
      await _pumpKarta(tester, _gulas);

      // Dnes: „Etiketove".
      // 🟡 U3-2 (8. 10. 2026): ARB opraven na „Etiketové" (diakritika).
      expect(find.text('Etiketové'), findsNothing);
      expect(find.text('Průměr (recept)'), findsOneWidget);
    });

    testWidgets('bls + confidence A ⇒ „Tabulkové"', (tester) async {
      await _pumpKarta(tester, _knedlik);
      expect(find.text('Tabulkové'), findsOneWidget);
      // 🟡 U3-2 (8. 10. 2026): ARB opraven na „Ověřeno" (diakritika).
      expect(find.text('Ověřeno'), findsNothing);
    });

    testWidgets('pozitivní kontrola: OFF beze změny (Etiketove, bez '
        'upozornění BLS)', (tester) async {
      await _pumpKarta(tester, _jogurtOff);

      expect(find.textContaining('Open Food Facts'), findsOneWidget);
      // 🟡 U3-2 (8. 10. 2026): ARB opraven na „Etiketové" (diakritika).
      expect(find.text('Etiketové'), findsOneWidget);
      expect(
        find.byKey(const Key('nutrition_card_bls_prumer')),
        findsNothing,
      );
      expect(find.text('Obecná tabulka (BLS)'), findsNothing);
    });
  });

  group('B8 BLS — hledání a atribuce (text zdrojů)', () {
    test('výsledky hledání berou název i ikonu zdroje ze sdílené funkce '
        '(bls se štítkem)', () {
      final s = File('lib/presentation/pages/food/food_search_page.dart')
          .readAsStringSync();
      // Dnes: vlastní `_sourceIcon` bez `bls` a bez názvu zdroje.
      expect(s.contains('_sourceIcon('), isFalse);
      expect(s.contains('ikonaZdrojePotraviny('), isTrue);
      expect(s.contains('popisZdrojePotraviny('), isTrue);
    });

    test('⭐ O aplikaci: atribuce BLS (CC BY 4.0) vedle Open Food Facts', () {
      final s = File('lib/presentation/pages/settings/settings_page.dart')
          .readAsStringSync();
      final off = s.indexOf('Open Food Facts (openfoodfacts.org)');
      final bls = s.indexOf('b8FoodAttributionBls');
      // Dnes: atribuce BLS chybí.
      expect(off, greaterThan(0));
      expect(bls, greaterThan(off));
      expect(bls - off, lessThan(400), reason: 've stejné dlaždici jako OFF');
    });

    test('⭐ text atribuce ve všech jazycích: BLS 4.0, Max Rubner-Institut, '
        'CC BY 4.0, odkazy', () {
      for (final loc in ['cs', 'en', 'sk']) {
        final arb = File('lib/l10n/app_$loc.arb').readAsStringSync();
        final m = RegExp(r'"b8FoodAttributionBls":\s*"([^"]*)"')
            .firstMatch(arb);
        expect(m, isNotNull, reason: 'app_$loc.arb');
        final t = m!.group(1)!;
        expect(t, contains('(BLS) 4.0'), reason: loc);
        expect(t, contains('Max Rubner-Institut'), reason: loc);
        expect(t, contains('CC BY 4.0'), reason: loc);
        expect(t, contains('blsdb.de'), reason: loc);
        expect(t, contains('creativecommons.org/licenses/by/4.0'),
            reason: loc,);
      }
    });
  });
}
