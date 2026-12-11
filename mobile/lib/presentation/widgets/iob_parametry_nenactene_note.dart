import 'package:flutter/material.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/utils/iob_calculator.dart';

/// ⭐ B7 (medicínský audit 2026-10, B7.5 „fallback"): parametry aktivního
/// inzulinu účtu NIKDY nebyly načtené ze serveru (ani z cache) ⇒ aktivní
/// inzulin se počítá dnešní (dřívější) tabulkou a appka to VIDITELNĚ řekne
/// (DK11 — nic potichu). Malá poznámka, ⛔ ne alarm.
///
/// Poslouchá [IobCalculator.zmenaParametru] ⇒ zmizí, jakmile se parametry
/// načtou. Když jsou načtené, nevykreslí nic.
/// Záložní český text poznámky, když v kontextu nejsou lokalizace.
const String kIobParametryNenacteneCs =
    'Parametry aktivního inzulinu nejsou načtené ze serveru — počítá se '
    's dřívějšími hodnotami.';

class IobParametryNenacteneNote extends StatelessWidget {
  const IobParametryNenacteneNote({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<int>(
      valueListenable: IobCalculator.zmenaParametru,
      builder: (context, _, __) {
        if (IobCalculator.parametryNactene) return const SizedBox.shrink();
        // Karta dávky se vykresluje i bez lokalizací (texty karty jsou
        // natvrdo česky, testy ji montují bez delegátů) ⇒ ⛔ `!` by shodil
        // celou kartu. Bez lokalizací český text (stejný jako app_cs.arb).
        final text = AppLocalizations.of(context)?.iobParametryNenactene ??
            kIobParametryNenacteneCs;
        return Padding(
          key: const ValueKey<String>('b7_iob_parametry_nenactene_note'),
          padding: const EdgeInsets.only(top: 6),
          child: Row(
            children: [
              Icon(Icons.cloud_off_outlined, size: 14, color: context.gb.warn),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  text,
                  style: DT.font(fontSize: 12, color: context.gb.warn),
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}
