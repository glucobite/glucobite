import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/data/models/health_connect_data.dart';

export 'package:mobile/data/models/health_connect_data.dart'
    show HcReadGroup;

/// Načtení JEDNOHO dne z Health Connectu. `null` = nepodařilo se.
typedef HcDayFetcher = Future<HealthConnectData?> Function(DateTime day);

/// Odeslání denního souhrnu na server. `true` = server to vzal.
typedef HcDailyUploader = Future<bool> Function(HealthConnectData data);

/// Odeslání časové řady tepu. Best-effort — selhání ⛔ neruší denní souhrn.
typedef HcHrUploader = Future<bool> Function(List<HRDataPoint> points);

/// Nese den z Health Connectu aspoň JEDEN údaj? (M14, V4-E)
///
/// ⭐ Naměřená `0` kroků JE údaj (výsledek) — `null` všude je neznalost.
/// Prázdný den se při doplňování neposílá a marker přes něj nepřeskočí.
bool hcDayHasAnyMeasurement(HealthConnectData d) =>
    d.steps != null ||
    d.restingHeartRate != null ||
    d.avgHeartRate != null ||
    d.avgSpo2 != null ||
    d.calories != null ||
    d.sleepDurationSeconds != null ||
    d.deepSleepSeconds != null ||
    d.remSleepSeconds != null ||
    d.lightSleepSeconds != null ||
    d.hrTimeline.isNotEmpty;

// ⭐ PA-1 (28. 10. 2026): selhané skupiny čtení jsou POLEM modelu
// `HealthConnectData.readFailed` (dřív `Expando` — model tehdy nepatřil do
// balíku PA-P2). [HcReadGroup] žije v modelu, tady se re-exportuje.

/// Které skupiny se při čtení dne NEPODAŘILO přečíst (PA-P2).
/// Prázdná množina = všechno se přečetlo (nebo data nepřišla z HC čtení).
Set<HcReadGroup> hcReadFailures(HealthConnectData d) => d.readFailed;

/// Vrátí kopii [d] se selhanými skupinami čtení [failed] (PA-1: ⭐ kopie,
/// ne tentýž objekt — volající vždy bere návratovou hodnotu).
HealthConnectData hcWithReadFailures(
  HealthConnectData d,
  Set<HcReadGroup> failed,
) =>
    d.withReadFailed(failed);

/// Proč se sync neprovedl (nebo co udělal). Jen pro logy a testy.
enum HcSyncOutcome {
  /// Odešlo se aspoň něco.
  synced,

  /// Brzda — od posledního úspěchu neuplynul dost dlouhý interval.
  throttled,

  /// Předchozí běh ještě nedoběhl.
  alreadyRunning,

  /// Health Connect nevrátil data (chybí oprávnění, pojistka po pádu, chyba).
  noData,

  /// Data byla, ale server je nepřijal.
  uploadFailed,
}

