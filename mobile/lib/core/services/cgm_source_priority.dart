/// ════════════════════════════════════════════════════════════════════════
/// KTERÁ CGM HODNOTA JE „TA AKTUÁLNÍ", KDYŽ MĚŘÍ DVA SENZORY (2026-08-25)
///
/// Uživatel má na těle Libre (~64 měření/h) i Dexcom (~12 měření/h). Pravidlo
/// „platí nejaktuálnější hodnota" znamenalo, že při té kadenci vyhraje Libre
/// prakticky vždy a Dexcom se uplatní jen v mezerách. Protože se ty dva
/// senzory reálně liší, zobrazená glykémie POSKAKOVALA podle toho, které
/// měření dorazilo poslední. To není šum, to je pila.
///
/// Tenhle soubor je JEDINÉ místo v appce, kde se rozhoduje, KTERÁ hodnota je
/// „aktuální glykémie". Historicky to počítala tři různá místa jinak
/// (dashboard init, DB stream, bolus kalkulačka) — přesně ten vzor, který
/// projekt už dvakrát pálil (IOB dvěma modely, životnost senzoru dvěma
/// způsoby).
///
/// ⛔ NEPŘEKROČITELNÉ #1 — TOHLE NENÍ VÝPOČET DÁVKY
/// Rozhoduje se tu, KTERÁ hodnota vstoupí do bolus kalkulačky, nikdy JAK se
/// z ní dávka počítá. Kalkulačka je klinické jádro projektu.
///
/// 🔁 PRAVIDLO #2 PŘEPSÁNO 25. 9. 2026 — ROZHODNUTÍ MAJITELE K2-1 / K3-1
/// Do 25. 9. 2026 tu stálo „⛔ NEPŘEKROČITELNÉ #2 — ALARMY TENHLE SOUBOR
/// NEPOUŽÍVAJÍ" (alarm ze všech senzorů / nejhorší z obou). Majitel
/// to výslovně zrušil:
///   K2-1: *„pokud mám data ze dvou CGM → beru ten s prioritou na všechno
///          včetně alarmů"*; *„dal bych to tak, že si člověk prostě vybere
///          senzor a ten má prioritu, druhý tam je ‚jen do počtu'"*.
///   K3-1: *„ANO"* (včetně vědomého důsledku níž).
/// ⇒ Alarmy (prahové, trend, predikce, ztráta signálu) berou hodnotu ze
///    STEJNÉHO výběru jako obrazovka: [CgmSourceSelector.selectForAlarm]
///    (= [CgmSourceSelector.select] + řada vybraného zdroje).
/// ⚠️ VĚDOMÝ DŮSLEDEK (DK2, jediná výjimka z DK5 „nic neztišit"): prioritní
///    Dexcom 5,5 a Libre 3,2 ⇒ alarm GlucoBite NEPŘIJDE. GlucoBite je
///    doplněk (DK1) — hlavní alarmy zajišťuje aplikace senzoru.
/// ⭐ „Mám data" = poslední bod prioritního ≤ [kCgmPreferredStaleAfter]
///    (15 min). Prioritní mlčí déle ⇒ alarmy jedou podle druhého senzoru
///    (K3-1) a vrací se samy, jakmile prioritní zase měří.
/// 🆕 O1 → c (25. 9. 2026, majitel: *„jednoznačně C"*): priorita NENÍ
///    nastavená (režim „nejnovější", výchozí) a čerstvá data (≤ 15 min) mají
///    ≥ 2 známé senzory ⇒ alarmy hlídají VŠECHNY čerstvé senzory, každý přes
///    svou bránu ([CgmAlarmSelection.evaluatesAll]) — nic se neztiší (DK5).
///    Výjimka DK2 platí jen pro NASTAVENOU prioritu. Appka se zároveň jednou
///    zeptá, který senzor je prioritní ([CgmPriorityPrompt]).
/// ⛔ Brána `BackgroundCgmService.acceptAlarmReading` (per zdroj) a max-age
///    brána v `checkGlucoseAlarm` zůstávají beze změny — výběr jen určuje,
///    KTERÝ zdroj k nim v daném cyklu dojde.
/// (Testy: `test/core/services/cgm_source_priority_test.dart`,
///         `test/core/services/cgm_alarm_multisource_test.dart`,
///         `test/core/services/alarm_prioritni_senzor_2026_09_25_test.dart`.)
///
/// ⚠️ PŘIDÁVÁŠ NOVÝ CGM ZDROJ? Nesahej sem — přidej ho do `catalog`
/// v `cgm_source_liveness.dart`. Seznam se bere ODTAMTUD.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:math' as math;

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';

