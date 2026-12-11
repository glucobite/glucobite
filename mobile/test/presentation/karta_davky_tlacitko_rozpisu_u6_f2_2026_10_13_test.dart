// U6-F2 (majitel 13. 10. 2026, APK 1.29.0, tmavé téma, snímek obrazovky)
// — karta „Doporučená dávka". ⛔ JEN ZOBRAZENÍ.
//
// 1) Tlačítko „Zobrazit / Skrýt výpočet" (`bolus_rozpis_prepinac`) bylo
//    NEVIDITELNÉ: `TextButton` bral barvu akcentu (`primary`) a karta má
//    pozadí `primaryContainer`, které v `AppTheme` JE akcent ⇒ kontrast 1 : 1.
//    Klepnutí fungovalo. Hlídáme kontrast textu i šipky ≥ 4,5 : 1 (WCAG AA)
//    vůči skutečné barvě karty — u všech akcentů, `AppTheme.dark()` i
//    `AppTheme.light()`.
// 2) Řádek „Aktivní inzulín" ukazoval „+-0.0 U" (záporná nula ze serveru:
//    `-0.0 >= 0` je v Dartu true a `(-0.0).toStringAsFixed(1)` = „-0.0").
//    Teď nula ⇒ „0.0 U" bez znaménka; nenulové hodnoty BEZE ZMĚNY; rovnice
//    „= 7.0 -0.8 = 6.2 U" beze změny.
//
// DNES SPADNE → PO OPRAVĚ PROJDE (kód main 6b35b380):
// • kontrast: popředí `TextButton` = `primary` = `primaryContainer` = pozadí
//   karty ⇒ poměr 1,0 < 4,5 (u všech akcentů);
// • nula: `_formatDelta(-0.0)` = „+-0.0", `_formatDelta(-0.03)` = „-0.0"
//   (`textHodnotyRadkuRozpisu` neexistovala ⇒ test se ani nezkompiluje).
//
//     cd mobile && flutter test test/presentation/karta_davky_tlacitko_rozpisu_u6_f2_2026_10_13_test.dart
import 'dart:math' as math;

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

// 🔢 Z5 (28. 10. 2026): karta v cs ⇒ desetinná čárka (jen formát).
const String _rovnice = '= 7,0 -0,8 = 6,2 U';

/// Odpověď `suggest`: 70 g / ICR 10 = 7.0 U, klesající trend −0.8 U,
/// aktivní inzulín [iobAdj] (typicky záporná nula), dávka 6.2 U.
Map<String, dynamic> _json({double iobAdj = -0.0}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 914,
    'suggested_dose': 6.2,
    'primary_source': 'icr',
    'confidence': 'high',
    'midi_count': 0,
    'pre_bolus_min': 10,
    'warnings': const <String>[],
    'no_more_insulin_needed': false,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': 6.2,
      'icr': 10.0,
      'carbs_grams': 70.0,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': 7.0,
      'correction': 0.0,
      'iob_adjustment': iobAdj,
      'trend_adjustment': -0.8,
      'guardrails_applied': const <String>[],
      'target_cgm': 6.0,
      'isf': 1.7,
      'isf_source': 'blok',
    },
  };
}

/// Relativní jas (WCAG 2.1).
double _jas(Color c) {
  double kanal(double v) => v <= 0.03928
      ? v / 12.92
      : math.pow((v + 0.055) / 1.055, 2.4).toDouble();
  return 0.2126 * kanal(c.r) + 0.7152 * kanal(c.g) + 0.0722 * kanal(c.b);
}

/// Kontrast popředí (případně poloprůhledného) vůči neprůhlednému pozadí.
double _kontrast(Color popredi, Color pozadi) {
  final a = popredi.a;
  final slozena = Color.from(
    alpha: 1,
    red: popredi.r * a + pozadi.r * (1 - a),
    green: popredi.g * a + pozadi.g * (1 - a),
    blue: popredi.b * a + pozadi.b * (1 - a),
  );
  final l1 = _jas(slozena);
  final l2 = _jas(pozadi);
  return (math.max(l1, l2) + 0.05) / (math.min(l1, l2) + 0.05);
}

