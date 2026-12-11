// V2c-M (audit 2026-09-25) — mobil: ISF na kartě návrhu, dialog ruční ×
// vypočtený, týdenní změna ISF, strop aktivního inzulinu, O49, O52, nápověda
// „Priorita ISF" a trend bez ručních měření (V2a-5).
//
// Rozhodnutí majitele (docs/audit-realizace-2026-09-25):
//   • NEW10 / K5-1 bod 7 — karta VŽDY (i při korekci 0 U) řekne, s jakým ISF
//     počítá: „ISF 1,7 (večer, z 22 korekcí)" / „ISF 1,5 (celodenní …)" /
//     „ISF 2,5 (100 ÷ denní dávka …)" / „ISF 3,0 (ruční)".
//   • NEW11 / K5-2 — ruční × vypočtený celodenní > 25 % ⇒ JEDNOU dialog
//     „Zadal jsi 3,0, z historie vychází 2,1 — smazat ruční / upravit /
//     nechat"; „nechat" si pamatuje dvojici (server), znovu až při nové změně.
//   • NEW12 / K5-2 — změna ISF za týden > 25 % ⇒ informativní řádek (⛔ push).
//   • NEW08 / K5-2 + DK4 — nápověda: vypočtený (část dne → celodenní) →
//     ruční (jen zadaný) → 100 ÷ denní dávka; noc jen snížit.
//   • O30 → A — strop G2: předvyplnit dávku SE stropem + VÝRAZNÉ varování
//     „Máš v těle hodně aktivního inzulinu (X U). Bez stropu by vyšlo Y U";
//     se stropem ≤ 0 ⇒ „0 U — aktivní inzulin je na stropu", ⛔ výzva k jídlu.
//   • O49 → b — pod 3 podáními záporná historie jen informativně.
//   • O52 → b — úspěšnost jen z vyhodnocených; null ⇒ „nevyhodnoceno".
//   • V2a-5 / O34 — trend z neregistrovaného CGM zdroje bez ručních měření
//     a bez kalibrací.
//   • O82 → b (V2c-OPRAVY, 26. 9. 2026) — kalibrace neregistrovaného zdroje
//     se nebere ani jako aktuální glykémie.
//
// ⛔ Vzorec dávky se v telefonu nemění — výpočet je na serveru (V2c-B).
//
//     cd mobile && flutter test test/presentation/isf_karta_2026_09_2x_test.dart
import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10 dotažení: náhradní/serverový text stropu s čárkou
import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/isf_nesouhlas_dialog.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

class MockProfileRepository extends Mock implements ProfileRepository {}

// ── Texty přesně podle backendu (backend/locales/cs.py, V2c-B) ──────────────
const String _textBlok = 'ISF 1,7 (večer, z 22 korekcí)';
const String _textDen =
    'ISF 1,5 (celodenní, z 22 korekcí — korekcí v bloku ráno je málo)';
const String _textRule100 =
    'ISF 2,5 (100 ÷ denní dávka — vlastní zatím není)';
const String _textRucni = 'ISF 3,0 (ruční)';
const String _textNesouhlas = 'Zadali jste ISF 3,0, z historie (22 korekcí) '
    'vychází 2,1. Smazat ruční, upravit, nebo nechat?';
const String _textZmena = 'ISF pro ráno se za týden změnil z 1,5 na 1,1 '
    '(-27 %).';
// O30 A — modelová situace: TDD 40, IOB 12, potřeba 6 ⇒ strop 16 ⇒ 4 U.
// ⭐ B2.1 (medicínský audit 2026-10, O7; upraveno 2. 10. 2026): server už
// v textu číslo „bez stropu" neposílá (dřív „… (12.0 U). Bez stropu by vyšlo
// 6.0 U — dávku pořádně zvaž." a kombIOB „Snizeno z 6.0 na 4.0 U.") — číslo
// je jen za tlačítkem „Ukázat spočtenou dávku" (viz
// strop_davky_b2_2026_10_02_test.dart).
const String _textStrop = '🛑 Strop aktivního inzulinu: 4.0 U. Ještě ti '
    'působí 12.0 U inzulinu. Appka nenavrhne víc, než aby aktivní inzulin a '
    'nová dávka dohromady byly nejvýš 40 % tvé denní dávky (16.0 U). Chrání '
    'tě to před ‚dávkou na dávku‘, po které často přijde hypo. Pokud víš, že '
    'potřebuješ víc (např. velké jídlo), rozhoduješ ty.';
const String _textKombIob = 'IOB + davka by prekrocily 16.0 U (40% TDD). '
    'Davka omezena na 4.0 U.';
const String _textVysokyIob = 'Hodně aktivního inzulinu (IOB > 20 % TDD).';
// O30 A — IOB 17 ⇒ se stropem záporně ⇒ 0 U na stropu.
const String _textStrop17 = '🛑 0 U — aktivní inzulin je na stropu. Ještě ti '
    'působí 17.0 U inzulinu. Appka nenavrhne víc, než aby aktivní inzulin a '
    'nová dávka dohromady byly nejvýš 40 % tvé denní dávky (16.0 U). Chrání '
    'tě to před ‚dávkou na dávku‘, po které často přijde hypo. Pokud víš, že '
    'potřebuješ víc (např. velké jídlo), rozhoduješ ty.';
