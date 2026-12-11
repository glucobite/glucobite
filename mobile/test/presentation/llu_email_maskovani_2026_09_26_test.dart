// V4-Z (PŘEDAT V4-C č. 2, MCG03): e-mail účtu LibreLinkUp se v UI
// ⛔ NIKDY neukáže celý. Kontrakt V4-C: `maskLluEmail` je JEDINÉ povolené
// zobrazení e-mailu LLU v UI i v logu.
//
// Dnes (před V4-Z) by spadl: `lluPripojenoPodtitulek` neexistuje (soubor se
// nezkompiluje) a věcně `sensor_libre_page.dart` skládal podtitulek jako
// `'${l10n.settingsLluConnected} — ${state.lluEmail}'` ⇒ celý e-mail.
//
// ⚠️ Flutter se v balíku nespouštěl — ověří majitel přes `gb.ps1 mobil`.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/presentation/pages/cgm/sensor_libre_page.dart';

/// Zdroják bez řádkových komentářů (aby test nechytal zmínku v komentáři).
String _bezKomentaru(String cesta) => File(cesta)
    .readAsLinesSync()
    .where((r) => !r.trimLeft().startsWith('//'))
    .join('\n');

void main() {
  group('MCG03 — podtitulek přihlášeného LLU účtu', () {
    test('⭐ celý e-mail se v podtitulku NEOBJEVÍ', () {
      const email = 'jana.novakova@example.com';
      final text = lluPripojenoPodtitulek('Připojeno', email);
      expect(text, 'Připojeno — ja***@e***.com');
      expect(text, isNot(contains(email)));
      expect(text, isNot(contains('jana.novakova')));
      expect(text, isNot(contains('example')));
    });

    test('krátký e-mail i překlep bez „@" — nic z něj neprosákne', () {
      expect(
        lluPripojenoPodtitulek('Připojeno', 'ab@example.com'),
        'Připojeno — ***@e***.com',
      );
      expect(
        lluPripojenoPodtitulek('Připojeno', 'jananovakova'),
        'Připojeno — ***',
      );
    });

    test('podtitulek používá tutéž masku jako log (jeden kontrakt)', () {
      const email = 'jana.dvorakova@example.org';
      expect(
        lluPripojenoPodtitulek('X', email),
        'X — ${maskLluEmail(email)}',
      );
    });

    test('⭐ stránka neskládá podtitulek ze syrového `state.lluEmail`', () {
      final zdroj =
          _bezKomentaru('lib/presentation/pages/cgm/sensor_libre_page.dart');
      // Pozitivní kontrola: funkce se opravdu volá (test neběží naprázdno).
      expect(zdroj, contains('lluPripojenoPodtitulek('));
      expect(
        zdroj,
        isNot(contains(r'${state.lluEmail}')),
        reason: '⛔ Celý e-mail LLU v UI (mantinel MCG03).',
      );
    });
  });
}
