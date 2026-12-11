/// ════════════════════════════════════════════════════════════════════════
/// 📊 „`StatisticsService` přestane polykat chyby" (B2-d, 21. 9. 2026, dávka c)
///
/// PROČ TENHLE TEST EXISTUJE
/// Nález z 21. 9. ráno: služba při chybě vracela `null` / `[]` — TOTÉŽ, co
/// při prázdné odpovědi. Obrazovka Statistiky pak ⛔ neuměla rozlišit:
///
///   | co se stalo                       | co uživatel viděl        |
///   |-----------------------------------|--------------------------|
///   | ❔ nenačetlo se (offline, 500)     | „zatím nemáte data"      |
///   | ✅ načetlo se, ale data nejsou     | „zatím nemáte data"      |
///
/// `_statsLoadFailed` z D1-3 (ráno téhož dne) tak byl MRTVÝ KÓD — catch pod
/// `Future.wait` se nikdy nespustil, protože služba nehází. Táž třída chyby
/// jako ❔ NEVÍME u záloh.
///
/// Oprava: služba vrací `StatsResult` se stavem `ok` / `empty` / `failed`
/// (⛔ nikdy nehází — jedna selhaná sekce nesmí strhnout ostatní) a karta
/// „Co tu zatím není" ukazuje tři stavy PER SEKCI.
///
/// CO SE HLÍDÁ
///   A. služba: 500 → `failed` (s kódem) · výpadek sítě → `failed` ·
///      200 `[]` → `empty` · 200 s daty → `ok` · CGM přehled s 0 měřeními →
///      `empty`, ale prahy pacienta se přibalí · nečitelná odpověď → `failed`.
///   B. čistá funkce karty: `failed` sekce říká „nenačetlo se" a ⛔ nikdy
///      „zatím" · `empty` CGM přehled říká „nejsou žádná CGM data" bez
///      dřívějšího hedge „(offline?)" · míchání stavů funguje per sekci.
///   C. 🔒 obrazovka: při 500 na všech endpointech se ⛔ NIKDE NEŘEKNE
///      „zatím nemáte" — karta nese jeden řádek „nenačetly se". A při 500
///      jen na jednom endpointu má právě ta sekce „nenačetlo se", ostatní
///      normálně (TIR trend se dokonce vykreslí).
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `_query` catch vrací `StatsResult.empty()` místo `failed` → A, C.
///   * `_list`: prázdný seznam vrací `ok([])` → A (empty).
///   * `getCGMStats`: `empty()` bez dat → A (prahy).
///   * `radek`: `failed` ignorováno (padá do `prazdno`) → B, C.
///   * stránka: `_cgmStats = StatsResult.empty()` v catch místo `failed`
///     nezčervená (catch je mrtvý, když služba nehází) — proto se C testuje
///     přes SLUŽBU (500 z interceptoru), ne přes výjimku.
///
///     cd mobile && flutter test test/statistiky_tri_stavy_2026_09_21c_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/statistics_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/widgets/info_button.dart';

class MockApiClient extends Mock implements ApiClient {}

/// Co má fake server odpovědět na danou cestu (`endsWith`).
typedef Odpoved = Object? Function(RequestOptions o);

/// Dio, které odpovídá přímo v interceptoru — ⛔ žádné spojení, žádný timer.
/// Neuvedená cesta ⇒ 200 s prázdným seznamem.
Dio fakeDio(Map<String, Odpoved> cesty) => Dio()
  ..interceptors.add(
    InterceptorsWrapper(
      onRequest: (o, handler) {
        for (final e in cesty.entries) {
          if (o.path.endsWith(e.key)) {
            final r = e.value(o);
            if (r is DioException) return handler.reject(r, true);
            return handler.resolve(
              Response<Object?>(requestOptions: o, statusCode: 200, data: r),
            );
          }
        }
        return handler.resolve(
          Response<List<dynamic>>(
            requestOptions: o,
            statusCode: 200,
            data: <dynamic>[],
          ),
        );
      },
    ),
  );

/// HTTP 500 — přesně to, co Dio vyhodí při `validateStatus == false`.
DioException http500(RequestOptions o) => DioException.badResponse(
      statusCode: 500,
      requestOptions: o,
      response: Response<Object?>(
        requestOptions: o,
        statusCode: 500,
        data: 'Internal Server Error',
      ),
    );

DioException offline(RequestOptions o) => DioException.connectionError(
      requestOptions: o,
      reason: 'network unreachable',
    );

