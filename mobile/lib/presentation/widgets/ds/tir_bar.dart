// V3 DESIGN: TirBar — dle CSS `.tirbar` + `.tir-legend`
// (segmenty in/low/high jednotného semaforu + legenda).
import 'package:flutter/material.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

class TirBar extends StatelessWidget {
  const TirBar({
    super.key,
    required this.inPct,
    required this.lowPct,
    required this.highPct,
    this.height = 14,
    this.showLegend = true,
    this.labelIn,
    this.labelLow,
    this.labelHigh,
    this.titrPct,
  });

  /// Procenta 0–100.
  final double inPct;
  final double lowPct;
  final double highPct;
  final double height;
  final bool showLegend;
  /// `null` = výchozí popisek z ARB (`tirInRange` / `tirBelow` / `tirAbove`,
  /// cs „V cíli" / „Pod" / „Nad").
  final String? labelIn;
  final String? labelLow;
  final String? labelHigh;

  /// 4.1: TITR (time-in-tight-range, 3,9–7,8 mmol/L) — volitelný řádek pod
  /// legendou. ⭐ B19.3 (2. 10. 2026, M-115): tečka VŽDY neutrální — TITR
  /// je doplňková metrika bez uznávaného klinického cíle (dřív zelená nad
  /// 50 %). null = nezobrazovat. Zobrazuje se jen se zapnutou legendou.
  final double? titrPct;

  @override
  Widget build(BuildContext context) {
    final hasData = inPct > 0 || lowPct > 0 || highPct > 0;
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;

    final bar = ClipRRect(
      borderRadius: BorderRadius.circular(height / 2),
      child: SizedBox(
        height: height,
        child: !hasData
            ? Container(color: gb.surface2)
            : Row(
                children: [
                  if (inPct > 0)
                    Flexible(
                      flex: (inPct * 10).round().clamp(1, 1000),
                      child: Container(color: gb.gluIn),
                    ),
                  if (lowPct > 0)
                    Flexible(
                      flex: (lowPct * 10).round().clamp(1, 1000),
                      child: Container(color: gb.gluLow),
                    ),
                  if (highPct > 0)
                    Flexible(
                      flex: (highPct * 10).round().clamp(1, 1000),
                      child: Container(color: gb.gluHigh),
                    ),
                ],
              ),
      ),
    );

    if (!showLegend) return bar;

    final l10n = AppLocalizations.of(context)!;
    final labelIn = this.labelIn ?? l10n.tirInRange;
    final labelLow = this.labelLow ?? l10n.tirBelow;
    final labelHigh = this.labelHigh ?? l10n.tirAbove;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        bar,
        const SizedBox(height: 10),
        Row(
          children: [
            _LegendItem(
              color: gb.gluIn,
              text: '$labelIn ${_fmt(inPct, l10n)}%',
            ),
            const SizedBox(width: 16),
            _LegendItem(
              color: gb.gluLow,
              text: '$labelLow ${_fmt(lowPct, l10n)}%',
            ),
            const SizedBox(width: 16),
            _LegendItem(
              color: gb.gluHigh,
              text: '$labelHigh ${_fmt(highPct, l10n)}%',
            ),
          ],
        ),
        // ⭐ B19.3: TITR řádek bez hodnocení ⇒ vždy neutrální tečka.
        if (titrPct != null) ...[
          const SizedBox(height: 8),
          _LegendItem(
            color: gb.text3,
            text: l10n.tirBarTitr(_fmt(titrPct!, l10n)),
          ),
        ],
      ],
    );
  }

  // 🔢 RUN5-NAL N10 (31. 10. 2026): „65,7 %" v cs / sk (jen zobrazení).
  static String _fmt(double v, AppLocalizations l10n) =>
      v == v.roundToDouble()
          ? v.toStringAsFixed(0)
          : mmolText(v, l10n.localeName.split('_').first);
}

class _LegendItem extends StatelessWidget {
  const _LegendItem({required this.color, required this.text});

  final Color color;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 9,
          height: 9,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(3),
          ),
        ),
        const SizedBox(width: 6),
        Text(
          text,
          style: DT.font(fontSize: 12.5, color: context.gb.text2),
        ),
      ],
    );
  }
}
