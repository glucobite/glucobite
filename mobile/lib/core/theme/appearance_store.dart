// 🌗 RUN8 B9 (5. 11. 2026) — uložení volby VZHLEDU: Tmavý / Světlý /
// Podle systému.
//
// ⭐ Výchozí = TMAVÝ (dnešek). Dokud uživatel v Nastavení nepřepne, nic se
//    nemění.
// ⚠️ ZÁMĚRNĚ NOVÝ klíč, ⛔ ne starý `theme_mode` (`UserSettingsService`):
//    ten mohl ve staré verzi (před T1-F, 30. 9. 2026) zůstat na 'light' /
//    'system' a navíc se zálohuje na server a obnovuje
//    (`AppSettingsSyncService`). Kdyby se četl, část lidí by po aktualizaci
//    DOSTALA světlý režim, aniž by o něj požádala.
// 💾 Jen LOKÁLNĚ v SharedPreferences (kosmetika zařízení), stejně jako
//    akcent (`accent_store.dart`). Po přeinstalaci ⇒ tmavý.
// ⭐ Chyba čtení/zápisu ⛔ nikdy neshodí appku ⇒ tmavý.
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Volba vzhledu v Nastavení.
///
/// ⚠️ [id] se ukládá do telefonu — ⛔ NEPŘEJMENOVÁVAT.
enum AppearanceMode {
  dark('dark', ThemeMode.dark),
  light('light', ThemeMode.light),
  system('system', ThemeMode.system);

  const AppearanceMode(this.id, this.themeMode);

  /// Stabilní klíč pro úložiště.
  final String id;

  /// Odpovídající režim `MaterialApp.themeMode`.
  final ThemeMode themeMode;

  /// ⭐ Výchozí = dnešní tmavý vzhled.
  static const AppearanceMode defaultMode = AppearanceMode.dark;

  /// Uložená hodnota → volba. Neznámá / chybějící / poškozená ⇒
  /// [defaultMode] (⛔ nikdy výjimka).
  static AppearanceMode fromId(String? id) {
    for (final m in AppearanceMode.values) {
      if (m.id == id) return m;
    }
    return defaultMode;
  }
}

class AppearanceStore {
  const AppearanceStore();

  /// ⚠️ Klíč v SharedPreferences — ⛔ NEMĚNIT (ztratila by se volba).
  /// ⛔ NESMÍ být `theme_mode` (viz hlavička souboru).
  /// = `PrefKeys.appVzhledRezim`, zařazený v
  /// `AccountSwitchCleanup.prefsZarizeni` (vzhled telefonu, nemaže se).
  static const String prefKey = 'app_vzhled_rezim';

  /// Načte uloženou volbu; cokoli divného ⇒ [AppearanceMode.defaultMode].
  Future<AppearanceMode> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final v = prefs.get(prefKey);
      return AppearanceMode.fromId(v is String ? v : null);
    } catch (e) {
      debugPrint('[AppearanceStore] čtení selhalo: $e');
      return AppearanceMode.defaultMode;
    }
  }

  /// Uloží volbu. Selhání jen zaloguje (volba platí do restartu).
  Future<void> save(AppearanceMode mode) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(prefKey, mode.id);
    } catch (e) {
      debugPrint('[AppearanceStore] zápis selhal: $e');
    }
  }
}
