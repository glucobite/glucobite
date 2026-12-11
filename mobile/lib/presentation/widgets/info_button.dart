import 'package:flutter/material.dart';

import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// M153b: Reusable info button (?) that shows metric explanation dialog.
/// Used in Statistics page next to each metric header.
class InfoButton extends StatelessWidget {
  final String title;
  final String description;
  final String? idealValues;
  /// Barva kroužku (?). Bez zadání = šedý text z tématu (`gb.text3`).
  final Color? color;

  const InfoButton({
    super.key,
    required this.title,
    required this.description,
    this.idealValues,
    this.color,
  });

  /// A11Y02 (audit 2026-09-23, vlna V6-E): minimální cíl klepnutí
  /// (Material / Android doporučení 48×48 dp).
  static const double minTapTarget = 48;

  @override
  Widget build(BuildContext context) {
    // A11Y02: dřív byl cíl klepnutí jen 18×18 dp (kroužek sám) a bez popisku
    // pro čtečku obrazovky. Kroužek zůstává vizuálně stejný (18 px), ale
    // klikací plocha je 48×48 dp (neprůhledná pro klepnutí i na okraji)
    // a TalkBack přečte „Vysvětlení: <titulek>, tlačítko".
    final l10n = AppLocalizations.of(context)!;
    final barva = color ?? context.gb.text3;
    return Semantics(
      container: true,
      button: true,
      label: l10n.infoButtonSemantics(title),
      onTap: () => _showInfo(context),
      excludeSemantics: true,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: () => _showInfo(context),
        child: SizedBox(
          width: minTapTarget,
          height: minTapTarget,
          child: Center(
            child: Container(
              width: 18,
              height: 18,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(color: barva, width: 1.2),
              ),
              child: Center(
                child: Text(
                  '?',
                  style: TextStyle(
                    fontSize: 11,
                    color: barva,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  void _showInfo(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Row(children: [
          const Text('\u2139\uFE0F ', style: TextStyle(fontSize: 18)),
          Expanded(
            child: Text(title,
                style: Theme.of(context).textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),),
          ),
        ],),
        content: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(description,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        height: 1.5,
                      ),),
              if (idealValues != null) ...[
                const SizedBox(height: 12),
                Container(
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: SemanticColors.idealniHodnoty.withValues(alpha: 0.08),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(
                        color: SemanticColors.idealniHodnoty.withValues(alpha: 0.3),),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      // 🎨 RUN9d (majitel 10. 11.: „kontrasty - ano uprav
                      // prosim"): ve SVĚTLÉM režimu světle zelená #81C784
                      // (~2 : 1) a titulek #4CAF50 (~2,8 : 1) na bílé ⇒ tmavá
                      // zelená z tématu (`gb.good`). Tmavý režim beze změny.
                      Text(l10n.infoButtonIdealValues,
                          style: TextStyle(
                              color: ctx.gb.isDark
                                  ? SemanticColors.idealniHodnoty
                                  : ctx.gb.good,
                              fontWeight: FontWeight.w600,
                              fontSize: 12,),),
                      const SizedBox(height: 4),
                      Text(idealValues!,
                          style: TextStyle(
                              color: ctx.gb.isDark
                                  ? SemanticColors.idealniHodnotyText
                                  : ctx.gb.good,
                              fontSize: 12,
                              height: 1.4,),),
                    ],
                  ),
                ),
              ],
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: Text(l10n.infoButtonOk),
          ),
        ],
      ),
    );
  }
}
