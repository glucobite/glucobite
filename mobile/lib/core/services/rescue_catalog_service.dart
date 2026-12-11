/// Katalog „Čím léčím hypoglykémii" — lokální cache + synchronizace se serverem.
///
/// PROČ VŮBEC EXISTUJE
/// -------------------
/// Katalog je KANONICKY NA SERVERU (`user_rescue_items`, migrace 0071), aby
/// přežil nový telefon (M3-003). Lokální kopie je jen **cache**, aby šel
/// záznam léčby pořídit i offline a bez čekání na síť — člověk v hypoglykémii
/// nesmí koukat na spinner.
///
/// KONFLIKTNÍ PRAVIDLO — opačné než u per
/// --------------------------------------
/// U per ([PenConfigSyncService]) vyhrává lokál, protože stav náplně vzniká
/// offline z NFC. Tady je to naopak: katalog se edituje jen na jednom místě
/// (obrazovka nastavení) a server je jeho domov → **při [refresh] vyhrává
/// server**, ale JEN když nemáme rozpracovaný lokální zápis ([_isDirty]).
/// Nedoručený lokální edit se tak nikdy nepřepíše.
///
/// FAIL-OPEN VŠUDE
/// ---------------
/// Offline / 401 / 5xx nesmí zablokovat ani nastavení, ani záznam léčby.
/// Každá síťová operace je v try/catch a nikdy nehází. Neúspěšný PUT jen
/// nastaví „dirty" a zkusí se znovu při dalším [refresh] / [pushIfDirty].
///
/// ⚠️ Gramy z léčby hypoglykémie NEVSTUPUJÍ do výpočtu dávky ani do COB.
/// Viz `docs/DESIGN-lecba-hypoglykemie-2026-08-05.md`.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/remote/rescue_items_api_client.dart';
import 'package:mobile/domain/entities/rescue_item.dart';

class RescueCatalogService {
  RescueCatalogService({
    required RescueItemsApiClient api,
    AccountScope? accountScope,
  })  : _api = api,
        _accountScope = accountScope;

  final RescueItemsApiClient _api;

  /// P-01: cache se váže na účet. Po přepnutí účtu na sdíleném telefonu se
  /// zahodí (jinak by B viděl, čím léčí hypoglykémii A).
  final AccountScope? _accountScope;

  static const _itemsKey = 'rescue_catalog_items';
  static const _suggestionsKey = 'rescue_catalog_suggestions';
  static const _ownerKey = 'rescue_catalog_owner_user_id';
  static const _dirtyKey = 'rescue_catalog_dirty';
  static const _pendingDeletesKey = 'rescue_catalog_pending_deletes';

  /// 🔒 M50 (V4-B): všechny klíče katalogu v SharedPreferences — pro úklid
  /// při přepnutí účtu (`AccountSwitchCleanup`), který instanci služby
  /// nemá. ⚠️ Přibude-li klíč výš, patří i sem.
  static const List<String> klicePrefs = [
    _itemsKey,
    _suggestionsKey,
    _ownerKey,
    _dirtyKey,
    _pendingDeletesKey,
  ];

  /// Jak dlouho se považuje cache za čerstvou (obrazovka nastavení si vynutí
  /// refresh sama parametrem `force`).
  static const _refreshInterval = Duration(hours: 6);

  DateTime? _lastRefresh;
  bool _refreshInFlight = false;
  bool _pushInFlight = false;

  List<RescueItem>? _memItems;
  List<RescueItem>? _memSuggestions;

  /// 🔒 M50 (V4-B): generace účtu (`AccountScope`, V1-C), ke které patří
  /// paměťová kopie ([_memItems], [_memSuggestions]) i [_lastRefresh].
  /// Dřív se vlastník kontroloval jen při čtení z prefs — paměť přežila
  /// přepnutí účtu a účet B dostal v dialogu „Léčím hypo" položky účtu A.
  int _memGenerace = AccountScope.currentGeneration;

  /// ⭐ M51 (V4-B): revize lokálního katalogu — zvýší ji každý [save] /
  /// [delete]. Push smí shodit „dirty" jen tehdy, když odeslal PRÁVĚ tuhle
  /// revizi; jinak by novější úprava, zapsaná během PUT, zůstala bez
  /// příznaku a další [refresh] by ji přepsal starou serverovou verzí.
  int _revize = 0;

