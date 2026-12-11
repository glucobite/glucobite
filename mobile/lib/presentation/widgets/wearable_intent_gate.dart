// Záměr uživatele u wearable zdrojů (Garmin / Oura / Health Connect) —
// POHLEDOVÁ brána pro karty v přehledu (M-04 / M-05 / M-07, 2026-09-09).
//
// ═════════════════════════════════════════════════════════════════════════
// CO TO JE A CO TO ⛔ NENÍ
// ═════════════════════════════════════════════════════════════════════════
// Server (`GET/PUT /api/v1/data-sources`) drží u každého wearable zdroje
// ZÁMĚR uživatele: `use` („používám") · `dont_use` („nemám to") · `pause`
// („dočasně nehlídat") · `null` („nevyjádřil se"). Tenhle soubor ten záměr
// jen ČTE z lokální cache a překládá ho na rozhodnutí „kreslit / nekreslit /
// kreslit bez varování".
//
// 🔴 ⛔ ZÁMĚR NIKDY NEOVLIVŇUJE ALARMY GLYKÉMIE, IOB/BOLUS ANI CGM SYNC.
//    Je to popisná vrstva pro ZOBRAZENÍ a hlídání *wearables*. Kdo by sem
//    chtěl sáhnout z `background_cgm_service` nebo z bolusové kalkulačky,
//    dělá chybu — tahle třída se do těch modulů ⛔ neimportuje.
//
// 🔴 ⭐ FAIL-OPEN, VŽDY. Když cache není (čerstvá instalace, offline, jiný
//    tvar dat, výjimka SharedPreferences v testu) → [intentFor] vrátí `null`
//    a všichni volající se chovají PŘESNĚ JAKO DNES = jako by uživatel
//    všechno používal. ⛔ Nikdo nesmí přijít o kartu jen proto, že se
//    nestihl načíst záměr.
//
// ═════════════════════════════════════════════════════════════════════════
// ⭐ NÁVAZNOST NA VRSTVU „Moje zdroje dat" (data/remote/data_sources_api_client)
// ═════════════════════════════════════════════════════════════════════════
// Cache plní `DataSourcesApiClient.cacheIntents` po každém úspěšném GET/PUT:
//   • klíč   = `PrefKeys.dataSourceIntentsCache`,
//   • hodnota = JSON mapa `{"garmin":"use","oura":"dont_use",…}`; zdroj, ke
//     kterému se uživatel nevyjádřil (`intent == null`), v mapě NENÍ,
//   • prázdná mapa = „nevíme" (nikdy nestaženo), ⛔ NE „nic nepoužívám".
// Tenhle soubor tu mapu jen ČTE (+ po PUT z wizardu ji ve stejném tvaru
// zapíše, protože wizard posílá `set_by=wizard` a klient B1 to záměrně
// nedělá). Parser je tolerantní i k celému tělu odpovědi serveru
// (`{"sources":[…]}`), kdyby se tvar cache někdy změnil — nerozpoznaný tvar
// = „cache není" = fail-open.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';

/// Klíč cache záměrů v SharedPreferences — jediný zdroj pravdy je
/// [PrefKeys.dataSourceIntentsCache] (zapisuje `DataSourcesApiClient`).
const String kDataSourcesCachePrefKey = PrefKeys.dataSourceIntentsCache;

/// Hodnoty `intent` přesně podle serverového kontraktu
/// (`services/wearable_source_registry.py` → `VALID_INTENTS`). Zrcadlí
/// [DataSourceIntent.wire] z modelu — jediný výčet známých hodnot je tam.
abstract final class WearableIntent {
  static const String use = 'use';
  static const String dontUse = 'dont_use';
  static const String pause = 'pause';

  /// ⭐ SJEDNOCENÝ PŘEKLAD surové hodnoty z cache na známý záměr (2026-09).
  ///
  /// Dřív se dva čtenáři téže cache lišili: `DataSourcesApiClient
  /// .readCachedIntents` neznámé hodnoty zahazoval, tenhle parser je
  /// propouštěl dál. Sjednoceno na variantu **„neznámá hodnota = `null`
  /// (nevyjádřil se)"**, protože je zároveň:
  ///   • TOLERANTNĚJŠÍ — jeden podivný záznam (novější server, ne-řetězec,
  ///     překlep) nezneplatní celou cache ani nic nevyhodí; ostatní klíče se
  ///     čtou dál,
  ///   • BEZPEČNĚJŠÍ — kartu smí schovat / umlčet JEN prokazatelně známé
  ///     `dont_use` / `pause`. Hodnota, které nerozumíme, se nikdy nesmí
  ///     stát důvodem, proč někdo přijde o kartu (`null` = kresli jako
  ///     dnes = fail-open). Stejné pravidlo má model
  ///     ([DataSourceIntent.fromWire]) — „nikdy se z toho nedomýšlí `use`",
  ///     a stejně tak ani `dont_use`.
  static String? normalize(Object? raw) =>
      DataSourceIntent.fromWire(raw)?.wire;
}

