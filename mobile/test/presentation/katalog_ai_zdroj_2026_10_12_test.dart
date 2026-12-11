/// ════════════════════════════════════════════════════════════════════════
/// U5-2 (12. 10. 2026) — položky katalogu navržené AI (`meals.source=='ai'`)
///
/// Rozhodnutí majitele 11. 10. 2026:
///   1. Štítek „AI odhad" („Makroživiny odhadnuté nebo nalezené pomocí AI")
///      JEN u jídla samotného — katalog, detail, náhled importu.
///      ⛔ NE ve výběru jídla pro kalkulačku / rychlém přidání / nabídce
///      dávky / meal_insight_card („to by mohlo evokovat, že výpočet dávky
///      je pomocí AI").
///   2. Štítek zmizí, jakmile člověk makroživiny vědomě POTVRDÍ („Potvrdit
///      hodnoty") nebo UPRAVÍ a uloží ⇒ lokálně `source='manual'` hned,
///      server dostane `PUT /meals/{id}` se `source: 'manual'` (i offline
///      později, přes frontu).
///   5. Sync: `source` se posílá JEN při potvrzení / úpravě AI položky.
///
/// ⭐ Modelová situace: AI navrhla „Snickers 50 g — 30 g sacharidů". Uživatel
///    otevře detail, zkontroluje obal, klepne „Potvrdit hodnoty" ⇒ štítek
///    zmizí, sacharidy zůstanou 30 g (⛔ hodnoty ani dávka se nemění).
///
/// Dnes (před U5-2) padá: `ZAiZnacka`, `potvrditHodnotyAi`,
/// `SyncService.operacePotvrzeniAi`, `importovat(zdroj:)` ani
/// `MealCatalogImportPage(zdroj:, pocatecniDokument:)` neexistují (test se
/// nezkompiluje); úprava AI položky nechala `source='ai'` navždy a PUT
/// `source` neposlal.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/nutrition/puvod_ai_jidla.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/meal_catalog_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/meal_event_repository_impl.dart';
import 'package:mobile/data/repositories/meal_repository_impl.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/domain/repositories/meal_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food_detail/food_detail_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_page.dart';

import '../helpers/mock_sync_service.dart';
import '../helpers/mock_user_settings_service.dart';

class _MockApiClient extends Mock implements ApiClient {}

class _MockConnectivity extends Mock implements ConnectivityService {}

AppDatabase _testDb() => AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );

Widget _wrap(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

/// ⚠️ NE `pumpAndSettle` (kurzor / spinnery plánují snímky donekonečna).
Future<void> _pumpPar(WidgetTester tester, [int n = 4]) async {
  for (var i = 0; i < n; i++) {
    await tester.pump(const Duration(milliseconds: 60));
  }
}

/// Nechá doběhnout skutečné I/O (Drift, SharedPreferences) mimo fake async.
Future<void> _pockat(WidgetTester tester) => tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 100)),
    );

/// Dio, které na všechno odpoví prázdným seznamem (statistiky katalogu).
_MockApiClient _prazdneApi() {
  final dio = Dio()
    ..interceptors.add(
      InterceptorsWrapper(
        onRequest: (o, h) => h.resolve(
          Response<List<dynamic>>(
            requestOptions: o,
            statusCode: 200,
            data: <dynamic>[],
          ),
        ),
      ),
    );
  final api = _MockApiClient();
  when(() => api.dio).thenReturn(dio);
  return api;
}

Future<int> _vlozJidlo(
  AppDatabase db, {
  required String nazev,
  String? zdroj,
  int? serverId,
  double sacharidy = 30,
}) {
  final now = DateTime.now();
  return db.mealDao.insertMeal(
    MealsTableCompanion.insert(
      name: nazev,
      serverId: Value(serverId),
      defaultPortionValue: const Value(1),
      defaultPortionUnit: const Value('ks'),
      carbsGrams: Value(sacharidy),
      kcal: const Value(250),
      portionGrams: const Value(50),
      source: Value(zdroj),
      createdAtLocal: now,
      updatedAtLocal: now,
    ),
  );
}

Future<List<SyncQueueRow>> _fronta(AppDatabase db) =>
    (db.select(db.syncQueueTable)
          ..where((t) => t.entityType.equals(SyncService.frontaJidloKatalogu)))
        .get();

class _FakeImportApi extends MealCatalogApiClient {
  _FakeImportApi() : super(dio: Dio());

  final zdroje = <String>[];

