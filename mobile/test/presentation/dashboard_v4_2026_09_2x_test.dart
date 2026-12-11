// ════════════════════════════════════════════════════════════════════════
// V4-D (26. 9. 2026) — Hlavní obrazovka: prostřik šedě (M38), časy grafu
// (M39), priorita po změně (M34), Oura badge (INT10), mrtvá NFC větev (M17)
// a offline volba priority z výzvy (V4-F2 Předat 1).
//
// ⭐ Každý test popisuje SPRÁVNÉ chování a na kódu před V4-D by spadl
// (důvod je u každého testu). Flutter se v běhu auditu nespouští ⇒ ověří
// majitel přes `gb.ps1 mobil`:
//
//     cd mobile && flutter test test/presentation/dashboard_v4_2026_09_2x_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/cgm_source_priority_section.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_bloc.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_event.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';

import '../helpers/mock_sync_service.dart';
import '../helpers/mock_user_settings_service.dart';

class _MockProfileRepository extends Mock implements ProfileRepository {}

class _MockMealEventRepository extends Mock implements MealEventRepository {}

class _MockConnectivityService extends Mock implements ConnectivityService {}

class _MockGlucoseReadingDao extends Mock implements GlucoseReadingDao {}

class _MockInsulinDoseDao extends Mock implements InsulinDoseDao {}

/// Dio bez sítě (jako `dashboard_bloc_test.dart`): každý request hned 404.
Dio _offlineDio() => Dio()
  ..interceptors.add(
    InterceptorsWrapper(
      onRequest: (o, handler) => handler.reject(
        DioException.badResponse(
          statusCode: 404,
          requestOptions: o,
          response: Response<Object?>(requestOptions: o, statusCode: 404),
        ),
        true,
      ),
    ),
  );

InsulinDoseRow _dose(double amount, {bool isPrime = false}) {
  final t = DateTime(2026, 9, 26, 7, 30);
  return InsulinDoseRow(
    localId: isPrime ? 1 : 2,
    localUuid: 'uuid-$amount-$isPrime',
    userId: 1,
    amount: amount,
    insulinType: 'rapid',
    insulinName: 'NovoRapid',
    timestamp: t,
    source: 'novopen6',
    idempotencyKey: 'idem-$amount-$isPrime',
    insulinSubtype: 'novorapid',
    isPrime: isPrime,
    isDeleted: false,
    syncStatus: 'synced',
    createdAtLocal: t,
    updatedAtLocal: t,
  );
}

GlucoseReadingRow _reading(double value, String source, {int minutesAgo = 0}) =>
    GlucoseReadingRow(
      localId: value.hashCode,
      localUuid: '$source-$value',
      userId: 1,
      value: value,
      timestamp: DateTime.now().subtract(Duration(minutes: minutesAgo)),
      source: source,
      isCalibration: false,
      isDeleted: false,
      syncStatus: 'synced',
      createdAtLocal: DateTime.now(),
      updatedAtLocal: DateTime.now(),
    );

/// Zdroják bez řádků, které jsou celé komentář (`//`, `///`) — ať testy
/// hlídají KÓD, ne zmínku v komentáři.
String _kodBezKomentaru(String path) => File(path)
    .readAsLinesSync()
    .where((l) => !l.trimLeft().startsWith('//'))
    .join('\n');

