// ⭐ B25.4 (3. 10. 2026, runbook B25.4, M-129 zbytek; nález noci N3-B27-3):
// banner nízké recovery v kalkulačce dávky BEZ rady se směrem dávky.
//
// Model: ranní HRV pod průměrem ⇒ dnes kalkulačka „Dnes nízká recovery →
// zvažte opatrnější korekci" (člověk si ubere dávku ⇒ zůstane vysoko);
// nově „Dnes nižší recovery … častěji se koukni na glykémii".
//
// Dnes spadne:
//  * `AppLocalizations` nemá `recoveryLowBanner`,
//  * `meal_insight_card.dart` má natvrdo „zvažte opatrnější korekci".
// Výpočet dávky ani příznak `recoveryLow` se nemění (jen text).
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/l10n/app_localizations_en.dart';
import 'package:mobile/l10n/app_localizations_sk.dart';

const _zakazane = [
  'opatrn',
  'korekc',
  'correction',
  'cautious',
  'dávku sniž',
  'uber',
];

void main() {
  group('B25.4 banner nízké recovery', () {
    test('recovery_banner_bez_rady_k_davce_cs_en_sk_2026_10_03', () {
      final texty = <String, String>{
        'cs': AppLocalizationsCs().recoveryLowBanner,
        'en': AppLocalizationsEn().recoveryLowBanner,
        'sk': AppLocalizationsSk().recoveryLowBanner,
      };
      for (final e in texty.entries) {
        final t = e.value.toLowerCase();
        for (final z in _zakazane) {
          expect(t.contains(z), isFalse, reason: '${e.key}: „$z"');
        }
        expect(t.contains('hrv'), isTrue, reason: e.key);
      }
      // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
      expect(texty['cs'], contains('častěji se koukněte na glykémii'));
      expect(texty['cs'], contains('Aplikace dávku nemění'));
    });

    test('recovery_banner_v_kalkulacce_z_l10n_2026_10_03', () {
      final zdroj = File(
        'lib/presentation/widgets/meal_insight_card.dart',
      ).readAsStringSync();
      final a = zdroj.indexOf('if (state.recoveryLow');
      expect(a, isNot(-1));
      final b = zdroj.indexOf('M298c: Sick day warning', a);
      expect(b, isNot(-1));
      final vyrez = zdroj.substring(a, b);
      expect(vyrez.contains('recoveryLowBanner'), isTrue);
      final bezKomentaru = vyrez
          .split('\n')
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n')
          .toLowerCase();
      expect(bezKomentaru.contains('opatrnější'), isFalse);
      expect(bezKomentaru.contains('korekci'), isFalse);
    });
  });
}
