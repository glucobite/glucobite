// Klient „Moje zdroje dat" — `GET/PUT /api/v1/data-sources` (2026-09).
//
// ⭐ MOBIL NEMÁ VLASTNÍ SEZNAM ZDROJŮ. Pořadí i popisky přicházejí ze serveru;
//    nový wearable se v appce objeví BEZ nové verze. Klient proto nic nefiltruje
//    ani nedoplňuje — vrací, co server poslal (fail-safe parsování je v modelu,
//    viz `data/models/data_source.dart`).
//
// ⛔ POPISNÁ / DOHLEDOVÁ VRSTVA. Nic z toho, co tenhle klient čte nebo píše,
//    nesmí ovlivnit alarmy glykémie, CGM sync ani výpočet bolusu/IOB.
//
// Vzor: stejný autentizovaný Dio jako ostatní klienty (`apiClient.dio` s JWT
// interceptorem, viz `injection.dart`), chyby se propouští volajícímu
// (UI si je ukáže), žádné vlastní retry.
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/models/data_source.dart';

class DataSourcesApiClient {
  DataSourcesApiClient({required this.dio});

  final Dio dio;

  static const String _path = '/api/v1/data-sources';

  /// ⭐ HUB02 (audit 2026-09-23, V4-C): pořadí ODESLÁNÍ požadavků (GET i PUT).
  ///
  /// 🪤 Dřív: rychle za sebou „Garmin → pauza" (A) a „Oura → pauza" (B).
  /// Odpověď A (Oura ještě `use`) dorazí PO odpovědi B a celým seznamem
  /// přepíše cache ⇒ appka má u Oury zase `use`, i když server má `pause`.
  /// Teď: celý seznam do cache zapíše jen NEJNOVĚJŠÍ odeslaný požadavek;
  /// starší PUT promítne jen SVÉ klíče, starší GET nezapíše nic.
  /// Statické — v appce i testech vznikají různé instance klienta.
  static int _poradi = 0;

  /// Načte seznam zdrojů. Po úspěchu aktualizuje lokální cache záměrů
  /// ([PrefKeys.dataSourceIntentsCache]) — viz [cacheIntents].
  ///
  /// Hází (DioException apod.) — obrazovka to má ukázat jako „chyba načtení
  /// + Zkusit znovu", ⛔ ne mlčky prázdný seznam (to by vypadalo jako „nemáš
  /// žádné zdroje", což není pravda).
  Future<List<DataSource>> fetchDataSources() async {
    // 🔴 AUD-06 (16. 9. 2026): zapamatuj si, KOMU se ptáme — než odpověď
    // dorazí, může se přihlásit někdo jiný. Viz [cacheIntents].
    final ucetPred = await _ktoJePrihlasen();
    final moje = ++_poradi;
    final r = await dio.get<Map<String, dynamic>>(_path);
    final sources = DataSource.listFromResponse(r.data);
    if (moje == _poradi) {
      await cacheIntents(sources, ucetPredPozadavkem: ucetPred);
    } else {
      // ⭐ HUB02: mezitím odešel novější požadavek ⇒ tahle odpověď může nést
      // starší stav. Cache nechá na něm.
      debugPrint(
        '[DataSources] GET předběhnutý novějším požadavkem — '
        'cache nepřepisuji',
      );
    }
    return sources;
  }

  /// ⭐ HUB02: z odpovědi PUT převezme JEN [keys] (odeslané klíče); ostatní
  /// řádky nechá tak, jak jsou v [current] (mohou nést novější, ještě
  /// nepotvrzenou změnu jiného řádku). Pořadí a řádky bere z [current];
  /// řádek z odpovědi, který v [current] chybí, se přidá na konec (server
  /// je registr). Prázdné [current] ⇒ celá odpověď.
  static List<DataSource> mergeResponseForKeys(
    List<DataSource> current,
    List<DataSource> response,
    Set<String> keys,
  ) {
    if (current.isEmpty) return response;
    final byKey = <String, DataSource>{
      for (final s in response) s.key: s,
    };
    final out = <DataSource>[
      for (final s in current)
        (keys.contains(s.key) && byKey.containsKey(s.key)) ? byKey[s.key]! : s,
    ];
    final known = <String>{for (final s in current) s.key};
    for (final s in response) {
      if (!known.contains(s.key)) out.add(s);
    }
    return out;
  }

