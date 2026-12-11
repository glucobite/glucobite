import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/l10n/app_localizations_en.dart';
import 'package:mobile/l10n/app_localizations_sk.dart';
import 'package:mobile/presentation/pages/profile/profile_page.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

/// ⭐ B1 (medicínský audit M-013, 2. 10. 2026): korekční cíl — přejmenovat
/// a vysvětlit. Posuvník `target_postmeal` v profilu se jmenoval „cíl po
/// jídle 2–3 h", ale kalkulačka na něj počítá KAŽDOU korekci (po jídle,
/// nalačno i v noci). Jen text — hodnota ani výpočet se nemění.
///
/// PŘED ZMĚNOU PADAJÍ (dnes spadne → po opravě projde): všechny testy v tomto
/// souboru — `kKorekcniCilNadpis`, `kKorekcniCilZdroj`, `korekcniCilPopis`
/// a `korekceRadekText` neexistovaly (kompilace), profil obsahoval staré
/// texty a nápověda „Klasický výpočet" říkala jen „cíl".
///
///     cd mobile && flutter test test/presentation/korekcni_cil_b1_2026_10_02_test.dart
void main() {
  group('B1 profil — korekční cíl', () {
    test('nadpis posuvníku je „Korekční cíl"_2026_10_02', () {
      expect(kKorekcniCilNadpis, 'Korekční cíl');
    });

    test('popis pro BFU: každá korekce + střed rozmezí s číslem_2026_10_02',
        () {
      final popis = korekcniCilPopis((3.8 + 7.8) / 2);
      // 🟡 U4 (11. 10. 2026): text vyká (rozhodnutí majitele 8. 10.).
      expect(
        popis,
        'Na tuhle hodnotu appka počítá každou korekci — po jídle, nalačno '
        'i v noci. Když ji nenastavíte, použije se střed vašeho cílového '
        'rozmezí (teď 5,8 mmol/L).',
      );
      // výchozí rozmezí 3,9–10,0 ⇒ 7,0 (stejně jako server round(6.95, 1));
      // 1611 (28. 10. 2026): česká věta ⇒ desetinná čárka.
      expect(korekcniCilPopis((3.9 + 10.0) / 2), contains('(teď 7,0 mmol/L)'));
    });

    test('místo nedoloženého doporučení odkaz na lékaře_2026_10_02', () {
      // 🟡 U4 (11. 10. 2026): vykání.
      expect(kKorekcniCilZdroj,
          'Hodnotu si nastavte podle doporučení svého lékaře.',);
    });

    test('v profilu nezůstal starý text „Cíl po jídle" ani doporučení '
        '7.0 / 6.5 / 6.0_2026_10_02', () {
      final f = File('lib/presentation/pages/profile/profile_page.dart');
      expect(f.existsSync(), isTrue, reason: 'test se pouští z mobile/');
      final src = f.readAsStringSync();
      for (final stary in [
        'C\\u00EDl po j\\u00EDdle',
        'Cíl po jídle',
        'Kam by m\\u011Bla glyk\\u00E9mie doj\\u00EDt',
        'Kam by měla glykémie dojít',
        'Konzervativn\\u00ED 7.0',
        'Konzervativní 7.0',
      ]) {
        expect(src.contains(stary), isFalse, reason: 'zbyl text: $stary');
      }
      // sloupec / pole se NEpřejmenovává (sync se serverem beze změny)
      expect(src, contains("fields['target_postmeal'] = _targetPostmeal"));
    });
  });

  group('B1 karta dávky — řádek korekce', () {
    test('„Korekce (8.0 → korekční cíl 5.8)"_2026_10_02', () {
      expect(korekceRadekText(8.0, 5.8), 'Korekce (8.0 → korekční cíl 5.8)');
    });

    test('server cíl neposlal ⇒ „?" (nic nezmizí potichu)_2026_10_02', () {
      expect(korekceRadekText(8.0, null), 'Korekce (8.0 → korekční cíl ?)');
    });
  });

  group('B1 nápověda „Klasický výpočet" — stejné slovo', () {
    test('cs / en / sk_2026_10_02', () {
      expect(AppLocalizationsCs().settingsBolusMethodClassic,
          contains('Korekce = (aktuální - korekční cíl) / ISF'),);
      expect(AppLocalizationsEn().settingsBolusMethodClassic,
          contains('Correction = (current - correction target) / ISF'),);
      expect(AppLocalizationsSk().settingsBolusMethodClassic,
          contains('Korekcia = (aktuálna - korekčný cieľ) / ISF'),);
    });
  });
}
