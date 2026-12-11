// OPR-1 body 5 a 7 (kontrola noční větve 2. 10. 2026) — mobil, jen TEXTY.
//
// • Bod 5 (NOC-B2-01, B2.1): dokud v řetězu zasahuje strop aktivního
//   inzulinu (G2), řádek rozpisu pojistky PŘED ním (G4 / G1) neukáže
//   „(X → Y U)" — jen důvod. Rovnice rozpisu se nemění (NOC-PRESKOCENO
//   B2-7: rozpis musí sedět). Po klepnutí „Ukázat spočtenou dávku" čísla
//   zase vidět. Bez G2 beze změny.
// • Bod 7 (NOC-B2-02): upozornění 40 % denní dávky i u VEDLEJŠÍ záložky —
//   server pošle `icr_suggestion.tdd40_warning` / `midi_suggestion.…` (jen
//   když platí), karta ho po přepnutí záložky ukáže stejným oranžovým
//   boxem. ⛔ Dávka beze změny.
//
// DNES SPADNE → PO OPRAVĚ PROJDE (kód HEAD e93cb870): rozpis ukazuje
// „(3.0 → 2.4 U)" hned; `textPojistkyRadek`, `predStropemAktivnihoInzulinu`
// a `upozorneniTdd40Zalozky` neexistují; po přepnutí na „Z gramů" (25 U)
// žádný box.
//
//     cd mobile && flutter test test/presentation/opr1_g2_tdd40_2026_10_02_test.dart
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

// ── Texty podle backendu (backend/locales/cs.py, B2.1 + OPR-1 bod 5 / 7) ──
const String _textStrop1 = '🛑 Strop aktivního inzulinu: 1.0 U. Ještě ti '
    'působí 7.0 U inzulinu. Appka nenavrhne víc, než aby aktivní inzulin a '
    'nová dávka dohromady byly nejvýš 40 % tvé denní dávky (8.0 U).';
const String _textOdkryti3 = 'Bez stropu appka spočítala 2.4 U. ⚠️ Toto '
    'číslo nemusí být správné. Navržená dávka zůstává 1.0 U.';
const String _textDoseLimitedG4G2 = '⚠️ Dávku omezil strop aktivního '
    'inzulinu (40 % denní dávky) na 1.0 U.\n\n'
    '🔻 SNÍŽIL JSEM TI DÁVKU: nízká glykémie (−20 %). Důvod: máš glykémii '
    'pod 4,5 mmol/L. Výslednou dávku potom ještě omezil strop aktivního '
    'inzulinu.';
const String _textTdd40Gramy = '⚠️ 25.0 U je víc než 40 % tvé průměrné '
    'denní dávky (16.0 U). Zkontroluj porci a jednotku. Appka dávku '
    'nesnížila.';

const DoseLimitEvent _g4 = DoseLimitEvent(
  guardrail: 'G4_low_glucose_warning',
  kind: 'adjustment',
  fromU: 3.0,
  toU: 2.4,
);
const DoseLimitEvent _g1 = DoseLimitEvent(
  guardrail: 'G1_max_dose_cap',
  kind: 'cap',
  fromU: 50.0,
  toU: 30.0,
);
const DoseLimitEvent _g2 = DoseLimitEvent(
  guardrail: 'G2_kombiob_limit',
  kind: 'cap',
  fromU: 2.4,
  toU: 1.0,
);

/// Odpověď `suggest`: G4 (3,0 → 2,4) + G2 (→ 1,0), hlavní „Z gramů".
Map<String, dynamic> _jsonG4G2() {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 91,
    'suggested_dose': 1.0,
    'primary_source': 'icr',
    'confidence': 'high',
    'midi_count': 0,
    'warnings': const <String>[_textStrop1, _textDoseLimitedG4G2],
    'no_more_insulin_needed': false,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': 1.0,
      'icr': 10.0,
      'carbs_grams': 100.0,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': 10.0,
      'correction': 0.0,
      'iob_adjustment': -7.0,
      'trend_adjustment': 0.0,
      'guardrails_applied': <String>[
        'G4_low_glucose_warning',
        'G2_kombiob_limit',
      ],
      'target_cgm': 6.0,
      'isf': 2.0,
      'isf_source': 'manual',
    },
    'iob_strop': <String, dynamic>{
      'iob': 7.0,
      'davka_bez_stropu': 2.4,
      'davka_se_stropem': 1.0,
      'strop_u': 8.0,
      'na_strope': false,
      'text': _textStrop1,
      'text_odkryti': _textOdkryti3,
      'reason': null,
    },
    'dose_limited': <String, dynamic>{
      'limited': true,
      'adjusted': true,
      'warned': false,
      'changed': true,
      'severity': 'critical',
      'original_dose': 3.0,
      'final_dose': 1.0,
      'events': <Map<String, dynamic>>[
        <String, dynamic>{
          'guardrail': 'G4_low_glucose_warning',
          'kind': 'adjustment',
          'from_u': 3.0,
          'to_u': 2.4,
        },
        <String, dynamic>{
          'guardrail': 'G2_kombiob_limit',
          'kind': 'cap',
          'from_u': 2.4,
          'to_u': 1.0,
        },
      ],
      'message': _textDoseLimitedG4G2,
    },
  };
}

