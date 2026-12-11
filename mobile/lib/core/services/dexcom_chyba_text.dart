// ⭐ 1.51.0 (snímek majitele 2. 12. 2026): Menu → Senzory → Dexcom → „Poslední
// chyba“ ukazovala syrový anglický text knihovny („The request connection took
// longer than 0:00:15 … RequestOptions.connectTimeout …“). ⇒ Člověk dostane
// českou větu, technický text zůstává jen v logu služby (diagnostika).
//
// ⛔ `DexcomShareService.lastError` se NEMĚNÍ (porovnávají ho jiná místa, např.
// `chybaZmenaUctu`) — tady se jen překládá pro zobrazení.
// ⛔ Nikdy nehází; neznámý text ⇒ obecná věta (ne syrový text).
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

enum DexcomChybaDruh { udaje, relace, server, casovac, sit, zmenaUctu, jina }

class DexcomChybaText {
  DexcomChybaText._();

  static final RegExp _http = RegExp(r'^HTTP (\d{3})$');

  /// ČISTÉ ROZHODNUTÍ: do jaké skupiny syrová chyba patří.
  static DexcomChybaDruh druh(String syrova) {
    final s = syrova.trim();
    if (s == DexcomShareService.chybaZmenaUctu) return DexcomChybaDruh.zmenaUctu;
    if (s == 'Bad credentials') return DexcomChybaDruh.udaje;
    if (s == 'Session expired') return DexcomChybaDruh.relace;
    if (_http.hasMatch(s)) return DexcomChybaDruh.server;
    final m = s.toLowerCase();
    if (m.contains('took longer than') || m.contains('timeout') || m.contains('timed out')) {
      return DexcomChybaDruh.casovac;
    }
    if (m.contains('socketexception') ||
        m.contains('failed host lookup') ||
        m.contains('network') ||
        m.contains('connection')) {
      return DexcomChybaDruh.sit;
    }
    return DexcomChybaDruh.jina;
  }

  /// Kód HTTP ze syrové chyby `HTTP 500` (jinak `null`).
  static String? kodHttp(String syrova) => _http.firstMatch(syrova.trim())?.group(1);

  /// Věta pro člověka v jazyce aplikace.
  static String text(AppLocalizations l10n, String syrova) {
    switch (druh(syrova)) {
      case DexcomChybaDruh.udaje:
        return l10n.dexcomChybaUdaje;
      case DexcomChybaDruh.relace:
        return l10n.dexcomChybaRelace;
      case DexcomChybaDruh.server:
        return l10n.dexcomChybaServer(kodHttp(syrova) ?? '?');
      case DexcomChybaDruh.casovac:
        return l10n.dexcomChybaCasovac;
      case DexcomChybaDruh.sit:
        return l10n.dexcomChybaSit;
      case DexcomChybaDruh.zmenaUctu:
        return l10n.dexcomChybaZmenaUctu;
      case DexcomChybaDruh.jina:
        return l10n.dexcomChybaJina;
    }
  }
}
