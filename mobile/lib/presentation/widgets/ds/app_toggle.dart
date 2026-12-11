// V3 DESIGN: AppToggle — custom switch dle CSS `.toggle`
// (50×30, pill; off = surface3 + knob #CFC3B4, on = accent + bílý knob).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

class AppToggle extends StatelessWidget {
  const AppToggle({
    super.key,
    required this.value,
    this.onChanged,
  });

  final bool value;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) {
    // 🎨 T1-F: zapnutý stav v barvě akcentu z tématu.
    final accent = AccentPalette.of(context).accent;
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    return GestureDetector(
      onTap: onChanged == null ? null : () => onChanged!(!value),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 200),
        curve: Curves.easeOut,
        width: 50,
        height: 30,
        decoration: BoxDecoration(
          color: value ? accent : gb.surface3,
          borderRadius: BorderRadius.circular(DT.rPill),
          border: Border.all(color: value ? accent : gb.border2),
        ),
        child: AnimatedAlign(
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOut,
          alignment: value ? Alignment.centerRight : Alignment.centerLeft,
          child: Container(
            width: 22,
            height: 22,
            margin: const EdgeInsets.symmetric(horizontal: 3),
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: value ? Colors.white : gb.knobOff,
            ),
          ),
        ),
      ),
    );
  }
}
