import 'dart:convert';
import 'dart:developer' as dev;

import 'package:shared_preferences/shared_preferences.dart';

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/post_meal_kanaly.dart'; // U12 / D1
import 'package:mobile/core/services/texty_alarmu.dart'; // U14 / E2

/// Manages local notifications for glucose alerts (hypo/hyper/trend).
class NotificationService {
  final FlutterLocalNotificationsPlugin _plugin;

  // AUDIT-FIX 2026-06 #4: jediný cooldown pro mock vyhodnocení (dřívější
  // per-typ cooldowny žily v duplicitním systému prahů, který byl odstraněn).
  DateTime? _lastMockCheck;

  /// 🧹 R11 (APK 1.48.0): interval mock vyhodnocení (dřív mrtvé nastavení
  /// `alarm_snooze_minutes`, výchozí 15 min). Jen mock CGM, ⛔ produkce.
  static const Duration _mockCheckInterval = Duration(minutes: 15);

  static const _glucoseChannelId = 'glucose_alerts';
  // ⭐ U14 / E2: český název + popis. ⛔ ID a důležitost beze změny.
  static const _glucoseChannelName = 'Glykémie — upozornění';
  static const _glucoseChannelDesc =
      'Upozornění na nízkou a vysokou glykémii';

  // M193: Rescue prompt channel — notifikace při hypo s výzvou k záznamu léčby
  static const _rescueChannelId = 'rescue_prompt';
  static const _rescueChannelName = 'Léčba hypoglykémie';
  static const _rescueChannelDesc = 'Výzva k záznamu léčby při nízké glykémii';
  static const int _rescueNotificationId = 20;

  // M298: Sick day alerts channel — detekce nemoci z Oura dat
  static const _sickDayChannelId = 'sick_day_alerts';
  static const _sickDayChannelName = 'Nemocenský režim';
  static const _sickDayChannelDesc =
      'Upozornění na zvýšenou teplotu / pokles HRV z Oura Ring';
  static const int _sickDayNotificationId = 30;

  // Sprint 11: Post-meal smart check channels. Three separate channels
  // so the user can mute a specific severity without losing the others.
  // ⭐ U12 / D1 A: ID, názvy a důležitost žijí v `post_meal_kanaly.dart`
  // (`post_meal_high` / `post_meal_hypo` / `post_meal_low`), sdíleno s pozadím.
  // Base id — concrete notification id = this + meal_event_id.
  // AUDIT-FIX 2026-07 (3.1): public — BG cesta (BackgroundCgmService) musí
  // používat TENTÝŽ vzorec, jinak vzniknou 2 tile pro totéž jídlo.
  static const int postMealBaseNotificationId = 1000;

  // ⭐ V1-E / C14 — rozhodnutí Q14 A (2026-09-25): upozornění po jídle
  // starší než 30 min od kontroly (kontrola ≈ jídlo + 2 h 45 min) už NENÍ
  // aktuální pokyn. Doručí se jen jako TICHÝ ZÁZNAM bez „Snězte…"/„Zvažte
  // korekci". Stáří se počítá z času JÍDLA (bez migrace, KONTRA X2).
  // ⛔ Živé alarmy low/high (BackgroundCgmService) tudy nejdou — beze změny.
  static const Duration postMealCheckOffset = Duration(hours: 2, minutes: 45);
  static const Duration postMealStaleAfter = Duration(minutes: 30);
  static const _postMealLateChannelId = 'post_meal_late';

  // AUDIT-FIX 2026-07 (3.1): dedup post-meal alertů napříč FG/BG cestou.
  // Server-side ACK (/seen) má okno, kdy /pending vrátí týž řádek oběma
  // cestám → bez lokálního zámku by alert fírnul 2×. Klíč per meal_event
  // s TTL; statické + jen SharedPreferences → volatelné z obou isolatů.
  static const String _postMealDedupPrefix = 'postmeal_notified_';
  static const Duration _postMealDedupTtl = Duration(hours: 24);

  DateTime? _lastRescueNotification;
  DateTime? _lastSickDayNotification;

  NotificationService({
    FlutterLocalNotificationsPlugin? plugin,
  }) : _plugin = plugin ?? FlutterLocalNotificationsPlugin();

