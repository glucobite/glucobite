// 🔴 Popisek „TIR trend po dnech" na obrazovce Statistiky.
//
// PROČ TENHLE SOUBOR EXISTUJE (2026-09-18)
// ----------------------------------------
// Do 18. 9. 2026 stálo v `insulin_statistics_page.dart` natvrdo
// „(3.9–10.0 mmol/L)". Souběžná serverová změna (backend 1.18.0) udělala TIR
// závislý na CÍLI PACIENTA ⇒ ten text se stal ⛔ NEPRAVDIVÝM: graf mohl
// ukazovat TIR pro rozmezí 4,0–9,0 a popisek pod ním tvrdil 3,9–10,0.
// ⛔ Špatně popsané klinické číslo je horší než žádné — pacient podle něj
// mění dávkování.
//
// ⚠️ Mobilní oprava vyšla v APK 1.9.0+15 ⛔ bez jediného testu (sada zůstala
// na 1164 jako u 1.8.0+14). Tenhle soubor tu díru zavírá na obou stranách:
//   1. ⭐ se staženými statistikami popisek ukazuje MEZE PACIENTA,
//   2. ⛔ bez nich ⛔ NEDOSAZUJE 3,9–10,0 — přizná, že rozmezí neznáme.
//      ⭐ Radši ticho než vymyšlené číslo.
//
// ⚠️ Bod 2 je ta zrádnější polovina: `_cgmStats` může být `null` (CGM přehled
// se nenačetl), zatímco TIR trend se načetl a graf se kreslí. Právě tam by
// „asi to bude 3,9–10,0" bylo tou lží, kterou celá změna odstraňuje.
//
// ⛔ Nic z toho se nedotýká výpočtu dávky ani alarmů — testuje se výhradně
//    TEXT, který appka zobrazí.
//
//     cd mobile && flutter test test/presentation/insulin_statistics_tir_popisek_test.dart
import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/widgets/info_button.dart';

class MockApiClient extends Mock implements ApiClient {}

/// Fake `/api/v1/statistics/*`. Odpovídá se přímo v interceptoru, takže
/// ⛔ nevzniká žádné spojení ani časovač.
///
/// [cgmStats] = `null` napodobuje „CGM přehled se nenačetl" (server vrátil
/// chybu, `StatisticsService.getCGMStats` to spolkne a vrátí `null`) —
/// ⭐ přesně ten stav, kvůli kterému tenhle soubor vznikl.
MockApiClient _statsApi({Map<String, dynamic>? cgmStats}) {
  final dio = Dio()
    ..interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) {
          final cesta = options.path;
          if (cesta.endsWith('/statistics/cgm-stats')) {
            if (cgmStats == null) {
              return handler.reject(
                DioException(
                  requestOptions: options,
                  message: 'CGM přehled se nenačetl',
                ),
                true,
              );
            }
            return handler.resolve(Response<Map<String, dynamic>>(
              requestOptions: options,
              statusCode: 200,
              data: cgmStats,
            ),);
          }
          if (cesta.endsWith('/statistics/daily-tir')) {
            // ⭐ Trend se načetl — popisek se tedy VYKRESLÍ i ve chvíli,
            // kdy přehled chybí. Bez tohohle by se druhý test tvářil zeleně,
            // jen protože se InfoButton vůbec nezobrazil (= mrtvý test).
            return handler.resolve(Response<List<dynamic>>(
              requestOptions: options,
              statusCode: 200,
              data: <dynamic>[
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
              ],
            ),);
          }
          if (cesta.endsWith('/statistics/meal-dose-stats')) {
            // Odmítnutím se `getMealDoseStats` vrátí `null` (má vlastní
            // try/catch). ⛔ Nesmí se sem poslat prázdný seznam — endpoint
            // vrací objekt a typová chyba by v logu vypadala jako pád.
            return handler.reject(
              DioException(requestOptions: options, message: 'nepodstatné'),
              true,
            );
          }
          // Zbytek (IOB×CGM, stres, ISF) appku v tomhle testu nezajímá.
          return handler.resolve(Response<List<dynamic>>(
            requestOptions: options,
            statusCode: 200,
            data: <dynamic>[],
          ),);
        },
      ),
    );
  final api = MockApiClient();
  when(() => api.dio).thenReturn(dio);
  return api;
}

Map<String, dynamic> _cgmStatsJson({Object? tirLow, Object? tirHigh}) => {
      'period_days': 7,
      'avg_glucose': 7.2,
      'sd_glucose': 2.1,
      'cv_percent': 29.0,
      'gmi_percent': 6.6,
      'gmi_mmolmol': 49.0,
      'tir_percent': 72.0,
      'tbr1_percent': 3.0,
      'tbr2_percent': 1.0,
      'tar1_percent': 20.0,
      'tar2_percent': 4.0,
      'total_readings': 3800,
      'sensor_active_percent': 96.0,
      if (tirLow != null) 'tir_low': tirLow,
      if (tirHigh != null) 'tir_high': tirHigh,
    };

