/// ════════════════════════════════════════════════════════════════════════
/// 💉 B7 (30. 9. 2026, tester + majitel) — M1 prostřik pera ve výpisech
/// skrytý (výchozí), M2 dávky spojené s jídlem jen pod jídlem.
///
/// CO SE HLÍDÁ
///   A. Výběr řádků (`vyrezVypisu`, čistá funkce):
///      * prostřik se ve výchozím stavu nevykreslí a započte do šedého řádku;
///        se zapnutou volbou = chování do 1.20.0;
///      * dávka přiřazená k jídlu VE VÝPISU se samostatně neukáže; volná
///        dávka, dávka bez `mealEventId` (zařazená lokálně) i dávka, jejíž
///        jídlo ve výpisu není (filtr / hledání), ⛔ nezmizí (DK11);
///      * „posledních 7": přiřazená dávka, jejíž jídlo se do výřezu
///        nevejde, se ukáže samostatně;
///      * Přehled (`vazanyProstrikPodJidlem: false`): přiřazený prostřik
///        ⛔ nezmizí v součtu — chová se jako každý prostřik.
///   B. Součet dávek u jídla na Přehledu („150.0 g · 2 U"), bez prostřiku,
///      bez smazaných, ⛔ žádné „0 U".
///   C. Šedý řádek: české tvary (1 skrytý / 2–4 skryty / 5+ skryto), 0 ⇒ nic.
///   D. Volba v Nastavení: výchozí vypnuto, uloží se jen lokálně, přežije
///      restart; dlaždice v Nastavení ji přepíná.
///   E. Deník (skutečná stránka nad databází v paměti): šedý řádek, dávka
///      pod jídlem jen jednou, dlouhý stisk na dávce pod jídlem otevře úpravu,
///      „zobrazit" dočasně ukáže prostřik, přepnutí záložky ho znovu schová,
///      zapnutá volba = bez šedého řádku.
///
/// „Dnes spadne": `vyrezVypisu`, `soucetDavekJidla`, `SkryteProstrikyRadek`,
/// `dashboardMealRowMeta`, `PenPrimeDisplayStore`, `ZobrazitProstrikPeraTile`
/// před B7 neexistují (nepřeloží se); Deník dnes ukazuje prostřik i dávku
/// pod jídlem dvakrát a dávka pod jídlem na dlouhý stisk nereaguje.
///
///     cd mobile && flutter test test/presentation/b7_prostriky_vypis_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/pen_prime_display_store.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/domain/entities/meal_event_entity.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart'
    show dashboardMealRowMeta;
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';
import 'package:mobile/presentation/pages/settings/prostrik_pera_tile.dart';
import 'package:mobile/presentation/widgets/prostriky_ve_vypisu.dart';
import 'package:mobile/presentation/widgets/tab_back_handler.dart'
    show TabNavigace;

import '../helpers/mock_sync_service.dart';
import '../helpers/mock_user_settings_service.dart';

class _MockApiClient extends Mock implements ApiClient {}

final DateTime _t0 = DateTime(2026, 9, 30, 12);

InsulinDoseRow _davka(
  int id,
  double u, {
  bool prostrik = false,
  int? jidlo,
  bool smazana = false,
  int minut = 0,
}) {
  final t = _t0.subtract(Duration(minutes: minut));
  return InsulinDoseRow(
    localId: id,
    localUuid: 'uuid-$id',
    userId: 1,
    amount: u,
    insulinType: 'rapid',
    insulinName: 'NovoRapid',
    timestamp: t,
    source: 'novopen6',
    idempotencyKey: 'idem-$id',
    insulinSubtype: 'novorapid',
    isPrime: prostrik,
    isDeleted: smazana,
    syncStatus: 'synced',
    createdAtLocal: t,
    updatedAtLocal: t,
    mealEventId: jidlo,
  );
}

/// Položka výpisu pro čistou funkci: buď dávka, nebo jídlo se serverovým id.
class _P {
  const _P.davka(this.d) : jidlo = null;
  const _P.jidlo(this.jidlo) : d = null;

  final InsulinDoseRow? d;
  final int? jidlo;

  @override
  String toString() => d != null ? 'D${d!.localId}' : 'J$jidlo';
}

VyrezVypisu<_P> _vyrez(
  List<_P> p, {
  bool zobrazit = false,
  bool podJidlem = true,
  int? limit,
}) =>
    vyrezVypisu<_P>(
      polozky: p,
      davka: (x) => x.d,
      serverIdJidla: (x) => x.jidlo,
      zobrazitProstriky: zobrazit,
      vazanyProstrikPodJidlem: podJidlem,
      limit: limit,
    );

