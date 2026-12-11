import 'package:flutter/material.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_duvody.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// F9 — přepínače kategorií darování (z `categories_catalog` serveru).
///
/// ⭐ Výchozí stav přepínačů řeší [DonationStatus.vychoziVyber] (volitelné
/// kategorie VYPNUTÉ). Tady se jen kreslí: ikona rizika, „zatím žádná data"
/// šedě a pevný blok „Nikdy neodchází".
class KategoriePrepinace extends StatelessWidget {
  const KategoriePrepinace({
    super.key,
    required this.katalog,
    required this.vyber,
    required this.onZmena,
    this.povoleno = true,
  });

  final List<DonationCategory> katalog;
  final Map<String, bool> vyber;
  final void Function(String klic, bool zapnuto) onZmena;
  final bool povoleno;

  static IconData ikonaRizika(DonationRisk r) {
    switch (r) {
      case DonationRisk.nizke:
        return Icons.circle;
      case DonationRisk.stredni:
        return Icons.change_history;
      case DonationRisk.vysoke:
        return Icons.warning_amber_rounded;
      case DonationRisk.nezname:
        return Icons.help_outline;
    }
  }

  static Color barvaRizika(DonationRisk r, ColorScheme s) {
    switch (r) {
      case DonationRisk.nizke:
        return SemanticColors.darRizikoNizke;
      case DonationRisk.stredni:
        return SemanticColors.darRizikoStredni;
      case DonationRisk.vysoke:
        return s.error;
      case DonationRisk.nezname:
        return s.outline;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final scheme = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (katalog.any((c) => c.povinna))
          Padding(
            key: const Key('f9_jadro_vysvetleni'),
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.lock_outline, color: scheme.outline),
                const SizedBox(width: 8),
                Expanded(child: Text(l10n.f9KategorieJadroVysvetleni)),
              ],
            ),
          ),
        for (final c in katalog)
          SwitchListTile(
            key: Key('f9_kategorie_${c.key}'),
            // 🔒 Jádro: vždy zapnuto a zamčeno (majitel 23. 10. 2026).
            value: c.povinna || (vyber[c.key] ?? false),
            onChanged: povoleno && !c.povinna
                ? (v) => onZmena(c.key, v)
                : null,
            secondary: Icon(
              ikonaRizika(c.risk),
              color: barvaRizika(c.risk, scheme),
              semanticLabel: textRizika(l10n, c.risk),
            ),
            title: Text(nazevKategorie(l10n, c.key)),
            subtitle: Text(
              [
                if (c.povinna) l10n.f9KategoriePovinna,
                textRizika(l10n, c.risk),
                if (c.hasData == false) l10n.f9KategorieZadnaData,
              ].join(' · '),
              style: c.hasData == false
                  ? TextStyle(color: scheme.outline)
                  : null,
            ),
          ),
        const SizedBox(height: 8),
        Card(
          key: const Key('f9_nikdy_neodchazi'),
          color: scheme.surfaceContainerHighest,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.block, color: scheme.error),
                const SizedBox(width: 8),
                Expanded(child: Text(l10n.f9NikdyNeodchazi)),
              ],
            ),
          ),
        ),
        // ⭐ Názvy jídel jdou VŽDY (majitel 23. 10. 2026, varianta C) —
        // ať to člověk ví předem, ⛔ poznámky nikdy.
        const NazvyJidelInfo(key: Key('f9_nazvy_jidel')),
      ],
    );
  }
}

/// Věta „balíček obsahuje i názvy jídel, poznámky nikdy" (krok účel,
/// kategorie i náhled průvodce).
class NazvyJidelInfo extends StatelessWidget {
  const NazvyJidelInfo({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.restaurant_menu, color: scheme.primary),
          const SizedBox(width: 8),
          Expanded(child: Text(l10n.f9NazvyJidel)),
        ],
      ),
    );
  }
}