const String _textNaStrope = '0 U — aktivní inzulin je na stropu.';

Map<String, dynamic> _evidence({
  double? hodnota = 1.7,
  String? zdroj = 'blok',
  String blok = 'vecer',
  int? pocet = 22,
  String duvod = 'blok',
  String? text = _textBlok,
  Map<String, dynamic>? nesouhlas,
  Map<String, dynamic>? zmena,
}) =>
    <String, dynamic>{
      'hodnota': hodnota,
      'zdroj': zdroj,
      'blok': blok,
      'pocet_korekci': pocet,
      'min_korekci': 5,
      'duvod': duvod,
      if (text != null) 'text': text,
      'isf_manual_nesouhlas': nesouhlas,
      'isf_zmena_tydne': zmena,
    };

Map<String, dynamic> _nesouhlas({
  double vypocteny = 2.1,
  bool zobrazit = true,
  String? text = _textNesouhlas,
}) =>
    <String, dynamic>{
      'rucni': 3.0,
      'vypocteny': vypocteny,
      'rozdil_pct': -30.0,
      'pocet_korekci': 22,
      'zobrazit_dialog': zobrazit,
      'nechat_klic': 'isf_nesouhlas_nechat',
      if (text != null) 'text': text,
    };

/// Odpověď `suggest` v tvaru V2c-B (hlavní návrh „Z gramů").
Map<String, dynamic> _json({
  double davka = 3.0,
  Map<String, dynamic>? evidence,
  Map<String, dynamic>? iobStrop,
  Map<String, dynamic>? midi,
  Map<String, dynamic>? history,
  List<String> warnings = const <String>[],
  String? reason,
}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 77,
    'suggested_dose': davka,
    'primary_source': 'icr',
    'confidence': 'high',
    'midi_count': 1,
    'warnings': warnings,
    'no_more_insulin_needed': false,
    if (reason != null) 'reason': reason,
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
    'icr_suggestion': <String, dynamic>{
      'dose': davka,
      'icr': 10.0,
      'carbs_grams': 30.0,
    },
    if (midi != null) 'midi_suggestion': midi,
    if (history != null) 'history': history,
    'breakdown': <String, dynamic>{
      'meal_dose': 3.0,
      // V2c-REVIZE: parametr `korekce` nikdo nepředával (unused_element_parameter).
      'correction': 0.0,
      'iob_adjustment': 0.0,
      'trend_adjustment': 0.0,
      'guardrails_applied': <String>[],
      'target_cgm': 6.0,
      'isf': 1.7,
      'isf_source': 'computed',
    },
    if (evidence != null) 'isf_evidence': evidence,
    if (iobStrop != null) 'iob_strop': iobStrop,
  };
}

/// `\uXXXX` ve zdrojáku ⇒ znaky (texty v `lib/` jsou často escapované).
String _dekoduj(String zdroj) => zdroj.replaceAllMapped(
      RegExp(r'\\u([0-9A-Fa-f]{4})'),
      (m) => String.fromCharCode(int.parse(m.group(1)!, radix: 16)),
    );