// ─── Prahy ────────────────────────────────────────────────────────────────

/// Jak dlouho se preferovanému zdroji „věří". Když od něj nepřišlo nic
/// novějšího, sáhne se na jiný zdroj (viz [CgmSourceSelector.select]).
///
/// 15 minut = shodný práh, jaký appka používá pro „zastaralá CGM" všude jinde
/// (`DashboardBloc._isDataStale`, freshness guard bolus kalkulačky). Jedno
/// číslo, jeden význam — a hlavně: preferovaný zdroj tím NIKDY nezdrží
/// zobrazení ani se kvůli němu neztratí hodnota.
const Duration kCgmPreferredStaleAfter = Duration(minutes: 15);

/// Práh „senzory si odporují" — ABSOLUTNÍ PODLAHA (mmol/L).
///
/// PROČ 1,7 (≈ 30 mg/dL) A NE MÍŇ:
/// Dva CGM se legitimně liší. Každý má MARD ~9–10 % a každý jde s jiným
/// zpožděním proti krvi (jiná filtrace, jiné místo vpichu). Kombinovaná
/// nejistota dvou nezávislých senzorů je při 7 mmol/L zhruba 0,9 mmol/L (1σ),
/// tedy ~1,8 mmol/L na hladině 2σ. Pod tímhle číslem se rozpor prostě nedá
/// odlišit od běžného provozu — a hláška, která cinká na normální rozdíl,
/// naučí uživatele ignorovat i tu skutečnou.
const double kCgmDiscrepancyFloorMmol = 1.7;

/// Práh „senzory si odporují" — RELATIVNÍ část (podíl z nižší hodnoty).
///
/// ISO 15197 dovoluje jednomu přístroji ±15 %. Nad ~11,3 mmol/L proto přebírá
/// vedení tahle část, aby se hláška nespouštěla např. na 16,0 vs 18,2 — to je
/// pořád v mezích obou přístrojů, i když absolutní rozdíl podlahu překročil.
const double kCgmDiscrepancyRelative = 0.15;

/// Porovnávat jde jen měření z ZHRUBA stejné chvíle. Dva body 10 min od sebe
/// se můžou lišit legitimně, protože se glykémie mezitím pohnula (při
/// 0,1 mmol/L/min je to celý 1 mmol/L).
const Duration kCgmDiscrepancyPairWindow = Duration(minutes: 10);

/// Obě hodnoty musí být čerstvé — starý senzor „neodporuje", ten jen nechodí.
const Duration kCgmSourceFreshness = Duration(minutes: 15);

// ─── Preference ───────────────────────────────────────────────────────────

/// Režim výběru „aktuální glykémie".
enum CgmPriorityMode {
  /// Nejnovější hodnota vyhrává. DNEŠNÍ chování a výchozí stav.
  latest,

  /// Vyhrává konkrétní zdroj, dokud dodává čerstvá data.
  prefer,
}

/// Uživatelská volba priority CGM zdroje.
///
/// Zadání majitele byly „tři možnosti" (nejnovější / senzor A / senzor B).
/// Záměrně to NEJSOU tři natvrdo zadrátované volby, ale dvojice
/// `(režim, preferovaný zdroj)` — třetí možnost je jen druhá s jiným zdrojem.
/// Díky tomu nový senzor v registru přidá další volbu sám od sebe.
class CgmSourcePreference {
  const CgmSourcePreference({
    this.mode = CgmPriorityMode.latest,
    this.preferredId,
  });

  final CgmPriorityMode mode;
  final String? preferredId;

  /// Výchozí = přesně dnešní chování.
  static const CgmSourcePreference defaults = CgmSourcePreference();

  bool get isLatest =>
      mode != CgmPriorityMode.prefer ||
      preferredId == null ||
      preferredId!.isEmpty;

  /// Popisek preferovaného zdroje (`null` v režimu „nejnovější").
  String? get preferredLabel =>
      isLatest ? null : CgmSourceRegistry.byId(preferredId)?.label;

  /// Tvar, který se posílá na server do
  /// `user_profiles.data_source_preferences["cgm"]`.
  Map<String, dynamic> toJson() => <String, dynamic>{
        'mode': isLatest ? 'latest' : 'prefer',
        if (!isLatest) 'preferred': preferredId,
      };

