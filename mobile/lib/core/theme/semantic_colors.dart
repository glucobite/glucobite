// ════════════════════════════════════════════════════════════════════════
// 🎨 RUN9b P5 (10. 11. 2026) — pojmenované VÝZNAMOVÉ barvy.
//
// Při převodu natvrdo zadaných barev na barvy z tématu (B9 zbytky světlého
// režimu) se plochy, text a rámečky berou z [GbColors] (`context.gb`).
// Barvy, které nesou VÝZNAM (škála Body Battery / stresu, tep, stavy
// grafů…), se ⛔ NEMĚNÍ — jen dostaly jméno se STEJNOU hodnotou jako dřív
// natvrdo (v obou režimech stejné). Barvy alarmů, hypo / hyper a glykémie
// jsou v [GbColors] / `DT` a tahle třída na ně nesahá.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

abstract final class SemanticColors {
  // ---- Garmin: škála Body Battery / stresu (beze změny hodnot) ----
  /// Body Battery ≥ 75 / stres ≤ 25 („Klidný").
  static const garminCalm = Color(0xFF4ADE80);

  /// Body Battery ≥ 50 / stres ≤ 50 („Nízký").
  static const garminLow = Color(0xFFFFFF00);

  /// Body Battery ≥ 25 / stres ≤ 75 („Střední").
  static const garminMedium = Color(0xFFF59E0B);

  /// Body Battery < 25 / stres > 75 („Vysoký").
  static const garminHigh = Color(0xFFE24B4A);

  /// Hodnota chybí (—).
  static const garminUnknown = Color(0xFF888888);

  /// Tepová frekvence (ikona srdce, čára grafu).
  static const heartRate = Color(0xFFE24B4A);

  /// Garmin karta na Přehledu pod výchozí MĚDÍ (tmavý režim, T2-A „1 : 1
  /// jako dřív"). Ve světlém režimu / jiném akcentu se nepoužívá.
  static const garminCardCopperBg = Color(0xFF1A1208);
  static const garminCardCopperBorder = Color(0xFF3A2A14);

  // ---- Oura: stupeň rizika / připravenosti (beze změny hodnot) ----
  static const ouraHigh = Color(0xFFC62828);
  static const ouraElevated = Color(0xFFE65100);
  static const ouraMild = Color(0xFFF57F17);
  static const ouraGood = Color(0xFF2E7D32);

  /// Banner „možná nemoc" (Oura) — světlé podklady stupňů; text banneru je
  /// v barvě stupně, takže je čitelný v obou režimech.
  static const sickDayUrgentBg = Color(0xFFFFEBEE);
  static const sickDayAlertBg = Color(0xFFFFF3E0);
  static const sickDayWarningBg = Color(0xFFFFFDE7);

  /// Šedý doplňkový text NA světlém podkladu banneru [sickDay*Bg].
  static const onSickDayMuted = Color(0xFF666666);

  // ---- Varování, že ALARM nezazní (notifikace / baterie / Nerušit) ----
  // ⛔ Barvy kolem alarmů se nemění — jen jméno.
  static const alarmRisk = Color(0xFFE24B4A);
  static const alarmOk = Color(0xFF4ADE80);

  // ---- Deník (beze změny hodnot — dřív `Colors.*` natvrdo) ----
  /// Ikona dávky v Deníku: rychlý inzulín.
  static const denikDavkaRapid = Colors.orange;

  /// Ikona dávky v Deníku: dlouhodobý (bazální) inzulín.
  static const denikDavkaDlouhy = Colors.blue;

  /// Dávka připojená k jídlu: rychlý inzulín.
  static const vazbaDavkaRapid = Colors.blue;

  /// Dávka připojená k jídlu: dlouhodobý inzulín.
  static const vazbaDavkaDlouhy = Colors.orange;

  /// Neoznačená dvojice z pera („jeden je nejspíš prostřik") / upozornění
  /// u dávky připojené k jídlu.
  static const upozorneniDavky = Colors.deepOrange;

  /// Léčba hypa (rychlé cukry) v Deníku.
  static const lecbaHypa = Colors.red;

  /// HbA1c: v cíli (< 7 %) / zvýšené (< 8 %) / vysoké.
  static const hba1cVCili = Colors.green;
  static const hba1cZvysene = Colors.orange;
  static const hba1cVysoke = Colors.red;

