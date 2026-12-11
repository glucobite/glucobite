// 🎨 T1-F (T1-13, O7 C) — uložení zvolené akcentní barvy.
//
// 💾 Jen LOKÁLNĚ v SharedPreferences (kosmetika zařízení).
// ⛔ Na server se NEsynchronizuje — `theme_mode` se sice zálohuje přes
//    `AppSettingsSyncService`, ale přidání akcentu by chtělo backend
//    (otázka v `docs/tester1/zaznamy/T1-F.md`). Po přeinstalaci ⇒ měděná.
// ⭐ Chyba čtení/zápisu ⛔ nikdy neshodí appku ⇒ výchozí měděná.
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/theme/accent_palette.dart';

class AccentStore {
  const AccentStore();

  /// ⚠️ Klíč v SharedPreferences — ⛔ NEMĚNIT (ztratila by se volba).
  /// PŘEDAT (integrace): zařadit do `PrefKeys` + `AccountSwitchCleanup`.
  static const String prefKey = 'app_accent_color';

  /// Načte uloženou předvolbu; cokoli divného ⇒ [AccentPreset.defaultPreset].
  Future<AccentPreset> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return AccentPreset.fromId(prefs.getString(prefKey));
    } catch (e) {
      debugPrint('[AccentStore] čtení selhalo: $e');
      return AccentPreset.defaultPreset;
    }
  }

  /// Uloží předvolbu. Selhání jen zaloguje (volba platí do restartu).
  Future<void> save(AccentPreset preset) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(prefKey, preset.id);
    } catch (e) {
      debugPrint('[AccentStore] zápis selhal: $e');
    }
  }
}
