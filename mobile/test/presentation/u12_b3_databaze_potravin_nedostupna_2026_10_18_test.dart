// ════════════════════════════════════════════════════════════════════════
// U12 / B3 (zkušebna U11, 18. 10. 2026): hledání v databázi potravin, když
// Open Food Facts neodpoví.
//
// DNES (před U12): backend při `off.search_timeout` vrátil 200 + prázdný
// seznam a appka napsala „Žádné výsledky pro …" — jako by potravina
// neexistovala (DK11: chybějící ≠ 0). Backend 1.41.0 přidá aditivní klíč
// `"source_unavailable": true`; appka pak řekne „Databáze potravin je teď
// nedostupná — zkuste to za chvíli".
//
// DNES SPADNE: `FoodSearchResult` klíč nečte (pole neexistuje ⇒ kompilace),
// obrazovka ukazuje „Žádné výsledky". PO OPRAVĚ PROJDE.
//
//     cd mobile && flutter test test/presentation/u12_b3_databaze_potravin_nedostupna_2026_10_18_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/food_cache_dao.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food/food_search_page.dart';

class _MockCache extends Mock implements FoodCacheDao {}

class _MockConnectivity extends Mock implements ConnectivityService {}

/// Server na oko — vrátí připravenou odpověď hledání.
class _FakeFoodApi extends FoodApiClient {
  _FakeFoodApi(this.odpoved) : super(dio: Dio());
  final FoodSearchResult odpoved;

  @override
  Future<FoodSearchResult> searchFoods(String query, {int limit = 20}) async =>
      odpoved;
}

Widget _wrap(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

Future<void> _registruj(FoodSearchResult odpoved) async {
  await GetIt.instance.reset();
  final cache = _MockCache();
  when(() => cache.getRecent(limit: any(named: 'limit')))
      .thenAnswer((_) async => <PublicFoodCacheRow>[]);
  when(() => cache.searchByName(any(), limit: any(named: 'limit')))
      .thenAnswer((_) async => <PublicFoodCacheRow>[]);
  final net = _MockConnectivity();
  when(() => net.isOnline).thenReturn(true);
  GetIt.instance
    ..registerSingleton<FoodCacheDao>(cache)
    ..registerSingleton<ConnectivityService>(net)
    ..registerSingleton<FoodApiClient>(_FakeFoodApi(odpoved));
}

/// Napsat dotaz a nechat doběhnout debounce (500 ms) + hledání.
/// ⚠️ NE `pumpAndSettle` — blikající kurzor plánuje snímky donekonečna.
Future<void> _hledej(WidgetTester tester, String dotaz) async {
  await tester.pumpWidget(_wrap(const FoodSearchPage()));
  await tester.pump();
  await tester.enterText(find.byType(TextField), dotaz);
  await tester.pump(const Duration(milliseconds: 600));
  await tester.pump(const Duration(milliseconds: 50));
  await tester.pump(const Duration(milliseconds: 50));
}

AppLocalizations _l10n(WidgetTester tester) =>
    AppLocalizations.of(tester.element(find.byType(FoodSearchPage)))!;

void main() {
  tearDown(() async => GetIt.instance.reset());

  group('U12 B3 — nedostupná databáze potravin (18. 10. 2026)', () {
    test('test_klic_source_unavailable_se_cte_2026_10_18', () {
      final r = FoodSearchResult.fromJson(<String, dynamic>{
        'results': <dynamic>[],
        'total': 0,
        'sources': <dynamic>['usda'],
        'source_unavailable': true,
      });
      expect(r.sourceUnavailable, isTrue);
      // Starší backend klíč neposílá ⇒ false (chování jako dřív).
      expect(
        FoodSearchResult.fromJson(<String, dynamic>{'results': <dynamic>[]})
            .sourceUnavailable,
        isFalse,
      );
      // ⛔ Jen pravé `true` (ne řetězec, ne 1).
      expect(
        FoodSearchResult.fromJson(<String, dynamic>{
          'source_unavailable': 'true',
        }).sourceUnavailable,
        isFalse,
      );
    });

    testWidgets(
        'test_nedostupna_databaze_neni_zadne_vysledky_2026_10_18',
        (tester) async {
      await _registruj(const FoodSearchResult(sourceUnavailable: true));
      await _hledej(tester, 'rohlik');

      final l10n = _l10n(tester);
      expect(
        find.byKey(const Key('food_search_zdroj_nedostupny')),
        findsOneWidget,
      );
      expect(find.text(l10n.u12FoodSearchSourceUnavailable), findsOneWidget);
      expect(find.text(l10n.foodSearchNoResults('rohlik')), findsNothing);
    });

    testWidgets(
        'test_dostupna_databaze_bez_shody_dal_rika_zadne_vysledky_2026_10_18',
        (tester) async {
      await _registruj(const FoodSearchResult());
      await _hledej(tester, 'rohlik');

      final l10n = _l10n(tester);
      expect(find.text(l10n.foodSearchNoResults('rohlik')), findsOneWidget);
      expect(find.text(l10n.u12FoodSearchSourceUnavailable), findsNothing);
    });

    testWidgets(
        'test_vysledky_jsou_ale_databaze_neodpovedela_rekne_to_2026_10_18',
        (tester) async {
      await _registruj(
        FoodSearchResult(
          results: <PublicFood>[
            // S čárovým kódem ⇒ do cache se z hledání neukládá
            // (`smiDoCacheZHledani`), test nepotřebuje zápis do DB.
            PublicFood.fromJson(<String, dynamic>{
              'id': 1,
              'barcode': '8590000000001',
              'name': 'Rohlík (USDA)',
              'source': 'usda',
              'carbs_per_100g': 55.0,
            }),
          ],
          total: 1,
          sources: const <String>['usda'],
          sourceUnavailable: true,
        ),
      );
      await _hledej(tester, 'rohlik');

      expect(find.text('Rohlík (USDA)'), findsOneWidget);
      expect(
        find.byKey(const Key('food_search_zdroj_nedostupny_info')),
        findsOneWidget,
      );
    });
  });
}