void main() {
  tearDown(() => RozpisVypoctuStore.zobrazitAutomaticky.value = false);

  group('U6-F2 karta dávky — tlačítko rozpisu a nula v řádku', () {
    late AppDatabase db;
    late MockBolusApi api;
    var odpoved = _json();

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      RozpisVypoctuStore.zobrazitAutomaticky.value = false;
      odpoved = _json();
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      when(() => api.suggest(
            mealId: any(named: 'mealId'),
            portions: any(named: 'portions'),
            currentCgm: any(named: 'currentCgm'),
            currentIob: any(named: 'currentIob'),
            currentTrend: any(named: 'currentTrend'),
            currentTrendRate: any(named: 'currentTrendRate'),
            carbsGrams: any(named: 'carbsGrams'),
            currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
            cgmFresh: any(named: 'cgmFresh'),
            clientUnsyncedIob: any(named: 'clientUnsyncedIob'),
            clientDoseCount5h: any(named: 'clientDoseCount5h'),
            clientMaxDoseTs: any(named: 'clientMaxDoseTs'),
          ),).thenAnswer((_) async => BolusSuggestionResponse.fromJson(odpoved));

      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);

      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-u6f2',
          userId: 1,
          value: 7.4,
          timestamp: now.subtract(const Duration(minutes: 2)),
          source: 'dexcom_share',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> dokresli(WidgetTester tester) async {
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
    }

    Future<BolusCalculatorCubit> pumpCard(
      WidgetTester tester, {
      ThemeData? theme,
    }) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 70),
      );
      await tester.pumpWidget(
        MaterialApp(
          theme: theme,
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: BlocProvider<BolusCalculatorCubit>.value(
              value: cubit,
              child: MealInsightCard(
                mealId: 1,
                mealName: 'Oběd',
                portions: 1,
                onConfirm: (_) {},
                onCancel: () {},
              ),
            ),
          ),
        ),
      );
      await dokresli(tester);
      return cubit;
    }

    /// Barva pozadí karty = nejbližší předek tlačítka s barevnou dekorací.
    Color barvaKarty(WidgetTester tester) {
      final predci = find.ancestor(
        of: find.byKey(MealInsightCard.rozpisTlacitkoKey),
        matching: find.byType(Container),
      );
      return tester
          .widgetList<Container>(predci)
          .map((c) => c.decoration)
          .whereType<BoxDecoration>()
          .firstWhere((d) => d.color != null)
          .color!;
    }

    /// Skutečná (sloučená) barva textu / glyfu uvnitř [of].
    Color barvaPopredi(WidgetTester tester, Finder of) {
      final rp = tester.renderObject<RenderParagraph>(
        find.descendant(of: of, matching: find.byType(RichText)).first,
      );
      return rp.text.style!.color!;
    }

    void kontrastTlacitka(WidgetTester tester, String popisek, String kde) {
      final tlacitko = find.byKey(MealInsightCard.rozpisTlacitkoKey);
      expect(tlacitko, findsOneWidget);
      final pozadi = barvaKarty(tester);
      final text = barvaPopredi(
        tester,
        find.descendant(of: tlacitko, matching: find.text(popisek)),
      );
      final sipka = barvaPopredi(
        tester,
        find.descendant(of: tlacitko, matching: find.byType(Icon)),
      );
      expect(
        _kontrast(text, pozadi),
        greaterThanOrEqualTo(4.5),
        reason: '$kde: text „$popisek" ($text) na kartě ($pozadi)',
      );
      expect(
        _kontrast(sipka, pozadi),
        greaterThanOrEqualTo(4.5),
        reason: '$kde: šipka ($sipka) na kartě ($pozadi)',
      );
    }

    for (final preset in AccentPreset.values) {
      for (final (nazev, tema) in <(String, ThemeData)>[
        ('dark', AppTheme.dark(accent: preset.palette)),
        ('light', AppTheme.light(accent: preset.palette)),
      ]) {
        testWidgets(
            '⭐ tlačítko „Zobrazit / Skrýt výpočet" čitelné na kartě: '
            'kontrast ≥ 4,5 (AppTheme.$nazev, akcent ${preset.id}) '
            '_2026_10_13', (tester) async {
          // Příčina chyby (dokumentace): pozadí karty = akcent = barva,
          // kterou bral `TextButton` ⇒ starý kód měl kontrast 1 : 1.
          // 🔁 U14 / E7 C (UX1, 18. 10. 2026) — VĚDOMĚ upraveno: karta už
          // NENÍ plná měď (tmavá plocha s nádechem akcentu + rámeček), takže
          // `primaryContainer` ≠ `primary`. Kontrast tlačítka se hlídá dál níž.
          expect(
            tema.colorScheme.primaryContainer,
            isNot(tema.colorScheme.primary),
          );

          final cubit = await pumpCard(tester, theme: tema);
          expect(barvaKarty(tester), tema.colorScheme.primaryContainer);
          kontrastTlacitka(
            tester,
            'Zobrazit výpočet',
            'sbaleno $nazev/${preset.id}',
          );

          final tlacitko = find.byKey(MealInsightCard.rozpisTlacitkoKey);
          await tester.ensureVisible(tlacitko);
          await tester.tap(tlacitko);
          await dokresli(tester);
          kontrastTlacitka(
            tester,
            'Skrýt výpočet',
            'rozbaleno $nazev/${preset.id}',
          );
          await tester.runAsync(cubit.close);
        });
      }
    }

    testWidgets(
        '⭐ aktivní inzulín −0.0 ⇒ řádek „0.0 U", nikde „+-"; rovnice '
        '„= 7.0 -0.8 = 6.2 U" beze změny _2026_10_13', (tester) async {
      RozpisVypoctuStore.zobrazitAutomaticky.value = true;
      final cubit = await pumpCard(tester, theme: AppTheme.dark());

      final radekIob = find.ancestor(
        of: find.text('Aktivní inzulín'),
        matching: find.byType(Row),
      ).first;
      expect(
        find.descendant(of: radekIob, matching: find.text('0,0 U')),
        findsOneWidget,
      );
      expect(find.textContaining('+-'), findsNothing);
      expect(find.textContaining('+-', findRichText: true), findsNothing);
      // Nenulový řádek beze změny.
      final radekTrend = find.ancestor(
        of: find.text('Klesající trend'),
        matching: find.byType(Row),
      ).first;
      expect(
        find.descendant(of: radekTrend, matching: find.text('-0,8 U')),
        findsOneWidget,
      );
      expect(find.text(_rovnice), findsOneWidget);
      expect((cubit.state as BolusCalcReady).editedDose, 6.2);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        'aktivní inzulín +0.0 (kladná nula) ⇒ také „0.0 U"; rovnice beze '
        'změny _2026_10_13', (tester) async {
      odpoved = _json(iobAdj: 0.0);
      RozpisVypoctuStore.zobrazitAutomaticky.value = true;
      final cubit = await pumpCard(tester, theme: AppTheme.dark());
      final radekIob = find.ancestor(
        of: find.text('Aktivní inzulín'),
        matching: find.byType(Row),
      ).first;
      expect(
        find.descendant(of: radekIob, matching: find.text('0,0 U')),
        findsOneWidget,
      );
      expect(find.text('+0.0 U'), findsNothing);
      expect(find.text('+0,0 U'), findsNothing);
      expect(find.text(_rovnice), findsOneWidget);
      await tester.runAsync(cubit.close);
    });
  });

  group('U6-F2 textHodnotyRadkuRozpisu — jen znaménko nuly', () {
    test('⭐ nula a zaokrouhlená nula ⇒ „0.0" bez znaménka _2026_10_13', () {
      // Dnes: _formatDelta(-0.0) = „+-0.0", _formatDelta(-0.03) = „-0.0",
      // _formatDelta(0.0) = „+0.0", _formatDelta(0.04) = „+0.0".
      for (final v in <double>[-0.0, 0.0, -0.03, 0.04, -0.049, 0.049]) {
        expect(
          MealInsightCard.textHodnotyRadkuRozpisu(v),
          '0.0',
          reason: 'v = $v',
        );
      }
    });

    test('nenulové hodnoty BEZE ZMĚNY (jako dřív `_formatDelta`) '
        '_2026_10_13', () {
      String stary(double v) =>
          v >= 0 ? '+${v.toStringAsFixed(1)}' : v.toStringAsFixed(1);
      for (final v in <double>[
        0.05,
        0.1,
        0.8,
        1.2,
        7.0,
        12.35,
        -0.05,
        -0.1,
        -0.6,
        -0.8,
        -1.4,
        -7.0,
        -12.35,
      ]) {
        expect(
          MealInsightCard.textHodnotyRadkuRozpisu(v),
          stary(v),
          reason: 'v = $v',
        );
      }
      expect(MealInsightCard.textHodnotyRadkuRozpisu(1.2), '+1.2');
      expect(MealInsightCard.textHodnotyRadkuRozpisu(-0.8), '-0.8');
    });
  });
}
