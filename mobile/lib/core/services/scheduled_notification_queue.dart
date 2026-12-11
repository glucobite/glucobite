import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_center.dart';

/// Jednotné místo pro VŠECHNY časované (naplánované) notifikace —
/// pizza efekt, docházející náplň po „Odložit", připomínka tlaku, konec
/// životnosti senzoru, odpočet ke kontrole u lékaře.
///
/// ## Historie a současný stav (N-ALARM, 2026-08-07)
///
/// 2026-06-18 se plánování přesunulo z `zonedSchedule` na tuhle frontu, kterou
/// vystřeluje background smyčka (`BackgroundCgmService._bgSyncCGM`, à ~5 min).
/// Diagnóza tehdy zněla „Samsung/Android 16 zabíjí zonedSchedule". **Ta
/// diagnóza byla mylná** — od `flutter_local_notifications` 16 si plugin
/// nedeklaruje `ScheduledNotificationReceiver` sám a appka ho v manifestu
/// neměla, takže naplánované notifikace neměly kam být doručeny (detail
/// v [ExactAlarmScheduler]). Smyčka nicméně přinesla vlastní problém: v Doze
/// režimu se odkládá, takže připomínky chodily až o hodinu a půl později.
///
/// Dnes tedy jedeme **oběma cestami zároveň**:
///
///  * **budík** — [ExactAlarmScheduler] nasadí přesný OS alarm
///    (`exactAllowWhileIdle`) na [enqueue],
///  * **smyčka** — [drain] zůstává pojistkou pro případ, že OEM budík zruší.
///
/// Co dorazí dřív, to platí; druhá cesta se zahodí (viz [drain]).
///
/// ## Deduplikace
///
///  * `kFiredPrefix<id>` — marker „tahle instance (id+fireAt) byla
///    doručena". ⭐ V1-E / M23 (2026-09-25): zapisuje se AŽ PO úspěšném
///    `show()` (dřív write-ahead PŘED ním). Když `show()` hodí výjimku,
///    položka ve frontě ZŮSTANE a příští cyklus ji zkusí znovu. Cena: pád
///    procesu přesně mezi `show()` a zápisem markeru = jedna duplicita —
///    „duplicita je menší zlo než ticho".
///  * `ExactAlarmScheduler.armedPrefix<id>` — „na tenhle okamžik je nasazený
///    OS budík". Bez něj smyčka nečeká ani vteřinu.
///  * `ExactAlarmScheduler.claimPrefix<...>` — cross-isolate nárok (smyčka běží
///    ve FGS, WorkManager i hlavním isolatu).
///
/// Enqueue volá hlavní isolate (služby), [drain] volá background isolate.
/// Obě strany dělají `reload()` před zápisem a frontu při zápisu **slučují**
/// (ne přepisují), aby si navzájem neklobouchly stav.
class ScheduledNotificationQueue {
  ScheduledNotificationQueue._();

  static const String kQueueKey = 'scheduled_notif_queue';

  /// AUDIT-FIX 2026-07 (3.3): write-ahead marker vystřelené notifikace —
  /// klíč `<prefix><id>`, hodnota = fireAt (ms). Zapisuje se PŘED show(),
  /// takže crash mezi persistem a zobrazením po restartu nezpůsobí druhé
  /// fírnutí téže naplánované instance.
  static const String kFiredPrefix = 'sched_notif_fired_';

  /// Jak dlouho držíme fired markery (úklid při drain).
  static const Duration _firedMarkerTtl = Duration(days: 7);

  /// Klíč nároku pro cross-isolate deduplikaci.
  static String _claimKey(int id) => 'sched_$id';

  /// ⭐ K3-4 / NEW19 (V4-A): klíč, pod kterým STARÉ buildy ukládaly akční
  /// tlačítka položky. Dnes se nečte (tlačítka se nezobrazují nikde) a
  /// [reconcileAlarms] ho z fronty uklidí + budík přenasadí bez tlačítek.
  static const String legacyActionsKey = 'actions';