  Future<void> init() async {
    const androidSettings =
        AndroidInitializationSettings('@mipmap/ic_launcher');
    const initSettings = InitializationSettings(android: androidSettings);

    await _plugin.initialize(
      initSettings,
      // K3-4 (V4-A): globalni handler KLEPNUTI na notifikaci (akcni
      // tlacitka uz nejsou). Popredi bezi v hlavnim isolatu; pozadi v
      // samostatnem entry-pointu. Oba jen zapisi „kam otevrit" do
      // SharedPreferences; UI (MainScaffold) otevre prislusne misto.
      onDidReceiveNotificationResponse: onNotificationResponse,
      onDidReceiveBackgroundNotificationResponse:
          onBackgroundNotificationResponse,
    );

    // Create notification channel.
    final androidPlugin =
        _plugin.resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin>();
    if (androidPlugin != null) {
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _glucoseChannelId,
          _glucoseChannelName,
          description: _glucoseChannelDesc,
          importance: Importance.high,
        ),
      );
      // M193: Rescue prompt channel
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _rescueChannelId,
          _rescueChannelName,
          description: _rescueChannelDesc,
          importance: Importance.high,
        ),
      );
      // M298: Sick day alerts channel
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _sickDayChannelId,
          _sickDayChannelName,
          description: _sickDayChannelDesc,
          importance: Importance.high,
        ),
      );
      // M310j: Blood pressure reminder channel
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          'bp_reminder',
          // U14 / E2: diakritika v názvu kanálu. ⛔ ID a důležitost beze změny.
          'Připomínky měření tlaku',
          description: 'Pravidelná připomínka měření krevního tlaku',
          importance: Importance.defaultImportance,
        ),
      );
      // I11: docházející inzulín v náplni pera.
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          'insulin_low',
          'Docházející inzulín',
          description:
              'Upozornění když v peru zbývá málo inzulínu',
          importance: Importance.high,
        ),
      );
      // I15: jemná připomínka výměny jehly (nižší důležitost).
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          'insulin_needle',
          'Výměna jehly',
          description:
              'Připomínka výměny jehly podle počtu vpichů',
          importance: Importance.defaultImportance,
        ),
      );
      // N7: denní připomínka aplikace dávky.
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          'insulin_dose_reminder',
          'Připomínka dávky inzulínu',
          description:
              'Denní připomínka aplikace dávky inzulínu',
          importance: Importance.high,
        ),
      );
      // Sprint 11: Post-meal smart check channels.
      // ⭐ U12 / D1 A: definice z JEDNOHO místa (`post_meal_kanaly.dart`),
      // stejné pro popředí i pozadí.
      for (final k in <PostMealKanal>[
        kPostMealKanalHigh,
        kPostMealKanalHypo,
        kPostMealKanalLow,
      ]) {
        await androidPlugin.createNotificationChannel(k.androidKanal);
      }
    }

    dev.log('NotificationService initialized');
  }

  /// AUDIT-FIX 2026-06 #4: MOCK-ONLY vstupní bod (volá jen MockCgmDriver,
  /// v produkci se nikdy nezavolá). Dříve zde žil DRUHÝ, paralelní systém
  /// prahů (secure-storage klíče alarm_*/alert_* s vlastními defaulty),
  /// který produkce ignorovala. Nyní deleguje na JEDINÝ produkční evaluátor
  /// BackgroundCgmService.checkGlucoseAlarm(), takže existuje jen jedna
  /// sada prahů i defaultů (kanonické PrefKeys.notif* klíče).
  ///
  /// Textový trend (enum MockCgmService) se převádí na číselnou rychlost
  /// v mmol/L/min podle hranic v MockCgmService.calculateTrend().
  Future<void> checkGlucoseReading({
    required double value,
    required String trend,
  }) async {
    // Mock stream emituje čtení mnohem častěji než produkční poll (60 s) —
    // omez vyhodnocení pevným intervalem, ať nespamuje. 🧹 R11 (APK 1.48.0):
    // dřív mrtvé nastavení `alarm_snooze_minutes` (žádná obrazovka, výchozí
    // 15 min) ⇒ místní konstanta se stejnou hodnotou.
    if (!_canNotify(_lastMockCheck, _mockCheckInterval)) {
      return;
    }
    _lastMockCheck = DateTime.now();

    final trendMmolPerMin = switch (trend) {
      'risingFast' => 0.25,
      'rising' => 0.1,
      'stable' => 0.0,
      'falling' => -0.1,
      'fallingFast' => -0.25,
      _ => null,
    };
    await BackgroundCgmService.checkGlucoseAlarm(
      value,
      trendMmolPerMin: trendMmolPerMin,
    );
  }

  /// M193 — TRIGGER A: Zobraz notifikaci s výzvou k záznamu léčby hypo.
  /// Cooldown: max 1× za 60 minut (aby se neopakovala při každém CGM čtení).
  /// Kliknutí na notifikaci přinese app do popředí — uživatel vidí červené
  /// tlačítko 🩹 Léčba hypo na dashboardu.
  Future<void> showRescuePrompt({required double cgmValue}) async {
    const cooldown = Duration(hours: 1);
    if (!_canNotify(_lastRescueNotification, cooldown)) return;

    // ⭐ U14 / E1 + E2: tentýž text jako pozadí (vykání, desetinná čárka).
    final text = TextyAlarmu.zachrannaVyzva(value: cgmValue);
    final title = text.title;
    final body = text.body;

    // N-READ (2026-08): rozbalitelný text + histId do payloadu + historie.
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'rescue_prompt'},
    );
    final androidDetails = AndroidNotificationDetails(
      _rescueChannelId,
      _rescueChannelName,
      channelDescription: _rescueChannelDesc,
      importance: Importance.high,
      priority: Priority.high,
      enableVibration: true,
      styleInformation: NotificationCenter.bigText(title, body),
    );
    final details = NotificationDetails(android: androidDetails);

    await _plugin.show(
      _rescueNotificationId,
      title,
      body,
      details,
      payload: payload,
    );
    _lastRescueNotification = DateTime.now();
    await NotificationCenter.record(
      id: histId,
      type: _rescueChannelId,
      title: title,
      body: body,
      payload: payload,
    );
    dev.log('RescuePrompt shown for CGM $cgmValue');
  }

  /// M298: Sick day alert from Oura nocturnal biometrics.
  /// Cooldown: max 1× za 12 hodin.
  Future<void> showSickDayAlert({
    required String severity,
    required String message,
  }) async {
    const cooldown = Duration(hours: 12);
    if (!_canNotify(_lastSickDayNotification, cooldown)) return;

    final icon = severity == 'urgent'
        ? '🔴'
        : severity == 'alert'
            ? '🟠'
            : '🌡️';
    final title = severity == 'urgent'
        ? '$icon Pravděpodobně nemoc — zvýšená opatrnost!'
        : severity == 'alert'
            ? '$icon Zvýšená teplota — možná začínající nemoc'
            : '$icon Tělo pod zátěží — sledujte CGM';

    // N-READ (2026-08): rozbalitelný text + histId do payloadu + historie.
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'sick_day'},
    );
    final androidDetails = AndroidNotificationDetails(
      _sickDayChannelId,
      _sickDayChannelName,
      channelDescription: _sickDayChannelDesc,
      importance: Importance.high,
      priority: Priority.high,
      enableVibration: true,
      styleInformation: NotificationCenter.bigText(title, message),
    );
    final details = NotificationDetails(android: androidDetails);

    await _plugin.show(
      _sickDayNotificationId,
      title,
      message,
      details,
      payload: payload,
    );
    _lastSickDayNotification = DateTime.now();
    await NotificationCenter.record(
      id: histId,
      type: _sickDayChannelId,
      title: title,
      body: message,
      payload: payload,
    );
    dev.log('SickDayAlert shown: $severity — $message');
  }

  /// Sprint 11: surface a post-meal alert flagged by the backend. Channel
  /// selection follows ``alertLevel`` so the user's per-channel mute
  /// survives; notification id is derived from ``mealEventId`` so a second
  /// poll for the same meal does not duplicate the tile.
  /// Vrací `true`, pokud tato (foreground) cesta alert SKUTEČNĚ zobrazila,
  /// `false` při dedup-skipu (už ho zobrazil background loop). Volající
  /// (PostMealCheckService) podle toho zaloguje notifikaci jen JEDNOU
  /// (V1-log fix, audit 2026-07) — dedup gate = jediný zdroj pravdy o tom,
  /// která cesta alert zobrazila.
  ///
  /// ⭐ V1-E / C14 (Q14 A): alert starší než [postMealCheckOffset] +
  /// [postMealStaleAfter] od jídla jde jako TICHÝ záznam (kanál s nízkou
  /// důležitostí, bez zvuku a vibrace) s textem bez pokynu jíst / korigovat.
  Future<bool> showPostMealAlert({
    required int mealEventId,
    required String mealName,
    required String alertLevel, // "high" | "hypo" | "low"
    required double cgmAtCheck,
    double? linkedDoseTotalU,
    DateTime? mealTimestamp,
  }) async {
    // AUDIT-FIX 2026-07 (3.1): dedup s BG cestou — reload kvůli zápisům
    // z background isolatu; pokud už týž alert zobrazil BG loop
    // (BackgroundCgmService), nefírej ho podruhé.
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    if (!await tryMarkPostMealNotified(prefs, mealEventId)) {
      dev.log('PostMealAlert dedup skip (event $mealEventId)');
      return false;
    }
    // ⭐ U12 / D1 A: kanál podle úrovně ze sdíleného helperu (totéž pozadí).
    final kanal = postMealKanal(alertLevel);
    final channelId = kanal.id;

    final text = buildPostMealAlertText(
      mealName: mealName,
      alertLevel: alertLevel,
      cgmAtCheck: cgmAtCheck,
      linkedDoseTotalU: linkedDoseTotalU,
      mealTimestamp: mealTimestamp,
      now: DateTime.now(),
    );
    final title = text.title;
    final body = text.body;

    // N-READ (2026-08): rozbalitelný text + histId do payloadu + historie.
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{
        'kind': 'post_meal',
        'mealEventId': mealEventId,
      },
    );
    // V1-E / C14: starý alert = tichý záznam na vlastním kanálu s nízkou
    // důležitostí (Android řídí zvuk podle KANÁLU, ne podle notifikace).
    final androidDetails = text.isStale
        ? AndroidNotificationDetails(
            _postMealLateChannelId,
            'Po j\u00EDdle \u2014 opo\u017Ed\u011Bn\u00E9 z\u00E1znamy', // TODO l10n
            channelDescription:
                'Tich\u00E9 z\u00E1znamy kontrol po j\u00EDdle, kter\u00E9 dorazily opo\u017Ed\u011Bn\u011B', // TODO l10n
            importance: Importance.low,
            priority: Priority.low,
            playSound: false,
            enableVibration: false,
            styleInformation: NotificationCenter.bigText(title, body),
          )
        : AndroidNotificationDetails(
            channelId,
            kanal.nazev,
            channelDescription: kanal.popis,
            importance: kanal.importance,
            priority: kanal.priority,
            enableVibration: kanal.vibrace,
            styleInformation: NotificationCenter.bigText(title, body),
          );
    final details = NotificationDetails(android: androidDetails);

    await _plugin.show(
      postMealBaseNotificationId + mealEventId,
      title,
      body,
      details,
      payload: payload,
    );
    await NotificationCenter.record(
      id: histId,
      type: text.isStale ? _postMealLateChannelId : channelId,
      title: title,
      body: body,
      payload: payload,
    );
    dev.log(
      'PostMealAlert shown: level=$alertLevel cgm=$cgmAtCheck '
      'meal="$mealName" (event $mealEventId) stale=${text.isStale}',
    );
    return true;
  }

  /// ⭐ V1-E / C14 (Q14 A): je alert po jídle už STARÝ (víc než 30 min po
  /// kontrole, kontrola ≈ jídlo + 2 h 45 min)?
  ///
  /// Bez času jídla stáří neznáme → `false` (chování beze změny; alert se
  /// neztiší kvůli chybějícímu údaji — DK5/DK11).
  static bool isPostMealAlertStale({
    required DateTime? mealTimestamp,
    required DateTime now,
  }) {
    if (mealTimestamp == null) return false;
    final limit = mealTimestamp.add(postMealCheckOffset + postMealStaleAfter);
    return now.isAfter(limit);
  }

  /// Čistý renderer textu upozornění po jídle (kvůli testům bez pluginu).
  ///
  /// * čerstvé → přesně dosavadní texty (včetně „Snězte záchranné sacharidy"
  ///   a „Zvažte korekci"),
  /// * staré ([isPostMealAlertStale]) → tichý záznam typu „předevčírem 12:00
  ///   po jídle Oběd: kontrola ukázala CGM 3,1 mmol/L" ⛔ bez pokynu jíst
  ///   či korigovat.
  static PostMealAlertText buildPostMealAlertText({
    required String mealName,
    required String alertLevel,
    required double cgmAtCheck,
    double? linkedDoseTotalU,
    DateTime? mealTimestamp,
    required DateTime now,
  }) {
    // 🔢 N10 kolo 3 (31. 10. 2026): text je jen česky (TODO l10n) ⇒ desetinná
    // ČÁRKA jako `alarmMmol` (starý záznam níž ji měl už dřív). ⛔ Jen formát
    // čísla — hodnoty, zaokrouhlení, podmínky ani doručení beze změny.
    final doseTxt = linkedDoseTotalU != null
        ? '${linkedDoseTotalU.toStringAsFixed(1).replaceAll('.', ',')} U'
        : '?';
    final cgmTxt = cgmAtCheck.toStringAsFixed(1).replaceAll('.', ',');

    if (isPostMealAlertStale(mealTimestamp: mealTimestamp, now: now)) {
      final meal = mealTimestamp!.toLocal();
      final nowLocal = now.toLocal();
      final hhmm = '${meal.hour.toString().padLeft(2, '0')}:'
          '${meal.minute.toString().padLeft(2, '0')}';
      final days = DateTime(nowLocal.year, nowLocal.month, nowLocal.day)
          .difference(DateTime(meal.year, meal.month, meal.day))
          .inDays;
      final String dayTxt;
      if (days <= 0) {
        dayTxt = 'dnes';
      } else if (days == 1) {
        dayTxt = 'v\u010Dera';
      } else if (days == 2) {
        dayTxt = 'p\u0159edev\u010D\u00EDrem';
      } else {
        dayTxt = '${meal.day}. ${meal.month}.';
      }
      final String levelTxt;
      switch (alertLevel) {
        case 'hypo':
          levelTxt = 'hypo';
          break;
        case 'low':
          levelTxt = 'n\u00EDzk\u00E1';
          break;
        default:
          levelTxt = 'vysok\u00E1';
          break;
      }
      final cgmComma = cgmTxt.replaceAll('.', ',');
      // TODO l10n
      return PostMealAlertText(
        title: '\u2139\uFE0F Z\u00E1znam: po $mealName CGM $cgmComma '
            '($levelTxt)',
        body: '$dayTxt $hhmm po j\u00EDdle $mealName: kontrola uk\u00E1zala '
            'CGM $cgmComma mmol/L (d\u00E1vka $doseTxt). '
            'Upozorn\u011Bn\u00ED dorazilo opo\u017Ed\u011Bn\u011B \u2014 jen '
            'z\u00E1znam, NEJDE o aktu\u00E1ln\u00ED stav.',
        isStale: true,
      );
    }

    final hoursAgo = mealTimestamp != null
        ? now.difference(mealTimestamp).inMinutes / 60.0
        : 2.0;
    final hoursTxt = hoursAgo
        .toStringAsFixed(hoursAgo >= 10 ? 0 : 1)
        .replaceAll('.', ','); // 🔢 N10 kolo 3

    final String emoji;
    final String title;
    final String body;
    switch (alertLevel) {
      case 'hypo':
        emoji = '\uD83D\uDD34';
        title = '$emoji CGM $cgmTxt \u2014 hypo po $mealName!';
        body =
            'Dali jste $doseTxt. Sn\u011Bzte z\u00E1chrann\u00E9 sacharidy.';
        break;
      case 'low':
        emoji = '\u26A0\uFE0F';
        title =
            '$emoji CGM $cgmTxt \u2014 kles\u00E1 po $mealName';
        body = 'Dali jste $doseTxt. Sledujte trend.';
        break;
      case 'high':
      default:
        emoji = '\uD83D\uDCC8';
        title =
            '$emoji CGM $cgmTxt \u2014 ${hoursTxt}h po $mealName';
        body =
            'Dali jste $doseTxt. CGM st\u00E1le nad 10. Zva\u017Ete korekci.';
        break;
    }
    return PostMealAlertText(title: title, body: body, isStale: false);
  }

  /// AUDIT-FIX 2026-07 (3.1): vrátí true, pokud alert pro [mealEventId]
  /// ještě nebyl zobrazen, a zároveň ho označí jako zobrazený (write-ahead
  /// PŘED show()). Klíče starší než TTL uklidí. Volá FG cesta
  /// (showPostMealAlert) i BG loop (BackgroundCgmService._bgSyncCGM).
  static Future<bool> tryMarkPostMealNotified(
    SharedPreferences prefs,
    int mealEventId,
  ) async {
    final now = DateTime.now().millisecondsSinceEpoch;
    final ttlMs = _postMealDedupTtl.inMilliseconds;
    // Úklid expirovaných klíčů (jednotky jídel denně → levné).
    for (final key in prefs.getKeys().toList()) {
      if (!key.startsWith(_postMealDedupPrefix)) continue;
      final ts = prefs.getInt(key) ?? 0;
      if (now - ts > ttlMs) {
        await prefs.remove(key);
      }
    }
    final key = '$_postMealDedupPrefix$mealEventId';
    final ts = prefs.getInt(key);
    if (ts != null && now - ts <= ttlMs) {
      return false; // už zobrazeno druhou cestou
    }
    await prefs.setInt(key, now);
    return true;
  }

  bool _canNotify(DateTime? lastNotification, Duration snooze) {
    if (lastNotification == null) return true;
    return DateTime.now().difference(lastNotification) >= snooze;
  }

  // AUDIT-FIX 2026-06 #4: privátní _showNotification odstraněn — glukózové
  // notifikace nyní zobrazuje výhradně BackgroundCgmService (jeden zdroj).
}


