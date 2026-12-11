// ════════════════════════════════════════════════════════════════════════
// 🔴 HLÁŠENÍ MAJITELE (23. 9. 2026): „když se skenuje jídlo pomocí čárového
// kódu → nenabízí to na něj dávku inzulinu … když se hledá v databázi jídel
// → stejné chování."
//
// PROČ TO NEFUNGOVALO
//   `NutritionCard._recordMeal` zapsal jídlo, zavřel sám sebe
//   (`Navigator.pop(context, true)`) a na tomtéž zavíraném contextu otevřel
//   `MealInsightCard`. Volající obrazovka (skener / hledání) dostala `true`
//   a udělala `Navigator.pop(context, food)` — a `NavigatorState.pop` zavře
//   VRCHNÍ route, tj. právě otevřenou kartu s dávkou. Dávka zmizela dřív,
//   než se vykreslila. Ruční cesta (`quick_add_page.dart → _handleSave`)
//   kartu otvírá na contextu ŽIVÉ obrazovky, proto fungovala.
//
// OPRAVA
//   `NutritionCard` vrací `NutritionCardResult`; skener / hledání ho pošlou
//   nahoru; QuickAdd / Katalog zavolají `offerBolusAfterFoodDbRecord`, který
//   jde přes TÝŽ `decideBolusOffer` jako ruční cesta.
//
// CO SE HLÍDÁ
//   A. `decideBolusOffer` — čisté rozhodnutí, všechny čtyři verdikty +
//      pořadí (offline > zpětně > má z čeho?) + hranice 60 min.
//   B. ⛔ Nikdy mlčet: každý ne-`offer` verdikt má větu s důvodem a
//      `showBolusNotOffered` ji OPRAVDU ukáže (widget test bez GetIt).
//   C. ⚠️ Sacharidy „na 100 g" se na porci přepočítávají JEDNOU
//      (`PublicFood.macrosForPortion`); helper posílá do
//      `scaleCarbsGramsForBolus` poměr porce/porce = ×1. Dvojí přepočet
//      = dvojnásobná dávka — test to jmenovitě hlídá i staticky ve zdrojáku.
//   D. Statická pojistka zapojení: karta potraviny UŽ NEOTVÍRÁ
//      `MealInsightCard` sama; skener + hledání předávají `result`;
//      QuickAdd + Katalog volají `offerBolusAfterFoodDbRecord`.
//
// ⛔ Nic tady nesahá na výpočet dávky (server) — hlídá se jen, JESTLI se
//    kalkulačka zavolá, s JAKÝM vstupem (sacharidy ×1) a co se řekne, když ne.
//
//     cd mobile && flutter test test/sken_a_db_nabidka_davky_2026_09_23_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_offer_after_meal.dart';
import 'package:mobile/presentation/pages/quick_add/carbs_scaler.dart';