  /// Id právě přihlášeného účtu, nebo `null` když se nedá zjistit.
  /// ⚠️ ⛔ Nikdy nehází — je to jen podklad pro kontrolu, ⛔ ne brána.
  static Future<int?> _ktoJePrihlasen() async {
    try {
      return await AccountScope().getStoredAccountUserId();
    } catch (e) {
      debugPrint('[DataSources] aktivni ucet nejde zjistit: $e');
      return null;
    }
  }

  /// Zapíše ZMĚNĚNÉ záměry. [changes] = `{key: intent}` s drátovými hodnotami
  /// (`use` · `dont_use` · `pause`), např. `{'oura': 'pause'}`.
  ///
  /// ⭐ ČÁSTEČNÝ ZÁPIS — posílají se JEN klíče z [changes].
  /// 🪤 ⛔ NIKDY neposílat celý seznam jako blob. Přesně tak už v tomhle
  ///    projektu starší APK přepsalo nastavení, o kterém nevědělo, a resetovalo
  ///    prahy alarmů na defaulty (M3-003). Server tenhle endpoint slučuje po
  ///    klíčích, takže co nepošleme, zůstane, jak je.
  ///
  /// `set_by` se NEPOSÍLÁ — server doplní `user` (jen průvodce posílá
  /// `wizard`, a ten tenhle klient nepoužívá).
  ///
  /// Vrací celý seznam ve STEJNÉM tvaru jako GET (server ho po zápisu vrací
  /// znovu), takže UI může nahradit svůj stav serverovou pravdou. Neznámý
  /// klíč nebo intent → 422, které se propustí volajícímu.
  Future<List<DataSource>> setIntents(Map<String, String> changes) async {
    if (changes.isEmpty) {
      // Nic ke změně → žádný request. Vrátit prázdno by UI zmátlo, proto
      // raději aktuální stav.
      return fetchDataSources();
    }
    final body = <String, dynamic>{
      'sources': [
        for (final e in changes.entries)
          <String, dynamic>{'key': e.key, 'intent': e.value},
      ],
    };
    final ucetPred = await _ktoJePrihlasen();
    final moje = ++_poradi;
    final r = await dio.put<Map<String, dynamic>>(_path, data: body);
    final sources = DataSource.listFromResponse(r.data);
    // ⭐ HUB02: novější požadavek už odešel ⇒ do cache jen MOJE klíče.
    await cacheIntents(
      sources,
      ucetPredPozadavkem: ucetPred,
      jenKlice: moje == _poradi ? null : changes.keys.toSet(),
    );
    return sources;
  }

