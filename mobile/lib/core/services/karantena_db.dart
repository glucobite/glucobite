import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/notification_center.dart';

/// 🔴🔴 KARANTÉNA NEČITELNÉ DATABÁZE — lhůta, úklid a velikost.
///
/// ## Co ten soubor je
///
/// Když se lokální databáze nedá otevřít (ztracený klíč, poškozený soubor,
/// nedokončená migrace), `app_database.dart` ji ⛔ **nesmaže** — odloží ji
/// stranou jako `glucobite.sqlite.necitelna-<ms>.bak`, **i s `-wal`/`-shm`**
/// (AUD-04). Uvnitř leží **poslední kopie** toho, co se nikdy nenasyncovalo:
/// záznamy `syncStatus = 'pending'`, celá `sync_queue`, `app_event_logs`.
///
/// ⚠️⚠️ **Je to data pacienta, ke kterým se ztratil klíč.** ⛔ Smazat je
/// smíme JEN po **prokazatelném** uplynutí lhůty, nebo když o to člověk sám
/// požádá (smazání účtu). ⭐ Ve všech ostatních případech se soubor nechává.
///
/// ## Rozhodnutí majitele (16. 9. 2026)
///
/// * ⛔ **Žádná obrazovka.** Nikdo nemá řešit naše vnitřnosti.
/// * ⏱️ **Sám se smaže po 30 dnech.** Měsíc je dost na to, aby se přišlo
///   na obnovu telefonu ze zálohy (jediný případ, kdy se klíč může vrátit).
/// * 🗑️ **Dřív jen na výslovné přání** — když člověk maže data.
/// * 📊 **Velikost se ukáže jen jako číslo** v „Moje data" — ⛔ ne jako
///   položka k rozhodování.
///
/// ## ⭐⭐ Pravidlo, podle kterého je [vyhodnot] postavené
///
/// *Nemazat smí být výsledek nejistoty. **Smazat nikdy.*** ⇒ Každý stav,
/// ve kterém stáří ⛔ **neumíme doložit**, končí „nechat". Doložit ho umí
/// jen **razítko ve JMÉNĚ souboru** — to jediné přežije smazání prefs,
/// přepnutí účtu i reinstalaci.
///
/// 🪤 PROČ ⛔ NE `PrefKeys.dbQuarantineAt`: ten drží jen **poslední**
/// karanténu a klíče v prefs se dají ztratit. 🪤 PROČ ⛔ NE samotný čas
/// změny souboru: přejmenování ho nemění, takže je **starší** než odložení
/// — lhůta by uplynula dřív, než měla. ⭐ Používá se proto jako **druhý**
/// podpis, ⛔ ne jako první: soubor, do kterého se nedávno psalo (typicky
/// obnova ze zálohy), se ⛔ nemaže, i kdyby jméno tvrdilo, že je prastarý.
abstract final class KarantenaDb {
  /// ⏱️ Lhůta z rozhodnutí majitele. ⭐ JEDINÉ místo, kde to číslo je.
  static const Duration lhutaVychozi = Duration(days: 30);

  /// Jméno odložené databáze — musí sedět s `_odlozNecitelnouDb`
  /// v `app_database.dart`. ⚠️ Skupina 1 = epoch ms odložení.
  static final RegExp vzorJmena = RegExp(r'\.necitelna-(\d+)\.bak$');

  /// Postranní soubory SQLite. ⚠️ Patří VŽDY k hlavnímu souboru — lhůta
  /// i verdikt se počítají za celou karanténu. ⭐ M56: mažou se PRVNÍ,
  /// hlavní soubor až poslední (a jen když postranní opravdu zmizely).
  static const List<String> postranni = <String>['-wal', '-shm', '-journal'];

  /// 2020-01-01 UTC v epoch ms. ⛔ Razítko před tímhle datem appka vyrobit
  /// nemohla ⇒ hodinám se nedá věřit ⇒ ⛔ nemazat.
  static const int nejstarsiRozumneRazitkoMs = 1577836800000;

  /// Typ záznamu v historii notifikací (stopa po smazání).
  static const String typStopy = 'db_quarantine_expired';

  // ── ⭐ ROZHODNUTÍ O JEDNOM SOUBORU (čistá funkce) ──────────────────────────