/// ⭐ V1-E / C14: výsledek [NotificationService.buildPostMealAlertText].
class PostMealAlertText {
  const PostMealAlertText({
    required this.title,
    required this.body,
    required this.isStale,
  });

  final String title;
  final String body;

  /// `true` = starý alert (Q14 A) → tichý záznam bez pokynu.
  final bool isStale;
}

// ── Globální handler klepnutí na notifikaci ──────────────────────────
//
// ⭐ K3-4 / NEW19 (V4-A, 26. 9. 2026) — 🗣️ majitel: „odstraň všechna
// tlačítka … ať mě prostě notifikace pošle do appky, případně do appky na
// příslušné relevantní místo, kde akce mohu provést… ať je to jednoznačné."
//
// Notifikace od V4-A NEMAJÍ akční tlačítka („Uložit dávku / Načíst přes NFC /
// Odložit", „Vyměnil jsem náplň / Odložit 19:00 / Odložit zítra", „Vyměnil
// jsem jehlu / Odložit zítra"). Klepnutí na notifikaci si zapamatuje histId
// + payload a UI (MainScaffold) otevře příslušné místo (zápis dávky / NFC
// sken / obrazovka per), u ostatních notifikací dialog s plným textem.
//
// ⛔ Tlačítko na STARÉ tile (doručené buildem před V4-A) se NEPROVEDE —
// žádný zápis `insulin_dose_pending_save` ani `insulin_*_pending_action_*`,
// tedy žádná tichá dávka ani vynulovaná náplň. Bere se jako klepnutí na
// notifikaci (appka otevře příslušné místo, pokud se otevře). Staré příznaky
// uklízí `InsulinDoseReminderService.checkPendingOnStartup` a
// `InsulinCartridgeReminderService.checkPendingOnStartup`.
// ⭐ V4-OPRAVY: a uživatel se to DOZVÍ (informace hned z handleru, jinak
// při dalším otevření) — dřív si myslel, že dávku uložil (DK11).
//
// Handler běží i v background isolatu → NESMÍ sahat na Drift / getIt.

