// E6 (2026-08): font MUSÍ být v APK, ne stahovaný za běhu.
//
// Nález: `pubspec.yaml` neměl sekci `fonts:` a téma sázelo přes
// `GoogleFonts.hankenGrotesk(...)`, který si font tahá z internetu při prvním
// použití. Tester, který appku poprvé spustí bez wifi (čekárna u doktora),
// uvidí náhradní systémový font a rozsypanou sazbu.
//
// Test hlídá tři věci, které by regresi zase pustily dovnitř:
//   1. téma i helper `DT.font()` sázejí LOKÁLNÍ rodinu,
//   2. soubory fontu i licence OFL v repu opravdu jsou,
//   3. `pubspec.yaml` je má deklarované (jinak se do APK nezabalí)
//      a nikdo nevrátil závislost `google_fonts`.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/design_tokens.dart';

void main() {
  const weights = <String>[
    'Regular',
    'Medium',
    'SemiBold',
    'Bold',
    'ExtraBold',
  ];

  test('téma sází lokální rodinu HankenGrotesk', () {
    final theme = AppTheme.dark();
    expect(DT.fontFamily, 'HankenGrotesk');
    expect(theme.textTheme.bodyMedium?.fontFamily, DT.fontFamily);
    expect(theme.textTheme.titleLarge?.fontFamily, DT.fontFamily);
    expect(theme.appBarTheme.titleTextStyle?.fontFamily, DT.fontFamily);
    expect(theme.chipTheme.labelStyle?.fontFamily, DT.fontFamily);
    expect(theme.snackBarTheme.contentTextStyle?.fontFamily, DT.fontFamily);
  });

  test('DT.font() nesází přes síťový google_fonts', () {
    final style = DT.font(fontWeight: FontWeight.w700);
    expect(style.fontFamily, DT.fontFamily);
    // google_fonts vyrábí rodiny typu „HankenGrotesk_bold" / s podtržítkem.
    expect(style.fontFamily, isNot(contains('_')));
  });

  test('soubory fontu i licence OFL jsou v repu', () {
    for (final w in weights) {
      final f = File('assets/fonts/HankenGrotesk-$w.ttf');
      expect(f.existsSync(), isTrue, reason: 'chybí ${f.path}');
      expect(f.lengthSync(), greaterThan(10000), reason: '${f.path} je prázdný');
    }
    final ofl = File('assets/fonts/OFL.txt');
    expect(ofl.existsSync(), isTrue, reason: 'OFL licence musí jít s fontem');
    expect(ofl.readAsStringSync(), contains('SIL Open Font License'));
  });

  test('pubspec deklaruje font (jinak se do APK nezabalí)', () {
    final pubspec = File('pubspec.yaml').readAsStringSync();

    expect(
      pubspec,
      contains('family: HankenGrotesk'),
      reason: 'bez sekce fonts: se font do APK nedostane',
    );
    for (final w in weights) {
      expect(pubspec, contains('assets/fonts/HankenGrotesk-$w.ttf'));
    }
    expect(
      pubspec,
      contains('assets/fonts/OFL.txt'),
      reason: 'licence se musí zabalit (registruje ji LicenseRegistry)',
    );
    expect(
      RegExp(r'^\s*google_fonts:', multiLine: true).hasMatch(pubspec),
      isFalse,
      reason: 'google_fonts = stahování fontu za běhu → NEVRACET',
    );
  });
}
