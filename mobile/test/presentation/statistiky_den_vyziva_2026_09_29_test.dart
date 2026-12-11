/// ════════════════════════════════════════════════════════════════════════
/// T2-C (T1-10, O5 A) — Statistiky → rozsah „Den" se šipkami ← → a karta
/// Výživa. Neúplná data ⇒ „Z N jídel má údaje M" + „nejméně X",
/// ⛔ neznámé ≠ 0. Výchozí rozsah zůstává „Týden" (neinvazivní).
///
/// „Dnes spadne": rozsah „Den" ani karta Výživa před T2-C neexistují.
///
///     cd mobile && flutter test test/presentation/statistiky_den_vyziva_2026_09_29_test.dart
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

import 'package:mobile/core/nutrition/nutrition_values.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/widgets/nutrition_day_card.dart';

class _MockApiClient extends Mock implements ApiClient {}

Map<String, dynamic> _denJson({required int jidel, required int uplnych}) => {
      'date': '2026-09-29',
      'timezone': 'Europe/Prague',
      'meal_count': jidel,
      'fully_known_count': uplnych,
      'is_complete': jidel == uplnych,
      'nutrients': {
        'kcal': {'sum': 300, 'known_count': 1, 'unknown_count': jidel - 1},
        'carbs_g': {'sum': 60, 'known_count': jidel, 'unknown_count': 0},
        'protein_g': {'sum': null, 'known_count': 0, 'unknown_count': jidel},
        'fat_g': {'sum': 5, 'known_count': 1, 'unknown_count': jidel - 1},
        'fiber_g': {'sum': 2, 'known_count': 1, 'unknown_count': jidel - 1},
      },
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  Widget obal(Widget w) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: w)),
      );

  group('karta Výživa', () {
    testWidgets('⭐ 2 jídla, jedno bez kcal ⇒ „Z 2 jídel má údaje 1", '
        '„nejméně 300 kcal · 1 bez údaje", bílkoviny „nevím"', (tester) async {
      await tester.pumpWidget(
        obal(
          NutritionDayCard(
            den: DateTime(2026, 9, 29),
            nacist: (d) async =>
                VyzivaDne.zeServeru(_denJson(jidel: 2, uplnych: 1), d),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('t2c_vyziva_neuplne')), findsOneWidget);
      expect(find.text('Z 2 jídel má údaje 1.'), findsOneWidget);
      expect(find.textContaining('nejméně 300 kcal'), findsOneWidget);
      expect(find.textContaining('1 bez údaje'), findsWidgets);
      expect(find.text('60 g'), findsOneWidget, reason: 'sacharidy úplné');
      expect(find.textContaining('nevím'), findsOneWidget);
      expect(find.text('300 kcal'), findsNothing,
          reason: '⛔ neúplný součet se nevydává za přesný',);
      expect(find.text('0 g'), findsNothing, reason: '⛔ neznámé ≠ 0');
    });

    testWidgets('prázdný den ⇒ „žádné jídlo" (⛔ ne nuly); chyba ⇒ hláška',
        (tester) async {
      await tester.pumpWidget(
        obal(
          NutritionDayCard(
            den: DateTime(2026, 9, 29),
            nacist: (d) async => vyzivaDneZeZaznamu(d, const []),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('t2c_vyziva_zadne_jidlo')), findsOneWidget);
      expect(find.textContaining('0 kcal'), findsNothing);

      await tester.pumpWidget(
        obal(
          NutritionDayCard(
            key: UniqueKey(),
            den: DateTime(2026, 9, 29),
            nacist: (_) async => throw Exception('x'),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('t2c_vyziva_selhalo')), findsOneWidget);
    });

    testWidgets('dopočet z telefonu je označený', (tester) async {
      await tester.pumpWidget(
        obal(
          NutritionDayCard(
            den: DateTime(2026, 9, 29),
            nacist: (d) async => VyzivaDne(
              datum: d,
              pocetJidel: 1,
              uplnychJidel: 0,
              sacharidy:
                  const SoucetZiviny(soucet: 20, znamych: 1, neznamych: 0),
              kcal: const SoucetZiviny(soucet: null, znamych: 0, neznamych: 1),
              bilkoviny:
                  const SoucetZiviny(soucet: null, znamych: 0, neznamych: 1),
              tuky: const SoucetZiviny(soucet: null, znamych: 0, neznamych: 1),
              vlaknina:
                  const SoucetZiviny(soucet: null, znamych: 0, neznamych: 1),
              zdroj: ZdrojVyzivyDne.telefon,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('t2c_vyziva_z_telefonu')), findsOneWidget);
    });
  });

  group('Statistiky → Den', () {
    late AppDatabase db;
    late List<String> dotazyNaDen;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dotazyNaDen = <String>[];
      final dio = Dio()
        ..interceptors.add(
          InterceptorsWrapper(
            onRequest: (o, h) {
              if (o.path.endsWith('/statistics/nutrition/day')) {
                dotazyNaDen.add(o.queryParameters['date'] as String);
                return h.resolve(
                  Response<Object?>(
                    requestOptions: o,
                    statusCode: 200,
                    data: _denJson(jidel: 2, uplnych: 1),
                  ),
                );
              }
              return h.resolve(
                Response<Object?>(
                  requestOptions: o,
                  statusCode: 200,
                  data: <dynamic>[],
                ),
              );
            },
          ),
        );
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AppDatabase>(db);
      GetIt.instance.registerSingleton<InsulinDoseDao>(InsulinDoseDao(db));
      GetIt.instance
          .registerSingleton<GlucoseReadingDao>(GlucoseReadingDao(db));
      final api = _MockApiClient();
      when(() => api.dio).thenReturn(dio);
      GetIt.instance.registerSingleton<ApiClient>(api);
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> pumpni(WidgetTester tester) async {
      for (var i = 0; i < 8; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    testWidgets('⭐ výchozí je Týden; „Den" ⇒ karta Výživa za dnešek; ← ⇒ '
        'včera (nový dotaz), → dnes; do budoucna ⛔', (tester) async {
      tester.view.physicalSize = const Size(1200, 4000);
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
      await pumpni(tester);
      expect(find.byKey(const Key('t2c_statistiky_den')), findsNothing,
          reason: 'výchozí rozsah zůstává Týden',);

      await tester.tap(find.text('Den').first);
      await pumpni(tester);
      expect(find.byKey(const Key('t2c_statistiky_den')), findsOneWidget);
      expect(find.byKey(const Key('t2c_karta_vyziva')), findsOneWidget);
      expect(
        tester.widget<Text>(find.byKey(const Key('t2c_den_popis'))).data,
        'Dnes',
      );
      final dnes = DateTime.now();
      expect(dotazyNaDen.last, datumProServer(dnes));
      final dalsi = tester.widget<IconButton>(
        find.byKey(const Key('t2c_den_dalsi')),
      );
      expect(dalsi.onPressed, isNull, reason: 'do budoucna nejde');

      await tester.tap(find.byKey(const Key('t2c_den_predchozi')));
      await pumpni(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('t2c_den_popis'))).data,
        'Včera',
      );
      expect(
        dotazyNaDen.last,
        datumProServer(DateTime(dnes.year, dnes.month, dnes.day - 1)),
      );
      expect(find.text('Z 2 jídel má údaje 1.'), findsOneWidget);

      await tester.tap(find.byKey(const Key('t2c_den_dalsi')));
      await pumpni(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('t2c_den_popis'))).data,
        'Dnes',
      );
    });
  });
}
