import 'package:flutter/material.dart';

import 'package:mobile/core/utils/dosah_odkazu_reportu.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// 🩺 RUN9b N (10. 11. 2026): upozornění v listu „Report vygenerován“, když
/// je odkaz na report nejspíš dosažitelný jen z vaší sítě (Tailscale,
/// domácí síť) — lékař mimo ni ho neotevře.
///
/// ⭐ DK11: řekne proč a co dělat — PDF přes **tisk prohlížeče** (stejná
/// stránka, stejná čísla i grafy). ⛔ Vlastní PDF appka ani server nedělá
/// (`/report/<token>/pdf` je jen návod na tisk, `report_html.py`
/// `get_pdf_report`) ⇒ tady se ⛔ nenabízí.
/// ⛔ Nic neblokuje: odkaz jde sdílet dál (lékař může být ve stejné síti).
class UpozorneniDosahuReportu extends StatelessWidget {
  const UpozorneniDosahuReportu({super.key, required this.reportUrl});

  final String reportUrl;

  @override
  Widget build(BuildContext context) {
    final dosah = odhadDosahuOdkazuReportu(reportUrl);
    if (dosah == DosahOdkazuReportu.verejny) return const SizedBox.shrink();
    final l = AppLocalizations.of(context)!;
    final duvod = switch (dosah) {
      DosahOdkazuReportu.tailnetIp => l.reportDosahDuvodTailnet,
      DosahOdkazuReportu.tsNet => l.reportDosahDuvodTsNet,
      DosahOdkazuReportu.domaciSit => l.reportDosahDuvodDomaciSit,
      DosahOdkazuReportu.bezAdresy => l.reportDosahDuvodBezAdresy,
      DosahOdkazuReportu.verejny => '',
    };
    final barvy = Theme.of(context).colorScheme;
    return Container(
      key: const Key('export_report_dosah_upozorneni'),
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: barvy.secondaryContainer,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.info_outline, color: barvy.onSecondaryContainer),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  l.reportDosahNadpis,
                  style: TextStyle(
                    fontWeight: FontWeight.w600,
                    color: barvy.onSecondaryContainer,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(duvod, style: TextStyle(color: barvy.onSecondaryContainer)),
          const SizedBox(height: 6),
          Text(
            l.reportDosahPdfKroky,
            style: TextStyle(color: barvy.onSecondaryContainer, fontSize: 13),
          ),
        ],
      ),
    );
  }
}
