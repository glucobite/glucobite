// ⭐ B10 (medicínský audit 2026-10, kolo 10 „O9 ano") — kalkulačka korekce
// bez jídla: tlačítko „Korekce", stránka, API klient, cubit.
//
// Rozhodnutí majitele (NOC-OTAZKY, vše podle doporučení):
//   • A3/A4 — výpočet jen na serveru (sdílená `korekcni_cast`), stejné
//     pojistky; stará CGM / nejistý aktivní inzulin ⇒ „nevím" bez čísla.
//   • B12 — tlačítko i při skryté kartě aktivního inzulinu (pod CGM).
//   • B14 — „0 U — další inzulin není potřeba" bez výzvy k sacharidům.
//   • B15 — potvrzení přes stávající `/confirm`.
//   • B17 — trend stejnou funkcí `_computeTrend` jako kalkulačka k jídlu.
// Modelová situace: cíl 5,8, ISF 1,0, IOB 1,5, CGM 8,0 ⇒ 0,7 U ⇒ na pero
// „méně než 1 U".
//
// DNES SPADNE → PO OPRAVĚ PROJDE: `KorekceOdpoved`, `korekceRozpadText`,
// `loadKorekce`, `KorekceObsah` ani `KorekceTlacitko` před B10 neexistují.
//
//     cd mobile && flutter test test/presentation/kalkulacka_korekce_b10_2026_10_02_test.dart
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/korekce/korekce_page.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

/// Odpověď `/korekce` v tvaru backendu (B10).
Map<String, dynamic> _json({
  String stav = 'davka',
  double? davka = 0.7,
  double korekce = 2.2,
  double korekceBezG9 = 2.2,
  double iobAdj = -1.5,
  double trend = 0.0,
  double vypocet = 0.7,
  String? vysvetleni,
  String? reason,
  bool noMore = false,
  String confidence = 'high',
  String? message,
  Map<String, dynamic>? naPero,
  List<Map<String, dynamic>> upozorneni = const <Map<String, dynamic>>[],
  bool eatCarbs = false,
  bool iobUncertain = false,
}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': davka == null ? null : 999,
    'druh': 'korekce',
    'stav': stav,
    'suggested_dose': davka,
    'message': message,
    'reason': reason,
    'vysvetleni': vysvetleni,
    'no_more_insulin_needed': noMore,
    'eat_carbs_instead': eatCarbs,
    if (eatCarbs) 'recommended_carbs_g': 15,
    'iob_strop': null,
    'breakdown': <String, dynamic>{
      'correction': korekce,
      'correction_bez_g9': korekceBezG9,
      'iob_adjustment': iobAdj,
      'trend_adjustment': trend,
      'vypocet': vypocet,
      'guardrails_applied': <String>[],
      'target_cgm': 5.8,
      'isf': 1.0,
      'iob_total': 1.5,
    },
    'cgm_stale': false,
    'dose_limited': <String, dynamic>{
      'limited': false,
      'adjusted': false,
      'warned': false,
      'changed': false,
      'severity': 'none',
      'events': <dynamic>[],
      'message': null,
    },
    'iob_authority_uncertain': iobUncertain,
    'iob_authority_reason': iobUncertain ? 'Možná nesynchronizovaná dávka' : null,
    'server_ledger_behind': iobUncertain,
    'confidence': confidence,
    'warnings': <String>['Orientacni doporuceni — konzultujte s lekarem.'],
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 5)).toIso8601String(),
    'upozorneni_korekce': upozorneni,
    'na_pero': naPero ??
        <String, dynamic>{
          'krok_u': 1.0,
          'navrh': <String, dynamic>{
            'celkem_u': 0.7,
            'krok_u': 1.0,
            'stav': 'mene_nez_krok',
            'davka_u': null,
            'dolu': false,
            'duvody': <String>[],
            'text': 'Méně než 1 U — pero dá nejméně 1 U. Rozhodni sám '
                '(klidně 0).',
            'poznamka': null,
          },
          'z_historie': null,
          'z_gramu': null,
        },
  };
}

