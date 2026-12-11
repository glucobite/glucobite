/// R8-C5 (KONTROLA-RUN8, 6. 11. 2026): ruční glykémie zadaná a pak upravená
/// OFFLINE (ještě neodešla ⇒ `pending_update` bez `server_id`) musí zůstat
/// PŘENOSITELNÁ (export / karanténa při změně serveru) — s AKTUÁLNÍ hodnotou.
///
/// „Dnes spadne": sběr bral jen `sync_status = 'pending'` ⇒ upravená
/// neodeslaná hodnota v exportu chyběla (jen blokovala přepnutí účtu).
///
///     .\scripts\gb.ps1 mobil
library;

import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });

  tearDown(() async {
    await db.close();
  });

  test('upravená neodeslaná ruční glykémie se přenese s aktuální hodnotou',
      () async {
    final ted = DateTime.now();
    await db.into(db.glucoseReadingsTable).insert(
          GlucoseReadingsTableCompanion.insert(
            localUuid: 'r8c5-rucni',
            userId: 1,
            value: 4.2,
            timestamp: ted.subtract(const Duration(minutes: 30)),
            source: 'manual',
            createdAtLocal: ted,
            updatedAtLocal: ted,
          ),
        );
    final ok = await db.glucoseReadingDao
        .upravitRucni(localUuid: 'r8c5-rucni', hodnota: 5.6);
    expect(ok, isTrue);

    final sber = await seberNeodeslane(
      db,
      prefs: await SharedPreferences.getInstance(),
    );
    final gl = sber.zaznamy.where((z) => z.druh == 'glykemie').toList();
    expect(gl, hasLength(1), reason: 'upravená neodeslaná ruční chybí');
    expect(gl.single.klic, 'r8c5-rucni');
    expect(gl.single.data['value'], 5.6);
  });

  test('smazaná neodeslaná ruční se dál NEpřenáší', () async {
    final ted = DateTime.now();
    await db.into(db.glucoseReadingsTable).insert(
          GlucoseReadingsTableCompanion.insert(
            localUuid: 'r8c5-smazana',
            userId: 1,
            value: 3.1,
            timestamp: ted.subtract(const Duration(minutes: 20)),
            source: 'manual',
            createdAtLocal: ted,
            updatedAtLocal: ted,
            isDeleted: const Value(true),
          ),
        );
    final sber = await seberNeodeslane(
      db,
      prefs: await SharedPreferences.getInstance(),
    );
    expect(sber.zaznamy.where((z) => z.klic == 'r8c5-smazana'), isEmpty);
  });
}
