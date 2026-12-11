// Záznam léčby hypoglykémie — DVĚ KLEPNUTÍ + „mimořádně jiná léčba".
//
// Co se hlídá (a jak by se to projevilo u pacienta, kdyby test neexistoval):
//   1. Výchozí položka je PŘEDVYBRANÁ a klepnutí na počet kusů rovnou uloží.
//      Kdyby se pořadí kroků rozpadlo, člověk v hypoglykémii by musel proklikat
//      formulář — a záznam by prostě nevznikl.
//   2. Gramy se počítají z KUSŮ podle katalogu (3 tablety × 4 g = 12 g) a nesou
//      poctivý původ: neověřená gramáž = `catalog` (odhad), ne `declared`.
//      Kdyby se všechno značilo `declared`, stál by pak výpočet „kolik mě zvedne
//      10 g glukózy" na číslech, která nikdo neověřil.
//   3. „Mimořádně jiná léčba" (došla obvyklá zásoba) uloží volné gramy jako
//      `declared` — a jde uložit i záznam „jen tak", bez množství.
//   4. POZNÁMKA (regrese 2026-08-06 — při přepisu na „dvě klepnutí" skončila
//      schovaná v sekci „Mimořádně jiná léčba", takže v běžném toku nešla
//      napsat vůbec). Hlídá se obojí: jde napsat PŘED uložením i doplnit PO
//      něm z potvrzení — a rychlá cesta u toho pořád zůstává dvě klepnutí.
//
//     cd mobile && flutter test test/presentation/rescue_dialog_test.dart
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/rescue_items_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/domain/entities/rescue_item.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/rescue_dialog.dart';

import '../helpers/mock_sync_service.dart';

class MockConnectivityService extends Mock implements ConnectivityService {}

class MockRescueItemsApiClient extends Mock implements RescueItemsApiClient {}

/// Glukózové tablety: 4 g na tabletu, gramáž NEOVĚŘENÁ (jen náš návrh).
const _tablets = RescueItem(
  itemKey: 'glucose_tablet',
  name: 'Glukózové tablety',
  unitLabel: 'tableta',
  gramsPerUnit: 4,
  carbType: CarbType.glucose,
  isDefault: true,
);

/// Kostka cukru — v katalogu druhá, výchozí NENÍ.
const _cube = RescueItem(
  itemKey: 'sugar_cube',
  name: 'Kostka cukru',
  unitLabel: 'kostka',
  gramsPerUnit: 5,
  carbType: CarbType.sucrose,
);

Widget _app() => const MaterialApp(
      locale: Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: RescueDialog(cgmValue: 3.2)),
    );

