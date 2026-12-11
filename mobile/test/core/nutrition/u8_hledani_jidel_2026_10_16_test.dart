// 🔎 U8-2 / U8-3 (16. 10. 2026): hledání jídla v MÉM katalogu.
//
// Modelová situace: v katalogu je „Svíčková na smetaně". Uživatel píše
// „svickova" (bez diakritiky) nebo „smetane svickova" (jiné pořadí) —
// dřív Quick Add nenašel nic (`name.toLowerCase().contains(q)`).
//
// Dnes (na 1db8bf46) padá: `lib/core/nutrition/hledani_jidel.dart`
// neexistuje (kompilace) a `QuickAddState.filteredMeals` diakritiku
// nerozlišuje → „svickova" nenajde „Svíčková".
//
//     .\scripts\gb.ps1 mobil

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/nutrition/hledani_jidel.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_state.dart';

MealEntity _j(int id, String nazev, {bool oblibene = false}) => MealEntity(
      id: id,
      name: nazev,
      defaultPortionUnit: 'porce',
      defaultPortionValue: 1,
      isFavorite: oblibene,
      carbsGrams: 50,
    );

void main() {
  group('U8-2 normalizace a Quick Add', () {
    test('normalizace_bez_diakritiky_a_interpunkce_2026_10_16', () {
      expect(normalizovatNazev('Svíčková  na smetaně!'), 'svickova na smetane');
      expect(normalizovatNazev('ŘÍZEK, Kuřecí'), 'rizek kureci');
      expect(normalizovatNazev('Müsli (odhad)'), 'musli odhad');
    });

    test('odpovida_hledani_slova_v_libovolnem_poradi_2026_10_16', () {
      expect(odpovidaHledani('Svíčková na smetaně', 'svickova'), isTrue);
      expect(odpovidaHledani('Svíčková na smetaně', 'smetane svick'), isTrue);
      expect(odpovidaHledani('Svíčková na smetaně', 'gulas'), isFalse);
      expect(odpovidaHledani('Cokoli', '   '), isTrue);
    });

    test('quick_add_hleda_bez_diakritiky_2026_10_16', () {
      final stav = QuickAddState(
        meals: [_j(1, 'Svíčková na smetaně'), _j(2, 'Guláš')],
        searchQuery: 'svickova',
      );
      expect(stav.filteredMeals.map((m) => m.id), [1]);
    });

    test('quick_add_nadmnozina_drivejsiho_contains_2026_10_16', () {
      // Co dřív našel `contains`, najde i nové hledání.
      final jidla = [_j(1, 'Rohlík celozrnný'), _j(2, 'Rohlíček'), _j(3, 'Chléb')];
      for (final q in ['rohl', 'Rohlík', 'zrn', 'ík cel']) {
        final driv = jidla
            .where((m) => m.name.toLowerCase().contains(q.toLowerCase()))
            .map((m) => m.id)
            .toSet();
        final ted = QuickAddState(meals: jidla, searchQuery: q)
            .filteredMeals
            .map((m) => m.id)
            .toSet();
        expect(ted.containsAll(driv), isTrue, reason: q);
      }
    });
  });

  group('U8-2 podobná jídla', () {
    final katalog = [
      _j(1, 'Svíčková'),
      _j(2, 'Brambory'),
      _j(3, 'Kuřecí řízek'),
      _j(4, 'Rohlík celozrnný'),
      _j(5, 'Rizoto'),
    ];

    test('svickova_s_knedlikem_najde_svickovou_2026_10_16', () {
      final p = podobnaJidla('svíčková s knedlíkem', katalog);
      expect(p.map((x) => x.jidlo.id), [1]);
    });

    test('ceske_koncovky_svickovou_2026_10_16', () {
      final p = podobnaJidla('svíčkovou', katalog);
      expect(p.map((x) => x.jidlo.id), [1]);
    });

    test('priloha_sama_neni_shoda_s_celym_jidlem_2026_10_16', () {
      final p = podobnaJidla('kuřecí řízek s bramborem', katalog);
      // „Kuřecí řízek" ano (2 ze 3 slov), „Brambory" sama ne (1 ze 3).
      expect(p.map((x) => x.jidlo.id), [3]);
    });

    test('cast_nazvu_rohlik_2026_10_16', () {
      final p = podobnaJidla('rohlík', katalog);
      expect(p.map((x) => x.jidlo.id), [4]);
    });

    test('rizek_neni_rizoto_a_cisla_se_ignoruji_2026_10_16', () {
      expect(podobnaJidla('2 x 100 g rizek', katalog).map((x) => x.jidlo.id),
          isNot(contains(5)),
      );
      expect(podobnaJidla('100 g', katalog), isEmpty);
    });
  });

  group('U8-3 názvy pro AI a ověření shody', () {
    test('jen_nazvy_strop_oblibena_a_caste_prvni_2026_10_16', () {
      final katalog = [
        for (var i = 1; i <= 250; i++) _j(i, 'Jídlo $i'),
        _j(300, 'Oblíbené', oblibene: true),
        _j(301, 'Odkaz https://x.cz'), // ⛔ odkaz se neposílá
        _j(302, 'Jídlo 1'), // duplicita názvu
      ];
      final nazvy = nazvyProAi(katalog, pocetZaznamu: const {7: 9, 8: 3});
      expect(nazvy.length, kMaxNazvuProAi);
      expect(nazvy.first, 'Oblíbené');
      expect(nazvy[1], 'Jídlo 7');
      expect(nazvy[2], 'Jídlo 8');
      expect(nazvy.where((n) => n == 'Jídlo 1').length, lessThanOrEqualTo(1));
      expect(nazvy.any((n) => n.contains('https')), isFalse);
    });

    test('dlouhy_nazev_zkracen_na_80_2026_10_16', () {
      final dlouhy = 'Á' * 100;
      final n = nazvyProAi([_j(1, dlouhy)]);
      expect(n.single.runes.length, kMaxDelkaNazvuProAi);
    });

    test('shoda_overena_jen_kdyz_byla_odeslana_a_existuje_2026_10_16', () {
      final katalog = [_j(1, 'Svíčková na smetaně'), _j(2, 'Guláš')];
      final odeslano = nazvyProAi(katalog);
      expect(
        overitShoduKatalogu('svíčková NA smetaně', odeslano, katalog)?.id,
        1,
      );
      // ⛔ nevěřit slepě: AI vymyslela název, který nedostala
      expect(overitShoduKatalogu('Svíčková', odeslano, katalog), isNull);
      // název nebyl v odeslaném seznamu (přibyl až potom)
      expect(
        overitShoduKatalogu('Guláš', const ['Svíčková na smetaně'], katalog),
        isNull,
      );
      // jídlo mezitím z katalogu zmizelo
      expect(
        overitShoduKatalogu('Guláš', odeslano, [katalog.first]),
        isNull,
      );
      expect(overitShoduKatalogu(null, odeslano, katalog), isNull);
      expect(overitShoduKatalogu('  ', odeslano, katalog), isNull);
    });
  });
}
