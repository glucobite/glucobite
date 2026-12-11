/// ════════════════════════════════════════════════════════════════════════
/// T2-C (29. 9. 2026) — migrace Driftu v13 → v14: makra v katalogu, snímek
/// výživy u zapsaného jídla, vláknina v cache potravin.
///
/// CO SE HLÍDÁ (a jak by se to projevilo u pacienta):
///   1. ⛔ ŽÁDNÁ ZTRÁTA DAT — katalog, deník jídel i cache potravin z v13
///      zůstanou po aktualizaci celé (majitel ráno: „nic nezmizelo").
///   2. Nové sloupce jsou `NULL` = „nevím", ⛔ nikdy 0 (DK11). 0 kcal by
///      v denním souhrnu vypadalo jako známá nula.
///   3. Migrace nic NEPOSTRKÁ do fronty (`sync_status` beze změny) ⇒
///      mobil po aktualizaci nepřepíše server.
///   4. Po migraci jde nová pole zapsat a přečíst (správné názvy sloupců).
///   5. Napůl doběhlý upgrade (sloupce už jsou, `user_version` 13) nespadne.
///
/// „Dnes spadne": na kódu před T2-C `schemaVersion` = 13 ⇒ sloupce v14
/// neexistují a řádky nemají `kcal` / `nutritionKcal` (test se nezkompiluje
/// / padne na `no such column`).
///
///     cd mobile && flutter test test/data/local/makra_migrace_v14_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:drift/drift.dart'
    show OrderingTerm, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/data/local/app_database.dart';

