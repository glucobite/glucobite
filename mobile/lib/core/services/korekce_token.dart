// ⭐ U2-4 (7. 10. 2026; rozhodnutí majitele 4. 10. 2026) — „Dám si korekci
// X U" už neotevírá ruční zápis. Appka si zapamatuje, že další dávka z pera
// je ta korekce, a přiřadí ji sama.
//
// Pravidla (majitel 4. 10.):
//   • okno = [ťuknutí − 2 min; ťuknutí + 10 min] podle ČASU DÁVKY V PERU
//     (⛔ ne času skenu ⇒ funguje i pozdní sken; 2 min rezerva na hodiny pera),
//     ⛔ 30 min ne („po 30 min to už klidně může být bolus k jídlu");
//   • ke korekci se přiřadí JEN PRVNÍ píchnutí v okně (varianta B), další
//     dávky zůstanou samostatné;
//   • do „skutečně podáno" (druhý `/confirm` = `observed_dose`) jde JEN
//     přiřazená dávka, ⛔ ne součet skenu;
//   • (c) při přepnutí účtu se token smaže (`account_switch_cleanup.dart`).
//
// ⛔ Token JÍDEL (karta k jídlu, `meal_insight_card.dart`) a jeho 30min okno
// (`pen_scan_helper.dart` `_peekPendingSuggestionId` / `_confirmPendingSuggestion`)
// se NEMĚNÍ — zmrazené měření do 31. 10. 2026. Korekce se pozná podle
// [PendingNavrhKlice.druh] + [PendingNavrhKlice.druhId]: druh platí jen pro
// TOTÉŽ id ⇒ karta k jídlu, která id přepíše, z tokenu automaticky udělá token
// jídla (bez jediné změny v kartě).
// ⛔ Výpočet korekce ani server se tu ničeho nedotýká.
import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';

/// Klíče čekajícího návrhu bolusu v SharedPreferences.
abstract final class PendingNavrhKlice {
  /// Id přijatého návrhu (sdílené s kartou k jídlu — ⛔ název neměnit).
  static const String id = 'pending_bolus_suggestion_id';

  /// Čas přijetí návrhu (ms od epochy; u korekce = ťuknutí „Dám si").
  static const String ts = 'pending_bolus_suggestion_ts';

  /// ⭐ U2-4: druh tokenu — jen [kDruhKorekce] (jídlo klíč nezapisuje).
  static const String druh = 'pending_bolus_suggestion_druh';

  /// ⭐ U2-4: id návrhu, ke kterému [druh] patří. Jiné id v [id] ⇒ druh
  /// neplatí (token mezitím přepsala karta k jídlu).
  static const String druhId = 'pending_bolus_suggestion_druh_id';

  /// Všechny klíče tokenu (úklid při přepnutí účtu).
  static const List<String> vsechny = [id, ts, druh, druhId];
}

/// Hodnota [PendingNavrhKlice.druh] pro kalkulačku korekce (= serverové
/// `bolus_suggestions.druh`).
const String kDruhKorekce = 'korekce';

/// Rezerva DOZADU před ťuknutím (hodiny pera nejdou přesně).
const Duration kKorekceOknoPred = Duration(minutes: 2);

/// Okno DOPŘEDU po ťuknutí (majitel 4. 10.: „když to kliknu, jdu to rovnou
/// udělat").
const Duration kKorekceOknoPo = Duration(minutes: 10);

/// Čekající korekce: přijatý návrh + čas ťuknutí „Dám si".
@immutable
class KorekceToken {
  const KorekceToken({required this.suggestionId, required this.tuknuti});

  final int suggestionId;
  final DateTime tuknuti;

  DateTime get oknoOd => tuknuti.subtract(kKorekceOknoPred);
  DateTime get oknoDo => tuknuti.add(kKorekceOknoPo);

  /// Čas dávky z pera patří do okna (obě hranice včetně).
  bool vOkne(DateTime casDavky) =>
      !casDavky.isBefore(oknoOd) && !casDavky.isAfter(oknoDo);

  /// Uloží token korekce. Pořadí zápisu: druh a jeho id PŘED id návrhu ⇒
  /// přerušený zápis nikdy neudělá z tokenu jídla korekci.
  static Future<void> ulozit(
    SharedPreferences prefs, {
    required int suggestionId,
    required DateTime tuknuti,
  }) async {
    await prefs.setString(PendingNavrhKlice.druh, kDruhKorekce);
    await prefs.setInt(PendingNavrhKlice.druhId, suggestionId);
    await prefs.setInt(PendingNavrhKlice.ts, tuknuti.millisecondsSinceEpoch);
    await prefs.setInt(PendingNavrhKlice.id, suggestionId);
  }

  /// Platný token korekce, nebo `null` (žádný token / token jídla).
  static KorekceToken? nacti(SharedPreferences prefs) {
    try {
      final sid = prefs.getInt(PendingNavrhKlice.id);
      if (sid == null) return null;
      if (prefs.getString(PendingNavrhKlice.druh) != kDruhKorekce) return null;
      if (prefs.getInt(PendingNavrhKlice.druhId) != sid) return null;
      final ts = prefs.getInt(PendingNavrhKlice.ts);
      if (ts == null || ts <= 0) return null;
      return KorekceToken(
        suggestionId: sid,
        tuknuti: DateTime.fromMillisecondsSinceEpoch(ts),
      );
    } catch (e) {
      debugPrint('[Korekce] token nejde přečíst: $e');
      return null;
    }
  }