/// Tři klíče, o kterých wizard i karty mluví. ⭐ Zdroj pravdy o klíčích je
/// [WearableSourceIds] (zrcadlí serverový registr) — tady se jen vyjmenují.
const List<String> kWearableIntentKeys = <String>[
  WearableSourceIds.garmin,
  WearableSourceIds.oura,
  WearableSourceIds.healthConnect,
];

/// Paměťová kopie cache záměrů + notifikace pro widgety.
///
/// Singleton bez GetIt schválně: používá se i ve widgetech, které běží v
/// testech bez DI (`WearableDailyList`), a ⛔ nesmí být důvodem pádu.
class WearableIntentCache extends ChangeNotifier {
  WearableIntentCache._();

  static final WearableIntentCache instance = WearableIntentCache._();

  /// `key → intent` (hodnota `null` = uživatel se k tomu zdroji nevyjádřil).
  Map<String, String?> _intents = const <String, String?>{};

  /// Byla cache vůbec nalezena a přečtena? `false` = fail-open všude.
  bool _hasCache = false;

  DateTime? _lastReloadAt;
  Future<void>? _inFlight;

  /// Minimální rozestup mezi dvěma čteními z prefs (volá se z `build`).
  static const Duration _reloadThrottle = Duration(seconds: 5);

  bool get hasCache => _hasCache;

  /// ⭐ WST04 (audit 2026-09-23, V4-C): GENERACE CACHE.
  ///
  /// Zvýší se při každém [clear] (odhlášení / přepnutí účtu). Kdo posílá
  /// požadavek, jehož odpověď pak zapíše přes [applyResponse], si generaci
  /// zachytí PŘED požadavkem a předá ji jako `generation:`. Když se mezitím
  /// cache vyčistila, odpověď patří PŘEDCHOZÍMU účtu a ⛔ nezapíše se.
  /// 🪤 Dřív wizard po `await put` zapsal odpověď bez kontroly ⇒ další
  /// přihlášený účet zdědil záměry (skrytou kartu Garminu) účtu předchozího.
  int _generation = 0;

  /// Aktuální generace — zachytit PŘED síťovým požadavkem, viz [applyResponse].
  int get generation => _generation;

  /// Záměr u zdroje, nebo `null` = nevíme / nevyjádřil se → chovej se jako
  /// dnes. 🔴 Jediná otázka, kterou karty smějí pokládat.
  String? intentFor(String sourceKey) =>
      _hasCache ? _intents[sourceKey] : null;

  /// „Nemá to" → karta se nekreslí, nic se neřeší.
  bool isDontUse(String sourceKey) =>
      intentFor(sourceKey) == WearableIntent.dontUse;

  /// „Dočasně nehlídat" → karta zůstává, ale bez červené a bez varování.
  bool isPaused(String sourceKey) =>
      intentFor(sourceKey) == WearableIntent.pause;

  /// Chce uživatel ASPOŇ JEDEN wearable zdroj? Řídí pozvánku „Připojte
  /// hodinky nebo prsten": ta má smysl jen pro někoho, kdo zdroj chce.
  /// Bez cache = `true` (fail-open — pozvánka jako dnes).
  bool get wantsAnyWearable {
    if (!_hasCache) return true;
    return kWearableIntentKeys.any((k) => !isDontUse(k));
  }

  /// Načte cache z prefs. Fail-open: jakákoli výjimka = „cache není".
  /// Souběžná volání sdílejí jeden běh; [force] obejde throttle.
  Future<void> reload({bool force = false}) {
    final running = _inFlight;
    if (running != null) return running;
    final last = _lastReloadAt;
    if (!force &&
        last != null &&
        DateTime.now().difference(last) < _reloadThrottle) {
      return Future<void>.value();
    }
    final f = _reloadImpl().whenComplete(() {
      _inFlight = null;
    });
    _inFlight = f;
    return f;
  }

