// 💉 B7 (30. 9. 2026) — co se ve výpisu záznamů (Deník, „Poslední záznamy"
// na Přehledu) ukáže jako samostatný řádek.
//
// 🗣️ Tester + majitel (30. 9. večer):
//   M1 — prostřiky pera („test průtoku") výpis zaplevelují ⇒ výchozí
//        NEzobrazovat; místo nich JEDEN šedý řádek „N prostřiků skryto ·
//        zobrazit" (ťuknutí je v tomhle výpisu dočasně ukáže). Volba
//        v Nastavení „Zobrazovat prostřik pera" = chování do 1.20.0.
//   M2 — dávka přiřazená k jídlu se ukazuje POD jídlem ⇒ její samostatný
//        řádek ve výpisu je zdvojení. Samostatně zůstanou jen „volné" dávky.
//
// ⛔ JEN ZOBRAZENÍ. Nic se nemaže ani nepřeznačuje; IOB, výpočet dávky
//    a zásoby jedou z databáze beze změny (prostřik se dál počítá do zásob
//    a nepočítá do IOB).
// ⭐ DK11 „nic nezmizí potichu":
//   * skrytý prostřik je vždy započtený v šedém řádku (0 ⇒ řádek není),
//   * dávka se schová jen tehdy, když je její jídlo VIDĚT v tomtéž výpisu
//     (filtr typů, hledání, konec výřezu „posledních 7" ⇒ dávka zůstane
//     samostatně). Lokálně zařazené dávky bez serverového id jídla
//     (`mealEventId == null`) jsou „volné" ⇒ samostatně.
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Výsledek [vyrezVypisu]: řádky k vykreslení + počet skrytých prostřiků.
@immutable
class VyrezVypisu<T> {
  const VyrezVypisu({required this.radky, required this.skrytychProstriku});

  /// Položky, které se vykreslí jako samostatné řádky (pořadí vstupu).
  final List<T> radky;

  /// Kolik prostřiků se ve výřezu schovalo (⇒ šedý řádek, když > 0).
  final int skrytychProstriku;
}

/// 💉 B7 (M1 + M2): vybere z [polozky] (seřazené od nejnovější) řádky
/// k vykreslení.
///
///  * [davka] — dávka inzulinu položky, `null` = položka není dávka;
///  * [serverIdJidla] — serverové id jídla položky, `null` = není jídlo
///    (nebo jídlo ještě nemá serverové id — pak k němu nic „nepřilne");
///  * [zobrazitProstriky] — `false` ⇒ prostřiky (`isPrime`) se nevykreslí
///    a započtou do [VyrezVypisu.skrytychProstriku];
///  * [vazanyProstrikPodJidlem] — Deník vykresluje pod jídlem VŠECHNY
///    přiřazené dávky (i prostřik) ⇒ `true`. Přehled pod jídlem ukazuje jen
///    součet skutečných dávek ⇒ `false` (přiřazený prostřik se pak chová
///    jako každý jiný prostřik — ⛔ nesmí zmizet v součtu, do kterého nepatří);
///  * [limit] — nejvýš tolik řádků („posledních 7" na Přehledu).
///
/// Přiřazená dávka, jejíž jídlo by kvůli [limit] z výpisu vypadlo, se ukáže
/// samostatně (⛔ nesmí zmizet s jídlem, které není vidět).
VyrezVypisu<T> vyrezVypisu<T>({
  required List<T> polozky,
  required InsulinDoseRow? Function(T polozka) davka,
  required int? Function(T polozka) serverIdJidla,
  required bool zobrazitProstriky,
  bool vazanyProstrikPodJidlem = true,
  int? limit,
}) {
  final jidla = <int>{};
  for (final p in polozky) {
    final id = serverIdJidla(p);
    if (id != null) jidla.add(id);
  }

  ({VyrezVypisu<T> vyrez, Set<int> chybi}) vyber(Set<int> vyloucena) {
    final radky = <T>[];
    final pohlcena = <int>{};
    var skryte = 0;
    for (final p in polozky) {
      if (limit != null && radky.length >= limit) break;
      final d = davka(p);
      if (d != null) {
        final jidlo = d.mealEventId;
        // M2: dávka k jídlu, které je ve výpisu ⇒ jen pod jídlem.
        if (jidlo != null &&
            jidla.contains(jidlo) &&
            !vyloucena.contains(jidlo) &&
            (vazanyProstrikPodJidlem || !d.isPrime)) {
          pohlcena.add(jidlo);
          continue;
        }
        // M1: prostřik podle volby.
        if (d.isPrime && !zobrazitProstriky) {
          skryte++;
          continue;
        }
      }
      radky.add(p);
    }
    final zobrazena = <int>{};
    for (final r in radky) {
      final id = serverIdJidla(r);
      if (id != null) zobrazena.add(id);
    }
    return (
      vyrez: VyrezVypisu<T>(radky: radky, skrytychProstriku: skryte),
      chybi: pohlcena.difference(zobrazena),
    );
  }

  // Jídlo, které se do výřezu nevešlo, dávky „nepohltí" ⇒ znovu bez něj.
  // Každé kolo přidá aspoň jedno jídlo ⇒ nejvýš tolik kol, kolik je jídel.
  var vyloucena = <int>{};
  var v = vyber(vyloucena);
  while (v.chybi.isNotEmpty) {
    vyloucena = <int>{...vyloucena, ...v.chybi};
    v = vyber(vyloucena);
  }
  return v.vyrez;
}