List<String> _jmena(VyrezVypisu<_P> v) =>
    v.radky.map((p) => p.toString()).toList();

Widget _app(Widget child) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ──────────────────────────────────────────────────────────────────────
  group('A — výběr řádků', () {
    // Ráno: prostřik 2 U, snídaně (jídlo 500) a k ní 6 U, pak korekce 1 U.
    final prostrik = _P.davka(_davka(1, 2, prostrik: true, minut: 60));
    final snidane = _P.davka(_davka(2, 6, jidlo: 500, minut: 55));
    const jidlo = _P.jidlo(500);
    final korekce = _P.davka(_davka(3, 1, minut: 10));
    final vse = <_P>[korekce, snidane, jidlo, prostrik];

    test('⭐ výchozí: prostřik skrytý a započtený, dávka k jídlu jen pod jídlem',
        () {
      final v = _vyrez(vse);
      expect(_jmena(v), <String>['D3', 'J500']);
      expect(v.skrytychProstriku, 1);
    });

    test('zapnutá volba (nebo „zobrazit") ⇒ prostřik zpět, 0 skrytých', () {
      final v = _vyrez(vse, zobrazit: true);
      expect(_jmena(v), <String>['D3', 'J500', 'D1']);
      expect(v.skrytychProstriku, 0);
    });

    test('⭐ DK11: jídlo ve výpisu není (filtr / hledání) ⇒ dávka samostatně',
        () {
      final v = _vyrez(<_P>[korekce, snidane, prostrik]);
      expect(_jmena(v), <String>['D3', 'D2']);
    });

    test('⭐ DK11: dávka bez serverového id jídla (zařazená lokálně) zůstává',
        () {
      final lokalni = _P.davka(_davka(4, 5, minut: 5)); // mealEventId null
      final v = _vyrez(<_P>[lokalni, jidlo]);
      expect(_jmena(v), <String>['D4', 'J500']);
    });

    test('⭐ jen prostřik v rozsahu ⇒ žádný řádek, ale 1 skrytý (ne „prázdno")',
        () {
      final v = _vyrez(<_P>[prostrik]);
      expect(v.radky, isEmpty);
      expect(v.skrytychProstriku, 1);
    });

    test('⭐ „posledních N": jídlo se nevejde ⇒ jeho dávka samostatně', () {
      // Dávka k jídlu (novější než jídlo), pak další 2 záznamy, pak jídlo.
      final k = _P.davka(_davka(10, 4, jidlo: 700, minut: 20));
      final a = _P.davka(_davka(11, 1, minut: 25));
      final b = _P.davka(_davka(12, 1, minut: 26));
      const j = _P.jidlo(700);
      final v = _vyrez(<_P>[k, a, b, j], limit: 2);
      expect(_jmena(v), <String>['D10', 'D11']);
      // Když se jídlo vejde, dávka je jen pod ním.
      final v3 = _vyrez(<_P>[k, a, b, j], limit: 3);
      expect(_jmena(v3), <String>['D11', 'D12', 'J700']);
    });

    test('limit počítá jen vykreslené řádky, prostřiky do něj nepatří', () {
      final p2 = _P.davka(_davka(20, 2, prostrik: true, minut: 1));
      final v = _vyrez(<_P>[p2, korekce, jidlo], limit: 2);
      expect(_jmena(v), <String>['D3', 'J500']);
      expect(v.skrytychProstriku, 1);
    });

    test('⭐ Přehled: přiřazený prostřik ⛔ nezmizí v součtu jídla', () {
      final pj = _P.davka(_davka(30, 2, prostrik: true, jidlo: 500, minut: 58));
      final v = _vyrez(<_P>[pj, jidlo], podJidlem: false);
      expect(_jmena(v), <String>['J500']);
      expect(v.skrytychProstriku, 1, reason: 'prostřik je započtený');
      final ukazat = _vyrez(<_P>[pj, jidlo], podJidlem: false, zobrazit: true);
      expect(_jmena(ukazat), <String>['D30', 'J500']);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('B — součet dávek u jídla (Přehled)', () {
    test('jen skutečné dávky daného jídla; nic ⇒ null (⛔ „0 U")', () {
      final davky = <InsulinDoseRow>[
        _davka(1, 1.5, jidlo: 500),
        _davka(2, 0.5, jidlo: 500),
        _davka(3, 2, jidlo: 500, prostrik: true),
        _davka(4, 9, jidlo: 500, smazana: true),
        _davka(5, 7, jidlo: 501),
      ];
      expect(soucetDavekJidla(davky, 500), 2.0);
      expect(soucetDavekJidla(davky, 502), isNull);
      expect(soucetDavekJidla(davky, null), isNull);
    });

    test('⭐ řádek jídla: „150.0 g · 2 U", 7,5 U bez zaokrouhlení', () {
      final jidlo = MealEventEntity(
        localId: 1,
        localUuid: 'j',
        serverId: 500,
        userId: 1,
        mealId: 7,
        mealNameSnapshot: 'Oběd',
        portionValue: 150,
        portionUnit: 'g',
        eventTime: _t0,
        isDeleted: false,
        syncStatus: 'synced',
        createdAtLocal: _t0,
        updatedAtLocal: _t0,
      );
      expect(dashboardMealRowMeta(jidlo, 2), '150.0 g · 2 U');
      expect(dashboardMealRowMeta(jidlo, 7.5), '150.0 g · 7,5 U');
      expect(dashboardMealRowMeta(jidlo, null), '150.0 g',
          reason: 'bez dávky jako dřív',);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('C — šedý řádek', () {
    Future<void> radek(WidgetTester tester, int n, VoidCallback onTap) =>
        tester.pumpWidget(
          _app(SkryteProstrikyRadek(pocet: n, onZobrazit: onTap)),
        );

    testWidgets('⭐ české tvary 1 / 2–4 / 5+; 0 ⇒ nic; ťuknutí', (tester) async {
      var tuknuto = 0;
      await radek(tester, 1, () => tuknuto++);
      expect(find.text('1 prostřik skrytý · zobrazit'), findsOneWidget);
      await tester.tap(find.byKey(SkryteProstrikyRadek.radekKey));
      expect(tuknuto, 1);

      await radek(tester, 3, () {});
      expect(find.text('3 prostřiky skryty · zobrazit'), findsOneWidget);
      await radek(tester, 5, () {});
      expect(find.text('5 prostřiků skryto · zobrazit'), findsOneWidget);
      await radek(tester, 0, () {});
      expect(find.byKey(SkryteProstrikyRadek.radekKey), findsNothing);
      // 48 dp plocha dotyku.
      await radek(tester, 2, () {});
      expect(
        tester.getSize(find.byKey(SkryteProstrikyRadek.radekKey)).height,
        greaterThanOrEqualTo(48),
      );
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('D — volba v Nastavení', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('⭐ výchozí = nezobrazovat; uloží se a přežije „restart"', () async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await n.load();
      expect(n.zobrazitProstrikPera.value, isFalse);
      var pingu = 0;
      n.addListener(() => pingu++);
      await n.setZobrazitProstrikPera(true);
      expect(n.zobrazitProstrikPera.value, isTrue);
      expect(pingu, 0, reason: '⛔ nepřekreslovat celou appku (MaterialApp)');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getBool(PrefKeys.showPenPrime), isTrue);

      final poRestartu = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await poRestartu.load();
      expect(poRestartu.zobrazitProstrikPera.value, isTrue);
    });

    test('nečitelná hodnota ⇒ výchozí „nezobrazovat"', () async {
      SharedPreferences.setMockInitialValues(
        <String, Object>{PrefKeys.showPenPrime: 'ano'},
      );
      expect(await const PenPrimeDisplayStore().load(), isFalse);
    });

    testWidgets('dlaždice v Nastavení přepíná volbu', (tester) async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await tester.pumpWidget(_app(ZobrazitProstrikPeraTile(notifier: n)));
      expect(find.text('Zobrazovat prostřik pera'), findsOneWidget);
      expect(
        tester.widget<SwitchListTile>(
          find.byKey(ZobrazitProstrikPeraTile.tileKey),
        ).value,
        isFalse,
      );
      await tester.tap(find.byKey(ZobrazitProstrikPeraTile.tileKey));
      await tester.pumpAndSettle();
      expect(n.zobrazitProstrikPera.value, isTrue);
      expect(
        tester.widget<SwitchListTile>(
          find.byKey(ZobrazitProstrikPeraTile.tileKey),
        ).value,
        isTrue,
      );
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('E — Deník nad databází', () {
    late AppDatabase db;
    late DateTime ted;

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
      gi.registerSingleton<SyncService>(createMockSyncService());
      final api = _MockApiClient();
      when(() => api.dio).thenReturn(Dio());
      gi.registerSingleton<ApiClient>(api);
      gi.registerSingleton<UserSettingsService>(
        createMockUserSettingsService(),
      );

      ted = DateTime.now();
      final dao = InsulinDoseDao(db);
      Future<void> davka(
        String klic,
        double u,
        int minut, {
        bool prostrik = false,
        int? jidlo,
      }) =>
          dao.insertDose(
            InsulinDosesTableCompanion.insert(
              localUuid: 'uuid-$klic',
              userId: 1,
              amount: u,
              insulinType: 'rapid',
              insulinName: 'NovoRapid',
              insulinSubtype: const Value('novorapid'),
              timestamp: ted.subtract(Duration(minutes: minut)),
              source: 'manual',
              idempotencyKey: klic,
              isPrime: Value(prostrik),
              mealEventId: Value(jidlo),
              syncStatus: const Value('synced'),
              createdAtLocal: ted,
              updatedAtLocal: ted,
            ),
          );
      // Oběd (serverové id 500) ve 11:00, k němu 4 U; před ním prostřik 2 U;
      // volná korekce 6 U.
      await MealEventDao(db).insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'obed',
          serverId: const Value(500),
          userId: 1,
          mealId: 7,
          mealNameSnapshot: 'Oběd',
          portionValue: 1,
          portionUnit: 'porce',
          eventTime: ted.subtract(const Duration(minutes: 60)),
          syncStatus: const Value('synced'),
          createdAtLocal: ted,
          updatedAtLocal: ted,
        ),
      );
      await davka('k-obedu', 4, 58, jidlo: 500);
      await davka('prostrik', 2, 62, prostrik: true);
      await davka('korekce', 6, 10);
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

    testWidgets(
        '⭐ výchozí: šedý řádek místo prostřiku, dávka k obědu jen pod ním, '
        'volná dávka samostatně', (tester) async {
      await otevri(tester);
      expect(find.text('1 prostřik skrytý · zobrazit'), findsOneWidget);
      expect(find.text('2,0 U NovoRapid'), findsNothing,
          reason: 'prostřik jako řádek skrytý',);
      expect(find.text('6,0 U NovoRapid'), findsOneWidget,
          reason: 'volná dávka zůstává',);
      expect(find.text('4,0 U NovoRapid'), findsNothing,
          reason: 'samostatný řádek dávky k jídlu byl zdvojení',);
      expect(find.text('4,0 U Rychlý'), findsOneWidget,
          reason: 'pod jídlem dávka zůstává',);
      expect(find.text('Oběd'), findsOneWidget);
    });

    testWidgets('⭐ dávka pod jídlem: dlouhý stisk ⇒ úprava (i prostřik)',
        (tester) async {
      await otevri(tester);
      await tester.longPress(find.text('4,0 U Rychlý'));
      await pumpni(tester);
      expect(find.text('Upravit inzulín'), findsOneWidget);
    });

    testWidgets(
        '⭐ „zobrazit" ukáže prostřik jen dočasně; přepnutí záložky ho znovu '
        'schová', (tester) async {
      await otevri(tester);
      await tester.tap(find.byKey(SkryteProstrikyRadek.radekKey));
      await pumpni(tester);
      expect(find.text('2,0 U NovoRapid'), findsOneWidget);
      expect(find.byKey(SkryteProstrikyRadek.radekKey), findsNothing);

      TabNavigace.oznamitZmenuZalozky();
      await pumpni(tester);
      expect(find.text('2,0 U NovoRapid'), findsNothing);
      expect(find.text('1 prostřik skrytý · zobrazit'), findsOneWidget);
    });

    testWidgets('zapnutá volba v Nastavení = chování do 1.20.0 (bez šedého řádku)',
        (tester) async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await n.setZobrazitProstrikPera(true);
      GetIt.instance.registerSingleton<AppSettingsNotifier>(n);
      await otevri(tester);
      expect(find.text('2,0 U NovoRapid'), findsOneWidget);
      expect(find.byKey(SkryteProstrikyRadek.radekKey), findsNothing);
      // Vypnutí v Nastavení platí hned.
      await n.setZobrazitProstrikPera(false);
      await pumpni(tester);
      expect(find.text('2,0 U NovoRapid'), findsNothing);
      expect(find.byKey(SkryteProstrikyRadek.radekKey), findsOneWidget);
    });
  });
}
