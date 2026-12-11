// ════════════════════════════════════════════════════════════════════════
// 🧩 U10 (majitel 16. 10. 2026): vlastní pořadí a skrývání dlaždic pod „+".
//
// 🗣️ „pod tlačítkem + mít možnost si popřesouvat volby podle sebe — dlouhé
// podržení, všechny se rozklepou a můžeš si je uspořádat" + „skrývání taky".
//
// ⭐ Výchozí pořadí = pořadí, na které byl majitel zvyklý PŘED U8 (Hypo, Tlak ·
//    Glykémie, Inzulín · Korekce · Pero, Jídlo), dlaždice U8 na konci ⇒
//    stávající uživatel nic nepozná.
// ⭐ DK11: nic nezmizí potichu — skryté dlaždice ukazuje list v režimu úprav
//    (zašedle) a mimo něj řádek „Skryté dlaždice: N · Upravit".
// ⛔ JEN ZOBRAZENÍ: skrytí ani pořadí nemění, co dlaždice dělají; výpočet
//    dávky, alarmy ani sync se tudy neřídí.
// 💾 Jen LOKÁLNĚ (SharedPreferences `PrefKeys.fabAkcePoradi`). Per účet přes
//    úklid při přepnutí účtu (`AccountSwitchCleanup.prefsOsobni`).
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';

/// ID dlaždic pod „+". ⛔ Hodnoty se ukládají do telefonu — neměnit.
abstract final class FabAkceIds {
  static const String hypo = 'hypo';
  static const String tlak = 'tlak';
  static const String glykemie = 'glykemie';
  static const String inzulin = 'inzulin';
  static const String korekce = 'korekce';
  static const String pero = 'pero';
  static const String jidlo = 'jidlo';
  static const String jidloAi = 'jidlo_ai';
  static const String jidloRucne = 'jidlo_rucne';

  /// ⭐ Výchozí pořadí: před U8 (`git show 1f73af1a:…/main_scaffold.dart`)
  /// + dlaždice U8 na konci (jako v 1.31.0).
  static const List<String> vychoziPoradi = <String>[
    hypo,
    tlak,
    glykemie,
    inzulin,
    korekce,
    pero,
    jidlo,
    jidloAi,
    jidloRucne,
  ];

  /// 🔴 POJISTKA: dlaždice, které ⛔ NIKDY nejdou skrýt (jen přesunout).
  ///
  /// Hypo = rychlá pomoc při hypoglykémii (`RescueDialog`). Když člověk
  /// v hypu (třes, zmatenost) otevře „+", ta dlaždice tam MUSÍ být — nesmí
  /// záviset na tom, co si kdo kdysi „uklidil". Proto se hlídá na TŘECH
  /// místech: [FabAkceRozvrzeni.nastavSkryti] skrytí odmítne,
  /// [FabAkceRozvrzeni.fromJson] skryté hypo z uložených (i poškozených)
  /// dat zahodí a [FabAkceRozvrzeni.viditelne] ho vrátí vždy.
  static const Set<String> nelzeSkryt = <String>{hypo};

  /// Dlaždice přes celou šířku řádku (dnes jen Korekce).
  static const Set<String> siroke = <String>{korekce};
}

/// Pořadí dlaždic pod „+" a které jsou skryté.
@immutable
class FabAkceRozvrzeni {
  const FabAkceRozvrzeni._(this.poradi, this.skryte);

  /// ⭐ Výchozí = dnešní pořadí, nic skryté.
  static const FabAkceRozvrzeni vychozi =
      FabAkceRozvrzeni._(FabAkceIds.vychoziPoradi, <String>{});

  /// Pořadí (každé známé ID právě jednou).
  final List<String> poradi;

  /// Skryté (nikdy ne [FabAkceIds.nelzeSkryt]).
  final Set<String> skryte;

  static bool lzeSkryt(String id) =>
      FabAkceIds.vychoziPoradi.contains(id) &&
      !FabAkceIds.nelzeSkryt.contains(id);

  bool jeSkryta(String id) => lzeSkryt(id) && skryte.contains(id);

  /// Dlaždice k vykreslení mimo režim úprav (v pořadí). 🔴 Hypo vždy.
  List<String> get viditelne =>
      List<String>.unmodifiable(poradi.where((id) => !jeSkryta(id)));

  int get pocetSkrytych => poradi.where(jeSkryta).length;

  bool get jeVychozi =>
      pocetSkrytych == 0 && listEquals(poradi, FabAkceIds.vychoziPoradi);

  /// Skrýt / zobrazit. Hypo (a neznámé ID) ⛔ odmítne — vrátí beze změny.
  FabAkceRozvrzeni nastavSkryti(String id, {required bool skryt}) {
    if (!lzeSkryt(id)) return this;
    final next = Set<String>.of(skryte);
    if (skryt) {
      next.add(id);
    } else {
      next.remove(id);
    }
    return FabAkceRozvrzeni._(poradi, Set<String>.unmodifiable(next));
  }

