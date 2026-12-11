// 🔴🔴 V1-F (audit 25. 9. 2026): šifrovací klíč DB se ⛔ NIKDY nepřepíše
// a trezor se ⛔ nesmaže kvůli nejistotě.
//
// ## M15 — `DbEncryptionService.getOrCreateKeyHex()`
//
// Do 25. 9. stačila JEDNA výjimka při čtení `db_sqlcipher_key` (Keystore po
// probuzení / aktualizaci OS) a kód vyrobil nový klíč a zapsal ho **do téhož
// slotu**. Starý klíč, který v trezoru nejspíš pořád ležel, tím zmizel
// navždy — odložená databáze v karanténě pak neměla klíč, kterým by se dala
// kdy otevřít.
//
// ⭐⭐ DK11: *Šifrovací klíče se nikdy nerotují, alarm nikdy za zámkem
// (appka vždy nastartuje).* ⛔ Fail-closed (balík 05) se nepřebírá.
//
// ## M62 — `SecureStorageRecovery._daSeZasePsat()`
//
// Zápis, zpětné čtení i úklid zkušebního klíče ležely v jednom `try`.
// Selhal-li jen úklid (`delete`), trezor se prohlásil za nefunkční
// a spustilo se nouzové `deleteAll()` — nad trezorem, do kterého se
// prokazatelně dalo psát i číst.
//
// ⭐⭐ *Nemazat smí být výsledek nejistoty, smazat nikdy.*
//
// ⛔ CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ: nesahá na skutečný Keystore ani na
// SQLCipher (nativní vrstvy). Měří **rozhodnutí**: co se čte, kam se píše
// a co se maže.
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/db_encryption_service.dart';
import 'package:mobile/core/services/secure_storage_recovery.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';

const _stary =
    'aaaaaaaabbbbbbbbccccccccddddddddeeeeeeeeffffffff0000000011111111';
const _novejsi =
    '1111111122222222333333334444444455555555666666667777777788888888';

const _slot1 = 'db_sqlcipher_key';
const _slot2 = 'db_sqlcipher_key_v2';
const _slot3 = 'db_sqlcipher_key_v3';

/// Trezor v paměti, který umí hodit výjimku přesně tam, kde ji chceme.
class _Trezor implements FlutterSecureStorage {
  final Map<String, String> data = {};

  /// Klíč → kolikrát ještě `read` hodí (pak čte normálně).
  final Map<String, int> zbyvaChybCteni = {};

  /// Klíče, jejichž `read` hází VŽDY.
  final Set<String> vzdyHodiCteni = {};

  bool zapisHazi = false;
  bool mazaniHazi = false;

  final List<String> zapsaneKlice = [];
  final Map<String, int> pocetCteni = {};
  int pocetDeleteAll = 0;

  PlatformException get _chyba =>
      PlatformException(code: 'BadPaddingException');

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
    pocetCteni[key] = (pocetCteni[key] ?? 0) + 1;
    if (vzdyHodiCteni.contains(key)) throw _chyba;
    final zbyva = zbyvaChybCteni[key] ?? 0;
    if (zbyva > 0) {
      zbyvaChybCteni[key] = zbyva - 1;
      throw _chyba;
    }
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
    if (zapisHazi) throw _chyba;
    zapsaneKlice.add(key);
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
    if (mazaniHazi) throw _chyba;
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
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

DbEncryptionService _sluzba(_Trezor trezor) =>
    DbEncryptionService(storage: trezor, pauzaMeziPokusy: Duration.zero);

SecureStorageRecovery _obnova(_Trezor trezor) =>
    SecureStorageRecovery(storage: trezor, pauzaMeziPokusy: Duration.zero);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(
    () => SharedPreferences.setMockInitialValues({
      // Existující instalace: klíč tu někdy vznikl.
      PrefKeys.dbKeyCreatedAt: 1750000000000,
    }),
  );

