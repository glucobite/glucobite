import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/constants/insulin_subtypes.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart' show PenConfig;
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/pen_subtype_api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// 🩺 Balík P / O9: hodnota `penType` pro NovoPen Echo Plus.
const String kPenTypeEchoPlus = 'novopen_echo_plus';

/// D1 — Inzulínové pero. DESIGN-wizard-overhaul §2, kap. D.
///
/// Reuse `WizardCubit.setPenType` + existující pen l10n. NovoPen 6 = NFC
/// auto-čtení dávky; „žádné" = ruční zadávání. Detailní správa per (náplň,
/// výměna jehly, dlouhý inzulín) zůstává v Nastavení → Pera — sem patří jen
/// první volba, ať onboarding netrvá věčnost.
///
/// M3-003 Vlna D (2026-07-30): krok navíc ZOBRAZÍ už nastavená pera (lokální
/// `pen_configs`, které `WizardCubit.restoreFromServerThenLoad` mohl právě
/// obnovit ze serveru — vč. stavu náplně). Cíl: uživatel na novém telefonu
/// vidí, že pero je zpátky, a NEPŘIDÁVÁ ho znovu (žádné duplicitní pero).
///
/// **Subtyp rychlého inzulínu (2026-08-26).** Krok byl do té doby jen READ-ONLY
/// výpis per — subtyp (Fiasp vs NovoRapid) se dal nastavit výhradně
/// v Nastavení → Pera, kam se první tester nedostane. Bez něj je IOB jen odhad
/// (rozdíl v DIA je hodina). Krok proto u RYCHLÝCH per nabídne přepínač.
///
/// ⚠️ Zápis jde STEJNOU dvojí cestou jako v `insulin_pens_page`:
///   1. lokálně do `PenConfig.insulinSubtype` (`setPenConfigs`) — to je
///      fallback, ze kterého se čte offline i při studeném backendu,
///   2. best-effort upsert serverového mapování `insulin_name → subtype`
///      (to je zdroj, se kterým počítá IOB výpočet na serveru).
/// Selhání sítě NIC neblokuje — lokální hodnota zůstává a doladí se v
/// Nastavení. Krok pera **nevytváří ani nemaže**; mění jen tenhle jeden údaj.
class PenStep extends WizardStep {
  const PenStep();

  @override
  String get id => 'pen';

  /// Nepovinný — bez pera se dávky zadávají ručně a appka funguje dál.
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardPenTitle;

  @override
  Widget build(BuildContext context) => const _PenStepBody();
}

class _PenStepBody extends StatefulWidget {
  const _PenStepBody();

  @override
  State<_PenStepBody> createState() => _PenStepBodyState();
}

class _PenStepBodyState extends State<_PenStepBody> {
  List<PenConfig> _pens = const [];

  @override
  void initState() {
    super.initState();
    _loadPens();
  }

  /// Načti už nastavená pera (READ-ONLY). Fail-open — chyba = krok se chová
  /// jako dřív (jen volba typu pera).
  Future<void> _loadPens() async {
    try {
      final pens = await getIt<UserSettingsService>().getPenConfigs();
      if (!mounted) return;
      setState(() => _pens = pens);
      // Když pero(a) existují, ale typ pera je pořád „žádné" (nový telefon po
      // obnově), předvyplň NovoPen 6 — jinak by wizard tvrdil, že pero nemá.
      if (pens.isNotEmpty && mounted) {
        final cubit = context.read<WizardCubit>();
        final cur = cubit.state.penType;
        if (cur.isEmpty || cur == 'none') {
          await cubit.setPenType('novopen6');
        }
      }
    } catch (e) {
      debugPrint('[WizardPero] načtení per selhalo: $e');
    }
  }

