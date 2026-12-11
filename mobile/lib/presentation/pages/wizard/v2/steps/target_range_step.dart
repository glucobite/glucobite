import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// C1 — Cílové rozmezí glykémie + jednotka. DESIGN-wizard-overhaul §2, kap. C.
///
/// Reuse `WizardCubit` (P-02 převod mmol/L↔mg/dL řeší cubit; storage kanonicky
/// mmol/L). Cílové rozmezí řídí i výchozí low/high alarm prahy
/// (`completeWizard._saveDefaultNotifThresholds`). Rychlostní prahy stoupání/
/// klesání mají rozumné defaulty a doladí se v Nastavení / kroku notifikací.
class TargetRangeStep extends WizardStep {
  const TargetRangeStep();

  @override
  String get id => 'target_range';

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2TargetTitle;

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<WizardCubit, WizardState>(
      buildWhen: (prev, curr) =>
          prev.glucoseUnit != curr.glucoseUnit ||
          prev.glucoseTargetLow != curr.glucoseTargetLow ||
          prev.glucoseTargetHigh != curr.glucoseTargetHigh,
      builder: (context, state) {
        final l10n = AppLocalizations.of(context)!;
        final textTheme = Theme.of(context).textTheme;
        final cubit = context.read<WizardCubit>();
        final mgdl = state.glucoseUnit == 'mg/dL';
        final lowMin = mgdl ? WizardState.mgDlLowMin : WizardState.glucoseLowMin;
        final lowMax = mgdl ? WizardState.mgDlLowMax : WizardState.glucoseLowMax;
        final highMin =
            mgdl ? WizardState.mgDlHighMin : WizardState.glucoseHighMin;
        final highMax =
            mgdl ? WizardState.mgDlHighMax : WizardState.glucoseHighMax;
        final decimals = mgdl ? 0 : 1;
        // 🔢 N10: desetinná čárka podle jazyka (jen zobrazení).
        String fmt(double x) =>
            '${mmolUi(context, x, mista: decimals)} ${state.glucoseUnit}';

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 8),
            Text(
              l10n.wizardV2TargetTitle,
              style: textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            WizardHowItWorksCard(text: l10n.wizardV2TargetHow),
            const SizedBox(height: 20),
            Text(l10n.wizardV2TargetUnit, style: textTheme.titleSmall),
            const SizedBox(height: 8),
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: 'mmol/L', label: Text('mmol/L')),
                ButtonSegment(value: 'mg/dL', label: Text('mg/dL')),
              ],
              selected: {state.glucoseUnit},
              onSelectionChanged: (sel) {
                cubit.setGlucoseUnit(sel.first);
              },
            ),
            const SizedBox(height: 20),
            Row(
              children: [
                Expanded(
                  child: Text(l10n.wizardV2TargetLow, style: textTheme.titleSmall),
                ),
                Text(fmt(state.glucoseTargetLow), style: textTheme.titleMedium),
              ],
            ),
            Slider(
              value: state.glucoseTargetLow.clamp(lowMin, lowMax).toDouble(),
              min: lowMin,
              max: lowMax,
              divisions: mgdl
                  ? (lowMax - lowMin).round()
                  : ((lowMax - lowMin) * 10).round(),
              label: fmt(state.glucoseTargetLow),
              onChanged: (x) => cubit.setGlucoseTargetLow(
                mgdl ? x.roundToDouble() : double.parse(x.toStringAsFixed(1)),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child:
                      Text(l10n.wizardV2TargetHigh, style: textTheme.titleSmall),
                ),
                Text(fmt(state.glucoseTargetHigh), style: textTheme.titleMedium),
              ],
            ),
            Slider(
              value: state.glucoseTargetHigh.clamp(highMin, highMax).toDouble(),
              min: highMin,
              max: highMax,
              divisions: mgdl
                  ? (highMax - highMin).round()
                  : ((highMax - highMin) * 10).round(),
              label: fmt(state.glucoseTargetHigh),
              onChanged: (x) => cubit.setGlucoseTargetHigh(
                mgdl ? x.roundToDouble() : double.parse(x.toStringAsFixed(1)),
              ),
            ),
            // ⭐ WST01 (V2a-Z podle V2a-M4 „Předat"): návrat k doporučeným
            // hodnotám bez ručního posouvání sliderů (v aktuální jednotce).
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                key: const Key('wizardTargetRestoreRecommended'),
                onPressed: () => cubit.restoreRecommendedTargets(),
                icon: const Icon(Icons.restart_alt),
                label: Text(l10n.wizardV2TargetRestoreRecommended),
              ),
            ),
            const SizedBox(height: 12),
            // P1-5: skryté propojení, které nikde nebylo napsané — cílové
            // rozmezí z tohohle kroku se v `completeWizard` uloží ZÁROVEŇ
            // jako prahy hypo/hyper alarmu. Kdo si dá úzký cíl, bude alarmovat
            // pořád, a do 2026-08 se to nedozvěděl.
            WizardHowItWorksCard(text: l10n.wizardV2TargetAlarmNote),
            const SizedBox(height: 8),
            WizardDoDontCard(dontItems: [l10n.wizardV2TargetWarn]),
          ],
        );
      },
    );
  }
}