/// Odpověď `suggest`: hlavní „Z historie" 8 U, vedlejší „Z gramů" 25 U
/// s upozorněním 40 % (TDD 40 ⇒ 16 U).
Map<String, dynamic> _jsonHistorieAGramy({bool sUpozornenim = true}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 92,
    'suggested_dose': 8.0,
    'primary_source': 'midi',
    'confidence': 'high',
    'midi_count': 5,
    'warnings': const <String>[],
    'no_more_insulin_needed': false,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'midi_suggestion': <String, dynamic>{
      'dose': 8.0,
      'confidence': 'high',
      'count': 5,
      'informativni': false,
      'min_podani': 3,
    },
    'icr_suggestion': <String, dynamic>{
      'dose': 25.0,
      'icr': 10.0,
      'carbs_grams': 250.0,
      if (sUpozornenim) 'tdd40_warning': _textTdd40Gramy,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': 8.0,
      'correction': 0.0,
      'iob_adjustment': 0.0,
      'trend_adjustment': 0.0,
      'guardrails_applied': <String>[],
      'target_cgm': 6.0,
      'isf': 2.0,
      'isf_source': 'manual',
    },
  };
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═══════════════════════════════════════════════════════════════════════
  // Čisté funkce
  // ═══════════════════════════════════════════════════════════════════════
  group('OPR-1 bod 5 — řádky pojistek před G2', () {
    test('predStropemAktivnihoInzulinu: G4 / G1 před G2 ano, jinak ne', () {
      expect(
        MealInsightCard.predStropemAktivnihoInzulinu(const [_g4, _g2], 0),
        isTrue,
      );
      expect(
        MealInsightCard.predStropemAktivnihoInzulinu(const [_g1, _g2], 0),
        isTrue,
      );
      // Samotný G2 a řetěz bez G2 ⇒ ne.
      expect(
        MealInsightCard.predStropemAktivnihoInzulinu(const [_g4, _g2], 1),
        isFalse,
      );
      expect(
        MealInsightCard.predStropemAktivnihoInzulinu(const [_g4], 0),
        isFalse,
      );
    });

    test('textPojistkyRadek: s G2 bez „(X → Y U)", bez G2 beze změny', () {
      // Dnes: „Glykémie pod 4,5 mmol/L → dávka ×0,8, tedy o 20 % méně
      // (3.0 → 2.4 U)".
      final skryty = MealInsightCard.textPojistkyRadek(_g4, skrytCisla: true);
      expect(skryty, isNot(contains('3.0')));
      expect(skryty, isNot(contains('2.4')));
      expect(skryty, contains('20 %'));
      expect(
        MealInsightCard.textPojistkyRadek(_g4),
        endsWith('(3.0 → 2.4 U)'),
      );
      expect(
        MealInsightCard.textPojistkyRadek(_g1, skrytCisla: true),
        isNot(contains('30.0')),
      );
    });
  });

  group('OPR-1 bod 7 — upozornění 40 % u vedlejší záložky', () {
    test('upozorneniTdd40Zalozky: jen vedlejší záložka s polem', () {
      final s = BolusSuggestionResponse.fromJson(_jsonHistorieAGramy());
      expect(
        MealInsightCard.upozorneniTdd40Zalozky(s, 'icr'),
        _textTdd40Gramy,
      );
      // Hlavní záložka ⇒ nese ho `dose_limited` (box nahoře) ⇒ tady null.
      expect(MealInsightCard.upozorneniTdd40Zalozky(s, 'midi'), isNull);
      // Pole chybí (upozornění neplatí / starší server) ⇒ null.
      final bez = BolusSuggestionResponse.fromJson(
        _jsonHistorieAGramy(sUpozornenim: false),
      );
      expect(MealInsightCard.upozorneniTdd40Zalozky(bez, 'icr'), isNull);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // Karta návrhu nad paměťovou DB + mock API
  // ═══════════════════════════════════════════════════════════════════════
  group('OPR-1 karta', () {
    late AppDatabase db;
    late MockBolusApi api;
    late BolusSuggestionResponse odpoved;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      // 🟡 U6-7 (13. 10. 2026): rovnice patří do rozpisu výpočtu, který je
      // ve výchozím stavu sbalený ⇒ tady rozbalený (volba „zobrazit rozpis
      // automaticky"). Sbalený stav hlídá
      // rozpis_vypoctu_u6_7_2026_10_13_test.dart.
      RozpisVypoctuStore.zobrazitAutomaticky.value = true;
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
          ),).thenAnswer((_) async => odpoved);
      when(() => api.stropOdkryt(suggestionId: any(named: 'suggestionId')))
          .thenAnswer((_) async {});

      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);

      // Čerstvé CGM — bez něj kalkulačka návrh nedá (freshness guard).
      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-1',
          userId: 1,
          value: 4.3,
          timestamp: now.subtract(const Duration(minutes: 2)),
          source: 'dexcom_share',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    });

    tearDown(() async {
      RozpisVypoctuStore.zobrazitAutomaticky.value = RozpisVypoctuStore.vychozi;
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
      double carbs = 100,
    }) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: carbs),
      );
      await tester.pumpWidget(
        MaterialApp(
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

    testWidgets(
        '⭐ bod 5: CGM 4,3, výpočet 3,0, IOB 7, TDD 20 ⇒ 1,0 U; „2.4" ani '
        '„3.0" nikde, dokud uživatel neklepne; rovnice beze změny',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(_jsonG4G2());
      final cubit = await pumpCard(tester);
      expect((cubit.state as BolusCalcReady).editedDose, 1.0);

      // Dnes: rozpis „(3.0 → 2.4 U)" pod řádkem snížení při nízké glykémii.
      expect(find.textContaining('2.4'), findsNothing);
      expect(find.textContaining('3.0'), findsNothing);
      expect(find.textContaining('2,4'), findsNothing); // Z5
      expect(find.textContaining('3,0'), findsNothing);
      expect(
        find.text('Glykémie pod 4,5 mmol/L → dávka ×0,8, tedy o 20 % méně'),
        findsOneWidget,
      );
      // ⛔ Rovnice rozpisu beze změny (B2-7: rozpis musí sedět).
      expect(find.text('= 10,0 -7,0 -0,6 -1,4 = 1,0 U'), findsOneWidget);

      // Po klepnutí „Ukázat spočtenou dávku" čísla zase vidět.
      final tlacitko = find.byKey(const Key('bolus_iob_strop_ukazat'));
      await tester.ensureVisible(tlacitko);
      await tester.tap(tlacitko);
      await dokresli(tester);
      expect(find.textContaining('(3,0 → 2,4 U)'), findsOneWidget);
      expect((cubit.state as BolusCalcReady).editedDose, 1.0);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ bod 7: TDD 40, hlavní „Z historie" 8 U, „Z gramů" 250 g / ICR 10 '
        '= 25 U ⇒ po přepnutí oranžový box 40 % (16.0 U); dávka 25 U',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(_jsonHistorieAGramy());
      final cubit = await pumpCard(tester, carbs: 250);
      expect((cubit.state as BolusCalcReady).editedDose, 8.0);
      // Hlavní záložka pod hranicí ⇒ žádný box.
      expect(find.byKey(const Key('bolus_zalozka_tdd40')), findsNothing);

      final gramy = find.byKey(const Key('bolus_zalozka_gramy'));
      await tester.ensureVisible(gramy);
      await tester.tap(gramy);
      await dokresli(tester);

      // Dnes: 25 U bez upozornění.
      expect((cubit.state as BolusCalcReady).editedDose, 25.0);
      expect(find.byKey(const Key('bolus_zalozka_tdd40')), findsOneWidget);
      expect(find.text(_textTdd40Gramy), findsOneWidget);
      expect(find.text('Velká dávka — zkontrolujte zadání'), findsOneWidget);

      // Zpět na „Z historie" ⇒ box zmizí, dávka 8 U.
      final historie = find.byKey(const Key('bolus_zalozka_historie'));
      await tester.ensureVisible(historie);
      await tester.tap(historie);
      await dokresli(tester);
      expect(find.byKey(const Key('bolus_zalozka_tdd40')), findsNothing);
      expect((cubit.state as BolusCalcReady).editedDose, 8.0);
      await tester.runAsync(cubit.close);
    });
  });
}
