import 'package:flutter/material.dart';

import 'package:mobile/core/services/timezone_sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

// ════════════════════════════════════════════════════════════════════════
// RUN4-TZ (31. 10. 2026) — dialog „Změnilo se časové pásmo"
//
// 🗣️ Majitel 30. 10. 2026: *„… at na to apka upozorni -> ono hlavne je velka
// pravdepodobnost ze telo diky casovemu posunu bude reagovat uplne jinak a
// nebude "spravne" zadne ICR... ale to musi korigovat sam clovek"*.
//
// Dialog jen INFORMUJE: odkud → kam, posun hodin, že den / noc / úseky dne
// se počítají podle místního času a že ICR / ISF po přeletu nemusí sedět —
// upravit je musí člověk sám. Jediné tlačítko „Rozumím".
// ⛔ Žádný poměr se nemění, ⛔ žádné nastavení dávky, ⛔ alarmy beze změny.
// ════════════════════════════════════════════════════════════════════════

/// Obsah dialogu (veřejný kvůli testu `run4_tz_upozorneni_2026_10_31_test`).
class ZmenaPasmaDialog extends StatelessWidget {
  const ZmenaPasmaDialog({super.key, required this.zmena});

  final ZmenaPasma zmena;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final posun = zmena.posunMinut;
    return AlertDialog(
      key: const Key('tzZmenaDialog'),
      icon: const Icon(Icons.schedule),
      title: Text(l10n.tzZmenaTitulek),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.tzZmenaPasma(zmena.z, zmena.na)),
            if (posun != null) ...[
              const SizedBox(height: 4),
              Text(l10n.tzZmenaPosun(formatujPosunPasma(posun))),
            ],
            const SizedBox(height: 12),
            Text(l10n.tzZmenaDenniUseky),
            const SizedBox(height: 12),
            Text(
              l10n.tzZmenaPomery,
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
            // ⭐ RUN5-NAL TZ-N6: Dart drží staré pásmo procesu ⇒ časy
            // v appce se srovnají až po novém spuštění. Řekni to (DK11).
            if (hodinyAplikaceVeStaremPasmu()) ...[
              const SizedBox(height: 12),
              Text(
                l10n.run5TzRestartHint,
                key: const Key('tzZmenaRestart'),
              ),
            ],
          ],
        ),
      ),
      actions: [
        FilledButton(
          key: const Key('tzZmenaRozumim'),
          onPressed: () => Navigator.of(context).pop(true),
          child: Text(l10n.tzZmenaRozumim),
        ),
      ],
    );
  }
}

/// Ukáže dialog a po „Rozumím" upozornění potvrdí. Zavření mimo dialog
/// (Zpět) ⛔ nepotvrzuje — upozornění se ukáže znovu při dalším návratu.
Future<void> ukazUpozorneniNaZmenuPasma(
  BuildContext context,
  ZmenaPasma zmena, {
  required Future<void> Function() potvrd,
}) async {
  final potvrzeno = await showDialog<bool>(
    context: context,
    builder: (_) => ZmenaPasmaDialog(zmena: zmena),
  );
  if (potvrzeno == true) await potvrd();
}