/// Věrná varianta: dialog se OTEVÍRÁ z tlačítka (jako z dashboardu), takže se
/// dá spočítat, kolik klepnutí záznam opravdu stojí, a otestovat i potvrzení,
/// které dialog PŘEŽIJE.
Widget _hostApp() => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: Builder(
          builder: (ctx) => Center(
            child: ElevatedButton(
              onPressed: () => RescueDialog.show(ctx, cgmValue: 3.2),
              child: const Text('Léčba hypo'),
            ),
          ),
        ),
      ),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late RescueEventDao dao;
  late MockRescueItemsApiClient api;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    dao = db.rescueEventDao;

    api = MockRescueItemsApiClient();
    // Katalog se čte z LOKÁLNÍ cache; server v testu jen mlčí (fail-open).
    when(api.list).thenAnswer(
      (_) async => (
        items: const <Map<String, dynamic>>[],
        suggestions: const <Map<String, dynamic>>[],
      ),
    );
    when(() => api.putAll(any())).thenAnswer(
      (_) async => const <Map<String, dynamic>>[],
    );

    final connectivity = MockConnectivityService();
    when(() => connectivity.isOnline).thenReturn(false);

    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    GetIt.instance.registerSingleton<RescueEventDao>(dao);
    GetIt.instance.registerSingleton<AccountScope>(AccountScope());
    GetIt.instance.registerSingleton<ConnectivityService>(connectivity);
    GetIt.instance.registerSingleton<SyncService>(createMockSyncService());
    GetIt.instance
        .registerSingleton<RescueCatalogService>(RescueCatalogService(api: api));
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  Future<List<RescueEventRow>> saved() => dao.getByTimeRange(
        from: DateTime.now().subtract(const Duration(days: 1)),
        to: DateTime.now().add(const Duration(days: 1)),
      );

  testWidgets('dvě klepnutí: výchozí položka je předvybraná, tap na počet uloží',
      (tester) async {
    await GetIt.instance<RescueCatalogService>().save([_tablets, _cube]);

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    // Obě položky jsou vidět; uživatel NEMUSÍ nic vybírat (výchozí je první).
    expect(find.text('Glukózové tablety'), findsOneWidget);
    expect(find.text('Kostka cukru'), findsOneWidget);

    // KLEPNUTÍ Č. 2 (první bylo otevření dialogu): počet kusů = rovnou uložení.
    await tester.tap(find.widgetWithText(ElevatedButton, '3'));
    await tester.pumpAndSettle();

    final rows = await saved();
    expect(rows, hasLength(1));
    final row = rows.single;
    // Počítá se v KUSECH; převod na gramy dělá aplikace.
    expect(row.amount, 3.0);
    expect(row.unitType, 'tableta');
    expect(row.carbsGrams, 12.0); // 3 × 4 g
    // Gramáž katalogu není ověřená → poctivý ODHAD, ne „declared".
    expect(row.carbsSource, 'catalog');
    expect(row.carbType, 'glucose');
    expect(row.rescueItemKey, 'glucose_tablet');
    expect(row.syncStatus, 'pending'); // offline-first: doručí sync queue
  });

  testWidgets('jiná položka: gramy se přepočítají podle vybraného kusu',
      (tester) async {
    await GetIt.instance<RescueCatalogService>().save([_tablets, _cube]);

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    await tester.tap(find.text('Kostka cukru'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ElevatedButton, '2'));
    await tester.pumpAndSettle();

    final row = (await saved()).single;
    expect(row.amount, 2.0);
    expect(row.carbsGrams, 10.0); // 2 × 5 g
    expect(row.carbType, 'sucrose');
    expect(row.rescueItemKey, 'sugar_cube');
  });

  testWidgets('mimořádně jiná léčba: volné gramy se uloží jako „declared"',
      (tester) async {
    await GetIt.instance<RescueCatalogService>().save([_tablets]);

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    await tester.tap(find.text('Mimořádně jiná léčba'));
    await tester.pumpAndSettle();

    final gramsField = find.widgetWithText(TextField, 'Sacharidů celkem (g)');
    await tester.ensureVisible(gramsField);
    await tester.pumpAndSettle();
    await tester.enterText(gramsField, '18');
    await tester.pumpAndSettle();

    final mixedChip = find.text('Směs (med, džus)');
    await tester.ensureVisible(mixedChip);
    await tester.pumpAndSettle();
    await tester.tap(mixedChip);
    await tester.pumpAndSettle();

    final saveButton = find.widgetWithText(ElevatedButton, 'Uložit');
    await tester.ensureVisible(saveButton);
    await tester.pumpAndSettle();
    await tester.tap(saveButton);
    await tester.pumpAndSettle();

    final row = (await saved()).single;
    expect(row.carbsGrams, 18.0);
    // Uživatel gramy zná → nejvyšší důvěra.
    expect(row.carbsSource, 'declared');
    expect(row.carbType, 'mixed');
    // Žádná katalogová položka ani počet kusů — je to mimořádná léčba.
    expect(row.rescueItemKey, isNull);
    expect(row.amount, isNull);
  });

  testWidgets('jde zaznamenat i „jen tak" a doplnit později', (tester) async {
    await GetIt.instance<RescueCatalogService>().save([_tablets]);

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    await tester.tap(find.text('Zaznamenat bez množství'));
    await tester.pumpAndSettle();

    final row = (await saved()).single;
    expect(row.amount, isNull);
    expect(row.carbsGrams, isNull);
    expect(row.syncStatus, 'pending');
  });

  testWidgets('poznámku jde napsat PŘED uložením — klepnutí na počet ji uloží',
      (tester) async {
    // Regrese 2026-08-06: pole poznámky bylo schované v sekci „Mimořádně jiná
    // léčba", takže v běžném toku nešlo napsat vůbec nic.
    await GetIt.instance<RescueCatalogService>().save([_tablets]);

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    // 2026-08-06 (podruhé): pole poznámky je VŽDY VIDĚT nad tlačítky.
    // První oprava ho schovala za odkaz „Přidat poznámku" a k tomu nabídla
    // doplnění v potvrzení po uložení — majitel to vrátil na prosté pole:
    //   „buďto tam něco napíšu, nebo nenapíšu, to je celé."
    // Rychlou cestu to nezdrží: kdo psát nechce, klepne rovnou na počet.
    final noteField = find.widgetWithText(TextField, 'Poznámka (nepovinné)');
    expect(noteField, findsOneWidget);
    await tester.ensureVisible(noteField);
    await tester.enterText(noteField, 'džus, po zápase');
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(ElevatedButton, '2'));
    await tester.pumpAndSettle();

    final row = (await saved()).single;
    expect(row.note, 'džus, po zápase');
    expect(row.amount, 2.0); // dávka se uložila normálně
  });

  testWidgets('rychlá cesta jsou pořád DVĚ KLEPNUTÍ a nic nezdržuje',
      (tester) async {
    // Pole poznámky je sice vždy vidět, ale NESMÍ z rychlé cesty udělat
    // formulář: kdo psát nechce, otevře a klepne na počet — hotovo.
    await GetIt.instance<RescueCatalogService>().save([_tablets]);

    await tester.pumpWidget(_hostApp());
    await tester.pumpAndSettle();

    // KLEPNUTÍ 1: otevřít · KLEPNUTÍ 2: počet kusů = uloženo a zavřeno.
    await tester.tap(find.text('Léčba hypo'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ElevatedButton, '3'));
    await tester.pumpAndSettle();

    expect(find.byType(RescueDialog), findsNothing); // dialog nezdržuje
    final rows = await saved();
    expect(rows, hasLength(1));
    expect(rows.single.amount, 3.0);
    expect(rows.single.note, isNull); // prázdná poznámka = žádná poznámka
    // Bez serverId musí řádek zůstat 'pending' — 'pending_update' by ve
    // frontě uvízl, protože PATCH se posílá jen pro řádky se serverId.
    expect(rows.single.syncStatus, 'pending');
  });

  test('poznámka k UŽ ODESLANÉMU záznamu si vyžádá PATCH (pending_update)',
      () async {
    // Druhá polovina pravidla: řádek se serverId se musí dorovnat PATCHem,
    // jinak by poznámka zůstala jen v telefonu a v reportu by chyběla.
    final now = DateTime.now();
    final localId = await dao.insertRescue(
      RescueEventsTableCompanion.insert(
        userId: 1,
        timestamp: now.toUtc(),
        serverId: const Value(4242),
        syncStatus: const Value('synced'),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );

    await attachRescueNote(localId, 'doplněno večer');

    final row = await dao.findByLocalId(localId);
    expect(row!.note, 'doplněno večer');
    expect(row.syncStatus, 'pending_update');
  });

  testWidgets('prázdný katalog: legacy pseudojednotky pořád fungují',
      (tester) async {
    // Kdyby tenhle test neexistoval: uživatel, který si katalog ještě
    // nenastavil, by v hypoglykémii otevřel prázdný dialog a nezaznamenal nic.
    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    expect(find.text('Kostky cukru'), findsOneWidget);
    await tester.tap(find.widgetWithText(ElevatedButton, '2'));
    await tester.pumpAndSettle();

    final row = (await saved()).single;
    expect(row.unitType, 'kostky');
    expect(row.amount, 2.0);
    // Gramáž si lokálně NEDOMÝŠLÍME — odhad (5 g/jednotka) dopočte server.
    expect(row.carbsGrams, isNull);
    expect(row.rescueItemKey, isNull);
  });
}
