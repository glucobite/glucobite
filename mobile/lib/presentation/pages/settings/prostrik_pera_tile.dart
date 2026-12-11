// 💉 B7 (M1, 30. 9. 2026) — Nastavení → Inzulín a pera → „Zobrazovat
// prostřik pera" (⭐ výchozí vypnuto).
//
// Vypnuto ⇒ Deník a „Poslední záznamy" na Přehledu ukazují místo prostřiků
// jeden šedý řádek „N prostřiků skryto · zobrazit". Zapnuto = chování do
// 1.20.0. ⛔ Jen zobrazení — prostřik se dál počítá do zásob a nepočítá do
// IOB (volbu nečte nic v cestě dávky ani alarmů).
import 'package:flutter/material.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/l10n/app_localizations.dart';

class ZobrazitProstrikPeraTile extends StatelessWidget {
  const ZobrazitProstrikPeraTile({super.key, required this.notifier});

  final AppSettingsNotifier notifier;

  static const Key tileKey = Key('b7_zobrazit_prostrik_pera');

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ValueListenableBuilder<bool>(
      valueListenable: notifier.zobrazitProstrikPera,
      builder: (context, zobrazit, _) => SwitchListTile(
        key: tileKey,
        secondary: const Icon(Icons.water_drop_outlined),
        title: Text(l10n.b7ShowPrimeTitle),
        subtitle: Text(l10n.b7ShowPrimeSubtitle),
        value: zobrazit,
        onChanged: notifier.setZobrazitProstrikPera,
      ),
    );
  }
}
