import 'package:flutter/material.dart';

import 'package:mobile/core/services/pen_auto_prime_settings.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// 💉 PROSTŘIK-AUTO (29. 9. 2026): sekce „Automaticky rozpoznat prostřik"
/// v dialogu pera (seznam per → klepnutí na pero).
///
/// ⛔ Výchozí VYPNUTO (rozhodnutí majitele). Zapnuto ⇒ nastavitelný strop
/// prostřiku (0,5–4 U po 0,5; výchozí 2 U) a okno, do kdy musí přijít další
/// záznam pera (1–10 min; výchozí 5 min). Bezstavová — hodnotu drží dialog
/// a uloží ji až po „OK".
class PenAutoPrimeSection extends StatelessWidget {
  const PenAutoPrimeSection({
    super.key,
    required this.value,
    required this.onChanged,
  });

  final PenAutoPrimeSettings value;
  final ValueChanged<PenAutoPrimeSettings> onChanged;

  static String _units(double u, String languageCode) {
    final s = u == u.roundToDouble() ? u.toStringAsFixed(0) : u.toStringAsFixed(1);
    return languageCode == 'en' ? s : s.replaceAll('.', ',');
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final lang = Localizations.localeOf(context).languageCode;
    final v = value.normalized();
    final hintStyle = theme.textTheme.bodySmall?.copyWith(
      color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SwitchListTile(
          key: const Key('pen_auto_prime_switch'),
          contentPadding: EdgeInsets.zero,
          secondary: const Icon(Icons.water_drop_outlined),
          title: Text(l10n.insulinPensAutoPrimeTitle),
          value: v.enabled,
          onChanged: (on) => onChanged(v.copyWith(enabled: on)),
        ),
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Text(
            l10n.insulinPensAutoPrimeInfo(
              _units(v.maxPrimeU, lang),
              v.windowMinutes,
            ),
            style: hintStyle,
          ),
        ),
        if (v.enabled) ...[
          Row(
            children: [
              Expanded(child: Text(l10n.insulinPensAutoPrimeMaxLabel)),
              IconButton(
                key: const Key('pen_auto_prime_max_minus'),
                visualDensity: VisualDensity.compact,
                icon: const Icon(Icons.remove_circle_outline),
                onPressed: v.maxPrimeU > PenAutoPrimeSettings.minMaxPrimeU
                    ? () => onChanged(
                          v.copyWith(
                            maxPrimeU: PenAutoPrimeSettings.clampMaxPrimeU(
                              v.maxPrimeU - PenAutoPrimeSettings.stepMaxPrimeU,
                            ),
                          ),
                        )
                    : null,
              ),
              Text(
                '${_units(v.maxPrimeU, lang)} U',
                key: const Key('pen_auto_prime_max_value'),
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
              IconButton(
                key: const Key('pen_auto_prime_max_plus'),
                visualDensity: VisualDensity.compact,
                icon: const Icon(Icons.add_circle_outline),
                onPressed: v.maxPrimeU < PenAutoPrimeSettings.maxMaxPrimeU
                    ? () => onChanged(
                          v.copyWith(
                            maxPrimeU: PenAutoPrimeSettings.clampMaxPrimeU(
                              v.maxPrimeU + PenAutoPrimeSettings.stepMaxPrimeU,
                            ),
                          ),
                        )
                    : null,
              ),
            ],
          ),
          Row(
            children: [
              Expanded(child: Text(l10n.insulinPensAutoPrimeWindowLabel)),
              IconButton(
                key: const Key('pen_auto_prime_window_minus'),
                visualDensity: VisualDensity.compact,
                icon: const Icon(Icons.remove_circle_outline),
                onPressed:
                    v.windowMinutes > PenAutoPrimeSettings.minWindowMinutes
                        ? () => onChanged(
                              v.copyWith(windowMinutes: v.windowMinutes - 1),
                            )
                        : null,
              ),
              Text(
                l10n.insulinPensAutoPrimeWindowValue(v.windowMinutes),
                key: const Key('pen_auto_prime_window_value'),
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
              IconButton(
                key: const Key('pen_auto_prime_window_plus'),
                visualDensity: VisualDensity.compact,
                icon: const Icon(Icons.add_circle_outline),
                onPressed:
                    v.windowMinutes < PenAutoPrimeSettings.maxWindowMinutes
                        ? () => onChanged(
                              v.copyWith(windowMinutes: v.windowMinutes + 1),
                            )
                        : null,
              ),
            ],
          ),
          Text(l10n.insulinPensAutoPrimeUndoHint, style: hintStyle),
        ],
      ],
    );
  }
}