/// ⭐ Health Connect → server, spouštěno PROBUZENÍM APPKY DO POPŘEDÍ.
///
/// ─── PROČ TOHLE VZNIKLO (2026-09-07) ────────────────────────────────────────
///
/// `syncDailyToServer()` volala do té doby **jediná obrazovka** (Garmin/Zdraví)
/// a jen když ji uživatel otevřel a stáhl prstem dolů. Kdo tu obrazovku
/// nenavštívil, neposlal z Health Connectu ⛔ NIC — na dohledu proto svítilo
/// „Health Connect před 149,8 h", přestože hodinky celou dobu měřily.
///
/// ─── ⛔ TVRDÉ OMEZENÍ: JEN POPŘEDÍ ──────────────────────────────────────────
///
/// Balíček `health` volá Health Connect z Kotlinu **bez try/catch**
/// (`HealthDataOperations.kt`) ⇒ nativní chyba ⛔ SHODÍ CELÝ PROCES — a v tom
/// procesu běží monitorovací služba, na které visí **hypo alarm**.
/// Proto se HC volá výhradně z UI isolate (`HealthConnectService._isUiIsolate`
/// + pojistka po pádu) a tahle služba se ⛔ NESMÍ zavěsit na WorkManager,
/// monitorovací smyčku ani na cokoli, co běží mimo popředí.
/// ⛔ Ze stejného důvodu se ⛔ NEŽÁDÁ `READ_HEALTH_DATA_IN_BACKGROUND`.
/// (Tohle platí pro TUTO službu a balíček `health`. Výjimka SYAI-HC
/// 11. 11. 2026, majitel: glykémii Syai čte na pozadí VLASTNÍ nativní
/// `SyaiHealthConnect.kt` přímo přes AndroidX, celý v try/catch(Throwable),
/// bez balíčku `health` ⇒ to riziko pádu procesu nenese. Oprávnění na pozadí
/// žádá jen karta Syai.)
///
/// ─── KOLIK HISTORIE HEALTH CONNECT VŮBEC DÁ (ověřeno v dokumentaci) ─────────
///
/// „30 dní" ⛔ NENÍ retence úložiště, ale **omezení ČTENÍ pro appku, která data
/// nezapsala**:
///   * výchozí strop = **30 dní PŘED okamžikem, kdy bylo oprávnění poprvé
///     uděleno** — je to KOTVA, ⛔ ne klouzavé okno; od té kotvy dál je čitelné
///     všechno, co v úložišti je,
///   * Android 14+: na ČTENÍ VLASTNÍCH zapsaných dat žádný historický strop
///     není; 30 dní platí na data ostatních aplikací (Garmin, Samsung…),
///     Android ≤ 13: 30 dní na cokoli,
///   * strop zvedá až `PERMISSION_READ_HEALTH_DATA_HISTORY` — ⛔ nežádáme ho,
///     nepotřebujeme ho,
///   * odinstalace appky kotvu resetuje (po reinstalaci zase jen 30 dní zpět),
///   * jak dlouho data drží samo úložiště, ⛔ neurčuje Google, ale UŽIVATEL
///     (Health Connect → Správa dat → Automatické mazání; dokud si ho nezapne,
///     nemaže se nic).
/// ⇒ Pro nás: cokoli do 30 dnů zpět je bezpečně čitelné. Strop [maxBackfillDays]
///    je tedy naše volba, ⛔ ne limit platformy.
///
/// ─── CO TO DĚLÁ ────────────────────────────────────────────────────────────
///
///   1. **DNEŠEK** — při každém probuzení do popředí, nejvýš 1× za
///      [todayInterval]. Denní souhrn na serveru je UPSERT přes `(user, date)`
///      a slučuje se `COALESCE`em (nová `null` hodnota nic nepřepíše), takže
///      opakované poslání téhož dne je ⭐ idempotentní a jen zpřesňuje.
///   2. **DOPLNĚNÍ MEZER** — nejvýš 1× za [backfillInterval] projde uzavřené
///      dny od posledního doplněného (včetně) až po VČEREJŠEK, max
///      [maxBackfillDays] dozadu.
///      ⭐ „Včetně" je schválně: Garmin dopisuje noční spánek až ráno, takže
///      včerejšek se ještě jednou přepošle a doplní se, co dorazilo pozdě.
///      ⭐ Den bez jediného údaje (možná selhané čtení, M14) se neposílá
///      a marker se od něj neposune — zkusí se znovu (viz `_maybeBackfill`).
///      ⭐ Den s částečně selhaným čtením (PA-P2, [hcReadFailures]) se pošle
///      (selhané hodnoty jsou `null`), ale marker se od něj taky neposune.
///      Obojí nejvýš [prazdnyDenPokusu]× (O-V4O-1).
///
///   3. **ŘADA TEPU** — posílá se za dnešek I za každý doplněný den, po
///      dávkách nejvýš [hrBatchSize] bodů (serverové schéma
///      `HRBatchCreate.points` má strop 2000; jeden den po minutě = ~1440,
///      ale hodinky umí i hustěji a jeden den se do 2000 vejde „jen tak tak").
///      Do 23. 9. 2026 se řada posílala ⛔ JEN za dnešek — po dni bez otevření
///      appky se souhrn doplnil, ale v grafu tepu zůstala díra napořád.
///      ⭐ Řada je BONUS: její selhání ⛔ nesmí shodit denní souhrn ani zastavit
///      doplňování (souhrn už na serveru je, marker patří souhrnům). Server
///      ukládá body podle `timestamp` s `ON CONFLICT DO NOTHING`, takže
///      opakované poslání včerejška (viz bod 2) je idempotentní.
class HealthConnectForegroundSync {
  HealthConnectForegroundSync({
    required HcDayFetcher fetchDay,
    required HcDailyUploader uploadDaily,
    required HcHrUploader uploadHr,
    DateTime Function()? clock,
    this.todayInterval = defaultTodayInterval,
    this.backfillInterval = defaultBackfillInterval,
    this.maxBackfillDays = defaultMaxBackfillDays,
    this.pollInterval = defaultPollInterval,
    this.hrBatchSize = defaultHrBatchSize,
  })  : assert(hrBatchSize > 0, 'dávka řady tepu musí být kladná'),
        _fetchDay = fetchDay,
        _uploadDaily = uploadDaily,
        _uploadHr = uploadHr,
        _clock = clock ?? DateTime.now;

