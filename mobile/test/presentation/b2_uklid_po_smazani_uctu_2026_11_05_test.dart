/// ════════════════════════════════════════════════════════════════════════
/// 🧹 RUN8 B2 (5. 11. 2026, majitel „B2 a“) — po smazání účtu zůstane
/// v telefonu karanténa (záznamy z jiného serveru) a odložená fronta Syai
/// (`zachrana_*`, i nečitelná). Appka NABÍDNE „Uložit kopii“ a teprve po
/// POTVRZENÍ je smaže. ⛔ Nikdy bez ptaní (DK11). (RUN2B-1, K-RUN3-4, K-RUN-3)
///
/// CO SE HLÍDÁ
///   A. `nactiZbytekPoSmazaniUctu`: počet v karanténě, čitelné i nečitelné
///      soubory fronty Syai; prázdno ⇒ `nicNezbylo`.
///   B. Dialog: nic nezbylo ⇒ žádný dialog; „Nechat v telefonu“ ⇒ nic se
///      nesmaže; „Smazat“ ⇒ potvrzovací dialog, „Zpět“ nic nesmaže,
///      potvrzení smaže karanténu i VŠECHNY soubory `zachrana_*` (⛔ jiné
///      soubory Syai ne); „Uložit kopii“ jen uloží (nic nesmaže) a vrátí se.
///   C. Smazání účtu (`my_data_page.dart`): odložená fronta Syai se už
///      ⛔ nemaže automaticky — jen přes nabídku po smazání účtu.
///
/// „Dnes spadne“: `nactiZbytekPoSmazaniUctu` / `nabidnoutUklidPoSmazaniUctu`
/// neexistují; `my_data_page.dart` maže frontu Syai bez ptaní.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/json_file_picker.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';

class _FalesneUlozeni implements UlozeniSouboruJson {
  final List<Uint8List> ulozene = <Uint8List>[];

  @override
  Future<VybranySoubor?> ulozit({
    required String nazev,
    required Uint8List bajty,
  }) async {
    ulozene.add(bajty);
    return VybranySoubor(nazev: nazev, bajty: bajty);
  }
}

