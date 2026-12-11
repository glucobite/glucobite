/// ════════════════════════════════════════════════════════════════════════
/// V2b-M1 (audit 2026-09-25) — úpravy a mazání jídel a katalogu, ruční
/// přiřazení dávky offline, neoznačená dvojice z pera v historii.
///
/// Rozhodnutí majitele:
///   * Q11 + i) (FOOD04, MU01): úpravy a mazání jídel i katalogu se odešlou
///     spolehlivě, i později; server nepřepíše úpravu, která ještě neodešla.
///     Staré položky katalogu: JEDNOU porovnat telefon × server a při
///     rozdílu se zeptat.
///     ⭐ Modelová situace 1: knedlík (1 ks) 20 → 30 g ⇒ 1 knedlík
///        dnes 2 U, po opravě 3 U (ICR 10).
///     ⭐ Modelová situace 2: offline oběd 1 → 2 porce ⇒ historie „na
///        1 porci 6 U" dnes 6 U, po opravě 3 U; smazání jídlo nevzkřísí.
///   * Q4 A (M30): ruční přiřazení dávky k jídlu bez signálu do fronty;
///     odešle se, až mají obě serverové id; ⛔ žádná nepravdivá hláška.
///   * O29 → a (+ c, PŘEDAT V2a-1): neoznačenou dvojici z pera historie
///     zvýrazňuje TRVALE, dokud se jeden záznam neoznačí.
///
/// Fake server níž: `PUT /meal-events/{id}` a `PUT /meals/{id}` přepíšou
/// jen poslaná pole, `PATCH /insulin/doses/{id}/link` uloží vazbu.
///
///     cd mobile && flutter test test/data/jidla_upravy_offline_2026_09_2x_test.dart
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

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food_detail/food_detail_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart'
    show
        MealsCatalogPage,
        chybaDialoguKatalogu,
        hodnotyDialoguKatalogu,
        ulozitUpravuZKatalogu;
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';
import 'package:mobile/presentation/widgets/katalog_rozdil_dialog.dart';

import '../helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class FakeRequestOptions extends Fake implements RequestOptions {}

