// U6-7 (majitel 13. 10. 2026, podnět testera) — rozpis výpočtu na kartě
// „Doporučená dávka" je sbalitelný. ⛔ JEN ZOBRAZENÍ.
//
// 🗣️ Majitel: *„aby to tolik netriggerovalo člověka a nezahlcovalo
// informacemi; důležité je velké hlavní číslo; když chce, vždy může
// rozkliknout"*.
//
// • Výchozí (Nastavení vypnuto): velké číslo, „Na pero", box úpravy dávky,
//   strop aktivního inzulinu, pojistky, léčená hypo, varování a „Aplikujte
//   X min před jídlem" VIDĚT; Jídlo / Úpravy / rovnice SKRYTÉ, tlačítko
//   „Zobrazit výpočet" VIDĚT (DK11).
// • 🟡 U6-F1 (K-U6-1, majitel 13. 10. 2026, varianta A): „📐 Počítáno
//   s ISF …" (NEW10, K5-1 bod 7) je VŽDY vidět — sbaleno i rozbaleno,
//   vždy právě jednou. DNES SPADNE (e95c2a86: řádek jen po rozbalení,
//   `if (rozbaleno && …)`) → PO OPRAVĚ PROJDE.
// • Klepnutí rozbalí rozpis jen na téhle kartě (⛔ nastavení se nemění);
//   čísla a dávka beze změny.
// • Nastavení zapnuto ⇒ rozpis hned rozbalený.
// • Volba se uloží lokálně (SharedPreferences) a přežije „restart".
//
// DNES SPADNE → PO OPRAVĚ PROJDE (kód HEAD b3a174ac): rozpis je vždy
// rozbalený, tlačítko ani `RozpisVypoctuStore` / `RozpisVypoctuTile`
// neexistují.
//
//     cd mobile && flutter test test/presentation/rozpis_vypoctu_u6_7_2026_10_13_test.dart
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/pages/settings/rozpis_vypoctu_tile.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

import '../helpers/mock_user_settings_service.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

const String _textIsf = 'ISF 1,7 (večer, z 22 korekcí)';
const String _textStrop = '🛑 Strop aktivního inzulinu: 1.0 U. Ještě ti '
    'působí 7.0 U inzulinu. Appka nenavrhne víc, než aby aktivní inzulin a '
    'nová dávka dohromady byly nejvýš 40 % tvé denní dávky (8.0 U).';
const String _textOdkryti = 'Bez stropu appka spočítala 2.4 U. ⚠️ Toto '
    'číslo nemusí být správné. Navržená dávka zůstává 1.0 U.';
const String _textDoseLimited = '⚠️ Dávku omezil strop aktivního '
    'inzulinu (40 % denní dávky) na 1.0 U.\n\n'
    '🔻 SNÍŽIL JSEM TI DÁVKU: nízká glykémie (−20 %).';
const String _textVarovani = 'Sacharidy jídla nesedí s historií — '
    'zkontrolujte porci.';
const String _textNaPero = 'Na pero: 1 U';
// 🔢 Z5 (28. 10. 2026): karta v cs ⇒ desetinná čárka (jen formát).
const String _rovnice = '= 10,0 -7,0 -0,6 -1,4 = 1,0 U';

/// Odpověď `suggest`: G4 + G2 (strop aktivního inzulinu), ISF, „Na pero",
/// „Aplikujte 15 min před jídlem", jedno drobné varování.
Map<String, dynamic> _json() {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 913,
    'suggested_dose': 1.0,
    'primary_source': 'icr',
    'confidence': 'high',
    'midi_count': 0,
    'pre_bolus_min': 15,
    'warnings': const <String>[_textStrop, _textDoseLimited, _textVarovani],
    'no_more_insulin_needed': false,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': 1.0,
      'icr': 10.0,
      'carbs_grams': 100.0,
    },
    'breakdown': <String, dynamic>{
      'meal_dose': 10.0,
      'correction': 0.0,
      'iob_adjustment': -7.0,
      'trend_adjustment': 0.0,
      'guardrails_applied': <String>[
        'G4_low_glucose_warning',
        'G2_kombiob_limit',
      ],
      'target_cgm': 6.0,
      'isf': 1.7,
      'isf_source': 'blok',
    },
    'isf_evidence': <String, dynamic>{
      'hodnota': 1.7,
      'zdroj': 'blok',
      'blok': 'vecer',
      'pocet_korekci': 22,
      'min_korekci': 5,
      'duvod': 'blok',
      'text': _textIsf,
      'isf_manual_nesouhlas': null,
      'isf_zmena_tydne': null,
    },
    'na_pero': <String, dynamic>{
      'krok_u': 1.0,
      'navrh': <String, dynamic>{
        'celkem_u': 1.0,
        'krok_u': 1.0,
        'stav': 'davka',
        'davka_u': 1.0,
        'dolu': false,
        'duvody': <String>[],
        'text': _textNaPero,
        'poznamka': null,
      },
    },
    'iob_strop': <String, dynamic>{
      'iob': 7.0,
      'davka_bez_stropu': 2.4,
      'davka_se_stropem': 1.0,
      'strop_u': 8.0,
      'na_strope': false,
      'text': _textStrop,
      'text_odkryti': _textOdkryti,
      'reason': null,
    },
    'dose_limited': <String, dynamic>{
      'limited': true,
      'adjusted': true,
      'warned': false,
      'changed': true,
      'severity': 'critical',
      'original_dose': 3.0,
      'final_dose': 1.0,
      'events': <Map<String, dynamic>>[
        <String, dynamic>{
          'guardrail': 'G4_low_glucose_warning',
          'kind': 'adjustment',
          'from_u': 3.0,
          'to_u': 2.4,
        },
        <String, dynamic>{
          'guardrail': 'G2_kombiob_limit',
          'kind': 'cap',
          'from_u': 2.4,
          'to_u': 1.0,
        },
      ],
      'message': _textDoseLimited,
    },
  };
}

