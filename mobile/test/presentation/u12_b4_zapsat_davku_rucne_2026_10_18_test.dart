// ════════════════════════════════════════════════════════════════════════
// U12 / B4 (zkušebna U11, majitel 18. 10. 2026 „R3 - A"): „Přijmout
// doporučení" bez NFC pera dávku nezapsalo nikam ⇒ jídlo v Deníku „Žádná
// přiřazená dávka", hláška „Aplikujte inzulín z pera a naskenujte NFC".
//
// PO U12: na kartě dávky je „Zapsat dávku ručně": přijme návrh (stejně jako
// „Přijmout") a otevře STÁVAJÍCÍ ruční zápis dávky předvyplněný hodnotou
// „Na pero" z karty. ⛔ Nic se neuloží samo (uživatel potvrdí Uložit),
// ⛔ žádný nový výpočet — číslo je to, které karta ukazuje.
//
// DNES SPADNE: tlačítko `bolus_ready_zapsat_rucne` ani
// `MealInsightCard.davkaKRucnimuZapisu` / `InsulinEntryPage.initialAmount`
// neexistují (kompilace). PO OPRAVĚ PROJDE.
//
//     cd mobile && flutter test test/presentation/u12_b4_zapsat_davku_rucne_2026_10_18_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

Map<String, dynamic> _naPero({
  required double celkem,
  required String stav,
  double? davka,
  String text = 'Na pero: 2 U',
}) =>
    <String, dynamic>{
      'celkem_u': celkem,
      'krok_u': 1.0,
      'stav': stav,
      'davka_u': davka,
      'dolu': false,
      'text': text,
    };

/// Odpověď `/suggest`: 1,5 U z gramů, „Na pero: 2 U".
Map<String, dynamic> _json({Map<String, dynamic>? naPero}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 4242,
    'suggested_dose': 1.5,
    'primary_source': 'icr',
    'confidence': 'high',
    'midi_count': 0,
    'warnings': const <String>[],
    'no_more_insulin_needed': false,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': 1.5,
      'icr': 10.0,
      'carbs_grams': 15.0,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': 1.5,
      'correction': 0.0,
      'iob_adjustment': 0.0,
      'trend_adjustment': 0.0,
      'guardrails_applied': <String>[],
      'target_cgm': 6.0,
    },
    if (naPero != null)
      'na_pero': <String, dynamic>{'krok_u': 1.0, 'navrh': naPero},
  };
}

BolusSuggestionResponse _odpoved({Map<String, dynamic>? naPero}) =>
    BolusSuggestionResponse.fromJson(_json(naPero: naPero));

