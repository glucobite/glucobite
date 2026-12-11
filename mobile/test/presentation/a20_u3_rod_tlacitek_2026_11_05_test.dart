// ════════════════════════════════════════════════════════════════════════
// 🗣️ RUN8 A20 / U3 drobnosti (5. 11. 2026) — rod na tlačítkách
// „Vyměnil jsem“ / „Doplnil jsem“ / „ověřil(a)“ / „nechtěl(a)“.
//
// Stav po `e5757a7f` (ověřeno 5. 11.): ARB (cs / sk) už mají neutrální tvary
// („Náplň vyměněna“, „Doplněno“, „Gramáž ověřena na obalu“) a sync
// „nechtěl(a)“ nemá (hlídá `u15_rizika_drobnosti_2026_10_19_test.dart`).
// ZBYLO: natvrdo psaná věta v informaci „Výměna náplně / jehly se
// NEZAPSALA“ (`insulin_cartridge_reminder_service.dart`) cituje staré
// tlačítko „Vyměnil jsem náplň / jehlu“ v mužském rodě ⇒ neutrálně.
//
// Sken: jen ŘETĚZCOVÉ literály v `lib/` (⛔ komentáře, ⛔ generované l10n).
// „Dnes spadne“: `insulin_cartridge_reminder_service.dart:386, 389`.
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// Řetězcové literály řádku (bez části za `//` mimo řetězec).
Iterable<String> _literaly(String radek) sync* {
  final t = radek.trimLeft();
  if (t.startsWith('//')) return;
  final re = RegExp(r"'((?:[^'\\]|\\.)*)'|" r'"((?:[^"\\]|\\.)*)"');
  for (final m in re.allMatches(radek)) {
    yield m.group(1) ?? m.group(2) ?? '';
  }
}

void main() {
  test('a20_zadny_rod_v_textech_mimo_arb_2026_11_05', () {
    final rod = RegExp(
      r'(Vyměnil|Doplnil|ověřil|Ověřil|nechtěl|Nechtěl)(\s+jsem|\(a\))|'
      r'(jsem|Jsem)\s+\p{L}+l(\s|\(a\)|$)|\p{L}l\(a\)',
      unicode: true,
    );
    final nalezy = <String>[];
    for (final f in Directory('lib').listSync(recursive: true)) {
      if (f is! File || !f.path.endsWith('.dart')) continue;
      final p = f.path.replaceAll(r'\', '/');
      if (p.contains('lib/l10n/')) continue;
      final radky = f.readAsLinesSync();
      for (var i = 0; i < radky.length; i++) {
        for (final l in _literaly(radky[i])) {
          if (rod.hasMatch(l)) nalezy.add('$p:${i + 1}: $l');
        }
      }
    }
    expect(nalezy, isEmpty, reason: nalezy.join('\n'));
  });

  test('a20_informace_nezapsano_zustava_srozumitelna_2026_11_05', () {
    // ⭐ l10n (17. 11. 2026): text je v ARB (cs beze změny), služba ho
    // bere přes `l10nProNotifikace()`.
    final s = File('lib/core/services/insulin_cartridge_reminder_service.dart')
        .readAsStringSync();
    expect(s, contains('l.cartridgeChangeNotSavedBody(pero)'));
    expect(s, contains('l.needleChangeNotSavedBody(pero)'));
    final cs = File('lib/l10n/app_cs.arb').readAsStringSync();
    expect(cs, contains('Tlačítko pro výměnu náplně'));
    expect(cs, contains('Tlačítko pro výměnu jehly'));
    expect(cs, contains('potvrďte to na obrazovce per'));
  });
}
