/// 🔌 SYAI (S1, 27. 10. 2026): zapnutí / vypnutí příjmu Syai, živost zdroje
/// a úklid stavu Syai (pro přepnutí účtu / serveru — volá agent M).
///
/// ## Plnohodnotná volba senzoru (Q5, majitel 25. 10. 2026)
/// *„nebude jako beta a bude to proste dalsi moznost pripojeni senzoru"* ⇒
/// Syai je třetí možnost vedle Libre / Dexcom. Výchozí NEZAPNUTÁ; zapíná se
/// potvrzením „Používám senzory Syai, mám nainstalovanou oficiální aplikaci
/// Syai a funguje mi spojení senzoru s ní (Bluetooth)".
///
/// ## Dvě zrcadla jednoho stavu
///   * soubor `filesDir/syai/zapnuto` — čte Kotlin přijímač (brána),
///   * prefs [SyaiKlice.prefZapnuto] — čte Dart (UI, tik, živost).
/// Zapnutí píše NEJDŘÍV prefs, pak soubor; vypnutí NEJDŘÍV maže soubor (od
/// té chvíle přijímač nic nepřidá), pak prefs.
///
/// 🔔 Vypnutí Syai vypíná JEN PŘÍJEM Syai — ⛔ alarmy Libre / Dexcom se tím
/// nemění (runbook vlny §0 „Co se NEMĚNÍ").
library;

import 'dart:io';

import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';

/// Stav připojení Syai pro UI (stránka Syai, hub, průvodce).
enum SyaiStavPripojeni {
  /// Uživatel Syai nezapnul.
  vypnuto,

  /// Zapnuto, první hodnota ještě nepřišla (a od zapnutí neuplynulo
  /// [SyaiKlice.mlciPo]).
  cekamNaPrvniHodnotu,

  /// Zapnuto a poslední hodnota je čerstvá (≤ [SyaiKlice.mlciPo]).
  pripojeno,

  /// Zapnuto, ale hodnota nepřišla nikdy (déle než [SyaiKlice.mlciPo] od
  /// zapnutí) — DK11: appka musí říct proč a co zkontrolovat.
  nicNeprislo,

  /// Zapnuto, hodnoty chodily, ale poslední je starší než [SyaiKlice.mlciPo].
  mlci,
}

/// Čisté vyhodnocení stavu (testovatelné bez prefs).
SyaiStavPripojeni vyhodnotStavSyai({
  required bool zapnuto,
  required int? zapnutoOdMs,
  required int? posledniHodnotaMs,
  required DateTime ted,
}) {
  if (!zapnuto) return SyaiStavPripojeni.vypnuto;
  const limit = SyaiKlice.mlciPo;
  if (posledniHodnotaMs != null && posledniHodnotaMs > 0) {
    final stari =
        ted.difference(DateTime.fromMillisecondsSinceEpoch(posledniHodnotaMs));
    // Měření „z budoucnosti" (posun hodin do 15 min) se bere jako čerstvé.
    if (stari <= limit) return SyaiStavPripojeni.pripojeno;
    // Hodnota přišla, ale je stará — a je i starší než zapnutí? Pak je to
    // historie z dřívějška; rozhoduje doba od zapnutí.
    if (zapnutoOdMs == null || posledniHodnotaMs >= zapnutoOdMs) {
      return SyaiStavPripojeni.mlci;
    }
  }
  if (zapnutoOdMs == null) return SyaiStavPripojeni.nicNeprislo;
  final odZapnuti =
      ted.difference(DateTime.fromMillisecondsSinceEpoch(zapnutoOdMs));
  return odZapnuti <= limit
      ? SyaiStavPripojeni.cekamNaPrvniHodnotu
      : SyaiStavPripojeni.nicNeprislo;
}

/// Zapnutí, vypnutí, živost a úklid Syai.
class SyaiNastaveni {
  SyaiNastaveni._();

