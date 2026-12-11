// ⭐ Majitel: „nikdy o žádná data nepřijít — to je pro mě nejdůležitější".
// ZK-4 dotažení (27. 10. 2026): měření Syai ve frontě (soubor mimo DB) při
// přepnutí na JINÝ účet / server.
//
// „Dnes spadne → po opravě projde": dřív `pocetNeodeslanych` frontu Syai
// vůbec neviděl (0 ⇒ přepnutí povoleno) a úklid přepnutí
// (`SyaiNastaveni.smazVse` v `account_switch_cleanup.dart`) smazal
// `fronta.jsonl` i s měřeními, která ještě nebyla ani v DB, ani na serveru.
// Po opravě: (1) taková měření BLOKUJÍ (pojistka Q3), (2) před přepnutím se
// převedou do DB jako neodeslané glykémie účtu A (⇒ export / karanténa),
// (3) selhání převodu ⇒ přepnutí odmítnuto, (4) úklid frontu s neodeslaným
// měřením ⛔ nesmaže, ale odloží (`zachrana_*`).
import 'dart:convert';
import 'dart:io';

import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/syai/syai_do_db.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/local/app_database.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory dir;
  late AppDatabase db;
  final ted = DateTime.now();

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('syai_prepnuti_');
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });
  tearDown(() async {
    await db.close();
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  Future<SharedPreferences> prefs({int? kurzor, int? kurzorDb}) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      SyaiKlice.prefZapnuto: true,
      AccountScope.prefKeyActiveAccountUserId: 7,
      if (kurzor != null) SyaiKlice.prefKurzor: kurzor,
      if (kurzorDb != null) SyaiKlice.prefKurzorDb: kurzorDb,
    });
    return SharedPreferences.getInstance();
  }

  Future<void> fronta(List<({int minutZpet, int sgv, int prijato})> r) async {
    final b = StringBuffer();
    for (final x in r) {
      b.writeln(jsonEncode(<String, Object?>{
        SyaiKlice.poleDate:
            ted.subtract(Duration(minutes: x.minutZpet)).millisecondsSinceEpoch,
        SyaiKlice.poleSgv: x.sgv,
        SyaiKlice.polePrijato: x.prijato,
      },),);
    }
    await File('${dir.path}/${SyaiKlice.souborFronta}')
        .writeAsString(b.toString(), mode: FileMode.append);
  }

  test('syai_fronta_blokuje_prepnuti_2026_10_27', () async {
    // 3 měření: 1 potvrzené serverem (kurzor 1), 2 nikde jinde.
    final p = await prefs(kurzor: 1);
    await fronta([
      (minutZpet: 20, sgv: 100, prijato: 1),
      (minutZpet: 15, sgv: 72, prijato: 2),
      (minutZpet: 10, sgv: 70, prijato: 3),
    ]);
    final pocet = await db.pocetNeodeslanych(prefs: p, syaiSlozka: dir);
    expect(pocet.syaiFronta, 2);
    expect(pocet.blokuje, isTrue, reason: 'dřív 0 ⇒ úklid je smazal');
    expect(pocet.popisCs(), contains('2 hodnoty Syai ve frontě'));
  });

  test('syai_fronta_pred_prepnutim_do_db_jako_neodeslane_2026_10_27',
      () async {
    final p = await prefs();
    await fronta([
      (minutZpet: 15, sgv: 72, prijato: 1),
      (minutZpet: 10, sgv: 70, prijato: 2),
    ]);
    expect(
      await prevedFrontuSyaiPredPrepnutim(
        db: db,
        prefs: p,
        dir: dir,
        ted: ted,
      ),
      isTrue,
    );
    final pocet = await db.pocetNeodeslanych(prefs: p, syaiSlozka: dir);
    // Teď jsou to neodeslané glykémie v DB (⇒ export / karanténa je ponese)
    // a ve frontě mimo DB už nic nezbylo (⛔ dvojí počítání).
    expect(pocet.podleDruhu['glykemie'], 2);
    expect(pocet.syaiFronta, 0);
    expect(pocet.blokuje, isTrue);
    final rows = await db.glucoseReadingDao
        .getRecentBySource(SyaiKlice.zdrojGlykemie, limit: 10);
    expect(rows, hasLength(2));
    expect(rows.every((r) => r.userId == 7), isTrue, reason: 'účet A');
    expect(rows.map((r) => r.value), contains(4.0)); // 72 mg/dL / 18,0
  });

  test('syai_prevod_selze_nic_nemaze_a_dal_blokuje_2026_10_27', () async {
    final p = await prefs();
    await fronta([(minutZpet: 5, sgv: 90, prijato: 1)]);
    // Tabulka glykémií nejde použít ⇒ převod selže.
    await db.customStatement('DROP TABLE glucose_readings');
    expect(
      await prevedFrontuSyaiPredPrepnutim(
        db: db,
        prefs: p,
        dir: dir,
        ted: ted,
      ),
      isFalse,
    );
    expect(File('${dir.path}/${SyaiKlice.souborFronta}').existsSync(), isTrue);
    expect(
      await SyaiNastaveni.pocetNeodeslanychZFronty(
        prefs: p,
        dir: dir,
        ted: ted,
      ),
      1,
    );
  });

  test('syai_uklid_prepnuti_neodeslanou_frontu_nesmaze_2026_10_27', () async {
    final p = await prefs(kurzor: 1, kurzorDb: 1);
    await fronta([
      (minutZpet: 20, sgv: 100, prijato: 1),
      (minutZpet: 10, sgv: 70, prijato: 2),
    ]);
    final z = await SyaiNastaveni.zachranNeodeslanouFrontu(
      prefs: p,
      dir: dir,
      ted: ted,
    );
    expect(z.pocet, 1);
    expect(z.ponechatFrontu, isFalse);
    await SyaiNastaveni.smazVse(
      prefs: p,
      dir: dir,
      ponechatFrontu: z.ponechatFrontu,
    );
    final soubory = dir
        .listSync()
        .whereType<File>()
        .map((f) => f.uri.pathSegments.last)
        .toList();
    expect(
      soubory.where((s) => s.startsWith('zachrana_')),
      hasLength(1),
      reason: 'měření zůstalo na disku (⛔ smazáno)',
    );
    expect(soubory, isNot(contains(SyaiKlice.souborFronta)),
        reason: 'aktivní fronta pryč ⇒ ⛔ odeslání pod cizí účet',);
    final zachrana = dir
        .listSync()
        .whereType<File>()
        .firstWhere((f) => f.path.contains('zachrana_'));
    expect(zachrana.readAsStringSync(), contains('"prijato":2'));
  });

  test('syai_uklid_vse_odeslane_smaze_jako_driv_2026_10_27', () async {
    final p = await prefs(kurzor: 2);
    await fronta([(minutZpet: 10, sgv: 70, prijato: 2)]);
    final z = await SyaiNastaveni.zachranNeodeslanouFrontu(
      prefs: p,
      dir: dir,
      ted: ted,
    );
    expect(z.pocet, 0);
    await SyaiNastaveni.smazVse(prefs: p, dir: dir);
    expect(dir.listSync(), isEmpty);
  });

  test('syai_zapojeni_pojistky_a_uklidu_2026_10_27', () {
    final auth = File('lib/data/repositories/auth_repository_impl.dart')
        .readAsStringSync();
    final i = auth.indexOf('_odmitnoutKvuliNeodeslanym(\n    String');
    final telo = auth.substring(i);
    final prevod = telo.indexOf('prevedFrontuSyaiPredPrepnutim(db: db');
    final pocet = telo.indexOf('db.pocetNeodeslanych(prefs: prefs)');
    expect(prevod, greaterThan(0));
    expect(pocet, greaterThan(prevod), reason: 'převod PŘED počítáním');
    expect(telo, contains('if (!syaiVDb && pocet.syaiFronta == 0)'));

    final uklid =
        File('lib/core/services/account_switch_cleanup.dart').readAsStringSync();
    final z = uklid.indexOf('SyaiNastaveni.zachranNeodeslanouFrontu(');
    final s = uklid.indexOf('SyaiNastaveni.smazVse(');
    expect(z, greaterThan(0));
    expect(s, greaterThan(z));
    expect(uklid, contains('ponechatFrontu: zachrana.ponechatFrontu'));

    final sber =
        File('lib/data/local/neodeslane_prenos.dart').readAsStringSync();
    expect(sber, contains('await prevedFrontuSyaiPredPrepnutim(db: db'));
  });
}
