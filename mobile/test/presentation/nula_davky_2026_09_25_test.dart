// V2a-Z (audit 2026-09-25) — C05 / Q5 A: přesná nula návrhu na kartě.
//
// Rozhodnutí majitele Q5 A: návrh přesně 0 U je POZITIVNÍ tvrzení
// „0 U — další inzulin není potřeba", ⛔ ne „nedostatek dat" a ⛔ ne výzva
// k jídlu. Server (V2a-A2) posílá `no_more_insulin_needed: true` + `reason`;
// karta dřív ukázala jen holé „0.0 U".
//
// ⛔ Vzorec dávky se nemění — testuje se jen parsování pole a text na kartě.
//
//     cd mobile && flutter test test/presentation/nula_davky_2026_09_25_test.dart
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

const String _duvodServeru = '0 U — další inzulin není potřeba.';

Map<String, dynamic> _json({
  required double davka,
  bool? nula,
  String? duvod,
  bool eatCarbs = false,
}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 5,
    'suggested_dose': davka,
    'confidence': 'high',
    'midi_count': 5,
    'warnings': <String>[],
    'eat_carbs_instead': eatCarbs,
    if (nula != null) 'no_more_insulin_needed': nula,
    if (duvod != null) 'reason': duvod,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
  };
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('C05 / Q5 A — DTO', () {
    test('⭐ server pošle příznak + reason ⇒ appka je načte', () {
      final r = BolusSuggestionResponse.fromJson(
        _json(davka: 0.0, nula: true, duvod: _duvodServeru),
      );
      expect(r.noMoreInsulinNeeded, isTrue);
      expect(r.zeroDoseReason, _duvodServeru);
      expect(r.hasSuggestion, isTrue, reason: 'nula je platný návrh');
    });

    test('starší server (bez pole) ⇒ false, chování beze změny', () {
      final r = BolusSuggestionResponse.fromJson(_json(davka: 0.0));
      expect(r.noMoreInsulinNeeded, isFalse);
      expect(r.zeroDoseReason, isNull);
    });

    test('reason „Sněz sacharidy" se za důvod nuly nevydává', () {
      final r = BolusSuggestionResponse.fromJson(
        _json(davka: 0.0, duvod: 'Vysoký IOB.', eatCarbs: true),
      );
      expect(r.noMoreInsulinNeeded, isFalse);
      expect(r.zeroDoseReason, isNull);
      expect(r.eatCarbsReason, 'Vysoký IOB.');
    });
  });

  group('C05 / Q5 A — karta návrhu', () {
    late AppDatabase db;
    late MockBolusApi api;
    late BolusSuggestionResponse odpoved;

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
          ),).thenAnswer((_) async => odpoved);

      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);

      // Čerstvé CGM — bez něj kalkulačka návrh nedá (freshness guard).
      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-1',
          userId: 1,
          value: 6.0,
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

    Future<BolusCalculatorCubit> pumpCard(WidgetTester tester) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30),
      );
      await tester.pumpWidget(
        MaterialApp(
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
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      return cubit;
    }

    testWidgets('⭐ přesná nula ⇒ karta řekne „další inzulin není potřeba"',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(davka: 0.0, nula: true, duvod: _duvodServeru),
      );
      final cubit = await pumpCard(tester);

      expect(cubit.state, isA<BolusCalcReady>());
      expect(find.text('0.0 U'), findsOneWidget);
      // Dnes: karta ukáže jen „0.0 U", klíč ani text neexistují.
      expect(find.byKey(const Key('bolus_zero_dose_reason')), findsOneWidget);
      expect(find.text(_duvodServeru), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('příznak bez textu ⇒ záložní text appky', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(_json(davka: 0.0, nula: true));
      final cubit = await pumpCard(tester);

      expect(find.byKey(const Key('bolus_zero_dose_reason')), findsOneWidget);
      expect(find.text(kBolusZeroDoseFallback), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('kontrola: běžná dávka 4,5 U ⇒ žádný text o nule',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(davka: 4.5, nula: false),
      );
      final cubit = await pumpCard(tester);

      expect(find.text('4.5 U'), findsOneWidget);
      expect(find.byKey(const Key('bolus_zero_dose_reason')), findsNothing);
      await tester.runAsync(cubit.close);
    });
  });
}