/// ICR z modelové situace Q11 (10 g sacharidů na 1 U).
const double kIcr = 10.0;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late InsulinDoseDao dao;
  late MockDio mockDio;
  late SyncService sync;

  /// Server: záznamy jídel (id → data), katalog (id → data), vazby dávek.
  late Map<int, Map<String, dynamic>> serverZaznamy;
  late Map<int, Map<String, dynamic>> serverJidla;
  late Map<int, int?> serverVazby;

  late List<({String cesta, Map<String, dynamic> telo})> puty;
  late List<({String cesta, Map<String, dynamic> telo})> patche;
  late List<Map<String, dynamic>> postyZaznamu;
  late List<String> delety;
  var dalsiId = 900;

  Future<void> Function()? behemPostu;
  Future<void> Function()? behemPutu;
  int? putChyba;
  int? patchChyba;

  Response<dynamic> odpoved(String path, int kod, [Object? data]) =>
      Response<dynamic>(
        statusCode: kod,
        requestOptions: RequestOptions(path: path),
        data: data,
      );

  DioException chyba(String path, int kod) => DioException(
        requestOptions: RequestOptions(path: path),
        response: odpoved(path, kod),
        type: DioExceptionType.badResponse,
      );

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    dao = InsulinDoseDao(db);
    mockDio = MockDio();
    final connectivity = MockConnectivityService();
    when(() => connectivity.isOnline).thenReturn(true);
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());

    serverZaznamy = <int, Map<String, dynamic>>{};
    serverJidla = <int, Map<String, dynamic>>{};
    serverVazby = <int, int?>{};
    puty = [];
    patche = [];
    postyZaznamu = [];
    delety = [];
    dalsiId = 900;
    behemPostu = null;
    behemPutu = null;
    putChyba = null;
    patchChyba = null;

    // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
    // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
    when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      final body = Map<String, dynamic>.from(
        inv.namedArguments[#data] as Map<dynamic, dynamic>,
      );
      final hook = behemPostu;
      behemPostu = null;
      if (hook != null) await hook();
      if (path == ApiConstants.mealEventsPath) {
        postyZaznamu.add(body);
        final id = dalsiId++;
        serverZaznamy[id] = <String, dynamic>{...body, 'id': id};
        return odpoved(path, 201, <String, dynamic>{'id': id});
      }
      return odpoved(path, 201, <String, dynamic>{});
    });

    when(() => mockDio.put(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      final body = Map<String, dynamic>.from(
        inv.namedArguments[#data] as Map<dynamic, dynamic>,
      );
      puty.add((cesta: path, telo: body));
      final hook = behemPutu;
      behemPutu = null;
      if (hook != null) await hook();
      final kod = putChyba;
      if (kod != null) throw chyba(path, kod);
      final id = int.parse(path.split('/').where((c) => c.isNotEmpty).last);
      if (path.startsWith(ApiConstants.mealEventsPath)) {
        serverZaznamy[id]?.addAll(body);
      } else if (path.startsWith(ApiConstants.mealsPath)) {
        serverJidla[id]?.addAll(body);
      }
      return odpoved(path, 200, <String, dynamic>{'id': id});
    });

    when(() => mockDio.patch(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      final body = Map<String, dynamic>.from(
        inv.namedArguments[#data] as Map<dynamic, dynamic>,
      );
      patche.add((cesta: path, telo: body));
      final kod = patchChyba;
      if (kod != null) throw chyba(path, kod);
      final casti = path.split('/').where((c) => c.isNotEmpty).toList();
      final id = int.parse(casti[casti.length - 2]);
      serverVazby[id] = body['meal_event_id'] as int?;
      return odpoved(path, 200, <String, dynamic>{
        'dose_id': id,
        'meal_event_id': body['meal_event_id'],
      },);
    });

    Future<Response<dynamic>> fakeGet(Invocation inv) async {
      final path = inv.positionalArguments.first as String;
      if (path == ApiConstants.mealsPath) {
        final items = serverJidla.values.toList();
        return odpoved(path, 200, <String, dynamic>{
          'items': items,
          'total': items.length,
        },);
      }
      return odpoved(path, 200, <dynamic>[]);
    }

    when(() => mockDio.get(any())).thenAnswer(fakeGet);
    when(
      () => mockDio.get(any(), queryParameters: any(named: 'queryParameters')),
    ).thenAnswer(fakeGet);

    when(() => mockDio.delete(any(), options: any(named: 'options'))).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      delety.add(path);
      return odpoved(path, 204);
    });

    sync = SyncService(
      dio: mockDio,
      db: db,
      connectivity: connectivity,
      settings: createMockUserSettingsService(),
      glucoseDao: GlucoseReadingDao(db),
      insulinDao: dao,
    );
  });

  tearDown(() async {
    sync.dispose();
    await db.close();
  });

  // ─── pomocníci ─────────────────────────────────────────────────────────

  Future<MealEventRow> vlozZaznam({
    required String uuid,
    int? serverId,
    double porce = 1.0,
    String stav = 'synced',
    bool smazano = false,
    DateTime? cas,
  }) async {
    final now = DateTime.now();
    await db.mealEventDao.insertEvent(
      MealEventsTableCompanion.insert(
        localUuid: uuid,
        serverId: Value(serverId),
        userId: 1,
        mealId: 0,
        mealNameSnapshot: 'Oběd',
        portionValue: porce,
        portionUnit: 'porce',
        eventTime: cas ?? now.subtract(const Duration(hours: 1)),
        isDeleted: Value(smazano),
        syncStatus: Value(stav),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
    return (await db.mealEventDao.getByLocalUuid(uuid))!;
  }

  Map<String, dynamic> serverovyZaznam(
    int id,
    String klic,
    double porce,
    DateTime cas,
  ) =>
      <String, dynamic>{
        'id': id,
        'user_id': 1,
        'meal_id': 0,
        'meal_name_snapshot': 'Oběd',
        'idempotency_key': klic,
        'portion_value': porce,
        'portion_unit': 'porce',
        'timestamp': cas.toUtc().toIso8601String(),
        'is_deleted': false,
      };

  Future<int> vlozJidloKatalogu({
    required String nazev,
    int? serverId,
    double? sacharidy,
  }) {
    final now = DateTime.now();
    return db.mealDao.insertMeal(
      MealsTableCompanion.insert(
        serverId: Value(serverId),
        name: nazev,
        defaultPortionUnit: const Value('ks'),
        carbsGrams: Value(sacharidy),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  }

  Map<String, dynamic> serveroveJidlo(
    int id,
    String nazev,
    double? sacharidy, {
    bool aktivni = true,
  }) =>
      <String, dynamic>{
        'id': id,
        'name': nazev,
        'is_active': aktivni,
        'default_portion_value': 1.0,
        'default_portion_unit': 'ks',
        'carbs_grams': sacharidy,
        'is_favorite': false,
      };

  Future<InsulinDoseRow> vlozDavku({
    required String klic,
    double u = 6.0,
    int? serverId,
    DateTime? ts,
    String? pero,
    int? mealEventId,
  }) async {
    final now = DateTime.now();
    await dao.insertDose(
      InsulinDosesTableCompanion.insert(
        localUuid: 'uuid-$klic',
        serverId: Value(serverId),
        userId: 1,
        amount: u,
        insulinType: 'rapid',
        insulinName: 'NovoRapid',
        timestamp: ts ?? now.subtract(const Duration(minutes: 50)),
        source: pero == null ? 'manual' : 'nfc',
        penSerial: Value(pero),
        idempotencyKey: klic,
        mealEventId: Value(mealEventId),
        syncStatus: const Value('synced'),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
    return (await dao.findByIdempotencyKey(klic))!;
  }

  Map<String, dynamic> serverovaDavka(
    int id,
    String klic,
    DateTime ts, {
    int? mealEventId,
  }) =>
      <String, dynamic>{
        'id': id,
        'user_id': 1,
        'amount': 6.0,
        'insulin_type': 'rapid',
        'insulin_name': 'NovoRapid',
        'timestamp': ts.toUtc().toIso8601String(),
        'source': 'manual',
        'idempotency_key': klic,
        'is_prime': false,
        'is_deleted': false,
        'meal_event_id': mealEventId,
      };

  Future<List<SyncQueueRow>> fronta(String typ) async =>
      (await db.syncQueueDao.getAllQueued())
          .where((q) => q.entityType == typ)
          .toList();

  // ═══════════════════════════════════════════════════════════════════
  group('A. FOOD04 / Q11 — úpravy a mazání záznamů jídel', () {
    test(
        '⭐ offline oběd 1 → 2 porce ⇒ pull s 1 porcí nepřepíše; po připojení '
        'PUT ⇒ server 2 porce ⇒ historie „na 1 porci 3 U" (dnes 6 U)',
        () async {
      final obed = await vlozZaznam(uuid: 'me-obed', serverId: 88);
      serverZaznamy[88] =
          serverovyZaznam(88, 'me-obed', 1.0, obed.eventTime);

      // 1) Úprava bez signálu — nic se neposílá.
      await ulozitUpravuJidla(
        db: db,
        meal: obed,
        porce: 2.0,
        cas: obed.eventTime,
      );
      expect(puty, isEmpty);
      var radek = (await db.mealEventDao.getByLocalUuid('me-obed'))!;
      expect(radek.syncStatus, SyncService.stavCekaUpravaJidla);
      expect(await fronta('meal_event'), hasLength(1));

      // 2) Pull (change feed) mezitím vrátí serverovou 1 porci.
      await sync.upsertMealEventFromServerForTest(
        serverovyZaznam(88, 'me-obed', 1.0, obed.eventTime),
      );
      radek = (await db.mealEventDao.getByLocalUuid('me-obed'))!;
      expect(radek.portionValue, 2.0, reason: 'dnes server-wins vrátil 1');

      // 3) Signál je zpět ⇒ sync pošle úpravu.
      await sync.pushMealEventsForTest();
      expect(puty.single.cesta, '${ApiConstants.mealEventsPath}88');
      expect(puty.single.telo['portion_value'], 2.0);
      expect(serverZaznamy[88]!['portion_value'], 2.0);
      radek = (await db.mealEventDao.getByLocalUuid('me-obed'))!;
      expect(radek.syncStatus, 'synced');
      expect(await fronta('meal_event'), isEmpty);

      // ⭐ Modelová situace 2: na oběd 6 U; server (V2b-A2) přestaví
      // historii z 2 porcí ⇒ na 1 porci 3 U, ne 6 U.
      final porceNaServeru =
          (serverZaznamy[88]!['portion_value'] as num).toDouble();
      expect(6.0 / porceNaServeru, 3.0);
    });

    test(
        '⭐ smazání nevzkřísí jídlo: založení doletělo, odpověď ne ⇒ pull '
        'ho podle klíče naváže a smazání odejde (dnes nový živý řádek)',
        () async {
      final cas = DateTime.now().subtract(const Duration(hours: 2));
      // Stav po M29: tombstone bez serverId („hotovo" jen zrušilo frontu).
      await vlozZaznam(
        uuid: 'me-lost',
        smazano: true,
        stav: 'synced',
        cas: cas,
      );

      await sync.upsertMealEventFromServerForTest(
        serverovyZaznam(77, 'me-lost', 1.0, cas),
      );

      final vse = await db.select(db.mealEventsTable).get();
      expect(vse, hasLength(1), reason: 'dnes se vložil DRUHÝ (živý) řádek');
      expect(vse.single.isDeleted, isTrue);
      expect(vse.single.serverId, 77);
      expect(vse.single.syncStatus, 'deleted');

      await sync.pushDeletedMealEventsForTest();
      expect(delety, <String>['${ApiConstants.mealEventsPath}77']);
    });

    test(
        'úprava BĚHEM letu založení (POST) se neztratí ⇒ další sync pošle '
        'PUT s 2 porcemi (dnes markSynced ⇒ server navždy 1 porce)',
        () async {
      await vlozZaznam(uuid: 'me-novy', stav: 'pending');
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'me-novy',
        operation: 'create',
      );
      behemPostu = () async {
        final r = (await db.mealEventDao.getByLocalUuid('me-novy'))!;
        await ulozitUpravuJidla(db: db, meal: r, porce: 2.0, cas: r.eventTime);
      };

      await sync.pushMealEventsForTest();
      expect(postyZaznamu.single['portion_value'], 1.0);
      var radek = (await db.mealEventDao.getByLocalUuid('me-novy'))!;
      expect(radek.serverId, 900);
      expect(radek.syncStatus, SyncService.stavCekaUpravaJidla);

      await sync.pushMealEventsForTest();
      expect(puty.single.cesta, '${ApiConstants.mealEventsPath}900');
      expect(serverZaznamy[900]!['portion_value'], 2.0);
      radek = (await db.mealEventDao.getByLocalUuid('me-novy'))!;
      expect(radek.syncStatus, 'synced');
    });

    test('úprava během letu PUT ⇒ nepotvrdí se, odejde nová verze', () async {
      final obed = await vlozZaznam(uuid: 'me-let', serverId: 89);
      serverZaznamy[89] = serverovyZaznam(89, 'me-let', 1.0, obed.eventTime);
      await ulozitUpravuJidla(
        db: db,
        meal: obed,
        porce: 2.0,
        cas: obed.eventTime,
      );
      behemPutu = () async {
        final r = (await db.mealEventDao.getByLocalUuid('me-let'))!;
        await ulozitUpravuJidla(db: db, meal: r, porce: 3.0, cas: r.eventTime);
      };

      await sync.pushMealEventsForTest();
      var radek = (await db.mealEventDao.getByLocalUuid('me-let'))!;
      expect(radek.portionValue, 3.0);
      expect(radek.syncStatus, SyncService.stavCekaUpravaJidla);

      await sync.pushMealEventsForTest();
      expect(puty.last.telo['portion_value'], 3.0);
      expect(serverZaznamy[89]!['portion_value'], 3.0);
      radek = (await db.mealEventDao.getByLocalUuid('me-let'))!;
      expect(radek.syncStatus, 'synced');
    });

    test(
        'trvalé odmítnutí (422) ⇒ neopakuje se, ale ⛔ nezmizí: telefon '
        'si úpravu nechá a pull ji nepřepíše', () async {
      final obed = await vlozZaznam(uuid: 'me-422', serverId: 90);
      await ulozitUpravuJidla(
        db: db,
        meal: obed,
        porce: 2.0,
        cas: obed.eventTime,
      );
      putChyba = 422;
      await sync.pushMealEventsForTest();
      expect(await db.syncQueueDao.countDead(), 1);

      await sync.upsertMealEventFromServerForTest(
        serverovyZaznam(90, 'me-422', 1.0, obed.eventTime),
      );
      final radek = (await db.mealEventDao.getByLocalUuid('me-422'))!;
      expect(radek.portionValue, 2.0);

      putChyba = null;
      await sync.pushMealEventsForTest();
      expect(puty, hasLength(1), reason: 'dead-letter se neopakuje');
    });

    test(
        'úprava ze STARŠÍ verze (pending + serverId, bez fronty) se '
        'dodatečně zařadí a odešle', () async {
      final obed = await vlozZaznam(
        uuid: 'me-stara',
        serverId: 91,
        porce: 2.0,
        stav: 'pending',
      );
      serverZaznamy[91] = serverovyZaznam(91, 'me-stara', 1.0, obed.eventTime);

      await sync.pushMealEventsForTest();

      expect(puty.single.cesta, '${ApiConstants.mealEventsPath}91');
      expect(serverZaznamy[91]!['portion_value'], 2.0);
    });

    test('záznam bez serverId: úprava jde se založením (žádný PUT)', () async {
      final novy = await vlozZaznam(uuid: 'me-bez', stav: 'pending');
      await ulozitUpravuJidla(db: db, meal: novy, porce: 2.0, cas: novy.eventTime);
      expect(await fronta('meal_event'), isEmpty,
          reason: 'založení zařadí samoléčba (H1), úprava nemá vlastní PUT',
      );

      await sync.pushMealEventsForTest();
      expect(puty, isEmpty);
      expect(postyZaznamu.single['portion_value'], 2.0);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('B. MU01 / Q11 — úpravy KATALOGU z trvalé fronty', () {
    test(
        '⭐ knedlík 20 → 30 g ⇒ pull 20 g nepřepíše; po sync na serveru 30 g '
        '⇒ 1 ks: 3 U (dnes 2 U)', () async {
      final knedlik =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 20);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);

      await ulozitJidloKatalogu(
        db: db,
        mealId: knedlik,
        zmeny: MealsTableCompanion(
          carbsGrams: const Value(30.0),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      expect(puty, isEmpty, reason: 'uložení nesahá na síť');

      // Pull mezitím vrátí serverových 20 g.
      await sync.pullMealsCatalogForTest();
      expect((await db.mealDao.getById(knedlik))!.carbsGrams, 30.0,
          reason: 'dnes pull vrátil 20 g',
      );
      expect(await SyncService.nacistRozdilyKatalogu(db), isEmpty,
          reason: 'neodeslaná úprava není „rozdíl k otázce"',
      );

      await sync.pushUpravyJidelKataloguForTest();
      expect(puty.single.cesta, '${ApiConstants.mealsPath}5');
      expect(puty.single.telo['carbs_grams'], 30.0);
      expect(await fronta(SyncService.frontaJidloKatalogu), isEmpty);

      await sync.pullMealsCatalogForTest();
      expect((await db.mealDao.getById(knedlik))!.carbsGrams, 30.0);

      // ⭐ Modelová situace 1 (ICR 10): 1 knedlík = 3 U, ne 2 U.
      final naServeru = (serverJidla[5]!['carbs_grams'] as num).toDouble();
      expect(naServeru / kIcr, 3.0);
    });

    test('položka bez serverId čeká na založení (žádný PUT)', () async {
      final nove = await vlozJidloKatalogu(nazev: 'Lívance', sacharidy: 40);
      await ulozitJidloKatalogu(
        db: db,
        mealId: nove,
        zmeny: const MealsTableCompanion(carbsGrams: Value(45.0)),
      );
      await sync.pushUpravyJidelKataloguForTest();
      expect(puty, isEmpty);
      expect(await fronta(SyncService.frontaJidloKatalogu), hasLength(1));
    });

    test('novější úprava nahradí starší; 422 ⇒ blokované, pull nepřepíše',
        () async {
      final id =
          await vlozJidloKatalogu(nazev: 'Buchta', serverId: 6, sacharidy: 30);
      serverJidla[6] = serveroveJidlo(6, 'Buchta', 30);
      await ulozitJidloKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(35.0)),
      );
      await ulozitJidloKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(3000.0)),
      );
      expect(await fronta(SyncService.frontaJidloKatalogu), hasLength(1));

      putChyba = 422;
      await sync.pushUpravyJidelKataloguForTest();
      expect(await db.syncQueueDao.countDead(), 1);
      await sync.pullMealsCatalogForTest();
      expect((await db.mealDao.getById(id))!.carbsGrams, 3000.0,
          reason: '⛔ nic nezmizí potichu (DK11)',
      );
    });

    // ⭐ V2b-Z2 (V2b-M1 Předat 1a): dialog úpravy v KATALOGU dřív volal jen
    // `updateMealById` ⇒ fronta prázdná, `PUT` nikdy neodešel a pull vrátil
    // serverových 20 g (modelová situace Q11/1: 1 knedlík 2 U místo 3 U).
    test(
        '⭐ V2b-Z2: úprava z DIALOGU KATALOGU (knedlík 20 → 30 g) jde do '
        'fronty ⇒ pull nepřepíše, odejde PUT 30 g ⇒ 1 ks: 3 U (dnes 2 U)',
        () async {
      final knedlik =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 20);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);

      await ulozitUpravuZKatalogu(
        db: db,
        mealId: knedlik,
        zmeny: MealsTableCompanion(
          carbsGrams: const Value(30.0),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      expect(await fronta(SyncService.frontaJidloKatalogu), hasLength(1),
          reason: 'dnes dialog katalogu úpravu do fronty nezařadil',
      );

      await sync.pullMealsCatalogForTest();
      expect((await db.mealDao.getById(knedlik))!.carbsGrams, 30.0,
          reason: 'dnes pull vrátil 20 g',
      );

      await sync.pushUpravyJidelKataloguForTest();
      expect(puty.single.cesta, '${ApiConstants.mealsPath}5');
      expect(puty.single.telo['carbs_grams'], 30.0);
      final naServeru = (serverJidla[5]!['carbs_grams'] as num).toDouble();
      expect(naServeru / kIcr, 3.0);
    });

    test(
        '⭐ V2b-Z2: dialog katalogu ukládá přes frontu, spustí sync a sám se '
        'ptá na rozdíly (statická kontrola zdrojáku)', () {
      final zdroj = File(
        'lib/presentation/pages/meals_catalog/meals_catalog_page.dart',
      ).readAsStringSync();
      expect(
        'ulozitUpravuZKatalogu('.allMatches(zdroj).length,
        greaterThanOrEqualTo(2),
        reason: 'definice + volání v dialogu úpravy',
      );
      expect(zdroj.contains('await mealDao.updateMealById('), isFalse,
          reason: 'dnes dialog ukládal jen lokálně (Q11)',
      );
      expect(zdroj.contains('getIt<SyncService>().sync()'), isTrue,
          reason: 'online má úprava odejít hned',
      );
      expect(zdroj.contains('zeptatSeNaRozdilyKatalogu(context)'), isTrue,
          reason: 'Q11 i): katalog se má zeptat sám (Předat 1b)',
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('C. Q11 i) — staré položky: jednou porovnat a zeptat se', () {
    test(
        '⭐ telefon 30 g × server 20 g (stará neodeslaná úprava) ⇒ pull '
        'nepřepíše a zeptá se; „platí telefon" ⇒ PUT 30 g', () async {
      final id =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 30);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);

      await sync.pullMealsCatalogForTest();

      expect((await db.mealDao.getById(id))!.carbsGrams, 30.0,
          reason: 'dnes server-wins potichu vrátil 20 g',
      );
      final rozdily = await SyncService.nacistRozdilyKatalogu(db);
      expect(rozdily, hasLength(1));
      expect(
        radkyRozdiluKatalogu(
          rozdily.single,
          lookupAppLocalizations(const Locale('cs')),
        ),
        <String>['Sacharidy: v telefonu 30 g, na serveru 20 g'],
      );
      await sync.pushUpravyJidelKataloguForTest();
      expect(puty, isEmpty, reason: 'nerozhodnuté se neposílá');

      await SyncService.vyresitRozdilKatalogu(
        db,
        rozdily.single,
        platiTelefon: true,
      );
      await sync.pushUpravyJidelKataloguForTest();
      expect(puty.single.telo['carbs_grams'], 30.0);
      expect(serverJidla[5]!['carbs_grams'], 30.0);
      expect(await SyncService.nacistRozdilyKatalogu(db), isEmpty);
    });

    test('„platí server" ⇒ do telefonu 20 g, nic se neposílá', () async {
      final id =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 30);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);
      await sync.pullMealsCatalogForTest();
      final rozdil = (await SyncService.nacistRozdilyKatalogu(db)).single;

      await SyncService.vyresitRozdilKatalogu(db, rozdil, platiTelefon: false);

      expect((await db.mealDao.getById(id))!.carbsGrams, 20.0);
      await sync.pushUpravyJidelKataloguForTest();
      expect(puty, isEmpty);
      expect(await SyncService.nacistRozdilyKatalogu(db), isEmpty);
    });

    test(
        'porovnává se JEN JEDNOU: pozdější změna na serveru se převezme bez '
        'otázky; čekající rozdíl zůstává a nese nejnovější serverovou hodnotu',
        () async {
      final a =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 30);
      final b =
          await vlozJidloKatalogu(nazev: 'Rohlík', serverId: 7, sacharidy: 25);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);
      serverJidla[7] = serveroveJidlo(7, 'Rohlík', 25);
      await sync.pullMealsCatalogForTest();

      // Později někdo změní obě položky na serveru.
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 22);
      serverJidla[7] = serveroveJidlo(7, 'Rohlík', 28);
      await sync.pullMealsCatalogForTest();

      expect((await db.mealDao.getById(b))!.carbsGrams, 28.0,
          reason: 'po jednorázovém porovnání platí zase server-wins',
      );
      expect((await db.mealDao.getById(a))!.carbsGrams, 30.0,
          reason: 'nerozhodnutý rozdíl server nepřepíše',
      );
      final rozdily = await SyncService.nacistRozdilyKatalogu(db);
      expect(rozdily.single.localMealId, a);
      expect(rozdily.single.server['carbs_grams'], 22.0);
    });

    test('shodné položky ⇒ žádná otázka; smazání na serveru projde vždy',
        () async {
      final shodne =
          await vlozJidloKatalogu(nazev: 'Rýže', serverId: 8, sacharidy: 40);
      final smazane =
          await vlozJidloKatalogu(nazev: 'Guláš', serverId: 9, sacharidy: 10);
      serverJidla[8] = serveroveJidlo(8, 'Rýže', 40);
      serverJidla[9] = serveroveJidlo(9, 'Guláš', 15, aktivni: false);

      await sync.pullMealsCatalogForTest();

      expect(await SyncService.nacistRozdilyKatalogu(db), isEmpty);
      expect((await db.mealDao.getById(shodne))!.isActive, isTrue);
      expect((await db.mealDao.getById(smazane))!.isActive, isFalse);
    });

    testWidgets('dialog ukáže telefon i server a vrátí volbu', (tester) async {
      const rozdil = RozdilKatalogu(
        queueId: 1,
        localMealId: 1,
        nazev: 'Knedlík',
        telefon: <String, Object?>{'carbs_grams': 30.0},
        server: <String, Object?>{'carbs_grams': 20.0},
      );
      VolbaRozdiluKatalogu? volba;
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () async {
                volba = await showDialog<VolbaRozdiluKatalogu>(
                  context: context,
                  builder: (_) => const KatalogRozdilDialog(rozdil: rozdil),
                );
              },
              child: const Text('otevřít'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('otevřít'));
      await tester.pumpAndSettle();

      expect(find.text('Knedlík — co platí?'), findsOneWidget);
      expect(
        find.text('Sacharidy: v telefonu 30 g, na serveru 20 g'),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key('katalog_rozdil_telefon')));
      await tester.pumpAndSettle();
      expect(volba, VolbaRozdiluKatalogu.telefon);
    });

    // ⭐ V2b-Z2 (V2b-M1 Předat 1b): dřív se na rozdíl ptal jen detail jídla
    // při otevření té položky — katalog `zeptatSeNaRozdilyKatalogu` nevolal,
    // dialog se tu neukázal a rozdíl jen svítil jako „blokovaná položka".
    testWidgets(
        '⭐ V2b-Z2: katalog se na čekající rozdíl (telefon 30 g × server '
        '20 g) zeptá sám při otevření', (tester) async {
      await tester.runAsync(() async {
        await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 30);
        serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);
        await sync.pullMealsCatalogForTest();
      });
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      addTearDown(GetIt.instance.reset);

      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: MealsCatalogPage(),
        ),
      );
      // ⚠️ NE pumpAndSettle (kurzor v hledání bliká donekonečna).
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }

      expect(find.byKey(const Key('katalog_rozdil_dialog')), findsOneWidget,
          reason: 'dnes se katalog na rozdíl nezeptal',
      );
      expect(
        find.text('Sacharidy: v telefonu 30 g, na serveru 20 g'),
        findsOneWidget,
      );

      // „Rozhodnu později" ⇒ nic se nemění, dialog zmizí.
      await tester.tap(find.text('Rozhodnu později'));
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      expect(find.byKey(const Key('katalog_rozdil_dialog')), findsNothing);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('D. M30 / Q4 A — ruční přiřazení dávky offline', () {
    test(
        '⭐ offline přiřazení ⇒ záměr ve frontě; po připojení odejde PATCH '
        'link s oběma serverovými id; hláška „odešle se" je pravdivá',
        () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 50));
      // Dávka odeslaná batchem (serverId 0 = zatím nenavázaná), oběd ještě
      // neodešel vůbec.
      final davka = await vlozDavku(klic: 'k-obed', serverId: 0, ts: ts);
      final obed = await vlozZaznam(uuid: 'me-obed', stav: 'pending');
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'me-obed',
        operation: 'create',
      );

      // 1) Bez signálu.
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: obed);
      expect(patche, isEmpty);
      final zamery = await dao.watchZameryVazby().first;
      expect(zamery['uuid-k-obed'], StavZameruVazby.cekaPrirazeni);
      expect(
        textZameruVazby(
          zamery['uuid-k-obed'],
          lookupAppLocalizations(const Locale('cs')),
        ),
        contains('čeká na odeslání'),
      );

      // 2) Dávka ještě nemá serverové id ⇒ nic se neposílá, záměr čeká.
      await sync.pushVazbyDavekForTest();
      expect(patche, isEmpty);

      // 3) Připojení: pull naváže id dávky (server ji mezitím sám spároval
      //    jinam — ⛔ nesmí přepsat záměr), push založí oběd.
      await sync.upsertInsulinFromServerForTest(
        serverovaDavka(501, 'k-obed', ts, mealEventId: 10),
      );
      expect((await dao.findByIdempotencyKey('k-obed'))!.mealEventId, isNull,
          reason: 'pull nepřepíše nevyřízený záměr',
      );
      await sync.pushMealEventsForTest();
      final obedSid =
          (await db.mealEventDao.getByLocalUuid('me-obed'))!.serverId;
      expect(obedSid, 900);

      await sync.pushVazbyDavekForTest();

      expect(
        patche.single.cesta,
        '${ApiConstants.insulinDosesPath}501/link',
      );
      expect(patche.single.telo['meal_event_id'], 900);
      expect(serverVazby[501], 900);
      expect((await dao.findByIdempotencyKey('k-obed'))!.mealEventId, 900);
      expect(await dao.getZameryVazby(), isEmpty);

      // Hláška slibuje odeslání při synchronizaci — a to se stalo.
      final hlaska = textPoRucniVazbe(
        nazevJidla: 'Oběd',
        puvodniJidlo: null,
        l10n: lookupAppLocalizations(const Locale('cs')),
      );
      expect(hlaska, contains('odešle při synchronizaci'));
    });

    test('přepárování offline: pull starou vazbu (10) nevrátí; odejde 20',
        () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 50));
      final davka =
          await vlozDavku(klic: 'k-b', serverId: 502, ts: ts, mealEventId: 10);
      final jidloB = await vlozZaznam(uuid: 'me-b', serverId: 20);

      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidloB);
      expect((await dao.findByIdempotencyKey('k-b'))!.mealEventId, 20);

      await sync.upsertInsulinFromServerForTest(
        serverovaDavka(502, 'k-b', ts, mealEventId: 10),
      );
      expect((await dao.findByIdempotencyKey('k-b'))!.mealEventId, 20);

      await sync.pushVazbyDavekForTest();
      expect(serverVazby[502], 20);
    });

    test('novější záměr nahradí starší (platí poslední volba)', () async {
      final davka = await vlozDavku(klic: 'k-2x', serverId: 503);
      final a = await vlozZaznam(uuid: 'me-a', serverId: 30);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: a);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: null);

      final zamery = await dao.getZameryVazby();
      expect(zamery, hasLength(1));
      expect(zamery.single.operation, InsulinDoseDao.zamerOdparovat);

      await sync.pushVazbyDavekForTest();
      expect(patche.single.telo['meal_event_id'], isNull);
      expect(serverVazby.containsKey(503), isTrue);
    });

    test(
        'server vazbu trvale odmítne (404) ⇒ neopakuje se, v historii '
        '„odmítnuto", pull pak smí vrátit serverovou vazbu', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 50));
      final davka = await vlozDavku(klic: 'k-404', serverId: 504, ts: ts);
      final a = await vlozZaznam(uuid: 'me-404', serverId: 31);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: a);

      patchChyba = 404;
      await sync.pushVazbyDavekForTest();
      await sync.pushVazbyDavekForTest();
      expect(patche, hasLength(1));
      final zamery = await dao.watchZameryVazby().first;
      expect(zamery['uuid-k-404'], StavZameruVazby.odmitnuto);

      await sync.upsertInsulinFromServerForTest(
        serverovaDavka(504, 'k-404', ts, mealEventId: 12),
      );
      expect((await dao.findByIdempotencyKey('k-404'))!.mealEventId, 12);
    });

    test('smazaná dávka ⇒ záměr se zahodí bez PATCH', () async {
      final davka = await vlozDavku(klic: 'k-del', serverId: 505);
      final a = await vlozZaznam(uuid: 'me-del', serverId: 32);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: a);
      await smazatDavkuZHistorie(dao: dao, dose: davka);

      await sync.pushVazbyDavekForTest();

      expect(patche, isEmpty);
      expect(await dao.getZameryVazby(), isEmpty);
    });

    test('⛔ historie už neslibuje „server bude aktualizován" bez fronty', () {
      final zdroj = File(
        'lib/presentation/pages/record_history/record_history_page.dart',
      ).readAsStringSync();
      expect(zdroj.contains('server bude aktualizov'), isFalse);
      expect(zdroj.contains("put('/api/v1/meal-events/"), isFalse);
      final detail = File(
        'lib/presentation/pages/food_detail/food_detail_page.dart',
      ).readAsStringSync();
      expect(
        'ulozitJidloKatalogu('.allMatches(detail).length,
        greaterThanOrEqualTo(2),
        reason: 'detail jídla musí ukládat přes frontu',
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('E. O29 (c) / PŘEDAT V2a-1 — neoznačená dvojice z pera', () {
    test(
        '⭐ 2× 2 U z téhož pera do minuty, nic neoznačeno ⇒ obě zvýrazněné '
        '„2× 2 U do minuty — jeden je nejspíš prostřik, označte ho"', () async {
      final t0 = DateTime.now().subtract(const Duration(hours: 3));
      final a = await vlozDavku(klic: 'p1', u: 2, ts: t0, pero: 'NP-1');
      final b = await vlozDavku(
        klic: 'p2',
        u: 2,
        ts: t0.add(const Duration(seconds: 40)),
        pero: 'NP-1',
      );

      final dvojice = neoznaceneDvojicePera([a, b]);

      expect(dvojice, <int, int>{a.localId: 2, b.localId: 2});
      expect(
        textDvojicePera(
          pocet: 2,
          jednotky: 2,
          l10n: lookupAppLocalizations(const Locale('cs')),
        ),
        // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
        '⚠ 2× 2 U do minuty — jeden je nejspíš prostřik, označte ho',
      );
    });

    test('jeden označený jako prostřik ⇒ zvýraznění zmizí', () async {
      final t0 = DateTime.now().subtract(const Duration(hours: 3));
      final a = await vlozDavku(klic: 'q1', u: 2, ts: t0, pero: 'NP-1');
      final b = await vlozDavku(
        klic: 'q2',
        u: 2,
        ts: t0.add(const Duration(seconds: 40)),
        pero: 'NP-1',
      );
      await dao.setIsPrime(localId: b.localId, isPrime: true);
      final bOznaceny = (await dao.findByIdempotencyKey('q2'))!;

      expect(neoznaceneDvojicePera([a, bOznaceny]), isEmpty);
    });

    test('jiné množství / jiné pero / > 90 s / ruční zápis ⇒ bez zvýraznění',
        () async {
      final t0 = DateTime.now().subtract(const Duration(hours: 3));
      final a = await vlozDavku(klic: 'r1', u: 2, ts: t0, pero: 'NP-1');
      final jineMnozstvi = await vlozDavku(
        klic: 'r2',
        u: 3,
        ts: t0.add(const Duration(seconds: 20)),
        pero: 'NP-1',
      );
      final jinePero = await vlozDavku(
        klic: 'r3',
        u: 2,
        ts: t0.add(const Duration(seconds: 20)),
        pero: 'NP-2',
      );
      final pozde = await vlozDavku(
        klic: 'r4',
        u: 2,
        ts: t0.add(const Duration(seconds: 120)),
        pero: 'NP-1',
      );
      final rucni = await vlozDavku(
        klic: 'r5',
        u: 2,
        ts: t0.add(const Duration(seconds: 10)),
      );

      expect(
        neoznaceneDvojicePera([a, jineMnozstvi, jinePero, pozde, rucni]),
        isEmpty,
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  // V2b-OPRAVY (revize V2b, docs/…/vlny/zaznamy/V2b-REVIZE.md body 2, 3,
  // 4, 6). DK11: „nic nezmizí potichu"; FOOD01 / Q2i: čárka i tečka.
  group('F. V2b-OPRAVY — katalog, izolace syncu, vazby dávek', () {
    /// Fake `PUT /meals/{id}` jako skutečný server: přepíše poslaná pole
    /// a vrátí CELOU položku (`MealRead`), ne jen `id`.
    void putVraciCelouPolozku() {
      when(() => mockDio.put(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        final body = Map<String, dynamic>.from(
          inv.namedArguments[#data] as Map<dynamic, dynamic>,
        );
        puty.add((cesta: path, telo: body));
        final id = int.parse(path.split('/').where((c) => c.isNotEmpty).last);
        serverJidla[id]?.addAll(body);
        return odpoved(path, 200, <String, dynamic>{...?serverJidla[id]});
      });
    }

    test('⭐ bod 2: dialog katalogu čte „0,5" jako 0,5 porce a „12,5" g', () {
      final h = hodnotyDialoguKatalogu(porceText: '0,5', sacharidyText: '12,5');
      expect(h, isNotNull);
      expect(h!.porce, 0.5, reason: 'dnes double.tryParse ⇒ null ⇒ 1.0');
      expect(h.sacharidy, 12.5, reason: 'dnes „12,5" ⇒ null = „nevím"');
      expect(
        hodnotyDialoguKatalogu(porceText: ' 2 ', sacharidyText: '')!.sacharidy,
        isNull,
        reason: 'prázdné sacharidy = „nevím" (povoleno)',
      );
      expect(
        hodnotyDialoguKatalogu(porceText: '1', sacharidyText: '0')!.sacharidy,
        0.0,
      );
      for (final spatne in ['abc', '0', '1,2.3', '12,', '-1', '']) {
        expect(
          hodnotyDialoguKatalogu(porceText: spatne, sacharidyText: ''),
          isNull,
          reason: 'porce „$spatne" ⇒ zablokovat Uložit',
        );
        expect(chybaDialoguKatalogu(porceText: spatne), kNeplatneCisloHlaska);
      }
      expect(
        hodnotyDialoguKatalogu(porceText: '1', sacharidyText: 'x'),
        isNull,
      );
      expect(chybaDialoguKatalogu(sacharidyText: ''), isNull);
    });

    test('⭐ bod 2: porce 0,5 z dialogu odejde na server jako 0,5 (ne 1)',
        () async {
      final id =
          await vlozJidloKatalogu(nazev: 'Pizza', serverId: 7, sacharidy: 80);
      serverJidla[7] = serveroveJidlo(7, 'Pizza', 80);
      final h = hodnotyDialoguKatalogu(porceText: '0,5', sacharidyText: '80')!;
      await ulozitUpravuZKatalogu(
        db: db,
        mealId: id,
        zmeny: MealsTableCompanion(
          defaultPortionValue: Value(h.porce),
          carbsGrams: Value(h.sacharidy),
        ),
      );
      await sync.pushUpravyJidelKataloguForTest();
      expect(puty.single.telo['default_portion_value'], 0.5);
    });

    test('⭐ bod 2: dialog už nečte čísla přes double.tryParse (statická '
        'kontrola zdrojáku)', () {
      final zdroj = File(
        'lib/presentation/pages/meals_catalog/meals_catalog_page.dart',
      ).readAsStringSync();
      expect(zdroj.contains('double.tryParse(portionCtrl'), isFalse);
      expect(zdroj.contains('double.tryParse(carbsCtrl'), isFalse);
      expect(
        'hodnotyDialoguKatalogu('.allMatches(zdroj).length,
        greaterThanOrEqualTo(3),
        reason: 'definice + zablokování Uložit + uložení',
      );
    });

    // PA-P5 / V5-8 (2026-09-28): mobil teď „nevím" POSÍLÁ jako výslovné
    // `"carbs_grams": null` (server 1.31.0+ ho uloží). Původní test „PUT
    // pole vynechá" proto rozdělen: nový server ⇒ úprava projde; starý
    // server (null ignoruje) ⇒ dál blokovaná s vysvětlením (pojistka DK11).
    test(
        '⭐ bod 3 + V5-8: knedlík 20 g → „nevím": PUT pošle carbs_grams: null, '
        'server ho uloží ⇒ úprava potvrzena, pull nevrátí 20 g', () async {
      putVraciCelouPolozku();
      final id =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 20);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);
      await ulozitUpravuZKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(null)),
      );

      await sync.pushUpravyJidelKataloguForTest();
      expect(puty.single.telo.containsKey('carbs_grams'), isTrue);
      expect(puty.single.telo['carbs_grams'], isNull);
      expect(serverJidla[5]!['carbs_grams'], isNull);
      expect(await fronta(SyncService.frontaJidloKatalogu), isEmpty);
      expect(await db.syncQueueDao.countDead(), 0);

      await sync.pullMealsCatalogForTest();
      expect((await db.mealDao.getById(id))!.carbsGrams, isNull);
    });

    test(
        '⭐ bod 3 (starý server): „nevím" server ignoruje a vrátí 20 g ⇒ úprava '
        'se ⛔ nepotvrdí potichu, zůstane blokovaná a pull ji nepřepíše',
        () async {
      when(() => mockDio.put(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        final body = Map<String, dynamic>.from(
          inv.namedArguments[#data] as Map<dynamic, dynamic>,
        );
        puty.add((cesta: path, telo: body));
        final id = int.parse(path.split('/').where((c) => c.isNotEmpty).last);
        // Server < 1.31.0: výslovné null = „beze změny".
        final ulozit = Map<String, dynamic>.from(body)
          ..removeWhere((k, v) => k == 'carbs_grams' && v == null);
        serverJidla[id]?.addAll(ulozit);
        return odpoved(path, 200, <String, dynamic>{...?serverJidla[id]});
      });
      final id =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 20);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);
      await ulozitUpravuZKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(null)),
      );

      await sync.pushUpravyJidelKataloguForTest();
      expect(puty.single.telo['carbs_grams'], isNull);
      final zbyva = await fronta(SyncService.frontaJidloKatalogu);
      expect(zbyva, hasLength(1),
          reason: 'dnes se fronta po 200 potvrdila (smazala)',
      );
      expect(zbyva.single.attempts, SyncQueueDao.maxSyncAttempts);
      expect(zbyva.single.lastError,
          startsWith(SyncService.kNeodeslanoServerNeumi),
      );
      expect(zbyva.single.lastError, contains('sacharidy'));

      await sync.pullMealsCatalogForTest();
      expect((await db.mealDao.getById(id))!.carbsGrams, isNull,
          reason: 'dnes pull vrátil serverových 20 g',
      );
    });

    test('bod 3: odeslatelná úprava se s plnou odpovědí serveru potvrdí',
        () async {
      putVraciCelouPolozku();
      final id =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 20);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);
      await ulozitUpravuZKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(30.0)),
      );
      await sync.pushUpravyJidelKataloguForTest();
      expect(await fronta(SyncService.frontaJidloKatalogu), isEmpty);
      expect(await db.syncQueueDao.countDead(), 0);
    });

    test('bod 3: neodeslatelná pole — porce, název, kategorie', () async {
      final id =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 20);
      final m = (await db.mealDao.getById(id))!;
      final server = serveroveJidlo(5, 'Knedlík', 20);
      final payload = SyncService.upravaJidlaKataloguPayload(m);

      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: m,
          odeslano: payload,
          odpovedServeru: server,
        ),
        isEmpty,
      );
      final velkaPorce = m.copyWith(defaultPortionValue: 2500);
      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: velkaPorce,
          odeslano: SyncService.upravaJidlaKataloguPayload(velkaPorce),
          odpovedServeru: server,
        ),
        <String>['default_portion_value'],
      );
      final kratky = m.copyWith(name: 'K');
      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: kratky,
          odeslano: SyncService.upravaJidlaKataloguPayload(kratky),
          odpovedServeru: server,
        ),
        <String>['name'],
      );
      // Kategorie: lokální id 3 = serverové 7.
      final sKat = m.copyWith(categoryId: const Value(3));
      Map<String, dynamic> sKategorii(int? k) =>
          <String, dynamic>{...server, 'category_id': k};
      List<String> kat(int? serverKat) => SyncService.neodeslanaPoleKatalogu(
            telefon: sKat,
            odeslano: payload,
            odpovedServeru: sKategorii(serverKat),
            kategorieTelefonuNaServeru: 7,
          );
      expect(kat(7), isEmpty, reason: 'lokální 3 = serverová 7');
      expect(kat(3), isEmpty, reason: 'categoryId už je serverové id');
      expect(kat(null), isEmpty, reason: 'server bez kategorie ⇒ pull nepřepíše');
      expect(kat(9), <String>['category_id']);
      // Odpověď bez polí (starší / neznámý tvar) ⇒ nic se nevymýšlí.
      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: kratky,
          odeslano: payload,
          odpovedServeru: <String, dynamic>{'id': 5},
        ),
        isEmpty,
      );
      expect(
        SyncService.textNeodeslanePoleKatalogu(<String>['carbs_grams']),
        contains('V telefonu zůstává'),
      );
    });

    test(
        '⭐ bod 4: StateError v kroku úprav katalogu ⇒ glukóza i inzulin se '
        'PŘESTO odešlou (dnes vrchní catch přeskočí zbytek syncu)', () async {
      final id =
          await vlozJidloKatalogu(nazev: 'Knedlík', serverId: 5, sacharidy: 20);
      serverJidla[5] = serveroveJidlo(5, 'Knedlík', 20);
      await ulozitUpravuZKatalogu(
        db: db,
        mealId: id,
        zmeny: const MealsTableCompanion(carbsGrams: Value(30.0)),
      );
      when(() => mockDio.put(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenThrow(StateError('rozbitý krok'));
      final ted = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'gl-1',
          userId: 1,
          value: 6.2,
          timestamp: ted.subtract(const Duration(minutes: 5)),
          source: 'dexcom_g7',
          createdAtLocal: ted,
          updatedAtLocal: ted,
        ),
      );
      await dao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'uuid-k-sync',
          userId: 1,
          amount: 4.0,
          insulinType: 'rapid',
          insulinName: 'NovoRapid',
          timestamp: ted.subtract(const Duration(minutes: 10)),
          source: 'manual',
          idempotencyKey: 'k-sync',
          createdAtLocal: ted,
          updatedAtLocal: ted,
        ),
      );

      final vysledek = await sync.sync();

      verify(
        () => mockDio.post(
          ApiConstants.glucoseReadingsPath,
          data: any(named: 'data'),
          options: any(named: 'options'),
        ),
      ).called(1);
      verify(
        () => mockDio.post(
          ApiConstants.insulinDosesPath,
          data: any(named: 'data'),
          options: any(named: 'options'),
        ),
      ).called(1);
      expect(vysledek.partial, isTrue);
      expect(vysledek.outcome!.failedDomains, contains('meals'));
      expect(await fronta(SyncService.frontaJidloKatalogu), hasLength(1),
          reason: 'úprava čeká na další pokus, nic se neztratilo',
      );
    });

    test('bod 4: nové kroky syncu jsou obalené izolací (statická kontrola)',
        () {
      final zdroj =
          File('lib/data/remote/sync_service.dart').readAsStringSync();
      for (final krok in [
        '() => _pushUpravyJidelKatalogu(log)',
        '() => _pushMealEvents(log)',
        '() => _pullMealsCatalog(log)',
        '() => _pushVazbyDavek(log)',
      ]) {
        expect(zdroj.contains(krok), isTrue, reason: krok);
      }
    });

    test(
        '⭐ bod 7: výpadek serveru (503) 9× ⇒ záměr vazby ⛔ nespadne do '
        '„odmítnuto"; po návratu serveru odejde (dnes po 8 pokusech zahozen)',
        () async {
      final davka = await vlozDavku(klic: 'k-503', serverId: 506);
      final jidlo = await vlozZaznam(uuid: 'me-503', serverId: 33);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);

      patchChyba = 503;
      for (var i = 0; i < 9; i++) {
        await sync.pushVazbyDavekForTest();
      }
      expect(patche, hasLength(9), reason: 'dnes jen 8 pokusů, pak konec');
      final zamery = await dao.watchZameryVazby().first;
      expect(zamery['uuid-k-503'], StavZameruVazby.cekaPrirazeni);
      expect((await dao.getZameryVazby()).single.attempts, 0);

      patchChyba = null;
      await sync.pushVazbyDavekForTest();
      expect(serverVazby[506], 33);
      expect(await dao.getZameryVazby(), isEmpty);
    });

    test('bod 7: přechodné × trvalé chyby vazby', () {
      for (final kod in <int?>[null, 500, 502, 503, 401, 408, 429]) {
        expect(SyncService.jePrechodnaChybaVazby(kod), isTrue, reason: '$kod');
      }
      for (final kod in <int?>[400, 403, 404, 409, 422]) {
        expect(SyncService.jePrechodnaChybaVazby(kod), isFalse, reason: '$kod');
      }
    });
  });
}
