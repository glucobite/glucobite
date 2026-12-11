// ⭐ OPR-1 body 1 a 6 (kontrola noční větve 2. 10. 2026) — stránka Korekce.
//
// Bod 1 (NOC-B10-01): stránka Korekce ukáže totéž co karta k jídlu —
//   • „IOB může být vyšší" při otevřeném záznamu „dávka neznámé velikosti"
//     z pera (Balík P) + poznámku o nenačtených parametrech IOB (B7),
//   • upozornění na nedávnou léčbu hypa („Před 40 min jste léčil(a)…").
//   ⛔ Jen zobrazení — dávka ze serveru i požadavek beze změny.
// Bod 6 (NOC-B10-02): rozpad končí VÝSLEDNOU dávkou; při zásahu stropu
//   krok „→ strop aktivního inzulinu" (G_abs „→ strop 30 U"); číslo před
//   stropem aktivního inzulinu až po klepnutí „Ukázat spočtenou dávku".
//
// DNES SPADNE → PO OPRAVĚ PROJDE: před OPR-1 stránka `PenUnknownIobWarning`
// ani upozornění na léčbu hypa nemá (cubit korekce `recentRescueMinutesAgo`
// nevyplní), rozpad končí „= 2.2 U" a `KorekceStropyRozpadu` neexistuje.
//
//     spustí majitel: .\scripts\gb.ps1 mobil
import 'dart:convert';

import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/pen_unknown_dose_store.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/korekce/korekce_page.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';

class _MockBolusApi extends Mock implements BolusCalculatorApiClient {}

class _MockStorage extends Mock implements FlutterSecureStorage {}

