import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/kontakt_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// ⭐ U14 / E6 A (B17): řádek „Kontakt" v Nastavení — e-mail ze serveru
/// (`GET /api/v1/app/kontakt`). ⛔ Žádná adresa natvrdo v appce.
/// Nenastaveno / starší server ⇒ „Kontakt není nastaven"; bez spojení ⇒
/// „Kontakt teď nejde načíst" (DK11 — říct proč, ⛔ nevymýšlet adresu).
class KontaktTile extends StatefulWidget {
  const KontaktTile({super.key, this.nacti});

  /// Pro testy; jinak [KontaktApiClient] nad sdíleným Dio.
  final Future<KontaktVysledek> Function()? nacti;

  @override
  State<KontaktTile> createState() => _KontaktTileState();
}

class _KontaktTileState extends State<KontaktTile> {
  KontaktVysledek? _vysledek;

  @override
  void initState() {
    super.initState();
    _nacti();
  }

  Future<void> _nacti() async {
    KontaktVysledek v;
    try {
      final vlastni = widget.nacti;
      if (vlastni != null) {
        v = await vlastni();
      } else if (GetIt.instance.isRegistered<ApiClient>()) {
        v = await KontaktApiClient(dio: GetIt.instance<ApiClient>().dio)
            .nacti();
      } else {
        v = const KontaktVysledek(KontaktStav.nedostupny);
      }
    } catch (_) {
      v = const KontaktVysledek(KontaktStav.nedostupny);
    }
    if (mounted) setState(() => _vysledek = v);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final v = _vysledek;
    final email = v?.stav == KontaktStav.nastaven ? v?.email : null;
    final String? podtitul = v == null
        ? null // načítá se
        : email ??
            (v.stav == KontaktStav.nedostupny
                ? l10n.u14KontaktNelzeNacist
                : l10n.u14KontaktNenastaven);
    return ListTile(
      key: const Key('u14_kontakt_tile'),
      leading: const Icon(Icons.email_outlined),
      title: Text(l10n.aboutContact),
      subtitle: podtitul == null ? null : Text(podtitul),
      onTap: email == null
          ? null
          : () => launchUrl(Uri(scheme: 'mailto', path: email)),
    );
  }
}