  /// FAIL-SAFE parsování: cokoli nečekaného → [defaults], tedy DNEŠNÍ chování.
  /// Rozbitá preference nesmí nikdy změnit ani shodit CGM cestu.
  static CgmSourcePreference fromJson(Object? raw) {
    if (raw is! Map) return defaults;
    final mode = raw['mode'];
    final preferredRaw = raw['preferred'];
    final preferred = preferredRaw is String ? preferredRaw.trim() : null;
    if (mode != 'prefer') return defaults;
    if (preferred == null || CgmSourceRegistry.byId(preferred) == null) {
      return defaults;
    }
    return CgmSourcePreference(
      mode: CgmPriorityMode.prefer,
      preferredId: preferred,
    );
  }

  /// Načtení z lokálního úložiště (funguje i offline / v background isolátu).
  static Future<CgmSourcePreference> load([SharedPreferences? prefs]) async {
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      final mode = p.getString(PrefKeys.cgmPriorityMode);
      if (mode != 'prefer') return defaults;
      final preferred = p.getString(PrefKeys.cgmPreferredSource);
      if (preferred == null || CgmSourceRegistry.byId(preferred) == null) {
        return defaults;
      }
      return CgmSourcePreference(
        mode: CgmPriorityMode.prefer,
        preferredId: preferred,
      );
    } catch (_) {
      return defaults; // fail-safe: neznámý stav = dnešní chování
    }
  }

  Future<void> save([SharedPreferences? prefs]) async {
    final p = prefs ?? await SharedPreferences.getInstance();
    await p.setString(
      PrefKeys.cgmPriorityMode,
      isLatest ? 'latest' : 'prefer',
    );
    if (isLatest) {
      await p.remove(PrefKeys.cgmPreferredSource);
    } else {
      await p.setString(PrefKeys.cgmPreferredSource, preferredId!);
    }
  }

  @override
  bool operator ==(Object other) =>
      other is CgmSourcePreference &&
      other.mode == mode &&
      other.preferredId == preferredId;

  @override
  int get hashCode => Object.hash(mode, preferredId);
}

// ─── Kandidáti a výsledek ─────────────────────────────────────────────────

/// Nejnovější čtení jednoho zdroje. Záměrně BEZ vazby na Drift — arbitráž tak
/// jde testovat bez databáze (a v sandboxu bez `libsqlite3`).
class CgmCandidate {
  const CgmCandidate({
    required this.sourceId,
    required this.label,
    required this.value,
    required this.timestamp,
    this.rawSource = '',
  });

  final String sourceId;
  final String label;
  final double value;
  final DateTime timestamp;

  /// Původní hodnota sloupce `source` (pro popisek „Libre · před 2 min").
  final String rawSource;
}

/// Dva senzory tvrdí výrazně jiné číslo (prahy nahoře).
class CgmDiscrepancy {
  const CgmDiscrepancy({required this.higher, required this.lower});

  final CgmCandidate higher;
  final CgmCandidate lower;

  double get delta =>
      double.parse((higher.value - lower.value).toStringAsFixed(2));
}

/// Výsledek arbitráže.
class CgmSelection {
  const CgmSelection({
    this.chosen,
    this.perSource = const <CgmCandidate>[],
    this.fellBack = false,
    this.fellBackFrom,
    this.discrepancy,
  });

  static const CgmSelection empty = CgmSelection();

  /// Vybraná „aktuální" hodnota (`null` = nemáme žádné senzorové čtení).
  final CgmCandidate? chosen;

  /// Nejnovější čtení KAŽDÉHO zdroje (i nevybraného) — pro duální readout
  /// a pro hlášku o rozporu.
  final List<CgmCandidate> perSource;

  /// `true` = preferovaný zdroj nedodával čerstvá data a sáhlo se na jiný.
  final bool fellBack;

  /// ID zdroje, ze kterého se ustoupilo (jen když [fellBack]).
  final String? fellBackFrom;

  /// Popisek zdroje, ze kterého se ustoupilo.
  String? get fellBackFromLabel =>
      CgmSourceRegistry.byId(fellBackFrom)?.label;

  final CgmDiscrepancy? discrepancy;

  double? get value => chosen?.value;
}

