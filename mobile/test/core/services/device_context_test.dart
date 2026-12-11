import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/device_context.dart';

/// Kontext zařízení pro diagnostickou telemetrii (2026-08).
///
/// Testuje se ČISTÁ skládací funkce [DeviceContext.compose] — ta, přes kterou
/// payload POVINNĚ prochází. Nepotřebuje pluginy ani binding, takže tenhle
/// soubor běží jako obyčejný unit test.
///
/// Zrcadlo serverové sady `backend/tests/test_app_error_telemetry_2026_08.py`
/// (sekce J).
///
///     cd mobile && flutter test test/core/services/device_context_test.dart
void main() {
  group('compose — co se posílá', () {
    test('model + výrobce + verze systému + verze APK', () {
      final ctx = DeviceContext.compose(
        platform: 'android',
        appVersion: '1.2.3+45',
        manufacturer: 'samsung',
        model: 'SM-S911B',
        osVersion: 'Android 15 (SDK 35)',
        osSdk: 35,
      );
      expect(ctx['platform'], equals('android'));
      expect(ctx['app_version'], equals('1.2.3+45'));
      expect(ctx['device_manufacturer'], equals('samsung'));
      expect(ctx['device_model'], equals('samsung SM-S911B'));
      expect(ctx['os_version'], equals('Android 15 (SDK 35)'));
      expect(ctx['os_sdk'], equals(35));
    });

    test('výrobce se v modelu neopakuje dvakrát', () {
      final ctx = DeviceContext.compose(
        platform: 'android',
        manufacturer: 'Xiaomi',
        model: 'Xiaomi 13',
      );
      expect(ctx['device_model'], equals('Xiaomi 13'));
      expect(ctx['device_manufacturer'], equals('xiaomi'));
    });

    test('klíč chybí, když hodnota není (nullable sloupce zůstanou prázdné)',
        () {
      final ctx = DeviceContext.compose(platform: 'android');
      expect(ctx.containsKey('device_model'), isFalse);
      expect(ctx.containsKey('os_sdk'), isFalse);
      expect(ctx['platform'], equals('android'));
    });

    test('nesmyslný SDK level se zahodí', () {
      expect(
        DeviceContext.compose(platform: 'android', osSdk: 0)
            .containsKey('os_sdk'),
        isFalse,
      );
      expect(
        DeviceContext.compose(platform: 'android', osSdk: 100000)
            .containsKey('os_sdk'),
        isFalse,
      );
    });
  });

  group('compose — ⛔ žádný identifikátor', () {
    test('payload má PEVNÝ seznam klíčů (nejde do něj nic přimotat)', () {
      final ctx = DeviceContext.compose(
        platform: 'android',
        appVersion: '1.2.3+45',
        manufacturer: 'samsung',
        model: 'SM-S911B',
        osVersion: 'Android 15 (SDK 35)',
        osSdk: 35,
      );
      expect(
        ctx.keys.toSet(),
        equals(<String>{
          'platform',
          'app_version',
          'os_version',
          'os_sdk',
          'device_manufacturer',
          'device_model',
        }),
      );
    });

    test('jméno telefonu od uživatele se do payloadu nedostane', () {
      // `Platform.localHostname` na Androidu vrací přesně tohle — jméno
      // OSOBY. Kdyby ho někdo omylem předal jako model, projde redakcí
      // stejně jako všechno ostatní a hlavně: pro payload existuje jediná
      // cesta, a ta jméno zařízení nikde nečte.
      // K7-28 (Den D, 5. 11. 2026): dřív tu bylo `blob.contains('Jana')` nad
      // payloadem, do kterého se 'Jana' nikdy nepředala ⇒ kontrola nic
      // neověřovala. Teď: (1) payload se VŠEMI vstupy má jen povolené klíče;
      // (2) zdroják služby jméno zařízení vůbec nečte (jediná skutečná cesta úniku).
      final ctx = DeviceContext.compose(
        platform: 'android',
        appVersion: '1.0.0',
        manufacturer: 'Vyrobce',
        model: 'Model X',
        osVersion: '15',
        osSdk: 35,
      );
      expect(
        ctx.keys.toSet().difference(const {
          'platform',
          'app_version',
          'os_version',
          'os_sdk',
          'device_manufacturer',
          'device_model',
        }),
        isEmpty,
      );
      // jen kód, ne komentáře (ty localHostname záměrně zmiňují jako past)
      final kod = File('lib/core/services/device_context.dart')
          .readAsLinesSync()
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n');
      expect(kod.contains('localHostname'), isFalse);
      expect(kod.contains('DEVICE_NAME'), isFalse);
      expect(ctx.containsKey('device_name'), isFalse);
      expect(ctx.containsKey('serial'), isFalse);
      expect(ctx.containsKey('android_id'), isFalse);
    });

    test('sériové číslo v modelu projde redakcí (nezůstane doslovně)', () {
      final ctx = DeviceContext.compose(
        platform: 'android',
        manufacturer: 'google',
        model: 'Pixel 8 serial=ABC123456789',
      );
      expect((ctx['device_model'] as String).contains('ABC123456789'), isFalse);
    });

    test('dlouhé hodnoty se ořežou na strop sloupce', () {
      final ctx = DeviceContext.compose(
        platform: 'android',
        osVersion: 'Android 15 ${'x' * 300}',
      );
      expect(
        (ctx['os_version'] as String).length,
        lessThanOrEqualTo(DeviceContext.maxOsVersion),
      );
    });
  });
}
