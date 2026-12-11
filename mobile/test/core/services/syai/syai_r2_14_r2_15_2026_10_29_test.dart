// ⭐ R2-14 + R2-15 (29. 10. 2026) — Syai, DK11 „nic nezmizí potichu".
//
//   * R2-14: nečitelný soubor odložené fronty (`zachrana_*`) se v počtu
//     před smazáním účtu tiše přeskočil, ale smazal se ⇒ varování musí
//     říct „nevíme" (počet `null`) a nečitelný soubor se ⛔ nesmaže.
//   * R2-15: chyba / timeout dotazu `existsByTimestampAndSource` skončila
//     bez V-4 diagnostiky ⇒ teď ji stránka Syai uvidí (od kdy, kolik čeká).
//
// Dnes spadne (nečitelný soubor = počet 1 a smaže se; diagnostika prázdná)
// → po opravě projde.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_do_db.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart'
    show nactiSouhrnPredSmazanimUctu;

/// Falešné DAO: dotaz „už je v DB?" selže (chyba nebo timeout).
class _PadajiciDotazDao extends GlucoseReadingDao {
  _PadajiciDotazDao(super.db, this.chyba);

  final Object chyba;

  @override
  Future<bool> existsByTimestampAndSource(DateTime ts, String source) =>
      Future<bool>.error(chyba);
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
    dir = await Directory.systemTemp.createTemp('syai_r2_14_');
  });
  tearDown(() async {
    await db.close();
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  Future<void> pripis(String jmeno, List<int> minutZpet) async {
    final b = StringBuffer();
    var prijato = 1;
    for (final m in minutZpet) {
      b.writeln(
        jsonEncode(<String, Object?>{
          'date': ted.subtract(Duration(minutes: m)).millisecondsSinceEpoch,
          'sgv': 100,
          'odesilatel': null,
          'podpis_sha256': 'ab',
          'prijato': prijato++,
        }),
      );
    }
    await File('${dir.path}/$jmeno').writeAsString(b.toString());
  }

  group('R2-14: nečitelná odložená fronta', () {
    const citelny = '${SyaiKlice.predponaZachrany}1_${SyaiKlice.souborFronta}';
    const necitelny =
        '${SyaiKlice.predponaZachrany}2_${SyaiKlice.souborFronta}';

    Future<void> priprav() async {
      await pripis(citelny, [30, 25]);
      // Neplatné UTF-8 ⇒ readAsStringSync hodí.
      await File('${dir.path}/$necitelny')
          .writeAsBytes(<int>[0xff, 0xfe, 0xc3, 0x28, 0x0a]);
    }

    test('r2_14_necitelny_soubor_v_poctu_nevime_2026_10_29', () async {
      await priprav();
      final z = SyaiNastaveni.nactiZachranuSNecitelnymi(dir);
      expect(z.polozky, hasLength(2));
      expect(z.necitelne, [necitelny]);

      final souhrn = await nactiSouhrnPredSmazanimUctu(zachranaSyaiDir: dir);
      expect(
        souhrn.zachranaSyai,
        isNull,
        reason: 'DK11: nečitelný soubor ⇒ „nevíme", ⛔ tiše menší číslo',
      );
      expect(souhrn.maCoUlozit, isTrue);
    });

    test('r2_14_necitelny_soubor_se_po_smazani_uctu_nesmaze_2026_10_29',
        () async {
      await priprav();
      final keSmazani = SyaiNastaveni.zachranaKeSmazaniSync(dir);
      expect(keSmazani, [citelny]);
      SyaiNastaveni.smazZachranu(dir, keSmazani);
      expect(File('${dir.path}/$citelny').existsSync(), isFalse);
      expect(
        File('${dir.path}/$necitelny').existsSync(),
        isTrue,
        reason: '⛔ nečitelný soubor se potichu nesmaže',
      );
    });

    // ⭐ RUN8 B2 (majitel 5. 11. 2026 „B2 a“): po smazání účtu se fronta
    // Syai ⛔ nemaže sama vůbec (ani čitelná) — jen po POTVRZENÍ v nabídce
    // `nabidnoutUklidPoSmazaniUctu`, která nečitelné soubory vyjmenuje
    // (DK11: ⛔ potichu). Test `b2_uklid_po_smazani_uctu_2026_11_05_test.dart`.
    test('r2_14_my_data_nemaze_frontu_bez_potvrzeni_2026_10_29', () {
      final src = File('lib/presentation/pages/settings/my_data_page.dart')
          .readAsStringSync();
      expect(src.contains('SyaiNastaveni.smazZachranu('), isFalse);
      expect(src.contains('SyaiNastaveni.seznamZachranySync(dir)'), isFalse);
      expect(src.contains('nabidnoutUklidPoSmazaniUctu(context)'), isTrue);
    });
  });

  group('R2-15: chyba dotazu do DB ⇒ V-4 diagnostika', () {
    for (final (nazev, chyba) in <(String, Object)>[
      ('chyba', const FileSystemException('database is locked')),
      ('timeout', TimeoutException('db')),
    ]) {
      test('r2_15_dotaz_${nazev}_zapise_diagnostiku_2026_10_29', () async {
        SharedPreferences.setMockInitialValues(<String, Object>{
          SyaiKlice.prefZapnuto: true,
        });
        final p = await SharedPreferences.getInstance();
        await pripis(SyaiKlice.souborFronta, [15, 10, 5]);

        final r = await SyaiDoDb.preved(
          dao: _PadajiciDotazDao(db, chyba),
          prefs: p,
          dir: dir,
          ted: ted,
          userId: 7,
          porad: () => true,
          maRelaci: () async => true,
        );
        expect(r.chyba, isNotNull, reason: 'tok jako dřív (chyba se hlásí)');
        expect(p.getInt(SyaiKlice.prefKurzorDb), isNull,
            reason: '⛔ kurzor se neposune',);
        expect(p.getInt(SyaiKlice.prefDbZapisChybaOd), isNotNull);
        expect(p.getInt(SyaiKlice.prefDbZapisChybaPocet), 3);
      });
    }
  });
}