  group('🔴 M15: klíč DB se ⛔ nikdy nepřepíše', () {
    test('⭐ 1. čtení hodí, 2. projde ⇒ starý klíč, ⛔ žádný zápis', () async {
      final trezor = _Trezor()..data[_slot1] = _stary;
      trezor.zbyvaChybCteni[_slot1] = 1;
      final sluzba = _sluzba(trezor);

      final klic = await sluzba.getOrCreateKeyHex();

      expect(
        klic,
        _stary,
        reason: '🔴 Jedna přechodná výjimka Keystore ⛔ není ztráta klíče. '
            'Dřív se tady vyrobil nový klíč a databáze šla do karantény.',
      );
      expect(
        trezor.zapsaneKlice,
        isEmpty,
        reason: '🔴🔴 Dřív se nový klíč zapsal do `db_sqlcipher_key` — '
            'PŘES starý. ⛔ Klíč se nikdy nepřepisuje.',
      );
      expect(sluzba.klicBylZtracen, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(PrefKeys.dbKeyLostAt), isNull);
    });

    test(
        '⭐ čtení hází pořád ⇒ starý slot BEZE ZMĚNY, nový slot, '
        'appka startuje', () async {
      final trezor = _Trezor()..data[_slot1] = _stary;
      trezor.vzdyHodiCteni.add(_slot1);
      final sluzba = _sluzba(trezor);

      // ⭐ Appka musí nastartovat ⇒ ⛔ žádná výjimka (DK11, ⛔ balík 05).
      final klic = await sluzba.getOrCreateKeyHex();

      expect(klic, hasLength(64));
      expect(klic, isNot(_stary));
      expect(
        trezor.data[_slot1],
        _stary,
        reason: '🔴🔴 Starý slot drží klíč k databázi, která jde do '
            'karantény. Přepsat ho = karanténa bez klíče = data navždy pryč.',
      );
      expect(
        trezor.zapsaneKlice,
        isNot(contains(_slot1)),
        reason: '⛔ Do starého slotu se ⛔ nesmí ani zkusit zapsat.',
      );
      expect(trezor.data[_slot2], klic, reason: '⭐ Nový klíč → nový slot.');
      expect(
        trezor.pocetCteni[_slot1],
        DbEncryptionService.pocetPokusu,
        reason: '⭐ Čtení se zkusilo opakovaně, než se vzdalo.',
      );
      expect(
        sluzba.klicBylZtracen,
        isTrue,
        reason: '⭐ Stará DB se klíčem neotevře ⇒ karanténa (⛔ ne smazání).',
      );
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(PrefKeys.dbKeyLostAt), isNotNull);
      expect(prefs.getInt(DbEncryptionService.prefsAktivniSlot), 2);
    });

    test('⭐ další start (Keystore už zdravý) ⇒ klíč z NOVÉHO slotu', () async {
      final trezor = _Trezor()..data[_slot1] = _stary;
      trezor.vzdyHodiCteni.add(_slot1);
      final klicPoZtrate = await _sluzba(trezor).getOrCreateKeyHex();

      // Telefon se restartoval, Keystore zase čte i starý slot.
      trezor.vzdyHodiCteni.clear();
      final zapisuPred = trezor.zapsaneKlice.length;
      final sluzba = _sluzba(trezor);

      expect(
        await sluzba.getOrCreateKeyHex(),
        klicPoZtrate,
        reason: '🔴 Současná databáze je zašifrovaná klíčem z nového slotu. '
            'Návrat ke staršímu klíči by ji poslal do karantény.',
      );
      expect(trezor.zapsaneKlice.length, zapisuPred);
      expect(sluzba.klicBylZtracen, isFalse);
      expect(trezor.data[_slot1], _stary);
    });

    test('⭐ ukazatel na slot chybí ⇒ najde se nejvyšší obsazený slot',
        () async {
      // Systém zabil appku mezi zápisem klíče a zápisem ukazatele.
      final trezor = _Trezor()
        ..data[_slot1] = _stary
        ..data[_slot2] = _novejsi;
      final sluzba = _sluzba(trezor);

      expect(await sluzba.getOrCreateKeyHex(), _novejsi);
      expect(trezor.zapsaneKlice, isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(DbEncryptionService.prefsAktivniSlot), 2);
    });

    test('🔴 aktivní slot hází ⇒ ⛔ nikdy zpět do staršího, další nový slot',
        () async {
      SharedPreferences.setMockInitialValues({
        PrefKeys.dbKeyCreatedAt: 1750000000000,
        DbEncryptionService.prefsAktivniSlot: 2,
      });
      final trezor = _Trezor()
        ..data[_slot1] = _stary
        ..data[_slot2] = _novejsi;
      trezor.vzdyHodiCteni.add(_slot2);

      final klic = await _sluzba(trezor).getOrCreateKeyHex();

      expect(klic, isNot(_stary));
      expect(klic, isNot(_novejsi));
      expect(trezor.data[_slot1], _stary);
      expect(trezor.data[_slot2], _novejsi);
      expect(trezor.data[_slot3], klic);
      expect(trezor.zapsaneKlice, [_slot3]);
    });

    test('⭐ čerstvá instalace ⇒ slot 1 jako dřív, ⛔ žádný poplach',
        () async {
      SharedPreferences.setMockInitialValues({});
      final trezor = _Trezor();
      final sluzba = _sluzba(trezor);

      final klic = await sluzba.getOrCreateKeyHex();

      expect(trezor.data[_slot1], klic);
      expect(trezor.zapsaneKlice, [_slot1]);
      expect(sluzba.klicBylZtracen, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(DbEncryptionService.prefsAktivniSlot), isNull);
      expect(prefs.getInt(PrefKeys.dbKeyLostAt), isNull);
    });
  });

  group('🔴 M62: trezor se ⛔ nemaže kvůli nejistotě', () {
    void naplnTrezor(_Trezor trezor) {
      trezor.data[_slot1] = _stary;
      trezor.data['llu_password'] = 'tajne';
      trezor.data['alarm_hypo_threshold'] = '3.9';
      for (final klic in AuthSecureKeys.vsechnyAuthKlice) {
        trezor.data[klic] = 'token';
      }
    }

    test(
        '⭐ zápis+čtení OK, jen úklid zkušebního klíče hodí '
        '⇒ ⛔ žádné deleteAll', () async {
      final trezor = _Trezor();
      naplnTrezor(trezor);
      trezor.vzdyHodiCteni.add(SecureStorageRecovery.klicZkousky);
      trezor.mazaniHazi = true;

      final ok = await _obnova(trezor).zkontrolujAObnov();

      expect(
        trezor.pocetDeleteAll,
        0,
        reason: '🔴🔴 Do trezoru se prokazatelně dá psát i číst. Selhání '
            'úklidu zkušebního klíče ⛔ není důkaz nefunkčního trezoru.',
      );
      expect(ok, isTrue);
      expect(trezor.data[_slot1], _stary, reason: '⭐ Klíč DB zůstal.');
      expect(trezor.data['llu_password'], 'tajne');
      expect(trezor.data['alarm_hypo_threshold'], '3.9');
    });

    test('⭐ kontrolní čtení hodí jednou, podruhé projde ⇒ ⛔ žádný úklid',
        () async {
      final trezor = _Trezor();
      naplnTrezor(trezor);
      trezor.zbyvaChybCteni[SecureStorageRecovery.klicZkousky] = 1;
      final pred = Map<String, String>.of(trezor.data);

      final ok = await _obnova(trezor).zkontrolujAObnov();

      expect(ok, isTrue);
      expect(
        trezor.data,
        pred,
        reason: '🔴 Jedna přechodná výjimka ⛔ nestačí k mazání přihlášení.',
      );
      expect(trezor.pocetDeleteAll, 0);
      expect(
        trezor.pocetCteni[SecureStorageRecovery.klicZkousky],
        SecureStorageRecovery.pocetKontrolnichCteni,
      );
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(PrefKeys.secureStorageResetAt), isNull);
    });

    test('⚠️ zápis opravdu nefunguje ⇒ dosavadní postup (deleteAll nakonec)',
        () async {
      final trezor = _Trezor();
      naplnTrezor(trezor);
      trezor.vzdyHodiCteni.add(SecureStorageRecovery.klicZkousky);
      trezor.zapisHazi = true;

      final ok = await _obnova(trezor).zkontrolujAObnov();

      expect(ok, isFalse);
      expect(trezor.pocetDeleteAll, 1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(PrefKeys.secureStorageResetAt), isNotNull);
    });
  });
}
