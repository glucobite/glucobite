// ⭐ U2-3 (7. 10. 2026): „Historie tohoto jídla" ukazovala záznamy JINÝCH jídel.
//
// PROČ TENHLE TEST EXISTUJE
// -------------------------
// `meal_events.meal_id` je v telefonu LOKÁLNÍ PK katalogu (FOOD05). Karta návrhu
// dávky ale dostávala SERVEROVÉ id (`quick_add_page` `meal.serverId ?? 0`,
// `bolus_offer_after_meal` `mealId: 0`) a historie ho porovnávala s lokálním
// PK, k tomu brala KAŽDÝ záznam se stejným názvem:
//   * rýže (na serveru 7) ukázala pizzu (lokálně 7),
//   * jídlo bez serverového id (0) ukázalo všechna jídla mimo katalog,
//   * staré řádky (před FOOD05) mají v `meal_id` serverové id ⇒ cizí výskyty
//     i v detailu jídla z katalogu,
//   * dva různé „Guláše" se slily dohromady.
//
// Dnes (HEAD před opravou) spadne: widget test „rýže × pizza" (pizza je vidět)
// a „id 0" (banán je vidět, karta tvrdí „žádné výskyty" / ukazuje cizí).
// Čisté testy pravidla [jeVyskytemJidla] na HEAD nejdou ani přeložit (funkce
// neexistuje) — staré pravidlo je níž přepsané v [_staryFiltr] a test ukazuje,
// že by pizzu / banán / druhý guláš vzalo.
//
// ⛔ S výpočtem dávky test nesouvisí — hlídá jen, CO se ukáže v historii.
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/utils/vyskyty_jidla.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class _MockBolusApi extends Mock implements BolusCalculatorApiClient {}

/// Staré pravidlo z HEAD (`e.mealId == X || stejný název`) — jen pro doklad,
/// že by testy níž na HEAD padaly.
bool _staryFiltr(int zaznamMealId, String zaznamNazev, int x, String nazev) =>
    zaznamMealId == x ||
    zaznamNazev.trim().toLowerCase() == nazev.trim().toLowerCase();

