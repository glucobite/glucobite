// Web 14. + 15. kolo (25. 11. 2026, majitel „udělej všecko“): drobnosti v 1.49.0.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/libre_link_up_service.dart';

Map<String, dynamic> _arb(String jaz) =>
    jsonDecode(File('lib/l10n/app_$jaz.arb').readAsStringSync()) as Map<String, dynamic>;

void main() {
  test('LibreLinkUp 429 / 430 = omezení přihlašování, jiné chyby ne', () {
    expect(jeOmezeniLlu('HTTP 429'), isTrue);
    expect(jeOmezeniLlu('HTTP 430'), isTrue);
    expect(jeOmezeniLlu('HTTP 401'), isFalse);
    expect(jeOmezeniLlu(null), isFalse);
    expect(jeOmezeniLlu(''), isFalse);
  });

  test('nové texty ve 3 jazycích', () {
    for (final jaz in ['cs', 'en', 'sk']) {
      final a = _arb(jaz);
      for (final k in ['lluOmezeniPrihlaseni', 'jednotkyJenCileAPrahy', 'loginUcetDeaktivovan']) {
        expect(a[k], isA<String>(), reason: '$jaz: $k');
      }
    }
    expect(_arb('cs')['jednotkyJenCileAPrahy'], contains('mmol/L'));
  });

  test('deaktivace už neslibuje „alarmy ze serveru“ a jmenuje správce', () {
    final cs = _arb('cs')['myDataDeactivateDialogBody'] as String;
    expect(cs, isNot(contains('alarmy ze serveru')));
    expect(cs, contains('správce vašeho serveru'));
    expect(cs, contains('DATA ZŮSTANOU'));
  });

  test('přihlášení: 403 account_deactivated ⇒ vlastní věta; bez sítě dál TP-7', () {
    final s = File('lib/presentation/pages/auth/login_page.dart').readAsStringSync();
    expect(s, contains("detail == 'account_deactivated'"));
    // server chyby přebaluje do `error` (main.py) — číst nejdřív `error`
    expect(s, contains("telo['error'] ?? telo['detail']"));
    expect(s, contains('l10n.loginUcetDeaktivovan'));
    expect(s.indexOf('l10n.loginServerNedostupny'), lessThan(s.indexOf('l10n.loginUcetDeaktivovan')));
  });

  test('LLU omezení se ukáže v průvodci i na stránce Libre', () {
    expect(File('lib/presentation/pages/wizard/v2/steps/cgm_connect_step.dart').readAsStringSync(),
        contains('l10n.lluOmezeniPrihlaseni'),);
    expect(File('lib/presentation/pages/cgm/sensor_libre_page.dart').readAsStringSync(),
        contains('l10n.lluOmezeniPrihlaseni'),);
  });

  test('1.49.1: věta u Jednotek zmiňuje průvodce (cíle i první hodnota ze senzoru)', () {
    for (final jaz in ['cs', 'en', 'sk']) {
      expect(_arb(jaz)['jednotkyJenCileAPrahy'], contains('mmol/L'), reason: jaz);
    }
    expect(_arb('cs')['jednotkyJenCileAPrahy'], contains('první hodnota ze senzoru'));
  });

  test('1.49.1: dobrovolná deaktivace = běžné odhlášení (ne forceLogout ⇒ bez karty „Byli jste odhlášeni“)', () {
    final s = File('lib/presentation/pages/settings/my_data_page.dart').readAsStringSync();
    final i = s.indexOf('await _api.deactivateAccount();');
    final blok = s.substring(i, i + 900);
    expect(blok, contains('getIt<AuthRepository>().logout()'));
    expect(blok, isNot(contains('getIt<AuthRepository>().forceLogout()')));
  });
}
