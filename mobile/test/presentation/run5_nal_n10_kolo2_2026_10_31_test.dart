/// ════════════════════════════════════════════════════════════════════════
/// RUN5-NAL N10 kolo 2 (31. 10. 2026, majitel „iteruj a oprav vsecko“).
///
/// A. 🔴 DK11 — úprava léčby hypo v Deníku: „2,5“ se dřív četlo
///    `double.tryParse` ⇒ `null` a uložilo se POTICHU bez množství. Teď
///    čárka i tečka ⇒ 2.5; nesmysl ⇒ chyba u pole a zablokované „Uložit“.
/// B. Předvyplněné pole úpravy léčby hypo s čárkou (cs), hodnota stejná.
/// C. Opožděná připomínka pizza efektu: „druhá část 2,5 U“ (cs), en tečka.
///
/// Dnes spadne (HEAD 87bf6015): `chybaMnozstviLecbyHypo` /
/// `mnozstviLecbyHypoZTextu` ani parametr `jazyk` neexistují (test se
/// nepřeloží); v appce by „2,5“ uložilo `amount = null`. Po opravě projde.
///
/// ⛔ Výpočet dávky, IOB, plánování připomínek ani alarmy se netestují —
/// nic se na nich neměnilo.
///
///     .\scripts\gb.ps1 mobil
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

import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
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
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';

import '../helpers/mock_sync_service.dart';
import '../helpers/mock_user_settings_service.dart';

class _MockApiClient extends Mock implements ApiClient {}

void main() {
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  group('A. DK11 — množství léčby hypo (čisté funkce)', () {
    test('carka_i_tecka_stejne_cislo_2026_10_31', () {
      expect(chybaMnozstviLecbyHypo('2,5'), isNull);
      expect(mnozstviLecbyHypoZTextu('2,5'), 2.5);
      expect(chybaMnozstviLecbyHypo('2.5'), isNull);
      expect(mnozstviLecbyHypoZTextu('2.5'), 2.5);
    });

    test('prazdne_pole_je_neuvedeno_jako_drive_2026_10_31', () {
      expect(chybaMnozstviLecbyHypo(''), isNull);
      expect(mnozstviLecbyHypoZTextu(''), isNull);
      expect(mnozstviLecbyHypoZTextu('   '), isNull);
      // `0` prošlo i dřív (tryParse) ⇒ beze změny.
      expect(chybaMnozstviLecbyHypo('0'), isNull);
      expect(mnozstviLecbyHypoZTextu('0'), 0.0);
    });

    test('nesmysl_neni_tiche_null_ale_chyba_pole_2026_10_31', () {
      for (final t in ['abc', '2,5,1', '1,2.3', '-1', '2,']) {
        expect(chybaMnozstviLecbyHypo(t), isNotNull, reason: t);
      }
    });
  });

  group('A+B. Deník — úprava léčby hypo nad databází', () {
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
      gi.registerSingleton<SyncService>(createMockSyncService());
      final api = _MockApiClient();
      when(() => api.dio).thenReturn(Dio());
      gi.registerSingleton<ApiClient>(api);
      gi.registerSingleton<UserSettingsService>(
        createMockUserSettingsService(),
      );
      final ted = DateTime.now();
      await RescueEventDao(db).insertRescue(
        RescueEventsTableCompanion.insert(
          userId: 1,
          timestamp: ted.subtract(const Duration(minutes: 20)),
          unitType: const Value('kostky'),
          amount: const Value(2.0),
          syncStatus: const Value('synced'),
          createdAtLocal: ted,
          updatedAtLocal: ted,
        ),
      );
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> pumpni(WidgetTester tester) async {
      for (var i = 0; i < 10; i++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 10)),
        );
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    Future<void> otevriUpravu(WidgetTester tester) async {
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
      // Dlaždice „2,0 kostky cukru" (N10) ⇒ klepnutí = úprava.
      await tester.tap(find.text('2,0 kostky cukru'));
      await pumpni(tester);
    }

    Future<RescueEventRow> radek(WidgetTester tester) async =>
        (await tester.runAsync(() => db.select(db.rescueEventsTable).get()))!
            .single;

    testWidgets('predvyplneno_s_carkou_2_5_ulozi_2_5_2026_10_31',
        (tester) async {
      await otevriUpravu(tester);
      final pole = find.byKey(const Key('lecba_hypo_uprava_mnozstvi'));
      expect(pole, findsOneWidget);
      // B: předvyplnění s čárkou (hodnota stejná).
      expect(
        find.descendant(of: pole, matching: find.text('2,0')),
        findsOneWidget,
      );

      await tester.enterText(pole, '2,5');
      await tester.pump();
      await tester.tap(find.byKey(const Key('lecba_hypo_uprava_ulozit')));
      await pumpni(tester);

      // Dnes: double.tryParse('2,5') = null ⇒ uloženo bez množství.
      expect((await radek(tester)).amount, 2.5);
    });

    testWidgets('nesmysl_zablokuje_ulozit_a_nic_nezmizi_2026_10_31',
        (tester) async {
      await otevriUpravu(tester);
      final pole = find.byKey(const Key('lecba_hypo_uprava_mnozstvi'));
      await tester.enterText(pole, 'abc');
      await tester.pump();

      final ulozit = tester.widget<ButtonStyleButton>(
        find.byKey(const Key('lecba_hypo_uprava_ulozit')),
      );
      expect(ulozit.onPressed, isNull, reason: 'nečitelné číslo ⛔ uložit');
      expect(find.text('Zadejte kladné číslo, např. 0,5'), findsOneWidget);
      // Původní množství zůstává.
      expect((await radek(tester)).amount, 2.0);
    });
  });

  group('C. Opožděná připomínka pizza efektu', () {
    final fireAt = DateTime(2026, 10, 31, 15, 30);

    test('cs_carka_en_tecka_2026_10_31', () {
      final cs = PizzaEffectReminderService.lateNotificationBody(
        dose: 2.5,
        fireAt: fireAt,
      );
      expect(cs, contains('druhá část 2,5 U'));
      final en = PizzaEffectReminderService.lateNotificationBody(
        dose: 2.5,
        fireAt: fireAt,
        jazyk: 'en',
      );
      expect(en, contains('druhá část 2.5 U'));
    });
  });
}
