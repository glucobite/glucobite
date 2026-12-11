import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/user_settings_service.dart';

/// Owns the SQLCipher key and the durable migration marker.
///
/// The key is a raw 256-bit key encoded as 64 hexadecimal characters. It must
/// never be logged or copied to SharedPreferences.
class DbEncryptionService {
  DbEncryptionService({
    FlutterSecureStorage? storage,
    Duration pauzaMeziPokusy = const Duration(milliseconds: 400),
  })  : _storage = storage ?? const FlutterSecureStorage(),
        _pauza = pauzaMeziPokusy;

  final FlutterSecureStorage _storage;

  /// Pauza mezi opakovanými pokusy o čtení/zápis klíče (M15: 300–500 ms).
  /// Testy ji nastavují na nulu.
  final Duration _pauza;

  /// Slot 1 — původní (a u všech dnešních instalací jediný) slot klíče.
  /// ⛔ Jméno se nikdy nemění: stávající instalace v něm mají klíč.
  static const _keyStorageKey = 'db_sqlcipher_key';
  static const _migrationMarkerKey = 'db_encrypted_v1';
  static final RegExp _validKey = RegExp(r'^[0-9a-fA-F]{64}$');

  /// 🔴 M15 (25. 9. 2026): kolikrát se čtení z trezoru zkusí, než se
  /// prohlásí za selhané. Keystore umí po probuzení / aktualizaci OS hodit
  /// výjimku jednou a hned nato normálně odpovědět.
  static const int pocetPokusu = 3;

  /// Horní mez slotů — jen pojistka proti nekonečné smyčce. Každý nový slot
  /// znamená jednu ztrátu klíče (a jednu karanténu), takže se k ní reálně
  /// nikdo nedostane.
  static const int _maxSlot = 64;

  /// 🔒 SharedPreferences: číslo slotu, jehož klíčem je zašifrovaná
  /// SOUČASNÁ databáze. Chybí ⇒ slot 1.
  ///
  /// 🪤 Proč SharedPreferences, ⛔ ne trezor: stejný důvod jako u
  /// `PrefKeys.dbKeyCreatedAt` — záznam o požáru se nepíše do hořícího domu.
  /// (V1-Z: hodnota žije v `PrefKeys.dbKeyActiveSlot` + `prefsZarizeni`.)
  static const String prefsAktivniSlot = PrefKeys.dbKeyActiveSlot;

  /// Jméno slotu v trezoru. Slot 1 = [_keyStorageKey], další `…_v2`, `…_v3`…
  @visibleForTesting
  static String nazevSlotu(int slot) =>
      slot <= 1 ? _keyStorageKey : '${_keyStorageKey}_v$slot';

  /// 🔴 AUD-04: klíč k EXISTUJÍCÍ databázi zmizel (⛔ ne čerstvá instalace).
  ///
  /// Čte se po [getOrCreateKeyHex]; slouží diagnostice a hlášení uživateli.
  /// Trvalá stopa je v `PrefKeys.dbKeyLostAt` — tahle proměnná je jen
  /// odpověď pro **tenhle** běh.
  bool klicBylZtracen = false;