/// ⛔ PAST (převzato z `day1_empty_states_test.dart`): drift si při odhlášení
/// posledního posluchače query streamu plánuje nulový časovač, na který je
/// widget test přísnější než reálný běh. `closeStreamsSynchronously` ho vypne.
AppDatabase _testDb() => AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );

Widget _wrap(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

/// ⚠️ NE `pumpAndSettle` — stránka kreslí grafy (fl_chart) a `pumpAndSettle`
/// by na jejich animacích vypršel. Pár snímků stačí, aby doběhly Future,
/// na kterých statistiky visí.
///
/// 🪤 PAST, NA KTEROU SE TU DÁ NALETĚT: obsah je v `ListView`, který staví
/// ⛔ JEN VIDITELNÉ potomky. TIR trend je až úplně dole, takže na výchozím
/// testovacím plátně (800×600) se ⛔ vůbec nepostaví — a `findsNothing` by
/// pak vypadalo jako „popisek tam není", ačkoli se jen neodrolovalo.
/// ⭐ Proto se plátno zvětší tak, aby se vešla celá stránka.
Future<void> _pumpStranku(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1200, 6000);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);

  await tester.pumpWidget(_wrap(const InsulinStatisticsPage()));
  for (var i = 0; i < 6; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

/// Vytáhne popisek („description") z otazníčku u nadpisu TIR trendu.
/// ⭐ Čte se přímo z widgetu, ⛔ nemusí se proklikávat dialog.
String _popisekTirTrendu(WidgetTester tester) {
  final finder = find.byWidgetPredicate(
    (w) => w is InfoButton && w.title == 'TIR trend po dnech',
  );
  expect(finder, findsOneWidget,
      reason: '⛔ otazníček u TIR trendu se vůbec nevykreslil — '
          'test by pak hlídal větev, kam se kód nikdy nedostane',);
  return (tester.widget(finder) as InfoButton).description;
}

void main() {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  if (binding is AutomatedTestWidgetsFlutterBinding) {
    binding.defaultTestTimeout = const Timeout(Duration(seconds: 30));
  }
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;

  Future<void> pripravDi({Map<String, dynamic>? cgmStats}) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    db = _testDb();
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AppDatabase>(db);
    GetIt.instance.registerSingleton<InsulinDoseDao>(InsulinDoseDao(db));
    GetIt.instance.registerSingleton<GlucoseReadingDao>(GlucoseReadingDao(db));
    GetIt.instance.registerSingleton<ApiClient>(_statsApi(cgmStats: cgmStats));
  }

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  testWidgets('⭐ se staženými statistikami popisek ukazuje MEZE PACIENTA',
      (tester) async {
    await pripravDi(cgmStats: _cgmStatsJson(tirLow: 4.0, tirHigh: 9.0));

    await _pumpStranku(tester);
    final popisek = _popisekTirTrendu(tester);

    expect(popisek, contains('4,0–9,0 mmol/L'));
    expect(popisek, isNot(contains('3,9')),
        reason: '⛔ tohle je přesně ten nepravdivý text z doby před opravou',);
    expect(popisek, isNot(contains('10,0')));
  });

  testWidgets(
      '⛔ bez načtených statistik popisek NEDOSAZUJE 3,9–10,0 — '
      '⭐ přizná, že rozmezí neznáme', (tester) async {
    // `/statistics/cgm-stats` selže, `/statistics/daily-tir` projde ⇒ graf se
    // kreslí, ale rozmezí, ze kterého jeho čísla vznikla, appka NEZNÁ.
    await pripravDi();

    await _pumpStranku(tester);
    final popisek = _popisekTirTrendu(tester);

    expect(popisek, isNot(contains('3,9')),
        reason: '⛔ „asi to bude 3,9–10,0" je vymyšlené číslo — '
            'a přesně ta lež, kterou tahle změna odstraňuje',);
    expect(popisek, isNot(contains('10,0')));
    expect(popisek, isNot(contains('mmol/L')),
        reason: '⛔ žádné rozmezí se nesmí objevit v ŽÁDNÉ podobě',);
    expect(popisek, contains('nenačetlo'),
        reason: '⭐ neznalost se musí přiznat, ⛔ ne zamlčet',);
  });

  testWidgets('⭐ přísnější cíl (3,5–7,8) se propíše až do popisku',
      (tester) async {
    // Pojistka proti tomu, aby první test prošel náhodou (např. kdyby se
    // popisek bral z jiné, shodou okolností stejné konstanty).
    await pripravDi(cgmStats: _cgmStatsJson(tirLow: 3.5, tirHigh: 7.8));

    await _pumpStranku(tester);

    expect(_popisekTirTrendu(tester), contains('3,5–7,8 mmol/L'));
  });

  testWidgets('⚠️ starší server bez tir_low/tir_high → klinických 3,9–10,0',
      (tester) async {
    // ⭐ Fallback je legitimní JEN tady: statistiky se načetly, jen backend
    // ta pole ještě neposílá. ⛔ Ne v případě, kdy se nenačetly vůbec.
    await pripravDi(cgmStats: _cgmStatsJson());

    await _pumpStranku(tester);

    expect(_popisekTirTrendu(tester), contains('3,9–10,0 mmol/L'));
  });
}
