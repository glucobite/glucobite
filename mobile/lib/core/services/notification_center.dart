import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// N-READ (2026-08): čitelnost notifikací — tři věci na jednom místě.
///
/// PROBLÉM (zpětná vazba pacienta): notifikace jsou dlouhé a edukační, ale
///  1) v liště se zobrazí jen 1 řádek → text nejde dočíst,
///  2) klepnutí jen otevře appku → informace se ztratí,
///  3) po smazání z lišty už není kde si ji přečíst.
///
/// Tahle třída řeší VŠECHNY tři body a nesahá na prahy ani na logiku alarmů:
///  * [bigText] — `BigTextStyleInformation` pro `AndroidNotificationDetails`,
///    aby šel text rozbalit přímo v centru notifikací,
///  * [payloadFor] + [markPendingOpen] + [consumePending] — po klepnutí na
///    TĚLO notifikace se zapamatuje `histId` a UI ukáže dialog s plným textem
///    (funguje i při cold startu, viz [captureLaunchDetails]),
///  * [record] + [load] — lokální historie posledních [maxEntries] notifikací.
///
/// ⚠️ ÚLOŽIŠTĚ = SharedPreferences (NE Drift). Důvody:
///  * notifikace se zobrazují i z BACKGROUND isolatu (FGS / WorkManager), kde
///    se Drift ani GetIt nepouští — SharedPreferences je jediná cesta sdílená
///    oběma isolaty (stejný vzor jako [ScheduledNotificationQueue]),
///  * žádná migrace ani codegen.
/// Cross-isolate zápis je best-effort: před read-modify-write se dělá
/// `reload()`. Souběžný zápis z obou isolatů může teoreticky ztratit JEDEN
/// záznam historie — vědomý kompromis, historie NENÍ klinický zdroj pravdy.
///
/// ⚠️ ŽELEZNÉ PRAVIDLO: nic v téhle třídě nesmí zdržet ani shodit zobrazení
/// notifikace. [record] se volá AŽ PO `show()` a celé tělo je v try/catch,
/// [newId] a [bigText] jsou čistě synchronní (žádné I/O před `show()`).
class NotificationCenter {
  NotificationCenter._();

  /// Klíč historie (JSON list, nejnovější první).
  static const String kHistoryKey = 'notif_history_v1';

  /// Klíč „uživatel klepl na tuhle notifikaci, ukaž mu ji" (histId).
  static const String kPendingIdKey = 'notif_pending_open_id';
  static const String kPendingTsKey = 'notif_pending_open_ts';

  /// ⭐ K3-4 / NEW19 (V4-A): raw payload klepnuté notifikace — podle něj UI
  /// pošle uživatele na PŘÍSLUŠNÉ MÍSTO v appce ([tapTargetFor]).
  static const String kPendingPayloadKey = 'notif_pending_open_payload';

  /// Režim připomínky dávky (`auto` | `nfc`) — TÝŽ klíč jako
  /// `InsulinDoseReminderService.kAfter` (hlídá test; import by tu dělal
  /// cyklus přes GetIt/Drift do background isolatu).
  static const String kDoseAfterPrefKey = 'insulin_dose_reminder_after';

  /// ⭐ O105 → B (V4-20): `kind` pizza připomínky („Klikněte pro záznam
  /// dávky") — klepnutí vede rovnou na zápis dávky ([tapTargetFor]).
  static const String kindPizzaEffect = 'pizza_effect';

  /// 🔴 U9 (16. 10. 2026): `kind` notifikace „odhlášeno od serveru" (z pozadí)
  /// — klepnutí vede rovnou na přihlášení ([tapTargetFor]).
  static const String kindPrihlaseni = 'prihlaseni';

  /// O105: kanál (= `NotifHistoryEntry.type`) pizza připomínky. Záložní cesta
  /// pro notifikace ze staršího buildu, jejichž payload `kind` nenese.
  static const String typePizzaEffect = 'pizza_effect_reminder';

  /// Kolik notifikací držíme v historii (ring buffer).
  ///
  /// ⚠️ VĚDOMÝ KOMPROMIS: historie žije ve SharedPreferences, které se čtou
  /// celé (`reload()`) i v HORKÝCH background cestách (drain fronty, post-meal
  /// dedup). Proto držíme jen 80 záznamů (v praxi ~20 kB) — dost na „co mi
  /// appka poslala za posledních pár dní", a přitom to reload znatelně
  /// nezdraží. Kdyby historie měla růst dál, patří do Drift tabulky (jenže ta
  /// z background isolatu nejde — proto tohle řešení).
  static const int maxEntries = 80;