  /// 🔴🔴 M15 (25. 9. 2026): ⛔ ŠIFROVACÍ KLÍČ SE NIKDY NEPŘEPISUJE.
  ///
  /// Do 25. 9. se při výjimce ze čtení (jediné, klidně přechodné) vyrobil
  /// nový klíč a zapsal se **do téhož slotu** `db_sqlcipher_key`. Starý klíč
  /// přitom v trezoru nejspíš pořád ležel — jen ho Keystore zrovna nevydal.
  /// Přepsáním se z „databáze se teď nedá otevřít" stalo „databáze se už
  /// NIKDY nedá otevřít" (karanténa by držela soubor, ke kterému klíč
  /// neexistuje).
  ///
  /// ⭐⭐ PRAVIDLO: *Zapisuje se JEN do slotu, který se prokazatelně přečetl
  /// jako prázdný — a po ztrátě vždy do NOVÉHO slotu.* Starý slot zůstane
  /// přesně takový, jaký byl; odložená databáze se jeho klíčem dá otevřít
  /// i později (ručně, při obnově).
  ///
  /// Postup:
  ///   1. aktivní slot (SharedPreferences) přečti až [pocetPokusu]× s pauzou,
  ///   2. podívej se o slot výš (osiřelý zápis / ztracený ukazatel),
  ///   3. klíč je ⇒ použij ho, ⛔ nic nezapisuj,
  ///   4. klíč není / čtení stále selhává ⇒ nový klíč do NOVÉHO slotu;
  ///      stará DB se klíčem neotevře ⇒ `app_database` ji odloží do
  ///      karantény (⛔ nesmaže) a appka nastartuje s čerstvou DB.
  ///
  /// ⛔ Fail-closed (balík 05) se ZÁMĚRNĚ nepřebírá: appka musí nastartovat
  /// vždycky, jinak noc bez alarmů (DK11).
  Future<String> getOrCreateKeyHex() async {
    final ulozenySlot = await _nactiAktivniSlot();
    var slot = ulozenySlot ?? 1;
    var cteni = await _ctiSOpakovanim(nazevSlotu(slot));

    // ⭐ Novější slot, o kterém ukazatel neví (appku zabil systém mezi
    // zápisem klíče a zápisem ukazatele, nebo SharedPreferences přišly
    // o obsah). Sloty vznikají jen vzestupně a my je nikdy nemažeme ⇒
    // nejvyšší obsazený slot patří nejnovější databázi.
    while (slot < _maxSlot) {
      final vyssi = await _ctiSOpakovanim(nazevSlotu(slot + 1));
      if (vyssi.hodnota == null) break;
      slot++;
      cteni = vyssi;
    }

    final ulozeny = cteni.hodnota;
    final chybaCteni = cteni.chyba;

    // ⭐ P16 (O23 ⚖️, V1-F/2 → V5-Z1): hodnota v nejvyšším slotu NEMÁ formát
    // klíče (poškozený trezor). Dřív `FormatException` ⇒ databáze se
    // neotevřela vůbec ⇒ appka bez alarmů (DK11). Teď se to bere jako ZTRÁTA
    // klíče: ⛔ nečitelná hodnota zůstane, kde je (nepřepisuje se, nemaže
    // se), nový klíč jde do NOVÉHO slotu a stará DB do karantény.
    final neplatnyFormat = ulozeny != null && !_validKey.hasMatch(ulozeny);
    if (neplatnyFormat) {
      debugPrint(
        '[DB] 🔴 key: ulozena hodnota (slot $slot) nema format klice -> '
        'jako ztrata klice; ⛔ slot se NEPREPISUJE',
      );
    }

    if (ulozeny != null && !neplatnyFormat) {
      debugPrint('[DB] key: loaded from secure storage (slot $slot)');
      // ⭐ Doplň značku i starým instalacím (klíč vznikl dřív, než značka
      // existovala). Bez tohohle by se ochrana níž u nikoho nenatáhla.
      await _oznacZeKlicExistuje();
      if (slot != (ulozenySlot ?? 1)) {
        await _ulozAktivniSlot(slot);
      }
      return ulozeny.toLowerCase();
    }

    // ⭐⭐ TADY JE TO CELÉ (AUD-04, 14. 9. 2026).
    //
    // `read()` vrátí `null` ve DVOU úplně různých situacích:
    //   a) ⭐ čerstvá instalace — klíč tu nikdy nebyl ⇒ vyrob ho, vše OK
    //   b) 🔴 klíč tu BYL a ZMIZEL (`deleteAll()`, obnova ze zálohy, výměna
    //      telefonu) ⇒ na disku leží databáze, kterou už nikdo neotevře
    //
    // Do 14. 9. kód obě větve nerozlišoval: vyrobil nový klíč, databáze
    // se pak nedala otevřít a `_recoverWithFreshDatabase` ji **fyzicky
    // smazal** — i s nenasyncovanými záznamy v osmi tabulkách a s celou
    // `sync_queue`. Bez jediného záznamu o tom, že se to stalo.
    //
    // Komentář o kus výš přitom sliboval pravý opak („Deliberately do not
    // generate a replacement after a failed read"). ⛔ Jenže ta ochrana
    // platila jen pro VÝJIMKU při čtení. Prázdné čtení výjimka není.
    //
    // ⭐⭐ PRAVIDLO: *„Nic tam není" a „už tam nic není" jsou dvě různé
    // odpovědi. ⛔ `null` je nerozlišuje — musí to udělat vnější, trvalý
    // záznam.* (Proto `dbKeyCreatedAt` leží v SharedPreferences: přežije
    // právě tu událost, kterou popisuje.)
    //
    // 🔴 M15 (25. 9. 2026): i uložený ukazatel na slot > 1 je takový vnější
    // záznam — klíč v tom slotu prokazatelně BYL.
    final klicTuUzByl = await _klicTuUzByl();
    final ztrata =
        klicTuUzByl || chybaCteni != null || slot > 1 || neplatnyFormat;
    if (ztrata) {
      klicBylZtracen = true;
      await _zapisZtratu();
      debugPrint(
        '[DB] 🔴 key: ZTRATA KLICE k existujici databazi '
        '(slot=$slot, chybaCteni=${chybaCteni != null}) -> ⛔ stara DB se '
        'NESMI smazat, jde do karanteny; ⛔ stary slot se NEPREPISUJE',
      );
    }

    // ⭐ Nový klíč se vyrobí TAK JAKO TAK — appka musí běžet. Rozdíl je
    // v tom, co se stane se STARÝM souborem: při `klicBylZtracen` ho
    // `app_database` odloží do karantény místo smazání.
    //
    // ⚠️ Proč se tu ⛔ nevyhazuje výjimka: vyhozením by se appka po korupci
    // trezoru ⛔ NEROZJELA VŮBEC — a to znamená noc bez alarmů. Naše apka je
    // doplňková, ⛔ ale hlásiče musí běžet vždycky.
    //
    // 🔴🔴 M15: ⛔ při ztrátě se NIKDY nepíše do dosavadního slotu. Nejistota
    // („čtení hodilo") smí mít za následek nový slot, ⛔ nikdy smazání či
    // přepsání starého klíče.
    final novySlot = await _najdiPrazdnySlot(ztrata ? slot + 1 : slot);

    final random = Random.secure();
    final bytes = List<int>.generate(32, (_) => random.nextInt(256));
    final keyHex =
        bytes.map((byte) => byte.toRadixString(16).padLeft(2, '0')).join();

    await _zapisOverene(nazevSlotu(novySlot), keyHex);
    await _oznacZeKlicExistuje();
    if (novySlot != (ulozenySlot ?? 1)) {
      await _ulozAktivniSlot(novySlot);
    }
    debugPrint(
      '[DB] key: generated and verified in secure storage (slot $novySlot)',
    );
    return keyHex;
  }

