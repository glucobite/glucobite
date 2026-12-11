// V3 DESIGN: Centrální design tokeny GlucoBite V3.
// Zdroj: `_UI a UX/ClaudeDesign - GlucoBite/GlucoBite V3.html` (CSS :root)
// + `app/core.js` (gluZone/gluColor helpery).
//
// Všechny barvy, spacing, radii a typografické helpery V3 designu.
// Použití: `import 'package:mobile/core/theme/design_tokens.dart';`

import 'package:flutter/material.dart';

/// V3 DESIGN — design tokeny (DT = Design Tokens).
class DT {
  DT._();

  // ---- Surfaces (warm dark) ----
  static const bg = Color(0xFF131009);
  static const surface = Color(0xFF1E1810);
  static const surface2 = Color(0xFF2A2117);
  static const surface3 = Color(0xFF352A1D);
  static const border = Color(0xFF34291C);
  static const border2 = Color(0xFF463726);

  // ---- Accent (refined copper) ----
  static const accent = Color(0xFFE0954E);
  static const accentStrong = Color(0xFFEBA45E);
  static const accentPress = Color(0xFFC47F3E);

  /// rgba(224,149,78,.14)
  static const accentTint = Color(0x24E0954E);

  /// rgba(224,149,78,.22)
  static const accentTint2 = Color(0x38E0954E);

  /// Tmavý text na accent pozadí (btn-primary color #221604).
  static const onAccent = Color(0xFF221604);

  // ---- Glucose zones (TIR semafor — jednotné napříč aplikací) ----
  static const gluIn = Color(0xFF5BC97C);
  /// R6 (majitel 6. 11. 2026 „Zesílit“): dřív `#E85F57` — na zvýrazněné
  /// ploše `surface3` jen 4,14 : 1 a na vlastním nádechu 4,43 : 1. `#EA6C64`
  /// = týž odstín a sytost, jen o 2,5 % světlejší ⇒ 4,55 / 4,79 : 1.
  /// Hlídá `test/core/theme/svetly_rezim_kontrast_2026_11_05_test.dart`.
  static const gluLow = Color(0xFFEA6C64);

  /// ⭐ U14 / E7 C (UX4, majitel 18. 10. 2026): „vysoko" = ŽLUTÁ (návrh G),
  /// ⛔ ne měď. Dřív `#E6A93E` — od akcentu `#E0954E` jen 1,18 : 1 (splývaly:
  /// IOB, tlačítka i hyperglykémie jednou barvou). `#F2D35B`: vůči akcentu
  /// 1,66 : 1 (jiný odstín), vůči bg 12,9 : 1, surface 11,9 : 1. Hodnota nad
  /// cílem nese navíc ▲ (`BigGlucoseReadout`) — barva není jediný nositel.
  /// Hlídá `test/core/theme/u14_e7_kontrast_2026_10_18_test.dart`.
  static const gluHigh = Color(0xFFF2D35B);

  /// rgba(91,201,124,.14)
  static const gluInTint = Color(0x245BC97C);

  /// rgba(234,108,100,.13) — R6: tón nového [gluLow].
  static const gluLowTint = Color(0x21EA6C64);

  /// rgba(242,211,91,.16) — U14 / E7: tón nového [gluHigh].
  static const gluHighTint = Color(0x29F2D35B);

  // ---- Text ----
  static const text = Color(0xFFF4EEE6);
  static const text2 = Color(0xFFB8AC9E);

  /// Třetí (nejtlumenější) úroveň textu — popisky, osy, nevybraná navigace.
  ///
  /// A11Y01 (audit 2026-09-23, vlna V6-E): původní `#82766A` měl vůči
  /// tmavým plochám kontrast jen 4,3 / 4,0 / 3,6 / 3,2 : 1 (bg / surface /
  /// surface2 / surface3) — pod WCAG AA 4,5 : 1 pro malý text. `#A09383`
  /// (stejný teplý šedý tón, jen světlejší) dává 6,3 / 5,9 / 5,3 / 4,7 : 1
  /// a zůstává zřetelně tlumenější než [text2] (hierarchie textu zachována).
  /// Hlídá `test/core/theme/kontrast_2026_09_2x_test.dart`.
  static const text3 = Color(0xFFA09383);

  // ---- Status ----
  static const good = Color(0xFF5BC97C);
  static const warn = Color(0xFFE6A93E);
  static const bad = Color(0xFFEA6C64); // R6: = [gluLow] (dřív #E85F57)
  static const info = Color(0xFF5AA6E0);

  /// rgba(90,166,224,.16)
  static const infoTint = Color(0x295AA6E0);

  /// ⭐ U14 / E7 C (UX6): informační pruh = TMAVĚ modrá plocha + světlý text
  /// (návrh G). Dřív text na `info` #5AA6E0 = 2,3–2,6 : 1. Teď
  /// [infoText] / [infoBg] = 13,1 : 1, `text` / [infoBg] = 14,2 : 1,
  /// ikona / rámeček [infoLine] / [infoBg] = 8,9 : 1.
  static const infoBg = Color(0xFF13212D);
  static const infoText = Color(0xFFD6E8F7);
  static const infoLine = Color(0xFF8EC5F0);

