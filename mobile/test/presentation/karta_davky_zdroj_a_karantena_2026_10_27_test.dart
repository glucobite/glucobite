// 🩸 Karta dávky (27. 10. 2026) — ⛔⛔ JEN ZOBRAZENÍ:
//  (1) řádek „Zdroj glykémie: …" — skutečný zdroj CGM z registru (Libre /
//      Dexcom / Syai / budoucí), glukometr, neznámý kód, „nevíme" (DK11);
//  (2) O-6: dávky v karanténě mladší 6 h ⇒ „IOB je neobsahuje" (-1 ⇒ „nevíme").
//
// „Dnes spadne → po opravě projde": dřív karta zdroj glykémie vůbec neříkala
// (Syai řádek nebyl zapojený) a o dávkách v karanténě mlčela, i když nejsou
// v IOB nového účtu (`pocetDavekVKaranteneMladsich` nikdo nevolal).
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/karantena_davky_iob_varovani.dart';
import 'package:mobile/presentation/widgets/zdroj_glykemie_davky_radek.dart';

void main() {
  Widget obal(Widget w) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: w),
      );

  group('zdroj glykémie na kartě dávky', () {
    test('karta_zdroj_glykemie_z_registru_2026_10_27', () {
      for (final d in CgmSourceRegistry.catalog) {
        for (final v in d.sourceValues) {
          expect(
            druhZdrojeGlykemie(zdroj: v, svitiVarovaniSyai: false),
            DruhZdrojeGlykemie.senzor,
            reason: '$v (${d.label}) — každý zdroj z registru se ukáže sám',
          );
        }
      }
      expect(
        druhZdrojeGlykemie(zdroj: 'manual', svitiVarovaniSyai: false),
        DruhZdrojeGlykemie.glukometr,
      );
      expect(
        druhZdrojeGlykemie(zdroj: 'mock', svitiVarovaniSyai: false),
        DruhZdrojeGlykemie.neznamy,
      );
      expect(
        druhZdrojeGlykemie(zdroj: null, svitiVarovaniSyai: false),
        DruhZdrojeGlykemie.nevime,
      );
    });

    test('karta_zdroj_vyber_radku_podle_casu_2026_10_27', () {
      expect(
        vyberZdrojGlykemieKarty(
          [(source: 'dexcom_share', isCalibration: false)],
          zGlukometru: false,
        ),
        'dexcom_share',
      );
      // Glukometr ⇒ jen ruční měření; CGM ⇒ bez ručního a kalibrací.
      final smes = [
        (source: 'manual', isCalibration: false),
        (source: 'libre_api', isCalibration: false),
        (source: 'syai_app', isCalibration: true),
      ];
      expect(vyberZdrojGlykemieKarty(smes, zGlukometru: true), 'manual');
      expect(vyberZdrojGlykemieKarty(smes, zGlukometru: false), 'libre_api');
      // Dva různé senzory ve stejném čase ⇒ ⛔ hádat, „nevíme".
      expect(
        vyberZdrojGlykemieKarty(
          [
            (source: 'libre_api', isCalibration: false),
            (source: 'dexcom_share', isCalibration: false),
          ],
          zGlukometru: false,
        ),
        isNull,
      );
      expect(vyberZdrojGlykemieKarty([], zGlukometru: false), isNull);
    });

    testWidgets('karta_zdroj_texty_2026_10_27', (tester) async {
      Future<void> ukaz(String? z) => tester.pumpWidget(
            obal(
              ZdrojGlykemieDavkyRadek(
                zdrojGlykemie: z,
                svitiVarovani: false,
              ),
            ),
          );
      await ukaz('libre_api');
      expect(find.text('Zdroj glykémie: Libre'), findsOneWidget);
      await ukaz('dexcom_share');
      expect(find.text('Zdroj glykémie: Dexcom'), findsOneWidget);
      await ukaz('syai_app');
      expect(find.text('Zdroj glykémie: Syai'), findsOneWidget);
      await ukaz('manual');
      expect(
        find.text('Zdroj glykémie: ruční měření (glukometr)'),
        findsOneWidget,
      );
      await ukaz('mock');
      expect(find.text('Zdroj glykémie: neznámý zdroj (mock)'), findsOneWidget);
      await ukaz(null);
      expect(
        find.text(
          'Zdroj glykémie: nevíme — hodnotu se v telefonu nepodařilo dohledat',
        ),
        findsOneWidget,
      );
    });

    testWidgets('karta_zdroj_dohleda_v_db_a_chyba_je_nevime_2026_10_27',
        (tester) async {
      final cas = DateTime.utc(2026, 10, 27, 8);
      await tester.pumpWidget(
        obal(
          ZdrojGlykemieKartyDavky(
            casMereni: cas,
            zGlukometru: false,
            svitiVarovani: false,
            nactiRadky: (c) async {
              expect(c, cas);
              return [(source: 'syai_app', isCalibration: false)];
            },
          ),
        ),
      );
      await tester.pump();
      expect(find.text('Zdroj glykémie: Syai'), findsOneWidget);

      await tester.pumpWidget(
        obal(
          ZdrojGlykemieKartyDavky(
            key: const ValueKey('jina'),
            casMereni: cas,
            zGlukometru: false,
            svitiVarovani: false,
            nactiRadky: (_) async => throw StateError('db'),
          ),
        ),
      );
      await tester.pump();
      expect(find.textContaining('Zdroj glykémie: nevíme'), findsOneWidget);
    });
  });

  group('O-6 dávky v karanténě', () {
    test('karantena_stav_podle_poctu_2026_10_27', () {
      expect(stavKaranteneDavek(null), KarantenaDavkyStav.nic);
      expect(stavKaranteneDavek(0), KarantenaDavkyStav.nic);
      expect(stavKaranteneDavek(2), KarantenaDavkyStav.davky);
      expect(stavKaranteneDavek(-1), KarantenaDavkyStav.nevime);
    });

    testWidgets('karantena_davka_mladsi_6h_varovani_na_karte_davky_2026_10_27',
        (tester) async {
      await tester.pumpWidget(
        obal(KarantenaDavkyIobVarovani(nactiPocet: () async => 2)),
      );
      await tester.pump();
      expect(find.byKey(const ValueKey('karantena-davky-iob')), findsOneWidget);
      expect(find.textContaining('posledních 6 h (2)'), findsOneWidget);
      expect(find.textContaining('IOB je neobsahuje'), findsOneWidget);

      await tester.pumpWidget(
        obal(
          KarantenaDavkyIobVarovani(
            key: const ValueKey('nula'),
            nactiPocet: () async => 0,
          ),
        ),
      );
      await tester.pump();
      expect(find.byKey(const ValueKey('karantena-davky-iob')), findsNothing);
    });

    testWidgets('karantena_nevime_dk11_2026_10_27', (tester) async {
      for (final nacti in <Future<int> Function()>[
        () async => -1,
        () async => throw StateError('db'),
      ]) {
        await tester.pumpWidget(
          obal(KarantenaDavkyIobVarovani(key: UniqueKey(), nactiPocet: nacti)),
        );
        await tester.pump();
        expect(find.textContaining('Nevíme, zda'), findsOneWidget);
      }
    });
  });

  test('karta_zapojeni_jen_zobrazeni_vysledek_stejny_2026_10_27', () {
    final karta = File('lib/presentation/widgets/meal_insight_card.dart')
        .readAsStringSync();
    expect(
      RegExp('ZdrojGlykemieKartyDavky\\(').allMatches(karta).length,
      2,
      reason: 'návrh i karta bez historie',
    );
    expect(
      RegExp('const KarantenaDavkyIobVarovani\\(\\)').allMatches(karta).length,
      // D-5 (28. 10. 2026): + stavy „sněz sacharidy / staré CGM / IOB
      // nesynchronizován / bez dat" (ruční dávkování) ⇒ 2 + 4.
      // MD-6 (29. 10. 2026): + volba CGM × glukometr ⇒ 7.
      7,
    );
    // Varování nic nepočítá a neimportuje nic z výpočtu.
    final v = File('lib/presentation/widgets/karantena_davky_iob_varovani.dart')
        .readAsStringSync();
    final importy = v
        .split('\n')
        .where((r) => r.startsWith('import '))
        .join('\n')
        .toLowerCase();
    for (final z in <String>['bolus', 'iob_calculator', 'quick_add']) {
      expect(importy, isNot(contains(z)), reason: z);
    }
    expect(v, contains('pocetDavekVKaranteneMladsich(kIobWarningWindow)'));
    // Pruh karantény i na Přehledu (DK11 — nezmizí potichu).
    final prehled =
        File('lib/presentation/pages/dashboard/dashboard_page.dart')
            .readAsStringSync();
    expect(prehled, contains('const KarantenaPruh(),'));
  });
}