  /// Ochrana proti extrémně dlouhému tělu (prefs není databáze).
  static const int _maxTextChars = 1000;

  /// Strop pro zápis historie. Kdyby platform channel SharedPreferences
  /// z jakéhokoli důvodu visel, NESMÍ zablokovat background smyčku, která
  /// právě zobrazila alarm.
  static const Duration _ioTimeout = Duration(seconds: 3);

  /// Po jak dlouhé době „čekající" klepnutí zahodíme (aby se dialog neukázal
  /// hodinu po klepnutí, až uživatel appku znovu otevře).
  static const Duration _pendingTtl = Duration(minutes: 10);

  /// Signál pro UI, když klepnutí dorazí do HLAVNÍHO isolatu (appka běží v
  /// popředí — tam nepřijde `resumed` lifecycle event). Background isolate
  /// tenhle notifier neovlivní (statiky jsou per-isolate), tam stačí prefs.
  static final ValueNotifier<int> pendingOpenSignal = ValueNotifier<int>(0);

  static bool _launchDetailsChecked = false;
  static int _seq = 0;

  /// Synchronní unikátní id záznamu historie. ŽÁDNÉ I/O — volá se PŘED
  /// `show()`, aby šlo id vložit do payloadu.
  static String newId() {
    _seq = (_seq + 1) & 0xFFFF;
    return '${DateTime.now().microsecondsSinceEpoch}-$_seq';
  }

  /// Rozbalitelný text v centru notifikací. BEZ tohohle Android dlouhé tělo
  /// ořízne na jeden řádek a uživatel ho nemá jak dočíst.
  static BigTextStyleInformation bigText(String title, String body) {
    return BigTextStyleInformation(
      body,
      contentTitle: title,
    );
  }

  /// Payload pro `show(..., payload: ...)`. [base] = původní payload dané
  /// notifikace (např. `{'kind': 'insulin_low', 'penId': ...}`) — zůstane beze
  /// změny, jen se k němu přidá `histId`. `kind` (+ `penId`) určuje, kam
  /// klepnutí vede ([tapTargetFor]).
  static String payloadFor(String histId, {Map<String, dynamic>? base}) {
    final map = <String, dynamic>{...?base, 'histId': histId};
    return jsonEncode(map);
  }

