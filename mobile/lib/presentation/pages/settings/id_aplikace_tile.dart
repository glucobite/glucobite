import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:mobile/core/services/identita_aplikace.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// RUN9-APP-ID varianta D (majitel 9. 11. 2026): řádek v Nastavení › O aplikaci
/// s ID aplikace a otiskem podpisu. Klepnutí zkopíruje obojí (instalace
/// serveru otisk potřebuje do `assetlinks.json`).
///
/// ⛔ DK11: co appka nezjistí, ukáže jako „nevíme" — nic nehádá.
class IdAplikaceTile extends StatefulWidget {
  const IdAplikaceTile({super.key, this.nacitac = IdentitaAplikaceService.nacti});

  /// Zdroj údajů (v testech náhrada platformního kanálu).
  final Future<IdentitaAplikace> Function() nacitac;

  @override
  State<IdAplikaceTile> createState() => _IdAplikaceTileState();
}

class _IdAplikaceTileState extends State<IdAplikaceTile> {
  IdentitaAplikace? _identita;

  @override
  void initState() {
    super.initState();
    widget.nacitac().then((v) {
      if (mounted) setState(() => _identita = v);
    }).catchError((Object _) {
      if (mounted) setState(() => _identita = IdentitaAplikace.nezjisteno);
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final i = _identita;
    final nevime = l10n.run9IdAplikaceNevime;
    final id = i?.id ?? nevime;
    final otisk = i?.otiskSDvojteckami ?? nevime;
    final lzeKopirovat = i != null && (i.id != null || i.otiskSDvojteckami != null);
    return ListTile(
      key: const Key('settings_id_aplikace_tile'),
      leading: const Icon(Icons.fingerprint),
      title: Text(l10n.run9IdAplikaceNazev),
      subtitle: i == null
          // ⛔ ne nekonečný indikátor (pumpAndSettle v testech Nastavení)
          ? const Text('…', key: Key('settings_id_aplikace_nacitani'))
          : Text(
              '${l10n.run9IdAplikaceId(id)}\n'
              '${l10n.run9IdAplikaceOtisk(otisk)}\n'
              '${l10n.run9IdAplikaceNapoveda}',
              key: const Key('settings_id_aplikace_text'),
            ),
      isThreeLine: true,
      onTap: !lzeKopirovat
          ? null
          : () async {
              final messenger = ScaffoldMessenger.of(context);
              final zprava = l10n.run9IdAplikaceZkopirovano;
              await Clipboard.setData(
                ClipboardData(
                  text: '${l10n.run9IdAplikaceId(id)}\n'
                      '${l10n.run9IdAplikaceOtisk(otisk)}',
                ),
              );
              messenger.showSnackBar(SnackBar(content: Text(zprava)));
            },
    );
  }
}
