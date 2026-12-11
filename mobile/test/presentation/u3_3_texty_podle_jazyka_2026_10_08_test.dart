// ⭐ U3-3 / PA-5 + PA-6 (8. 10. 2026): texty, které se nepřekládaly.
//
// CO SE HLÍDÁ
//   A. Průvodce přidáním pera: nápověda pod prahem se ve stavu drží jako
//      DŮVOD (`AddPenThresholdHint`), text se skládá v `build` ⇒ po přepnutí
//      jazyka je nápověda v novém jazyce (dřív se do stavu uložil už
//      přeložený řetězec a zůstal v původním jazyce).
//   B. Deník, dávka pod jídlem: „pre-bolus … min", „při jídle", „Rychlý",
//      „Pomalý" z ARB (dřív natvrdo česky i v EN / SK). Neznámý typ se
//      ukáže tak, jak je (DK11).
//   C. Statistiky, pruh „Čas v rozmezí": popisky z ARB; procento píše jen
//      legenda pruhu (dřív „V cíli 75% 75%" — procento v popisku i z legendy).
//      ⛔ Čísla beze změny (stejná pole `CGMStats`).
//   D. Karta senzoru na Přehledu: den nasazení podle jazyka (EN „d/m").
//   E. Sirotčí komentář PA-P5 / V4-15 nad `_LluLoginForm` je u skutečného
//      místa (hláška po neúspěšném přihlášení).
//
// „Dnes padá" (HEAD 94f9e755): `AddPenThresholdHint`,
// `addPenThresholdHintText`, `textCasovaniDavkyUJidla`,
// `textTypuDavkyUJidla`, `tirBarStatistik`, `textDneNasazeniSenzoru`
// ani klíč `statsTirBelowTarget` / `sensorStatusDayMonth` neexistují
// (soubor se nepřeloží); statické kontroly by našly `_thresholdHint =
// l10n.…`, `'při jídle'`, `'V cíli ${…}%'`, `'${d.day}. ${d.month}.'`
// a komentář PA-P5 přímo nad `class _LluLoginForm`.
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/statistics_models.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/sensor_status_card.dart';
import 'package:mobile/presentation/pages/insulin/add_pen_wizard_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));
  final sk = lookupAppLocalizations(const Locale('sk'));

  String zdroj(String cesta) => File(cesta).readAsStringSync();

  group('A. průvodce perem — nápověda pod prahem', () {
    test('napoveda_prahu_se_preklada_podle_jazyka_2026_10_08', () {
      // Tentýž uložený stav ⇒ text podle aktuálního jazyka.
      const stav = AddPenThresholdHint.lowData;
      expect(addPenThresholdHintText(cs, stav), cs.addPenThresholdHintLowData);
      expect(addPenThresholdHintText(en, stav), en.addPenThresholdHintLowData);
      expect(
        addPenThresholdHintText(en, stav),
        isNot(addPenThresholdHintText(cs, stav)),
      );
      expect(
        addPenThresholdHintText(en, AddPenThresholdHint.error),
        en.addPenThresholdHintError,
      );
      expect(addPenThresholdHintText(en, null), isNull);
    });

    test('ve_stavu_pruvodce_neni_prelozeny_text_2026_10_08', () {
      final t = zdroj('lib/presentation/pages/insulin/add_pen_wizard_page.dart');
      expect(t.contains('AddPenThresholdHint? _thresholdHint;'), isTrue);
      expect(t.contains('String? _thresholdHint'), isFalse);
      expect(RegExp(r'_thresholdHint\s*=\s*l10n\.').hasMatch(t), isFalse);
      expect(
        t.contains('helperText: addPenThresholdHintText(l10n, _thresholdHint)'),
        isTrue,
      );
    });

    testWidgets('napoveda_po_prepnuti_jazyka_v_novem_jazyce_2026_10_08',
        (tester) async {
      final jazyk = ValueNotifier<Locale>(const Locale('cs'));
      await tester.pumpWidget(
        ValueListenableBuilder<Locale>(
          valueListenable: jazyk,
          builder: (context, loc, child) => MaterialApp(
            locale: loc,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: Scaffold(
              body: Builder(
                builder: (context) => Text(
                  addPenThresholdHintText(
                        AppLocalizations.of(context)!,
                        AddPenThresholdHint.lowData,
                      ) ??
                      '',
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(find.text(cs.addPenThresholdHintLowData), findsOneWidget);
      jazyk.value = const Locale('en');
      await tester.pump();
      await tester.pump();
      expect(find.text(en.addPenThresholdHintLowData), findsOneWidget);
      expect(find.text(cs.addPenThresholdHintLowData), findsNothing);
    });
  });

  group('B. Deník — dávka pod jídlem', () {
    test('casovani_davky_v_anglictine_2026_10_08', () {
      expect(textCasovaniDavkyUJidla(-15, en), en.mealDetailPreBolus(15));
      expect(textCasovaniDavkyUJidla(-15, en), 'pre-bolus 15 min before the meal');
      expect(textCasovaniDavkyUJidla(0, en), 'with the meal');
      expect(textCasovaniDavkyUJidla(5, en), 'with the meal');
      expect(textCasovaniDavkyUJidla(-5, en), 'with the meal');
      expect(textCasovaniDavkyUJidla(20, en), '+20 min');
      // Česky dál „při jídle" (beze změny), pre-bolus delší text z ARB.
      expect(textCasovaniDavkyUJidla(0, cs), 'při jídle');
      expect(textCasovaniDavkyUJidla(-10, cs), 'pre-bolus 10 min před jídlem');
      expect(textCasovaniDavkyUJidla(0, sk), 'pri jedle');
    });

    test('typ_davky_v_anglictine_a_neznamy_nezmizi_2026_10_08', () {
      expect(textTypuDavkyUJidla('rapid', en), 'Rapid');
      expect(textTypuDavkyUJidla('long', en), 'Long-acting');
      expect(textTypuDavkyUJidla('rapid', cs), 'Rychlý');
      expect(textTypuDavkyUJidla('long', cs), 'Pomalý');
      expect(textTypuDavkyUJidla('mixed', en), 'mixed', reason: 'DK11');
    });

    test('v_deniku_uz_neni_natvrdo_cesky_2026_10_08', () {
      final t = zdroj(
        'lib/presentation/pages/record_history/record_history_page.dart',
      );
      expect(t.contains(r"'při jídle'"), isFalse);
      expect(t.contains(r"'Rychlý'"), isFalse);
      expect(t.contains(r"'Pomalý'"), isFalse);
      expect(t.contains("'pre-bolus "), isFalse);
    });
  });

  group('C. Statistiky — pruh Čas v rozmezí', () {
    const stats = CGMStats(
      periodDays: 14, avgGlucose: 7, sdGlucose: 2, cvPercent: 30,
      gmiPercent: 6.5, gmiMmolmol: 48, tirPercent: 75, tbr1Percent: 4,
      tbr2Percent: 1, tar1Percent: 22, tar2Percent: 5, totalReadings: 4000,
      sensorActivePercent: 95, belowTargetPercent: 3,
    );

    Future<void> pumpni(WidgetTester tester, Locale loc) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: loc,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Builder(
              builder: (context) => tirBarStatistik(
                stats,
                null,
                AppLocalizations.of(context)!,
              ),
            ),
          ),
        ),
      );
      await tester.pump();
    }

    testWidgets('popisky_pruhu_anglicky_2026_10_08', (tester) async {
      await pumpni(tester, const Locale('en'));
      expect(find.text('In range 75%'), findsOneWidget);
      expect(find.text('Below target 3%'), findsOneWidget);
      expect(find.text('Above 22%'), findsOneWidget);
      expect(find.textContaining('cíl'), findsNothing);
    });

    testWidgets('popisky_pruhu_cesky_bez_dvojiho_procenta_2026_10_08',
        (tester) async {
      await pumpni(tester, const Locale('cs'));
      expect(find.text('V cíli 75%'), findsOneWidget);
      expect(find.text('Pod cílem 3%'), findsOneWidget);
      expect(find.text('Nad 22%'), findsOneWidget);
      expect(find.text('V cíli 75% 75%'), findsNothing);
    });

    test('statistiky_bez_natvrdo_ceskych_popisku_pruhu_2026_10_08', () {
      final t = zdroj('lib/presentation/pages/insulin/insulin_statistics_page.dart');
      expect(t.contains("'V cíli \${"), isFalse);
      expect(t.contains("'Pod cílem \${"), isFalse);
      expect(t.contains("'Nad \${"), isFalse);
    });
  });

  group('D. karta senzoru — datum podle jazyka', () {
    test('den_nasazeni_senzoru_podle_jazyka_2026_10_08', () {
      final d = DateTime(2026, 10, 3, 14, 5);
      expect(textDneNasazeniSenzoru(d, en), '3/10');
      expect(textDneNasazeniSenzoru(d, cs), '3. 10.');
      expect(textDneNasazeniSenzoru(d, sk), '3. 10.');
      final t = zdroj('lib/presentation/pages/dashboard/sensor_status_card.dart');
      expect(t.contains(r"'${d.day}. ${d.month}.'"), isFalse);
    });
  });

  group('E. sirotčí komentář LLU', () {
    test('komentar_pa_p5_u_hlasky_ne_nad_tridou_2026_10_08', () {
      final t = zdroj('lib/presentation/pages/cgm/sensor_libre_page.dart');
      final trida = t.indexOf('class _LluLoginForm extends');
      expect(trida, greaterThan(0));
      final predTridou = t.substring(trida - 200, trida);
      expect(predTridou.contains('přihlášení k LLU spadlo výjimkou'), isFalse);
      final komentar = t.indexOf('přihlášení k LLU spadlo výjimkou');
      final hlaska = t.indexOf('l10n.sensorLibreLoginFailed');
      expect(komentar, greaterThan(trida));
      expect(hlaska, greaterThan(komentar));
      expect(hlaska - komentar, lessThan(400));
    });
  });
}
