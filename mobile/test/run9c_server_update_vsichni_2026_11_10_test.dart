// 📣 RUN9c (10. 11. 2026) — proužek „vyšla nová verze serveru" vidí VŠICHNI
// přihlášení uživatelé domácnosti, ne jen správce.
//
// 🗣️ Majitel 10. 11. 2026 doslova: „2 vsem - co kdyz spravce je rodic ktery
// to moc neotvira - jen at to vidi vsichni, stejne nebude moc lidi kteri
// budou poizivat vice uzivatelu v domacnosti".
//
// Hlídá se zdrojem: dotaz na server ani proužek nesmí záviset na roli
// správce (`isAdmin` / `is_admin`). Text „Aktualizaci dělá správce serveru"
// zůstává (říká, KDO aktualizuje, ne komu se proužek ukáže).
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

final RegExp _role = RegExp(r'isAdmin|is_admin|isHouseholdAdmin|jeSpravce');

void main() {
  test('main.dart: dotaz server-update bez podmínky na správce', () {
    final text = File('lib/main.dart').readAsStringSync();
    final i = text.indexOf('checkServerRelease');
    expect(i, greaterThan(0));
    // okolí volání (blok po přihlášení) nesmí řešit roli
    final okoli = text.substring(i - 1500, i + 200);
    expect(_role.hasMatch(okoli), isFalse);
  });

  test('brána a proužek nečtou roli správce', () {
    for (final cesta in <String>[
      'lib/core/services/app_version_gate.dart',
      'lib/presentation/widgets/newer_version_notice.dart',
    ]) {
      final text = File(cesta).readAsStringSync();
      expect(_role.hasMatch(text), isFalse, reason: cesta);
    }
  });

  test('text „Aktualizaci dělá správce serveru" zůstává', () {
    final cs = File('lib/l10n/app_cs.arb').readAsStringSync();
    final widget =
        File('lib/presentation/widgets/newer_version_notice.dart')
            .readAsStringSync();
    expect(
      cs.contains('Aktualizaci dělá správce serveru') ||
          widget.contains('Aktualizaci dělá správce serveru'),
      isTrue,
    );
  });
}
