/// ════════════════════════════════════════════════════════════════════════
/// ⭐ B7 (M5, 30. 9. 2026) — Statistiky → Den: ťuknutí na datum / „Dnes"
/// otevře kalendář (dřív jen šipky ← → po jednom dni).
///
/// Rozsah kalendáře: 2 roky zpět (kalendářně) až dnešek, ⛔ budoucnost ne.
/// Vybraný den se hned ukáže (popisek + nový dotaz na kartu Výživa).
///
/// „Dnes spadne": před B7 na popisku dne nic nereagovalo (klíč
/// `b7_den_kalendar` neexistoval) a `rozsahKalendareDne` /
/// `omezDenNaRozsah` se nepřeloží.
///
///     cd mobile && flutter test test/presentation/b7_statistiky_kalendar_2026_09_30_test.dart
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

class _MockApiClient extends Mock implements ApiClient {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  group('rozsah kalendáře', () {
    test('2 roky zpět kalendářně až dnes (⛔ budoucnost)', () {
      final r = rozsahKalendareDne(DateTime(2026, 9, 30, 21, 15));
      expect(r.start, DateTime(2024, 9, 30));
      expect(r.end, DateTime(2026, 9, 30));
    });

    test('přestupný den: 29. 2. 2028 ⇒ 2 roky zpět = 1. 3. 2026 (bez pádu)',
        () {
      final r = rozsahKalendareDne(DateTime(2028, 2, 29));
      expect(r.start, DateTime(2026, 3, 1));
    });

    test('den mimo rozsah se ořízne (kalendář by jinak spadl na assert)', () {
      final r = DateTimeRange(
        start: DateTime(2024, 9, 30),
        end: DateTime(2026, 9, 30),
      );
      expect(omezDenNaRozsah(DateTime(2027, 1, 1), r), DateTime(2026, 9, 30));
      expect(omezDenNaRozsah(DateTime(2020, 1, 1), r), DateTime(2024, 9, 30));
      expect(
        omezDenNaRozsah(DateTime(2025, 5, 5, 13, 30), r),
        DateTime(2025, 5, 5),
      );
    });
  });

  group('Statistiky → Den → kalendář', () {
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

    testWidgets(
        '⭐ ťuknutí na „Dnes" ⇒ kalendář (max dnes, 2 roky zpět); výběr dne '
        '⇒ popisek i dotaz na ten den', (tester) async {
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
      await tester.tap(find.text('Den').first);
      await pumpni(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('t2c_den_popis'))).data,
        'Dnes',
      );

      await tester.tap(find.byKey(const Key('b7_den_kalendar')));
      await pumpni(tester);
      final dialog = find.byType(DatePickerDialog);
      expect(dialog, findsOneWidget);
      final dnes = DateUtils.dateOnly(DateTime.now());
      final picker = tester.widget<DatePickerDialog>(dialog);
      expect(picker.lastDate, dnes, reason: '⛔ budoucnost');
      expect(picker.firstDate, rozsahKalendareDne(dnes).start);
      expect(picker.helpText, 'Vyberte den');

      // Vybrat 1. den aktuálního měsíce a potvrdit (poslední tlačítko = OK).
      await tester.tap(
        find
            .descendant(of: dialog, matching: find.text('1'))
            .hitTestable()
            .first,
      );
      await pumpni(tester);
      await tester.tap(
        find.descendant(of: dialog, matching: find.byType(TextButton)).last,
      );
      await pumpni(tester);

      expect(find.byType(DatePickerDialog), findsNothing);
      final prvni = DateTime(dnes.year, dnes.month, 1);
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(
        tester.widget<Text>(find.byKey(const Key('t2c_den_popis'))).data,
        popisDne(cs, prvni, dnes: dnes),
      );
      expect(dotazyNaDen.last, datumProServer(prvni));
    });
  });
}
