// V3 DESIGN: DsListRow + MenuRow — dle CSS `.row` / `.mrow`
// (řádky seznamů záznamů a menu rozcestníku).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

/// Řádek záznamu: ikona v dlaždici 38×38 + title/meta + vpravo val/time.
class DsListRow extends StatelessWidget {
  const DsListRow({
    super.key,
    required this.icon,
    required this.title,
    this.iconColor,
    this.meta,
    this.rightVal,
    this.rightValColor,
    this.time,
    this.time2,
    this.onTap,
  });

  final IconData icon;

  /// Barva ikony; `null` ⇒ akcent z tématu (🎨 T1-F, výchozí měděná).
  final Color? iconColor;
  final String title;
  final String? meta;

  /// Hodnota vpravo (např. dávka '4.0 U') — tnum, 15/700.
  final String? rightVal;

  /// `null` ⇒ hlavní text z tématu (🌗 RUN8 B9; tmavé = dnešní `DT.text`).
  final Color? rightValColor;

  /// Čas vpravo (12px, text3).
  final String? time;

  /// Druhý řádek času (např. 'před 2 h').
  final String? time2;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    final row = Padding(
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 14),
      child: Row(
        children: [
          Container(
            width: 38,
            height: 38,
            decoration: BoxDecoration(
              color: gb.surface2,
              borderRadius: BorderRadius.circular(DT.rChip),
            ),
            child: Icon(
              icon,
              size: 19,
              color: iconColor ?? AccentPalette.of(context).accent,
            ),
          ),
          const SizedBox(width: 13),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  overflow: TextOverflow.ellipsis,
                  style: DT.font(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: gb.text,
                    height: 1.25,
                  ),
                ),
                if (meta != null) ...[
                  const SizedBox(height: 2),
                  Text(
                    meta!,
                    overflow: TextOverflow.ellipsis,
                    style: DT.font(fontSize: 12.5, color: gb.text2),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(width: 8),
          Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              if (rightVal != null)
                Text(
                  rightVal!,
                  style: DT.numStyle(
                    fontSize: 15,
                    color: rightValColor ?? gb.text,
                  ),
                ),
              if (time != null)
                Text(
                  time!,
                  style: DT.font(fontSize: 12, color: gb.text3),
                ),
              if (time2 != null) ...[
                const SizedBox(height: 2),
                Text(
                  time2!,
                  style: DT.font(fontSize: 12, color: gb.text3),
                ),
              ],
            ],
          ),
        ],
      ),
    );

    if (onTap == null) return row;
    return InkWell(onTap: onTap, child: row);
  }
}

/// Řádek menu rozcestníku: ikona 23 accent + title/sub + chevron.
class MenuRow extends StatelessWidget {
  const MenuRow({
    super.key,
    required this.icon,
    required this.title,
    this.sub,
    this.iconColor,
    this.titleColor,
    this.onTap,
    this.trailing,
  });

  final IconData icon;
  final String title;
  final String? sub;

  /// Barva ikony; `null` ⇒ akcent z tématu (🎨 T1-F, výchozí měděná).
  final Color? iconColor;
  /// `null` ⇒ hlavní text z tématu (🌗 RUN8 B9; tmavé = dnešní `DT.text`).
  final Color? titleColor;
  final VoidCallback? onTap;

  /// Vlastní widget vpravo (default chevron).
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    // 🌗 RUN8 B9: barvy z tématu (tmavé = dnešní DT, světlé = nové).
    final gb = context.gb;
    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 15),
        child: Row(
          children: [
            Icon(
              icon,
              size: 23,
              color: iconColor ?? AccentPalette.of(context).accent,
            ),
            const SizedBox(width: 15),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    overflow: TextOverflow.ellipsis,
                    style: DT.font(
                      fontSize: 15.5,
                      fontWeight: FontWeight.w600,
                      color: titleColor ?? gb.text,
                    ),
                  ),
                  if (sub != null) ...[
                    const SizedBox(height: 2),
                    Text(
                      sub!,
                      overflow: TextOverflow.ellipsis,
                      style: DT.font(fontSize: 13, color: gb.text2),
                    ),
                  ],
                ],
              ),
            ),
            trailing ??
                Icon(Icons.chevron_right, size: 20, color: gb.text3),
          ],
        ),
      ),
    );
  }
}
