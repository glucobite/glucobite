// 🔴🔴 POJISTKA: nečitelná databáze se ⛔ NESMÍ smazat.
//
// ## Druhá půlka AUD-04 (audit Codex, 11. 9. 2026)
//
// Když v trezoru zmizel `db_sqlcipher_key`, řetěz běžel takhle:
//
//   1. `DbEncryptionService.getOrCreateKeyHex()` → `read()` vrátil **`null`**
//      ⇒ ⛔ vyrobil se NOVÝ klíč. (Ochrana „Deliberately do not generate
//      a replacement after a failed read" platila jen pro VÝJIMKU. Prázdné
//      čtení výjimka není — a tohle byla přesně ta situace.)
//   2. `_prepareEncryptedDatabase` novým klíčem databázi neotevřel
//      ⇒ `_recoverWithFreshDatabase`
//   3. ten volal `_replaceWithEncryptedFile`, jehož poslední řádek
//      `_deleteIfExists(backupFile, ...)` původní soubor **fyzicky smazal**
//      — a `_deleteSidecars` k tomu odstranil `-wal` s nejčerstvějšími zápisy.
//
// ⇒ 🔴 Nevratně pryč: záznamy se `syncStatus = 'pending'` v OSMI tabulkách,
// celá `sync_queue`, `app_event_logs` (ty se jen pushují, ⛔ nikdy nestahují)
// a fotky jídel čekající na upload. Bez jediného záznamu o tom, že se to stalo.
//
// ## ⭐⭐ Dvě pravidla, která tenhle test zamyká
//
// 1. *„Nic tam není" a „už tam nic není" jsou dvě různé odpovědi. ⛔ `null`
//    je nerozlišuje — musí to udělat vnější, trvalý záznam.*
// 2. *Stejné jméno proměnné ještě neznamená stejnou věc.* `backupFile` byl
//    v migrační cestě nezašifrovaný **duplikát** (smazat = správně, je to
//    bezpečnostní díra) a v obnovovací cestě **jediný originál**. Sdílená
//    funkce s ním zacházela stejně.
//
// ⛔ CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ: ⛔ neotevírá SQLCipher (nativní
// knihovna, v testech není). Měří **rozhodnutí o souboru** a **rozlišení
// dvou významů `null`** — přesně ta dvě místa, kde to bylo špatně.
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/db_encryption_service.dart';

const _platnyKlic =
    'aaaaaaaabbbbbbbbccccccccddddddddeeeeeeeeffffffff0000000011111111';

class _TrezorVPameti implements FlutterSecureStorage {
  final Map<String, String> data = {};

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      data[key];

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
    data.remove(key);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('🔴 `null` z trezoru: „nikdy nebyl" vs. „už tam není"', () {
    test('⭐ ČERSTVÁ instalace ⇒ klíč se vyrobí a ⛔ žádný poplach', () async {
      final trezor = _TrezorVPameti();
      final sluzba = DbEncryptionService(storage: trezor);

      final klic = await sluzba.getOrCreateKeyHex();

      expect(klic, hasLength(64));
      expect(
        sluzba.klicBylZtracen,
        isFalse,
        reason: '🪤 Kdyby se i první spuštění hlásilo jako ztráta, karanténa '
            'by se spouštěla u každé nové instalace — a varování nad stavem, '
            'který nikoho nezajímá, je výcvik varování přehlížet.',
      );
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(PrefKeys.dbKeyLostAt), isNull);
      expect(
        prefs.getInt(PrefKeys.dbKeyCreatedAt),
        isNotNull,
        reason: '⭐ Značka „klíč tu byl" se musí založit HNED — jinak by '
            'se ztráta hned při druhém spuštění nepoznala.',
      );
    });

    test('🔴 klíč ZMIZEL u existující DB ⇒ ztráta se POZNÁ a ZAPÍŠE', () async {
      // Stav po `deleteAll()`: trezor prázdný, ale značka v SharedPreferences
      // (které reset trezoru přežily) říká, že klíč tu byl.
      SharedPreferences.setMockInitialValues({
        PrefKeys.dbKeyCreatedAt: 1700000000000,
      });
      final trezor = _TrezorVPameti();
      final sluzba = DbEncryptionService(storage: trezor);

      final klic = await sluzba.getOrCreateKeyHex();

      expect(
        klic,
        hasLength(64),
        reason: '⭐ Nový klíč se vyrobit MUSÍ — appka má běžet vždycky. '
            'Vyhozením výjimky by se po korupci trezoru ⛔ nerozjela vůbec, '
            'a to znamená noc bez alarmů. Chráníme SOUBOR, ⛔ ne start.',
      );
      expect(
        sluzba.klicBylZtracen,
        isTrue,
        reason: '🔴🔴 TOHLE je celý AUD-04. `read()` vrátil `null` úplně '
            'stejně jako u čerstvé instalace — rozdíl pozná JEDINĚ vnější '
            'trvalý záznam.',
      );
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(PrefKeys.dbKeyLostAt),
        isNotNull,
        reason: '⭐ Chybějící údaj ⛔ nikdy nesmí vypadat jako v pořádku.',
      );
      // 🔴 M15 (25. 9. 2026, DK11 „šifrovací klíče se nikdy nerotují",
      // KONTRA X1): vědomá úprava tohohle testu — po ztrátě se nový klíč
      // píše do NOVÉHO slotu, ⛔ nikdy do původního `db_sqlcipher_key`.
      expect(
        trezor.data['db_sqlcipher_key_v2'],
        klic,
        reason: '⭐ Nový klíč patří do nového slotu.',
      );
      expect(
        trezor.data.containsKey('db_sqlcipher_key'),
        isFalse,
        reason: '🔴 Do slotu, kde klíč BYL, se ⛔ nepíše — ani když je '
            'zrovna prázdný (prázdné čtení může být jen porucha Keystore).',
      );
      expect(prefs.getInt(DbEncryptionService.prefsAktivniSlot), 2);
    });

