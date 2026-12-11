// Karta „~X za 30 min" nad grafem je SMAZANÁ — a nesmí se vrátit.
//
// PROČ tenhle soubor existuje (2026-09-07):
//   Kartu odstranil VÝSLOVNÝ POKYN MAJITELE. Jeho důvod:
//   trend se počítal ze DVOU bodů a výsledek se ořezával `clamp(1.5, 25.0)`,
//   takže při prudkém pádu místo „mimo rozsah" tiše ukázal uvěřitelných
//   „~1.5 za 30 min". ⛔ Číslo, podle kterého se nedá jednat, ale vypadá jako
//   měření, je horší než žádné číslo.
//
//   Zároveň hlídá OPAK: predikční NOTIFIKACE „hrozí hypo" (id 31) je JINÁ VĚC
//   a ⛔ NESMÍ zmizet spolu s kartou.
//
//     cd mobile && flutter test test/presentation/dashboard/cgm_prediction_card_removed_test.dart
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  final dashboard =
      File('lib/presentation/pages/dashboard/dashboard_page.dart');
  final hypoAlert = File('lib/core/services/hypo_prediction_alert.dart');

  test('⛔ karta „~X za 30 min" se nesmí vrátit na hlavní obrazovku', () {
    expect(dashboard.existsSync(), isTrue);
    final src = dashboard.readAsStringSync();

    // ⚠️ Hledá se KÓD, ⛔ ne zmínka: v souboru zůstala poznámka, PROČ se karta
    // smazala, a ta slovo `_CgmPredictionText` obsahovat smí.
    expect(src.contains('class _CgmPredictionText'), isFalse,
        reason: 'widget karty je smazaný — pokud ho někdo vrací, musí to být '
            'na pokyn majitele, ne omylem',);
    expect(src.contains('_CgmPredictionText('), isFalse,
        reason: 'karta se nesmí nikde na dashboardu instancovat',);
    // Ta konkrétní past: ořez na 1,5 vyrobil „uvěřitelnou" hodnotu tam,
    // kde ve skutečnosti šlo o pád mimo rozsah.
    expect(src.contains('clamp(1.5, 25.0)'), isFalse,
        reason: 'ořez predikce na 1,5–25 vyráběl fabulaci',);
  });

  test('⛔ dlaždice „~10 min" / „~15 min" se nesmí vrátit', () {
    // ⭐ DRUHÝ POKYN MAJITELE (téhož dne, po smazání karty výš):
    //   „ty karty co říkáš na dashboardu → prosím smaž to taky, absolutně to
    //    nepoužívám a je to extra nepřesné → nějak to pak vrátíme, až bude
    //    Model A funkční."
    //
    // 🪤 Byla to TŘETÍ podlaha pro tutéž veličinu — 2,0 tady, 1,5 na kartě
    // nad grafem, 2,2 v notifikaci. ⛔ Tři různá čísla pro jednu otázku.
    // 🪤 ⚠️ HLEDÁ SE KÓD, ⛔ NE ZMÍNKA. V souboru zůstal komentář, který ty
    // řetězce cituje (aby bylo za rok jasné, co a proč se smazalo) —
    // ⛔ prostý `contains('~10 min')` by na něj narazil a test by padal nad
    // správným kódem. ⭐ Proto se hledají tvary, které se ⛔ v komentáři
    // nevyskytují: `label: '…'` a hlavička funkce.
    final src = dashboard.readAsStringSync();

    expect(src.contains("label: '~10 min'"), isFalse,
        reason: 'dlaždice krátkodobé predikce je smazaná',);
    expect(src.contains("label: '~15 min'"), isFalse,
        reason: 'dlaždice krátkodobé predikce je smazaná',);
    expect(src.contains('static double _predict('), isFalse,
        reason: 'lineární extrapolace ze dvou bodů je pryč i jako funkce — '
            'ořez 2,0–22 dělal z nesmyslu UVĚŘITELNÝ nesmysl: místo '
            'záporného čísla ukázal „2.0", což vypadá jako měření',);
    expect(src.contains('static Color _predColor('), isFalse,
        reason: 'barvení predikce už nemá co barvit',);
  });

  test('⛔ 11. 9. 2026: pryč i NAMĚŘENÁ rychlost „Δ/min" — celý blok', () {
    // ⚠️⚠️ TENHLE TEST TVRDIL DO 11. 9. PŘESNÝ OPAK — a je to tak správně.
    //
    // 7. 9. zněl: „⭐ naměřená rychlost ZŮSTÁVÁ" — protože Δ/min ⛔ nebyla
    // předpověď, ale údaj o tom, co se právě děje. To ⭐ pořád platí:
    // ⛔ smazalo se to z JINÉHO důvodu.
    //
    // 11. 9. rozhodl majitel: „tam je pozůstatek a zůstalo tam zobrazené
    // rozdíl nějakých dvou hodnot měření — smaž to prosím celý ten blok."
    // ⇒ Důvod ⛔ není nesprávnost čísla, ale to, že ho **nepoužívá** a na
    // obrazovce zůstávalo jako osiřelý zbytek po bloku „Quick stats".
    //
    // ⭐⭐ PRAVIDLO: *prvek, který nikdo nečte, není neutrální — zabírá místo
    // a učí oko přehlížet.* Na dashboardu pro DM1 je to draho placené místo.
    //
    // ⭐ Že se test musel PŘEPSAT, ⛔ není jeho selhání — je to jeho smysl:
    // vynutil si, aby se změna udělala jako **rozhodnutí**, ⛔ ne mlčky.
    final src = dashboard.readAsStringSync();
    expect(src.contains("label: 'Δ/min'"), isFalse,
        reason: 'dlaždice Δ/min měla zmizet (rozhodnutí majitele 11. 9. 2026)',);
    expect(src.contains('static double _calculateRate('), isFalse,
        reason: 'výpočet naměřené rychlosti už nemá pro koho počítat',);
    expect(src.contains('class _CompactStatsRow'), isFalse,
        reason: 'celý blok „Quick stats" je pryč, ⛔ ne jen jeho obsah',);
    expect(src.contains('_CompactStatsRow('), isFalse,
        reason: '⛔ osiřelé volání smazané třídy by neprošlo ani překladačem, '
            'ale ať to řekne test dřív a srozumitelněji',);
  });

  test('⭐ predikční NOTIFIKACE hypo (id 31) zůstává — je to JINÁ věc', () {
    expect(hypoAlert.existsSync(), isTrue,
        reason: 'smazání karty se ⛔ nesmí přelít na alarmovou cestu',);
    final src = hypoAlert.readAsStringSync();
    expect(src.contains('class'), isTrue);
  });
}