  /// Smí se soubor [cesta] smazat? ⛔ Žádné I/O, žádné prefs — jen pravidlo.
  ///
  /// [zmenenoMs] = čas poslední změny souboru (`null` = nepodařilo se zjistit).
  /// [nyniMs] = teď. [lhuta] je parametr jen kvůli testům.
  static VerdiktUklidu vyhodnot({
    required String cesta,
    required int? zmenenoMs,
    required int nyniMs,
    Duration lhuta = lhutaVychozi,
  }) {
    final shoda = vzorJmena.firstMatch(cesta);
    if (shoda == null) return VerdiktUklidu.neniKarantena;

    final razitko = int.tryParse(shoda.group(1) ?? '');
    if (razitko == null || razitko <= 0) {
      return VerdiktUklidu.razitkoNecitelne;
    }
    // ⛔ Razítko z budoucnosti nebo z pravěku = hodiny telefonu lžou.
    // ⭐ Stáří se z nich spočítat nedá ⇒ nedokazujeme nic ⇒ nechat.
    if (razitko < nejstarsiRozumneRazitkoMs || razitko > nyniMs) {
      return VerdiktUklidu.hodinyNesedi;
    }
    if (nyniMs - razitko < lhuta.inMilliseconds) {
      return VerdiktUklidu.lhutaNeuplynula;
    }
    // ⛔ Bez času změny chybí druhý podpis ⇒ nechat.
    if (zmenenoMs == null) return VerdiktUklidu.zmenaNezjistena;
    // 🪤 Obnova telefonu ze zálohy nastaví čas změny na TEĎ. Přesně tehdy
    // se může klíč vrátit — ⛔ tohle je poslední chvíle soubor zahodit.
    if (nyniMs - zmenenoMs < lhuta.inMilliseconds) {
      return VerdiktUklidu.souborJeCerstvy;
    }
    return VerdiktUklidu.smazat;
  }

  // ── 📊 VELIKOST (pro „Moje data") ─────────────────────────────────────────

  /// Kolik bajtů karantény leží v telefonu (hlavní soubory + postranní).
  /// `0` = nic tam není (nebo se to nepodařilo zjistit — ⭐ pro číslo na
  /// obrazovce je „nula" bezpečná odpověď, nic se podle ní nemaže).
  static Future<int> velikostBajtu({Directory? adresar}) async {
    var soucet = 0;
    for (final soubor in await soubory(adresar: adresar)) {
      for (final cesta in _vsechnyCasti(soubor.path)) {
        try {
          final f = File(cesta);
          if (await f.exists()) soucet += await f.length();
        } catch (_) {
          // ⛔ Nečitelná velikost nesmí shodit obrazovku „Moje data".
        }
      }
    }
    return soucet;
  }

  // ── ⏱️ ÚKLID PO LHŮTĚ ─────────────────────────────────────────────────────

  /// Smaže karantény, u kterých **prokazatelně** uplynula lhůta.
  /// Vrací počet smazaných karantén (0 = nic se nesmazalo).
  ///
  /// ⭐ Volá se při startu aplikace, fire-and-forget. ⛔ Nikdy nevyhazuje:
  /// úklid nesmí zabránit startu (a tím alarmům).
  static Future<int> uklidPoLhute({
    DateTime? ted,
    Duration lhuta = lhutaVychozi,
    Directory? adresar,
  }) async {
    final nyniMs = (ted ?? DateTime.now()).millisecondsSinceEpoch;
    var smazano = 0;
    try {
      for (final soubor in await soubory(adresar: adresar)) {
        // ⭐ M56: druhý podpis = NEJČERSTVĚJŠÍ čas změny ze všech částí
        // (hlavní + postranní). Čerstvě zapsaný `-wal` tedy smazání zastaví
        // stejně jako čerstvý hlavní soubor; u osiřelého `-wal` (hlavní už
        // není) je to jediný čas, který máme.
        final zmenenoMs = await _nejnovejsiZmenaMs(soubor.path);
        final verdikt = vyhodnot(
          cesta: soubor.path,
          zmenenoMs: zmenenoMs,
          nyniMs: nyniMs,
          lhuta: lhuta,
        );
        if (verdikt != VerdiktUklidu.smazat) {
          debugPrint(
            '[Karantena] ⛔ NEMAZÁM ${soubor.path}: ${verdikt.name}',
          );
          continue;
        }
        if (await _smazCelouKarantenu(soubor.path)) smazano++;
      }
      if (smazano > 0) {
        await _zapisStopu(
          pocet: smazano,
          duvod: 'uplynula lhůta ${lhuta.inDays} dní',
        );
      }
      await _uklidZaznamVPrefs();
    } catch (e) {
      debugPrint('[Karantena] úklid po lhůtě selhal (nevadí): $e');
    }
    return smazano;
  }