  // ─── Zvolené kadence a PROČ zrovna tyhle ──────────────────────────────────
  //
  // ⛔ Ani jedno číslo není opsané odjinud (⛔ NE 15min práh staré CGM hodnoty,
  //    ⛔ NE 5min perioda `SyncService`, ⛔ NE 30min TTL cache Health Connectu).
  //    Spočítáno ze skutečné kadence TĚCHTO dat a z toho, kdo je čte.

  /// Brzda pro dnešek.
  ///
  /// PROČ 20 minut:
  ///   * posíláme **denní agregát** (kroky, kalorie, spánek, průměrný a klidový
  ///     tep, SpO2). Spánek se zapíše 1× za noc; kroky Health Connect dávkuje
  ///     „ne častěji než 1× za minutu"; Garmin do HC dolije, až se hodinky
  ///     spojí s telefonem — tedy v řádu minut až desítek minut. ⇒ Častěji než
  ///     ~20 min prakticky ⛔ není co nového poslat.
  ///   * ČTENÁŘ toho čísla je ukazatel „Health Connect před X h" na dohledu —
  ///     jeho rozlišení jsou HODINY. 20 min je hluboko pod ním.
  ///   * MAJITEL appku otevírá několikrát denně (zapisuje si každé jídlo)
  ///     ⇒ při téhle brzdě odejdou data typicky 5–10× denně, rozprostřeně.
  ///   * CENA v nejhorším případě (appka celý den v popředí): 3 čtení/h, tj.
  ///     ~72 čtení HC a ~72 idempotentních UPSERTů za den. Zanedbatelné.
  static const Duration defaultTodayInterval = Duration(minutes: 20);

  /// Jak často tiká časovač, když je appka v popředí.
  ///
  /// PROČ 10 minut = polovina [defaultTodayInterval]: tik je skoro vždycky jen
  /// přečtení jednoho čísla ze SharedPreferences (brzda ho zahodí). Kratší
  /// perioda než brzda je schválně — kdyby se rovnaly, ⛔ milisekundový posun
  /// by každý druhý tik zahodil a skutečná kadence by vyšla 40 min místo 20.
  static const Duration defaultPollInterval = Duration(minutes: 10);

  /// Brzda pro doplňování mezer.
  ///
  /// PROČ 6 hodin: doplňují se UZAVŘENÉ dny, a ty se po půlnoci mění už jen
  /// tím, co dopíše Garmin se zpožděním (typicky ranní zápis nočního spánku).
  /// 4 pokusy denně to spolehlivě chytnou. V ustáleném stavu (žádná mezera)
  /// stojí jeden pokus JEDNO čtení HC (přeposlání včerejška).
  static const Duration defaultBackfillInterval = Duration(hours: 6);

  /// Kolik uzavřených dnů maximálně dopočítat v jednom běhu.
  ///
  /// PROČ 7: Health Connect by dal ~30 dnů (viz hlavička), ale cílem je
  /// SPOJITOST, ⛔ ne archeologie. Týden pokryje i „appku jsem týden neotevřel"
  /// a zároveň zastropuje nejhorší případ na 7 čtení HC — což je ta ⚠️ riziková
  /// nativní cesta, kterou nechceme protáčet víc, než je nutné.
  static const int defaultMaxBackfillDays = 7;

