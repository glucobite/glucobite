// ⭐ F1-1 (7. 10. 2026): box „proč se Z historie nenabízí" (U2-1 C,
// klíč `bolus_historie_duvod`) byl na telefonu majitele v tmavém režimu
// NEČITELNÝ — ikony 📊 ❌ vidět, text ne.
//
// Příčina: text boxu měl natvrdo `Colors.grey.shade900` (#212121) a pozadí
// boxu je průsvitné (`blueGrey` s alfou 0,10) ⇒ na tmavé kartě (DT.surface
// #1E1810) vyjde pozadí ≈ #241F1A, kontrast ≈ 1,1 : 1 (WCAG chce ≥ 4,5).
// Dnes (HEAD před F1-1) tahle sada v tmavém tématu padá na kontrastu;
// po opravě (barva z `colorScheme.onSurface`) projde v tmavém i světlém.
//
// ⛔ Výpočet dávky, texty důvodů ani jejich logika se nemění.
//
//     přes .\scripts\gb.ps1 mobil
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

double _kontrast(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final svetlejsi = la > lb ? la : lb;
  final tmavsi = la > lb ? lb : la;
  return (svetlejsi + 0.05) / (tmavsi + 0.05);
}

Map<String, dynamic> _navrh() {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 7,
    'suggested_dose': 6.0,
    'confidence': 'low',
    'midi_count': 2,
    'warnings': <String>[],
    'primary_source': 'icr',
    'icr_suggestion': <String, dynamic>{'dose': 6.0},
    'midi_suggestion': <String, dynamic>{
      'dose': 9.0,
      'count': 2,
      'informativni': true,
      'min_podani': 3,
    },
    'historie_nabidka': <String, dynamic>{
      'min_podani': 3,
      'meal_id_chybi': false,
      'celkem': 3,
      'ceka_na_vyhodnoceni': 0,
      'nelze_posoudit': 1,
      'neuspech': 0,
      'uspech': 2,
      'sdileny_bolus': 0,
      'bez_vlastni_davky': 0,
      'pouzitelna': 2,
      'zapocteno': 2,
      'jina_skupina_iob': 0,
      'nabizi_se': false,
    },
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
  };
}

void main() {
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
        ),).thenAnswer((_) async => BolusSuggestionResponse.fromJson(_navrh()));
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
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

  Future<BolusCalculatorCubit> pumpCard(
    WidgetTester tester,
    ThemeData tema,
  ) async {
    final cubit = BolusCalculatorCubit(
      api: api,
      glucoseDao: db.glucoseReadingDao,
      insulinDao: db.insulinDoseDao,
    );
    await tester.runAsync(
      () => cubit.loadSuggestion(mealId: 1, portions: 100, carbsGrams: 60),
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: tema,
        home: Scaffold(
          body: BlocProvider<BolusCalculatorCubit>.value(
            value: cubit,
            child: MealInsightCard(
              mealId: 1,
              mealName: 'Burrito',
              portions: 100,
              portionUnit: 'g',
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

  /// Ověří, že každý řádek boxu má barvu s kontrastem ≥ 4,5 : 1 proti
  /// skutečnému pozadí boxu (průsvitná barva boxu přes povrch karty
  /// i přes pozadí Scaffoldu — bere se horší z obou).
  Future<void> overCitelnost(WidgetTester tester, ThemeData tema) async {
    final cubit = await pumpCard(tester, tema);
    expect(cubit.state, isA<BolusCalcReady>());
    final box = find.byKey(const Key('bolus_historie_duvod'));
    expect(box, findsOneWidget);

    final dekor =
        tester.widget<Container>(box).decoration! as BoxDecoration;
    final barvaBoxu = dekor.color!;
    final pozadi = <Color>[
      Color.alphaBlend(barvaBoxu, tema.colorScheme.surface),
      Color.alphaBlend(barvaBoxu, tema.scaffoldBackgroundColor),
    ];

    final texty = tester
        .widgetList<Text>(find.descendant(of: box, matching: find.byType(Text)))
        .toList();
    expect(texty, isNotEmpty);
    expect(
      texty.map((t) => t.data ?? '').join('\n'),
      contains('jen 2 z 3'),
    ); // texty důvodů beze změny
    for (final t in texty) {
      final barva = t.style?.color;
      expect(barva, isNotNull, reason: 'řádek „${t.data}" nemá barvu');
      for (final p in pozadi) {
        expect(
          _kontrast(barva!, p),
          greaterThanOrEqualTo(4.5),
          reason: 'řádek „${t.data}" je nečitelný: $barva na $p',
        );
      }
    }
    expect(find.text('6.0 U'), findsOneWidget); // 🔒 dávka beze změny
    await tester.runAsync(cubit.close);
  }

  test('záporná kontrola: dřívější šedá #212121 na tmavé kartě je '
      'nečitelná (_2026_10_07)', () {
    // Tohle byl stav před F1-1 — doklad, proč test níž dnes padal.
    final tema = AppTheme.dark();
    final pozadi = Color.alphaBlend(
      Colors.blueGrey.withValues(alpha: 0.10),
      tema.colorScheme.surface,
    );
    expect(_kontrast(Colors.grey.shade900, pozadi), lessThan(1.5));
  });

  testWidgets('tmavé téma appky ⇒ text důvodu je čitelný, kontrast ≥ 4,5 '
      '(_2026_10_07)', (tester) async {
    await overCitelnost(tester, AppTheme.dark());
  });

  testWidgets('světlé téma ⇒ text důvodu je čitelný, kontrast ≥ 4,5 '
      '(_2026_10_07)', (tester) async {
    await overCitelnost(
      tester,
      ThemeData(brightness: Brightness.light, useMaterial3: true),
    );
  });

  testWidgets('„Světlý" režim appky (dnes vrací tmavé téma) ⇒ čitelný '
      '(_2026_10_07)', (tester) async {
    await overCitelnost(tester, AppTheme.light());
  });
}
