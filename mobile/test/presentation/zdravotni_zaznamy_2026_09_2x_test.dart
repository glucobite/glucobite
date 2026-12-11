// V4-G (audit 2026-09-23) — zdravotní záznamy v mobilu.
//
//   M52   léčba hypa: čas „v budoucnosti" (> teď + 2 min) = včera (Q20 A)
//   M53   léčba hypa: kusy / gramy se stejnými mezemi jako server
//   CUI01 tlak: dvojí ťuknutí na Uložit = jeden záznam
//   CUI02 tlak: meze serveru (sys 80–250, dia 40–150, puls 30–220)
//   HR03  laboratoř: změna jednotky vyprázdní referenční meze
//   HR05  senzor: offline smazání se dopošle a pull ho nevzkřísí
//   HR07  zásoby: odečet senzoru nese Idempotency-Key (stejný pro tutéž výměnu)
//
//     cd mobile && flutter test test/presentation/zdravotni_zaznamy_2026_09_2x_test.dart
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/core/utils/localized_number.dart'
    show kNeplatneCisloHlaska;
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/rescue_items_api_client.dart';
import 'package:mobile/data/remote/sensor_sessions_api_client.dart';
import 'package:mobile/data/remote/supplies_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/domain/entities/rescue_item.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/blood_pressure/blood_pressure_entry_page.dart';
import 'package:mobile/presentation/pages/cgm/sensor_session_card.dart';
import 'package:mobile/presentation/pages/labs/labs_page.dart';
import 'package:mobile/presentation/widgets/rescue_dialog.dart';

import '../helpers/mock_sync_service.dart';

class _MockConnectivity extends Mock implements ConnectivityService {}

class _MockRescueItemsApi extends Mock implements RescueItemsApiClient {}

class _MockSensorApi extends Mock implements SensorSessionsApiClient {}

class _MockDio extends Mock implements Dio {}

const _tablets = RescueItem(
  itemKey: 'glucose_tablet',
  name: 'Glukózové tablety',
  unitLabel: 'tableta',
  gramsPerUnit: 4,
  carbType: CarbType.glucose,
  isDefault: true,
);