Future<void> _vlozGlykemii(
  AppDatabase db, {
  required String uuid,
  required String zdroj,
  required double hodnota,
  required Duration pred,
  bool kalibrace = false,
}) async {
  final now = DateTime.now();
  await db.glucoseReadingDao.insertReading(
    GlucoseReadingsTableCompanion.insert(
      localUuid: uuid,
      userId: 1,
      value: hodnota,
      timestamp: now.subtract(pred),
      source: zdroj,
      isCalibration: Value(kalibrace),
      createdAtLocal: now,
      updatedAtLocal: now,
    ),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(() {
    registerFallbackValue(<String, dynamic>{});
  });

  // ═══════════════════════════════════════════════════════════════════════
  // Kontrakt odpovědi `suggest` (V2c-B) — parsování, starší server
  // ═══════════════════════════════════════════════════════════════════════
  group('Kontrakt V2c-B — DTO', () {
    test('⭐ plná odpověď ⇒ isf_evidence, nesouhlas, týdenní změna, iob_strop',
        () {
      final r = BolusSuggestionResponse.fromJson(
        _json(
          evidence: _evidence(
            nesouhlas: _nesouhlas(),
            zmena: <String, dynamic>{
              'predtim': 1.5,
              'ted': 1.1,
              'zmena_pct': -26.7,
              'blok': 'rano',
              'zdroj_predtim': 'den',
              'zdroj_ted': 'den',
              'text': _textZmena,
            },
          ),
          iobStrop: <String, dynamic>{
            'iob': 12.0,
            'davka_bez_stropu': 6.0,
            'davka_se_stropem': 4.0,
            'strop_u': 16.0,
            'na_strope': false,
            'text': _textStrop,
            'reason': null,
          },
          midi: <String, dynamic>{
            'dose': 0.0,
            'count': 1,
            'informativni': true,
            'zaporna_potreba_u': -1.0,
          },
          history: <String, dynamic>{
            'total_occurrences': 15,
            'successful': 8,
            'success_rate_pct': 80.0,
            'evaluated': 10,
            'nelze_posoudit': 5,
          },
        ),
      );
      final e = r.isfEvidence!;
      expect(e.hodnota, 1.7);
      expect(e.zdroj, 'blok');
      expect(e.blok, 'vecer');
      expect(e.pocetKorekci, 22);
      expect(e.popis, _textBlok);
      expect(e.nesouhlas!.rucni, 3.0);
      expect(e.nesouhlas!.vypocteny, 2.1);
      expect(e.nesouhlas!.zobrazitDialog, isTrue);
      expect(e.nesouhlas!.nechatKlic, 'isf_nesouhlas_nechat');
      expect(e.zmenaTydne!.popis, _textZmena);
      expect(r.iobStrop!.iob, 12.0);
      expect(r.iobStrop!.davkaBezStropu, 6.0);
      expect(r.iobStrop!.stropU, 16.0);
      expect(r.iobStrop!.naStrope, isFalse);
      expect(r.zapornaPotrebaHistorieU, -1.0);
      expect(r.history!.successRatePct, 80.0);
      expect(r.history!.evaluated, 10);
      expect(r.history!.nelzePosoudit, 5);
    });

    test('starší server (bez nových polí) ⇒ nic navíc, nic nespadne', () {
      final r = BolusSuggestionResponse.fromJson(
        _json(
          history: <String, dynamic>{
            'total_occurrences': 4,
            'successful': 3,
            'success_rate_pct': 75.0,
          },
        ),
      );
      expect(r.isfEvidence, isNull);
      expect(r.iobStrop, isNull);
      expect(r.zapornaPotrebaHistorieU, isNull);
      expect(r.history!.successRatePct, 75.0);
      expect(r.history!.nevyhodnoceno, isFalse);
      expect(r.history!.nelzePosoudit, isNull);
    });

    test('poškozené typy ⇒ jako by pole nepřišla (bez pádu)', () {
      final j = _json()
        ..['isf_evidence'] = 'blok'
        ..['iob_strop'] = 12;
      final r = BolusSuggestionResponse.fromJson(j);
      expect(r.isfEvidence, isNull);
      expect(r.iobStrop, isNull);
      // Nesouhlas bez čísel ⇒ žádný dialog.
      final e = IsfEvidence.fromJson(
        _evidence(nesouhlas: <String, dynamic>{'zobrazit_dialog': true}),
      );
      expect(e.nesouhlas, isNull);
    });

    test('⭐ O52: success_rate_pct null ⇒ „nevyhodnoceno" (dnes 0 %)', () {
      final r = BolusSuggestionResponse.fromJson(
        _json(
          history: <String, dynamic>{
            'total_occurrences': 5,
            'successful': 0,
            'success_rate_pct': null,
            'evaluated': 0,
            'nelze_posoudit': 5,
          },
        ),
      );
      // Dnes: `?? 0` ⇒ 0.0 ⇒ karta „úspěšnost 0%".
      expect(r.history!.successRatePct, isNull);
      expect(r.history!.nevyhodnoceno, isTrue);
      final text = MealInsightCard.textHistorie(r.history!);
      expect(text, contains('nevyhodnoceno'));
      expect(text, contains('(5× nelze posoudit)'));
      expect(text, isNot(contains('0 %')));
      expect(text, isNot(contains('0%')));
    });

    test('⭐ O52: tvaroh 8 úspěch / 2 neúspěch / 5 nelze posoudit ⇒ 80 %', () {
      const h = HistoryInfo(
        totalOccurrences: 15,
        successful: 8,
        successRatePct: 80.0,
        evaluated: 10,
        nelzePosoudit: 5,
      );
      expect(
        MealInsightCard.textHistorie(h),
        'Historie: 15×, úspěšnost 80 % (5× nelze posoudit)',
      );
    });

    test('⭐ NEW10: 4 zdroje ⇒ 4 texty (ze serveru i náhradní z polí)', () {
      final ze = <String, Map<String, dynamic>>{
        _textBlok: _evidence(),
        _textDen: _evidence(
          hodnota: 1.5,
          zdroj: 'den',
          blok: 'rano',
          duvod: 'blok_malo_korekci',
          text: _textDen,
        ),
        _textRule100: _evidence(
          hodnota: 2.5,
          zdroj: 'rule_100',
          pocet: null,
          duvod: 'bez_vlastniho_isf',
          text: _textRule100,
        ),
        _textRucni: _evidence(
          hodnota: 3.0,
          zdroj: 'rucni',
          pocet: null,
          duvod: 'vypocteny_malo_korekci',
          text: _textRucni,
        ),
      };
      for (final entry in ze.entries) {
        final e = IsfEvidence.fromJson(entry.value);
        expect(
          MealInsightCard.textIsfNaKarte(e),
          '📐 Počítáno s ${entry.key}',
        );
      }
      // Server bez `text` ⇒ appka si text složí z polí.
      String slozeny(Map<String, dynamic> j) =>
          IsfEvidence.fromJson(j..remove('text')).popis!;
      expect(slozeny(_evidence()), 'ISF 1,7 (večer, z 22 korekcí)');
      expect(
        slozeny(_evidence(hodnota: 1.5, zdroj: 'den', pocet: 22)),
        'ISF 1,5 (celodenní, z 22 korekcí)',
      );
      expect(
        slozeny(_evidence(hodnota: 2.5, zdroj: 'rule_100', pocet: null)),
        'ISF 2,5 (100 ÷ denní dávka — vlastní zatím není)',
      );
      expect(
        slozeny(_evidence(hodnota: 3.0, zdroj: 'rucni', pocet: null)),
        'ISF 3,0 (ruční)',
      );
      expect(
        slozeny(_evidence(hodnota: 1.68, zdroj: 'blok', pocet: 7)),
        'ISF 1,68 (večer, z 7 korekcí)',
      );
    });

    test('NEW11: payload voleb přesně podle kontraktu V2c-B', () {
      final n = IsfManualNesouhlas.fromJson(_nesouhlas())!;
      expect(
        isfNesouhlasPayload(IsfNesouhlasVolba.smazat, n),
        <String, dynamic>{'isf_manual': null},
      );
      expect(
        isfNesouhlasPayload(IsfNesouhlasVolba.nechat, n),
        <String, dynamic>{
          'data_source_preferences': <String, dynamic>{
            'isf_nesouhlas_nechat': <String, dynamic>{
              'rucni': 3.0,
              'vypocteny': 2.1,
            },
          },
        },
      );
      expect(isfNesouhlasPayload(IsfNesouhlasVolba.upravit, n), isNull);
      // Server text chybí ⇒ náhradní věta s čísly.
      expect(
        IsfManualNesouhlas.fromJson(_nesouhlas(text: null))!.popis,
        _textNesouhlas,
      );
    });

    test('⭐ O30: iob_strop je v `warnings` jen jednou vidět (box u čísla)', () {
      final r = BolusSuggestionResponse.fromJson(
        _json(
          davka: 4.0,
          iobStrop: <String, dynamic>{
            'iob': 12.0,
            'davka_bez_stropu': 6.0,
            'davka_se_stropem': 4.0,
            'strop_u': 16.0,
            'na_strope': false,
            'text': _textStrop,
          },
          warnings: const <String>[_textStrop, _textKombIob, _textVysokyIob],
        ),
      );
      // Dnes: drobný seznam ukáže všechna tři varování (a box není).
      expect(MealInsightCard.varovaniKZobrazeni(r), [_textVysokyIob]);
      // Bez stropu se nic nefiltruje navíc (kombIOB hláška zůstává).
      final bez = BolusSuggestionResponse.fromJson(
        _json(warnings: const <String>[_textKombIob]),
      );
      expect(MealInsightCard.varovaniKZobrazeni(bez), [_textKombIob]);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // Karta návrhu nad skutečnou (paměťovou) DB + mock API
  // ═══════════════════════════════════════════════════════════════════════
  group('Karta návrhu V2c-M', () {
    late AppDatabase db;
    late MockBolusApi api;
    late MockProfileRepository profil;
    late BolusSuggestionResponse odpoved;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      IsfNesouhlasRegistr.vymazat();
      // 🟡 U6-F1 (K-U6-1, majitel 13. 10. 2026, varianta A): „Počítáno
      // s ISF" je VŽDY vidět, i se sbaleným rozpisem ⇒ tyhle testy běží ve
      // VÝCHOZÍM (sbaleném) stavu a dokazují, že řádek ISF (NEW10), týdenní
      // změna (NEW12), strop (O30), historie (O49 / O52) i dialog (NEW11)
      // jsou vidět bez rozbalení. Žádný test v téhle skupině nehlídá rovnici
      // ani rozpis (ten hlídá rozpis_vypoctu_u6_7_2026_10_13_test.dart).
      // U6-7 (95e694d2) tu měl dočasně `true`.
      RozpisVypoctuStore.zobrazitAutomaticky.value = false;
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      profil = MockProfileRepository();
      when(() => profil.updateProfile(any()))
          .thenAnswer((_) async => <String, dynamic>{});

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
      GetIt.instance.registerSingleton<ProfileRepository>(profil);

      // Čerstvé CGM — bez něj kalkulačka návrh nedá (freshness guard).
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        zdroj: 'dexcom_share',
        hodnota: 6.0,
        pred: const Duration(minutes: 2),
      );
    });

    tearDown(() async {
      IsfNesouhlasRegistr.vymazat();
      RozpisVypoctuStore.zobrazitAutomaticky.value = RozpisVypoctuStore.vychozi;
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> dokresli(WidgetTester tester) async {
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      // Dialog (post-frame) + jeho animace.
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
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30),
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

    Future<void> prepocitat(
      WidgetTester tester,
      BolusCalculatorCubit cubit,
    ) async {
      await tester.runAsync(cubit.prepocitat);
      await dokresli(tester);
    }

    // ── NEW10 ────────────────────────────────────────────────────────────
    testWidgets(
        '⭐ NEW10: korekce 0 U ⇒ „Počítáno s ISF 1,7 (večer, z 22 korekcí)" '
        'je vidět (dnes jen „ISF 1.7, computed" a jen při korekci ≠ 0)',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(evidence: _evidence()),
      );
      final cubit = await pumpCard(tester);

      expect(cubit.state, isA<BolusCalcReady>());
      expect(find.byKey(const Key('bolus_isf_evidence')), findsOneWidget);
      expect(find.text('📐 Počítáno s $_textBlok'), findsOneWidget);
      expect(find.textContaining('computed'), findsNothing);
      await tester.runAsync(cubit.close);
    });

    testWidgets('⭐ NEW10: 4 zdroje ⇒ 4 texty přímo na kartě', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(evidence: _evidence()),
      );
      final cubit = await pumpCard(tester);
      final pripady = <String, Map<String, dynamic>>{
        _textDen: _evidence(hodnota: 1.5, zdroj: 'den', text: _textDen),
        _textRule100: _evidence(
          hodnota: 2.5,
          zdroj: 'rule_100',
          text: _textRule100,
        ),
        _textRucni: _evidence(hodnota: 3.0, zdroj: 'rucni', text: _textRucni),
        _textBlok: _evidence(),
      };
      for (final p in pripady.entries) {
        odpoved = BolusSuggestionResponse.fromJson(_json(evidence: p.value));
        await prepocitat(tester, cubit);
        expect(
          find.text('📐 Počítáno s ${p.key}'),
          findsOneWidget,
          reason: p.key,
        );
      }
      await tester.runAsync(cubit.close);
    });

    testWidgets('starší server bez isf_evidence ⇒ řádek ISF ani dialog nejsou',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(_json());
      final cubit = await pumpCard(tester);
      expect(find.byKey(const Key('bolus_isf_evidence')), findsNothing);
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsNothing);
      expect(find.byKey(const Key('bolus_iob_strop')), findsNothing);
      expect(find.text('3,0 U'), findsWidgets); // Z5: čárka
      await tester.runAsync(cubit.close);
    });

    // ── NEW11 ────────────────────────────────────────────────────────────
    testWidgets(
        '⭐ NEW11 (K5-2): ruční 3,0 × vypočtený 2,1 ⇒ dialog 1×; „nechat" '
        'uloží dvojici; znovu jen při nové změně', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(evidence: _evidence(nesouhlas: _nesouhlas())),
      );
      final cubit = await pumpCard(tester);

      // Dnes: karta `isf_evidence` nečte ⇒ žádný dialog.
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsOneWidget);
      expect(find.text(_textNesouhlas), findsOneWidget);
      expect(find.byKey(const Key('isf_nesouhlas_smazat')), findsOneWidget);
      expect(find.byKey(const Key('isf_nesouhlas_upravit')), findsOneWidget);

      await tester.tap(find.byKey(const Key('isf_nesouhlas_nechat')));
      await dokresli(tester);
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsNothing);
      final ulozeno =
          verify(() => profil.updateProfile(captureAny())).captured.single;
      expect(ulozeno, <String, dynamic>{
        'data_source_preferences': <String, dynamic>{
          'isf_nesouhlas_nechat': <String, dynamic>{
            'rucni': 3.0,
            'vypocteny': 2.1,
          },
        },
      });

      // Přepočet se starou odpovědí (server ještě „chce") ⇒ ⛔ podruhé ne.
      await prepocitat(tester, cubit);
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsNothing);

      // Server už ví „nechat" ⇒ zobrazit_dialog false ⇒ nic.
      odpoved = BolusSuggestionResponse.fromJson(
        _json(evidence: _evidence(nesouhlas: _nesouhlas(zobrazit: false))),
      );
      await prepocitat(tester, cubit);
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsNothing);

      // Nová změna (vypočtený se pohnul na 1,8) ⇒ dialog znovu.
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          evidence: _evidence(
            nesouhlas: _nesouhlas(vypocteny: 1.8, text: null),
          ),
        ),
      );
      await prepocitat(tester, cubit);
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsOneWidget);
      expect(find.textContaining('vychází 1,8'), findsOneWidget);
      await tester.tap(find.byKey(const Key('isf_nesouhlas_nechat')));
      await dokresli(tester);
      await tester.runAsync(cubit.close);
    });

    testWidgets('NEW11: „smazat ruční" ⇒ PUT /profile {"isf_manual": null}',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(evidence: _evidence(nesouhlas: _nesouhlas())),
      );
      final cubit = await pumpCard(tester);
      await tester.tap(find.byKey(const Key('isf_nesouhlas_smazat')));
      await dokresli(tester);
      final ulozeno =
          verify(() => profil.updateProfile(captureAny())).captured.single;
      expect(ulozeno, <String, dynamic>{'isf_manual': null});
      // Dávka se v telefonu nemění.
      expect((cubit.state as BolusCalcReady).editedDose, 3.0);
      await tester.runAsync(cubit.close);
    });

    testWidgets('NEW11: zobrazit_dialog false ⇒ dialog se neukáže',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(evidence: _evidence(nesouhlas: _nesouhlas(zobrazit: false))),
      );
      final cubit = await pumpCard(tester);
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsNothing);
      verifyNever(() => profil.updateProfile(any()));
      await tester.runAsync(cubit.close);
    });

    // ── NEW12 ────────────────────────────────────────────────────────────
    testWidgets('⭐ NEW12: ISF za týden 1,5 → 1,1 ⇒ informativní řádek',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          evidence: _evidence(
            zmena: <String, dynamic>{
              'predtim': 1.5,
              'ted': 1.1,
              'zmena_pct': -26.7,
              'blok': 'rano',
              'text': _textZmena,
            },
          ),
        ),
      );
      final cubit = await pumpCard(tester);
      expect(find.byKey(const Key('bolus_isf_zmena_tydne')), findsOneWidget);
      expect(find.text('ℹ️ $_textZmena'), findsOneWidget);
      // Jen informace — dávka ze serveru beze změny.
      expect((cubit.state as BolusCalcReady).editedDose, 3.0);
      await tester.runAsync(cubit.close);
    });

    // ── O30 A ────────────────────────────────────────────────────────────
    testWidgets(
        '⭐ O30 A: TDD 40, IOB 12, potřeba 6 ⇒ předvyplněno 4,0 U + VÝRAZNÉ '
        'varování u čísla, jen jednou', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          davka: 4.0,
          evidence: _evidence(),
          iobStrop: <String, dynamic>{
            'iob': 12.0,
            'davka_bez_stropu': 6.0,
            'davka_se_stropem': 4.0,
            'strop_u': 16.0,
            'na_strope': false,
            'text': _textStrop,
            'reason': null,
          },
          warnings: const <String>[_textStrop, _textKombIob, _textVysokyIob],
        ),
      );
      final cubit = await pumpCard(tester);

      expect((cubit.state as BolusCalcReady).editedDose, 4.0);
      expect(find.text('4,0 U'), findsWidgets); // Z5: čárka
      // Dnes: žádný box, text jen drobně šedě v seznamu varování.
      expect(find.byKey(const Key('bolus_iob_strop')), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(const Key('bolus_iob_strop')),
          matching: find.text(desetinnaCarkaVTextu(_textStrop, 'cs')),
        ),
        findsOneWidget,
      );
      // ⛔ Dvakrát ne: text stropu i „IOB + davka by prekrocily…" jen v boxu.
      expect(find.text(desetinnaCarkaVTextu(_textStrop, 'cs')), findsOneWidget);
      expect(find.text(_textKombIob), findsNothing);
      expect(find.text(_textVysokyIob), findsOneWidget);
      expect(find.textContaining('16,0 U = 40 % denní dávky'), findsOneWidget);
      // Kladná dávka ⇒ žádné „0 U na stropu", žádná výzva k jídlu.
      expect(find.byKey(const Key('bolus_iob_na_strope')), findsNothing);
      expect(find.textContaining('Sněz'), findsNothing);
      await tester.runAsync(cubit.close);
    });

    testWidgets(
        '⭐ O30 A: IOB 17 ⇒ „0 U — aktivní inzulin je na stropu" + varování, '
        '⛔ bez výzvy k jídlu a bez „další inzulin není potřeba"',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          davka: 0.0,
          evidence: _evidence(),
          reason: _textNaStrope,
          iobStrop: <String, dynamic>{
            'iob': 17.0,
            'davka_bez_stropu': 3.0,
            'davka_se_stropem': 0.0,
            'strop_u': 16.0,
            'na_strope': true,
            'text': _textStrop17,
            'reason': _textNaStrope,
          },
          warnings: const <String>[_textStrop17],
        ),
      );
      final cubit = await pumpCard(tester);

      expect(cubit.state, isA<BolusCalcReady>());
      expect(find.text('0,0 U'), findsWidgets); // Z5: čárka
      // Dnes: holé „0.0 U" bez důvodu, varování drobně šedě.
      expect(find.byKey(const Key('bolus_iob_na_strope')), findsOneWidget);
      expect(find.text(_textNaStrope), findsOneWidget);
      expect(find.byKey(const Key('bolus_iob_strop')), findsOneWidget);
      expect(find.text(desetinnaCarkaVTextu(_textStrop17, 'cs')), findsOneWidget);
      expect(find.byKey(const Key('bolus_zero_dose_reason')), findsNothing);
      expect(find.text(kBolusZeroDoseFallback), findsNothing);
      expect(find.textContaining('Snězte'), findsNothing);
      await tester.runAsync(cubit.close);
    });

    // ── O49 ──────────────────────────────────────────────────────────────
    testWidgets(
        '⭐ O49: burrito 1 podání, historie −1 U ⇒ poznámka u „Z historie", '
        '⛔ bez výzvy k jídlu, dávka 3,0 U z gramů', (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          evidence: _evidence(),
          midi: <String, dynamic>{
            'dose': 0.0,
            'count': 1,
            'informativni': true,
            'min_podani': 3,
            'zaporna_potreba_u': -1.0,
          },
        ),
      );
      final cubit = await pumpCard(tester);

      expect(find.byKey(const Key('bolus_zalozka_historie')), findsOneWidget);
      // Dnes: klíč se nečte ⇒ poznámka chybí.
      expect(find.byKey(const Key('bolus_historie_zaporna')), findsOneWidget);
      expect(find.textContaining('Z historie by vyšlo -1,0 U'), findsOneWidget);
      expect((cubit.state as BolusCalcReady).editedDose, 3.0);
      expect(find.textContaining('Snězte'), findsNothing);
      await tester.runAsync(cubit.close);
    });

    // ── O52 ──────────────────────────────────────────────────────────────
    testWidgets('⭐ O52: jen „nelze posoudit" ⇒ karta „nevyhodnoceno", ne 0 %',
        (tester) async {
      odpoved = BolusSuggestionResponse.fromJson(
        _json(
          history: <String, dynamic>{
            'total_occurrences': 5,
            'successful': 0,
            'success_rate_pct': null,
            'evaluated': 0,
            'nelze_posoudit': 5,
          },
        ),
      );
      final cubit = await pumpCard(tester);
      // Dnes: „Historie: 5×, úspěšnost 0%".
      expect(
        find.text('Historie: 5×, nevyhodnoceno (5× nelze posoudit)'),
        findsOneWidget,
      );
      expect(find.textContaining('úspěšnost 0'), findsNothing);
      await tester.runAsync(cubit.close);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // NEW11 — hlídač samostatně: „upravit" otevře profil a přepočítá
  // ═══════════════════════════════════════════════════════════════════════
  group('NEW11 IsfNesouhlasHlidac', () {
    setUp(IsfNesouhlasRegistr.vymazat);
    tearDown(IsfNesouhlasRegistr.vymazat);

    testWidgets('„upravit" ⇒ profil + přepočet, nic se neukládá',
        (tester) async {
      final n = IsfManualNesouhlas.fromJson(_nesouhlas())!;
      var otevreno = 0;
      var prepocet = 0;
      final ulozeno = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: IsfNesouhlasHlidac(
              nesouhlas: n,
              ulozProfil: (pole) async {
                ulozeno.add(pole);
              },
              otevritProfil: (_) async {
                otevreno++;
              },
              poUprave: () {
                prepocet++;
              },
              child: const Text('karta'),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsOneWidget);

      await tester.tap(find.byKey(const Key('isf_nesouhlas_upravit')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(otevreno, 1);
      expect(prepocet, 1);
      expect(ulozeno, isEmpty);
      expect(find.byKey(const Key('isf_nesouhlas_dialog')), findsNothing);
    });

    testWidgets('uložení selže ⇒ hláška a příště se zeptá znovu',
        (tester) async {
      final n = IsfManualNesouhlas.fromJson(_nesouhlas())!;
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: IsfNesouhlasHlidac(
              nesouhlas: n,
              ulozProfil: (_) async => throw Exception('offline'),
              child: const Text('karta'),
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      await tester.tap(find.byKey(const Key('isf_nesouhlas_nechat')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.textContaining('nepodařilo uložit'), findsOneWidget);
      expect(IsfNesouhlasRegistr.smiUkazat(n), isTrue);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // NEW08 — nápověda „Priorita ISF" (Nastavení + profil)
  // ═══════════════════════════════════════════════════════════════════════
  group('NEW08 nápověda Priorita ISF', () {
    // PA-P3a (l10n): texty nápovědy se přesunuly do `app_cs.arb`
    // (`settingsBolusMethodIsfPriority`, `profileIsfHelpBody`). Hlídá se
    // TOTÉŽ pořadí v cs textu + že zdroják ten klíč opravdu používá.
    Map<String, dynamic> arbCs() => jsonDecode(
          File('lib/l10n/app_cs.arb').readAsStringSync(),
        ) as Map<String, dynamic>;

    test('⭐ Nastavení: nové pořadí K5-2, „1. Ruční" už není první', () {
      final zdroj = _dekoduj(
        File('lib/presentation/pages/settings/settings_page.dart')
            .readAsStringSync(),
      );
      expect(zdroj, contains('l10n.settingsBolusMethodIsfPriority'));
      expect(zdroj, isNot(contains("'Priorita ISF:\\n'")));
      final isf = arbCs()['settingsBolusMethodIsfPriority'] as String;
      expect(isf, startsWith('Priorita ISF:\n'));
      // Dnes: „1. Ruční (od lékaře)\n2. Vypočítaný z historie…".
      expect(isf, isNot(contains('\n1. Ruční')));
      final vypocteny = isf.indexOf('1. Vypočtený z vašich korekcí');
      final celodenni = isf.indexOf('2. Vypočtený celodenní');
      final rucni = isf.indexOf('3. Ruční (od lékaře) — jen když je zadaný');
      final tdd = isf.indexOf('4. 100 ÷ denní dávka');
      expect(vypocteny, greaterThanOrEqualTo(0));
      expect(celodenni, greaterThan(vypocteny));
      expect(rucni, greaterThan(celodenni));
      expect(tdd, greaterThan(rucni));
      expect(isf, contains('jen zmenšit'));
    });

    test('profil: nápověda ISF už neříká „Ruční > Z historie"', () {
      final zdroj = _dekoduj(
        File('lib/presentation/pages/profile/profile_page.dart')
            .readAsStringSync(),
      );
      expect(zdroj, contains('l10n.profileIsfHelpBody'));
      final help = arbCs()['profileIsfHelpBody'] as String;
      expect(zdroj, isNot(contains("'Priorita: Ruční > Z historie")));
      expect(help, isNot(contains('Priorita: Ruční > Z historie')));
      expect(help, contains('ruční (jen když je zadaný)'));
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // V2a-5 / O34 — trend z neregistrovaného CGM zdroje bez ručních měření
  // ═══════════════════════════════════════════════════════════════════════
  group('V2a-5 trend bez ručních měření a kalibrací', () {
    late AppDatabase db;
    late MockBolusApi api;
    Map<Symbol, dynamic> pozadavek = const {};

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      pozadavek = const {};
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
        pozadavek = Map<Symbol, dynamic>.from(invocation.namedArguments);
        return BolusSuggestionResponse.fromJson(_json());
      });
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> spocitej() async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 30);
      expect(cubit.state, isA<BolusCalcReady>());
      await cubit.close();
    }

    test(
        '⭐ 2 CGM body (neregistrovaný zdroj, 8,0 → 8,0) + 1 ruční 9,5 '
        '⇒ trend jen z CGM = stable, 0,0 (dnes rising ~0,17)', () async {
      await _vlozGlykemii(
        db,
        uuid: 'ns-1',
        zdroj: 'nightscout',
        hodnota: 8.0,
        pred: const Duration(minutes: 10),
      );
      await _vlozGlykemii(
        db,
        uuid: 'ns-2',
        zdroj: 'nightscout',
        hodnota: 8.0,
        pred: const Duration(minutes: 5),
      );
      await _vlozGlykemii(
        db,
        uuid: 'glu-1',
        zdroj: 'manual',
        hodnota: 9.5,
        pred: const Duration(minutes: 1),
      );

      await spocitej();
      // Rozdíl 1,5 < 2,0 ⇒ bez konfliktu, počítá se z CGM 8,0.
      expect(pozadavek[#currentCgm], 8.0);
      // Dnes: řada = 8,0 (−10) … 9,5 (−1) ⇒ (9,5 − 8,0) / 9 min ⇒ rising.
      expect(pozadavek[#currentTrend], 'stable');
      expect(pozadavek[#currentTrendRate], 0.0);
    });

    test('⭐ kalibrace neregistrovaného zdroje do trendu nepatří', () async {
      await _vlozGlykemii(
        db,
        uuid: 'ns-cal',
        zdroj: 'nightscout',
        hodnota: 5.0,
        pred: const Duration(minutes: 20),
        kalibrace: true,
      );
      await _vlozGlykemii(
        db,
        uuid: 'ns-1',
        zdroj: 'nightscout',
        hodnota: 8.0,
        pred: const Duration(minutes: 10),
      );
      await _vlozGlykemii(
        db,
        uuid: 'ns-2',
        zdroj: 'nightscout',
        hodnota: 8.0,
        pred: const Duration(minutes: 5),
      );

      await spocitej();
      // Dnes: řada začíná kalibrací 5,0 (−20) ⇒ (8,0 − 5,0) / 15 ⇒ rising.
      expect(pozadavek[#currentTrend], 'stable');
      expect(pozadavek[#currentTrendRate], 0.0);
    });

    test('kontrola: skutečně stoupající CGM (neregistrovaný) ⇒ rising',
        () async {
      await _vlozGlykemii(
        db,
        uuid: 'ns-1',
        zdroj: 'nightscout',
        hodnota: 7.0,
        pred: const Duration(minutes: 10),
      );
      await _vlozGlykemii(
        db,
        uuid: 'ns-2',
        zdroj: 'nightscout',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
      await spocitej();
      expect(pozadavek[#currentTrend], 'rising');
      expect((pozadavek[#currentTrendRate] as double) > 0.03, isTrue);
    });

    test(
        '⭐ O82 b: kalibrace z prstu 6,5 (před 2 min) není aktuální CGM '
        '⇒ počítá se se senzorem 9,0 (před 12 min)', () async {
      await _vlozGlykemii(
        db,
        uuid: 'ns-1',
        zdroj: 'nightscout',
        hodnota: 9.0,
        pred: const Duration(minutes: 12),
      );
      await _vlozGlykemii(
        db,
        uuid: 'ns-cal',
        zdroj: 'nightscout',
        hodnota: 6.5,
        pred: const Duration(minutes: 2),
        kalibrace: true,
      );

      await spocitej();
      // Dnes: smyčka v `_resolveCurrentReading` vezme nejnovější řádek, který
      // není `manual` ⇒ kalibraci 6,5 jako „čerstvé CGM".
      expect(pozadavek[#currentCgm], 9.0);
    });

    test('jeRadekCgmProTrend: manual ne, kalibrace ne, CGM ano', () async {
      await _vlozGlykemii(
        db,
        uuid: 'a',
        zdroj: 'nightscout',
        hodnota: 8.0,
        pred: const Duration(minutes: 3),
      );
      await _vlozGlykemii(
        db,
        uuid: 'b',
        zdroj: 'manual',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
      await _vlozGlykemii(
        db,
        uuid: 'c',
        zdroj: 'nightscout',
        hodnota: 8.0,
        pred: const Duration(minutes: 1),
        kalibrace: true,
      );
      final rows = await db.glucoseReadingDao.getByTimeRange(
        from: DateTime.now().subtract(const Duration(minutes: 10)),
        to: DateTime.now(),
      );
      final vysledek = {
        for (final r in rows)
          r.localUuid: BolusCalculatorCubit.jeRadekCgmProTrend(r),
      };
      expect(vysledek, {'a': true, 'b': false, 'c': false});
    });
  });
}
