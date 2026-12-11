// Obrazovka „Zdroje dat – priorita".
//
// ⛔ NEJDŮLEŽITĚJŠÍ SKUPINA je „nenabízej nemožné". Spánkové HRV umí JEN Oura
// (Connect IQ ji nevystavuje — ověřeno, nezkoušet znovu). Kdyby se v nabídce
// znovu objevil Garmin, uživatel by si zvolil zdroj, který tu hodnotu nikdy
// nepošle, a pak by marně hledal chybu. Přesně to dělala verze do 8/2026.
//
// Druhá věc, která se tu hlídá: volba se ukládá pod KLÍČI, kterým rozumí
// server (`PREF_KEY_MAP` ve `wearable_source_priority.py`). Překlep v klíči
// znamená tiše ignorovanou volbu.
//
//   cd mobile && flutter test test/presentation/wearables/wearable_source_priority_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/models/wearable_metric_catalog.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/data_source_priority_section.dart';

class MockProfileRepository extends Mock implements ProfileRepository {}

WearableSourceFamily _family(String prefKey) =>
    kWearableSourceFamilies.firstWhere((f) => f.prefKey == prefKey);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(() {
    registerFallbackValue(<String, dynamic>{});
  });

  group('registr rodin zrcadlí server', () {
    test('klíče rodin se shodují s PREF_KEY_MAP na serveru', () {
      // ⚠️ Zdroj pravdy: backend/services/wearable_source_priority.py.
      expect(
        kWearableSourceFamilies.map((f) => f.prefKey).toSet(),
        <String>{'sleep', 'hrv', 'hr', 'steps', 'stress', 'bb', 'spo2',
            'respiration',},
      );
    });

    test('⛔ jednozdrojové rodiny nenabízejí volbu a MAJÍ důvod', () {
      for (final prefKey in <String>['hrv', 'stress', 'bb', 'respiration']) {
        final family = _family(prefKey);
        expect(family.choosable, isFalse, reason: prefKey);
        expect(family.defaultOrder, hasLength(1), reason: prefKey);
        expect(family.reason, isNotEmpty, reason: prefKey);
      }
    });

    test('⛔ HRV zná JEN Ouru — Garmin se do nabídky nesmí vrátit', () {
      final hrv = _family('hrv');
      expect(hrv.defaultOrder, <String>[WearableSourceIds.oura]);
      expect(hrv.defaultOrder, isNot(contains(WearableSourceIds.garmin)));
      expect(hrv.reason, contains('Connect IQ'));
    });

    test('vícezdrojové rodiny mají výchozí pořadí podle serverového registru',
        () {
      expect(_family('sleep').defaultOrder, <String>[
        WearableSourceIds.oura,
        WearableSourceIds.garmin,
        WearableSourceIds.healthConnect,
      ]);
      expect(_family('hr').defaultOrder, <String>[
        WearableSourceIds.oura,
        WearableSourceIds.garmin,
        WearableSourceIds.healthConnect,
      ]);
      expect(_family('steps').defaultOrder, <String>[
        WearableSourceIds.garmin,
        WearableSourceIds.healthConnect,
      ]);
      expect(_family('spo2').defaultOrder, <String>[
        WearableSourceIds.oura,
        WearableSourceIds.garmin,
        WearableSourceIds.healthConnect,
      ]);
    });

    test('rodina „Pohyb" zrcadlí volbu i do klíče kalorií', () {
      // `health_connect_service` čte kalorie pod vlastním klíčem — bez
      // zrcadlení by se kroky přepnuly a kalorie zůstaly na starém zdroji.
      expect(_family('steps').mirrorPrefKeys,
          contains('health_data_source_calories'),);
    });

    test('lokální klíč = prefix + serverový klíč', () {
      expect(dataSourcePrefKeyFor(_family('hr')), 'health_data_source_hr');
      expect(dataSourcePrefKeyFor(_family('bb')), 'health_data_source_bb');
    });
  });

  group('obrazovka', () {
    late MockProfileRepository repo;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      repo = MockProfileRepository();
      when(() => repo.getProfile())
          .thenAnswer((_) async => <String, dynamic>{});
      when(() => repo.updateProfile(any()))
          .thenAnswer((_) async => <String, dynamic>{});
      GetIt.instance.registerSingleton<ProfileRepository>(repo);
    });

    tearDown(() => GetIt.instance.reset());

    Future<void> pump(WidgetTester tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: SingleChildScrollView(
              child: DataSourcePrioritySection(),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    testWidgets('⛔ u metriky s jediným možným zdrojem se volba NENABÍZÍ',
        (tester) async {
      await pump(tester);

      // Čtyři jednozdrojové rodiny → čtyři vysvětlení místo přepínačů.
      expect(find.textContaining('Jediný možný zdroj:'), findsNWidgets(4));
      // Čtyři vícezdrojové rodiny → čtyři „Automaticky".
      expect(find.text('Automaticky (výchozí)'), findsNWidgets(4));
      // A dohromady 3 + 3 + 2 + 3 konkrétních zdrojů k výběru.
      expect(find.textContaining('Přednostně '), findsNWidgets(11));
      // Důvod u HRV je vidět, ať uživatel nehledá chybu.
      expect(find.textContaining('Connect IQ'), findsOneWidget);
    });

    testWidgets('⭐ je vidět, že volba zdroj jen upřednostní, ale nevypne',
        (tester) async {
      await pump(tester);
      expect(find.textContaining('nevypne'), findsOneWidget);
      expect(find.textContaining('další'), findsWidgets);
    });

    testWidgets('výchozí stav je „Automaticky" a je u něj napsané pořadí',
        (tester) async {
      await pump(tester);
      expect(
        find.textContaining('Pořadí: Oura → Garmin → Health Connect'),
        findsNWidgets(3), // spánek, klidový tep, SpO₂
      );
      expect(
        find.textContaining('Pořadí: Garmin → Health Connect'),
        findsOneWidget, // pohyb
      );
    });

    testWidgets('volba se uloží lokálně i na server pod serverovým klíčem',
        (tester) async {
      await pump(tester);

      // První „Přednostně Garmin" patří rodině Spánek (je první v pořadí).
      await tester.tap(find.textContaining('Přednostně Garmin').first);
      await tester.pumpAndSettle();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('health_data_source_sleep'), 'garmin_ciq');

      final captured = verify(() => repo.updateProfile(captureAny()))
          .captured
          .last as Map<String, dynamic>;
      final payload =
          captured['data_source_preferences']! as Map<String, dynamic>;
      expect(payload['sleep'], 'garmin_ciq');
      // ⛔ Posílá se JEN tahle rodina — server dělá mělký merge, takže se
      // nesmí přepsat podklíč „cgm" ani volby ostatních rodin.
      expect(payload.keys, isNot(contains('cgm')));
      expect(payload.keys, isNot(contains('hr')));
    });

    testWidgets('volba uložená na serveru se při otevření předvyplní',
        (tester) async {
      when(() => repo.getProfile()).thenAnswer(
        (_) async => <String, dynamic>{
          'data_source_preferences': <String, dynamic>{
            'hr': 'garmin_ciq',
            // Nesmyslná hodnota u SpO₂ nesmí nic rozbít → zůstane automaticky.
            'spo2': 'nesmysl',
          },
        },
      );
      await pump(tester);

      // Tři „Automaticky" zůstanou vybrané (spánek, pohyb, SpO₂), klidový tep
      // má vybraný Garmin — dohromady pořád 4 karty s volbou.
      expect(find.text('Automaticky (výchozí)'), findsNWidgets(4));
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('health_data_source_hr'), 'garmin_ciq');
    });

    testWidgets('nedostupný server obrazovku neshodí', (tester) async {
      when(() => repo.getProfile()).thenThrow(Exception('offline'));
      await pump(tester);
      expect(find.text('Automaticky (výchozí)'), findsNWidgets(4));
    });
  });
}
