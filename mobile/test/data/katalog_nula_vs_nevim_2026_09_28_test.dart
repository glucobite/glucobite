/// ════════════════════════════════════════════════════════════════════════
/// N5 / NEW-MOB-04 zbytek (audit 2026-09-27, rozhodnutí majitele 28. 9. —
/// Q4 A) — 0 g sacharidů ≠ „nevím" i v porovnání telefon × server.
///
/// ⭐ Modelová situace: v telefonu máš u „Salát" sacharidy „nevím", na webu
/// někdo zadal 0 g. Dřív porovnání (`_normalizovatSacharidy`) bralo 0 g jako
/// „nevím" ⇒ rozdíl nenašlo ⇒ jednorázová otázka Q11 i) se nezeptala a pull
/// potichu převzal 0 g ⇒ kalkulačka se na sacharidy salátu přestala ptát.
/// „Nevím" = appka se zeptá, 0 g = počítá s nulou ⇒ jde o VSTUP výpočtu.
///
/// Po opravě: 0 g a „nevím" JSOU rozdíl; jen nesmysl (záporné / NaN) =
/// „nevím". Plus zámek proti regresi celého toku 20 g → 0 g (PUT pošle 0,
/// server 0 vrátí ⇒ fronta potvrzena, žádný dead-letter).
///
///     cd mobile && flutter test test/data/katalog_nula_vs_nevim_2026_09_28_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import '../helpers/mock_user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockConnectivity extends Mock implements ConnectivityService {}

Map<String, dynamic> _serverove(double? sacharidy) => <String, dynamic>{
      'id': 5,
      'name': 'Salát',
      'is_active': true,
      'default_portion_value': 1.0,
      'default_portion_unit': 'ks',
      'carbs_grams': sacharidy,
      'is_favorite': false,
    };

List<String> _rozdil(double? a, double? b) => SyncService.rozdilnaPoleKatalogu(
      SyncService.hodnotyJidlaZeServeru(_serverove(a)),
      SyncService.hodnotyJidlaZeServeru(_serverove(b)),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  group('⭐ porovnání telefon × server (Q11 i), pull katalogu)', () {
    test('⭐ 0 g × „nevím" JE rozdíl (oběma směry)', () {
      // Dnes: `_normalizovatSacharidy(0) == null` ⇒ [] ⇒ SPADNE.
      expect(_rozdil(0, null), <String>['carbs_grams']);
      expect(_rozdil(null, 0), <String>['carbs_grams']);
    });

    test('regrese: shoda zůstává shodou', () {
      expect(_rozdil(0, 0), isEmpty);
      expect(_rozdil(null, null), isEmpty);
      expect(_rozdil(20, 20.0000001), isEmpty);
      expect(_rozdil(20, 25), <String>['carbs_grams']);
    });

    test('nesmysl (záporné / NaN) = „nevím"', () {
      expect(_rozdil(-1, null), isEmpty);
      expect(_rozdil(double.nan, null), isEmpty);
    });
  });

  group('⭐ tok 20 g → 0 g (zámek proti regresi, PA-P5 / V5-8)', () {
    late AppDatabase db;
    late _MockDio dio;
    late SyncService sync;
    late List<Map<String, dynamic>> puty;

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
      puty = <Map<String, dynamic>>[];
      when(
        () => dio.put(
          any(),
          data: any(named: 'data'),
          options: any(named: 'options'),
        ),
      ).thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        final telo = Map<String, dynamic>.from(
          inv.namedArguments[#data] as Map<dynamic, dynamic>,
        );
        puty.add(telo);
        // Server 1.31.0+: 0 g uloží jako 0 (`ge=0`) a vrátí celou položku.
        return Response<dynamic>(
          statusCode: 200,
          requestOptions: RequestOptions(path: path),
          data: <String, dynamic>{..._serverove(20), ...telo},
        );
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

    test('20 g → 0 g: PUT pošle 0, fronta potvrzena, žádný dead-letter',
        () async {
      final now = DateTime.now();
      final id = await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          serverId: const Value(5),
          name: 'Salát',
          defaultPortionUnit: const Value('ks'),
          carbsGrams: const Value(20.0),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.mealDao.updateMealById(
        id,
        const MealsTableCompanion(carbsGrams: Value(0.0)),
      );
      await SyncService.zaraditUpravuJidlaKatalogu(db, id);

      await sync.pushUpravyJidelKataloguForTest();

      expect(puty.single['carbs_grams'], 0.0, reason: '0 g ⛔ není „nevím"');
      final fronta = (await db.syncQueueDao.getAllQueued())
          .where((q) => q.entityType == SyncService.frontaJidloKatalogu);
      expect(fronta, isEmpty);
      expect(await db.syncQueueDao.countDead(), 0);
      expect((await db.mealDao.getById(id))!.carbsGrams, 0.0);
    });
  });
}
