import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';

/// 🔴🔴 AUD-04 (14. 9. 2026): úklid trezoru po PROKÁZANÉ korupci.
///
/// ## Proč tenhle soubor vznikl
///
/// V `main.dart` stálo při startu:
///
/// ```dart
/// await storage.read(key: '__storage_health_check__');   // hodí PlatformException
/// ...
/// await storage.deleteAll();                              // ⛔ TADY
/// ```
///
/// `deleteAll()` vyprázdní **celý** trezor. Ten ale v téhle appce sdílí
/// úplně všechno — ⛔ nemá „moji" a „cizí" přihrádku:
///
/// * klíč databáze (`db_sqlcipher_key` i sloty `db_sqlcipher_key_v<n>`,
///   V1-F) — ⇒ databáze se příště nedá otevřít
/// * `llu_*`, `dexcom_*` — ⇒ **CGM odpojeno, konec alarmů**
/// * `alarm_hypo_enabled`, prahy — ⇒ alarmy zpět na tovární hodnoty
/// * `libre3_sensor_uid`, `patch_info`, `ble_pin` — ⇒ ztráta spárování senzoru
///
/// ## ⭐⭐ Pravidlo, které se tím zamyká
///
/// *Úklid po chybě smí sáhnout jen na to, co jmenuje — a „vše" není jméno.*
///
/// ## ⚠️ Co NEVÍME (a proto nouzová větev zůstává)
///
/// ❔ Jestli jmenovité smazání jednotlivých klíčů **uzdraví** rozbitý
/// Keystore, nebo jestli si nativní vrstva vyrobí nový hlavní klíč teprve
/// při `deleteAll()`. Kdyby platilo to druhé a my bychom `deleteAll()`
/// zahodili, appka by se po korupci ⛔ **nerozjela vůbec** — a to je horší
/// než ztráta nastavení.
///
/// ⇒ Postup je proto **stupňovaný**: jmenovitě → ZKOUŠKA zápisu → teprve
/// při neúspěchu nouzové `deleteAll()`. ⭐ A hlavně: to nejcennější (soubor
/// databáze s nenasyncovanými daty) už na téhle cestě ⛔ **nevisí** — o jeho
/// osudu rozhoduje karanténa v `app_database.dart`, která se řídí trvalým
/// záznamem v SharedPreferences, ⛔ ne tím, jak dopadne trezor.
class SecureStorageRecovery {
  SecureStorageRecovery({
    FlutterSecureStorage? storage,
    Duration pauzaMeziPokusy = const Duration(milliseconds: 400),
  })  : _storage = storage ?? const FlutterSecureStorage(),
        _pauza = pauzaMeziPokusy;

  final FlutterSecureStorage _storage;

  /// Pauza mezi dvěma úvodními kontrolními čteními (M62). Testy ji nulují.
  final Duration _pauza;

  /// 🔴 M62 (25. 9. 2026): kolikrát se zkusí úvodní kontrolní čtení, než se
  /// trezor prohlásí za porouchaný. Jedna přechodná výjimka (probuzení,
  /// aktualizace OS) ⛔ nestačí k úklidu.
  static const int pocetKontrolnichCteni = 2;

  /// Klíč, který nikdo nikdy nezapsal. Čtení neexistujícího klíče má vrátit
  /// `null`; když místo toho **vyhodí výjimku**, je rozbité samo úložiště.
  static const String klicZkousky = '__storage_health_check__';

  /// Klíč použitý k ověření, že se do trezoru zase dá psát.
  static const String _klicProbe = '__storage_write_probe__';

