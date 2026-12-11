/// 🔌 SYAI (S1, 27. 10. 2026): čtení fronty měření, kterou plní Kotlin
/// přijímač `SyaiBroadcastReceiver.kt` (runbook vlny §3.5).
///
/// ## ⛔ Destruktivní výběr NE (K-VLNA-4)
/// Frontu čtou dva izoláty (služba na popředí × WorkManager) — klidně naráz.
/// Kdyby každý „vybral a zkrátil" soubor, jeden by druhému měření sebral nebo
/// zdvojil. Proto:
///   * Kotlin frontu JEN PŘIDÁVÁ (a sám otáčí díly, viz [SyaiKlice]),
///   * [SyaiFronta.vyber] soubor jen ČTE a vrátí „vše novější než kurzor",
///   * kurzor (největší `prijato`) uloží volající AŽ PO zápisu do Drift a jen
///     NAHORU ([SyaiFronta.posunKurzor]) — dva izoláty se tak nepřetlačí,
///   * zdvojení řeší deterministický `idempotency_key` (`syai_{date_s}`),
///   * V-1 (27. 10. 2026): ⛔ díl se nemaže otočením (Kotlin) — celé STARÉ
///     díly maže jen [SyaiFronta.uklidDilu], až je potvrdí OBA kurzory
///     (server i lokální DB).
///
/// ## Rozsah a čas = STEJNÁ pravidla jako Dexcom / server (K-VLNA-5)
/// 0,5–40 mmol/L (Dexcom v mobilu, DB CHECK, server) a ⛔ víc než 15 min
/// v budoucnosti (server `MAX_FUTURE_GLUCOSE_SKEW`). ⛔ Žádná nová pravidla —
/// rozhodnutí majitele: hodnota ze Syai se bere stejně jako Libre / Dexcom.
///
/// ⛔ Čistá logika nad soubory: žádný Flutter, žádná DB, žádná síť — testuje
/// se bez Androidu (`syai_fronta_*_2026_10_27_test.dart`).
library;

import 'dart:convert';
import 'dart:io';

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_klice.dart';

/// Jedno převzaté měření ze Syai (už prošlo rozsahem i časem).
class SyaiPolozka {
  const SyaiPolozka({
    required this.dateMs,
    required this.sgvMgdl,
    required this.hodnotaMmol,
    required this.prijatoMs,
    this.direction,
    this.odesilatel,
    this.podpisSha256,
  });

  /// Čas měření (epoch ms) ze zprávy Syai.
  final int dateMs;

  /// Syrová hodnota ze zprávy (mg/dL).
  final double sgvMgdl;

  /// Hodnota v mmol/L ([sgvMgdl] / [SyaiKlice.mgdlNaMmol], nezaokrouhlená —
  /// stejně jako Dexcom).
  final double hodnotaMmol;

  /// Monotónní čas přijetí z Kotlinu (kurzor).
  final int prijatoMs;

  /// Šipka od Syai — ⛔ do výpočtu dávky (trend se počítá z řady, jako dnes).
  final String? direction;

  /// Android 14+ odesílatel, jinak `null`.
  final String? odesilatel;

  /// Otisk podpisu nainstalované `com.syai.tag` v okamžiku příjmu (`null` =
  /// není nainstalovaná / není vidět).
  final String? podpisSha256;

  /// Čas měření jako lokální `DateTime` (zaokrouhleno na sekundu — Drift
  /// ukládá Unix sekundy; stejně jako Dexcom ⇒ dedup i klíč sedí na sekundě).
  DateTime get cas =>
      DateTime.fromMillisecondsSinceEpoch((dateMs ~/ 1000) * 1000);

  /// `syai_{date_ms ~/ 1000}` (§3.4).
  String get idempotencyKey => SyaiKlice.idempotencyKey(dateMs);
}

/// Výsledek jednoho čtení fronty.
class SyaiDavka {
  const SyaiDavka({
    required this.polozky,
    required this.novyKurzor,
    required this.zahozenoTvar,
    required this.zahozenoRozsah,
    required this.zahozenoBudoucnost,
    required this.duplicit,
  });

  /// Platná měření novější než kurzor, seřazená podle času měření, každý
  /// `idempotency_key` jednou.
  final List<SyaiPolozka> polozky;