  /// Vytáhni `histId` z raw payloadu (null = notifikace bez historie, např.
  /// stará tile z buildu před touhle změnou).
  static String? histIdFromPayload(String? raw) {
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        final id = decoded['histId'];
        if (id is String && id.isNotEmpty) return id;
      }
    } catch (_) {
      // nevalidní payload — historii prostě neotevřeme
    }
    return null;
  }

  // ── Historie ────────────────────────────────────────────────────────────

  /// Zapiš zobrazenou notifikaci do lokální historie. VOLAT AŽ PO `show()`.
  /// Nikdy nevyhazuje výjimku.
  static Future<void> record({
    required String id,
    required String type,
    required String title,
    required String body,
    String? payload,
  }) async {
    try {
      await _recordInner(
        id: id,
        type: type,
        title: title,
        body: body,
        payload: payload,
      ).timeout(_ioTimeout);
    } catch (e) {
      // Historie je komfort, ne klinická funkce — chyba ani timeout nesmí
      // shodit ani zpozdit cestu, která právě zobrazila alarm.
      debugPrint('[NotifCenter] record failed: $e');
    }
  }

  static Future<void> _recordInner({
    required String id,
    required String type,
    required String title,
    required String body,
    String? payload,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    // Cross-isolate: FGS/WorkManager i popředí píší do stejného klíče.
    await prefs.reload();
    final list = _readRaw(prefs);
    list.insert(
      0,
      NotifHistoryEntry(
        id: id,
        firedAt: DateTime.now(),
        type: type,
        title: _clip(title),
        body: _clip(body),
        payload: payload,
      ).toJson(),
    );
    if (list.length > maxEntries) {
      list.removeRange(maxEntries, list.length);
    }
    await prefs.setString(kHistoryKey, jsonEncode(list));
  }

  /// Načti historii (nejnovější první).
  static Future<List<NotifHistoryEntry>> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      return _readRaw(prefs)
          .map(NotifHistoryEntry.fromJson)
          .whereType<NotifHistoryEntry>()
          .toList();
    } catch (e) {
      debugPrint('[NotifCenter] load failed: $e');
      return <NotifHistoryEntry>[];
    }
  }

  /// Smaž celou historii (tlačítko v UI).
  static Future<void> clear() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(kHistoryKey);
    } catch (e) {
      debugPrint('[NotifCenter] clear failed: $e');
    }
  }

  // ── Klepnutí na notifikaci → dialog s plným textem ──────────────────────

  /// Zapamatuj si, že uživatel klepl na notifikaci [histId]. Volá se
  /// z globálního handleru (popředí i background isolate).
  ///
  /// ⭐ K3-4 / NEW19: s [payload] se uloží i payload — UI podle něj otevře
  /// příslušné místo (zápis dávky / NFC sken / obrazovka pera). Notifikace
  /// bez `histId` (stará tile) se zapamatuje, jen když má kam vést.
  static Future<void> markPendingOpen(
    SharedPreferences prefs,
    String? histId, {
    String? payload,
  }) async {
    final hasHist = histId != null && histId.isNotEmpty;
    final routable = tapTargetFor(payload) != null;
    if (!hasHist && !routable) return;
    try {
      await prefs.setString(kPendingIdKey, histId ?? '');
      if (routable) {
        await prefs.setString(kPendingPayloadKey, payload!);
      } else {
        await prefs.remove(kPendingPayloadKey);
      }
      await prefs.setInt(
        kPendingTsKey,
        DateTime.now().millisecondsSinceEpoch,
      );
      // Popředí: appka běží → nepřijde `resumed`, dej UI vědět rovnou.
      pendingOpenSignal.value++;
    } catch (e) {
      debugPrint('[NotifCenter] markPendingOpen failed: $e');
    }
  }

  /// COLD START: appku spustilo klepnutí na notifikaci. V tom případě se
  /// `onDidReceiveNotificationResponse` nemusí zavolat (chování se napříč
  /// verzemi plátna liší), takže stav vytáhneme z launch details. Idempotentní
  /// — launch details se v rámci procesu nemění, proto jen 1×.
  static Future<void> captureLaunchDetails() async {
    if (_launchDetailsChecked) return;
    _launchDetailsChecked = true;
    try {
      final details = await FlutterLocalNotificationsPlugin()
          .getNotificationAppLaunchDetails();
      if (details == null || !details.didNotificationLaunchApp) return;
      final response = details.notificationResponse;
      if (response == null) return;
      // ⭐ K3-4 / NEW19: akční tlačítka už nejsou. Tlačítko na STARÉ tile
      // (z buildu před V4-A) se bere jako klepnutí na notifikaci — nic se
      // z něj neprovede, jen se otevře příslušné místo.
      final prefs = await SharedPreferences.getInstance();
      await markPendingOpen(
        prefs,
        histIdFromPayload(response.payload),
        payload: response.payload,
      );
    } catch (e) {
      debugPrint('[NotifCenter] captureLaunchDetails failed: $e');
    }
  }

  /// Vyzvedni (a zahoď) čekající klepnutí. Vrátí záznam historie, který má UI
  /// ukázat, nebo null. (Kompatibilní obal nad [consumePendingTap].)
  static Future<NotifHistoryEntry?> consumePending() async =>
      (await consumePendingTap())?.entry;

  /// ⭐ K3-4 / NEW19: vyzvedni (a zahoď) čekající klepnutí i s cílem.
  ///
  /// * [PendingNotifTap.target] != null ⇒ UI pošle uživatele na příslušné
  ///   místo (dávka / pero),
  /// * jinak ⇒ dialog s plným textem [PendingNotifTap.entry] jako dřív.
  /// `null` = nic nečeká (nebo je klepnutí starší než 10 min).
  static Future<PendingNotifTap?> consumePendingTap() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final id = prefs.getString(kPendingIdKey);
      final payload = prefs.getString(kPendingPayloadKey);
      if ((id == null || id.isEmpty) && (payload == null || payload.isEmpty)) {
        return null;
      }
      final ts = prefs.getInt(kPendingTsKey) ?? 0;
      await prefs.remove(kPendingIdKey);
      await prefs.remove(kPendingTsKey);
      await prefs.remove(kPendingPayloadKey);
      final ageMs = DateTime.now().millisecondsSinceEpoch - ts;
      if (ts <= 0 || ageMs > _pendingTtl.inMilliseconds) return null;
      NotifHistoryEntry? entry;
      if (id != null && id.isNotEmpty) {
        final list = await load();
        for (final e in list) {
          if (e.id == id) {
            entry = e;
            break;
          }
        }
      }
      final target = tapTargetFor(
            payload ?? entry?.payload,
            doseAfter: prefs.getString(kDoseAfterPrefKey),
          ) ??
          tapTargetForType(entry?.type);
      if (entry == null && target == null) return null;
      return PendingNotifTap(
        entry: entry,
        target: target,
        penId: penIdFromPayload(payload ?? entry?.payload),
      );
    } catch (e) {
      debugPrint('[NotifCenter] consumePending failed: $e');
      return null;
    }
  }

  /// ⭐ K3-4 / NEW19 (🗣️ „ať mě prostě notifikace pošle do appky, případně
  /// do appky na příslušné relevantní místo, kde akce mohu provést"):
  /// kam má vést klepnutí na notifikaci s tímhle payloadem.
  ///
  /// * `insulin_dose` (připomínka dávky) ⇒ zápis dávky, v režimu „po dávce
  ///   načíst přes NFC" ([doseAfter] == `'nfc'`) ⇒ NFC sken pera,
  /// * `insulin_low` (dochází náplň) ⇒ obrazovka per („Vyměnil jsem náplň"),
  /// * `insulin_needle` (jehla) ⇒ obrazovka per („Vyměnil jsem jehlu"),
  /// * ⭐ `pizza_effect` (O105 → B, V4-20: „Doporučeno 4 U — klikněte pro
  ///   záznam dávky") ⇒ rovnou zápis dávky. ⛔ Nic se samo neuloží, číslo se
  ///   nepředvyplňuje (bolusová matematika beze změny); [doseAfter] se tu
  ///   neuplatní (týká se jen připomínky dlouhého inzulinu),
  /// * cokoli jiného (alarmy glykémie, po jídle …) ⇒ `null` =
  ///   beze změny (dialog s plným textem).
  static NotifTapTarget? tapTargetFor(String? payload, {String? doseAfter}) {
    final kind = _field(payload, 'kind');
    switch (kind) {
      case 'insulin_dose':
        return doseAfter == 'nfc'
            ? NotifTapTarget.nfcSken
            : NotifTapTarget.zapisDavky;
      case 'insulin_low':
        return NotifTapTarget.peroNaplin;
      case 'insulin_needle':
        return NotifTapTarget.peroJehla;
      case kindPizzaEffect:
        return NotifTapTarget.zapisDavky;
      case kindPrihlaseni:
        return NotifTapTarget.prihlaseni;
      default:
        return null;
    }
  }

  /// O105 (V4-20): záložní cíl podle KANÁLU záznamu historie — pro pizza
  /// notifikaci naplánovanou starším buildem (payload budíku bez `kind`).
  /// Jen pizza; ostatní kanály ⇒ `null` (dialog s textem jako dřív).
  static NotifTapTarget? tapTargetForType(String? type) =>
      type == typePizzaEffect ? NotifTapTarget.zapisDavky : null;

  /// `penId` z payloadu (náplň / jehla), jinak null.
  static String? penIdFromPayload(String? payload) {
    final v = _field(payload, 'penId');
    return (v == null || v.isEmpty) ? null : v;
  }

  static String? _field(String? raw, String key) {
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        final v = decoded[key];
        if (v is String) return v;
      }
    } catch (_) {
      // nevalidní payload — nikam nevede
    }
    return null;
  }

  // ── Pomocné ─────────────────────────────────────────────────────────────

  /// Lidský štítek typu (= channelId nebo logický typ) pro seznam historie.
  static String labelForType(String type) {
    switch (type) {
      case 'cgm_alarm_low':
        return 'Nízká glykémie';
      case 'cgm_alarm_high':
        return 'Vysoká glykémie';
      case 'cgm_signal_lost':
        return 'Senzor / signál';
      case 'cgm_foreground':
        return 'Upozornění';
      case 'rescue_prompt':
        return 'Léčba hypoglykémie';
      case 'night_hypo_pattern_alert':
        return 'Noční vzorec';
      case 'hypo_prediction_alert':
        return 'Predikce hypoglykémie';
      case 'proactive_gentle':
        return 'Tip';
      case 'proactive_hypo_window':
        return 'Rizikové okno';
      // M-03 (2026-09-10): společný kanál „Zdroje dat" (výpadek zdroje +
      // data z vypnutého zdroje). Do té doby padal do výchozí „Notifikace".
      case 'data_source_contradiction':
        return 'Zdroje dat';
      case 'post_meal_high':
      case 'post_meal_low':
      case 'post_meal_hypo':
        return 'Kontrola po jídle';
      case 'sick_day_alerts':
        return 'Nemoc';
      case 'insulin_low':
        return 'Náplň pera';
      case 'insulin_needle':
        return 'Výměna jehly';
      case 'insulin_dose_reminder':
        return 'Připomínka dávky';
      case 'bp_reminder':
        return 'Krevní tlak';
      case 'appointment_reminder':
        return 'Kontrola u lékaře';
      case 'supply_low':
        return 'Docházející zásoby';
      case 'pizza_effect_reminder':
        return 'Pizza efekt';
      // RUN9c: zkouška alarmu z Nastavení — ⛔ ne „Nízká glykémie".
      case 'test_alarm_low':
        return 'Zkouška alarmu';
      // ⭐ Stopa po smazání karantény nečitelné databáze (`KarantenaDb`).
      // ⚠️ Není to notifikace — nic se nezobrazuje, jen se to zapisuje,
      // aby po smazání dat zůstal záznam.
      case 'db_quarantine_expired':
        return 'Záloha dat';
      default:
        return 'Upozornění'; // 1.51.0: jednotně „upozornění“, ne „notifikace“
    }
  }

  static List<Map<String, dynamic>> _readRaw(SharedPreferences prefs) {
    final raw = prefs.getString(kHistoryKey);
    if (raw == null || raw.isEmpty) return <Map<String, dynamic>>[];
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! List) return <Map<String, dynamic>>[];
      return decoded.whereType<Map<String, dynamic>>().toList();
    } catch (_) {
      return <Map<String, dynamic>>[];
    }
  }

  static String _clip(String s) =>
      s.length <= _maxTextChars ? s : '${s.substring(0, _maxTextChars)}…';
}