/// Výsledek výběru pro ALARMOVOU cestu (K2-1, DK2) — viz
/// [CgmSourceSelector.selectForAlarm].
class CgmAlarmSelection {
  const CgmAlarmSelection({
    this.sourceId,
    this.series = const <CgmRowLike>[],
    this.fellBack = false,
    this.fellBackFrom,
    this.freshSeriesBySource = const <String, List<CgmRowLike>>{},
  });

  static const CgmAlarmSelection empty = CgmAlarmSelection();

  /// ID zdroje z registru, podle kterého se v tomhle okamžiku alarmuje.
  /// `null` + prázdná [series] = žádné CGM čtení.
  /// `null` + neprázdná [series] = LEGACY (žádný řádek z registru, jen
  /// `server`/`mock`…) ⇒ volající vyhodnotí nejnovější bod pod sdílenou
  /// bránou `_legacy` přesně jako do 25. 9. 2026 (⛔ nic neztišit).
  final String? sourceId;

  /// Řada TOHOTO zdroje od nejnovějšího bodu, bez kalibrací a bez duplicit
  /// téhož razítka. ⛔ Nikdy nemíchá dva senzory (trend ze dvou čidel je
  /// nesmysl — M03).
  final List<CgmRowLike> series;

  /// `true` = prioritní zdroj nemá data ≤ [kCgmPreferredStaleAfter] a alarmy
  /// jedou podle druhého senzoru (K3-1).
  final bool fellBack;

  /// ID prioritního zdroje, od kterého se ustoupilo (jen když [fellBack]).
  final String? fellBackFrom;

  /// 🆕 O1 → c: řady VŠECH čerstvých (≤ [kCgmPreferredStaleAfter]) známých
  /// zdrojů — vyplněné JEN v režimu „nejnovější" (priorita nenastavená)
  /// při ≥ 2 čerstvých zdrojích. Jinak prázdné (K2-1 / DK2 beze změny).
  /// Každá řada = jen body TOHO zdroje, newest-first (⛔ nikdy nemíchá).
  final Map<String, List<CgmRowLike>> freshSeriesBySource;

  /// 🆕 O1 → c: alarmy hlídají VŠECHNY čerstvé senzory (každý přes svou
  /// bránu, jako před V1). *„jednoznačně C"* (majitel, 25. 9. 2026).
  bool get evaluatesAll => freshSeriesBySource.length >= 2;

  /// ID všech čerstvých zdrojů, podle kterých se alarmuje (jen [evaluatesAll]).
  List<String> get allFreshSources =>
      evaluatesAll ? freshSeriesBySource.keys.toList() : const <String>[];

  /// Řada pro trend / predikci zdroje [candidateSourceId].
  /// V režimu [evaluatesAll] řada TOHO zdroje (⛔ nikdy řada jiného senzoru),
  /// jinak [series] (vybraný zdroj / legacy).
  List<CgmRowLike> seriesFor(String? candidateSourceId) {
    if (evaluatesAll && candidateSourceId != null) {
      final own = freshSeriesBySource[candidateSourceId];
      if (own != null) return own;
    }
    return series;
  }

  /// Co přesně vyhodnotit v jednom cyklu pozadí: jeden výběr (K2-1), nebo
  /// v režimu [evaluatesAll] jeden výběr NA KAŽDÝ čerstvý zdroj.
  /// Pořadí: od nejvyšší nejnovější hodnoty k nejnižší — trendové hlášky se
  /// stejným ID se přepisují, takže poslední (nejnižší = nejnebezpečnější
  /// u hypo) zůstane vidět. Prahové alarmy mají vlastní „horší cinkne vždy".
  List<CgmAlarmSelection> get alarmTargets {
    if (!evaluatesAll) return <CgmAlarmSelection>[this];
    final out = <CgmAlarmSelection>[
      for (final e in freshSeriesBySource.entries)
        if (e.value.isNotEmpty)
          CgmAlarmSelection(sourceId: e.key, series: e.value),
    ];
    out.sort((a, b) => b.newest!.value.compareTo(a.newest!.value));
    return out;
  }

  /// Nejnovější bod vybraného zdroje (`null` = není co vyhodnotit).
  CgmRowLike? get newest => series.isEmpty ? null : series.first;

  /// Popisek vybraného zdroje („Libre" / „Dexcom").
  String? get label => CgmSourceRegistry.byId(sourceId)?.label;

