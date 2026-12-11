// ⭐ Web 10. kolo (25. 11. 2026, majitel: „1 - ano prosim souhlas - defaultne ale
// vypnute“, R1 „5“): alarm nízké glykémie volitelně HRAJE DOKOLA, dokud ho
// uživatel neotevře / neodsune — rodič v jiné místnosti ho v noci nezaspí.
//
// ⛔ Výchozí VYPNUTO ⇒ vypnuto = notifikace jako dosud (zvuk kanálu), od 1.51.0
//    navíc s horní mezí [mez] (viz [hlidatMez]).
// ⛔ Jen kanál přebíjející Nerušit (`cgm_alarm_low_dnd`) a jen prahový alarm /
//    jeho zkouška (`asAlarmCategory`) — trendové hlášky („klesá“) ⛔ ne.
// ⛔ Prahy, opakování po 15 min, ID kanálů a notifikací beze změny.
// ⭐ Horní mez [mez]: pak se stejné ID přepíše TIŠE (zvuk utichne, upozornění
//    v liště zůstane); další opakování za 15 min hraje zase dokola.
// ⛔ Nikdy nehází — nečitelné prefs = vypnuto (= dosavadní chování).
import 'dart:typed_data';

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';

class AlarmDokola {
  AlarmDokola._();

  /// Přepínač v Nastavení → Alarmy (bool, výchozí [vychozi]).
  static const String prefKey = 'alarm_low_insistent';

  /// ⛔ Výchozí VYPNUTO (rozhodnutí majitele 25. 11. 2026).
  static const bool vychozi = false;

  /// Nejdéle tak dlouho hraje dokola (R1 majitele: 5 minut).
  static const int mezMinut = 5;
  static const Duration mez = Duration(minutes: mezMinut);

  /// Android `Notification.FLAG_INSISTENT` — zvuk se opakuje, dokud uživatel
  /// upozornění neotevře / neodsune (nebo ho aplikace nepřepíše).
  static const int flagInsistent = 4;

  /// Chce uživatel hraní dokola? Nečitelné prefs ⇒ [vychozi].
  static bool zapnuto(SharedPreferences prefs) {
    try {
      return prefs.getBool(prefKey) ?? vychozi;
    } catch (_) {
      return vychozi;
    }
  }

  /// ČISTÉ ROZHODNUTÍ: má tahle notifikace hrát dokola?
  static bool hratDokola({
    required bool zapnuto,
    required String channelId,
    required bool asAlarmCategory,
  }) =>
      zapnuto &&
      asAlarmCategory &&
      channelId == AlarmDndService.bypassLowChannelId;

  /// ⭐ 1.51.0 (Zkušebna 26. 11., BACKLOG „1.49.2: … při VYPNUTÉM hraje dokola“):
  /// hlídat horní mez i BEZ „dokola“? Výchozí tón budíku má v některých
  /// telefonech v souboru značku smyčky (`ANDROID_LOOP`) ⇒ i obyčejný alarm
  /// nízké glykémie hrál 5 min 41 s, dokud se nestáhla lišta. ⇒ Po [mez] stejné
  /// upozornění TIŠE přepsat u KAŽDÉHO alarmu nízké glykémie, který nehraje
  /// vlastní přehrávač (ten mez hlídá sám). Upozornění v liště zůstane,
  /// opakování za 15 min beze změny. ⛔ Trendové hlášky („klesá“) ⛔ ne.
  static bool hlidatMez({
    required bool dokola,
    required bool prehravac,
    required bool asAlarmCategory,
    required bool kanalNizke,
  }) =>
      !prehravac && (dokola || (asAlarmCategory && kanalNizke));

  /// Příznaky pro `AndroidNotificationDetails.additionalFlags`
  /// (`null` = žádné = dosavadní chování).
  static Int32List? priznaky(bool dokola) =>
      dokola ? Int32List.fromList(const [flagInsistent]) : null;

  /// Pořadové číslo posledního zobrazení podle ID notifikace — tichý přepis
  /// po [mez] se provede jen tehdy, když mezitím nepřišlo novější zobrazení
  /// téhož ID (to má vlastní mez).
  static final Map<int, int> _generace = <int, int>{};

  /// Zaznamenej zobrazení; vrací jeho pořadové číslo.
  static int zaznamenej(int id) => _generace[id] = (_generace[id] ?? 0) + 1;

  /// Je zobrazení [generace] pořád poslední pro [id]?
  static bool jePosledni(int id, int generace) => _generace[id] == generace;
}