  /// Největší `prijato` ze VŠECH přečtených řádků za kurzorem (i odmítnutých
  /// — ty se nemají číst znovu). `null` = nic nového.
  final int? novyKurzor;

  /// Řádky, které nejdou přečíst (poškozené, neúplné uprostřed souboru).
  final int zahozenoTvar;

  /// Mimo 0,5–40 mmol/L (stejné pravidlo jako Dexcom).
  final int zahozenoRozsah;

  /// Víc než 15 min v budoucnosti (stejné pravidlo jako server).
  final int zahozenoBudoucnost;

  /// Stejné měření víckrát (Syai posílá i starší body znovu) — ⛔ chyba.
  final int duplicit;

  bool get jePrazdna => polozky.isEmpty;
}

/// Čtení fronty Syai a správa kurzoru.
class SyaiFronta {
  SyaiFronta._();

  /// Přečte frontu v [dir] (= `filesDir/syai`) a vrátí měření s `prijato`
  /// větším než [kurzor]. Soubor ⛔ nemění. Chybějící soubory = prázdná dávka.
  ///
  /// Neúplný POSLEDNÍ řádek (Kotlin ho právě dopisuje) se přeskočí BEZ
  /// posunu kurzoru — přečte se příště celý.
  ///
  /// V-1 (27. 10. 2026): díly `fronta.<N>.jsonl` se čtou VŠECHNY, nejnovější
  /// první. [stopPodPrijato]: starší díly se už nečtou, jakmile má přečtený
  /// starý díl všechna `prijato` < této hodnoty (čísla dílů rostou s časem
  /// příjmu ⇒ starší díly jsou ještě starší) — jen zrychlení pro alarm.
  /// V-2: [hranice] = `syai_hranice_prijato` — řádky ≤ hranice (předchozí
  /// účet) se ⛔ nevrací.
  static Future<SyaiDavka> vyber({
    required Directory dir,
    required DateTime ted,
    int? kurzor,
    int? hranice,
    int? stopPodPrijato,
  }) async {
    final k = kurzor ?? 0;
    final h = hranice ?? 0;
    final dolni = k > h ? k : h;
    final nejpozdeji = ted.add(SyaiKlice.maxPosunDoBudoucnosti);
    final podleKlice = <String, SyaiPolozka>{};
    var novyKurzor = dolni;
    var tvar = 0;
    var rozsah = 0;
    var budoucnost = 0;
    var duplicit = 0;

    // ⭐ POŘADÍ JE ZÁMĚRNÉ: nejdřív aktuální díl, POTOM (výpis složky AŽ PO
    // jeho přečtení) staré díly od nejnovějšího. Když Kotlin díl otočí MEZI
    // čteními, nový starý díl je přesně to, co jsme právě četli (jen
    // duplicity) a nové řádky mají vyšší `prijato` ⇒ přečtou se příště.
    // Opačné pořadí by při otočení řádky přeskočilo (kurzor by je předběhl).
    Future<String?> precti(String jmeno) async {
      final soubor = File('${dir.path}${Platform.pathSeparator}$jmeno');
      try {
        if (!await soubor.exists()) return null;
        // allowMalformed: rozbitý bajt pokazí jen svůj řádek, ne celý díl.
        return utf8.decode(await soubor.readAsBytes(), allowMalformed: true);
      } on FileSystemException {
        return null; // díl se právě otočil / smazal — přečte se příště
      }
    }

    final aktualni = await precti(SyaiKlice.souborFronta);
    // Výpis starých dílů AŽ PO přečtení aktuálního (viz pořadí výš).
    final stare = await cislaDilu(dir);

    for (var d = 0; d <= stare.length; d++) {
      final obsah = d == 0 ? aktualni : await precti(jmenoDilu(stare[d - 1]));
      if (obsah == null) continue;
      var maxVDilu = 0;
      final radky = obsah.split('\n');
      // Poslední prvek je za posledním '\n': prázdný, nebo NEÚPLNÝ řádek.
      final uplne = radky.length - 1;
      for (var i = 0; i < uplne; i++) {
        final r = radky[i].trim();
        if (r.isEmpty) continue;
        final m = parsujRadek(r);
        if (m == null) {
          tvar++;
          continue;
        }
        if (m.prijatoMs > maxVDilu) maxVDilu = m.prijatoMs;
        if (m.prijatoMs <= dolni) continue;
        if (m.prijatoMs > novyKurzor) novyKurzor = m.prijatoMs;

        if (m.hodnotaMmol < SyaiKlice.minMmol ||
            m.hodnotaMmol > SyaiKlice.maxMmol) {
          rozsah++;
          continue;
        }
        if (DateTime.fromMillisecondsSinceEpoch(m.dateMs).isAfter(nejpozdeji)) {
          budoucnost++;
          continue;
        }
        final klic = m.idempotencyKey;
        if (podleKlice.containsKey(klic)) {
          duplicit++;
          continue;
        }
        podleKlice[klic] = m;
      }
      // Starý díl celý za dolní mezí / pod [stopPodPrijato] ⇒ starší díly
      // (nižší čísla = dřív přijaté) nic dalšího nepřinesou.
      if (d > 0 && maxVDilu > 0) {
        if (maxVDilu <= dolni) break;
        if (stopPodPrijato != null && maxVDilu < stopPodPrijato) break;
      }
    }

    final polozky = podleKlice.values.toList()
      ..sort((a, b) => a.dateMs.compareTo(b.dateMs));
    return SyaiDavka(
      polozky: polozky,
      novyKurzor: novyKurzor > dolni ? novyKurzor : null,
      zahozenoTvar: tvar,
      zahozenoRozsah: rozsah,
      zahozenoBudoucnost: budoucnost,
      duplicit: duplicit,
    );
  }

