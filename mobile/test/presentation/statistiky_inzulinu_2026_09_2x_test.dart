/// ════════════════════════════════════════════════════════════════════════
/// 📊 V3-C (audit 2026-09-23, realizace 26. 9. 2026) — obrazovka Statistiky
///
/// M31: „Měsíc" a „3 měsíce" se ptaly na IOB × CGM za 720 / 2160 h a na stres
///      za 90 dní — server má meze 168 h / 30 dní ⇒ vždy 422 a sekce hlásila
///      „nenačetlo se" jako při výpadku. Varianta B (měření výkonu viz záznam
///      `vlny/zaznamy/V3-C.md`): appka se ptá nejvýš na meze serveru a sekce
///      to ⛔ NEPOTICHU přizná popiskem „Jen posledních 7 / 30 dní".
/// M32: rychlé přepnutí Týden → Měsíc — pozdě doběhnutá odpověď za týden
///      přepsala měsíční čísla. Teď platí jen poslední načítání (`_requestGen`).
///
/// ⚠️ Flutter se v běhu auditu nespouští — test ověří majitel:
///     .\scripts\gb.ps1 mobil
///     (cd mobile && flutter test test/presentation/statistiky_inzulinu_2026_09_2x_test.dart)
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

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

class MockApiClient extends Mock implements ApiClient {}

/// Co má fake server odpovědět (`endsWith` cesty). Může vrátit i Future —
/// tak se v testu M32 drží odpověď, dokud ji test nepustí.
typedef Odpoved = FutureOr<Object?> Function(RequestOptions o);

/// Zaznamenané dotazy: cesta → seznam query parametrů.
typedef Zaznam = Map<String, List<Map<String, dynamic>>>;

