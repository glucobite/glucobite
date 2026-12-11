import 'package:flutter/material.dart';

/// Akční prázdný stav („den 1").
///
/// PROČ: audit 2026-08-31 napočítal v appce 44 prázdných stavů, z nichž jen
/// čtvrtina vůbec řekla, co má uživatel udělat, a jen 5 mělo tlačítko. Nový
/// uživatel přitom vidí prázdné obrazovky úplně všude — a prázdná obrazovka
/// bez rady je nejčastější důvod, proč se appka po prvním dni odloží.
///
/// Pravidlo: prázdný stav = ikona + co to je + CO S TÍM + tlačítko, které to
/// rovnou udělá. Bez tlačítka jen tam, kde není co nabídnout.
class Day1EmptyState extends StatelessWidget {
  const Day1EmptyState({
    super.key,
    required this.icon,
    required this.title,
    this.body,
    this.primaryLabel,
    this.onPrimary,
    this.primaryIcon,
    this.secondaryLabel,
    this.onSecondary,
    this.secondaryIcon,
  });

  final IconData icon;
  final String title;
  final String? body;

  final String? primaryLabel;
  final VoidCallback? onPrimary;
  final IconData? primaryIcon;

  final String? secondaryLabel;
  final VoidCallback? onSecondary;
  final IconData? secondaryIcon;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final muted = theme.colorScheme.onSurface.withValues(alpha: 0.6);

    // ⚠️ Widget se používá i uvnitř `ListView` (Pera), kde je výška NEOMEZENÁ.
    // `SingleChildScrollView` by tam shodil layout („Vertical viewport was
    // given unbounded height"), takže se scroll zapíná jen když je čím scrollovat.
    return LayoutBuilder(
      builder: (context, constraints) {
        final content = Padding(
          padding: const EdgeInsets.symmetric(horizontal: 32, vertical: 24),
          child: _column(theme, muted),
        );
        if (constraints.maxHeight == double.infinity) {
          return Center(child: content);
        }
        return Center(child: SingleChildScrollView(child: content));
      },
    );
  }

  Widget _column(ThemeData theme, Color muted) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 56, color: muted.withValues(alpha: 0.5)),
        const SizedBox(height: 16),
        Text(
          title,
          textAlign: TextAlign.center,
          style: theme.textTheme.titleMedium?.copyWith(
            fontWeight: FontWeight.w600,
          ),
        ),
        if (body != null) ...[
          const SizedBox(height: 8),
          Text(
            body!,
            textAlign: TextAlign.center,
            style: theme.textTheme.bodyMedium?.copyWith(color: muted),
          ),
        ],
        if (primaryLabel != null && onPrimary != null) ...[
          const SizedBox(height: 20),
          FilledButton.icon(
            key: const Key('day1_empty_primary'),
            onPressed: onPrimary,
            icon: Icon(primaryIcon ?? Icons.add, size: 18),
            label: Text(primaryLabel!),
          ),
        ],
        if (secondaryLabel != null && onSecondary != null) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const Key('day1_empty_secondary'),
            onPressed: onSecondary,
            icon: Icon(secondaryIcon ?? Icons.search, size: 18),
            label: Text(secondaryLabel!),
          ),
        ],
      ],
    );
  }
}
