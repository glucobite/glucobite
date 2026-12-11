// ════════════════════════════════════════════════════════════════════════
// ⭐ U15 / B6 B (majitel 19. 10. 2026): „Beru na vědomí" u glykémií, které
// server TRVALE odmítl (mimo rozsah, vadný čas).
//
// Dřív ⚠ v AppBaru svítil navždy. Teď člověk může odmítnutí vzít na vědomí:
// ⚠ pro TYHLE hodnoty zmizí, ⛔ záznamy v telefonu zůstávají (nic se nemaže
// ani nemění). Nové odmítnutí (jiná hodnota, nebo táž znovu po úpravě) má
// nový klíč ⇒ ⚠ se ukáže znovu.
//
// 💾 Jen LOKÁLNĚ (SharedPreferences [PrefKeys.odmitnuteGlykemiePotvrzeno]),
// ⛔ žádná změna schématu Drift. Přepnutí účtu klíč maže
// (`AccountSwitchCleanup.prefsOsobni`).
// ════════════════════════════════════════════════════════════════════════
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';

abstract final class OdmitnuteGlykemiePotvrzeni {
  /// Vzaté na vědomí (klíče `GlucoseReadingDao.klicOdmitnuti`). ⛔ Nehází.
  static Set<String> nacti(SharedPreferences prefs) {
    try {
      return (prefs.getStringList(PrefKeys.odmitnuteGlykemiePotvrzeno) ??
              const <String>[])
          .toSet();
    } catch (_) {
      return <String>{};
    }
  }

  /// „Beru na vědomí" = právě odmítnuté [aktualni]. Ukládá jen je (staré
  /// klíče, které už odmítnuté nejsou, se tím samy uklidí).
  static Future<Set<String>> potvrd(
    SharedPreferences prefs,
    Iterable<String> aktualni,
  ) async {
    final klice = aktualni.toSet();
    await prefs.setStringList(
      PrefKeys.odmitnuteGlykemiePotvrzeno,
      klice.toList()..sort(),
    );
    return klice;
  }

  /// Kolik odmítnutých hodnot ještě NEBYLO vzato na vědomí (⇒ ⚠).
  static int nepotvrzenych(Iterable<String> odmitnute, Set<String> potvrzene) =>
      odmitnute.where((k) => !potvrzene.contains(k)).length;
}
