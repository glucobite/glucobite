/// ════════════════════════════════════════════════════════════════════════
/// 💉 PROSTŘIK-AUTO (29. 9. 2026) — nastavení automatického rozpoznání
/// prostřiku (test průtoku) u JEDNOHO pera.
///
/// 🗣️ Majitel 29. 9. 2026 (první zpětná vazba testera): *„chci aby aplikace
/// mela nastaveni u kazdeho pera -> ze v pripade dvou davek v rozmezi 5
/// minut, kdy prvni davka je mensi nebo rovna 2 U -> tak je počítána jako
/// prostrik pera automaticky"*.
///
/// Rozhodnutí majitele (dialog 29. 9.):
///   1. ⛔ výchozí VYPNUTO — zapíná se u konkrétního pera (i u existujících),
///   2. nastavitelné u pera: prostřik **≤ 2 U** (0,5–4 U po 0,5) a další
///      dávka **do 5 min** (1–10 min),
///   3. po automatickém označení hláška s „Vrátit" + v historii
///      „prostřik (automaticky)" (DK11 — nic nezmizí potichu).
///
/// ⭐ Záměrně BEZ závislostí (jen čistá data) — importuje ho
/// `UserSettingsService`, který nesmí táhnout DB ani síť (běží i v
/// background isolatu).
///
/// 💾 Kde se ukládá: `UserSettingsService` → secure storage, klíč
/// `pen_auto_prime` (JSON `{sériové číslo pera: nastavení}`) — stejný vzor
/// jako `pen_dose_watermarks`. ⛔ NENÍ v `PenConfig` (ten se zálohuje na
/// server pevným tvarem `PenConfigSyncService.toWire`) ⇒ po přeinstalaci /
/// na novém telefonu je pravidlo zase VYPNUTÉ (bezpečný směr, viz
/// `PROSTRIK-AUTO.md` → Otázky).
/// ════════════════════════════════════════════════════════════════════════
library;

/// Nastavení automatického prostřiku jednoho pera (neměnná hodnota).
class PenAutoPrimeSettings {
  const PenAutoPrimeSettings({
    this.enabled = false,
    this.maxPrimeU = defaultMaxPrimeU,
    this.windowMinutes = defaultWindowMinutes,
  });

  /// Výchozí strop prostřiku (U) — 🗣️ majitel „mensi nebo rovna 2 U".
  static const double defaultMaxPrimeU = 2.0;

  /// Výchozí okno (min) — 🗣️ majitel „v rozmezi 5 minut".
  static const int defaultWindowMinutes = 5;

  /// Rozumné meze nastavení (rozhodnutí majitele 29. 9.).
  static const double minMaxPrimeU = 0.5;
  static const double maxMaxPrimeU = 4.0;
  static const double stepMaxPrimeU = 0.5;
  static const int minWindowMinutes = 1;
  static const int maxWindowMinutes = 10;

  /// ⛔ Výchozí stav každého pera = vypnuto.
  static const PenAutoPrimeSettings off = PenAutoPrimeSettings();

  /// true = pravidlo u tohoto pera běží.
  final bool enabled;

  /// Záznam s množstvím ≤ [maxPrimeU] se může stát prostřikem.
  final double maxPrimeU;

  /// …když do [windowMinutes] min po něm následuje další záznam téhož pera.
  final int windowMinutes;

  Duration get window => Duration(minutes: windowMinutes);

  /// Hodnoty srovnané do povolených mezí (strop na násobky 0,5 U).
  PenAutoPrimeSettings normalized() => PenAutoPrimeSettings(
        enabled: enabled,
        maxPrimeU: clampMaxPrimeU(maxPrimeU),
        windowMinutes: clampWindowMinutes(windowMinutes),
      );

  static double clampMaxPrimeU(double u) {
    if (u.isNaN || u.isInfinite) return defaultMaxPrimeU;
    final kroky = (u / stepMaxPrimeU).round();
    final zaokrouhleno = kroky * stepMaxPrimeU;
    if (zaokrouhleno < minMaxPrimeU) return minMaxPrimeU;
    if (zaokrouhleno > maxMaxPrimeU) return maxMaxPrimeU;
    return zaokrouhleno;
  }

  static int clampWindowMinutes(int m) {
    if (m < minWindowMinutes) return minWindowMinutes;
    if (m > maxWindowMinutes) return maxWindowMinutes;
    return m;
  }

  PenAutoPrimeSettings copyWith({
    bool? enabled,
    double? maxPrimeU,
    int? windowMinutes,
  }) =>
      PenAutoPrimeSettings(
        enabled: enabled ?? this.enabled,
        maxPrimeU: maxPrimeU ?? this.maxPrimeU,
        windowMinutes: windowMinutes ?? this.windowMinutes,
      );

  Map<String, dynamic> toJson() => <String, dynamic>{
        'enabled': enabled,
        'maxPrimeU': maxPrimeU,
        'windowMinutes': windowMinutes,
      };

  /// Tolerantní čtení — vadná / chybějící pole ⇒ výchozí hodnoty (a u
  /// `enabled` ⛔ vypnuto).
  factory PenAutoPrimeSettings.fromJson(Map<String, dynamic> json) {
    final u = json['maxPrimeU'];
    final m = json['windowMinutes'];
    return PenAutoPrimeSettings(
      enabled: json['enabled'] == true,
      maxPrimeU: u is num ? u.toDouble() : defaultMaxPrimeU,
      windowMinutes: m is num ? m.toInt() : defaultWindowMinutes,
    ).normalized();
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is PenAutoPrimeSettings &&
          enabled == other.enabled &&
          maxPrimeU == other.maxPrimeU &&
          windowMinutes == other.windowMinutes;

  @override
  int get hashCode => Object.hash(enabled, maxPrimeU, windowMinutes);

  @override
  String toString() => 'PenAutoPrimeSettings(enabled: $enabled, '
      'maxPrimeU: $maxPrimeU, windowMinutes: $windowMinutes)';
}

/// Stav záznamu v `pen_auto_prime_marks` (lokální UUID dávky → stav).
abstract final class PenAutoPrimeMark {
  /// Dávku označilo pravidlo pera ⇒ historie ukáže „prostřik (automaticky)".
  static const String auto = 'auto';

  /// Uživatel označení zrušil („Vrátit" / ruční přepínač v historii) ⇒
  /// pravidlo ji ⛔ už nikdy znovu neoznačí.
  static const String reverted = 'reverted';

  /// Strop počtu uložených značek (nejstarší se zahazují).
  static const int maxEntries = 500;
}
