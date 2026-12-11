// ZÁSOBY v2 — sdílený modal „Naskladnit do zásob".
//
// Volá se z průvodce přidáním pera (add_pen_wizard_page) a ze senzor hubu
// (sensor_hub_page) — po přidání pera / při naskladnění senzorů. Vytvoří zásobu
// přes EXISTUJÍCÍ /api/v1/supplies (POST) v množství, které uživatel zadá.
//
// Klíčové pravidlo (majitel 2026-07-10): když uživatel množství NEZADÁ (prázdné
// / 0) → NIC se nevytvoří a zobrazí se disclaimer „bez zadaného množství nelze
// hlídat". Bez počtu totiž days-left ani low-stock notifikace nedávají smysl.
//
// Multi-typ: pro senzory jde vybrat druh (Libre / Dexcom / vlastní) → podporuje
// víc druhů senzorů „skladem" zároveň (víc řádků). Typ inzulínu (krátký/dlouhý)
// se přednastaví dle pera; napojí days-left na reálnou spotřebu daného typu.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Odhad typu inzulínu podle názvu pera/inzulínu (Tresiba/degludec… → 'long',
/// Fiasp/aspart… → 'rapid'). Fallback pro místa BEZ explicitního typu; průvodce
/// perem předává typ napřímo (uživatel ho vybral). Vrací 'rapid' | 'long' |
/// null (neznámý → server fallbackne na celkový avg TDD).
String? guessInsulinTypeFromName(String? name) {
  if (name == null) return null;
  final n = name.toLowerCase();
  const longKeys = [
    'tresiba', 'degludec', 'lantus', 'glargin', 'toujeo', 'abasaglar',
    'semglee', 'levemir', 'detemir', 'insulatard', 'nph', 'basal', 'bazál',
    'bazal', 'dlouh',
  ];
  const rapidKeys = [
    'fiasp', 'novorapid', 'novolog', 'aspart', 'humalog', 'lispro', 'lyumjev',
    'admelog', 'apidra', 'glulis', 'rychl', 'krátk', 'kratk',
  ];
  for (final k in longKeys) {
    if (n.contains(k)) return 'long';
  }
  for (final k in rapidKeys) {
    if (n.contains(k)) return 'rapid';
  }
  return null;
}

/// Zobraz modal „Naskladnit do zásob". Vrací true, když byla zásoba vytvořena
/// (uživatel zadal množství a potvrdil); jinak false (přeskočil / zavřel /
/// nechal bez množství). Nikdy nevyhazuje — chyby POST hlásí SnackBarem.
Future<bool> showSupplyStockPrompt(
  BuildContext context, {
  required String kind, // 'insulin' | 'sensor'
  String? suggestedLabel,
  String? insulinType, // 'rapid' | 'long' | null — jen insulin
  double? unitsPerItem, // insulin: IU na pero (default 300)
  int? daysPerItem, // sensor: dny na senzor (default 14)
}) async {
  final created = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    builder: (_) => _SupplyStockSheet(
      kind: kind,
      suggestedLabel: suggestedLabel,
      insulinType: insulinType,
      unitsPerItem: unitsPerItem,
      daysPerItem: daysPerItem,
    ),
  );
  return created ?? false;
}

/// Přednastavené druhy senzorů (label + typická životnost ve dnech). Umožňuje
/// naskladnit víc druhů zároveň a snadný přechod Libre → Dexcom.
const List<({String label, int days})> _sensorPresets = [
  (label: 'FreeStyle Libre 2', days: 14),
  (label: 'FreeStyle Libre 3', days: 14),
  (label: 'Dexcom G7', days: 10),
  (label: 'Dexcom G6', days: 10),
];

class _SupplyStockSheet extends StatefulWidget {
  const _SupplyStockSheet({
    required this.kind,
    this.suggestedLabel,
    this.insulinType,
    this.unitsPerItem,
    this.daysPerItem,
  });

  final String kind;
  final String? suggestedLabel;
  final String? insulinType;
  final double? unitsPerItem;
  final int? daysPerItem;

  @override
  State<_SupplyStockSheet> createState() => _SupplyStockSheetState();
}

class _SupplyStockSheetState extends State<_SupplyStockSheet> {
  final _labelCtrl = TextEditingController();
  final _quantityCtrl = TextEditingController();
  final _paramCtrl = TextEditingController(); // units_per_item / days_per_item
  final _thresholdCtrl = TextEditingController();
  String? _insulinType; // 'rapid' | 'long' | null (jen insulin)

  bool _saving = false;
  bool _showEmptyError = false; // disclaimer „bez množství nelze hlídat"

  bool get _isSensor => widget.kind == 'sensor';

  @override
  void initState() {
    super.initState();
    _labelCtrl.text = widget.suggestedLabel ?? '';
    if (_isSensor) {
      _paramCtrl.text = '${widget.daysPerItem ?? 14}';
      _thresholdCtrl.text = '2'; // min. počet senzorů
    } else {
      _insulinType = widget.insulinType;
      _paramCtrl.text = _fmt(widget.unitsPerItem ?? 300.0);
      _thresholdCtrl.text = '14'; // min. dny do dojití
    }
  }

  @override
  void dispose() {
    _labelCtrl.dispose();
    _quantityCtrl.dispose();
    _paramCtrl.dispose();
    _thresholdCtrl.dispose();
    super.dispose();
  }

  static String _fmt(double v) =>
      v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toString();

  double? _parse(TextEditingController c) =>
      double.tryParse(c.text.replaceAll(',', '.').trim());

