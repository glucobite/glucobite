import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// B1 — Výběr CGM zdroje (DESIGN-wizard-overhaul §2, kapitola B).
///
/// Zapisuje `sensor_type` přes existující `WizardCubit.setSensorType` (kanonické
/// hodnoty starého wizardu: `libre2` / `none`). Dexcom má vlastní přihlašovací
/// flow (dexcom_*) → přidá se jako samostatná větev v pozdějším kroku B2.
/// Volitelný (lze „nastavit později") — reálné připojení řeší až B2.
class CgmSourceStep extends WizardStep {
  const CgmSourceStep();

  @override
  String get id => 'cgm_source';

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2CgmTitle;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return BlocBuilder<WizardCubit, WizardState>(
      buildWhen: (prev, curr) => prev.sensorType != curr.sensorType,
      builder: (context, state) {
        final cubit = context.read<WizardCubit>();
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 8),
            Text(
              l10n.wizardV2CgmTitle,
              style: textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            WizardHowItWorksCard(text: l10n.wizardV2CgmHow),
            const SizedBox(height: 12),
            // NEW05 (K2-1, K3-1, DK1): GlucoBite je doplněk — hlavní alarmy
            // musí zajistit aplikace senzoru. Říct to hned při výběru senzoru.
            _SupplementNote(text: l10n.cgmSupplementNote),
            const SizedBox(height: 16),
            _ChoiceCard(
              selected: state.sensorType == 'libre2',
              icon: Icons.sensors,
              // Z2 web 24. 11. 2026: volba platí pro každý Libre sdílený
              // přes LibreLinkUp (2, 2 Plus, 3, 3 Plus) — ne jen 2 Plus.
              title: 'FreeStyle Libre',
              subtitle: l10n.wizardV2CgmLibreSub,
              onTap: () => cubit.setSensorType('libre2'),
            ),
            const SizedBox(height: 12),
            _ChoiceCard(
              selected: state.sensorType == 'dexcom',
              icon: Icons.sensors,
              title: 'Dexcom',
              subtitle: l10n.wizardV2CgmDexcomSub,
              onTap: () => cubit.setSensorType('dexcom'),
            ),
            const SizedBox(height: 12),
            // 🔌 Vlna Syai (S1, 27. 10. 2026, Q5): plnohodnotná třetí volba
            // senzoru (⛔ „beta"). Zapnutí s potvrzením řeší krok B2.
            _ChoiceCard(
              selected: state.sensorType == SyaiKlice.typSenzoruPruvodce,
              icon: Icons.sensors,
              title: 'Syai',
              subtitle: l10n.wizardV2CgmSyaiSub,
              onTap: () => cubit.setSensorType(SyaiKlice.typSenzoruPruvodce),
            ),
            const SizedBox(height: 12),
            _ChoiceCard(
              selected: state.sensorType == 'none',
              icon: Icons.schedule,
              title: l10n.wizardV2CgmNone,
              subtitle: l10n.wizardV2CgmNoneSub,
              onTap: () => cubit.setSensorType('none'),
            ),
          ],
        );
      },
    );
  }
}

class _ChoiceCard extends StatelessWidget {
  const _ChoiceCard({
    required this.selected,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final bool selected;
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      elevation: 0,
      color: selected ? scheme.primaryContainer : null,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: selected ? scheme.primary : scheme.outline,
          width: selected ? 2 : 1,
        ),
      ),
      child: ListTile(
        leading: Icon(
          icon,
          color: selected ? scheme.primary : scheme.onSurfaceVariant,
        ),
        title: Text(title),
        subtitle: Text(subtitle),
        trailing: selected
            ? Icon(Icons.check_circle, color: scheme.primary)
            : null,
        onTap: onTap,
      ),
    );
  }
}

/// NEW05: věta „GlucoBite je doplněk…" (K2-1, K3-1). Záměrně ne zelená —
/// není to ujištění, ale upozornění, že hlavní alarmy dělá aplikace senzoru.
class _SupplementNote extends StatelessWidget {
  const _SupplementNote({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: scheme.tertiaryContainer,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            Icons.notifications_active_outlined,
            size: 20,
            color: scheme.onTertiaryContainer,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              text,
              style: TextStyle(color: scheme.onTertiaryContainer),
            ),
          ),
        ],
      ),
    );
  }
}
