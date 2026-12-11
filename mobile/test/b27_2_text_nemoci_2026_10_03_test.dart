// ⭐ B27.2 (3. 10. 2026, runbook B27.2, M-098): nemoc a ketony — jeden text
// bez směru dávky, ze serveru; mobil ho jen zobrazí (dashboard i kalkulačka).
//
// Model z runbooku: Oura teplota +0,6 °C ⇒ dnes v kalkulačce „Zvažte
// opatrnější dávku" (člověk při nemoci ubere ⇒ riziko vysoké glykémie
// a ketóz); nově text „Inzulin nevysazujte … ketony (hlavně nad 11,1 mmol/l)"
// (🔁 U14 / E1, 18. 10. 2026: VĚDOMĚ vykání — server i mobil naráz).
//
// Dnes spadne:
//  * `SickDayResult` nezná `text` / `nadpis` / `kSickDayTextZaloha`,
//  * `_SickDayBanner` má natvrdo „Buďte opatrnější s dávkováním",
//  * `meal_insight_card.dart` má natvrdo „Zvažte opatrnější dávku".
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/oura_api_client.dart';

const _textOura06 =
    '🤒 Možná nemoc (Oura: teplota +0,6 °C). Inzulin nevysazujte — při nemoci '
    'potřeba inzulinu často roste. Měřte častěji glykémii a ketony (hlavně nad '
    '11,1 mmol/l). Postup při nemoci proberte s lékařem.';

const _zakazane = ['opatrnější dávk', 'opatrnejsi davk', '13,9'];

/// Rozbalí `\uXXXX` escapy (zdrojáky mobilu je hojně používají) a zahodí
/// řádkové komentáře, aby strážní test viděl skutečný text v UI.
String _textZdroje(String zdroj) {
  final bezKomentaru = zdroj
      .split('\n')
      .where((r) => !r.trimLeft().startsWith('//'))
      .join('\n');
  final rozbaleno = bezKomentaru.replaceAllMapped(
    RegExp(r'\\u([0-9a-fA-F]{4})'),
    (m) => String.fromCharCode(int.parse(m.group(1)!, radix: 16)),
  );
  return rozbaleno.toLowerCase();
}

String _vyrez(String soubor, String od, String po) {
  final zdroj = File(soubor).readAsStringSync();
  final a = zdroj.indexOf(od);
  expect(a, isNot(-1), reason: '$soubor: chybí „$od"');
  final b = zdroj.indexOf(po, a + od.length);
  expect(b, isNot(-1), reason: '$soubor: chybí „$po"');
  return zdroj.substring(a, b);
}

void main() {
  group('B27.2 text nemoci', () {
    test('text_nemoci_ze_serveru_model_oura_06_2026_10_03', () {
      final r = SickDayResult.fromJson(const {
        'detected': true,
        'severity': 'alert',
        'temp_deviation': 0.6,
        'nadpis': 'Možná nemoc',
        'text': _textOura06,
        'recommended_actions': [_textOura06],
      });
      expect(r.text, _textOura06);
      expect(r.nadpis, 'Možná nemoc');
    });

    test('text_nemoci_starsi_server_zalozni_konstanta_2026_10_03', () {
      // Starší server: pole `text` nepošle, v `recommended_actions` má
      // staré rady — ty se NESMÍ zobrazit.
      final r = SickDayResult.fromJson(const {
        'detected': true,
        'severity': 'urgent',
        'recommended_actions': [
          'Zvazte opatrnejsi davkovani inzulinu',
          'Monitorujte ketony pri CGM > 13,9 mmol/L',
        ],
      });
      expect(r.text, kSickDayTextZaloha);
      expect(r.nadpis, 'Možná nemoc');
      expect(
        const SickDayResult(detected: true, severity: 'warning').nadpis,
        'Tělo pod zátěží',
      );
    });

    test('zalozni_text_stejna_veta_jako_server_2026_10_03', () {
      expect(kSickDayTextZaloha, contains('Inzulin nevysazujte'));
      expect(kSickDayTextZaloha, contains('Měřte častěji'));
      expect(kSickDayTextZaloha, contains('hlavně nad 11,1 mmol/l'));
      expect(kSickDayTextZaloha, contains('Postup při nemoci proberte'));
      final mala = kSickDayTextZaloha.toLowerCase();
      expect(mala.contains('dávk'), isFalse);
      for (final z in _zakazane) {
        expect(mala.contains(z), isFalse, reason: z);
      }
    });

    test('strazni_text_nemoci_bez_opatrnejsi_davky_a_13_9_2026_10_03', () {
      final mista = <String, String>{
        'dashboard _SickDayBanner': _vyrez(
          'lib/presentation/pages/dashboard/dashboard_page.dart',
          'class _SickDayBannerState',
          '\nclass ',
        ),
        'kalkulačka (meal_insight_card)': _vyrez(
          'lib/presentation/widgets/meal_insight_card.dart',
          'M298c: Sick day warning',
          '// Pizza effect',
        ),
        'SickDayResult': _vyrez(
          'lib/data/remote/oura_api_client.dart',
          'kSickDayTextZaloha =',
          'enum MorningStrainFreshness',
        ),
      };
      for (final e in mista.entries) {
        final text = _textZdroje(e.value);
        for (final z in _zakazane) {
          expect(text.contains(z), isFalse, reason: '${e.key}: „$z"');
        }
        // Kalkulačka ani dashboard nesmí mít vlastní radu o dávkování.
        expect(text.contains('dávkování'), isFalse, reason: e.key);
      }
    });
  });
}
