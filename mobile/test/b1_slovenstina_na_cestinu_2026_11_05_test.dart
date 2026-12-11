// RUN8 B1 (5. 11. 2026, majitel „B1 a“): slovenský telefon posílá do profilu
// na serveru „cs“ (ne „en“) — server slovensky neumí, Slováci češtině rozumí.
// Appka sama ve slovenštině zůstává (to řeší `MaterialApp`, ne profil).
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/utils/jazyk_profilu.dart';

void main() {
  test('B1: sk ⇒ cs, cs / en beze změny, jiný jazyk ⇒ en', () {
    expect(jazykProfiluProServer('sk'), 'cs');
    expect(jazykProfiluProServer('cs'), 'cs');
    expect(jazykProfiluProServer('en'), 'en');
    expect(jazykProfiluProServer('de'), 'en');
    expect(jazykProfiluProServer('pl'), 'en');
  });

  test('B1: main.dart používá sdílenou funkci (ne vlastní množinu cs/en)', () {
    final src = File('lib/main.dart').readAsStringSync();
    expect(src.contains('jazykProfiluProServer('), isTrue);
    expect(src.contains('_supportedProfileLocales'), isFalse);
  });
}