  /// Popisek prioritního zdroje, od kterého se ustoupilo.
  String? get fellBackFromLabel => CgmSourceRegistry.byId(fellBackFrom)?.label;

  /// Smí čtení ze zdroje [candidateSourceId] (ID z registru) řídit alarm?
  ///
  /// Pro pollery popředí (balík V1-B): poller vyhodnotí svůj bod, jen když
  /// je jeho zdroj ten vybraný. ⭐ FAIL-OPEN: když výběr nemá žádný zdroj
  /// z registru ([sourceId] == `null`), vrací `true` — nevíme ⇒ alarmuj.
  /// 🆕 O1 → c: v režimu [evaluatesAll] alarmuje KAŽDÝ čerstvý zdroj.
  bool drivesAlarm(String? candidateSourceId) =>
      sourceId == null ||
      candidateSourceId == sourceId ||
      (evaluatesAll &&
          candidateSourceId != null &&
          freshSeriesBySource.containsKey(candidateSourceId));
}

/// 🆕 O1 → c (25. 9. 2026): výzva „který senzor je pro tebe hlavní?".
///
/// Majitel: když appka vidí dva (nebo víc) známé senzory s čerstvými daty
/// a priorita NENÍ nastavená ⇒ alarmuje z obou
/// ([CgmAlarmSelection.evaluatesAll]) a JEDNOU se zeptá. „Později" ⇒ znovu nejdřív za 24 h,
/// mezitím jen nenápadný řádek. Volba = stejné uložení jako v Nastavení
/// ([CgmSourcePreference.save]), potom platí K2-1.
enum CgmPriorityPromptMode {
  /// Nic neukazovat (priorita nastavená / < 2 čerstvé senzory).
  hidden,

  /// Výrazná karta s otázkou a tlačítky.
  ask,

  /// „Později" ještě neuplynulo ⇒ jen nenápadný řádek.
  reminder,
}

class CgmPriorityPrompt {
  const CgmPriorityPrompt._();

  /// Klíč v SharedPreferences: do kdy (epoch ms) je výzva odložená.
  /// ⚠️ Záměrně mimo `PrefKeys` (soubor není v balíku V1-O1) — viz záznam.
  static const String prefSnoozeUntilKey = 'cgm_priority_prompt_snooze_until';

  /// „Později" ⇒ zeptat se znovu nejdřív za 24 h (majitel, O1 → c).
  static const Duration snoozeFor = Duration(hours: 24);

  /// Kolik ZNÁMÝCH (z registru) zdrojů je mezi [freshSourceIds] — duplicity
  /// a neznámé zdroje se nepočítají.
  static List<String> knownSources(Iterable<String> freshSourceIds) {
    final out = <String>[];
    for (final id in freshSourceIds) {
      if (CgmSourceRegistry.byId(id) == null) continue;
      if (!out.contains(id)) out.add(id);
    }
    return out;
  }

  /// Čistá funkce: co má hlavní obrazovka ukázat.
  static CgmPriorityPromptMode decide({
    required CgmSourcePreference preference,
    required Iterable<String> freshSourceIds,
    DateTime? snoozedUntil,
    required DateTime now,
  }) {
    if (!preference.isLatest) return CgmPriorityPromptMode.hidden;
    if (knownSources(freshSourceIds).length < 2) {
      return CgmPriorityPromptMode.hidden;
    }
    if (snoozedUntil != null && now.isBefore(snoozedUntil)) {
      return CgmPriorityPromptMode.reminder;
    }
    return CgmPriorityPromptMode.ask;
  }

  /// Do kdy je výzva odložená (`null` = není). Fail-safe: chyba ⇒ `null`
  /// (radši se zeptat znovu, než mlčet).
  static DateTime? loadSnoozedUntil(SharedPreferences prefs) {
    try {
      final ms = prefs.getInt(prefSnoozeUntilKey);
      if (ms == null || ms <= 0) return null;
      return DateTime.fromMillisecondsSinceEpoch(ms);
    } catch (_) {
      return null;
    }
  }

  /// „Později" ⇒ klid na [snoozeFor].
  static Future<void> snooze(SharedPreferences prefs, {DateTime? now}) async {
    final until = (now ?? DateTime.now()).add(snoozeFor);
    await prefs.setInt(prefSnoozeUntilKey, until.millisecondsSinceEpoch);
  }