    test('⭐ existující instalace (klíč JE, značka chybí) ⇒ značka se doplní',
        () async {
      // 🪤 Instalace z APK 1.3.3+8 mají klíč, ale značku ještě ne. Bez
      // doplnění by se ochrana ⛔ nenatáhla NIKDY a všechny testy výš by
      // popisovaly kód, který u skutečných uživatelů nefunguje.
      final trezor = _TrezorVPameti()..data['db_sqlcipher_key'] = _platnyKlic;
      final sluzba = DbEncryptionService(storage: trezor);

      expect(await sluzba.getOrCreateKeyHex(), _platnyKlic);
      expect(sluzba.klicBylZtracen, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getInt(PrefKeys.dbKeyCreatedAt),
        isNotNull,
        reason: '🔴 Bez zpětného doplnění by ztrátu klíče u STÁVAJÍCÍCH '
            'uživatelů nikdo nikdy nepoznal.',
      );
    });
  });

  group('🔒 nečitelná databáze ZŮSTANE na disku', () {
    test('🔴 zdroják ⛔ NEVOLÁ mazání originálu v obnovovací cestě', () {
      // ⚠️ `_recoverWithFreshDatabase` je privátní funkce nad nativním
      // SQLCipherem — chování se v testu spustit nedá. Měříme tedy kód:
      // ⭐ ⛔ NE komentář (ten by pojistku uspokojil, aniž by co měřil),
      // ale skutečné volání.
      final zdroj = File('lib/data/local/app_database.dart').readAsStringSync();
      final telo = _telo(zdroj, '_recoverWithFreshDatabase');

      expect(
        telo.contains('_odlozNecitelnouDb'),
        isTrue,
        reason: '🔴 Obnovovací cesta musí originál ODLOŽIT.',
      );
      expect(
        telo.contains('_replaceWithEncryptedFile'),
        isFalse,
        reason: '🔴🔴 `_replaceWithEncryptedFile` na konci volá '
            '`_deleteIfExists(backupFile)`. V migrační cestě je `backupFile` '
            'nezašifrovaný DUPLIKÁT (smazat = správně). Tady je to JEDINÝ '
            'ORIGINÁL uživatelových dat. ⛔ Stejné jméno, jiná věc.',
      );
    });

    test('🔴 odkládání ⛔ NESMÍ zahodit `-wal` (leží v něm poslední zápisy)',
        () {
      final zdroj = File('lib/data/local/app_database.dart').readAsStringSync();
      final telo = _telo(zdroj, '_odlozNecitelnouDb');

      expect(
        telo.contains('rename'),
        isTrue,
        reason: '⭐ Odkládá se přejmenováním, ⛔ ne kopií (místo v telefonu) '
            'a ⛔ ne smazáním.',
      );
      expect(
        RegExp(r"'-wal'").hasMatch(telo),
        isTrue,
        reason: '🔴 `-wal` musí jít S databází. Odložit hlavní soubor '
            'a postranní smazat = odložit databázi bez toho nejčerstvějšího.',
      );
      expect(
        telo.contains(r'.necitelna-'),
        isTrue,
        reason: '⭐ Odložený soubor musí být poznat podle jména.',
      );
      expect(
        telo.contains('PrefKeys.dbQuarantinePath'),
        isTrue,
        reason: '⭐ Bez trvalého záznamu je odložený soubor jen záhadné '
            'smetí, o kterém nikdo neví, proč tam je.',
      );
    });

    test('🪤 strop karantén ⛔ nesmí mazat NEJSTARŠÍ (ta drží data)', () {
      final zdroj = File('lib/data/local/app_database.dart').readAsStringSync();
      final telo = _telo(zdroj, '_odlozNecitelnouDb');

      // Nad stropem se zahazuje SOUČASNÝ soubor (`databaseFile`),
      // ⛔ nikdy se neprochází seznam a nemaže se nejstarší.
      expect(
        telo.contains('_deleteIfExists(databaseFile'),
        isTrue,
        reason: '⭐ Nad stropem se obětuje ta NOVÁ (a prázdná).',
      );
      expect(
        RegExp(r'sort|first|oldest|nejstars\w*\s*\)').hasMatch(telo),
        isFalse,
        reason: '🔴 Žádné řazení a mazání nejstarší karantény. První '
            'karanténa drží skutečná data — každá další už jen prázdnou '
            'databázi vyrobenou o start dřív.',
      );
    });

    test('🪤 pojistka: `_telo()` opravdu čte TĚLO, ⛔ ne jen hlavičku', () {
      // 🪤 Tahle pojistka mě 14. 9. NECHYTILA, protože měřila jen DÉLKU —
      // a hlavička s pěti pojmenovanými parametry má přes 120 znaků.
      // ⭐⭐ Délka není obsah. Měřidlo musí sáhnout na něco, co je JEN v těle.
      final zdroj = File('lib/data/local/app_database.dart').readAsStringSync();
      expect(
        _telo(zdroj, '_recoverWithFreshDatabase'),
        contains('clearSyncCursorsForFreshResync'),
        reason: '⛔ Tělo `_recoverWithFreshDatabase` se nenačetlo celé '
            '⇒ testy „⛔ neobsahuje" výš neměří nic.',
      );
      expect(
        _telo(zdroj, '_odlozNecitelnouDb'),
        contains('_pocetKaranten'),
        reason: '⛔ Tělo `_odlozNecitelnouDb` se nenačetlo celé.',
      );
      expect(
        _telo(zdroj, '_tahleFunkceNeexistuje'),
        isEmpty,
        reason: '⭐ Neznámé jméno musí vrátit prázdno, ⛔ ne celý soubor.',
      );
    });
  });
}

/// Vrátí tělo top-level funkce `jmeno`. Komentáře se strhnou — ⭐ pojistka,
/// kterou uspokojí komentář, neměří kód.
///
/// 🪤 PAST, DO KTERÉ JSEM SÁM SPADL (14. 9. 2026): konec funkce se hledal
/// jako `^\}`. Jenže pojmenované parametry se uzavírají `}) async {` — a to
/// je taky `}` na začátku řádku. Tělo se tedy uřízlo hned za hlavičkou
/// a test „⛔ neobsahuje volání X" procházel nad SAMOTNOU HLAVIČKOU.
/// ⇒ ⭐ Konec je řádek, na kterém ⛔ není nic než `}`.
String _telo(String zdroj, String jmeno) {
  final zacatek =
      zdroj.indexOf(RegExp('^\\w[^\n]*\\b$jmeno\\(', multiLine: true));
  if (zacatek < 0) return '';
  final konec = zdroj.indexOf(RegExp(r'^\}$', multiLine: true), zacatek);
  final telo =
      konec < 0 ? zdroj.substring(zacatek) : zdroj.substring(zacatek, konec);
  return telo
      .split('\n')
      .where((r) => !r.trimLeft().startsWith('//'))
      .join('\n');
}
