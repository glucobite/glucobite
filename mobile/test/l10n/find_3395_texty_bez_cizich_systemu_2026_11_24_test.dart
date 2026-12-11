// FIND-3395 (agent dokumentace 24. 11. 2026, majitel: „klidne to oprav“):
// texty aplikace (ARB cs/en/sk) nesmí jmenovat jiné systémy řízení inzulinu.
// Do 1.48.1 stálo v nastavení IOB „Výchozí — jako Loop (6 h)“, „Jako OpenAPS (5 h)“,
// „Vrátit výchozí (jako Loop)“ a ve varování „Běžné systémy (Loop, OpenAPS)…“.
// Hodnoty šablon (6 h / 5 h) se nemění — jen popisky. Dnes (před opravou) spadne.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

final _cizi = RegExp(r'\b(Loop|OpenAPS|AndroidAPS|AAPS|iAPS|Trio)\b');

void main() {
  for (final jazyk in ['cs', 'en', 'sk']) {
    test('app_$jazyk.arb nejmenuje cizí systém řízení inzulinu', () {
      final arb = jsonDecode(File('lib/l10n/app_$jazyk.arb').readAsStringSync())
          as Map<String, dynamic>;
      final spatne = <String>[];
      arb.forEach((klic, hodnota) {
        if (klic.startsWith('@')) return; // popisy pro překladatele, ne text v appce
        if (hodnota is String && _cizi.hasMatch(hodnota)) spatne.add('$klic: $hodnota');
      });
      expect(spatne, isEmpty);
    });
  }

  test('mutace: starý text by vzor chytil, nový ne', () {
    expect(_cizi.hasMatch('Výchozí — jako Loop (6 h)'), isTrue);
    expect(_cizi.hasMatch('Běžné systémy (Loop, OpenAPS) používají nejméně 5 h.'), isTrue);
    expect(_cizi.hasMatch('Výchozí (6 h)'), isFalse);
    expect(_cizi.hasMatch('Kratší (5 h)'), isFalse);
  });
}
