// Upozornění na nedávnou LÉČBU HYPOGLYKÉMIE u návrhu dávky.
//
// ZÁKLADNÍ PRAVIDLO, které tenhle test hlídá:
//   **Záchranné sacharidy NIKDY nevstupují do výpočtu doporučené dávky.**
//   (docs/DESIGN-lecba-hypoglykemie-2026-08-05.md)
//
// Kdyby test neexistoval, mohl by někdo v dobré víře „doplnit" rescue gramy do
// COB — a rozjel by rebound smyčku: vezmu cukr → appka na něj navrhne inzulin
// → ten mě shodí → vezmu další cukr. Navíc by šlo o dvojí započtení, protože
// naměřená glykémie ten cukr už obsahuje.
//
// Test proto ověřuje obojí:
//   1. upozornění se ZOBRAZÍ (uživatel ví, že vzestup může být rebound),
//   2. dávka ani požadavek na server se tím NEZMĚNÍ ani o kousek.
//
//     cd mobile && flutter test test/presentation/bolus_rescue_disclaimer_test.dart
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

/// Platný návrh ze serveru. `generatedAt`/`expiresAt` musí být vyplněné,
/// jinak `hasSuggestion` vrátí false a kalkulačka skončí v „nedostatek dat".
BolusSuggestionResponse _suggestion() {
  final now = DateTime.now();
  return BolusSuggestionResponse(
    suggestionId: 1,
    suggestedDose: 3.4,
    confidence: 'high',
    midiCount: 5,
    warnings: const <String>[],
    generatedAt: now,
    expiresAt: now.add(const Duration(minutes: 15)),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late MockBolusApi api;

  /// Zachycené argumenty posledního volání `/bolus/suggest`.
  Map<Symbol, dynamic> lastRequest = const {};

  setUp(() async {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = MockBolusApi();
    lastRequest = const {};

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
        ),).thenAnswer((invocation) async {
      lastRequest = Map<Symbol, dynamic>.from(invocation.namedArguments)
        // Čas posledního CGM čtení se mezi běhy liší → z porovnání ho vyjmeme.
        ..remove(#currentCgmTimestamp);
      return _suggestion();
    });

    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);

    // Čerstvé CGM čtení — bez něj kalkulačka návrh vůbec nedá (freshness guard).
    final now = DateTime.now();
    await db.glucoseReadingDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: 'cgm-1',
        userId: 1,
        value: 9.8,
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

  Future<void> logRescue({required Duration ago}) async {
    final ts = DateTime.now().subtract(ago);
    await db.rescueEventDao.insertRescue(
      RescueEventsTableCompanion.insert(
        userId: 1,
        timestamp: ts,
        unitType: const Value('tableta'),
        amount: const Value(4),
        carbsGrams: const Value(16),
        carbsSource: const Value('declared'),
        carbType: const Value('glucose'),
        rescueItemKey: const Value('glucose_tablet'),
        createdAtLocal: ts,
        updatedAtLocal: ts,
      ),
    );
  }

  test('nedávná léčba hypo: upozornění se zobrazí, ale DÁVKU NEZMĚNÍ',
      () async {
    // ── běh A: bez léčby hypoglykémie ────────────────────────────────────
    final plain = createCubit();
    await plain.loadSuggestion(mealId: 1, portions: 1);
    final plainState = plain.state as BolusCalcReady;
    final plainRequest = lastRequest;
    await plain.close();

    expect(plainState.recentRescueMinutesAgo, isNull);

    // ── běh B: 18 minut po léčbě hypoglykémie (16 g glukózy) ─────────────
    await logRescue(ago: const Duration(minutes: 18));
    final withRescue = createCubit();
    await withRescue.loadSuggestion(mealId: 1, portions: 1);
    final rescueState = withRescue.state as BolusCalcReady;
    final rescueRequest = lastRequest;
    await withRescue.close();

    // 1) Upozornění se zobrazí (banner ho vykreslí, když hodnota není null).
    expect(rescueState.recentRescueMinutesAgo, isNotNull);
    expect(rescueState.recentRescueMinutesAgo, inInclusiveRange(17, 19));

    // 2) DÁVKA JE STEJNÁ. Kdyby se rescue gramy dostaly do výpočtu, tady by
    //    se čísla rozešla — a to je přesně ta rebound smyčka.
    expect(rescueState.editedDose, plainState.editedDose);
    expect(
      rescueState.suggestion.suggestedDose,
      plainState.suggestion.suggestedDose,
    );

    // 3) Ani požadavek na server se nezměnil — žádné gramy, žádné COB navíc.
    expect(rescueRequest, plainRequest);
    expect(rescueRequest.containsKey(#carbsGrams), isTrue);
    expect(rescueRequest[#carbsGrams], isNull);
  });

  test('stará léčba (mimo okno) upozornění nevyvolá', () async {
    // Po dvou hodinách už vzestup na rescue sacharidy svádět nelze — banner
    // by jen otravoval a učil uživatele ignorovat upozornění.
    await logRescue(ago: const Duration(hours: 5));
    final cubit = createCubit();
    await cubit.loadSuggestion(mealId: 1, portions: 1);
    expect((cubit.state as BolusCalcReady).recentRescueMinutesAgo, isNull);
    await cubit.close();
  });
}
