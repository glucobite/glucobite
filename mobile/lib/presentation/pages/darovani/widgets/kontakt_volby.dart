import 'package:flutter/material.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// F9-S doplněk (majitel 25. 10. 2026) — VOLITELNÉ „neanonymní" darování:
/// (a) připojit e-mail pro kontakt, (b) označit jednu domácnost.
///
/// ⭐ Obě volby výchozí VYPNUTO, zapnout je smí jen člověk. Volba, kterou
/// starší server nezná (`null` v settings), se ⛔ neukáže.
/// [emailOk] říká rodiči, jestli jde uložit (zapnutý kontakt ⇒ platný e-mail).
class KontaktVolby extends StatelessWidget {
  const KontaktVolby({
    super.key,
    required this.ukazKontakt,
    required this.ukazDomacnost,
    required this.kontakt,
    required this.email,
    required this.domacnost,
    required this.onKontakt,
    required this.onEmail,
    required this.onDomacnost,
    this.povoleno = true,
  });

  final bool ukazKontakt;
  final bool ukazDomacnost;
  final bool kontakt;
  final String email;
  final bool domacnost;
  final ValueChanged<bool> onKontakt;
  final ValueChanged<String> onEmail;
  final ValueChanged<bool> onDomacnost;
  final bool povoleno;

  /// Lze uložit? Kontakt zapnutý jen s platným e-mailem.
  static bool emailOk({required bool kontakt, required String email}) =>
      !kontakt || jePlatnyEmail(email);

  @override
  Widget build(BuildContext context) {
    if (!ukazKontakt && !ukazDomacnost) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final spatny = kontakt && email.trim().isNotEmpty && !jePlatnyEmail(email);
    final prazdny = kontakt && email.trim().isEmpty;
    return Column(
      key: const Key('f9_kontakt_volby'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 16),
        Text(l10n.f9VolitelneNadpis, style: theme.textTheme.titleMedium),
        if (ukazKontakt) ...[
          SwitchListTile(
            key: const Key('f9_kontakt_prepinac'),
            contentPadding: EdgeInsets.zero,
            value: kontakt,
            onChanged: povoleno ? onKontakt : null,
            title: Text(l10n.f9KontaktVolba),
            subtitle: Text(
              l10n.f9KontaktVarovani,
              key: const Key('f9_kontakt_varovani'),
              style: TextStyle(color: theme.colorScheme.error),
            ),
          ),
          if (kontakt)
            TextFormField(
              key: const Key('f9_kontakt_email'),
              initialValue: email,
              enabled: povoleno,
              keyboardType: TextInputType.emailAddress,
              autocorrect: false,
              enableSuggestions: false,
              onChanged: onEmail,
              decoration: InputDecoration(
                labelText: l10n.f9KontaktEmail,
                border: const OutlineInputBorder(),
                errorText: spatny || prazdny ? l10n.f9KontaktEmailChyba : null,
              ),
            ),
        ],
        if (ukazDomacnost)
          SwitchListTile(
            key: const Key('f9_domacnost_prepinac'),
            contentPadding: EdgeInsets.zero,
            value: domacnost,
            onChanged: povoleno ? onDomacnost : null,
            title: Text(l10n.f9DomacnostVolba),
            subtitle: Text(l10n.f9DomacnostPopis),
          ),
      ],
    );
  }
}
