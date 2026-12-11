// 🎨 RUN9c P5-A (10. 11. 2026) — strážce: CITLIVÉ obrazovky (návrh dávky,
// hypo, alarmy, aktivní inzulín, export) nemají barvy natvrdo
// (`Colors.*` / `Color(0x…)`). Majitel 10. 11.: „1 uz ted -> vsak jde jen
// o vzhled ne zmeny pocitani atd...".
//
// ⭐ Neutrální šedé plochy / texty / rámečky ⇒ `context.gb` (mění se ve
//    světlém režimu — to je smysl P5).
// ⛔ VÝZNAMOVÉ barvy (hypo, alarmy, varování u dávky, IOB, karanténa, stav
//    oprávnění k alarmům…) mají v [SemanticColors] PŘESNĚ původní hodnotu
//    — hlídá poslední test (hex z gitu před převodem).
//
// Povoleno: `Colors.transparent` a `Colors.white` jen tam, kde je u souboru
// výjimka (bílý text na plné barevné ploše).
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Soubor → kolik `Colors.white` smí zůstat.
const Map<String, int> prevedene = <String, int>{
  // ---- hypo + alarmy ----
  // 2× bílé: číslo na červeném tlačítku kusů + text zvoleného červeného čipu.
  'lib/presentation/widgets/rescue_dialog.dart': 2,
  'lib/presentation/pages/notifications/notifications_page.dart': 0,
  'lib/presentation/widgets/notification_detail_dialog.dart': 0,
  'lib/presentation/pages/settings/exact_alarm_status_row.dart': 0,
  // ---- bolus / IOB / jídlo ----
  // 1× bílé: text zvolené záložky zdroje dávky (Z historie / Z gramů).
  'lib/presentation/widgets/meal_insight_card.dart': 1,
  'lib/presentation/widgets/nutrition_card.dart': 0,
  'lib/presentation/pages/quick_add/bolus_offer_after_meal.dart': 0,
  'lib/presentation/widgets/upozorneni_korekce_box.dart': 0,
  'lib/presentation/widgets/pen_unknown_iob_warning.dart': 0,
  'lib/presentation/widgets/karantena_davky_iob_varovani.dart': 0,
  'lib/presentation/pages/settings/iob_nastaveni_page.dart': 0,
  // ---- export ----
  'lib/presentation/pages/export/export_page.dart': 0,
  'lib/presentation/pages/export/vydane_odkazy_page.dart': 0,
};

final RegExp _natvrdoHex = RegExp(r'\bColor\(0x');
// `\b` ⇒ `SemanticColors.x` / `GbColors.x` se nepočítá.
final RegExp _natvrdoColors = RegExp(r'\bColors\.(\w+)');

/// Token → (zápis v semantic_colors.dart, původní ARGB z gitu před převodem,
/// použité odstíny `shadeN` → ARGB).
class _Puvodni {
  const _Puvodni(this.barva, this.zapis, this.argb, [this.odstiny = const {}]);
  final Color barva;
  final String zapis;
  final int argb;
  final Map<int, int> odstiny;
}

