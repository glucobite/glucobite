// V3 DESIGN: AppButton — tlačítko dle CSS `.btn` (primary/soft/ghost,
// radius 14, padding 15/18, font 15.5/700, volitelná ikona).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

enum AppButtonVariant { primary, soft, ghost }

class AppButton extends StatelessWidget {
  const AppButton({
    super.key,
    required this.label,
    this.onPressed,
    this.variant = AppButtonVariant.primary,
    this.icon,
    this.fullWidth = true,
    this.color,
    this.foregroundColor,
  });

  final String label;
  final VoidCallback? onPressed;
  final AppButtonVariant variant;
  final IconData? icon;
  final bool fullWidth;

  /// Volitelný override pozadí (např. hypo akce — gluLow).
  final Color? color;
  final Color? foregroundColor;

  @override
  Widget build(BuildContext context) {
    // 🎨 T1-F: akcent z tématu (výchozí měděná = dřívější DT.accent).
    // ⭐ Override [color] (např. hypo akce = gluLow) má přednost ⇒ barvy
    //    glykémie / alarmů se akcentem nemění.
    final accent = AccentPalette.of(context);
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    final Color bg;
    final Color fg;
    Color? borderColor;
    switch (variant) {
      case AppButtonVariant.primary:
        bg = color ?? accent.accent;
        fg = foregroundColor ?? accent.onAccent;
      case AppButtonVariant.soft:
        bg = color ?? gb.surface2;
        fg = foregroundColor ?? gb.text;
        borderColor = gb.border;
      case AppButtonVariant.ghost:
        bg = Colors.transparent;
        fg = foregroundColor ?? accent.accent;
        borderColor = gb.border2;
    }

    final content = Row(
      mainAxisSize: fullWidth ? MainAxisSize.max : MainAxisSize.min,
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        if (icon != null) ...[
          Icon(icon, size: 19, color: fg),
          const SizedBox(width: 9),
        ],
        Flexible(
          child: Text(
            label,
            overflow: TextOverflow.ellipsis,
            style: DT.font(
              fontSize: 15.5,
              fontWeight: FontWeight.w700,
              color: fg,
            ),
          ),
        ),
      ],
    );

    return Material(
      color: bg,
      borderRadius: BorderRadius.circular(DT.rBtn),
      child: InkWell(
        onTap: onPressed,
        borderRadius: BorderRadius.circular(DT.rBtn),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 15),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(DT.rBtn),
            border: borderColor != null ? Border.all(color: borderColor) : null,
          ),
          child: content,
        ),
      ),
    );
  }
}
