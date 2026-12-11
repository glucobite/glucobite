// ⭐ U3-2 / PA-7 (8. 10. 2026): překlepy a chybné tvary v ARB.
//
// CO SE HLÍDÁ
//   * cs `insulinPensSubtypeMissing` „⚠ Typ nenastaven" (dřív „nenastavte").
//   * cs `wearableBreakdownEntry` 0 / 5+ „dnů", 1 „den", 2–4 „dny"
//     (dřív 0 → „0 dny").
//   * cs `penScanLoadedDoses` 1 „Načtena … dávka", 2–4 „Načteny … dávky",
//     5+ „Načteno … dávek" (dřív „Načteno 1 dávka" / „Načteno 2 dávek").
//   * cs `nutritionConf*` s diakritikou (dřív „Overeno" / „Etiketove" /
//     „Komunitni"), cs `addPenRapidSubtypeHint` „Ovlivňuje".
//   * příklad jména v nápovědě: cs „např. Jan / Novák", en „e.g. John / Doe",
//     sk „napr. Ján / Novák" — ⛔ skutečné jméno majitele v žádném ARB
//     ani vygenerovaném souboru l10n.
//
// „Dnes padá" (HEAD 94f9e755): každý `expect` níž by padl — ARB měl přesně
// ty chybné texty („Typ nenastavte", „=0{{count} dny}", plural bez `few`,
// texty bez diakritiky, skutečné jméno a příjmení majitele v příkladu v cs, en i sk).
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';

import '../_otisky_majitele.dart' as om;

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));
  final sk = lookupAppLocalizations(const Locale('sk'));

  test('typ_nenastaven_bez_preklepu_2026_10_08', () {
    expect(cs.insulinPensSubtypeMissing, '⚠ Typ nenastaven');
  });

  test('dny_nositelne_cesky_tvary_0_1_2_5_2026_10_08', () {
    expect(cs.wearableBreakdownEntry('Garmin', 0), 'Garmin: 0 dnů');
    expect(cs.wearableBreakdownEntry('Garmin', 1), 'Garmin: 1 den');
    expect(cs.wearableBreakdownEntry('Garmin', 2), 'Garmin: 2 dny');
    expect(cs.wearableBreakdownEntry('Garmin', 4), 'Garmin: 4 dny');
    expect(cs.wearableBreakdownEntry('Garmin', 5), 'Garmin: 5 dnů');
  });

  test('nactene_davky_cesky_tvary_1_2_5_2026_10_08', () {
    expect(cs.penScanLoadedDoses(1), '✅ Načtena 1 dávka');
    expect(cs.penScanLoadedDoses(2), '✅ Načteny 2 dávky');
    expect(cs.penScanLoadedDoses(4), '✅ Načteny 4 dávky');
    expect(cs.penScanLoadedDoses(5), '✅ Načteno 5 dávek');
    // sk byl v pořádku už dřív — hlídá se, ať se nerozbije.
    expect(sk.penScanLoadedDoses(1), '✅ Načítaná 1 dávka');
    expect(sk.penScanLoadedDoses(2), '✅ Načítané 2 dávky');
    expect(sk.penScanLoadedDoses(5), '✅ Načítaných 5 dávok');
  });

  test('diakritika_duvera_vyzivy_a_napoveda_pera_2026_10_08', () {
    expect(cs.nutritionConfVerified, 'Ověřeno');
    expect(cs.nutritionConfLabel, 'Etiketové');
    expect(cs.nutritionConfCommunity, 'Komunitní');
    expect(cs.addPenRapidSubtypeHint, 'Ovlivňuje přesnost výpočtu IOB.');
  });

  test('priklad_jmena_v_napovede_2026_10_08', () {
    expect(cs.accountFirstNameHint, 'např. Jan');
    expect(cs.accountLastNameHint, 'např. Novák');
    expect(en.accountFirstNameHint, 'e.g. John');
    expect(en.accountLastNameHint, 'e.g. Doe');
    expect(sk.accountFirstNameHint, 'napr. Ján');
    expect(sk.accountLastNameHint, 'napr. Novák');
  });

  test('prijmeni_majitele_nikde_v_l10n_2026_10_08', () {
    final soubory = Directory('lib/l10n')
        .listSync()
        .whereType<File>()
        .where((f) => f.path.endsWith('.arb') || f.path.endsWith('.dart'))
        .toList();
    expect(soubory.length, greaterThanOrEqualTo(7),
        reason: '3 ARB + 4 vygenerované Dart soubory',);
    for (final f in soubory) {
      final t = f.readAsStringSync();
      // ⭐ F0 A (majitel 3. 11. 2026): jméno i příjmení majitele jen jako
      // osolené otisky (⛔ hodnota v testu); chytí i jméno ve větě
      // „novější verze“ (F0 B), kterou dřívější kontrola příjmení neviděla.
      final nalezene = om.najdi(t, {om.prijmeni, om.jmeno});
      expect(nalezene, isEmpty, reason: '${f.path}: ${om.popis(nalezene)}');
    }
  });
}
