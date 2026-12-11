// ⭐ F1-3 (rozhodnutí majitele 7. 10. 2026 „b"): historie u VŠECH potravin,
// které majitel jí — i u potravin ze skeneru / databáze.
//
// PROČ TENHLE TEST EXISTUJE
// -------------------------
// Každý sken potraviny zakládá v katalogu NOVOU položku (jiné `meal_id`).
// Pravidlo U2-3 ([jeVyskytemJidla]) bere jen shodu podle id, takže
// „Tvaroh" ze skeneru nikdy neukázal dřívější „Tvarohy" — jen větu proč.
// Nově: po výskytech podle id (bez štítku, mají přednost) se ukážou
// záznamy se STEJNÝM názvem se štítkem „podle názvu".
//
// Dnes (HEAD 78abb528 + F1-5) spadne: [vyskytyJidlaVcetneNazvu] /
// [jeShodaJenPodleNazvu] neexistují (test nejde přeložit) a karta „Tvaroh"
// bez lokální položky ukáže místo řádků jen větu proč (widget test A).
//
// Pojistky, které ⛔ nesmí povolit:
//  * `meal_id == 0` nikdy (jídlo mimo katalog),
//  * rýže × pizza (různé názvy) dál nic cizího (U2-3),
//  * právě zapsané jídlo není „dřívější výskyt".
//
// ⛔ S výpočtem dávky test nesouvisí — `mealId` pro `/suggest` se nemění,
// hlídá se jen, CO se ukáže v historii.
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

final _t0 = DateTime(2026, 10, 7, 12);

MealEventRow _r(String uuid, int mealId, String nazev, {int hodinZpet = 1}) =>
    MealEventRow(
      localId: uuid.hashCode & 0x7fffffff,
      localUuid: uuid,
      userId: 1,
      mealId: mealId,
      mealNameSnapshot: nazev,
      portionValue: 1,
      portionUnit: 'g',
      eventTime: _t0.subtract(Duration(hours: hodinZpet)),
      createdAtLocal: _t0,
      updatedAtLocal: _t0,
      syncStatus: 'synced',
      isDeleted: false,
    );

