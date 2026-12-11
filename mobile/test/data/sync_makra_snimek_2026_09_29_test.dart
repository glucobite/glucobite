/// ════════════════════════════════════════════════════════════════════════
/// T2-C (29. 9. 2026) — sync maker katalogu a snímku výživy (kontrakt T2-B).
///
///   * POST /meals/ (lokální jídlo) nese makra + `source` ADITIVNĚ,
///   * PUT /meals/{id} posílá makra vždy (null = nevím), potvrzení jen když
///     je server opravdu uložil (jinak ⛔ tichá ztráta — DK11),
///   * pull ukládá, co server pošle; STARÝ server (bez klíčů) lokální makra
///     ⛔ nesmaže,
///   * POST /meal-events/ nese `nutrition_*` (všech 5 najednou), jen když
///     telefon něco ví; pull snímek uloží / starý server ho nesmaže.
///
/// „Dnes spadne": před T2-C sync makra ani snímek neposílal a pull je
/// zahazoval (sloupce neexistovaly).
///
///     cd mobile && flutter test test/data/sync_makra_snimek_2026_09_29_test.dart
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

final DateTime _kCas = DateTime.utc(2026, 9, 29, 10);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  setUpAll(() {
    registerFallbackValue(_FakeRequestOptions());
  });

  late AppDatabase db;
  late _MockDio dio;
  late SyncService sync;
  late List<Map<String, dynamic>> serverJidla;
  late List<({String cesta, Map<String, dynamic> telo})> posty;
  late List<Map<String, dynamic>> puty;

  /// `true` = server 1.35 (makra vrací), `false` = starý server (klíče
  /// maker v odpovědi na PUT nejsou).
  late bool novyServer;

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
    serverJidla = <Map<String, dynamic>>[];
    posty = [];
    puty = <Map<String, dynamic>>[];
    novyServer = true;

    when(
      () => dio.get(any(), queryParameters: any(named: 'queryParameters')),
    ).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      if (path == ApiConstants.mealsPath) {
        return odpoved(path, 200, <String, dynamic>{
          'items': serverJidla,
          'total': serverJidla.length,
        });
      }
      return odpoved(path, 200, <dynamic>[]);
    });
    when(
      () => dio.post(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      posty.add((
        cesta: path,
        telo: Map<String, dynamic>.from(
          inv.namedArguments[#data] as Map<dynamic, dynamic>,
        ),
      ),);
      return odpoved(path, 201, <String, dynamic>{'id': 321});
    });
    when(
      () => dio.put(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      final body = Map<String, dynamic>.from(
        inv.namedArguments[#data] as Map<dynamic, dynamic>,
      );
      puty.add(body);
      final id = int.parse(path.split('/').where((c) => c.isNotEmpty).last);
      final ulozeno = <String, dynamic>{...body, 'id': id};
      if (!novyServer) {
        for (final k in SyncService.klicMakerKatalogu) {
          ulozeno.remove(k);
        }
      }
      return odpoved(path, 200, ulozeno);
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

  Future<int> vlozJidlo({
    int? serverId,
    double? kcal,
    double? fatG,
    String? source,
  }) =>
      db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          serverId: Value(serverId),
          name: 'Rohlík',
          defaultPortionUnit: const Value('ks'),
          carbsGrams: const Value(20),
          kcal: Value(kcal),
          fatG: Value(fatG),
          source: Value(source),
          createdAtLocal: _kCas,
          updatedAtLocal: _kCas,
        ),
      );

  Map<String, dynamic> serveroveJidlo({Map<String, dynamic> navic = const {}}) =>
      <String, dynamic>{
        'id': 5,
        'name': 'Rohlík',
        'is_active': true,
        'default_portion_value': 1.0,
        'default_portion_unit': 'ks',
        'carbs_grams': 20.0,
        'is_favorite': false,
        'category_id': null,
        ...navic,
      };

  group('katalog → server', () {
    test('⭐ POST lokálního jídla nese makra + source; neznámé se neposílá',
        () async {
      await vlozJidlo(kcal: 125, fatG: 0, source: 'manual');

      await sync.pushLocalMealsForTest();

      final telo = posty.single.telo;
      expect(posty.single.cesta, ApiConstants.mealsPath);
      expect(telo['carbs_grams'], 20.0);
      expect(telo['kcal'], 125.0);
      expect(telo['fat_g'], 0.0, reason: '0 je známá hodnota');
      expect(telo.containsKey('protein_g'), isFalse, reason: 'nevím = vynechat');
      expect(telo['source'], 'manual');
    });

    test('⛔ source „import" ani neznámý zdroj se na běžné cestě neposílá', () {
      expect(SyncService.zdrojJidlaProServer('import'), isNull);
      expect(SyncService.zdrojJidlaProServer('hack'), isNull);
      expect(SyncService.zdrojJidlaProServer(null), isNull);
      expect(SyncService.zdrojJidlaProServer('barcode'), 'barcode');
    });

    test('⭐ PUT posílá makra VŽDY (nevím = výslovné null); mimo meze se '
        'vynechá', () async {
      final id = await vlozJidlo(serverId: 5, kcal: 6000, fatG: 3);
      final m = (await db.mealDao.getById(id))!;
      final p = SyncService.upravaJidlaKataloguPayload(m);
      expect(p.containsKey('protein_g'), isTrue);
      expect(p['protein_g'], isNull);
      expect(p['fat_g'], 3.0);
      expect(p.containsKey('kcal'), isFalse,
          reason: '6000 kcal by server odmítl 422 ⇒ fronta by se zasekla',);
      expect(p['carbs_grams'], 20.0);
    });

    test('⭐ PUT na nový server ⇒ potvrzeno; na starý server (makra nevrátí) '
        '⇒ také potvrzeno (nic k porovnání), telefon hodnotu drží', () async {
      final id = await vlozJidlo(serverId: 5, kcal: 125);
      await SyncService.zaraditUpravuJidlaKatalogu(db, id);
      await sync.pushUpravyJidelKataloguForTest();
      expect(puty.single['kcal'], 125.0);
      expect(await db.syncQueueDao.getAllQueued(), isEmpty);

      novyServer = false;
      await SyncService.zaraditUpravuJidlaKatalogu(db, id);
      await sync.pushUpravyJidelKataloguForTest();
      expect(await db.syncQueueDao.getAllQueued(), isEmpty);
      expect((await db.mealDao.getById(id))!.kcal, 125.0);
    });

    test('⭐ server uložil jiná makra, než přišla ⇒ ⛔ nepotvrdit (DK11)', () {
      final telefon = MealsTableData(
        id: 1,
        serverId: 5,
        name: 'Rohlík',
        defaultPortionUnit: 'ks',
        defaultPortionValue: 1,
        carbsGrams: 20,
        isFavorite: false,
        isActive: true,
        createdAtLocal: _kCas,
        updatedAtLocal: _kCas,
        kcal: 125,
      );
      final odeslano = SyncService.upravaJidlaKataloguPayload(telefon);
      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: telefon,
          odeslano: odeslano,
          odpovedServeru: <String, dynamic>{...odeslano, 'kcal': 99.0},
        ),
        contains('kcal'),
      );
      // Starý server makra nevrací ⇒ nic se neporovnává.
      final bezMaker = <String, dynamic>{...odeslano}
        ..removeWhere((k, _) => SyncService.klicMakerKatalogu.contains(k));
      expect(
        SyncService.neodeslanaPoleKatalogu(
          telefon: telefon,
          odeslano: odeslano,
          odpovedServeru: bezMaker,
        ),
        isEmpty,
      );
    });
  });

  group('katalog ← server (pull)', () {
    test('⭐ makra + source ze serveru se uloží; null zůstane null', () async {
      serverJidla = [
        serveroveJidlo(
          navic: {
            'kcal': 125,
            'protein_g': 4.0,
            'fat_g': 0,
            'fiber_g': null,
            'portion_grams': 43,
            'source': 'import',
          },
        ),
      ];
      await sync.pullMealsCatalogForTest();
      final m = (await db.mealDao.findByServerId(5))!;
      expect(m.kcal, 125.0);
      expect(m.proteinG, 4.0);
      expect(m.fatG, 0.0);
      expect(m.fiberG, isNull);
      expect(m.portionGrams, 43.0);
      expect(m.source, 'import');
    });

    test('⭐ starý server (klíče maker chybí) ⇒ lokální makra ⛔ nesmaže',
        () async {
      final id = await vlozJidlo(serverId: 5, kcal: 125, fatG: 1.3);
      serverJidla = [serveroveJidlo()];
      await sync.pullMealsCatalogForTest();
      final m = (await db.mealDao.getById(id))!;
      expect(m.kcal, 125.0);
      expect(m.fatG, 1.3);
    });

    test('nový server pošle „nevím" (null) ⇒ server vyhrává', () async {
      final id = await vlozJidlo(serverId: 5, kcal: 125);
      serverJidla = [serveroveJidlo(navic: {'kcal': null})];
      await sync.pullMealsCatalogForTest();
      expect((await db.mealDao.getById(id))!.kcal, isNull);
    });
  });

  group('snímek výživy u zapsaného jídla', () {
    Future<void> vlozZaznam(String uuid, {double? kcal, double? sach}) async {
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: uuid,
          userId: 1,
          mealId: 0,
          mealNameSnapshot: 'Rohlík',
          portionValue: 2,
          portionUnit: 'ks',
          eventTime: _kCas,
          createdAtLocal: _kCas,
          updatedAtLocal: _kCas,
          nutritionKcal: Value(kcal),
          nutritionCarbsG: Value(sach),
        ),
      );
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: uuid,
        operation: 'create',
      );
    }

    test('⭐ POST /meal-events/ nese všech 5 nutrition_* (null = nevím), jen '
        'když telefon něco ví', () async {
      await vlozZaznam('s-snimkem', kcal: 250, sach: 49);
      await vlozZaznam('bez-snimku');

      await sync.pushMealEventsForTest();

      final zaznamy =
          posty.where((p) => p.cesta == ApiConstants.mealEventsPath).toList();
      expect(zaznamy, hasLength(2));
      final s = zaznamy.firstWhere(
        (p) => p.telo['idempotency_key'] == 's-snimkem',
      );
      expect(s.telo['nutrition_kcal'], 250.0);
      expect(s.telo['nutrition_carbs_g'], 49.0);
      expect(s.telo.containsKey('nutrition_fiber_g'), isTrue);
      expect(s.telo['nutrition_fiber_g'], isNull);
      final b = zaznamy.firstWhere(
        (p) => p.telo['idempotency_key'] == 'bez-snimku',
      );
      expect(
        b.telo.keys.where((k) => k.startsWith('nutrition_')),
        isEmpty,
        reason: 'telefon nic neví ⇒ snímek dopočítá server z katalogu',
      );
    });

    Map<String, dynamic> serverovyZaznam({Map<String, dynamic> navic = const {}}) =>
        <String, dynamic>{
          'id': 77,
          'user_id': 1,
          'meal_id': null,
          'meal_name_snapshot': 'Rohlík',
          'portion_value': 2.0,
          'portion_unit': 'ks',
          'timestamp': _kCas.toIso8601String(),
          'is_deleted': false,
          ...navic,
        };

    test('⭐ pull: nový záznam se snímkem ze serveru', () async {
      await sync.upsertMealEventFromServerForTest(
        serverovyZaznam(
          navic: {
            'nutrition_carbs_g': 49.0,
            'nutrition_kcal': 250.0,
            'nutrition_protein_g': null,
            'nutrition_fat_g': 2.6,
            'nutrition_fiber_g': null,
            'nutrition_source': 'catalog',
          },
        ),
      );
      final e = (await db.mealEventDao.findByServerId(77))!;
      expect(e.nutritionKcal, 250.0);
      expect(e.nutritionFatG, 2.6);
      expect(e.nutritionProteinG, isNull);
    });

    test('⭐ pull ze STARÉHO serveru (bez klíčů) lokální snímek ⛔ nesmaže; '
        'nový server ho přepíše (server vyhrává)', () async {
      await sync.upsertMealEventFromServerForTest(
        serverovyZaznam(navic: {'nutrition_kcal': 250.0}),
      );
      await sync.upsertMealEventFromServerForTest(serverovyZaznam());
      expect(
        (await db.mealEventDao.findByServerId(77))!.nutritionKcal,
        250.0,
        reason: 'replace() by bez výslovné hodnoty sloupec vynuloval',
      );
      await sync.upsertMealEventFromServerForTest(
        serverovyZaznam(navic: {'nutrition_kcal': 300.0}),
      );
      expect((await db.mealEventDao.findByServerId(77))!.nutritionKcal, 300.0);
    });
  });
}