/// 💉 B7 (M2): součet SKUTEČNÝCH dávek přiřazených k jídlu [serverIdJidla]
/// (bez prostřiků a smazaných). `null` = žádná taková dávka / jídlo bez
/// serverového id ⇒ nic nepsat (⛔ ne „0 U" — neznámo ≠ 0).
double? soucetDavekJidla(
  Iterable<InsulinDoseRow> davky,
  int? serverIdJidla,
) {
  if (serverIdJidla == null) return null;
  var soucet = 0.0;
  var pocet = 0;
  for (final d in davky) {
    if (d.mealEventId != serverIdJidla || d.isPrime || d.isDeleted) continue;
    soucet += d.amount;
    pocet++;
  }
  return pocet == 0 ? null : soucet;
}

/// Záloha pro obrazovky bez `AppSettingsNotifier` v `getIt` (testy).
final ValueNotifier<bool> _nezobrazovatVychozi = ValueNotifier<bool>(false);

/// 💉 B7 (M1): živá hodnota volby „Zobrazovat prostřik pera" (Nastavení).
/// Bez registrovaného `AppSettingsNotifier` ⇒ výchozí „nezobrazovat".
/// ⛔ Obrazovky hodnotu jen ČTOU (mění ji jen Nastavení přes
/// `AppSettingsNotifier.setZobrazitProstrikPera`).
ValueNotifier<bool> zobrazitProstrikPeraListenable() {
  final gi = GetIt.instance;
  if (gi.isRegistered<AppSettingsNotifier>()) {
    return gi<AppSettingsNotifier>().zobrazitProstrikPera;
  }
  return _nezobrazovatVychozi;
}

/// 💉 B7 (M1): nenápadný šedý řádek „N prostřiků skryto · zobrazit".
/// Při [pocet] ≤ 0 se nevykreslí nic.
class SkryteProstrikyRadek extends StatelessWidget {
  const SkryteProstrikyRadek({
    super.key,
    required this.pocet,
    required this.onZobrazit,
  });

  /// Klíč řádku (testy, dohledání v Deníku i na Přehledu).
  static const Key radekKey = Key('b7_skryte_prostriky');

  final int pocet;

  /// Ťuknutí: dočasně ukázat prostřiky v tomhle výpisu (⛔ volbu
  /// v Nastavení nemění).
  final VoidCallback onZobrazit;

  @override
  Widget build(BuildContext context) {
    if (pocet <= 0) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    return InkWell(
      key: radekKey,
      onTap: onZobrazit,
      child: ConstrainedBox(
        // 48 dp plocha dotyku i u drobného šedého textu.
        constraints: const BoxConstraints(minHeight: 48),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: Row(
            children: [
              Icon(
                Icons.visibility_off_outlined,
                size: 16,
                color: context.gb.text3,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  '${l10n.b7PrimesHidden(pocet)} · ${l10n.b7PrimesShow}',
                  style: DT.font(fontSize: 12.5, color: context.gb.text3),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