  /// Volba senzoru ⇒ uloží prioritu STEJNĚ jako Nastavení
  /// (`cgm_source_priority_section.dart` → [CgmSourcePreference.save]).
  /// Vrací uloženou preferenci (pro zrcadlení na server).
  static Future<CgmSourcePreference> choose(
    SharedPreferences prefs,
    String sourceId,
  ) async {
    final next = CgmSourcePreference(
      mode: CgmPriorityMode.prefer,
      preferredId: sourceId,
    );
    await next.save(prefs);
    await prefs.remove(prefSnoozeUntilKey);
    return next;
  }
}

// ─── Arbitráž ─────────────────────────────────────────────────────────────

/// Řádek glykémie, jak ho arbitráž potřebuje. Drift `GlucoseReadingRow`
/// tenhle tvar splňuje strukturálně; adaptér je [CgmSourceSelector.candidates].
class CgmRowLike {
  const CgmRowLike({
    required this.source,
    required this.value,
    required this.timestamp,
    this.isCalibration = false,
  });

  final String source;
  final double value;
  final DateTime timestamp;
  final bool isCalibration;
}

class CgmSourceSelector {
  const CgmSourceSelector._();

  /// Nejnovější čtení KAŽDÉHO zdroje z registru.
  ///
  /// Vynechává ruční zadání (`manual`), kalibrace a neznámé zdroje — nejsou to
  /// průběžná měření senzoru a nemá smysl mezi nimi a CGM arbitrovat.
  static List<CgmCandidate> candidates(Iterable<CgmRowLike> rows) {
    final best = <String, CgmCandidate>{};
    for (final r in rows) {
      if (r.isCalibration) continue;
      final descriptor = CgmSourceRegistry.forSourceValue(r.source);
      if (descriptor == null) continue;
      final cur = best[descriptor.id];
      if (cur == null || r.timestamp.isAfter(cur.timestamp)) {
        best[descriptor.id] = CgmCandidate(
          sourceId: descriptor.id,
          label: descriptor.label,
          value: r.value,
          timestamp: r.timestamp,
          rawSource: r.source,
        );
      }
    }
    // Stabilní pořadí podle registru, ať UI neposkakuje.
    final order = <String, int>{
      for (var i = 0; i < CgmSourceRegistry.catalog.length; i++)
        CgmSourceRegistry.catalog[i].id: i,
    };
    final out = best.values.toList()
      ..sort(
        (a, b) => (order[a.sourceId] ?? 99).compareTo(order[b.sourceId] ?? 99),
      );
    return out;
  }

  /// JEDINÉ místo, kde se rozhoduje „která hodnota je ta aktuální".
  ///
  /// * [CgmPriorityMode.latest] (výchozí) → nejnovější razítko vyhrává, tedy
  ///   **beze změny oproti dnešku**.
  /// * [CgmPriorityMode.prefer] → vyhrává preferovaný zdroj, i když má STARŠÍ
  ///   hodnotu. Když od něj nepřišlo nic za [kCgmPreferredStaleAfter] (senzor
  ///   sundaný, integrace odhlášená, výpadek), spadne se na nejnovější
  ///   dostupnou hodnotu a nastaví se `fellBack` — uživatel se NIKDY nedostane
  ///   do stavu „nemám hodnotu, protože preferovaný zdroj mlčí".
  ///
  /// 🔁 K2-1 (25. 9. 2026): alarmová cesta tenhle výběr POUŽÍVÁ — ale přes
  /// [selectForAlarm], ne napřímo (viz hlavička souboru).
  static CgmSelection select(
    Iterable<CgmRowLike> rows, {
    CgmSourcePreference preference = CgmSourcePreference.defaults,
    DateTime? now,
  }) {
    final at = now ?? DateTime.now();
    final per = candidates(rows);
    if (per.isEmpty) return CgmSelection.empty;

    var chosen = per.first;
    for (final c in per) {
      if (c.timestamp.isAfter(chosen.timestamp)) chosen = c;
    }
    var fellBack = false;
    String? fellBackFrom;

    if (!preference.isLatest) {
      CgmCandidate? wanted;
      for (final c in per) {
        if (c.sourceId == preference.preferredId) wanted = c;
      }
      // Záporné stáří = razítko z budoucnosti (posunuté hodiny zařízení).
      // Duration porovnání to zvládne samo — takový zdroj je „čerstvý", což je
      // správně: není to výpadek a nemá smysl kvůli tomu přepínat zdroj.
      if (wanted != null &&
          at.difference(wanted.timestamp) <= kCgmPreferredStaleAfter) {
        chosen = wanted;
      } else {
        // Preferovaný zdroj chybí nebo je zastaralý → NEBLOKUJ, vezmi druhý.
        fellBack = true;
        fellBackFrom = preference.preferredId;
      }
    }

    return CgmSelection(
      chosen: chosen,
      perSource: per,
      fellBack: fellBack,
      fellBackFrom: fellBackFrom,
      discrepancy: detectDiscrepancy(per, now: at),
    );
  }