const Map<String, List<String>> kSloupceV14 = {
  'meals': ['kcal', 'protein_g', 'fat_g', 'fiber_g', 'portion_grams', 'source'],
  'meal_events': [
    'nutrition_carbs_g',
    'nutrition_kcal',
    'nutrition_protein_g',
    'nutrition_fat_g',
    'nutrition_fiber_g',
  ],
  'public_foods_cache': ['fiber_per100g'],
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late Directory tmp;
  late File dbFile;

  setUp(() async {
    tmp = await Directory.systemTemp.createTemp('gb_t2c_mig');
    dbFile = File('${tmp.path}/app.db');
  });

  tearDown(() async {
    if (await tmp.exists()) await tmp.delete(recursive: true);
  });

  final ts = DateTime.utc(2026, 9, 20, 12).millisecondsSinceEpoch ~/ 1000;

  /// DB „ve tvaru v13": aktuální schéma, v něm data, pak se odeberou
  /// sloupce v14 a `user_version` se stočí na 13.
  Future<void> postavV13({bool data = true}) async {
    final seed = AppDatabase.forTesting(NativeDatabase(dbFile));
    await seed.customStatement('SELECT 1');
    for (final e in kSloupceV14.entries) {
      for (final c in e.value) {
        await seed.customStatement('ALTER TABLE ${e.key} DROP COLUMN $c');
      }
    }
    if (data) {
      // Přesně tak, jak data zapisovala appka v13.
      await seed.customStatement(
        'INSERT INTO meals (id, server_id, name, default_portion_unit, '
        'default_portion_value, carbs_grams, is_favorite, is_active, '
        'created_at_local, updated_at_local) VALUES '
        "(1, 501, 'Knedlík', 'ks', 1.0, 20.0, 1, 1, $ts, $ts), "
        "(2, NULL, 'Voda', 'ml', 250.0, 0.0, 0, 1, $ts, $ts)",
      );
      await seed.customStatement(
        'INSERT INTO meal_events (local_uuid, server_id, user_id, meal_id, '
        'meal_name_snapshot, portion_value, portion_unit, event_time, '
        'is_deleted, sync_status, created_at_local, updated_at_local) VALUES '
        "('ev-1', 901, 1, 1, 'Knedlík', 2.0, 'ks', $ts, 0, 'synced', $ts, $ts), "
        "('ev-2', NULL, 1, 2, 'Voda', 250.0, 'ml', $ts, 0, 'pending', $ts, $ts)",
      );
      await seed.customStatement(
        'INSERT INTO public_foods_cache (barcode, name, carbs_per100g, '
        "source, confidence, cached_at) VALUES ('859', 'Rohlík', 57.0, "
        "'off', 'B', $ts)",
      );
    }
    await seed.customStatement('PRAGMA user_version = 13');
    await seed.close();
  }

  Future<Set<String>> sloupce(AppDatabase db, String t) async {
    final r = await db.customSelect('PRAGMA table_info("$t")').get();
    return {for (final x in r) x.data['name'] as String};
  }

  test('⭐ v13 → v14: data zůstanou, nové sloupce jsou NULL (⛔ ne 0), '
      'sync_status beze změny', () async {
    await postavV13();

    final db = AppDatabase.forTesting(NativeDatabase(dbFile));
    final uv = await db.customSelect('PRAGMA user_version').getSingle();
    // ⭐ v15 (vlna „Tvůj server", 27. 10. 2026): jen nová samostatná tabulka
    // karantény — upgrade z v13 projde až na aktuální verzi.
    expect(uv.data.values.single, 15);
    expect(db.schemaVersion, 15);
    for (final e in kSloupceV14.entries) {
      expect(await sloupce(db, e.key), containsAll(e.value));
    }

    // 1) katalog celý
    final jidla = await (db.select(db.mealsTable)
          ..orderBy([(t) => OrderingTerm.asc(t.id)]))
        .get();
    expect(jidla.map((j) => j.name), ['Knedlík', 'Voda']);
    final knedlik = jidla.first;
    expect(knedlik.serverId, 501);
    expect(knedlik.carbsGrams, 20.0);
    expect(knedlik.isFavorite, isTrue);
    expect(jidla[1].carbsGrams, 0.0, reason: '0 g zůstává známá nula');
    // 2) makra = nevím
    for (final j in jidla) {
      expect(j.kcal, isNull);
      expect(j.proteinG, isNull);
      expect(j.fatG, isNull);
      expect(j.fiberG, isNull);
      expect(j.portionGrams, isNull);
      expect(j.source, isNull);
    }

    // 1) deník jídel celý, 2) bez snímku, 3) fronta beze změny
    final zaznamy = await db.select(db.mealEventsTable).get();
    expect(zaznamy, hasLength(2));
    final ev1 = zaznamy.firstWhere((e) => e.localUuid == 'ev-1');
    final ev2 = zaznamy.firstWhere((e) => e.localUuid == 'ev-2');
    expect(ev1.portionValue, 2.0);
    expect(ev1.syncStatus, 'synced');
    expect(ev2.syncStatus, 'pending');
    for (final e in zaznamy) {
      expect(e.nutritionCarbsG, isNull);
      expect(e.nutritionKcal, isNull);
      expect(e.nutritionProteinG, isNull);
      expect(e.nutritionFatG, isNull);
      expect(e.nutritionFiberG, isNull);
    }

    // cache potravin celá, vláknina nevím
    final cache = await db.select(db.publicFoodsCacheTable).get();
    expect(cache.single.name, 'Rohlík');
    expect(cache.single.carbsPer100g, 57.0);
    expect(cache.single.fiberPer100g, isNull);

    // Migrace nic nezařadila do fronty.
    expect(await db.select(db.syncQueueTable).get(), isEmpty);
    await db.close();
  });

  test('po migraci jdou makra i snímek uložit a přečíst (0 ≠ null)', () async {
    await postavV13();
    final db = AppDatabase.forTesting(NativeDatabase(dbFile));
    await db.mealDao.updateMealById(
      1,
      const MealsTableCompanion(
        kcal: Value(310),
        proteinG: Value(7.5),
        fatG: Value(0),
        fiberG: Value(2.1),
        portionGrams: Value(80),
        source: Value('manual'),
      ),
    );
    final m = (await db.mealDao.getById(1))!;
    expect(m.kcal, 310);
    expect(m.fatG, 0.0, reason: '0 g tuku je známá hodnota, ⛔ ne „nevím"');
    expect(m.portionGrams, 80);
    expect(m.source, 'manual');
    expect(m.carbsGrams, 20.0, reason: 'sacharidy se nezměnily');

    final now = DateTime.now();
    await db.mealEventDao.insertEvent(
      MealEventsTableCompanion.insert(
        localUuid: 'ev-new',
        userId: 1,
        mealId: 1,
        mealNameSnapshot: 'Knedlík',
        portionValue: 2,
        portionUnit: 'ks',
        eventTime: now,
        createdAtLocal: now,
        updatedAtLocal: now,
        nutritionCarbsG: const Value(40),
        nutritionKcal: const Value(620),
        nutritionFatG: const Value(0),
      ),
    );
    final e = (await db.mealEventDao.getByLocalUuid('ev-new'))!;
    expect(e.nutritionCarbsG, 40);
    expect(e.nutritionKcal, 620);
    expect(e.nutritionFatG, 0.0);
    expect(e.nutritionProteinG, isNull);
    expect(e.nutritionFiberG, isNull);
    await db.close();
  });

  test('⭐ napůl doběhlý upgrade (sloupce v14 už jsou, user_version 13) ⇒ '
      'migrace nespadne a data zůstanou', () async {
    final seed = AppDatabase.forTesting(NativeDatabase(dbFile));
    await seed.customStatement('SELECT 1');
    await seed.customStatement(
      'INSERT INTO meals (name, default_portion_unit, default_portion_value, '
      'is_favorite, is_active, kcal, created_at_local, updated_at_local) '
      "VALUES ('Rohlík', 'ks', 1.0, 0, 1, 125.0, $ts, $ts)",
    );
    await seed.customStatement('PRAGMA user_version = 13');
    await seed.close();

    final db = AppDatabase.forTesting(NativeDatabase(dbFile));
    final jidla = await db.mealDao.getAll();
    expect(jidla.single.name, 'Rohlík');
    expect(jidla.single.kcal, 125.0);
    await db.close();
  });

  test('čistá instalace (onCreate) má sloupce v14', () async {
    final db = AppDatabase.forTesting(NativeDatabase(dbFile));
    await db.customStatement('SELECT 1');
    for (final e in kSloupceV14.entries) {
      expect(await sloupce(db, e.key), containsAll(e.value));
    }
    await db.close();
  });
}