  // ── 🗑️ SMAZÁNÍ NA VÝSLOVNÉ PŘÁNÍ ─────────────────────────────────────────

  /// ⚠️⚠️ Smaže karanténu **bez ohledu na lhůtu**.
  ///
  /// 🔴 Volat JEN z cesty, kde člověk sám požádal o výmaz svých dat
  /// (`AuthRepository.purgeLocalAccountData` po smazání účtu na serveru).
  /// ⛔ Nikdy z úklidu, z přepnutí účtu ani z odhlášení — tam by to nebylo
  /// jeho rozhodnutí, ale naše.
  ///
  /// [duvod] se zapíše do historie, ať je po tom stopa.
  static Future<int> smazNaZadostUzivatele({
    required String duvod,
    Directory? adresar,
  }) async {
    var smazano = 0;
    try {
      for (final soubor in await soubory(adresar: adresar)) {
        if (await _smazCelouKarantenu(soubor.path)) smazano++;
      }
      if (smazano > 0) {
        await _zapisStopu(pocet: smazano, duvod: duvod);
      }
      await _uklidZaznamVPrefs();
    } catch (e) {
      debugPrint('[Karantena] smazání na žádost selhalo: $e');
    }
    return smazano;
  }

  // ── Pomocné ───────────────────────────────────────────────────────────────

  /// Odložené databáze v adresáři dokumentů — vrací cestu k HLAVNÍMU
  /// souboru každé karantény (jednou, i když má postranní soubory).
  ///
  /// ⭐ M56 (V5-E): patří sem i karanténa, ze které zbyl JEN postranní
  /// soubor (`….necitelna-<ms>.bak-wal` apod. — hlavní se dřív smazal a
  /// postranní ne). Vrátí se cesta k (už neexistujícímu) hlavnímu souboru,
  /// aby osiřelý zbytek viděla velikost i úklid. ⛔ Lhůta a druhý podpis
  /// platí pro něj úplně stejně.
  ///
  /// [adresar] je JEN pro testy (skutečný adresář jde zjistit až přes
  /// platform channel). ⭐ Produkce ho nikdy nepředává.
  static Future<List<File>> soubory({Directory? adresar}) async {
    try {
      final dir = adresar ?? await getApplicationDocumentsDirectory();
      final hlavni = <String>{};
      await for (final polozka in dir.list()) {
        if (polozka is! File) continue;
        final cesta = polozka.path;
        if (vzorJmena.hasMatch(cesta)) {
          hlavni.add(cesta);
          continue;
        }
        for (final pripona in postranni) {
          if (!cesta.endsWith(pripona)) continue;
          final zaklad = cesta.substring(0, cesta.length - pripona.length);
          if (vzorJmena.hasMatch(zaklad)) hlavni.add(zaklad);
        }
      }
      return <File>[for (final c in hlavni) File(c)];
    } catch (e) {
      // ⭐ Neznámý obsah adresáře ⇒ prázdný seznam ⇒ ⛔ nic se nemaže.
      debugPrint('[Karantena] adresář se nepodařilo přečíst: $e');
      return <File>[];
    }
  }

  /// ⭐ M56: POSTRANNÍ soubory první, hlavní až POSLEDNÍ.
  static List<String> _vsechnyCasti(String cestaHlavniho) => <String>[
        for (final pripona in postranni) '$cestaHlavniho$pripona',
        cestaHlavniho,
      ];

  /// Leží na [cesta] cokoli? (⭐ i adresář nebo odkaz — i to je „něco, co
  /// jsme nesmazali"). Nezjistitelné ⇒ `true` (⛔ nepředstírat, že je pryč).
  static Future<bool> _neco(String cesta) async {
    try {
      return await FileSystemEntity.type(cesta, followLinks: false) !=
          FileSystemEntityType.notFound;
    } catch (_) {
      return true;
    }
  }

