import 'package:flutter/material.dart';

import 'package:mobile/core/services/pen_prime_display_store.dart';
import 'package:mobile/core/services/rozpis_vypoctu_store.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/accent_store.dart';
import 'package:mobile/core/theme/appearance_store.dart';

/// App-level notifier that holds locale and theme mode.
/// Listened to by MaterialApp to trigger immediate UI rebuilds
/// when language or theme changes in Wizard or Settings.
class AppSettingsNotifier extends ChangeNotifier {
  AppSettingsNotifier({
    required UserSettingsService settingsService,
    AccentStore accentStore = const AccentStore(),
    PenPrimeDisplayStore penPrimeDisplayStore = const PenPrimeDisplayStore(),
    RozpisVypoctuStore rozpisVypoctuStore = const RozpisVypoctuStore(),
    AppearanceStore appearanceStore = const AppearanceStore(),
  })  : _settings = settingsService,
        _accentStore = accentStore,
        _appearanceStore = appearanceStore,
        _penPrimeStore = penPrimeDisplayStore,
        _rozpisStore = rozpisVypoctuStore;

  final UserSettingsService _settings;
  final AccentStore _accentStore;
  final AppearanceStore _appearanceStore;
  final PenPrimeDisplayStore _penPrimeStore;
  final RozpisVypoctuStore _rozpisStore;

  /// 🧮 U6-7: „Výpočet dávky: zobrazit rozpis automaticky" (⭐ výchozí NE).
  /// Sdílený [ValueNotifier] ze store — karta dávky ho čte i bez GetIt.
  /// ⛔ Jen zobrazení — výpočet dávky ani varování tuhle hodnotu nečtou.
  ValueNotifier<bool> get zobrazitRozpisVypoctu =>
      RozpisVypoctuStore.zobrazitAutomaticky;

  /// 🧮 U6-7: změna volby v Nastavení — hned platí pro nově otevřené karty
  /// a uloží se (jen lokálně). ⛔ ne `notifyListeners()` (celá appka).
  Future<void> setZobrazitRozpisVypoctu(bool zobrazit) =>
      _rozpisStore.save(zobrazit);

  /// 💉 B7 (M1): zobrazovat prostřik pera v Deníku a v „Posledních
  /// záznamech"? ⭐ Výchozí NE (šedý řádek „N prostřiků skryto").
  ///
  /// Vlastní [ValueNotifier] schválně — ⛔ ne `notifyListeners()` celého
  /// notifieru: ten poslouchá `MaterialApp` (překreslení celé appky
  /// s animací tématu) i přehled (znovu načte nastavení do blocu).
  /// ⛔ Jen zobrazení — IOB, výpočet dávky ani zásoby tuhle hodnotu nečtou.
  final ValueNotifier<bool> zobrazitProstrikPera =
      ValueNotifier<bool>(PenPrimeDisplayStore.vychozi);

  /// 💉 B7 (M1): změna volby v Nastavení — hned platí (Deník i přehled
  /// poslouchají [zobrazitProstrikPera]) a uloží se (jen lokálně).
  Future<void> setZobrazitProstrikPera(bool zobrazit) async {
    zobrazitProstrikPera.value = zobrazit;
    await _penPrimeStore.save(zobrazit);
  }

  Locale _locale = const Locale('cs');
  // 🌗 RUN8 B9 (5. 11. 2026): režim podle volby „Tmavý / světlý režim"
  // (`AppearanceStore`, klíč `app_vzhled_rezim`). ⭐ Výchozí TMAVÝ.
  // ⛔ Starý `theme_mode` (`UserSettingsService`) se pro téma NEČTE — viz
  // [effectiveThemeMode].
  AppearanceMode _appearance = AppearanceMode.defaultMode;

  Locale get locale => _locale;

  /// Zvolený vzhled (Tmavý / Světlý / Podle systému).
  AppearanceMode get appearance => _appearance;