/// Odpověď `/korekce` v tvaru backendu (B10).
Map<String, dynamic> _json({
  String stav = 'davka',
  double davka = 6.2,
  double korekce = 6.2,
  double iobAdj = 0.0,
  double vypocet = 6.2,
  double iobTotal = 0.0,
  Map<String, dynamic>? iobStrop,
  Map<String, dynamic>? doseLimited,
}) {
  final now = DateTime.now();
  return <String, dynamic>{
    'suggestion_id': 4242,
    'druh': 'korekce',
    'stav': stav,
    'suggested_dose': davka,
    'message': null,
    'reason': null,
    'vysvetleni': null,
    'no_more_insulin_needed': false,
    'eat_carbs_instead': false,
    'iob_strop': iobStrop,
    'breakdown': <String, dynamic>{
      'correction': korekce,
      'correction_bez_g9': korekce,
      'iob_adjustment': iobAdj,
      'trend_adjustment': 0.0,
      'vypocet': vypocet,
      'guardrails_applied': <String>[],
      'target_cgm': 5.8,
      'isf': 1.0,
      'iob_total': iobTotal,
    },
    'cgm_stale': false,
    'dose_limited': doseLimited ??
        <String, dynamic>{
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

/// Modelová situace bodu 6: TDD 20 (strop 8 U), IOB 7, CGM 15, cíl 5,8,
/// ISF 1 ⇒ korekce 9,2 − 7,0 = 2,2 U ⇒ strop aktivního inzulinu 1,0 U.
Map<String, dynamic> _jsonStropG2() => _json(
      davka: 1.0,
      korekce: 9.2,
      iobAdj: -7.0,
      vypocet: 2.2,
      iobTotal: 7.0,
      iobStrop: <String, dynamic>{
        'iob': 7.0,
        'davka_bez_stropu': 2.2,
        'davka_se_stropem': 1.0,
        'strop_u': 8.0,
        'na_strope': false,
        'text': '🛑 Strop aktivního inzulinu: 1.0 U. Ještě ti působí 7.0 U '
            'inzulinu.',
        'reason': null,
        'text_odkryti': 'Bez stropu appka spočítala 2.2 U. ⚠️ Toto číslo '
            'nemusí být správné.',
      },
      doseLimited: <String, dynamic>{
        'limited': true,
        'adjusted': false,
        'warned': false,
        'severity': 'critical',
        'original_dose': 2.2,
        'final_dose': 1.0,
        'events': <Map<String, dynamic>>[
          <String, dynamic>{
            'guardrail': 'G2_kombiob_limit',
            'kind': 'cap',
            'from_u': 2.2,
            'to_u': 1.0,
          },
        ],
        'message': '⚠️ Dávku omezil strop aktivního inzulinu (40 % denní '
            'dávky) na 1.0 U.',
      },
    );

const _slova = (korekce: 'korekce', aktivni: 'aktivní', trend: 'trend');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late _MockBolusApi api;
  late Map<String, dynamic> odpoved;
  late Map<String, String> trezor;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = _MockBolusApi();
    odpoved = _json();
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
    when(() => api.stropOdkryt(suggestionId: any(named: 'suggestionId')))
        .thenAnswer((_) async {});
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);

    // Secure storage pro „dávky neznámé velikosti" (Balík P) nad mapou.
    trezor = <String, String>{};
    final storage = _MockStorage();
    when(() => storage.read(key: any(named: 'key')))
        .thenAnswer((inv) async => trezor[inv.namedArguments[#key] as String]);
    when(
      () => storage.write(key: any(named: 'key'), value: any(named: 'value')),
    ).thenAnswer((inv) async {
      trezor[inv.namedArguments[#key] as String] =
          inv.namedArguments[#value] as String;
    });
    PenUnknownDoseStore.storageOverride = storage;

    final now = DateTime.now();
    await db.glucoseReadingDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: 'dex-1',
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
    PenUnknownDoseStore.storageOverride = null;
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
    // PenUnknownIobWarning čte úložiště asynchronně.
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 50));
    });
    await tester.pump();
    return cubit;
  }

  group('OPR-1 bod 1 (NOC-B10-01) — upozornění na stránce Korekce', () {
    testWidgets('otevřený záznam „dávka neznámé velikosti" z pera ⇒ '
        'PenUnknownIobWarning vidět, dávka beze změny_2026_10_02',
        (tester) async {
      final ted = DateTime.now().toUtc();
      trezor[PenUnknownDoseStore.storageKey] = jsonEncode(<Object?>[
        PenUnknownDose(
          id: 'echo@1',
          penSerial: 'ECHO-1',
          timestamp: ted.subtract(const Duration(minutes: 30)),
          detectedAt: ted,
        ).toJson(),
      ]);
      final cubit = await pumpObsah(tester);
      expect(
        find.byKey(const ValueKey<String>('pen_unknown_iob_warning')),
        findsOneWidget,
      );
      // ⛔ Výpočet beze změny: velké číslo = dávka ze serveru.
      expect(find.text('6,2 U'), findsOneWidget); // Z5: čárka
      expect((cubit.state as BolusCalcReady).editedDose, 6.2);
      await tester.runAsync(cubit.close);
    });

    testWidgets('bez otevřeného záznamu ⇒ varování není (dnešní chování)'
        '_2026_10_02', (tester) async {
      final cubit = await pumpObsah(tester);
      expect(
        find.byKey(const ValueKey<String>('pen_unknown_iob_warning')),
        findsNothing,
      );
      await tester.runAsync(cubit.close);
    });

    testWidgets('záchrana 15 g ve 14:00, stránka ve 14:40 ⇒ „Před 40 min '
        'jste léčili hypoglykémii…", dávka beze změny_2026_10_02',
        (tester) async {
      // „14:00 × 14:40" = záchrana před 40 min (reálný čas testu).
      final ts = DateTime.now().subtract(const Duration(minutes: 40));
      await tester.runAsync(
        () => db.rescueEventDao.insertRescue(
          RescueEventsTableCompanion.insert(
            userId: 1,
            timestamp: ts,
            unitType: const Value('tableta'),
            amount: const Value(4),
            carbsGrams: const Value(15),
            carbsSource: const Value('declared'),
            carbType: const Value('glucose'),
            rescueItemKey: const Value('glucose_tablet'),
            createdAtLocal: ts,
            updatedAtLocal: ts,
          ),
        ),
      );
      final cubit = await pumpObsah(tester);
      final s = cubit.state as BolusCalcReady;
      expect(s.recentRescueMinutesAgo, 40);
      expect(s.editedDose, 6.2, reason: '⛔ léčba hypa dávku nemění');
      expect(find.byKey(const Key('korekce_lecba_hypa')), findsOneWidget);
      expect(
        // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
        find.textContaining('Před 40 min jste léčili hypoglykémii'),
        findsOneWidget,
      );
      // Požadavek na server se nezměnil (gramy záchrany do něj nevstupují).
      verify(
        () => api.korekce(
          currentCgm: 12.0,
          currentIob: 0.0,
          currentTrend: any(named: 'currentTrend'),
          currentTrendRate: any(named: 'currentTrendRate'),
          currentCgmTimestamp: any(named: 'currentCgmTimestamp'),
          cgmFresh: any(named: 'cgmFresh'),
          clientUnsyncedIob: any(named: 'clientUnsyncedIob'),
          clientDoseCount5h: any(named: 'clientDoseCount5h'),
          clientMaxDoseTs: any(named: 'clientMaxDoseTs'),
          penStepU: any(named: 'penStepU'),
        ),
      ).called(1);
      await tester.runAsync(cubit.close);
    });

    testWidgets('bez léčby hypa ⇒ box není_2026_10_02', (tester) async {
      final cubit = await pumpObsah(tester);
      expect((cubit.state as BolusCalcReady).recentRescueMinutesAgo, isNull);
      expect(find.byKey(const Key('korekce_lecba_hypa')), findsNothing);
      await tester.runAsync(cubit.close);
    });
  });

  group('OPR-1 bod 6 (NOC-B10-02) — rozpad končí výslednou dávkou', () {
    test('rozpad bez stropu beze změny_2026_10_02', () {
      expect(
        korekceRozpadText(
          korekce: 2.2,
          iobOdecet: -1.5,
          trend: 0.0,
          celkem: 0.7,
          slova: _slova,
        ),
        'korekce 2.2 − aktivní 1.5 = 0.7 U',
      );
      expect(
        KorekceStropyRozpadu.zOdpovedi(
          KorekceOdpoved.fromJson(_json()).navrh,
          slovoStropAktivni: 'strop aktivního inzulinu',
          slovoStropAbs: (cap) => 'strop $cap U',
        ),
        isNull,
      );
    });

    test('G_abs: „→ strop 30 U", číslo před stropem vidět hned_2026_10_02',
        () {
      final navrh = KorekceOdpoved.fromJson(
        _json(
          davka: 30.0,
          korekce: 35.0,
          vypocet: 35.0,
          doseLimited: <String, dynamic>{
            'limited': true,
            'severity': 'critical',
            'original_dose': 35.0,
            'final_dose': 30.0,
            'events': <Map<String, dynamic>>[
              <String, dynamic>{
                'guardrail': 'G_abs_cap',
                'kind': 'cap',
                'from_u': 35.0,
                'to_u': 30.0,
              },
            ],
            'message': 'x',
          },
        ),
      ).navrh;
      expect(
        korekceRozpadText(
          korekce: 35.0,
          iobOdecet: 0.0,
          trend: 0.0,
          celkem: 35.0,
          slova: _slova,
          stropy: KorekceStropyRozpadu.zOdpovedi(
            navrh,
            slovoStropAktivni: 'strop aktivního inzulinu',
            slovoStropAbs: (cap) => 'strop $cap U',
          ),
        ),
        'korekce 35.0 − aktivní 0.0 = 35.0 U → strop 30 U = 30.0 U',
      );
    });

    testWidgets('TDD 20, IOB 7, CGM 15 ⇒ rozpad končí krokem stropu '
        '„= 1.0 U", 2.2 až po klepnutí_2026_10_02', (tester) async {
      odpoved = _jsonStropG2();
      final cubit = await pumpObsah(tester);
      expect(find.text('1,0 U'), findsOneWidget); // Z5: čárka
      expect(
        find.text('korekce 9,2 − aktivní 7,0 → strop aktivního inzulinu '
            '= 1,0 U'),
        findsOneWidget,
      );
      // ⛔ Číslo bez stropu před klepnutím nikde (B2.1).
      expect(find.textContaining('2.2'), findsNothing);
      expect(find.textContaining('2,2'), findsNothing); // Z5

      await tester.tap(find.byKey(const Key('korekce_iob_strop_ukazat')));
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await tester.pump();
      expect(
        find.text('korekce 9,2 − aktivní 7,0 = 2,2 U → strop aktivního '
            'inzulinu = 1,0 U'),
        findsOneWidget,
      );
      expect(
        find.textContaining('Bez stropu appka spočítala 2,2'), // N10 dotažení: čárka
        findsOneWidget,
      );
      // ⛔ Předvyplněná dávka beze změny.
      expect((cubit.state as BolusCalcReady).editedDose, 1.0);
      await tester.runAsync(cubit.close);
    });
  });
}
