// ⭐ 1.52.0 (majitel 7. 12. 2026 „N1 a N2 -> udelat“, Zkušebna 1.51.0):
// N-1 — dialog připojení Dexcomu bez internetu / po vypršení času spojení
// ukáže větu o síti (DexcomChybaText), ⛔ ne radu o Account ID („špatné údaje“);
// chyba serveru (HTTP) dál radí Account ID (Dexcom hlásí špatné heslo i jako 500).
// N-2 — „průtok pera“ → „prostřik“ i ve Statistikách a v detailu jídla (cs).
// ⛔ N-3 (věta o sledujícím) se NEmění — rozhodnutí majitele 7. 12.
import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/dexcom_chyba_text.dart';
import 'package:mobile/l10n/app_localizations.dart';

void main() {
  final dialog = File('lib/presentation/widgets/dexcom_connection_tile.dart').readAsStringSync();

  test('N-1: síť / časový limit ⇒ věta DexcomChybaText, jinak rada o Account ID', () {
    final i = dialog.indexOf('final druh = DexcomChybaText.druh(syrova);');
    expect(i, greaterThan(0));
    final blok = dialog.substring(i, dialog.indexOf('_loading = false;', i));
    expect(blok, contains('druh == DexcomChybaDruh.sit || druh == DexcomChybaDruh.casovac'));
    expect(blok, contains('DexcomChybaText.text(AppLocalizations.of(context)!, syrova)'));
    expect(blok, contains("'Přihlášení neprošlo. \$_accountIdHint'"));
  });

  test('N-1: skutečná chyba z emulátoru bez sítě je „síť“, HTTP 500 ne', () {
    expect(DexcomChybaText.druh("SocketException: Failed host lookup: 'shareous1.dexcom.com'"),
        DexcomChybaDruh.sit,);
    expect(DexcomChybaText.druh('HTTP 500'), DexcomChybaDruh.server);
  });

  test('N-3 beze změny: věta o sledujícím v dialogu zůstává (majitel 7. 12.)', () {
    expect(dialog, contains('a aspoň jednoho sledujícího.'));
  });

  test('N-2: cs „prostřik“ ve Statistikách i v detailu jídla', () {
    final cs = lookupAppLocalizations(const Locale('cs'));
    expect(cs.insulinStatsPrimeNote, 'Dávky označené jako prostřik jsou z výpočtů vyloučeny.');
    expect(cs.mealDetailPrime, 'prostřik');
    final arb = File('lib/l10n/app_cs.arb').readAsStringSync();
    expect(arb.toLowerCase(), isNot(contains('průtok pera')));
  });
}