  /// Jméno starého dílu číslo [n] (`fronta.<n>.jsonl`).
  static String jmenoDilu(int n) =>
      '${SyaiKlice.predponaDilu}$n${SyaiKlice.priponaDilu}';

  /// Číslo starého dílu ze jména souboru, `null` = není to starý díl.
  static int? cisloDilu(String jmeno) {
    // ⚠️ `fronta.jsonl` začíná předponou A končí příponou (překryv) ⇒ délka.
    if (jmeno.length <=
            SyaiKlice.predponaDilu.length + SyaiKlice.priponaDilu.length ||
        !jmeno.startsWith(SyaiKlice.predponaDilu) ||
        !jmeno.endsWith(SyaiKlice.priponaDilu)) {
      return null;
    }
    final stred = jmeno.substring(
      SyaiKlice.predponaDilu.length,
      jmeno.length - SyaiKlice.priponaDilu.length,
    );
    final n = int.tryParse(stred);
    return n != null && n > 0 && '$n' == stred ? n : null;
  }

  /// Čísla starých dílů ve složce, NEJNOVĚJŠÍ (nejvyšší) první. Chyba
  /// výpisu ⇒ prázdný seznam (aktuální díl se čte i tak).
  static Future<List<int>> cislaDilu(Directory dir) async {
    final cisla = <int>[];
    try {
      if (!await dir.exists()) return cisla;
      await for (final e in dir.list(followLinks: false)) {
        if (e is! File) continue;
        final n = cisloDilu(e.uri.pathSegments.last);
        if (n != null) cisla.add(n);
      }
    } on FileSystemException {
      return cisla;
    }
    cisla.sort((a, b) => b.compareTo(a));
    return cisla;
  }

  /// V-2: uložená hranice předchozího účtu (`null` = žádná).
  static int? hranice(SharedPreferences prefs) =>
      prefs.getInt(SyaiKlice.prefHranicePrijato);