  // ---- Podklad lišty SnackBar (vlastní plná plocha se světlým textem
  //      v obou režimech; beze změny hodnot) ----
  static const snackUspech = Colors.green;
  static const snackUspechTmavy = Color(0xFF2E7D32);
  static const snackChyba = Colors.red;

  /// = `Colors.orange.shade800`.
  static const snackVarovani = Color(0xFFEF6C00);

  // ── RUN9c P5-A ──
  // Citlivé obrazovky (hypo, alarmy, karta dávky, IOB, export). ⛔ Hodnoty
  // = PŘESNĚ dřívější literály natvrdo (v obou režimech stejné), jen jméno.
  // `Colors.x` zůstává `MaterialColor` ⇒ odstíny `.shadeN` beze změny.
  // Hlídá `test/core/theme/p5a_citlive_obrazovky_2026_11_10_test.dart`.

  // ---- Hypo (rescue_dialog.dart) ----
  /// Tlačítka kusů a zvolený čip léčby hypa (`.shade700`).
  static const hypoLecbaCervena = Colors.red;

  /// Podklad SnackBar „uloženo offline" (rescue_dialog, bolus_offer_after_meal,
  /// meal_insight_card).
  static const snackOffline = Colors.orange;

  // ---- Alarmy (notifications_page.dart: ikony dlaždic) ----
  static const alarmNizkaGlykemie = Colors.red;
  static const alarmVysokaGlykemie = Colors.orange;
  static const alarmStoupani = Colors.amber;
  static const alarmKlesani = Colors.blue;
  static const alarmRychleStoupani = Colors.deepOrange;
  static const alarmPomalyPokles = Colors.teal;
  static const alarmZtrataSignalu = Colors.grey;
  static const alarmRizikoHypa = Color(0xFFF59E0B);
  static const alarmNocniHypo = Color(0xFF5C6BC0);
  static const pripominkaPizza = Color(0xFFFF6F00);
  static const alarmPredikceHypa = Color(0xFFE53935);

  /// Upozornění na korekci (ikona v notifications_page + rámeček
  /// `.shade700` v upozorneni_korekce_box.dart).
  static const upozorneniKorekce = Colors.orange;
  static const kontrolaPoJidle = Colors.teal;
  static const pripominkaTlaku = Colors.purple;
  static const pripominkaDavky = Colors.teal;

  /// Stav oprávnění k notifikacím (notifications_page).
  static const notifikacePovoleny = Colors.green;
  static const notifikaceZakazany = Colors.red;
  static const notifikaceNeznamy = Colors.orange;

  /// Zatemnění za detailem notifikace (notification_detail_dialog, alfa 0,62).
  static const dialogZatemneni = Colors.black;

  /// Odkaz „Povolit" u přesných budíků (exact_alarm_status_row; text
  /// varování = [alarmRisk]).
  static const exactAlarmPovolit = Color(0xFFC47A35);

  // ---- Aktivní inzulín (pen_unknown_iob_warning, karantena_davky_iob_varovani,
  //      iob_nastaveni_page) ----
  /// Jantarová varování (tmavý režim; světlý dál `gb.warn` jako dřív).
  static const iobVarovaniJantar = Color(0xFFFBBF24);
  static const iobVarovaniJantarPodklad = Color(0x33FBBF24);

  // ---- Karta dávky (meal_insight_card.dart) ----
  static const davkaZalozkaHistorie = Colors.orange;
  static const davkaZalozkaGramy = Colors.blue;
  static const davkaGlukometr = Colors.lightBlue;
  static const davkaNedavnaLecbaHypa = Colors.lightBlue;
  static const davkaRegenerace = Colors.amber;
  static const davkaNemoc = Colors.amber;
  static const davkaPizza = Colors.orange;
  static const davkaDuvodHistorie = Colors.blueGrey;
  static const davkaStropIob = Colors.orange;
  static const davkaNavrh = Colors.blue;
  static const davkaUpravaStropem = Colors.orange;
  static const davkaSnezSacharidy = Colors.green;
  static const davkaKonfliktGlukometru = Colors.orange;
  static const davkaStareCgm = Colors.orange;
  static const davkaIobNesynchronizovany = Colors.orange;
  static const davkaBezDat = Colors.blue;
  static const davkaChyba = Colors.red;
  static const davkaChybiVstupy = Colors.amber;

  /// Šedý text porce v TMAVÉM režimu (světlý = `gb.text3`, RUN8 B9).
  static const davkaPorceSedaTmavy = Colors.grey;

  /// Upozornění „sacharidy včetně vlákniny" (USDA).
  static const usdaVlaknina = Colors.amber;