  /// Změna subtypu rychlého inzulínu u konkrétního pera.
  ///
  /// Lokální zápis je ZÁVAZNÝ (bez něj by se volba ztratila), serverový upsert
  /// je best-effort — když neprojde, IOB spadne na lokální hodnotu / auto-detekci.
  ///
  /// ⚠️ Jen NASTAVENÍ, ne mazání: `PenConfig.copyWith` neumí hodnotu vynulovat
  /// (`insulinSubtype ?? this.insulinSubtype`) a v onboardingu to nikdo
  /// nepotřebuje. Zrušit volbu jde v Nastavení → Pera.
  Future<void> _setSubtype(PenConfig pen, String subtype) async {
    final previous = _pens;
    final updated = [
      for (final p in _pens)
        if (p.penId == pen.penId) p.copyWith(insulinSubtype: subtype) else p,
    ];
    setState(() => _pens = updated);
    try {
      await getIt<UserSettingsService>().setPenConfigs(updated);
    } catch (e) {
      debugPrint('[WizardPero] uložení subtypu selhalo: $e');
      if (mounted) setState(() => _pens = previous);
      return;
    }
    if (subtype.isEmpty) return;
    // Serverové mapování je klíčované NÁZVEM inzulínu (ne perem) — stejně jako
    // v `insulin_pens_page`. Bez názvu se mapovat nedá, tak to necháme na
    // Nastavení.
    final insulinName = pen.name.trim();
    if (insulinName.isEmpty || !getIt.isRegistered<ApiClient>()) return;
    try {
      await PenSubtypeApiClient(dio: getIt<ApiClient>().dio).upsertSubtype(
        insulinName: insulinName,
        insulinSubtype: subtype,
      );
    } catch (e) {
      // Fail-open: lokální hodnota platí, sync se dožene v Nastavení.
      debugPrint('[WizardPero] sync subtypu na server selhal: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<WizardCubit, WizardState>(
      buildWhen: (prev, curr) => prev.penType != curr.penType,
      builder: (context, state) {
        final l10n = AppLocalizations.of(context)!;
        final textTheme = Theme.of(context).textTheme;
        final cubit = context.read<WizardCubit>();

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 8),
            Text(
              l10n.wizardPenTitle,
              style: textTheme.headlineSmall,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 8),
            Text(
              l10n.wizardPenSubtitle,
              style: textTheme.bodyMedium,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            WizardHowItWorksCard(text: l10n.wizardV2PenHow),
            if (_pens.isNotEmpty) ...[
              const SizedBox(height: 12),
              _existingPensCard(context),
            ],
            const SizedBox(height: 12),
            _penTile(
              context,
              cubit: cubit,
              selected: state.penType,
              value: 'novopen6',
              icon: Icons.nfc_rounded,
              title: 'NovoPen 6',
              subtitle: l10n.wizardPenNovoPen6Desc,
            ),
            // 🩺 Balík P / O9 (29. 9. 2026): Echo Plus volitelný (dřív
            // „Podpora připravována"). Čte se týmž NFC driverem jako NovoPen 6;
            // ověřeno zatím jen omezeně ⇒ po výběru upozornění na postup čtení.
            _penTile(
              context,
              cubit: cubit,
              selected: state.penType,
              value: kPenTypeEchoPlus,
              icon: Icons.nfc_rounded,
              title: 'NovoPen Echo Plus',
              subtitle: l10n.penReadEchoPlusTileDesc,
            ),
            _penTile(
              context,
              cubit: cubit,
              selected: state.penType,
              value: 'none',
              icon: Icons.not_interested_rounded,
              title: l10n.wizardPenNoneManual,
              subtitle: l10n.wizardPenNoneManualDesc,
            ),
            if (state.penType == 'novopen6') ...[
              const SizedBox(height: 8),
              WizardLearnMore(
                title: 'NovoPen 6',
                body: l10n.wizardPenInfoNovoPen6,
              ),
            ],
            if (state.penType == kPenTypeEchoPlus) ...[
              const SizedBox(height: 8),
              Card(
                key: const ValueKey<String>('wizard_pen_echo_plus_warning'),
                color: Theme.of(context).colorScheme.tertiaryContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(
                    l10n.penReadEchoPlusWarning,
                    style: textTheme.bodySmall?.copyWith(
                      color: Theme.of(context).colorScheme.onTertiaryContainer,
                    ),
                  ),
                ),
              ),
            ],
          ],
        );
      },
    );
  }

  /// „Tvoje pera už jsou nastavená" — obnovený stav (vč. náplně/jehly).
  /// Texty česky napevno, stejně jako zbytek per-domény (insulin_pens_page) —
  /// generované l10n soubory kvůli tomuhle nesaháme.
  Widget _existingPensCard(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    return Card(
      color: scheme.surfaceContainerHighest,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.check_circle_outline, color: scheme.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Vaše pera už máme nastavená',
                    style: textTheme.titleSmall,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              'Nepřidávejte je znovu — detailní správu (náplň, jehla) najdete '
              'v Nastavení → Pera.',
              style: textTheme.bodySmall,
            ),
            const SizedBox(height: 8),
            for (final p in _pens) ...[
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Text(
                  _penSummary(p),
                  style: textTheme.bodyMedium,
                ),
              ),
              // Subtyp jen u RYCHLÉHO inzulínu — u bazálu nemá význam
              // (parametry DIA/peak řeší jiný model).
              if (p.insulinType == 'rapid') _subtypePicker(context, p),
            ],
          ],
        ),
      ),
    );
  }

  /// Výběr subtypu rychlého inzulínu pro jedno pero.
  Widget _subtypePicker(BuildContext context, PenConfig pen) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final current = pen.insulinSubtype;
    return Padding(
      padding: const EdgeInsets.only(left: 12, top: 4, bottom: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(l10n.wizardV2PenSubtypeLabel, style: textTheme.bodySmall),
          const SizedBox(height: 4),
          DropdownButtonFormField<String>(
            key: Key('wizard_pen_subtype_${pen.penId}'),
            initialValue:
                kInsulinSubtypeShortLabel.containsKey(current) ? current : null,
            isExpanded: true,
            decoration: const InputDecoration(
              isDense: true,
              border: OutlineInputBorder(),
            ),
            hint: Text(l10n.wizardV2PenSubtypeUnset),
            items: [
              for (final option in kInsulinSubtypeOptions)
                DropdownMenuItem<String>(
                  value: option.value,
                  child: Text(
                    option.label,
                    style: const TextStyle(fontSize: 13),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
            onChanged: (v) {
              if (v == null) return;
              unawaited(_setSubtype(pen, v));
            },
          ),
          const SizedBox(height: 4),
          Text(l10n.wizardV2PenSubtypeHow, style: textTheme.bodySmall),
        ],
      ),
    );
  }

  String _penSummary(PenConfig p) {
    final typ = switch (p.insulinType) {
      'long' => 'dlouhý',
      'mixed' => 'mix',
      _ => 'krátký',
    };
    final buf = StringBuffer('• ${p.name.isEmpty ? p.penId : p.name} ($typ)');
    final remaining = p.cartridgeRemainingU;
    if (p.trackingEnabled && remaining != null) {
      buf.write(' — zbývá ${remaining.toStringAsFixed(0)} U');
    }
    if (p.needleTrackingEnabled) {
      buf.write(' — jehla ${p.needleInjectionCount}. vpich');
    }
    return buf.toString();
  }

  Widget _penTile(
    BuildContext context, {
    required WizardCubit cubit,
    required String selected,
    required String value,
    required IconData icon,
    required String title,
    required String subtitle,
  }) {
    // REVIZE 30. 9.: parametr `enabled` odstraněn — po balíku P ho nikdo
    // nepředával (warning unused_element_parameter).
    final scheme = Theme.of(context).colorScheme;
    final isSelected = selected == value;
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 4),
      color: isSelected ? scheme.primaryContainer : null,
      child: ListTile(
        leading: Icon(icon),
        title: Text(title),
        subtitle: Text(subtitle),
        trailing: isSelected ? const Icon(Icons.check_circle) : null,
        onTap: () => cubit.setPenType(value),
      ),
    );
  }
}
