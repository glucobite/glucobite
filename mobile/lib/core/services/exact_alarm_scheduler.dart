import 'dart:convert';
import 'dart:math' show Random;

import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/timezone.dart' as tz;

import 'package:mobile/core/services/notification_center.dart';

/// N-ALARM (2026-08-07): „opasek i kšandy" pro ČASOVANÉ notifikace.
///
/// ## Proč tenhle soubor vznikl
///
/// Do 2026-06-18 se časované notifikace plánovaly přes `zonedSchedule`
/// (OS AlarmManager). Když přestaly chodit, byla stanovena diagnóza
/// „Samsung/Android 16 zabíjí zonedSchedule" a VŠECHNY časované notifikace se
/// přesunuly na background smyčku (`BackgroundCgmService._bgSyncCGM`, à ~5 min).
/// Smyčka je ale v Doze režimu přiškrcená → připomínka dávky pomalého inzulínu
/// i pizza efekt chodily reálně o hodinu a půl později.
///
/// ⚠️ SKUTEČNÁ PŘÍČINA (ověřeno 2026-08-07 ve zdrojích
/// `flutter_local_notifications` 17.2.4): od verze 16 plugin **přestal
/// deklarovat své broadcast receivery** ve vlastním `AndroidManifest.xml` a
/// nechává to na aplikaci. GlucoBite je nikdy nedeklaroval, takže
/// `ScheduledNotificationReceiver` (doručení naplánované notifikace)
/// v aplikaci NEEXISTOVAL — AlarmManager alarm sice vystřelil, ale broadcast
/// neměl kam dorazit. `zonedSchedule` tedy nikdy nefungoval na ŽÁDNÉM
/// zařízení; nešlo o Samsung ani o Android 16.
///
/// Manifest je opravený (viz `android/app/src/main/AndroidManifest.xml`), takže
/// přesné alarmy jsou znovu použitelné. Neopouštíme ale smyčku: OEM úpravy
/// (Samsung „Sleeping apps", MIUI) alarmy pořád rušit MOHOU. Proto:
///
///   **budík (přesný, přes OS) + smyčka (pojistka) → co dorazí dřív, platí.**
///
/// ## Co tenhle soubor poskytuje
///
///  * [NotificationSpec] — obsah notifikace nezávislý na pluginu (aby ho
///    šlo naplánovat i vystřelit z jednoho popisu a aby šel testovat),
///  * [NotificationGateway] — tenký seam nad `FlutterLocalNotificationsPlugin`
///    (plugin má privátní konstruktor → nejde podědit ani mockovat),
///  * [ExactAlarmScheduler] — pravidla dedupliakce mezi budíkem a smyčkou.
///
/// ## ⚠️ ŽELEZNÁ PRAVIDLA
///
///  1. **Duplicitní notifikace je menší zlo než žádná.** Každá kontrola je
///     fail-open: když se nedá zjistit, co se stalo, notifikace se POŠLE.
///  2. **Nesahat na reaktivní alarmy** (hypo/hyper z příchozích CGM dat) —
///     ty tudy vůbec neprocházejí a zůstaly beze změny.
///  3. **Žádné `onlyAlertOnce`.** Bylo by lákavé jím ztišit případný duplikát,
///     jenže by ztišilo i DALŠÍ (jinou) instanci téže připomínky, kdyby
///     uživatel předchozí tile nechal viset. Ztišená připomínka = zmeškaná
///     připomínka, takže radši riskujeme dvojí pípnutí.
class NotificationSpec {
  const NotificationSpec({
    required this.title,
    required this.body,
    required this.channelId,
    required this.channelName,
    this.channelDesc = '',
    this.importance = 'high', // 'max' | 'high' | 'default'
    this.vibrate = true,
    this.payload,
  });

  final String title;
  final String body;
  final String channelId;
  final String channelName;
  final String channelDesc;
  final String importance;
  final bool vibrate;
  final String? payload;

