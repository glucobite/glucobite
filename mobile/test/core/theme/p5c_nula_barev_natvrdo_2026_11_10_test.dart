// 🎨 RUN9c P5 (10. 11. 2026) — strážce celé appky: v `lib/` MIMO definici
// tématu (`lib/core/theme/`) a mimo generované překlady (`lib/l10n/`) nejsou
// žádné barvy natvrdo (`Colors.*` / `Color(0x…)`). Majitel 10. 11.:
// „1 uz ted -> vsak jde jen o vzhled ne zmeny pocitani atd...".
//
// ⭐ Významové barvy (hypo, hyper, alarmy, dávka, IOB …) mají své hodnoty
//    v `SemanticColors` — hlídají `p5_barvy_z_tematu_…` a `p5a_citlive_…`.
//
// Výjimky (zdůvodněné):
//   * `Colors.transparent` — nemá barvu;
//   * `Colors.white` jen v souborech níž (bílý text / ikona na PLNÉ barevné
//     ploše, ve světlém i tmavém režimu správně);
//   * komentáře `//` se nepočítají.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Soubor → kolik `Colors.white` smí zůstat.
const Map<String, int> bileVyjimky = <String, int>{
  // bílý text v tmavé bublině grafu (výchozí podklad fl_chart)
  'lib/presentation/pages/body_stats/hba1c_weight_trend_page.dart': 1,
  // bílá fajfka na plném kolečku barvy pera
  'lib/presentation/pages/insulin/pen_color_selector.dart': 2,
  // „Zavřít" na červené liště chyby (RUN9b)
  'lib/presentation/pages/profile/profile_page.dart': 1,
  // bílý jezdec přepínače na akcentu
  'lib/presentation/widgets/ds/app_toggle.dart': 1,
  // text zvolené záložky zdroje dávky (P5-A)
  'lib/presentation/widgets/meal_insight_card.dart': 1,
  // číslo na červeném tlačítku + text zvoleného červeného čipu (P5-A)
  'lib/presentation/widgets/rescue_dialog.dart': 2,
};

final RegExp _hex = RegExp(r'\bColor\(0x');
final RegExp _colors = RegExp(r'\bColors\.(\w+)');

String _bezKomentaru(String text) => text
    .split('\n')
    .map((r) {
      final i = r.indexOf('//');
      return i < 0 ? r : r.substring(0, i);
    })
    .join('\n');

void main() {
  test('P5: 0 barev natvrdo v lib/ mimo téma (výjimky zdůvodněné)', () {
    final nalezy = <String>[];
    final soubory = Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart'));
    for (final f in soubory) {
      final cesta = f.path.replaceAll(r'\', '/');
      if (cesta.startsWith('lib/core/theme/') ||
          cesta.startsWith('lib/l10n/')) {
        continue;
      }
      final text = _bezKomentaru(f.readAsStringSync());
      final hex = _hex.allMatches(text).length;
      if (hex > 0) nalezy.add('$cesta: Color(0x…) ×$hex');
      final jmena = _colors
          .allMatches(text)
          .map((m) => m.group(1)!)
          .where((j) => j != 'transparent')
          .toList();
      final bile = jmena.where((j) => j == 'white').length;
      final ostatni = jmena.where((j) => j != 'white').toList();
      if (ostatni.isNotEmpty) nalezy.add('$cesta: Colors.$ostatni');
      if (bile > (bileVyjimky[cesta] ?? 0)) {
        nalezy.add('$cesta: Colors.white ×$bile');
      }
    }
    expect(nalezy, isEmpty, reason: nalezy.join('\n'));
  });

  test('P5 korekce + odhad AI: tokeny mají PŮVODNÍ hodnoty (z gitu)', () {
    // dřív natvrdo Colors.lightBlue / .shade700, Colors.orange / .shade800,
    // Colors.amber / .shade700
    expect(SemanticColors.korekceLecbaHypa.toARGB32(), 0xFF03A9F4);
    expect(SemanticColors.korekceLecbaHypa.shade700.toARGB32(), 0xFF0288D1);
    expect(SemanticColors.korekceUpozorneni.toARGB32(), 0xFFFF9800);
    expect(SemanticColors.korekceUpozorneni.shade800.toARGB32(), 0xFFEF6C00);
    expect(SemanticColors.odhadAiUpozorneni.toARGB32(), 0xFFFFC107);
    expect(SemanticColors.odhadAiUpozorneni.shade700.toARGB32(), 0xFFFFA000);
  });
}
