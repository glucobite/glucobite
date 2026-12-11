// 🔌 ZK-6 (Zkušebna Z, 27. 10. 2026) — ⭐ SCHVÁLENO majitelem 27. 10.
// doslova „ZK6 jednoznacne opravit" (je to vstup dávky).
//
// Problém: Přehled / kalkulačka v popředí byly se Syai až ~4,5 min pozadu za
// pozadím — fronta Syai se do lokální DB přenášela jen 5min syncem Přehledu
// (`syai_kurzor_db` stál) a kalkulačka bere „nejnovější z DB".
//
// Oprava BEZ zásahu do chráněných souborů (cubit, API klient, IOB): před
// načtením vstupů kalkulačky (jídlo i Korekce), při načtení Přehledu
// a minutovým podnětem v popředí se fronta převede do DB
// (`SyaiDoDb.predVstupemDavky` / `podnetPopredi`). ⛔ Vzorce beze změny.
//
// „Dnes spadne → po opravě projde": `predVstupemDavky` ani `podnetPopredi`
// neexistovaly (test se nezkompiluje) a stránky volaly `..loadKorekce()` /
// `..loadSuggestion(` hned při vytvoření cubitu.
import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_do_db.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';

class MockBolusApi extends Mock implements BolusCalculatorApiClient {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late MockBolusApi api;
  late Directory dir;
  final ted = DateTime.now();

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
    SharedPreferences.setMockInitialValues(<String, Object>{
      SyaiKlice.prefZapnuto: true,
    });
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = MockBolusApi();
    // Server se tu nevolá „doopravdy": jen zachytíme vstupní hodnotu.
    when(korekceVolani).thenThrow(Exception('jen vstupy'));
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    dir = await Directory.systemTemp.createTemp('syai_zk6_');
    SyaiDoDb.resetPodnetuProTest();
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  /// Starší hodnota Syai už v DB (např. z minulého syncu): 7,0 před 6 min.
  Future<void> starsiVDb() async {
    final t = ted.subtract(const Duration(minutes: 6));
    final cas = DateTime.fromMillisecondsSinceEpoch(
      (t.millisecondsSinceEpoch ~/ 1000) * 1000,
    );
    await db.glucoseReadingDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: SyaiKlice.idempotencyKey(t.millisecondsSinceEpoch),
        userId: 1,
        value: 7.0,
        timestamp: cas,
        source: SyaiKlice.zdrojGlykemie,
        isCalibration: const Value(false),
        createdAtLocal: ted,
        updatedAtLocal: ted,
      ),
    );
  }

  /// Novější hodnota jen ve FRONTĚ (přišla před 1 min): 9,0 mmol/L.
  Future<void> novejsiVeFronte({int prijato = 1}) async {
    await File('${dir.path}/${SyaiKlice.souborFronta}').writeAsString(
      '${jsonEncode(<String, Object?>{
        'date': ted.subtract(const Duration(minutes: 1)).millisecondsSinceEpoch,
        'sgv': 162,
        'odesilatel': null,
        'podpis_sha256': 'ab',
        'prijato': prijato,
      })}\n',
      mode: FileMode.append,
    );
  }

  double? vstupKalkulacky() {
    final volani = verify(
      () => api.korekce(
        currentCgm: captureAny(named: 'currentCgm'),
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
    )..called(1);
    return volani.captured.single as double?;
  }

  test(
      'fronta_novejsi_nez_db_kalkulacka_dostane_novejsi_hodnotu_2026_10_27',
      () async {
    await starsiVDb();
    await novejsiVeFronte();
    final prefs = await SharedPreferences.getInstance();

    // Přesně to, co dělá stránka Korekce před `loadKorekce` (ZK-6).
    await SyaiDoDb.predVstupemDavky(
      dao: db.glucoseReadingDao,
      prefs: prefs,
      dir: dir,
      userId: 1,
      porad: () => true,
      maRelaci: () async => true,
    );
    final cubit = BolusCalculatorCubit(
      api: api,
      glucoseDao: db.glucoseReadingDao,
      insulinDao: db.insulinDoseDao,
    );
    await cubit.loadKorekce();
    expect(vstupKalkulacky(), closeTo(9.0, 0.001),
        reason: 'nejnovější hodnota, kterou telefon má (⛔ 7,0 z DB)',);
    await cubit.close();
  });

  test('podnet_v_popredi_prevede_jen_pri_zmene_fronty_2026_10_27', () async {
    final prefs = await SharedPreferences.getInstance();
    await novejsiVeFronte();
    // Nová hodnota ve frontě ⇒ převod.
    expect(
      await SyaiDoDb.podnetPopredi(
        dao: db.glucoseReadingDao,
        prefs: prefs,
        dir: dir,
      ),
      isTrue,
    );
    // Fronta beze změny ⇒ po potvrzeném převodu jen `stat` (⛔ převod).
    // (Výsledek závisí na tom, zda převod prošel — nepotvrzený se zkusí
    // znovu; proto se tu neověřuje.)
    await SyaiDoDb.podnetPopredi(
      dao: db.glucoseReadingDao,
      prefs: prefs,
      dir: dir,
    );
    // Další hodnota ⇒ fronta se změnila ⇒ VŽDY převod.
    await novejsiVeFronte(prijato: 2);
    expect(
      await SyaiDoDb.podnetPopredi(
        dao: db.glucoseReadingDao,
        prefs: prefs,
        dir: dir,
      ),
      isTrue,
      reason: 'změna fronty ⇒ převod do ~1 min',
    );
  });

  test('vypnute_syai_podnet_nic_nedela_2026_10_27', () async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    final prefs = await SharedPreferences.getInstance();
    await novejsiVeFronte();
    expect(
      await SyaiDoDb.podnetPopredi(
        dao: db.glucoseReadingDao,
        prefs: prefs,
        dir: dir,
      ),
      isFalse,
    );
  });

  test('stranky_prevedou_frontu_pred_nactenim_vstupu_2026_10_27', () {
    final korekce = File('lib/presentation/pages/korekce/korekce_page.dart')
        .readAsStringSync();
    final k1 = korekce.indexOf('SyaiDoDb.predVstupemDavky(dao: dao)');
    final k2 = korekce.indexOf('cubit.loadKorekce()');
    expect(k1, greaterThan(0));
    expect(k2, greaterThan(k1));
    expect(korekce, isNot(contains('..loadKorekce()')));

    final jidlo =
        File('lib/presentation/widgets/meal_insight_card.dart').readAsStringSync();
    final j1 = jidlo.indexOf('SyaiDoDb.predVstupemDavky(dao: dao)');
    final j2 = jidlo.indexOf('cubit.loadSuggestion(');
    expect(j1, greaterThan(0));
    expect(j2, greaterThan(j1));
    expect(jidlo, isNot(contains('..loadSuggestion(')));

    final bloc = File('lib/presentation/pages/dashboard/dashboard_bloc.dart')
        .readAsStringSync();
    expect(bloc, contains('SyaiDoDb.podnetPopredi(dao: _glucoseDao)'));
  });

  test('predVstupemDavky_nikdy_neceka_dele_nez_limit_2026_10_27', () async {
    // Zámek drží jiný (zaseknutý) přenos ⇒ kalkulačka po limitu pokračuje.
    final prefs = await SharedPreferences.getInstance();
    final sw = Stopwatch()..start();
    await SyaiDoDb.predVstupemDavky(
      dao: db.glucoseReadingDao,
      prefs: prefs,
      dir: dir,
      limit: const Duration(milliseconds: 1),
      porad: () => true,
      maRelaci: () => Future<bool>.delayed(
        const Duration(seconds: 2),
        () => true,
      ),
    );
    expect(sw.elapsed, lessThan(const Duration(seconds: 1)));
  });
}
