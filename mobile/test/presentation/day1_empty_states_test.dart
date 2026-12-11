// „Den 1" — prázdná obrazovka MUSÍ říct, co má uživatel udělat.
//
// PROČ TENHLE TEST EXISTUJE
// -------------------------
// Audit cesty prvního dne (2026-08-31) napočítal v appce 44 prázdných stavů.
// Jen čtvrtina vůbec řekla, co s tím, a jen 5 mělo tlačítko. Nový tester přitom
// vidí prázdné obrazovky úplně všude — katalog jídel je prázdný (lokální seed je
// vypnutý), deník je prázdný, zásoby jsou prázdné. Prázdná obrazovka bez rady je
// nejčastější důvod, proč se appka po prvním dni odloží.
//
// Nejhorší případ byl `FoodSearchPage`: nový uživatel (bez „Nedávných") viděl
// ÚPLNĚ BÍLOU obrazovku bez jediného slova.
//
// ⛔ Nic z toho se nedotýká výpočtu dávky ani alarmů — testuje se výhradně to,
//    co appka ZOBRAZÍ, když nemá data.
//
//     cd mobile && flutter test test/presentation/day1_empty_states_test.dart
import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/meal_event_repository_impl.dart';
import 'package:mobile/data/repositories/meal_repository_impl.dart';
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/domain/repositories/meal_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food/food_search_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_page.dart';
import 'package:mobile/presentation/pages/supplies/supplies_page.dart';
import 'package:mobile/presentation/widgets/day1_empty_state.dart';

import '../helpers/mock_sync_service.dart';

class MockSuppliesRepository extends Mock implements SuppliesRepository {}

class MockApiClient extends Mock implements ApiClient {}

/// `MealsCatalogPage.initState` si tahá statistiky jídel ze serveru a případnou
/// chybu jen zaloguje. Bez registrace v GetIt to u každého běhu vypsalo
/// „ApiClient is not registered" — hluk, který navíc zakrýval, že se ta cesta
/// v testu vůbec neprojde. Tenhle klient odpoví PRÁZDNÝM seznamem statistik
/// (nový účet nemá co počítat) přímo v interceptoru, takže nevzniká žádné
/// skutečné spojení ani časovač.
MockApiClient _emptyStatsApiClient() {
  final dio = Dio()
    ..interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) => handler.resolve(
          Response<List<dynamic>>(
            requestOptions: options,
            statusCode: 200,
            data: <dynamic>[],
          ),
        ),
      ),
    );
  final api = MockApiClient();
  when(() => api.dio).thenReturn(dio);
  return api;
}

Widget _wrap(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

/// Českou hlášku bereme ze skutečného l10n, ne z natvrdo opsaného řetězce —
/// jinak by test spadl při každé úpravě copy a nutil by k „opravě" testu.
AppLocalizations _l10n(WidgetTester tester, Type pageType) =>
    AppLocalizations.of(tester.element(find.byType(pageType)))!;

/// ⚠️ NE `pumpAndSettle`: obrazovky mají textová pole a blikající kurzor
/// plánuje snímky donekonečna → `pumpAndSettle` by vypršel. Pár snímků stačí,
/// aby doběhly Future/streamy, na kterých prázdné stavy visí.
Future<void> _pumpPage(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
  await tester.pump(const Duration(milliseconds: 50));
}

/// ⛔ PAST: „A Timer is still pending even after the widget tree was disposed."
///
/// Drift si při odhlášení POSLEDNÍHO posluchače query streamu naplánuje nulový
/// časovač (`StreamQueryStore.markAsClosed` → `Timer.run`), aby cache streamu
/// přežila o jednu otáčku event loopu (kvůli `StreamBuilder`, který se při
/// rebuildu odhlásí a hned zase přihlásí). Widget test ale strom odpojí až PO
/// těle testu a hned poté kontroluje, že nevisí žádný časovač → assertion.
/// Časovač se navíc už nikdy nespustí (fake async končí s testem), takže
/// `db.close()` v `tearDown` na něj čeká až do timeoutu testu.
///
/// `closeStreamsSynchronously` ten odklad úplně vypne — drift to sám v
/// dokumentaci doporučuje „for test setups that throw exceptions for timers
/// persisting after tests". NENÍ to obcházení chyby v appce: v provozu je ten
/// odklad žádoucí, jen widget test je na časovače přísnější než reálný běh.
AppDatabase _testDb() => AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );

