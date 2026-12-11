import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/dao/food_cache_dao.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food/barcode_scanner_page.dart';
import 'package:mobile/presentation/widgets/day1_empty_state.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';
import 'package:mobile/core/theme/gb_colors.dart';

/// ⭐ U14 / B3: text nedostupné databáze potravin podle `reason` ze serveru.
/// `off_rate_limited` (omezovač hledání) ⇒ „Příliš mnoho hledání najednou —
/// zkuste to za minutu."; cokoli jiného (i chybějící `reason`) ⇒ text U12.
String textNedostupnostiHledani(AppLocalizations l10n, String? duvod) =>
    duvod == kDuvodOmezovacHledani
        ? l10n.u14FoodSearchRateLimited
        : l10n.u12FoodSearchSourceUnavailable;

/// ⭐ FOOD06 (V2b-M2): položka seznamu — potravina + odkud je.
class PolozkaHledani {
  const PolozkaHledani(this.food, {this.ulozenoDne});

  final PublicFood food;

  /// Z lokální cache telefonu ⇒ datum uložení; `null` = ze serveru.
  final DateTime? ulozenoDne;
}

/// ⭐ FOOD06 (V2b-M2): klíč deduplikace výsledků hledání.
///
/// Dřív se slučovalo podle `name.toLowerCase()` — dva různé výrobky
/// stejného jména (jogurt A 5 g × jogurt B 14 g) splynuly a vyhrál ten
/// z telefonu. Kontrakt V2b-B: podle jména se smí slučovat jen řádky
/// **bez čárového kódu** a **se stejným zdrojem**; řádek s kódem je
/// jednoznačný podle kódu.
String klicPotraviny(PublicFood f) {
  final kod = f.barcode?.trim();
  if (kod != null && kod.isNotEmpty) return 'kod:$kod';
  return 'jmeno:${f.source}|${f.name.trim().toLowerCase()}';
}

/// ⭐ FOOD06 / Q10 A (V2b-M2): sloučí výsledky z telefonu a ze serveru.
///
/// Se signálem platí server: stejná položka (stejný [klicPotraviny]) ze
/// serveru nahradí tu z telefonu na jejím místě. Pořadí: nejdřív položky
/// z telefonu (nedávné), pak nové ze serveru. Duplicity se odstraní.
List<PolozkaHledani> slucVysledkyHledani(
  List<PolozkaHledani> zTelefonu,
  List<PublicFood> zeServeru,
) {
  final serverove = <String, PublicFood>{};
  for (final f in zeServeru) {
    serverove.putIfAbsent(klicPotraviny(f), () => f);
  }
  final videno = <String>{};
  final vysledek = <PolozkaHledani>[];
  for (final p in zTelefonu) {
    final klic = klicPotraviny(p.food);
    if (!videno.add(klic)) continue;
    final server = serverove[klic];
    vysledek.add(server != null ? PolozkaHledani(server) : p);
  }
  for (final f in zeServeru) {
    if (videno.add(klicPotraviny(f))) vysledek.add(PolozkaHledani(f));
  }
  return vysledek;
}

/// ⭐ FOOD06 / C17 (V2b-M2): smí se výsledek HLEDÁNÍ uložit do cache?
///
/// Jen položka **bez čárového kódu** (USDA, seed). Položka s kódem může být
/// ve výsledcích hledání serveru slitá (`needs_refresh: true`, V2b-B) — do
/// cache se proto dostane až po ověření přes `GET /foods/barcode` (ťuknutí /
/// sken), který slitý řádek nikdy nevrátí. (Pravidlo „s kódem ne" zůstává
/// i s příznakem: starší server `needs_refresh` neposílá ⇒ `false` by
/// nic nezaručovalo.)
///
/// V2b-Z2: položka s `needs_refresh: true` se ⛔ nepřebírá nikdy (ani bez
/// kódu).
bool smiDoCacheZHledani(PublicFood f) {
  if (f.needsRefresh) return false;
  final kod = f.barcode?.trim();
  return kod == null || kod.isEmpty;
}

/// M306c: Food search page — hybrid local cache + OFF API search.
class FoodSearchPage extends StatefulWidget {
  const FoodSearchPage({super.key});

