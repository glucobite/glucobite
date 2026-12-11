// 🧮 U6-7 (majitel 13. 10. 2026, podnět testera) — uložení volby
// „Výpočet dávky: zobrazit rozpis automaticky".
//
// 🗣️ Majitel: rozpis výpočtu (Jídlo / Úpravy / rovnice) na kartě
// „Doporučená dávka" ať je ve výchozím stavu SBALENÝ — *„aby to tolik
// netriggerovalo člověka a nezahlcovalo informacemi; důležité je velké
// hlavní číslo; když chce, vždy může rozkliknout"*.
//
// 💾 Jen LOKÁLNĚ v SharedPreferences (vzhled telefonu, stejně jako
//    `PenPrimeDisplayStore`). ⛔ Na server se nesynchronizuje.
// ⛔ JEN ZOBRAZENÍ: výpočet dávky, čísla, „Na pero", varování ani alarmy
//    tuhle volbu nečtou. Varování a velké číslo jsou na kartě VŽDY vidět.
// ⭐ Chyba čtení/zápisu ⛔ nikdy neshodí appku ⇒ výchozí „sbaleno".
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';

class RozpisVypoctuStore {
  const RozpisVypoctuStore();

  /// Výchozí hodnota (nic uloženo / nečitelné): rozpis je SBALENÝ.
  static const bool vychozi = false;

  /// Živá hodnota pro kartu dávky (čte ji při otevření karty). Plní ji
  /// [load] (start appky přes `AppSettingsNotifier.load`) a [save].
  static final ValueNotifier<bool> zobrazitAutomaticky =
      ValueNotifier<bool>(vychozi);

  /// Načte volbu; cokoli divného ⇒ [vychozi].
  Future<bool> load() async {
    var hodnota = vychozi;
    try {
      final prefs = await SharedPreferences.getInstance();
      hodnota = prefs.getBool(PrefKeys.showBolusBreakdown) ?? vychozi;
    } catch (e) {
      debugPrint('[RozpisVypoctuStore] čtení selhalo: $e');
    }
    zobrazitAutomaticky.value = hodnota;
    return hodnota;
  }

  /// Uloží volbu (hned platí pro nově otevřené karty). Selhání zápisu jen
  /// zaloguje (volba platí do restartu).
  Future<void> save(bool zobrazit) async {
    zobrazitAutomaticky.value = zobrazit;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(PrefKeys.showBolusBreakdown, zobrazit);
    } catch (e) {
      debugPrint('[RozpisVypoctuStore] zápis selhal: $e');
    }
  }
}