  /// Uloží mapu `{key: intent}` do SharedPreferences.
  ///
  /// ⭐ K ČEMU: background isolát si tím umí odfiltrovat zdroje, které uživatel
  ///    nepoužívá, i BEZ SÍTĚ. Je to DRUHÁ OBRANA, ⛔ ne primární pravda —
  ///    primární pravda je server.
  ///
  /// 🪤 SharedPreferences jsou v tomhle projektu per-PROCES a commitují CELOU
  ///    mapu — zápis z jiného procesu by přepsal sdílený stav. Proto se zapisuje
  ///    JEN TENHLE JEDEN KLÍČ (jako jeden JSON řetězec) a ⛔ nikdy se nesahá na
  ///    žádný jiný klíč ani se nepřepisuje celá mapa.
  ///
  /// Selhání zápisu se jen zaloguje — cache je vedlejší produkt, ⛔ nesmí
  /// shodit úspěšný GET/PUT.
  /// 🔴 AUD-06 (16. 9. 2026) — [ucetPredPozadavkem]: id účtu, kterému ta
  /// odpověď patří.
  ///
  /// ## Co se opravuje
  ///
  /// Zápis do cache probíhal **hned po `await dio.get(...)`** ⛔ bez kontroly,
  /// komu ta odpověď patří. Mezitím se ale uživatel mohl odhlásit a přihlásit
  /// jako někdo jiný ⇒ **pozdní odpověď účtu A přepsala záměry účtu B**.
  /// `WearableIntentCache.clear()` čeká jen na `_inFlight` reload z prefs,
  /// ⛔ ne na běžící HTTP požadavek.
  ///
  /// ⭐⭐ ALARMŮ SE TO NETÝKÁ — kód to garantuje na třech místech
  /// (`wearable_intent_gate.dart`, `pref_keys.dart`, hlavička tohohle
  /// souboru): hypo cesta tenhle klíč ⛔ nikdy nečte. Dopad byla **skrytá
  /// karta Garminu** a potlačená dohledová upozornění.
  ///
  /// ## Kdy se zápis ODMÍTNE
  ///
  /// ⭐ **Jen při PROKÁZANÉ neshodě** — obě id známe a liší se.
  /// ⛔ Když se účet nedá zjistit (před ani po), zapisuje se jako dřív:
  /// ⭐⭐ *Trest patří jen k prokázanému provinění* — a odmítat zápis při
  /// každém zaškobrtnutí prefs by featuru tiše vypnulo.
  ///
  /// ⚠️ [ucetPredPozadavkem] `null` ⇒ kontrola se ⛔ nedělá vůbec (tak volají
  /// testy a starší kód).
  ///
  /// ⭐ HUB02 — [jenKlice]: `null` = celý seznam (jako dřív). Jinak se do
  /// stávající cache promítnou JEN tyhle klíče (záměr `null` = klíč z cache
  /// pryč = „nevyjádřil se"); ostatní zůstanou, jak jsou.
  @visibleForTesting
  static Future<void> cacheIntents(
    List<DataSource> sources, {
    int? ucetPredPozadavkem,
    Set<String>? jenKlice,
  }) async {
    try {
      if (ucetPredPozadavkem != null) {
        final ted = await _ktoJePrihlasen();
        if (ted != null && ted != ucetPredPozadavkem) {
          debugPrint(
            '[DataSources] ⛔ NEZAPISUJI cache zameru: odpoved patri uctu '
            '$ucetPredPozadavkem, ale prihlaseny je uz $ted.',
          );
          return;
        }
      }
      final prefs = await SharedPreferences.getInstance();
      final Map<String, String> map;
      if (jenKlice == null) {
        map = <String, String>{
          for (final s in sources)
            if (s.intent != null) s.key: s.intent!.wire,
        };
      } else {
        map = Map<String, String>.of(readCachedIntents(prefs));
        for (final s in sources) {
          if (!jenKlice.contains(s.key)) continue;
          final intent = s.intent;
          if (intent == null) {
            map.remove(s.key);
          } else {
            map[s.key] = intent.wire;
          }
        }
      }
      await prefs.setString(PrefKeys.dataSourceIntentsCache, jsonEncode(map));
    } catch (e) {
      debugPrint('[DataSources] zápis cache záměrů selhal: $e');
    }
  }

  /// Přečte cache záměrů (`{key: intent}`), typicky z background isolátu.
  ///
  /// ⚠️ Prázdná mapa znamená „nevíme" (nikdy nestaženo / poškozený JSON),
  ///    ⛔ NE „uživatel nic nepoužívá". Volající, který podle toho filtruje,
  ///    musí při prázdné mapě propustit vše (fail-open) — je to druhá obrana,
  ///    ne brána.
  ///
  /// ⭐ SJEDNOCENO s `WearableIntentCache.parseIntents` (2026-09): hodnota,
  ///    která není známý záměr (`use` · `dont_use` · `pause` dle
  ///    [DataSourceIntent.fromWire]), se u TOHO klíče vynechá = „nevyjádřil
  ///    se"; zbytek mapy se čte dál. Je to tolerantnější (jeden podivný
  ///    záznam nezahodí celou cache) i bezpečnější (filtrovat smí jen
  ///    prokazatelně známé `dont_use`/`pause`, nikdy hodnota, které
  ///    nerozumíme). Detailní zdůvodnění: `WearableIntent.normalize`
  ///    v `presentation/widgets/wearable_intent_gate.dart`.
  static Map<String, String> readCachedIntents(SharedPreferences prefs) {
    final raw = prefs.getString(PrefKeys.dataSourceIntentsCache);
    if (raw == null || raw.isEmpty) return const <String, String>{};
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map) return const <String, String>{};
      final out = <String, String>{};
      for (final e in decoded.entries) {
        final k = e.key;
        if (k is! String || k.isEmpty) continue;
        final intent = DataSourceIntent.fromWire(e.value);
        if (intent == null) continue;
        out[k] = intent.wire;
      }
      return out;
    } catch (e) {
      debugPrint('[DataSources] cache záměrů nejde přečíst: $e');
      return const <String, String>{};
    }
  }
}
