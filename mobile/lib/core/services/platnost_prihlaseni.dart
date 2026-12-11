/// ════════════════════════════════════════════════════════════════════════
/// 🔴 U9 (incident 16. 10. 2026): DO KDY PLATÍ PŘIHLÁŠENÍ K SERVERU
///
/// ## Co se stalo
///
/// Refresh token z telefonu vznikl 16. 9. a server ho držel PEVNĚ 30 dní
/// (obnova ho neprodlužovala). 16. 10. server obnovu odmítl ⇒ telefon se
/// odhlásil ⇒ na pozadí se nestahovala data a ⛔ nevyhodnocovaly alarmy.
///
/// Backend 1.40.0 platnost při každé obnově posouvá (klouzavě, strop 365 dní
/// od přihlášení) a v odpovědi posílá `refresh_expires_at`. Tenhle soubor si
/// to datum pamatuje, aby Přehled uměl **14 dní předem** říct „přihlášení
/// vyprší za X dní" — ⛔ místo tichého pádu alarmové cesty.
///
/// ## ⛔ Co se NEDĚLÁ
///
/// * ⛔ hodnota tokenu se sem nikdy nedostane (jen datum);
/// * ⛔ chybějící datum (starší server) se nedomýšlí ⇒ žádné varování;
/// * ⛔ nic z toho nesahá na alarmy — je to jen informace pro člověka.
library;

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';

/// 🔴 U9: cesta „přihlásit se znovu" — sem vede žlutý pruh „Přihlášení
/// k serveru vyprší za X dní", červený pruh „Aplikace není přihlášená
/// k serveru…" i notifikace „odhlášeno od serveru" z pozadí. Do 16. 10.
/// vedl červený pruh na stránku SENZORU (Dexcom byl přihlášený) a člověk
/// musel přes Nastavení → odhlásit → přihlásit.
const String kZnovuPrihlaseniRoute = '/relogin';

class PlatnostPrihlaseni {
  const PlatnostPrihlaseni._();

  /// Pod kolik zbývajících dní se na Přehledu ukáže žlutý pruh.
  static const Duration varovatPred = Duration(days: 14);

  /// Tikne při každé změně uloženého data (Přehled se překreslí hned po
  /// přihlášení, bez restartu appky). Jen v isolátu, který zapisoval.
  static final ValueNotifier<int> zmena = ValueNotifier<int>(0);

  /// `refresh_expires_at` z těla odpovědi (`null` = pole chybí / nejde
  /// přečíst — starý server). Čistá funkce.
  static DateTime? zOdpovedi(Object? data) {
    if (data is! Map) return null;
    final raw = data['refresh_expires_at'];
    if (raw is! String || raw.isEmpty) return null;
    return DateTime.tryParse(raw)?.toUtc();
  }

  /// Ulož datum z odpovědi `/auth/login` nebo `/auth/refresh`.
  ///
  /// * datum v odpovědi ⇒ uložit;
  /// * bez data a [novePrihlaseni] ⇒ smazat (nová session, starý server —
  ///   ⛔ nesmí zůstat datum PŘEDCHOZÍHO přihlášení);
  /// * bez data u obnovy ⇒ nechat, co je.
  ///
  /// ⚠️ Best-effort: ⛔ nikdy nehází (běží na cestě přihlášení/obnovy).
  static Future<void> ulozZOdpovedi(
    Object? data, {
    required bool novePrihlaseni,
    SharedPreferences? prefs,
  }) async {
    try {
      final vyprsi = zOdpovedi(data);
      final p = prefs ?? await SharedPreferences.getInstance();
      if (vyprsi != null) {
        await p.setString(
          PrefKeys.serverPrihlaseniVyprsiAt,
          vyprsi.toIso8601String(),
        );
      } else if (novePrihlaseni) {
        await p.remove(PrefKeys.serverPrihlaseniVyprsiAt);
      } else {
        return;
      }
      zmena.value++;
    } catch (e) {
      debugPrint('[Platnost] datum platnosti se nepodařilo uložit: $e');
    }
  }

  /// Uložené datum (`null` = neznámé).
  static DateTime? vyprsi(SharedPreferences prefs) {
    final raw = prefs.getString(PrefKeys.serverPrihlaseniVyprsiAt);
    return raw == null ? null : DateTime.tryParse(raw)?.toUtc();
  }

  /// Kolik CELÝCH dní zbývá (zaokrouhleno nahoru; prošlé = 0).
  /// `null` = datum neznámé ⇒ ⛔ nic neukazovat.
  static int? dnyDoVyprseni(DateTime? vyprsi, DateTime ted) {
    if (vyprsi == null) return null;
    final zbyva = vyprsi.toUtc().difference(ted.toUtc());
    if (zbyva <= Duration.zero) return 0;
    return (zbyva.inMinutes / Duration.minutesPerDay).ceil();
  }

  /// Ukázat žlutý pruh? Jen když datum ZNÁME a zbývá < 14 dní.
  static bool ukazatVarovani(DateTime? vyprsi, DateTime ted) {
    if (vyprsi == null) return false;
    return vyprsi.toUtc().difference(ted.toUtc()) < varovatPred;
  }
}