void main() {
  group('F1-3 pravidlo vyskytyJidlaVcetneNazvu', () {
    test('naskenovaný „Tvaroh" bez id-shody ⇒ výskyty „Tvaroh" se štítkem_2026_10_07',
        () {
      final zaznamy = [
        _r('a', 21, 'Tvaroh', hodinZpet: 30), // 1. sken = položka 21
        _r('b', 22, ' tvaroh ', hodinZpet: 5), // 2. sken = položka 22
        _r('c', 7, 'Pizza', hodinZpet: 2),
      ];
      final v = vyskytyJidlaVcetneNazvu(
        zaznamy,
        localMealId: null, // karta po zápisu z karty potraviny
        serverMealId: null,
        nazevJidla: 'Tvaroh',
      );
      expect(v.map((e) => e.zaznam.localUuid), ['b', 'a'],
          reason: 'od nejnovějšího, velikost písmen / mezery se nepočítají',);
      expect(v.every((e) => e.jenPodleNazvu), isTrue,
          reason: 'shoda jen podle názvu ⇒ štítek',);
      // Dnes: pravidlo U2-3 bez lokální položky nevrátí nic.
      expect(
        vyskytyJidla(zaznamy,
            localMealId: null, serverMealId: null, nazevJidla: 'Tvaroh',),
        isEmpty,
      );
    });

    test('shoda podle id má přednost a je bez štítku_2026_10_07', () {
      final zaznamy = [
        _r('novy', 22, 'Tvaroh', hodinZpet: 1), // jiný sken, novější
        _r('vlastni', 23, 'Tvaroh', hodinZpet: 48), // tahle položka, starší
        _r('stary', 9, 'Tvaroh', hodinZpet: 3),
      ];
      final v = vyskytyJidlaVcetneNazvu(
        zaznamy,
        localMealId: 23,
        serverMealId: null,
        nazevJidla: 'Tvaroh',
      );
      expect(v.map((e) => e.zaznam.localUuid), ['vlastni', 'novy', 'stary'],
          reason: 'nejdřív podle id, pak podle názvu (každá skupina od '
              'nejnovějšího)',);
      expect(v.first.jenPodleNazvu, isFalse, reason: 'podle id ⇒ bez štítku');
      expect(v.skip(1).every((e) => e.jenPodleNazvu), isTrue);
      expect(v.where((e) => e.zaznam.localUuid == 'vlastni').length, 1,
          reason: 'id + název zároveň ⇒ jen jednou, jako id',);
    });

    test('id 0: ⛔ nikdy, ani se stejným názvem_2026_10_07', () {
      expect(
        jeShodaJenPodleNazvu(
          zaznamMealId: 0,
          zaznamNazev: 'Tvaroh',
          nazevJidla: 'Tvaroh',
        ),
        isFalse,
      );
      final v = vyskytyJidlaVcetneNazvu(
        [_r('nula', 0, 'Tvaroh'), _r('nula2', 0, 'Rohlík')],
        localMealId: null,
        serverMealId: null,
        nazevJidla: 'Tvaroh',
      );
      expect(v, isEmpty);
      // ⛔ ani karta s localMealId 0 / serverovým 0
      expect(
        vyskytyJidlaVcetneNazvu(
          [_r('nula', 0, 'Tvaroh')],
          localMealId: 0,
          serverMealId: 0,
          nazevJidla: 'Tvaroh',
        ),
        isEmpty,
      );
    });

    test('rýže × pizza: dál nic cizího (U2-3)_2026_10_07', () {
      // Rýže lokálně 3 / server 7, pizza lokálně 7.
      final v = vyskytyJidlaVcetneNazvu(
        [
          _r('pizza', 7, 'Pizza'),
          _r('ryze', 3, 'Rýže', hodinZpet: 2),
          _r('ryze-stara', 7, 'Rýže', hodinZpet: 3),
        ],
        localMealId: 3,
        serverMealId: 7,
        nazevJidla: 'Rýže',
      );
      expect(v.map((e) => e.zaznam.localUuid), ['ryze', 'ryze-stara']);
      expect(v.any((e) => e.jenPodleNazvu), isFalse,
          reason: 'obě rýže jsou shoda podle id',);
      expect(
        jeShodaJenPodleNazvu(
          zaznamMealId: 7,
          zaznamNazev: 'Pizza',
          nazevJidla: 'Rýže',
        ),
        isFalse,
      );
    });

    test('právě zapsané jídlo se vynechá, prázdný název nic_2026_10_07', () {
      final zaznamy = [
        _r('teď', 30, 'Tvaroh', hodinZpet: 0),
        _r('dřív', 21, 'Tvaroh', hodinZpet: 20),
      ];
      final v = vyskytyJidlaVcetneNazvu(
        zaznamy,
        localMealId: null,
        serverMealId: null,
        nazevJidla: 'Tvaroh',
        vynechatLocalUuid: 'teď',
      );
      expect(v.map((e) => e.zaznam.localUuid), ['dřív']);
      expect(
        vyskytyJidlaVcetneNazvu(
          [_r('x', 5, '  ')],
          localMealId: null,
          serverMealId: null,
          nazevJidla: ' ',
        ),
        isEmpty,
      );
    });
  });

  group('F1-3 karta návrhu dávky — inline historie podle názvu', () {
    TestWidgetsFlutterBinding.ensureInitialized();

    late AppDatabase db;
    late _MockBolusApi api;
    final cs = lookupAppLocalizations(const Locale('cs'));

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
      var i = 0;
      Future<void> zaznam(
        String uuid,
        int mealId,
        String nazev,
        double porce,
      ) async {
        i++;
        await db.mealEventDao.insertEvent(
          MealEventsTableCompanion.insert(
            localUuid: uuid,
            userId: 1,
            mealId: mealId,
            mealNameSnapshot: nazev,
            portionValue: porce,
            portionUnit: 'g',
            eventTime: now.subtract(Duration(hours: i)),
            createdAtLocal: now,
            updatedAtLocal: now,
          ),
        );
      }

      // Tvaroh: tahle položka 23 (porce 33), dva dřívější skeny 21 / 22
      // (porce 11 / 22), tvaroh mimo katalog 0 (porce 77), pizza 7 (99),
      // právě zapsaný tvaroh 30 (porce 55, `ev-ted`).
      await zaznam('ev-ted', 30, 'Tvaroh', 55);
      await zaznam('ev-23', 23, 'Tvaroh', 33);
      await zaznam('ev-22', 22, 'tvaroh', 22);
      await zaznam('ev-21', 21, 'Tvaroh ', 11);
      await zaznam('ev-0', 0, 'Tvaroh', 77);
      await zaznam('ev-pizza', 7, 'Pizza', 99);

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
      String? mealEventLocalUuid,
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
                mealEventLocalUuid: mealEventLocalUuid,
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

    testWidgets(
        'A: ze skeneru (bez lokální položky) ukáže dřívější „Tvarohy" se štítkem_2026_10_07',
        (tester) async {
      final cubit = await pumpCard(
        tester,
        mealId: 0,
        mealName: 'Tvaroh',
        mealEventLocalUuid: 'ev-ted',
      );
      expect(find.byKey(const Key('historie_jidla_nedostupna')), findsNothing,
          reason: '🔴 dnes: jen věta proč, žádná historie',);
      expect(find.textContaining('33.0 g'), findsOneWidget);
      expect(find.textContaining('22.0 g'), findsOneWidget);
      expect(find.textContaining('11.0 g'), findsOneWidget);
      expect(find.byKey(const Key('stitek_podle_nazvu')), findsNWidgets(3),
          reason: 'všechny jen podle názvu (karta nemá id)',);
      expect(find.text(cs.historieJidlaPodleNazvu), findsNWidgets(3));
      expect(
          find.byKey(const Key('historie_jidla_podle_nazvu_vysvetleni')),
          findsOneWidget,);
      expect(find.textContaining('77.0 g'), findsNothing,
          reason: '⛔ meal_id 0 nikdy',);
      expect(find.textContaining('99.0 g'), findsNothing, reason: 'pizza');
      expect(find.textContaining('55.0 g'), findsNothing,
          reason: 'právě zapsané jídlo není dřívější výskyt',);
      expect(find.text('(3×)'), findsOneWidget);
      await cubit.close();
    });

    testWidgets('B: z katalogu — výskyt podle id bez štítku a první_2026_10_07',
        (tester) async {
      final cubit = await pumpCard(
        tester,
        mealId: 0,
        localMealId: 23,
        mealName: 'Tvaroh',
      );
      // 4 výskyty (30, 23, 22, 21), inline ukáže 3: 23 (id) + 30, 22.
      expect(find.text('(4×)'), findsOneWidget);
      expect(find.textContaining('33.0 g'), findsOneWidget);
      final radekId = find.ancestor(
        of: find.textContaining('33.0 g'),
        matching: find.byType(InkWell),
      );
      expect(
        find.descendant(
          of: radekId,
          matching: find.byKey(const Key('stitek_podle_nazvu')),
        ),
        findsNothing,
        reason: 'shoda podle id ⇒ bez štítku',
      );
      final radekNazev = find.ancestor(
        of: find.textContaining('22.0 g'),
        matching: find.byType(InkWell),
      );
      expect(
        find.descendant(
          of: radekNazev,
          matching: find.byKey(const Key('stitek_podle_nazvu')),
        ),
        findsOneWidget,
      );
      expect(find.textContaining('77.0 g'), findsNothing);
      await cubit.close();
    });

    testWidgets('C: bez shody názvem a bez položky dál věta proč (DK11)_2026_10_07',
        (tester) async {
      final cubit = await pumpCard(tester, mealId: 0, mealName: 'Rohlík');
      expect(find.byKey(const Key('historie_jidla_nedostupna')), findsOneWidget);
      expect(find.text(cs.historieJidlaNedostupna), findsOneWidget);
      expect(find.byKey(const Key('stitek_podle_nazvu')), findsNothing);
      expect(find.textContaining('77.0 g'), findsNothing);
      await cubit.close();
    });
  });
}
