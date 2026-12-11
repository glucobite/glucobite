// „Kalkulačka nedala dávku" MUSÍ uživateli říct PROČ a co doplnit.
//
// PROČ TENHLE TEST EXISTUJE
// -------------------------
// Nový uživatel (první cizí tester) nemá ani historii jídel, ani vyplněné
// ICR/ISF. Kalkulačka mu tedy dávku nespočítá — to je správně a záměrně.
// Špatně bylo, že se to dozvěděl jako dvě slova: „Nedostatek dat." Server
// v plné odpovědi klíč `message` vůbec neposílal, takže appka neměla co ukázat
// a člověk netušil, že mu stačí opsat hodnoty od diabetoložky do profilu.
//
// Test hlídá TŘI věci:
//   1. vysvětlení ze serveru se opravdu zobrazí (ne fallback),
//   2. ukáže se konkrétní seznam „co doplnit" + cesta do profilu,
//   3. i proti STARÉMU serveru (bez `message`) uvidí uživatel akční text,
//      nikdy ne prázdno.
//
// ⛔ S výpočtem dávky tenhle test nijak nesouvisí a nic v něm nemění —
//    testuje se výhradně to, co appka zobrazí, když dávka NEVZNIKLA.
//
//     cd mobile && flutter test test/presentation/bolus_no_dose_explains_test.dart
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

const _serverExplanation =
    'Dávku zatím nespočítám. Chybí mi ICR — poměr inzulín:sacharidy — '
    'a pro toto jídlo zatím nemám ani dost historie.';

/// Odpověď serveru, ve které NEVZNIKLA dávka.
BolusSuggestionResponse _noDose({
  String? message = _serverExplanation,
  List<String> missing = const ['icr', 'isf', 'meal_history'],
}) {
  final now = DateTime.now();
  return BolusSuggestionResponse(
    suggestedDose: null,
    confidence: 'low',
    midiCount: 0,
    message: message,
    missingInputs: missing,
    warnings: const <String>[],
    primarySource: 'none',
    generatedAt: now,
    expiresAt: now.add(const Duration(minutes: 5)),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late MockBolusApi api;

  void stubSuggest(BolusSuggestionResponse response) {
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
        ),).thenAnswer((_) async => response);
  }

  setUp(() async {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = MockBolusApi();
    await GetIt.instance.reset();
    // Kartu vykresluje i inline historie jídla → potřebuje DB v GetIt.
    GetIt.instance.registerSingleton<AppDatabase>(db);

    // Čerstvé CGM čtení — bez něj se kalkulačka zastaví dřív (freshness guard)
    // a do stavu „nedostatek dat" se vůbec nedostaneme.
    final now = DateTime.now();
    await db.glucoseReadingDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: 'cgm-1',
        userId: 1,
        value: 8.4,
        timestamp: now.subtract(const Duration(minutes: 2)),
        source: 'mock',
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  BolusCalculatorCubit createCubit() => BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );

  Future<void> pumpCard(WidgetTester tester, BolusCalculatorCubit cubit) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: BlocProvider<BolusCalculatorCubit>.value(
            value: cubit,
            child: MealInsightCard(
              mealId: 1,
              mealName: 'Rohlík',
              portions: 1,
              onConfirm: (_) {},
              onCancel: () {},
            ),
          ),
        ),
      ),
    );
    // ⚠️ NE `pumpAndSettle`: inline historie jídla ukazuje `CircularProgress`
    // (nekonečná animace), takže by se strom nikdy „neuklidnil" a test by
    // vypršel. Stačí pár snímků, než doběhne její Future.
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    await tester.pump(const Duration(milliseconds: 50));
  }

  // ── 1) vysvětlení ze serveru ───────────────────────────────────────────
  test('bez ICR i bez historie: stav nese vysvětlení i seznam „co chybí"',
      () async {
    stubSuggest(_noDose());
    final cubit = createCubit();
    await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 60);

    final state = cubit.state;
    expect(state, isA<BolusCalcNoData>());
    final noData = state as BolusCalcNoData;
    expect(noData.message, _serverExplanation);
    expect(noData.needsIcr, isTrue);
    expect(noData.needsIsf, isTrue);
    expect(noData.needsCarbs, isFalse);
    // Uživatel má kam jít to spravit.
    expect(noData.canFixInProfile, isTrue);
    await cubit.close();
  });

  // ── 2) UI: text + konkrétní seznam + cesta do profilu ──────────────────
  testWidgets('karta ukáže PROČ se dávka nepočítá a co doplnit',
      (tester) async {
    stubSuggest(_noDose());
    final cubit = createCubit();
    // `runAsync` je nutné: uvnitř testWidgets běží fake async zóna, ve které by
    // se skutečné I/O (lokální DB) nikdy nedokončilo.
    await tester.runAsync(
      () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 60),
    );
    await pumpCard(tester, cubit);

    // ⛔ jádro: NIKDY prázdno — konkrétní věta ze serveru.
    expect(find.byKey(const Key('bolus_no_data_message')), findsOneWidget);
    expect(find.textContaining('ICR'), findsWidgets);

    // Konkrétní seznam „co doplnit" + tlačítko do pacientského profilu.
    expect(find.byKey(const Key('bolus_missing_inputs_box')), findsOneWidget);
    expect(find.byKey(const Key('bolus_open_profile_button')), findsOneWidget);

    await cubit.close();
  });

  // ── 3) starý server (bez `message`) → pořád akční text, ne „Nedostatek dat"
  testWidgets('proti staršímu serveru bez `message` se ukáže akční nápověda',
      (tester) async {
    stubSuggest(_noDose(message: null, missing: const []));
    final cubit = createCubit();
    await tester.runAsync(
      () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 60),
    );
    await pumpCard(tester, cubit);

    final noData = cubit.state as BolusCalcNoData;
    expect(noData.message, contains('ICR'));
    expect(noData.message, contains('profil'));
    // Box „co doplnit" se bez serverového seznamu záměrně neukazuje —
    // nemá se co vymýšlet za server.
    expect(find.byKey(const Key('bolus_missing_inputs_box')), findsNothing);
    expect(find.byKey(const Key('bolus_no_data_message')), findsOneWidget);

    await cubit.close();
  });

  // ── 4) kontrakt s API: `missing_inputs` se opravdu čte ─────────────────
  test('BolusSuggestionResponse čte missing_inputs (a snese jeho absenci)',
      () {
    final parsed = BolusSuggestionResponse.fromJson(const {
      'suggested_dose': null,
      'confidence': 'low',
      'midi_count': 0,
      'message': 'x',
      'missing_inputs': ['icr', 'meal_history'],
      'warnings': <String>[],
    });
    expect(parsed.missingInputs, ['icr', 'meal_history']);

    final legacy = BolusSuggestionResponse.fromJson(const {
      'confidence': 'low',
      'midi_count': 0,
      'warnings': <String>[],
    });
    expect(legacy.missingInputs, isEmpty);
  });
}
