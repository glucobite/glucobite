import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

/// M120: Custom dark theme with GlucoBite brand colors.
/// V3 DESIGN: Přepsáno na V3 tokeny (viz design_tokens.dart).
/// Legacy konstanty (accentOrange, bgMain, …) zůstávají kvůli zpětné
/// kompatibilitě, ale hodnoty jsou přemapované na nejbližší V3 tokeny.
///
/// 🌗 RUN8 B9 (5. 11. 2026): obě témata staví JEDEN builder [_build]
/// z barev [GbColors] (tmavé = 1 : 1 dnešní `DT`, světlé = nové). Tmavé
/// téma je beze změny — hlídá `svetly_rezim_tema_2026_11_05_test.dart`
/// (hodnoty opsané natvrdo z verze před B9).
class AppTheme {
  AppTheme._();

  // V3 DESIGN: Brand colors — přemapováno na V3 paletu.
  static const accentOrange = DT.accent; // #E0954E (copper)
  static const accentGreen = DT.gluIn; // #5BC97C
  static const errorRed = DT.bad; // #E85F57
  static const bgMain = DT.bg; // #131009
  static const bgCard = DT.surface; // #1E1810
  static const bgElement = DT.surface2; // #2A2117
  static const border = DT.border; // #34291C
  static const textPrimary = DT.text; // #F4EEE6
  static const textSecondary = DT.text2; // #B8AC9E
  static const navBar = DT.bg; // #131009

  /// 🌗 RUN8 B9: SKUTEČNÉ světlé téma (barvy [GbColors.light]).
  ///
  /// Historie: T1-F (O7b = B, 30. 9. 2026) tu vracel tmavé téma, protože
  /// obrazovky braly barvy natvrdo z tmavých `DT.*`. Od B9 mají barvy
  /// i světlou sadu ([GbColors]) a obrazovky se na ni postupně převádějí.
  /// ⚠️ Dokud není převod hotový, appka světlý režim NEZAPNE —
  /// `AppSettingsNotifier.effectiveThemeMode` vrací vždy tmavý.
  ///
  /// [accent] = TMAVÁ předvolba z Nastavení (`notifier.accent.palette`);
  /// sama se převede na světlou variantu téže barvy
  /// ([AccentPreset.lightPalette]). Neznámá sada ⇒ světlá měděná.
  static ThemeData light({AccentPalette accent = AccentPalette.copper}) =>
      _build(GbColors.light, lightAccentFor(accent));

  /// Světlá varianta akcentu k dané (tmavé i světlé) sadě.
  static AccentPalette lightAccentFor(AccentPalette accent) {
    for (final p in AccentPreset.values) {
      if (p.palette == accent || p.lightPalette == accent) {
        return p.lightPalette;
      }
    }
    return AccentPalette.copperLight;
  }

  // V3 DESIGN: kompletní dark theme dle V3 design systému.
  // 🎨 T1-F: [accent] = zvolená akcentní barva (výchozí měděná = dnešek).
  // ⛔ Barvy glykémie / stavů (secondary = gluIn, error = bad, tertiary =
  //    info) na akcentu NEZÁVISÍ.
  static ThemeData dark({AccentPalette accent = AccentPalette.copper}) =>
      _build(GbColors.dark, accent);

