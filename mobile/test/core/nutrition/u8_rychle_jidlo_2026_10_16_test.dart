// 🍽️ U8-0 / U8-1 (16. 10. 2026): jedno číslo sacharidů z ručního zadání
// nebo z potvrzeného odhadu AI.
//
// Modelová situace: AI navrhne „Knedlík 4 ks — 48 g" a „Svíčková omáčka
// 1 porce — 15,5 g". Uživatel snědl 3 knedlíky ⇒ 36 + 15,5 = 51,5 g.
// ⭐ Číslo na obrazovce = číslo pro kalkulačku (zaokrouhleno na 0,1 g).
//
// Dnes (na 1db8bf46) padá: `lib/core/nutrition/rychle_jidlo.dart`
// neexistuje (kompilace).
//
//     .\scripts\gb.ps1 mobil

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/nutrition/rychle_jidlo.dart';

Map<String, Object?> _doc(List<Map<String, Object?>> items) => {
      'format': kFormatKatalogu,
      'version': kVerzeKatalogu,
      'items': items,
    };

void main() {
  test('rozsah_sacharidu_0_az_500_2026_10_16', () {
    expect(zkontrolovatSacharidy(null), ChybaSacharidu.chybi);
    expect(zkontrolovatSacharidy(0), ChybaSacharidu.mimoRozsah);
    expect(zkontrolovatSacharidy(-5), ChybaSacharidu.mimoRozsah);
    expect(zkontrolovatSacharidy(500.1), ChybaSacharidu.mimoRozsah);
    expect(zkontrolovatSacharidy(double.nan), ChybaSacharidu.mimoRozsah);
    expect(zkontrolovatSacharidy(0.1), isNull);
    expect(zkontrolovatSacharidy(500), isNull);
  });

  test('porce_prepocet_a_soucet_presne_jako_na_obrazovce_2026_10_16', () {
    final radky = rozebratNavrhAi(
      _doc([
        {'name': 'Knedlík', 'portion': 4, 'unit': 'ks', 'carbs_g': 48},
        {'name': 'Svíčková omáčka', 'portion': 1, 'unit': 'porce', 'carbs_g': 15.5},
      ]),
    );
    final polozky = [for (final r in radky) r.polozka!];
    polozky[0] = polozky[0].copyWith(porce: 3);
    expect(polozky[0].sacharidy, 36);
    final s = soucetSacharidu(polozky);
    expect(s.chyba, isNull);
    expect(s.gramy, 51.5);
    expect(cisloSacharidu(s.gramy!), '51,5');
  });

  test('zaokrouhleni_na_desetiny_stejne_cislo_vsude_2026_10_16', () {
    final p = rozebratNavrhAi(
      _doc([
        {'name': 'Rýže', 'portion': 3, 'unit': 'porce', 'carbs_g': 40},
      ]),
    ).single.polozka!;
    final dve = p.copyWith(porce: 2);
    expect(dve.sacharidy, 26.7); // 26,666… ⇒ 26,7 (⛔ ne „27")
    expect(soucetSacharidu([dve]).gramy, 26.7);
    expect(cisloSacharidu(26.7), '26,7');
    expect(cisloSacharidu(40), '40');
  });

  test('nezname_sacharidy_neni_nula_2026_10_16', () {
    final radky = rozebratNavrhAi(
      _doc([
        {'name': 'Pivo', 'portion': 500, 'unit': 'ml', 'carbs_g': null},
        {'name': 'Rohlík', 'portion': 1, 'unit': 'ks', 'carbs_g': 26},
      ]),
    );
    final polozky = [for (final r in radky) r.polozka!];
    expect(soucetSacharidu(polozky).chyba, ChybaSacharidu.neznamePolozky);
    expect(soucetSacharidu(polozky).gramy, isNull);
    // Odškrtnutá položka se nepočítá.
    polozky[0] = polozky[0].copyWith(zahrnuta: false);
    expect(soucetSacharidu(polozky).gramy, 26);
    expect(
      soucetSacharidu([polozky[0]]).chyba,
      ChybaSacharidu.zadnaPolozka,
    );
  });

  test('neplatna_polozka_zustane_s_duvodem_2026_10_16', () {
    final radky = rozebratNavrhAi(
      _doc([
        {'name': 'X', 'portion': 1, 'unit': 'ks', 'carbs_g': 10}, // krátký název
        {'name': 'Banán', 'portion': 1, 'unit': 'ks', 'carbs_g': 23},
      ]),
    );
    expect(radky.length, 2);
    expect(radky[0].polozka, isNull);
    expect(radky[0].chyba, isNotNull);
    expect(radky[0].nazevZeVstupu, 'X');
    expect(radky[1].polozka?.nazev, 'Banán');
  });

  test('odhad_v_nazvu_2026_10_16', () {
    final p = rozebratNavrhAi(
      _doc([
        {'name': 'Guláš (odhad)', 'portion': 1, 'unit': 'porce', 'carbs_g': 30},
      ]),
    ).single.polozka!;
    expect(p.jeOdhad, isTrue);
  });

  group('R2 položka katalogu za celé jídlo', () {
    test('jedna_polozka_je_ona_sama_se_snedenou_porci_2026_10_16', () {
      final p = rozebratNavrhAi(
        _doc([
          {
            'name': 'Knedlík',
            'portion': 4,
            'unit': 'ks',
            'portion_grams': 200,
            'carbs_g': 48,
            'kcal': 400,
          },
        ]),
      ).single.polozka!.copyWith(porce: 2);
      final k = polozkaKataloguZOdhadu([p])!;
      expect(k.nazev, 'Knedlík');
      expect(k.porce, 2);
      expect(k.jednotka, 'ks');
      expect(k.sacharidy, 24);
      expect(k.gramyPorce, 100);
      expect(k.kcal, 200);
    });

    test('vic_polozek_soucty_a_nezname_zustane_null_2026_10_16', () {
      final polozky = [
        for (final r in rozebratNavrhAi(
          _doc([
            {'name': 'Svíčková', 'portion': 1, 'unit': 'porce', 'carbs_g': 15, 'kcal': 300},
            {'name': 'Knedlík', 'portion': 4, 'unit': 'ks', 'carbs_g': 48},
          ]),
        ))
          r.polozka!,
      ];
      final k = polozkaKataloguZOdhadu(polozky)!;
      expect(k.nazev, 'Svíčková + Knedlík');
      expect(k.porce, 1);
      expect(k.jednotka, 'porce');
      expect(k.sacharidy, 63);
      expect(k.kcal, isNull); // knedlík kcal nezná ⇒ ⛔ ne 300
      expect(k.sacharidy, soucetSacharidu(polozky).gramy);
    });

    test('nic_zahrnuto_nic_do_katalogu_2026_10_16', () {
      final p = rozebratNavrhAi(
        _doc([
          {'name': 'Banán', 'portion': 1, 'unit': 'ks', 'carbs_g': 23},
        ]),
      ).single.polozka!.copyWith(zahrnuta: false);
      expect(polozkaKataloguZOdhadu([p]), isNull);
    });

    test('dlouhy_slozeny_nazev_zkracen_2026_10_16', () {
      final n = nazevSlozenehoJidla(List.filled(20, 'Velmi dlouhý název'));
      expect(n.runes.length, lessThanOrEqualTo(kNazevMax));
    });
  });
}