  @override
  Future<VysledekImportu> importovat(
    Map<String, Object?> soubor, {
    required bool dryRun,
    List<int> doplnit = const [],
    String zdroj = kZdrojImportu,
  }) async {
    zdroje.add(zdroj);
    final items = soubor['items']! as List;
    return VysledekImportu(
      dryRun: dryRun,
      polozky: [
        for (var i = 0; i < items.length; i++)
          VysledekPolozky.zeServeru(<String, dynamic>{
            'index': i,
            'name': (items[i] as Map)['name'],
            'status': 'created',
          }),
      ],
    );
  }
}

Map<String, Object?> _obalka(List<String> nazvy) => <String, Object?>{
      'format': kFormatKatalogu,
      'version': kVerzeKatalogu,
      'items': [
        for (final n in nazvy)
          <String, Object?>{
            'name': n,
            'portion': 1,
            'unit': 'ks',
            'portion_grams': 50,
            'carbs_g': 30,
          },
      ],
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = _testDb();
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  // ═══════════════════════════════════════════════════════════════════
  group('A. potvrzení / úprava AI položky (lokálně + fronta)', () {
    test('potvrzeni_ai_polozky_lokalne_manual_a_fronta_2026_10_12', () async {
      final id = await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');

      expect(await potvrditHodnotyAi(db: db, mealId: id), isTrue);

      final j = (await db.mealDao.getById(id))!;
      expect(j.source, 'manual', reason: 'štítek AI musí zmizet hned');
      expect(j.carbsGrams, 30, reason: '⛔ hodnoty se potvrzením nemění');
      expect(j.kcal, 250);
      final f = await _fronta(db);
      expect(f, hasLength(1));
      expect(f.single.operation, SyncService.operacePotvrzeniAi);
    });

    test('potvrzeni_ne_ai_polozky_nic_nezapise_2026_10_12', () async {
      final id = await _vlozJidlo(db, nazev: 'Rohlík', zdroj: 'import');
      expect(await potvrditHodnotyAi(db: db, mealId: id), isFalse);
      expect((await db.mealDao.getById(id))!.source, 'import');
      expect(await _fronta(db), isEmpty);
    });

    test('uprava_vyzivy_ai_polozky_preklopi_na_manual_2026_10_12', () async {
      final id = await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');
      await ulozitJidloKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(
          name: Value('Snickers'),
          carbsGrams: Value(31.5),
        ),
      );
      final j = (await db.mealDao.getById(id))!;
      expect(j.source, 'manual', reason: 'dnes zůstávalo ai navždy');
      expect(j.carbsGrams, 31.5);
      expect(
        (await _fronta(db)).single.operation,
        SyncService.operacePotvrzeniAi,
      );
    });

    test('uprava_z_dialogu_katalogu_ai_polozky_preklopi_2026_10_12', () async {
      final id = await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');
      await ulozitUpravuZKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(kcal: Value(260)),
      );
      expect((await db.mealDao.getById(id))!.source, 'manual');
    });

    test('jen_prejmenovani_ai_polozky_stitek_nechava_2026_10_12', () async {
      final id = await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');
      await ulozitJidloKatalogu(
        db: db,
        mealId: id,
        // Stejné hodnoty výživy jako v DB, jiný název ⇒ makroživiny nikdo
        // neupravil ⇒ štítek zůstává (DK11: nevydávat to za potvrzení).
        zmeny: const MealsTableCompanion(
          name: Value('Snickers tyčinka'),
          carbsGrams: Value(30),
          kcal: Value(250),
          portionGrams: Value(50),
          defaultPortionValue: Value(1),
          defaultPortionUnit: Value('ks'),
        ),
      );
      expect((await db.mealDao.getById(id))!.source, 'ai');
      expect(
        (await _fronta(db)).single.operation,
        SyncService.operaceUprava,
      );
    });

    test('uprava_ne_ai_polozky_source_neposila_2026_10_12', () async {
      final id = await _vlozJidlo(db, nazev: 'Knedlík', zdroj: 'manual');
      await ulozitJidloKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(20)),
      );
      final f = await _fronta(db);
      expect(f.single.operation, SyncService.operaceUprava);
      final j = (await db.mealDao.getById(id))!;
      expect(
        SyncService.upravaJidlaKataloguPayload(j).containsKey('source'),
        isFalse,
        reason: '⛔ source jen při potvrzení / úpravě AI položky',
      );
    });

    test('dalsi_uprava_pred_odeslanim_potvrzeni_neztrati_2026_10_12',
        () async {
      final id = await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');
      await potvrditHodnotyAi(db: db, mealId: id);
      // Offline: ještě před syncem uživatel přejmenuje (už je manual).
      await ulozitJidloKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(name: Value('Snickers 50 g')),
      );
      final f = await _fronta(db);
      expect(f, hasLength(1));
      expect(f.single.operation, SyncService.operacePotvrzeniAi);
    });

    test('payload_potvrzeni_obsahuje_source_manual_2026_10_12', () async {
      final id = await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'manual');
      final j = (await db.mealDao.getById(id))!;
      final p = SyncService.upravaJidlaKataloguPayload(j, potvrzeniAi: true);
      expect(p['source'], 'manual');
      expect(p['carbs_grams'], 30, reason: '⛔ vstup dávky beze změny');
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('B. odeslání na server (PUT /meals/{id})', () {
    late List<({String cesta, Object? telo})> puty;
    late SyncService sync;
    late String odpovedZdroj;

    setUp(() {
      puty = [];
      odpovedZdroj = 'manual';
      final dio = Dio()
        ..interceptors.add(
          InterceptorsWrapper(
            onRequest: (o, h) {
              if (o.method == 'PUT') {
                puty.add((cesta: o.path, telo: o.data));
                final telo = Map<String, dynamic>.from(o.data as Map);
                h.resolve(
                  Response<Map<String, dynamic>>(
                    requestOptions: o,
                    statusCode: 200,
                    data: <String, dynamic>{
                      ...telo,
                      'id': 77,
                      'source': odpovedZdroj,
                    },
                  ),
                );
                return;
              }
              h.resolve(
                Response<List<dynamic>>(
                  requestOptions: o,
                  statusCode: 200,
                  data: <dynamic>[],
                ),
              );
            },
          ),
        );
      final conn = _MockConnectivity();
      when(() => conn.isOnline).thenReturn(true);
      when(() => conn.onConnectivityChanged)
          .thenAnswer((_) => const Stream<bool>.empty());
      sync = SyncService(
        dio: dio,
        db: db,
        connectivity: conn,
        settings: createMockUserSettingsService(),
        glucoseDao: GlucoseReadingDao(db),
        insulinDao: InsulinDoseDao(db),
      );
    });

    tearDown(() => sync.dispose());

    test('potvrzeni_odejde_put_se_source_manual_2026_10_12', () async {
      final id =
          await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai', serverId: 77);
      await potvrditHodnotyAi(db: db, mealId: id);

      await sync.pushUpravyJidelKataloguForTest();

      expect(puty, hasLength(1));
      final telo = puty.single.telo! as Map;
      expect(telo['source'], 'manual');
      expect(telo['carbs_grams'], 30);
      expect(await _fronta(db), isEmpty);
    });

    test('bezna_uprava_put_bez_source_2026_10_12', () async {
      final id = await _vlozJidlo(
        db,
        nazev: 'Knedlík',
        zdroj: 'manual',
        serverId: 77,
      );
      await ulozitJidloKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(20)),
      );
      await sync.pushUpravyJidelKataloguForTest();
      expect((puty.single.telo! as Map).containsKey('source'), isFalse);
    });

    test('stary_server_vrati_ai_zadna_smycka_2026_10_12', () async {
      // ❔ Server bez U5-1 `source` v PUT ignoruje a vrátí `ai`. Telefon
      // ⛔ neopakuje PUT dokola: úprava se potvrdí jako každá jiná.
      odpovedZdroj = 'ai';
      final id =
          await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai', serverId: 77);
      await potvrditHodnotyAi(db: db, mealId: id);
      await sync.pushUpravyJidelKataloguForTest();
      await sync.pushUpravyJidelKataloguForTest();
      expect(puty, hasLength(1));
      expect(await _fronta(db), isEmpty);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('C. API klient importu (?source=ai)', () {
    late List<Map<String, dynamic>> dotazy;
    late MealCatalogApiClient api;

    setUp(() {
      dotazy = [];
      final dio = Dio()
        ..interceptors.add(
          InterceptorsWrapper(
            onRequest: (o, h) {
              dotazy.add(Map<String, dynamic>.from(o.queryParameters));
              h.resolve(
                Response<Map<String, dynamic>>(
                  requestOptions: o,
                  statusCode: 200,
                  data: <String, dynamic>{
                    'dry_run': true,
                    'items': <dynamic>[],
                  },
                ),
              );
            },
          ),
        );
      api = MealCatalogApiClient(dio: dio);
    });

    test('import_bez_zdroje_source_neposila_2026_10_12', () async {
      await api.importovat(_obalka(['Rohlík']), dryRun: true);
      expect(dotazy.single.containsKey('source'), isFalse);
    });

    test('import_ze_zdroje_ai_posle_source_ai_2026_10_12', () async {
      await api.importovat(
        _obalka(['Snickers']),
        dryRun: true,
        zdroj: kZdrojImportuAi,
      );
      expect(dotazy.single['source'], 'ai');
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('D. náhled importu ze zdroje AI', () {
    test('sestavit_nahled_ai_varovani_a_duplicita_jen_preskocit_2026_10_12',
        () {
      final radky = sestavitNahled(
        _obalka(['Snickers', 'Rohlík']),
        existujiciNazvy: ['Rohlík'],
        zdrojAi: true,
      );
      expect(radky[0].varovani, contains('zdroj_ai'));
      expect(radky[1].lzeVybrat, isFalse,
          reason: 'u AI ⛔ „doplnit prázdná pole" existující položky',
      );
      expect(radky[1].chyba?.kod, 'duplicate_existing');

      final soubor = sestavitNahled(
        _obalka(['Snickers', 'Rohlík']),
        existujiciNazvy: ['Rohlík'],
      );
      expect(soubor[0].varovani, isNot(contains('zdroj_ai')));
      expect(soubor[1].stav, StavRadku.duplicita);
    });

    testWidgets('nahled_ai_pruh_varovani_a_import_se_source_ai_2026_10_12',
        (tester) async {
      final api = _FakeImportApi();
      await tester.pumpWidget(
        _wrap(
          MealCatalogImportPage(
            api: api,
            jeOnline: () => true,
            jidlaVTelefonu: () async =>
                (vsechna: <String>['Rohlík'], bezServeru: <String>[]),
            poImportu: () async {},
            pocatecniDokument: _obalka(['Snickers', 'Rohlík']),
            zdroj: ZdrojImportu.ai,
          ),
        ),
      );
      await _pumpPar(tester);

      expect(find.byKey(const Key('t2c_import_nahled')), findsOneWidget,
          reason: 'dokument ⇒ rovnou náhled',
      );
      expect(find.byKey(const Key('u5_nahled_ai_pruh')), findsOneWidget);
      expect(
        find.byKey(const Key('t2c_varovani_0_zdroj_ai')),
        findsOneWidget,
      );
      expect(find.byKey(const Key('t2c_odmitnuto_1')), findsOneWidget);

      await tester.tap(find.byKey(const Key('t2c_importovat')));
      await _pumpPar(tester);
      expect(api.zdroje, ['ai', 'ai'], reason: 'dry_run i ostrý import');
    });

    testWidgets('nahled_ze_souboru_bez_ai_pruhu_2026_10_12', (tester) async {
      final api = _FakeImportApi();
      await tester.pumpWidget(
        _wrap(
          MealCatalogImportPage(
            api: api,
            jeOnline: () => true,
            jidlaVTelefonu: () async =>
                (vsechna: <String>[], bezServeru: <String>[]),
            poImportu: () async {},
            pocatecniDokument: _obalka(['Snickers']),
          ),
        ),
      );
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_nahled_ai_pruh')), findsNothing);
      expect(find.byKey(const Key('t2c_varovani_0_zdroj_ai')), findsNothing);
      await tester.tap(find.byKey(const Key('t2c_importovat')));
      await _pumpPar(tester);
      expect(api.zdroje, ['import', 'import']);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('E. kde štítek JE a kde ⛔ NENÍ', () {
    testWidgets('katalog_stitek_jen_u_ai_polozky_2026_10_12', (tester) async {
      GetIt.instance.registerSingleton<ApiClient>(_prazdneApi());
      await tester.runAsync(() async {
        await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');
        await _vlozJidlo(db, nazev: 'Knedlík', zdroj: 'manual');
        await _vlozJidlo(db, nazev: 'Rohlík', zdroj: 'import');
      });
      await tester.pumpWidget(_wrap(const MealsCatalogPage()));
      await _pumpPar(tester, 6);

      expect(find.text('Snickers'), findsOneWidget);
      expect(find.byKey(const Key('u5_znacka_ai')), findsOneWidget,
          reason: 'dnes žádný štítek AI neexistoval',
      );
      expect(find.text('AI odhad'), findsOneWidget);
    });

    testWidgets('detail_ai_pruh_potvrdit_hodnoty_stitek_zmizi_2026_10_12',
        (tester) async {
      late int id;
      await tester.runAsync(() async {
        id = await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');
      });
      await tester.pumpWidget(_wrap(FoodDetailPage(mealId: id)));
      await _pockat(tester);
      await _pumpPar(tester);

      expect(find.byKey(const Key('u5_ai_pruh_detail')), findsOneWidget);
      expect(find.byKey(const Key('u5_znacka_ai')), findsOneWidget);
      expect(
        find.text('Makroživiny odhadnuté nebo nalezené pomocí AI'),
        findsOneWidget,
      );

      await tester.ensureVisible(find.byKey(const Key('u5_potvrdit_hodnoty')));
      await tester.tap(find.byKey(const Key('u5_potvrdit_hodnoty')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_potvrdit_dialog')), findsOneWidget);
      expect(
        find.textContaining('Zkontrolovali jste makroživiny podle obalu?'),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('u5_potvrdit_ano')));
      await _pockat(tester);
      await _pumpPar(tester);

      late MealsTableData? j;
      late List<SyncQueueRow> f;
      await tester.runAsync(() async {
        j = await db.mealDao.getById(id);
        f = await _fronta(db);
      });
      expect(j!.source, 'manual');
      expect(f.single.operation, SyncService.operacePotvrzeniAi);
      await _pockat(tester);
      await _pumpPar(tester);
      expect(find.byKey(const Key('u5_ai_pruh_detail')), findsNothing);
      expect(find.byKey(const Key('u5_znacka_ai')), findsNothing);
    });

    testWidgets('detail_bez_ai_pruhu_u_rucni_polozky_2026_10_12',
        (tester) async {
      late int id;
      await tester.runAsync(() async {
        id = await _vlozJidlo(db, nazev: 'Knedlík', zdroj: 'manual');
      });
      await tester.pumpWidget(_wrap(FoodDetailPage(mealId: id)));
      await _pockat(tester);
      await _pumpPar(tester);
      expect(find.text('Knedlík'), findsWidgets);
      expect(find.byKey(const Key('u5_ai_pruh_detail')), findsNothing);
      expect(find.byKey(const Key('u5_znacka_ai')), findsNothing);
    });

    testWidgets('rychle_pridani_ai_jidlo_bez_stitku_2026_10_12',
        (tester) async {
      GetIt.instance.registerSingleton<SyncService>(createMockSyncService());
      GetIt.instance
          .registerSingleton<MealRepository>(MealRepositoryImpl(db: db));
      GetIt.instance.registerSingleton<MealEventRepository>(
        MealEventRepositoryImpl(db: db),
      );
      GetIt.instance.registerSingleton<AccountScope>(AccountScope());
      await tester.runAsync(() async {
        await _vlozJidlo(db, nazev: 'Snickers', zdroj: 'ai');
      });
      await tester.pumpWidget(_wrap(const QuickAddPage()));
      await _pockat(tester);
      await _pumpPar(tester, 6);

      expect(find.textContaining('Snickers'), findsWidgets,
          reason: 'jídlo je ve výběru vidět',
      );
      expect(find.byKey(const Key('u5_znacka_ai')), findsNothing,
          reason: '⛔ rozhodnutí majitele 1: žádný štítek u výběru pro dávku',
      );
      expect(find.text('AI odhad'), findsNothing);
    });

    test('vyber_pro_davku_nema_stitek_ai_staticky_2026_10_12', () {
      final soubory = <String>[
        for (final f in Directory('lib/presentation/pages/quick_add')
            .listSync()
            .whereType<File>())
          if (f.path.endsWith('.dart')) f.path,
        'lib/presentation/widgets/meal_insight_card.dart',
        'lib/presentation/pages/meal_detail/meal_detail_page.dart',
        'lib/presentation/pages/food/food_search_page.dart',
      ];
      expect(soubory.length, greaterThan(3));
      for (final cesta in soubory) {
        final zdroj = File(cesta).readAsStringSync();
        for (final zakazane in const [
          'ZAiZnacka',
          'u5AiBadge',
          'u5_znacka_ai',
          'jeZdrojAi',
          'puvod_ai_jidla',
        ]) {
          expect(
            zdroj.contains(zakazane),
            isFalse,
            reason: '$cesta obsahuje $zakazane — ⛔ štítek AI u výběru '
                'pro dávku (rozhodnutí majitele 11. 10. 2026)',
          );
        }
      }
    });
  });
}
