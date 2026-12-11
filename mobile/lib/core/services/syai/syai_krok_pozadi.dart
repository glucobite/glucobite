/// 🔌 SYAI (vlna Syai, fáze 2, 27. 10. 2026): krok fronty Syai pro smyčku na
/// pozadí (`BackgroundCgmService._bgSyncCGM`).
///
/// ## Proč samostatný soubor
/// Smyčka na pozadí je alarmová cesta 🔴. Všechno, co se Syai dělá, je tady:
/// čtení fronty ve VLASTNÍM `try/catch` s časovým limitem — chyba Syai
/// (poškozený soubor, pomalý disk) vrátí prázdný krok a Libre / Dexcom běží
/// dál beze změny. Smyčka si jen vezme hotové seznamy:
///   * [SyaiKrokPozadi.proAlarm] — měření Syai za posledních 12 h (jako LLU
///     `/graph`) ⇒ jdou do STEJNÉHO výběru alarmu jako Libre / Dexcom
///     (`selectAlarmSeries`), trend „3 proti 3" z řady TÉHOŽ zdroje,
///   * [SyaiKrokPozadi.kOdeslani] — měření za kurzorem ⇒ push na server;
///     kurzor se posune AŽ po potvrzení serverem ([SyaiFronta.posunKurzor]),
///   * [SyaiKrokPozadi.nove] — pro ověření odesílatele (jen VAROVÁNÍ).
///
/// ⛔ Bez Drift (izolát na pozadí ho nemá), ⛔ bez sítě, ⛔ bez zápisu do
/// fronty. Zápisy do prefs dělá smyčka AŽ po kontrole účtu (A3).
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_fronta.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';

/// Výsledek jednoho kroku fronty Syai.
class SyaiKrokPozadi {
  const SyaiKrokPozadi({
    required this.zapnuto,
    this.proAlarm = const <Map<String, dynamic>>[],
    this.kOdeslani = const <Map<String, dynamic>>[],
    this.nove = const <SyaiPolozka>[],
    this.novyKurzor,
    this.nejnovejsiMereniMs,
    this.chyba,
  });

  /// Syai vypnuté (nebo krok nešel) — smyčka se chová přesně jako před vlnou.
  static const SyaiKrokPozadi vypnuto = SyaiKrokPozadi(zapnuto: false);

  /// Uživatel Syai zapnul (= existuje LOKÁLNÍ zdroj i bez serveru, R1).
  final bool zapnuto;

  /// Mapy ve tvaru `readings` smyčky (`value`, `timestamp` UTC ISO,
  /// `source = syai_app`, `idempotency_key`), nejnovější 12 h.
  final List<Map<String, dynamic>> proAlarm;

  /// Mapy k odeslání na server (za kurzorem, nejvýš [maxKOdeslani]).
  final List<Map<String, dynamic>> kOdeslani;

  /// Měření za kurzorem (ověření odesílatele).
  final List<SyaiPolozka> nove;

  /// Kurzor, na který se smí posunout PO potvrzeném odeslání [kOdeslani].
  final int? novyKurzor;

  /// Čas nejnovějšího měření v [proAlarm] (epoch ms).
  final int? nejnovejsiMereniMs;

  /// Kód chyby kroku (diagnostika), `null` = v pořádku.
  final String? chyba;

  /// Jen čerstvá měření (≤ [SyaiKlice.mlciPo]) — „doručení" pro pojistku
  /// mrtvého muže (odsouvá se jen po skutečném dodání měření).
  List<Map<String, dynamic>> cerstve(DateTime ted) {
    final od = ted.subtract(SyaiKlice.mlciPo);
    return <Map<String, dynamic>>[
      for (final m in proAlarm)
        if (!(DateTime.tryParse(m['timestamp'] as String? ?? '') ??
                DateTime(0))
            .isBefore(od))
          m,
    ];
  }
}

/// Okno měření pro alarm (jako LLU `/graph` ~12 h).
const Duration kSyaiOknoProAlarm = Duration(hours: 12);

/// Strop jednoho pushe (server bere max 1 440 položek v dávce).
const int maxKOdeslani = 1000;

/// Časový limit čtení fronty — ⛔ nesmí zdržet alarm Libre / Dexcom.
const Duration kSyaiLimitCteni = Duration(seconds: 5);

/// Měření ⇒ mapa ve tvaru `readings` smyčky na pozadí.
Map<String, dynamic> syaiNaReading(SyaiPolozka p) => <String, dynamic>{
      'value': p.hodnotaMmol,
      'timestamp': p.cas.toUtc().toIso8601String(),
      'source': SyaiKlice.zdrojGlykemie,
      'idempotency_key': p.idempotencyKey,
    };

