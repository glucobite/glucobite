// V3 DESIGN: StatTile + StatTilesRow — dle CSS `.tiles` / `.tile`
// (grid 3, 1px mezery v barvě border, label uppercase, hodnota 19/800 tnum).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

class StatTile extends StatelessWidget {
  const StatTile({
    super.key,
    required this.label,
    required this.value,
    this.valueColor,
  });

  final String label;
  final String value;
  /// `null` ⇒ hlavní text z tématu (🌗 RUN8 B9; tmavé = dnešní `DT.text`).
  final Color? valueColor;

  @override
  Widget build(BuildContext context) {
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    return Container(
      color: gb.surface,
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 13),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            label.toUpperCase(),
            textAlign: TextAlign.center,
            overflow: TextOverflow.ellipsis,
            style: DT.font(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: gb.text3,
              letterSpacing: 0.5,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            value,
            textAlign: TextAlign.center,
            overflow: TextOverflow.ellipsis,
            style: DT.numStyle(
              fontSize: 19,
              fontWeight: FontWeight.w800,
              color: valueColor ?? gb.text,
            ),
          ),
        ],
      ),
    );
  }
}

/// Řada stat dlaždic s 1px oddělovači (barva border) a radius 14.
class StatTilesRow extends StatelessWidget {
  const StatTilesRow({super.key, required this.tiles});

  final List<StatTile> tiles;

  @override
  Widget build(BuildContext context) {
    final children = <Widget>[];
    for (var i = 0; i < tiles.length; i++) {
      if (i > 0) children.add(const SizedBox(width: 1));
      children.add(Expanded(child: tiles[i]));
    }
    return ClipRRect(
      borderRadius: BorderRadius.circular(14),
      child: Container(
        color: context.gb.border,
        child: IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: children,
          ),
        ),
      ),
    );
  }
}
