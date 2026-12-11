// Léčba hypoglykémie v GRAMECH — lokální migrace v12 → v13.
//
// Co se hlídá (a jak by se to projevilo u pacienta, kdyby test neexistoval):
//   1. Stávající záznamy („kostky"/„lzicky") migrace NEPŘEPÍŠE. Kdyby ano,
//      uživateli by se zpětně změnila historie léčby hypoglykémie — a s ní
//      i souhrny ve všech dřív vydaných reportech.
//   2. Migrace záznamy ani NEPOSTRKÁ do fronty na push (`sync_status`
//      zůstává 'synced'). Jinak by mobil po aktualizaci přepsal serverovou
//      historii svou lokální, chudší verzí.
//   3. Nové sloupce existují a jsou prázdné — gramy k historii dopočítá
//      SERVER (`carbs_source='estimated'`), ať je číslo na obou stranách
//      stejné. Lokální dopočet by vyrobil druhou pravdu.
//
//     cd mobile && flutter test test/data/local/rescue_grams_migration_test.dart
import 'dart:io';

import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/data/local/app_database.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory tmp;
  late File dbFile;

  setUp(() async {
    tmp = await Directory.systemTemp.createTemp('gb_rescue_mig');
    dbFile = File('${tmp.path}/app.db');
  });

  tearDown(() async {
    if (await tmp.exists()) await tmp.delete(recursive: true);
  });

  test('migrace v12 → v13 nepřepíše staré záznamy léčby hypoglykémie',
      () async {
    // ── 1) Postav databázi ve tvaru v12 ──────────────────────────────────
    // Nejdřív necháme drift vytvořit aktuální schéma (tím vzniknou i všechny
    // ostatní tabulky, na které sahá `beforeOpen`), pak z `rescue_events`
    // odebereme sloupce v13 a stočíme `user_version` zpátky na 12.
    final seed = AppDatabase.forTesting(NativeDatabase(dbFile));
    await seed.customStatement('SELECT 1');
    for (final column in const [
      'carbs_grams',
      'carbs_source',
      'carb_type',
      'rescue_item_key',
    ]) {
      await seed.customStatement('ALTER TABLE rescue_events DROP COLUMN $column');
    }

    // Dva historické záznamy přesně tak, jak je zapisovala stará appka.
    final ts = DateTime.utc(2026, 7, 1, 10).millisecondsSinceEpoch ~/ 1000;
    await seed.customStatement(
      'INSERT INTO rescue_events '
      '(server_id, user_id, timestamp, unit_type, amount, note, paired, '
      'sync_status, created_at_local, updated_at_local) VALUES '
      "(901, 1, $ts, 'kostky', 2.0, 'ráno', 0, 'synced', $ts, $ts), "
      "(902, 1, $ts, 'lzicky', 1.5, NULL, 0, 'synced', $ts, $ts)",
    );
    await seed.customStatement('PRAGMA user_version = 12');
    await seed.close();

    // ── 2) Otevři znovu → proběhne onUpgrade 12 → 13 ─────────────────────
    final db = AppDatabase.forTesting(NativeDatabase(dbFile));
    final rows = await db.rescueEventDao.getByTimeRange(
      from: DateTime.utc(2026, 6),
      to: DateTime.utc(2026, 8),
    );

    expect(rows, hasLength(2), reason: 'migrace nesmí žádný záznam ztratit');

    final kostky = rows.firstWhere((r) => r.serverId == 901);
    final lzicky = rows.firstWhere((r) => r.serverId == 902);

    // 1) Data beze změny.
    expect(kostky.unitType, 'kostky');
    expect(kostky.amount, 2.0);
    expect(kostky.note, 'ráno');
    expect(lzicky.unitType, 'lzicky');
    expect(lzicky.amount, 1.5);

    // 2) Žádné re-queue → mobil serverovou historii nepřepíše.
    expect(kostky.syncStatus, 'synced');
    expect(lzicky.syncStatus, 'synced');

    // 3) Gramy zůstávají prázdné — dopočítá je server, ne migrace.
    expect(kostky.carbsGrams, isNull);
    expect(kostky.carbsSource, isNull);
    expect(kostky.carbType, isNull);
    expect(kostky.rescueItemKey, isNull);

    await db.close();
  });

  test('po migraci jde uložit záznam s gramy i typem cukru', () async {
    // Kdyby tenhle test neexistoval: migrace by mohla sloupce přidat špatně
    // (jiný název / typ) a nová léčba by se ukládala bez gramů — featura by
    // tiše nefungovala právě na zařízeních, která se aktualizovala.
    final seed = AppDatabase.forTesting(NativeDatabase(dbFile));
    await seed.customStatement('SELECT 1');
    for (final column in const [
      'carbs_grams',
      'carbs_source',
      'carb_type',
      'rescue_item_key',
    ]) {
      await seed.customStatement('ALTER TABLE rescue_events DROP COLUMN $column');
    }
    await seed.customStatement('PRAGMA user_version = 12');
    await seed.close();

    final db = AppDatabase.forTesting(NativeDatabase(dbFile));
    final now = DateTime.now();
    await db.rescueEventDao.insertRescue(
      RescueEventsTableCompanion.insert(
        userId: 1,
        timestamp: now,
        unitType: const Value('tableta'),
        amount: const Value(3),
        carbsGrams: const Value(12),
        carbsSource: const Value('declared'),
        carbType: const Value('glucose'),
        rescueItemKey: const Value('glucose_tablet'),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );

    final rows = await db.rescueEventDao.getByTimeRange(
      from: now.subtract(const Duration(hours: 1)),
      to: now.add(const Duration(hours: 1)),
    );
    expect(rows.single.carbsGrams, 12);
    expect(rows.single.carbsSource, 'declared');
    expect(rows.single.carbType, 'glucose');
    expect(rows.single.rescueItemKey, 'glucose_tablet');

    await db.close();
  });
}