  /// ⭐ O-V4O-1 → B (majitel 26. 9. 2026 „dle doporučení"): po kolika
  /// PRÁZDNÝCH čteních (1× za [backfillInterval] ⇒ 3 × 6 h ≈ 18 h) se den
  /// bere jako opravdu prázdný a marker přes něj smí jít dál. Vědomá cena:
  /// data, která by do HC dorazila až potom, se za ten den sama nedoplní.
  static const int prazdnyDenPokusu = 3;

  /// Nejvíc bodů řady tepu v JEDNÉ dávce na server.
  ///
  /// PROČ 2000: je to strop serverového schématu (`HRBatchCreate.points`,
  /// `max_length=2000`, `backend/schemas/health_connect.py`). Větší dávka
  /// vrátí 422 a ⛔ neuloží se NIC z ní. Kdo strop na serveru mění, mění i
  /// tohle číslo — hlídá to test.
  static const int defaultHrBatchSize = 2000;

  final HcDayFetcher _fetchDay;
  final HcDailyUploader _uploadDaily;
  final HcHrUploader _uploadHr;
  final DateTime Function() _clock;

  final Duration todayInterval;
  final Duration backfillInterval;
  final Duration pollInterval;
  final int maxBackfillDays;
  final int hrBatchSize;

  Timer? _timer;
  bool _running = false;

  /// Běží periodický časovač popředí?
  @visibleForTesting
  bool get isPolling => _timer != null;

  /// ⭐ Appka je v popředí: hned zkus (brzda rozhodne) a nasaď časovač.
  /// ⚠️ Nic tu ⛔ NEBLOKUJE — voláme fire-and-forget, start appky se nezdrží.
  void onForeground() {
    unawaited(maybeSync());
    _timer ??= Timer.periodic(pollInterval, (_) => unawaited(maybeSync()));
  }

  /// Appka jde na pozadí → časovač pryč. ⛔ Z pozadí se HC nevolá.
  void onBackground() {
    _timer?.cancel();
    _timer = null;
  }

  /// Zruší časovač (test/logout).
  void dispose() => onBackground();

  /// Provede sync, pokud je na řadě. ⛔ Nikdy nevyhazuje.
  Future<HcSyncOutcome> maybeSync({bool force = false}) async {
    if (_running) return HcSyncOutcome.alreadyRunning;
    _running = true;
    try {
      return await _run(force: force);
    } catch (e) {
      debugPrint('[HC-FG] sync selhal: $e');
      return HcSyncOutcome.noData;
    } finally {
      _running = false;
    }
  }

  Future<HcSyncOutcome> _run({required bool force}) async {
    final SharedPreferences prefs;
    try {
      prefs = await SharedPreferences.getInstance();
    } catch (e) {
      debugPrint('[HC-FG] SharedPreferences nedostupné: $e');
      return HcSyncOutcome.noData;
    }

    final now = _clock();
    if (!force && !_due(prefs, PrefKeys.hcForegroundLastSyncAt, todayInterval, now)) {
      return HcSyncOutcome.throttled;
    }

    final today = _dayOf(now);
    final data = await _fetchDay(today);
    if (data == null) {
      debugPrint('[HC-FG] dnešek: Health Connect nedal data');
      return HcSyncOutcome.noData;
    }
    // 🟡 RUN5-NAL N19 (31. 10. 2026, DK11): den bez JEDINÉ hodnoty (typicky
    // telefon bez oprávnění Health Connectu — každá skupina selže ⇒ samé
    // `null`) se ⛔ neposílá. Dřív odešel prázdný den a report pak nabízel
    // „Health Connect — 1 den s daty" u účtu, který HC nikdy nepovolil.
    // Stejné pravidlo jako doplňování starších dnů (`hcDayHasAnyMeasurement`).
    if (!hcDayHasAnyMeasurement(data)) {
      debugPrint('[HC-FG] dnešek: žádná hodnota (bez oprávnění?) ⇒ neodesláno');
      return HcSyncOutcome.noData;
    }

    final ok = await _uploadDaily(data);
    if (!ok) {
      // ⛔ Neposouvej brzdu — při příštím probuzení se to má zkusit znovu.
      debugPrint('[HC-FG] dnešek: server souhrn nepřijal');
      return HcSyncOutcome.uploadFailed;
    }
    await prefs.setInt(
        PrefKeys.hcForegroundLastSyncAt, now.millisecondsSinceEpoch,);

    // Řada tepu je bonus — její selhání ⛔ nesmí shodit celý sync.
    await _uploadHrPaged(data.hrTimeline, label: 'dnešek');

    await _maybeBackfill(prefs, now: now, force: force);
    return HcSyncOutcome.synced;
  }

