/// ════════════════════════════════════════════════════════════════════════
/// 🔬 R6 text `f9DuvodServerDisabled` (RUN9b, 10. 11. 2026)
///
/// Majitel 10. 11. 2026 doslova: *„R6 - ano s dalsim APK - nasazenu RUN9"*.
///
/// PROČ: věta „Čeká na právní posouzení" po rozhodnutí majitele 9. 11. 2026
/// (darování se zapíná bez čekání na právníka) neplatí. Ukazuje se jen při
/// `DONATION_ENABLED=false` (důvod `server_disabled`) ⇒ pravda je: darování
/// **na tomhle serveru** zapíná jeho **provozovatel** (platí i pro cizí
/// instalace). ⛔ Jen text — logika F9 beze změny.
///
///     cd mobile && flutter test test/presentation/darovani/r6_text_server_disabled_2026_11_10_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/l10n/app_localizations_en.dart';
import 'package:mobile/l10n/app_localizations_sk.dart';

void main() {
  const zakazane = {
    'cs': ['právní', 'posouzení', 'připravujeme'],
    'en': ['legal', 'review', 'being prepared'],
    'sk': ['právne', 'posúdenie', 'pripravujeme'],
  };
  const provozovatel = {
    'cs': 'provozovatel serveru',
    'en': 'server operator',
    'sk': 'prevádzkovateľ servera',
  };

  for (final j in ['cs', 'en', 'sk']) {
    test('$j: arb mluví o provozovateli, ne o právním posouzení', () {
      final arb = jsonDecode(File('lib/l10n/app_$j.arb').readAsStringSync())
          as Map<String, dynamic>;
      final text = (arb['f9DuvodServerDisabled'] as String).toLowerCase();
      for (final slovo in zakazane[j]!) {
        expect(text, isNot(contains(slovo)), reason: '$j: „$slovo" v textu');
      }
      expect(text, contains(provozovatel[j]!));
    });
  }

  test('vygenerované l10n = arb', () {
    for (final (j, text) in [
      ('cs', AppLocalizationsCs().f9DuvodServerDisabled),
      ('en', AppLocalizationsEn().f9DuvodServerDisabled),
      ('sk', AppLocalizationsSk().f9DuvodServerDisabled),
    ]) {
      final arb = jsonDecode(File('lib/l10n/app_$j.arb').readAsStringSync())
          as Map<String, dynamic>;
      expect(text, arb['f9DuvodServerDisabled'], reason: j);
    }
  });
}
