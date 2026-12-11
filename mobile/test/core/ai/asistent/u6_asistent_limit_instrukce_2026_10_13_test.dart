/// ════════════════════════════════════════════════════════════════════════
/// U6-3 + U6-4 (13. 10. 2026, přejímací test majitele):
///
///   U6-3  místní limit asistenta 50 → 300 dotazů / 24 h; hláška limitu
///         bere číslo z konstanty (dřív v ARB natvrdo „50").
///   U6-4  K-U5-1: instrukce pro model ⛔ bez diagnózy a bez zmínky
///         o inzulínu / dávce / glykémii (dřív „diabetes 1. typu — podle
///         sacharidů se počítá dávka inzulínu…").
///
/// DNES (před opravou) PADÁ: maxDotazu == 50; `u5ErrMistniLimit` je getter
/// s textem „50" (nekompiluje se volání s parametrem); instrukce obsahují
/// „diabetes", „inzulínu", „dávka".
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_limit.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/asistent_page.dart';

/// Zdravotní slova, která model ⛔ nesmí dostat (bez ohledu na velikost
/// písmen; „dávk" pokryje dávka / dávkování, „inzul" i „insul").
const _zakazana = <String>['diabet', 'inzul', 'insul', 'glyk', 'dávk', 'davk'];

void main() {
  group('U6-4 instrukce bez zdravotních údajů', () {
    test('instrukce_bez_diagnozy_inzulinu_glykemie_davky_2026_10_13', () {
      final i = kInstrukceAsistenta.toLowerCase();
      for (final slovo in _zakazana) {
        expect(
          i.contains(slovo),
          isFalse,
          reason: 'instrukce obsahují „$slovo"',
        );
      }
      // pravidla a strop položek zůstávají
      expect(kInstrukceAsistenta, contains('Nejvýš 50 položek'));
      expect(kInstrukceAsistenta, contains('Řeš jen jídlo'));
      expect(kInstrukceAsistenta, contains('Nedávej žádné zdravotní'));
    });

    test('cele_telo_pozadavku_bez_zdravotnich_slov_2026_10_13', () {
      final telo = jsonEncode(
        sestavitTeloPozadavku(
          model: 'gpt-6-mini',
          textUzivatele: 'přidej rohlík',
          historie: const <AsistentTah>[],
          webSearch: true,
        ),
      ).toLowerCase();
      for (final slovo in _zakazana) {
        expect(telo.contains(slovo), isFalse, reason: 'tělo obsahuje „$slovo"');
      }
    });
  });

  group('U6-3 limit 300 / 24 h', () {
    test('limit_je_300_dotazu_za_24_h_2026_10_13', () {
      expect(AsistentKonstanty.maxDotazu, 300);
      expect(AsistentKonstanty.oknoLimitu, const Duration(hours: 24));
      // strop položek na odpověď beze změny
      expect(AsistentKonstanty.maxPolozek, 50);
    });

    test('limit_az_po_300_dotazech_2026_10_13', () async {
      var ted = DateTime.utc(2026, 10, 13, 8);
      final ul = AsistentLimitVPameti();
      final limit = AsistentLimit(uloziste: ul, hodiny: () => ted);
      for (var i = 0; i < 300; i++) {
        await limit.zapocitat();
        ted = ted.add(const Duration(seconds: 30));
      }
      expect(await limit.zbyva(), 0);
      await expectLater(
        limit.zapocitat(),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.mistniLimit),
        ),
      );
    });

    test('hlaska_limitu_ukaze_300_cs_en_sk_2026_10_13', () async {
      for (final loc in const ['cs', 'en', 'sk']) {
        final l10n = await AppLocalizations.delegate.load(Locale(loc));
        final text = textAsistentDuvodu(l10n, AsistentDuvod.mistniLimit);
        expect(text, contains('300'), reason: loc);
        expect(text.contains('50 '), isFalse, reason: loc);
      }
    });
  });
}
