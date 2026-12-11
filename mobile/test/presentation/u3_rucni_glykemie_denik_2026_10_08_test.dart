/// ════════════════════════════════════════════════════════════════════════
/// 🩸 U3-1 (8. 10. 2026, majitel) — ruční glykémie v Deníku, JEN ZOBRAZENÍ.
///
/// CO SE HLÍDÁ
///   A. DAO `getManualByTimeRange`: jen `source == 'manual'`, nesmazané,
///      bez kalibrací, v rozsahu; ⛔ senzorová (CGM) čtení.
///   B. Cubit: ruční glykémie je v Deníku (typ `manualGlucose`), chip ji
///      schová, filtr „jen s poznámkou" ji vynechá (poznámku nemá).
///   C. Deník (skutečná stránka nad DB v paměti): dlaždice s hodnotou
///      a „ruční měření", ⛔ žádný řádek CGM; ťuknutí i dlouhý stisk ukážou
///      stav odeslání a (⭐ RUN8 B11, 5. 11. 2026) nabídku „Upravit
///      hodnotu“ / „Smazat“ — dřív jen větu, proč to nejde (DK11).
///   D. Text stavu odeslání podle `syncStatus` (neznámý ⇒ „nevíme").
///
/// ⭐ RUN8 B11 (5. 11. 2026, majitel „udělej rovnou v run8“): úprava
/// a smazání už jdou ⇒ věta „zatím nejde upravit ani smazat“ zmizela;
/// úprava / smazání samotné: `b11_rucni_glykemie_uprava_smazani_2026_11_05_test.dart`.
///   E. Tmavý režim: text dlaždice z barev tématu, kontrast ≥ 4,5 : 1.
///
/// „Dnes spadne": na HEAD (e573b9fe) neexistuje `getManualByTimeRange`,
/// `RecordType.manualGlucose`, parametr `glucoseDao` cubitu,
/// `RucniGlykemieDlazdice` ani `textRucniGlykemieInfo` ⇒ soubor se
/// nepřeloží; Deník ruční glykémii vůbec neukazuje.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/l10n/app_localizations_cs.dart';
import 'package:mobile/presentation/pages/record_history/record_history_cubit.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';

import '../helpers/mock_sync_service.dart';
import '../helpers/mock_user_settings_service.dart';

class _MockApiClient extends Mock implements ApiClient {}

const String _kCeka =
    'Záznam je uložený v telefonu a čeká na odeslání na server.';

Future<void> _vloz(
  AppDatabase db,
  String uuid,
  double hodnota,
  DateTime kdy, {
  String zdroj = 'manual',
  bool smazana = false,
  bool kalibrace = false,
  String sync = 'pending',
}) =>
    db.glucoseReadingDao.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: uuid,
        userId: 1,
        value: hodnota,
        timestamp: kdy,
        source: zdroj,
        isDeleted: Value(smazana),
        isCalibration: Value(kalibrace),
        syncStatus: Value(sync),
        createdAtLocal: kdy,
        updatedAtLocal: kdy,
      ),
    );

GlucoseReadingRow _radek(String sync) => GlucoseReadingRow(
      localId: 1,
      localUuid: 'r',
      userId: 1,
      value: 6.2,
      timestamp: DateTime(2026, 10, 8, 8),
      source: 'manual',
      isCalibration: false,
      isDeleted: false,
      syncStatus: sync,
      createdAtLocal: DateTime(2026, 10, 8, 8),
      updatedAtLocal: DateTime(2026, 10, 8, 8),
    );

