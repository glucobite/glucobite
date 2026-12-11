// Web 24. 11. 2026 (zpětná vazba „pacientů“) — Z2, Z3, Z4 do APK 1.48.2+66.
//
// Z2: volba senzoru v průvodci v2 = „FreeStyle Libre“ (každý Libre sdílený
//     přes LibreLinkUp), ⛔ ne jen „FreeStyle Libre 2 Plus“.
// Z3: nápověda pole „Kód pozvánky“ hned říká, že sem patří instalační kód
//     prvního správce.
// Z4: NovoPen Echo Plus je ověřený (majitel 24. 11.) ⇒ texty ho ⛔ neoznačují
//     jako „omezeně ověřený“ a ⛔ netvrdí, že ověřený je jen NovoPen 6.
//     Rady ke čtení (kolečko na 0, po dávce) zůstávají.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/l10n/app_localizations.dart';

Map<String, dynamic> _arb(String jazyk) =>
    jsonDecode(File('lib/l10n/app_$jazyk.arb').readAsStringSync())
        as Map<String, dynamic>;

void main() {
  const jazyky = ['cs', 'en', 'sk'];

  test('Z2: průvodce v2 nabízí „FreeStyle Libre“, ne jen 2 Plus', () {
    for (final soubor in [
      'lib/presentation/pages/wizard/v2/steps/cgm_source_step.dart',
      'lib/presentation/pages/wizard/v2/steps/summary_step.dart',
    ]) {
      final zdroj = File(soubor).readAsStringSync();
      expect(zdroj, contains("'FreeStyle Libre'"), reason: soubor);
      expect(
        zdroj,
        isNot(contains("'FreeStyle Libre 2 Plus'")),
        reason: soubor,
      );
      expect(zdroj, isNot(contains("'FreeStyle Libre 2'")), reason: soubor);
    }
  });

  test('Z3: nápověda kódu pozvánky začíná instalačním kódem správce',
      () async {
    final cs = await AppLocalizations.delegate.load(const Locale('cs'));
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    final sk = await AppLocalizations.delegate.load(const Locale('sk'));
    expect(
      cs.vr1KodPozvankyHelper,
      startsWith('Nepovinné. Sem patří i instalační kód prvního správce'),
    );
    expect(
      en.vr1KodPozvankyHelper,
      startsWith("Optional. The first administrator's one-time setup code"),
    );
    expect(
      sk.vr1KodPozvankyHelper,
      startsWith('Nepovinné. Sem patrí aj inštalačný kód prvého správcu'),
    );
  });

  test('Z4: Echo Plus bez „omezeně ověřeno“ a bez „jen pro NovoPen 6“', () {
    final zakazane = <String>[
      'omezeně',
      'obmedzene',
      'partly',
      'only for NovoPen 6',
      'jen pro NovoPen 6',
      'len pre NovoPen 6',
    ];
    for (final j in jazyky) {
      final arb = _arb(j);
      for (final k in ['penReadEchoPlusTileDesc', 'penReadEchoPlusWarning']) {
        final text = arb[k] as String;
        for (final z in zakazane) {
          expect(text, isNot(contains(z)), reason: '$j/$k obsahuje „$z“');
        }
      }
    }
  });

  // D-1 (auditor 24. 11. 2026): návody nesmí odporovat appce — kapitoly 01 a 05
  // nepíšou, že Echo Plus je ověřený jen omezeně / podpora jen pro NovoPen 6.
  test('D-1: návod 01 a 05 bez „omezeně“ u Echo Plus', () {
    for (final kapitola in [
      '01-prvni-spusteni-a-pruvodce.md',
      '05-inzulin-a-pera.md',
    ]) {
      final text =
          File('../docs/navody/aplikace/kapitoly/$kapitola').readAsStringSync();
      expect(text, contains('Echo Plus'), reason: kapitola);
      expect(text, isNot(contains('jen omezeně')), reason: kapitola);
      expect(text, isNot(contains('zatím jen omezeně')), reason: kapitola);
      expect(
        text,
        isNot(contains('Doložená podpora čtení je pro **NovoPen 6**')),
        reason: kapitola,
      );
    }
  });

  test('Z4: rady ke čtení pera zůstaly (kolečko na 0)', () async {
    final cs = await AppLocalizations.delegate.load(const Locale('cs'));
    expect(cs.penReadEchoPlusWarning, contains('kolečkem na 0'));
    expect(cs.penReadEchoPlusTileDesc, contains('krok 0,5 U'));
  });
}
