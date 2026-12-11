// Obrazovka „Zdroje dat – priorita" (2026-08).
//
// Do 8/2026 byla tahle sekce schovaná jako rozbalovací dlaždice v Health hubu.
// Rodin je osm a u každé je potřeba vysvětlit, PROČ je výchozí pořadí takové —
// do rozbalovací dlaždice se to nevejde, aniž by se hub stal nečitelným.
// Proto vlastní routa; hub na ni jen odkazuje.
//
// Obsah drží `DataSourcePrioritySection`, ať jde stejná sekce v případě
// potřeby vložit i jinam (např. do průvodce prvním nastavením).
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/data_source_priority_section.dart';

class WearableSourcePriorityPage extends StatelessWidget {
  const WearableSourcePriorityPage({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final bottomInset = MediaQuery.of(context).padding.bottom;

    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.healthHubSourcePriority, style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: ListView(
        padding: EdgeInsets.fromLTRB(18, 6, 18, 28 + bottomInset),
        children: const [
          DataSourcePrioritySection(),
        ],
      ),
    );
  }
}
