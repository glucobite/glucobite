// 🎨 T1-F (T1-13, O7 C + O7b B) — Nastavení → Vzhled.
//
// Nahrazuje dřívější dlaždici „Vzhled: Systém / Světlý / Tmavý":
//  * 🌗 O7b = B: volba „Světlý" (i „Systém", který na světlém telefonu vedl
//    na totéž rozbité světlé téma) je SKRYTÁ — viz `AppTheme.light()`
//    a `AppSettingsNotifier.effectiveThemeMode`. Poznámka do changelogu
//    je v `docs/tester1/zaznamy/T1-F.md` (DK11).
//  * 🎨 O7 = C: místo toho volba AKCENTNÍ barvy (5 předvoleb, výchozí
//    měděná = dnešní vzhled).
// ⛔ Barvy glykémie, alarmů a varování se akcentem NEMĚNÍ.
import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Lidský název předvolby (cs/en/sk).
String accentPresetLabel(AppLocalizations l10n, AccentPreset preset) =>
    switch (preset) {
      AccentPreset.copper => l10n.t1fAccentCopper,
      AccentPreset.lavender => l10n.t1fAccentLavender,
      AccentPreset.blue => l10n.t1fAccentBlue,
      AccentPreset.teal => l10n.t1fAccentTeal,
      AccentPreset.rose => l10n.t1fAccentRose,
    };

/// Dlaždice „Vzhled — barva zvýraznění: …" v Nastavení.
class AccentColorTile extends StatelessWidget {
  const AccentColorTile({super.key, required this.notifier});

  final AppSettingsNotifier notifier;

  static const tileKey = Key('t1f-accent-tile');

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: notifier,
      builder: (context, _) {
        final l10n = AppLocalizations.of(context)!;
        final current = notifier.accent;
        return ListTile(
          key: tileKey,
          leading: const Icon(Icons.palette_outlined),
          title: Text(l10n.settingsTheme),
          subtitle: Text(
            l10n.t1fAccentSubtitle(accentPresetLabel(l10n, current)),
          ),
          // 🌗 RUN8 B9: vzorek v odstínu aktuálního režimu.
          trailing: AccentSwatch(
            color: current.paletteFor(Theme.of(context).brightness).accent,
          ),
          onTap: () => showAccentPicker(context, notifier),
        );
      },
    );
  }
}

/// Kulatý vzorek barvy (dekorace — význam nese text vedle).
class AccentSwatch extends StatelessWidget {
  const AccentSwatch({super.key, required this.color, this.size = 24});

  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) {
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
          color: color,
          shape: BoxShape.circle,
          border: Border.all(color: context.gb.border2, width: 2),
        ),
      ),
    );
  }
}

/// Výběr akcentu ve spodním panelu. Změna se projeví hned (celá appka).
Future<void> showAccentPicker(
  BuildContext context,
  AppSettingsNotifier notifier,
) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (sheetContext) {
      final l10n = AppLocalizations.of(sheetContext)!;
      final current = notifier.accent;
      final jas = Theme.of(sheetContext).brightness;
      return SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
                child: Text(
                  l10n.t1fAccentSheetTitle,
                  style: Theme.of(sheetContext).textTheme.titleMedium,
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                child: Text(
                  l10n.t1fAccentSheetNote,
                  style: DT.font(
                    fontSize: 13,
                    color: sheetContext.gb.text2,
                  ),
                ),
              ),
              for (final preset in AccentPreset.values)
                ListTile(
                  key: Key('t1f-accent-${preset.id}'),
                  leading: AccentSwatch(color: preset.paletteFor(jas).accent),
                  title: Text(accentPresetLabel(l10n, preset)),
                  selected: preset == current,
                  trailing: preset == current
                      ? Icon(Icons.check, color: preset.paletteFor(jas).accent)
                      : null,
                  onTap: () {
                    Navigator.pop(sheetContext);
                    unawaited(notifier.setAccent(preset));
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