  /// První slot od [od] výš, který se ⭐ prokazatelně přečetl jako prázdný.
  ///
  /// ⛔ Slot, který obsahuje hodnotu, nebo jehož čtení stále hází, se
  /// přeskočí — do nejistého slotu se nepíše.
  Future<int> _najdiPrazdnySlot(int od) async {
    for (var slot = od < 1 ? 1 : od; slot <= _maxSlot; slot++) {
      final cteni = await _ctiSOpakovanim(nazevSlotu(slot));
      if (cteni.chyba == null && cteni.hodnota == null) return slot;
      debugPrint('[DB] key: slot $slot neni prokazatelne prazdny -> dalsi');
    }
    throw StateError('No provably empty SQLCipher key slot available');
  }

  /// Čtení z trezoru až [pocetPokusu]× s pauzou [_pauza].
  ///
  /// ⭐ `null` BEZ výjimky je platná odpověď („nic tam není") a vrací se
  /// hned; opakuje se jen výjimka.
  Future<_Cteni> _ctiSOpakovanim(String klic) async {
    Object? posledniChyba;
    for (var pokus = 1; pokus <= pocetPokusu; pokus++) {
      try {
        final hodnota = await _storage.read(key: klic);
        if (pokus > 1) {
          debugPrint('[DB] key: cteni "$klic" vyslo na $pokus. pokus');
        }
        return _Cteni.hodnota(hodnota);
      } catch (error) {
        posledniChyba = error;
        debugPrint(
          '[DB] key: cteni "$klic" z trezoru SELHALO '
          '(pokus $pokus/$pocetPokusu): $error',
        );
        if (pokus < pocetPokusu) await _pockej();
      }
    }
    return _Cteni.chyba(posledniChyba ?? StateError('secure storage read'));
  }