  /// `filesDir/syai` (Android: `getApplicationSupportDirectory()` =
  /// `context.getFilesDir()` — táž složka, do které píše Kotlin přijímač).
  static Future<Directory> slozka() async {
    final base = await getApplicationSupportDirectory();
    final d =
        Directory('${base.path}${Platform.pathSeparator}${SyaiKlice.slozka}');
    _slozkaZnama = d;
    return d;
  }

  static Directory? _slozkaZnama;

  /// V-3: složka z posledního [slozka] (synchronně; `null` = ještě se
  /// nezjišťovala). Pro dialogy, které nesmí čekat na platformu.
  static Directory? get slozkaZnama => _slozkaZnama;

  /// Jen testy (28. 10. 2026, varování před smazáním účtu): složka bez
  /// platformy. `null` = „nezjišťovala se".
  @visibleForTesting
  static set slozkaZnamaProTest(Directory? d) => _slozkaZnama = d;

  static bool jeZapnuto(SharedPreferences prefs) =>
      prefs.getBool(SyaiKlice.prefZapnuto) ?? false;

  /// Stav pro UI z prefs.
  static SyaiStavPripojeni stav(SharedPreferences prefs, DateTime ted) =>
      vyhodnotStavSyai(
        zapnuto: jeZapnuto(prefs),
        zapnutoOdMs: prefs.getInt(SyaiKlice.prefZapnutoOd),
        posledniHodnotaMs: prefs.getInt(SyaiKlice.prefPosledniHodnotaTs),
        ted: ted,
      );

  /// Je Syai ŽIVÝ zdroj (registr `CgmSourceRegistry`)? Pozitivní detekce:
  /// zapnuto A poslední hodnota čerstvá. Nehází — v nejistotě `false`.
  static bool jeZivy(SharedPreferences prefs, DateTime ted) {
    try {
      return stav(prefs, ted) == SyaiStavPripojeni.pripojeno;
    } catch (_) {
      return false;
    }
  }

  /// Zapne příjem (po potvrzení uživatelem). [dir] = `filesDir/syai`
  /// (v testech dočasná složka).
  static Future<void> zapni({
    required SharedPreferences prefs,
    required Directory dir,
    required DateTime ted,
  }) async {
    await prefs.setBool(SyaiKlice.prefZapnuto, true);
    await prefs.setInt(SyaiKlice.prefZapnutoOd, ted.millisecondsSinceEpoch);
    await dir.create(recursive: true);
    await File('${dir.path}${Platform.pathSeparator}${SyaiKlice.souborZapnuto}')
        .writeAsString('1', flush: true);
  }

  /// Vypne příjem. Fronta ZŮSTÁVÁ (jsou to změřené hodnoty — ⛔ mazat potichu);
  /// tik ji při vypnutí nečte.
  static Future<void> vypni({
    required SharedPreferences prefs,
    required Directory dir,
  }) async {
    final brana =
        File('${dir.path}${Platform.pathSeparator}${SyaiKlice.souborZapnuto}');
    try {
      if (await brana.exists()) await brana.delete();
    } on FileSystemException {
      // Nejde smazat ⇒ prefs přesto vypnout (tik nečte); zkusí se příště.
    }
    await prefs.setBool(SyaiKlice.prefZapnuto, false);
    await prefs.remove(SyaiKlice.prefZapnutoOd);
  }

  /// ⭐ „Nikdy o žádná data nepřijít" (majitel; ZK-4 dotažení 27. 10. 2026):
  /// kolik měření ve frontě NENÍ ani v lokální DB ([SyaiKlice.prefKurzorDb]),
  /// ani potvrzené serverem ([SyaiKlice.prefKurzor])? Takové hodnoty by úklid
  /// přepnutí účtu smazal bez náhrady ⇒ počítají se do neodeslaných (pojistka
  /// Q3). Čte i při vypnutém Syai (fronta při vypnutí zůstává). Nehází:
  /// chyba čtení ⇒ `-1` (DK11 „nevíme" ≠ 0).
  static Future<int> pocetNeodeslanychZFronty({
    required SharedPreferences prefs,
    required Directory dir,
    DateTime? ted,
  }) async {
    try {
      final a = prefs.getInt(SyaiKlice.prefKurzor) ?? 0;
      final b = prefs.getInt(SyaiKlice.prefKurzorDb) ?? 0;
      final davka = await SyaiFronta.vyber(
        dir: dir,
        ted: ted ?? DateTime.now(),
        kurzor: a > b ? a : b,
        hranice: SyaiFronta.hranice(prefs), // V-2: předchozí účet ⛔ počítat
      );
      return davka.polozky.length;
    } catch (_) {
      return -1;
    }
  }

