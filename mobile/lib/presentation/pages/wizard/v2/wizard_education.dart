import 'package:flutter/material.dart';

/// K4/W0 (severka) edukační komponenty wizardu v2 (DESIGN-wizard-overhaul §3).
///
/// Plain Material + `Theme` (konzistentní s auth/wizard obrazovkami, NE ds/
/// komponenty). Texty přijímají jako parametry (`String`) — lokalizaci řeší
/// volající krok přes `AppLocalizations`, aby tyhle stavební kameny neměly
/// žádné natvrdo zadané řetězce.

/// „Jak to funguje" — modrá info karta (1–2 věty, plain language).
class WizardHowItWorksCard extends StatelessWidget {
  const WizardHowItWorksCard({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      color: scheme.primaryContainer,
      elevation: 0,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(Icons.info_outline,
                size: 20, color: scheme.onPrimaryContainer,),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                text,
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                      color: scheme.onPrimaryContainer,
                    ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// „Dělej / nedělej" — karta s odrážkami (co ano ✓ / co ne ✗).
class WizardDoDontCard extends StatelessWidget {
  const WizardDoDontCard({
    super.key,
    this.doItems = const [],
    this.dontItems = const [],
  });

  final List<String> doItems;
  final List<String> dontItems;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      color: scheme.tertiaryContainer,
      elevation: 0,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            for (final item in doItems)
              _bullet(context, Icons.check_circle_outline, item,
                  scheme.onTertiaryContainer,),
            for (final item in dontItems)
              _bullet(context, Icons.cancel_outlined, item, scheme.error),
          ],
        ),
      ),
    );
  }

  Widget _bullet(
      BuildContext context, IconData icon, String text, Color color,) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 18, color: color),
          const SizedBox(width: 8),
          Expanded(
            child: Text(text, style: Theme.of(context).textTheme.bodySmall),
          ),
        ],
      ),
    );
  }
}

/// „Zjistit víc" — rozklikávací delší text (aby se obrazovka nezahltila, P4).
class WizardLearnMore extends StatelessWidget {
  const WizardLearnMore({super.key, required this.title, required this.body});

  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    return Theme(
      data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
      child: ExpansionTile(
        tilePadding: EdgeInsets.zero,
        childrenPadding: const EdgeInsets.only(bottom: 8),
        title: Text(title, style: Theme.of(context).textTheme.labelLarge),
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: Text(body, style: Theme.of(context).textTheme.bodySmall),
          ),
        ],
      ),
    );
  }
}

/// Jeden řádek oprávnění: co to je, jak na tom jsme, a co s tím udělat.
///
/// ⭐ 2026-09-01: vytaženo z `battery_step.dart`, kde to bylo privátní, aby
/// **všechny kroky s oprávněními vypadaly a chovaly se stejně** (krok baterie
/// + nový krok „Nerušit"). Kopie by se dřív nebo později rozešly a uživatel by
/// na dvou obrazovkách viděl dvě různé gramatiky téhož.
///
/// Tři stavy, ⛔ žádný čtvrtý:
///   * `granted == true`  → zeleně, akce se NEnabízí (není co dělat),
///   * `granted == false` → červeně + akce,
///   * `granted == null`  → **nevíme** (stav se nepodařilo zjistit) → nic se
///     netvrdí, ale akce se nabídne. ⛔ „Nevím" se nepřekládá na „povoleno".
class WizardPermissionRow extends StatelessWidget {
  const WizardPermissionRow({
    super.key,
    required this.icon,
    required this.label,
    required this.granted,
    required this.grantedText,
    required this.missingText,
    required this.unknownText,
    required this.actionLabel,
    required this.busy,
    required this.onPressed,
  });

  final IconData icon;
  final String label;

  /// `null` = stav neznámý (plugin nedostupný).
  final bool? granted;
  final String grantedText;
  final String missingText;
  final String unknownText;
  final String actionLabel;
  final bool busy;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final ok = granted == true;
    final subtitle = granted == null
        ? unknownText
        : (ok ? grantedText : missingText);
    return Card(
      elevation: 0,
      color: ok ? scheme.primaryContainer : scheme.surfaceContainerHighest,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(icon, color: ok ? scheme.primary : scheme.error),
              title: Text(label),
              subtitle: Text(subtitle),
              trailing: Icon(
                ok ? Icons.check_circle : Icons.error_outline,
                color: ok ? scheme.primary : scheme.error,
              ),
            ),
            if (!ok)
              SizedBox(
                width: double.infinity,
                child: FilledButton.icon(
                  onPressed: busy ? null : onPressed,
                  icon: busy
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.settings),
                  label: Text(actionLabel),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// Trvalá patička wizardu — zdravotní disclaimer (DESIGN §3, princip P5).
class WizardDisclaimerFooter extends StatelessWidget {
  const WizardDisclaimerFooter({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Text(
        text,
        textAlign: TextAlign.center,
        style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: Theme.of(context).colorScheme.onSurfaceVariant,
            ),
      ),
    );
  }
}