void main() {
  group('U2-3 pravidlo jeVyskytemJidla', () {
    // Rýže: lokálně 3, na serveru 7. Pizza: lokálně 7, na serveru 1.
    bool ryze(int mealId, String nazev) => jeVyskytemJidla(
          zaznamMealId: mealId,
          zaznamNazev: nazev,
          localMealId: 3,
          serverMealId: 7,
          nazevJidla: 'Rýže',
        );

    test('rýže × pizza: pizza (lokálně 7) ⛔ není výskytem rýže (server 7)_2026_10_07',
        () {
      expect(ryze(7, 'Pizza'), isFalse);
      // Doklad, že dnešní pravidlo (karta porovnává serverové 7) pizzu bere.
      expect(_staryFiltr(7, 'Pizza', 7, 'Rýže'), isTrue);
    });

    test('rýže: nový řádek s lokálním PK a stejným názvem je výskyt_2026_10_07',
        () {
      expect(ryze(3, 'Rýže'), isTrue);
      expect(ryze(3, '  rýže '), isTrue, reason: 'velikost písmen / mezery');
    });

    test('rýže: lokální PK sedí, ale název ne ⇒ ⛔ nebrat_2026_10_07', () {
      expect(ryze(3, 'Pizza'), isFalse);
    });

    test('starý řádek se serverovým id: jen se shodou názvu_2026_10_07', () {
      expect(ryze(7, 'Rýže'), isTrue, reason: 'starý řádek rýže (server 7)');
      expect(ryze(7, 'Pizza'), isFalse,
          reason: 'stejné číslo, jiné jídlo (pizza lokálně 7)',);
    });

    test('záporná značka ze syncu = serverové id_2026_10_07', () {
      expect(ryze(-7, 'Rýže'), isTrue);
      expect(ryze(-7, 'jiný název'), isTrue,
          reason: 'značka je jednoznačná, název se u ní nekontroluje',);
      expect(ryze(-1, 'Rýže'), isFalse, reason: 'serverové 1 = pizza');
    });

    test('id 0: ⛔ nikdy výskyt, ani se stejným názvem_2026_10_07', () {
      expect(ryze(0, 'Rýže'), isFalse);
      expect(
        jeVyskytemJidla(
          zaznamMealId: 0,
          zaznamNazev: 'Banán',
          localMealId: null,
          serverMealId: null,
          nazevJidla: 'Rohlík',
        ),
        isFalse,
      );
      // Dnes: karta s `mealId: 0` bere všechna jídla mimo katalog.
      expect(_staryFiltr(0, 'Banán', 0, 'Rohlík'), isTrue);
    });

    test('bez lokálního jídla (null / 0) ⇒ nic_2026_10_07', () {
      for (final lok in <int?>[null, 0, -3]) {
        expect(
          jeVyskytemJidla(
            zaznamMealId: 7,
            zaznamNazev: 'Rýže',
            localMealId: lok,
            serverMealId: 7,
            nazevJidla: 'Rýže',
          ),
          isFalse,
          reason: 'localMealId=$lok',
        );
      }
    });

    test('dva „Guláše": jiné jídlo stejného jména ⛔ není výskyt_2026_10_07',
        () {
      // Náš guláš lokálně 5 / server 50, cizí guláš lokálně 6 / server 60.
      bool gulas(int mealId) => jeVyskytemJidla(
            zaznamMealId: mealId,
            zaznamNazev: 'Guláš',
            localMealId: 5,
            serverMealId: 50,
            nazevJidla: 'Guláš',
          );
      expect(gulas(5), isTrue);
      expect(gulas(-50), isTrue);
      expect(gulas(50), isTrue, reason: 'starý řádek našeho guláše');
      expect(gulas(6), isFalse);
      expect(gulas(-60), isFalse);
      expect(gulas(60), isFalse);
      // Dnes: shoda jen názvem bere i cizí guláš.
      expect(_staryFiltr(6, 'Guláš', 5, 'Guláš'), isTrue);
    });

    test('jídlo bez serverového id: jen lokální PK + název_2026_10_07', () {
      bool bezServeru(int mealId, String nazev) => jeVyskytemJidla(
            zaznamMealId: mealId,
            zaznamNazev: nazev,
            localMealId: 9,
            serverMealId: null,
            nazevJidla: 'Knedlík',
          );
      expect(bezServeru(9, 'Knedlík'), isTrue);
      expect(bezServeru(-9, 'Knedlík'), isFalse);
      expect(bezServeru(0, 'Knedlík'), isFalse);
    });
  });

  group('U2-3 karta návrhu dávky — inline historie', () {
    TestWidgetsFlutterBinding.ensureInitialized();

    late AppDatabase db;
    late _MockBolusApi api;

    setUp(() async {
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = _MockBolusApi();
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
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
      // Záznamy: pizza lokálně 7 (porce 99), rýže lokálně 3 (porce 11),
      // starý řádek rýže se serverovým 7 (porce 12), banán mimo katalog 0
      // (porce 55).
      var i = 0;
      Future<void> zaznam(int mealId, String nazev, double porce) async {
        i++;
        await db.mealEventDao.insertEvent(
          MealEventsTableCompanion.insert(
            localUuid: 'ev-$i',
            userId: 1,
            mealId: mealId,
            mealNameSnapshot: nazev,
            portionValue: porce,
            portionUnit: 'ks',
            eventTime: now.subtract(Duration(hours: i)),
            createdAtLocal: now,
            updatedAtLocal: now,
          ),
        );
      }

      await zaznam(7, 'Pizza', 99);
      await zaznam(3, 'Rýže', 11);
      await zaznam(7, 'Rýže', 12);
      await zaznam(0, 'Banán', 55);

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
          ),).thenAnswer((_) async {
        final t = DateTime.now();
        return BolusSuggestionResponse(
          suggestedDose: null,
          confidence: 'low',
          midiCount: 0,
          message: 'Dávku zatím nespočítám.',
          missingInputs: const ['meal_history'],
          warnings: const <String>[],
          primarySource: 'none',
          generatedAt: t,
          expiresAt: t.add(const Duration(minutes: 5)),
        );
      });
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<BolusCalculatorCubit> pumpCard(
      WidgetTester tester, {
      required int mealId,
      int? localMealId,
      required String mealName,
    }) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: mealId, portions: 1, carbsGrams: 60),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: BlocProvider<BolusCalculatorCubit>.value(
              value: cubit,
              child: MealInsightCard(
                mealId: mealId,
                localMealId: localMealId,
                mealName: mealName,
                portions: 1,
                onConfirm: (_) {},
                onCancel: () {},
              ),
            ),
          ),
        ),
      );
      // ⚠️ NE `pumpAndSettle` (spinner inline historie).
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 50)),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      return cubit;
    }

    testWidgets('rýže (server 7, lokálně 3) ⛔ neukáže pizzu (lokálně 7)_2026_10_07',
        (tester) async {
      final cubit = await pumpCard(
        tester,
        mealId: 7,
        localMealId: 3,
        mealName: 'Rýže',
      );
      expect(find.textContaining('99.0 ks'), findsNothing,
          reason: '🔴 pizza v historii rýže',);
      expect(find.textContaining('55.0 ks'), findsNothing,
          reason: 'banán mimo katalog',);
      expect(find.textContaining('11.0 ks'), findsOneWidget);
      expect(find.textContaining('12.0 ks'), findsOneWidget,
          reason: 'starý řádek rýže se serverovým id a stejným názvem',);
      expect(find.text('(2×)'), findsOneWidget);
      await cubit.close();
    });

    testWidgets(
        'id 0 / bez lokálního jídla: ⛔ cizí jídla, místo nich věta proč_2026_10_07',
        (tester) async {
      final cubit = await pumpCard(tester, mealId: 0, mealName: 'Rohlík');
      expect(find.textContaining('55.0 ks'), findsNothing,
          reason: '🔴 dřív `meal_id == 0` = všechna jídla mimo katalog',);
      expect(find.textContaining('99.0 ks'), findsNothing);
      expect(find.byKey(const Key('historie_jidla_nedostupna')), findsOneWidget);
      // 🟡 F1-5 (7. 10. 2026): text je v ARB (dřív konstanta
      // `kHistorieJidlaNedostupnaText`) — karta bez delegátů mluví česky.
      expect(
          find.text(lookupAppLocalizations(const Locale('cs'))
              .historieJidlaNedostupna,),
          findsOneWidget,
          reason: 'DK11: sekce nezmizí potichu',);
      expect(find.text('Zatím žádné výskyty tohoto jídla.'), findsNothing,
          reason: '⛔ netvrdit „žádná historie", když ji jen neumíme přiřadit',);
      await cubit.close();
    });
  });
}