void main() {
  final now = DateTime(2026, 9, 23, 12, 0);

  group('A. decideBolusOffer — čisté rozhodnutí', () {
    test('✅ online + čerstvé + sacharidy → offer', () {
      expect(
        decideBolusOffer(
          isOnline: true,
          eventTime: now,
          now: now,
          carbsGrams: 45,
          hasServerId: false,
        ),
        BolusOfferVerdict.offer,
      );
    });

    test('✅ bez sacharidů, ale se serverovým ID (historie) → offer', () {
      expect(
        decideBolusOffer(
          isOnline: true,
          eventTime: now,
          now: now,
          carbsGrams: null,
          hasServerId: true,
        ),
        BolusOfferVerdict.offer,
      );
    });

    test('⛔ offline → offline (i když je vše ostatní v pořádku)', () {
      expect(
        decideBolusOffer(
          isOnline: false,
          eventTime: now,
          now: now,
          carbsGrams: 45,
          hasServerId: true,
        ),
        BolusOfferVerdict.offline,
      );
    });

    test('⛔ offline má přednost před „zpětně" (pořadí jako v ruční cestě)',
        () {
      expect(
        decideBolusOffer(
          isOnline: false,
          eventTime: now.subtract(const Duration(hours: 3)),
          now: now,
          carbsGrams: 45,
          hasServerId: false,
        ),
        BolusOfferVerdict.offline,
      );
    });

    test('⛔ jídlo starší než 60 min → tooOld; přesně 60 min ještě projde',
        () {
      expect(
        decideBolusOffer(
          isOnline: true,
          eventTime: now.subtract(const Duration(minutes: 61)),
          now: now,
          carbsGrams: 45,
          hasServerId: false,
        ),
        BolusOfferVerdict.tooOld,
      );
      // BUG-025 používalo `inMinutes > 60` — 60 min ještě NENÍ zpětně.
      expect(
        decideBolusOffer(
          isOnline: true,
          eventTime: now.subtract(const Duration(minutes: 60)),
          now: now,
          carbsGrams: 45,
          hasServerId: false,
        ),
        BolusOfferVerdict.offer,
      );
    });

    test('❔ bez sacharidů i bez serverového ID → noCarbs (ne prázdno)', () {
      for (final carbs in <double?>[null, 0]) {
        expect(
          decideBolusOffer(
            isOnline: true,
            eventTime: now,
            now: now,
            carbsGrams: carbs,
            hasServerId: false,
          ),
          BolusOfferVerdict.noCarbs,
          reason: 'carbs=$carbs',
        );
      }
    });
  });

  group('B. ⛔ Nikdy mlčet', () {
    test('každý ne-offer verdikt má větu s důvodem; offer nemá žádnou', () {
      // PA-P3a: věty jsou v ARB; hlídá se česká verze (cs = dnešní text).
      final cs = lookupAppLocalizations(const Locale('cs'));
      for (final v in BolusOfferVerdict.values) {
        final text = bolusNotOfferedMessage(cs, v);
        if (v == BolusOfferVerdict.offer) {
          expect(text, isNull);
          continue;
        }
        expect(text, isNotNull, reason: '$v musí mít vysvětlení');
        expect(text!.trim(), isNotEmpty, reason: '$v: prázdná věta = mlčení');
        // Věta musí mluvit o DÁVCE / DOPORUČENÍ — ne jen „uloženo".
        expect(
          text.toLowerCase(),
          anyOf(contains('doporu'), contains('dávk')),
          reason: '$v: věta neříká, že dávka nebude: „$text"',
        );
      }
    });

    testWidgets('showBolusNotOffered OPRAVDU ukáže SnackBar s důvodem',
        (tester) async {
      late BuildContext ctx;
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Builder(
              builder: (c) {
                ctx = c;
                return const SizedBox.shrink();
              },
            ),
          ),
        ),
      );

      for (final v in [
        BolusOfferVerdict.offline,
        BolusOfferVerdict.tooOld,
        BolusOfferVerdict.noCarbs,
      ]) {
        showBolusNotOffered(ctx, v);
        await tester.pump();
        expect(
          find.text(
            bolusNotOfferedMessage(lookupAppLocalizations(const Locale('cs')), v)!,
          ),
          findsOneWidget,
          reason: '$v: věta se nezobrazila',
        );
        ScaffoldMessenger.of(ctx).hideCurrentSnackBar();
        await tester.pumpAndSettle();
      }

      // `offer` nesmí ukázat nic — kartu s dávkou otvírá volající.
      showBolusNotOffered(ctx, BolusOfferVerdict.offer);
      await tester.pump();
      expect(find.byType(SnackBar), findsNothing);
      // Nechat doběhnout případné časovače SnackBarů (4 s), ať test
      // neskončí na „A Timer is still pending".
      await tester.pump(const Duration(seconds: 5));
    });
  });

  group('C. ⚠️ Přepočet „na 100 g → porce" se děje JEDNOU', () {
    const food = PublicFood(name: 'Rohlík', carbsPer100g: 50);

    test('PublicFood.macrosForPortion: 50 g/100 g × 200 g = 100 g sacharidů',
        () {
      expect(food.macrosForPortion(200)['carbs'], 100);
    });

    test('helper posílá poměr porce/porce = ×1 → sacharidy se NEMĚNÍ', () {
      // Přesně to, co dělá `offerBolusAfterFoodDbRecord`:
      // scaleCarbsGramsForBolus(result.carbsGrams, result.portionG, result.portionG)
      final carbsPerPortion = food.macrosForPortion(200)['carbs'];
      expect(scaleCarbsGramsForBolus(carbsPerPortion, 200, 200), 100);
    });

    test('🪤 kdyby se poslalo „na 100 g" místo porce, vyšlo by DVOJNÁSOBEK',
        () {
      // Dokumentace pasti: catalog=100 g (za 200 g porci), basis=100,
      // portions=200 → 200 g sacharidů = dvojí přepočet = dvojnásobná dávka.
      final carbsPerPortion = food.macrosForPortion(200)['carbs'];
      expect(scaleCarbsGramsForBolus(carbsPerPortion, 100, 200), 200);
      // …a proto helper MUSÍ posílat basis == portions (test níže hlídá kód).
    });

    test('ruční cesta nad řádkem z DB: změna porce = jeden přepočet', () {
      // NutritionCard uloží do katalogu carbsGrams=100 pro
      // defaultPortionValue=200 g. Když si pak uživatel v QuickAdd dá 100 g,
      // ruční cesta počítá 100 × (100/200) = 50 — a nic víc.
      expect(scaleCarbsGramsForBolus(100, 200, 100), 50);
    });

    test('⭐ ve zdrojáku helperu je basis == portions (statická pojistka)', () {
      final kod = _bezKomentaru(
        _cti('lib/presentation/pages/quick_add/bolus_offer_after_meal.dart'),
      );
      final volani = RegExp(
        r'scaleCarbsGramsForBolus\(\s*result\.carbsGrams\s*,\s*'
        r'result\.portionG\s*,\s*result\.portionG\s*,?\s*\)',
      );
      expect(
        volani.hasMatch(kod),
        isTrue,
        reason: '🔴 `offerBolusAfterFoodDbRecord` už nevolá '
            '`scaleCarbsGramsForBolus(result.carbsGrams, result.portionG, '
            'result.portionG)`. Sacharidy z karty potraviny jsou UŽ přepočtené '
            'na porci — jiný poměr než ×1 = dvojí přepočet = dvojnásobná dávka.',
      );
    });

    test('⭐ NutritionCard bere sacharidy z macrosForPortion (jediný přepočet)',
        () {
      final kod = _bezKomentaru(
        _cti('lib/presentation/widgets/nutrition_card.dart'),
      );
      expect(
        kod.contains("_macros['carbs']"),
        isTrue,
        reason: 'NutritionCard má brát sacharidy z `_macros` '
            '(= `macrosForPortion(_portion)`).',
      );
      // ⛔ Žádné vlastní „/ 100" násobení mimo PublicFood.
      expect(
        RegExp(r'carbsPer100g\s*!?\s*\*').hasMatch(kod),
        isFalse,
        reason: '🔴 NutritionCard násobí `carbsPer100g` sama — druhý přepočet '
            'vedle `PublicFood.macrosForPortion`.',
      );
    });
  });

  group('D. Statická pojistka zapojení obou cest', () {
    test('⛔ NutritionCard už NEOTVÍRÁ MealInsightCard sama', () {
      final kod = _bezKomentaru(
        _cti('lib/presentation/widgets/nutrition_card.dart'),
      );
      expect(
        kod.contains('MealInsightCard.show('),
        isFalse,
        reason: '🔴 Karta potraviny otvírá kartu s dávkou na svém zavíraném '
            'contextu — přesně to, co dávku po skenu / hledání zabíjelo. '
            'Dávku nabízí volající živá obrazovka '
            '(`offerBolusAfterFoodDbRecord`).',
      );
      expect(
        kod.contains('NutritionCardResult('),
        isTrue,
        reason: 'Karta má vracet `NutritionCardResult`.',
      );
    });

    test('⭐ skener i hledání předávají výsledek karty nahoru', () {
      for (final soubor in [
        'lib/presentation/pages/food/barcode_scanner_page.dart',
        'lib/presentation/pages/food/food_search_page.dart',
      ]) {
        final kod = _bezKomentaru(_cti(soubor));
        expect(
          RegExp(r'Navigator\.pop\(\s*context\s*,\s*result\s*\)').hasMatch(kod),
          isTrue,
          reason: '🔴 $soubor: musí vrátit `result` z `NutritionCard.show` '
              'volajícímu (`Navigator.pop(context, result)`).',
        );
        expect(
          RegExp(r'Navigator\.pop\(\s*context\s*,\s*food\s*\)').hasMatch(kod),
          isFalse,
          reason: '🔴 $soubor: vrací `food` místo výsledku karty — QuickAdd '
              'pak neví, že se jídlo zaznamenalo, a dávku nenabídne.',
        );
      }
    });

    test('⭐ QuickAdd i Katalog po návratu z DB nabídnou dávku', () {
      for (final soubor in [
        'lib/presentation/pages/quick_add/quick_add_page.dart',
        'lib/presentation/pages/meals_catalog/meals_catalog_page.dart',
      ]) {
        final kod = _bezKomentaru(_cti(soubor));
        expect(
          kod.contains('offerBolusAfterFoodDbRecord('),
          isTrue,
          reason: '🔴 $soubor: po návratu ze skeneru / hledání se nevolá '
              '`offerBolusAfterFoodDbRecord` → dávka se nenabídne a nikdo '
              'neřekne proč.',
        );
      }
    });

    test('⭐ ruční cesta jde přes TÝŽ decideBolusOffer (nemůže se rozejít)',
        () {
      final kod = _bezKomentaru(
        _cti('lib/presentation/pages/quick_add/quick_add_page.dart'),
      );
      expect(kod.contains('decideBolusOffer('), isTrue);
      expect(kod.contains('showBolusNotOffered('), isTrue);
    });
  });
}

/// Přečte soubor relativně k `mobile/` — ⛔ ať test netvrdí nic nad prázdnem.
String _cti(String cesta) {
  final f = File(cesta);
  expect(
    f.existsSync(),
    isTrue,
    reason: '⛔ Nenašel jsem `$cesta`. `flutter test` se spouští z `mobile/`.',
  );
  return f.readAsStringSync();
}

/// Odstraní `// …` a `/* … */` — hlídá se KÓD, ⛔ ne to, co je o něm napsáno.
String _bezKomentaru(String s) => s
    .replaceAll(RegExp(r'/\*.*?\*/', dotAll: true), ' ')
    .replaceAll(RegExp(r'//[^\n]*'), ' ');