/// Dio odpovídající v interceptoru — ⛔ žádné spojení. Neuvedená cesta ⇒
/// 200 s prázdným seznamem. Každý dotaz se zapíše do [zaznam].
Dio fakeDio(Map<String, Odpoved> cesty, Zaznam zaznam) => Dio()
  ..interceptors.add(
    InterceptorsWrapper(
      onRequest: (o, handler) async {
        zaznam
            .putIfAbsent(o.path, () => <Map<String, dynamic>>[])
            .add(Map<String, dynamic>.of(o.queryParameters));
        for (final e in cesty.entries) {
          if (o.path.endsWith(e.key)) {
            final r = await e.value(o);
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

Map<String, dynamic> cgmStatsJson(int totalReadings) => {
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
      'total_readings': totalReadings,
      'sensor_active_percent': 96.0,
      'tir_low': 3.9,
      'tir_high': 10.0,
    };

List<Map<String, dynamic>> iobJson() => [
      for (var i = 0; i < 12; i++)
        {
          'timestamp': DateTime.utc(2026, 9, 20, 10, 5 * i).toIso8601String(),
          'iob_value': 1.2,
          'cgm_value': 6.0 + i / 10,
        },
    ];

List<Map<String, dynamic>> stresJson() => [
      for (var i = 0; i < 12; i++)
        {
          'timestamp': DateTime.utc(2026, 9, 20, 10, 5 * i).toIso8601String(),
          'stress': 20 + 5 * i,
          'cgm_value': 6.5,
        },
    ];

void main() {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  if (binding is AutomatedTestWidgetsFlutterBinding) {
    binding.defaultTestTimeout = const Timeout(Duration(seconds: 30));
  }
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ─────────────────────────── M31: čisté části ───────────────────────────

  group('M31 — popisek zkráceného období', () {
    // PA-P3a: text je v ARB (`insulinStatsShortenedPeriod`) ⇒ čeština.
    final l10n = lookupAppLocalizations(const Locale('cs'));

    test('sekce ukazuje celé vybrané období ⇒ žádný popisek', () {
      expect(popisekZkracenehoObdobi(l10n, 7, 7), isNull);
      expect(popisekZkracenehoObdobi(l10n, 30, 30), isNull);
    });

    test('⭐ „Měsíc" u IOB (mez 7 dní) ⇒ „Jen posledních 7 dní"', () {
      expect(
        popisekZkracenehoObdobi(l10n, 30, 7),
        contains('posledních 7 dní'),
      );
      expect(
        popisekZkracenehoObdobi(l10n, 90, 30),
        contains('posledních 30 dní'),
      );
    });
  });

  group('M31 — StatisticsService se nikdy neptá za mez serveru', () {
    test('⭐ 2160 h / 90 dní ⇒ dotaz na 168 h / 30 dní', () async {
      final zaznam = <String, List<Map<String, dynamic>>>{};
      final sluzba = StatisticsService(dio: fakeDio({}, zaznam));

      await sluzba.getIOBCGMOverlay(hours: 2160);
      await sluzba.getStressCGM(days: 90);

      expect(StatisticsService.maxIobCgmHours, 168);
      expect(StatisticsService.maxStressDays, 30);
      expect(
        zaznam['/api/v1/statistics/iob-cgm-overlay']!.single['hours'],
        168,
        reason: 'server má `hours ≤ 168` — víc je vždy 422',
      );
      expect(
        zaznam['/api/v1/statistics/stress-cgm']!.single['days'],
        30,
        reason: 'server má `days ≤ 30` — víc je vždy 422',
      );
    });
  });

  // ──────────────────────────── obrazovka ─────────────────────────────────

  group('InsulinStatisticsPage — M31 / M32', () {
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
    Future<void> pumpni(WidgetTester tester) async {
      for (var i = 0; i < 8; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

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
      await pumpni(tester);
    }

    Future<void> prepni(WidgetTester tester, String obdobi) async {
      await tester.tap(find.text(obdobi).first);
      await pumpni(tester);
    }

    testWidgets(
        '⭐ M31: všechna tři období ⇒ IOB ≤ 168 h, stres ≤ 30 dní, '
        'zkrácení je vidět popiskem', (tester) async {
      final zaznam = <String, List<Map<String, dynamic>>>{};
      await pripravDi(
        fakeDio(
          {
            '/statistics/iob-cgm-overlay': (_) => iobJson(),
            '/statistics/stress-cgm': (_) => stresJson(),
          },
          zaznam,
        ),
      );

      await pumpStranku(tester);
      // Týden: obě sekce ukazují celé období ⇒ bez popisku.
      expect(find.byKey(const Key('stat_iob_obdobi')), findsNothing);
      expect(find.byKey(const Key('stat_stres_obdobi')), findsNothing);

      await prepni(tester, 'Měsíc');
      final iobPopisek = find.byKey(const Key('stat_iob_obdobi'));
      expect(iobPopisek, findsOneWidget,
          reason: '⛔ pod „Měsíc" nesmí potichu stát graf za 7 dní',);
      expect(
        tester.widget<Text>(iobPopisek).data,
        contains('posledních 7 dní'),
      );
      // Stres má mez 30 dní ⇒ „Měsíc" je celý.
      expect(find.byKey(const Key('stat_stres_obdobi')), findsNothing);

      await prepni(tester, '3 měsíce');
      expect(find.byKey(const Key('stat_iob_obdobi')), findsOneWidget);
      final stresPopisek = find.byKey(const Key('stat_stres_obdobi'));
      expect(stresPopisek, findsOneWidget);
      expect(
        tester.widget<Text>(stresPopisek).data,
        contains('posledních 30 dní'),
      );

      final iobDotazy = zaznam['/api/v1/statistics/iob-cgm-overlay']!;
      final stresDotazy = zaznam['/api/v1/statistics/stress-cgm']!;
      expect(iobDotazy, hasLength(3));
      expect(stresDotazy, hasLength(3));
      for (final q in iobDotazy) {
        expect(q['hours'] as int, lessThanOrEqualTo(168),
            reason: 'dotaz za mezí serveru = vždy 422: $q',);
      }
      for (final q in stresDotazy) {
        expect(q['days'] as int, lessThanOrEqualTo(30),
            reason: 'dotaz za mezí serveru = vždy 422: $q',);
      }
      // Ostatní sekce jedou dál za CELÉ vybrané období.
      final cgmDny = zaznam['/api/v1/statistics/cgm-stats']!
          .map((q) => q['days'])
          .toList();
      expect(cgmDny, [7, 30, 90]);
    });

    testWidgets(
        '⭐ M32: pozdní odpověď za týden NEpřepíše měsíc '
        '(Týden → Měsíc, měsíc doběhne dřív)', (tester) async {
      final zaznam = <String, List<Map<String, dynamic>>>{};
      final brana = {7: Completer<void>(), 30: Completer<void>()};
      await pripravDi(
        fakeDio(
          {
            '/statistics/cgm-stats': (o) async {
              final dny = o.queryParameters['days'] as int;
              await brana[dny]!.future;
              // Týden = 1111 měření, měsíc = 4444 — poznají se na dlaždici
              // „Měření" v CGM přehledu.
              return cgmStatsJson(dny == 7 ? 1111 : 4444);
            },
          },
          zaznam,
        ),
      );

      await pumpStranku(tester); // týden se načítá, odpověď visí
      await prepni(tester, 'Měsíc'); // měsíc se načítá, odpověď visí

      brana[30]!.complete(); // měsíc doběhne PRVNÍ
      await pumpni(tester);
      expect(find.text('4444'), findsOneWidget);

      brana[7]!.complete(); // týden doběhne AŽ PO NĚM
      await pumpni(tester);

      expect(find.text('4444'), findsOneWidget,
          reason: 'vybraný je „Měsíc" — musí zůstat měsíční čísla',);
      expect(find.text('1111'), findsNothing,
          reason: '⛔ opožděná odpověď za týden přepsala měsíc',);
    });
  });
}