  Future<void> _submit() async {
    final l10n = AppLocalizations.of(context)!;
    final qty = _parse(_quantityCtrl);
    // Disclaimer: bez zadaného množství nelze hlídat → nic nevytvářej.
    if (qty == null || qty <= 0) {
      setState(() => _showEmptyError = true);
      return;
    }
    setState(() => _saving = true);

    final fields = <String, dynamic>{
      'kind': widget.kind,
      'label': _labelCtrl.text.trim().isEmpty ? null : _labelCtrl.text.trim(),
      'quantity': qty,
      'low_threshold': _parse(_thresholdCtrl),
    };
    final param = _parse(_paramCtrl);
    if (_isSensor) {
      fields['days_per_item'] = param?.round();
    } else {
      fields['units_per_item'] = param;
      fields['insulin_type'] = _insulinType; // může být null → server fallback
    }

    try {
      await getIt<SuppliesRepository>().create(fields);
      if (!mounted) return;
      Navigator.of(context).pop(true);
    } catch (_) {
      if (!mounted) return;
      setState(() => _saving = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.supplyStockSaveError)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final l10n = AppLocalizations.of(context)!;
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 16, 16, 16 + bottomInset),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(
                  _isSensor ? Icons.sensors : Icons.vaccines,
                  color: theme.colorScheme.primary,
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    l10n.supplyStockTitle,
                    style: theme.textTheme.titleLarge,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              _isSensor
                  ? l10n.supplyStockSensorQuestion
                  // T1-23 (29. 9. 2026): 🗣️ tester nad „Počet per / náplní
                  // navíc" řekl „teď to nechápu" ⇒ srozumitelnější text
                  // (co se počítá a co ne). Jen text, logika beze změny.
                  : l10n.t1aSupplyStockInsulinQuestion,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
            const SizedBox(height: 16),

            // Druh senzoru — presety (Libre / Dexcom / …) pro víc druhů skladem.
            if (_isSensor) ...[
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: _sensorPresets.map((p) {
                  final selected = _labelCtrl.text.trim() == p.label;
                  return ChoiceChip(
                    label: Text(p.label),
                    selected: selected,
                    onSelected: (_) => setState(() {
                      _labelCtrl.text = p.label;
                      _paramCtrl.text = '${p.days}';
                    }),
                  );
                }).toList(),
              ),
              const SizedBox(height: 12),
            ],

            // Typ inzulínu — přednastavený dle pera; napojí days-left na spotřebu.
            if (!_isSensor) ...[
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  l10n.insulinTypeLabel,
                  style: theme.textTheme.labelLarge,
                ),
              ),
              const SizedBox(height: 6),
              SegmentedButton<String>(
                segments: [
                  ButtonSegment(
                    value: 'rapid',
                    label: Text(l10n.supplyStockTypeRapid),
                    icon: const Icon(Icons.bolt),
                  ),
                  ButtonSegment(
                    value: 'long',
                    label: Text(l10n.supplyStockTypeLong),
                    icon: const Icon(Icons.nightlight_round),
                  ),
                ],
                selected: _insulinType == null ? <String>{} : {_insulinType!},
                emptySelectionAllowed: true,
                onSelectionChanged: (s) =>
                    setState(() => _insulinType = s.isEmpty ? null : s.first),
              ),
              const SizedBox(height: 12),
            ],

            TextField(
              controller: _labelCtrl,
              decoration: InputDecoration(
                labelText: l10n.supplyLabel,
                hintText: l10n.supplyLabelHint,
                border: const OutlineInputBorder(),
              ),
              onChanged: (_) => setState(() {}),
            ),
            const SizedBox(height: 12),

            // Počet v zásobě — bez něj hlídání nelze (disclaimer níže).
            TextField(
              controller: _quantityCtrl,
              autofocus: true,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              inputFormatters: [
                FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
              ],
              decoration: InputDecoration(
                labelText: _isSensor
                    ? l10n.supplyStockSensorQuantity
                    : l10n.t1aSupplyStockInsulinQuantity, // T1-23
                border: const OutlineInputBorder(),
                errorText: _showEmptyError
                    // Disclaimer (majitel): bez množství nelze hlídat.
                    ? l10n.supplyStockEmptyError
                    : null,
              ),
              onChanged: (_) {
                if (_showEmptyError) setState(() => _showEmptyError = false);
              },
            ),
            const SizedBox(height: 12),

            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: TextField(
                    controller: _paramCtrl,
                    keyboardType:
                        const TextInputType.numberWithOptions(decimal: true),
                    inputFormatters: [
                      FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                    ],
                    decoration: InputDecoration(
                      labelText: _isSensor
                          ? l10n.supplyStockDaysPerSensor
                          : l10n.supplyStockUnitsPerPen,
                      border: const OutlineInputBorder(),
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextField(
                    controller: _thresholdCtrl,
                    keyboardType:
                        const TextInputType.numberWithOptions(decimal: true),
                    inputFormatters: [
                      FilteringTextInputFormatter.allow(RegExp(r'[\d,.]')),
                    ],
                    decoration: InputDecoration(
                      labelText: _isSensor
                          ? l10n.supplyStockThresholdCount
                          : l10n.supplyStockThresholdDays,
                      border: const OutlineInputBorder(),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            // Trvalý disclaimer (i před submitem) — ať je pravidlo jasné předem.
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  Icons.info_outline,
                  size: 15,
                  color: theme.colorScheme.onSurface.withValues(alpha: 0.5),
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    l10n.supplyStockEmptyNote,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurface.withValues(alpha: 0.5),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),

            Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed:
                        _saving ? null : () => Navigator.of(context).pop(false),
                    child: Text(l10n.supplyStockNotNow),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: FilledButton.icon(
                    onPressed: _saving ? null : _submit,
                    icon: _saving
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.inventory_2_outlined),
                    label: Text(l10n.supplyStockConfirm),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
