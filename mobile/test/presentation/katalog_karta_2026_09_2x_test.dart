// V2b-M2 (audit 2026-09-25) — databáze potravin (sken), USDA upozornění,
// úspěšnost v katalogu, předvýběr záložky na kartě návrhu.
//
// Rozhodnutí majitele:
//  * Q10 A / FOOD06 — se signálem se telefon VŽDY zeptá serveru (a přepíše
//    cache), bez signálu použije uloženou hodnotu s „uloženo dne …";
//    slitý záznam (`needs_refresh`, C17) se z hledání nepřebírá.
//  * D005 / NUT01 — USDA ⇒ výrazné upozornění na kartě potraviny I u návrhu
//    dávky; číslo beze změny, vláknina se neodečítá, nic se nepotvrzuje.
//  * MU03 — úspěšnost = `success_rate` (úspěšné / vyhodnocené); `null` ⇒
//    „nevyhodnoceno", ⛔ ne 0 %.
//  * K5-3 / C02 — předvybraná záložka podle `primary_source`; „Z historie"
//    s `informativni: true` zůstává vidět a jde zvolit.
//  * V2a-4 (O44 / M27) — list karty s dávkou nejde stáhnout dolů.
//
// ⛔ Vzorec dávky se nemění — testuje se jen výběr dat a zobrazení.
//
//     cd mobile && flutter test test/presentation/katalog_karta_2026_09_2x_test.dart
//
// V2b-Z2 (koordinace): `PublicFood` čte příznaky V2b-B (`carbs_include_fiber`,
// `carbs_note`, `needs_refresh`), karta návrhu dostane příznak z výsledku
// karty potraviny (skupina „V2b-Z2" na konci).
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food/barcode_scanner_page.dart';
import 'package:mobile/presentation/pages/food/food_search_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

const String _kod = '8590000000001';

PublicFood _jogurt({
  required double sacharidy,
  String? kod = _kod,
  String zdroj = 'off',
}) =>
    PublicFood(
      id: 1,
      barcode: kod,
      name: 'Jogurt bílý',
      carbsPer100g: sacharidy,
      source: zdroj,
    );

Map<String, dynamic> _navrh({
  required double davka,
  String? primary,
  Map<String, dynamic>? midi,
  Map<String, dynamic>? icr,
}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 7,
    'suggested_dose': davka,
    'confidence': 'medium',
    'midi_count': (midi?['count'] as int?) ?? 0,
    'warnings': <String>[],
    if (primary != null) 'primary_source': primary,
    if (midi != null) 'midi_suggestion': midi,
    if (icr != null) 'icr_suggestion': icr,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
  };
}