Future<void> _vlozGlykemii(
  AppDatabase db, {
  required String uuid,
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
      source: 'dexcom_share',
      isCalibration: const Value(false),
      createdAtLocal: now,
      updatedAtLocal: now,
    ),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('KorekceOdpoved + rozpad (B10)', () {
    test('modelová situace 0,7 U — stav, rozpad, na pero_2026_10_02', () {
      final o = KorekceOdpoved.fromJson(_json());
      expect(o.stav, KorekceStav.davka);
      expect(o.maCislo, isTrue);
      expect(o.navrh.suggestedDose, 0.7);
      expect(o.vypocet, 0.7);
      expect(o.korekceBezG9, 2.2);
      expect(o.navrh.breakdown!.correction, 2.2);
      expect(o.navrh.breakdown!.iobAdjustment, -1.5);
      expect(o.navrh.hasSuggestion, isTrue);
      expect(o.navrh.naPero!.navrh!.stav, 'mene_nez_krok');
      expect(o.navrh.naPero!.navrh!.davkaU, isNull);
    });

    test('neznámý stav = bez čísla (DK11)_2026_10_02', () {
      final j = _json()..remove('stav');
      final o = KorekceOdpoved.fromJson(j);
      expect(o.stav, KorekceStav.nevimIsf);
      expect(o.maCislo, isFalse);
    });

    test('rozpad korekce − aktivní ± trend = celkem_2026_10_02', () {
      const slova = (korekce: 'korekce', aktivni: 'aktivní', trend: 'trend');
      expect(
        korekceRozpadText(
          korekce: 2.2,
          iobOdecet: -1.5,
          trend: 0.0,
          celkem: 0.7,
          slova: slova,
        ),
        'korekce 2.2 − aktivní 1.5 = 0.7 U',
      );
      expect(
        korekceRozpadText(
          korekce: 4.4,
          iobOdecet: 0.0,
          trend: -0.5,
          celkem: 3.9,
          slova: slova,
        ),
        'korekce 4.4 − aktivní 0.0 − trend 0.5 = 3.9 U',
      );
      expect(
        korekceRozpadText(
          korekce: 3.2,
          iobOdecet: 0.0,
          trend: 0.5,
          celkem: 3.7,
          slova: slova,
        ),
        'korekce 3.2 − aktivní 0.0 + trend 0.5 = 3.7 U',
      );
    });
  });

  group('BolusCalculatorCubit.loadKorekce (B10)', () {
    late AppDatabase db;
    late MockBolusApi api;
    late Map<String, dynamic> odpoved;

    Future<KorekceOdpoved> korekceVolani() => api.korekce(
          currentCgm: any(named: 'currentCgm'),
          currentIob: any(named: 'currentIob'),
          currentTrend: any(named: 'currentTrend'),
          currentTrendRate: any(named: 'currentTrendRate'),
          currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
          cgmFresh: any(named: 'cgmFresh'),
          clientUnsyncedIob: any(named: 'clientUnsyncedIob'),
          clientDoseCount5h: any(named: 'clientDoseCount5h'),
          clientMaxDoseTs: any(named: 'clientMaxDoseTs'),
          penStepU: any(named: 'penStepU'),
        );

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      odpoved = _json();
      when(korekceVolani)
          .thenAnswer((_) async => KorekceOdpoved.fromJson(odpoved));
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    BolusCalculatorCubit novyCubit() => BolusCalculatorCubit(
          api: api,
          glucoseDao: db.glucoseReadingDao,
          insulinDao: db.insulinDoseDao,
        );

    test('čerstvá CGM ⇒ návrh s korekcí, trend z _computeTrend_2026_10_02',
        () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
      final cubit = novyCubit();
      await cubit.loadKorekce();
      final s = cubit.state;
      expect(s, isA<BolusCalcReady>());
      final r = s as BolusCalcReady;
      expect(r.korekce, isNotNull);
      expect(r.korekce!.stav, KorekceStav.davka);
      // ⛔ Předvyplněná = přesná dávka ze serveru, ne „na pero" (A13).
      expect(r.editedDose, 0.7);
      expect(r.currentCgm, 8.0);
      // Jeden bod ⇒ `_computeTrend` dá „stable" / 0,0 (stejně jako u jídla).
      final volani = verify(
        () => api.korekce(
          currentCgm: captureAny(named: 'currentCgm'),
          currentIob: any(named: 'currentIob'),
          currentTrend: captureAny(named: 'currentTrend'),
          currentTrendRate: captureAny(named: 'currentTrendRate'),
          currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
          cgmFresh: captureAny(named: 'cgmFresh'),
          clientUnsyncedIob: any(named: 'clientUnsyncedIob'),
          clientDoseCount5h: any(named: 'clientDoseCount5h'),
          clientMaxDoseTs: any(named: 'clientMaxDoseTs'),
          penStepU: any(named: 'penStepU'),
        ),
      )..called(1);
      expect(volani.captured, <dynamic>[8.0, 'stable', 0.0, true]);
      await cubit.close();
    });

    test('stará CGM ⇒ „nevím", server se nevolá_2026_10_02', () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-old',
        hodnota: 9.0,
        pred: const Duration(minutes: 30),
      );
      final cubit = novyCubit();
      await cubit.loadKorekce();
      expect(cubit.state, isA<BolusCalcStaleCgm>());
      verifyNever(korekceVolani);
      await cubit.close();
    });

    test('server: nejistý aktivní inzulin ⇒ bez čísla_2026_10_02', () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        hodnota: 10.0,
        pred: const Duration(minutes: 2),
      );
      odpoved = _json(
        stav: 'nevim_iob',
        davka: null,
        confidence: 'insufficient',
        iobUncertain: true,
      );
      final cubit = novyCubit();
      await cubit.loadKorekce();
      expect(cubit.state, isA<BolusCalcIobUnsynced>());
      await cubit.close();
    });

    test('server: hypo ⇒ ošetři hypo, žádný inzulin_2026_10_02', () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        hodnota: 3.6,
        pred: const Duration(minutes: 2),
      );
      odpoved = _json(stav: 'hypo', davka: 0.0, eatCarbs: true);
      final cubit = novyCubit();
      await cubit.loadKorekce();
      final s = cubit.state;
      expect(s, isA<BolusCalcEatCarbs>());
      expect((s as BolusCalcEatCarbs).recommendedCarbsG, 15);
      await cubit.close();
    });

    test('server: chybí ISF ⇒ důvod ze serveru_2026_10_02', () async {
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        hodnota: 10.0,
        pred: const Duration(minutes: 2),
      );
      odpoved = _json(
        stav: 'nevim_isf',
        davka: null,
        confidence: 'insufficient',
        message: '❔ Nevím — chybí citlivost na inzulin (ISF).',
      );
      final cubit = novyCubit();
      await cubit.loadKorekce();
      final s = cubit.state;
      expect(s, isA<BolusCalcNoData>());
      expect((s as BolusCalcNoData).message, startsWith('❔ Nevím'));
      await cubit.close();
    });
  });

  group('Stránka kalkulačky korekce (B10)', () {
    late AppDatabase db;
    late MockBolusApi api;
    late Map<String, dynamic> odpoved;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      when(
        () => api.korekce(
          currentCgm: any(named: 'currentCgm'),
          currentIob: any(named: 'currentIob'),
          currentTrend: any(named: 'currentTrend'),
          currentTrendRate: any(named: 'currentTrendRate'),
          currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
          cgmFresh: any(named: 'cgmFresh'),
          clientUnsyncedIob: any(named: 'clientUnsyncedIob'),
          clientDoseCount5h: any(named: 'clientDoseCount5h'),
          clientMaxDoseTs: any(named: 'clientMaxDoseTs'),
          penStepU: any(named: 'penStepU'),
        ),
      ).thenAnswer((_) async => KorekceOdpoved.fromJson(odpoved));
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      await _vlozGlykemii(
        db,
        uuid: 'dex-1',
        hodnota: 8.0,
        pred: const Duration(minutes: 2),
      );
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<BolusCalculatorCubit> pumpObsah(WidgetTester tester) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(cubit.loadKorekce);
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: BlocProvider<BolusCalculatorCubit>.value(
              value: cubit,
              child: const KorekceObsah(),
            ),
          ),
        ),
      );
      await tester.pump();
      return cubit;
    }

    testWidgets('modelová situace: 0.7 U, méně než 1 U, rozpad, B9_2026_10_02',
        (tester) async {
      odpoved = _json(
        upozorneni: <Map<String, dynamic>>[
          <String, dynamic>{
            'kod': 'N1',
            'jidlo_v': DateTime.now()
                .subtract(const Duration(hours: 2))
                .toUtc()
                .toIso8601String(),
            'text': 'x',
          },
          <String, dynamic>{'kod': 'N3', 'iob_u': 1.5, 'text': 'y'},
        ],
      );
      final cubit = await pumpObsah(tester);
      expect(find.text('0,7 U'), findsOneWidget); // Z5: čárka
      expect(find.textContaining('Méně než 1 U'), findsOneWidget);
      expect(
        find.text('korekce 2,2 − aktivní 1,5 = 0,7 U'),
        findsOneWidget,
      );
      expect(find.textContaining('korekční cíl 5,8'), findsOneWidget);
      expect(find.byKey(const Key('upozorneni_korekce_box')), findsOneWidget);
      expect(find.text('Dám si 0,7 U'), findsOneWidget);
      await tester.runAsync(cubit.close);
    });

    testWidgets('0 U pod cílem: důvod, bez tlačítka „Dám si"_2026_10_02',
        (tester) async {
      odpoved = _json(
        stav: 'nula',
        davka: 0.0,
        korekce: -0.1,
        korekceBezG9: -0.1,
        iobAdj: 0.0,
        trend: 0.5,
        vypocet: 0.4,
        noMore: true,
        reason: '0 U — další inzulin není potřeba.',
        vysvetleni: 'Glykémie 5.7 není nad korekčním cílem 5.8 — korekce '
            'není potřeba.',
        naPero: <String, dynamic>{'krok_u': 1.0, 'navrh': null},
      );
      final cubit = await pumpObsah(tester);
      expect(find.byKey(const Key('korekce_davka')), findsOneWidget);
      expect(find.text('0 U'), findsOneWidget);
      expect(find.text('0 U — další inzulin není potřeba.'), findsOneWidget);
      expect(find.byKey(const Key('korekce_vysvetleni')), findsOneWidget);
      expect(find.byKey(const Key('korekce_prijmout')), findsNothing);
      // ⛔ Žádná výzva k sacharidům (B14).
      expect(find.byKey(const Key('korekce_hypo')), findsNothing);
      await tester.runAsync(cubit.close);
    });

    testWidgets('tlačítko „Korekce" na hlavní obrazovce_2026_10_02',
        (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: KorekceTlacitko()),
        ),
      );
      expect(find.byKey(const Key('korekce_tlacitko')), findsOneWidget);
      expect(find.text('Korekce'), findsOneWidget);
    });
  });
}