  @override
  State<FoodSearchPage> createState() => _FoodSearchPageState();
}

class _FoodSearchPageState extends State<FoodSearchPage> {
  final _searchCtrl = TextEditingController();
  Timer? _debounce;
  List<PolozkaHledani> _results = [];
  List<PolozkaHledani> _recent = [];
  bool _loading = false;
  String? _error;

  /// FOOD06: hledalo se jen v telefonu (bez spojení / server nedostupný).
  String? _siteInfo;
  List<String> _sourcesUsed = [];

  /// ⭐ U12 / B3: server řekl, že databáze potravin (Open Food Facts) teď
  /// neodpověděla (`source_unavailable`). Prázdný výsledek pak ⛔ není
  /// „nic se nenašlo".
  bool _zdrojNedostupny = false;

  /// ⭐ U14 / B3: `reason` ze serveru (`off_rate_limited` ⇒ jiný text).
  String? _duvodNedostupnosti;

  @override
  void initState() {
    super.initState();
    _loadRecent();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _searchCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadRecent() async {
    try {
      final cacheDao = GetIt.instance<FoodCacheDao>();
      final recent = await cacheDao.getRecent(limit: 10);
      if (mounted) {
        setState(() {
          _recent = recent
              .map(
                (r) => PolozkaHledani(
                  potravinaZCache(r),
                  ulozenoDne: r.cachedAt,
                ),
              )
              .toList();
        });
      }
    } catch (_) {}
  }

  void _onSearchChanged(String query) {
    _debounce?.cancel();
    if (query.length < 2) {
      setState(() { _results = []; _sourcesUsed = []; });
      return;
    }
    _debounce = Timer(const Duration(milliseconds: 500), () => _search(query));
  }

  Future<void> _search(String query) async {
    final l10n = AppLocalizations.of(context)!;
    setState(() {
      _loading = true;
      _error = null;
      _siteInfo = null;
      _zdrojNedostupny = false;
      _duvodNedostupnosti = null;
    });
    try {
      // 1. Local cache search first
      final cacheDao = GetIt.instance<FoodCacheDao>();
      final localResults = await cacheDao.searchByName(query, limit: 10);
      final localFoods = localResults
          .map(
            (r) => PolozkaHledani(potravinaZCache(r), ulozenoDne: r.cachedAt),
          )
          .toList();

      // 2. API search — ⭐ FOOD06 / Q10 A: se signálem vždy server; bez
      //    signálu (nebo při chybě sítě) jen telefon s datem uložení.
      FoodSearchResult? apiResult;
      String? chybaSite;
      if (GetIt.instance<ConnectivityService>().isOnline) {
        try {
          final api = GetIt.instance<FoodApiClient>();
          apiResult = await api.searchFoods(query, limit: 20);
        } on DioException catch (e) {
          chybaSite = l10n.foodSearchServerUnavailable(e.type.name);
        }
      } else {
        chybaSite = l10n.foodSearchOffline;
      }

      // 3. Merge — FOOD06: dedup podle kódu / zdroje+jména, server vyhrává.
      final zeServeru = apiResult?.results ?? const <PublicFood>[];
      final merged = slucVysledkyHledani(localFoods, zeServeru);

      // 4. Cache API results — jen bez čárového kódu (viz smiDoCacheZHledani).
      for (final f in zeServeru.where(smiDoCacheZHledani)) {
        await cacheDao.upsert(potravinaDoCache(f));
      }

      if (mounted) {
        setState(() {
          _results = merged;
          _siteInfo = chybaSite;
          _zdrojNedostupny = apiResult?.sourceUnavailable ?? false;
          _duvodNedostupnosti = apiResult?.sourceUnavailableReason;
          _sourcesUsed = [
            if (localFoods.isNotEmpty) 'cache',
            ...?apiResult?.sources,
          ];
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _onFoodTap(PolozkaHledani polozka) async {
    // 2026-09-23: karta vrací [NutritionCardResult]; dávku nabídne až
    // volající obrazovka (QuickAdd / Katalog) přes
    // `offerBolusAfterFoodDbRecord` — viz komentář v barcode_scanner_page.
    final l10n = AppLocalizations.of(context)!;
    var food = polozka.food;
    var ulozenoDne = polozka.ulozenoDne;
    var serverNenasel = false;
    // ⭐ FOOD06 / Q10 A + C17: výrobek s čárovým kódem se před otevřením
    // karty ověří u serveru (`GET /foods/barcode` slitý řádek nevrátí)
    // a cache se přepíše. Bez signálu platí hodnota z telefonu s datem.
    final kod = food.barcode?.trim();
    if (kod != null && kod.isNotEmpty) {
      setState(() => _loading = true);
      try {
        final cacheDao = GetIt.instance<FoodCacheDao>();
        final api = GetIt.instance<FoodApiClient>();
        final vysledek = await najdiPotravinuPodleKodu(
          barcode: kod,
          online: GetIt.instance<ConnectivityService>().isOnline,
          zeServeru: api.lookupBarcode,
          zTelefonu: cacheDao.getByBarcode,
          ulozDoTelefonu: (f) => cacheDao.upsert(potravinaDoCache(f)),
        );
        final overena = vysledek.food;
        if (overena != null) {
          food = overena;
          ulozenoDne = vysledek.ulozenoDne;
          serverNenasel = vysledek.serverNenasel;
        } else if (!vysledek.offline) {
          // Server kód nezná a telefon ho nemá ⇒ ⛔ neukazovat číslo
          // z hledání (mohlo být slité). Říct proč.
          if (mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(
                content: Text(l10n.foodSearchBarcodeUnverified(kod)),
              ),
            );
          }
          return;
        }
        // offline a v telefonu není ⇒ položka tak, jak přišla (z telefonu
        // s datem, nebo ze serveru bez něj) — ⛔ ale ne slitá.
        if (overena == null && food.needsRefresh) {
          // V2b-Z2 (C17, `needs_refresh`): server sám řekl, že číslo může
          // být slité s jiným výrobkem, a teď ho nejde ověřit ⇒ nepřebírat.
          if (mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(
                content: Text(l10n.foodSearchBarcodeUnverifiedOffline(kod)),
              ),
            );
          }
          return;
        }
      } catch (e) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text(l10n.nutritionError('$e'))),
          );
        }
        return;
      } finally {
        if (mounted) setState(() => _loading = false);
      }
    }
    if (!mounted) return;
    final result = await NutritionCard.show(
      context,
      food,
      ulozenoDne: ulozenoDne,
      serverNenasel: serverNenasel,
    );
    if (result != null && mounted) {
      Navigator.pop(context, result);
    }
  }

