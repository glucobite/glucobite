// 🔴🔴 POJISTKA: chyba čtení tokenu ⛔ NESMÍ vyprázdnit celý trezor.
//
// ## Co se opravovalo (AUD-04, nález externího auditu Codex, 11. 9. 2026)
//
// `AuthStorage.getAccessToken()` má `catch (e)` — **jakoukoli** výjimku —
// a běží při **každém odchozím požadavku**. V tom catchi se volal
// `_clearCorrupted()`, a ten dělal `_storage.deleteAll()`.
//
// ⛔ `deleteAll()` ale není „smaž auth klíče". Trezor v téhle appce sdílí
// úplně všechno a ⛔ nemá „moji" a „cizí" přihrádku:
//
//   * `db_sqlcipher_key`        ⇒ 🔴 databáze se příště neotevře a SMAŽE SE
//   * `llu_*`, `dexcom_*`       ⇒ 🔴 CGM odpojeno ⇒ konec alarmů
//   * `alarm_hypo_enabled`, prahy ⇒ 🔴 alarmy zpět na tovární hodnoty
//   * `libre3_sensor_uid`, `ble_pin` ⇒ 🔴 ztráta spárování senzoru
//
// ⇒ Jedna přechodná chyba trezoru = **nevratná ztráta nenasyncovaných dat
// a noc bez alarmů**, bez jediného záznamu o tom, že se to stalo.
//
// ## ⭐⭐ Dvě pravidla, která tenhle test zamyká
//
// 1. *Úklid po chybě smí sáhnout jen na to, co jmenuje — a „vše" není jméno.*
// 2. *Úklid je trest, a trest patří jen k PROKÁZANÉMU provinění.* Nesymetrie
//    je stejná jako u AUD-03: špatně zahozená přechodná chyba = jeden
//    neúspěšný požadavek; špatně zahozený stav = ztracená data.
//
// ⛔ CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ: ⛔ nesahá na skutečný Keystore (to je
// nativní vrstva). Měří **rozhodnutí**, co se smí smazat — právě to bylo
// špatně.
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/secure_storage_recovery.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';
import 'package:mobile/data/remote/auth_storage.dart';

/// Trezor v paměti. `read` na vybraných klíčích umí hodit výjimku,
/// ⭐ a hlavně si pamatuje, jestli někdo zavolal `deleteAll()`.
class _FalesnyTrezor implements FlutterSecureStorage {
  final Map<String, String> data = {};

  /// Když není `null`, `read`/`write` ji vyhodí.
  Object? chybaPriCteni;