  /// ⭐ Druhá pojistka před [smazVse] při přepnutí účtu / serveru: leží-li ve
  /// frontě neodeslané měření (nebo to nejde zjistit), díly fronty se ⛔
  /// NESMAŽOU, ale přejmenují na `zachrana_<čas>_<jméno>` — nic je nečte ani
  /// neodesílá (⛔ pod cizí účet), ale změřené hodnoty zůstanou na disku.
  /// Nehází. [SyaiZachranaFronty.ponechatFrontu] = přejmenování selhalo ⇒
  /// volající předá `smazVse(ponechatFrontu: true)` (⛔ smazat).
  static Future<SyaiZachranaFronty> zachranNeodeslanouFrontu({
    required SharedPreferences prefs,
    required Directory dir,
    DateTime? ted,
  }) async {
    final n = await pocetNeodeslanychZFronty(prefs: prefs, dir: dir, ted: ted);
    if (n == 0) return const SyaiZachranaFronty(pocet: 0);
    final cas = (ted ?? DateTime.now()).millisecondsSinceEpoch;
    var selhalo = false;
    // V-1: VŠECHNY díly (aktuální + `fronta.<N>.jsonl`).
    final jmena = <String>[
      SyaiKlice.souborFronta,
      for (final c in await SyaiFronta.cislaDilu(dir)) SyaiFronta.jmenoDilu(c),
    ];
    for (final jmeno in jmena) {
      final f = File('${dir.path}${Platform.pathSeparator}$jmeno');
      try {
        if (await f.exists()) {
          await f.rename(
            '${dir.path}${Platform.pathSeparator}'
            '${SyaiKlice.predponaZachrany}${cas}_$jmeno',
          );
        }
      } on FileSystemException {
        selhalo = true;
      }
    }
    return SyaiZachranaFronty(pocet: n, ponechatFrontu: selhalo);
  }

  /// V-3 (27. 10. 2026): jména odložených front `zachrana_*` ve [dir].
  /// Nehází (chyba ⇒ prázdný seznam).
  static Future<List<String>> seznamZachrany(Directory dir) async {
    final jmena = <String>[];
    try {
      if (!await dir.exists()) return jmena;
      await for (final e in dir.list(followLinks: false)) {
        if (e is! File) continue;
        final j = e.uri.pathSegments.last;
        if (j.startsWith(SyaiKlice.predponaZachrany)) jmena.add(j);
      }
    } catch (_) {
      return jmena;
    }
    jmena.sort();
    return jmena;
  }

  /// V-3: jména odložených front synchronně (dialog smazání účtu nesmí
  /// čekat na disk). Nehází.
  static List<String> seznamZachranySync(Directory dir) {
    final jmena = <String>[];
    try {
      if (!dir.existsSync()) return jmena;
      for (final e in dir.listSync(followLinks: false)) {
        if (e is! File) continue;
        final j = e.uri.pathSegments.last;
        if (j.startsWith(SyaiKlice.predponaZachrany)) jmena.add(j);
      }
    } catch (_) {
      return jmena;
    }
    jmena.sort();
    return jmena;
  }

  /// V-3: čitelná měření z odložených front (export M5). Každý
  /// `idempotency_key` jednou, seřazeno podle času měření. Rozsah stejný jako
  /// fronta (0,5–40 mmol/L). Synchronně (malé soubory; dialog nečeká).
  /// Nehází.
  static List<SyaiPolozka> nactiZachranu(Directory dir) =>
      nactiZachranuSNecitelnymi(dir).polozky;

