import 'dart:async';

import 'package:mobile/core/services/account_scope.dart';

/// AUDIT-FIX 2026-06: Sdílená TTL cache + in-flight deduplikace pro síťová
/// GET volání.
///
/// Problém (z nginx logů): dashboard pálí stejné endpointy vícekrát na jedno
/// načtení (oura/latest 3×, morning-strain 2×, sick-day-check 2×, rescue/list
/// 3×) a navíc je znovu volá při KAŽDÉM návratu na tab → přetížení serveru až
/// k vyčerpání DB poolu.
///
/// Tato cache řeší obojí:
///  1. **In-flight dedup** — když přijde N současných volání se stejným klíčem,
///     sdílejí JEDEN Future (jediný HTTP request).
///  2. **TTL** — výsledek se po dobu [ttl] vrací z paměti (žádný nový request
///     při rychlém přepínání tabů).
///
/// Při chybě se záznam zahodí, takže další volání to zkusí znovu (nešíří se
/// zacachovaná chyba dál než pro souběžné čekatele).
///
/// 🔒 M64 (audit 2026-09-25, V4-B): cache je GLOBÁLNÍ (jedna na isolate)
/// a klíče (`rescue:list:…`, `oura:latest`, …) účet neznají. Po přepnutí
/// účtu nebo odhlášení by tedy účet B do 30 s dostal odpověď účtu A
/// (např. jeho léčby hypo i s poznámkou). ⇒ Každý záznam si pamatuje
/// **generaci účtu** (`AccountScope.currentGeneration`, V1-C), ve které
/// vznikl, a záznam z jiné generace se ⛔ nevrací — ani rozběhnutý
/// požadavek předchozího účtu. Díky tomu to platí pro VŠECHNY volající
/// najednou, bez úprav v každém API klientovi a bez závislosti na tom,
/// jestli úklid při přepnutí proběhl.
class AsyncTtlCache {
  AsyncTtlCache._();

  static final Map<String, _CacheEntry> _entries = <String, _CacheEntry>{};

  /// Vrátí cachovaný/probíhající Future pro [key], jinak spustí [fetch].
  static Future<T> run<T>(
    String key,
    Duration ttl,
    Future<T> Function() fetch,
  ) {
    final now = DateTime.now();
    final generace = AccountScope.currentGeneration;
    final existing = _entries[key];
    if (existing != null &&
        existing.generace == generace &&
        now.difference(existing.createdAt) < ttl) {
      return existing.future as Future<T>;
    }

    final future = fetch();
    final entry = _CacheEntry(future, now, generace);
    _entries[key] = entry;

    // Při chybě záznam zahodit → další volání zkusí čerstvě.
    future.then(
      (_) {},
      onError: (Object _, StackTrace __) {
        if (identical(_entries[key], entry)) _entries.remove(key);
      },
    );

    return future;
  }

  /// Zruší platnost konkrétního klíče, nebo (bez argumentu) celé cache.
  static void invalidate([String? key]) {
    if (key == null) {
      _entries.clear();
    } else {
      _entries.remove(key);
    }
  }

  /// 🔒 M64: zahodí CELOU cache (přepnutí účtu / odhlášení). Totéž co
  /// `invalidate()` bez argumentu — samostatné jméno, ať je u úklidu účtu
  /// na první pohled vidět, že se nemaže jen jeden klíč.
  static void clear() => _entries.clear();
}

class _CacheEntry {
  _CacheEntry(this.future, this.createdAt, this.generace);
  final Future<Object?> future;
  final DateTime createdAt;

  /// M64: generace účtu, ve které záznam vznikl (`AccountScope`).
  final int generace;
}