  // ⭐ K3-4 / NEW19 (V4-A, 26. 9. 2026): pole `actions` (akční tlačítka)
  // ZRUŠENO. 🗣️ Majitel: „odstraň všechna tlačítka … ať mě prostě notifikace
  // pošle do appky … ať je to jednoznačné." Klepnutí na notifikaci otevře
  // příslušné místo v appce (viz `NotificationCenter.tapTargetFor`).
  // Bez pole to už NEJDE vrátit omylem — kompilátor by to nepustil.

  Importance get _importance => importance == 'max'
      ? Importance.max
      : importance == 'default'
          ? Importance.defaultImportance
          : Importance.high;

  Priority get _priority => importance == 'max'
      ? Priority.max
      : importance == 'default'
          ? Priority.defaultPriority
          : Priority.high;

  NotificationDetails toDetails() => NotificationDetails(
        android: AndroidNotificationDetails(
          channelId,
          channelName,
          channelDescription: channelDesc.isEmpty ? null : channelDesc,
          importance: _importance,
          priority: _priority,
          enableVibration: vibrate,
          // N-READ (2026-08): rozbalitelný text i u naplánovaných notifikací.
          styleInformation: NotificationCenter.bigText(title, body),
          // K3-4: ŽÁDNÁ akční tlačítka (`actions` zůstává null).
        ),
      );

  /// Kopie s jiným payloadem (histId se doplňuje až těsně před odesláním).
  NotificationSpec withPayload(String? newPayload) => NotificationSpec(
        title: title,
        body: body,
        channelId: channelId,
        channelName: channelName,
        channelDesc: channelDesc,
        importance: importance,
        vibrate: vibrate,
        payload: newPayload,
      );
}

/// Seam nad pluginem. Produkční implementace = [PluginNotificationGateway];
/// v testech se podstrčí fake (plugin sám podědit nejde — privátní konstruktor).
abstract class NotificationGateway {
  /// Zobraz notifikaci HNED.
  Future<void> show(int id, NotificationSpec spec);

  /// Naplánuj PŘESNÝ budík (AlarmManager, `exactAllowWhileIdle`).
  /// Vrací true jen když plánování opravdu prošlo — false = nemáme oprávnění,
  /// plugin/kanál není k dispozici, nebo běžíme mimo Android. Volající se pak
  /// spolehne výhradně na smyčku.
  Future<bool> scheduleExact(int id, DateTime fireAt, NotificationSpec spec);

  /// Zruš naplánovaný budík i případnou zobrazenou tile se stejným [id].
  Future<void> cancel(int id);

  /// ID budíků, které OS/plugin JEŠTĚ NEDORUČIL.
  ///
  /// `null` = nezjistitelné (chyba platform channelu) → volající MUSÍ
  /// postupovat fail-open, tedy notifikaci poslat.
  Future<Set<int>?> pendingAlarmIds();
}

/// Produkční implementace nad `FlutterLocalNotificationsPlugin`.
class PluginNotificationGateway implements NotificationGateway {
  PluginNotificationGateway([FlutterLocalNotificationsPlugin? plugin])
      : _plugin = plugin ?? FlutterLocalNotificationsPlugin();

  final FlutterLocalNotificationsPlugin _plugin;