void main() {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  // Výchozí timeout `testWidgets` je 10 MINUT. Když se něco zasekne, celá sada
  // stojí půl hodiny, než se to vůbec pozná. 30 s je na tyhle testy (jednotky
  // sekund) víc než dost.
  if (binding is AutomatedTestWidgetsFlutterBinding) {
    binding.defaultTestTimeout = const Timeout(Duration(seconds: 30));
  }
  // Každý test si zakládá vlastní in-memory AppDatabase; drift by jinak u
  // druhého a dalšího vypsal varování o „database created multiple times"
  // včetně celého stack trace.
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ── sdílený widget prázdného stavu ────────────────────────────────────────
  group('Day1EmptyState', () {
    testWidgets('ukáže nadpis, vysvětlení a OBĚ tlačítka', (tester) async {
      var primary = 0;
      var secondary = 0;

      final widget = Day1EmptyState(
        icon: Icons.restaurant_menu,
        title: 'Katalog je prázdný',
        body: 'Přidejte si jídlo.',
        primaryLabel: 'Přidat',
        onPrimary: () => primary++,
        secondaryLabel: 'Hledat',
        onSecondary: () => secondary++,
      );

      await tester.pumpWidget(_wrap(Scaffold(body: widget)));
      await tester.pumpAndSettle();

      expect(find.text('Katalog je prázdný'), findsOneWidget);
      expect(find.text('Přidejte si jídlo.'), findsOneWidget);

      await tester.tap(find.byKey(const Key('day1_empty_primary')));
      await tester.tap(find.byKey(const Key('day1_empty_secondary')));
      await tester.pump();

      expect(primary, 1);
      expect(secondary, 1);
    });

    testWidgets('bez akcí nevykreslí tlačítka (nemá co nabídnout)',
        (tester) async {
      const widget = Day1EmptyState(icon: Icons.search, title: 'Nic tu není');

      await tester.pumpWidget(_wrap(const Scaffold(body: widget)));
      await tester.pumpAndSettle();

      expect(find.text('Nic tu není'), findsOneWidget);
      expect(find.byKey(const Key('day1_empty_primary')), findsNothing);
      expect(find.byKey(const Key('day1_empty_secondary')), findsNothing);
    });
  });

  // ── katalog jídel ─────────────────────────────────────────────────────────
  group('Katalog jídel (nový účet = prázdný)', () {
    late AppDatabase db;

    setUp(() async {
      db = _testDb();
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<ApiClient>(_emptyStatsApiClient());
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    testWidgets('prázdný katalog nabídne „přidat vlastní" i „hledat v DB"',
        (tester) async {
      await tester.pumpWidget(_wrap(const MealsCatalogPage()));
      await _pumpPage(tester);

      expect(find.byKey(const Key('meals_catalog_empty')), findsOneWidget);

      final l10n = _l10n(tester, MealsCatalogPage);
      expect(find.text(l10n.day1EmptyMealsTitle), findsOneWidget);
      // ⭐ jádro: nikdy jen konstatování — vždy i CO S TÍM.
      expect(find.text(l10n.day1EmptyMealsBody), findsOneWidget);
      expect(find.byKey(const Key('day1_empty_primary')), findsOneWidget);
      expect(find.byKey(const Key('day1_empty_secondary')), findsOneWidget);
    });

    testWidgets('„nic nenalezeno" po hledání se NEplete s prázdným katalogem',
        (tester) async {
      final now = DateTime.now();
      final meal = MealsTableCompanion.insert(
        name: 'Rohlík',
        createdAtLocal: now,
        updatedAtLocal: now,
      );
      await db.mealDao.insertMeal(meal);

      await tester.pumpWidget(_wrap(const MealsCatalogPage()));
      await _pumpPage(tester);
      expect(find.byKey(const Key('meals_catalog_empty')), findsNothing);

      await tester.enterText(find.byType(TextField).first, 'zzzzz');
      await _pumpPage(tester);

      final l10n = _l10n(tester, MealsCatalogPage);
      expect(find.byKey(const Key('meals_catalog_empty')), findsOneWidget);
      expect(find.text(l10n.noMealsFound), findsOneWidget);
      expect(find.text(l10n.day1EmptyMealsTitle), findsNothing);
    });
  });

  // ── rychlý zápis jídla ────────────────────────────────────────────────────
  group('Rychlý zápis jídla (FAB +)', () {
    late AppDatabase db;

    setUp(() async {
      db = _testDb();
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<SyncService>(createMockSyncService());
      GetIt.instance
          .registerSingleton<MealRepository>(MealRepositoryImpl(db: db));
      GetIt.instance.registerSingleton<MealEventRepository>(
        MealEventRepositoryImpl(db: db),
      );
      // Bez načtení z prefs vrací AccountScope.userId fallback 1 — přesně to,
      // co QuickAddCubit v testu potřebuje.
      GetIt.instance.registerSingleton<AccountScope>(AccountScope());
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    testWidgets('prázdný katalog místo lživého „Žádná jídla nenalezena"',
        (tester) async {
      await tester.pumpWidget(_wrap(const QuickAddPage()));
      await _pumpPage(tester);

      expect(find.byKey(const Key('quick_add_empty')), findsOneWidget);

      final l10n = _l10n(tester, QuickAddPage);
      expect(find.text(l10n.day1EmptyMealsTitle), findsOneWidget);
      // Nic se nehledalo → hláška o hledání tam nemá co dělat.
      expect(find.text(l10n.noMealsFound), findsNothing);
      expect(find.byKey(const Key('day1_empty_primary')), findsOneWidget);
    });
  });

  // ── vyhledávání v databázi potravin ───────────────────────────────────────
  group('Hledání v databázi potravin', () {
    setUp(() async {
      await GetIt.instance.reset();
    });

    tearDown(() async {
      await GetIt.instance.reset();
    });

    testWidgets('bez dotazu a bez historie NENÍ prázdná bílá obrazovka',
        (tester) async {
      await tester.pumpWidget(_wrap(const FoodSearchPage()));
      await _pumpPage(tester);

      expect(find.byKey(const Key('food_search_hint')), findsOneWidget);

      final l10n = _l10n(tester, FoodSearchPage);
      expect(find.text(l10n.day1FoodSearchHint), findsOneWidget);
    });
  });

  // ── zásoby ────────────────────────────────────────────────────────────────
  group('Zásoby', () {
    late MockSuppliesRepository repo;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      await GetIt.instance.reset();
      repo = MockSuppliesRepository();
      when(() => repo.list()).thenAnswer((_) async => <Map<String, dynamic>>[]);
      GetIt.instance.registerSingleton<SuppliesRepository>(repo);
    });

    tearDown(() async {
      await GetIt.instance.reset();
    });

    testWidgets('prázdné zásoby mají tlačítko „Přidat zásobu" rovnou v místě',
        (tester) async {
      await tester.pumpWidget(_wrap(const SuppliesPage()));
      await _pumpPage(tester);

      expect(find.byKey(const Key('supplies_empty')), findsOneWidget);

      final l10n = _l10n(tester, SuppliesPage);
      expect(find.text(l10n.supplyEmpty), findsOneWidget);
      expect(find.byKey(const Key('day1_empty_primary')), findsOneWidget);
    });
  });
}
