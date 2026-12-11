// B2 + B2.1 (medicínský audit 2026-10) — mobil: strop aktivního inzulinu
// s vysvětlením a tlačítkem „Ukázat spočtenou dávku (bez stropu)",
// upozornění nad 40 % denní dávky (oranžový box), „denní dávku zatím neznám".
//
// Rozhodnutí majitele:
//   • O7 (kolo 9): „Nech, jak je, hlavně ať to appka vysvětlí … Tlačítko
//     ‚ukázat spočtenou dávku', kde vědomě zjistí, kolik appka spočítala …
//     Appka ukazuje strop 10 U."
//   • NOC-OTAZKY B5 (severity „warning" = oranžový box), B8 (schovat „z X U"
//     i v rozpisu pojistek u G2), B9 (zapsat jen první klepnutí).
//
// Model (runbook B2.1): TDD 40 ⇒ 40 % = 16 U; aktivní inzulin 6 U; výpočet
// 12 U ⇒ karta 10 U + box „Strop aktivního inzulinu: 10 U …"; po klepnutí
// „Bez stropu appka spočítala 12 U. ⚠️ …".
//
// DNES SPADNE → PO OPRAVĚ PROJDE (kód před B2.1): tlačítko neexistuje
// (`bolus_iob_strop_ukazat`), rozpis pojistek i box „zásah" ukazují 12,0 U
// hned, `DoseLimitedInfo.warned` / `jenStropAktivnihoInzulinu` neexistují,
// box upozornění 40 % má nadpis „Dávku jsem upravil".
//
// ⛔ Výpočet dávky se v telefonu nemění — předvyplněná dávka zůstává
// dávka se stropem.
//
//     cd mobile && flutter test test/presentation/strop_davky_b2_2026_10_02_test.dart
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10 dotažení: náhradní/serverový text stropu s čárkou
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

// ── Texty přesně podle backendu (backend/locales/cs.py, B2 / B2.1) ──────────
const String _textStrop10 = '🛑 Strop aktivního inzulinu: 10.0 U. Ještě ti '
    'působí 6.0 U inzulinu. Appka nenavrhne víc, než aby aktivní inzulin a '
    'nová dávka dohromady byly nejvýš 40 % tvé denní dávky (16.0 U). Chrání '
    'tě to před ‚dávkou na dávku‘, po které často přijde hypo. Pokud víš, že '
    'potřebuješ víc (např. velké jídlo), rozhoduješ ty.';
const String _textOdkryti12 = 'Bez stropu appka spočítala 12.0 U. ⚠️ Toto '
    'číslo nemusí být správné — aktivní inzulin je vysoký a část ho ještě '
    'dopůsobí. Navržená dávka zůstává 10.0 U.';
const String _textDoseLimitedG2 = '⚠️ Dávku omezil strop aktivního inzulinu '
    '(40 % denní dávky) na 10.0 U.';
const String _textNaStrope = '0 U — aktivní inzulin je na stropu.';
const String _textStrop0 = '🛑 0 U — aktivní inzulin je na stropu. Ještě ti '
    'působí 17.0 U inzulinu. Appka nenavrhne víc, než aby aktivní inzulin a '
    'nová dávka dohromady byly nejvýš 40 % tvé denní dávky (16.0 U). Chrání '
    'tě to před ‚dávkou na dávku‘, po které často přijde hypo. Pokud víš, že '
    'potřebuješ víc (např. velké jídlo), rozhoduješ ty.';
const String _textOdkryti3 = 'Bez stropu appka spočítala 3.0 U. ⚠️ Toto '
    'číslo nemusí být správné — aktivní inzulin je vysoký a část ho ještě '
    'dopůsobí. Navržená dávka zůstává 0.0 U.';
const String _textTdd40 = '⚠️ 18.0 U je víc než 40 % tvé průměrné denní '
    'dávky (16.0 U). Zkontroluj porci a jednotku. Appka dávku nesnížila.';
const String _textTddNeznam =
    'Denní dávku zatím neznám — kontrola 40 % neběží.';