  /// Pošle řadu tepu po dávkách nejvýš [hrBatchSize] bodů. ⛔ Nikdy nevyhazuje.
  ///
  /// Vrací `true`, když odešly VŠECHNY dávky (prázdná řada = `true`, není co
  /// posílat). Při první neúspěšné dávce (server odmítl / výjimka) se zbytek
  /// ⛔ NEPOSÍLÁ — server zrovna nebere a mlátit do něj dalšími dávkami nic
  /// nespraví; při příštím běhu se řada pošle celá znovu (server má
  /// `ON CONFLICT DO NOTHING`, takže už uložené body jen přeskočí).
  ///
  /// ⚠️ Volající NESMÍ na výsledku zavěsit denní souhrn ani marker doplnění —
  /// řada tepu je bonus, ne podmínka.
  Future<bool> _uploadHrPaged(
    List<HRDataPoint> points, {
    required String label,
  }) async {
    if (points.isEmpty) return true;
    final total = points.length;
    var sent = 0;
    for (var start = 0; start < total; start += hrBatchSize) {
      final end = start + hrBatchSize < total ? start + hrBatchSize : total;
      final batch = points.sublist(start, end);
      bool ok;
      try {
        ok = await _uploadHr(batch);
      } catch (e) {
        debugPrint('[HC-FG] $label: řada tepu neodešla '
            '(dávka ${start ~/ hrBatchSize + 1}, $sent/$total bodů): $e');
        return false;
      }
      if (!ok) {
        debugPrint('[HC-FG] $label: server řadu tepu nepřijal '
            '(dávka ${start ~/ hrBatchSize + 1}, $sent/$total bodů)');
        return false;
      }
      sent = end;
    }
    return true;
  }

