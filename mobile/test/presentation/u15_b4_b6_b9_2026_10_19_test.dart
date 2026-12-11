// ════════════════════════════════════════════════════════════════════════
// U15 — doplněk (rozhodnutí majitele 19. 10. 2026: „B4 - B", „B6 - B",
// „B9 - B a B").
//
// ⛔ Na dnešním kódu (větev u15 z `b8f8d1da`, APK 1.33.0+47) SPADNE:
//   • B4 B: `TextyAlarmu.rizikoHypoTelo` neexistuje; mobil `cgm_age_min`
//     z /statistics/hypo-risk vůbec nečte ⇒ v „Riziko hypoglykémie" není
//     stáří dat.
//   • B6 B: `watchKliceOdmitnutych` / `OdmitnuteGlykemiePotvrzeni` /
//     `PrefKeys.odmitnuteGlykemiePotvrzeno` neexistují; ⚠ u trvale
//     odmítnuté glykémie svítí navždy, „Beru na vědomí" není.
//   • B9 B (1): rovnice pod dávkou vypíše krok -0,03 U jako „-0.0"
//     (filtr `abs() > 0.001`).
//   • B9 B (2): import s víc bloky kódu tiše vezme první
//     (`multiple_code_blocks` neexistuje).
// ✅ Po U15 projde.
//
// ⛔ Výpočet dávky, vstupy, IOB ani podmínky / ID / kanály alarmů se
// nemění — testy hlídají jen text, zobrazení a ⚠ (záznamy se nemažou).
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/odmitnute_glykemie_potvrzeni.dart';
import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/core/services/texty_alarmu.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart'
    show textChybySouboru;
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/pending_sync_indicator.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

String _src(String p) => File(p).readAsStringSync();

AppDatabase _novaDb() => AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );

Future<void> _vlozGlykemii(AppDatabase db, String klic, double v) async {
  final now = DateTime.now();
  await db.glucoseReadingDao.insertReading(
    GlucoseReadingsTableCompanion.insert(
      localUuid: klic,
      userId: 1,
      value: v,
      timestamp: now.subtract(const Duration(minutes: 5)),
      source: 'libre_api',
      createdAtLocal: now,
      updatedAtLocal: now,
    ),
  );
}