  /// Režim pro `MaterialApp.themeMode`.
  ThemeMode get themeMode => _appearance.themeMode;

  // 🎨 T1-F (O7 C): zvolená akcentní barva. Výchozí měděná = dnešní vzhled.
  AccentPreset _accent = AccentPreset.defaultPreset;
  AccentPreset get accent => _accent;

  /// Load persisted values — call once at app start.
  Future<void> load() async {
    final lang = await _settings.getLanguage();
    _locale = Locale(lang);

    // 🌗 RUN8 B9: store nikdy nevyhodí — při chybě tmavý.
    _appearance = await _appearanceStore.load();

    // ⭐ AccentStore nikdy nevyhodí — při chybě vrátí měděnou.
    _accent = await _accentStore.load();

    // 💉 B7 (M1): store nikdy nevyhodí — při chybě „nezobrazovat".
    zobrazitProstrikPera.value = await _penPrimeStore.load();

    // 🧮 U6-7: store nikdy nevyhodí — při chybě „sbaleno"; plní i
    // [zobrazitRozpisVypoctu].
    await _rozpisStore.load();
  }

  /// 🎨 T1-F: změna akcentní barvy — okamžitě překreslí appku a uloží
  /// (jen lokálně, viz `accent_store.dart`).
  Future<void> setAccent(AccentPreset preset) async {
    if (preset == _accent) return;
    _accent = preset;
    notifyListeners();
    await _accentStore.save(preset);
  }

  /// Change locale and persist.
  Future<void> setLocale(String languageCode) async {
    _locale = Locale(languageCode);
    await _settings.setLanguage(languageCode);
    notifyListeners();
  }

  /// 🌗 RUN8 B9: změna volby vzhledu — hned překreslí appku a uloží
  /// (jen lokálně, viz `appearance_store.dart`).
  Future<void> setAppearance(AppearanceMode mode) async {
    if (mode == _appearance) return;
    _appearance = mode;
    notifyListeners();
    await _appearanceStore.save(mode);
  }

  /// LEGACY: uloží starou hodnotu `theme_mode` (záloha / obnova nastavení).
  /// 🌗 RUN8 B9: ⛔ volbu vzhledu NEMĚNÍ (ta je v [setAppearance]) — starý
  /// klíč mohl zůstat na 'light' ze staré verze.
  Future<void> setThemeMode(String mode) async {
    await _settings.setThemeMode(mode);
  }

  /// C3: generický „pingni posluchače" — používá se k vynucení re-renderu
  /// stránek (např. dashboard graf) po změně nastavení, které tento notifier
  /// přímo nedrží (vyhlazování CGM se ukládá v UserSettingsService).
  void pingListeners() => notifyListeners();

  /// 🌗 T1-F (O7b = B, 30. 9. 2026): STARÁ hodnota `theme_mode` vede vždy
  /// na tmavý režim. 🌗 RUN8 B9: platí dál — světlý režim se zapíná JEN
  /// novou volbou ([setAppearance] / `AppearanceStore`), ⛔ nikdy starým
  /// klíčem (mohl zůstat na 'light' a obnovuje se ze zálohy na serveru).
  ///
  /// ⚠️ Týká se i 'system': na telefonu ve světlém režimu by „Systém" otevřel
  /// stejné rozbité světlé téma (bezpečnější varianta, otázka v záznamu T1-F).
  /// ⭐ Uloženou hodnotu ⛔ NEPŘEPISUJEME — až bude světlý režim hotový,
  /// dá se k volbě uživatele vrátit.
  @visibleForTesting
  static ThemeMode effectiveThemeMode(String stored) {
    switch (stored) {
      case 'dark':
        return ThemeMode.dark;
      case 'light':
      case 'system':
      default:
        // Dřív: 'light' → ThemeMode.light, ostatní → ThemeMode.system.
        return ThemeMode.dark;
    }
  }
}
