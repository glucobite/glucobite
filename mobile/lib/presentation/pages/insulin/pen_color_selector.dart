import 'package:flutter/material.dart';
import 'package:flutter_colorpicker/flutter_colorpicker.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// M115: Extracted pen color selector — shared between InsulinPensPage and AddPenWizard.
/// Originally _PenColorSelector from insulin_pens_page.dart (M94/M95).
class PenColorSelector extends StatelessWidget {
  const PenColorSelector({
    super.key,
    required this.selected,
    required this.onChanged,
  });

  final String selected;
  final ValueChanged<String> onChanged;

  /// Parse a color string ('blue', 'grey', 'custom:#RRGGBB') to a Color.
  static Color parseColor(String colorStr, ThemeData theme) {
    if (colorStr == 'blue') return SemanticColors.penModra;
    if (colorStr == 'grey') return SemanticColors.penSeda;
    if (colorStr.startsWith('custom:')) {
      final hex = colorStr.substring(7).replaceAll('#', '');
      try {
        return Color(int.parse('FF$hex', radix: 16));
      } catch (_) {}
    }
    return theme.colorScheme.primary;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    Color? customColor;
    final isCustom = selected.startsWith('custom:');
    if (isCustom) {
      final hex = selected.substring(7);
      customColor = _parseHexColor(hex);
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          l10n.settingsPenConfigColor,
          style: theme.textTheme.bodySmall,
        ),
        const SizedBox(height: 8),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceEvenly,
          children: [
            _colorChip(context, 'blue', SemanticColors.penModra, l10n.settingsPenColorBlue),
            _colorChip(context, 'grey', SemanticColors.penSeda, l10n.settingsPenColorGrey),
            GestureDetector(
              onTap: () => _showCustomColorPicker(context, customColor),
              child: Column(
                children: [
                  Container(
                    width: 32,
                    height: 32,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: customColor ?? theme.colorScheme.surfaceContainerHighest,
                      border: Border.all(
                        color: isCustom ? theme.colorScheme.primary : Colors.transparent,
                        width: 3,
                      ),
                    ),
                    child: isCustom
                        ? const Icon(Icons.check, size: 16, color: Colors.white)
                        : Icon(Icons.palette, size: 16, color: theme.colorScheme.onSurface),
                  ),
                  const SizedBox(height: 4),
                  Text(l10n.customColor, style: theme.textTheme.labelSmall),
                ],
              ),
            ),
          ],
        ),
      ],
    );
  }

  void _showCustomColorPicker(BuildContext context, Color? initial) {
    final l10n = AppLocalizations.of(context)!;
    var pickedColor = initial ?? SemanticColors.penVlastniVychozi;

    showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.selectColor),
          content: SingleChildScrollView(
            child: ColorPicker(
              pickerColor: pickedColor,
              onColorChanged: (c) => setDialogState(() => pickedColor = c),
              enableAlpha: false,
              hexInputBar: true,
              labelTypes: const [],
              pickerAreaHeightPercent: 0.7,
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: Text(MaterialLocalizations.of(ctx).cancelButtonLabel),
            ),
            FilledButton(
              onPressed: () {
                final argb = pickedColor.toARGB32();
                final hex = '#${argb.toRadixString(16).padLeft(8, '0').substring(2).toUpperCase()}';
                onChanged('custom:$hex');
                Navigator.pop(ctx);
              },
              child: Text(l10n.selectColor),
            ),
          ],
        ),
      ),
    );
  }

  Widget _colorChip(BuildContext context, String value, Color color, String label) {
    final isSelected = selected == value;
    return GestureDetector(
      onTap: () => onChanged(value),
      child: Column(
        children: [
          Container(
            width: 32,
            height: 32,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: color,
              border: Border.all(
                color: isSelected ? Theme.of(context).colorScheme.primary : Colors.transparent,
                width: 3,
              ),
            ),
            child: isSelected ? const Icon(Icons.check, size: 16, color: Colors.white) : null,
          ),
          const SizedBox(height: 4),
          Text(label, style: Theme.of(context).textTheme.labelSmall),
        ],
      ),
    );
  }

  static Color? _parseHexColor(String hex) {
    try {
      final clean = hex.replaceAll('#', '');
      return Color(int.parse('FF$clean', radix: 16));
    } catch (_) {
      return null;
    }
  }
}
