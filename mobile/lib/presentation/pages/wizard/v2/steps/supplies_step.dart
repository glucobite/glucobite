import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/supplies/supply_stock_prompt.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';

/// D2 — Zásoby (senzory + inzulín). DESIGN-wizard-overhaul §2, kap. D / W6.
///
/// **Reuse sdíleného modalu** `showSupplyStockPrompt` (týž jako `add_pen_wizard`
/// a `sensor_hub`) → žádná duplikace formuláře, stejné pravidlo „bez množství se
/// nic nevytvoří". Senzor prefill dle `sensorType` z wizardu. Samostatný
/// `StatefulWidget`, `WizardCubit` čte jen pro prefill. Nepovinné.
class SuppliesStep extends WizardStep {
  const SuppliesStep();

  @override
  String get id => 'supplies';

  /// Nepovinný — zásoby jsou pohodlí, ne podmínka funkčnosti.
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2SuppliesTitle;

  @override
  Widget build(BuildContext context) => const _SuppliesStepBody();
}

class _SuppliesStepBody extends StatefulWidget {
  const _SuppliesStepBody();

  @override
  State<_SuppliesStepBody> createState() => _SuppliesStepBodyState();
}

class _SuppliesStepBodyState extends State<_SuppliesStepBody> {
  List<Map<String, dynamic>> _items = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final items = await getIt<SuppliesRepository>().list();
      if (mounted) {
        setState(() {
          _items = items;
          _loading = false;
        });
      }
    } catch (e) {
      debugPrint('[WizardZasoby] list selhal: $e');
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _addSensor() async {
    final sensorType = context.read<WizardCubit>().state.sensorType;
    final label = sensorType == 'libre2'
        ? 'FreeStyle Libre 2'
        // 🔌 Vlna Syai (S1, 27. 10. 2026)
        : sensorType == 'syai'
            ? 'Syai Tag'
            : null;
    final created = await showSupplyStockPrompt(
      context,
      kind: 'sensor',
      suggestedLabel: label,
      daysPerItem: 14,
    );
    if (created) await _load();
  }

  Future<void> _addInsulin() async {
    final created = await showSupplyStockPrompt(
      context,
      kind: 'insulin',
      unitsPerItem: 300,
    );
    if (created) await _load();
  }

  String _fmtQty(dynamic q) {
    if (q is num) {
      return q == q.roundToDouble() ? q.toStringAsFixed(0) : q.toString();
    }
    return '${q ?? '-'}';
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2SuppliesTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2SuppliesHow),
        const SizedBox(height: 16),
        if (_loading)
          const Center(
            child: Padding(
              padding: EdgeInsets.all(16),
              child: CircularProgressIndicator(),
            ),
          )
        else ...[
          if (_items.isEmpty)
            Text(
              l10n.wizardV2SuppliesEmpty,
              style: textTheme.bodyMedium,
              textAlign: TextAlign.center,
            )
          else
            ..._items.map((it) {
              final isSensor = it['kind'] == 'sensor';
              final label = (it['label'] as String?) ??
                  (isSensor
                      ? l10n.wizardV2SuppliesSensor
                      : l10n.wizardV2SuppliesInsulin);
              return Card(
                child: ListTile(
                  leading: Icon(isSensor ? Icons.sensors : Icons.vaccines),
                  title: Text(label),
                  trailing: Text(
                    _fmtQty(it['quantity']),
                    style: textTheme.titleMedium,
                  ),
                ),
              );
            }),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: _addSensor,
                  icon: const Icon(Icons.sensors),
                  label: Text(l10n.wizardV2SuppliesAddSensor),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: _addInsulin,
                  icon: const Icon(Icons.vaccines),
                  label: Text(l10n.wizardV2SuppliesInsulin),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }
}
