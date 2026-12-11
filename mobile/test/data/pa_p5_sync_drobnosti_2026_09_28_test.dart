/// ════════════════════════════════════════════════════════════════════════
/// PA-P5 (2026-09-28) — drobnosti synchronizace z auditu.
///
///   * V4O-3 (revize V4, nález 18): smazaná léčba hypa BEZ serverId visela
///     ve frontě navždy (v `_pushRescueEvents` pro ni nebyla větev).
///     ⭐ Modelová situace: zapíšeš 15 g hroznového cukru, hned to smažeš
///     (překlep), telefon byl offline ⇒ dnes řádek čeká navždy a sync léčby
///     je trvale „neúplný".
///   * (stejná třída) `pending_update` BEZ serverId — léčba jen v telefonu.
///   * V5-8 (= V2b-7): „nevím" u sacharidů položky katalogu se posílá jako
///     výslovné `"carbs_grams": null`; starý server ho ignoruje ⇒ úprava se
///     ⛔ nepotvrdí potichu.
///   * V5-7 (= V2b-6): `meals.category_id` v telefonu = vždy LOKÁLNÍ id;
///     pull překládá serverové id, PUT posílá serverové id jen jednoznačně.
///
/// „Dnes" = stav před PA-P5 (co by test na starém kódu udělal).
///
///     cd mobile && flutter test test/data/pa_p5_sync_drobnosti_2026_09_28_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import '../helpers/mock_user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockConnectivity extends Mock implements ConnectivityService {}

class _FakeRequestOptions extends Fake implements RequestOptions {}

