// 🚨 TRENDOVÝ ALARM SE ⛔ NESMÍ ZTRATIT — sjednocení výpočtu 22. 9. 2026
//
// ⭐⭐ CO TENHLE TEST HLÍDÁ A PROČ VZNIKL
// ---------------------------------------
// 22. 9. 2026 se výpočet rychlosti na **alarmové** cestě (notifikace
// id 4/5/6/7) sjednotil s **predikční** (`trendRateMmolPerMin`, id 31).
// 🗣️ Majitel: *„jednoznačně to MUSÍ být navázané na notifikace — logicky!"*
//
// 🔴 Jenže sjednocení má past, která by se **v testech na predikci neprojevila**:
// `trendRateMmolPerMin` smí vrátit `null` („málo bodů, nevíme"). Pro PREDIKCI
// je mlčení bezpečné. ⛔ Pro ALARM ⛔ NENÍ.
//
// 📊 A ⛔ nebyla to teorie — změřeno na skutečných datech
// (`scripts/diagnostika/simulace_trendovych_alarmu.py`, 118 280 bodů/106 dní)
// pro cestu `pullFromServer` (`limit=3`, primární pro Dexcom a **záchranná
// síť při selhání LLU**):
//   * ⛔ bez pojistky → **96,9 %** cyklů bez trendu, „⏬ rychlý pokles"
//     **726 → 7 alarmů** ⇒ prakticky **zmizel**
//   * ✅ s pojistkou  → do **±2 %** dnešního stavu
//
// ⇒ [trendRateForAlarm] = [trendRateMmolPerMin] + fallback na starý dvoubodový
// výpočet. Množina alarmů je **nadmnožinou** dnešní.
//
// ⭐⭐ PRAVIDLO: *Než na alarmovou cestu pustíš funkci, která umí říct
// „nevím", zeptej se, co se stane, když to řekne. U predikce se nestane nic.
// U alarmu se ztratí alarm.*
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/background_cgm_service.dart';

/// Vyrobí řadu bodů **od nejnovějšího po nejstarší** — tak, jak ji dostává
/// [trendRateForAlarm] z `_bgSyncCGM` (`series` je newest-first).
({List<DateTime> t, List<double> v}) _rada({
  required int gapSeconds,
  required List<double> hodnotyOdNejnovejsi,
}) {
  final start = DateTime.utc(2026, 9, 22, 12);
  return (
    t: [
      for (var i = 0; i < hodnotyOdNejnovejsi.length; i++)
        start.subtract(Duration(seconds: gapSeconds * i)),
    ],
    v: hodnotyOdNejnovejsi,
  );
}