  int pocetDeleteAll = 0;
  final List<String> smazaneKlice = [];

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (chybaPriCteni != null) throw chybaPriCteni!;
    return data[key];
  }

  @override
  Future<void> write({
    required String key,
    required String? value,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (chybaPriCteni != null) throw chybaPriCteni!;
    if (value == null) {
      data.remove(key);
    } else {
      data[key] = value;
    }
  }

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    smazaneKlice.add(key);
    data.remove(key);
  }

  @override
  Future<void> deleteAll({
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    pocetDeleteAll++;
    data.clear();
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      super.noSuchMethod(invocation);
}

/// Klíče, které v trezoru bydlí vedle auth tokenů a ⛔ nesmí zmizet.
const _cizi = <String, String>{
  'db_sqlcipher_key':
      'aaaaaaaabbbbbbbbccccccccddddddddeeeeeeeeffffffff0000000011111111',
  'db_encrypted_v1': 'true',
  'llu_email': 'pacient@example.com',
  'llu_password': 'tajne',
  'dexcom_username': 'pacient',
  'dexcom_connected': 'true',
  'alarm_hypo_enabled': 'true',
  'alarm_hypo_threshold': '3.9',
  'libre3_sensor_uid': 'deadbeef',
  'libre3_ble_pin': '123456',
  'pen_configs': '[]',
};

void _naplnTrezor(_FalesnyTrezor t) {
  t.data
    ..addAll(_cizi)
    ..addAll({
      AuthSecureKeys.accessToken: 'token',
      AuthSecureKeys.lastLogin: DateTime.now().toUtc().toIso8601String(),
      AuthSecureKeys.backgroundRefreshToken: 'refresh',
    });
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('🔴 AuthStorage: úklid ⛔ nesmí sáhnout mimo přihlášení', () {
    test('🔴 porucha trezoru ⇒ smažou se JEN auth klíče', () async {
      final trezor = _FalesnyTrezor();
      _naplnTrezor(trezor);
      trezor.chybaPriCteni = PlatformException(code: 'BadPaddingException');

      final vysledek = await AuthStorage(storage: trezor).getAccessToken();

      expect(vysledek, isNull, reason: '⭐ Volající dostane „nejsi přihlášen".');
      expect(
        trezor.pocetDeleteAll,
        0,
        reason: '🔴 `deleteAll()` bere i klíč databáze, přihlášení k CGM '
            'a prahy alarmů. ⛔ NIKDY na téhle cestě.',
      );

      // 🔒 Jádro věci: nic cizího nezmizelo.
      for (final klic in _cizi.keys) {
        expect(
          trezor.data[klic],
          _cizi[klic],
          reason: '🔴 `$klic` ⛔ NEPATŘÍ přihlášení k našemu backendu. '
              'Úklid po chybě čtení tokenu na něj nesmí sáhnout.',
        );
      }

      // ⭐ A auth klíče naopak zmizet MAJÍ — jinak by test prošel i nad
      // kódem, který neuklízí vůbec nic.
      for (final klic in AuthSecureKeys.vsechnyAuthKlice) {
        expect(
          trezor.data.containsKey(klic),
          isFalse,
          reason: '🪤 `$klic` je auth klíč — ten se po prokázané poruše '
              'smazat MÁ. Jinak tenhle test neměří úklid, jen jeho absenci.',
        );
      }
    });

    test('⭐ PŘECHODNÁ chyba (⛔ ne porucha trezoru) ⇒ NEMAŽE SE NIC',
        () async {
      final trezor = _FalesnyTrezor();
      _naplnTrezor(trezor);
      // ⚠️ Chyba, kterou neumíme zařadit. Do 14. 9. vedla na `deleteAll()`.
      trezor.chybaPriCteni = StateError('neco divneho');

      final vysledek = await AuthStorage(storage: trezor).getAccessToken();

      expect(vysledek, isNull);
      expect(trezor.pocetDeleteAll, 0);
      expect(
        trezor.smazaneKlice,
        isEmpty,
        reason: '⭐⭐ Úklid je trest a patří jen k PROKÁZANÉMU provinění. '
            '❔ Neznámá chyba ⇒ ⛔ nesahat. Cena za omyl je nesymetrická: '
            'zbytečný úklid = odhlášení a ztráta dat, zbytečná nečinnost = '
            'jeden neúspěšný požadavek.',
      );
      expect(
        trezor.data[AuthSecureKeys.accessToken],
        'token',
        reason: '🔴 Token musí přežít — jinak se člověk odhlásí kvůli '
            'chybě, kterou jsme ani neumět zařadit.',
      );
    });

    test('⭐ porucha trezoru se ZAPÍŠE trvale (banner + notifikace)', () async {
      final trezor = _FalesnyTrezor()
        ..chybaPriCteni = PlatformException(code: 'BadPaddingException');
      await AuthStorage(storage: trezor).getAccessToken();

      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(PrefKeys.secureStorageResetAt),
        isNotNull,
        reason: '⭐ Chybějící údaj ⛔ nikdy nesmí vypadat jako v pořádku. '
            'Bez příznaku by tiché odhlášení od CGM nikdo nevysvětlil.',
      );
    });

    test('🪤 seznam auth klíčů ⛔ nesmí obsahovat nic cizího', () {
      // 🪤 Kdyby někdo do `vsechnyAuthKlice` přidal `db_sqlcipher_key`,
      // oprava by se tiše vrátila do výchozího stavu a testy výš by
      // pořád procházely (mazaly by přesně to, co samy jmenují).
      for (final klic in AuthSecureKeys.vsechnyAuthKlice) {
        expect(
          _cizi.containsKey(klic),
          isFalse,
          reason: '🔴 `$klic` je klíč, který ⛔ NEPATŘÍ přihlášení '
              'k našemu backendu. Do úklidového seznamu nesmí.',
        );
      }
      expect(AuthSecureKeys.vsechnyAuthKlice, hasLength(3));
    });
  });

  group('🔴 SecureStorageRecovery: start appky ⛔ nevyprázdní trezor', () {
    test('✅ zdravý trezor ⇒ ⛔ žádný úklid', () async {
      final trezor = _FalesnyTrezor();
      _naplnTrezor(trezor);

      expect(
        await SecureStorageRecovery(storage: trezor).zkontrolujAObnov(),
        isTrue,
      );
      expect(trezor.smazaneKlice, isEmpty);
      expect(trezor.pocetDeleteAll, 0);
    });

    test('🔴 korupce ⇒ jmenovitý úklid, klíč DB a CGM ZŮSTÁVAJÍ', () async {
      final trezor = _ZhojitelnyTrezor();
      _naplnTrezor(trezor);
      trezor.chybaPriCteni = PlatformException(code: 'BadPaddingException');

      final ok = await SecureStorageRecovery(storage: trezor).zkontrolujAObnov();

      expect(ok, isTrue, reason: '⭐ Po jmenovitém úklidu se dá zase psát.');
      expect(
        trezor.pocetDeleteAll,
        0,
        reason: '🔴 Nouzová větev se ⛔ NESMÍ spustit, když jmenovitý '
            'úklid stačil.',
      );
      expect(
        trezor.data['db_sqlcipher_key'],
        isNotNull,
        reason: '⭐⭐ Dokud klíč existuje, existuje naděje, že se databáze '
            'ještě otevře. Smazat ho by nadějí připravilo o jistotu.',
      );
      expect(trezor.data['llu_password'], isNotNull);
      expect(trezor.data['alarm_hypo_threshold'], isNotNull);
    });

    test('⚠️ nezhojitelný trezor ⇒ nouzové deleteAll AŽ nakonec', () async {
      // ⚠️ Tahle větev existuje, protože ❔ NEVÍME, jestli jmenovité mazání
      // uzdraví rozbitý Keystore. Kdyby ne a my ji zahodili, appka by se
      // po korupci ⛔ nerozjela vůbec — a to je horší než ztráta nastavení.
      final trezor = _FalesnyTrezor();
      _naplnTrezor(trezor);
      trezor.chybaPriCteni = PlatformException(code: 'BadPaddingException');

      await SecureStorageRecovery(storage: trezor).zkontrolujAObnov();

      expect(
        trezor.pocetDeleteAll,
        1,
        reason: '⭐ Až když jmenovitý úklid prokazatelně nepomohl.',
      );
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(PrefKeys.secureStorageResetAt),
        isNotNull,
        reason: '🔒 Trvalý záznam se píše DŘÍV, než se na cokoli sáhne — '
            'kdyby nás systém zabil uprostřed, musí zůstat stopa, '
            '⛔ ne uklizený trezor bez vysvětlení.',
      );
    });
  });
}

/// Trezor, který se po jmenovitém smazání auth klíčů „uzdraví".
class _ZhojitelnyTrezor extends _FalesnyTrezor {
  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    chybaPriCteni = null; // ⭐ smazání rozbité položky trezor spraví
    return super.delete(key: key);
  }
}