final DateTime _kCas = DateTime.utc(2026, 9, 28, 3, 10);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  setUpAll(() {
    registerFallbackValue(_FakeRequestOptions());
  });

  late AppDatabase db;
  late _MockDio dio;
  late SyncService sync;

  /// Co server vrátí na `GET /rescue/list` (seznam, nebo cokoli jiného).
  late Object? rescueList;
  late int rescueListVolani;

  /// Katalog jídel na serveru pro `GET /meals/`.
  late List<Map<String, dynamic>> serverJidla;
  late List<String> delety;
  late List<Map<String, dynamic>> posty;
  late List<Map<String, dynamic>> puty;

  Response<dynamic> odpoved(String path, int kod, [Object? data]) =>
      Response<dynamic>(
        statusCode: kod,
        requestOptions: RequestOptions(path: path),
        data: data,
      );

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    dio = _MockDio();
    rescueList = <dynamic>[];
    rescueListVolani = 0;
    serverJidla = <Map<String, dynamic>>[];
    delety = <String>[];
    posty = <Map<String, dynamic>>[];
    puty = <Map<String, dynamic>>[];

    when(
      () => dio.get(any(), queryParameters: any(named: 'queryParameters')),
    ).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      if (path == '/api/v1/rescue/list') {
        rescueListVolani++;
        return odpoved(path, 200, rescueList);
      }
      if (path == ApiConstants.mealsPath) {
        return odpoved(path, 200, <String, dynamic>{
          'items': serverJidla,
          'total': serverJidla.length,
        });
      }
      return odpoved(path, 200, <dynamic>[]);
    });
    // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
    // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
    when(() => dio.delete(any(), options: any(named: 'options'))).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      delety.add(path);
      return odpoved(path, 204);
    });
    when(() => dio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      posty.add(
        Map<String, dynamic>.from(
          inv.namedArguments[#data] as Map<dynamic, dynamic>,
        ),
      );
      return odpoved(path, 200, <String, dynamic>{'id': 321});
    });
    when(() => dio.put(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      final body = Map<String, dynamic>.from(
        inv.namedArguments[#data] as Map<dynamic, dynamic>,
      );
      puty.add(body);
      final id = int.parse(path.split('/').where((c) => c.isNotEmpty).last);
      // Nový server (1.31.0+): uloží, co přišlo, a vrátí celou položku.
      return odpoved(path, 200, <String, dynamic>{...body, 'id': id});
    });

    final connectivity = _MockConnectivity();
    when(() => connectivity.isOnline).thenReturn(true);
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());
    sync = SyncService(
      dio: dio,
      db: db,
      connectivity: connectivity,
      settings: createMockUserSettingsService(),
      glucoseDao: GlucoseReadingDao(db),
      insulinDao: InsulinDoseDao(db),
    );
  });

  tearDown(() async {
    sync.dispose();
    await db.close();
  });

  // ─── pomocníci ─────────────────────────────────────────────────────────

  Future<RescueEventRow> vlozZachranu({
    required String stav,
    int? serverId,
  }) async {
    final id = await db.rescueEventDao.insertRescue(
      RescueEventsTableCompanion.insert(
        serverId: Value(serverId),
        userId: 1,
        timestamp: _kCas,
        unitType: const Value('tableta'),
        amount: const Value(3.0),
        carbsGrams: const Value(15.0),
        carbsSource: const Value('declared'),
        syncStatus: Value(stav),
        createdAtLocal: _kCas,
        updatedAtLocal: _kCas,
      ),
    );
    return (await db.rescueEventDao.findByLocalId(id))!;
  }

  Future<int> vlozKategorii(int serverId, String nazev) {
    final now = DateTime.now();
    return db.mealCategoryDao.insertCategory(
      MealCategoriesTableCompanion.insert(
        serverId: Value(serverId),
        name: nazev,
        nameNormalized: nazev.toLowerCase(),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  }

  Future<int> vlozJidlo({
    required int serverId,
    int? kategorie,
    double? sacharidy = 20.0,
  }) {
    final now = DateTime.now();
    return db.mealDao.insertMeal(
      MealsTableCompanion.insert(
        serverId: Value(serverId),
        name: 'Rohlík',
        categoryId: Value(kategorie),
        defaultPortionUnit: const Value('ks'),
        carbsGrams: Value(sacharidy),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  }

  Map<String, dynamic> serveroveJidlo(int id, int? kategorie) =>
      <String, dynamic>{
        'id': id,
        'name': 'Rohlík',
        'is_active': true,
        'default_portion_value': 1.0,
        'default_portion_unit': 'ks',
        'carbs_grams': 20.0,
        'is_favorite': false,
        'category_id': kategorie,
      };

  // ═══════════════════════════════════════════════════════════════════
  group('V4O-3 — smazaná léčba hypa bez serverId', () {
    test(
        '⭐ server záznam nezná ⇒ řádek z telefonu pryč, ⛔ žádný DELETE '
        '(dnes visí ve frontě navždy)', () async {
      final ev = await vlozZachranu(stav: 'deleted');

      await sync.pushRescueEventsForTest();

      // Dnes: žádná větev ⇒ řádek zůstane `deleted` a getPending ho vrací.
      expect(await db.rescueEventDao.findByLocalId(ev.localId), isNull);
      expect(await db.rescueEventDao.getPending(), isEmpty);
      expect(delety, isEmpty);
      expect(rescueListVolani, 1, reason: 'nejdřív se zeptat serveru');
    });

    test(
        '⭐ server záznam ZNÁ (ztracená odpověď na POST) ⇒ DELETE podle klíče, '
        'pak pryč z telefonu', () async {
      final ev = await vlozZachranu(stav: 'deleted');
      rescueList = <dynamic>[
        <String, dynamic>{'id': 76, 'idempotency_key': 'rescue:1:999:1'},
        <String, dynamic>{
          'id': 77,
          'idempotency_key': SyncService.klicZachrany(ev),
        },
      ];

      await sync.pushRescueEventsForTest();

      // Dnes: nic neodejde ⇒ na serveru (a na webu) zůstane smazaná léčba.
      expect(delety, <String>['/api/v1/rescue/77']);
      expect(await db.rescueEventDao.findByLocalId(ev.localId), isNull);
    });

    test(
        '⛔ neznámá odpověď seznamu (přihlašovací stránka Wi-Fi) ⇒ nic se '
        'nemaže, řádek čeká na další sync', () async {
      final ev = await vlozZachranu(stav: 'deleted');
      rescueList = '<html>Přihlaste se do Wi-Fi</html>';

      await sync.pushRescueEventsForTest();

      final r = await db.rescueEventDao.findByLocalId(ev.localId);
      expect(r, isNotNull);
      expect(r!.syncStatus, 'deleted');
      expect(delety, isEmpty);
    });

    test('regrese: smazaná SE serverId dál rovnou DELETE bez dotazu na seznam',
        () async {
      final ev = await vlozZachranu(stav: 'deleted', serverId: 55);

      await sync.pushRescueEventsForTest();

      expect(delety, <String>['/api/v1/rescue/55']);
      expect(rescueListVolani, 0);
      expect(await db.rescueEventDao.findByLocalId(ev.localId), isNull);
    });

    test(
        '⭐ `pending_update` BEZ serverId ⇒ odejde jako založení s klíčem '
        '(dnes zůstane jen v telefonu navždy)', () async {
      final ev = await vlozZachranu(stav: 'pending_update');

      await sync.pushRescueEventsForTest();

      expect(posty, hasLength(1));
      expect(posty.single['idempotency_key'], SyncService.klicZachrany(ev));
      final r = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      expect(r.serverId, 321);
      expect(r.syncStatus, 'synced');
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('V5-8 — „nevím" u sacharidů položky katalogu', () {
    test('⭐ payload: „nevím" = výslovné null, 0 g = 0, číslo = číslo', () async {
      final id = await vlozJidlo(serverId: 5, sacharidy: null);
      final m = (await db.mealDao.getById(id))!;

      final nevim = SyncService.upravaJidlaKataloguPayload(m);
      // Dnes: pole vynechané ⇒ server „beze změny" ⇒ zůstane staré číslo.
      expect(nevim.containsKey('carbs_grams'), isTrue);
      expect(nevim['carbs_grams'], isNull);
      expect(
        SyncService.upravaJidlaKataloguPayload(
          m.copyWith(carbsGrams: const Value(0.0)),
        )['carbs_grams'],
        0.0,
      );
      expect(
        SyncService.upravaJidlaKataloguPayload(
          m.copyWith(carbsGrams: const Value(20.0)),
        )['carbs_grams'],
        20.0,
      );
    });

    test('⭐ starý server null ignoruje (vrátí 20 g) ⇒ neodesláno, ne potvrzeno',
        () async {
      final id = await vlozJidlo(serverId: 5, sacharidy: null);
      final m = (await db.mealDao.getById(id))!;
      final odeslano = SyncService.upravaJidlaKataloguPayload(m);

      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: m,
          odeslano: odeslano,
          odpovedServeru: serveroveJidlo(5, null),
        ),
        <String>['carbs_grams'],
      );
      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: m,
          odeslano: odeslano,
          odpovedServeru: <String, dynamic>{
            ...serveroveJidlo(5, null),
            'carbs_grams': null,
          },
        ),
        isEmpty,
        reason: 'nový server null uložil ⇒ potvrdit',
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('V5-7 — kategorie jídla = vždy lokální id', () {
    test(
        '⭐ pull přeloží serverové category_id na lokální id kategorie '
        '(dnes uloží serverové 7 ⇒ UI ukáže jinou kategorii)', () async {
      await vlozKategorii(12, 'Ovoce'); // lokální 1
      final pecivo = await vlozKategorii(7, 'Pečivo'); // lokální 2
      serverJidla = <Map<String, dynamic>>[serveroveJidlo(5, 7)];

      await sync.pullMealsCatalogForTest();

      final m = (await db.mealDao.findByServerId(5))!;
      expect(m.categoryId, pecivo);
      expect(m.categoryId, isNot(7));
    });

    test(
        '⭐ uložená STARÁ serverová hodnota se opraví dalším pullem podle '
        'serveru (převod bez odhadu)', () async {
      await vlozKategorii(12, 'Ovoce'); // lokální 1
      final pecivo = await vlozKategorii(7, 'Pečivo'); // lokální 2
      final id = await vlozJidlo(serverId: 5, kategorie: 7); // starý pull
      serverJidla = <Map<String, dynamic>>[serveroveJidlo(5, 7)];

      await sync.pullMealsCatalogForTest();

      expect((await db.mealDao.getById(id))!.categoryId, pecivo);
    });

    test('kategorie, kterou telefon nezná ⇒ nové jídlo bez kategorie '
        '(⛔ ne cizí číslo)', () async {
      serverJidla = <Map<String, dynamic>>[serveroveJidlo(5, 99)];

      await sync.pullMealsCatalogForTest();

      expect((await db.mealDao.findByServerId(5))!.categoryId, isNull);
    });

    test('⭐ PUT úpravy pošle SERVEROVÉ id kategorie (dnes kategorii vůbec '
        'neposílá)', () async {
      final ovoce = await vlozKategorii(12, 'Ovoce'); // lokální 1
      final id = await vlozJidlo(serverId: 5, kategorie: ovoce);
      await SyncService.zaraditUpravuJidlaKatalogu(db, id);

      await sync.pushUpravyJidelKataloguForTest();

      expect(puty.single['category_id'], 12);
      expect(await db.syncQueueDao.getAllQueued(), isEmpty);
    });

    test(
        '⛔ nejednoznačná stará hodnota (lokální 2 = „Pečivo", serverová 2 = '
        'jiná kategorie) ⇒ kategorie se NEPOŠLE', () async {
      await vlozKategorii(2, 'Ovoce'); // lokální 1, serverová 2
      final pecivo = await vlozKategorii(7, 'Pečivo'); // lokální 2
      expect(pecivo, 2);
      final id = await vlozJidlo(serverId: 5, kategorie: 2);
      await SyncService.zaraditUpravuJidlaKatalogu(db, id);

      await sync.pushUpravyJidelKataloguForTest();

      expect(puty.single.containsKey('category_id'), isFalse);
    });
  });
}
