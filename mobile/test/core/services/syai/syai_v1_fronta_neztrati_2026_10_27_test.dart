// 🔌 SYAI — V-1 🟠 (KONTROLA vlny Syai, 27. 10. 2026): fronta Syai se už
// NEOTÁČÍ bez ohledu na kurzory. Majitel: „dulezite je hlavne nikdy o zadna
// data neprijit".
//
// Modelová situace z KONTROLY §2: server nedostupný 48 h, appka neotevřená
// (kurzor pushe ani DB se nehne), Syai posílá à 5 min zprávu s posledními
// 12 body (~1 h). Dřív: každý bod každé zprávy jako nový řádek, 2 díly
// × 200 kB ⇒ díl vydržel ~3,7 h a měření starší než ~7 h zmizela.
//
// „Dnes spadne → po opravě projde":
//   * kontrakt Kotlin: přijímač dřív neměl paměť připsaných `date`
//     (`pripsano.txt`) a otáčel VŽDY na `fronta.1.jsonl` (= smazání
//     předchozího dílu) ⇒ kontrakt níž spadne;
//   * Dart: `SyaiFronta.vyber` dřív četl jen `fronta.jsonl` + `fronta.1.jsonl`
//     ⇒ měření v `fronta.2.jsonl` … by nevrátil; `uklidDilu`, `cislaDilu` ani
//     `diagnostika` neexistovaly (test se nezkompiluje).
//
// Simulace přijímače níž je PŘESNÁ kopie pravidel `SyaiBroadcastReceiver.kt`
// (paměť `date`, otočení na N+1, ⛔ mazání); kontrakt hlídá, že Kotlin ta
// pravidla opravdu má.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_krok_pozadi.dart';

const String _kt =
    'android/app/src/main/kotlin/com/glucobite/mobile/SyaiBroadcastReceiver.kt';

/// Dart kopie pravidel Kotlin přijímače (jen to, co rozhoduje o ztrátě).
class _Prijimac {
  _Prijimac(this.dir);

  final Directory dir;
  int _posledniPrijato = 0;

  File _f(String j) => File('${dir.path}${Platform.pathSeparator}$j');

  List<int> _pamet() {
    final f = _f(SyaiKlice.souborPripsano);
    if (!f.existsSync()) return <int>[];
    return f
        .readAsStringSync()
        .split('\n')
        .map((r) => int.tryParse(r.trim()))
        .whereType<int>()
        .toList();
  }

  int _nejvyssiDil() {
    var max = 0;
    for (final e in dir.listSync()) {
      final n = SyaiFronta.cisloDilu(e.uri.pathSegments.last);
      if (n != null && n > max) max = n;
    }
    return max;
  }

  /// Jedna zpráva Syai: [body] = (date ms, sgv).
  void zprava(List<({int date, int sgv})> body, DateTime ted) {
    final pamet = _pamet();
    final videno = pamet.toSet();
    final radky = StringBuffer();
    for (final b in body) {
      if (videno.contains(b.date)) continue; // V-1 (a)
      final t = ted.millisecondsSinceEpoch;
      _posledniPrijato = t > _posledniPrijato ? t : _posledniPrijato + 1;
      radky.writeln(jsonEncode(<String, Object?>{
        'date': b.date,
        'sgv': b.sgv,
        'direction': 'Flat',
        'odesilatel': 'com.syai.tag',
        'podpis_sha256': 'aa',
        'prijato': _posledniPrijato,
      },),);
      videno.add(b.date);
      pamet.add(b.date);
    }
    if (radky.isEmpty) return;
    final fronta = _f(SyaiKlice.souborFronta);
    if (fronta.existsSync() &&
        fronta.lengthSync() > SyaiKlice.maxBajtuDiluFronty) {
      // V-1 (b): VŽDY nové číslo — ⛔ přepsat starý díl.
      fronta.renameSync(_f(SyaiFronta.jmenoDilu(_nejvyssiDil() + 1)).path);
    }
    fronta.writeAsStringSync(radky.toString(), mode: FileMode.append);
    final od = pamet.length > 2000 ? pamet.length - 2000 : 0;
    _f(SyaiKlice.souborPripsano)
        .writeAsStringSync('${pamet.sublist(od).join('\n')}\n');
  }