/// Přečte frontu Syai pro jeden cyklus smyčky. NIKDY nehází.
///
/// [dir] = `filesDir/syai` (v testech dočasná složka; `null` = skutečná).
/// [cteni] = jen pro testy (deterministický časový limit bez souboru);
/// výchozí [SyaiFronta.vyber].
Future<SyaiKrokPozadi> nactiKrokSyai({
  required SharedPreferences prefs,
  required DateTime ted,
  Directory? dir,
  Duration limit = kSyaiLimitCteni,
  Future<SyaiDavka> Function({
    required Directory dir,
    required DateTime ted,
    int? kurzor,
  })? cteni,
}) async {
  try {
    if (!SyaiNastaveni.jeZapnuto(prefs)) return SyaiKrokPozadi.vypnuto;
  } catch (_) {
    return SyaiKrokPozadi.vypnuto;
  }
  try {
    final slozka = dir ?? await SyaiNastaveni.slozka().timeout(limit);
    // V-2: řádky předchozího účtu (≤ hranice) se ⛔ berou nikam.
    final hranice = SyaiFronta.hranice(prefs);
    final kurzor = SyaiFronta.kurzor(prefs) ?? 0;
    final od = ted.subtract(kSyaiOknoProAlarm).millisecondsSinceEpoch;
    Future<SyaiDavka> cti({int? dolni, int? stopPod}) => cteni != null
        ? cteni(dir: slozka, ted: ted, kurzor: dolni)
        : SyaiFronta.vyber(
            dir: slozka,
            ted: ted,
            kurzor: dolni,
            stopPodPrijato: stopPod,
          );

    // 1) ALARM: všechna platná měření posledních 12 h (i ta, co už na
    // serveru jsou). V-1: staré díly se čtou jen do okna (+1 h rezerva) —
    // ⭐ alarm tak NIKDY nečeká na čtení dlouhé historie pro push.
    final davka = await cti(
      dolni: hranice,
      stopPod: od - const Duration(hours: 1).inMilliseconds,
    ).timeout(limit);

    final proAlarm = <Map<String, dynamic>>[];
    int? nejnovejsi;
    for (final p in davka.polozky) {
      if (p.dateMs < od) continue;
      proAlarm.add(syaiNaReading(p));
      if (nejnovejsi == null || p.dateMs > nejnovejsi) nejnovejsi = p.dateMs;
    }

    // 2) PUSH: vše za kurzorem (i starší než 12 h — server byl třeba 48 h
    // nedostupný). Vlastní časový limit: selže-li, alarm z (1) platí dál.
    SyaiDavka davkaPush;
    try {
      davkaPush = await cti(dolni: kurzor > (hranice ?? 0) ? kurzor : hranice)
          .timeout(limit);
    } on TimeoutException {
      davkaPush = const SyaiDavka(
        polozky: <SyaiPolozka>[],
        novyKurzor: null,
        zahozenoTvar: 0,
        zahozenoRozsah: 0,
        zahozenoBudoucnost: 0,
        duplicit: 0,
      );
    }

    final nove = <SyaiPolozka>[
      for (final p in davkaPush.polozky)
        if (p.prijatoMs > kurzor) p,
    ]..sort((a, b) => a.prijatoMs.compareTo(b.prijatoMs));
    final kOdeslani = nove.length > maxKOdeslani
        ? nove.sublist(0, maxKOdeslani)
        : nove;
    // Přes strop ⇒ kurzor jen za to, co opravdu odešlo (zbytek příště).
    // Jinak celý přečtený rozsah (i odmítnuté řádky — ty se znovu nečtou).
    final int? novyKurzor = nove.length > maxKOdeslani
        ? kOdeslani.last.prijatoMs
        : davkaPush.novyKurzor != null && davkaPush.novyKurzor! > kurzor
            ? davkaPush.novyKurzor
            : null;

    return SyaiKrokPozadi(
      zapnuto: true,
      proAlarm: proAlarm,
      kOdeslani: <Map<String, dynamic>>[
        for (final p in kOdeslani) syaiNaReading(p),
      ],
      nove: nove,
      novyKurzor: novyKurzor,
      nejnovejsiMereniMs: nejnovejsi,
    );
  } on TimeoutException {
    debugPrint('[Syai] krok fronty: casovy limit');
    return const SyaiKrokPozadi(zapnuto: true, chyba: 'syai_timeout');
  } catch (e) {
    debugPrint('[Syai] krok fronty selhal: $e');
    return const SyaiKrokPozadi(zapnuto: true, chyba: 'syai_exception');
  }
}

/// 🔌 ZK-7 (Zkušebna Z, 27. 10. 2026): smí POZADÍ samo říct „žádný živý CGM
/// zdroj"? Dřív příznak `cgm_no_live_source_at` zapisoval jen Přehled ⇒
/// notifikace id 41 „Syai neposílá hodnoty" v noci jen na pozadí nepřišla
/// (alarm ztráty signálu id 3 chodil — ten se tu NEMĚNÍ).
///
/// Jen se ZAPNUTÝM Syai (ostatní uživatelé beze změny). Pozadí nevidí do
/// trezoru (Dexcom) ⇒ bere zrcátko popředí [dexcomZrcadlo]; `null` ⇒ ⛔ nic
/// netvrdit (Absence ≠ důkaz). Vrací:
///   * `true`  = žádný zdroj prokazatelně nežije ⇒ zapsat příznak,
///   * `false` = aspoň jeden zdroj žije ⇒ příznak smazat,
///   * `null`  = nevíme / netýká se ⇒ nesahat.
bool? zadnyZivyZdrojZPozadi({
  required bool syaiZapnuto,
  required bool syaiZive,
  required bool libreZive,
  required bool? dexcomZrcadlo,
}) {
  if (!syaiZapnuto) return null;
  if (syaiZive || libreZive || dexcomZrcadlo == true) return false;
  if (dexcomZrcadlo == null) return null;
  return true;
}