Widget _lokalizovane(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

Future<void> _dobehnout() async {
  for (var i = 0; i < 20; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  setUpAll(() {
    registerFallbackValue(Options());
  });

  // ═══════════════════════════════════════════════════════════════ M52
  group('M52 — čas léčby hypa bez data (Q20 A)', () {
    test('⭐ 00:05 zadáno 23:55 ⇒ včera 23:55', () {
      // Dnes (_buildTimestamp s DNEŠNÍM datem) by vyšlo 26. 9. 23:55 = budoucnost.
      final ted = DateTime(2026, 9, 26, 0, 5);
      final t = casLecbyZVolby(ted, const TimeOfDay(hour: 23, minute: 55));
      expect(t, DateTime(2026, 9, 25, 23, 55));
    });

    test('00:05 zadáno 00:01 ⇒ dnes', () {
      final ted = DateTime(2026, 9, 26, 0, 5);
      expect(
        casLecbyZVolby(ted, const TimeOfDay(hour: 0, minute: 1)),
        DateTime(2026, 9, 26, 0, 1),
      );
    });

    test('tolerance 2 min: +2 min ještě dnes, +3 min už včera', () {
      final ted = DateTime(2026, 9, 26, 10, 0, 30);
      expect(
        casLecbyZVolby(ted, const TimeOfDay(hour: 10, minute: 2)),
        DateTime(2026, 9, 26, 10, 2),
      );
      expect(
        casLecbyZVolby(ted, const TimeOfDay(hour: 10, minute: 3)),
        DateTime(2026, 9, 25, 10, 3),
      );
    });

    test('přes hranici měsíce: 1. 10. 00:05, 23:55 ⇒ 30. 9.', () {
      final ted = DateTime(2026, 10, 1, 0, 5);
      expect(
        casLecbyZVolby(ted, const TimeOfDay(hour: 23, minute: 55)),
        DateTime(2026, 9, 30, 23, 55),
      );
    });

    test('⛔ kontrakt V4-F1: createdAtLocal zůstává „teď" (klíč idempotence)', () {
      final kod = File('lib/presentation/widgets/rescue_dialog.dart')
          .readAsStringSync();
      expect(kod, contains('createdAtLocal: now,'));
      expect(kod, contains('casLecbyZVolby(DateTime.now(), _selectedTime)'));
    });
  });

  // ═══════════════════════════════════════════════════════════════ M53
  group('M53 — meze léčby hypa = meze serveru', () {
    // PA-P3a: hlášky jsou v ARB; funkce berou l10n (hlídá se cs).
    final cs = lookupAppLocalizations(const Locale('cs'));
    test('počet kusů', () {
      expect(chybaPoctuKusuLecby(cs, '4'), isNull);
      expect(chybaPoctuKusuLecby(cs, '0,5'), isNull);
      expect(chybaPoctuKusuLecby(cs, '100'), isNull);
      expect(chybaPoctuKusuLecby(cs, '150'), isNotNull);
      expect(chybaPoctuKusuLecby(cs, '0'), isNotNull, reason: '0 ks nedává smysl');
      expect(chybaPoctuKusuLecby(cs, '-2'), isNotNull);
      expect(chybaPoctuKusuLecby(cs, 'abc'), isNotNull);
      expect(chybaPoctuKusuLecby(cs, ''), isNotNull);
    });

    test('gramy („mimořádně jiná léčba")', () {
      expect(chybaGramuLecby(cs, ''), isNull, reason: 'prázdné = gramy neznáme');
      expect(chybaGramuLecby(cs, '15,5'), isNull);
      expect(chybaGramuLecby(cs, '0'), isNull);
      expect(chybaGramuLecby(cs, '999'), isNull);
      expect(chybaGramuLecby(cs, '-10'), isNotNull);
      expect(chybaGramuLecby(cs, '1000'), isNotNull);
      expect(chybaGramuLecby(cs, 'abc'), isNotNull);
    });

    group('dialog', () {
      late AppDatabase db;
      late RescueEventDao dao;

      setUp(() async {
        SharedPreferences.setMockInitialValues(<String, Object>{});
        db = AppDatabase.forTesting(NativeDatabase.memory());
        dao = db.rescueEventDao;
        final api = _MockRescueItemsApi();
        when(api.list).thenAnswer(
          (_) async => (
            items: const <Map<String, dynamic>>[],
            suggestions: const <Map<String, dynamic>>[],
          ),
        );
        when(() => api.putAll(any())).thenAnswer(
          (_) async => const <Map<String, dynamic>>[],
        );
        final connectivity = _MockConnectivity();
        when(() => connectivity.isOnline).thenReturn(false);
        await GetIt.instance.reset();
        GetIt.instance
          ..registerSingleton<AppDatabase>(db)
          ..registerSingleton<RescueEventDao>(dao)
          ..registerSingleton<AccountScope>(AccountScope())
          ..registerSingleton<ConnectivityService>(connectivity)
          ..registerSingleton<SyncService>(createMockSyncService())
          ..registerSingleton<RescueCatalogService>(
            RescueCatalogService(api: api),
          );
        await GetIt.instance<RescueCatalogService>().save([_tablets]);
      });

      tearDown(() async {
        await GetIt.instance.reset();
        await db.close();
      });

      Future<int> pocet() async => (await dao.getByTimeRange(
            from: DateTime.now().subtract(const Duration(days: 2)),
            to: DateTime.now().add(const Duration(days: 2)),
          ))
              .length;

      Future<void> vyplnitGramyAUlozit(WidgetTester tester, String text) async {
        await tester.tap(find.text('Mimořádně jiná léčba'));
        await tester.pumpAndSettle();
        final pole = find.widgetWithText(TextField, 'Sacharidů celkem (g)');
        await tester.ensureVisible(pole);
        await tester.pumpAndSettle();
        await tester.enterText(pole, text);
        await tester.pumpAndSettle();
        final ulozit = find.widgetWithText(ElevatedButton, 'Uložit');
        await tester.ensureVisible(ulozit);
        await tester.pumpAndSettle();
        await tester.tap(ulozit);
        await tester.pumpAndSettle();
      }

      testWidgets('⭐ nečíselné gramy ⇒ chyba u pole, nic se neuloží',
          (tester) async {
        // Dnes: double.tryParse('abc') == null ⇒ uloží se záznam s neznámými gramy.
        await tester.pumpWidget(
          _lokalizovane(const Scaffold(body: RescueDialog(cgmValue: 3.2))),
        );
        await tester.pumpAndSettle();
        await vyplnitGramyAUlozit(tester, 'abc');
        expect(await pocet(), 0);
        expect(find.text(kNeplatneCisloHlaska), findsOneWidget);
      });

      testWidgets('⭐ 1000 g ⇒ nic se neuloží (server by 422 navždy)',
          (tester) async {
        await tester.pumpWidget(
          _lokalizovane(const Scaffold(body: RescueDialog(cgmValue: 3.2))),
        );
        await tester.pumpAndSettle();
        await vyplnitGramyAUlozit(tester, '1000');
        expect(await pocet(), 0);
      });

      testWidgets('platné gramy se uloží (regrese)', (tester) async {
        await tester.pumpWidget(
          _lokalizovane(const Scaffold(body: RescueDialog(cgmValue: 3.2))),
        );
        await tester.pumpAndSettle();
        await vyplnitGramyAUlozit(tester, '18');
        expect(await pocet(), 1);
      });
    });
  });

  // ═══════════════════════════════════════════════════════════ CUI01/02
  group('CUI02 — meze měření tlaku = server BPCreate', () {
    // PA-P3a (l10n): hlášky jsou z ARB ⇒ funkce dostává `AppLocalizations`.
    final cs = lookupAppLocalizations(const Locale('cs'));

    test('79/50 odmítnuto, 80/40 přijato', () {
      expect(
        chybaMereniTlaku(l10n: cs, systolicky: '79', diastolicky: '50'),
        isNotNull,
      );
      expect(
        chybaMereniTlaku(l10n: cs, systolicky: '80', diastolicky: '40'),
        isNull,
      );
    });

    test('puls 221 / „abc" odmítnut, prázdný povolen', () {
      expect(
        chybaMereniTlaku(
          l10n: cs,
          systolicky: '130',
          diastolicky: '80',
          puls: '221',
        ),
        isNotNull,
      );
      expect(
        chybaMereniTlaku(
          l10n: cs,
          systolicky: '130',
          diastolicky: '80',
          puls: 'abc',
        ),
        isNotNull,
      );
      expect(
        chybaMereniTlaku(
          l10n: cs,
          systolicky: '130',
          diastolicky: '80',
          puls: '72',
        ),
        isNull,
      );
      expect(
        chybaMereniTlaku(l10n: cs, systolicky: '130', diastolicky: '80'),
        isNull,
      );
    });

    test('dia 151, sys 251, sys ≤ dia, poznámka 501 znaků', () {
      expect(
        chybaMereniTlaku(l10n: cs, systolicky: '200', diastolicky: '151'),
        isNotNull,
      );
      expect(
        chybaMereniTlaku(l10n: cs, systolicky: '251', diastolicky: '100'),
        isNotNull,
      );
      expect(
        chybaMereniTlaku(l10n: cs, systolicky: '120', diastolicky: '120'),
        isNotNull,
      );
      expect(
        chybaMereniTlaku(
          l10n: cs,
          systolicky: '120',
          diastolicky: '80',
          poznamka: 'x' * 501,
        ),
        isNotNull,
      );
    });
  });

  group('CUI01 — dvojí ťuknutí na Uložit', () {
    late AppDatabase db;
    late BloodPressureDao dao;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      dao = db.bloodPressureDao;
      await GetIt.instance.reset();
      GetIt.instance
        ..registerSingleton<AppDatabase>(db)
        ..registerSingleton<BloodPressureDao>(dao)
        ..registerSingleton<AccountScope>(AccountScope())
        ..registerSingleton<SyncService>(createMockSyncService());
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<int> pocet() async => (await dao.getByTimeRange(
          from: DateTime.now().subtract(const Duration(days: 2)),
          to: DateTime.now().add(const Duration(days: 2)),
        ))
            .length;

    Future<void> vyplnit(WidgetTester tester, String sys, String dia) async {
      await tester.enterText(
        find.widgetWithText(TextField, 'Systolický (mmHg)'),
        sys,
      );
      await tester.enterText(
        find.widgetWithText(TextField, 'Diastolický (mmHg)'),
        dia,
      );
      await tester.pump();
    }

    testWidgets('⭐ dvě rychlá ťuknutí ⇒ 1 řádek', (tester) async {
      // Dnes: _save bez latche + nové UUID při každém volání ⇒ 2 řádky.
      await tester.pumpWidget(_lokalizovane(const BloodPressureEntryPage()));
      await vyplnit(tester, '130', '80');
      final ulozit = find.text('Uložit měření');
      await tester.ensureVisible(ulozit);
      await tester.tap(ulozit);
      await tester.tap(ulozit);
      await tester.pumpAndSettle();
      expect(await pocet(), 1);
    });

    testWidgets('⭐ 79/50 ⇒ nic se neuloží', (tester) async {
      // Dnes: projde (kontrola jen sys > dia) ⇒ lokálně „uloženo", server 422.
      await tester.pumpWidget(_lokalizovane(const BloodPressureEntryPage()));
      await vyplnit(tester, '79', '50');
      final ulozit = find.text('Uložit měření');
      await tester.ensureVisible(ulozit);
      await tester.tap(ulozit);
      await tester.pumpAndSettle();
      expect(await pocet(), 0);
    });
  });

  // ═══════════════════════════════════════════════════════════════ HR03
  group('HR03 — meze patří k jednotce', () {
    test('změna jednotky ⇒ meze pryč', () {
      expect(mezeNeplatiProJednotku('mmol/mol', '%'), isTrue);
      expect(mezeNeplatiProJednotku('mmol/mol', 'mmol/mo'), isTrue);
    });

    test('stejná jednotka (velikost písmen / mezery) ⇒ meze zůstanou', () {
      expect(mezeNeplatiProJednotku('mmol/mol', ' MMOL/mol '), isFalse);
      expect(mezeNeplatiProJednotku(null, '%'), isFalse);
    });

    test('formulář volá kontrolu při změně jednotky', () {
      final kod =
          File('lib/presentation/pages/labs/labs_page.dart').readAsStringSync();
      expect(kod, contains('onChanged: _onUnitChanged,'));
      expect(kod, contains('_refLowCtrl.clear();'));
    });
  });

  // ═══════════════════════════════════════════════════════════════ HR05
  group('HR05 — offline smazání session senzoru', () {
    late _MockSensorApi api;
    late SensorSessionService svc;
    late bool smazanoNaServeru;
    late List<Map<String, dynamic>> serverovaKopie;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      api = _MockSensorApi();
      smazanoNaServeru = false;
      serverovaKopie = <Map<String, dynamic>>[];
      when(() => api.putAll(any())).thenAnswer((inv) async {
        serverovaKopie = List<Map<String, dynamic>>.from(
          inv.positionalArguments.first as List,
        );
        return const <Map<String, dynamic>>[];
      });
      when(() => api.list(limit: any(named: 'limit'))).thenAnswer(
        (_) async => smazanoNaServeru
            ? const <Map<String, dynamic>>[]
            : serverovaKopie,
      );
      svc = SensorSessionService(api: api);
    });

    DioException vypadek() => DioException(
          requestOptions: RequestOptions(path: '/api/v1/sensors/sessions/x'),
          type: DioExceptionType.connectionError,
        );

    test('⭐ offline smazání poslední session ⇒ po obnovení sítě 0 lokálně, '
        'DELETE zopakován', () async {
      final s = await svc.addSensor(
        startedAt: DateTime.now().subtract(const Duration(days: 3)),
        durationDays: 14,
        sensorType: 'libre3',
      );
      await _dobehnout();
      expect(serverovaKopie, hasLength(1), reason: 'session je zálohovaná');

      // Offline: DELETE selže.
      when(() => api.delete(any())).thenThrow(vypadek());
      await svc.deleteSession(s.id);
      await _dobehnout();
      expect(await svc.getAll(), isEmpty);
      expect(await svc.cekajiciSmazani(), {s.id});

      // Síť zpět: sync volá pullIfEmpty (lokál prázdný!) a push.
      when(() => api.delete(any())).thenAnswer((_) async {
        smazanoNaServeru = true;
      });
      final obnoveno = await svc.pullIfEmpty(force: true);
      await svc.push(force: true);

      // Dnes: DELETE se neopakuje a pull session ze serveru vrátí (1).
      expect(obnoveno, 0);
      expect(await svc.getAll(), isEmpty);
      expect(await svc.cekajiciSmazani(), isEmpty);
      verify(() => api.delete(s.id)).called(greaterThanOrEqualTo(2));
    });

    test('⭐ server DELETE pořád nepotvrdil ⇒ pull tombstonovanou session '
        'neobnoví', () async {
      final s = await svc.addSensor(
        startedAt: DateTime.now().subtract(const Duration(days: 3)),
        durationDays: 14,
      );
      await _dobehnout();
      when(() => api.delete(any())).thenThrow(vypadek());
      await svc.deleteSession(s.id);
      await _dobehnout();

      final obnoveno = await svc.pullIfEmpty(force: true);
      expect(obnoveno, 0);
      expect(await svc.getAll(), isEmpty);
      expect(await svc.cekajiciSmazani(), {s.id}, reason: 'čeká dál');
    });

    test('404 = na serveru už není ⇒ tombstone se uklidí', () async {
      final s = await svc.addSensor(
        startedAt: DateTime.now().subtract(const Duration(days: 1)),
        durationDays: 14,
      );
      await _dobehnout();
      when(() => api.delete(any())).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/x'),
          response: Response<dynamic>(
            requestOptions: RequestOptions(path: '/x'),
            statusCode: 404,
          ),
          type: DioExceptionType.badResponse,
        ),
      );
      await svc.deleteSession(s.id);
      await _dobehnout();
      expect(await svc.cekajiciSmazani(), isEmpty);
    });
  });

  // ═══════════════════════════════════════════════════════════════ HR07
  group('HR07 — odečet senzoru ze zásob s Idempotency-Key', () {
    late _MockDio dio;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      dio = _MockDio();
      when(() => dio.get<dynamic>(any())).thenAnswer(
        (_) async => Response<dynamic>(
          requestOptions: RequestOptions(path: '/api/v1/supplies'),
          statusCode: 200,
          data: <dynamic>[
            <String, dynamic>{'id': 7, 'kind': 'sensor', 'quantity': 3},
          ],
        ),
      );
      await GetIt.instance.reset();
      GetIt.instance
        ..registerSingleton<SuppliesRepository>(
          SuppliesRepository(apiClient: SuppliesApiClient(dio: dio)),
        )
        ..registerSingleton<SensorSessionService>(SensorSessionService());
    });

    tearDown(() async {
      await GetIt.instance.reset();
    });

    test('klíč je odvozený z výměny (session)', () {
      expect(klicOdectuSenzoru('abc-1'), 'sensor-supply:abc-1');
    });

    testWidgets('⭐ ztracená odpověď + opakování ⇒ oba POSTy se STEJNÝM klíčem',
        (tester) async {
      // Dnes: SuppliesRepository.consume ⇒ POST bez hlavičky ⇒ server odečte 2×.
      final klice = <Object?>[];
      var pokus = 0;
      when(
        () => dio.post<dynamic>(
          any(),
          options: any(named: 'options'),
        ),
      ).thenAnswer((inv) async {
        final o = inv.namedArguments[#options] as Options?;
        klice.add(o?.headers?['Idempotency-Key']);
        pokus++;
        if (pokus == 1) {
          throw DioException(
            requestOptions: RequestOptions(path: '/x'),
            type: DioExceptionType.receiveTimeout,
          );
        }
        return Response<dynamic>(
          requestOptions: RequestOptions(path: '/x'),
          statusCode: 200,
          data: <String, dynamic>{'id': 7, 'quantity': 2},
        );
      });

      final session = (await tester.runAsync(
        () => GetIt.instance<SensorSessionService>().addSensor(
          startedAt: DateTime.now().subtract(const Duration(hours: 1)),
          durationDays: 14,
        ),
      ))!;
      const kotva = Key('kotva');
      // PA-P3a: dialog odečtu je lokalizovaný ⇒ MaterialApp s delegáty (cs).
      await tester.pumpWidget(
        _lokalizovane(const Scaffold(body: SizedBox.shrink(key: kotva))),
      );

      for (var i = 0; i < 2; i++) {
        final hotovo = askSensorSupplyDeduction(
          tester.element(find.byKey(kotva)),
          session,
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Odečíst 1'));
        await tester.pumpAndSettle();
        await hotovo;
        await tester.pumpAndSettle(const Duration(seconds: 5));
      }

      expect(klice, hasLength(2));
      expect(klice.first, klicOdectuSenzoru(session.id));
      expect(klice.last, klice.first, reason: 'stejná výměna = stejný klíč');
    });
  });
}
