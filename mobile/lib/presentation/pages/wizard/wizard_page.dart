import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_libre_page.dart'
    show showLluPatientChoiceDialog;
import 'package:mobile/presentation/pages/wizard/v2/steps/pen_step.dart'
    show kPenTypeEchoPlus;
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

class WizardPage extends StatelessWidget {
  const WizardPage({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => WizardCubit(
        settingsService: getIt<UserSettingsService>(),
        appSettingsNotifier: getIt<AppSettingsNotifier>(),
        lluService: getIt<LibreLinkUpService>(),
        profileRepository: getIt<ProfileRepository>(),
      )
        ..detectLanguage(Localizations.localeOf(context))
        ..loadExisting(),
      child: const _WizardView(),
    );
  }
}

class _WizardView extends StatefulWidget {
  const _WizardView();

  @override
  State<_WizardView> createState() => _WizardViewState();
}

class _WizardViewState extends State<_WizardView> {
  late final PageController _pageController;

  @override
  void initState() {
    super.initState();
    _pageController = PageController();
  }

  @override
  void dispose() {
    _pageController.dispose();
    super.dispose();
  }

  void _animateToPage(int page) {
    _pageController.animateToPage(
      page,
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeInOut,
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return BlocConsumer<WizardCubit, WizardState>(
      listenWhen: (prev, curr) => prev.currentStep != curr.currentStep,
      listener: (context, state) => _animateToPage(state.currentStep),
      builder: (context, state) {
        return Scaffold(
          body: SafeArea(
            child: Column(
              children: [
                _StepIndicator(
                  currentStep: state.currentStep,
                  totalSteps: WizardState.totalSteps,
                ),
                Expanded(
                  child: PageView(
                    controller: _pageController,
                    physics: const NeverScrollableScrollPhysics(),
                    children: const [
                      _Step1Welcome(),
                      _Step2Glucose(),
                      _Step3Pen(),
                      _Step4Sensor(),
                      _Step5Llu(),
                      // 🗑️ 2026-09-17: mezi Llu a Done byl `_Step6Integrations`
                      // (HA / InfluxDB / Nightscout). Smazán — pole se ukládala
                      // a ⛔ nikdo je nečetl. `WizardState.totalSteps` srovnáno
                      // na 6. Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-
                      // NIGHTSCOUT-2026-09-17.md
                      _Step6Done(),
                    ],
                  ),
                ),
                _BottomBar(l10n: l10n),
              ],
            ),
          ),
        );
      },
    );
  }
}

// ─── Step indicator ─────────────────────────────────────────────

class _StepIndicator extends StatelessWidget {
  const _StepIndicator({
    required this.currentStep,
    required this.totalSteps,
  });

  final int currentStep;
  final int totalSteps;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
      child: Row(
        children: List.generate(totalSteps, (i) {
          final isActive = i <= currentStep;
          return Expanded(
            child: Container(
              height: 4,
              margin: const EdgeInsets.symmetric(horizontal: 2),
              decoration: BoxDecoration(
                color: isActive
                    ? theme.colorScheme.primary
                    : theme.colorScheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
          );
        }),
      ),
    );
  }
}

// ─── Bottom navigation bar ──────────────────────────────────────

class _BottomBar extends StatelessWidget {
  const _BottomBar({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<WizardCubit, WizardState>(
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();

        return Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            children: [
              // Back button
              if (!state.isFirstStep)
                TextButton(
                  onPressed: cubit.v1PreviousStep,
                  child: Text(l10n.wizardBack),
                ),
              // Skip button
              if (state.canSkip && !state.isLastStep)
                TextButton(
                  onPressed: () async {
                    await cubit.v1SkipWizard();
                    // M98: Sync after wizard skip
                    debugPrint('=== SYNC AFTER WIZARD SKIP ===');
                    getIt<SyncService>()
                        .sync()
                        .catchError((_) => const SyncResult(error: 'skip-sync'));
                    if (context.mounted) context.go('/dashboard');
                  },
                  child: Text(l10n.wizardSkip),
                ),
              const Spacer(),
              // Next / Finish button
              if (!state.isLastStep)
                FilledButton(
                  onPressed: cubit.v1NextStep,
                  child: Text(l10n.wizardNext),
                )
              else
                FilledButton(
                  onPressed: state.isSaving
                      ? null
                      : () async {
                          await cubit.completeWizard();
                          // M98: Sync after wizard complete
                          debugPrint('=== SYNC AFTER WIZARD COMPLETE ===');
                          getIt<SyncService>()
                              .sync()
                              .catchError(
                                (_) => const SyncResult(error: 'wizard-sync'),
                              );
                          if (context.mounted) context.go('/dashboard');
                        },
                  child: state.isSaving
                      ? const SizedBox(
                          width: 20,
                          height: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : Text(l10n.wizardFinish),
                ),
            ],
          ),
        );
      },
    );
  }
}