  /// 🚨 VÝBĚR PRO ALARMY — K2-1 / K3-1 (25. 9. 2026).
  ///
  /// *„pokud mám data ze dvou CGM → beru ten s prioritou na všechno včetně
  /// alarmů"* (majitel, K2-1).
  ///
  /// Zdroj se vybírá ⛔ ŽÁDNOU vlastní logikou — deleguje se na [select]
  /// (tentýž výběr, jaký ukazuje obrazovka), takže alarm a displej se
  /// nemůžou rozejít. Navíc se vrací celá řada vybraného zdroje (trend
  /// „3 proti 3" a predikce ji potřebují) — ⛔ nikdy body druhého senzoru.
  ///
  /// * režim „nejnovější" ⇒ zdroj s nejnovějším razítkem (jako obrazovka);
  ///   🆕 O1 → c: mají-li čerstvá data ≥ 2 známé senzory, navíc
  ///   [CgmAlarmSelection.evaluatesAll] ⇒ alarmuje KAŽDÝ čerstvý senzor,
  /// * prioritní zdroj s bodem ≤ [kCgmPreferredStaleAfter] ⇒ prioritní, i
  ///   když druhý ukazuje nižší číslo (⚠️ vědomý důsledek DK2),
  /// * prioritní mlčí > 15 min ⇒ druhý senzor, `fellBack = true` (K3-1),
  /// * data jen z jednoho senzoru ⇒ ten jeden, bez ohledu na prioritu.
  ///
  /// Používá ho `BackgroundCgmService._bgSyncCGM` (prahy, trend, predikce)
  /// a balík V1-B v pollerech popředí.
  static CgmAlarmSelection selectForAlarm(
    Iterable<CgmRowLike> rows, {
    CgmSourcePreference preference = CgmSourcePreference.defaults,
    DateTime? now,
  }) {
    final at = now ?? DateTime.now();
    // 🔴 V1-REVIZE N1 (25. 9. 2026): bod s časem „z budoucnosti" (hodiny
    // telefonu jdou pozadu, chyba zóny na serveru) by vyhrál jako nejnovější,
    // brána `isNewReadingTimestamp` by ho pak zahodila — a v tom cyklu by se
    // nevyhodnotil ŽÁDNÝ zdroj (při chybě zóny +1 h hodinu bez alarmu).
    // ⇒ Takové body do výběru pro alarm vůbec nepustit. Tolerance 2 min je
    // táž jako u predikce (`freshSeriesForPrediction`) a u LLU cesty.
    final limitBudoucnosti = at.add(const Duration(minutes: 2));
    final all = <CgmRowLike>[
      for (final r in rows)
        if (!r.timestamp.isAfter(limitBudoucnosti)) r,
    ];
    final screen = select(all, preference: preference, now: at);
    final chosen = screen.chosen;
    if (chosen == null) {
      // Žádný řádek z registru (jen `server`/`mock`/ruční…). Vrať celou
      // řadu bez zdroje — volající ji vyhodnotí jako dřív pod `_legacy`.
      final legacy = <CgmRowLike>[
        for (final r in all)
          if (!r.isCalibration) r,
      ];
      legacy.sort((a, b) => b.timestamp.compareTo(a.timestamp));
      return CgmAlarmSelection(series: legacy);
    }

    // Řady per zdroj (jen body TOHO zdroje). Týž bod může přijít dvakrát
    // (LLU i server) — v řadě jen jednou, jinak by trend „3 proti 3"
    // počítal s nulovou roztečí.
    final bySource = _seriesBySource(all);
    final series = bySource[chosen.sourceId] ?? const <CgmRowLike>[];

    // 🆕 O1 → c (25. 9. 2026, majitel *„jednoznačně C"*): priorita NENÍ
    // nastavená a čerstvá data mají ≥ 2 známé senzory ⇒ alarmy hlídají
    // VŠECHNY čerstvé senzory (každý přes svou bránu, jako před V1).
    // Výjimka DK2 („neprioritní nealarmuje") platí jen s NASTAVENOU
    // prioritou — bez ní by hypo viditelná jen na Dexcomu tiše propadla.
    // Jen jeden čerstvý ⇒ ten jeden (DK2 bod 3, beze změny).
    var fresh = const <String, List<CgmRowLike>>{};
    if (preference.isLatest) {
      final f = <String, List<CgmRowLike>>{
        for (final e in bySource.entries)
          if (e.value.isNotEmpty &&
              at.difference(e.value.first.timestamp) <=
                  kCgmPreferredStaleAfter)
            e.key: e.value,
      };
      if (f.length >= 2) fresh = f;
    }

    // `select` hlásí fellBack i tehdy, když nejnovější dostupný bod je
    // pořád z prioritního (jen starý). Pro alarm je „ustoupeno" jen tehdy,
    // když se opravdu alarmuje podle JINÉHO senzoru.
    final fellBack = screen.fellBack &&
        !preference.isLatest &&
        chosen.sourceId != preference.preferredId;
    return CgmAlarmSelection(
      sourceId: chosen.sourceId,
      series: series,
      fellBack: fellBack,
      fellBackFrom: fellBack ? preference.preferredId : null,
      freshSeriesBySource: fresh,
    );
  }