  /// Doplní UZAVŘENÉ dny. Nikdy nevyhazuje; při první nezdařené dávce končí
  /// (⛔ nemá smysl protáčet rizikovou nativní cestu, když zrovna neodpovídá).
  Future<void> _maybeBackfill(
    SharedPreferences prefs, {
    required DateTime now,
    required bool force,
  }) async {
    if (!force && !_due(prefs, PrefKeys.hcLastBackfillAt, backfillInterval, now)) {
      return;
    }
    await prefs.setInt(PrefKeys.hcLastBackfillAt, now.millisecondsSinceEpoch);

    final today = _dayOf(now);
    final yesterday = _dayOf(today.subtract(const Duration(hours: 12)));
    final earliest = _dayOf(
        today.subtract(Duration(days: maxBackfillDays)).add(const Duration(hours: 12)),);

    final markerRaw = prefs.getString(PrefKeys.hcBackfilledThroughDay);
    final marker = markerRaw == null ? null : DateTime.tryParse(markerRaw);
    // ⭐ Poslední doplněný den se posílá ZNOVU (ne `+1 den`): Garmin dopisuje
    // noční spánek až ráno, takže včerejšek bývá po půlnoci ještě neúplný.
    var day = marker == null ? earliest : _dayOf(marker);
    if (day.isBefore(earliest)) day = earliest;

    // ⭐ M14 (audit 2026-09-23, V4-E): PRÁZDNÝ DEN ≠ DOPLNĚNÝ DEN.
    // Nativní čtení v `health` (HealthDataReader.kt) při chybě ⛔ nevrací
    // chybu, ale PRÁZDNÝ seznam. Den, jehož čtení selhalo (HC se restartoval,
    // timeout…), tak vypadal jako „den bez dat" — marker přes něj přeskočil
    // a k tomu dni se už nikdo nevrátil (díra napořád).
    // Teď: den bez jediného údaje se ⛔ neposílá (nic by nepřinesl) a marker
    // se od něj dál ⛔ NEPOSOUVÁ; pozdější dny se ale pošlou (jinak by jeden
    // skutečně prázdný den — hodinky v šuplíku — zablokoval i čerstvá data).
    // Příští doplnění začne znovu od markeru a prázdný den zkusí zas.
    // ⚠️ Cena: dokud je prázdný den v okně [maxBackfillDays], čte se znovu
    // i zbytek týdne — nejvýš těch 7 čtení za [backfillInterval], tedy
    // pořád v dosavadním stropu. Po vypadnutí z okna se na něj přestane čekat.
    //
    // ⭐ O-V4O-1 → B (V5-Z1): prázdné čtení se počítá per den; po
    // [prazdnyDenPokusu] prázdných pokusech je den „opravdu prázdný" ⇒
    // marker ho smí přejít a týden se kvůli němu už znovu nečte.
    //
    // ⭐ PA-P2 (27. 9. 2026): fork `health` už při chybě čtení vrací CHYBU,
    // ⛔ ne prázdný seznam, a služba ji hlásí per skupina (`hcReadFailures`).
    // Den, kde selhala jen ČÁST typů (např. spánek), dřív vypadal jako úplný
    // a marker ho přeskočil. Teď: přečtené hodnoty se pošlou, ale den je
    // „neúplný" — marker stojí a počítá se do téhož stropu jako prázdný den.
    // Selže-li čtení CELÉHO dne, služba vrátí `null` ⇒ smyčka se zastaví
    // (beze změny).
    final pokusy = _nactiPrazdnePokusy(prefs, earliest: earliest);
    try {
      await _doplnDny(
        prefs,
        od: day,
        yesterday: yesterday,
        pokusy: pokusy,
      );
    } finally {
      await _ulozPrazdnePokusy(prefs, pokusy);
    }
  }

  /// Počty prázdných čtení (den → počet). Dny starší než [earliest] se
  /// zahodí (vypadly z okna). Nečitelné ⇒ prázdná mapa (jako dřív).
  Map<String, int> _nactiPrazdnePokusy(
    SharedPreferences prefs, {
    required DateTime earliest,
  }) {
    final out = <String, int>{};
    try {
      final raw = prefs.getString(PrefKeys.hcEmptyDayAttempts);
      if (raw == null || raw.isEmpty) return out;
      final mapa = jsonDecode(raw);
      if (mapa is! Map) return out;
      final hranice = _isoDay(earliest);
      for (final e in mapa.entries) {
        final den = e.key;
        final pocet = e.value;
        if (den is! String || pocet is! int) continue;
        if (den.compareTo(hranice) < 0) continue;
        out[den] = pocet;
      }
    } catch (e) {
      debugPrint('[HC-FG] počty prázdných dnů nejdou přečíst: $e');
    }
    return out;
  }

  Future<void> _ulozPrazdnePokusy(
    SharedPreferences prefs,
    Map<String, int> pokusy,
  ) async {
    try {
      if (pokusy.isEmpty) {
        await prefs.remove(PrefKeys.hcEmptyDayAttempts);
      } else {
        await prefs.setString(PrefKeys.hcEmptyDayAttempts, jsonEncode(pokusy));
      }
    } catch (e) {
      debugPrint('[HC-FG] počty prázdných dnů nejdou uložit: $e');
    }
  }