  static ThemeData _build(GbColors c, AccentPalette accent) {
    final brightness = c.brightness;
    final ColorScheme scheme;
    // ⭐ U14 / E7 C (UX1): „kontejner" akcentu (karta dávky, vybraná volba
    // v průvodci) = plocha s NÁDECHEM akcentu + hlavní text (návrh G),
    // ⛔ ne plná měď. Dřív `primaryContainer` = akcent ⇒ text 2,12 : 1,
    // bílá 2,45 : 1. Teď text 12,0 : 1 (měď #392A19); karta dávky má navíc
    // rámeček v akcentu. Hlídá `u14_e7_kontrast_2026_10_18_test.dart`.
    final primaryContainer = Color.alphaBlend(accent.accentTint, c.surface);
    if (brightness == Brightness.dark) {
      scheme = ColorScheme.dark(
        primary: accent.accent,
        onPrimary: accent.onAccent,
        primaryContainer: primaryContainer,
        onPrimaryContainer: c.text,
        secondary: c.gluIn,
        onSecondary: c.onGood,
        surface: c.surface,
        onSurface: c.text,
        // ⭐ U4 (11. 10. 2026): tlumený, ale čitelný text (popisky, poznámky).
        // Bez něj `ColorScheme.dark` dosadí `onSurface` ⇒ „tlumený" text byl
        // stejně výrazný jako hlavní. `DT.text2` dává vůči surface / surface2
        // kontrast ≈ 7 : 1 (WCAG AA ≥ 4,5). Hlídá
        // `test/presentation/u4_vykani_data_tema_2026_10_11_test.dart`.
        onSurfaceVariant: c.text2,
        surfaceContainerLowest: c.bg,
        surfaceContainerLow: c.surface,
        surfaceContainer: c.surface2,
        surfaceContainerHigh: c.surface2,
        surfaceContainerHighest: c.surface3,
        error: c.bad,
        onError: c.onBad,
        outline: c.border2,
        outlineVariant: c.border,
        tertiary: c.info,
        // ⭐ U14 / E7 C (UX6): informační pruhy (`tertiaryContainer`) = tmavě
        // modrá + světlý text. Dřív = `info` #5AA6E0 s textem 2,3–2,6 : 1.
        tertiaryContainer: c.infoBg,
        onTertiaryContainer: c.infoText,
      );
    } else {
      scheme = ColorScheme.light(
        primary: accent.accent,
        onPrimary: accent.onAccent,
        primaryContainer: primaryContainer,
        onPrimaryContainer: c.text,
        secondary: c.gluIn,
        onSecondary: c.onGood,
        surface: c.surface,
        onSurface: c.text,
        onSurfaceVariant: c.text2,
        surfaceContainerLowest: c.surface,
        surfaceContainerLow: c.bg,
        surfaceContainer: c.surface2,
        surfaceContainerHigh: c.surface2,
        surfaceContainerHighest: c.surface3,
        error: c.bad,
        onError: c.onBad,
        outline: c.border2,
        outlineVariant: c.border,
        tertiary: c.info,
        tertiaryContainer: c.infoBg,
        onTertiaryContainer: c.infoText,
      );
    }

    // E6 (2026-08): Hanken Grotesk z ASSETŮ (dřív google_fonts = stahování za
    // běhu → bez internetu rozsypaná sazba při prvním spuštění).
    // Barvy textu z tokenů.
    final textTheme =
        ThemeData(brightness: brightness, useMaterial3: true)
            .textTheme
            .apply(
              fontFamily: DT.fontFamily,
              bodyColor: c.text,
              displayColor: c.text,
            );

    // Nevybraný jezdec přepínače (tmavý = dnešní #CFC3B4).
    final thumbOff = c.knobOff;

    return ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      extensions: <ThemeExtension<dynamic>>[accent, c],
      brightness: brightness,
      scaffoldBackgroundColor: c.bg,
      cardColor: c.surface,
      dividerColor: c.border,
      textTheme: textTheme,
      appBarTheme: AppBarTheme(
        backgroundColor: c.bg,
        foregroundColor: c.text,
        elevation: 0,
        surfaceTintColor: Colors.transparent,
        // V3: topbar titul 23px/800, letterSpacing -0.3
        titleTextStyle: TextStyle(
          fontFamily: DT.fontFamily,
          fontSize: 21,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.3,
          color: c.text,
        ),
      ),
      cardTheme: CardThemeData(
        color: c.surface,
        elevation: 0,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(DT.rCard),
          side: BorderSide(color: c.border, width: 1),
        ),
      ),
      bottomNavigationBarTheme: BottomNavigationBarThemeData(
        backgroundColor: c.bg,
        selectedItemColor: accent.accent,
        unselectedItemColor: c.text3,
        selectedLabelStyle:
            const TextStyle(fontSize: 11, fontWeight: FontWeight.w600),
        unselectedLabelStyle:
            const TextStyle(fontSize: 11, fontWeight: FontWeight.w600),
        type: BottomNavigationBarType.fixed,
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: c.bg,
        indicatorColor: accent.accentTint,
        surfaceTintColor: Colors.transparent,
      ),
      drawerTheme: DrawerThemeData(
        backgroundColor: c.bg,
        surfaceTintColor: Colors.transparent,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: c.surface2,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(DT.rBtn),
          borderSide: BorderSide(color: c.border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(DT.rBtn),
          borderSide: BorderSide(color: c.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(DT.rBtn),
          borderSide: BorderSide(color: accent.accent, width: 1.5),
        ),
        hintStyle: TextStyle(color: c.text3),
        labelStyle: TextStyle(color: c.text2),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: accent.accent,
          foregroundColor: accent.onAccent,
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 15),
          textStyle: const TextStyle(
            fontFamily: DT.fontFamily,
            fontSize: 15.5,
            fontWeight: FontWeight.w700,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(DT.rBtn),
          ),
        ),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          backgroundColor: accent.accent,
          foregroundColor: accent.onAccent,
          elevation: 0,
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 15),
          textStyle: const TextStyle(
            fontFamily: DT.fontFamily,
            fontSize: 15.5,
            fontWeight: FontWeight.w700,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(DT.rBtn),
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: accent.accent,
          side: BorderSide(color: c.border2),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 15),
          textStyle: const TextStyle(
            fontFamily: DT.fontFamily,
            fontSize: 15.5,
            fontWeight: FontWeight.w700,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(DT.rBtn),
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(foregroundColor: accent.accent),
      ),
      segmentedButtonTheme: SegmentedButtonThemeData(
        style: ButtonStyle(
          backgroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return c.surface3;
            }
            return Colors.transparent;
          }),
          foregroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return c.text;
            }
            return c.text2;
          }),
          side: WidgetStateProperty.all(
            BorderSide(color: c.border, width: 1),
          ),
        ),
      ),
      switchTheme: SwitchThemeData(
        trackColor: WidgetStateProperty.resolveWith((states) =>
            states.contains(WidgetState.selected)
                ? accent.accent
                : c.surface3,),
        thumbColor: WidgetStateProperty.resolveWith((states) =>
            states.contains(WidgetState.selected)
                ? Colors.white
                : thumbOff,),
        trackOutlineColor: WidgetStateProperty.resolveWith((states) =>
            states.contains(WidgetState.selected)
                ? accent.accent
                : c.border2,),
      ),
      bottomSheetTheme: BottomSheetThemeData(
        backgroundColor: c.surface,
        surfaceTintColor: Colors.transparent,
        modalBackgroundColor: c.surface,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(26)),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: c.surface3,
        contentTextStyle: TextStyle(
          fontFamily: DT.fontFamily,
          fontSize: 13.5,
          fontWeight: FontWeight.w600,
          color: c.text,
        ),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(DT.rBtn),
          side: BorderSide(color: c.border2),
        ),
        behavior: SnackBarBehavior.floating,
      ),
      progressIndicatorTheme: ProgressIndicatorThemeData(color: accent.accent),
      listTileTheme: ListTileThemeData(
        iconColor: accent.accent,
        textColor: c.text,
      ),
      dividerTheme: DividerThemeData(color: c.border, thickness: 1),
      popupMenuTheme: PopupMenuThemeData(
        color: c.surface2,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(DT.rBtn),
          side: BorderSide(color: c.border),
        ),
      ),
      // ⭐ U14 / E7 C (UX2): vybraný čip = text `onAccent` na akcentu
      // (7,2 : 1) + ✓. Dřív text `text2` / `accentStrong` na akcentu
      // 1,1–1,17 : 1 — uživatel neviděl, co zvolil. Nevybraný = text2 na
      // surface.
      chipTheme: ChipThemeData(
        backgroundColor: c.surface,
        selectedColor: accent.accent,
        checkmarkColor: accent.onAccent,
        showCheckmark: true,
        side: BorderSide(color: c.border2),
        labelStyle: TextStyle(
          fontFamily: DT.fontFamily,
          fontSize: 13.5,
          fontWeight: FontWeight.w600,
          color: WidgetStateColor.resolveWith(
            (states) => states.contains(WidgetState.selected)
                ? accent.onAccent
                : c.text2,
          ),
        ),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(DT.rPill),
        ),
      ),
    );
  }
}