  @override
  Future<void> show(int id, NotificationSpec spec) => _plugin.show(
        id,
        spec.title,
        spec.body,
        spec.toDetails(),
        payload: spec.payload,
      );

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    try {
      // ⚠️ ZÁMĚRNĚ `tz.UTC`, ne `tz.local`.
      //
      // Android předává AlarmManageru ABSOLUTNÍ okamžik (epoch ms), takže na
      // zóně, ve které je `TZDateTime` vyjádřen, u JEDNORÁZOVÉHO budíku
      // nezáleží — `fireAt` je lokální `DateTime` zařízení a převod přes UTC
      // dá přesně tentýž okamžik. Výhoda: NEPOTŘEBUJEME načtenou databázi
      // časových zón, takže tohle jde volat i z background isolatu, kde se
      // `tzdata.initializeTimeZones()` (kvůli paměti FGS) nevolá.
      //
      // Opakující se budíky (`matchDateTimeComponents`) tu ZÁMĚRNĚ nejsou —
      // u nich by na zóně záleželo a navíc by zmizel signál „už doručeno"
      // (viz [ExactAlarmScheduler.wasDelivered]).
      final when = tz.TZDateTime.from(fireAt, tz.UTC);
      if (!when.isAfter(tz.TZDateTime.now(tz.UTC))) return false;
      await _plugin.zonedSchedule(
        id,
        spec.title,
        spec.body,
        when,
        spec.toDetails(),
        androidScheduleMode: AndroidScheduleMode.exactAllowWhileIdle,
        uiLocalNotificationDateInterpretation:
            UILocalNotificationDateInterpretation.absoluteTime,
        payload: spec.payload,
      );
      return true;
    } catch (e) {
      // Typicky `exact_alarms_not_permitted` (Android 12+ bez oprávnění) nebo
      // MissingPluginException v unit testech. Smyčka to doručí i tak.
      debugPrint('[ExactAlarm] scheduleExact($id) selhalo: $e');
      return false;
    }
  }

  @override
  Future<void> cancel(int id) async {
    try {
      await _plugin.cancel(id);
    } catch (_) {
      // best-effort
    }
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async {
    try {
      final pending = await _plugin.pendingNotificationRequests();
      return pending.map((e) => e.id).toSet();
    } catch (e) {
      debugPrint('[ExactAlarm] pendingNotificationRequests selhalo: $e');
      return null; // fail-open
    }
  }
}

/// Jeden nasazený výskyt budíku: notif ID + `histId` zapečený do jeho payloadu
/// (aby klepnutí na notifikaci doručenou budíkem ukázalo TENTÝŽ záznam
/// historie, jaký o ní později dopíše smyčka).
class ArmedOccurrence {
  const ArmedOccurrence(this.notifId, this.histId);

  final int notifId;
  final String? histId;

  @override
  String toString() => 'ArmedOccurrence($notifId, $histId)';
}

/// Pravidla souhry „budík × smyčka".
class ExactAlarmScheduler {
  ExactAlarmScheduler._();

  /// Jak dlouho po naplánovaném čase dá smyčka přednost budíku, než doručí
  /// vlastní (záložní) notifikaci.
  ///
  /// Kryje jen JITTER doručení AlarmManageru — ne výpadek. Výpadek pozná
  /// [wasDelivered] (budík zůstal „pending"), takže smyčka nemusí čekat dlouho.
  /// 3 min = bezpečně nad jitterem, a zároveň řádově lepší než dosavadních
  /// „až +90 min". Když budík vůbec NENÍ nasazený, čeká se 0 (viz volající).
  static const Duration fallbackGrace = Duration(minutes: 3);

  /// Prefix klíče „na tenhle okamžik je nasazený OS budík" (hodnota = fireAt ms).
  static const String armedPrefix = 'exact_alarm_armed_';

  /// Prefix klíče SÉRIE následných budíků (JSON `{"<fireAtMs>":[notifId,histId]}`).
  ///
  /// ## N-ALARM2 (2026-08-24): proč série
  ///
  /// [armedPrefix] drží JEDEN — nejbližší — výskyt. Ten se ale po doručení
  /// musí přenasadit, a to uměla jen background smyčka. V Doze smyčka
  /// neproběhne → budík se nenasadí → připomínka čeká na smyčku → zpoždění,
  /// které se mělo opravit. **Opasek si zapínal ty samé kšandy, které
  /// povoluje.**
  ///
  /// Série drží výskyty ZA tím nejbližším (u denní připomínky dalších 6 dní),
  /// takže i týden bez otevření appky a bez jediného běhu smyčky znamená, že
  /// budík na každý den UŽ JE nasazený.
  ///
  /// ⚠️ Každý výskyt má VLASTNÍ notif ID a je to pořád **jednorázový** budík.
  /// `matchDateTimeComponents` (opakující se) by sérii zjednodušil, ale zabil
  /// by signál „pending = nedoručeno" (viz [wasDelivered]) — a s ním celou
  /// deduplikaci mezi budíkem a smyčkou.
  static const String seriesPrefix = 'exact_alarm_series_';

  /// Prefix klíče nároku (claim) — cross-isolate zámek jedné instance.
  static const String claimPrefix = 'notif_claim_';