  /// ⭐ M51: [pushIfDirty] zavolaný během běžícího pushe se ⛔ nezahazuje —
  /// běžící push po dokončení pošle katalog ještě jednou.
  bool _pushZnovu = false;

  /// M50: změnil se od posledně účet/session? ⇒ zahoď paměť (pravdu pak
  /// rozhodne kontrola vlastníka v [_readList]).
  void _hlidejGeneraci() {
    final g = AccountScope.currentGeneration;
    if (g == _memGenerace) return;
    _memGenerace = g;
    _memItems = null;
    _memSuggestions = null;
    _lastRefresh = null;
  }

  // ───────────────────────────────────────────────────────────────── čtení
  /// Položky uživatele z cache. NIKDY nehází a nikdy nečeká na síť.
  Future<List<RescueItem>> items() async {
    _hlidejGeneraci();
    if (_memItems != null) return _memItems!;
    _memItems = await _readList(_itemsKey);
    return _memItems!;
  }

  /// Předvyplněné návrhy z posledního úspěšného GETu. Prázdné = server jsme
  /// ještě nepotkali; katalog se pak plní ručně („Přidat vlastní položku").
  /// ZÁMĚRNĚ se nekopírují do kódu appky — gramáže mají jediný zdroj (server),
  /// jinak by se dvě verze rozešly.
  Future<List<RescueItem>> suggestions() async {
    _hlidejGeneraci();
    if (_memSuggestions != null) return _memSuggestions!;
    _memSuggestions = await _readList(_suggestionsKey);
    return _memSuggestions!;
  }

  /// Výchozí položka pro záznam léčby (= předvybraná v dialogu).
  /// Pravidlo: označená výchozí → jinak první v pořadí → `null` (katalog prázdný).
  Future<RescueItem?> defaultItem() async {
    final list = await items();
    if (list.isEmpty) return null;
    for (final i in list) {
      if (i.isDefault) return i;
    }
    return list.first;
  }

  /// Položka podle klíče (`null` = v katalogu není).
  Future<RescueItem?> byKey(String? itemKey) async {
    if (itemKey == null || itemKey.isEmpty) return null;
    for (final i in await items()) {
      if (i.itemKey == itemKey) return i;
    }
    return null;
  }

  // ─────────────────────────────────────────────────────────────────── zápis
  /// Ulož celou sadu: NEJDŘÍV lokálně (kanonicky pro UI), pak push na server.
  /// Selhání pushe = „dirty" → zkusí se znovu; uživatel o edit nepřijde.
  Future<void> save(List<RescueItem> newItems) async {
    _hlidejGeneraci();
    final normalized = _normalize(newItems);
    _revize++;
    _memItems = normalized;
    await _writeList(_itemsKey, normalized);
    await _setOwner();
    await _setDirty(true);
    await pushIfDirty();
  }

  /// Smazání položky. Historické záznamy léčby zůstávají — mají vlastní
  /// snapshot gramáže i typu cukru, takže se jim nic nepřepíše.
  Future<void> delete(String itemKey) async {
    final rest = (await items()).where((i) => i.itemKey != itemKey).toList();
    _revize++;
    _memItems = _normalize(rest);
    await _writeList(_itemsKey, _memItems!);
    // Upsert (PUT) server NEMAŽE → tombstone musí jít zvlášť, jinak by se
    // položka vrátila při dalším pullu.
    await _queuePendingDelete(itemKey);
    await pushIfDirty();
  }

