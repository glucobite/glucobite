// ════════════════════════════════════════════════════════════════════════
// U14 / B3 (mobil): hledání potravin narazí na omezovač (backend U14)
// ⇒ `source_unavailable` + `reason: "off_rate_limited"` ⇒ appka řekne
// „Příliš mnoho hledání najednou — zkuste to za minutu."; jiné důvody
// dál text U12. Dnes spadne (pole `sourceUnavailableReason` neexistuje),
// po U14 projde. Harness převzatý z u12_b3 testu.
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

  group('U14 B3 — omezovač hledání (off_rate_limited)', () {
    test('reason se čte (aditivně); chybí ⇒ null', () {
      final r = FoodSearchResult.fromJson(<String, dynamic>{
        'results': <dynamic>[],
        'source_unavailable': true,
        'reason': 'off_rate_limited',
      });
      expect(r.sourceUnavailable, isTrue);
      expect(r.sourceUnavailableReason, kDuvodOmezovacHledani);
      expect(
        FoodSearchResult.fromJson(<String, dynamic>{'source_unavailable': true})
            .sourceUnavailableReason,
        isNull,
      );
    });

    test('text: off_rate_limited ⇒ „Příliš mnoho hledání…"; jinak text U12',
        () {
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(textNedostupnostiHledani(cs, 'off_rate_limited'),
          'Příliš mnoho hledání najednou — zkuste to za minutu.',);
      expect(textNedostupnostiHledani(cs, 'off_unavailable'),
          cs.u12FoodSearchSourceUnavailable,);
      expect(textNedostupnostiHledani(cs, null),
          cs.u12FoodSearchSourceUnavailable,);
    });

    testWidgets('obrazovka: omezovač ⇒ text U14, ⛔ ne „Žádné výsledky"',
        (tester) async {
      await _registruj(
        const FoodSearchResult(
          sourceUnavailable: true,
          sourceUnavailableReason: 'off_rate_limited',
        ),
      );
      await _hledej(tester, 'rohlik');
      final l10n = _l10n(tester);
      expect(find.text(l10n.u14FoodSearchRateLimited), findsOneWidget);
      expect(find.text(l10n.u12FoodSearchSourceUnavailable), findsNothing);
      expect(find.text(l10n.foodSearchNoResults('rohlik')), findsNothing);
    });

    testWidgets('obrazovka: jiný důvod ⇒ text U12 beze změny', (tester) async {
      await _registruj(
        const FoodSearchResult(
          sourceUnavailable: true,
          sourceUnavailableReason: 'off_unavailable',
        ),
      );
      await _hledej(tester, 'rohlik');
      final l10n = _l10n(tester);
      expect(find.text(l10n.u12FoodSearchSourceUnavailable), findsOneWidget);
      expect(find.text(l10n.u14FoodSearchRateLimited), findsNothing);
    });
  });
}
