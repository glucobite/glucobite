// ════════════════════════════════════════════════════════════════════════
// 🎨 T1-F (T1-13, O7 C) — volitelná AKCENTNÍ barva aplikace.
//
// 🗣️ Majitel: *„možnost nastavení barev a vzhledu aplikace"*.
// Rozhodnutí O7 = C: nejdřív volba akcentu (4–6 předvoleb), skutečný světlý
// režim později.
//
// ⭐ Co akcent MĚNÍ: tlačítka, přepínače, zvýraznění, ikony seznamů,
//    indikátor průběhu, fokus polí, aktivní chip… (vše, co bere barvu
//    z `Theme` / `AccentPalette.of(context)`).
// ⛔ Co akcent NIKDY nemění: barvy glykémie (`DT.gluIn/gluLow/gluHigh`),
//    alarmů a stavů (`DT.good/warn/bad/info`), hypo/hyper, TIR graf.
//    Ty zůstávají `static const` v `DT` a hlídá je
//    `test/core/theme/akcent_2026_09_30_test.dart`.
//
// ⭐ Výchozí předvolba = [AccentPreset.copper] = PŘESNĚ dnešní `DT.accent*`
//    ⇒ stávající uživatel nevidí žádnou změnu.
//
// 💾 Ukládá se jen LOKÁLNĚ (SharedPreferences, viz `accent_store.dart`).
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';

/// Sada barev jednoho akcentu. Je to [ThemeExtension] ⇒ sedí v `ThemeData`
/// a widgety ji čtou přes [AccentPalette.of].
@immutable
class AccentPalette extends ThemeExtension<AccentPalette> {
  const AccentPalette({
    required this.accent,
    required this.accentStrong,
    required this.accentPress,
    required this.accentTint,
    required this.accentTint2,
    required this.onAccent,
  });

  /// Hlavní akcent (tlačítka, přepínače, zvýraznění).
  final Color accent;

  /// Světlejší varianta (horní část přechodu, hover).
  final Color accentStrong;

  /// Tmavší varianta (stisk, spodní část přechodu).
  final Color accentPress;

  /// Akcent s alfou ~14 % (podklad zvýraznění).
  final Color accentTint;

  /// Akcent s alfou ~22 % (silnější podklad zvýraznění).
  final Color accentTint2;

  /// Text / ikona NA akcentním pozadí (tmavý tón).
  final Color onAccent;

  /// ⭐ Dnešní měděná — hodnoty 1:1 z [DT] (výchozí stav = beze změny).
  static const AccentPalette copper = AccentPalette(
    accent: DT.accent,
    accentStrong: DT.accentStrong,
    accentPress: DT.accentPress,
    accentTint: DT.accentTint,
    accentTint2: DT.accentTint2,
    onAccent: DT.onAccent,
  );

  /// Levandulová.
  static const AccentPalette lavender = AccentPalette(
    accent: Color(0xFFB69CF2),
    accentStrong: Color(0xFFC4AEF7),
    accentPress: Color(0xFF9C80E0),
    accentTint: Color(0x24B69CF2),
    accentTint2: Color(0x38B69CF2),
    onAccent: Color(0xFF1A1030),
  );

  /// Modrá — záměrně posunutá k indigu (odstín ~223°), ať se neplete
  /// s informační modrou `DT.info` (~206°).
  static const AccentPalette blue = AccentPalette(
    accent: Color(0xFF7B9DF4),
    accentStrong: Color(0xFF93B0F7),
    accentPress: Color(0xFF5F83E0),
    accentTint: Color(0x247B9DF4),
    accentTint2: Color(0x387B9DF4),
    onAccent: Color(0xFF0C1A2E),
  );

  /// Tyrkysová.
  static const AccentPalette teal = AccentPalette(
    accent: Color(0xFF4CC3C0),
    accentStrong: Color(0xFF66D0CD),
    accentPress: Color(0xFF36A8A5),
    accentTint: Color(0x244CC3C0),
    accentTint2: Color(0x384CC3C0),
    onAccent: Color(0xFF062220),
  );

  /// Růžová.
  static const AccentPalette rose = AccentPalette(
    accent: Color(0xFFEB8BBE),
    accentStrong: Color(0xFFF2A2CC),
    accentPress: Color(0xFFD2709F),
    accentTint: Color(0x24EB8BBE),
    accentTint2: Color(0x38EB8BBE),
    onAccent: Color(0xFF2E0C1E),
  );

  // ──────────────────────────────────────────────────────────────────
  // 🌗 RUN8 B9 (5. 11. 2026): SVĚTLÉ varianty předvoleb.
  // Na světlé ploše musí akcent fungovat jako TEXT / ikona (≥ 4,5 : 1 na
  // bg / surface / surface2) i jako výplň tlačítka s BÍLÝM textem
  // (≥ 4,5 : 1) ⇒ tmavší odstín stejné barvy. Tmavé předvolby výše se
  // NEMĚNÍ. Hlídá `svetly_rezim_kontrast_2026_11_05_test.dart`.
  // ──────────────────────────────────────────────────────────────────

  /// Měděná pro světlý režim.
  static const AccentPalette copperLight = AccentPalette(
    accent: Color(0xFF96501A),
    accentStrong: Color(0xFFA85E24),
    accentPress: Color(0xFF7E4214),
    accentTint: Color(0x1F96501A),
    accentTint2: Color(0x3396501A),
    onAccent: Color(0xFFFFFFFF),
  );

