// 🔌 SYAI — pojistky před SYAI-2 (KONTROLA vlny Syai, 27. 10. 2026):
// V-2 (selhaná záchrana = cizí fronta), V-3 (odložená fronta k exportu),
// V-4 (kurzor DB jen za úspěšný zápis). Majitel: „dulezite je hlavne nikdy
// o zadna data neprijit".
//
// „Dnes spadne → po opravě projde":
//   * V-2: `smazVse(ponechatFrontu: true)` dřív smazal kurzory ⇒ po zapnutí
//     Syai účtem B šly hodnoty účtu A do alarmu, DB i pushe B;
//   * V-3: `zachrana_*` nikdo nečetl (`nactiZachranu`, `zachranaSyaiKExportu`,
//     `SyaiFronta.diagnostika` neexistovaly);
//   * V-4: `SyaiDoDb.preved` počítal JAKOUKOLI chybu zápisu jako „kolizi"
//     a kurzor posunul ⇒ hodnota v lokální DB chyběla navždy.
import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_do_db.dart';
import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_krok_pozadi.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart'
    show PripravaExportu, pripojZachranuSyai;

/// Falešné DAO: zápis vybraných měření selže chybou, která NENÍ kolize.
class _PadajiciDao extends GlucoseReadingDao {
  _PadajiciDao(super.db);

  bool padat = true;
  int pokusu = 0;