  // ──────────────────────────────────────────────────────────────────── sync
  /// Stáhni katalog ze serveru. [force] = ignoruj interval čerstvosti.
  /// Vrací `true`, když se cache reálně změnila (UI se má překreslit).
  Future<bool> refresh({bool force = false}) async {
    _hlidejGeneraci();
    if (_refreshInFlight) return false;
    if (!force &&
        _lastRefresh != null &&
        DateTime.now().difference(_lastRefresh!) < _refreshInterval) {
      return false;
    }
    _refreshInFlight = true;
    // 🔒 M50: generace zachycená PŘED síťí — odpověď, která dorazí až po
    // přepnutí účtu, patří předchozímu člověku a ⛔ nesmí se zapsat
    // (`_setOwner` by ji navíc označil jako katalog NOVÉHO účtu).
    final g = AccountScope.currentGeneration;
    try {
      // Nedoručený lokální edit má přednost před serverovým stavem — nejdřív
      // ho pošleme, ať server nevrátí starší verzi a nepřepíše ho.
      await pushIfDirty();

      final response = await _api.list();
      if (!AccountScope.isCurrent(g)) return false;
      final items = <RescueItem>[];
      for (final row in response.items) {
        final item = RescueItem.fromJson(row);
        if (item != null) items.add(item);
      }
      final suggestions = <RescueItem>[];
      for (final row in response.suggestions) {
        final item = RescueItem.fromSuggestionJson(row);
        if (item != null) suggestions.add(item);
      }

      _lastRefresh = DateTime.now();
      _memSuggestions = suggestions;
      await _writeList(_suggestionsKey, suggestions);

      // Pořád dirty (push výše neprošel) → serverovou verzi NEBEREME.
      if (await _isDirty()) return true;
      if (!AccountScope.isCurrent(g)) return false;

      _memItems = _normalize(items);
      await _writeList(_itemsKey, _memItems!);
      await debugPoZapisuPolozek?.call();
      // ⭐ V4O-2 (revize V4 nález 12 → V5-Z1): účet se mohl přepnout během
      // `await _writeList` ⇒ ⛔ `_setOwner` by katalog účtu A označil jako
      // katalog NOVÉHO účtu. Zápis A se zahodí (úklid přepnutí mohl proběhnout
      // dřív než zápis, bez vlastníka by B katalog „adoptoval"). Rozpracovanou
      // úpravu (dirty) nemažeme — ta patří tomu, kdo ji právě udělal.
      if (!AccountScope.isCurrent(g)) {
        await _zahodZapisPoPrepnuti();
        return false;
      }
      await _setOwner();
      return true;
    } catch (e) {
      debugPrint('[RescueCatalog] refresh error: $e');
      return false;
    } finally {
      _refreshInFlight = false;
    }
  }

  /// ⭐ V4O-2: jen pro testy — zavolá se hned po zápisu položek v [refresh]
  /// (simulace přepnutí účtu uprostřed zápisu). Produkce nenastavuje.
  @visibleForTesting
  static Future<void> Function()? debugPoZapisuPolozek;