void main() {
  group('🪤 pojistka pod ostatními testy', () {
    test('⭐ pomocník opravdu vyrábí řadu NEJNOVĚJŠÍ → NEJSTARŠÍ', () {
      final r = _rada(gapSeconds: 60, hodnotyOdNejnovejsi: [5, 6, 7]);
      expect(r.t[0].isAfter(r.t[1]), isTrue);
      expect(r.t[1].isAfter(r.t[2]), isTrue);
    });
  });

  group('🔴 FAIL-SAFE — alarm ⛔ nesmí zmizet, když nová metoda řekne „nevím"',
      () {
    test(
        '⭐⭐ serverová cesta (limit=3, hustý zdroj): nová metoda mlčí, '
        'ALARM PŘESTO DOSTANE RYCHLOST', () {
      // Přesně to, co vrátí `pullFromServer` u Libre: TŘI body po 60 s.
      final r = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [5.0, 5.3, 5.6], // klesá 0,3 mmol/L za minutu
      );

      // 1) Nová metoda sama o sobě ⛔ NEMÁ dost bodů (potřebuje 2 × 3 = 6).
      expect(
        trendRateMmolPerMin(r.t, r.v),
        isNull,
        reason: '⛔ Kdyby tohle vrátilo číslo, pojistka by ztratila smysl '
            'a tenhle test by přestal testovat to, kvůli čemu vznikl.',
      );

      // 2) 🔴 JÁDRO: alarmová cesta rychlost ⛔ NEZTRATÍ.
      final trend = trendRateForAlarm(r.t, r.v);
      expect(
        trend,
        isNotNull,
        reason: '⛔⛔ Bez pojistky zmizí „⏬ rychlý pokles" na serverové cestě '
            '— měřeno 726 → 7 alarmů za 106 dní.',
      );
      expect(trend, closeTo(-0.3, 1e-9));

      // 3) A je to rychlost, která by opravdu spustila „⏬ rychlý pokles"
      //    (práh `PrefKeys.defaultRapidFallThreshold` = 0,2).
      expect(trend! < -0.2, isTrue);
    });

    test('⭐ vada senzoru (rozteč pod 30 s) zůstává TICHÁ — ⛔ pojistka ji ⛔ nekřísí',
        () {
      // 📊 3,13 % rozestupů Libre je pod 10 s a 74 % z nich má RŮZNOU hodnotu.
      // Dnešní kód na nich mlčí (`inMinutes` = 0) — ⭐ a musí mlčet dál.
      final r = _rada(
        gapSeconds: 10,
        hodnotyOdNejnovejsi: [5.0, 6.6, 5.1, 6.5, 5.2, 6.4, 5.3, 6.3],
      );
      expect(trendRateMmolPerMin(r.t, r.v), isNull);
      expect(
        trendRateForAlarm(r.t, r.v),
        isNull,
        reason: '⛔ Pojistka je proti ZTRÁTĚ alarmu, ⛔ ne proti tichu, '
            'které je správně. Ze šumu by vyšla rychlost o řády mimo.',
      );
    });

    test(
        '⭐⭐ NADMNOŽINA: kdykoli by dnešní výpočet dal číslo, '
        'dá ho i sjednocená cesta', () {
      // ⭐ Tohle je ta vlastnost, která dovoluje změnu vůbec nasadit:
      // ⛔ žádná kombinace vstupů nesmí alarm ubrat.
      for (final gap in [30, 45, 60, 90, 120, 300, 600]) {
        for (final pocet in [2, 3, 4, 5, 6, 8, 12]) {
          final r = _rada(
            gapSeconds: gap,
            hodnotyOdNejnovejsi: [
              for (var i = 0; i < pocet; i++) 5.0 + i * 0.3,
            ],
          );
          final stary = _staryVypocetProSrovnani(r.t, r.v);
          if (stary == null) continue;
          expect(
            trendRateForAlarm(r.t, r.v),
            isNotNull,
            reason: '⛔ ZTRACENÝ ALARM při rozteči $gap s a $pocet bodech — '
                'dnešní kód by rychlost spočítal, sjednocený ⛔ ne.',
          );
        }
      }
    });
  });

  group('⭐ sjednocení — ⛔ žádný druhý výpočet, který by se rozešel', () {
    test('⭐⭐ když nová metoda ví, vrací se JEJÍ číslo — ⛔ beze změny', () {
      // 8 bodů po 60 s ⇒ nová metoda má na „3 proti 3" dost dat.
      final r = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [5.0, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7],
      );
      final novy = trendRateMmolPerMin(r.t, r.v);
      expect(novy, isNotNull);
      expect(
        trendRateForAlarm(r.t, r.v),
        equals(novy),
        reason: '⛔ Jakýkoli rozdíl tady = druhý výpočet téhož ⇒ přesně ta '
            'nemoc, kvůli které se 22. 9. sjednocovalo.',
      );
      // ⭐ Průměrování přes 5 min dá −0,1/min, kdežto dva sousední body
      // po 60 s dávají −0,1 taky — tady se shodnou. Rozdíl dělá ŠUM, ⛔ ne
      // rovnoměrný průběh; proto se rozchod neukáže na hezkých datech.
      expect(novy, closeTo(-0.1, 1e-9));
    });

    test(
        '🔴🔴 PRŮMĚROVÁNÍ JE TO, CO BRÁNÍ FALEŠNÉMU „⏬ rychlý pokles" '
        'z JEDNOHO ustřeleného bodu', () {
      // ⭐⭐ Tenhle test ⛔ nevznikl od stolu — vznikl z MUTACE.
      // Při mutačním důkazu 22. 9. se ukázalo, že když se
      // `kTrendGroupSize` přepíše z 3 na 1, **všechny ostatní testy zůstanou
      // zelené** (i ty v `rychlost_nedeli_malym_dt_test.dart`) — protože na
      // rovnoměrných datech vyjde průměr stejně jako jediný bod.
      // ⇒ Šlo tiše zrušit „3 proti 3" na alarmové cestě a nikdo by se to
      // nedozvěděl. 🪤 **Mezera se ukáže jen na ŠUMU.**
      //
      // Data: rovnoměrný pád 0,1/min + nejnovější bod ustřelený o 1,5 mmol/L
      // (doložený šum Libre, 16. 9.).
      final r = _rada(
        gapSeconds: 60,
        hodnotyOdNejnovejsi: [4.5, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7],
      );
      final trend = trendRateForAlarm(r.t, r.v)!;

      // „3 proti 3" ustřelený bod rozředí třemi ⇒ −0,2.
      // Jediný bod (kTrendGroupSize = 1) by dal −0,4.
      expect(
        trend,
        closeTo(-0.2, 0.0001),
        reason: '🔴 Průměrování vypadlo. Při skupině 1 vyjde −0,4 — a to je '
            'rozdíl mezi tichem a falešným alarmem (viz níž).',
      );

      // ⭐⭐ A TEĎ TO, CO NA TOM OPRAVDU ZÁLEŽÍ: práh „rychlého poklesu" je
      // 0,2 a porovnává se OSTŘE (`trend < -rapidFallThreshold`).
      //   * s průměrováním −0,2 ⇒ ⛔ NEfiruje  ✅ správně, je to šum
      //   * bez průměrování −0,4 ⇒ 🔴 FIRUJE   ⛔ falešné vzbuzení
      expect(
        trend < -0.2,
        isFalse,
        reason: '⛔⛔ Jeden šumový bod právě vzbudil uživatele hláškou '
            '„⏬ rychlý pokles". Přesně tomu se 17. i 22. 9. předcházelo.',
      );
    });

    test('⭐ ŘÍDKÝ zdroj (Dexcom, 300 s): ⛔ nemění se nic', () {
      // 📊 Simulace na `dexcom_share`: rozdíl do ±4 %, „rychlý pokles" 1 → 1.
      final r = _rada(gapSeconds: 300, hodnotyOdNejnovejsi: [5.0, 5.5, 6.0]);
      expect(trendRateForAlarm(r.t, r.v), closeTo(-0.1, 1e-9));
      expect(
        trendRateForAlarm(r.t, r.v),
        equals(_staryVypocetProSrovnani(r.t, r.v)),
        reason: '⭐ U Dexcomu vyjde starý i nový výpočet stejně — ⛔ a když '
            'přestane, změnilo se něco, co se měnit nemělo.',
      );
    });

    test(
        '🪤 pojistka drží I TU CHYBU, kterou dnešek má — ⛔ vědomě '
        '(rozteč 90 s se dělí 60 s)', () {
      // ⚠️ `Duration.inMinutes` ořezává: 90 s ⇒ dtMin = 1 ⇒ rychlost vyjde
      // o 50 % VYŠŠÍ. ⭐ Pojistka to ⛔ neopravuje schválně — jejím úkolem je
      // „chovej se jako dřív", ⛔ ne „chovej se líp". Kdyby opravovala,
      // vznikl by TŘETÍ výpočet.
      final r = _rada(gapSeconds: 90, hodnotyOdNejnovejsi: [5.0, 5.3, 5.6]);
      expect(trendRateMmolPerMin(r.t, r.v), isNull); // 3 body < 6
      expect(
        trendRateForAlarm(r.t, r.v),
        closeTo(-0.3, 1e-9),
        reason: '⭐ −0,3 = dělení 60 s (dnešní chování). Poctivých 90 s by '
            'dalo −0,2 — ⛔ ale to už by nebyla pojistka, to by byla změna.',
      );
    });
  });
}

/// Dvoubodový výpočet **tak, jak vypadal do 22. 9. 2026**
/// (`background_cgm_service.dart:2814-2821`).
///
/// ⚠️ Je tu ⛔ JEN jako měřítko pro testy — ⭐ produkční kód ho má na jediném
/// místě uvnitř [trendRateForAlarm]. 🪤 Kdyby se tahle kopie dostala do
/// `lib/`, jsme zase u dvou výpočtů téhož.
double? _staryVypocetProSrovnani(List<DateTime> times, List<double> values) {
  if (times.length < 2) return null;
  final dtMin = times[0].difference(times[1]).inMinutes;
  if (dtMin <= 0 || dtMin >= 30) return null;
  return (values[0] - values[1]) / dtMin;
}