  @override
  Future<int> insertReading(GlucoseReadingsTableCompanion entry) {
    pokusu++;
    if (padat && entry.value.value < 4.0) {
      throw const FileSystemException('database or disk is full');
    }
    return super.insertReading(entry);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late Directory dir;
  final ted = DateTime.now();

  setUp(() async {
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    dir = await Directory.systemTemp.createTemp('syai_pojistky_');
  });
  tearDown(() async {
    await db.close();
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  Future<SharedPreferences> prefs(Map<String, Object> hodnoty) async {
    SharedPreferences.setMockInitialValues(hodnoty);
    return SharedPreferences.getInstance();
  }

  Future<void> pripis(
    List<({int minutZpet, num sgv, int prijato})> r, {
    String jmeno = SyaiKlice.souborFronta,
  }) async {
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
    await File('${dir.path}/$jmeno')
        .writeAsString(b.toString(), mode: FileMode.append);
  }

  group('V-2: selhaná záchrana ⇒ hodnoty účtu A ⛔ pod účtem B', () {
    test(
        'zachrana_selze_pod_uctem_b_0_hodnot_a_v_alarmu_db_ani_pushi_2026_10_27',
        () async {
      // Účet A: 3 měření ve frontě, NIC potvrzené (kurzory 0).
      final p = await prefs(<String, Object>{SyaiKlice.prefZapnuto: true});
      await pripis([
        (minutZpet: 30, sgv: 60, prijato: 100), // hypo A 3,3
        (minutZpet: 25, sgv: 62, prijato: 101),
        (minutZpet: 20, sgv: 64, prijato: 102),
      ]);
      // Přejmenování na `zachrana_*` selhalo ⇒ úklid s ponechanou frontou.
      await SyaiNastaveni.smazVse(prefs: p, dir: dir, ponechatFrontu: true);
      expect(p.getInt(SyaiKlice.prefHranicePrijato), 102);
      expect(p.getInt(SyaiKlice.prefKurzor), 102);
      expect(p.getInt(SyaiKlice.prefKurzorDb), 102);
      expect(
        await File('${dir.path}/${SyaiKlice.souborFronta}').exists(),
        isTrue,
        reason: '⛔ smazat změřené hodnoty',
      );

      // Účet B zapne Syai a přijde jeho měření.
      await SyaiNastaveni.zapni(prefs: p, dir: dir, ted: ted);
      await pripis([(minutZpet: 2, sgv: 180, prijato: 200)]); // B 10,0

      final krok = await nactiKrokSyai(prefs: p, ted: ted, dir: dir);
      expect(
        krok.proAlarm.map((m) => (m['value'] as double).toStringAsFixed(1)),
        <String>['10.0'],
        reason: 'alarm B ⛔ hypo A',
      );
      expect(krok.kOdeslani, hasLength(1), reason: 'push B ⛔ hodnoty A');

      final dao = GlucoseReadingDao(db);
      await SyaiDoDb.preved(
        dao: dao,
        prefs: p,
        dir: dir,
        ted: ted,
        userId: 2,
        porad: () => true,
        maRelaci: () async => true,
      );
      final rows = await dao.getRecentBySource(SyaiKlice.zdrojGlykemie);
      expect(rows.map((r) => r.value.toStringAsFixed(1)), <String>['10.0']);
      // Neodeslané pro pojistku přepnutí B: jen hodnota B.
      expect(
        await SyaiNastaveni.pocetNeodeslanychZFronty(
          prefs: p,
          dir: dir,
          ted: ted,
        ),
        0,
      );
    });

    test('hranice_neni_v_prefKlice_uklid_ji_prepise_2026_10_27', () async {
      expect(SyaiKlice.prefKlice, isNot(contains(SyaiKlice.prefHranicePrijato)));
      final p = await prefs(<String, Object>{
        SyaiKlice.prefHranicePrijato: 50,
      });
      // Úklid bez zbylé fronty ⇒ hranice pryč (nic nechrání).
      await SyaiNastaveni.smazVse(prefs: p, dir: dir);
      expect(p.getInt(SyaiKlice.prefHranicePrijato), isNull);
    });

    test('uspesna_zachrana_presune_vsechny_dily_2026_10_27', () async {
      final p = await prefs(<String, Object>{SyaiKlice.prefZapnuto: true});
      await pripis([(minutZpet: 30, sgv: 100, prijato: 1)],
          jmeno: SyaiKlice.souborFrontaStara,);
      await pripis([(minutZpet: 20, sgv: 100, prijato: 2)],
          jmeno: SyaiFronta.jmenoDilu(2),);
      await pripis([(minutZpet: 10, sgv: 100, prijato: 3)]);
      final z = await SyaiNastaveni.zachranNeodeslanouFrontu(
        prefs: p,
        dir: dir,
        ted: ted,
      );
      expect(z.pocet, 3);
      expect(z.ponechatFrontu, isFalse);
      expect(await SyaiFronta.cislaDilu(dir), isEmpty);
      expect(await SyaiNastaveni.seznamZachrany(dir), hasLength(3));
    });
  });

  group('V-3: odložená fronta ⇒ diagnostika + export M5', () {
    test('zachrana_v_diagnostice_a_v_exportu_2026_10_27', () async {
      await pripis(
        [
          (minutZpet: 30, sgv: 90, prijato: 1),
          (minutZpet: 25, sgv: 90, prijato: 2),
        ],
        jmeno: '${SyaiKlice.predponaZachrany}123_${SyaiKlice.souborFronta}',
      );
      final diag = await SyaiFronta.diagnostika(dir);
      expect(diag.zachranaSouboru, 1);
      expect(diag.zachranaMereni, 2);

      final z = zachranaSyaiKExportu(dir: dir);
      expect(z, hasLength(2));
      expect(z.every((x) => x.druh == 'glykemie'), isTrue);
      expect(z.first.data['source'], SyaiKlice.zdrojGlykemie);
      expect(z.first.klic, startsWith(SyaiKlice.predponaIdempotence));

      // Export: samostatná část s NEZNÁMÝM zdrojem (patří dřívějšímu účtu).
      const prazdny = PripravaExportu(
        soubory: [],
        prenositelne: PocetNeodeslanych(
          podleDruhu: <String, int>{},
          fronta: <String, int>{},
          fotky: 0,
          telemetrie: 0,
        ),
        nepreneseno: NeprenesitelneNeodeslane(),
      );
      final e = pripojZachranuSyai(prazdny, z);
      expect(e.soubory, hasLength(1));
      expect(e.prenositelne.podleDruhu['glykemie'], 2);
      final balik = parsujBalik(e.soubory.single);
      expect(balik.zdroj.server, isNull);
      expect(balik.zdroj.userId, isNull);
      expect(balik.zaznamy, hasLength(2));
    });

    test('smazani_zachrany_jen_vyjmenovanych_2026_10_27', () async {
      await pripis([(minutZpet: 30, sgv: 90, prijato: 1)],
          jmeno: '${SyaiKlice.predponaZachrany}1_${SyaiKlice.souborFronta}',);
      await pripis([(minutZpet: 30, sgv: 90, prijato: 1)],
          jmeno: '${SyaiKlice.predponaZachrany}2_${SyaiKlice.souborFronta}',);
      await pripis([(minutZpet: 30, sgv: 90, prijato: 1)]);
      final pred = await SyaiNastaveni.seznamZachrany(dir);
      final nesmazano = SyaiNastaveni.smazZachranu(dir, <String>[
        pred.first,
        SyaiKlice.souborFronta, // ⛔ jiné než `zachrana_*`
      ]);
      expect(nesmazano, 0);
      expect(await SyaiNastaveni.seznamZachrany(dir), hasLength(1));
      expect(
        await File('${dir.path}/${SyaiKlice.souborFronta}').exists(),
        isTrue,
      );
    });

    // ⭐ RUN8 B2 (majitel 5. 11. 2026 „B2 a“): fronta Syai se po smazání
    // účtu maže JEN po potvrzení v nabídce PO smazání účtu (dřív sama).
    test('mydata_po_smazani_uctu_smaze_jen_nabidnutou_zachranu_2026_10_27', () {
      final src = File('lib/presentation/pages/settings/my_data_page.dart')
          .readAsStringSync();
      final nabidka = src.indexOf('nabidnoutExportKarantenyPredSmazanim(context)');
      final ucet = src.indexOf('_api.deleteAccount(password: password)');
      final uklid = src.indexOf('nabidnoutUklidPoSmazaniUctu(context)');
      expect(nabidka, greaterThan(0));
      expect(ucet, greaterThan(nabidka));
      expect(uklid, greaterThan(ucet), reason: 'nabídka AŽ po smazání účtu');
      expect(src.contains('_smazZachranuSyai('), isFalse,
          reason: '⛔ smazání bez ptaní',);
    });
  });

  group('V-4: kurzor DB jen za úspěšný zápis', () {
    test('falesne_dao_hodi_vyjimku_kurzor_db_stoji_dalsi_prenos_zapise_2026_10_27',
        () async {
      final p = await prefs(<String, Object>{SyaiKlice.prefZapnuto: true});
      await pripis([
        (minutZpet: 15, sgv: 100, prijato: 1),
        (minutZpet: 10, sgv: 60, prijato: 2), // 3,3 ⇒ zápis „selže"
        (minutZpet: 5, sgv: 110, prijato: 3),
      ]);
      final dao = _PadajiciDao(db);
      Future<SyaiDoDbVysledek> preved() => SyaiDoDb.preved(
            dao: dao,
            prefs: p,
            dir: dir,
            ted: ted,
            userId: 7,
            porad: () => true,
            maRelaci: () async => true,
          );

      final r1 = await preved();
      expect(r1.chyba, 'syai_db_zapis');
      expect(r1.zapsano, 1);
      expect(
        p.getInt(SyaiKlice.prefKurzorDb),
        1,
        reason: 'kurzor jen za úspěšně zapsané (⛔ přes selhané)',
      );

      dao.padat = false;
      final r2 = await preved();
      expect(r2.chyba, isNull);
      final rows = await dao.getRecentBySource(SyaiKlice.zdrojGlykemie);
      expect(rows, hasLength(3), reason: '0 ztracených');
      expect(p.getInt(SyaiKlice.prefKurzorDb), 3);
    });

    test('kolize_unikatniho_klice_se_preskoci_2026_10_27', () {
      expect(
        jeKolizeUnikatnihoKlice(
          Exception('SqliteException(2067): UNIQUE constraint failed: '
              'glucose_readings.local_uuid'),
        ),
        isTrue,
      );
      expect(
        jeKolizeUnikatnihoKlice(
          const FileSystemException('database or disk is full'),
        ),
        isFalse,
      );
    });
  });
}
