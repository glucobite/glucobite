import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// C2 — Trend prahy (včasné varování při stoupání/klesání glykémie).
/// DESIGN-wizard-overhaul §2, kap. C.
///
/// Reuse `WizardCubit.setAlertRisingThreshold` / `setAlertFallingThreshold` +
/// existující l10n (`wizardThresholdsExplanation`, `settingsAlert*Threshold`) —
/// stejné klinické rozsahy jako starý wizard (rising 4–12, falling 2,5–6 mmol/L).
///
/// **JEDNOTKY (opraveno 2026-08-26).** Do té doby tu byly rozsahy i popisky
/// natvrdo v mmol/L — uživatel s mg/dL si tedy nastavoval prahy alarmu v cizí
/// jednotce a nemohl to poznat. To NENÍ kosmetika, je to bezpečnostní věc.
///
/// Použitý mechanismus je TÝŽ jako u cílového rozmezí a v Nastavení:
///   • **storage a `WizardState` zůstávají kanonicky mmol/L** (cubit prahy
///     nekonvertuje a produkční evaluátor `BackgroundCgmService` je čte v
///     mmol/L — proto se ho tenhle krok ani nedotkne),
///   • převádí se **jen ZOBRAZENÍ** přes `UserSettingsService.mmolToMgdl` /
///     `mgdlToMmol`, stejné dvě funkce jako všude jinde.
///
/// ⚠️ Kdyby někdy `WizardState` začal držet prahy v zobrazovací jednotce (jako
/// to dělá cíl), MUSÍ se zároveň upravit `WizardCubit._saveDefaultNotifThresholds`
/// — ten dnes zapisuje `state.alertRisingThreshold` do prefs BEZ převodu.
class ThresholdsStep extends WizardStep {
  const ThresholdsStep();

  @override
  String get id => 'thresholds';

  /// Nepovinný krok — prahy mají klinicky rozumný default a doladí se v
  /// Nastavení. Průvodce kvůli nim nikoho nesmí držet.
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2ThresholdsTitle;

  /// Klinické meze posuvníků — KANONICKY mmol/L (viz docstring třídy).
  static const double risingMinMmol = 4.0;
  static const double risingMaxMmol = 12.0;
  static const double fallingMinMmol = 2.5;
  static const double fallingMaxMmol = 6.0;

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<WizardCubit, WizardState>(
      buildWhen: (prev, curr) =>
          prev.alertRisingThreshold != curr.alertRisingThreshold ||
          prev.alertFallingThreshold != curr.alertFallingThreshold ||
          prev.glucoseUnit != curr.glucoseUnit,
      builder: (context, state) {
        final l10n = AppLocalizations.of(context)!;
        final textTheme = Theme.of(context).textTheme;
        final cubit = context.read<WizardCubit>();
        final mgdl = state.glucoseUnit == 'mg/dL';

        // mmol/L (kanonická) → zobrazovaná jednotka a zpátky.
        double toDisplay(double mmol) =>
            mgdl ? UserSettingsService.mmolToMgdl(mmol) : mmol;
        double toCanonical(double shown) =>
            mgdl ? UserSettingsService.mgdlToMmol(shown) : shown;
        String fmt(double mmol) => mgdl
            ? '${toDisplay(mmol).toStringAsFixed(0)} ${state.glucoseUnit}'
            : '${mmolUi(context, mmol)} ${state.glucoseUnit}'; // 🔢 N10

        final risingMin = toDisplay(risingMinMmol);
        final risingMax = toDisplay(risingMaxMmol);
        final fallingMin = toDisplay(fallingMinMmol);
        final fallingMax = toDisplay(fallingMaxMmol);
        // mg/dL = celá čísla po 1, mmol/L = desetiny.
        final risingDivisions = mgdl
            ? (risingMax - risingMin).round()
            : ((risingMax - risingMin) * 10).round();
        final fallingDivisions = mgdl
            ? (fallingMax - fallingMin).round()
            : ((fallingMax - fallingMin) * 10).round();

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 8),
            Text(
              l10n.wizardV2ThresholdsTitle,
              style: textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            WizardHowItWorksCard(text: l10n.wizardThresholdsExplanation),
            const SizedBox(height: 8),
            Text(
              l10n.wizardV2ThresholdsUnitHint,
              style: textTheme.bodySmall,
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                Expanded(
                  child: Text(
                    l10n.settingsAlertRisingThreshold,
                    style: textTheme.titleSmall,
                  ),
                ),
                Text(
                  fmt(state.alertRisingThreshold),
                  style: textTheme.titleMedium,
                ),
              ],
            ),
            Slider(
              value: toDisplay(state.alertRisingThreshold)
                  .clamp(risingMin, risingMax)
                  .toDouble(),
              min: risingMin,
              max: risingMax,
              divisions: risingDivisions,
              label: fmt(state.alertRisingThreshold),
              onChanged: (v) => cubit.setAlertRisingThreshold(
                // Zpět do kanonické mmol/L; `mgdlToMmol` už zaokrouhluje na
                // desetiny, u mmol/L zaokrouhlíme sami (jinak by ze slideru
                // chodilo 6.499999).
                mgdl ? toCanonical(v.roundToDouble())
                     : double.parse(v.toStringAsFixed(1)),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: Text(
                    l10n.settingsAlertFallingThreshold,
                    style: textTheme.titleSmall,
                  ),
                ),
                Text(
                  fmt(state.alertFallingThreshold),
                  style: textTheme.titleMedium,
                ),
              ],
            ),
            Slider(
              value: toDisplay(state.alertFallingThreshold)
                  .clamp(fallingMin, fallingMax)
                  .toDouble(),
              min: fallingMin,
              max: fallingMax,
              divisions: fallingDivisions,
              label: fmt(state.alertFallingThreshold),
              onChanged: (v) => cubit.setAlertFallingThreshold(
                mgdl ? toCanonical(v.roundToDouble())
                     : double.parse(v.toStringAsFixed(1)),
              ),
            ),
            const SizedBox(height: 12),
            WizardDoDontCard(dontItems: [l10n.wizardV2ThresholdsWarn]),
          ],
        );
      },
    );
  }
}