  /// Přesun se sémantikou `ReorderableListView` (newIndex je index PŘED
  /// odebráním položky) — stejně jako `DashboardLayout.move`.
  FabAkceRozvrzeni presun(int oldIndex, int newIndex) {
    if (oldIndex < 0 || oldIndex >= poradi.length) return this;
    var cil = newIndex;
    if (cil > oldIndex) cil -= 1;
    if (cil < 0) cil = 0;
    if (cil > poradi.length - 1) cil = poradi.length - 1;
    if (cil == oldIndex) return this;
    final next = List<String>.of(poradi);
    final item = next.removeAt(oldIndex);
    next.insert(cil, item);
    return FabAkceRozvrzeni._(List<String>.unmodifiable(next), skryte);
  }

  Map<String, Object?> toJson() => <String, Object?>{
        'v': 1,
        'order': poradi,
        'hidden': <String>[
          for (final id in poradi)
            if (jeSkryta(id)) id,
        ],
      };

  String encode() => jsonEncode(toJson());

  /// Robustní načtení. Cokoli nečitelného ⇒ [vychozi] (⛔ nikdy výjimka).
  /// * neznámé / zrušené ID ⇒ ignoruje se,
  /// * chybějící známé ID (dlaždice z novější verze) ⇒ na KONEC, viditelná,
  /// * duplicity ⇒ první výskyt,
  /// * 🔴 skryté Hypo ⇒ zahodí se (viz [FabAkceIds.nelzeSkryt]).
  static FabAkceRozvrzeni decode(String? raw) {
    if (raw == null || raw.isEmpty) return vychozi;
    try {
      return fromJson(jsonDecode(raw));
    } catch (_) {
      return vychozi;
    }
  }

  static FabAkceRozvrzeni fromJson(Object? json) {
    if (json is! Map) return vychozi;
    const zname = FabAkceIds.vychoziPoradi;
    final poradi = <String>[];
    final rawOrder = json['order'];
    if (rawOrder is List) {
      for (final id in rawOrder) {
        if (id is String && zname.contains(id) && !poradi.contains(id)) {
          poradi.add(id);
        }
      }
    }
    for (final id in zname) {
      if (!poradi.contains(id)) poradi.add(id);
    }
    final skryte = <String>{};
    final rawHidden = json['hidden'];
    if (rawHidden is List) {
      for (final id in rawHidden) {
        if (id is String && lzeSkryt(id)) skryte.add(id);
      }
    }
    return FabAkceRozvrzeni._(
      List<String>.unmodifiable(poradi),
      Set<String>.unmodifiable(skryte),
    );
  }

  @override
  bool operator ==(Object other) =>
      other is FabAkceRozvrzeni &&
      listEquals(poradi, other.poradi) &&
      setEquals(skryte, other.skryte);

  @override
  int get hashCode => Object.hash(Object.hashAll(poradi), skryte.length);

  @override
  String toString() => 'FabAkceRozvrzeni($poradi, skryte: $skryte)';
}

/// Rozdělí viditelné dlaždice do řádků: dvě vedle sebe, široká
/// ([FabAkceIds.siroke]) sama. Výchozí pořadí ⇒ přesně rozložení z 1.31.0.
List<List<String>> rozlozDoRadku(List<String> viditelne) {
  final radky = <List<String>>[];
  var rozpracovany = <String>[];
  for (final id in viditelne) {
    if (FabAkceIds.siroke.contains(id)) {
      if (rozpracovany.isNotEmpty) {
        radky.add(rozpracovany);
        rozpracovany = <String>[];
      }
      radky.add(<String>[id]);
      continue;
    }
    rozpracovany.add(id);
    if (rozpracovany.length == 2) {
      radky.add(rozpracovany);
      rozpracovany = <String>[];
    }
  }
  if (rozpracovany.isNotEmpty) radky.add(rozpracovany);
  return radky;
}

/// Uložení v telefonu (SharedPreferences). ⛔ Nikdy nevyhazuje.
abstract final class FabAkceUloziste {
  static FabAkceRozvrzeni nacti(SharedPreferences prefs) {
    try {
      return FabAkceRozvrzeni.decode(prefs.getString(PrefKeys.fabAkcePoradi));
    } catch (e) {
      debugPrint('[FabAkce] načtení selhalo (výchozí): $e');
      return FabAkceRozvrzeni.vychozi;
    }
  }

  /// Výchozí ⇒ klíč se smaže (budoucí změna výchozího pořadí se pak
  /// projeví i u toho, kdo nic neměnil).
  static Future<void> uloz(
    SharedPreferences prefs,
    FabAkceRozvrzeni rozvrzeni,
  ) async {
    try {
      if (rozvrzeni.jeVychozi) {
        await prefs.remove(PrefKeys.fabAkcePoradi);
      } else {
        await prefs.setString(PrefKeys.fabAkcePoradi, rozvrzeni.encode());
      }
    } catch (e) {
      debugPrint('[FabAkce] uložení selhalo: $e');
    }
  }

  /// `true` jen poprvé (pak si to zapamatuje) ⇒ tip se ukáže jednou.
  static Future<bool> tipPoprve(SharedPreferences prefs) async {
    try {
      if (prefs.getBool(PrefKeys.fabAkceTipZobrazen) ?? false) return false;
      await prefs.setBool(PrefKeys.fabAkceTipZobrazen, true);
      return true;
    } catch (e) {
      debugPrint('[FabAkce] tip: $e');
      return false;
    }
  }
}