  /// Levandulová pro světlý režim.
  static const AccentPalette lavenderLight = AccentPalette(
    accent: Color(0xFF6A4BC0),
    accentStrong: Color(0xFF7757CC),
    accentPress: Color(0xFF583AA8),
    accentTint: Color(0x1F6A4BC0),
    accentTint2: Color(0x336A4BC0),
    onAccent: Color(0xFFFFFFFF),
  );

  /// Modrá (indigo) pro světlý režim.
  static const AccentPalette blueLight = AccentPalette(
    accent: Color(0xFF3354BD),
    accentStrong: Color(0xFF3F60C9),
    accentPress: Color(0xFF2945A3),
    accentTint: Color(0x1F3354BD),
    accentTint2: Color(0x333354BD),
    onAccent: Color(0xFFFFFFFF),
  );

  /// Tyrkysová pro světlý režim.
  static const AccentPalette tealLight = AccentPalette(
    accent: Color(0xFF0C6F6B),
    accentStrong: Color(0xFF107B77),
    accentPress: Color(0xFF085D5A),
    accentTint: Color(0x1F0C6F6B),
    accentTint2: Color(0x330C6F6B),
    onAccent: Color(0xFFFFFFFF),
  );

  /// Růžová pro světlý režim.
  static const AccentPalette roseLight = AccentPalette(
    accent: Color(0xFFAA3A73),
    accentStrong: Color(0xFFB6467F),
    accentPress: Color(0xFF923062),
    accentTint: Color(0x1FAA3A73),
    accentTint2: Color(0x33AA3A73),
    onAccent: Color(0xFFFFFFFF),
  );

  /// Akcent z aktuálního tématu. Bez rozšíření (např. holý `MaterialApp`
  /// v testu) ⇒ [copper] = dnešní vzhled.
  static AccentPalette of(BuildContext context) =>
      Theme.of(context).extension<AccentPalette>() ?? copper;

  @override
  AccentPalette copyWith({
    Color? accent,
    Color? accentStrong,
    Color? accentPress,
    Color? accentTint,
    Color? accentTint2,
    Color? onAccent,
  }) {
    return AccentPalette(
      accent: accent ?? this.accent,
      accentStrong: accentStrong ?? this.accentStrong,
      accentPress: accentPress ?? this.accentPress,
      accentTint: accentTint ?? this.accentTint,
      accentTint2: accentTint2 ?? this.accentTint2,
      onAccent: onAccent ?? this.onAccent,
    );
  }

  @override
  AccentPalette lerp(covariant AccentPalette? other, double t) {
    if (other == null) return this;
    return AccentPalette(
      accent: Color.lerp(accent, other.accent, t) ?? other.accent,
      accentStrong:
          Color.lerp(accentStrong, other.accentStrong, t) ?? other.accentStrong,
      accentPress:
          Color.lerp(accentPress, other.accentPress, t) ?? other.accentPress,
      accentTint:
          Color.lerp(accentTint, other.accentTint, t) ?? other.accentTint,
      accentTint2:
          Color.lerp(accentTint2, other.accentTint2, t) ?? other.accentTint2,
      onAccent: Color.lerp(onAccent, other.onAccent, t) ?? other.onAccent,
    );
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is AccentPalette &&
          other.accent == accent &&
          other.accentStrong == accentStrong &&
          other.accentPress == accentPress &&
          other.accentTint == accentTint &&
          other.accentTint2 == accentTint2 &&
          other.onAccent == onAccent;

  @override
  int get hashCode => Object.hash(
        accent,
        accentStrong,
        accentPress,
        accentTint,
        accentTint2,
        onAccent,
      );
}

/// Předvolby akcentu nabízené v Nastavení → Vzhled.
///
/// ⚠️ [id] se ukládá do telefonu — ⛔ NEPŘEJMENOVÁVAT (uložená hodnota by
/// se přestala poznávat a uživatel by spadl zpět na měděnou).
enum AccentPreset {
  copper('copper', AccentPalette.copper, AccentPalette.copperLight),
  lavender('lavender', AccentPalette.lavender, AccentPalette.lavenderLight),
  blue('blue', AccentPalette.blue, AccentPalette.blueLight),
  teal('teal', AccentPalette.teal, AccentPalette.tealLight),
  rose('rose', AccentPalette.rose, AccentPalette.roseLight);

  const AccentPreset(this.id, this.palette, this.lightPalette);

  /// Stabilní klíč pro úložiště.
  final String id;

  /// Barvy předvolby (TMAVÝ režim — dnešní hodnoty).
  final AccentPalette palette;

  /// 🌗 RUN8 B9: barvy téže předvolby pro SVĚTLÝ režim.
  final AccentPalette lightPalette;

  /// Sada pro daný jas (tmavý ⇒ [palette] beze změny).
  AccentPalette paletteFor(Brightness brightness) =>
      brightness == Brightness.light ? lightPalette : palette;

  /// ⭐ Výchozí = dnešní vzhled.
  static const AccentPreset defaultPreset = AccentPreset.copper;

  /// Uložená hodnota → předvolba. Neznámá / chybějící / poškozená ⇒
  /// [defaultPreset] (⛔ nikdy výjimka).
  static AccentPreset fromId(String? id) {
    for (final p in AccentPreset.values) {
      if (p.id == id) return p;
    }
    return defaultPreset;
  }
}