  Future<void> _doplnDny(
    SharedPreferences prefs, {
    required DateTime od,
    required DateTime yesterday,
    required Map<String, int> pokusy,
  }) async {
    var day = od;
    var markerHeld = false;
    while (!day.isAfter(yesterday)) {
      final data = await _fetchDay(day);
      if (data == null) {
        debugPrint('[HC-FG] doplnění se zastavilo na $day (HC nedal data)');
        return;
      }
      final iso = _isoDay(day);
      final maUdaj = hcDayHasAnyMeasurement(data);
      // ⭐ PA-P2: skupiny, jejichž čtení SELHALO (výjimka v nativní vrstvě).
      // Jejich hodnoty jsou v `data` už `null` (neznámo) — ⛔ nikdy 0.
      final selhalo = hcReadFailures(data);

      if (maUdaj) {
        // Pošle se, co se přečetlo — i u částečně selhaného dne. Server
        // slučuje přes COALESCE ⇒ `null` za selhanou skupinu nic nepřepíše
        // a nic se nepošle jako 0 (to hlídá `parseData`).
        if (!await _uploadDaily(data)) {
          debugPrint('[HC-FG] doplnění se zastavilo na $day (server odmítl)');
          return;
        }
        // Řada tepu za doplněný den (stránkovaně). ⭐ Souhrn už je na
        // serveru, proto marker nezávisí na řadě — a smyčka jede dál.
        // Poslední doplněný den se příště pošle znovu (viz výše), takže
        // včerejší řada dostane další pokus; u starších dnů je řada
        // best-effort.
        await _uploadHrPaged(data.hrTimeline, label: 'doplnění $iso');
      }

      if (maUdaj && selhalo.isEmpty) {
        // Úplný den ⇒ počítadlo pryč, marker smí dál.
        pokusy.remove(iso);
        if (!markerHeld) {
          await prefs.setString(PrefKeys.hcBackfilledThroughDay, iso);
        }
      } else {
        // ⭐ Den PRÁZDNÝ (M14) nebo ČÁSTEČNĚ SELHANÝ (PA-P2) ⇒ neúplný.
        // Oba sdílí strop O-V4O-1 ([prazdnyDenPokusu]), ať se to nezacyklí:
        // i čtení, které selže pokaždé (vadný záznam v HC), po 3 pokusech
        // (≈ 18 h) marker pustí. Do té doby marker stojí a den se zkusí znovu.
        final pocet = (pokusy[iso] ?? 0) + 1;
        pokusy[iso] = pocet;
        final proc = maUdaj
            ? 'čtení selhalo: ${selhalo.map((g) => g.name).join(', ')}'
            : 'prázdný (nevíme, jestli selhalo čtení)';
        if (pocet >= prazdnyDenPokusu) {
          // ⭐ O-V4O-1 B: po 3 neúplných čteních se den bere jako hotový ⇒
          // marker ho smí přejít (když ho nedrží dřívější den).
          debugPrint('[HC-FG] doplnění: $day neúplný už $pocet× ($proc) — '
              'marker ho přejde');
          if (!markerHeld) {
            await prefs.setString(PrefKeys.hcBackfilledThroughDay, iso);
          }
        } else {
          debugPrint('[HC-FG] doplnění: $day neúplný ($pocet×; $proc) — '
              'marker se od něj neposouvá, zkusí se znovu');
          markerHeld = true;
        }
      }
      day = _dayOf(day.add(const Duration(hours: 36)));
    }
  }

  bool _due(
    SharedPreferences prefs,
    String key,
    Duration interval,
    DateTime now,
  ) {
    final lastMs = prefs.getInt(key);
    if (lastMs == null) return true;
    final last = DateTime.fromMillisecondsSinceEpoch(lastMs);
    // Hodiny se mohly posunout dozadu (ruční změna času, cesta) — uložené
    // razítko z budoucnosti ⛔ nesmí sync zablokovat napořád.
    if (last.isAfter(now)) return true;
    return now.difference(last) >= interval;
  }

  /// Půlnoc daného dne. ⚠️ `+36 h` / `−12 h` u volajících je schválně —
  /// obchází letní čas, kdy má den 23 nebo 25 hodin (`+24 h` by v ten den
  /// spadlo o den vedle).
  DateTime _dayOf(DateTime t) => DateTime(t.year, t.month, t.day);

  String _isoDay(DateTime d) => '${d.year.toString().padLeft(4, '0')}-'
      '${d.month.toString().padLeft(2, '0')}-'
      '${d.day.toString().padLeft(2, '0')}';
}
