// 🔬 VÝPOČET RYCHLOSTI ZMĚNY GLYKÉMIE — „3 proti 3" (17. 9. 2026)
//
// ⭐⭐ ČÍM SE TENHLE TEST LIŠÍ OD SVÉ PŘEDCHOZÍ PODOBY
// ---------------------------------------------------
// Do 17. 9. 2026 tenhle soubor **četl zdroják jako text** a hledal v něm
// řetězce (`dtSec >= kMinRateGapSeconds`, `inMinutes`). ⭐ Mělo to tehdy smysl:
// výpočet byl zadrátovaný uprostřed 3000řádkové metody a ⛔ nešel zavolat.
//
// 🪤 Jenže textový test hlídá **tvar řádku**, ⛔ ne to, že se počítá správně.
// Projde nad kódem, který ten řetězec obsahuje a přitom počítá nesmysl —
// a naopak spadne nad kódem, který počítá správně, jen to napsal jinak.
// ⭐⭐ PRAVIDLO: *Test, který čte zdroják, je berlička pro netestovatelný kód.
// Jakmile jde kód zavolat, berlička musí pryč — jinak brzdí i správné změny.*
//
// ⇒ 17. 9. se výpočet vytáhl do volné funkce `trendRateMmolPerMin` a tenhle
// test ji volá **skutečnými daty**.
//
// CO SE HLÍDÁ A PROČ (📊 vše doloženo měřením, ⛔ nic odhadem)
// -----------------------------------------------------------
// 📊 140 589 bodů `libre_api` za 151 dní, simulace v
//    `scripts/diagnostika/simulace_rychlosti_libre.py`:
//      A) 2 sousední body (dosud) → 19,4 planých/den, 16,4 % přesnost
//      C) průměr 3 proti průměru 3 → 12,5 planých/den, 25,6 % přesnost  ⭐
//    ⇒ A→C ušetří 1 042 planých poplachů za cenu 17 epizod = **61 : 1**.
// 📊 Rozteč: medián **60 s** (Libre) × **301 s** (Dexcom).
// 📊 **3,13 %** rozestupů Libre je pod 10 s, **74 % z nich s RŮZNOU hodnotou**
//    ⇒ ⛔ nejsou to duplicity; nejhorší rozdíl 1,60 mmol/L za ≤ 9 s.
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/background_cgm_service.dart';

/// Vyrobí řadu bodů **od nejnovějšího po nejstarší** (tak, jak ji dostává
/// `trendRateMmolPerMin`). [gapSeconds] je rozteč mezi sousedy.
({List<DateTime> t, List<double> v}) _rada({
  required int gapSeconds,
  required List<double> hodnotyOdNejnovejsi,
}) {
  final start = DateTime.utc(2026, 9, 17, 12);
  return (
    t: [
      for (var i = 0; i < hodnotyOdNejnovejsi.length; i++)
        start.subtract(Duration(seconds: gapSeconds * i)),
    ],
    v: hodnotyOdNejnovejsi,
  );
}

