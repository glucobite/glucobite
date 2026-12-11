// V3 DESIGN: AppChip — filtrovací chip dle CSS `.chip`
// (pill, surface + border2; active = accent pozadí + tmavý text).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

class AppChip extends StatelessWidget {
  const AppChip({
    super.key,
    required this.label,
    this.icon,
    this.active = false,
    this.onTap,
  });

  final String label;
  final IconData? icon;
  final bool active;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    // 🎨 T1-F: aktivní chip v barvě akcentu z tématu.
    final accent = AccentPalette.of(context);
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    // ⭐ U měděné zůstává historická #231706 (1:1 dnešní vzhled); jiné
    //    akcenty mají vlastní kontrastní tmavý tón [AccentPalette.onAccent].
    final onActive = accent == AccentPalette.copper
        ? SemanticColors.naMediCip
        : accent.onAccent;
    final fg = active ? onActive : gb.text2;
    // ⭐ U14 / E7 C (UX2): vybraný čip nese ✓ (barva není jediný nositel
    // stavu; tmavý text na akcentu = 7,2 : 1). Ikona čipu se u vybraného
    // nahradí ✓ (jako návrh G).
    final ikona = active ? Icons.check : icon;
    return Material(
      color: active ? accent.accent : gb.surface,
      borderRadius: BorderRadius.circular(DT.rPill),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(DT.rPill),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(DT.rPill),
            border: Border.all(color: active ? accent.accent : gb.border2),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (ikona != null) ...[
                Icon(ikona, size: 15, color: fg),
                const SizedBox(width: 6),
              ],
              Text(
                label,
                style: DT.font(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w600,
                  color: fg,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
