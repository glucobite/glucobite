/// ════════════════════════════════════════════════════════════════════════
/// 📉 „D1-3 — prázdné `SizedBox.shrink()` na Statistikách" (23. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// Audit ukázal na dvě prázdná místa v `insulin_statistics_page.dart`:
///   * `_ChybejiciSekce.build` — `chybi.isEmpty ⇒ SizedBox.shrink()`
///   * `_TIRTrendChart.build`  — `data.isEmpty ⇒ SizedBox.shrink()`
///
/// ⭐⭐ „Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje."
/// Prázdno smí zůstat prázdnem JEN tehdy, když ten samý důvod uživateli
/// řekne někdo jiný. Po prověření je to u obou případů splněné:
///   * karta mlčí jen tehdy, když ⛔ NECHYBÍ NIC (všech šest sekcí `ok`);
///   * graf TIR se staví jen pod `if (dailyTIR.isNotEmpty)` a ❔ nenačtení
///     i ✅ prázdný výsledek přiznává karta „Co tu zatím není".
/// ⛔ Vlastní prázdný stav uvnitř grafu by byl LEŽ — z `List<DailyTIR>` ⛔
/// NEJDE poznat „dat není" od „nenačetlo se"; ten rozdíl zná jen
/// `StatsResult` o patro výš.
///
/// CO SE HLÍDÁ
///   A. Karta mlčí ⭐ JEN při „všechno ok" — každá jednotlivá sekce
///      v `empty` i ve `failed` stavu ji rozsvítí (⛔ žádná sekce nemizí
///      beze slova).
///   B. `empty` ⇒ text mluví o datech; `failed` ⇒ text mluví o načtení a
///      ⛔ NIKDY neříká „nemáte / zatím" (to by byla lež o příčině).
///   C. 🔒 obrazovka: 200 s prázdným `daily-tir` ⇒ graf se ⛔ nevykreslí,
///      ale karta to PŘIZNÁ. Při 500 na témže endpointu je graf taky pryč,
///      a karta říká „nenačetlo se", ⛔ ne „zatím není ani jeden celý den".
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `radek()` vrací `null` i pro `failed` → A, B, C.
///   * `chybejiciSekceStatistik` vrací `[]`, když je `pocet == 0` → A.
///   * text pro `failed` přepsán na „zatím nemáte data" → B, C.
///
///     cd mobile && flutter test test/statistiky_prazdne_grafy_2026_09_23_test.dart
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

typedef Odpoved = Object? Function(RequestOptions o);

/// Dio odpovídající přímo v interceptoru — ⛔ žádné spojení, žádný timer.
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

DioException http500(RequestOptions o) => DioException.badResponse(
      statusCode: 500,
      requestOptions: o,
      response: Response<Object?>(
        requestOptions: o,
        statusCode: 500,
        data: 'Internal Server Error',
      ),
    );

void main() {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  if (binding is AutomatedTestWidgetsFlutterBinding) {
    binding.defaultTestTimeout = const Timeout(Duration(seconds: 30));
  }
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ───────────── A + B: čistá funkce, která o mlčení rozhoduje ────────────

  group('⭐ Mlčet se smí JEN když nechybí nic', () {
    const ok = (vysledek: StatsOutcome.ok, pocet: 50);
    const prazdno = (vysledek: StatsOutcome.empty, pocet: 0);
    const selhalo = (vysledek: StatsOutcome.failed, pocet: 0);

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

    test('všech šest sekcí ok ⇒ prázdný seznam — TO je ten jediný `shrink()`',
        () {
      expect(karta(), isEmpty,
          reason: '⭐ když nechybí nic, ⛔ není co přiznávat',);
    });

    /// Každá sekce zvlášť: `empty` i `failed` MUSÍ dát právě jeden řádek.
    final sekce = <String, List<(String, String)> Function(StavSekce)>{
      'Glykémie — přehled': (s) => karta(cgmStats: s),
      'TIR trend po dnech': (s) => karta(dailyTir: s),
      'IOB × Glykémie': (s) => karta(iobCgm: s),
      'Stres × Glykémie': (s) => karta(stressCgm: s),
      'Citlivost na inzulín (ISF)': (s) => karta(isf: s),
      'Průměrné dávkování dle kategorie jídla': (s) => karta(mealDose: s),
    };

    for (final e in sekce.entries) {
      test('„${e.key}" — prázdno se ⛔ nezamlčí a mluví o DATECH', () {
        final radky = e.value(prazdno);

        expect(radky, hasLength(1), reason: '⛔ sekce nesmí zmizet beze slova');
        expect(radky.single.$1, contains(e.key));
        expect(radky.single.$2, isNot(contains('nenačetlo')),
            reason: '✅ server odpověděl — ⛔ nevymýšlet si poruchu',);
      });

      test('„${e.key}" — ❔ nenačtení se ⛔ nevydává za „nemáte data"', () {
        final radky = e.value(selhalo);

        expect(radky, hasLength(1));
        expect(radky.single.$1, contains(e.key));
        expect(radky.single.$2, contains('nenačetlo se'));
        expect(radky.single.$2, isNot(contains('zatím')),
            reason: '⛔ „zatím" tvrdí příčinu, kterou neznáme',);
        expect(radky.single.$2, isNot(contains('nemáte')));
      });
    }
  });

  // ──────────── C: obrazovka — graf zmizí, ale důvod je vidět ─────────────

  group('🔒 TIR trend: graf zmizí, důvod ⛔ nikdy', () {
    late AppDatabase db;

    Future<void> pripravDi(Dio dio) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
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

    /// ⚠️ NE `pumpAndSettle` — fl_chart animace by ho vyčerpaly.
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

    Finder grafTir() => find.byWidgetPredicate(
          (w) => w is InfoButton && w.title == 'TIR trend po dnech',
        );

    List<String> textyKarty(WidgetTester tester) => tester
        .widgetList<RichText>(find.byType(RichText))
        .map((w) => w.text.toPlainText())
        .toList();

    testWidgets('200 s prázdným seznamem ⇒ graf pryč, karta řekne „zatím"',
        (tester) async {
      await pripravDi(fakeDio({}));
      await pumpStranku(tester);

      expect(grafTir(), findsNothing,
          reason: 'prázdný graf by byl horší než žádný',);

      final tir = textyKarty(tester).where((t) => t.contains('TIR trend'));
      expect(tir, hasLength(1),
          reason: '⛔ sekce nesmí zmizet beze slova — karta to musí přiznat',);
      expect(tir.single, contains('zatím'));
      expect(tir.single, isNot(contains('nenačetlo se')),
          reason: '✅ server odpověděl — ⛔ nehlásit poruchu, která nebyla',);
    });

    testWidgets('500 ⇒ graf pryč taky, ale karta říká „nenačetlo se"',
        (tester) async {
      await pripravDi(fakeDio({'/statistics/daily-tir': http500}));
      await pumpStranku(tester);

      expect(grafTir(), findsNothing);

      final tir = textyKarty(tester).where((t) => t.contains('TIR trend'));
      expect(tir, hasLength(1));
      expect(tir.single, contains('nenačetlo se'));
      expect(tir.single, isNot(contains('zatím')),
          reason: '⛔⛔ TOHLE je ta zakázaná záměna: chyba načtení ⛔ NESMÍ '
              'vypadat jako „nemáte data"',);
    });
  });
}