  /// Řádek fronty ⇒ měření, nebo `null` (špatný tvar). Veřejné kvůli
  /// odložené frontě (`zachrana_*`, V-3) — stejné čtení jako fronta.
  static SyaiPolozka? parsujRadek(String radek) {
    try {
      final j = jsonDecode(radek);
      if (j is! Map) return null;
      final date = j[SyaiKlice.poleDate];
      final sgv = j[SyaiKlice.poleSgv];
      final prijato = j[SyaiKlice.polePrijato];
      if (date is! num || sgv is! num || prijato is! num) return null;
      final sgvD = sgv.toDouble();
      if (sgvD.isNaN || sgvD.isInfinite) return null;
      final dateMs = date.toInt();
      if (dateMs <= 0) return null;
      final direction = j[SyaiKlice.poleDirection];
      final odesilatel = j[SyaiKlice.poleOdesilatel];
      final podpis = j[SyaiKlice.polePodpis];
      return SyaiPolozka(
        dateMs: dateMs,
        sgvMgdl: sgvD,
        hodnotaMmol: sgvD / SyaiKlice.mgdlNaMmol,
        prijatoMs: prijato.toInt(),
        direction: direction is String ? direction : null,
        odesilatel: odesilatel is String ? odesilatel : null,
        podpisSha256: podpis is String ? podpis : null,
      );
    } on FormatException {
      return null;
    }
  }

  /// Uložený kurzor (po `prefs.reload()` u volajícího v izolátu).
  static int? kurzor(SharedPreferences prefs) =>
      prefs.getInt(SyaiKlice.prefKurzor);

  /// Posune kurzor na [novy] — JEN NAHORU. Volá se AŽ PO úspěšném zápisu
  /// dávky do Drift (jinak by se měření při chybě zápisu přeskočilo).
  /// Vrací skutečně uložený kurzor.
  static Future<int> posunKurzor(SharedPreferences prefs, int novy) async {
    await prefs.reload();
    final stary = prefs.getInt(SyaiKlice.prefKurzor) ?? 0;
    if (novy <= stary) return stary;
    await prefs.setInt(SyaiKlice.prefKurzor, novy);
    return novy;
  }

  /// ⭐ V-1 (b) (27. 10. 2026, „nikdy o žádná data nepřijít"): smaže staré
  /// díly, které jsou PROKAZATELNĚ zpracované:
  ///   * všechny čitelné řádky mají `prijato` ≤ kurzoru pushe (server je
  ///     potvrdil) A zároveň ≤ kurzoru DB (jsou v lokální DB),
  ///   * žádný řádek není ≤ hranici předchozího účtu (V-2 — ty se ⛔ nemažou,
  ///     patří jinému účtu),
  ///   * poslední příjem dílu je starší než [SyaiKlice.minStariDiluKSmazani]
  ///     (alarm čte 12 h),
  ///   * NEJVYŠŠÍ starý díl se nemaže nikdy (Kotlin by jeho číslo použil
  ///     znovu — tím se vyloučí, že by se smazal díl s novým obsahem).
  /// Chybí-li kterýkoli kurzor, nemaže se nic. Aktuální díl se nemaže nikdy.
  /// Nehází (chyba ⇒ nic nesmazáno).
  static Future<SyaiUklidDilu> uklidDilu({
    required Directory dir,
    required DateTime ted,
    required int? kurzorPush,
    required int? kurzorDb,
    int? hranice,
  }) async {
    var smazano = 0;
    try {
      final cisla = await cislaDilu(dir);
      final kp = kurzorPush ?? 0;
      final kd = kurzorDb ?? 0;
      if (kp <= 0 || kd <= 0 || cisla.length < 2) {
        return SyaiUklidDilu(smazano: 0, starychDilu: cisla.length);
      }
      final potvrzeno = kp < kd ? kp : kd;
      final nejpozdeji =
          ted.subtract(SyaiKlice.minStariDiluKSmazani).millisecondsSinceEpoch;
      // cisla[0] = nejvyšší ⇒ ⛔ mazat.
      for (final n in cisla.skip(1)) {
        final f = File('${dir.path}${Platform.pathSeparator}${jmenoDilu(n)}');
        String obsah;
        try {
          obsah = utf8.decode(await f.readAsBytes(), allowMalformed: true);
        } on FileSystemException {
          continue;
        }
        var lzeSmazat = true;
        var nejakyRadek = false;
        for (final r in obsah.split('\n')) {
          final t = r.trim();
          if (t.isEmpty) continue;
          final m = parsujRadek(t);
          if (m == null) {
            // 🟡 R3-12 (3. 11. 2026): neprázdný nečitelný řádek = „nevíme",
            // co v něm bylo ⇒ díl se ⛔ nemaže (dřív se řádek přeskočil
            // a díl s ním zmizel). Přebytek dílů hlásí [SyaiUklidDilu.nadLimit].
            lzeSmazat = false;
            break;
          }
          nejakyRadek = true;
          if (m.prijatoMs > potvrzeno ||
              m.prijatoMs > nejpozdeji ||
              (hranice != null && m.prijatoMs <= hranice)) {
            lzeSmazat = false;
            break;
          }
        }
        if (!lzeSmazat || !nejakyRadek) continue;
        try {
          await f.delete();
          smazano++;
        } on FileSystemException {
          // zkusí se příště
        }
      }
      return SyaiUklidDilu(
        smazano: smazano,
        starychDilu: cisla.length - smazano,
      );
    } catch (_) {
      return SyaiUklidDilu(smazano: smazano, starychDilu: -1);
    }
  }