final Map<String, _Puvodni> _puvodniHodnoty = <String, _Puvodni>{
  // hypo (rescue_dialog: dřív Colors.red / .shade700, Colors.orange)
  'hypoLecbaCervena': const _Puvodni(
      SemanticColors.hypoLecbaCervena, 'Colors.red', 0xFFF44336, {700: 0xFFD32F2F},),
  'snackOffline': const _Puvodni(SemanticColors.snackOffline, 'Colors.orange', 0xFFFF9800),
  // alarmy (notifications_page: ikony dlaždic alarmů)
  'alarmNizkaGlykemie': const _Puvodni(SemanticColors.alarmNizkaGlykemie, 'Colors.red', 0xFFF44336),
  'alarmVysokaGlykemie': const _Puvodni(SemanticColors.alarmVysokaGlykemie, 'Colors.orange', 0xFFFF9800),
  'alarmStoupani': const _Puvodni(SemanticColors.alarmStoupani, 'Colors.amber', 0xFFFFC107),
  'alarmKlesani': const _Puvodni(SemanticColors.alarmKlesani, 'Colors.blue', 0xFF2196F3),
  'alarmRychleStoupani': const _Puvodni(SemanticColors.alarmRychleStoupani, 'Colors.deepOrange', 0xFFFF5722),
  'alarmPomalyPokles': const _Puvodni(SemanticColors.alarmPomalyPokles, 'Colors.teal', 0xFF009688),
  'alarmZtrataSignalu': const _Puvodni(SemanticColors.alarmZtrataSignalu, 'Colors.grey', 0xFF9E9E9E),
  'alarmRizikoHypa': const _Puvodni(SemanticColors.alarmRizikoHypa, 'Color(0xFFF59E0B)', 0xFFF59E0B),
  'alarmNocniHypo': const _Puvodni(SemanticColors.alarmNocniHypo, 'Color(0xFF5C6BC0)', 0xFF5C6BC0),
  'pripominkaPizza': const _Puvodni(SemanticColors.pripominkaPizza, 'Color(0xFFFF6F00)', 0xFFFF6F00),
  'alarmPredikceHypa': const _Puvodni(SemanticColors.alarmPredikceHypa, 'Color(0xFFE53935)', 0xFFE53935),
  'upozorneniKorekce': const _Puvodni(
      SemanticColors.upozorneniKorekce, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'kontrolaPoJidle': const _Puvodni(SemanticColors.kontrolaPoJidle, 'Colors.teal', 0xFF009688),
  'pripominkaTlaku': const _Puvodni(SemanticColors.pripominkaTlaku, 'Colors.purple', 0xFF9C27B0),
  'pripominkaDavky': const _Puvodni(SemanticColors.pripominkaDavky, 'Colors.teal', 0xFF009688),
  'notifikacePovoleny': const _Puvodni(SemanticColors.notifikacePovoleny, 'Colors.green', 0xFF4CAF50),
  'notifikaceZakazany': const _Puvodni(SemanticColors.notifikaceZakazany, 'Colors.red', 0xFFF44336),
  'notifikaceNeznamy': const _Puvodni(SemanticColors.notifikaceNeznamy, 'Colors.orange', 0xFFFF9800),
  'dialogZatemneni': const _Puvodni(SemanticColors.dialogZatemneni, 'Colors.black', 0xFF000000),
  // exact_alarm_status_row („Povolit" u přesných budíků)
  'exactAlarmPovolit': const _Puvodni(SemanticColors.exactAlarmPovolit, 'Color(0xFFC47A35)', 0xFFC47A35),
  // IOB (pen_unknown_iob_warning, karantena_davky_iob_varovani, iob_nastaveni)
  'iobVarovaniJantar': const _Puvodni(SemanticColors.iobVarovaniJantar, 'Color(0xFFFBBF24)', 0xFFFBBF24),
  'iobVarovaniJantarPodklad':
      const _Puvodni(SemanticColors.iobVarovaniJantarPodklad, 'Color(0x33FBBF24)', 0x33FBBF24),
  // karta dávky (meal_insight_card)
  'davkaZalozkaHistorie': const _Puvodni(
      SemanticColors.davkaZalozkaHistorie, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'davkaZalozkaGramy': const _Puvodni(
      SemanticColors.davkaZalozkaGramy, 'Colors.blue', 0xFF2196F3, {700: 0xFF1976D2},),
  'davkaGlukometr': const _Puvodni(
      SemanticColors.davkaGlukometr, 'Colors.lightBlue', 0xFF03A9F4, {700: 0xFF0288D1},),
  'davkaNedavnaLecbaHypa': const _Puvodni(
      SemanticColors.davkaNedavnaLecbaHypa, 'Colors.lightBlue', 0xFF03A9F4, {700: 0xFF0288D1},),
  'davkaRegenerace': const _Puvodni(
      SemanticColors.davkaRegenerace, 'Colors.amber', 0xFFFFC107, {700: 0xFFFFA000},),
  'davkaNemoc': const _Puvodni(
      SemanticColors.davkaNemoc, 'Colors.amber', 0xFFFFC107, {700: 0xFFFFA000},),
  'davkaPizza': const _Puvodni(
      SemanticColors.davkaPizza, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'davkaDuvodHistorie': const _Puvodni(
      SemanticColors.davkaDuvodHistorie, 'Colors.blueGrey', 0xFF607D8B, {300: 0xFF90A4AE},),
  'davkaStropIob': const _Puvodni(
      SemanticColors.davkaStropIob, 'Colors.orange', 0xFFFF9800, {800: 0xFFEF6C00},),
  'davkaNavrh': const _Puvodni(
      SemanticColors.davkaNavrh, 'Colors.blue', 0xFF2196F3, {700: 0xFF1976D2},),
  'davkaUpravaStropem': const _Puvodni(
      SemanticColors.davkaUpravaStropem, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'davkaSnezSacharidy': const _Puvodni(
      SemanticColors.davkaSnezSacharidy, 'Colors.green', 0xFF4CAF50, {700: 0xFF388E3C},),
  'davkaKonfliktGlukometru': const _Puvodni(
      SemanticColors.davkaKonfliktGlukometru, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'davkaStareCgm': const _Puvodni(
      SemanticColors.davkaStareCgm, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'davkaIobNesynchronizovany': const _Puvodni(
      SemanticColors.davkaIobNesynchronizovany, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'davkaBezDat': const _Puvodni(SemanticColors.davkaBezDat, 'Colors.blue', 0xFF2196F3),
  'davkaChyba': const _Puvodni(SemanticColors.davkaChyba, 'Colors.red', 0xFFF44336),
  'davkaChybiVstupy': const _Puvodni(SemanticColors.davkaChybiVstupy, 'Colors.amber', 0xFFFFC107),
  'davkaPorceSedaTmavy': const _Puvodni(SemanticColors.davkaPorceSedaTmavy, 'Colors.grey', 0xFF9E9E9E),
  'usdaVlaknina': const _Puvodni(
      SemanticColors.usdaVlaknina, 'Colors.amber', 0xFFFFC107, {700: 0xFFFFA000},),
  // potravina (nutrition_card)
  'duveraPotravinyA': const _Puvodni(SemanticColors.duveraPotravinyA, 'Colors.green', 0xFF4CAF50),
  'duveraPotravinyB': const _Puvodni(SemanticColors.duveraPotravinyB, 'Colors.blue', 0xFF2196F3),
  'duveraPotravinyC': const _Puvodni(SemanticColors.duveraPotravinyC, 'Colors.grey', 0xFF9E9E9E),
  'duveraPotravinyJina': const _Puvodni(SemanticColors.duveraPotravinyJina, 'Colors.orange', 0xFFFF9800),
  'potravinaUlozenoDne': const _Puvodni(
      SemanticColors.potravinaUlozenoDne, 'Colors.blueGrey', 0xFF607D8B, {400: 0xFF78909C},),
  'potravinaPrumerBls': const _Puvodni(
      SemanticColors.potravinaPrumerBls, 'Colors.amber', 0xFFFFC107, {700: 0xFFFFA000},),
  'potravinaChybaPorce': const _Puvodni(
      SemanticColors.potravinaChybaPorce, 'Colors.red', 0xFFF44336, {700: 0xFFD32F2F},),
  'makroSacharidy': const _Puvodni(SemanticColors.makroSacharidy, 'Colors.orange', 0xFFFF9800),
  'makroBilkoviny': const _Puvodni(SemanticColors.makroBilkoviny, 'Color(0xFFE57373)', 0xFFE57373),
  'makroTuky': const _Puvodni(SemanticColors.makroTuky, 'Colors.amber', 0xFFFFC107),
  'makroEnergie': const _Puvodni(SemanticColors.makroEnergie, 'Colors.blue', 0xFF2196F3),
  'makroVlaknina': const _Puvodni(SemanticColors.makroVlaknina, 'Colors.green', 0xFF4CAF50),
  'potravinaZaznamenat': const _Puvodni(
      SemanticColors.potravinaZaznamenat, 'Colors.green', 0xFF4CAF50, {700: 0xFF388E3C},),
  // export (export_page, vydane_odkazy_page)
  'exportVarovani': const _Puvodni(
      SemanticColors.exportVarovani, 'Colors.orange', 0xFFFF9800, {700: 0xFFF57C00},),
  'exportKompletniOk': const _Puvodni(SemanticColors.exportKompletniOk, 'Colors.green', 0xFF4CAF50),
  'exportKompletniMalo': const _Puvodni(SemanticColors.exportKompletniMalo, 'Colors.orange', 0xFFFF9800),
  'odkazPlatny': const _Puvodni(SemanticColors.odkazPlatny, 'Colors.green', 0xFF4CAF50),
  'odkazStavNeznamy': const _Puvodni(SemanticColors.odkazStavNeznamy, 'Colors.orange', 0xFFFF9800),
};

void main() {
  for (final e in prevedene.entries) {
    test('P5-A ${e.key}: žádné barvy natvrdo', () {
      // Komentáře (`// …`) se nepočítají (karta dávky v nich popisuje
      // dřívější `Colors.grey.shade900`).
      final text = File(e.key)
          .readAsLinesSync()
          .map((r) => r.split('//').first)
          .join('\n');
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

  test('P5-A SemanticColors: významové barvy mají PŮVODNÍ hodnoty', () {
    final text = File('lib/core/theme/semantic_colors.dart').readAsStringSync();
    expect(text, contains('// ── RUN9c P5-A ──'));
    // Stávající tokeny, které P5-A znovu používá (beze změny hodnot).
    expect(SemanticColors.alarmRisk.toARGB32(), 0xFFE24B4A);
    expect(SemanticColors.snackUspech.toARGB32(), 0xFF4CAF50);
    expect(SemanticColors.snackChyba.toARGB32(), 0xFFF44336);
    for (final e in _puvodniHodnoty.entries) {
      final p = e.value;
      expect(
        text.contains('static const ${e.key} = ${p.zapis};'),
        isTrue,
        reason: '${e.key} = ${p.zapis}',
      );
      expect(p.barva.toARGB32(), p.argb, reason: e.key);
      for (final o in p.odstiny.entries) {
        expect((p.barva as MaterialColor)[o.key]!.toARGB32(), o.value,
            reason: '${e.key}.shade${o.key}',);
      }
    }
  });
}