  /// ⭐ R2-14 (29. 10. 2026): jako [nactiZachranu], ale vrátí i jména
  /// souborů, které NEŠLY přečíst. Dřív se nečitelný soubor v počtu tiše
  /// přeskočil (`catch (_)`) — a při smazání účtu se přesto smazal ⇒ DK11:
  /// varování musí říct „nevíme" a nečitelné se ⛔ nesmí smazat potichu.
  /// Nehází.
  static ({List<SyaiPolozka> polozky, List<String> necitelne})
      nactiZachranuSNecitelnymi(Directory dir) {
    final podleKlice = <String, SyaiPolozka>{};
    final necitelne = <String>[];
    for (final j in seznamZachranySync(dir)) {
      try {
        final obsah =
            File('${dir.path}${Platform.pathSeparator}$j').readAsStringSync();
        // 🟡 R3-12 (3. 11. 2026): poškozený ŘÁDEK (neprázdný, `parsujRadek`
        // ⇒ `null`) se dřív tiše přeskočil — chyběl v počtu i v exportu
        // a soubor se po exportu smazal. Teď = soubor „nevíme" (⛔ smazat,
        // varování to řekne). Čitelná měření z něj se nabídnou dál.
        // Mimo rozsah 0,5–40 mmol/L = čitelné, vědomě vynechané (beze změny).
        var poskozenyRadek = false;
        for (final r in obsah.split('\n')) {
          final t = r.trim();
          if (t.isEmpty) continue;
          final m = SyaiFronta.parsujRadek(t);
          if (m == null) {
            poskozenyRadek = true;
            continue;
          }
          if (m.hodnotaMmol < SyaiKlice.minMmol ||
              m.hodnotaMmol > SyaiKlice.maxMmol) {
            continue;
          }
          podleKlice.putIfAbsent(m.idempotencyKey, () => m);
        }
        if (poskozenyRadek) necitelne.add(j);
      } catch (_) {
        // ⭐ R2-14: nečitelný soubor ⇒ zapamatovat (DK11 „nevíme").
        necitelne.add(j);
      }
    }
    return (
      polozky: podleKlice.values.toList()
        ..sort((a, b) => a.dateMs.compareTo(b.dateMs)),
      necitelne: necitelne,
    );
  }

  /// ⭐ R2-14 (29. 10. 2026): odložené fronty, které se smějí smazat po
  /// nabídnutém exportu (smazání účtu) — jen ty, které ŠLY přečíst
  /// (a tedy i nabídnout k uložení). ⛔ Nečitelné zůstávají na disku.
  /// Synchronně. Nehází.
  static List<String> zachranaKeSmazaniSync(Directory dir) {
    try {
      final necitelne = nactiZachranuSNecitelnymi(dir).necitelne.toSet();
      return [
        for (final j in seznamZachranySync(dir))
          if (!necitelne.contains(j)) j,
      ];
    } catch (_) {
      return const <String>[];
    }
  }

  /// V-3: smaže odložené fronty [jmena] (po nabídnutém exportu při smazání
  /// účtu). Synchronně. Vrací počet souborů, které NEŠLY smazat. Nehází.
  static int smazZachranu(Directory dir, List<String> jmena) {
    var nesmazano = 0;
    for (final j in jmena) {
      if (!j.startsWith(SyaiKlice.predponaZachrany)) continue;
      try {
        final f = File('${dir.path}${Platform.pathSeparator}$j');
        if (f.existsSync()) f.deleteSync();
      } catch (_) {
        nesmazano++;
      }
    }
    return nesmazano;
  }