  // ---- Potravina (nutrition_card.dart) ----
  /// Štítek spolehlivosti A / B / C / jiná.
  static const duveraPotravinyA = Colors.green;
  static const duveraPotravinyB = Colors.blue;
  static const duveraPotravinyC = Colors.grey;
  static const duveraPotravinyJina = Colors.orange;
  static const potravinaUlozenoDne = Colors.blueGrey;
  static const potravinaPrumerBls = Colors.amber;
  static const potravinaChybaPorce = Colors.red;
  static const makroSacharidy = Colors.orange;

  /// = `Colors.red.shade300`.
  static const makroBilkoviny = Color(0xFFE57373);
  static const makroTuky = Colors.amber;
  static const makroEnergie = Colors.blue;
  static const makroVlaknina = Colors.green;

  /// Tlačítko „Zaznamenat jídlo" (`.shade700`).
  static const potravinaZaznamenat = Colors.green;

  // ---- Export (export_page.dart, vydane_odkazy_page.dart) ----
  static const exportVarovani = Colors.orange;
  static const exportKompletniOk = Colors.green;
  static const exportKompletniMalo = Colors.orange;
  static const odkazPlatny = Colors.green;
  static const odkazStavNeznamy = Colors.orange;

  // ---- Korekce + kontrola odhadu AI (korekce_page.dart,
  //      kontrola_odhadu_ai_page.dart) — koordinátor RUN9c ----
  /// Rámeček „léčba hypa" na korekci (podklad α 0.22, okraj `.shade700`).
  static const korekceLecbaHypa = Colors.lightBlue;

  /// Oranžový rámeček upozornění na korekci (podklad α 0.2, okraj `.shade800`).
  static const korekceUpozorneni = Colors.orange;

  /// Jantarový rámeček „odhad AI" (podklad α 0.25, okraj `.shade700`).
  static const odhadAiUpozorneni = Colors.amber;

  // ── RUN9c P5-B ──
  // Zbytek světlého režimu na běžných obrazovkách (majitel 10. 11.: „jde
  // jen o vzhled, ne změny počítání"). ⛔ Hodnoty 1 : 1 jako dřív natvrdo
  // (`Colors.x.shadeN` přepsané na hex; shodu hlídá strážce
  // `p5_barvy_z_tematu_2026_11_10_test.dart`).

  // ---- Pera: barva pera = DATA (uložené 'blue' / 'grey') ----
  static const penModra = Color(0xFF1565C0);
  static const penSeda = Color(0xFF757575);

  /// Výchozí barva ve výběru „vlastní barva pera".
  static const penVlastniVychozi = Colors.teal;

  /// Seznam per: ikona typu inzulínu (dlouhodobý / rychlý).
  static const seznamPerDlouhy = Colors.indigo;
  static const seznamPerRychly = Colors.orange;

  /// Průvodce přidáním pera: karty typu inzulínu.
  static const pruvodcePeraRychly = Colors.blue;
  static const pruvodcePeraDlouhy = Colors.orange;
  static const pruvodcePeraMix = Colors.purple;

  /// Průvodce přidáním pera: karty podtypu rychlého inzulínu.
  static const podtypFiasp = Colors.purple;
  static const podtypNovorapid = Colors.blue;
  static const podtypHumalog = Colors.indigo;
  static const podtypApidra = Colors.teal;
  static const podtypJiny = Colors.grey;

  /// Průvodce přidáním pera: načtení hotovo (✓).
  static const pruvodcePeraHotovo = Colors.green;

  /// Náplň pera: dochází (≤ ½ prahu) / nízká (≤ práh) / v pořádku.
  static const naplnDochazi = Colors.red;
  static const naplnNizka = Colors.orange;
  static const naplnOk = Colors.green;

  /// Jehla: dosažen počet vpichů ⇒ vyměnit.
  static const jehlaVymenit = Colors.orange;

  /// Načtení pera (NFC): upozornění (Echo Plus, dávky neznámé velikosti,
  /// možný prostřik) a „hotovo".
  static const penSkenVarovani = Color(0xFFFBBF24);
  static const penSkenVarovaniTint = Color(0x33FBBF24);
  static const penSkenHotovo = Color(0xFF4ADE80);

  // ---- Trendy / záznamy ----
  /// Graf HbA1c / váhy (barva řady).
  static const grafHba1c = Colors.red;
  static const grafVaha = Colors.blueGrey;