const String _dashboardPath =
    'lib/presentation/pages/dashboard/dashboard_page.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ──────────────────────────────────────────────────────────────────────
  // M38 / Q21 B — prostřik šedě s popiskem „test průtoku"
  // Modelová situace (Q21): ráno 2 U test průtoku, pak 6 U na snídani.
  // ──────────────────────────────────────────────────────────────────────
  group('M38 prostřik na hlavní obrazovce', () {
    Widget app(Widget child) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: child),
        );

    // Dnes by spadl: `_buildInsulinRow` četl jen amount/typ ⇒ prostřik
    // „2 U" s oranžovou ikonou jako skutečná dávka (a veřejný
    // `DashboardInsulinDoseRow` neexistoval ⇒ ani se nepřeloží).
    testWidgets(
        '⭐ prostřik 2 U + dávka 6 U ⇒ řádek prostřiku šedě „test průtoku", '
        'dávka beze změny', (tester) async {
      await tester.pumpWidget(
        app(
          Column(
            children: [
              DashboardInsulinDoseRow(
                key: const ValueKey<String>('prostrik'),
                dose: _dose(2, isPrime: true),
                time: '07:30',
              ),
              DashboardInsulinDoseRow(
                key: const ValueKey<String>('davka'),
                dose: _dose(6),
                time: '07:31',
              ),
            ],
          ),
        ),
      );

      expect(find.text('2 U · test průtoku'), findsOneWidget);
      expect(find.text('6 U'), findsOneWidget);

      Icon ikona(String key) => tester.widget<Icon>(
            find.descendant(
              of: find.byKey(ValueKey<String>(key)),
              matching: find.byIcon(Icons.vaccines_outlined),
            ),
          );
      expect(ikona('prostrik').color, DT.text3);
      expect(ikona('davka').color, DT.accent);

      // Celý řádek prostřiku je utlumený, dávka ne.
      expect(
        find.descendant(
          of: find.byKey(const ValueKey<String>('prostrik')),
          matching: find.byType(Opacity),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byKey(const ValueKey<String>('davka')),
          matching: find.byType(Opacity),
        ),
        findsNothing,
      );
    });

    // Dnes by spadl: marker měl vždy accent a `toStringAsFixed(0)` ⇒ „2U"
    // a 7,5 U jako „8U".
    test('⭐ marker v grafu: prostřik šedě „test průtoku", 7,5 U ne „8U"', () {
      // PA-P3a: popisek je v ARB (`dashboardPrimeDoseLabel`); hlídá se cs.
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(dashboardDoseMarkerLabel(cs, _dose(2, isPrime: true)),
          '2U test průtoku',);
      expect(dashboardDoseMarkerColor(_dose(2, isPrime: true)), DT.text3);
      expect(dashboardDoseMarkerLabel(cs, _dose(6)), '6U');
      expect(dashboardDoseMarkerColor(_dose(6)), DT.accent);
      expect(dashboardDoseMarkerLabel(cs, _dose(7.5)), '7,5U');
      expect(dashboardDoseRowTitle(cs, _dose(7.5)), '7,5 U');
    });

    // Dnes by spadl: marker i řádek skládaly text samy přes
    // `toStringAsFixed(0)` a isPrime nečetly.
    test('graf i přehled opravdu používají nové funkce (zdroják)', () {
      final src = _kodBezKomentaru(_dashboardPath);
      expect(src.contains('dashboardDoseMarkerLabel(l10n, dose)'), isTrue);
      // 🔁 RUN8 B9 — VĚDOMĚ: barvy z tématu (`context.gb`).
      expect(src.contains('dashboardDoseMarkerColor(dose, context.gb)'), isTrue);
      expect(src.contains('return DashboardInsulinDoseRow('), isTrue);
      expect(
        src.contains(r"'${dose.amount.toStringAsFixed(0)}U'"),
        isFalse,
        reason: 'marker dávky nesmí zaokrouhlovat ani ignorovat prostřik',
      );
      expect(
        src.contains(r"'${dose.amount.toStringAsFixed(0)} U'"),
        isFalse,
        reason: 'řádek dávky nesmí zaokrouhlovat ani ignorovat prostřik',
      );
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  // M39 — popisky osy grafu nesou minuty
  // ──────────────────────────────────────────────────────────────────────
  group('M39 časy na ose grafu', () {
    // Dnes by spadl: osa psala `'${dt.hour}:00'` ⇒ „14:00" u bodu ze 14:47.
    test('⭐ v 15:47 je bod před hodinou popsaný „14:47"', () {
      final now = DateTime(2026, 9, 26, 15, 47);
      expect(dashboardChartTimeLabel(now, 60), '14:47');
      expect(dashboardChartTimeLabel(now, 180), '12:47');
      expect(dashboardChartTimeLabel(DateTime(2026, 9, 26, 0, 5), 60), '23:05');
    });

    test('graf popisek opravdu bere z nové funkce (zdroják)', () {
      final src = _kodBezKomentaru(_dashboardPath);
      expect(src.contains('dashboardChartTimeLabel(now, minutesAgo)'), isTrue);
      expect(src.contains(r"'${dt.hour.toString().padLeft(2, '0')}:00'"),
          isFalse,);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  // M17 (část) — mrtvá NFC větev v `_reconcileDoseReminder` pryč
  // ──────────────────────────────────────────────────────────────────────
  // Dnes by spadl: dashboard volal `consumePendingNfc()` + `showPenScanSheet`
  // podle výsledku `checkPendingOnStartup()` (od V4-A vždy `false`).
  test('⭐ M17: dashboard po návratu jen dorovná připomínku, NFC neotvírá', () {
    final src = _kodBezKomentaru(_dashboardPath);
    expect(
      src.contains(
        'getIt<InsulinDoseReminderService>().checkPendingOnStartup()',
      ),
      isTrue,
      reason: 'dorovnání budíků a úklid starých příznaků musí zůstat',
    );
    expect(src.contains('consumePendingNfc'), isFalse);
    expect(src.contains('showPenScanSheet'), isFalse);
    expect(src.contains('pen_scan_helper.dart'), isFalse,
        reason: 'import po smazání větve nepoužitý',);
  });

  // ──────────────────────────────────────────────────────────────────────
  // M34 — změna priority senzoru bez restartu obrazovky
  // Modelová situace: Libre 9,0 (teď) a Dexcom 5,0 (před 3 min). Priorita
  // byla Libre, v Nastavení → Senzory ji přepneš na Dexcom a vrátíš se.
  // ──────────────────────────────────────────────────────────────────────
  group('M34 priorita po změně', () {
    late _MockGlucoseReadingDao glucoseDao;
    late _MockInsulinDoseDao insulinDao;
    late _MockMealEventRepository mealEventRepo;
    late _MockConnectivityService connectivityService;
    late _MockProfileRepository profileRepo;

    final rows = <GlucoseReadingRow>[
      _reading(9.0, 'libre_api'),
      _reading(5.0, 'dexcom_share', minutesAgo: 3),
    ];

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.cgmPriorityMode: 'prefer',
        PrefKeys.cgmPreferredSource: 'libre_linkup',
      });
      glucoseDao = _MockGlucoseReadingDao();
      insulinDao = _MockInsulinDoseDao();
      mealEventRepo = _MockMealEventRepository();
      connectivityService = _MockConnectivityService();
      profileRepo = _MockProfileRepository();

      when(() => profileRepo.getProfile()).thenAnswer((_) async => null);
      when(() => mealEventRepo.watchRecent(limit: any(named: 'limit')))
          .thenAnswer((_) => Stream.value([]));
      when(() => connectivityService.onConnectivityChanged)
          .thenAnswer((_) => const Stream.empty());
      when(() => connectivityService.isOnline).thenReturn(true);
      when(() => glucoseDao.watchLastHours(any()))
          .thenAnswer((_) => Stream.value(rows));
      when(() => glucoseDao.getLastReading())
          .thenAnswer((_) async => rows.first);
      when(() => glucoseDao.getRecentForArbitration())
          .thenAnswer((_) async => rows);
      when(
        () => insulinDao.watchRecentForIob(hoursBack: any(named: 'hoursBack')),
      ).thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
      when(() => insulinDao.getRecentForIob(hoursBack: any(named: 'hoursBack')))
          .thenAnswer((_) async => <InsulinDoseRow>[]);
      when(() => insulinDao.watchRecent(limit: any(named: 'limit')))
          .thenAnswer((_) => Stream.value(<InsulinDoseRow>[]));
    });

    tearDown(() async {
      try {
        await TestDefaultBinaryMessengerBinding
            .instance.defaultBinaryMessenger.platformMessagesFinished
            .timeout(const Duration(seconds: 5));
      } catch (_) {}
    });

    DashboardBloc createBloc() => DashboardBloc(
          glucoseDao: glucoseDao,
          insulinDao: insulinDao,
          mealEventRepo: mealEventRepo,
          syncService: createMockSyncService(),
          connectivityService: connectivityService,
          lluService: LibreLinkUpService(),
          settings: createMockUserSettingsService(),
          profileRepository: profileRepo,
          dio: _offlineDio(),
        );

    Future<void> startLoaded(DashboardBloc bloc) {
      final loaded = bloc.stream
          .firstWhere((s) => s.status == DashboardStatus.loaded)
          .timeout(const Duration(seconds: 10));
      bloc.add(DashboardStarted());
      return loaded;
    }

    Future<void> ulozDexcom() async {
      final prefs = await SharedPreferences.getInstance();
      await const CgmSourcePreference(
        mode: CgmPriorityMode.prefer,
        preferredId: 'dexcom_share',
      ).save(prefs);
    }

    // Dnes by spadl (timeout): `_onSettingsUpdated` prioritu znovu
    // nenačítal (jediné načtení v `_onStarted`) ⇒ dál 9,0 z Libre.
    test(
        '⭐ změna priority v Nastavení ⇒ po DashboardSettingsUpdated (návrat '
        'do appky) ukáže dashboard prioritní Dexcom bez restartu', () async {
      final bloc = createBloc();
      await startLoaded(bloc);
      expect(bloc.state.currentGlucose?.value, 9.0);
      expect(bloc.state.cgmSource, 'libre_api');

      await ulozDexcom();
      final dexcom = bloc.stream
          .firstWhere(
            (s) =>
                s.currentGlucose?.value == 5.0 && s.cgmSource == 'dexcom_share',
          )
          .timeout(const Duration(seconds: 5));
      bloc.add(DashboardSettingsUpdated());
      await dexcom;

      expect(bloc.state.currentGlucose?.value, 5.0);
      expect(bloc.state.cgmSource, 'dexcom_share');
      await bloc.close();
    });

    // Dnes by spadl (timeout): `reloadCgmPreference` (volá ho výzva na
    // hlavní obrazovce) jen přepsal pole — hodnota se změnila až s dalším
    // bodem ze senzoru.
    test('⭐ volba ve výzvě (reloadCgmPreference) ⇒ hodnota hned z Dexcomu',
        () async {
      final bloc = createBloc();
      await startLoaded(bloc);
      expect(bloc.state.currentGlucose?.value, 9.0);

      await ulozDexcom();
      final dexcom = bloc.stream
          .firstWhere((s) => s.cgmSource == 'dexcom_share')
          .timeout(const Duration(seconds: 5));
      await bloc.reloadCgmPreference();
      await dexcom;

      expect(bloc.state.currentGlucose?.value, 5.0);
      await bloc.close();
    });

    test('bez změny priority DashboardSettingsUpdated zobrazení nemění',
        () async {
      final bloc = createBloc();
      await startLoaded(bloc);
      bloc.add(DashboardSettingsUpdated());
      await Future<void>.delayed(const Duration(milliseconds: 50));
      expect(bloc.state.currentGlucose?.value, 9.0);
      expect(bloc.state.cgmSource, 'libre_api');
      await bloc.close();
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  // V4-F2 Předat 1 — offline volba ve výzvě se neztratí (⚠️ alarmová cesta)
  // Modelová situace (NOC): na serveru zůstala stará priorita Dexcom, v
  // telefonu není nastavená. Ve 23:00 bez signálu vybereš ve výzvě Libre.
  // Pak otevřeš Senzory (pořád offline). Ve 3:00 Libre 3,2, Dexcom 5,5.
  // ──────────────────────────────────────────────────────────────────────
  // Dnes by spadl: `_choose` spolkl chybu zrcadla bez příznaku ⇒ `hydrate`
  // převzal serverový Dexcom ⇒ alarm by hlídal Dexcom 5,5 a hypo 3,2 z
  // prioritního Libre by nepřišlo.
  testWidgets(
      '⭐ NOC: offline volba Libre ve výzvě ⇒ čeká na odeslání, server ji '
      'nepřebije a alarm hlídá Libre 3,2', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: ListView(
            children: [
              CgmPriorityPromptCard(
                freshSourceIds: const <String>['libre_linkup', 'dexcom_share'],
                clock: () => DateTime(2026, 9, 26, 23),
                mirrorToServer: (next) async =>
                    throw const SocketException('offline'),
              ),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(const ValueKey<String>('cgm_priority_libre_linkup')),
    );
    await tester.pumpAndSettle();

    final prefs = await SharedPreferences.getInstance();
    expect(CgmPriorityServerSync.isPending(prefs), isTrue,
        reason: 'volba se na server nedostala ⇒ musí čekat na odeslání',);

    // Otevření Senzorů, pořád offline: server má starý Dexcom.
    final pref = await CgmPriorityServerSync.hydrate(
      prefs,
      getProfile: () async => <String, dynamic>{
        'data_source_preferences': <String, dynamic>{
          'cgm': <String, dynamic>{
            'mode': 'prefer',
            'preferred': 'dexcom_share',
          },
        },
      },
      put: (_) async => throw const SocketException('offline'),
    );
    expect(pref.preferredId, 'libre_linkup');
    expect((await CgmSourcePreference.load(prefs)).preferredId, 'libre_linkup');

    final noc = DateTime(2026, 9, 27, 3);
    final alarm = CgmSourceSelector.selectForAlarm(
      <CgmRowLike>[
        CgmRowLike(
          source: 'libre_api',
          value: 3.2,
          timestamp: noc.subtract(const Duration(minutes: 1)),
        ),
        CgmRowLike(
          source: 'dexcom_share',
          value: 5.5,
          timestamp: noc.subtract(const Duration(minutes: 1)),
        ),
      ],
      preference: pref,
      now: noc,
    );
    expect(alarm.sourceId, 'libre_linkup');
    expect(alarm.series.first.value, 3.2);
  });

  testWidgets('online volba ve výzvě ⇒ odešle se a nic nečeká', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    final odeslano = <CgmSourcePreference>[];
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: ListView(
            children: [
              CgmPriorityPromptCard(
                freshSourceIds: const <String>['libre_linkup', 'dexcom_share'],
                clock: () => DateTime(2026, 9, 26, 23),
                mirrorToServer: (next) async => odeslano.add(next),
              ),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(
      find.byKey(const ValueKey<String>('cgm_priority_dexcom_share')),
    );
    await tester.pumpAndSettle();

    final prefs = await SharedPreferences.getInstance();
    expect(odeslano.single.preferredId, 'dexcom_share');
    expect(CgmPriorityServerSync.isPending(prefs), isFalse);
  });

  // ──────────────────────────────────────────────────────────────────────
  // INT10 — Oura badge: ze které noci, chybějící složky ≠ 0
  // ──────────────────────────────────────────────────────────────────────
  group('INT10 ranní predikce z Oury', () {
    final now = DateTime(2026, 9, 26, 8, 15);

    Map<String, dynamic> json({
      String? date = '2026-09-26',
      int? score = 18,
      List<String> unknown = const <String>[],
    }) =>
        <String, dynamic>{
          'available': true,
          'score': score,
          'risk_level': 'low',
          'prediction': 'Nízké riziko',
          'tip': 'Běžný den.',
          if (date != null) 'date': date,
          'unknown_components': unknown,
          'components': <String, dynamic>{
            'temperature': <String, dynamic>{
              'value': null,
              'contribution': 0,
            },
            'hrv': <String, dynamic>{'value': 42.5, 'contribution': 3},
          },
        };

    Widget app(MorningStrainResult data) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: MorningStrainBadgeView(data: data, now: now)),
        );

    // Dnes by spadl: `fromJson` četl jen available/score/risk/prediction/tip.
    test('⭐ fromJson čte date, reason, last_date, unknown_components; '
        'chybějící hodnota zůstává null (ne 0)', () {
      final r = MorningStrainResult.fromJson(
        json(unknown: const <String>['temperature']),
      );
      expect(r.date, '2026-09-26');
      expect(r.unknownComponents, <String>['temperature']);
      expect(r.componentValues.containsKey('temperature'), isTrue);
      expect(r.componentValues['temperature'], isNull);
      expect(r.componentValues['hrv'], 42.5);

      final nic = MorningStrainResult.fromJson(<String, dynamic>{
        'available': false,
        'reason': 'no_recent_night',
        'last_date': '2026-09-20',
      });
      expect(nic.available, isFalse);
      expect(nic.reason, 'no_recent_night');
      expect(nic.lastDate, '2026-09-20');
    });

    test('stáří noci podle kalendářních dnů', () {
      MorningStrainFreshness f(String? d) =>
          MorningStrainResult.fromJson(json(date: d)).freshnessAt(now);
      expect(f('2026-09-26'), MorningStrainFreshness.dnes);
      expect(f('2026-09-25'), MorningStrainFreshness.vcera);
      expect(f('2026-09-20'), MorningStrainFreshness.stara);
      expect(f(null), MorningStrainFreshness.neznama);
      // Letní čas: 25. 10. → 26. 10. 2026 je pořád „včera".
      expect(
        MorningStrainResult.fromJson(json(date: '2026-10-25'))
            .freshnessAt(DateTime(2026, 10, 26, 7)),
        MorningStrainFreshness.vcera,
      );
    });

    testWidgets('dnešní noc ⇒ barevně, bez věty o stáří', (tester) async {
      await tester.pumpWidget(app(MorningStrainResult.fromJson(json())));
      expect(find.byKey(const ValueKey<String>('morning-strain-dnes')),
          findsOneWidget,);
      expect(find.text('Ranní predikce: 18/100'), findsOneWidget);
      expect(find.textContaining('ne z dnešní noci'), findsNothing);
    });

    // Dnes by spadl: badge stáří neznal ⇒ včerejší data vypadala jako dnešní.
    testWidgets('⭐ badge ze včerejška ⇒ zešedlé + odkud data jsou',
        (tester) async {
      await tester.pumpWidget(
        app(MorningStrainResult.fromJson(json(date: '2026-09-25'))),
      );
      expect(find.byKey(const ValueKey<String>('morning-strain-zesedle')),
          findsOneWidget,);
      expect(find.text('Data z 25. 9. — ne z dnešní noci'), findsOneWidget);
      final nadpis = tester.widget<Text>(find.text('Ranní predikce: 18/100'));
      // RUN9b P5: zešedlé = šedý text z tématu (tmavý = DT.text3).
      expect(nadpis.style?.color, DT.text3);
    });

    testWidgets('starší než včera ⇒ badge vůbec není', (tester) async {
      await tester.pumpWidget(
        app(MorningStrainResult.fromJson(json(date: '2026-09-20'))),
      );
      expect(find.textContaining('Ranní predikce'), findsNothing);
    });

    testWidgets('server datum neposlal ⇒ zešedlé „nevíme, ze které noci"',
        (tester) async {
      await tester.pumpWidget(
        app(MorningStrainResult.fromJson(json(date: null))),
      );
      expect(find.byKey(const ValueKey<String>('morning-strain-zesedle')),
          findsOneWidget,);
      expect(find.text('Nevíme, ze které noci data jsou'), findsOneWidget);
    });

    // Dnes by spadl: `score ?? 0` ⇒ „Ranní predikce: 0/100 — nízké riziko".
    testWidgets('⭐ neznámé skóre ⇒ žádné „0/100" (neznámo ≠ 0)',
        (tester) async {
      await tester.pumpWidget(
        app(MorningStrainResult.fromJson(json(score: null))),
      );
      expect(find.textContaining('0/100'), findsNothing);
      expect(find.textContaining('Ranní predikce'), findsNothing);
    });

    // ⚠️ VĚDOMĚ UPRAVENO V4-20 — rozhodnutí majitele O110 → C (26. 9. 2026):
    // chybí-li víc než jedna složka, badge se neukáže (dřív tu byly dvě ⇒
    // „Chybí: teplota, připravenost"). Řádek „Chybí: …" hlídá jedna složka;
    // dvě chybějící hlídá v4_20_rozhodnuti_2026_09_26_test.dart.
    testWidgets('⭐ chybějící složka je vidět', (tester) async {
      await tester.pumpWidget(
        app(
          MorningStrainResult.fromJson(
            json(unknown: const <String>['temperature']),
          ),
        ),
      );
      expect(find.text('Chybí: teplota'), findsOneWidget);
    });
  });
}