  /// Řady KAŽDÉHO známého zdroje zvlášť: bez kalibrací, bez duplicit
  /// razítka, newest-first. ⛔ Nikdy nemíchá dva senzory.
  static Map<String, List<CgmRowLike>> _seriesBySource(
    Iterable<CgmRowLike> rows,
  ) {
    final seen = <String, Set<int>>{};
    final out = <String, List<CgmRowLike>>{};
    for (final r in rows) {
      if (r.isCalibration) continue;
      final id = CgmSourceRegistry.forSourceValue(r.source)?.id;
      if (id == null) continue;
      if (!(seen[id] ??= <int>{}).add(r.timestamp.millisecondsSinceEpoch)) {
        continue;
      }
      (out[id] ??= <CgmRowLike>[]).add(r);
    }
    for (final s in out.values) {
      s.sort((a, b) => b.timestamp.compareTo(a.timestamp));
    }
    return out;
  }

  /// Odporují si dva ČERSTVÉ zdroje víc, než se dá vysvětlit šumem?
  ///
  /// Vrací nejvýraznější rozpor, nebo `null`. Musí platit VŠECHNO:
  ///   1. obě hodnoty čerstvé (≤ [kCgmSourceFreshness]),
  ///   2. měřené blízko sebe (≤ [kCgmDiscrepancyPairWindow]) — jinak rozdíl
  ///      vysvětluje pohyb glykémie, ne neshoda senzorů,
  ///   3. rozdíl ≥ max([kCgmDiscrepancyFloorMmol],
  ///      [kCgmDiscrepancyRelative] × nižší hodnota).
  static CgmDiscrepancy? detectDiscrepancy(
    List<CgmCandidate> perSource, {
    DateTime? now,
  }) {
    final at = now ?? DateTime.now();
    final fresh = perSource.where((c) {
      final age = at.difference(c.timestamp);
      // Horní mez = čerstvost; dolní mez odmítne divoce budoucí razítka
      // (rozbité hodiny), která by dělala falešné rozpory.
      return age <= kCgmSourceFreshness && age >= const Duration(minutes: -2);
    }).toList();
    if (fresh.length < 2) return null;

    CgmDiscrepancy? worst;
    for (var i = 0; i < fresh.length; i++) {
      for (var j = i + 1; j < fresh.length; j++) {
        final a = fresh[i];
        final b = fresh[j];
        if (a.timestamp.difference(b.timestamp).abs() >
            kCgmDiscrepancyPairWindow) {
          continue;
        }
        final higher = a.value >= b.value ? a : b;
        final lower = a.value >= b.value ? b : a;
        final delta = higher.value - lower.value;
        final threshold = math.max(
          kCgmDiscrepancyFloorMmol,
          kCgmDiscrepancyRelative * lower.value,
        );
        if (delta >= threshold && (worst == null || delta > worst.delta)) {
          worst = CgmDiscrepancy(higher: higher, lower: lower);
        }
      }
    }
    return worst;
  }
}
