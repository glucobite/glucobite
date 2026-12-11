// V3 DESIGN: SectionLabel — dle CSS `.section-label`
// (uppercase, 12/700, letterSpacing 1.4, accent). Nahrazuje kopírované
// _SectionHeader widgety napříč stránkami.
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';

class SectionLabel extends StatelessWidget {
  const SectionLabel(
    this.text, {
    super.key,
    this.padding = const EdgeInsets.fromLTRB(2, 22, 2, 10),
  });

  final String text;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: padding,
      child: Text(
        text.toUpperCase(),
        style: DT.font(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          // 🎨 T1-F: barva akcentu z tématu (výchozí měděná).
          color: AccentPalette.of(context).accent,
          letterSpacing: 1.4,
        ),
      ),
    );
  }
}