  /// Vrátí `true`, když je trezor v pořádku (nebo se ho povedlo spravit).
  ///
  /// ⛔ Nikdy nevyhazuje — start appky na tomhle nesmí uváznout.
  Future<bool> zkontrolujAObnov() async {
    // 🔴 M62: úvodní kontrola se opakuje. *Úklid je trest, a trest patří
    // jen k PROKÁZANÉMU provinění* — jedna výjimka ještě důkaz není.
    for (var pokus = 1; pokus <= pocetKontrolnichCteni; pokus++) {
      try {
        await _storage.read(key: klicZkousky);
        return true; // ✅ trezor čte
      } catch (chyba) {
        debugPrint(
          '[Trezor] ⚠️ KORUPCE pri zkousce cteni '
          '(pokus $pokus/$pocetKontrolnichCteni): $chyba',
        );
        if (pokus < pocetKontrolnichCteni && _pauza > Duration.zero) {
          await Future<void>.delayed(_pauza);
        }
      }
    }

    // 🔒 POŘADÍ JE PODSTATNÉ: trvalý záznam JAKO PRVNÍ, teprve pak úklid.
    // Kdyby nás systém zabil uprostřed, musí zůstat stopa — ⛔ ne uklizený
    // trezor bez vysvětlení. (Příznak leží v SharedPreferences, takže
    // vyprázdnění trezoru přežije.)
    await _zapisPriznakResetu();

    // 1️⃣ Jmenovitě jen to, co JE přihlášení k našemu backendu.
    // ⛔ Klíč DB (`db_sqlcipher_key` ani žádný slot `db_sqlcipher_key_v<n>`)
    // se ZÁMĚRNĚ nemaže a ⛔ nesmí ani do `vsechnyAuthKlice`: dokud
    // existuje, existuje i naděje, že se databáze ještě otevře (třeba po restartu telefonu).
    // Smazat ho tady by nadějí připravilo o jistotu.
    for (final klic in AuthSecureKeys.vsechnyAuthKlice) {
      try {
        await _storage.delete(key: klic);
      } catch (e) {
        debugPrint('[Trezor] delete("$klic") selhalo: $e');
      }
    }

    if (await _daSeZasePsat()) {
      debugPrint(
        '[Trezor] ✅ opraveno JMENOVITE — klic DB, CGM prihlaseni '
        'i prahy alarmu ZUSTALY.',
      );
      return true;
    }

    // 2️⃣ Nouze. ⚠️ Tady se opravdu ztrácí nastavení — ale ⭐ soubor
    // databáze je chráněný jinde (karanténa), takže nenasyncovaná data
    // ⛔ nezmizí s ním.
    debugPrint(
      '[Trezor] 🔴 jmenovity uklid NESTACIL -> nouzove deleteAll() '
      '(ztrati se CGM prihlaseni a nastaveni; DB soubor zustava)',
    );
    // ⭐ M62: `deleteAll()` je POSLEDNÍ krok — až po opakovaném čtení,
    // jmenovitém úklidu a zkoušce zápisu, která prokazatelně neprošla.
    try {
      await _storage.deleteAll();
      return await _daSeZasePsat();
    } catch (e) {
      debugPrint('[Trezor] 🔴🔴 deleteAll() TAKY selhalo: $e');
      return false;
    }
  }

  /// ⭐ Pozitivní detekce: měří STAV („dá se psát?"), ⛔ ne příznak poruchy.
  ///
  /// 🔴 M62 (25. 9. 2026): verdikt = ⭐ JEN zápis + zpětné čtení. Úklid
  /// zkušebního klíče (`delete`) do verdiktu ⛔ nepatří: dřív ležel ve
  /// stejném `try`, takže selhání samotného úklidu vrátilo „trezor
  /// nefunkční" — a to spustilo nouzové `deleteAll()` nad trezorem, do
  /// kterého se prokazatelně dalo psát i číst (⇒ pryč klíč DB, CGM
  /// přihlášení, prahy alarmů). ⭐⭐ *Nemazat smí být výsledek nejistoty,
  /// smazat nikdy.*
  Future<bool> _daSeZasePsat() async {
    var funguje = false;
    try {
      final hodnota = DateTime.now().microsecondsSinceEpoch.toString();
      await _storage.write(key: _klicProbe, value: hodnota);
      final zpet = await _storage.read(key: _klicProbe);
      funguje = zpet == hodnota;
    } catch (e) {
      debugPrint('[Trezor] zkouska zapisu selhala: $e');
      return false;
    }

    // Úklid zkušebního klíče zvlášť — selhání se jen zaloguje.
    try {
      await _storage.delete(key: _klicProbe);
    } catch (e) {
      debugPrint(
        '[Trezor] uklid zkusebniho klice selhal (⛔ verdikt nemeni): $e',
      );
    }
    return funguje;
  }

  Future<void> _zapisPriznakResetu() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(
        PrefKeys.secureStorageResetAt,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (_) {
      // Příznak je diagnostika — ⛔ nikdy nesmí zdržet start.
    }
  }
}
