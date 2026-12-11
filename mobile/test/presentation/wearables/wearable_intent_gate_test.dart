// Záměr u wearables (M-04/M-05/M-07) — co brána SMÍ a co ⛔ NESMÍ udělat.
//
// 🔴 NEJDŮLEŽITĚJŠÍ: bez cache (čerstvá instalace, offline, rozbitý JSON)
// se všechno chová PŘESNĚ jako dnes. Nikdo nesmí přijít o kartu jen proto,
// že se nestihl načíst záměr.
//
//   cd mobile && flutter test test/presentation/wearables/wearable_intent_gate_test.dart
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/data/models/wearable_daily.dart';
import 'package:mobile/data/remote/data_sources_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/wearable_daily_section.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final cache = WearableIntentCache.instance;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    cache.debugSet(null);
  });

  group('parseIntents — tolerantní parser (kontrakt B1)', () {
    test('a) celé tělo odpovědi serveru', () {
      final parsed = WearableIntentCache.parseIntents(<String, dynamic>{
        'sources': <dynamic>[
          <String, dynamic>{'key': 'garmin', 'intent': 'use', 'state': 'ok'},
          <String, dynamic>{'key': 'oura', 'intent': null},
          <String, dynamic>{'key': 'health_connect', 'intent': 'dont_use'},
        ],
      });
      expect(parsed, <String, String?>{
        'garmin': 'use',
        'oura': null,
        'health_connect': 'dont_use',
      });
    });

    test('b) holý seznam', () {
      final parsed = WearableIntentCache.parseIntents(<dynamic>[
        <String, dynamic>{'key': 'garmin', 'intent': 'pause'},
      ]);
      expect(parsed, <String, String?>{'garmin': 'pause'});
    });

    test('c) mapa klíč → intent', () {
      final parsed = WearableIntentCache.parseIntents(<String, dynamic>{
        'garmin': 'use',
        'oura': null,
      });
      expect(parsed, <String, String?>{'garmin': 'use', 'oura': null});
    });

    test('⛔ nesmyslný TVAR = null (= cache není), ne výjimka', () {
      expect(WearableIntentCache.parseIntents('garbage'), isNull);
      expect(WearableIntentCache.parseIntents(42), isNull);
      expect(WearableIntentCache.parseIntents(null), isNull);
    });

    test('neznámá HODNOTA u jednoho klíče = null u něj, zbytek se čte dál',
        () {
      // Sjednoceno 2026-09: jeden podivný záznam nezahodí celou cache
      // (tolerance) a neznámá hodnota nikdy nemůže schovat kartu (bezpečí).
      expect(
        WearableIntentCache.parseIntents(<String, dynamic>{
          'garmin': 1,
          'oura': 'snooze', // hodnota z novější verze serveru
          'health_connect': 'dont_use',
        }),
        <String, String?>{
          'garmin': null,
          'oura': null,
          'health_connect': 'dont_use',
        },
      );
      expect(
        WearableIntentCache.parseIntents(<dynamic>[
          <String, dynamic>{'key': 'garmin', 'intent': 'snooze'},
          <String, dynamic>{'key': 'oura', 'intent': 'pause'},
        ]),
        <String, String?>{'garmin': null, 'oura': 'pause'},
      );
    });

    test('readCachedIntents (druhý čtenář) dává STEJNÝ výsledek', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.dataSourceIntentsCache: jsonEncode(<String, dynamic>{
          'garmin': 1,
          'oura': 'snooze',
          'health_connect': 'dont_use',
        }),
      });
      final prefs = await SharedPreferences.getInstance();
      // Neznámé hodnoty v mapě bez `null` prostě nejsou = „nevyjádřil se".
      expect(
        DataSourcesApiClient.readCachedIntents(prefs),
        <String, String>{'health_connect': 'dont_use'},
      );
    });
  });

  group('🔴 W-5: clear() při odhlášení / přepnutí účtu', () {
    test('vymaže paměť i klíč v prefs → fail-open pro další účet', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        kDataSourcesCachePrefKey:
            jsonEncode(<String, String>{'garmin': 'dont_use'}),
      });
      await cache.reload(force: true);
      expect(cache.isDontUse('garmin'), isTrue);

      await cache.clear();

      expect(cache.hasCache, isFalse);
      expect(cache.isDontUse('garmin'), isFalse); // účet B kartu NEZTRATÍ
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(kDataSourcesCachePrefKey), isNull);

      // Ani po dalším čtení z prefs se stará volba nevrátí.
      await cache.reload(force: true);
      expect(cache.hasCache, isFalse);
    });

    test('clear() nehází, ani když je cache prázdná', () async {
      await cache.clear();
      expect(cache.hasCache, isFalse);
    });
  });

  group('🔴 fail-open bez cache', () {
    test('bez cache je záměr null a pozvánka se ukazuje', () {
      expect(cache.hasCache, isFalse);
      expect(cache.intentFor('garmin'), isNull);
      expect(cache.isDontUse('garmin'), isFalse);
      expect(cache.isPaused('garmin'), isFalse);
      expect(cache.wantsAnyWearable, isTrue);
    });

    test('rozbitý JSON v prefs = jako bez cache', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        kDataSourcesCachePrefKey: '{not json',
      });
      await cache.reload(force: true);
      expect(cache.hasCache, isFalse);
      expect(cache.intentFor('garmin'), isNull);
    });
  });

  group('čtení z prefs', () {
    test('načte odpověď serveru a odpoví na dont_use / pause', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        kDataSourcesCachePrefKey: jsonEncode(<String, dynamic>{
          'sources': <dynamic>[
            <String, dynamic>{'key': 'garmin', 'intent': 'dont_use'},
            <String, dynamic>{'key': 'oura', 'intent': 'pause'},
            <String, dynamic>{'key': 'health_connect', 'intent': 'use'},
          ],
        }),
      });
      await cache.reload(force: true);
      expect(cache.hasCache, isTrue);
      expect(cache.isDontUse('garmin'), isTrue);
      expect(cache.isPaused('oura'), isTrue);
      expect(cache.intentFor('health_connect'), WearableIntent.use);
      expect(cache.wantsAnyWearable, isTrue);
    });

    test('všechny tři dont_use → pozvánka „Připojte…" nemá smysl', () {
      cache.debugSet(<String, String?>{
        'garmin': 'dont_use',
        'oura': 'dont_use',
        'health_connect': 'dont_use',
      });
      expect(cache.wantsAnyWearable, isFalse);
    });

    test('applyResponse zapíše do prefs a hned promítne', () async {
      var notified = 0;
      void listener() => notified++;
      cache.addListener(listener);
      addTearDown(() => cache.removeListener(listener));

      await cache.applyResponse(<String, dynamic>{
        'sources': <dynamic>[
          <String, dynamic>{'key': 'garmin', 'intent': 'use'},
        ],
      });
      expect(cache.intentFor('garmin'), WearableIntent.use);
      expect(notified, 1);
      final prefs = await SharedPreferences.getInstance();
      // ⭐ Interop: zapsáno ve tvaru `DataSourcesApiClient` (`{key: intent}`),
      // takže to přečte i jeho `readCachedIntents` (background čtenář).
      expect(
        DataSourcesApiClient.readCachedIntents(prefs),
        <String, String>{'garmin': 'use'},
      );
    });

    test('cache zapsaná klientem B1 (`{key: intent}`) se přečte', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.dataSourceIntentsCache:
            jsonEncode(<String, String>{'garmin': 'dont_use'}),
      });
      await cache.reload(force: true);
      expect(cache.isDontUse('garmin'), isTrue);
      expect(cache.intentFor('oura'), isNull); // nevyjádřil se → jako dnes
    });
  });

  group('WearableIntentGate', () {
    testWidgets('bez cache dostane builder null (kresli jako dnes)',
        (tester) async {
      String? seen = 'unset';
      await tester.pumpWidget(
        MaterialApp(
          home: WearableIntentGate(
            sourceKey: 'garmin',
            builder: (_, intent) {
              seen = intent;
              return const Text('card');
            },
          ),
        ),
      );
      await tester.pump();
      expect(seen, isNull);
      expect(find.text('card'), findsOneWidget);
    });

    testWidgets('změna záměru překreslí bránu', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: WearableIntentGate(
            sourceKey: 'garmin',
            builder: (_, intent) => intent == WearableIntent.dontUse
                ? const SizedBox.shrink()
                : const Text('card'),
          ),
        ),
      );
      await tester.pump();
      expect(find.text('card'), findsOneWidget);

      cache.debugSet(<String, String?>{'garmin': 'dont_use'});
      await tester.pump();
      expect(find.text('card'), findsNothing);
    });
  });

  group('WearableDailyList — pozvánka podle záměru (M-07)', () {
    testWidgets('bez pozvánky zůstane titulek i patička „Neměřeno"',
        (tester) async {
      final response = WearableDailyResponse.fromJson(<String, dynamic>{
        'days': <dynamic>[],
        'sources': <String, dynamic>{},
        'aggregation': <String, dynamic>{},
        'missing': <String>['hrv'],
      });
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: SingleChildScrollView(
              child: WearableDailyList(
                response: response,
                showConnectInvite: false,
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(find.textContaining('Zatím žádná data'), findsOneWidget);
      expect(find.textContaining('Připojte hodinky'), findsNothing);
      // ⛔ Patička „Neměřeno" se záměrem NEŘÍDÍ — zůstává.
      expect(find.text('Neměřeno'), findsOneWidget);
    });

    testWidgets('default = pozvánka jako dnes', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: SingleChildScrollView(
              child: WearableDailyList(response: WearableDailyResponse.empty),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(find.textContaining('Připojte hodinky'), findsOneWidget);
    });
  });
}