void main() {
  group('U12 B4 — hodnota pro ruční zápis = to, co karta ukazuje', () {
    test('test_na_pero_2_u_k_zobrazene_davce_1_5_predvyplni_2_2026_10_18', () {
      final s = _odpoved(
        naPero: _naPero(celkem: 1.5, stav: 'davka', davka: 2.0),
      );
      expect(MealInsightCard.davkaKRucnimuZapisu(s, 1.5), 2.0);
    });

    test('test_bez_radku_na_pero_predvyplni_zobrazenou_davku_2026_10_18', () {
      // Starší server bez `na_pero` ⇒ zobrazené číslo (⛔ nic nepočítá).
      expect(MealInsightCard.davkaKRucnimuZapisu(_odpoved(), 1.5), 1.5);
      // Ruční úprava čísla na kartě (řádek „Na pero" k ní nepatří).
      final s = _odpoved(
        naPero: _naPero(celkem: 1.5, stav: 'davka', davka: 2.0),
      );
      expect(MealInsightCard.davkaKRucnimuZapisu(s, 3.0), 3.0);
    });

    test('test_mene_nez_krok_pera_nebo_nula_nenabizi_2026_10_18', () {
      final mene = _odpoved(
        naPero: _naPero(
          celkem: 0.4,
          stav: 'mene_nez_krok',
          text: 'Méně než 1 U — …',
        ),
      );
      expect(MealInsightCard.davkaKRucnimuZapisu(mene, 0.4), isNull);
      expect(MealInsightCard.davkaKRucnimuZapisu(_odpoved(), 0), isNull);
      expect(MealInsightCard.davkaKRucnimuZapisu(_odpoved(), 0.04), isNull);
    });
  });

  group('U12 B4 — karta dávky → ruční zápis (18. 10. 2026)', () {
    late AppDatabase db;
    late MockBolusApi api;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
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
          ),).thenAnswer(
        (_) async => _odpoved(
          naPero: _naPero(celkem: 1.5, stav: 'davka', davka: 2.0),
        ),
      );
      when(() => api.confirmSuggestion(
            suggestionId: any(named: 'suggestionId'),
            actualDose: any(named: 'actualDose'),
            mealEventId: any(named: 'mealEventId'),
            currentCgm: any(named: 'currentCgm'),
            currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
            currentIob: any(named: 'currentIob'),
          ),).thenAnswer((_) async {});

      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);

      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-u12-b4',
          userId: 1,
          value: 7.8,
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

    testWidgets(
        'test_zapsat_rucne_otevre_rucni_zapis_s_hodnotou_na_pero_a_nic_neulozi_2026_10_18',
        (tester) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 15),
      );
      expect(cubit.state, isA<BolusCalcReady>());

      final potvrzeno = <double>[];
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Builder(
              builder: (ctx) => TextButton(
                key: const Key('otevrit_kartu'),
                onPressed: () => MealInsightCard.otevritList<void>(
                  ctx,
                  (_) => BlocProvider<BolusCalculatorCubit>.value(
                    value: cubit,
                    child: MealInsightCard(
                      mealId: 1,
                      mealName: 'Rohlík',
                      portions: 1,
                      onConfirm: potvrzeno.add,
                      onCancel: () {},
                    ),
                  ),
                ),
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.byKey(const Key('otevrit_kartu')));
      await dokresli(tester);

      final tlacitko = find.byKey(const Key('bolus_ready_zapsat_rucne'));
      expect(tlacitko, findsOneWidget);
      expect(
        find.byKey(const Key('bolus_ready_zapsat_rucne_hint')),
        findsOneWidget,
      );
      // „Přijmout" zůstává (uživatel s perem nic nového nemusí).
      expect(find.byKey(const Key('bolus_ready_prijmout')), findsOneWidget);

      await tester.ensureVisible(tlacitko);
      await tester.runAsync(() async {
        await tester.tap(tlacitko);
        await untilCalled(() => api.confirmSuggestion(
              suggestionId: any(named: 'suggestionId'),
              actualDose: any(named: 'actualDose'),
              mealEventId: any(named: 'mealEventId'),
              currentCgm: any(named: 'currentCgm'),
              currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
              currentIob: any(named: 'currentIob'),
            ),);
        await Future<void>.delayed(const Duration(milliseconds: 200));
      });
      await dokresli(tester);
      await dokresli(tester);

      // Přijetí proběhlo stejně jako „Přijmout" (stejná dávka návrhu).
      expect(potvrzeno, <double>[1.5]);
      // Otevřel se STÁVAJÍCÍ ruční zápis, předvyplněný „Na pero" = 2 U.
      expect(find.byType(InsulinEntryPage), findsOneWidget);
      expect(
        find.byKey(const ValueKey<String>('insulin_entry_z_karty')),
        findsOneWidget,
      );
      final mnozstvi = tester.widget<Text>(
        find.byKey(const ValueKey<String>('insulin_entry_amount')),
      );
      expect(mnozstvi.data, '2 U');
      // ⛔ Nic se neuložilo samo — uživatel ještě neťukl Uložit.
      final davky = await tester.runAsync(
        () => db.insulinDoseDao.getRecentForIob(hoursBack: 24),
      );
      expect(davky, isEmpty);
      // Vazba na návrh (a tím jídlo) čeká v `pending_bolus_*` pro Uložit.
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('pending_bolus_suggestion_id'), 4242);

      await tester.runAsync(cubit.close);
    });
  });

  group('U12 B4 — ruční zápis sám od sebe (18. 10. 2026)', () {
    testWidgets('test_bez_predvyplneni_zustava_1_u_jako_drive_2026_10_18',
        (tester) async {
      await GetIt.instance.reset();
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: InsulinEntryPage(),
        ),
      );
      await tester.pump();
      expect(
        tester
            .widget<Text>(
              find.byKey(const ValueKey<String>('insulin_entry_amount')),
            )
            .data,
        '1 U',
      );
      expect(
        find.byKey(const ValueKey<String>('insulin_entry_z_karty')),
        findsNothing,
      );
    });
  });
}
