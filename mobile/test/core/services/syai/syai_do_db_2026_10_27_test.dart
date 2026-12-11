// 🔌 SYAI (vlna Syai, fáze 2, 27. 10. 2026): fronta Syai → lokální DB
// (Drift) v popředí — vlastní kurzor, idempotence `syai_{epoch_s}`, ochrana
// účtu jako u Dexcomu.
//
// „Dnes spadne → po opravě projde": před `SyaiDoDb` se měření Syai do lokální
// DB nedostalo (izolát na pozadí Drift nemá) ⇒ graf bez serveru prázdný.
import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_do_db.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late GlucoseReadingDao dao;
  late Directory dir;
  final ted = DateTime.now();

  setUp(() async {
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    dao = GlucoseReadingDao(db);
    dir = await Directory.systemTemp.createTemp('syai_db_');
  });
  tearDown(() async {
    await db.close();
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  Future<SharedPreferences> prefs({bool zapnuto = true}) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      SyaiKlice.prefZapnuto: zapnuto,
    });
    return SharedPreferences.getInstance();
  }

  Future<void> fronta(List<({int minutZpet, num sgv, int prijato})> r) async {
    final b = StringBuffer();
    for (final x in r) {
      b.writeln(jsonEncode(<String, Object?>{
        'date':
            ted.subtract(Duration(minutes: x.minutZpet)).millisecondsSinceEpoch,
        'sgv': x.sgv,
        'odesilatel': null,
        'podpis_sha256': 'ab',
        'prijato': x.prijato,
      },),);
    }
    await File('${dir.path}/${SyaiKlice.souborFronta}')
        .writeAsString(b.toString(), mode: FileMode.append);
  }

  Future<SyaiDoDbVysledek> preved(
    SharedPreferences p, {
    bool Function()? porad,
  }) =>
      SyaiDoDb.preved(
        dao: dao,
        prefs: p,
        dir: dir,
        ted: ted,
        userId: 7,
        porad: porad ?? () => true,
        maRelaci: () async => true,
      );

  test('syai_do_db_zapise_pending_s_klicem_2026_10_27', () async {
    final p = await prefs();
    await fronta([
      (minutZpet: 10, sgv: 90, prijato: 1),
      (minutZpet: 5, sgv: 54, prijato: 2),
    ]);
    final v = await preved(p);
    expect(v.zapsano, 2);
    final rows = await dao.getRecentBySource(SyaiKlice.zdrojGlykemie);
    expect(rows, hasLength(2));
    final hypo = rows.first; // nejnovější první
    expect(hypo.value, closeTo(3.0, 0.01));
    expect(hypo.syncStatus, 'pending');
    expect(hypo.userId, 7);
    expect(hypo.localUuid, startsWith('syai_'));
    expect(
      hypo.localUuid,
      'syai_${ted.subtract(const Duration(minutes: 5)).millisecondsSinceEpoch ~/ 1000}',
    );
    expect(p.getInt(SyaiKlice.prefKurzorDb), 2);
    expect(
      p.getInt(SyaiKlice.prefKurzor),
      isNull,
      reason: 'kurzor pushe z pozadí je samostatný',
    );
  });

  test('syai_do_db_dvakrat_kazde_mereni_jednou_2026_10_27', () async {
    final p = await prefs();
    await fronta([(minutZpet: 5, sgv: 100, prijato: 1)]);
    await preved(p);
    // Kurzor smazán (např. úklid) ⇒ znovu celá fronta ⇒ dedup v DB.
    await p.remove(SyaiKlice.prefKurzorDb);
    final v = await preved(p);
    expect(v.zapsano, 0);
    expect(v.preskoceno, 1);
    expect(await dao.getRecentBySource(SyaiKlice.zdrojGlykemie), hasLength(1));
  });

  test('syai_do_db_zmena_uctu_nic_nezapise_2026_10_27', () async {
    final p = await prefs();
    await fronta([(minutZpet: 5, sgv: 100, prijato: 1)]);
    final v = await preved(p, porad: () => false);
    expect(v.prerusenoUctem, isTrue);
    expect(await dao.getRecentBySource(SyaiKlice.zdrojGlykemie), isEmpty);
    expect(p.getInt(SyaiKlice.prefKurzorDb), isNull,
        reason: 'kurzor se při změně účtu neposune',);
  });

  test('syai_do_db_vypnuto_nic_2026_10_27', () async {
    final p = await prefs(zapnuto: false);
    await fronta([(minutZpet: 5, sgv: 100, prijato: 1)]);
    final v = await preved(p);
    expect(v.zapsano, 0);
    expect(await dao.getRecentBySource(SyaiKlice.zdrojGlykemie), isEmpty);
  });

  test('syai_do_db_kurzor_v_uklidu_uctu_2026_10_27', () {
    expect(SyaiKlice.prefKlice, contains(SyaiKlice.prefKurzorDb));
  });
}
