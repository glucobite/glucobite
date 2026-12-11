// 🌗 RUN8 B9 (5. 11. 2026) — Nastavení → „Tmavý / světlý režim".
//
// 🗣️ Majitel 5. 11. 2026: *„9 -> zkus to udělat teď jako dlouhý run"*.
// Volby: Tmavý (výchozí) / Světlý / Podle systému telefonu.
// ⭐ Výchozí = tmavý (dnešní vzhled). Uloží se jen v telefonu
//    (`AppearanceStore`). ⛔ Barvy glykémie mění jen odstín, ne význam;
//    prahy, alarmy ani výpočet dávky se volbou neřídí.
import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/theme/appearance_store.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Lidský název volby (cs/en/sk).
String appearanceModeLabel(AppLocalizations l10n, AppearanceMode mode) =>
    switch (mode) {
      AppearanceMode.dark => l10n.b9RezimTmavy,
      AppearanceMode.light => l10n.b9RezimSvetly,
      AppearanceMode.system => l10n.b9RezimSystem,
    };

IconData _ikona(AppearanceMode mode) => switch (mode) {
      AppearanceMode.dark => Icons.dark_mode_outlined,
      AppearanceMode.light => Icons.light_mode_outlined,
      AppearanceMode.system => Icons.brightness_auto_outlined,
    };

/// Dlaždice „Tmavý / světlý režim: …" v Nastavení.
class AppearanceModeTile extends StatelessWidget {
  const AppearanceModeTile({super.key, required this.notifier});

  final AppSettingsNotifier notifier;

  static const tileKey = Key('b9-rezim-tile');

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: notifier,
      builder: (context, _) {
        final l10n = AppLocalizations.of(context)!;
        final current = notifier.appearance;
        return ListTile(
          key: tileKey,
          leading: Icon(_ikona(current)),
          title: Text(l10n.b9RezimTitle),
          subtitle: Text(appearanceModeLabel(l10n, current)),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => unawaited(showAppearancePicker(context, notifier)),
        );
      },
    );
  }
}

/// Výběr režimu ve spodním panelu. Změna se projeví hned (celá appka).
Future<void> showAppearancePicker(
  BuildContext context,
  AppSettingsNotifier notifier,
) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (sheetContext) {
      final l10n = AppLocalizations.of(sheetContext)!;
      final current = notifier.appearance;
      final gb = sheetContext.gb;
      return SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
                child: Text(
                  l10n.b9RezimTitle,
                  style: Theme.of(sheetContext).textTheme.titleMedium,
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                child: Text(
                  l10n.b9RezimPoznamka,
                  style: DT.font(fontSize: 13, color: gb.text2),
                ),
              ),
              for (final mode in AppearanceMode.values)
                ListTile(
                  key: Key('b9-rezim-${mode.id}'),
                  leading: Icon(_ikona(mode)),
                  title: Text(appearanceModeLabel(l10n, mode)),
                  selected: mode == current,
                  trailing: mode == current ? const Icon(Icons.check) : null,
                  onTap: () {
                    Navigator.pop(sheetContext);
                    unawaited(notifier.setAppearance(mode));
                  },
                ),
              const SizedBox(height: 16),
            ],
          ),
        ),
      );
    },
  );
}