  /// Úklid VEŠKERÉHO stavu Syai — pro přepnutí účtu / serveru (agent M,
  /// `account_switch_cleanup.dart`). Pořadí podle [SyaiKlice.souboryKUklidu]
  /// (nejdřív brána). Nehází; vrací počet souborů, které NEŠLY smazat
  /// (DK11 — volající to zapíše do diagnostiky).
  ///
  /// [ponechatFrontu] = `true` ⇒ díly fronty se ⛔ nemažou (zachrana se
  /// nepovedla přejmenovat — data zůstanou, i když za cenu, že je uvidí
  /// příští zapnutí Syai; ⛔ ztráta změřených hodnot je horší).
  ///
  /// ⭐ V-2 (27. 10. 2026): zůstal-li na disku JAKÝKOLI díl fronty
  /// ([ponechatFrontu] nebo nešel smazat), uloží se hranice
  /// [SyaiKlice.prefHranicePrijato] = největší `prijato` v něm a oba kurzory
  /// na ni ⇒ příští zapnutí Syai (jiný účet) z těch řádků ⛔ nic nevezme do
  /// alarmu, DB ani pushe. Hranice se úklidem ⛔ nesmaže (jen přepíše);
  /// smaže se jen, když po úklidu žádný díl nezůstal.
  static Future<int> smazVse({
    required SharedPreferences prefs,
    required Directory dir,
    bool ponechatFrontu = false,
  }) async {
    var nesmazano = 0;
    final jeDil = <String>{
      SyaiKlice.souborFronta,
      SyaiKlice.souborFrontaStara,
    };
    // V-1: i staré díly `fronta.<N>.jsonl` (N > 1) podle výpisu složky.
    for (final c in await SyaiFronta.cislaDilu(dir)) {
      jeDil.add(SyaiFronta.jmenoDilu(c));
    }
    final jmena = <String>{...SyaiKlice.souboryKUklidu, ...jeDil}.toList();
    for (final jmeno in jmena) {
      if (ponechatFrontu && jeDil.contains(jmeno)) continue;
      final f = File('${dir.path}${Platform.pathSeparator}$jmeno');
      try {
        if (await f.exists()) await f.delete();
      } on FileSystemException {
        nesmazano++;
      }
    }
    for (final k in SyaiKlice.prefKlice) {
      await prefs.remove(k);
    }
    await _zapisHraniciZbytku(prefs: prefs, dir: dir);
    return nesmazano;
  }

  /// V-2: největší `prijato` ve zbylých dílech ⇒ hranice + oba kurzory.
  /// Žádný díl ⇒ hranice pryč. Díl nejde přečíst ⇒ hranice = teď (⛔ riskovat
  /// cizí hodnoty v alarmu). Nehází.
  static Future<void> _zapisHraniciZbytku({
    required SharedPreferences prefs,
    required Directory dir,
  }) async {
    try {
      final jmena = <String>[
        SyaiKlice.souborFronta,
        for (final c in await SyaiFronta.cislaDilu(dir))
          SyaiFronta.jmenoDilu(c),
      ];
      var zbylo = false;
      var max = prefs.getInt(SyaiKlice.prefHranicePrijato) ?? 0;
      for (final jmeno in jmena) {
        final f = File('${dir.path}${Platform.pathSeparator}$jmeno');
        if (!await f.exists()) continue;
        zbylo = true;
        try {
          final d = await SyaiFronta.vyber(
            dir: dir,
            ted: DateTime.now(),
          );
          if ((d.novyKurzor ?? 0) > max) max = d.novyKurzor!;
        } catch (_) {
          final ted = DateTime.now().millisecondsSinceEpoch;
          if (ted > max) max = ted;
        }
        break; // `vyber` čte všechny díly najednou
      }
      if (!zbylo) {
        await prefs.remove(SyaiKlice.prefHranicePrijato);
        return;
      }
      if (max <= 0) max = DateTime.now().millisecondsSinceEpoch;
      await prefs.setInt(SyaiKlice.prefHranicePrijato, max);
      await prefs.setInt(SyaiKlice.prefKurzor, max);
      await prefs.setInt(SyaiKlice.prefKurzorDb, max);
    } catch (_) {
      // fail-open: úklid nesmí shodit přepnutí účtu
    }
  }
}

/// Výsledek [SyaiNastaveni.zachranNeodeslanouFrontu].
class SyaiZachranaFronty {
  const SyaiZachranaFronty({required this.pocet, this.ponechatFrontu = false});

  /// Zachráněná měření (`-1` = nevíme kolik, díly přesto zachráněny).
  final int pocet;

  /// Přejmenování selhalo ⇒ díly fronty ⛔ mazat.
  final bool ponechatFrontu;
}