/// Odpověď `suggest` (hlavní návrh „Z gramů").
Map<String, dynamic> _json({
  required double davka,
  double jidlo = 18.0,
  double iobOdecet = 0.0,
  Map<String, dynamic>? iobStrop,
  Map<String, dynamic>? doseLimited,
  List<String> warnings = const <String>[],
  String? reason,
}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 77,
    'suggested_dose': davka,
    'primary_source': 'icr',
    'confidence': 'high',
    'midi_count': 0,
    'warnings': warnings,
    'no_more_insulin_needed': false,
    if (reason != null) 'reason': reason,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': davka,
      'icr': 10.0,
      'carbs_grams': jidlo * 10,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': jidlo,
      'correction': 0.0,
      'iob_adjustment': iobOdecet,
      'trend_adjustment': 0.0,
      'guardrails_applied': <String>[],
      'target_cgm': 6.0,
      'isf': 2.0,
      'isf_source': 'manual',
    },
    if (iobStrop != null) 'iob_strop': iobStrop,
    if (doseLimited != null) 'dose_limited': doseLimited,
  };
}

Map<String, dynamic> _g2DoseLimited({
  required double z,
  required double na,
  String message = _textDoseLimitedG2,
}) =>
    <String, dynamic>{
      'limited': true,
      'adjusted': false,
      'warned': false,
      'changed': true,
      'severity': 'critical',
      'original_dose': z,
      'final_dose': na,
      'events': <Map<String, dynamic>>[
        <String, dynamic>{
          'guardrail': 'G2_kombiob_limit',
          'kind': 'cap',
          'from_u': z,
          'to_u': na,
        },
      ],
      'message': message,
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═══════════════════════════════════════════════════════════════════════
  // DTO
  // ═══════════════════════════════════════════════════════════════════════
  group('B2 / B2.1 — DTO', () {
    test('⭐ dose_limited „warning" (40 % TDD) ⇒ warned, box se ukáže', () {
      final dl = DoseLimitedInfo.fromJson(<String, dynamic>{
        'limited': false,
        'adjusted': false,
        'warned': true,
        'changed': false,
        'severity': 'warning',
        'original_dose': 18.0,
        'final_dose': 18.0,
        'events': <Map<String, dynamic>>[
          <String, dynamic>{
            'guardrail': 'G_tdd40_warning',
            'kind': 'warning',
            'from_u': 18.0,
            'to_u': 18.0,
            'limit_u': 16.0,
          },
        ],
        'message': _textTdd40,
      });
      expect(dl.warned, isTrue);
      expect(dl.changed, isTrue);
      expect(dl.limited, isFalse);
      expect(dl.jenStropAktivnihoInzulinu, isFalse);
      // Starší server bez `warned` ⇒ false, nic nespadne.
      expect(
        DoseLimitedInfo.fromJson(<String, dynamic>{'severity': 'none'}).warned,
        isFalse,
      );
    });

    test('jenStropAktivnihoInzulinu: jen G2 ano, G2 + G_abs ne', () {
      expect(
        DoseLimitedInfo.fromJson(_g2DoseLimited(z: 12.0, na: 10.0))
            .jenStropAktivnihoInzulinu,
        isTrue,
      );
      final oba = _g2DoseLimited(z: 45.0, na: 30.0);
      (oba['events'] as List).add(<String, dynamic>{
        'guardrail': 'G_abs_cap',
        'kind': 'cap',
        'from_u': 38.0,
        'to_u': 30.0,
      });
      expect(
        DoseLimitedInfo.fromJson(oba).jenStropAktivnihoInzulinu,
        isFalse,
      );
    });

    test('⭐ IobStrop: náhradní texty bez čísla bez stropu; odkrytí s číslem',
        () {
      const s = IobStrop(
        iob: 6.0,
        davkaBezStropu: 12.0,
        davkaSeStropem: 10.0,
        stropU: 16.0,
      );
      // Dnes: „… Bez stropu by vyšlo 12.0 U — dávku pořádně zvaž."
      expect(s.varovani, startsWith('🛑 Strop aktivního inzulinu: 10.0 U.'));
      expect(s.varovani, isNot(contains('12.0')));
      expect(s.varovani, contains('(16.0 U)'));
      expect(s.textOdkryti, _textOdkryti12);
      // Server text má přednost.
      final ze = IobStrop.fromJson(<String, dynamic>{
        'iob': 6.0,
        'davka_bez_stropu': 12.0,
        'davka_se_stropem': 10.0,
        'strop_u': 16.0,
        'na_strope': false,
        'text': _textStrop10,
        'text_odkryti': 'ze serveru',
      });
      expect(ze.varovani, _textStrop10);
      expect(ze.textOdkryti, 'ze serveru');
      // Na stropu ⇒ začíná „🛑 0 U".
      const nula = IobStrop(
        iob: 17.0,
        davkaBezStropu: 3.0,
        davkaSeStropem: 0.0,
        stropU: 16.0,
        naStrope: true,
      );
      expect(nula.varovani, startsWith('🛑 0 U — aktivní inzulin je na stropu.'));
      expect(nula.varovani, isNot(contains('3.0')));
      // Bez čísla bez stropu ⇒ žádné tlačítko (textOdkryti null).
      expect(const IobStrop(iob: 6.0).textOdkryti, isNull);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // Karta návrhu nad paměťovou DB + mock API
  // ═══════════════════════════════════════════════════════════════════════
  group('B2.1 karta — strop aktivního inzulinu', () {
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

    Future<void> dokresli(WidgetTester tester) async {
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
    }

    Future<BolusCalculatorCubit> pumpCard(WidgetTester tester) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 180),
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

    Future<void> klepniUkazat(WidgetTester tester) async {
      final tlacitko = find.byKey(const Key('bolus_iob_strop_ukazat'));
      await tester.ensureVisible(tlacitko);
      await tester.tap(tlacitko);
      await dokresli(tester);
    }

    testWidgets(
        '⭐ B2.1: IOB 6, výpočet 12 ⇒ 10 U + vysvětlení; 12 U až po klepnutí; '
        'předvyplněná dávka beze změny; zapíše se jen první klepnutí',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          davka: 10.0,
          iobOdecet: -6.0,
          iobStrop: <String, dynamic>{
            'iob': 6.0,
            'davka_bez_stropu': 12.0,
            'davka_se_stropem': 10.0,
            'strop_u': 16.0,
            'na_strope': false,
            'text': _textStrop10,
            'text_odkryti': _textOdkryti12,
            'reason': null,
          },
          doseLimited: _g2DoseLimited(z: 12.0, na: 10.0),
          warnings: const <String>[_textStrop10, _textDoseLimitedG2],
        ),
      );
      final cubit = await pumpCard(tester);
      expect((cubit.state as BolusCalcReady).editedDose, 10.0);

      // Box vysvětlí strop.
      expect(find.byKey(const Key('bolus_iob_strop')), findsOneWidget);
      expect(find.text(desetinnaCarkaVTextu(_textStrop10, 'cs')), findsOneWidget);
      expect(find.text(_textDoseLimitedG2), findsOneWidget);
      // ⛔ Číslo bez stropu NENÍ vidět nikde (box, box zásahu, rozpis).
      // Dnes: rozpis „(12.0 → 10.0 U)" a přeškrtnuté „12.0 U" v boxu zásahu.
      expect(find.textContaining('12.0'), findsNothing);
      expect(find.textContaining('12,0'), findsNothing); // Z5
      expect(find.byKey(const Key('bolus_iob_strop_odkryto')), findsNothing);
      expect(find.text('Ukázat spočtenou dávku (bez stropu)'), findsOneWidget);
      // Rozpis pojistek: jen „→ 10.0 U".
      expect(find.text('→ 10,0 U'), findsOneWidget); // Z5: čárka

      // 1. klepnutí ⇒ číslo vidět, dávka beze změny.
      await klepniUkazat(tester);
      expect(find.byKey(const Key('bolus_iob_strop_odkryto')), findsOneWidget);
      expect(find.text(desetinnaCarkaVTextu(_textOdkryti12, 'cs')), findsOneWidget);
      expect(find.text('Schovat spočtenou dávku'), findsOneWidget);
      expect(find.textContaining('(12,0 → 10,0 U)'), findsOneWidget);
      expect((cubit.state as BolusCalcReady).editedDose, 10.0);
      expect((cubit.state as BolusCalcReady).stropOdkryt, isTrue);

      // 2. klepnutí ⇒ zase schované.
      await klepniUkazat(tester);
      expect(find.byKey(const Key('bolus_iob_strop_odkryto')), findsNothing);
      expect(find.textContaining('12.0'), findsNothing);
      expect(find.textContaining('12,0'), findsNothing); // Z5

      // 3. klepnutí ⇒ vidět, ale serveru se hlásí JEN první odkrytí.
      await klepniUkazat(tester);
      expect(find.text(desetinnaCarkaVTextu(_textOdkryti12, 'cs')), findsOneWidget);
      verify(() => api.stropOdkryt(suggestionId: 77)).called(1);
      expect((cubit.state as BolusCalcReady).editedDose, 10.0);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ B2.1 na stropu: IOB 17 ⇒ 0 U, box „🛑 0 U …", 3 U až po klepnutí',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          davka: 0.0,
          jidlo: 20.0,
          iobOdecet: -17.0,
          reason: _textNaStrope,
          iobStrop: <String, dynamic>{
            'iob': 17.0,
            'davka_bez_stropu': 3.0,
            'davka_se_stropem': 0.0,
            'strop_u': 16.0,
            'na_strope': true,
            'text': _textStrop0,
            'text_odkryti': _textOdkryti3,
            'reason': _textNaStrope,
          },
          warnings: const <String>[_textStrop0],
        ),
      );
      final cubit = await pumpCard(tester);
      expect((cubit.state as BolusCalcReady).editedDose, 0.0);
      expect(find.text(desetinnaCarkaVTextu(_textStrop0, 'cs')), findsOneWidget);
      expect(find.text(desetinnaCarkaVTextu(_textOdkryti3, 'cs')), findsNothing);
      expect(find.textContaining('Bez stropu'), findsNothing);

      await klepniUkazat(tester);
      expect(find.text(desetinnaCarkaVTextu(_textOdkryti3, 'cs')), findsOneWidget);
      expect((cubit.state as BolusCalcReady).editedDose, 0.0);
      // ⛔ Žádná výzva k jídlu.
      expect(find.textContaining('Snězte'), findsNothing);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ B2: 18 U nad 40 % TDD ⇒ oranžový box „Velká dávka", dávka 18 U '
        'beze změny, text jen jednou', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          davka: 18.0,
          doseLimited: <String, dynamic>{
            'limited': false,
            'adjusted': false,
            'warned': true,
            'changed': false,
            'severity': 'warning',
            'original_dose': 18.0,
            'final_dose': 18.0,
            'events': <Map<String, dynamic>>[
              <String, dynamic>{
                'guardrail': 'G_tdd40_warning',
                'kind': 'warning',
                'from_u': 18.0,
                'to_u': 18.0,
                'limit_u': 16.0,
              },
            ],
            'message': _textTdd40,
          },
          warnings: const <String>[_textTdd40],
        ),
      );
      final cubit = await pumpCard(tester);
      expect((cubit.state as BolusCalcReady).editedDose, 18.0);
      expect(find.byKey(const Key('bolus_dose_changed_box')), findsOneWidget);
      // Dnes: nadpis „Dávku jsem upravil" (nepravda — dávka se nezměnila).
      expect(find.text('Velká dávka — zkontrolujte zadání'), findsOneWidget);
      expect(find.text('Dávka upravena'), findsNothing);
      expect(find.text(_textTdd40), findsOneWidget);
      // Upozornění dávku nemění ⇒ žádný řádek v rozpisu pojistek.
      expect(find.textContaining('Bezpečnostní pojistky'), findsNothing);
      expect(find.byKey(const Key('bolus_iob_strop')), findsNothing);
      await tester.runAsync(cubit.close);
    });

    testWidgets('B2: TDD neznámý ⇒ „Denní dávku zatím neznám …" je vidět',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(davka: 25.0, warnings: const <String>[_textTddNeznam]),
      );
      final cubit = await pumpCard(tester);
      expect((cubit.state as BolusCalcReady).editedDose, 25.0);
      expect(find.text(_textTddNeznam), findsOneWidget);
      await tester.runAsync(cubit.close);
    });
  });
}