/// Jeden záznam historie notifikací. Klíče v JSONu jsou krátké — v prefs
/// držíme až [NotificationCenter.maxEntries] záznamů.
class NotifHistoryEntry {
  const NotifHistoryEntry({
    required this.id,
    required this.firedAt,
    required this.type,
    required this.title,
    required this.body,
    this.payload,
  });

  /// `histId` — spojka mezi payloadem notifikace a tímhle záznamem.
  final String id;

  /// Kdy se notifikace zobrazila (LOKÁLNÍ čas).
  final DateTime firedAt;

  /// Typ / channelId (viz [NotificationCenter.labelForType]).
  final String type;
  final String title;
  final String body;

  /// Raw payload notifikace (diagnostika; může být null).
  final String? payload;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'i': id,
        't': firedAt.millisecondsSinceEpoch,
        'y': type,
        'h': title,
        'b': body,
        if (payload != null) 'p': payload,
      };

  static NotifHistoryEntry? fromJson(Map<String, dynamic> m) {
    final id = m['i'];
    final ts = m['t'];
    if (id is! String || ts is! num) return null;
    return NotifHistoryEntry(
      id: id,
      firedAt: DateTime.fromMillisecondsSinceEpoch(ts.toInt()),
      type: (m['y'] as String?) ?? '',
      title: (m['h'] as String?) ?? '',
      body: (m['b'] as String?) ?? '',
      payload: m['p'] as String?,
    );
  }
}

/// ⭐ K3-4 / NEW19: příslušné místo v appce po klepnutí na notifikaci.
enum NotifTapTarget {
  /// Zápis dávky (`/insulin-entry`).
  zapisDavky,

  /// NFC sken pera (připomínka dávky v režimu „načíst přes NFC").
  nfcSken,

  /// Obrazovka per — výměna náplně.
  peroNaplin,

  /// Obrazovka per — výměna jehly.
  peroJehla,

  /// 🔴 U9: znovu přihlášení k serveru (`kZnovuPrihlaseniRoute`).
  prihlaseni,
}

/// ⭐ K3-4 / NEW19: čekající klepnutí na notifikaci.
class PendingNotifTap {
  const PendingNotifTap({this.entry, this.target, this.penId});

  /// Záznam historie (plný text) — může chybět u staré tile.
  final NotifHistoryEntry? entry;

  /// Kam poslat uživatele; `null` = jen dialog s textem.
  final NotifTapTarget? target;

  /// Pero, kterého se notifikace týká (náplň / jehla).
  final String? penId;
}