  Color _confColor(String c) => switch (c) {
        'A' => context.gb.good,
        'B' => context.gb.info,
        'C' => context.gb.text3,
        _ => context.gb.warn,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final query = _searchCtrl.text;
    final showRecent = query.length < 2 && _recent.isNotEmpty;

    return Scaffold(
      appBar: AppBar(
        title: TextField(
          controller: _searchCtrl,
          autofocus: true,
          decoration: InputDecoration(
            hintText: l10n.foodSearchHint,
            border: InputBorder.none,
            prefixIcon: const Icon(Icons.search),
          ),
          onChanged: _onSearchChanged,
        ),
        actions: [
          if (query.isNotEmpty)
            IconButton(
              icon: const Icon(Icons.clear),
              onPressed: () {
                _searchCtrl.clear();
                setState(() { _results = []; _sourcesUsed = []; });
              },
            ),
        ],
      ),
      body: Column(
        children: [
          if (_loading)
            const LinearProgressIndicator(),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(
                l10n.nutritionError('$_error'),
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          // ⭐ U12 / B3: výsledky z telefonu / jiného zdroje jsou, ale
          // databáze potravin neodpověděla ⇒ seznam může být neúplný.
          if (_zdrojNedostupny && _results.isNotEmpty && !_loading)
            Padding(
              key: const Key('food_search_zdroj_nedostupny_info'),
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              child: Text(
                '⚠️ ${textNedostupnostiHledani(l10n, _duvodNedostupnosti)}',
                style: TextStyle(fontSize: 12, color: context.gb.warn),
              ),
            ),
          if (_siteInfo != null)
            Padding(
              key: const Key('food_search_jen_telefon'),
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              child: Text(
                '\uD83D\uDCF4 $_siteInfo',
                style: TextStyle(fontSize: 12, color: context.gb.warn),
              ),
            ),
          Expanded(
            child: showRecent
                ? _buildRecentList(l10n)
                : _results.isEmpty && !_loading && query.length >= 2
                    ? Center(
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 24),
                          child: Text(
                            // ⭐ U12 / B3 (DK11): nedostupná databáze ⛔ není
                            // „Žádné výsledky".
                            _zdrojNedostupny
                                ? textNedostupnostiHledani(
                                    l10n,
                                    _duvodNedostupnosti,
                                  )
                                : l10n.foodSearchNoResults(query),
                            key: Key(
                              _zdrojNedostupny
                                  ? 'food_search_zdroj_nedostupny'
                                  : 'food_search_zadne_vysledky',
                            ),
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              color: _zdrojNedostupny
                                  ? context.gb.warn
                                  : context.gb.text3,
                            ),
                          ),
                        ),
                      )
                    // "Den 1": bez tohohle bloku videl novy uzivatel (bez
                    // "Nedavnych") UPLNE PRAZDNOU BILOU obrazovku bez jedineho
                    // slova - nejhorsi prazdny stav v cele appce.
                    : _results.isEmpty && !_loading
                        ? Day1EmptyState(
                            key: const Key('food_search_hint'),
                            icon: Icons.search,
                            title: l10n.day1EmptyMealsSearchDb,
                            body: l10n.day1FoodSearchHint,
                          )
                        : _buildResultsList(l10n),
          ),
          if (_sourcesUsed.isNotEmpty)
            Padding(
              padding: const EdgeInsets.all(8),
              child: Text(l10n.foodSearchSources(_sourcesUsed.join(', ')),
                  style: TextStyle(fontSize: 10, color: context.gb.text3),),
            ),
        ],
      ),
    );
  }

  Widget _buildRecentList(AppLocalizations l10n) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
          child: Text(l10n.foodSearchRecent,
              style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: context.gb.text3),),
        ),
        Expanded(
          child: ListView.builder(
            itemCount: _recent.length,
            itemBuilder: (_, i) => _buildFoodTile(_recent[i], l10n),
          ),
        ),
      ],
    );
  }

  Widget _buildResultsList(AppLocalizations l10n) {
    return ListView.builder(
      itemCount: _results.length,
      itemBuilder: (_, i) => _buildFoodTile(_results[i], l10n),
    );
  }

  Widget _buildFoodTile(PolozkaHledani polozka, AppLocalizations l10n) {
    final food = polozka.food;
    final carbs = food.carbsPer100g;
    // ⭐ B8 (POTRAVINY-BLS): položka z obecné tabulky nemá značku ⇒ na jejím
    // místě čitelný zdroj „Obecná tabulka (BLS)" (⛔ ne holé „bls").
    final podtitul = food.brand ??
        (jePrumernaHodnotaPotraviny(food)
            ? popisZdrojePotraviny(food.source, l10n)
            : null);
    return ListTile(
      leading: Text(
        ikonaZdrojePotraviny(food.source),
        style: const TextStyle(fontSize: 22),
      ),
      title: Text(food.displayName, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Row(children: [
        if (carbs != null)
          Text(l10n.foodSearchCarbsPer100g(mmolUi(context, carbs)),
              style: const TextStyle(fontSize: 12),),
        const SizedBox(width: 8),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
          decoration: BoxDecoration(
            color: _confColor(food.confidence).withValues(alpha: 0.15),
            borderRadius: BorderRadius.circular(4),
          ),
          child: Text(food.confidence,
              style: TextStyle(fontSize: 10, fontWeight: FontWeight.w600,
                  color: _confColor(food.confidence),),),
        ),
        if (podtitul != null) ...[
          const SizedBox(width: 6),
          Expanded(child: Text(podtitul, style: TextStyle(fontSize: 11, color: context.gb.text3),
              maxLines: 1, overflow: TextOverflow.ellipsis,),),
        ],
      ],),
      onTap: () => _onFoodTap(polozka),
    );
  }
}