  Future<void> _reloadImpl() async {
    _lastReloadAt = DateTime.now();
    Map<String, String?>? parsed;
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(kDataSourcesCachePrefKey);
      if (raw != null && raw.isNotEmpty) {
        parsed = parseIntents(jsonDecode(raw));
      }
    } catch (e) {
      // ⛔ Fail-open: v testech bez mocku prefs, při korupci JSONu… nic
      // se netvrdí a karty se kreslí jako dnes.
      debugPrint('[WearableIntent] cache se nepodařilo přečíst: $e');
      parsed = null;
    }
    _apply(parsed);
  }

  /// Uloží odpověď serveru (`GET`/`PUT /data-sources`) do cache a hned
  /// promítne do paměti. Volá wizard po úspěšném PUT (`set_by=wizard`).
  ///
  /// ⭐ Zapisuje se ve STEJNÉM tvaru jako `DataSourcesApiClient.cacheIntents`
  /// (`{key: intent}` bez `null` záměrů), aby oba zapisovatelé byli zaměnitelní
  /// a background čtenář (`readCachedIntents`) nedostal nic neznámého.
  /// 🪤 Zapisuje se JEN tenhle jeden klíč — nikdy celá mapa prefs.
  /// Fail-open: selhání zápisu se jen zaloguje.
  ///
  /// ⭐ WST04: [generation] = hodnota [generation] zachycená PŘED požadavkem.
  /// Liší-li se od dnešní (mezitím proběhl [clear] = jiný účet), odpověď se
  /// ⛔ nezapíše ani do prefs, ani do paměti. `null` = bez kontroly (starší
  /// volající a testy). Vrací `true`, když se odpověď opravdu zapsala.
  Future<bool> applyResponse(Object? responseJson, {int? generation}) async {
    if (generation != null && generation != _generation) {
      debugPrint(
        '[WearableIntent] ⛔ odpověď patří předchozímu účtu — nezapisuji',
      );
      return false;
    }
    final parsed = parseIntents(responseJson);
    if (parsed == null) return false;
    final compact = <String, String>{
      for (final e in parsed.entries)
        if (e.value != null) e.key: e.value!,
    };
    final genAtWrite = _generation;
    try {
      final prefs = await SharedPreferences.getInstance();
      // 🪤 Kontrola i těsně před zápisem: `clear()` mohl proběhnout, zatímco
      // se čekalo na instanci prefs.
      if (genAtWrite != _generation) return false;
      await prefs.setString(kDataSourcesCachePrefKey, jsonEncode(compact));
      if (genAtWrite != _generation) {
        // `clear()` proběhl během zápisu ⇒ cizí záměry z prefs zase pryč.
        await prefs.remove(kDataSourcesCachePrefKey);
        return false;
      }
    } catch (e) {
      debugPrint('[WearableIntent] cache se nepodařilo zapsat: $e');
    }
    if (genAtWrite != _generation) return false;
    _apply(parsed);
    return true;
  }

  void _apply(Map<String, String?>? parsed) {
    final nextHas = parsed != null;
    final next = parsed ?? const <String, String?>{};
    if (nextHas == _hasCache && mapEquals(next, _intents)) return;
    _hasCache = nextHas;
    _intents = Map<String, String?>.unmodifiable(next);
    notifyListeners();
  }

  /// ⭐ W-5 (audit 2026-09): ÚKLID PŘI ODHLÁŠENÍ / PŘEPNUTÍ ÚČTU.
  ///
  /// Cache záměrů je vázaná na ÚČET, ale ležela v prefs + v tomhle singletonu
  /// napříč účty → účet B na stejném telefonu zdědil `dont_use` účtu A a
  /// přišel o Garmin kartu. 🔴 To je v tomhle projektu zakázané: nikdo nesmí
  /// přijít o kartu kvůli cizímu záměru.
  ///
  /// Vymaže PAMĚŤ i KLÍČ v prefs. Pořadí:
  ///   1. paměť → „cache není" (= fail-open všude, HNED, i kdyby prefs
  ///      selhaly),
  ///   2. smaže klíč v prefs (🪤 jen TENHLE klíč — nikdy celou mapu prefs),
  ///   3. 🪤 souběh: čtení z prefs rozběhnuté PŘED smazáním klíče
  ///      (`reload` z `build` brány) by starou hodnotu vrátilo do paměti až
  ///      PO nás = tichá resurekce → počká na něj a paměť vynuluje znovu.
  /// Fail-open: selhání prefs se jen zaloguje; paměť je stejně vyčištěná.
  /// ⛔ Nikdy nehází — volá se z přihlašovací cesty (`auth_repository_impl`),
  ///    kterou nesmí shodit.
  Future<void> clear() async {
    // ⭐ WST04: od teď je každá rozběhnutá odpověď (PUT/GET z wizardu)
    // cizí — [applyResponse] s dřívější generací se nezapíše.
    _generation++;
    _apply(null);
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(kDataSourcesCachePrefKey);
    } catch (e) {
      debugPrint('[WearableIntent] cache se nepodařilo smazat: $e');
    }
    try {
      final running = _inFlight;
      if (running != null) await running;
    } catch (_) {
      // Chybu čtení řeší `_reloadImpl` sám; nás zajímá jen, že doběhlo.
    }
    _apply(null);
    // Throttle pryč: první brána po přihlášení nového účtu má číst hned.
    _lastReloadAt = null;
  }

  /// Jen pro testy: nastaví stav bez prefs.
  @visibleForTesting
  void debugSet(Map<String, String?>? intents) => _apply(intents);

  /// Tolerantní parser. Přijme:
  ///   a) mapu `{"garmin":"use",…}` (= tvar cache `DataSourcesApiClient`),
  ///   b) celé tělo odpovědi serveru `{"sources":[{"key":…,"intent":…},…]}`,
  ///   c) holý seznam `[{"key":…,"intent":…},…]`.
  /// `null` = nerozpoznaný TVAR (= „cache není"). Čistá funkce — testuje se
  /// přímo.
  ///
  /// ⭐ Hodnoty záměru procházejí [WearableIntent.normalize]: neznámá /
  /// ne-řetězcová hodnota u JEDNOHO klíče ⇒ `null` u toho klíče („nevyjádřil
  /// se" = kresli jako dnes), ⛔ NE zahození celé cache (dřív tvar a) při
  /// jediné podivné hodnotě vracel `null` a tvar b)/c) ji propouštěl —
  /// dva různé výsledky pro tutéž věc). Proč zrovna tahle varianta — viz
  /// [WearableIntent.normalize].
  static Map<String, String?>? parseIntents(Object? json) {
    Object? list = json;
    if (json is Map) {
      final sources = json['sources'];
      if (sources is List) {
        list = sources;
      } else {
        // tvar a) — mapa klíč → intent
        final out = <String, String?>{};
        for (final entry in json.entries) {
          final k = entry.key;
          if (k is! String || k.isEmpty) continue;
          out[k] = WearableIntent.normalize(entry.value);
        }
        return out;
      }
    }
    if (list is! List) return null;
    final out = <String, String?>{};
    for (final item in list) {
      if (item is! Map) continue;
      final k = item['key'];
      if (k is! String || k.isEmpty) continue;
      out[k] = WearableIntent.normalize(item['intent']);
    }
    return out;
  }
}

