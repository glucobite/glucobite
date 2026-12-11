// V3 DESIGN: StatusBadge — dle CSS `.badge` (good/warn/bad/neutral/info,
// tint pozadí + barevný text, pill, 11.5/700).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

enum StatusBadgeKind { good, warn, bad, neutral, info }

class StatusBadge extends StatelessWidget {
  const StatusBadge({
    super.key,
    required this.label,
    this.kind = StatusBadgeKind.neutral,
    this.icon,
  });

  final String label;
  final StatusBadgeKind kind;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    final (Color bg, Color fg) = switch (kind) {
      StatusBadgeKind.good => (gb.gluInTint, gb.good),
      StatusBadgeKind.warn => (gb.gluHighTint, gb.warn),
      StatusBadgeKind.bad => (gb.gluLowTint, gb.bad),
      StatusBadgeKind.neutral => (gb.surface3, gb.text2),
      StatusBadgeKind.info => (gb.infoTint, gb.info),
    };

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(DT.rPill),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 13, color: fg),
            const SizedBox(width: 5),
          ],
          Text(
            label,
            style: DT.font(
              fontSize: 11.5,
              fontWeight: FontWeight.w700,
              color: fg,
              letterSpacing: 0.2,
            ),
          ),
        ],
      ),
    );
  }
}
