// 🎨 RUN9b P5 (10. 11. 2026) — strážce: převedené obrazovky nemají barvy
// natvrdo (`Colors.*` / `Color(0x…)`), berou je z tématu (`context.gb`,
// `Theme.of(context)`) nebo z pojmenovaných významových barev
// (`SemanticColors`, `DT`). Majitel 10. 11.: „P5 -> udelej ted hned rovnou
// to prece zmaknes at se to nasadi spolecne s RUN9".
//
// ⭐ Povoleno: `Colors.transparent` (nemá barvu) a `Colors.white` /
//    `Colors.black` jen tam, kde je soubor uvedený s výjimkou níž
//    (bílý text na plné barevné ploše tlačítka apod.).
// Nový převedený soubor ⇒ přidat do [prevedene].
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Soubor → kolik `Colors.white` smí zůstat (bílý text / ikona na plné
/// barevné ploše; ve světlém i tmavém režimu správně).
const Map<String, int> prevedene = <String, int>{
  'lib/presentation/pages/garmin/garmin_dashboard_page.dart': 0,
  'lib/presentation/pages/dashboard/dashboard_page.dart': 0,
  'lib/presentation/pages/dashboard/garmin_slots_card.dart': 0,
  'lib/presentation/pages/settings/settings_page.dart': 0,
  'lib/presentation/pages/record_history/record_history_page.dart': 0,
  // 1× bílé „Zavřít" na červené liště chyby (SnackBar).
  'lib/presentation/pages/profile/profile_page.dart': 1,
  'lib/presentation/widgets/oura_connection_tile.dart': 0,
  'lib/presentation/pages/garmin/garmin_ciq_settings_page.dart': 0,
  'lib/presentation/pages/garmin/garmin_setup_page.dart': 0,
  'lib/presentation/pages/food/food_search_page.dart': 0,
  'lib/presentation/pages/cgm/sensor_libre_page.dart': 0,
  'lib/presentation/pages/cgm/sensor_dexcom_page.dart': 0,
  'lib/presentation/widgets/dexcom_connection_tile.dart': 0,
  'lib/presentation/pages/account/account_page.dart': 0,
  // ── RUN9c P5-B (10. 11. 2026) ──
  // (1) Pera. pen_color_selector: 2× bílá ✓ na plném kolečku barvy pera.
  'lib/presentation/utils/pen_scan_helper.dart': 0,
  'lib/presentation/pages/insulin/insulin_pens_page.dart': 0,
  'lib/presentation/pages/insulin/add_pen_wizard_page.dart': 0,
  'lib/presentation/pages/insulin/pen_color_selector.dart': 2,
  // (2) Trendy / záznamy. hba1c: 1× bílý text v tmavé bublině grafu.
  'lib/presentation/pages/body_stats/hba1c_weight_trend_page.dart': 1,
  'lib/presentation/pages/blood_pressure/blood_pressure_entry_page.dart': 0,
  'lib/presentation/pages/meals_catalog/meals_catalog_page.dart': 0,
  'lib/presentation/pages/quick_add/quick_add_page.dart': 0,
  // (3) Účet / souhlas / e-mail / data.
  'lib/presentation/pages/consents/appka_nebezi_cela.dart': 0,
  'lib/presentation/pages/consents/reconsent_page.dart': 0,
  'lib/presentation/pages/account/overeni_emailu.dart': 0,
  'lib/presentation/pages/darovani/widgets/kategorie_prepinace.dart': 0,
  'lib/presentation/pages/settings/my_data_page.dart': 0,
  'lib/presentation/pages/settings/chatgpt_sekce.dart': 0,
  'lib/presentation/widgets/settings_restore_status_banner.dart': 0,
  // (4) Navigace / FAB / drobné. app_toggle: 1× bílý jezdec na akcentu.
  'lib/presentation/widgets/main_scaffold.dart': 0,
  'lib/presentation/widgets/fab_akce_definice.dart': 0,
  'lib/presentation/widgets/info_button.dart': 0,
  'lib/presentation/pages/menu/menu_page.dart': 0,
  'lib/presentation/widgets/ds/app_chip.dart': 0,
  'lib/presentation/widgets/ds/app_toggle.dart': 1,
  'lib/presentation/pages/food/barcode_scanner_page.dart': 0,
  'lib/presentation/pages/wizard/wizard_page.dart': 0,
  'lib/presentation/pages/wizard/v2/steps/wearables_step.dart': 0,
  'lib/main.dart': 0,
  // (5) Ladicí stránka.
  'lib/presentation/pages/debug/debug_page.dart': 0,
};

final RegExp _natvrdoHex = RegExp(r'\bColor\(0x');
// `\b` ⇒ `SemanticColors.x` / `GbColors.x` se nepočítá.
final RegExp _natvrdoColors = RegExp(r'\bColors\.(\w+)');

void main() {
  for (final e in prevedene.entries) {
    test('P5 ${e.key}: žádné barvy natvrdo', () {
      final text = File(e.key).readAsStringSync();
      expect(
        _natvrdoHex.allMatches(text).length,
        0,
        reason: '${e.key}: Color(0x…) natvrdo ⇒ context.gb / SemanticColors',
      );
      final jmena = _natvrdoColors
          .allMatches(text)
          .map((m) => m.group(1)!)
          .where((j) => j != 'transparent')
          .toList();
      final bile = jmena.where((j) => j == 'white').length;
      final ostatni = jmena.where((j) => j != 'white').toList();
      expect(
        ostatni,
        isEmpty,
        reason: '${e.key}: Colors.* natvrdo ⇒ context.gb / SemanticColors',
      );
      expect(
        bile,
        lessThanOrEqualTo(e.value),
        reason: '${e.key}: Colors.white jen na plné barevné ploše',
      );
    });
  }

  test('P5 SemanticColors: významové barvy Garminu mají PŮVODNÍ hodnoty', () {
    final text = File('lib/core/theme/semantic_colors.dart').readAsStringSync();
    for (final hex in <String>[
      '0xFF4ADE80', '0xFFFFFF00', '0xFFF59E0B', '0xFFE24B4A', '0xFF888888',
    ]) {
      expect(text.contains('Color($hex)'), isTrue, reason: hex);
    }
  });

  // ── RUN9d (majitel 10. 11.: „kontrasty - ano uprav prosim"): ve SVĚTLÉM
  //    režimu tři místa berou tmavší barvu z tématu (kontrast WCAG AA, test
  //    `p5d_kontrast_svetly_rezim_2026_11_10_test.dart`); tmavý režim a
  //    hodnoty `SemanticColors` beze změny (test P5-B níž). ──
  test('RUN9d světlý režim: nové hodnoty textu u 3 míst z RUN9c', () {
    // načítání pera (#FBBF24) ⇒ gb.warn; ❔ ideální hodnoty (#81C784,
    // #4CAF50) ⇒ gb.good; záložka „Z historie / Z gramů" bílá ⇒ gb.text.
    expect(GbColors.light.warn, const Color(0xFF8A500A));
    expect(GbColors.light.good, const Color(0xFF17703A));
    expect(GbColors.light.text, const Color(0xFF1E1810));
  });

  // ── RUN9c P5-B: nové tokeny = PŘESNĚ dřívější literál natvrdo (z gitu). ──
  test('P5-B SemanticColors: významové barvy mají PŮVODNÍ hodnoty', () {
    final puvodni = <String, (Color, Color)>{
      // Pera
      'penModra': (SemanticColors.penModra, const Color(0xFF1565C0)),
      'penSeda': (SemanticColors.penSeda, const Color(0xFF757575)),
      'penVlastniVychozi': (SemanticColors.penVlastniVychozi, Colors.teal),
      'seznamPerDlouhy': (SemanticColors.seznamPerDlouhy, Colors.indigo),
      'seznamPerRychly': (SemanticColors.seznamPerRychly, Colors.orange),
      'pruvodcePeraRychly': (SemanticColors.pruvodcePeraRychly, Colors.blue),
      'pruvodcePeraDlouhy': (SemanticColors.pruvodcePeraDlouhy, Colors.orange),
      'pruvodcePeraMix': (SemanticColors.pruvodcePeraMix, Colors.purple),
      'podtypFiasp': (SemanticColors.podtypFiasp, Colors.purple),
      'podtypNovorapid': (SemanticColors.podtypNovorapid, Colors.blue),
      'podtypHumalog': (SemanticColors.podtypHumalog, Colors.indigo),
      'podtypApidra': (SemanticColors.podtypApidra, Colors.teal),
      'podtypJiny': (SemanticColors.podtypJiny, Colors.grey),
      'pruvodcePeraHotovo': (SemanticColors.pruvodcePeraHotovo, Colors.green),
      'naplnDochazi': (SemanticColors.naplnDochazi, Colors.red),
      'naplnNizka': (SemanticColors.naplnNizka, Colors.orange),
      'naplnOk': (SemanticColors.naplnOk, Colors.green),
      'jehlaVymenit': (SemanticColors.jehlaVymenit, Colors.orange),
      'penSkenVarovani': (SemanticColors.penSkenVarovani, const Color(0xFFFBBF24)),
      'penSkenVarovaniTint':
          (SemanticColors.penSkenVarovaniTint, const Color(0x33FBBF24)),
      'penSkenHotovo': (SemanticColors.penSkenHotovo, const Color(0xFF4ADE80)),
      // Trendy / záznamy
      'grafHba1c': (SemanticColors.grafHba1c, Colors.red),
      'grafVaha': (SemanticColors.grafVaha, Colors.blueGrey),
      'tlakNormalni': (SemanticColors.tlakNormalni, Colors.green),
      'tlakZvyseny': (SemanticColors.tlakZvyseny, Colors.amber),
      'tlakHypertenze1': (SemanticColors.tlakHypertenze1, Colors.orange),
      'tlakHypertenze2': (SemanticColors.tlakHypertenze2, Colors.red),
      'tlakNezarazeno': (SemanticColors.tlakNezarazeno, Colors.grey),
      'katalogJistotaVysoka':
          (SemanticColors.katalogJistotaVysoka, const Color(0xFF2E7D32)),
      'katalogJistotaPriblizna':
          (SemanticColors.katalogJistotaPriblizna, const Color(0xFFE65100)),
      'katalogNoveJidlo':
          (SemanticColors.katalogNoveJidlo, const Color(0xFF9E9E9E)),
      'katalogBezVyskytu':
          (SemanticColors.katalogBezVyskytu, const Color(0xFFBDBDBD)),
      'snackVarovaniSvetle': (SemanticColors.snackVarovaniSvetle, Colors.orange),
      'snackChybaTmava': (SemanticColors.snackChybaTmava, Colors.red.shade700),
      // Souhlas / e-mail / darování
      'pozastaveno': (SemanticColors.pozastaveno, Colors.orange),
      'pozastavenoTmava':
          (SemanticColors.pozastavenoTmava, Colors.orange.shade800),
      'pozastavenoText': (SemanticColors.pozastavenoText, Colors.orange.shade900),
      'alarmyBezi': (SemanticColors.alarmyBezi, Colors.green),
      'alarmyBeziTmava': (SemanticColors.alarmyBeziTmava, Colors.green.shade800),
      'alarmyBeziText': (SemanticColors.alarmyBeziText, Colors.green.shade900),
      'emailNeovereny': (SemanticColors.emailNeovereny, const Color(0xFFE65100)),
      'emailUspech': (SemanticColors.emailUspech, const Color(0xFF2E7D32)),
      'emailChyba': (SemanticColors.emailChyba, const Color(0xFFC62828)),
      'darRizikoNizke': (SemanticColors.darRizikoNizke, Colors.green.shade600),
      'darRizikoStredni': (SemanticColors.darRizikoStredni, Colors.amber.shade700),
      'chatGptCerna': (SemanticColors.chatGptCerna, const Color(0xFF000000)),
      'chatGptBila': (SemanticColors.chatGptBila, const Color(0xFFFFFFFF)),
      'obnovaVarovaniTmava':
          (SemanticColors.obnovaVarovaniTmava, const Color(0xFFC47A35)),
      'obnovaChybaTmava':
          (SemanticColors.obnovaChybaTmava, const Color(0xFFE24B4A)),
      // Navigace / FAB / drobné
      'stin': (SemanticColors.stin, Colors.black),
      'naMediFab': (SemanticColors.naMediFab, const Color(0xFF231603)),
      'naMediCip': (SemanticColors.naMediCip, const Color(0xFF231706)),
      'naMediAvatar': (SemanticColors.naMediAvatar, const Color(0xFF2A1C0C)),
      'fabPero': (SemanticColors.fabPero, const Color(0xFFA855F7)),
      'fabPeroPozadi': (SemanticColors.fabPeroPozadi, const Color(0x29A855F7)),
      'idealniHodnoty': (SemanticColors.idealniHodnoty, Colors.green),
      'idealniHodnotyText':
          (SemanticColors.idealniHodnotyText, Colors.green.shade300),
      'naKamereRamecek': (SemanticColors.naKamereRamecek, Colors.white70),
      'naKamere': (SemanticColors.naKamere, Colors.white),
      'pruvodceNenastaveno':
          (SemanticColors.pruvodceNenastaveno, Colors.orange.shade800),
      'nahledPasmaNizko': (SemanticColors.nahledPasmaNizko, Colors.red.shade300),
      'nahledPasmaVCili': (SemanticColors.nahledPasmaVCili, Colors.green.shade400),
      'nahledPasmaVysoko':
          (SemanticColors.nahledPasmaVysoko, Colors.orange.shade300),
      'chybaStartu': (SemanticColors.chybaStartu, Colors.red),
      // Ladění
      'ladeniOk': (SemanticColors.ladeniOk, Colors.green),
      'ladeniAkce': (SemanticColors.ladeniAkce, Colors.deepOrange),
    };
    for (final e in puvodni.entries) {
      expect(
        e.value.$1.toARGB32(),
        e.value.$2.toARGB32(),
        reason: '${e.key}: hodnota se nesmí změnit',
      );
    }
  });
}