  /// [uklidDilu] s kurzory a hranicí z [prefs] (po `reload`). Nehází.
  static Future<SyaiUklidDilu> uklidDiluZPrefs({
    required SharedPreferences prefs,
    required Directory dir,
    DateTime? ted,
  }) async {
    try {
      await prefs.reload();
      return uklidDilu(
        dir: dir,
        ted: ted ?? DateTime.now(),
        kurzorPush: prefs.getInt(SyaiKlice.prefKurzor),
        kurzorDb: prefs.getInt(SyaiKlice.prefKurzorDb),
        hranice: hranice(prefs),
      );
    } catch (_) {
      return const SyaiUklidDilu(smazano: 0, starychDilu: -1);
    }
  }

  /// ⭐ DK11 (V-1 b, V-3): stav fronty pro stránku Syai / diagnostiku —
  /// jen POČTY (⛔ hodnoty). Nehází; chyba ⇒ `-1` (nevíme ≠ 0).
  static Future<SyaiDiagnostikaFronty> diagnostika(Directory dir) async {
    try {
      final stare = await cislaDilu(dir);
      var zachranaSouboru = 0;
      var zachranaMereni = 0;
      if (await dir.exists()) {
        await for (final e in dir.list(followLinks: false)) {
          if (e is! File) continue;
          if (!e.uri.pathSegments.last.startsWith(SyaiKlice.predponaZachrany)) {
            continue;
          }
          zachranaSouboru++;
          try {
            final obsah =
                utf8.decode(await e.readAsBytes(), allowMalformed: true);
            for (final r in obsah.split('\n')) {
              final t = r.trim();
              if (t.isNotEmpty && parsujRadek(t) != null) zachranaMereni++;
            }
          } on FileSystemException {
            // počet souborů platí i tak
          }
        }
      }
      return SyaiDiagnostikaFronty(
        starychDilu: stare.length,
        zachranaSouboru: zachranaSouboru,
        zachranaMereni: zachranaMereni,
      );
    } catch (_) {
      return const SyaiDiagnostikaFronty(
        starychDilu: -1,
        zachranaSouboru: -1,
        zachranaMereni: -1,
      );
    }
  }
}

/// Výsledek [SyaiFronta.uklidDilu].
class SyaiUklidDilu {
  const SyaiUklidDilu({required this.smazano, required this.starychDilu});

  /// Smazané (potvrzené) staré díly.
  final int smazano;

  /// Starých dílů po úklidu (`-1` = nevíme).
  final int starychDilu;

  /// Víc starých dílů, než je očekávaný strop ⇒ ⛔ mazat, ŘÍCT (DK11).
  bool get nadLimit => starychDilu > SyaiKlice.maxDiluFronty;
}

/// Počty pro stránku Syai / diagnostiku ([SyaiFronta.diagnostika]).
class SyaiDiagnostikaFronty {
  const SyaiDiagnostikaFronty({
    required this.starychDilu,
    required this.zachranaSouboru,
    required this.zachranaMereni,
  });

  /// Starých dílů `fronta.<N>.jsonl` (`-1` = nevíme).
  final int starychDilu;

  /// Odložené fronty `zachrana_*` (třetí pojistka přepnutí účtu, V-3).
  final int zachranaSouboru;

  /// Čitelných měření v odložených frontách.
  final int zachranaMereni;

  /// V-1 (b): přes strop ⇒ appka to řekne.
  bool get nadLimit => starychDilu > SyaiKlice.maxDiluFronty;
}