double _kontrast(Color a, Color b) {
  final x = a.computeLuminance();
  final y = b.computeLuminance();
  final hi = x > y ? x : y;
  final lo = x > y ? y : x;
  return (hi + 0.05) / (lo + 0.05);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ──────────────────────────────────────────────────────────────────────
  group('A — DAO getManualByTimeRange', () {
    late AppDatabase db;
    setUp(() => db = AppDatabase.forTesting(NativeDatabase.memory()));
    tearDown(() => db.close());

    test(
        'dao_vrati_jen_rucni_nesmazane_bez_kalibraci_v_rozsahu_2026_10_08',
        () async {
      final t = DateTime(2026, 10, 8, 12);
      await _vloz(db, 'ok', 6.2, t);
      await _vloz(db, 'ok2', 4.1, t.subtract(const Duration(hours: 2)));
      await _vloz(db, 'smazana', 7.0, t, smazana: true);
      await _vloz(db, 'kalibrace', 7.5, t, kalibrace: true);
      await _vloz(db, 'mimo', 8.0, t.subtract(const Duration(days: 3)));
      await _vloz(db, 'libre', 9.9, t, zdroj: 'libre3');
      await _vloz(db, 'dexcom', 9.8, t, zdroj: 'dexcom_share');

      final r = await db.glucoseReadingDao.getManualByTimeRange(
        from: t.subtract(const Duration(days: 1)),
        to: t.add(const Duration(hours: 1)),
      );
      expect(r.map((e) => e.localUuid).toList(), ['ok', 'ok2'],
          reason: 'nejnovější první; CGM, smazané, kalibrace a mimo ⛔',);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('B — cubit', () {
    late AppDatabase db;
    setUp(() => db = AppDatabase.forTesting(NativeDatabase.memory()));
    tearDown(() => db.close());

    Future<void> ustal() =>
        Future<void>.delayed(const Duration(milliseconds: 50));

    RecordHistoryCubit cubit() {
      final api = _MockApiClient();
      when(() => api.dio).thenReturn(Dio());
      return RecordHistoryCubit(
        insulinDao: db.insulinDoseDao,
        mealEventDao: db.mealEventDao,
        rescueDao: db.rescueEventDao,
        bpDao: db.bloodPressureDao,
        hba1cDao: db.hba1cDao,
        weightDao: db.weightDao,
        syncService: createMockSyncService(),
        apiClient: api,
        glucoseDao: db.glucoseReadingDao,
      );
    }

    test('cubit_ukaze_rucni_glykemii_a_chip_ji_schova_2026_10_08', () async {
      final ted = DateTime.now();
      await _vloz(db, 'rucni', 6.2, ted.subtract(const Duration(minutes: 30)));
      await _vloz(db, 'cgm', 9.9, ted.subtract(const Duration(minutes: 20)),
          zdroj: 'libre3',);
      final c = cubit();
      await ustal();
      expect(c.state.showManualGlucose, isTrue);
      final rucni =
          c.state.items.where((i) => i.type == RecordType.manualGlucose);
      expect(rucni.length, 1);
      expect(rucni.single.manualGlucose!.localUuid, 'rucni');
      expect(c.state.items.length, 1, reason: 'CGM čtení ⛔ v Deníku');

      c.toggleFilter(RecordType.manualGlucose);
      await ustal();
      expect(c.state.showManualGlucose, isFalse);
      expect(c.state.items, isEmpty);

      c.toggleFilter(RecordType.manualGlucose);
      await ustal();
      expect(c.state.items.length, 1);

      // Ruční glykémie poznámku nemá ⇒ filtr „jen s poznámkou" ji vynechá.
      c.toggleNoteOnly();
      await ustal();
      expect(c.state.items, isEmpty);
      await c.close();
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('C — Deník nad databází', () {
    late AppDatabase db;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      final gi = GetIt.instance;
      await gi.reset();
      gi.registerSingleton<AppDatabase>(db);
      gi.registerSingleton<InsulinDoseDao>(InsulinDoseDao(db));
      gi.registerSingleton<MealEventDao>(MealEventDao(db));
      gi.registerSingleton<RescueEventDao>(RescueEventDao(db));
      gi.registerSingleton<BloodPressureDao>(BloodPressureDao(db));
      gi.registerSingleton<Hba1cDao>(Hba1cDao(db));
      gi.registerSingleton<WeightDao>(WeightDao(db));
      gi.registerSingleton<GlucoseReadingDao>(GlucoseReadingDao(db));
      gi.registerSingleton<SyncService>(createMockSyncService());
      final api = _MockApiClient();
      when(() => api.dio).thenReturn(Dio());
      gi.registerSingleton<ApiClient>(api);
      gi.registerSingleton<UserSettingsService>(
        createMockUserSettingsService(),
      );

      final ted = DateTime.now();
      await _vloz(db, 'rucni', 6.2, ted.subtract(const Duration(minutes: 30)));
      await _vloz(db, 'cgm', 9.9, ted.subtract(const Duration(minutes: 20)),
          zdroj: 'libre3',);
      await _vloz(db, 'smazana', 3.3, ted.subtract(const Duration(minutes: 10)),
          smazana: true,);
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> pumpni(WidgetTester tester) async {
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    Future<void> otevri(WidgetTester tester) async {
      tester.view.physicalSize = const Size(1200, 4000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: RecordHistoryPage(),
        ),
      );
      await pumpni(tester);
    }

    testWidgets('denik_ukaze_rucni_glykemii_bez_cgm_a_smazane_2026_10_08',
        (tester) async {
      await otevri(tester);
      expect(find.text('6,2 mmol/L'), findsOneWidget);
      expect(find.text('ruční měření'), findsOneWidget);
      expect(find.text('9,9 mmol/L'), findsNothing, reason: 'CGM ⛔');
      expect(find.text('3,3 mmol/L'), findsNothing, reason: 'smazaná ⛔');
      expect(find.text('🧪 Ruční glykémie'), findsOneWidget,
          reason: 'filtrový chip',);
    });

    testWidgets('tuknuti_na_rucni_glykemii_ukaze_stav_a_nabidku_2026_10_08',
        (tester) async {
      await otevri(tester);
      await tester.tap(find.text('6,2 mmol/L'));
      await pumpni(tester);
      expect(find.text(_kCeka), findsOneWidget);
      // ⭐ RUN8 B11: nabídka úpravy / smazání; ⛔ smazání bez potvrzení.
      expect(find.byKey(const ValueKey('rucni-glykemie-upravit')),
          findsOneWidget,);
      expect(find.byKey(const ValueKey('rucni-glykemie-smazat')),
          findsOneWidget,);
      expect(find.byType(AlertDialog), findsNothing);
    });

    testWidgets('dlouhy_stisk_na_rucni_glykemii_take_nabidne_2026_10_08',
        (tester) async {
      await otevri(tester);
      await tester.longPress(find.text('6,2 mmol/L'));
      await pumpni(tester);
      expect(find.text(_kCeka), findsOneWidget);
      expect(find.byKey(const ValueKey('rucni-glykemie-smazat')),
          findsOneWidget,);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('D — stav odeslání', () {
    final l10n = AppLocalizationsCs();

    test('info_text_podle_sync_stavu_2026_10_08', () {
      expect(textRucniGlykemieInfo(_radek('synced'), l10n),
          'Záznam je odeslaný na server.',);
      expect(textRucniGlykemieInfo(_radek('pending'), l10n), _kCeka);
      expect(textRucniGlykemieInfo(_radek('rejected'), l10n),
          'Server hodnotu odmítl — záznam zůstává jen v telefonu.',);
      // ⭐ RUN8 B11: čekající úprava / smazání.
      expect(textRucniGlykemieInfo(_radek('pending_update'), l10n),
          'Změna je uložená v telefonu a čeká na odeslání na server.',);
      expect(textRucniGlykemieInfo(_radek('cosi'), l10n),
          'Stav odeslání na server nevíme.',
          reason: 'neznámý stav ⛔ netvrdit „odesláno"',);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('E — tmavý režim', () {
    testWidgets('dlazdice_rucni_glykemie_cte_barvy_z_tematu_2026_10_08',
        (tester) async {
      final tema = ThemeData.dark();
      await tester.pumpWidget(
        MaterialApp(
          theme: tema,
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: RucniGlykemieDlazdice(reading: _radek('synced'))),
        ),
      );
      await tester.pump();
      final cs = tema.colorScheme;
      final hodnota = tester.widget<Text>(find.text('6,2 mmol/L'));
      final popis = tester.widget<Text>(find.text('ruční měření'));
      expect(hodnota.style?.color, cs.onSurface);
      expect(popis.style?.color, cs.onSurfaceVariant);
      expect(_kontrast(cs.onSurface, cs.surface), greaterThanOrEqualTo(4.5));
      expect(_kontrast(cs.onSurfaceVariant, cs.surface),
          greaterThanOrEqualTo(4.5),);
    });
  });
}