/// Popředí — volá se v hlavním isolatu.
@pragma('vm:entry-point')
void onNotificationResponse(NotificationResponse response) {
  handleNotificationTap(response.payload, actionId: response.actionId);
}

/// Pozadí (appka zabitá) — MUSÍ být top-level + vm:entry-point.
@pragma('vm:entry-point')
void onBackgroundNotificationResponse(NotificationResponse response) {
  handleNotificationTap(response.payload, actionId: response.actionId);
}

/// Jádro handleru (veřejné kvůli testu K3-4 — bez pluginu).
///
/// Klepnutí (i tlačítko staré tile) se zapamatuje jako klepnutí na tělo
/// notifikace. ⭐ V4-OPRAVY (revize V4, nález 1): tlačítko STARÉ tile
/// („Uložit dávku", „Vyměnil jsem náplň / jehlu" — `opensUi:false`, appka
/// se neotevře) navíc ⛔ nesmí zmizet potichu: ⛔ nic se neprovede, ale
/// uživatel HNED dostane informaci „…se NEULOŽILA / NEZAPSALA", případně
/// při dalším otevření appky ([_zpracujStareTlacitko]). Staré „Odložit"
/// připomínky dávky = připomínka o 1 h od stisku (jako dřív).
///
/// [gateway] a [now] jsou testovací švy (v produkci plugin a „teď").
Future<void> handleNotificationTap(
  String? payloadRaw, {
  String? actionId,
  NotificationGateway? gateway,
  DateTime? now,
}) async {
  dev.log('[Notif] tap action=$actionId payload=$payloadRaw');
  if (payloadRaw == null || payloadRaw.isEmpty) return;
  Map<String, dynamic>? payload;
  try {
    final decoded = jsonDecode(payloadRaw);
    if (decoded is Map<String, dynamic>) payload = decoded;
  } catch (_) {
    // nevalidní JSON ⇒ jako dřív nic
  }
  if (payload == null) return;
  final prefs = await SharedPreferences.getInstance();
  await NotificationCenter.markPendingOpen(
    prefs,
    NotificationCenter.histIdFromPayload(payloadRaw),
    payload: payloadRaw,
  );
  if (actionId == null || actionId.isEmpty) return;
  try {
    await _zpracujStareTlacitko(
      prefs,
      payload,
      actionId,
      gateway: gateway ?? PluginNotificationGateway(),
      now: now,
    );
  } catch (e) {
    // ⛔ Handler nesmí spadnout; příznak (pokud se zapsal) dožene úklid.
    dev.log('[Notif] staré tlačítko $actionId: $e');
  }
}

