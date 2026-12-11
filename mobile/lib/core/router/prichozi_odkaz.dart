/// ════════════════════════════════════════════════════════════════════════
/// 🔗 VV-R1 B (29. 10. 2026) — příchozí odkaz pozvánky
/// `glucobite://register?invite_code=…[&server=…]`.
///
/// Majitel 28. 10. 2026: *„ohledne registrace a domacnosti -> prosim B ->
/// jednoznacne“*. Návrh: `docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md`.
///
/// PROČ vlastní obsluha (⛔ nová závislost): Flutter (3.44) předá routeru
/// CELÝ odkaz (`data.toString()`). 🪤 go_router 13 u odkazu s prázdnou
/// cestou (`glucobite://register?…` má cestu prázdnou, „register" je host)
///   • při studeném startu host zahodí (`/?invite_code=…` ⇒ žádná trasa),
///   • za běhu volá `Uri.origin` ⇒ u schématu `glucobite` výjimka.
/// Proto:
///   • za běhu [PrichoziOdkazObserver] (zaregistrovaný PŘED routerem ⇒
///     dostane odkaz první) přeloží odkaz na `/register?…`;
///   • při studeném startu [vyzvednoutPocatecniCestu] (top-level redirect).
///
/// ⛔ Server se tu NIKDY nemění — `server=` jen putuje do registrace, kde ho
/// člověk může (po potvrzení a kontrolách) přijmout. ⛔ Kód se nikam neloguje.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/widgets.dart';

/// Nejdelší parametr, který z odkazu převezmeme (kód má 19 znaků, adresa
/// serveru víc). Delší ⇒ zahodit (⛔ cpát cizí text do formuláře).
const int kOdkazMaxDelkaParametru = 256;

/// Přeloží odkaz pozvánky na cestu v appce, nebo `null` (jiný odkaz).
///
/// Bere `glucobite://register?…` (host bez ohledu na velikost písmen).
/// Převezme jen `invite_code` a `server`; ostatní parametry zahodí.
String? cestaZOdkazuPozvanky(Uri uri) {
  if (uri.scheme.toLowerCase() != 'glucobite') return null;
  if (uri.host.toLowerCase() != 'register') return null;
  final Map<String, String> q;
  try {
    q = uri.queryParameters;
  } catch (_) {
    return '/register';
  }
  String? vezmi(String klic) {
    final v = q[klic]?.trim();
    if (v == null || v.isEmpty || v.length > kOdkazMaxDelkaParametru) {
      return null;
    }
    return v;
  }

  final kod = vezmi('invite_code');
  final server = vezmi('server');
  final parametry = <String, String>{
    if (kod != null) 'invite_code': kod,
    if (server != null) 'server': server,
  };
  return Uri(
    path: '/register',
    queryParameters: parametry.isEmpty ? null : parametry,
  ).toString();
}

/// Odkaz, se kterým byla appka spuštěna (studený start), přeložený na cestu.
/// Vrátí ho JEN JEDNOU (pak `null`), aby další navigace nevracely člověka
/// pořád na registraci.
String? vyzvednoutPocatecniCestu() {
  if (_pocatecniVyzvednuto) return null;
  _pocatecniVyzvednuto = true;
  try {
    final nazev = WidgetsBinding.instance.platformDispatcher.defaultRouteName;
    final uri = Uri.tryParse(nazev);
    return uri == null ? null : cestaZOdkazuPozvanky(uri);
  } catch (_) {
    return null;
  }
}

bool _pocatecniVyzvednuto = false;

/// Jen pro testy: znovu povolit [vyzvednoutPocatecniCestu].
@visibleForTesting
void resetPocatecniOdkazProTesty() => _pocatecniVyzvednuto = false;

/// Za běhu appky: odkaz pozvánky ⇒ [otevri] s cestou registrace. Jiné
/// odkazy nechá routeru (vrací `false`).
class PrichoziOdkazObserver with WidgetsBindingObserver {
  PrichoziOdkazObserver(this.otevri);

  /// V produkci `AppRouter.router.go`.
  final void Function(String cesta) otevri;

  @override
  Future<bool> didPushRouteInformation(RouteInformation routeInformation) {
    final cesta = cestaZOdkazuPozvanky(routeInformation.uri);
    if (cesta == null) return Future<bool>.value(false);
    otevri(cesta);
    return Future<bool>.value(true);
  }
}
