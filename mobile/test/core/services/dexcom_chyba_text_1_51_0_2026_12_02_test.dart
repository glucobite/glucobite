// ⭐ 1.51.0 (snímek majitele 2. 12. 2026): Dexcom → „Poslední chyba“ ukazuje
// českou větu místo syrového textu knihovny (cs / en / sk), nikdy syrový text.
import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/dexcom_chyba_text.dart';
import 'package:mobile/l10n/app_localizations.dart';

void main() {
  const timeout = 'The request connection took longer than 0:00:15.000000 and it was aborted. '
      'To get rid of this exception, try raising the RequestOptions.connectTimeout above the '
      'duration of 0:00:15.000000 or improve the response time of the server.';

  test('druhy chyb', () {
    expect(DexcomChybaText.druh(timeout), DexcomChybaDruh.casovac);
    expect(DexcomChybaText.druh('Bad credentials'), DexcomChybaDruh.udaje);
    expect(DexcomChybaText.druh('Session expired'), DexcomChybaDruh.relace);
    expect(DexcomChybaText.druh('HTTP 500'), DexcomChybaDruh.server);
    expect(DexcomChybaText.kodHttp('HTTP 500'), '500');
    expect(DexcomChybaText.druh('account_changed'), DexcomChybaDruh.zmenaUctu);
    expect(DexcomChybaText.druh('SocketException: Failed host lookup'), DexcomChybaDruh.sit);
    expect(DexcomChybaText.druh('něco úplně jiného'), DexcomChybaDruh.jina);
  });

  for (final jaz in ['cs', 'en', 'sk']) {
    test('$jaz: věta pro člověka, nikdy syrový text', () {
      final l10n = lookupAppLocalizations(Locale(jaz));
      for (final syrova in [timeout, 'Bad credentials', 'Session expired', 'HTTP 503', 'account_changed', 'xyz']) {
        final t = DexcomChybaText.text(l10n, syrova);
        expect(t, isNotEmpty);
        expect(t, isNot(contains('RequestOptions')));
        expect(t, isNot(equals(syrova)));
      }
      expect(DexcomChybaText.text(l10n, 'HTTP 503'), contains('503'));
    });
  }

  test('stránka Dexcomu zobrazuje přeloženou větu', () {
    final s = File('lib/presentation/pages/cgm/sensor_dexcom_page.dart').readAsStringSync();
    expect(s, contains('value: DexcomChybaText.text(l10n, _lastError!),'));
    expect(s, isNot(contains('value: _lastError!,')));
  });
}