  /// Krevní tlak: zařazení měření.
  static const tlakNormalni = Colors.green;
  static const tlakZvyseny = Colors.amber;
  static const tlakHypertenze1 = Colors.orange;
  static const tlakHypertenze2 = Colors.red;
  static const tlakNezarazeno = Colors.grey;

  /// Katalog jídel: jistota statistiky jídla.
  static const katalogJistotaVysoka = Color(0xFF2E7D32);
  static const katalogJistotaPriblizna = Color(0xFFE65100);
  static const katalogNoveJidlo = Color(0xFF9E9E9E);
  static const katalogBezVyskytu = Color(0xFFBDBDBD);

  /// Lišta SnackBar „duplicita" (Rychlé přidání) = `Colors.orange`.
  static const snackVarovaniSvetle = Colors.orange;

  /// Lišta SnackBar chyby (Moje data) = `Colors.red.shade700`.
  static const snackChybaTmava = Color(0xFFD32F2F);

  // ---- Souhlas / „aplikace neběží celá" / e-mail / darování ----
  /// Pozastaveno (čeká nové znění souhlasu) = `Colors.orange` /
  /// `.shade800` / `.shade900`.
  static const pozastaveno = Colors.orange;
  static const pozastavenoTmava = Color(0xFFEF6C00);
  static const pozastavenoText = Color(0xFFE65100);

  /// „Alarmy běží dál" = `Colors.green` / `.shade800` / `.shade900`.
  static const alarmyBezi = Colors.green;
  static const alarmyBeziTmava = Color(0xFF2E7D32);
  static const alarmyBeziText = Color(0xFF1B5E20);

  /// Ověření e-mailu: neověřený / výsledek úspěch / chyba.
  static const emailNeovereny = Color(0xFFE65100);
  static const emailUspech = Color(0xFF2E7D32);
  static const emailChyba = Color(0xFFC62828);

  /// Darování dat: riziko kategorie nízké / střední
  /// (= `Colors.green.shade600` / `Colors.amber.shade700`).
  static const darRizikoNizke = Color(0xFF43A047);
  static const darRizikoStredni = Color(0xFFFFA000);

  /// Tlačítko „Pokračovat s ChatGPT" (černobílé dle značky, v obou režimech).
  static const chatGptCerna = Color(0xFF000000);
  static const chatGptBila = Color(0xFFFFFFFF);

  /// Proužek obnovy nastavení — TMAVÝ režim 1 : 1 jako dřív (světlý bere
  /// `gb.warn` / `gb.bad`).
  static const obnovaVarovaniTmava = Color(0xFFC47A35);
  static const obnovaChybaTmava = Color(0xFFE24B4A);

  // ---- Navigace / FAB / drobné ----
  /// Stín pod plovoucím tlačítkem (+).
  static const stin = Colors.black;

  /// Ikona / text na MĚDĚNÉM akcentu — historické odstíny 1 : 1 (jiné
  /// akcenty berou `AccentPalette.onAccent`).
  static const naMediFab = Color(0xFF231603);
  static const naMediCip = Color(0xFF231706);
  static const naMediAvatar = Color(0xFF2A1C0C);

  /// Akce FAB „Pero" (fialová).
  static const fabPero = Color(0xFFA855F7);
  static const fabPeroPozadi = Color(0x29A855F7);

  /// Info tlačítko (?): rámeček „ideální hodnoty"
  /// (= `Colors.green` / `Colors.green.shade300`).
  static const idealniHodnoty = Colors.green;
  static const idealniHodnotyText = Color(0xFF81C784);

  /// Skener čárových kódů: rámeček a text PŘES obraz kamery (vždy tmavý).
  static const naKamereRamecek = Colors.white70;
  static const naKamere = Colors.white;

  /// Průvodce: Oura nenastavena (= `Colors.orange.shade800`).
  static const pruvodceNenastaveno = Color(0xFFEF6C00);

  /// Průvodce: náhled cílového pásma (= `Colors.red.shade300` /
  /// `Colors.green.shade400` / `Colors.orange.shade300`).
  static const nahledPasmaNizko = Color(0xFFE57373);
  static const nahledPasmaVCili = Color(0xFF66BB6A);
  static const nahledPasmaVysoko = Color(0xFFFFB74D);

  /// Chyba startu appky (ještě bez tématu).
  static const chybaStartu = Colors.red;

  // ---- Ladicí stránka ----
  static const ladeniOk = Colors.green;
  static const ladeniAkce = Colors.deepOrange;
}