/// ⭐ V4-OPRAVY: tlačítko na STARÉ tile (build před V4-A). Běží i v
/// background isolatu ⇒ ⛔ žádný Drift / GetIt (jen prefs + brána).
Future<void> _zpracujStareTlacitko(
  SharedPreferences prefs,
  Map<String, dynamic> payload,
  String actionId, {
  required NotificationGateway gateway,
  DateTime? now,
}) async {
  final kind = payload['kind'];
  final penRaw = payload['penId'];
  final penId = penRaw is String ? penRaw : '';
  if (kind == 'insulin_dose' &&
      (actionId == InsulinDoseReminderService.staraAkceUlozit ||
          actionId == InsulinDoseReminderService.staraAkceOdlozit)) {
    await InsulinDoseReminderService.zaznamenatStareTlacitko(
      prefs,
      actionId,
      gateway: gateway,
      now: now,
    );
  } else if (kind == 'insulin_low' &&
      actionId == InsulinCartridgeReminderService.staraAkceNaplnVymenena) {
    await InsulinCartridgeReminderService.zaznamenatStareTlacitko(
      prefs,
      penId: penId,
      jehla: false,
      gateway: gateway,
      now: now,
    );
  } else if (kind == 'insulin_needle' &&
      actionId == InsulinCartridgeReminderService.staraAkceJehlaVymenena) {
    await InsulinCartridgeReminderService.zaznamenatStareTlacitko(
      prefs,
      penId: penId,
      jehla: true,
      gateway: gateway,
      now: now,
    );
  }
}