  /// Naplánuj / přeplánuj notifikaci [id] na čas [fireAt]. Stejné [id] = nahradí
  /// předchozí naplánovanou (idempotentní přeplánování).
  ///
  /// Zapíše položku do fronty (pojistka) **a zároveň** nasadí přesný OS budík
  /// (primární cesta). Selhání budíku není chyba — fronta ho přebije.
  static Future<void> enqueue({
    required int id,
    required DateTime fireAt,
    required String title,
    required String body,
    required String channelId,
    required String channelName,
    String channelDesc = '',
    String importance = 'high', // 'max' | 'high' | 'default'
    bool vibrate = true,
    String? payload,
    NotificationGateway? gateway,
    // ⭐ V1-E / M46 (D007): volitelná „opožděná" varianta textu. Když smyčka
    // doručuje položku o víc než [lateAfter] po `fireAt`, použije
    // [lateTitle]/[lateBody] místo [title]/[body]. ⛔ Nic nemaže a nic
    // neexpiruje — jen jinak označí, že jde o STARÝ plán.
    Duration? lateAfter,
    String? lateTitle,
    String? lateBody,
    // ⭐ V4-A / O4 (PREDAT P8, D007): text JEN pro OS budík. Budík doručuje
    // Android bez Dartu (i po restartu telefonu, kdy ho plugin přenasadí
    // a pustí hned) — neví tedy, jestli je pozdě. Volající sem dá text, který
    // se „opožděně" umí označit sám (např. s časem plánu). Smyčka ([drain])
    // dál používá [body] / [lateBody]. `null` = budík má [body] (jako dřív).
    String? alarmBody,
    // ⭐ V4-A / M49 (Q15 A): klíč bool preference. Když je v okamžiku doručení
    // `false` (uživatel připomínky vypnul), smyčka položku NEDORUČÍ a zahodí
    // ji (a [reconcileAlarms] ji už nepřenasadí). `null` / chybějící klíč /
    // `true` = doručit (fail-open). ⛔ Nepoužívat pro alarmy glykémie.
    String? enabledPrefKey,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    // N-ALARM: histId se razí UŽ TEĎ a putuje do payloadu OBOU cest, aby
    // klepnutí na notifikaci doručenou budíkem ukázalo tentýž záznam historie,
    // jaký zapíše smyčka.
    final histId = NotificationCenter.newId();
    final list = _read(prefs)..removeWhere((e) => e['id'] == id);
    list.add(<String, Object?>{
      'id': id,
      'fireAt': fireAt.millisecondsSinceEpoch,
      'title': title,
      'body': body,
      'channelId': channelId,
      'channelName': channelName,
      'channelDesc': channelDesc,
      'importance': importance,
      'vibrate': vibrate,
      'histId': histId,
      if (payload != null) 'payload': payload,
      if (alarmBody != null) 'alarmBody': alarmBody,
      if (enabledPrefKey != null) 'enabledPref': enabledPrefKey,
      if (lateAfter != null && lateBody != null)
        'lateAfterMs': lateAfter.inMilliseconds,
      if (lateAfter != null && lateBody != null) 'lateBody': lateBody,
      if (lateAfter != null && lateBody != null && lateTitle != null)
        'lateTitle': lateTitle,
    });
    await prefs.setString(kQueueKey, jsonEncode(list));
    // AUDIT-FIX 2026-07 (3.3): nové naplánování = nový záměr fírnout →
    // smaž případný fired marker, ať dedup blokuje JEN crash-recovery
    // (ne úmyslné přeplánování téhož id).
    await prefs.remove('$kFiredPrefix$id');
    await ExactAlarmScheduler.releaseClaim(prefs, _claimKey(id));

    // ── OPASEK: přesný OS budík na tentýž okamžik ────────────────────────
    final gw = gateway ?? PluginNotificationGateway();
    final spec = _specOf(
      title: title,
      body: alarmBody ?? body,
      channelId: channelId,
      channelName: channelName,
      channelDesc: channelDesc,
      importance: importance,
      vibrate: vibrate,
      payload: ExactAlarmScheduler.payloadWithHistId(histId, payload),
    );
    final armed = await gw.scheduleExact(id, fireAt, spec);
    await ExactAlarmScheduler.setArmed(prefs, id, armed ? fireAt : null);
    debugPrint(
      '[SchedQueue] enqueue id=$id fireAt=$fireAt budík=${armed ? "ANO" : "NE"}',
    );
  }

  /// Zruš naplánovanou notifikaci [id] — z fronty, z OS budíku i z lišty.
  static Future<void> cancel(
    int id, {
    FlutterLocalNotificationsPlugin? plugin,
    NotificationGateway? gateway,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    final list = _read(prefs);
    final before = list.length;
    list.removeWhere((e) => e['id'] == id);
    if (list.length != before) {
      await prefs.setString(kQueueKey, jsonEncode(list));
    }
    // AUDIT-FIX 2026-07 (3.3): zruš i fired marker — id se může znovu použít.
    await prefs.remove('$kFiredPrefix$id');
    await ExactAlarmScheduler.setArmed(prefs, id, null);
    await ExactAlarmScheduler.releaseClaim(prefs, _claimKey(id));
    // N-ALARM: `cancel` v pluginu ruší JAK naplánovaný budík, TAK zobrazenou
    // tile — proto ho voláme vždy, i když volající plugin nepředal.
    final gw = gateway ?? PluginNotificationGateway(plugin);
    await gw.cancel(id);
  }

  /// Byla instance (`id` + `fireAt`) už doručena — ať už budíkem, nebo smyčkou?
  static bool wasFired(SharedPreferences prefs, int id, int fireAtMs) =>
      prefs.getInt('$kFiredPrefix$id') == fireAtMs;

  /// Je [id] už ve frontě přesně na [fireAt]?
  ///
  /// Pro volající, kteří se přeplánovávají opakovaně (např. připomínka tlaku
  /// při každém návratu do popředí) — [enqueue] by jinak pokaždé mazal `fired`
  /// marker a dělal zbytečný platform call.
  static bool isQueuedFor(SharedPreferences prefs, int id, DateTime fireAt) {
    final ms = fireAt.millisecondsSinceEpoch;
    for (final e in _read(prefs)) {
      if ((e['id'] as num?)?.toInt() == id &&
          (e['fireAt'] as num?)?.toInt() == ms) {
        return true;
      }
    }
    return false;
  }

  /// N-ALARM2 (2026-08-24): nasaď budíky, které CHYBÍ — bez background smyčky.
  ///
  /// [enqueue] budík nasazuje, jenže se to nemusí povést a nikdo to pak
  /// nezkontroluje:
  ///   * `scheduleExact` mohl selhat (v tu chvíli chybělo oprávnění na přesné
  ///     alarmy, nebo appka zrovna neměla plugin k dispozici),
  ///   * OEM „uspávač" (Samsung „Sleeping apps", MIUI) alarm zrušil,
  ///   * fronta v prefs přežila obnovu zálohy / výměnu telefonu, ale alarmy
  ///     v AlarmManageru samozřejmě ne.
  /// Do teď to vyšlo najevo AŽ PO termínu — připomínku doručila smyčka, tedy
  /// pozdě. Tahle metoda to řeší PŘED termínem a volá se z míst, o kterých
  /// víme, že proběhnou (start appky, návrat do popředí).
  ///
  /// ⚠️ Sahá VÝHRADNĚ na položky, jejichž `fireAt` je v BUDOUCNU. Na
  /// doručování ani na `fired` markery nesahá vůbec, takže deduplikaci
  /// rozejít nemůže. Přeplánování téhož `id` na TÝŽ okamžik je u AlarmManageru
  /// náhrada (stejný PendingIntent), takže duplicitu nevyrobí ani ve chvíli,
  /// kdy alarm ve skutečnosti pořád žil.
  ///
  /// Vrací počet (pře)nasazených budíků.
  static Future<int> reconcileAlarms(
    SharedPreferences prefs, {
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    final nowMs = (now ?? DateTime.now()).millisecondsSinceEpoch;
    final list = _read(prefs);
    final future = <Map<String, dynamic>>[];
    final vypnute = <Map<String, dynamic>>[];
    for (final e in list) {
      final id = (e['id'] as num?)?.toInt();
      final fireAt = (e['fireAt'] as num?)?.toInt();
      if (id == null || fireAt == null || e['channelId'] is! String) continue;
      if (fireAt <= nowMs) continue; // termín nastal → to je práce `drain()`
      if (isDisabledByPref(prefs, e)) {
        vypnute.add(e); // M49: uživatel připomínky vypnul → nepřenasazovat
        continue;
      }
      future.add(e);
    }
    final gw = gateway ?? PluginNotificationGateway();
    if (vypnute.isNotEmpty) {
      // M49 (Q15 A): vypnutá připomínka nesmí přijít ani budíkem.
      await _persistWithout(prefs, vypnute.map(_key).toSet());
      for (final e in vypnute) {
        final id = (e['id'] as num).toInt();
        await ExactAlarmScheduler.setArmed(prefs, id, null);
        await gw.cancel(id);
      }
    }
    if (future.isEmpty) return 0;

    // `null` = nezjistitelné → chováme se, jako by budík chyběl, a nasadíme
    // ho znovu. Přenasazení je neškodné, mlčení ne.
    final pending = await gw.pendingAlarmIds();

    var rearmed = 0;
    var queueChanged = false;
    for (final e in future) {
      final id = (e['id'] as num).toInt();
      final fireAtMs = (e['fireAt'] as num).toInt();
      final armed = ExactAlarmScheduler.isArmedFor(prefs, id, fireAtMs);
      // ⭐ K3-4 / NEW19: položka ze starého buildu nese akční tlačítka —
      // její OS budík je má „zapečená". Uklidit a budík PŘENASADIT (stejné
      // id = náhrada), jinak by tlačítka přišla ještě jednou.
      final mela = e.remove(legacyActionsKey) != null;
      if (mela) queueChanged = true;
      if (!mela && armed && pending != null && pending.contains(id)) {
        continue; // marker i OS se shodnou → budík sedí
      }
      var histId = e['histId'] as String?;
      if (histId == null || histId.isEmpty) {
        histId = NotificationCenter.newId();
        e['histId'] = histId;
        queueChanged = true;
      }
      final fireAt = DateTime.fromMillisecondsSinceEpoch(fireAtMs);
      final spec = _specFromEntry(
        e,
        ExactAlarmScheduler.payloadWithHistId(histId, e['payload'] as String?),
        proBudik: true,
      );
      final ok = await gw.scheduleExact(id, fireAt, spec);
      await ExactAlarmScheduler.setArmed(prefs, id, ok ? fireAt : null);
      if (ok) rearmed++;
      debugPrint(
        '[SchedQueue] reconcile id=$id fireAt=$fireAt budík=${ok ? "ANO" : "NE"}',
      );
    }
    if (queueChanged) {
      // `e` výš jsou TYTÉŽ mapy jako v `list` (úprava na místě). Vypnuté
      // položky už jsou pryč (`_persistWithout`) — nesmí se vrátit.
      final pryc = vypnute.map(_key).toSet();
      await prefs.setString(
        kQueueKey,
        jsonEncode(list.where((e) => !pryc.contains(_key(e))).toList()),
      );
    }
    return rearmed;
  }

  /// ⭐ V4-A / M49 (Q15 A): je položka vypnutá uživatelskou preferencí
  /// (`enabledPref` = `false`)? Chybějící klíč / hodnota = NE (fail-open).
  static bool isDisabledByPref(
    SharedPreferences prefs,
    Map<String, dynamic> e,
  ) {
    final key = e['enabledPref'];
    if (key is! String || key.isEmpty) return false;
    return prefs.getBool(key) == false;
  }

  /// Zapomeň naplánovanou notifikaci [id] — z fronty i z markerů, ale
  /// **bez sáhnutí na plugin**, takže se NEZAVŘE už zobrazená notifikace.
  ///
  /// Pro úklid po doručení. (Na rozdíl od [cancel], které je pro „tohle už
  /// nechceme" a tile smí zavřít.)
  static Future<void> forget(int id, {SharedPreferences? prefs}) async {
    final p = prefs ?? await SharedPreferences.getInstance();
    await p.reload();
    final list = _read(p);
    final before = list.length;
    list.removeWhere((e) => e['id'] == id);
    if (list.length != before) {
      await p.setString(kQueueKey, jsonEncode(list));
    }
    await ExactAlarmScheduler.setArmed(p, id, null);
    await ExactAlarmScheduler.releaseClaim(p, _claimKey(id));
  }

  static List<Map<String, dynamic>> _read(SharedPreferences prefs) {
    final raw = prefs.getString(kQueueKey);
    if (raw == null || raw.isEmpty) return <Map<String, dynamic>>[];
    try {
      final decoded = jsonDecode(raw) as List<dynamic>;
      return decoded.whereType<Map<String, dynamic>>().toList();
    } catch (_) {
      return <Map<String, dynamic>>[];
    }
  }

  static NotificationSpec _specOf({
    required String title,
    required String body,
    required String channelId,
    required String channelName,
    required String channelDesc,
    required String importance,
    required bool vibrate,
    required String? payload,
  }) {
    // K3-4 / NEW19: případný starý klíč `actions` se ZÁMĚRNĚ nečte.
    return NotificationSpec(
      title: title,
      body: body,
      channelId: channelId,
      channelName: channelName,
      channelDesc: channelDesc,
      importance: importance,
      vibrate: vibrate,
      payload: payload,
    );
  }

  /// [proBudik] = spec pro OS budík ⇒ `alarmBody` (když ho položka má).
  static NotificationSpec _specFromEntry(
    Map<String, dynamic> e,
    String payload, {
    bool proBudik = false,
  }) =>
      _specOf(
        title: e['title'] as String? ?? '',
        body: (proBudik ? e['alarmBody'] as String? : null) ??
            e['body'] as String? ??
            '',
        channelId: e['channelId'] as String,
        channelName: e['channelName'] as String? ?? e['channelId'] as String,
        channelDesc: e['channelDesc'] as String? ?? '',
        importance: e['importance'] as String? ?? 'high',
        vibrate: e['vibrate'] as bool? ?? true,
        payload: payload,
      );

  /// ⭐ V1-E / M46 (D007): doručuje-li se položka o víc než její `lateAfterMs`
  /// po `fireAt` a má uloženou opožděnou variantu textu, vrátí spec s ní.
  /// Jinak vrátí [spec] beze změny. Kanál ani důležitost se NEMĚNÍ.
  static NotificationSpec _lateVariant(
    Map<String, dynamic> e,
    NotificationSpec spec, {
    required int nowMs,
    required int fireAt,
  }) {
    final lateAfterMs = (e['lateAfterMs'] as num?)?.toInt();
    final lateBody = e['lateBody'] as String?;
    if (lateAfterMs == null || lateBody == null || lateBody.isEmpty) {
      return spec;
    }
    if (nowMs - fireAt < lateAfterMs) return spec;
    return NotificationSpec(
      title: (e['lateTitle'] as String?) ?? spec.title,
      body: lateBody,
      channelId: spec.channelId,
      channelName: spec.channelName,
      channelDesc: spec.channelDesc,
      importance: spec.importance,
      vibrate: spec.vibrate,
      payload: spec.payload,
    );
  }

  /// Vystřelí všechny notifikace, kterým nastal čas a které NEDORUČIL budík.
  /// Volá background smyčka (`_bgSyncCGM`) každý cyklus.
  ///
  /// Pořadí kroků (crash-safe, zachováno z AUDIT-FIX 2026-07 3.3):
  ///  1. idempotence — entry s fired markerem (id → fireAt) se přeskočí,
  ///  2. **čekání na budík** — má-li entry nasazený OS budík a od `fireAt`
  ///     neuplynula [ExactAlarmScheduler.fallbackGrace], necháme ji ve frontě,
  ///  3. **důkaz o doručení** — budík, který už NENÍ mezi „pending", notifikaci
  ///     doručil → smyčka jen dopíše historii a mlčí,
  ///  4. **nárok** — cross-isolate claim, aby ji nevystřelily dva isolaty,
  ///  5. ⭐ V1-E / M23: fired marker + odebrání z fronty AŽ PO úspěšném
  ///     `show()`. Výjimka v `show()` ⇒ nárok se uvolní a položka zůstane
  ///     ve frontě na příští cyklus (dřív se zahodila → tiché ztracení).
  ///
  /// Každá z kontrol 2–4 je fail-open: při jakékoli pochybnosti se notifikace
  /// POŠLE. Duplicita je menší zlo než ticho.
  static Future<void> drain(
    SharedPreferences prefs,
    FlutterLocalNotificationsPlugin? plugin, {
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    final gw = gateway ?? PluginNotificationGateway(plugin);
    final nowMs = (now ?? DateTime.now()).millisecondsSinceEpoch;

    // Úklid expirovaných fired markerů (hodnota = fireAt ms). Množina id
    // je malá (fixní připomínky), scan je in-memory → levné.
    for (final key in prefs.getKeys().toList()) {
      if (!key.startsWith(kFiredPrefix)) continue;
      final ts = prefs.getInt(key) ?? 0;
      if (nowMs - ts > _firedMarkerTtl.inMilliseconds) {
        await prefs.remove(key);
      }
    }

    final list = _read(prefs);
    if (list.isEmpty) return;

    // (id, fireAt) položek, které tímhle během MIZÍ z fronty.
    final consumed = <String>{};
    final due = <_DueEntry>[];
    var changed = false;

    for (final e in list) {
      final id = (e['id'] as num?)?.toInt();
      final fireAt = (e['fireAt'] as num?)?.toInt() ?? 0;
      if (id == null || e['channelId'] is! String) {
        changed = true; // vadná entry — zahodit
        consumed.add(_key(e));
        continue;
      }
      if (fireAt > nowMs) continue; // ještě nenastal čas — zůstává

      // 0) ⭐ V4-A / M49 (Q15 A): uživatel tyhle připomínky mezitím vypnul
      //    ⇒ nedoručit, jen zahodit. (Týká se JEN položek s `enabledPref`
      //    — pizza efekt; alarmy glykémie frontou nejdou vůbec.)
      if (isDisabledByPref(prefs, e)) {
        changed = true;
        consumed.add(_key(e));
        await ExactAlarmScheduler.setArmed(prefs, id, null);
        continue;
      }

      // 1) Idempotence: už doručená instance (crash mezi zápisem markeru
      //    a odebráním z fronty) → nefírej podruhé.
      if (prefs.getInt('$kFiredPrefix$id') == fireAt) {
        changed = true;
        consumed.add(_key(e));
        continue;
      }

      // 2) Dej přednost budíku, pokud je na tenhle okamžik nasazený.
      final armed = ExactAlarmScheduler.isArmedFor(prefs, id, fireAt);
      if (armed && nowMs < fireAt + ExactAlarmScheduler.fallbackGrace.inMilliseconds) {
        continue; // zůstává ve frontě, počkáme na budík
      }
      due.add(_DueEntry(e, id, fireAt, armed: armed));
    }

    if (due.isEmpty) {
      if (changed) await _persistWithout(prefs, consumed);
      return;
    }

    // 3) Důkaz o doručení — jediný platform call, a jen když je co ověřovat.
    Set<int>? pending;
    if (due.any((d) => d.armed)) {
      pending = await gw.pendingAlarmIds();
    }

    final toShow = <_DueEntry>[];
    final toRecordOnly = <_DueEntry>[];
    for (final d in due) {
      // 4) Nárok — kdo prohraje, mlčí (doručí vítěz v jiném isolatu).
      final claimed = await ExactAlarmScheduler.tryClaim(
        prefs,
        key: _claimKey(d.id),
        stamp: d.fireAt,
      );
      if (!claimed) {
        debugPrint('[SchedQueue] id=${d.id}: nárok má jiný isolate → mlčím');
        continue;
      }
      if (d.armed && ExactAlarmScheduler.wasDelivered(pending, d.id)) {
        toRecordOnly.add(d); // budík už doručil
      } else {
        toShow.add(d);
      }
    }

    // Uklidit smíme HNED jen vadné a už doručené položky (krok 1) — nic se
    // jimi nezobrazuje, takže nemůžou nic ztratit.
    if (changed) await _persistWithout(prefs, consumed);

    for (final d in [...toShow, ...toRecordOnly]) {
      final histId = d.entry['histId'] as String? ?? NotificationCenter.newId();
      final payload = ExactAlarmScheduler.payloadWithHistId(
        histId,
        d.entry['payload'] as String?,
      );
      final isShow = toShow.contains(d);
      // Doručil-li to budík, do historie patří text BUDÍKU (`alarmBody`).
      var spec = _specFromEntry(d.entry, payload, proBudik: !isShow);
      if (isShow) {
        spec = _lateVariant(d.entry, spec, nowMs: nowMs, fireAt: d.fireAt);
      }
      try {
        if (isShow) {
          // Byl nasazený budík, který (zatím) nedoručil? Zruš ho PŘED
          // zobrazením — jinak by ho OEM mohl pustit se zpožděním a uživatel
          // by tutéž připomínku dostal dvakrát. Pořadí cancel→show je
          // důležité: `cancel` zavírá i zobrazenou tile.
          if (d.armed) {
            await gw.cancel(d.id);
            // V1-E / M23: budík je pryč → marker „nasazeno" pryč HNED. Kdyby
            // show() níž selhalo, příští cyklus by jinak nepřítomnost budíku
            // mezi „pending" vyložil jako „doručil budík" a jen by mlčel.
            await ExactAlarmScheduler.setArmed(prefs, d.id, null);
          }
          await gw.show(d.id, spec);
        } else {
          debugPrint(
            '[SchedQueue] id=${d.id}: doručil budík → jen zápis do historie',
          );
        }
      } catch (err) {
        // ⭐ V1-E / M23: show selhalo → ŽÁDNÝ marker, položka ZŮSTÁVÁ ve
        // frontě, příští cyklus to zkusí znovu. Nárok se uvolní hned.
        debugPrint('[SchedQueue] fire failed → zůstává ve frontě: $err');
        await ExactAlarmScheduler.releaseClaim(prefs, _claimKey(d.id));
        continue;
      }
      try {
        // AŽ PO úspěšném show(): marker „doručeno" + odebrání z fronty.
        await prefs.setInt('$kFiredPrefix${d.id}', d.fireAt);
        await ExactAlarmScheduler.setArmed(prefs, d.id, null);
        await _persistWithout(prefs, <String>{_key(d.entry)});
        // Historie až úplně nakonec — nikdy nezdržuj vystřelení připomínky.
        // (`record` sám nikdy nehází.)
        await NotificationCenter.record(
          id: histId,
          type: spec.channelId,
          title: spec.title,
          body: spec.body,
          payload: payload,
        );
      } catch (err) {
        debugPrint('[SchedQueue] úklid po doručení selhal: $err');
      } finally {
        await ExactAlarmScheduler.releaseClaim(prefs, _claimKey(d.id));
      }
    }
  }

  static String _key(Map<String, dynamic> e) =>
      '${(e['id'] as num?)?.toInt()}@${(e['fireAt'] as num?)?.toInt()}';

  /// Persist fronty **slučováním**: přečti aktuální stav (mohl ho mezitím
  /// změnit jiný isolate) a odeber JEN položky, které jsme zkonzumovali my.
  /// Dřívější „přepiš celou frontu svým `remaining`" by cizí zápis zahodilo.
  static Future<void> _persistWithout(
    SharedPreferences prefs,
    Set<String> consumed,
  ) async {
    final fresh = _read(prefs)..removeWhere((e) => consumed.contains(_key(e)));
    await prefs.setString(kQueueKey, jsonEncode(fresh));
  }
}

class _DueEntry {
  _DueEntry(this.entry, this.id, this.fireAt, {required this.armed});

  final Map<String, dynamic> entry;
  final int id;
  final int fireAt;
  final bool armed;
}