  /// Zápis + ověření zpětným čtením, až [pocetPokusu]×.
  ///
  /// ⭐ Opakuje se STEJNÁ hodnota do STEJNÉHO (nového, ověřeně prázdného)
  /// slotu — tím se nic nepřepisuje, tímhle klíčem ještě nic zašifrované
  /// není.
  Future<void> _zapisOverene(String klic, String hodnota) async {
    Object? posledniChyba;
    for (var pokus = 1; pokus <= pocetPokusu; pokus++) {
      try {
        await _storage.write(key: klic, value: hodnota);
        final persisted = await _storage.read(key: klic);
        if (persisted == hodnota) return;
        posledniChyba = StateError('SQLCipher key write verification failed');
      } catch (error) {
        posledniChyba = error;
      }
      debugPrint(
        '[DB] key: zapis noveho klice SELHAL '
        '(pokus $pokus/$pocetPokusu): $posledniChyba',
      );
      if (pokus < pocetPokusu) await _pockej();
    }
    throw posledniChyba ?? StateError('SQLCipher key write failed');
  }

  Future<void> _pockej() async {
    if (_pauza > Duration.zero) await Future<void>.delayed(_pauza);
  }

  /// Číslo aktivního slotu, nebo `null` (chybí / SharedPreferences
  /// nedostupné ⇒ volající bere slot 1 a hledá výš).
  Future<int?> _nactiAktivniSlot() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final slot = prefs.getInt(prefsAktivniSlot);
      return (slot != null && slot >= 1) ? slot : null;
    } catch (_) {
      return null;
    }
  }

  Future<void> _ulozAktivniSlot(int slot) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(prefsAktivniSlot, slot);
    } catch (_) {
      // ⭐ Nevadí: při dalším startu slot najde hledání „o slot výš".
    }
  }

  Future<bool> _klicTuUzByl() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getInt(PrefKeys.dbKeyCreatedAt) != null;
    } catch (_) {
      // ❔ NEVÍME ⇒ ⛔ netvrdíme ztrátu. Falešná karanténa by zbytečně
      // odložila databázi, kterou by šlo otevřít.
      return false;
    }
  }

  Future<void> _oznacZeKlicExistuje() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      if (prefs.getInt(PrefKeys.dbKeyCreatedAt) == null) {
        await prefs.setInt(
          PrefKeys.dbKeyCreatedAt,
          DateTime.now().millisecondsSinceEpoch,
        );
      }
    } catch (_) {
      // Značka je diagnostika — ⛔ nikdy nesmí shodit otevření databáze.
    }
  }

  Future<void> _zapisZtratu() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(
        PrefKeys.dbKeyLostAt,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (_) {}
  }

  Future<bool> isMigrationMarkedComplete() async {
    try {
      return await _storage.read(key: _migrationMarkerKey) == 'true';
    } catch (error) {
      debugPrint('[DB] marker: secure storage read FAILED: $error');
      rethrow;
    }
  }

  Future<void> markMigrationComplete() async {
    try {
      await _storage.write(key: _migrationMarkerKey, value: 'true');
      final persisted = await _storage.read(key: _migrationMarkerKey);
      if (persisted != 'true') {
        throw StateError('SQLCipher migration marker verification failed');
      }
      debugPrint('[DB] marker: db_encrypted_v1=true verified');
    } catch (error) {
      debugPrint('[DB] marker: secure storage write FAILED: $error');
      rethrow;
    }
  }

  /// A fresh local database must not retain incremental pull cursors.
  /// The existing startup sync then takes its first/full-sync paths.
  Future<void> clearSyncCursorsForFreshResync() async {
    try {
      await UserSettingsService(storage: _storage).clearSyncCursors();
      debugPrint('[DB] recovery: sync cursors cleared for full re-sync');
    } catch (error) {
      debugPrint('[DB] recovery: clearing sync cursors FAILED: $error');
      rethrow;
    }
  }
}

/// Výsledek čtení z trezoru: hodnota (klidně `null` = „nic tam není"),
/// nebo výjimka, která přetrvala všechny pokusy.
class _Cteni {
  const _Cteni.hodnota(this.hodnota) : chyba = null;
  const _Cteni.chyba(Object this.chyba) : hodnota = null;

  final String? hodnota;
  final Object? chyba;
}
