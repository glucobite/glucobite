import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_setup_status.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

/// D7 — „Co teď?" (přidáno 2026-08-26). POSLEDNÍ krok průvodce.
///
/// PROČ: do té doby průvodce skončil tlačítkem Hotovo a uživatel se ocitl na
/// přehledu bez jediného slova o tom, co se bude dít — jestli má na něco čekat,
/// co má udělat první a kde si co doladí. Pro prvního externího testera je
/// tohle rozdíl mezi „appka nic nedělá" a „appka čeká na první hodnotu".
///
/// Čistě prezentační: nic neukládá, nic nečte. Tlačítko Hotovo ve spodní liště
/// je pořád tím, co průvodce dokončí (`isLast` → `completeWizard`).
class WhatsNextStep extends WizardStep {
  const WhatsNextStep();

  @override
  String get id => 'whats_next';

  /// Nepovinný v tom smyslu, že nic nevyžaduje — ale je poslední, takže se
  /// „Dokončit teď" na něm stejně nezobrazí (shell tam dává Hotovo).
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2NextTitle;

  /// ⭐ U12 / B10 (zkušebna U11): řádky „Co teď?" podle toho, co uživatel
  /// v průvodci zvolil. Dřív VŽDY „první glykémie ze senzoru" a „dávky
  /// z pera", i u „bez senzoru" a „ruční zadávání". [stav] `null` = cubit
  /// není (test / jiné místo) ⇒ původní texty.
  ///
  /// ⭐ RUN5-NAL N15 (31. 10. 2026): [cgmPripojeno] = stav jako ve Shrnutí
  /// (`zjistiPripojeniCgm`). `false` (zvoleno, ale nepřipojeno — přihlášení
  /// přeskočené / selhalo) ⇒ ⛔ žádný slib „do pár minut", ale rada, kde
  /// senzor připojit. `null` (nevíme) ⇒ původní text.
  @visibleForTesting
  static List<String> radky(
    AppLocalizations l10n,
    WizardState? stav, {
    bool? cgmPripojeno,
  }) {
    final bezSenzoru = stav != null && stav.sensorType == 'none';
    final bezPera = stav != null && stav.penType == 'none';
    return <String>[
      bezSenzoru
          ? l10n.u12WizardNextNoSensor
          : cgmPripojeno == false
              ? l10n.run5WizardNextNepripojeno
              : l10n.wizardV2Next1,
      l10n.wizardV2Next2,
      bezPera ? l10n.u12WizardNextNoPen : l10n.wizardV2Next3,
      l10n.wizardV2Next4,
    ];
  }

  @override
  Widget build(BuildContext context) {
    WizardState? stav;
    try {
      stav = context.watch<WizardCubit>().state;
    } catch (_) {
      stav = null; // bez průvodce kolem (náhled / test) ⇒ původní texty
    }
    return _CoTedObsah(stav: stav);
  }

  /// ⭐ N15: zjišťování připojení senzoru (v testech se podstrčí).
  @visibleForTesting
  static Future<bool?> Function(String sensorType) zjistiPripojeni =
      zjistiPripojeniCgm;
}

/// ⭐ N15: obsah „Co teď?" — první řádek podle skutečného připojení senzoru.
class _CoTedObsah extends StatefulWidget {
  const _CoTedObsah({required this.stav});

  final WizardState? stav;

  @override
  State<_CoTedObsah> createState() => _CoTedObsahState();
}

class _CoTedObsahState extends State<_CoTedObsah> {
  bool? _pripojeno;

  @override
  void initState() {
    super.initState();
    unawaited(_zjisti());
  }

  Future<void> _zjisti() async {
    final typ = widget.stav?.sensorType;
    if (typ == null) return;
    bool? v;
    try {
      v = await WhatsNextStep.zjistiPripojeni(typ);
    } catch (e) {
      debugPrint('[wizard] Co teď: připojení senzoru nezjištěno: $e');
    }
    if (mounted && v != null) setState(() => _pripojeno = v);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final texty =
        WhatsNextStep.radky(l10n, widget.stav, cgmPripojeno: _pripojeno);
    final items = <(IconData, String)>[
      (Icons.show_chart, texty[0]),
      (Icons.restaurant, texty[1]),
      (Icons.colorize, texty[2]),
      (Icons.settings, texty[3]),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Icon(Icons.rocket_launch_outlined, size: 48, color: scheme.primary),
        const SizedBox(height: 12),
        Text(
          l10n.wizardV2NextTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2NextHow),
        const SizedBox(height: 8),
        for (final (icon, text) in items)
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: Icon(icon, color: scheme.primary),
            title: Text(text, style: textTheme.bodyMedium),
          ),
      ],
    );
  }
}
