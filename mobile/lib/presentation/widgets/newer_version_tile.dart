import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// ⭐ Neblokující upozornění „je k dispozici novější verze" (návrh N2
/// z `docs/prirucka/40-VERZE-A-KOMPATIBILITA.md`).
///
/// ⛔ **Tvrdá omezení, která tenhle widget MUSÍ dodržet** (rozhodnutí majitele
/// 0.1 — *alarm nesmí zmlknout kvůli číslu verze*):
///  * ⛔ **nic neblokuje** — nezasahuje do routeru, do přihlášení, do
///    synchronizace, do alarmů ani do bolusové kalkulačky,
///  * ⛔ **není to dialog ani notifikace** — řádek v Nastavení, který
///    uživatel najde, když ho hledá (notifikační kanál je vyhrazený
///    alarmům: *když to zapípá, je to glykémie*). 🗣️ Od 24. 9. 2026 je
///    vedle něj i zavíratelný proužek při spuštění (`NewerVersionNotice`)
///    a tenhle řádek nabídne **Stáhnout**, když server poslal odkaz,
///  * ⭐ **fail-open** — dokud [AppVersionGate.newerAvailable] není naplněné
///    (offline, server mlčí, rozbité číslo verze, prázdné `latest_version`),
///    vykreslí se **prázdno** a appka se chová přesně jako předtím.
///
/// Je to samostatný soubor schválně: takhle jde vykreslit v testu bez DI,
/// bez cubitů a bez celé obrazovky Nastavení.
class NewerVersionTile extends StatelessWidget {
  const NewerVersionTile({super.key});

  static Future<void> _open(String url) async {
    final uri = Uri.tryParse(url);
    if (uri == null) return;
    try {
      await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {
      // Otevření selhalo — ⛔ nic dalšího, řádek zůstává.
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ValueListenableBuilder<String?>(
      valueListenable: AppVersionGate.instance.newerAvailable,
      builder: (context, latest, _) {
        if (latest == null || latest.isEmpty) return const SizedBox.shrink();
        return ValueListenableBuilder<AppUpdateOffer?>(
          valueListenable: AppVersionGate.instance.updateOffer,
          builder: (context, offer, _) {
            // ⭐ Tlačítko jen s odkazem ze serveru; bez něj řádek jako dřív.
            final url = offer?.updateUrl;
            return ListTile(
              key: const Key('settings_newer_version_tile'),
              leading: Icon(
                Icons.system_update_outlined,
                color: Theme.of(context).colorScheme.primary,
              ),
              title: Text(l10n.vsNovejsiVerzeSpravce), // B7 (vlna): správce serveru
              subtitle: Text(l10n.aboutNewerVersionDetail(latest)),
              trailing: url == null
                  ? null
                  : TextButton.icon(
                      key: const Key('settings_newer_version_download'),
                      onPressed: () => _open(url),
                      icon: const Icon(Icons.download),
                      label: Text(l10n.newerVersionNoticeDownload),
                    ),
            );
          },
        );
      },
    );
  }
}
