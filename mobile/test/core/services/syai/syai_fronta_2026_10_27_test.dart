// 🔌 SYAI (vlna Syai + R1 + Tvůj server, S1, 27. 10. 2026): fronta měření
// Syai — rozsah a čas JAKO DEXCOM (K-VLNA-5), fronta JEN PŘIDÁVÁNÍ + kurzor
// (⛔ destruktivní výběr, K-VLNA-4).
//
// „Dnes spadne → po opravě projde": před S1 soubor `syai_fronta.dart`
// neexistoval (test se nezkompiluje); po S1 projde.
//
// Čistá logika nad dočasnou složkou — žádný Android, Drift ani síť.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';

final DateTime ted = DateTime(2026, 10, 27, 3, 0);

/// Jeden řádek fronty přesně v tom tvaru, jaký píše Kotlin přijímač.
String radek({
  required int dateMs,
  required num sgv,
  required int prijato,
  String? odesilatel,
  String? podpis = 'aa',
  String? direction = 'Flat',
}) =>
    jsonEncode(<String, Object?>{
      'date': dateMs,
      'sgv': sgv,
      if (direction != null) 'direction': direction,
      'odesilatel': odesilatel,
      'podpis_sha256': podpis,
      'prijato': prijato,
    });

int minutyZpet(int m) =>
    ted.subtract(Duration(minutes: m)).millisecondsSinceEpoch;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory dir;

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('syai_fronta_');
  });

  tearDown(() async {
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  File fronta([String jmeno = SyaiKlice.souborFronta]) =>
      File('${dir.path}${Platform.pathSeparator}$jmeno');

  Future<void> zapis(List<String> radky, {String? jmeno}) async {
    await fronta(jmeno ?? SyaiKlice.souborFronta)
        .writeAsString('${radky.join('\n')}\n', mode: FileMode.append);
  }

  group('rozsah a čas — STEJNÁ pravidla jako Dexcom / server (K-VLNA-5)', () {
    test('syai_rozsah_jako_dexcom_2026_10_27', () async {
      // 0,5–40 mmol/L: mg/dL / 18,0 (JEDNA konstanta mobilu — rozhodnutí
      // majitele 27. 10. 2026; dřív 18,0182 ⇒ 9 mg/dL bylo 0,4995 ⇒ mimo).
      // 9 mg/dL = 0,5 ⇒ v rozsahu (mez včetně, jako Dexcom); 10 = 0,556;
      // 720 = 40,0 ⇒ v rozsahu; 721 = 40,06 ⇒ mimo.
      await zapis(<String>[
        radek(dateMs: minutyZpet(30), sgv: 9, prijato: 1),
        radek(dateMs: minutyZpet(25), sgv: 10, prijato: 2),
        radek(dateMs: minutyZpet(20), sgv: 720, prijato: 3),
        radek(dateMs: minutyZpet(15), sgv: 721, prijato: 4),
        radek(dateMs: minutyZpet(10), sgv: 0, prijato: 5),
        radek(dateMs: minutyZpet(5), sgv: -40, prijato: 6),
      ]);
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.polozky.map((p) => p.sgvMgdl).toList(), <double>[9, 10, 720]);
      expect(d.zahozenoRozsah, 3);
      // Odmítnuté se znovu nečtou — kurzor jde přes VŠECHNY přečtené řádky.
      expect(d.novyKurzor, 6);
    });

    test('syai_rozsah_konstanty_shodne_s_dexcomem_a_serverem_2026_10_27', () {
      // Jedno pravidlo na třech místech — kdyby se rozešlo, test spadne.
      expect(SyaiKlice.minMmol, 0.5);
      expect(SyaiKlice.maxMmol, 40.0);
      final dexcom =
          File('lib/core/services/dexcom_share_service.dart').readAsStringSync();
      expect(dexcom, contains('mmol < 0.5 || mmol > 40.0'));
      final server = File('../backend/schemas/glucose.py').readAsStringSync();
      expect(server, contains('ge=0.5, le=40.0'));
      expect(server, contains('MAX_FUTURE_GLUCOSE_SKEW = timedelta(minutes=15)'));
      expect(SyaiKlice.maxPosunDoBudoucnosti, const Duration(minutes: 15));
    });

    test('syai_budouci_cas_nad_15_min_odmitnut_2026_10_27', () async {
      final za14 = ted.add(const Duration(minutes: 14)).millisecondsSinceEpoch;
      final za16 = ted.add(const Duration(minutes: 16)).millisecondsSinceEpoch;
      final rok2099 = DateTime(2099).millisecondsSinceEpoch;
      await zapis(<String>[
        radek(dateMs: za14, sgv: 100, prijato: 1),
        radek(dateMs: za16, sgv: 100, prijato: 2),
        radek(dateMs: rok2099, sgv: 100, prijato: 3),
      ]);
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.polozky, hasLength(1));
      expect(d.polozky.single.dateMs, za14);
      expect(d.zahozenoBudoucnost, 2);
    });

    test('syai_prevod_mgdl_na_mmol_a_klic_idempotence_2026_10_27', () async {
      final dateMs = minutyZpet(5) + 789; // ms se ořízne na sekundu
      await zapis(<String>[radek(dateMs: dateMs, sgv: 54, prijato: 1)]);
      final p = (await SyaiFronta.vyber(dir: dir, ted: ted)).polozky.single;
      expect(p.hodnotaMmol, closeTo(54 / 18.0, 1e-9));
      expect(p.idempotencyKey, 'syai_${dateMs ~/ 1000}');
      expect(p.cas.millisecondsSinceEpoch, (dateMs ~/ 1000) * 1000);
      expect(p.direction, 'Flat');
    });
  });

  group('fronta jen přidávání + kurzor (K-VLNA-4)', () {
    test('syai_vyber_frontu_nemeni_2026_10_27', () async {
      await zapis(<String>[
        radek(dateMs: minutyZpet(10), sgv: 100, prijato: 1),
        radek(dateMs: minutyZpet(5), sgv: 110, prijato: 2),
      ]);
      final pred = await fronta().readAsBytes();
      await SyaiFronta.vyber(dir: dir, ted: ted);
      await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: 1);
      expect(await fronta().readAsBytes(), pred,
          reason: '⛔ destruktivní výběr — Dart frontu nesmí měnit',);
    });

    test('syai_kurzor_vrati_jen_novejsi_2026_10_27', () async {
      await zapis(<String>[
        radek(dateMs: minutyZpet(15), sgv: 100, prijato: 10),
        radek(dateMs: minutyZpet(10), sgv: 110, prijato: 11),
        radek(dateMs: minutyZpet(5), sgv: 120, prijato: 12),
      ]);
      final d = await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: 11);
      expect(d.polozky.map((p) => p.sgvMgdl), <double>[120]);
      expect(d.novyKurzor, 12);
      final nic = await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: 12);
      expect(nic.jePrazdna, isTrue);
      expect(nic.novyKurzor, isNull);
    });

    test('syai_backfill_starsiho_mereni_se_neztrati_2026_10_27', () async {
      // Kurzor jde podle PŘIJETÍ, ne podle času měření ⇒ pozdě doručené
      // starší měření (výpadek appky Syai) se převezme.
      await zapis(<String>[
        radek(dateMs: minutyZpet(5), sgv: 120, prijato: 20),
      ]);
      final prvni = await SyaiFronta.vyber(dir: dir, ted: ted);
      await zapis(<String>[
        radek(dateMs: minutyZpet(40), sgv: 90, prijato: 21),
      ]);
      final druha =
          await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: prvni.novyKurzor);
      expect(druha.polozky.map((p) => p.sgvMgdl), <double>[90]);
    });

    test('syai_neuplny_posledni_radek_pocka_2026_10_27', () async {
      await zapis(<String>[radek(dateMs: minutyZpet(10), sgv: 100, prijato: 1)]);
      // Kotlin právě píše: řádek bez koncového '\n'.
      final nedopsany = radek(dateMs: minutyZpet(5), sgv: 110, prijato: 2);
      await fronta().writeAsString(
        nedopsany.substring(0, nedopsany.length - 5),
        mode: FileMode.append,
      );
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.polozky.map((p) => p.sgvMgdl), <double>[100]);
      expect(d.novyKurzor, 1, reason: 'neúplný řádek kurzor nepředběhne');
      expect(d.zahozenoTvar, 0);
      // Dopsáno ⇒ příště se přečte celý.
      await fronta().writeAsString(
        '${nedopsany.substring(nedopsany.length - 5)}\n',
        mode: FileMode.append,
      );
      final dal = await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: 1);
      expect(dal.polozky.map((p) => p.sgvMgdl), <double>[110]);
    });

    test('poskozena_fronta_syai_nespadne_2026_10_27', () async {
      await fronta().writeAsBytes(<int>[
        ...utf8.encode('{nesmysl\n'),
        0xff, 0xfe, 0x0a, // ne-UTF-8 bajty
        ...utf8.encode('[1,2,3]\n'),
        ...utf8.encode('{"date":"x","sgv":100,"prijato":3}\n'),
        ...utf8.encode('${radek(dateMs: minutyZpet(5), sgv: 100, prijato: 4)}\n'),
      ]);
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.polozky, hasLength(1), reason: 'platný řádek projde');
      expect(d.zahozenoTvar, 4);
    });

    test('chybejici_fronta_prazdna_davka_2026_10_27', () async {
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.jePrazdna, isTrue);
      expect(d.novyKurzor, isNull);
    });

    test('syai_dva_dily_fronty_po_otoceni_2026_10_27', () async {
      // Kotlin otočil díl: starší řádky jsou ve `fronta.1.jsonl`.
      await zapis(
        <String>[
          radek(dateMs: minutyZpet(15), sgv: 100, prijato: 1),
          radek(dateMs: minutyZpet(10), sgv: 110, prijato: 2),
        ],
        jmeno: SyaiKlice.souborFrontaStara,
      );
      await zapis(<String>[
        radek(dateMs: minutyZpet(5), sgv: 120, prijato: 3),
      ]);
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.polozky.map((p) => p.sgvMgdl), <double>[100, 110, 120]);
      expect(d.novyKurzor, 3);
    });

    test('syai_duplicitni_mereni_jednou_2026_10_27', () async {
      // Syai posílá i starší body znovu (pole `data`) ⇒ v dávce jednou.
      final t = minutyZpet(5);
      await zapis(<String>[
        radek(dateMs: t, sgv: 100, prijato: 1),
        radek(dateMs: t + 300, sgv: 100, prijato: 2), // tatáž sekunda
        radek(dateMs: t, sgv: 100, prijato: 3),
      ]);
      final d = await SyaiFronta.vyber(dir: dir, ted: ted);
      expect(d.polozky, hasLength(1));
      expect(d.duplicit, 2);
    });

    test('syai_dva_izolaty_fronta_kazde_mereni_jednou_2026_10_27', () async {
      // FGS × WorkManager čtou frontu naráz. Každý zapíše svou dávku (do DB
      // podle `idempotency_key` = upsert) a posune kurzor JEN NAHORU.
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      await zapis(<String>[
        for (var i = 0; i < 6; i++)
          radek(dateMs: minutyZpet(30 - i * 5), sgv: 100 + i, prijato: i + 1),
      ]);
      final k0 = SyaiFronta.kurzor(prefs);
      final a = await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: k0);
      // Mezitím Kotlin přidal další měření a druhý izolát čte se STEJNÝM
      // (starým) kurzorem.
      await zapis(<String>[
        radek(dateMs: minutyZpet(1), sgv: 200, prijato: 7),
      ]);
      final b = await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: k0);

      // „DB" = mapa podle idempotency_key (upsert).
      final db = <String, double>{
        for (final p in <SyaiPolozka>[...a.polozky, ...b.polozky])
          p.idempotencyKey: p.sgvMgdl,
      };
      expect(db, hasLength(7), reason: 'každé měření přesně jednou');

      // Pomalejší izolát ukládá kurzor POZDĚJI a MENŠÍ — nesmí ho stáhnout.
      expect(await SyaiFronta.posunKurzor(prefs, b.novyKurzor!), 7);
      expect(await SyaiFronta.posunKurzor(prefs, a.novyKurzor!), 7);
      expect(SyaiFronta.kurzor(prefs), 7);
      expect(
        (await SyaiFronta.vyber(dir: dir, ted: ted, kurzor: 7)).jePrazdna,
        isTrue,
      );
    });
  });
}