// ─── Step 1: Welcome + Language ─────────────────────────────────

class _Step1Welcome extends StatelessWidget {
  const _Step1Welcome();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return BlocBuilder<WizardCubit, WizardState>(
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();

        return Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                Icons.bloodtype_rounded,
                size: 72,
                color: theme.colorScheme.primary,
              ),
              const SizedBox(height: 24),
              Text(
                l10n.wizardWelcomeTitle,
                style: theme.textTheme.headlineMedium,
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 12),
              Text(
                l10n.wizardWelcomeSubtitle,
                style: theme.textTheme.bodyLarge,
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 32),
              Text(
                l10n.wizardLanguageLabel,
                style: theme.textTheme.titleMedium,
              ),
              const SizedBox(height: 12),
              SegmentedButton<String>(
                segments: const [
                  ButtonSegment(value: 'cs', label: Text('Čeština')),
                  ButtonSegment(value: 'en', label: Text('English')),
                  ButtonSegment(value: 'sk', label: Text('Slovenčina')),
                ],
                selected: {state.language},
                onSelectionChanged: (selected) {
                  cubit.setLanguage(selected.first);
                },
              ),
            ],
          ),
        );
      },
    );
  }
}

// ─── Step 2: Glucose unit + target range ────────────────────────

class _Step2Glucose extends StatelessWidget {
  const _Step2Glucose();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return BlocBuilder<WizardCubit, WizardState>(
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();
        final isMmol = state.glucoseUnit == 'mmol/L';

        final lowMin =
            isMmol ? WizardState.glucoseLowMin : WizardState.mgDlLowMin;
        final lowMax =
            isMmol ? WizardState.glucoseLowMax : WizardState.mgDlLowMax;
        final highMin =
            isMmol ? WizardState.glucoseHighMin : WizardState.mgDlHighMin;
        final highMax =
            isMmol ? WizardState.glucoseHighMax : WizardState.mgDlHighMax;

        return SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SizedBox(height: 24),
              Text(
                l10n.wizardGlucoseTitle,
                style: theme.textTheme.headlineSmall,
              ),
              const SizedBox(height: 8),
              Text(
                l10n.wizardGlucoseSubtitle,
                style: theme.textTheme.bodyMedium,
              ),
              const SizedBox(height: 24),
              // Unit toggle
              Text(l10n.wizardUnitLabel, style: theme.textTheme.titleSmall),
              const SizedBox(height: 8),
              SegmentedButton<String>(
                segments: const [
                  ButtonSegment(value: 'mmol/L', label: Text('mmol/L')),
                  ButtonSegment(value: 'mg/dL', label: Text('mg/dL')),
                ],
                selected: {state.glucoseUnit},
                onSelectionChanged: (selected) {
                  cubit.setGlucoseUnit(selected.first);
                },
              ),
              // Web 14. kolo 1.4 (majitel 25. 11.): co volba opravdu mění.
              const SizedBox(height: 4),
              Text(l10n.jednotkyJenCileAPrahy, style: theme.textTheme.bodySmall),
              const SizedBox(height: 24),
              // Low target
              Text(
                l10n.wizardTargetLow(
                  // 🔢 RUN5-NAL-4 (3. 11. 2026): čárka podle jazyka (jen
                  // text; posuvník ukládá číslo beze změny).
                  desetinnaCarkaVTextuUi(
                    context,
                    state.glucoseTargetLow.toStringAsFixed(isMmol ? 1 : 0),
                  ),
                  state.glucoseUnit,
                ),
                style: theme.textTheme.titleSmall,
              ),
              Slider(
                value: state.glucoseTargetLow.clamp(lowMin, lowMax),
                min: lowMin,
                max: lowMax,
                divisions: isMmol ? 30 : 54,
                label: desetinnaCarkaVTextuUi(
                  context,
                  state.glucoseTargetLow.toStringAsFixed(isMmol ? 1 : 0),
                ),
                onChanged: (v) => cubit.setGlucoseTargetLow(
                  double.parse(v.toStringAsFixed(isMmol ? 1 : 0)),
                ),
              ),
              // High target
              Text(
                l10n.wizardTargetHigh(
                  // 🔢 RUN5-NAL-4 (3. 11. 2026): čárka podle jazyka (jen
                  // text; posuvník ukládá číslo beze změny).
                  desetinnaCarkaVTextuUi(
                    context,
                    state.glucoseTargetHigh.toStringAsFixed(isMmol ? 1 : 0),
                  ),
                  state.glucoseUnit,
                ),
                style: theme.textTheme.titleSmall,
              ),
              Slider(
                value: state.glucoseTargetHigh.clamp(highMin, highMax),
                min: highMin,
                max: highMax,
                divisions: isMmol ? 90 : 162,
                label: desetinnaCarkaVTextuUi(
                  context,
                  state.glucoseTargetHigh.toStringAsFixed(isMmol ? 1 : 0),
                ),
                onChanged: (v) => cubit.setGlucoseTargetHigh(
                  double.parse(v.toStringAsFixed(isMmol ? 1 : 0)),
                ),
              ),
              const SizedBox(height: 16),
              // Preview color band
              _TargetRangePreview(
                low: state.glucoseTargetLow,
                high: state.glucoseTargetHigh,
                unit: state.glucoseUnit,
              ),
              const SizedBox(height: 24),
              // Alert thresholds with descriptive text (UX 4)
              Card(
                color: theme.colorScheme.surfaceContainerHighest.withValues(alpha: 0.5),
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(
                    l10n.wizardThresholdsExplanation,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurface.withValues(alpha: 0.7),
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 16),
              Text(
                l10n.settingsAlertRisingThreshold,
                style: theme.textTheme.titleSmall,
              ),
              Text(
                '${mmolUi(context, state.alertRisingThreshold)} ${state.glucoseUnit}',
                style: theme.textTheme.bodySmall,
              ),
              Slider(
                value: state.alertRisingThreshold.clamp(4.0, 12.0),
                min: 4.0,
                max: 12.0,
                divisions: 80,
                label: mmolUi(context, state.alertRisingThreshold), // 🔢 N10
                onChanged: (v) => cubit.setAlertRisingThreshold(
                  double.parse(v.toStringAsFixed(1)),
                ),
              ),
              const SizedBox(height: 8),
              Text(
                l10n.settingsAlertFallingThreshold,
                style: theme.textTheme.titleSmall,
              ),
              Text(
                '${mmolUi(context, state.alertFallingThreshold)} ${state.glucoseUnit}',
                style: theme.textTheme.bodySmall,
              ),
              Slider(
                value: state.alertFallingThreshold.clamp(2.5, 6.0),
                min: 2.5,
                max: 6.0,
                divisions: 35,
                label: mmolUi(context, state.alertFallingThreshold),
                onChanged: (v) => cubit.setAlertFallingThreshold(
                  double.parse(v.toStringAsFixed(1)),
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _TargetRangePreview extends StatelessWidget {
  const _TargetRangePreview({
    required this.low,
    required this.high,
    required this.unit,
  });

  final double low;
  final double high;
  final String unit;

  @override
  Widget build(BuildContext context) {
    final isMmol = unit == 'mmol/L';
    final totalMax = isMmol ? 15.0 : 270.0;

    final lowFraction = (low / totalMax).clamp(0.0, 1.0);
    final highFraction = (high / totalMax).clamp(0.0, 1.0);
    final rangeFraction = (highFraction - lowFraction).clamp(0.0, 1.0);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          AppLocalizations.of(context)!.wizardRangePreview,
          style: Theme.of(context).textTheme.titleSmall,
        ),
        const SizedBox(height: 8),
        ClipRRect(
          borderRadius: BorderRadius.circular(6),
          child: SizedBox(
            height: 24,
            child: Row(
              children: [
                Flexible(
                  flex: (lowFraction * 100).round().clamp(1, 99),
                  child: Container(color: SemanticColors.nahledPasmaNizko),
                ),
                Flexible(
                  flex: (rangeFraction * 100).round().clamp(1, 99),
                  child: Container(color: SemanticColors.nahledPasmaVCili),
                ),
                Flexible(
                  flex: ((1 - highFraction) * 100).round().clamp(1, 99),
                  child: Container(color: SemanticColors.nahledPasmaVysoko),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

// ─── Step 3: Insulin pen ────────────────────────────────────────

class _Step3Pen extends StatelessWidget {
  const _Step3Pen();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return BlocBuilder<WizardCubit, WizardState>(
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();

        return Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SizedBox(height: 24),
              Text(
                l10n.wizardPenTitle,
                style: theme.textTheme.headlineSmall,
              ),
              const SizedBox(height: 8),
              Text(
                l10n.wizardPenSubtitle,
                style: theme.textTheme.bodyMedium,
              ),
              const SizedBox(height: 24),
              // M90: NovoPen 6 — fully functional
              _PenOption(
                title: 'NovoPen 6',
                subtitle: l10n.wizardPenNovoPen6Desc,
                icon: Icons.nfc_rounded,
                isSelected: state.penType == 'novopen6',
                onTap: () => cubit.setPenType('novopen6'),
              ),
              if (state.penType == 'novopen6')
                _InfoCard(text: l10n.wizardPenInfoNovoPen6),
              // M90 → 🩺 T2-A (PŘEDAT balíku P č. 3): NovoPen Echo Plus už
              // ⛔ ne „Podpora připravována" — stejně jako průvodce v2
              // (`v2/steps/pen_step.dart`): volitelný, čte se týmž NFC
              // driverem jako NovoPen 6, po výběru upozornění na postup čtení.
              _PenOption(
                title: 'NovoPen Echo Plus',
                subtitle: l10n.penReadEchoPlusTileDesc,
                icon: Icons.nfc_rounded,
                isSelected: state.penType == kPenTypeEchoPlus,
                onTap: () => cubit.setPenType(kPenTypeEchoPlus),
              ),
              if (state.penType == kPenTypeEchoPlus)
                _InfoCard(text: l10n.penReadEchoPlusWarning),
              // M90: renamed "Nemám pero / ruční zadávání"
              _PenOption(
                title: l10n.wizardPenNoneManual,
                subtitle: l10n.wizardPenNoneManualDesc,
                icon: Icons.not_interested_rounded,
                isSelected: state.penType == 'none',
                onTap: () => cubit.setPenType('none'),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _PenOption extends StatelessWidget {
  const _PenOption({
    required this.title,
    required this.subtitle,
    required this.icon,
    required this.isSelected,
    required this.onTap,
  });

  final String title;
  final String subtitle;
  final IconData icon;
  final bool isSelected;
  final VoidCallback onTap;
  // REVIZE 30. 9.: už ho nikdo nepředává (Echo Plus volitelný) ⇒ parametr
  // konstruktoru pryč (warning unused_element_parameter); vzhled beze změny.
  final bool enabled = true;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;
    return Opacity(
      opacity: enabled ? 1.0 : 0.5,
      child: Card(
        elevation: isSelected ? 2 : 0,
        color: isSelected
            ? theme.colorScheme.primaryContainer
            : theme.colorScheme.surfaceContainerLow,
        margin: const EdgeInsets.only(bottom: 8),
        child: ListTile(
          leading: Icon(icon),
          title: Row(
            children: [
              Text(title),
              if (!enabled) ...[
                const SizedBox(width: 8),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.tertiaryContainer,
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Text(
                    l10n.wizardSensorComingSoon,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: theme.colorScheme.onTertiaryContainer,
                    ),
                  ),
                ),
              ],
            ],
          ),
          subtitle: Text(subtitle),
          trailing:
              isSelected ? Icon(Icons.check_circle, color: theme.colorScheme.primary) : null,
          onTap: enabled ? onTap : null,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        ),
      ),
    );
  }
}

// ─── Step 4: CGM sensor ─────────────────────────────────────────

class _Step4Sensor extends StatelessWidget {
  const _Step4Sensor();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return BlocBuilder<WizardCubit, WizardState>(
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();

        return Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SizedBox(height: 24),
              Text(
                l10n.wizardSensorTitle,
                style: theme.textTheme.headlineSmall,
              ),
              const SizedBox(height: 8),
              Text(
                l10n.wizardSensorSubtitle,
                style: theme.textTheme.bodyMedium,
              ),
              const SizedBox(height: 24),
              // M89: Libre 2+ first (BLE direct works), Libre 3 second (coming soon)
              _SensorOption(
                title: 'FreeStyle Libre 2 Plus',
                subtitle: l10n.wizardSensorLibre2PlusBle,
                isSelected: state.sensorType == 'libre2',
                onTap: () => cubit.setSensorType('libre2'),
              ),
              // M91: Libre 3 — disabled, coming soon
              _SensorOption(
                title: 'FreeStyle Libre 3',
                subtitle: l10n.wizardSensorComingSoon,
                isSelected: false,
                onTap: () {},
                enabled: false,
              ),
              // M91: Dexcom G7 — disabled, coming soon
              _SensorOption(
                title: 'Dexcom G7',
                subtitle: l10n.wizardSensorComingSoon,
                isSelected: false,
                onTap: () {},
                enabled: false,
              ),
              _SensorOption(
                title: l10n.wizardSensorNone,
                subtitle: l10n.wizardSensorNoneDesc,
                isSelected: state.sensorType == 'none',
                onTap: () => cubit.setSensorType('none'),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _SensorOption extends StatelessWidget {
  const _SensorOption({
    required this.title,
    required this.subtitle,
    required this.isSelected,
    required this.onTap,
    this.enabled = true,
  });

  final String title;
  final String subtitle;
  final bool isSelected;
  final VoidCallback onTap;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;
    return Opacity(
      opacity: enabled ? 1.0 : 0.5,
      child: Card(
        elevation: isSelected ? 2 : 0,
        color: isSelected
            ? theme.colorScheme.primaryContainer
            : theme.colorScheme.surfaceContainerLow,
        margin: const EdgeInsets.only(bottom: 8),
        child: ListTile(
          leading: const Icon(Icons.sensors_rounded),
          title: Row(
            children: [
              Text(title),
              if (!enabled) ...[
                const SizedBox(width: 8),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.tertiaryContainer,
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Text(
                    l10n.wizardSensorComingSoon,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: theme.colorScheme.onTertiaryContainer,
                    ),
                  ),
                ),
              ],
            ],
          ),
          subtitle: Text(subtitle),
          trailing:
              isSelected ? Icon(Icons.check_circle, color: theme.colorScheme.primary) : null,
          onTap: enabled ? onTap : null,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        ),
      ),
    );
  }
}

// ─── Info card ──────────────────────────────────────────────────

class _InfoCard extends StatelessWidget {
  const _InfoCard({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      color: theme.colorScheme.tertiaryContainer,
      margin: const EdgeInsets.only(bottom: 8, left: 4, right: 4),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(
          children: [
            Icon(
              Icons.info_outline,
              size: 20,
              color: theme.colorScheme.onTertiaryContainer,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                text,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onTertiaryContainer,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ─── Step 5: LibreLinkUp ─────────────────────────────────────

class _Step5Llu extends StatefulWidget {
  const _Step5Llu();

  @override
  State<_Step5Llu> createState() => _Step5LluState();
}

class _Step5LluState extends State<_Step5Llu> {
  late final TextEditingController _emailController;
  late final TextEditingController _passwordController;
  bool _initialized = false;

  @override
  void initState() {
    super.initState();
    _emailController = TextEditingController();
    _passwordController = TextEditingController();
  }

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return BlocBuilder<WizardCubit, WizardState>(
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();

        if (!_initialized) {
          _emailController.text = state.lluEmail;
          _initialized = true;
        }

        return SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SizedBox(height: 24),
              Text(
                l10n.wizardLluTitle,
                style: theme.textTheme.headlineSmall,
              ),
              const SizedBox(height: 8),
              Text(
                l10n.wizardLluSubtitle,
                style: theme.textTheme.bodyMedium,
              ),
              const SizedBox(height: 16),
              // Warning card about two accounts
              Card(
                color: theme.colorScheme.errorContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(
                        Icons.warning_amber_rounded,
                        size: 20,
                        color: theme.colorScheme.onErrorContainer,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          l10n.wizardLluWarning,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: theme.colorScheme.onErrorContainer,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),
              TextField(
                controller: _emailController,
                decoration: InputDecoration(
                  labelText: l10n.wizardLluEmail,
                  border: const OutlineInputBorder(),
                  prefixIcon: const Icon(Icons.email_outlined),
                ),
                keyboardType: TextInputType.emailAddress,
                onChanged: cubit.setLluEmail,
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _passwordController,
                decoration: InputDecoration(
                  labelText: l10n.wizardLluPassword,
                  border: const OutlineInputBorder(),
                  prefixIcon: const Icon(Icons.lock_outline),
                ),
                obscureText: true,
                onChanged: cubit.setLluPassword,
              ),
              const SizedBox(height: 16),
              // Login button
              SizedBox(
                width: double.infinity,
                child: FilledButton.icon(
                  // ⭐ P1 / INT01 (Q16 B, V2a-Z): výběr „koho sledovat"
                  // i v záložním v1 průvodci (WIZARD_V2=false).
                  onPressed: state.lluStatus == LluLoginStatus.loggingIn
                      ? null
                      : () => cubit.lluLogin(
                            choosePatient: (patients, notFound) async {
                              if (!context.mounted) return null;
                              return showLluPatientChoiceDialog(
                                context,
                                patients,
                                notFound: notFound,
                              );
                            },
                          ),
                  icon: state.lluStatus == LluLoginStatus.loggingIn
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.login),
                  label: Text(l10n.wizardLluLogin),
                ),
              ),
              const SizedBox(height: 12),
              // Status indicator
              _LluStatusIndicator(status: state.lluStatus, error: state.lluError),
              const SizedBox(height: 8),
              // Skip text
              Center(
                child: Text(
                  l10n.wizardLluSkip,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurface.withValues(alpha: 0.5),
                  ),
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _LluStatusIndicator extends StatelessWidget {
  const _LluStatusIndicator({required this.status, required this.error});

  final LluLoginStatus status;
  final String error;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    switch (status) {
      case LluLoginStatus.notLoggedIn:
        return Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(Icons.hourglass_empty, size: 16),
            const SizedBox(width: 4),
            Text(
              l10n.wizardLluStatusNotLoggedIn,
              style: theme.textTheme.bodySmall,
            ),
          ],
        );
      case LluLoginStatus.loggingIn:
        return Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const SizedBox(
              width: 14,
              height: 14,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 4),
            Text(
              l10n.wizardLluStatusLoggingIn,
              style: theme.textTheme.bodySmall,
            ),
          ],
        );
      case LluLoginStatus.loggedIn:
        return Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.check_circle, size: 16, color: theme.colorScheme.primary),
            const SizedBox(width: 4),
            Text(
              l10n.wizardLluStatusLoggedIn,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.primary,
              ),
            ),
          ],
        );
      case LluLoginStatus.error:
        return Column(
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(Icons.error, size: 16, color: theme.colorScheme.error),
                const SizedBox(width: 4),
                Text(
                  l10n.wizardLluLoginFailed,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.error,
                  ),
                ),
              ],
            ),
            // `lluMissingCredentials` je STROJOVÝ kód z cubitu (nemá
            // `BuildContext` na l10n) — nikdy ho neukazuj syrový.
            if (error.isNotEmpty)
              Text(
                error == WizardCubit.lluMissingCredentials
                    ? l10n.wizardV2CgmConnectMissing
                    // VINT-01: strojový kód „účet se změnil" ⇒ věta z l10n.
                    : error == LibreLinkUpService.chybaZmenaUctu
                        ? l10n.cgmConnectAccountChanged
                        : error,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: theme.colorScheme.error,
                ),
              ),
          ],
        );
    }
  }
}

// 🗑️ 2026-09-17: ZDE BYL KROK „Integrace" (`_Step6Integrations`) — čtyři
// textová pole: Home Assistant webhook, InfluxDB URL, InfluxDB token,
// Nightscout URL.
//
// 🔴 PROČ ZMIZEL: ta pole se uložila do trezoru telefonu a ⛔ NIKDO je nikdy
// nepřečetl. Appka je záměrně neposílala na server (`app_settings_sync_service`
// je měl na seznamu „nikdy neodesílat") a server si bral vlastní konfiguraci
// z `.env`. ⇒ Uživatel v prvním spuštění vyplňoval formulář, který nic nedělal.
// ⭐⭐ Slibovat funkci, která neexistuje, je horší než ji nemít.
//
// ⚠️ Spolu s tím: `WizardState.totalSteps` 7 → 6.
// Celý příběh: docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

// ─── Step 6: Done ───────────────────────────────────────────────

class _Step6Done extends StatelessWidget {
  const _Step6Done();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 24),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(
            Icons.check_circle_outline_rounded,
            size: 72,
            color: theme.colorScheme.primary,
          ),
          const SizedBox(height: 24),
          Text(
            l10n.wizardDoneTitle,
            style: theme.textTheme.headlineMedium,
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 12),
          Text(
            l10n.wizardDoneSubtitle,
            style: theme.textTheme.bodyLarge,
            textAlign: TextAlign.center,
          ),
        ],
      ),
    );
  }
}
