/// ════════════════════════════════════════════════════════════════════════
/// RUN5-NAL N10 kolo 3 (31. 10. 2026, majitel „iteruj a oprav vsecko“).
///
/// A. 🔴 DK11 — gramáž léčby hypo (Nastavení → položky léčby hypo i
///    průvodce): „abc“ / „0“ se dřív (`double.tryParse`) POTICHU uložilo
///    jako „gramáž neznámá“. Teď chyba u pole + zablokované „Uložit“;
///    prázdné = neuvedeno (jako dřív); čárka i tečka.
/// B. Upozornění po jídle (`buildPostMealAlertText`, text jen česky) ⇒
///    čísla s čárkou jako `alarmMmol`; hraniční vstupy bez výjimky.
///
/// Dnes spadne (HEAD 0e3e13f3): `chybaGramuLecbyHypo` /
/// `gramyLecbyHypoZTextu` neexistují (test se nepřeloží), zdroje mají
/// `double.tryParse(_grams…)` a text upozornění „Dali jste 6.0 U“, „CGM 3.1“.
/// Po opravě projde.
///
/// ⛔ Podmínky upozornění, plánování, kanály ani alarmy se netestují ani
/// nemění — jen formát čísla v textu.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/notification_service.dart';
import 'package:mobile/core/utils/localized_number.dart';

String _zdroj(String cesta) => File(cesta).readAsStringSync();

void main() {
  group('A. DK11 — gramáž léčby hypo', () {
    test('carka_i_tecka_stejne_cislo_2026_10_31', () {
      expect(chybaGramuLecbyHypo('12,5'), isNull);
      expect(gramyLecbyHypoZTextu('12,5'), 12.5);
      expect(chybaGramuLecbyHypo('12.5'), isNull);
      expect(gramyLecbyHypoZTextu('12.5'), 12.5);
      expect(gramyLecbyHypoZTextu(' 4 '), 4.0);
    });

    test('prazdne_je_neuvedeno_jako_drive_2026_10_31', () {
      expect(chybaGramuLecbyHypo(''), isNull);
      expect(chybaGramuLecbyHypo('   '), isNull);
      expect(chybaGramuLecbyHypo(null), isNull);
      expect(gramyLecbyHypoZTextu(''), isNull);
      expect(gramyLecbyHypoZTextu(null), isNull);
    });

    test('nesmysl_neni_tiche_null_ale_chyba_pole_2026_10_31', () {
      for (final t in ['abc', '0', '-3', '1,2.3', '12,', '4 g']) {
        expect(chybaGramuLecbyHypo(t), isNotNull, reason: t);
      }
    });

    test('oba_editory_pouzivaji_kontrolu_a_neuklada_potichu_2026_10_31', () {
      for (final f in [
        'lib/presentation/pages/settings/rescue_items_page.dart',
        'lib/presentation/pages/wizard/v2/steps/rescue_step.dart',
      ]) {
        final z = _zdroj(f);
        expect(z.contains('double.tryParse(_grams'), isFalse, reason: f);
        expect(z, contains('errorText: chybaGramuLecbyHypo('), reason: f);
        expect(z, contains('chybaGramuLecbyHypo('), reason: f);
        expect(z, contains('gramyLecbyHypoZTextu('), reason: f);
        expect(z.contains('je ZÁMĚR, ne chyba'), isFalse, reason: f);
      }
    });
  });

  group('B. Upozornění po jídle — čárka, hraniční vstupy', () {
    final now = DateTime(2026, 10, 31, 15);

    test('cerstve_cisla_s_carkou_hodnota_stejna_2026_10_31', () {
      final hypo = NotificationService.buildPostMealAlertText(
        mealName: 'oběd',
        alertLevel: 'hypo',
        cgmAtCheck: 3.1,
        linkedDoseTotalU: 6.5,
        mealTimestamp: now.subtract(const Duration(hours: 2)),
        now: now,
      );
      expect(hypo.title, contains('CGM 3,1'));
      expect(hypo.body, 'Dali jste 6,5 U. Snězte záchranné sacharidy.');

      final high = NotificationService.buildPostMealAlertText(
        mealName: 'oběd',
        alertLevel: 'high',
        cgmAtCheck: 13.4,
        linkedDoseTotalU: 4.0,
        mealTimestamp: now.subtract(const Duration(hours: 2, minutes: 30)),
        now: now,
      );
      expect(high.title, contains('CGM 13,4'));
      expect(high.title, contains('2,5h po oběd'));
      expect(high.body, contains('4,0 U'));
    });

    test('stary_zaznam_davka_s_carkou_2026_10_31', () {
      final t = NotificationService.buildPostMealAlertText(
        mealName: 'oběd',
        alertLevel: 'low',
        cgmAtCheck: 4.2,
        linkedDoseTotalU: 6.0,
        mealTimestamp: now.subtract(const Duration(hours: 48)),
        now: now,
      );
      expect(t.isStale, isTrue);
      expect(t.body, contains('CGM 4,2 mmol/L (dávka 6,0 U)'));
    });

    test('hranicni_vstupy_bez_vyjimky_2026_10_31', () {
      for (final level in ['hypo', 'low', 'high', 'neznamy']) {
        for (final dose in <double?>[null, 0, 999.95]) {
          for (final cgm in <double>[0, 2.2, 33.3, 1000]) {
            for (final meal in <DateTime?>[
              null,
              now,
              now.subtract(const Duration(hours: 2)),
              now.subtract(const Duration(hours: 30)),
              now.subtract(const Duration(days: 400)),
            ]) {
              final t = NotificationService.buildPostMealAlertText(
                mealName: '',
                alertLevel: level,
                cgmAtCheck: cgm,
                linkedDoseTotalU: dose,
                mealTimestamp: meal,
                now: now,
              );
              expect(t.title, isNotEmpty);
              expect(t.body, isNotEmpty);
              // Žádná desetinná TEČKA mezi číslicemi (text je česky).
              expect(RegExp(r'\d\.\d').hasMatch('${t.title} ${t.body}'),
                  isFalse,
                  reason: '$level $dose $cgm $meal',);
              if (dose == null) expect(t.body, contains('?'));
            }
          }
        }
      }
    });
  });
}
