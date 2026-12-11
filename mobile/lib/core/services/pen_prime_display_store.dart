// 💉 B7 (M1, 30. 9. 2026) — uložení volby „Zobrazovat prostřik pera".
//
// 🗣️ Tester + majitel (30. 9.): prostřiky pera („test průtoku") zaplevelují
// Deník i „Poslední záznamy" ⇒ výchozí je NEZOBRAZOVAT (jeden šedý řádek
// „N prostřiků skryto · zobrazit"). Zapnutá volba = chování do 1.20.0.
//
// 💾 Jen LOKÁLNĚ v SharedPreferences (vzhled telefonu, stejně jako akcent —
//    `core/theme/accent_store.dart`). ⛔ Na server se nesynchronizuje.
// ⛔ JEN ZOBRAZENÍ: prostřik se dál počítá do zásob a NEpočítá do IOB —
//    tahle volba na to nesahá (nečte ji nic v cestě dávky / IOB / alarmů).
// ⭐ Chyba čtení/zápisu ⛔ nikdy neshodí appku ⇒ výchozí „nezobrazovat".
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';

class PenPrimeDisplayStore {
  const PenPrimeDisplayStore();

  /// Výchozí hodnota (nic uloženo / nečitelné): prostřiky se NEzobrazují.
  static const bool vychozi = false;

  /// Načte volbu; cokoli divného ⇒ [vychozi].
  Future<bool> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getBool(PrefKeys.showPenPrime) ?? vychozi;
    } catch (e) {
      debugPrint('[PenPrimeDisplayStore] čtení selhalo: $e');
      return vychozi;
    }
  }

  /// Uloží volbu. Selhání jen zaloguje (volba platí do restartu).
  Future<void> save(bool zobrazit) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(PrefKeys.showPenPrime, zobrazit);
    } catch (e) {
      debugPrint('[PenPrimeDisplayStore] zápis selhal: $e');
    }
  }
}
