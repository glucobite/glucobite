// ════════════════════════════════════════════════════════════════════════
// 🌗 RUN8 B9 (5. 11. 2026) — barvy appky jako součást TÉMATU (světlý režim).
//
// 🗣️ Majitel 5. 11. 2026: *„9 -> zkus to udělat teď jako dlouhý run"*
//    (BACKLOG U12-7, U11-B17, „Nastavení barev a vzhledu aplikace").
//
// Proč: obrazovky dnes berou barvy natvrdo z `DT.*` (`static const`, jen
// tmavé). Světlý režim proto potřebuje barvy, které se mění podle tématu.
// [GbColors] je [ThemeExtension] se STEJNÝMI rolemi jako `DT`
// (plochy, text, glykémie, stavy, info pruh). Obrazovka čte
// `GbColors.of(context).text` (nebo `context.gb.text`) místo `DT.text`.
//
// ⭐ [GbColors.dark] = PŘESNĚ dnešní hodnoty `DT.*` ⇒ ve výchozím tmavém
//    režimu se nic nemění (hlídá `svetly_rezim_tema_2026_11_05_test.dart`).
// ⭐ [GbColors.light] = nová teplá světlá paleta. Každý text ≥ 4,5 : 1
//    (WCAG AA) na všech plochách, ikony/rámečky stavů ≥ 3 : 1 — hlídá
//    `svetly_rezim_kontrast_2026_11_05_test.dart`.
// ⛔ Význam barev glykémie se NEMĚNÍ: nízko = červená, v rozmezí = zelená,
//    vysoko = žlutá/zlatá. Ve světlém režimu jsou jen TMAVŠÍ, aby byly
//    čitelné na bílé. Prahy, alarmy ani výpočty tahle třída neovlivňuje.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';

@immutable
class GbColors extends ThemeExtension<GbColors> {
  const GbColors({
    required this.brightness,
    required this.bg,
    required this.surface,
    required this.surface2,
    required this.surface3,
    required this.border,
    required this.border2,
    required this.text,
    required this.text2,
    required this.text3,
    required this.gluIn,
    required this.gluLow,
    required this.gluHigh,
    required this.gluInTint,
    required this.gluLowTint,
    required this.gluHighTint,
    required this.good,
    required this.warn,
    required this.bad,
    required this.info,
    required this.infoTint,
    required this.infoBg,
    required this.infoText,
    required this.infoLine,
    required this.onGood,
    required this.onBad,
  });

  /// Světlá / tmavá sada (podle ní se vybírá i akcent).
  final Brightness brightness;

  // ---- Plochy ----
  final Color bg;
  final Color surface;
  final Color surface2;
  final Color surface3;
  final Color border;
  final Color border2;

  // ---- Text (3 úrovně) ----
  final Color text;
  final Color text2;
  final Color text3;

  // ---- Glykémie (semafor) ----
  final Color gluIn;
  final Color gluLow;
  final Color gluHigh;
  final Color gluInTint;
  final Color gluLowTint;
  final Color gluHighTint;

  // ---- Stavy ----
  final Color good;
  final Color warn;
  final Color bad;
  final Color info;
  final Color infoTint;
  final Color infoBg;
  final Color infoText;
  final Color infoLine;

  /// Text / ikona na plné ploše [good] (resp. `gluIn`).
  final Color onGood;

  /// Text / ikona na plné ploše [bad] (resp. `gluLow`).
  final Color onBad;

  bool get isDark => brightness == Brightness.dark;

  /// Pevná značková MĚĎ (místa, která dřív brala natvrdo `DT.accent*`,
  /// ne akcent z Nastavení): tmavý = dnešní `DT.accent*` beze změny,
  /// světlý = [AccentPalette.copperLight].
  AccentPalette get copper =>
      isDark ? AccentPalette.copper : AccentPalette.copperLight;

  /// Jezdec VYPNUTÉHO přepínače. Tmavý = dnešní `#CFC3B4`; světlý = tmavší
  /// teplá šedá, ať je na kolejnici [surface3] vidět (≥ 3 : 1).
  Color get knobOff =>
      isDark ? const Color(0xFFCFC3B4) : const Color(0xFF7A6C5D);