  /// Unikátní značka isolatu. Statická pole jsou PER-ISOLATE, takže tahle
  /// hodnota se v hlavním / FGS / WorkManager isolatu liší.
  static final String _isolateTag =
      '${DateTime.now().microsecondsSinceEpoch}-${Random().nextInt(0x7FFFFFFF)}';
  static int _claimSeq = 0;

  /// Zaznamenej, že na [fireAt] je nasazený OS budík (nebo že NENÍ).
  static Future<void> setArmed(
    SharedPreferences prefs,
    int id,
    DateTime? fireAt,
  ) async {
    final key = '$armedPrefix$id';
    if (fireAt == null) {
      await prefs.remove(key);
    } else {
      await prefs.setInt(key, fireAt.millisecondsSinceEpoch);
    }
  }

  /// Je na [fireAtMs] nasazený OS budík? (Přesná shoda — přeplánování na jiný
  /// čas tím pádem starý záznam zneplatní.)
  ///
  /// Pozor: kouká se JEN na primární marker. Kdo používá i sérii (denní
  /// připomínka dávky), musí se ptát přes [armedOccurrenceFor].
  static bool isArmedFor(SharedPreferences prefs, int id, int fireAtMs) =>
      prefs.getInt('$armedPrefix$id') == fireAtMs;