/// ZK-7: je Syai v tomto cyklu živé? Čas poslední hodnoty = novější z prefs
/// a z právě přečteného kroku (prefs se zapisují až po kontrole účtu).
bool syaiZiveVKroku({
  required SharedPreferences prefs,
  required SyaiKrokPozadi krok,
  required DateTime ted,
}) {
  try {
    final ulozeno = prefs.getInt(SyaiKlice.prefPosledniHodnotaTs) ?? 0;
    final krokMs = krok.nejnovejsiMereniMs ?? 0;
    return vyhodnotStavSyai(
          zapnuto: krok.zapnuto,
          zapnutoOdMs: prefs.getInt(SyaiKlice.prefZapnutoOd),
          posledniHodnotaMs: krokMs > ulozeno ? krokMs : ulozeno,
          ted: ted,
        ) ==
        SyaiStavPripojeni.pripojeno;
  } catch (_) {
    return false;
  }
}

/// Má 60s tik spustit cyklus kvůli Syai? Levná kontrola (jen `stat` fronty):
/// zapnuto A fronta se od minulé POTVRZENÉ kontroly v TOMTO izolátu změnila.
/// Nehází; v nejistotě `false` (5min časovač běží dál beze změny).
///
/// ## ZK-2 (Zkušebna Z, 27. 10. 2026): „viděno" až po proběhlém cyklu
/// Dřív [maNovaData] zapsal změnu jako „viděnou" HNED — ještě než cyklus
/// běžel. Cyklus se pak často přeskočil (single-flight lease 120 s drží
/// předchozí, už DOBĚHLÝ běh), další tiky změnu považovaly za zpracovanou
/// a hodnotu vzal až 5min časovač (naměřeno 2:46–6:00 min místo ~60 s).
/// Teď [tik] potvrdí změnu JEN když cyklus opravdu proběhl (vzal lease);
/// přeskočený běh nechá změnu nepotvrzenou ⇒ další 60s tik to zkusí znovu.
class SyaiHlidacFronty {
  SyaiHlidacFronty._();

  static String? _videno;

  @visibleForTesting
  static void resetProTest() => _videno = null;

  /// Podpis fronty (velikost | čas změny), `null` = Syai vypnuté, fronta
  /// neexistuje nebo nejde přečíst.
  static Future<String?> _podpisFronty({
    required SharedPreferences prefs,
    Directory? dir,
  }) async {
    try {
      await prefs.reload();
      if (!SyaiNastaveni.jeZapnuto(prefs)) return null;
      final slozka = dir ?? await SyaiNastaveni.slozka();
      final f = File(
        '${slozka.path}${Platform.pathSeparator}${SyaiKlice.souborFronta}',
      );
      if (!await f.exists()) return null;
      final st = await f.stat();
      return '${st.size}|${st.modified.millisecondsSinceEpoch}';
    } catch (_) {
      return null;
    }
  }

  /// Změnila se fronta od posledního POTVRZENÉHO cyklu? ⛔ Nic nepotvrzuje
  /// (to dělá jen [tik] po proběhlém cyklu).
  static Future<bool> maNovaData({
    required SharedPreferences prefs,
    Directory? dir,
  }) async {
    final podpis = await _podpisFronty(prefs: prefs, dir: dir);
    return podpis != null && podpis != _videno;
  }

  /// Jeden 60s tik: nová data ⇒ [cyklus]; ten vrací `true`, když OPRAVDU
  /// proběhl (vzal single-flight lease). Jen tehdy se změna potvrdí jako
  /// viděná. Výjimka z cyklu ⇒ nepotvrzeno (zkusí se příští tik). Nehází.
  /// Vrací, zda cyklus proběhl.
  static Future<bool> tik({
    required SharedPreferences prefs,
    required Future<bool> Function() cyklus,
    Directory? dir,
  }) async {
    final podpis = await _podpisFronty(prefs: prefs, dir: dir);
    if (podpis == null || podpis == _videno) return false;
    var probehl = false;
    try {
      probehl = await cyklus();
    } catch (e) {
      debugPrint('[Syai] tik: cyklus selhal: $e');
      probehl = false;
    }
    // Podpis z doby PŘED cyklem: změnila-li se fronta během cyklu, příští
    // tik uvidí jiný podpis a cyklus pustí znovu (⛔ nic se nepřeskočí).
    if (probehl) _videno = podpis;
    return probehl;
  }
}
