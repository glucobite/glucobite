import 'package:flutter/material.dart';

import 'package:mobile/l10n/app_localizations.dart';

/// F9-S druhá vlna (majitel 25. 10. 2026) — volitelné „Pohlaví" a
/// „Těhotenství" v profilu.
///
/// ⭐ Slouží JEN k darování dat pro výzkum (jádro balíčku nese pohlaví,
/// kategorie `cycle` těhotenství). ⛔ Na výpočet dávky, vstupy ani alarmy
/// nemá žádný vliv — hodnoty se jen uloží do profilu na serveru; kalkulačka
/// je nečte.
/// Starší server pole nezná (klíč v odpovědi profilu chybí) ⇒ widget se
/// ⛔ neukáže (DK11: nic se nenabízí, co server neuloží).

/// Hodnoty `sex` na serveru. `null` = neuvedeno.
const List<String> kProfilPohlavi = <String>[
  'female',
  'male',
  'other',
  'undisclosed',
];

/// Hodnoty `pregnancy_status` na serveru. `null` = neuvedeno.
const List<String> kProfilTehotenstvi = <String>[
  'pregnant',
  'not_pregnant',
  'undisclosed',
];

/// Těhotenství se nabízí, jen když pohlaví NENÍ „muž".
bool nabidnoutTehotenstvi(String? pohlavi) => pohlavi != 'male';

/// Hodnota, kterou poslat na server: u „muže" (pole skryté) `null`.
String? tehotenstviKOdeslani(String? pohlavi, String? tehotenstvi) =>
    nabidnoutTehotenstvi(pohlavi) ? tehotenstvi : null;

class PohlaviTehotenstviPole extends StatelessWidget {
  const PohlaviTehotenstviPole({
    super.key,
    required this.ukazPohlavi,
    required this.ukazTehotenstvi,
    required this.pohlavi,
    required this.tehotenstvi,
    required this.onPohlavi,
    required this.onTehotenstvi,
  });

  final bool ukazPohlavi;
  final bool ukazTehotenstvi;
  final String? pohlavi;
  final String? tehotenstvi;
  final ValueChanged<String?> onPohlavi;
  final ValueChanged<String?> onTehotenstvi;

  static String textPohlavi(AppLocalizations l10n, String? v) {
    switch (v) {
      case 'female':
        return l10n.f9ProfilPohlaviZena;
      case 'male':
        return l10n.f9ProfilPohlaviMuz;
      case 'other':
        return l10n.f9ProfilPohlaviJine;
      case 'undisclosed':
        return l10n.f9ProfilNechciUvest;
    }
    return l10n.f9ProfilNeuvedeno;
  }

  static String textTehotenstvi(AppLocalizations l10n, String? v) {
    switch (v) {
      case 'pregnant':
        return l10n.f9ProfilTehotenstviAno;
      case 'not_pregnant':
        return l10n.f9ProfilTehotenstviNe;
      case 'undisclosed':
        return l10n.f9ProfilNechciUvest;
    }
    return l10n.f9ProfilNeuvedeno;
  }

  @override
  Widget build(BuildContext context) {
    if (!ukazPohlavi && !ukazTehotenstvi) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    // Neznámá hodnota ze serveru (novější verze) ⇒ ukázat jako neuvedeno,
    // ⛔ pád dropdownu.
    final p = kProfilPohlavi.contains(pohlavi) ? pohlavi : null;
    final t = kProfilTehotenstvi.contains(tehotenstvi) ? tehotenstvi : null;
    return Column(
      key: const Key('profil_pohlavi_tehotenstvi'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 12),
        if (ukazPohlavi)
          DropdownButtonFormField<String?>(
            key: const Key('profil_pohlavi'),
            initialValue: p,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: l10n.f9ProfilPohlavi,
              border: const OutlineInputBorder(),
            ),
            items: [
              DropdownMenuItem<String?>(
                child: Text(textPohlavi(l10n, null)),
              ),
              for (final v in kProfilPohlavi)
                DropdownMenuItem<String?>(
                  value: v,
                  child: Text(textPohlavi(l10n, v)),
                ),
            ],
            onChanged: onPohlavi,
          ),
        if (ukazTehotenstvi && nabidnoutTehotenstvi(p)) ...[
          const SizedBox(height: 12),
          DropdownButtonFormField<String?>(
            key: const Key('profil_tehotenstvi'),
            initialValue: t,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: l10n.f9ProfilTehotenstvi,
              border: const OutlineInputBorder(),
            ),
            items: [
              DropdownMenuItem<String?>(
                child: Text(textTehotenstvi(l10n, null)),
              ),
              for (final v in kProfilTehotenstvi)
                DropdownMenuItem<String?>(
                  value: v,
                  child: Text(textTehotenstvi(l10n, v)),
                ),
            ],
            onChanged: onTehotenstvi,
          ),
        ],
        const SizedBox(height: 4),
        Text(
          l10n.f9ProfilVysvetleni,
          key: const Key('profil_pohlavi_vysvetleni'),
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ],
    );
  }
}
