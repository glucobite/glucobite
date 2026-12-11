// 🩸 Stránka Korekce (27. 10. 2026, majitel: „ano doplň to i na korekci") —
// ⛔⛔ JEN ZOBRAZENÍ, totéž co karta k jídlu:
//  (1) řádek „Zdroj glykémie: …" (skutečný zdroj z lokální DB),
//  (2) O-6 varování o dávkách v karanténě (korekce odečítá IOB).
//
// DNES SPADNE → PO OPRAVĚ PROJDE: Zkušebna Z2 (27. 10.) — karta „Korekce bez
// jídla" řádek zdroje neměla (jen karta jídla) ani varování o karanténě.
//
//     spustí majitel: .\scripts\gb.ps1 mobil
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/korekce/korekce_page.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/karantena_davky_iob_varovani.dart';

class _MockBolusApi extends Mock implements BolusCalculatorApiClient {}

/// Odpověď `/korekce` v tvaru backendu (B10) — 6.2 U, bez stropů.
Map<String, dynamic> _json() {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 4243,
    'druh': 'korekce',
    'stav': 'davka',
    'suggested_dose': 6.2,
    'message': null,
    'reason': null,
    'vysvetleni': null,
    'no_more_insulin_needed': false,
    'eat_carbs_instead': false,
    'iob_strop': null,
    'breakdown': <String, dynamic>{
      'correction': 6.2,
      'correction_bez_g9': 6.2,
      'iob_adjustment': 0.0,
      'trend_adjustment': 0.0,
      'vypocet': 6.2,
      'guardrails_applied': <String>[],
      'target_cgm': 5.8,
      'isf': 1.0,
      'iob_total': 0.0,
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
    'iob_authority_uncertain': false,
    'iob_authority_reason': null,
    'server_ledger_behind': false,
    'confidence': 'high',
    'warnings': <String>[],
    'generated_at': now.toIso8601String(),
    'expires_at': now.add(const Duration(minutes: 5)).toIso8601String(),
    'upozorneni_korekce': <dynamic>[],
    'na_pero': <String, dynamic>{'krok_u': 1.0, 'navrh': null},
  };
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late _MockBolusApi api;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = _MockBolusApi();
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
    ).thenAnswer((_) async => KorekceOdpoved.fromJson(_json()));
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);
    GetIt.instance.registerSingleton<GlucoseReadingDao>(db.glucoseReadingDao);

    final now = DateTime.now();
    await db.glucoseReadingDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: 'dex-zdroj-1',
        userId: 1,
        value: 12.0,
        timestamp: now.subtract(const Duration(minutes: 2)),
        source: 'dexcom_share',
        isCalibration: const Value(false),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  testWidgets(
      'korekce_ukaze_zdroj_glykemie_a_varovani_karanteny_davka_beze_zmeny'
      '_2026_10_27', (tester) async {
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
    // Řádek zdroje i karanténa čtou DB asynchronně.
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pump();

    expect(find.text('Zdroj glykémie: Dexcom'), findsOneWidget);
    // Varování je zapojené; bez dávek v karanténě se nevykreslí nic.
    expect(find.byType(KarantenaDavkyIobVarovani), findsOneWidget);
    expect(
      find.byKey(const ValueKey<String>('karantena-davky-iob')),
      findsNothing,
    );
    // ⛔ Výpočet beze změny: velké číslo = dávka ze serveru.
    expect(find.text('6,2 U'), findsOneWidget); // Z5: čárka
    expect((cubit.state as BolusCalcReady).editedDose, 6.2);
    await tester.runAsync(cubit.close);
  });
}
