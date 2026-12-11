// 🔌 SYAI (vlna Syai, fáze 2, Q5 d, 27. 10. 2026): řádek na kartě dávky
// „Zdroj glykémie: Syai (neověřený odesílatel)" — ⛔⛔ JEN TEXT.
//
// „Dnes spadne → po opravě projde": před fázi 2 řádek neexistoval.
// 27. 10. 2026 (majitel: „realny zdroj CGM … libre nebo dexcom nebo syai
// a do budoucna jakykoliv dalsi"): Syai řádek nahradil OBECNÝ řádek zdroje
// `ZdrojGlykemieDavkyRadek` — Syai specifika (varování Q5) zůstávají.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/zdroj_glykemie_davky_radek.dart';

void main() {
  Widget obal(Widget w) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: w),
      );

  test('karta_davky_syai_podminka_radku_2026_10_27', () {
    expect(
      druhZdrojeGlykemie(zdroj: 'syai_app', svitiVarovaniSyai: true),
      DruhZdrojeGlykemie.syaiNeovereny,
    );
    expect(
      druhZdrojeGlykemie(zdroj: 'syai_app', svitiVarovaniSyai: false),
      DruhZdrojeGlykemie.senzor,
    );
    expect(
      druhZdrojeGlykemie(zdroj: 'libre_api', svitiVarovaniSyai: true),
      DruhZdrojeGlykemie.senzor,
      reason: 'glykémie z Libre ⇒ varování Syai se dávky netýká',
    );
  });

  testWidgets('karta_davky_syai_radek_jen_pri_varovani_2026_10_27',
      (tester) async {
    await tester.pumpWidget(
      obal(
        const ZdrojGlykemieDavkyRadek(
          zdrojGlykemie: 'syai_app',
          svitiVarovani: true,
        ),
      ),
    );
    expect(
      find.text('Zdroj glykémie: Syai (neověřený odesílatel)'),
      findsOneWidget,
    );
    await tester.pumpWidget(
      obal(
        const ZdrojGlykemieDavkyRadek(
          zdrojGlykemie: 'syai_app',
          svitiVarovani: false,
        ),
      ),
    );
    expect(find.byKey(const ValueKey('syai-zdroj-davky')), findsNothing);
    // Bez varování je to obyčejný řádek zdroje (⛔ zmizet).
    expect(find.text('Zdroj glykémie: Syai'), findsOneWidget);
  });

  test('karta_davky_syai_vysledek_stejny_2026_10_27', () {
    // ⛔ Řádek NESMÍ mít jak ovlivnit výsledek dávky: nebere žádné číslo
    // (dávku, glykémii, sacharidy, IOB) a neimportuje nic z výpočtu.
    final s = File('lib/presentation/widgets/zdroj_glykemie_davky_radek.dart')
        .readAsStringSync();
    final importy = s
        .split('\n')
        .where((r) => r.startsWith('import '))
        .join('\n')
        .toLowerCase();
    for (final zakazane in <String>[
      'bolus',
      'iob',
      'calculator',
      'kalkul',
      'quick_add',
      'meal_insight',
    ]) {
      expect(importy, isNot(contains(zakazane)), reason: zakazane);
    }
    // Jediné vstupy: zdroj glykémie (text), čas měření a stav varování.
    expect(s, contains('final String? zdrojGlykemie;'));
    expect(s, contains('final bool? svitiVarovani;'));
    expect(s, contains('final DateTime casMereni;'));
    expect(RegExp(r'final double').hasMatch(s), isFalse);
    // Starý Syai-only řádek je nahrazen (⛔ dvě implementace).
    expect(
      File('lib/presentation/widgets/syai_zdroj_davky_radek.dart').existsSync(),
      isFalse,
    );
  });
}