void main() {
  tearDown(() => RozpisVypoctuStore.zobrazitAutomaticky.value = false);

  group('U6-7 karta dávky — rozpis výpočtu sbalitelný', () {
    late AppDatabase db;
    late MockBolusApi api;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      RozpisVypoctuStore.zobrazitAutomaticky.value = false;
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
          ),).thenAnswer((_) async => BolusSuggestionResponse.fromJson(_json()));
      when(() => api.stropOdkryt(suggestionId: any(named: 'suggestionId')))
          .thenAnswer((_) async {});

      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      // Léčená hypo před 20 min ⇒ modrý box „rebound" (musí být vidět vždy).
      GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);

      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-u67',
          userId: 1,
          value: 4.3,
          timestamp: now.subtract(const Duration(minutes: 2)),
          source: 'dexcom_share',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.rescueEventDao.insertRescue(
        RescueEventsTableCompanion.insert(
          userId: 1,
          timestamp: now.subtract(const Duration(minutes: 20)),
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
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 100),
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

    /// Bezpečnostní obsah, který musí být vidět VŽDY (sbaleno i rozbaleno).
    void bezpecnostVidet() {
      expect(find.text('1,0 U'), findsWidgets, reason: 'velké číslo');
      expect(find.byKey(const Key('bolus_na_pero')), findsOneWidget);
      expect(find.text('🖊️ $_textNaPero'), findsOneWidget);
      expect(find.byKey(const Key('bolus_dose_changed_box')), findsOneWidget);
      expect(find.byKey(const Key('bolus_iob_strop')), findsOneWidget);
      expect(find.byKey(const Key('bolus_iob_strop_ukazat')), findsOneWidget);
      expect(find.textContaining('Bezpečnostní pojistky'), findsOneWidget);
      expect(
        find.text('Glykémie pod 4,5 mmol/L → dávka ×0,8, tedy o 20 % méně'),
        findsOneWidget,
      );
      expect(find.text(_textVarovani), findsOneWidget);
      expect(find.text('Aplikujte 15 min před jídlem'), findsOneWidget);
      expect(find.text('🩹'), findsOneWidget, reason: 'léčená hypo');
      expect(find.byKey(const Key('bolus_ready_prijmout')), findsOneWidget);
      expect(find.byKey(const Key('bolus_ready_zrusit')), findsOneWidget);
    }

    /// U6-F1 (K-U6-1): „📐 Počítáno s ISF …" vidět vždy, ⛔ nikdy dvakrát.
    void isfVidetPraveJednou() {
      expect(find.byKey(const Key('bolus_isf_evidence')), findsOneWidget);
      expect(find.text('📐 Počítáno s $_textIsf'), findsOneWidget);
    }

    void rozpisVidet({required bool ano}) {
      final m = ano ? findsOneWidget : findsNothing;
      expect(find.text('\u{1F37D} Jídlo'), m);
      expect(find.text('\u{1F489} Úpravy'), m);
      expect(find.text('Z obsahu sacharidů'), m);
      expect(find.text('Aktivní inzulín'), m);
      expect(find.text(_rovnice), m);
      // 🟡 U6-F1: řádek ISF už do rozpisu nepatří — vždy právě jednou.
      isfVidetPraveJednou();
    }

    testWidgets(
        '⭐ výchozí: velké číslo + všechna varování vidět, rozpis skrytý, '
        'tlačítko „Zobrazit výpočet" (DK11)', (tester) async {
      final cubit = await pumpCard(tester);
      expect(cubit.state, isA<BolusCalcReady>());
      expect((cubit.state as BolusCalcReady).editedDose, 1.0);

      bezpecnostVidet();
      rozpisVidet(ano: false);
      expect(find.byKey(MealInsightCard.rozpisTlacitkoKey), findsOneWidget);
      expect(find.text('Zobrazit výpočet'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ klepnutí rozbalí rozpis; čísla i dávka beze změny; nastavení '
        'se nemění; druhé klepnutí sbalí', (tester) async {
      final cubit = await pumpCard(tester);
      final pred = (cubit.state as BolusCalcReady).editedDose;
      final textyCisla = tester
          .widgetList<Text>(find.text('1,0 U'))
          .map((t) => t.data)
          .toList();

      final tlacitko = find.byKey(MealInsightCard.rozpisTlacitkoKey);
      await tester.ensureVisible(tlacitko);
      await tester.tap(tlacitko);
      await dokresli(tester);

      rozpisVidet(ano: true);
      expect(find.text('Skrýt výpočet'), findsOneWidget);
      bezpecnostVidet();
      expect((cubit.state as BolusCalcReady).editedDose, pred);
      // Velké číslo zůstává; navíc „🎯 Doporučená dávka 1.0 U" v rozpisu.
      expect(
        tester.widgetList<Text>(find.text('1,0 U')).length,
        greaterThan(textyCisla.length),
      );
      expect(RozpisVypoctuStore.zobrazitAutomaticky.value, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getBool(PrefKeys.showBolusBreakdown), isNull);

      await tester.ensureVisible(tlacitko);
      await tester.tap(tlacitko);
      await dokresli(tester);
      rozpisVidet(ano: false);
      bezpecnostVidet();
      expect((cubit.state as BolusCalcReady).editedDose, pred);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ U6-F1 sbaleno (výchozí) ⇒ „Počítáno s ISF" vidět '
        '(bolus_isf_evidence findsOneWidget) _2026_10_13', (tester) async {
      final cubit = await pumpCard(tester);
      expect(find.text('Zobrazit výpočet'), findsOneWidget);
      expect(find.text(_rovnice), findsNothing, reason: 'rozpis je sbalený');
      // Dnes (e95c2a86): findsNothing — řádek jen po rozbalení.
      expect(find.byKey(const Key('bolus_isf_evidence')), findsOneWidget);
      expect(find.text('📐 Počítáno s $_textIsf'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ U6-F1 rozbaleno ⇒ „Počítáno s ISF" právě jednou (ne 2×) '
        '_2026_10_13', (tester) async {
      final cubit = await pumpCard(tester);
      final tlacitko = find.byKey(MealInsightCard.rozpisTlacitkoKey);
      await tester.ensureVisible(tlacitko);
      await tester.tap(tlacitko);
      await dokresli(tester);
      expect(find.text(_rovnice), findsOneWidget, reason: 'rozpis rozbalený');
      expect(find.byKey(const Key('bolus_isf_evidence')), findsOneWidget);
      expect(find.text('📐 Počítáno s $_textIsf'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('⭐ Nastavení zapnuto ⇒ rozpis hned rozbalený', (tester) async {
      RozpisVypoctuStore.zobrazitAutomaticky.value = true;
      final cubit = await pumpCard(tester);
      rozpisVidet(ano: true);
      bezpecnostVidet();
      expect(find.text('Skrýt výpočet'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });
  });

  group('U6-7 volba v Nastavení', () {
    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      RozpisVypoctuStore.zobrazitAutomaticky.value = false;
    });

    test('⭐ výchozí = sbaleno; uloží se a přežije „restart"', () async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await n.load();
      expect(n.zobrazitRozpisVypoctu.value, isFalse);
      var pingu = 0;
      n.addListener(() => pingu++);
      await n.setZobrazitRozpisVypoctu(true);
      expect(RozpisVypoctuStore.zobrazitAutomaticky.value, isTrue);
      expect(pingu, 0, reason: '⛔ nepřekreslovat celou appku');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getBool(PrefKeys.showBolusBreakdown), isTrue);

      RozpisVypoctuStore.zobrazitAutomaticky.value = false;
      final poRestartu = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await poRestartu.load();
      expect(poRestartu.zobrazitRozpisVypoctu.value, isTrue);
    });

    test('nečitelná hodnota ⇒ výchozí „sbaleno"', () async {
      SharedPreferences.setMockInitialValues(
        <String, Object>{PrefKeys.showBolusBreakdown: 'ano'},
      );
      expect(await const RozpisVypoctuStore().load(), isFalse);
      expect(RozpisVypoctuStore.zobrazitAutomaticky.value, isFalse);
    });

    test('klíč = vzhled telefonu (při přepnutí účtu se nemaže)', () {
      expect(
        AccountSwitchCleanup.prefsZarizeni,
        contains(PrefKeys.showBolusBreakdown),
      );
    });

    testWidgets('dlaždice v Nastavení přepíná a ukládá volbu', (tester) async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: RozpisVypoctuTile(notifier: n)),
        ),
      );
      expect(
        find.text('Výpočet dávky: zobrazit rozpis automaticky'),
        findsOneWidget,
      );
      expect(
        tester
            .widget<SwitchListTile>(find.byKey(RozpisVypoctuTile.tileKey))
            .value,
        isFalse,
      );
      await tester.tap(find.byKey(RozpisVypoctuTile.tileKey));
      await tester.pump();
      await tester.runAsync(() async {});
      await tester.pump();
      expect(RozpisVypoctuStore.zobrazitAutomaticky.value, isTrue);
      expect(
        tester
            .widget<SwitchListTile>(find.byKey(RozpisVypoctuTile.tileKey))
            .value,
        isTrue,
      );
    });
  });
}
