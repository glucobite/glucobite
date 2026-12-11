// 🍽️ U8-0 / U8-1 (16. 10. 2026): zápis jídla „jedním tlačítkem" —
// offline-first, BEZ migrace (existující mechanismy):
//  * do katalogu ne ⇒ `meal_id = 0` (jídlo bez katalogu; push pošle
//    `meal_name_override`), sacharidy ve snímku `nutrition_carbs_g`,
//  * U8-0 do katalogu ⇒ lokální položka `source = manual`,
//  * U8-1 do katalogu ⇒ import `?source=ai` a záznam se ZÁPORNÝM
//    serverovým id (FOOD05), jinak záznam bez katalogu + důvod (DK11).
//
// Dnes (na 1db8bf46) padá: `ZapisRychlehoJidla` neexistuje (kompilace);
// `VysledekPolozky.mealId` neexistuje.
//
//     .\scripts\gb.ps1 mobil
library;

import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/services/zapis_rychleho_jidla.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/meal_catalog_api_client.dart';

void main() {
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  var syncu = 0;

  setUp(() {
    syncu = 0;
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
  });

  tearDown(() async => db.close());

  final cas = DateTime(2026, 10, 16, 12, 30);
  RychleJidlo jidlo({String nazev = 'Jídlo 12:30', double g = 45}) =>
      RychleJidlo(nazev: nazev, sacharidyG: g, cas: cas, poznamka: ' ');

  ZapisRychlehoJidla zapis({ImportovatPolozkuAi? importovat}) =>
      ZapisRychlehoJidla(
        db: db,
        userId: 7,
        importovatAi: importovat,
        spustitSync: () async => syncu++,
      );

  Future<List<SyncQueueRow>> fronta() =>
      db.select(db.syncQueueTable).get();

  test('rucne_bez_katalogu_meal_id_0_snimek_a_fronta_2026_10_16', () async {
    final v = await zapis().zapsatRucne(jidlo(), doKatalogu: false);
    expect(v.katalog, StavUlozeniKatalogu.neukladano);
    expect(v.lokalniMealId, isNull);
    final e = (await db.mealEventDao.getByLocalUuid(v.mealEventLocalUuid))!;
    expect(e.mealId, 0); // jídlo bez katalogu
    expect(e.userId, 7);
    expect(e.mealNameSnapshot, 'Jídlo 12:30');
    expect(e.nutritionCarbsG, 45); // ⭐ sacharidy uvidí i server
    expect(e.eventTime, cas);
    expect(e.note, isNull);
    expect(await db.mealDao.getAll(), isEmpty); // ⛔ katalog nezaplněn
    final q = await fronta();
    expect(q.single.entityType, 'meal_event');
    expect(q.single.entityLocalUuid, v.mealEventLocalUuid);
    expect(q.single.operation, 'create');
    await Future<void>.delayed(Duration.zero);
    expect(syncu, 1);
  });

  test('rucne_do_katalogu_lokalni_polozka_manual_2026_10_16', () async {
    final v = await zapis().zapsatRucne(
      RychleJidlo(
        nazev: 'Palačinky',
        sacharidyG: 60,
        porce: 2,
        jednotka: 'ks',
        cas: cas,
      ),
      doKatalogu: true,
    );
    expect(v.katalog, StavUlozeniKatalogu.ulozeno);
    final meal = (await db.mealDao.getById(v.lokalniMealId!))!;
    expect(meal.name, 'Palačinky');
    expect(meal.carbsGrams, 60);
    expect(meal.defaultPortionValue, 2);
    expect(meal.defaultPortionUnit, 'ks');
    expect(meal.source, 'manual');
    expect(meal.serverId, isNull); // odejde přes POST /meals (offline-first)
    final e = (await db.mealEventDao.getByLocalUuid(v.mealEventLocalUuid))!;
    expect(e.mealId, meal.id);
    expect(e.portionValue, 2);
  });

  group('U8-1 jídlo z AI', () {
    const polozka = PolozkaKatalogu(
      nazev: 'Svíčková',
      porce: 1,
      jednotka: 'porce',
      sacharidy: 63,
    );

    test('ulozeno_zaporne_serverove_id_a_dokument_jedne_polozky_2026_10_16',
        () async {
      Map<String, Object?>? poslano;
      final v = await zapis(
        importovat: (doc) async {
          poslano = doc;
          return const VysledekImportu(
            dryRun: false,
            polozky: [VysledekPolozky(index: 0, stav: 'created', mealId: 812)],
          );
        },
      ).zapsatZAi(jidlo(nazev: 'Svíčková', g: 63), polozkaKatalogu: polozka);
      expect(v.katalog, StavUlozeniKatalogu.ulozeno);
      final e = (await db.mealEventDao.getByLocalUuid(v.mealEventLocalUuid))!;
      expect(e.mealId, -812); // FOOD05: katalog ho lokálně ještě nemá
      expect(e.nutritionCarbsG, 63);
      expect(poslano!['format'], kFormatKatalogu);
      final items = poslano!['items']! as List;
      expect(items.single, polozka.doJson());
      // ⛔ žádná lokální kopie (stáhne ji sync) ⇒ žádný souběh s pullem
      expect(await db.mealDao.getAll(), isEmpty);
    });

    test('bez_ulozeni_meal_id_0_import_se_nevola_2026_10_16', () async {
      var volano = 0;
      final v = await zapis(
        importovat: (doc) async {
          volano++;
          throw StateError('nemá se volat');
        },
      ).zapsatZAi(jidlo(), polozkaKatalogu: null);
      expect(volano, 0);
      expect(v.katalog, StavUlozeniKatalogu.neukladano);
      final e = (await db.mealEventDao.getByLocalUuid(v.mealEventLocalUuid))!;
      expect(e.mealId, 0);
    });

    test('uz_v_katalogu_odmitnuto_offline_zaznam_bez_katalogu_2026_10_16',
        () async {
      Future<VysledekZapisuJidla> s(ImportovatPolozkuAi f) =>
          zapis(importovat: f).zapsatZAi(jidlo(), polozkaKatalogu: polozka);

      final dup = await s(
        (_) async => const VysledekImportu(
          dryRun: false,
          polozky: [
            VysledekPolozky(index: 0, stav: 'skipped_duplicate', mealId: 5),
          ],
        ),
      );
      expect(dup.katalog, StavUlozeniKatalogu.uzExistuje);

      final odm = await s(
        (_) async => const VysledekImportu(
          dryRun: false,
          polozky: [
            VysledekPolozky(index: 0, stav: 'rejected', duvod: 'Strop 50 g.'),
          ],
        ),
      );
      expect(odm.katalog, StavUlozeniKatalogu.odmitnuto);
      expect(odm.duvodKatalogu, 'Strop 50 g.');

      final off = await s(
        (_) async => throw const ChybaSouboruKatalogu('offline'),
      );
      expect(off.katalog, StavUlozeniKatalogu.nepodarilo);

      for (final v in [dup, odm, off]) {
        final e =
            (await db.mealEventDao.getByLocalUuid(v.mealEventLocalUuid))!;
        expect(e.mealId, 0, reason: '${v.katalog}');
        expect(e.nutritionCarbsG, 45); // ⛔ jídlo nezmizelo
      }
      expect((await fronta()).length, 3);
    });
  });

  test('import_vysledek_cte_meal_id_ze_serveru_2026_10_16', () {
    final p = VysledekPolozky.zeServeru(const <String, dynamic>{
      'index': 0,
      'status': 'created',
      'name': 'Svíčková',
      'meal_id': 812,
    });
    expect(p.mealId, 812);
    expect(
      VysledekPolozky.zeServeru(const <String, dynamic>{'status': 'created'}).mealId,
      isNull,
    );
  });
}