void main() {
  // ─────────────────────────────────────────── B4 B stáří dat v riziku ──
  group('B4 B — „Riziko hypoglykémie" ukazuje stáří dat', () {
    test('test_riziko_hypo_stari_dat_v_textu_2026_10_19', () {
      expect(
        TextyAlarmu.rizikoHypoTelo(score: 82, cgmAgeMin: 17.4),
        'Skóre 82/100. Sledujte glykémii. (data 17 min stará)\n'
        'Toto není lékařský nástroj.',
      );
      // Čerstvá / neznámá data ⇒ text jako dřív.
      const dosud = 'Skóre 82/100. Sledujte glykémii.\n'
          'Toto není lékařský nástroj.';
      expect(TextyAlarmu.rizikoHypoTelo(score: 82, cgmAgeMin: 2), dosud);
      expect(TextyAlarmu.rizikoHypoTelo(score: 82), dosud);
      expect(TextyAlarmu.rizikoHypoTelo(score: 82, cgmAgeMin: 4.9), dosud);
      expect(
        TextyAlarmu.rizikoHypoTelo(score: 82, cgmAgeMin: 5),
        contains('(data 5 min stará)'),
      );
    });

    test('test_riziko_hypo_jen_text_podminka_id_kanal_beze_zmeny_2026_10_19',
        () {
      final s = _src('lib/core/services/background_cgm_service.dart');
      expect(s, contains("cgmAgeMin = (rd['cgm_age_min'] as num?)?.toDouble();"));
      expect(s, contains('TextyAlarmu.rizikoHypoTelo('));
      // ⛔ Kdy notifikace přijde: beze změny (stáří dat v podmínce není).
      expect(
        s,
        contains("if ((prefs.getBool('hypo_risk_notifications') ?? true) &&\n"
            '            riskScore != null && riskScore >= 70) {'),
      );
      expect(s, contains('if (nowMs - lastRisk >= 30 * 60 * 1000) {'));
      expect(
        RegExp(r'id: 11,\s*channelId: hypoRiskChannelId,').hasMatch(s),
        isTrue,
      );
      expect(s, contains("title: '⚠️ Riziko hypoglykémie (\${riskScore}b)',"));
    });
  });

  // ─────────────────────────────── B6 B „Beru na vědomí" u odmítnutých ──
  group('B6 B — trvale odmítnuté glykémie: Beru na vědomí', () {
    late AppDatabase db;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = _novaDb();
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    test('test_potvrzeni_skryje_jen_soucasna_odmitnuti_2026_10_19', () async {
      await _vlozGlykemii(db, 'g1', 50);
      await _vlozGlykemii(db, 'g2', 45);
      final dao = db.glucoseReadingDao;
      expect(await dao.markRejectedIfPending('g1'), 1);
      final prefs = await SharedPreferences.getInstance();

      var klice = await dao.watchKliceOdmitnutych().first;
      expect(klice, hasLength(1));
      var potvrzene = OdmitnuteGlykemiePotvrzeni.nacti(prefs);
      expect(OdmitnuteGlykemiePotvrzeni.nepotvrzenych(klice, potvrzene), 1);

      // „Beru na vědomí" ⇒ ⚠ pro g1 zmizí.
      potvrzene = await OdmitnuteGlykemiePotvrzeni.potvrd(prefs, klice);
      expect(OdmitnuteGlykemiePotvrzeni.nepotvrzenych(klice, potvrzene), 0);
      expect(
        OdmitnuteGlykemiePotvrzeni.nacti(prefs),
        potvrzene,
        reason: 'uloženo v prefs',
      );

      // NOVÉ odmítnutí po potvrzení ⇒ ⚠ znovu (jen 1 = to nové).
      await Future<void>.delayed(const Duration(milliseconds: 5));
      expect(await dao.markRejectedIfPending('g2'), 1);
      klice = await dao.watchKliceOdmitnutych().first;
      expect(klice, hasLength(2));
      expect(
        OdmitnuteGlykemiePotvrzeni.nepotvrzenych(
          klice,
          OdmitnuteGlykemiePotvrzeni.nacti(prefs),
        ),
        1,
      );

      // ⛔ Nic se nesmazalo.
      final g1 = await dao.findByLocalUuid('g1');
      expect(g1, isNotNull);
      expect(g1!.isDeleted, isFalse);
      expect(g1.syncStatus, GlucoseReadingDao.stavOdmitnuto);
      expect(g1.value, 50);
      // Původní počet (pro jiné obrazovky) beze změny.
      expect(await dao.watchPocetOdmitnutych().first, 2);
    });

    test('test_potvrzeni_maze_prepnuti_uctu_a_klic_je_v_prefkeys_2026_10_19',
        () {
      expect(
        AccountSwitchCleanup.prefsOsobni,
        contains(PrefKeys.odmitnuteGlykemiePotvrzeno),
      );
      expect(
        PrefKeys.odmitnuteGlykemiePotvrzeno,
        'odmitnute_glykemie_potvrzeno_v1',
      );
    });

    // ⚠️ Widget test ikony s živou Drift DB ve fake-async visel (timeout
    // 10 min) ⇒ napojení se hlídá ze zdroje + logika počtu přes
    // `SyncPozornost` (stejná cesta, jakou ikona kreslí).
    test('test_ikona_pocita_jen_nepotvrzene_a_nabizi_beru_na_vedomi_2026_10_19',
        () {
      final s = _src('lib/presentation/widgets/pending_sync_indicator.dart');
      expect(s, contains('glucoseReadingDao.watchKliceOdmitnutych()'));
      expect(s, contains('OdmitnuteGlykemiePotvrzeni.nepotvrzenych('));
      expect(s, contains("ValueKey('sync-pozornost-beru-na-vedomi')"));
      expect(s, contains('unawaited(_beruNaVedomi(odmitnuteGlykemie));'));
      expect(s, contains('title: Text(l10n.u15RejectedGlucoseAck),'));
      // ⛔ Ikona nic nemaže.
      expect(s, isNot(contains('deleteReading')));
      expect(s, isNot(contains('.delete(')));
      // Po potvrzení 0 nepotvrzených ⇒ celkem 0 ⇒ ikona se nekreslí.
      const klice = <String>['a@1', 'b@2'];
      final potvrzene = klice.toSet();
      expect(
        SyncPozornost.z(
          const <SyncQueueRow>[],
          glykemie: OdmitnuteGlykemiePotvrzeni.nepotvrzenych(klice, potvrzene),
        ).celkem,
        0,
      );
      expect(
        SyncPozornost.z(
          const <SyncQueueRow>[],
          glykemie: OdmitnuteGlykemiePotvrzeni.nepotvrzenych(
            <String>[...klice, 'c@3'],
            potvrzene,
          ),
        ).glykemie,
        1,
      );
    });
  });

  // ─────────────────────────────── B9 B (1) rovnice bez „-0.0" kroků ──
  group('B9 B — rovnice pod dávkou bez kroků < 0,05 U', () {
    late AppDatabase db;
    late MockBolusApi api;

    Map<String, dynamic> json() {
      final now = DateTime.now();
      return <String, dynamic>{
        'suggestion_id': 915,
        'suggested_dose': 6.2,
        'primary_source': 'icr',
        'confidence': 'high',
        'midi_count': 0,
        'pre_bolus_min': 10,
        'warnings': const <String>[],
        'no_more_insulin_needed': false,
        'generated_at': now.toIso8601String(),
        'expires_at': now.add(const Duration(minutes: 15)).toIso8601String(),
        'icr_suggestion': <String, dynamic>{
          'dose': 6.2,
          'icr': 10.0,
          'carbs_grams': 70.0,
        },
        'breakdown': <String, dynamic>{
          'meal_dose': 7.0,
          'correction': 0.04,
          'iob_adjustment': -0.03,
          'trend_adjustment': -0.8,
          'guardrails_applied': const <String>[],
          'target_cgm': 6.0,
          'isf': 1.7,
          'isf_source': 'blok',
        },
      };
    }

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      RozpisVypoctuStore.zobrazitAutomaticky.value = true;
      db = AppDatabase.forTesting(NativeDatabase.memory());
      api = MockBolusApi();
      when(
        () => api.suggest(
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
        ),
      ).thenAnswer((_) async => BolusSuggestionResponse.fromJson(json()));
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<RescueEventDao>(db.rescueEventDao);
      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'dex-u15b9',
          userId: 1,
          value: 7.4,
          timestamp: now.subtract(const Duration(minutes: 2)),
          source: 'dexcom_share',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    });

    tearDown(() async {
      RozpisVypoctuStore.zobrazitAutomaticky.value = false;
      await GetIt.instance.reset();
      await db.close();
    });

    testWidgets('test_rovnice_bez_nulovych_kroku_davka_beze_zmeny_2026_10_19',
        (tester) async {
      final cubit = BolusCalculatorCubit(
        api: api,
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      await tester.runAsync(
        () => cubit.loadSuggestion(mealId: 1, portions: 1, carbsGrams: 70),
      );
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.dark(),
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
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));

      // Dnes: „= 7.0 +0.0 -0.8 -0.0 = 6.2 U".
      expect(find.text('= 7,0 -0,8 = 6,2 U'), findsOneWidget); // Z5: čárka
      expect(find.textContaining('-0.0'), findsNothing);
      expect(find.textContaining('+0.0'), findsNothing);
      expect(find.textContaining('-0,0'), findsNothing); // Z5
      expect(find.textContaining('+0,0'), findsNothing);
      // ⛔ Dávka beze změny.
      expect((cubit.state as BolusCalcReady).editedDose, 6.2);
      await tester.runAsync(cubit.close);
    });

    test('test_mez_kroku_rovnice_0_049_ve_zdroji_2026_10_19', () {
      final s = _src('lib/presentation/widgets/meal_insight_card.dart');
      expect(s, isNot(contains('correction.abs() > 0.001')));
      expect(s, isNot(contains('trendAdj.abs() > 0.001')));
      expect(s, isNot(contains('iobAdj.abs() > 0.001')));
      expect(s, contains('if (iobAdj.abs() > 0.049) {'));
    });
  });

  // ─────────────────────────────── B9 B (2) import s víc bloky kódu ──
  group('B9 B — import katalogu: víc bloků kódu ⇒ odmítnout', () {
    const blok = '{"format": "glucobite-meal-catalog", "version": 1, '
        '"items": []}';

    test('test_vice_bloku_kodu_odmitnuto_s_vetou_2026_10_19', () async {
      const text = 'Já: udělej katalog\n```json\n$blok\n```\n'
          'AI: opraveno:\n```json\n$blok\n```';
      expect(pocetBlokuKodu(text), 2);
      ChybaSouboruKatalogu? chyba;
      try {
        nacistJsonText(text);
      } on ChybaSouboruKatalogu catch (e) {
        chyba = e;
      }
      expect(chyba?.kod, 'multiple_code_blocks');
      final l10n = await AppLocalizations.delegate.load(const Locale('cs'));
      expect(
        textChybySouboru(l10n, chyba!),
        'Vložte jen odpověď AI (bez celé konverzace).',
      );
    });

    test('test_jeden_blok_dal_projde_2026_10_19', () {
      expect(nacistJsonText('Tady:\n```json\n$blok\n```'), isA<Map>());
      expect(nacistJsonText(blok), isA<Map>());
    });
  });
}
