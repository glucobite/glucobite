// W-2 (2026-09-09): background isolát umlčí wearable notifikace („data
// nepřicházejí" à 6 h, „data chybí" à 24 h) u zdroje, který uživatel označil
// „Nepoužívám" / „Pozastavit".
//
// 🔴 NEJDŮLEŽITĚJŠÍ: FAIL-OPEN. Bez cache (čerstvá instalace, nikdy nestaženo,
// rozbitý JSON, cizí typ v prefs) se NIC neumlčí — chová se PŘESNĚ jako dosud.
// Mlčící hlídač je horší než hlučný. Tyhle testy hlídají hlavně TO.
//
//   cd mobile && flutter test test/core/services/background_wearable_intent_mute_test.dart
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<SharedPreferences> prefsWith(Map<String, Object> values) async {
    SharedPreferences.setMockInitialValues(values);
    return SharedPreferences.getInstance();
  }

  group('isWearableSourceMuted — čistá funkce, pozitivní detekce', () {
    test('umlčí JEN výslovné dont_use / pause', () {
      const intents = <String, String>{
        'garmin': 'dont_use',
        'oura': 'pause',
        'health_connect': 'use',
      };
      expect(BackgroundCgmService.isWearableSourceMuted(intents, 'garmin'),
          isTrue,);
      expect(BackgroundCgmService.isWearableSourceMuted(intents, 'oura'),
          isTrue,);
      expect(
        BackgroundCgmService.isWearableSourceMuted(intents, 'health_connect'),
        isFalse,
      );
    });

    test('chybějící klíč / prázdná mapa / neznámá hodnota ⇒ NEumlčet', () {
      expect(
        BackgroundCgmService.isWearableSourceMuted(const {}, 'garmin'),
        isFalse,
      );
      expect(
        BackgroundCgmService.isWearableSourceMuted(
            const {'oura': 'dont_use'}, 'garmin',),
        isFalse,
      );
      // Neznámá/zkomolená hodnota (např. budoucí intent) ⇒ radši hlásit.
      expect(
        BackgroundCgmService.isWearableSourceMuted(
            const {'garmin': 'DONT_USE'}, 'garmin',),
        isFalse,
      );
      expect(
        BackgroundCgmService.isWearableSourceMuted(
            const {'garmin': 'paused'}, 'garmin',),
        isFalse,
      );
    });
  });

  group('readWearableIntentsFailOpen — čtení cache z prefs', () {
    test('platná cache (přesně to, co zapisuje DataSourcesApiClient)', () async {
      final prefs = await prefsWith(<String, Object>{
        PrefKeys.dataSourceIntentsCache: jsonEncode(<String, String>{
          'garmin': 'use',
          'oura': 'dont_use',
          'health_connect': 'pause',
        }),
      });
      final intents = BackgroundCgmService.readWearableIntentsFailOpen(prefs);
      expect(intents, <String, String>{
        'garmin': 'use',
        'oura': 'dont_use',
        'health_connect': 'pause',
      });
      expect(BackgroundCgmService.isWearableSourceMuted(intents, 'oura'),
          isTrue,);
      expect(BackgroundCgmService.isWearableSourceMuted(intents, 'garmin'),
          isFalse,);
    });

    test('🔴 bez cache (čerstvá instalace) ⇒ prázdná mapa ⇒ nic se neumlčí',
        () async {
      final prefs = await prefsWith(<String, Object>{});
      final intents = BackgroundCgmService.readWearableIntentsFailOpen(prefs);
      expect(intents, isEmpty);
      expect(BackgroundCgmService.isWearableSourceMuted(intents, 'garmin'),
          isFalse,);
    });

    test('🔴 prázdný řetězec ⇒ fail-open', () async {
      final prefs = await prefsWith(<String, Object>{
        PrefKeys.dataSourceIntentsCache: '',
      });
      expect(BackgroundCgmService.readWearableIntentsFailOpen(prefs), isEmpty);
    });

    test('🔴 rozbitý JSON ⇒ fail-open, nehází', () async {
      final prefs = await prefsWith(<String, Object>{
        PrefKeys.dataSourceIntentsCache: '{"garmin":"dont_use"',
      });
      expect(
        () => BackgroundCgmService.readWearableIntentsFailOpen(prefs),
        returnsNormally,
      );
      expect(BackgroundCgmService.readWearableIntentsFailOpen(prefs), isEmpty);
    });

    test('🔴 JSON správný, ale ne mapa (seznam) ⇒ fail-open', () async {
      final prefs = await prefsWith(<String, Object>{
        PrefKeys.dataSourceIntentsCache: '["garmin","dont_use"]',
      });
      expect(BackgroundCgmService.readWearableIntentsFailOpen(prefs), isEmpty);
    });

    test('🔴 cizí typ pod klíčem (int místo String) ⇒ nehází, fail-open',
        () async {
      // `prefs.getString` na int hodí TypeError — obal to musí spolknout,
      // z cyklu služby NESMÍ nic uniknout.
      final prefs = await prefsWith(<String, Object>{
        PrefKeys.dataSourceIntentsCache: 42,
      });
      expect(
        () => BackgroundCgmService.readWearableIntentsFailOpen(prefs),
        returnsNormally,
      );
      expect(BackgroundCgmService.readWearableIntentsFailOpen(prefs), isEmpty);
    });

    test('nestringové hodnoty v mapě se tiše vynechají (jako readCachedIntents)',
        () async {
      final prefs = await prefsWith(<String, Object>{
        PrefKeys.dataSourceIntentsCache:
            '{"garmin":"dont_use","oura":null,"health_connect":7}',
      });
      final intents = BackgroundCgmService.readWearableIntentsFailOpen(prefs);
      expect(intents, <String, String>{'garmin': 'dont_use'});
      expect(BackgroundCgmService.isWearableSourceMuted(intents, 'oura'),
          isFalse,);
    });
  });
}