  // ---- Radius ----
  static const double rCard = 18;
  static const double rBtn = 14;
  static const double rChip = 11;
  static const double rPill = 999;

  // ---- Spacing scale (4-based) ----
  static const double s1 = 4;
  static const double s2 = 8;
  static const double s3 = 12;
  static const double s4 = 16;
  static const double s5 = 20;
  static const double s6 = 24;
  static const double s8 = 32;

  // ---- Cílové rozmezí glykémie (default, mmol/L) ----
  static const double targetLow = 3.9;
  static const double targetHigh = 10.0;

  // ------------------------------------------------------------------
  // Typografie — Hanken Grotesk (400/500/600/700/800)
  // ------------------------------------------------------------------

  /// Tabulkové číslice (pro glykémii, dávky, statistiky).
  static const List<FontFeature> tnumFeatures = [
    FontFeature.tabularFigures(),
  ];

  /// E6 (2026-08): rodina fontu ZABALENÉHO V APK (viz `fonts:` v pubspec.yaml).
  ///
  /// Dřív se sázelo přes `GoogleFonts.hankenGrotesk(...)`, což font STAHUJE
  /// při prvním použití. Bez připojení (první spuštění v čekárně) se proto
  /// vykreslil náhradní systémový font — jiné metriky, rozsypaná sazba.
  /// Konstanta se používá i v `app_theme.dart`; jméno musí sedět na `family:`
  /// v pubspec.yaml.
  static const String fontFamily = 'HankenGrotesk';

  /// Základní font helper — Hanken Grotesk z assetů (žádná síť).
  static TextStyle font({
    double fontSize = 14,
    FontWeight fontWeight = FontWeight.w400,
    Color color = text,
    double? letterSpacing,
    double? height,
    bool tnum = false,
  }) {
    return TextStyle(
      fontFamily: fontFamily,
      fontSize: fontSize,
      fontWeight: fontWeight,
      color: color,
      letterSpacing: letterSpacing,
      height: height,
      fontFeatures: tnum ? tnumFeatures : null,
    );
  }

  /// Velký display readout (58px/800, letterSpacing -2, tnum).
  static TextStyle display({Color color = text, double fontSize = 58}) => font(
        fontSize: fontSize,
        fontWeight: FontWeight.w800,
        color: color,
        letterSpacing: -2,
        height: 0.92,
        tnum: true,
      );

  /// Titulek (sekce, topbar) — 800.
  static TextStyle title({
    double fontSize = 20,
    Color color = text,
    FontWeight fontWeight = FontWeight.w800,
  }) =>
      font(
        fontSize: fontSize,
        fontWeight: fontWeight,
        color: color,
        letterSpacing: -0.3,
      );

  /// Body text.
  static TextStyle body({
    double fontSize = 14,
    Color color = text,
    FontWeight fontWeight = FontWeight.w400,
    double? height,
  }) =>
      font(
        fontSize: fontSize,
        fontWeight: fontWeight,
        color: color,
        height: height,
      );

  /// Label (chip, badge, tile label).
  static TextStyle label({
    double fontSize = 12,
    Color color = text2,
    FontWeight fontWeight = FontWeight.w600,
    double? letterSpacing,
  }) =>
      font(
        fontSize: fontSize,
        fontWeight: fontWeight,
        color: color,
        letterSpacing: letterSpacing,
      );

  /// Číselná varianta s tabulkovými číslicemi.
  static TextStyle numStyle({
    double fontSize = 15,
    Color color = text,
    FontWeight fontWeight = FontWeight.w700,
    double? letterSpacing,
    double? height,
  }) =>
      font(
        fontSize: fontSize,
        fontWeight: fontWeight,
        color: color,
        letterSpacing: letterSpacing,
        height: height,
        tnum: true,
      );
}

/// V3 DESIGN: Zóna glykémie (TIR semafor) — viz core.js `gluZone()`.
enum GluZone { low, inRange, high }

/// V3 DESIGN: Vrátí zónu pro hodnotu glykémie v mmol/L.
GluZone glucoseZone(
  double mmol, {
  double low = DT.targetLow,
  double high = DT.targetHigh,
}) {
  if (mmol < low) return GluZone.low;
  if (mmol > high) return GluZone.high;
  return GluZone.inRange;
}

/// V3 DESIGN: Barva dle zóny glykémie (jednotný semafor).
Color glucoseColor(
  double mmol, {
  double low = DT.targetLow,
  double high = DT.targetHigh,
}) {
  switch (glucoseZone(mmol, low: low, high: high)) {
    case GluZone.low:
      return DT.gluLow;
    case GluZone.high:
      return DT.gluHigh;
    case GluZone.inRange:
      return DT.gluIn;
  }
}