void main() {
  group('🪤 pojistky pod ostatními testy', () {
    test('⭐ pomocník opravdu vyrábí řadu NEJNOVĚJŠÍ → NEJSTARŠÍ', () {
      final r = _rada(gapSeconds: 60, hodnotyOdNejnovejsi: [5, 6, 7]);
      expect(r.t[0].isAfter(r.t[1]), isTrue);
      expect(r.t[1].isAfter(r.t[2]), isTrue);
    });

    test('⭐ konstanty drží pohromadě — ⛔ nová metoda POHLCUJE starou mez', () {
      // 🔴 Tohle je jádro: dolní mez 30 s se 17. 9. přestala testovat přímo,
      // protože ji nahradil PŘÍSNĚJŠÍ požadavek „těžiště ≥ 5 min od sebe".
      // ⛔ Kdyby někdo `kTrendTargetSpanMin` snížil pod půl minuty, stará
      // ochrana by zmizela — a nikdo by si toho nevšiml.
      expect(kTrendTargetSpanMin * 60, greaterThanOrEqualTo(
        kMinRateGapSeconds.toDouble(),),
          reason: '🔴🔴 Cílový odstup těžišť klesl POD dolní mez Δt. '
              'Tím se ruší ochrana proti dělení nesmyslně malým číslem '
              '(měřeno: až 96 mmol/min při prahu ~0,1).',);
      expect(kTrendMaxSpanMin, greaterThan(kTrendTargetSpanMin),
          reason: '⛔ Horní mez musí být nad cílovou, jinak neprojde nic.',);
      expect(kDenseSourceMaxGapSeconds, inInclusiveRange(61, 300),
          reason: '⚠️ Hranice hustý/řídký musí ležet MEZI Libre (60 s) '
              'a Dexcomem (301 s). Jinak by se jeden z nich zařadil špatně.',);
    });
  });

  group('📉 Libre (hustý zdroj, 60 s) — ⭐ průměruje se 3 proti 3', () {
    test('✅ rovnoměrný pád se spočítá správně', () {
      // Pád 0,1 mmol/L za minutu. Těžiště skupin vyjdou 5 min od sebe
      // (body 0–2 proti 5–7), takže rychlost musí vyjít přesně −0,1.
      final r = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [6.0, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7],
      );
      final rate = trendRateMmolPerMin(r.t, r.v)!;
      expect(rate, closeTo(-0.1, 0.0001));
    });

    test('⭐⭐ JEDEN ustřelený bod pohne výsledkem 3× MÍŇ než dřív', () {
      // 🔴 Tohle je DŮVOD celé změny. Stejná data, jen do nejnovějšího bodu
      // přidáme skok o 1,5 mmol/L (doložený šum Libre).
      final cista = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [6.0, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7],
      );
      final sSumem = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [4.5, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7],
      );

      final zmena = (trendRateMmolPerMin(sSumem.t, sSumem.v)! -
              trendRateMmolPerMin(cista.t, cista.v)!)
          .abs();

      // Dvoubodově (dosud) by tentýž bod posunul rychlost o celých
      // 1,5 mmol/L za minutu. Průměr ze 3 to dělí třemi a rozprostírá
      // do 5 min ⇒ musí vyjít výrazně míň.
      expect(zmena, lessThan(0.5),
          reason: '🔴 Průměrování NEFUNGUJE — jeden šumový bod pořád hýbe '
              'rychlostí skoro jako dřív. Přesně tohle dělalo 19,4 planých '
              'poplachů denně (16,4 % přesnost).',);
      expect(zmena, greaterThan(0.0),
          reason: '⛔ Nulová změna by znamenala, že se nejnovější bod '
              'nepoužívá vůbec — to by byla jiná vada.',);
    });

    test('⛔ málo bodů ⇒ „nevíme" (null), ⛔ NIKDY nula', () {
      // ⭐⭐ `null` a `0.0` jsou DVĚ RŮZNÉ ODPOVĚDI. Nula znamená „stojí to",
      // což je tvrzení o pacientovi. Null znamená „nevím" — a mlčí.
      final r = _rada(gapSeconds: 60, hodnotyOdNejnovejsi: [6.0, 6.1, 6.2]);
      expect(trendRateMmolPerMin(r.t, r.v), isNull);
    });
  });

  group('📡 Dexcom (řídký zdroj, ~300 s) — ⛔ chování se NEMĚNÍ', () {
    // 🔴 Simulace měřila POUZE `libre_api`. Pustit průměrování na Dexcom
    // by znamenalo těžiště 15 min od sebe a 25 min potřebné historie —
    // ⛔ a to jsme nikdy neměřili.
    // ⭐⭐ PRAVIDLO: *Měření na jednom zdroji ⛔ neopravňuje ke změně u druhého.*
    test('✅ dva body à 5 min stačí — ⛔ nečeká se na šest', () {
      final r = _rada(gapSeconds: 300, hodnotyOdNejnovejsi: [6.0, 6.5]);
      final rate = trendRateMmolPerMin(r.t, r.v)!;
      expect(rate, closeTo(-0.1, 0.0001),
          reason: '🔴 Dexcom přišel o predikci. Se dvěma body à 5 min musí '
              'vyjít rychlost stejně jako dosud.',);
    });

    test('⛔ neprůměruje se (jinak by varování chodilo o 10 min později)', () {
      // Kdyby se na Dexcom pustily skupiny po 3, ustřelený nejnovější bod
      // by se rozmělnil. Tady MUSÍ projít naplno — tak to funguje dnes.
      final r = _rada(gapSeconds: 300, hodnotyOdNejnovejsi: [4.5, 6.5]);
      expect(trendRateMmolPerMin(r.t, r.v)!, closeTo(-0.4, 0.0001));
    });
  });

  group('🔴 vadné vstupy — ⭐ raději ticho než vymyšlené číslo', () {
    test('🔴 rozestupy pod dolní mezí (vada senzoru) ⇒ null', () {
      // 📊 3,13 % rozestupů Libre je pod 10 s a 74 % z nich má RŮZNOU
      // hodnotu. Nejhorší doložený případ: 1,60 mmol/L za ≤ 9 s.
      // Dvoubodově to dá 96 mmol/min při prahu ~0,1 ⇒ 🔴 o tři řády.
      final r = _rada(
        gapSeconds: 9,
        hodnotyOdNejnovejsi: [4.4, 6.0, 6.0, 6.1, 6.1, 6.2, 6.2, 6.3],
      );
      expect(trendRateMmolPerMin(r.t, r.v), isNull,
          reason: '🔴🔴 Vrátila se past z 16. 9.: dělení nesmyslně malým Δt.',);
    });

    test('🔴 příliš stará dvojice (výpadek signálu) ⇒ null', () {
      // Trend spočítaný přes 20 minut popisuje MINULOST, ⛔ ne současnost.
      final r = _rada(gapSeconds: 1200, hodnotyOdNejnovejsi: [6.0, 8.0]);
      expect(trendRateMmolPerMin(r.t, r.v), isNull);
    });

    test('⛔ nestejně dlouhé seznamy ⇒ null (⛔ ne výjimka)', () {
      // Běží to v isolate na pozadí — výjimka by shodila smyčku, která
      // vyhodnocuje ALARMY. ⭐ Fail-safe směr je mlčet, ⛔ ne spadnout.
      final r = _rada(gapSeconds: 60, hodnotyOdNejnovejsi: [6.0, 6.1, 6.2]);
      expect(trendRateMmolPerMin(r.t, [6.0]), isNull);
      expect(trendRateMmolPerMin([], []), isNull);
    });

    test('⭐ shodné časy (duplicitní zápis) ⇒ null, ⛔ ne dělení nulou', () {
      final t = DateTime.utc(2026, 9, 17, 12);
      expect(trendRateMmolPerMin([t, t, t], [6.0, 6.1, 6.2]), isNull);
    });
  });

  group('📈 směr znaménka — ⛔ ať se to nepřehodí při refaktoru', () {
    test('🔴 KLESAJÍCÍ glykémie ⇒ ZÁPORNÁ rychlost', () {
      // ⛔ Obrácené znaménko by znamenalo, že se hypo varování spustí
      // při STOUPÁNÍ a při pádu bude ticho. Levný test, drahá chyba.
      final r = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [5.0, 5.2, 5.4, 5.6, 5.8, 6.0, 6.2, 6.4],
      );
      expect(trendRateMmolPerMin(r.t, r.v)!, lessThan(0));
    });

    test('✅ STOUPAJÍCÍ glykémie ⇒ KLADNÁ rychlost', () {
      final r = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [6.4, 6.2, 6.0, 5.8, 5.6, 5.4, 5.2, 5.0],
      );
      expect(trendRateMmolPerMin(r.t, r.v)!, greaterThan(0));
    });
  });
}
