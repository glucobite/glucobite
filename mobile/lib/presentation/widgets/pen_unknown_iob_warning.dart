import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/services/pen_unknown_dose_store.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart';
import 'package:mobile/presentation/widgets/obnova_prehledu.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// 🩺 Balík P (incident 29. 9. 2026, DK11): varování u návrhu dávky / IOB,
/// když je v posledních [kIobWarningWindow] otevřená „dávka neznámé velikosti"
/// z pera: „IOB může být vyšší".
///
/// ⛔ Jen ZOBRAZENÍ — matematika dávky ani IOB se nemění (bolus matematika jen
/// se souhlasem majitele). Tlačítko „Doplnit" otevře ruční zápis s časem
/// z pera; po uložení dávka normálně vstoupí do IOB a varování zmizí.
/// Bez otevřeného záznamu se nevykreslí nic (výchozí stav = dnešní chování).
class PenUnknownIobWarning extends StatefulWidget {
  const PenUnknownIobWarning({super.key, this.store, this.now});

  /// Pro testy; null = výchozí úložiště / hodiny.
  final PenUnknownDoseStore? store;
  final DateTime Function()? now;

  @override
  State<PenUnknownIobWarning> createState() => _PenUnknownIobWarningState();
}

class _PenUnknownIobWarningState extends State<PenUnknownIobWarning>
    with ObnovaPrehleduMixin<PenUnknownIobWarning> {
  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst (dávka doplněná jinde).
  /// ⛔ Jen zobrazení — IOB ani výpočet dávky se nemění.
  @override
  void naObnovuPrehledu() => unawaited(_reload());

  late final PenUnknownDoseStore _store =
      widget.store ?? PenUnknownDoseStore();
  List<PenUnknownDose> _open = const <PenUnknownDose>[];

  @override
  void initState() {
    super.initState();
    unawaited(_reload());
  }

  Future<void> _reload() async {
    final list = await _store.openWithin(
      kIobWarningWindow,
      now: widget.now?.call(),
    );
    if (mounted) setState(() => _open = list);
  }

  Future<void> _fill() async {
    if (_open.isEmpty) return;
    final d = _open.first; // nejnovější
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => InsulinEntryPage(
          initialTime: d.timestamp,
          unknownDoseId: d.id,
          unknownDoseStore: _store,
        ),
      ),
    );
    await _reload();
  }

  @override
  Widget build(BuildContext context) {
    if (_open.isEmpty) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    // 🌗 RUN8 B9: jantarová na bílé není vidět ⇒ ve světlém režimu
    // tmavší „varování" z tématu (tmavý = dnešní #FBBF24).
    final amber = context.gb.isDark ? SemanticColors.iobVarovaniJantar : context.gb.warn;
    return Container(
      key: const ValueKey<String>('pen_unknown_iob_warning'),
      margin: const EdgeInsets.only(top: 8),
      padding: const EdgeInsets.fromLTRB(12, 8, 4, 8),
      decoration: BoxDecoration(
        color: SemanticColors.iobVarovaniJantarPodklad,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: amber),
      ),
      child: Row(
        children: [
          Icon(Icons.warning_amber_rounded, color: amber),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              l10n.penReadIobUnknownWarning(kIobWarningWindow.inHours),
            ),
          ),
          TextButton(
            key: const ValueKey<String>('pen_unknown_iob_fill'),
            onPressed: _fill,
            child: Text(l10n.penReadUnknownFill),
          ),
        ],
      ),
    );
  }
}
