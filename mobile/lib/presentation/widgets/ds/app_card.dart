// V3 DESIGN: AppCard — základní karta dle CSS `.card`
// (surface, border 1px, radius 18, padding 16).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

class AppCard extends StatelessWidget {
  const AppCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(DT.s4),
    this.margin,
    this.color,
    this.borderColor,
    this.gradient,
    this.onTap,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final EdgeInsetsGeometry? margin;
  /// `null` ⇒ karta z tématu (🌗 RUN8 B9; tmavé = dnešní `DT.surface`).
  final Color? color;

  /// `null` ⇒ rámeček z tématu (tmavé = dnešní `DT.border`).
  final Color? borderColor;
  final Gradient? gradient;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    final card = Container(
      margin: margin,
      decoration: BoxDecoration(
        color: gradient == null ? (color ?? gb.surface) : null,
        gradient: gradient,
        border: Border.all(color: borderColor ?? gb.border),
        borderRadius: BorderRadius.circular(DT.rCard),
      ),
      child: Material(
        color: Colors.transparent,
        child: onTap != null
            ? InkWell(
                onTap: onTap,
                borderRadius: BorderRadius.circular(DT.rCard),
                child: Padding(padding: padding, child: child),
              )
            : Padding(padding: padding, child: child),
      ),
    );
    return card;
  }
}