  /// ⭐ Dnešní tmavý vzhled — hodnoty 1 : 1 z [DT] (výchozí = beze změny).
  /// `onGood` / `onBad` = dnešní `onSecondary` / `onError` z `AppTheme`.
  static const GbColors dark = GbColors(
    brightness: Brightness.dark,
    bg: DT.bg,
    surface: DT.surface,
    surface2: DT.surface2,
    surface3: DT.surface3,
    border: DT.border,
    border2: DT.border2,
    text: DT.text,
    text2: DT.text2,
    text3: DT.text3,
    gluIn: DT.gluIn,
    gluLow: DT.gluLow,
    gluHigh: DT.gluHigh,
    gluInTint: DT.gluInTint,
    gluLowTint: DT.gluLowTint,
    gluHighTint: DT.gluHighTint,
    good: DT.good,
    warn: DT.warn,
    bad: DT.bad,
    info: DT.info,
    infoTint: DT.infoTint,
    infoBg: DT.infoBg,
    infoText: DT.infoText,
    infoLine: DT.infoLine,
    onGood: Color(0xFF0E2316),
    // R6 (majitel 6. 11. 2026 „Zesílit“): dřív bílá na červené = 3,38 : 1.
    // Tmavá červenočerná (jako `onGood` tmavá zelenočerná) = 5,94 : 1.
    onBad: Color(0xFF2A0B08),
  );

  /// 🌗 Nový světlý vzhled — teplá „papírová" paleta ve stejném tónu jako
  /// tmavá (hnědočerný text, měď). Kontrasty viz
  /// `docs/design/SVETLY-REZIM-2026-11-05.md`.
  static const GbColors light = GbColors(
    brightness: Brightness.light,
    bg: Color(0xFFF7F3EE),
    surface: Color(0xFFFFFFFF),
    surface2: Color(0xFFF2ECE4),
    surface3: Color(0xFFEBE3D9),
    border: Color(0xFFE2D7CA),
    border2: Color(0xFFB9A895),
    text: Color(0xFF1E1810),
    text2: Color(0xFF54493E),
    text3: Color(0xFF665A4E),
    gluIn: Color(0xFF17703A),
    gluLow: Color(0xFFB52C26),
    gluHigh: Color(0xFF735A00),
    gluInTint: Color(0x1F17703A),
    gluLowTint: Color(0x1FB52C26),
    gluHighTint: Color(0x24735A00),
    good: Color(0xFF17703A),
    warn: Color(0xFF8A500A),
    bad: Color(0xFFB52C26),
    info: Color(0xFF1A62A0),
    infoTint: Color(0x1F1A62A0),
    infoBg: Color(0xFFE4EEF8),
    infoText: Color(0xFF0E3556),
    infoLine: Color(0xFF1A62A0),
    onGood: Colors.white,
    onBad: Colors.white,
  );

  /// Sada pro daný jas.
  static GbColors forBrightness(Brightness b) =>
      b == Brightness.light ? light : dark;

  /// Barvy z aktuálního tématu. Bez rozšíření (holý `MaterialApp` v testu)
  /// ⇒ [dark] = dnešní vzhled.
  static GbColors of(BuildContext context) =>
      Theme.of(context).extension<GbColors>() ?? dark;

  /// Barva podle zóny glykémie (stejný semafor jako `glucoseColor()`).
  Color forZone(GluZone zone) {
    switch (zone) {
      case GluZone.low:
        return gluLow;
      case GluZone.high:
        return gluHigh;
      case GluZone.inRange:
        return gluIn;
    }
  }

  /// Barva pro hodnotu glykémie v mmol/L (prahy beze změny = `glucoseZone`).
  Color forGlucose(
    double mmol, {
    double low = DT.targetLow,
    double high = DT.targetHigh,
  }) =>
      forZone(glucoseZone(mmol, low: low, high: high));

  /// Všechny barvy pod jménem (testy kontrastu, dokumentace palety).
  Map<String, Color> get asMap => <String, Color>{
        'bg': bg,
        'surface': surface,
        'surface2': surface2,
        'surface3': surface3,
        'border': border,
        'border2': border2,
        'text': text,
        'text2': text2,
        'text3': text3,
        'gluIn': gluIn,
        'gluLow': gluLow,
        'gluHigh': gluHigh,
        'gluInTint': gluInTint,
        'gluLowTint': gluLowTint,
        'gluHighTint': gluHighTint,
        'good': good,
        'warn': warn,
        'bad': bad,
        'info': info,
        'infoTint': infoTint,
        'infoBg': infoBg,
        'infoText': infoText,
        'infoLine': infoLine,
        'onGood': onGood,
        'onBad': onBad,
      };

