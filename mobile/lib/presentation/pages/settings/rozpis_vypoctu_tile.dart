// 🧮 U6-7 (majitel 13. 10. 2026) — Nastavení → Inzulín a pera →
// „Výpočet dávky: zobrazit rozpis automaticky" (⭐ výchozí vypnuto).
//
// Vypnuto ⇒ karta „Doporučená dávka" ukáže velké číslo a všechna varování,
// rozpis výpočtu (Jídlo / Úpravy / rovnice) je sbalený pod tlačítkem
// „Zobrazit výpočet". Zapnuto ⇒ rozpis hned rozbalený (chování do U6).
// ⛔ Jen zobrazení — výpočet dávky ani varování volbu nečtou.
import 'package:flutter/material.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/l10n/app_localizations.dart';

class RozpisVypoctuTile extends StatelessWidget {
  const RozpisVypoctuTile({super.key, required this.notifier});

  final AppSettingsNotifier notifier;

  static const Key tileKey = Key('u6_rozpis_vypoctu_automaticky');

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ValueListenableBuilder<bool>(
      valueListenable: notifier.zobrazitRozpisVypoctu,
      builder: (context, zobrazit, _) => SwitchListTile(
        key: tileKey,
        secondary: const Icon(Icons.calculate_outlined),
        title: Text(l10n.u6BreakdownSettingTitle),
        subtitle: Text(l10n.u6BreakdownSettingSubtitle),
        value: zobrazit,
        onChanged: notifier.setZobrazitRozpisVypoctu,
      ),
    );
  }
}