  /// Přečti sérii následných budíků pro [baseId]. Nikdy nevyhazuje —
  /// rozbitý JSON = prázdná série (fail-open: volající pak budík nasadí znovu
  /// a smyčka mezitím hlídá doručení).
  static Map<int, ArmedOccurrence> armedSeries(
    SharedPreferences prefs,
    int baseId,
  ) {
    final raw = prefs.getString('$seriesPrefix$baseId');
    if (raw == null || raw.isEmpty) return <int, ArmedOccurrence>{};
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map) return <int, ArmedOccurrence>{};
      final out = <int, ArmedOccurrence>{};
      decoded.forEach((key, value) {
        final at = int.tryParse(key.toString());
        if (at == null || value is! List || value.isEmpty) return;
        final id = (value.first as num?)?.toInt();
        if (id == null) return;
        out[at] = ArmedOccurrence(
          id,
          value.length > 1 ? value[1] as String? : null,
        );
      });
      return out;
    } catch (_) {
      return <int, ArmedOccurrence>{};
    }
  }

  /// Ulož sérii následných budíků pro [baseId] (prázdná = klíč se smaže).
  static Future<void> setArmedSeries(
    SharedPreferences prefs,
    int baseId,
    Map<int, ArmedOccurrence> series,
  ) async {
    final key = '$seriesPrefix$baseId';
    if (series.isEmpty) {
      await prefs.remove(key);
      return;
    }
    await prefs.setString(
      key,
      jsonEncode(
        series.map(
          (at, occ) => MapEntry(
            at.toString(),
            <Object?>[occ.notifId, occ.histId],
          ),
        ),
      ),
    );
  }

  /// Který OS budík je nasazený PŘESNĚ na [fireAtMs]?
  ///
  /// Primární marker má přednost (a nese [primaryHistId]), pak se hledá
  /// v sérii. `null` = na tenhle okamžik budík nasazený NENÍ → volající
  /// nečeká ani vteřinu a doručí sám (fail-open, chování jako dosud).
  static ArmedOccurrence? armedOccurrenceFor(
    SharedPreferences prefs,
    int baseId,
    int fireAtMs, {
    String? primaryHistId,
  }) {
    if (prefs.getInt('$armedPrefix$baseId') == fireAtMs) {
      return ArmedOccurrence(baseId, primaryHistId);
    }
    return armedSeries(prefs, baseId)[fireAtMs];
  }

  /// Vyškrtni výskyt [fireAtMs] z evidence — z primárního markeru i ze série.
  /// (Volá se po doručení; na plugin ani na frontu NESAHÁ.)
  static Future<void> forgetOccurrence(
    SharedPreferences prefs,
    int baseId,
    int fireAtMs,
  ) async {
    if (prefs.getInt('$armedPrefix$baseId') == fireAtMs) {
      await setArmed(prefs, baseId, null);
    }
    final series = armedSeries(prefs, baseId);
    if (series.remove(fireAtMs) != null) {
      await setArmedSeries(prefs, baseId, series);
    }
  }

  /// Doručil už OS budík notifikaci [id]?
  ///
  /// Signál: plugin si drží seznam naplánovaných notifikací a po doručení
  /// z něj položku ODSTRANÍ (`ScheduledNotificationReceiver` volá
  /// `removeNotificationFromCache`, ověřeno ve zdrojích 17.2.4 — platí pro
  /// jednorázové budíky, které jediné používáme). Takže:
  ///
  ///   * id JE mezi pending  → budík ještě NEvystřelil (nebo ho OEM zrušil —
  ///     seznam žije v prefs a přežije i „uspání appky") → smyčka MUSÍ doručit,
  ///   * id NENÍ mezi pending → budík vystřelil → smyčka mlčí,
  ///   * `pending == null`   → nezjistitelné → **fail-open**, smyčka doručí.
  ///
  /// Směr chyby je tedy vždy „radši duplicita než ticho".
  static bool wasDelivered(Set<int>? pending, int id) {
    if (pending == null) return false; // fail-open
    return !pending.contains(id);
  }

  /// Cross-isolate nárok na doručení JEDNÉ instance notifikace.
  ///
  /// Smyčka běží až ve TŘECH isolatech (FGS, WorkManager, hlavní přes
  /// `runBackgroundFetchOnce`) a `SharedPreferences` neumí compare-and-set.
  /// Používáme proto tentýž vzor jako single-flight lease v `_bgSyncCGM`
  /// (AUD8-033): zapiš vlastnický token → `reload()` → přečti zpátky.
  ///  * čteme SVŮJ token  → nárok je náš, doručujeme,
  ///  * čteme CIZÍ token téže instance ([stamp]) → zapsal ho někdo PO nás,
  ///    ustupujeme (doručí on),
  ///  * cokoli selže → **fail-open**, doručujeme.
  ///
  /// Zbytkové riziko: dva běhy, které se trefí do okna kratšího, než trvá
  /// zápis + reload (jednotky ms), projdou oba. Důsledek = dvě `show()` se
  /// STEJNÝM notif ID, takže Android zobrazí JEDNU tile (druhá první nahradí).
  /// Vědomě fail-open: pochybnost nikdy nesmí vést k neodeslané připomínce.
  static Future<bool> tryClaim(
    SharedPreferences prefs, {
    required String key,
    required int stamp,
  }) async {
    final token = '$stamp|$_isolateTag|${_claimSeq++}';
    try {
      await prefs.setString('$claimPrefix$key', token);
      await prefs.reload();
      final seen = prefs.getString('$claimPrefix$key');
      if (seen != null && seen != token) {
        final seenStamp = int.tryParse(seen.split('|').first);
        // Cizí nárok na TUTÉŽ instanci → ustup. Cizí nárok na JINOU (starou)
        // instanci je jen neuklizený zbytek → pokračuj.
        if (seenStamp == stamp) return false;
      }
    } catch (_) {
      return true; // fail-open
    }
    return true;
  }

  /// Úklid nároku (po doručení už není k čemu).
  static Future<void> releaseClaim(
    SharedPreferences prefs,
    String key,
  ) async {
    try {
      await prefs.remove('$claimPrefix$key');
    } catch (_) {
      // best-effort
    }
  }

  /// Zaznamenej notifikaci do historie (Centrum notifikací) a vrať payload
  /// s `histId`. Volá se AŽ POTÉ, co je notifikace na cestě.
  static String payloadWithHistId(String histId, String? basePayload) {
    Map<String, dynamic> base = <String, dynamic>{};
    if (basePayload != null && basePayload.isNotEmpty) {
      try {
        final decoded = jsonDecode(basePayload);
        if (decoded is Map<String, dynamic>) base = decoded;
      } catch (_) {
        // nevalidní payload — pošli aspoň histId
      }
    }
    return NotificationCenter.payloadFor(histId, base: base);
  }
}