  /// Zpráva BEZ paměti `date` (stará Syai appka může poslat cokoli) —
  /// stres pro rotaci: každý bod jako nový řádek.
  void zpravaBezPameti(List<({int date, int sgv})> body, DateTime ted) {
    final f = _f(SyaiKlice.souborPripsano);
    if (f.existsSync()) f.deleteSync();
    zprava(body, ted);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory dir;
  setUp(() async {
    dir = await Directory.systemTemp.createTemp('syai_v1_');
  });
  tearDown(() async {
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  final start = DateTime(2026, 10, 25, 0, 0);

  /// 48 h à 5 min, každá zpráva nese posledních 12 bodů (~1 h).
  Future<Set<int>> simuluj48h(
    _Prijimac p, {
    bool bezPameti = false,
  }) async {
    final vsechna = <int>{};
    for (var i = 0; i < 48 * 12; i++) {
      final ted = start.add(Duration(minutes: 5 * i));
      final body = <({int date, int sgv})>[
        for (var k = 11; k >= 0; k--)
          if (i - k >= 0)
            (
              date: start
                  .add(Duration(minutes: 5 * (i - k)))
                  .millisecondsSinceEpoch,
              sgv: 100 + ((i - k) % 50),
            ),
      ];
      for (final b in body) {
        vsechna.add(b.date);
      }
      if (bezPameti) {
        p.zpravaBezPameti(body, ted);
      } else {
        p.zprava(body, ted);
      }
    }
    return vsechna;
  }

  group('V-1 (a)+(b): 48 h bez serveru a bez otevření appky', () {
    test(
        'server_nedostupny_48h_appka_neotevrena_12_bodu_a_5_min_0_ztracenych_2026_10_27',
        () async {
      final p = _Prijimac(dir);
      final vsechna = await simuluj48h(p);
      final konec = start.add(const Duration(hours: 48));
      // Kurzory stojí (server nedostupný, appka neotevřená) ⇒ push i DB
      // musí dostat VŠECHNA měření.
      final d = await SyaiFronta.vyber(dir: dir, ted: konec);
      expect(d.polozky.map((x) => x.dateMs).toSet(), vsechna);
      expect(vsechna.length, 576);
      // V-1 (a): každé měření ve frontě jen jednou (⇒ díl vydrží dny).
      expect(d.duplicit, 0);
    });

    test('bez_pameti_date_otaceni_nesmaze_zadny_dil_0_ztracenych_2026_10_27',
        () async {
      // Stres: paměť `date` chybí (každý bod 12× ⇒ ~1,3 MB ⇒ víc otočení).
      final p = _Prijimac(dir);
      final vsechna = await simuluj48h(p, bezPameti: true);
      final dily = await SyaiFronta.cislaDilu(dir);
      expect(dily.length, greaterThan(2), reason: 'víc než 2 díly');
      final d = await SyaiFronta.vyber(
        dir: dir,
        ted: start.add(const Duration(hours: 48)),
      );
      expect(d.polozky.map((x) => x.dateMs).toSet(), vsechna);
    });

    test('alarm_cte_nejnovejsi_i_pri_dlouhe_historii_2026_10_27', () async {
      final p = _Prijimac(dir);
      await simuluj48h(p, bezPameti: true);
      final konec = start.add(const Duration(hours: 48));
      SharedPreferences.setMockInitialValues(<String, Object>{
        SyaiKlice.prefZapnuto: true,
      });
      final prefs = await SharedPreferences.getInstance();
      final k = await nactiKrokSyai(prefs: prefs, ted: konec, dir: dir);
      expect(k.chyba, isNull);
      // Okno 12 h à 5 min = 144 bodů (+ hraniční) — ze všech dílů.
      expect(k.proAlarm.length, inInclusiveRange(143, 145));
      // Push (kurzor 0): VŠECHNO, ne jen 12 h (strop 1 000).
      expect(k.kOdeslani.length, 576);
    });
  });

  group('V-1 (b): mazání JEN dílů potvrzených OBĚMA kurzory', () {
    Future<void> dil(int n, List<int> prijato) async {
      final b = StringBuffer();
      for (final x in prijato) {
        b.writeln(jsonEncode(<String, Object?>{
          'date': x,
          'sgv': 100,
          'prijato': x,
        },),);
      }
      await File('${dir.path}/${SyaiFronta.jmenoDilu(n)}')
          .writeAsString(b.toString());
    }

    final ted = DateTime(2026, 10, 27, 12);
    final stary = ted.subtract(const Duration(days: 3)).millisecondsSinceEpoch;

    test('jen_push_bez_db_nic_nesmaze_2026_10_27', () async {
      await dil(1, [stary, stary + 1]);
      await dil(2, [stary + 2]);
      await dil(3, [stary + 3]);
      final r = await SyaiFronta.uklidDilu(
        dir: dir,
        ted: ted,
        kurzorPush: stary + 100,
        kurzorDb: null,
      );
      expect(r.smazano, 0);
      expect((await SyaiFronta.cislaDilu(dir)).length, 3);
    });

    test('oba_kurzory_za_dilem_smaze_ho_nejvyssi_nikdy_2026_10_27', () async {
      await dil(1, [stary, stary + 1]);
      await dil(2, [stary + 2]);
      await dil(3, [stary + 3]);
      final r = await SyaiFronta.uklidDilu(
        dir: dir,
        ted: ted,
        kurzorPush: stary + 100,
        kurzorDb: stary + 100,
      );
      expect(r.smazano, 2);
      expect(await SyaiFronta.cislaDilu(dir), <int>[3]);
    });

    test('jeden_radek_za_kurzorem_db_dil_zustane_2026_10_27', () async {
      await dil(1, [stary, stary + 50]);
      await dil(2, [stary + 60]);
      final r = await SyaiFronta.uklidDilu(
        dir: dir,
        ted: ted,
        kurzorPush: stary + 100,
        kurzorDb: stary + 10, // řádek stary+50 ještě není v DB
      );
      expect(r.smazano, 0);
    });

    test('cerstvy_dil_pod_24h_zustane_kvuli_alarmu_2026_10_27', () async {
      final cerstvy =
          ted.subtract(const Duration(hours: 2)).millisecondsSinceEpoch;
      await dil(1, [cerstvy]);
      await dil(2, [cerstvy + 1]);
      final r = await SyaiFronta.uklidDilu(
        dir: dir,
        ted: ted,
        kurzorPush: cerstvy + 100,
        kurzorDb: cerstvy + 100,
      );
      expect(r.smazano, 0);
    });

    test('dil_predchoziho_uctu_pod_hranici_se_nesmaze_2026_10_27', () async {
      await dil(1, [stary]);
      await dil(2, [stary + 1]);
      await dil(3, [stary + 2]);
      final r = await SyaiFronta.uklidDilu(
        dir: dir,
        ted: ted,
        kurzorPush: stary + 100,
        kurzorDb: stary + 100,
        hranice: stary + 1,
      );
      expect(r.smazano, 0);
    });

    test('pres_strop_dilu_nemaze_a_rekne_to_2026_10_27', () async {
      for (var n = 1; n <= SyaiKlice.maxDiluFronty + 2; n++) {
        await dil(n, [stary + n]);
      }
      final diag = await SyaiFronta.diagnostika(dir);
      expect(diag.starychDilu, SyaiKlice.maxDiluFronty + 2);
      expect(diag.nadLimit, isTrue);
      final r = await SyaiFronta.uklidDilu(
        dir: dir,
        ted: ted,
        kurzorPush: null,
        kurzorDb: null,
      );
      expect(r.smazano, 0);
      expect(r.nadLimit, isTrue);
    });
  });

  group('V-1 kontrakt Kotlin ↔ Dart', () {
    final kotlin = File(_kt).readAsStringSync();

    test('syai_v1_kontrakt_kotlin_dart_2026_10_27', () {
      expect(
        kotlin,
        contains('const val SOUBOR_PRIPSANO = "${SyaiKlice.souborPripsano}"'),
      );
      expect(
        kotlin,
        contains('const val PREDPONA_DILU = "${SyaiKlice.predponaDilu}"'),
      );
      expect(
        kotlin,
        contains('const val PRIPONA_DILU = "${SyaiKlice.priponaDilu}"'),
      );
      // (a) paměť připsaných `date`.
      expect(kotlin, contains('videno.contains(date)'));
      // (b) otočení VŽDY na nové číslo (⛔ přepsání `fronta.1.jsonl`).
      expect(kotlin, contains('nejvyssiCisloDilu(slozka) + 1'));
      expect(
        kotlin,
        isNot(contains('fronta.renameTo(File(slozka, SOUBOR_FRONTA_STARA))')),
      );
      // Přijímač NIKDY nemaže (maže jen Dart potvrzené díly).
      expect(kotlin, isNot(contains('.delete(')));
      // Paměť až PO připsání do fronty.
      final pripis = kotlin.indexOf('pripisDoFronty(slozka, radky.toString())');
      final pamet = kotlin.indexOf('zapisPripsano(slozka, pamet)');
      expect(pripis, greaterThan(0));
      expect(pamet, greaterThan(pripis));
    });

    test('syai_v1_uklid_uctu_maze_i_pamet_a_vsechny_dily_2026_10_27', () {
      expect(SyaiKlice.souboryKUklidu, contains(SyaiKlice.souborPripsano));
      expect(SyaiKlice.souboryKUklidu.first, SyaiKlice.souborZapnuto);
      expect(SyaiFronta.cisloDilu('fronta.12.jsonl'), 12);
      expect(SyaiFronta.cisloDilu('fronta.jsonl'), isNull);
      expect(SyaiFronta.cisloDilu('zachrana_1_fronta.3.jsonl'), isNull);
      expect(SyaiFronta.cisloDilu('fronta.01.jsonl'), isNull);
    });
  });
}
