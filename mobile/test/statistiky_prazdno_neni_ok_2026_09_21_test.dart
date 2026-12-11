/// ════════════════════════════════════════════════════════════════════════
/// „D1-3: statistiky bez dat mizí beze slova (`SizedBox.shrink()`)"
/// (backlog, balíček B2, 21. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// 11. 9. 2026 dostala obrazovka Statistiky kartu „Co tu zatím není", která
/// přizná chybějící sekce — ⛔ ale jen tři z pěti (TIR trend, IOB × CGM,
/// Stres × CGM). ISF a „Průměrné dávkování dle kategorie" pod ní pořád
/// mizely beze slova, a karta neuměla rozlišit „nenačetlo se ze serveru" od
/// „zatím nemám data" — přesně tu záměnu, kvůli které vznikla.
///
/// Pravidlo projektu: prázdno ⛔ NESMÍ vypadat jako „vše v pořádku".
///
/// ⭐ B2-d (21. 9. odpoledne): funkce už nebere `loadFailed` + počty, ale
/// per sekci TŘI STAVY (`ok` / `empty` / `failed`) + počet — služba totiž
/// chyby přestala polykat. Testy tady zůstávají tytéž (jen přemapované);
/// třístavové chování per sekci hlídá
/// `test/statistiky_tri_stavy_2026_09_21c_test.dart`.
///
/// CO SE HLÍDÁ (nad čistou funkcí `chybejiciSekceStatistik`)
///   1. Když je všeho dost, karta se nekreslí (prázdný seznam) — jediný
///      povolený případ ticha.
///   2. Každá z šesti sekcí má svůj řádek, když jí chybí data — včetně ISF a
///      dávkování dle kategorie (ty dřív chyběly) a přehledu glykémie.
///   3. Důvod nese POKROK („zatím jich je 3"), ne jen „chybí".
///   4. Prahy jsou tytéž, kterými se sekce zapínají (5 bodů, 10 párování):
///      přesně na prahu se sekce ukáže, takže řádek NESMÍ být.
///   5. Všechno `failed` ⇒ jeden společný řádek s pravou příčinou a ⛔ žádné
///      „zatím nemáte dost naměřeno".
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `isfEstimates == 0` odstraněno → test 2.
///   * práh `iobCgmPoints < 5` změněn na `<= 5` → test 4.
///   * `loadFailed` ignorováno → test 5.
///   * pokrok `$iobCgmPoints` nahrazen textem bez čísla → test 3.
///
///     cd mobile && flutter test test/statistiky_prazdno_neni_ok_2026_09_21_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/statistics_service.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';

void main() {
  /// Server odpověděl; [pocet] rozhodne, jestli je sekce nad prahem.
  StavSekce odpovedel(int pocet) => (
        vysledek: pocet > 0 ? StatsOutcome.ok : StatsOutcome.empty,
        pocet: pocet,
      );

  List<(String, String)> vse({
    bool loadFailed = false,
    bool cgmStatsLoaded = true,
    int dailyTirDays = 7,
    int iobCgmPoints = 50,
    int stressCgmPoints = 40,
    int isfEstimates = 3,
    int mealDoseCategories = 2,
  }) {
    if (loadFailed) {
      const selhalo = (vysledek: StatsOutcome.failed, pocet: 0);
      return chybejiciSekceStatistik(
        cgmStats: selhalo,
        dailyTir: selhalo,
        iobCgm: selhalo,
        stressCgm: selhalo,
        isf: selhalo,
        mealDose: selhalo,
      );
    }
    return chybejiciSekceStatistik(
      cgmStats: odpovedel(cgmStatsLoaded ? 3800 : 0),
      dailyTir: odpovedel(dailyTirDays),
      iobCgm: odpovedel(iobCgmPoints),
      stressCgm: odpovedel(stressCgmPoints),
      isf: odpovedel(isfEstimates),
      mealDose: odpovedel(mealDoseCategories),
    );
  }

  test('všeho dost ⇒ karta se nekreslí (jediné povolené ticho)', () {
    expect(vse(), isEmpty);
  });

  test('každá sekce má svůj řádek, když jí chybí data', () {
    final radky = vse(
      cgmStatsLoaded: false,
      dailyTirDays: 0,
      iobCgmPoints: 3,
      stressCgmPoints: 2,
      isfEstimates: 0,
      mealDoseCategories: 0,
    );
    final nazvy = radky.map((r) => r.$1).toList();

    expect(radky, hasLength(6));
    expect(nazvy, contains(contains('Glykémie — přehled')));
    expect(nazvy, contains(contains('TIR trend')));
    expect(nazvy, contains(contains('IOB × Glykémie')));
    expect(nazvy, contains(contains('Stres × Glykémie')));
    // ⭐ Tyhle dvě do 21. 9. mizely beze slova.
    expect(nazvy, contains(contains('ISF')));
    expect(nazvy, contains(contains('dle kategorie')));
  });

  test('důvod nese pokrok — číslo, ne jen „chybí"', () {
    final radky = vse(iobCgmPoints: 3, stressCgmPoints: 7);
    final iob = radky.firstWhere((r) => r.$1.contains('IOB'));
    final stres = radky.firstWhere((r) => r.$1.contains('Stres'));

    expect(iob.$2, contains('zatím jich je 3'));
    expect(stres.$2, contains('zatím jich je 7'));
  });

  test('prahy sedí se zapnutím sekcí: přesně na prahu řádek NENÍ', () {
    // Sekce se zapínají `>= 5` resp. `>= 10` (insulin_statistics_page.dart).
    expect(vse(iobCgmPoints: 5), isEmpty);
    expect(vse(iobCgmPoints: 4), hasLength(1));
    expect(vse(stressCgmPoints: 10), isEmpty);
    expect(vse(stressCgmPoints: 9), hasLength(1));
    expect(vse(dailyTirDays: 1), isEmpty);
    expect(vse(isfEstimates: 1), isEmpty);
    expect(vse(mealDoseCategories: 1), isEmpty);
  });

  test('nenačetlo se ze serveru ⇒ pravá příčina, ⛔ ne „zatím nemáte data"', () {
    final radky = vse(loadFailed: true);

    expect(radky, hasLength(1), reason: 'jeden společný řádek, ne šest výčitek');
    expect(radky.single.$2, contains('nenačetly se'));
    for (final r in radky) {
      expect(r.$2, isNot(contains('zatím jich je')),
          reason: 'lež o příčině: data možná jsou, jen nedorazila',);
    }
  });
}