  @override
  GbColors copyWith({
    Brightness? brightness,
    Color? bg,
    Color? surface,
    Color? surface2,
    Color? surface3,
    Color? border,
    Color? border2,
    Color? text,
    Color? text2,
    Color? text3,
    Color? gluIn,
    Color? gluLow,
    Color? gluHigh,
    Color? gluInTint,
    Color? gluLowTint,
    Color? gluHighTint,
    Color? good,
    Color? warn,
    Color? bad,
    Color? info,
    Color? infoTint,
    Color? infoBg,
    Color? infoText,
    Color? infoLine,
    Color? onGood,
    Color? onBad,
  }) {
    return GbColors(
      brightness: brightness ?? this.brightness,
      bg: bg ?? this.bg,
      surface: surface ?? this.surface,
      surface2: surface2 ?? this.surface2,
      surface3: surface3 ?? this.surface3,
      border: border ?? this.border,
      border2: border2 ?? this.border2,
      text: text ?? this.text,
      text2: text2 ?? this.text2,
      text3: text3 ?? this.text3,
      gluIn: gluIn ?? this.gluIn,
      gluLow: gluLow ?? this.gluLow,
      gluHigh: gluHigh ?? this.gluHigh,
      gluInTint: gluInTint ?? this.gluInTint,
      gluLowTint: gluLowTint ?? this.gluLowTint,
      gluHighTint: gluHighTint ?? this.gluHighTint,
      good: good ?? this.good,
      warn: warn ?? this.warn,
      bad: bad ?? this.bad,
      info: info ?? this.info,
      infoTint: infoTint ?? this.infoTint,
      infoBg: infoBg ?? this.infoBg,
      infoText: infoText ?? this.infoText,
      infoLine: infoLine ?? this.infoLine,
      onGood: onGood ?? this.onGood,
      onBad: onBad ?? this.onBad,
    );
  }

  @override
  GbColors lerp(covariant GbColors? other, double t) {
    if (other == null) return this;
    Color l(Color a, Color b) => Color.lerp(a, b, t) ?? b;
    return GbColors(
      brightness: t < 0.5 ? brightness : other.brightness,
      bg: l(bg, other.bg),
      surface: l(surface, other.surface),
      surface2: l(surface2, other.surface2),
      surface3: l(surface3, other.surface3),
      border: l(border, other.border),
      border2: l(border2, other.border2),
      text: l(text, other.text),
      text2: l(text2, other.text2),
      text3: l(text3, other.text3),
      gluIn: l(gluIn, other.gluIn),
      gluLow: l(gluLow, other.gluLow),
      gluHigh: l(gluHigh, other.gluHigh),
      gluInTint: l(gluInTint, other.gluInTint),
      gluLowTint: l(gluLowTint, other.gluLowTint),
      gluHighTint: l(gluHighTint, other.gluHighTint),
      good: l(good, other.good),
      warn: l(warn, other.warn),
      bad: l(bad, other.bad),
      info: l(info, other.info),
      infoTint: l(infoTint, other.infoTint),
      infoBg: l(infoBg, other.infoBg),
      infoText: l(infoText, other.infoText),
      infoLine: l(infoLine, other.infoLine),
      onGood: l(onGood, other.onGood),
      onBad: l(onBad, other.onBad),
    );
  }

  @override
  bool operator ==(Object other) {
    if (identical(this, other)) return true;
    if (other is! GbColors || other.brightness != brightness) return false;
    final a = asMap;
    final b = other.asMap;
    for (final k in a.keys) {
      if (a[k] != b[k]) return false;
    }
    return true;
  }

  @override
  int get hashCode => Object.hashAll(<Object>[brightness, ...asMap.values]);
}

/// Zkratka: `context.gb.text` místo `GbColors.of(context).text`.
extension GbColorsContext on BuildContext {
  GbColors get gb => GbColors.of(this);
}
