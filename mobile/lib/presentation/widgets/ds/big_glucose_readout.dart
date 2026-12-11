// V3 DESIGN: BigGlucoseReadout — dle CSS `.readout`
// (58px/800 tnum, letterSpacing -2, barva dle zóny, šipka trendu,
// jednotka + zdroj vpravo).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // 1611

class BigGlucoseReadout extends StatelessWidget {
  const BigGlucoseReadout({
    super.key,
    required this.value,
    this.trendText,
    this.unit = 'mmol/L',
    this.sourceLine,
    this.targetLow = DT.targetLow,
    this.targetHigh = DT.targetHigh,
    this.color,
  });

  /// Glykémie v mmol/L.
  final double value;

  /// Unicode šipka trendu (např. '→', '↗') — text kvůli M127
  /// (Icon widgety se na některých zařízeních kreslily jako šedý box).
  final String? trendText;
  final String unit;

  /// Druhý řádek vpravo, např. 'Libre API · před 2 min'.
  final String? sourceLine;
  final double targetLow;
  final double targetHigh;

  /// Explicitní barva (jinak dle zóny glykémie).
  final Color? color;

  @override
  Widget build(BuildContext context) {
    // 🌗 RUN8 B9: barva zóny z tématu (tmavé = dnešní `glucoseColor`,
    // světlé = tmavší odstín téže barvy). ⛔ Prahy beze změny.
    final gb = context.gb;
    final c =
        color ?? gb.forGlucose(value, low: targetLow, high: targetHigh);
    // ⭐ U14 / E7 C (UX4): „nad cílem" = žlutá + ▲ (barva není jediný
    // nositel významu). Jen když barva jde ze zóny (⛔ u staré hodnoty ne).
    final nadCilem = color == null &&
        glucoseZone(value, low: targetLow, high: targetHigh) == GluZone.high;

    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          // 1611 (28. 10. 2026): desetinná čárka podle jazyka (jen text).
          mmolUi(context, value),
          style: DT.display(color: c),
        ),
        if (nadCilem) ...[
          const SizedBox(width: 4),
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              '▲',
              key: const Key('u14_readout_nad_cilem'),
              style: DT.font(
                fontSize: 20,
                fontWeight: FontWeight.w800,
                color: c,
                height: 1.0,
              ),
            ),
          ),
        ],
        if (trendText != null) ...[
          const SizedBox(width: 10),
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              trendText!,
              style: DT.font(
                fontSize: 26,
                fontWeight: FontWeight.w700,
                color: c,
                height: 1.0,
              ),
            ),
          ),
        ],
        const Spacer(),
        Column(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Text(
              unit,
              style: DT.font(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                color: gb.text2,
              ),
            ),
            if (sourceLine != null) ...[
              const SizedBox(height: 2),
              Text(
                sourceLine!,
                style: DT.font(fontSize: 11.5, color: gb.text3),
              ),
            ],
          ],
        ),
      ],
    );
  }
}