const _citelny = '${SyaiKlice.predponaZachrany}1_${SyaiKlice.souborFronta}';
const _necitelny = '${SyaiKlice.predponaZachrany}2_${SyaiKlice.souborFronta}';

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
    dir = await Directory.systemTemp.createTemp('b2_uklid_');
  });
  tearDown(() async {
    await db.close();
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  Future<void> karantena() => db.vlozDoKaranteny(
        druh: 'glucose',
        klic: 'k1',
        cas: ted.subtract(const Duration(hours: 1)),
        dataJson: jsonEncode(<String, Object?>{
          'value': 6.2,
          'timestamp': ted.toUtc().toIso8601String(),
          'source': 'manual',
          'idempotency_key': 'k1',
        }),
        zdrojOtisk: 'abc',
        zdrojServer: 'https://a.glucobite.example',
        zdrojUcet: 1,
        cilServer: 'https://b.glucobite.example',
      );

  Future<void> syai() async {
    await File('${dir.path}/$_citelny').writeAsString(
      '${jsonEncode(<String, Object?>{
        'date': ted.subtract(const Duration(minutes: 30)).millisecondsSinceEpoch,
        'sgv': 100,
        'odesilatel': null,
        'podpis_sha256': 'ab',
        'prijato': 1,
      })}\n',
    );
    await File('${dir.path}/$_necitelny')
        .writeAsBytes(<int>[0xff, 0xfe, 0xc3, 0x28, 0x0a]);
    // Jiný soubor Syai (živá fronta) ⛔ se mazat nesmí.
    await File('${dir.path}/${SyaiKlice.souborFronta}').writeAsString('');
  }

  Future<int> vKarantene() async => (await db
          .customSelect('SELECT COUNT(*) AS c FROM $kTabulkaKaranteny')
          .getSingle())
      .data['c'] as int;

  bool existuje(String jmeno) => File('${dir.path}/$jmeno').existsSync();

  // ──────────────────────────────────────────────────────────────────────
  group('A — co zbylo', () {
    test('b2_zbytek_prazdny_2026_11_05', () async {
      final z = await nactiZbytekPoSmazaniUctu(db: db, zachranaSyaiDir: dir);
      expect(z.nicNezbylo, isTrue);
    });

    test('b2_zbytek_karantena_a_syai_vcetne_necitelne_2026_11_05', () async {
      await karantena();
      await syai();
      final z = await nactiZbytekPoSmazaniUctu(db: db, zachranaSyaiDir: dir);
      expect(z.nicNezbylo, isFalse);
      expect(z.karantena, 1);
      expect(z.zachranaCitelna, <String>[_citelny]);
      expect(z.zachranaNecitelna, <String>[_necitelny]);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('B — dialog', () {
    Future<void> otevri(
      WidgetTester tester,
      void Function(bool) vysledek, {
      UlozeniSouboruJson? ulozeni,
    }) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Builder(
              builder: (context) => TextButton(
                onPressed: () async {
                  vysledek(await nabidnoutUklidPoSmazaniUctu(
                    context,
                    db: db,
                    zachranaSyaiDir: dir,
                    ulozeni: ulozeni ?? _FalesneUlozeni(),
                  ),);
                },
                child: const Text('po smazani'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('po smazani'));
      await pumpni(tester);
    }

    testWidgets('b2_nic_nezbylo_zadny_dialog_2026_11_05', (tester) async {
      bool? v;
      await otevri(tester, (x) => v = x);
      expect(find.byKey(const ValueKey('po-smazani-zbytek')), findsNothing);
      expect(v, isFalse);
    });

    testWidgets('b2_nechat_nic_nesmaze_2026_11_05', (tester) async {
      await tester.runAsync(() async {
        await karantena();
        await syai();
      });
      bool? v;
      await otevri(tester, (x) => v = x);
      expect(find.byKey(const ValueKey('po-smazani-zbytek')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('po-smazani-nechat')));
      await pumpni(tester);
      expect(v, isFalse);
      await tester.runAsync(() async {
        expect(await vKarantene(), 1);
      });
      expect(existuje(_citelny), isTrue);
      expect(existuje(_necitelny), isTrue);
    });

    testWidgets('b2_smazat_jen_po_potvrzeni_2026_11_05', (tester) async {
      await tester.runAsync(() async {
        await karantena();
        await syai();
      });
      bool? v;
      await otevri(tester, (x) => v = x);
      await tester.tap(find.byKey(const ValueKey('po-smazani-smazat')));
      await pumpni(tester);
      expect(
        find.byKey(const ValueKey('po-smazani-potvrzeni')),
        findsOneWidget,
      );
      // Zpět ⇒ návrat do nabídky, nic smazáno.
      await tester.tap(find.byKey(const ValueKey('po-smazani-potvrzeni-zpet')));
      await pumpni(tester);
      await tester.runAsync(() async {
        expect(await vKarantene(), 1);
      });
      expect(existuje(_citelny), isTrue);
      expect(find.byKey(const ValueKey('po-smazani-zbytek')), findsOneWidget);
      // Smazat + potvrdit ⇒ pryč (i nečitelný), živá fronta zůstává.
      await tester.tap(find.byKey(const ValueKey('po-smazani-smazat')));
      await pumpni(tester);
      await tester
          .tap(find.byKey(const ValueKey('po-smazani-potvrzeni-smazat')));
      await pumpni(tester);
      expect(v, isTrue);
      await tester.runAsync(() async {
        expect(await vKarantene(), 0);
      });
      expect(existuje(_citelny), isFalse);
      expect(existuje(_necitelny), isFalse);
      expect(existuje(SyaiKlice.souborFronta), isTrue,
          reason: '⛔ jen soubory zachrana_*',);
    });

    testWidgets('b2_ulozit_kopii_nic_nesmaze_a_vrati_se_2026_11_05',
        (tester) async {
      await tester.runAsync(() async {
        await karantena();
        await syai();
      });
      final ulozeni = _FalesneUlozeni();
      bool? v;
      await otevri(tester, (x) => v = x, ulozeni: ulozeni);
      await tester.tap(find.byKey(const ValueKey('po-smazani-ulozit')));
      await pumpni(tester);
      await tester.runAsync(() async {
        expect(await vKarantene(), 1, reason: 'uložení ⛔ maže');
      });
      expect(existuje(_citelny), isTrue);
      expect(v, isNull, reason: 'dialog pořád čeká na volbu');
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('C — smazání účtu', () {
    test('b2_my_data_nemaze_frontu_syai_bez_ptani_2026_11_05', () {
      final src = File('lib/presentation/pages/settings/my_data_page.dart')
          .readAsStringSync();
      expect(src.contains('_smazZachranuSyai('), isFalse,
          reason: '⛔ automatické smazání odložené fronty',);
      final ucet = src.indexOf('_api.deleteAccount(password: password)');
      final nabidka = src.indexOf('nabidnoutUklidPoSmazaniUctu(');
      expect(ucet, greaterThan(0));
      expect(nabidka, greaterThan(ucet),
          reason: 'nabídka AŽ po smazání účtu na serveru',);
    });
  });
}

Future<void> pumpni(WidgetTester tester) async {
  for (var i = 0; i < 8; i++) {
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 5)),
    );
    await tester.pump(const Duration(milliseconds: 50));
  }
}