/// Text uvnitř záložky (GestureDetector s klíčem) — vybraná má w700.
FontWeight? _vahaZalozky(WidgetTester tester, String klic) {
  final text = tester.widget<Text>(
    find
        .descendant(of: find.byKey(Key(klic)), matching: find.byType(Text))
        .first,
  );
  return text.style?.fontWeight;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ─── FOOD06 / Q10 A ────────────────────────────────────────────────────
  group('FOOD06 / Q10 A — sken: server vždy, když je signál', () {
    late AppDatabase db;
    final ulozeno = DateTime(2026, 9, 1, 12);

    setUp(() async {
      db = AppDatabase.forTesting(NativeDatabase.memory());
      // V telefonu je stará (slitá) hodnota 30 g / 100 g.
      await db.foodCacheDao.upsert(
        potravinaDoCache(_jogurt(sacharidy: 30), ted: ulozeno),
      );
    });

    tearDown(() async {
      await db.close();
    });

    Future<PotravinaPodleKodu> najdi({
      required bool online,
      required Future<PublicFood?> Function(String kod) server,
    }) =>
        najdiPotravinuPodleKodu(
          barcode: _kod,
          online: online,
          zeServeru: server,
          zTelefonu: db.foodCacheDao.getByBarcode,
          ulozDoTelefonu: (f) => db.foodCacheDao.upsert(potravinaDoCache(f)),
        );

    test(
        '⭐ cache 30 g, server 60 g ⇒ online vezme 60 a přepíše cache '
        '(100 g při ICR 10: 6 U, ne 3 U)', () async {
      var volani = 0;
      final v = await najdi(
        online: true,
        server: (_) async {
          volani++;
          return _jogurt(sacharidy: 60);
        },
      );

      // Dnes: nález v cache ⇒ server se vůbec nezavolá a vrátí se 30.
      expect(volani, 1, reason: 'se signálem se telefon VŽDY ptá serveru');
      expect(v.food?.carbsPer100g, 60);
      expect(v.ulozenoDne, isNull, reason: 'čerstvá odpověď serveru');
      // Jen aritmetika modelové situace (dávku počítá server): 60 g / 10.
      expect((v.food?.carbsForPortion(100) ?? 0) / 10, closeTo(6.0, 1e-9));

      final radek = await db.foodCacheDao.getByBarcode(_kod);
      expect(radek?.carbsPer100g, 60, reason: 'cache se přepsala');
      expect(radek?.cachedAt.isAfter(ulozeno), isTrue,
          reason: '„uloženo dne" = poslední odpověď serveru',);
    });

    test('⭐ offline ⇒ uložená hodnota 30 g s datem uložení, server se nevolá',
        () async {
      var volani = 0;
      final v = await najdi(
        online: false,
        server: (_) async {
          volani++;
          return _jogurt(sacharidy: 60);
        },
      );

      expect(volani, 0);
      expect(v.food?.carbsPer100g, 30);
      expect(v.ulozenoDne, ulozeno);
      expect(v.offline, isTrue);
      expect(
        NutritionCard.textUlozeno(
          ulozeno,
          lookupAppLocalizations(const Locale('cs')),
        ),
        contains('1. 9. 2026'),
      );
    });

    test('online, ale síť selže ⇒ jako offline (uložená hodnota s datem)',
        () async {
      final v = await najdi(
        online: true,
        server: (_) async => throw DioException(
          requestOptions: RequestOptions(path: '/api/v1/foods/barcode/$_kod'),
          type: DioExceptionType.connectionError,
        ),
      );

      expect(v.food?.carbsPer100g, 30);
      expect(v.ulozenoDne, ulozeno);
      expect(v.offline, isTrue);
    });

    test('online, server výrobek nezná (404) ⇒ hodnota z telefonu s datem '
        'a vysvětlením', () async {
      final v = await najdi(online: true, server: (_) async => null);

      expect(v.food?.carbsPer100g, 30);
      expect(v.ulozenoDne, ulozeno);
      expect(v.serverNenasel, isTrue);
      expect(v.offline, isFalse);
      expect(
        NutritionCard.textUlozeno(
          ulozeno,
          lookupAppLocalizations(const Locale('cs')),
          serverNenasel: true,
        ),
        contains('Server výrobek teď nenašel'),
      );
    });

    test('online, server 404 a v telefonu nic ⇒ nenalezeno', () async {
      final v = await najdiPotravinuPodleKodu(
        barcode: '0000000000000',
        online: true,
        zeServeru: (_) async => null,
        zTelefonu: db.foodCacheDao.getByBarcode,
        ulozDoTelefonu: (f) => db.foodCacheDao.upsert(potravinaDoCache(f)),
      );
      expect(v.food, isNull);
      expect(v.serverNenasel, isFalse);
    });
  });

  group('FOOD06 / C17 — hledání: dedup a cache', () {
    test(
        '⭐ jogurt A (5 g) v telefonu a jogurt B (14 g) ze serveru se stejným '
        'jménem ⇒ oba zůstanou', () {
      final a = _jogurt(sacharidy: 5, kod: '111');
      final b = _jogurt(sacharidy: 14, kod: '222');
      final vysledek = slucVysledkyHledani(
        [PolozkaHledani(a, ulozenoDne: DateTime(2026, 9, 1))],
        [b],
      );

      // Dnes: dedup podle `name.toLowerCase()` ⇒ B zmizí.
      expect(vysledek.map((p) => p.food.carbsPer100g), [5, 14]);
    });

    test('⭐ stejný kód v telefonu (30 g) i ze serveru (60 g) ⇒ platí server',
        () {
      final vysledek = slucVysledkyHledani(
        [PolozkaHledani(_jogurt(sacharidy: 30), ulozenoDne: DateTime(2026))],
        [_jogurt(sacharidy: 60)],
      );

      expect(vysledek, hasLength(1));
      expect(vysledek.single.food.carbsPer100g, 60);
      expect(vysledek.single.ulozenoDne, isNull);
    });

    test('bez kódu: stejné jméno a zdroj se sloučí, jiný zdroj ne', () {
      final usda = _jogurt(sacharidy: 4.7, kod: null, zdroj: 'usda');
      final seed = _jogurt(sacharidy: 4.0, kod: null, zdroj: 'manual');
      expect(klicPotraviny(usda), isNot(klicPotraviny(seed)));

      final vysledek = slucVysledkyHledani(
        [PolozkaHledani(usda, ulozenoDne: DateTime(2026))],
        [usda, seed],
      );
      expect(vysledek, hasLength(2));
    });

    test('⭐ C17: výsledek hledání s kódem se do cache neukládá '
        '(může být slitý — `needs_refresh`)', () {
      // Dnes se do cache ukládá každý výsledek hledání.
      expect(smiDoCacheZHledani(_jogurt(sacharidy: 30)), isFalse);
      expect(
        smiDoCacheZHledani(_jogurt(sacharidy: 4.7, kod: null, zdroj: 'usda')),
        isTrue,
      );
    });
  });

  // ─── NUT01 / D005 ──────────────────────────────────────────────────────
  group('NUT01 / D005 — karta potraviny', () {
    Future<void> pumpKarta(WidgetTester tester, PublicFood food) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: NutritionCard(food: food)),
        ),
      );
      await tester.pump();
    }

    testWidgets('⭐ USDA ⇒ žluté upozornění, číslo sacharidů beze změny',
        (tester) async {
      await pumpKarta(
        tester,
        const PublicFood(
          name: 'Apple, raw',
          carbsPer100g: 13.8,
          fiberPer100g: 2.4,
          servingSizeG: 100,
          source: 'usda',
          confidence: 'A',
        ),
      );

      // Dnes: karta žádné upozornění nemá.
      expect(
        find.byKey(const Key('nutrition_card_usda_vlaknina')),
        findsOneWidget,
      );
      expect(find.text(kUsdaVlakninaText), findsOneWidget);
      // Vláknina se NEodečítá: 13,8 g, ne 11,4 g.
      expect(find.text('13,8 g'), findsOneWidget);
    });

    testWidgets('OFF ⇒ bez upozornění (null = nevíme, ne „bez vlákniny")',
        (tester) async {
      await pumpKarta(tester, _jogurt(sacharidy: 5));
      expect(
        find.byKey(const Key('nutrition_card_usda_vlaknina')),
        findsNothing,
      );
    });

    test('příznak „včetně vlákniny" rozhoduje zdroj (kontrakt V2b-B)', () {
      expect(
        sacharidyVcetneVlakniny(_jogurt(sacharidy: 5, zdroj: 'usda')),
        isTrue,
      );
      expect(sacharidyVcetneVlakniny(_jogurt(sacharidy: 5)), isFalse);
    });

    testWidgets('⭐ FOOD06: hodnota z telefonu ⇒ na kartě „uloženo dne …"',
        (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: NutritionCard(
              food: _jogurt(sacharidy: 30),
              ulozenoDne: DateTime(2026, 9, 1, 12),
            ),
          ),
        ),
      );
      await tester.pump();

      expect(
        find.byKey(const Key('nutrition_card_ulozeno_dne')),
        findsOneWidget,
      );
      expect(find.textContaining('1. 9. 2026'), findsOneWidget);
    });
  });

  // ─── Karta návrhu dávky (NUT01, C02) ───────────────────────────────────
  group('karta návrhu dávky — NUT01 + C02 / K5-3', () {
    late AppDatabase db;
    late MockBolusApi api;
    late BolusSuggestionResponse odpoved;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      UsdaVlakninaRegistr.vymazat();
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

      // Čerstvé CGM na cíli — bez něj kalkulačka návrh nedá.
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
      UsdaVlakninaRegistr.vymazat();
      await GetIt.instance.reset();
      await db.close();
    });

    Future<BolusCalculatorCubit> pumpCard(
      WidgetTester tester, {
      String? mealEventLocalUuid,
      bool vcetneVlakniny = false,
    }) async {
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
                mealEventLocalUuid: mealEventLocalUuid,
                sacharidyVcetneVlakniny: vcetneVlakniny,
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      return cubit;
    }

    testWidgets(
        '⭐ NUT01: jídlo zapsané z USDA potraviny ⇒ upozornění i u návrhu, '
        'dávka beze změny', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _navrh(davka: 4.5, primary: 'icr', icr: <String, dynamic>{'dose': 4.5}),
      );
      // Přesně to, co udělá `NutritionCard._recordMeal` u USDA potraviny.
      UsdaVlakninaRegistr.oznacit('jidlo-usda');
      final cubit = await pumpCard(tester, mealEventLocalUuid: 'jidlo-usda');

      expect(cubit.state, isA<BolusCalcReady>());
      // Dnes: karta návrhu o USDA nic neví.
      expect(find.byKey(const Key('bolus_usda_vlaknina')), findsOneWidget);
      expect(find.text(kUsdaVlakninaText), findsOneWidget);
      expect(find.text('4.5 U'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('NUT01: příznak předaný parametrem funguje taky',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _navrh(davka: 4.5, primary: 'icr', icr: <String, dynamic>{'dose': 4.5}),
      );
      final cubit = await pumpCard(tester, vcetneVlakniny: true);

      expect(find.byKey(const Key('bolus_usda_vlaknina')), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('NUT01 kontrola: jiné jídlo ⇒ bez upozornění', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _navrh(davka: 4.5, primary: 'icr', icr: <String, dynamic>{'dose': 4.5}),
      );
      UsdaVlakninaRegistr.oznacit('jine-jidlo');
      final cubit = await pumpCard(tester, mealEventLocalUuid: 'jidlo-off');

      expect(find.byKey(const Key('bolus_usda_vlaknina')), findsNothing);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ C02: primary=icr + historie informativní (2 podání) ⇒ obě záložky, '
        'předvybraná „Z gramů", popisek, historie jde zvolit', (tester) async {
      // Modelová situace K5-3: burrito 60 g, ICR 10 ⇒ 6 U; historie 9 U.
      odpoved = BolusSuggestionResponse.fromJson(
        _navrh(
          davka: 6.0,
          primary: 'icr',
          icr: <String, dynamic>{'dose': 6.0},
          midi: <String, dynamic>{
            'dose': 9.0,
            'confidence': 'low',
            'count': 2,
            'informativni': true,
            'min_podani': 3,
          },
        ),
      );
      final cubit = await pumpCard(tester);

      expect(find.byKey(const Key('bolus_zalozka_historie')), findsOneWidget);
      expect(find.byKey(const Key('bolus_zalozka_gramy')), findsOneWidget);
      expect(_vahaZalozky(tester, 'bolus_zalozka_gramy'), FontWeight.w700);
      expect(_vahaZalozky(tester, 'bolus_zalozka_historie'), FontWeight.w500);
      expect(find.text('6.0 U'), findsOneWidget);
      // Dnes: popisek neexistuje.
      expect(
        find.byKey(const Key('bolus_historie_informativni')),
        findsOneWidget,
      );
      expect(
        find.textContaining('jen 2 podání — zatím informativně'),
        findsOneWidget,
      );

      // Informativní historie jde zvolit.
      await tester.ensureVisible(find.byKey(const Key('bolus_zalozka_historie')));
      await tester.tap(find.byKey(const Key('bolus_zalozka_historie')));
      await tester.pump();
      expect(find.text('9.0 U'), findsOneWidget);
      expect(_vahaZalozky(tester, 'bolus_zalozka_historie'), FontWeight.w700);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ C02: shoda čísel obou záložek (6 U) a primary=icr ⇒ předvybraná '
        '„Z gramů"', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _navrh(
          davka: 6.0,
          primary: 'icr',
          icr: <String, dynamic>{'dose': 6.0},
          midi: <String, dynamic>{
            'dose': 6.0,
            'count': 1,
            'informativni': true,
            'min_podani': 3,
          },
        ),
      );
      final cubit = await pumpCard(tester);

      // Dnes: při shodě vyhraje historie (`<` v porovnání vzdáleností).
      expect(_vahaZalozky(tester, 'bolus_zalozka_gramy'), FontWeight.w700);
      expect(_vahaZalozky(tester, 'bolus_zalozka_historie'), FontWeight.w500);
      await tester.runAsync(cubit.close);
    });

    testWidgets('C02: 3 podání, primary=midi ⇒ předvybraná „Z historie", '
        'bez popisku „informativně"', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _navrh(
          davka: 9.0,
          primary: 'midi',
          icr: <String, dynamic>{'dose': 6.0},
          midi: <String, dynamic>{
            'dose': 9.0,
            'count': 3,
            'informativni': false,
            'min_podani': 3,
          },
        ),
      );
      final cubit = await pumpCard(tester);

      expect(_vahaZalozky(tester, 'bolus_zalozka_historie'), FontWeight.w700);
      expect(find.text('9.0 U'), findsOneWidget);
      expect(
        find.byKey(const Key('bolus_historie_informativni')),
        findsNothing,
      );
      await tester.runAsync(cubit.close);
    });
  });

  group('C02 / K5-3 — výběr aktivní záložky (čistá funkce)', () {
    String? vyber({
      String? primary,
      String? zvoleno,
      double edited = 6.0,
      double? midi = 6.0,
      double? icr = 6.0,
    }) =>
        MealInsightCard.aktivniZalozka(
          maHistorii: midi != null,
          maGramy: icr != null,
          primarySource: primary,
          zvoleno: zvoleno,
          editedDose: edited,
          midiDose: midi,
          icrDose: icr,
        );

    test('⭐ shoda čísel + primary icr ⇒ icr', () {
      expect(vyber(primary: 'icr'), 'icr');
    });
    test('primary midi ⇒ midi', () {
      expect(vyber(primary: 'midi', edited: 9, midi: 9), 'midi');
    });
    test('ťuknutí uživatele má přednost před primary', () {
      expect(vyber(primary: 'icr', zvoleno: 'midi'), 'midi');
    });
    test('jediná záložka vyhraje vždy', () {
      expect(vyber(primary: 'midi', midi: null), 'icr');
      expect(vyber(primary: 'icr', icr: null), 'midi');
      expect(vyber(midi: null, icr: null), isNull);
    });
    test('starší server bez primary_source ⇒ podle čísla dávky jako dřív', () {
      expect(vyber(edited: 6, midi: 9, icr: 6), 'icr');
      expect(vyber(edited: 9, midi: 9, icr: 6), 'midi');
    });
  });

  // ─── V2a-4 / M27 ───────────────────────────────────────────────────────
  testWidgets('⭐ V2a-4: list karty návrhu nejde stáhnout dolů, klepnutí mimo '
      'ho dál zavře', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (context) => Center(
              child: ElevatedButton(
                onPressed: () => MealInsightCard.otevritList<void>(
                  context,
                  (_) => const SizedBox(
                    height: 300,
                    child: Center(child: Text('obsah karty')),
                  ),
                ),
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('otevřít'));
    await tester.pumpAndSettle();
    expect(find.text('obsah karty'), findsOneWidget);

    // Dnes (`enableDrag` výchozí true) by list tažením zmizel — i během
    // potvrzování dávky, protože tažení `PopScope` obchází.
    await tester.fling(find.text('obsah karty'), const Offset(0, 500), 3000);
    await tester.pumpAndSettle();
    expect(find.text('obsah karty'), findsOneWidget);

    // Klepnutí mimo (bariéra) kartu zavře dál — respektuje `PopScope`.
    await tester.tapAt(const Offset(20, 20));
    await tester.pumpAndSettle();
    expect(find.text('obsah karty'), findsNothing);
  });

  // ─── MU03 ──────────────────────────────────────────────────────────────
  group('MU03 — úspěšnost v katalogu', () {
    test('⭐ 5 vyhodnocených úspěšných + 3 nevyhodnocené ⇒ 100 %, ne 63 %',
        () {
      final polozka = <String, dynamic>{
        'meal_id': 11,
        'occurrence_count': 8,
        'successful_count': 5,
        'evaluated_count': 5,
        'success_rate': 1.0,
      };
      final uspesnost = uspesnostZeStatistik(polozka);
      expect(uspesnost, 1.0);

      final text = textOdznakuStatistiky(
        stitek: 'Spolehlivé',
        vyskyty: 8,
        prumerPrvniDavky: 3.0,
        uspesnost: uspesnost,
        vyhodnoceno: 5,
        l10n: lookupAppLocalizations(const Locale('cs')),
      );
      // Dnes: 5 / 8 = 63 %.
      expect(text, contains('100 %'));
      expect(text, isNot(contains('63')));
    });

    test('⭐ nic vyhodnoceno (`success_rate: null`) ⇒ „nevyhodnoceno", ne 0 %',
        () {
      final polozka = <String, dynamic>{
        'occurrence_count': 3,
        'successful_count': 0,
        'evaluated_count': 0,
        'success_rate': null,
      };
      final uspesnost = uspesnostZeStatistik(polozka);
      expect(uspesnost, isNull);

      final text = textOdznakuStatistiky(
        stitek: 'Nové jídlo',
        vyskyty: 3,
        prumerPrvniDavky: null,
        uspesnost: uspesnost,
        vyhodnoceno: 0,
        l10n: lookupAppLocalizations(const Locale('cs')),
      );
      expect(text, contains('nevyhodnoceno'));
      expect(text, isNot(contains('0 %')));
    });

    test('starší server bez `success_rate` ⇒ nevíme (ne dopočet z výskytů)',
        () {
      expect(
        uspesnostZeStatistik(<String, dynamic>{
          'occurrence_count': 8,
          'successful_count': 5,
        }),
        isNull,
      );
      expect(uspesnostZeStatistik(<String, dynamic>{'success_rate': 1.7}),
          isNull,);
    });

    test('⭐ odznak už netvrdí „MIDI" (je to průměr první dávky)', () {
      final text = textOdznakuStatistiky(
        stitek: 'Spolehlivé',
        vyskyty: 5,
        prumerPrvniDavky: 3.2,
        uspesnost: 0.8,
        vyhodnoceno: 5,
        l10n: lookupAppLocalizations(const Locale('cs')),
      );
      // Dnes: „MIDI: 3.2 | Úsp: …".
      expect(text, isNot(contains('MIDI')));
      expect(text, contains('3,2 U')); // N10 dotažení 31. 10.: čárka (cs)
      expect(text, contains('80 %'));
    });
  });

  // ─── V2b-Z2: příznaky katalogu z kontraktu V2b-B ───────────────────────
  group('V2b-Z2 — PublicFood nese carbs_include_fiber / carbs_note / '
      'needs_refresh', () {
    test('⭐ fromJson čte příznaky V2b-B (USDA: včetně vlákniny + text)', () {
      final f = PublicFood.fromJson(<String, dynamic>{
        'name': 'Apple, raw',
        'carbs_per_100g': 13.8,
        'source': 'usda',
        'carbs_include_fiber': true,
        'carbs_note': 'Sacharidy včetně vlákniny (USDA) — ověř na etiketě.',
        'needs_refresh': false,
      });
      // Dnes: `PublicFood` pole nemá — příznaky se zahodí.
      expect(f.carbsIncludeFiber, isTrue);
      expect(f.carbsNote, contains('včetně vlákniny'));
      expect(f.needsRefresh, isFalse);
      expect(f.carbsPer100g, 13.8, reason: 'číslo beze změny');
    });

    test('⭐ fromJson: slitý řádek z hledání (`needs_refresh: true`)', () {
      final f = PublicFood.fromJson(<String, dynamic>{
        'name': 'Jogurt bílý',
        'barcode': _kod,
        'carbs_per_100g': 14.0,
        'source': 'off',
        'carbs_include_fiber': null,
        'needs_refresh': true,
      });
      expect(f.needsRefresh, isTrue);
      expect(f.carbsIncludeFiber, isNull, reason: 'null = nevíme (DK11)');
    });

    test('starší server bez příznaků / poškozené typy ⇒ nevíme, bez pádu', () {
      final stary = PublicFood.fromJson(<String, dynamic>{'name': 'Rohlík'});
      expect(stary.carbsIncludeFiber, isNull);
      expect(stary.carbsNote, isNull);
      expect(stary.needsRefresh, isFalse);

      final poskozeny = PublicFood.fromJson(<String, dynamic>{
        'name': 'Rohlík',
        'carbs_include_fiber': 'ano',
        'carbs_note': 42,
        'needs_refresh': 'true',
      });
      expect(poskozeny.carbsIncludeFiber, isNull);
      expect(poskozeny.carbsNote, isNull);
      expect(poskozeny.needsRefresh, isFalse);
    });

    test(
        '⭐ „včetně vlákniny" rozhoduje příznak ze serveru; bez příznaku '
        'záloha `source == usda`', () {
      // Dnes rozhoduje jen zdroj ⇒ příznak u ne-USDA položky se ignoruje.
      expect(
        sacharidyVcetneVlakniny(
          const PublicFood(name: 'X', source: 'off', carbsIncludeFiber: true),
        ),
        isTrue,
      );
      // ⭐ Záloha pro `null` (lokální cache nemá sloupec): zdroj USDA.
      expect(
        sacharidyVcetneVlakniny(const PublicFood(name: 'X', source: 'usda')),
        isTrue,
      );
      expect(
        sacharidyVcetneVlakniny(const PublicFood(name: 'X')),
        isFalse,
        reason: 'OFF bez příznaku = nevíme, upozornění se neukáže',
      );
    });

    testWidgets('⭐ karta potraviny ukáže text upozornění ze serveru '
        '(`carbs_note`), číslo beze změny', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: NutritionCard(
              food: PublicFood(
                name: 'Oats',
                carbsPer100g: 66.3,
                servingSizeG: 100,
                source: 'usda',
                carbsIncludeFiber: true,
                carbsNote: 'Text ze serveru: sacharidy včetně vlákniny.',
              ),
            ),
          ),
        ),
      );
      await tester.pump();

      expect(
        find.byKey(const Key('nutrition_card_usda_vlaknina')),
        findsOneWidget,
      );
      // Dnes: box ukazuje vždy jen `kUsdaVlakninaText`.
      expect(
        find.text('Text ze serveru: sacharidy včetně vlákniny.'),
        findsOneWidget,
      );
      expect(find.text('66,3 g'), findsOneWidget);
    });

    testWidgets('bez `carbs_note` ⇒ výchozí text upozornění', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(home: Scaffold(body: UsdaVlakninaBox())),
      );
      expect(find.text(kUsdaVlakninaText), findsOneWidget);
    });

    test('⭐ C17: `needs_refresh` z hledání se do cache nepřebírá nikdy', () {
      // Bez kódu by se dnes uložila (pravidlo znalo jen čárový kód).
      expect(
        smiDoCacheZHledani(
          const PublicFood(name: 'Tvaroh', source: 'off', needsRefresh: true),
        ),
        isFalse,
      );
      expect(
        smiDoCacheZHledani(const PublicFood(name: 'Tvaroh', source: 'usda')),
        isTrue,
      );
    });

    test(
        '⭐ C17 pojistka: sken vrátí `needs_refresh: true` ⇒ do cache se '
        'nezapíše, platí hodnota z telefonu s vysvětlením', () async {
      final db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      final ulozeno = DateTime(2026, 9, 1, 12);
      await db.foodCacheDao.upsert(
        potravinaDoCache(_jogurt(sacharidy: 5), ted: ulozeno),
      );

      final v = await najdiPotravinuPodleKodu(
        barcode: _kod,
        online: true,
        zeServeru: (_) async => const PublicFood(
          name: 'Jogurt bílý',
          barcode: _kod,
          carbsPer100g: 14,
          needsRefresh: true,
        ),
        zTelefonu: db.foodCacheDao.getByBarcode,
        ulozDoTelefonu: (f) => db.foodCacheDao.upsert(potravinaDoCache(f)),
      );

      // Dnes: slitých 14 g by se převzalo a přepsalo cache.
      expect(v.food?.carbsPer100g, 5);
      expect(v.serverNenasel, isTrue);
      expect(v.ulozenoDne, ulozeno);
      final radek = await db.foodCacheDao.getByBarcode(_kod);
      expect(radek?.carbsPer100g, 5, reason: 'cache se nepřepsala');
    });

    test('⭐ hledání: neověřitelný `needs_refresh` výrobek se neotevře '
        '(statická kontrola zdrojáku)', () {
      final zdroj = File('lib/presentation/pages/food/food_search_page.dart')
          .readAsStringSync();
      expect(zdroj.contains('overena == null && food.needsRefresh'), isTrue);
    });

    test(
        '⭐ D005: karta návrhu dostane příznak z výsledku karty potraviny '
        '(statická kontrola zdrojáku)', () {
      final zdroj = File(
        'lib/presentation/pages/quick_add/bolus_offer_after_meal.dart',
      ).readAsStringSync();
      // Dnes: jen přes `UsdaVlakninaRegistr` (podle `local_uuid`).
      expect(
        RegExp(r'sacharidyVcetneVlakniny:\s*result\.carbsIncludeFiber')
            .hasMatch(zdroj),
        isTrue,
      );
    });
  });
}
