// V2a-M3 (audit 2026-09-25) — kalkulačka, karta návrhu, vstupy čísel.
//
// Co hlídá (rozhodnutí majitele v docs/audit-realizace-2026-09-25):
//   • M25 / Q8 C — glukometr ve výpočtu dávky:
//       CGM > 15 min + ruční ≤ 15 min ⇒ výpočet z glukometru + „trend chybí";
//       čerstvé CGM i glukometr, rozdíl ≥ 2 mmol/l nebo glukometr < 3,9
//       ⇒ ukázat obě hodnoty a nechat vybrat (bez výběru ŽÁDNÝ návrh).
//   • FOOD01 / Q2i — čárka i tečka; nesmysl zablokuje tlačítko s hláškou.
//   • MU02 / Q2j — porce ≤ 0,1 se použije přesně (0,1 ≠ 1).
//   • M27 — zavření karty během potvrzování ⇒ nic se nezapíše k jinému jídlu.
//
// ⛔ Vzorec dávky se nemění — testuje se jen, KTERÉ číslo do výpočtu vstoupí.
//
//     cd mobile && flutter test test/presentation/kalkulacka_vstupy_2026_09_25_test.dart
import 'dart:async';

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/meal_event_repository_impl.dart';
import 'package:mobile/data/repositories/meal_repository_impl.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_cubit.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_page.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';

import '../helpers/mock_sync_service.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

/// Platný návrh ze serveru (Q8 model b: oběd 30 g, ICR 10, ISF 2, cíl 6,
/// CGM 9,0 ⇒ 3 + 1,5 = 4,5 U).
BolusSuggestionResponse _navrh() {
  final now = DateTime.now();
  return BolusSuggestionResponse(
    suggestionId: 77,
    suggestedDose: 4.5,
    confidence: 'high',
    midiCount: 5,
    warnings: const <String>[],
    generatedAt: now,
    expiresAt: now.add(const Duration(minutes: 15)),
  );
}