  /// ⭐ M56: nejčerstvější čas změny ze všech EXISTUJÍCÍCH částí karantény.
  /// `null` (⇒ `vyhodnot` řekne „nechat"), když se čas kterékoli existující
  /// části nepodařilo zjistit, nebo když neexistuje žádná část.
  static Future<int?> _nejnovejsiZmenaMs(String cestaHlavniho) async {
    int? nejnovejsi;
    for (final cesta in _vsechnyCasti(cestaHlavniho)) {
      if (!await _neco(cesta)) continue;
      try {
        final ms = (await File(cesta).lastModified()).millisecondsSinceEpoch;
        if (nejnovejsi == null || ms > nejnovejsi) nejnovejsi = ms;
      } catch (e) {
        // ⛔ Nezjištěný čas změny ⇒ chybí druhý podpis ⇒ „nechat".
        debugPrint('[Karantena] čas změny nezjištěn ($cesta): $e');
        return null;
      }
    }
    return nejnovejsi;
  }

  /// Smaže postranní soubory a TEPRVE POTOM hlavní. Vrací `true`, až když
  /// z karantény nezbylo NIC.
  ///
  /// ⭐ M56 (V5-E): dřív se mazal hlavní soubor první a `true` se vrátilo,
  /// jakmile zmizel — i když `-wal` smazat nešel. Ten pak zůstal v telefonu
  /// navždy: úklid hledal jen hlavní soubory a „Moje data" ukazovala 0 B.
  /// ⇒ Když nějaký postranní soubor zůstane, hlavní se ⛔ NEMAŽE (karanténa
  /// zůstane celá a viditelná) a příští úklid to zkusí znovu.
  static Future<bool> _smazCelouKarantenu(String cestaHlavniho) async {
    for (final cesta in _vsechnyCasti(cestaHlavniho)) {
      try {
        if (await _neco(cesta)) await File(cesta).delete();
      } catch (e) {
        debugPrint('[Karantena] mazání $cesta selhalo: $e');
      }
      if (await _neco(cesta)) {
        debugPrint(
          '[Karantena] ⛔ $cesta zůstal ⇒ zbytek karantény nechávám '
          'na příští úklid',
        );
        return false;
      }
    }
    debugPrint('[Karantena] 🗑️ smazáno: $cestaHlavniho');
    return true;
  }

  /// Záznam v prefs ukazuje na karanténu, ze které už nic nezbylo ⇒ zahodit
  /// ho. ⭐ Až PO mazání a jen když opravdu zmizely VŠECHNY její části —
  /// cesta k EXISTUJÍCÍ karanténě je jediné, co o ní jinak víme.
  static Future<void> _uklidZaznamVPrefs() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final cesta = prefs.getString(PrefKeys.dbQuarantinePath);
      if (cesta == null || cesta.isEmpty) return;
      for (final cast in _vsechnyCasti(cesta)) {
        if (await _neco(cast)) return;
      }
      await prefs.remove(PrefKeys.dbQuarantinePath);
      await prefs.remove(PrefKeys.dbQuarantineAt);
    } catch (e) {
      debugPrint('[Karantena] úklid záznamu v prefs selhal: $e');
    }
  }

  /// Stopa v historii notifikací. ⭐ Tiché smazání dat je přesně to, proti
  /// čemu celý AUD-04 vznikl — i to legitimní musí být dohledatelné.
  static Future<void> _zapisStopu({
    required int pocet,
    required String duvod,
  }) async {
    await NotificationCenter.record(
      id: NotificationCenter.newId(),
      type: typStopy,
      title: 'Nečitelná záloha dat smazána',
      body: 'Aplikace odstranila $pocet zálohu/zálohy dat, kterou se '
          'nepodařilo otevřít ($duvod). Data ze serveru tím nezmizela.',
    );
  }
}

/// Výsledek [KarantenaDb.vyhodnot]. ⭐ Jediná hodnota, která maže, je
/// [smazat] — všechny ostatní znamenají „nechat ležet".
enum VerdiktUklidu {
  /// ⛔ Tenhle soubor do karantény nepatří — nesahat na něj.
  neniKarantena,

  /// ⛔ Razítko ve jméně se nedá přečíst ⇒ stáří NEZNÁME.
  razitkoNecitelne,

  /// ⛔ Razítko je z budoucnosti nebo z pravěku ⇒ hodinám se nedá věřit.
  hodinyNesedi,

  /// ⛔ Lhůta ještě neuplynula.
  lhutaNeuplynula,

  /// ⛔ Čas poslední změny se nepodařilo zjistit ⇒ chybí druhý podpis.
  zmenaNezjistena,

  /// ⛔ Do souboru se nedávno psalo (obnova ze zálohy) ⇒ nechat.
  souborJeCerstvy,

  /// ✅ Lhůta PROKAZATELNĚ uplynula podle obou podpisů.
  smazat,
}