  /// Smaže token — jen když v prefs pořád leží TENTÝŽ návrh [suggestionId]
  /// (⛔ nesmaže novější token jídla). Vrací `true`, když se mazalo.
  static Future<bool> zrusit(SharedPreferences prefs, int suggestionId) async {
    if (prefs.getInt(PendingNavrhKlice.id) != suggestionId) {
      // Druh patří starému id ⇒ jen úklid, token jídla zůstává.
      if (prefs.getInt(PendingNavrhKlice.druhId) == suggestionId) {
        await prefs.remove(PendingNavrhKlice.druh);
        await prefs.remove(PendingNavrhKlice.druhId);
      }
      return false;
    }
    for (final k in PendingNavrhKlice.vsechny) {
      await prefs.remove(k);
    }
    return true;
  }
}

/// ⭐ U2-4: PRVNÍ (nejstarší) nová rychlá dávka skenu, jejíž čas v peru je
/// v okně [token]. Prostřiky ([prostrikKlice] = idempotency klíče dávek, které
/// pravidlo pera právě označilo) se nepočítají — prostřik není píchnutí.
/// `null` = v okně nic.
InsulinDose? vyberDavkuProKorekci({
  required KorekceToken token,
  required Iterable<InsulinDose> noveDavky,
  Set<String> prostrikKlice = const <String>{},
}) {
  final kandidati = [
    for (final d in noveDavky)
      if (d.insulinType == 'rapid' &&
          d.amount > 0 &&
          !prostrikKlice.contains(d.idempotencyKey) &&
          token.vOkne(d.timestamp))
        d,
  ]..sort((a, b) => a.timestamp.compareTo(b.timestamp));
  return kandidati.isEmpty ? null : kandidati.first;
}

/// Výsledek přiřazení korekce po skenu pera.
enum KorekcePrirazeniStav {
  /// Dávka v okně nalezena a přiřazena (token spotřebován).
  prirazeno,

  /// V okně zatím nic a okno ještě běží ⇒ token zůstává.
  cekame,

  /// Okno skončilo a v peru v něm dávka nebyla ⇒ token smazán (DK11: appka
  /// to řekne).
  oknoProslo,
}

@immutable
class KorekcePrirazeni {
  const KorekcePrirazeni(this.stav, {this.davka, this.token});

  final KorekcePrirazeniStav stav;

  /// Přiřazená dávka (jen u [KorekcePrirazeniStav.prirazeno]).
  final InsulinDose? davka;

  final KorekceToken? token;
}

/// Odešle „skutečně podáno" (druhý `/confirm` bez revalidačních polí ⇒
/// server zapíše `observed_dose`).
typedef PotvrditPodano = Future<void> Function(
  int suggestionId,
  double actualDose,
);

/// ⭐ U2-4: po skenu pera přiřadí čekající korekci PRVNÍ dávce v okně.
///
/// * Odkaz na návrh (`bolus_suggestion_id`) se zapíše na řádek dávky, který
///   ještě neodešel (sync se spouští až po téhle funkci).
/// * Token se spotřebuje hned (⛔ druhá dávka v okně už nic nedostane).
/// * „Skutečně podáno" = JEN množství přiřazené dávky; odesílá se na pozadí
///   (⛔ nečeká se na síť, ať se nezdrží sync).
Future<KorekcePrirazeni> priraditKorekciPoSkenu({
  required SharedPreferences prefs,
  required KorekceToken token,
  required InsulinDoseDao dao,
  required List<InsulinDose> noveDavky,
  required PotvrditPodano potvrdit,
  Set<String> prostrikKlice = const <String>{},
  DateTime? ted,
}) async {
  final davka = vyberDavkuProKorekci(
    token: token,
    noveDavky: noveDavky,
    prostrikKlice: prostrikKlice,
  );
  if (davka == null) {
    final now = ted ?? DateTime.now();
    if (now.isAfter(token.oknoDo)) {
      await KorekceToken.zrusit(prefs, token.suggestionId);
      debugPrint('[Korekce] okno korekce ${token.suggestionId} skončilo bez '
          'dávky z pera — token smazán');
      return KorekcePrirazeni(KorekcePrirazeniStav.oknoProslo, token: token);
    }
    return KorekcePrirazeni(KorekcePrirazeniStav.cekame, token: token);
  }
  final zapsano = await dao.nastavitNavrhNoveDavce(
    idempotencyKey: davka.idempotencyKey,
    suggestionId: token.suggestionId,
  );
  if (zapsano == 0) {
    // Řádek mezitím odešel / nenalezen ⇒ odkaz z dávky chybí, „skutečně
    // podáno" se ale pošle (DK11 — nic potichu).
    debugPrint('[Korekce] odkaz návrhu ${token.suggestionId} na dávku se '
        'nezapsal (řádek už není nový)');
  }
  await KorekceToken.zrusit(prefs, token.suggestionId);
  unawaited(
    Future<void>.sync(() => potvrdit(token.suggestionId, davka.amount))
        .catchError(
      (Object e) => debugPrint('[Korekce] skutečně podáno se neodeslalo: $e'),
    ),
  );
  return KorekcePrirazeni(
    KorekcePrirazeniStav.prirazeno,
    davka: davka,
    token: token,
  );
}