Future<void> _vlozGlykemii(
  AppDatabase db, {
  required String uuid,
  required String zdroj,
  required double hodnota,
  required Duration pred,
}) async {
  final now = DateTime.now();
  await db.glucoseReadingDao.insertReading(
    GlucoseReadingsTableCompanion.insert(
      localUuid: uuid,
      userId: 1,
      value: hodnota,
      timestamp: now.subtract(pred),
      source: zdroj,
      createdAtLocal: now,
      updatedAtLocal: now,
    ),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═══════════════════════════════════════════════════════════════════════
  // FOOD01 / Q2i — sdílený parser čísel
  // ═══════════════════════════════════════════════════════════════════════
  group('FOOD01 parseLocalizedPositive', () {
    test('čárka i tečka', () {
      expect(parseLocalizedPositive('12,5'), 12.5);
      expect(parseLocalizedPositive('12.5'), 12.5);
      expect(parseLocalizedPositive(' 0,5 '), 0.5);
      expect(parseLocalizedPositive(',5'), 0.5);
      expect(parseLocalizedPositive('80'), 80);
    });

    test('prázdné / nula / záporné / nesmysl ⇒ neplatné (null)', () {
      for (final spatne in ['', '   ', '0', '0,0', '-1', '1,2.3', 'abc', '12,']) {
        expect(parseLocalizedPositive(spatne), isNull, reason: '„$spatne"');
        expect(chybaLokalizovanehoCisla(spatne), isNotNull, reason: spatne);
      }
      expect(parseLocalizedPositive(null), isNull);
    });

    test('nepovinné pole: prázdné a 0 g sacharidů jsou OK, nesmysl ne', () {
      expect(chybaLokalizovanehoCisla('', prazdnePovoleno: true), isNull);
      expect(
        chybaLokalizovanehoCisla(
          '0',
          prazdnePovoleno: true,
          nulaPovolena: true,
        ),
        isNull,
      );
      expect(
        chybaLokalizovanehoCisla('1,2.3', prazdnePovoleno: true),
        isNotNull,
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // FOOD01 + MU02 — rychlé přidání: porce → karta s dávkou
  // ═══════════════════════════════════════════════════════════════════════
  group('Rychlé přidání: porce do karty s dávkou', () {
    const pizza = MealEntity(
      id: 1,
      name: 'Pizza',
      defaultPortionUnit: 'porce',
      defaultPortionValue: 1,
      isFavorite: false,
      carbsGrams: 80,
    );
    const rohlik = MealEntity(
      id: 2,
      name: 'Rohlík',
      defaultPortionUnit: 'ks',
      defaultPortionValue: 1,
      isFavorite: false,
      carbsGrams: 50,
    );
    const icr = 10.0;

    test('⭐ Q2i: porce „0,5" pizzy (80 g/porce), ICR 10 ⇒ 4 U (dnes 8 U)', () {
      final v = vstupyKartyDavky(porceText: '0,5', meal: pizza);
      expect(v, isNotNull);
      expect(v!.porce, 0.5);
      expect(v.sacharidyG, closeTo(40, 1e-9));
      expect(v.sacharidyG! / icr, closeTo(4.0, 1e-9));
    });

    test('Q2i: prázdné pole ⇒ neplatné (žádná karta, tlačítko zašedlé)', () {
      expect(vstupyKartyDavky(porceText: '', meal: pizza), isNull);
      expect(vstupyKartyDavky(porceText: '1,2.3', meal: pizza), isNull);
      expect(vstupyKartyDavky(porceText: '0', meal: pizza), isNull);
    });

    test('⭐ Q2j: 0,1 ks × 50 g ⇒ 5 g ⇒ 0,5 U (dnes 1 ks ⇒ 5 U)', () {
      final v = vstupyKartyDavky(porceText: '0,1', meal: rohlik)!;
      expect(v.porce, 0.1); // karta dostane 0,1 ks, ne 1,0
      expect(v.sacharidyG, closeTo(5, 1e-9));
      expect(v.sacharidyG! / icr, closeTo(0.5, 1e-9));
    });

    test(
        '⭐ V2a-OPRAVY (nález 7): jídlo s 0 g sacharidů jde uložit — bez '
        'nabídky dávky (dnes výjimka ⇒ neuloží se ani jídlo)', () {
      const caj = MealEntity(
        id: 3,
        name: 'Čaj',
        defaultPortionUnit: 'porce',
        defaultPortionValue: 1,
        isFavorite: false,
        carbsGrams: 0,
      );
      // Dnes: scaleCarbsGramsForBolus(0) hodí CarbsValidationException
      // („větší než 0") ⇒ _handleSave ukáže chybu a nic neuloží.
      final v = vstupyKartyDavky(porceText: '1', meal: caj);
      expect(v, isNotNull);
      expect(v!.bezSacharidu, isTrue);
      expect(v.porce, 1.0);
      expect(v.sacharidyG, 0);
      // PA-P3a: věta je v ARB (`quickAddMealNoCarbsSaved`), hlídá se cs.
      expect(
        lookupAppLocalizations(const Locale('cs')).quickAddMealNoCarbsSaved,
        contains('0 g'),
      );
      // Běžné jídlo se nemění.
      expect(
        vstupyKartyDavky(porceText: '1', meal: pizza)!.bezSacharidu,
        isFalse,
      );
    });

    test('Q2j: 0,05 ⇒ 2,5 g; 0,1001 ⇒ 5,005 g', () {
      expect(
        vstupyKartyDavky(porceText: '0,05', meal: rohlik)!.sacharidyG,
        closeTo(2.5, 1e-9),
      );
      expect(
        vstupyKartyDavky(porceText: '0.1001', meal: rohlik)!.sacharidyG,
        closeTo(5.005, 1e-9),
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // FOOD01 — karta potraviny z veřejné DB
  // ═══════════════════════════════════════════════════════════════════════
  group('FOOD01 NutritionCard', () {
    const chleb = PublicFood(
      name: 'Chléb',
      carbsPer100g: 60,
      servingSizeG: 100,
    );

    Future<void> pumpKartu(WidgetTester tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: NutritionCard(food: chleb)),
        ),
      );
      await tester.pump();
    }

    testWidgets('⭐ „12,5" g ⇒ 7,5 g sacharidů (dnes zůstane 100 g ⇒ 60 g)',
        (tester) async {
      await pumpKartu(tester);
      await tester.enterText(
        find.byKey(const Key('nutrition_card_portion')),
        '12,5',
      );
      await tester.pump();
      expect(find.textContaining('7,5g sach.'), findsOneWidget);
      expect(find.textContaining('60,0g sach.'), findsNothing);
    });

    testWidgets('⭐ prázdné pole ⇒ zašedlá tlačítka + hláška', (tester) async {
      await pumpKartu(tester);
      await tester.enterText(
        find.byKey(const Key('nutrition_card_portion')),
        '',
      );
      await tester.pump();
      final zapsat = tester.widget<FilledButton>(
        find.byKey(const Key('nutrition_card_record')),
      );
      final katalog = tester.widget<OutlinedButton>(
        find.byKey(const Key('nutrition_card_catalog')),
      );
      expect(zapsat.onPressed, isNull);
      expect(katalog.onPressed, isNull);
      expect(
        find.byKey(const Key('nutrition_card_portion_error')),
        findsOneWidget,
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // M25 / Q8 C — čisté rozhodnutí CGM × glukometr (prahy přesně 2,0 / 3,9)
  // ═══════════════════════════════════════════════════════════════════════
  group('M25 BolusGlykemieRozhodnuti.rozhodni', () {
    final ted = DateTime(2026, 9, 25, 12, 0);
    DateTime pred(int min) => ted.subtract(Duration(minutes: min));

    BolusGlykemieVerdikt r(
      double? cgm,
      int? cgmMin,
      double? glu,
      int? gluMin,
    ) =>
        BolusGlykemieRozhodnuti.rozhodni(
          cgmHodnota: cgm,
          cgmCas: cgmMin == null ? null : pred(cgmMin),
          rucniHodnota: glu,
          rucniCas: gluMin == null ? null : pred(gluMin),
          ted: ted,
        );

    test('(a) Dexcom 20 min + glukometr 2 min ⇒ glukometr', () {
      expect(r(9.0, 20, 7.2, 2), BolusGlykemieVerdikt.glukometr);
    });

    test('(b) Dexcom 9,0 (5 min) + glukometr 3,0 (1 min) ⇒ konflikt', () {
      expect(r(9.0, 5, 3.0, 1), BolusGlykemieVerdikt.konflikt);
    });

    test('(c) rozdíl 1,9 ⇒ bez konfliktu, počítá se z CGM', () {
      expect(r(9.0, 5, 7.1, 1), BolusGlykemieVerdikt.cgm);
    });

    test('hranice: rozdíl přesně 2,0 ⇒ konflikt (i 8,1 vs 6,1 v double)', () {
      expect(r(9.0, 5, 7.0, 1), BolusGlykemieVerdikt.konflikt);
      expect(r(8.1, 5, 6.1, 1), BolusGlykemieVerdikt.konflikt);
      expect(r(6.1, 5, 8.1, 1), BolusGlykemieVerdikt.konflikt);
    });

    test('glukometr < 3,9 ⇒ konflikt i při malém rozdílu; 3,9 už ne', () {
      expect(r(4.5, 5, 3.8, 1), BolusGlykemieVerdikt.konflikt);
      expect(r(4.5, 5, 3.9, 1), BolusGlykemieVerdikt.cgm);
    });

    test('glukometr starší než 15 min se nepoužije', () {
      expect(r(9.0, 5, 3.0, 16), BolusGlykemieVerdikt.cgm);
      expect(r(9.0, 20, 7.2, 16), BolusGlykemieVerdikt.zadna);
      expect(r(null, null, 7.2, 15), BolusGlykemieVerdikt.glukometr);
      expect(r(null, null, null, null), BolusGlykemieVerdikt.zadna);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // M25 / Q8 C + M27 — cubit a karta nad skutečnou (paměťovou) DB
  // ═══════════════════════════════════════════════════════════════════════
  group('M25 + M27 kalkulačka', () {
    late AppDatabase db;
    late MockBolusApi api;
    var volaniSuggest = 0;
    Map<Symbol, dynamic> posledniPozadavek = const {};

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      volaniSuggest = 0;
      posledniPozadavek = const {};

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
        volaniSuggest++;
        posledniPozadavek =
            Map<Symbol, dynamic>.from(invocation.namedArguments);
        return _navrh();
      });

      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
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

    void stubConfirm(Future<void> vysledek) {
      when(() => api.confirmSuggestion(
            suggestionId: any(named: 'suggestionId'),
            actualDose: any(named: 'actualDose'),
            mealEventId: any(named: 'mealEventId'),
            currentCgm: any(named: 'currentCgm'),
            currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
            currentIob: any(named: 'currentIob'),
          ),).thenAnswer((_) => vysledek);
    }

    Future<void> cekejNaConfirm() => untilCalled(() => api.confirmSuggestion(
          suggestionId: any(named: 'suggestionId'),
          actualDose: any(named: 'actualDose'),
          mealEventId: any(named: 'mealEventId'),
          currentCgm: any(named: 'currentCgm'),
          currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
          currentIob: any(named: 'currentIob'),
        ),);

    Future<void> pumpCard(
      WidgetTester tester,
      BolusCalculatorCubit cubit,
    ) async {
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
    }

    // ── M25 (a) ──────────────────────────────────────────────────────────
    test('⭐ Q8 (a): Dexcom 9,0 před 20 min + glukometr 7,2 před 2 min '
        '⇒ výpočet s 7,2, „z glukometru", trend chybí', () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 9.0,
        pred: const Duration(minutes: 20),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 7.2,
        pred: const Duration(minutes: 2),
      );

      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);

      // Dnes: BolusCalcStaleCgm („není aktuální CGM"), suggest se nevolá.
      expect(cubit.state, isA<BolusCalcReady>());
      final s = cubit.state as BolusCalcReady;
      expect(s.zGlukometru, isTrue);
      expect(s.currentCgm, 7.2);
      expect(volaniSuggest, 1);
      expect(posledniPozadavek[#currentCgm], 7.2);
      // Trend z jednoho měření NEJDE poznat ⇒ do výpočtu neutrálně (stejně
      // jako dnes při < 2 bodech), karta řekne „trend chybí".
      expect(posledniPozadavek[#currentTrend], 'stable');
      expect(posledniPozadavek[#currentTrendRate], 0.0);
      expect(posledniPozadavek[#cgmFresh], isTrue);
      await cubit.close();
    });

    testWidgets('⭐ Q8 (a) karta: „Počítáno z glukometru (hh:mm) — trend chybí"',
        (tester) async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 9.0,
        pred: const Duration(minutes: 20),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 7.2,
        pred: const Duration(minutes: 2),
      );
      final cubit = createCubit();
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30),
      );
      await pumpCard(tester, cubit);

      expect(find.byKey(const Key('bolus_z_glukometru')), findsOneWidget);
      expect(find.textContaining('Počítáno z glukometru'), findsOneWidget);
      expect(find.textContaining('trend chybí'), findsWidgets);
      await tester.runAsync(cubit.close);
    });

    // ── M25 (b) ──────────────────────────────────────────────────────────
    test('⭐ Q8 (b): Dexcom 9,0 (5 min) + glukometr 3,0 (1 min), oběd 30 g '
        '⇒ konflikt, žádný návrh (dnes 4,5 U bez varování)', () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 9.0,
        pred: const Duration(minutes: 5),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 3.0,
        pred: const Duration(minutes: 1),
      );

      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);

      expect(cubit.state, isA<BolusCalcGlukometrKonflikt>());
      final k = cubit.state as BolusCalcGlukometrKonflikt;
      expect(k.cgmHodnota, 9.0);
      expect(k.glukometrHodnota, 3.0);
      // ⛔ Bez volby uživatele se server VŮBEC neptá ⇒ žádných 4,5 U.
      expect(volaniSuggest, 0);

      // Uživatel vybere glukometr ⇒ teprve teď výpočet, s hodnotou 3,0
      // (server pak vrátí 0 U a hypo blok — to už je jeho věc).
      await cubit.vybratGlykemii(BolusGlykemieZdroj.glukometr);
      expect(volaniSuggest, 1);
      expect(posledniPozadavek[#currentCgm], 3.0);
      expect(posledniPozadavek[#currentTrend], 'stable');
      expect((cubit.state as BolusCalcReady).zGlukometru, isTrue);
      await cubit.close();
    });

    test('Q8 (b): volba CGM ⇒ výpočet z 9,0 (volba platí jen pro tu dvojici)',
        () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 9.0,
        pred: const Duration(minutes: 5),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 3.0,
        pred: const Duration(minutes: 1),
      );
      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      await cubit.vybratGlykemii(BolusGlykemieZdroj.cgm);
      expect(posledniPozadavek[#currentCgm], 9.0);
      expect((cubit.state as BolusCalcReady).zGlukometru, isFalse);

      // Nové měření glukometrem ⇒ jiná dvojice ⇒ konflikt znovu.
      await _vlozGlykemii(
        db,
        uuid: 'glu-2',
        zdroj: 'manual',
        hodnota: 3.1,
        pred: Duration.zero,
      );
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      expect(cubit.state, isA<BolusCalcGlukometrKonflikt>());
      await cubit.close();
    });

    test(
        '⭐ V2a-OPRAVY (nález 6): nový CGM bod volbu NEZRUŠÍ; návrat rozdílu '
        'pod práh ji zruší ⇒ další konflikt se ptá znovu', () async {
      // Q8 model: glukometr 6,0 (1 min) × Dexcom 9,0 (5 min) ⇒ rozdíl 3,0.
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 9.0,
        pred: const Duration(minutes: 5),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 6.0,
        pred: const Duration(minutes: 1),
      );
      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      expect(cubit.state, isA<BolusCalcGlukometrKonflikt>());
      await cubit.vybratGlykemii(BolusGlykemieZdroj.cgm);
      expect(posledniPozadavek[#currentCgm], 9.0);

      // Libre/Dexcom pošle nový bod (9,2 — rozdíl pořád ≥ 2,0).
      // Dnes: klíč volby obsahuje čas CGM ⇒ volba zahozena ⇒ konflikt znovu.
      await _vlozGlykemii(
        db,
        uuid: 'dex-2',
        zdroj: 'dexcom_share',
        hodnota: 9.2,
        pred: const Duration(minutes: 4),
      );
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      expect(cubit.state, isA<BolusCalcReady>());
      expect((cubit.state as BolusCalcReady).zGlukometru, isFalse);
      expect(posledniPozadavek[#currentCgm], 9.2, reason: 'aktuální CGM');

      // Rozdíl se vrátí pod práh (7,0 vs 6,0) ⇒ bez konfliktu, z CGM.
      await _vlozGlykemii(
        db,
        uuid: 'dex-3',
        zdroj: 'dexcom_share',
        hodnota: 7.0,
        pred: const Duration(minutes: 3),
      );
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      expect(cubit.state, isA<BolusCalcReady>());
      expect(posledniPozadavek[#currentCgm], 7.0);

      // A znovu přes práh (8,5 vs 6,0) ⇒ stará volba už neplatí ⇒ ptát se.
      await _vlozGlykemii(
        db,
        uuid: 'dex-4',
        zdroj: 'dexcom_share',
        hodnota: 8.5,
        pred: const Duration(minutes: 2),
      );
      final predtim = volaniSuggest;
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      expect(cubit.state, isA<BolusCalcGlukometrKonflikt>());
      expect(volaniSuggest, predtim, reason: 'bez volby žádný návrh');
      await cubit.close();
    });

    testWidgets('Q8 (b) karta ukáže OBĚ hodnoty a dvě volby', (tester) async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 9.0,
        pred: const Duration(minutes: 5),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 3.0,
        pred: const Duration(minutes: 1),
      );
      final cubit = createCubit();
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30),
      );
      await pumpCard(tester, cubit);

      expect(find.byKey(const Key('bolus_glukometr_konflikt')), findsOneWidget);
      expect(find.textContaining('CGM: 9.0'), findsOneWidget);
      expect(find.textContaining('Glukometr: 3.0'), findsOneWidget);
      expect(find.byKey(const Key('bolus_konflikt_glukometr')), findsOneWidget);
      expect(find.byKey(const Key('bolus_konflikt_cgm')), findsOneWidget);
      // Žádná dávka na kartě.
      expect(find.textContaining('Doporučená dávka'), findsNothing);
      await tester.runAsync(cubit.close);
    });

    // ── M25 (c) ──────────────────────────────────────────────────────────
    test('Q8 (c): rozdíl 1,9 ⇒ bez konfliktu, výpočet z CGM 9,0', () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 9.0,
        pred: const Duration(minutes: 5),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 7.1,
        pred: const Duration(minutes: 1),
      );
      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      final s = cubit.state as BolusCalcReady;
      expect(s.zGlukometru, isFalse);
      expect(s.currentCgm, 9.0);
      expect(posledniPozadavek[#currentCgm], 9.0);
      await cubit.close();
    });

    // ── M27 ──────────────────────────────────────────────────────────────
    test('⭐ M27: karta zavřená během potvrzování ⇒ nic se nezapíše', () async {
      await _vlozGlykemii(
        db,
        uuid: 'cgm-1',
        zdroj: 'dexcom_share',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
      final potvrzeni = Completer<void>();
      stubConfirm(potvrzeni.future);

      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      expect(cubit.state, isA<BolusCalcReady>());

      var kartaOtevrena = true;
      final vysledek = MealInsightCard.potvrditNavrh(
        cubit,
        kartaPlati: () => kartaOtevrena,
      );
      await cekejNaConfirm();
      // Během potvrzování je karta „zamčená".
      expect((cubit.state as BolusCalcReady).potvrzuji, isTrue);

      // Uživatel kartu stáhne dolů ⇒ route pryč, BlocProvider zavře cubit.
      kartaOtevrena = false;
      await cubit.close();
      potvrzeni.complete();

      // Dnes: `onConfirm` se zavolá a pending id se zapíše i po zavření.
      expect(await vysledek, isNull);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('pending_bolus_suggestion_id'), isNull);
      expect(prefs.getInt('pending_bolus_suggestion_ts'), isNull);
    });

    test('M27 kontrola: karta otevřená ⇒ potvrzení se zapíše', () async {
      await _vlozGlykemii(
        db,
        uuid: 'cgm-1',
        zdroj: 'dexcom_share',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
      stubConfirm(Future<void>.value());
      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);

      final accepted = await MealInsightCard.potvrditNavrh(
        cubit,
        kartaPlati: () => true,
      );
      expect(accepted, isNotNull);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('pending_bolus_suggestion_id'), 77);
      await cubit.close();
    });

    test(
        'V2a-OPRAVY (nález 12): selže zápis SharedPreferences po potvrzení '
        '⇒ výsledek přesto vrátí (karta nezůstane zamčená)', () async {
      await _vlozGlykemii(
        db,
        uuid: 'cgm-1',
        zdroj: 'dexcom_share',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
      stubConfirm(Future<void>.value());
      final cubit = createCubit();
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);

      // Dnes: výjimka z prefs vyletí z tlačítka ⇒ `potvrzuji` zůstane true,
      // Zrušit / Přijmout / zpět jsou zablokované a nic se nestane.
      final accepted = await MealInsightCard.potvrditNavrh(
        cubit,
        kartaPlati: () => true,
        nactiPrefs: () async => throw Exception('prefs nedostupné'),
      );
      expect(accepted, isNotNull);
      expect(accepted!.suggestionId, 77);
      await cubit.close();
    });

    testWidgets('M27: během potvrzování nejde Zrušit ani zavřít kartu',
        (tester) async {
      await _vlozGlykemii(
        db,
        uuid: 'cgm-1',
        zdroj: 'dexcom_share',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
      final potvrzeni = Completer<void>();
      stubConfirm(potvrzeni.future);
      final cubit = createCubit();
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30),
      );
      await tester.runAsync(() async {
        unawaited(cubit.confirmDose());
        await cekejNaConfirm();
      });
      await pumpCard(tester, cubit);

      final zrusit = tester.widget<OutlinedButton>(
        find.byKey(const Key('bolus_ready_zrusit')),
      );
      final prijmout = tester.widget<FilledButton>(
        find.byKey(const Key('bolus_ready_prijmout')),
      );
      expect(zrusit.onPressed, isNull);
      expect(prijmout.onPressed, isNull);
      expect(
        find.byWidgetPredicate((w) => w is PopScope && !w.canPop),
        findsOneWidget,
      );

      await tester.runAsync(() async {
        potvrzeni.complete();
        await cubit.close();
      });
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // M27 — rychlé přidání ukládá SNÍMEK jídla z otevření karty
  // ═══════════════════════════════════════════════════════════════════════
  group('M27 QuickAddCubit.save se snímkem', () {
    late AppDatabase db;
    late MealRepositoryImpl mealRepo;
    late MealEventRepositoryImpl mealEventRepo;

    setUp(() async {
      db = AppDatabase.forTesting(NativeDatabase.memory());
      mealRepo = MealRepositoryImpl(db: db);
      mealEventRepo = MealEventRepositoryImpl(db: db);
      await mealRepo.seedIfEmpty();
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<SyncService>(createMockSyncService());
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    test('⭐ karta otevřená u jídla A, mezitím vybrané B ⇒ uloží se A',
        () async {
      final cubit = QuickAddCubit(
        mealRepo: mealRepo,
        mealEventRepo: mealEventRepo,
        userId: 1,
      );
      await Future<void>.delayed(const Duration(milliseconds: 100));
      expect(cubit.state.meals.length, greaterThanOrEqualTo(2));
      final jidloA = cubit.state.meals[0];
      final jidloB = cubit.state.meals[1];

      cubit.selectMeal(jidloA);
      cubit.updateEventTime(DateTime(2026, 9, 25, 12, 0));
      final snimek = QuickAddSnimek.zeStavu(cubit.state, portionValue: 0.5)!;

      // Uživatel mezitím rozepsal jiné jídlo s jinou porcí.
      cubit.selectMeal(jidloB);
      cubit.updatePortionValue(3);

      await cubit.save(snimek: snimek);

      final events = await db.mealEventDao.getRecent(limit: 10);
      expect(events, hasLength(1));
      expect(events.first.mealNameSnapshot, jidloA.name);
      expect(events.first.portionValue, 0.5);
      // Rozepsané jídlo B zůstalo ve formuláři.
      expect(cubit.state.selectedMeal?.id, jidloB.id);
      await cubit.close();
    });
  });
}