Map<String, dynamic> cgmStatsJson({int totalReadings = 3800}) => {
      'period_days': 7,
      'avg_glucose': totalReadings == 0 ? 0 : 7.2,
      'sd_glucose': 2.1,
      'cv_percent': 29.0,
      'gmi_percent': 6.6,
      'gmi_mmolmol': 49.0,
      'tir_percent': 72.0,
      'tbr1_percent': 3.0,
      'tbr2_percent': 1.0,
      'tar1_percent': 20.0,
      'tar2_percent': 4.0,
      'total_readings': totalReadings,
      'sensor_active_percent': 96.0,
      'tir_low': 4.0,
      'tir_high': 9.0,
    };

List<Map<String, dynamic>> dailyTirJson() => [
      {
        'date': '2026-09-16',
        'tir_percent': 71.0,
        'avg_glucose': 7.1,
        'reading_count': 270,
      },
      {
        'date': '2026-09-17',
        'tir_percent': 66.5,
        'avg_glucose': 7.6,
        'reading_count': 281,
      },
    ];

void main() {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  if (binding is AutomatedTestWidgetsFlutterBinding) {
    binding.defaultTestTimeout = const Timeout(Duration(seconds: 30));
  }
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ─────────────────────────── A: služba ──────────────────────────────────

  group('StatisticsService — tři stavy', () {
    test('500 ⇒ failed s kódem, ⛔ ne prázdno', () async {
      final s = StatisticsService(
        dio: fakeDio({
          '/statistics/cgm-stats': http500,
          '/statistics/daily-tir': http500,
          '/statistics/iob-cgm-overlay': http500,
          '/statistics/stress-cgm': http500,
          '/statistics/isf-estimates': http500,
          '/statistics/meal-dose-stats': http500,
        }),
      );

      final vysledky = <StatsResult<Object?>>[
        await s.getCGMStats(),
        await s.getDailyTIR(),
        await s.getIOBCGMOverlay(),
        await s.getStressCGM(),
        await s.getISFEstimates(),
        await s.getMealDoseStats(),
      ];

      for (final r in vysledky) {
        expect(r.isFailed, isTrue, reason: '$r');
        expect(r.isEmpty, isFalse, reason: '500 NENÍ „nemáte data": $r');
        expect(r.failure, 'http_500');
        expect(r.data, isNull);
      }
    });

    test('výpadek sítě ⇒ failed (bez HTTP kódu), ⛔ nehází', () async {
      final s = StatisticsService(
        dio: fakeDio({'/statistics/daily-tir': offline}),
      );

      final r = await s.getDailyTIR();

      expect(r.isFailed, isTrue);
      expect(r.failure, isNot(startsWith('http_')));
    });

    test('200 s prázdným seznamem ⇒ empty (server odpověděl, dat není)',
        () async {
      final s = StatisticsService(dio: fakeDio({}));

      expect((await s.getDailyTIR()).isEmpty, isTrue);
      expect((await s.getIOBCGMOverlay()).isEmpty, isTrue);
      expect((await s.getStressCGM()).isEmpty, isTrue);
      expect((await s.getISFEstimates()).isEmpty, isTrue);
    });

    test('200 s daty ⇒ ok a data jsou k dispozici', () async {
      final s = StatisticsService(
        dio: fakeDio({
          '/statistics/daily-tir': (_) => dailyTirJson(),
          '/statistics/cgm-stats': (_) => cgmStatsJson(),
          '/statistics/meal-dose-stats': (_) => {
                'period_days': 7,
                'categories': [
                  {'category': 'Oběd', 'meal_count': 3, 'avg_dose': 5.0},
                ],
                'total_meals_with_dose': 3,
                'total_insulin_u': 15.0,
              },
        }),
      );

      final tir = await s.getDailyTIR();
      expect(tir.isOk, isTrue);
      expect(tir.data, hasLength(2));

      final cgm = await s.getCGMStats();
      expect(cgm.isOk, isTrue);
      expect(cgm.data?.totalReadings, 3800);

      final meal = await s.getMealDoseStats();
      expect(meal.isOk, isTrue);
      expect(meal.data?.categories, hasLength(1));
    });

    test('CGM přehled s 0 měřeními ⇒ empty, ale prahy pacienta se přibalí',
        () async {
      // Backend při 0 měřeních vrací samé nuly + `tir_low`/`tir_high`.
      // Karta plná nul by byla lež; prahy ale popisek TIR trendu potřebuje.
      final s = StatisticsService(
        dio: fakeDio({
          '/statistics/cgm-stats': (_) => cgmStatsJson(totalReadings: 0),
        }),
      );

      final r = await s.getCGMStats();

      expect(r.isEmpty, isTrue);
      expect(r.data?.tirRangeLabel, contains('4.0–9.0'));
    });

    test('kategorie dávkování: prázdný seznam kategorií ⇒ empty', () async {
      final s = StatisticsService(
        dio: fakeDio({
          '/statistics/meal-dose-stats': (_) => {
                'period_days': 7,
                'categories': <Object?>[],
                'total_meals_with_dose': 0,
                'total_insulin_u': 0,
              },
        }),
      );

      expect((await s.getMealDoseStats()).isEmpty, isTrue);
    });

    test('nečitelná odpověď (200, ale jiný tvar) ⇒ failed, ⛔ nehází',
        () async {
      final s = StatisticsService(
        dio: fakeDio({
          '/statistics/daily-tir': (_) => <Object?>['tohle není objekt'],
        }),
      );

      final r = await s.getDailyTIR();

      expect(r.isFailed, isTrue);
      expect(r.failure, startsWith('parse'));
    });
  });

  // ────────────────────────── B: čistá funkce karty ───────────────────────

  group('chybejiciSekceStatistik — tři stavy per sekci', () {
    const ok = (vysledek: StatsOutcome.ok, pocet: 50);
    const selhalo = (vysledek: StatsOutcome.failed, pocet: 0);
    const prazdno = (vysledek: StatsOutcome.empty, pocet: 0);

    List<(String, String)> karta({
      StavSekce cgmStats = ok,
      StavSekce dailyTir = ok,
      StavSekce iobCgm = ok,
      StavSekce stressCgm = ok,
      StavSekce isf = ok,
      StavSekce mealDose = ok,
    }) =>
        chybejiciSekceStatistik(
          cgmStats: cgmStats,
          dailyTir: dailyTir,
          iobCgm: iobCgm,
          stressCgm: stressCgm,
          isf: isf,
          mealDose: mealDose,
        );

    test('jedna sekce failed ⇒ JEJÍ řádek říká „nenačetlo se", ⛔ ne „zatím"',
        () {
      final radky = karta(stressCgm: selhalo);

      expect(radky, hasLength(1));
      expect(radky.single.$1, contains('Stres'));
      expect(radky.single.$2, contains('nenačetlo se'));
      expect(radky.single.$2, isNot(contains('zatím')));
      expect(radky.single.$2, isNot(contains('nemáte')));
    });

    test('failed má přednost před prahem — i s 0 body se ⛔ neřekne „zatím"',
        () {
      // `pocet: 0` + `failed` je přesně stav po 500: seznam je prázdný, ale
      // ⛔ ne proto, že by data nebyla.
      final radky = karta(iobCgm: selhalo);
      expect(radky.single.$2, isNot(contains('zatím jich je')));
    });

    test('empty CGM přehled ⇒ „nejsou žádná CGM data", bez hedge „offline?"',
        () {
      final radky = karta(cgmStats: prazdno);

      expect(radky, hasLength(1));
      expect(radky.single.$2, contains('nejsou žádná CGM data'));
      expect(radky.single.$2, isNot(contains('offline')),
          reason: 'dřív se tu poctivě hádalo; teď stav známe',);
    });

    test('míchání: failed + empty + ok vedle sebe, každá po svém', () {
      final radky = karta(
        cgmStats: selhalo,
        dailyTir: prazdno,
        iobCgm: (vysledek: StatsOutcome.ok, pocet: 3),
      );

      expect(radky, hasLength(3), reason: 'ne jeden společný řádek — '
          'ten patří jen stavu „selhalo VŠECHNO"',);
      final cgm = radky.firstWhere((r) => r.$1.contains('Glykémie — přehled'));
      final tir = radky.firstWhere((r) => r.$1.contains('TIR trend'));
      final iob = radky.firstWhere((r) => r.$1.contains('IOB'));
      expect(cgm.$2, contains('nenačetlo se'));
      expect(tir.$2, contains('zatím'));
      expect(iob.$2, contains('zatím jich je 3'));
    });

    test('všechno failed ⇒ jeden společný řádek (ne šest výčitek)', () {
      final radky = karta(
        cgmStats: selhalo,
        dailyTir: selhalo,
        iobCgm: selhalo,
        stressCgm: selhalo,
        isf: selhalo,
        mealDose: selhalo,
      );
      expect(radky, hasLength(1));
      expect(radky.single.$2, contains('nenačetly se'));
    });
  });

  // ──────────────────────────── C: obrazovka ──────────────────────────────

  group('InsulinStatisticsPage — 🔒 při 500 se NEŘEKNE „nemáte data"', () {
    late AppDatabase db;

    Future<void> pripravDi(Dio dio) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          // 🪤 drift si při odhlášení posledního posluchače plánuje nulový
          // časovač, na který je widget test přísnější než reálný běh.
          closeStreamsSynchronously: true,
        ),
      );
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<InsulinDoseDao>(InsulinDoseDao(db));
      GetIt.instance
          .registerSingleton<GlucoseReadingDao>(GlucoseReadingDao(db));
      final api = MockApiClient();
      when(() => api.dio).thenReturn(dio);
      GetIt.instance.registerSingleton<ApiClient>(api);
    }

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    /// ⚠️ NE `pumpAndSettle` — fl_chart animace by ho vyčerpaly. 🪤 Obsah je
    /// v `ListView` (staví jen viditelné), karta je ÚPLNĚ DOLE ⇒ plátno
    /// se zvětší, aby se vešla celá stránka.
    Future<void> pumpStranku(WidgetTester tester) async {
      tester.view.physicalSize = const Size(1200, 6000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: InsulinStatisticsPage(),
        ),
      );
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    /// Všechny texty karty „Co tu zatím není" (RichText ⇒ plain text).
    List<String> textyKarty(WidgetTester tester) => tester
        .widgetList<RichText>(find.byType(RichText))
        .map((w) => w.text.toPlainText())
        .toList();

    testWidgets('🔒 500 na všech endpointech ⇒ „nenačetly se", ⛔ nikde „zatím"',
        (tester) async {
      await pripravDi(
        fakeDio({
          '/statistics/cgm-stats': http500,
          '/statistics/daily-tir': http500,
          '/statistics/iob-cgm-overlay': http500,
          '/statistics/stress-cgm': http500,
          '/statistics/isf-estimates': http500,
          '/statistics/meal-dose-stats': http500,
        }),
      );

      await pumpStranku(tester);

      expect(find.text('Co tu zatím není'), findsOneWidget,
          reason: 'karta se musí vykreslit — ticho by vypadalo jako OK',);
      final texty = textyKarty(tester);
      expect(texty.where((t) => t.contains('nenačetly se')), hasLength(1),
          reason: 'jeden společný řádek s pravou příčinou',);
      for (final t in texty) {
        expect(t, isNot(contains('zatím jich je')),
            reason: '⛔ „zatím nemáte dost naměřeno" je při 500 lež: $t',);
        expect(t, isNot(contains('nemáte')));
        expect(t, isNot(contains('nejsou žádná CGM data')));
      }
    });

    testWidgets('500 jen na jednom endpointu ⇒ JEN ta sekce „nenačetlo se"',
        (tester) async {
      await pripravDi(
        fakeDio({
          '/statistics/stress-cgm': http500,
          '/statistics/daily-tir': (_) => dailyTirJson(),
          '/statistics/cgm-stats': (_) => cgmStatsJson(),
          '/statistics/meal-dose-stats': http500,
        }),
      );

      await pumpStranku(tester);

      // Ostatní sekce žijí dál: TIR trend se vykreslil (⛔ jedna 500 nesmí
      // strhnout ostatní).
      expect(
        find.byWidgetPredicate(
          (w) => w is InfoButton && w.title == 'TIR trend po dnech',
        ),
        findsOneWidget,
      );

      final texty = textyKarty(tester);
      final stres = texty.where((t) => t.contains('Stres × Glykémie'));
      expect(stres, hasLength(1));
      expect(stres.single, contains('nenačetlo se'));
      expect(stres.single, isNot(contains('zatím')));

      final kategorie = texty.where((t) => t.contains('dle kategorie'));
      expect(kategorie.single, contains('nenačetlo se'));

      // Sekce, co odpověděly prázdně, říkají poctivě „zatím" — s pokrokem.
      final iob = texty.where((t) => t.contains('IOB × Glykémie'));
      expect(iob.single, contains('zatím jich je 0'));

      expect(texty.where((t) => t.contains('nenačetly se')), isEmpty,
          reason: 'společný řádek patří jen stavu „selhalo VŠECHNO"',);
    });
  });
}
