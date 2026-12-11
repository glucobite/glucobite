// ⭐ PA-4 / U7-3 (15. 10. 2026, varianta B): „Zkusit znovu" po selhaném
// odečtu náplně ze zásob odečte STEJNOU zásobu jako první pokus.
//
// Modelová situace: první pokus vybere zásobu 11 (NovoRapid) a odečet
// selže (ztracená odpověď — server možná už odečetl). Mezitím se seznam
// zásob změní (nová zásoba 22 téhož typu je teď první). Dřív si retry
// znovu vzal `candidates.first` = 22 se STEJNÝM klíčem idempotence
// ⇒ server 409 ⇒ odečet se neprovedl. Teď retry nese `supplyId: 11`.
//
// Dnes (před U7-3) soubor nejde přeložit (`zasobaProOdecetNaplne`
// neexistuje) a statická kontrola `supplyId: odecitanaZasoba` padá.
// ⛔ Dávka ani výpočet — jen odečet zásob.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/presentation/pages/insulin/insulin_pens_page.dart';

/// Zdroják bez ohledu na konce řádků (checkout na Windows má CRLF).
String _zdroj(String cesta) =>
    File(cesta).readAsLinesSync().map((r) => r.trimRight()).join('\n');

void main() {
  group('PA-4 — výběr zásoby pro odečet náplně', () {
    test('první zásoba inzulinu se stejným typem', () {
      final zasoby = <Map<String, dynamic>>[
        {'id': 5, 'kind': 'needles'},
        {'id': 7, 'kind': 'insulin', 'insulin_type': 'long'},
        {'id': 11, 'kind': 'insulin', 'insulin_type': 'rapid'},
        {'id': 12, 'kind': 'insulin', 'insulin_type': 'rapid'},
      ];
      expect(zasobaProOdecetNaplne(zasoby, 'rapid'), 11);
      expect(zasobaProOdecetNaplne(zasoby, 'long'), 7);
      expect(zasobaProOdecetNaplne(zasoby, 'mix'), isNull);
      expect(zasobaProOdecetNaplne(const [], 'rapid'), isNull);
    });

    test('⭐ retry nese supplyId z prvního pokusu '
        '(statická kontrola zdrojáku)', () {
      final zdroj = _zdroj(
        'lib/presentation/pages/insulin/insulin_pens_page.dart',
      );
      final retry = zdroj.indexOf('label: l10n.suppliesRetry');
      expect(retry, greaterThan(0));
      final usek = zdroj.substring(retry, retry + 500);
      expect(usek, contains('klic: idempotencyKey,'));
      expect(usek, contains('supplyId: odecitanaZasoba,'));
      // Retry se známým `supplyId` si zásobu znovu nevybírá.
      expect(
        zdroj,
        contains('odecitanaZasoba ??\n'
            '          zasobaProOdecetNaplne(await repo.list(), insulinType)'),
      );
      // ⛔ Starý výběr `candidates.first` zmizel.
      expect(zdroj, isNot(contains('candidates.first')));
    });
  });
}
