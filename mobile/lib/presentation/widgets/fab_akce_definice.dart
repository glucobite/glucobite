// ════════════════════════════════════════════════════════════════════════
// 🧩 U15 / K-U10-1 (19. 10. 2026): definice dlaždic pod „+" na JEDNOM místě.
//
// Dřív byly definice napsané přímo v `main_scaffold._openActionSheet` a test
// jen hledal řetězce ve zdrojáku ⇒ prohození akcí (např. Hypo ↔ Tlak) by
// prošlo. Teď je volá `main_scaffold` i test (tabulka ID ⇒ cíl).
//
// ⛔ Akce beze změny proti 1.31.1 / U10: vždy nejdřív zavřít list
//    (`zavriList` = `Navigator.pop(ctx)`), pak otevřít cíl. Hypo ⇒
//    `RescueDialog`, Pero ⇒ `showPenScanSheet`, ostatní ⇒ trasa
//    v [FabAkceCile]. Výpočet dávky ani alarmy se tudy neřídí.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

import 'package:mobile/core/router/app_router.dart'
    show kJidloBezKataloguRoute, kJidloSAiRoute;
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/fab_akce_poradi.dart';
import 'package:mobile/presentation/widgets/fab_akce_sheet.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Trasy dlaždic pod „+" (⛔ hodnoty beze změny proti 1.31.1).
abstract final class FabAkceCile {
  static const String tlak = '/blood-pressure';
  static const String glykemie = '/manual-glucose';
  static const String inzulin = '/insulin-entry';
  static const String korekce = '/korekce';
  static const String jidlo = '/quick-add';
  static const String jidloAi = kJidloSAiRoute;
  static const String jidloRucne = kJidloBezKataloguRoute;
}

/// Všech 9 dlaždic pod „+" v pořadí [FabAkceIds.vychoziPoradi].
///
/// * [zavriList] — zavře list (volá se vždy jako první);
/// * [otevriHypo] — 🔴 rychlá pomoc při hypoglykémii (`RescueDialog`);
/// * [otevriPero] — sken NFC pera;
/// * [otevriTrasu] — ostatní dlaždice (trasy z [FabAkceCile]).
List<FabAkceDef> fabAkceDefinice({
  required AppLocalizations l10n,
  required AccentPalette accent,
  required VoidCallback zavriList,
  required Future<void> Function() otevriHypo,
  required Future<void> Function() otevriPero,
  required void Function(String trasa) otevriTrasu,
  GbColors barvy = GbColors.dark,
}) {
  VoidCallback trasa(String cil) => () {
        zavriList();
        otevriTrasu(cil);
      };

  return <FabAkceDef>[
    // 2026-06-18: Léčba hypo + Tlak (krevní tlak přesunut z Menu sem).
    FabAkceDef(
      id: FabAkceIds.hypo,
      icon: Icons.healing_outlined,
      color: barvy.gluLow,
      background: barvy.gluLowTint,
      title: l10n.navActionHypo,
      subtitle: l10n.navActionHypoSub,
      onTap: () async {
        zavriList();
        await otevriHypo();
      },
    ),
    FabAkceDef(
      id: FabAkceIds.tlak,
      icon: Icons.monitor_heart_outlined,
      color: barvy.warn,
      background: barvy.gluHighTint,
      title: l10n.navActionBp,
      subtitle: l10n.navActionBpSub,
      onTap: trasa(FabAkceCile.tlak),
    ),
    FabAkceDef(
      id: FabAkceIds.glykemie,
      icon: Icons.water_drop_outlined,
      // 🎨 T2-A (PŘEDAT T1-F): akcent z tématu (dlaždice akce, ⛔ ne
      // barva hodnoty glykémie).
      color: accent.accent,
      background: accent.accentTint,
      title: l10n.navActionGlucose,
      subtitle: l10n.navActionGlucoseSub,
      onTap: trasa(FabAkceCile.glykemie),
    ),
    FabAkceDef(
      id: FabAkceIds.inzulin,
      icon: Icons.vaccines_outlined,
      color: barvy.info,
      background: barvy.infoTint,
      title: l10n.navInsulin,
      subtitle: l10n.navActionInsulinSub,
      onTap: trasa(FabAkceCile.inzulin),
    ),
    // ⭐ UX 2026-10-02 (majitel): kalkulačka korekce i pod „+" — jediná
    // cesta, když si uživatel skryje kartu aktivního inzulinu. ⛔ Nic
    // nepočítá, jen otevře stránku Korekce. Široká dlaždice.
    FabAkceDef(
      id: FabAkceIds.korekce,
      klic: const Key('fab_akce_korekce'),
      icon: Icons.trending_down,
      color: barvy.warn,
      background: barvy.gluHighTint,
      title: l10n.korekceTlacitko,
      subtitle: l10n.korekceTlacitkoPopis,
      onTap: trasa(FabAkceCile.korekce),
    ),
    FabAkceDef(
      id: FabAkceIds.pero,
      icon: Icons.nfc_outlined,
      color: SemanticColors.fabPero,
      background: SemanticColors.fabPeroPozadi,
      title: l10n.insulinPen,
      subtitle: l10n.navActionPenSub,
      onTap: () async {
        zavriList();
        await otevriPero();
      },
    ),
    FabAkceDef(
      id: FabAkceIds.jidlo,
      icon: Icons.restaurant_outlined,
      color: barvy.gluIn,
      background: barvy.gluInTint,
      title: l10n.navFood,
      subtitle: l10n.navActionFoodSub,
      onTap: trasa(FabAkceCile.jidlo),
    ),
    // 🍽️ U8 (16. 10. 2026): jídlo s odhadem AI nebo se sacharidy ručně.
    // ⛔ Nic nepočítá — karta dávky je dnešní `MealInsightCard`.
    FabAkceDef(
      id: FabAkceIds.jidloAi,
      klic: const Key('fab_akce_jidlo_ai'),
      icon: Icons.smart_toy_outlined,
      color: barvy.gluIn,
      background: barvy.gluInTint,
      title: l10n.u8FabAiMeal,
      subtitle: l10n.u8FabAiMealSub,
      onTap: trasa(FabAkceCile.jidloAi),
    ),
    FabAkceDef(
      id: FabAkceIds.jidloRucne,
      klic: const Key('fab_akce_jidlo_rucne'),
      icon: Icons.edit_note_outlined,
      color: barvy.gluIn,
      background: barvy.gluInTint,
      title: l10n.u8FabManualMeal,
      subtitle: l10n.u8FabManualMealSub,
      onTap: trasa(FabAkceCile.jidloRucne),
    ),
  ];
}