/// Widget, který dostane záměr u [sourceKey] a překreslí se, když se změní.
///
/// [builder] dostává `intent` (`use` / `dont_use` / `pause` / `null`) —
/// `null` = nevíme → 🔴 kresli PŘESNĚ jako dnes.
class WearableIntentGate extends StatefulWidget {
  const WearableIntentGate({
    super.key,
    required this.sourceKey,
    required this.builder,
  });

  final String sourceKey;
  final Widget Function(BuildContext context, String? intent) builder;

  @override
  State<WearableIntentGate> createState() => _WearableIntentGateState();
}

class _WearableIntentGateState extends State<WearableIntentGate> {
  WearableIntentCache get _cache => WearableIntentCache.instance;

  @override
  void initState() {
    super.initState();
    _cache.addListener(_onChanged);
    unawaited(_cache.reload());
  }

  @override
  void dispose() {
    _cache.removeListener(_onChanged);
    super.dispose();
  }

  void _onChanged() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    // Throttlované znovunačtení (≤ 1× za 5 s): dashboard se překresluje
    // často, takže změna z Menu → Zdraví & wearables se sem dostane brzy
    // po návratu, a přitom se prefs nečtou při každém framu. Notifikace
    // přijde až po `await`, tedy mimo build fázi.
    unawaited(_cache.reload());
    return widget.builder(context, _cache.intentFor(widget.sourceKey));
  }
}