  /// ⭐ V4O-2: odpověď starého účtu se zapsala až po přepnutí ⇒ smazat ji
  /// z prefs (paměť zahodí [_hlidejGeneraci]). Fail-open.
  Future<void> _zahodZapisPoPrepnuti() async {
    try {
      if (await _isDirty()) return;
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_itemsKey);
    } catch (e) {
      debugPrint('[RescueCatalog] úklid zápisu po přepnutí selhal: $e');
    }
  }

  /// Doruč rozpracované změny (upsert + tombstones). Fail-open.
  ///
  /// ⭐ M51 (V4-B): volání během běžícího pushe se ⛔ nezahodí — běžící
  /// push po dokončení pošle katalog ještě jednou (nejnovější stav).
  Future<void> pushIfDirty() async {
    if (_pushInFlight) {
      _pushZnovu = true;
      return;
    }
    _pushInFlight = true;
    try {
      var ok = true;
      do {
        _pushZnovu = false;
        ok = await _pushJednou();
      } while (ok && _pushZnovu);
    } finally {
      _pushInFlight = false;
    }
  }

  /// Jeden pokus o doručení. `false` = chyba (zůstává dirty, zkusí se
  /// při dalším [refresh] / [pushIfDirty]). Nikdy nehází.
  Future<bool> _pushJednou() async {
    // 🔒 M50: fronta i „dirty" patří účtu, který je zapsal. Po přepnutí
    // účtu by se tombstony / PUT účtu A poslaly s tokenem účtu B ⇒ cizí
    // katalog se nejdřív zahodí (stejně jako při čtení).
    final g = AccountScope.currentGeneration;
    try {
      if (!await _ownsCache()) {
        await clearLocal();
        return true;
      }
      final pendingDeletes = await _readPendingDeletes();
      for (final key in pendingDeletes) {
        await _api.delete(key);
        if (!AccountScope.isCurrent(g)) return true;
        await _dequeuePendingDelete(key);
      }
      if (!await _isDirty()) return true;
      final odeslanaRevize = _revize;
      final list = await items();
      if (list.isNotEmpty) {
        await _api.putAll(list.map((i) => i.toJson()).toList());
      }
      if (!AccountScope.isCurrent(g)) return true;
      // ⭐ M51: shodit „dirty" jen když se mezitím nic nezměnilo. Jinak
      // zůstává dirty a [pushIfDirty] pošle novější verzi hned znovu.
      if (odeslanaRevize == _revize) {
        await _setDirty(false);
      } else {
        _pushZnovu = true;
      }
      return true;
    } catch (e) {
      // Zůstává dirty → doručí se při dalším pokusu.
      debugPrint('[RescueCatalog] push error: $e');
      return false;
    }
  }

  /// Zahoď lokální cache (přepnutí účtu / odhlášení).
  Future<void> clearLocal() async {
    _memItems = null;
    _memSuggestions = null;
    _lastRefresh = null;
    _memGenerace = AccountScope.currentGeneration;
    try {
      final prefs = await SharedPreferences.getInstance();
      for (final klic in klicePrefs) {
        await prefs.remove(klic);
      }
    } catch (e) {
      debugPrint('[RescueCatalog] clear failed: $e');
    }
  }

  // ─────────────────────────────────────────────────────────────── interní
  /// „Výchozí je nejvýš jedna" + stabilní pořadí. Stejné pravidlo jako server
  /// (`routers/rescue.py`), ať se UI a server neliší.
  static List<RescueItem> _normalize(List<RescueItem> input) {
    var seenDefault = false;
    final out = <RescueItem>[];
    for (var i = 0; i < input.length; i++) {
      final item = input[i];
      final keepDefault = item.isDefault && !seenDefault;
      if (keepDefault) seenDefault = true;
      out.add(item.copyWith(isDefault: keepDefault, sortOrder: i));
    }
    return out;
  }

  Future<List<RescueItem>> _readList(String key) async {
    try {
      if (!await _ownsCache()) {
        await clearLocal();
        return <RescueItem>[];
      }
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(key);
      if (raw == null || raw.isEmpty) return <RescueItem>[];
      final decoded = jsonDecode(raw);
      if (decoded is! List) return <RescueItem>[];
      final out = <RescueItem>[];
      for (final e in decoded) {
        if (e is! Map) continue;
        final item = RescueItem.fromJson(Map<String, dynamic>.from(e));
        if (item != null) out.add(item);
      }
      return out;
    } catch (e) {
      debugPrint('[RescueCatalog] read failed: $e');
      return <RescueItem>[];
    }
  }

  Future<void> _writeList(String key, List<RescueItem> list) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(
        key,
        jsonEncode(list.map((i) => i.toJson()).toList()),
      );
    } catch (e) {
      debugPrint('[RescueCatalog] write failed: $e');
    }
  }

  Future<bool> _isDirty() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getBool(_dirtyKey) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<void> _setDirty(bool value) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(_dirtyKey, value);
    } catch (e) {
      debugPrint('[RescueCatalog] dirty flag failed: $e');
    }
  }

  Future<List<String>> _readPendingDeletes() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getStringList(_pendingDeletesKey) ?? <String>[];
    } catch (_) {
      return <String>[];
    }
  }

  Future<void> _queuePendingDelete(String itemKey) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final list = prefs.getStringList(_pendingDeletesKey) ?? <String>[];
      if (!list.contains(itemKey)) list.add(itemKey);
      await prefs.setStringList(_pendingDeletesKey, list);
    } catch (e) {
      debugPrint('[RescueCatalog] queue delete failed: $e');
    }
  }

  Future<void> _dequeuePendingDelete(String itemKey) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final list = prefs.getStringList(_pendingDeletesKey) ?? <String>[];
      list.remove(itemKey);
      await prefs.setStringList(_pendingDeletesKey, list);
    } catch (e) {
      debugPrint('[RescueCatalog] dequeue delete failed: $e');
    }
  }

  /// true = cache patří přihlášenému účtu (nebo to nejde rozhodnout → jako dřív).
  Future<bool> _ownsCache() async {
    try {
      final scope = _accountScope;
      if (scope == null) return true; // bez scope neřešíme (unit testy)
      final current = await scope.getStoredAccountUserId();
      if (current == null) return true;
      final prefs = await SharedPreferences.getInstance();
      final owner = prefs.getInt(_ownerKey);
      if (owner == null) return true; // ještě nikdy neuloženo → adopce
      return owner == current;
    } catch (e) {
      debugPrint('[RescueCatalog] owner check failed (fail-open): $e');
      return true;
    }
  }

  Future<void> _setOwner() async {
    try {
      final current = await _accountScope?.getStoredAccountUserId();
      if (current == null) return;
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(_ownerKey, current);
    } catch (e) {
      debugPrint('[RescueCatalog] owner write failed: $e');
    }
  }
}
