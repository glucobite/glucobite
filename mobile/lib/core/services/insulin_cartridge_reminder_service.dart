import 'dart:developer' as dev;

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';

/// I11: Notifikace „dochází inzulín v náplni pera" — per pero.
///
/// Vzor: [PizzaEffectReminderService] + [BpReminderService] (cooldown přes
/// SharedPreferences, checkPendingOnStartup).
///
/// ⭐ K3-4 / NEW19 (V4-A, 26. 9. 2026): notifikace NEMAJÍ akční tlačítka
/// („Vyměnil jsem náplň / Odložit 19:00 / Odložit zítra", „Vyměnil jsem jehlu
/// / Odložit zítra" pryč). Klepnutí otevře obrazovku per, kde je „Vyměnil jsem
/// náplň" i „Vyměnil jsem jehlu" (dialog pera; ověřeno — obojí nuluje
/// počítadlo). Připomínka sama zůstává (K2-7): náplň po cooldownu 12 h, jehla
/// 24 h, dokud se nevymění.
class InsulinCartridgeReminderService {
  InsulinCartridgeReminderService({
    required UserSettingsService settings,
    required InsulinCartridgeService cartridge,
    FlutterLocalNotificationsPlugin? plugin,
    NotificationGateway? gateway,
  })  : _settings = settings,
        _cartridge = cartridge,
        _gateway = gateway ?? PluginNotificationGateway(plugin);

  final UserSettingsService _settings;
  final InsulinCartridgeService _cartridge;

  /// Brána k pluginu (v testech podvrh). Obsah notifikací jde přes
  /// [NotificationSpec] ⇒ bez akčních tlačítek už z principu.
  final NotificationGateway _gateway;

  /// ⛔ K3-4: prefixy STARÝCH příznaků tlačítek (zapisoval je handler do V4-A).
  /// Dnes se jen uklízí ([uklidStarychAkci]) — ⛔ nic z nich se neprovede.
  static const String legacyLowActionPrefix = 'insulin_low_pending_action_';
  static const String legacyNeedleActionPrefix =
      'insulin_needle_pending_action_';

  /// ⭐ V4-OPRAVY (revize V4, nález 1): stisk „Vyměnil jsem náplň / jehlu"
  /// na STARÉ tile PO aktualizaci (hodnota = čas stisku v ms). Zapisuje ho
  /// handler klepnutí ([zaznamenatStareTlacitko]) dřív, než zkusí ukázat
  /// informaci „výměna se NEZAPSALA"; po úspěšném zobrazení se smaže, jinak
  /// ji ukáže [uklidStarychAkci] při dalším otevření. ⛔ Nic se neprovede.
  static const String stareVymenaNaplnPrefix = 'insulin_low_nezapsana_vymena_';
  static const String stareVymenaJehlaPrefix =
      'insulin_needle_nezapsana_vymena_';

  /// V4-OPRAVY: `actionId` tlačítek „vyměnil jsem" STARÉ tile (před V4-A).
  /// „Odložit" (`snooze_evening`, `snooze_tomorrow`,
  /// `needle_snooze_tomorrow`) se jen ignoruje ⇒ upozornění přijde dřív,
  /// ne později (nic se neztiší).
  static const String staraAkceNaplnVymenena = 'cartridge_changed';
  static const String staraAkceJehlaVymenena = 'needle_changed';

  /// ⭐ V4-OPRAVY (revize V4, nález 7): informace „výměna se NEZAPSALA" má
  /// VLASTNÍ ID. Dřív šla na [notifIdFor] (= „Dochází…") a hned v tomtéž
  /// `checkPendingOnStartup` ji přepsal `evaluateAfterDose` (zůstala jen
  /// v historii). 7000+ je volné pásmo (7001–7006 série dávky, 7010 a 7013
  /// informace dávky).
  static const int infoNaplnNotifId = 7011;
  static const int infoJehlaNotifId = 7012;

  static const String channelId = 'insulin_low';
  static const String channelName = 'Docházející inzulín';
  static const String channelDesc =
      'Upozornění když v peru zbývá málo inzulínu';

  // I15: jemné upozornění na výměnu jehly (vlastní kanál, nižší důležitost).
  static const String needleChannelId = 'insulin_needle';
  static const String needleChannelName = 'Výměna jehly';
  static const String needleChannelDesc =
      'Připomínka výměny jehly podle počtu vpichů';

  /// Cooldown mezi opakovanými upozorněními téhož pera.
  static const Duration _cooldown = Duration(hours: 12);

  /// I15: jehla není urgentní → delší cooldown (1× denně stačí).
  static const Duration _needleCooldown = Duration(hours: 24);

  /// Stabilní notif ID per pero (analogie post-meal 1000 + id).
  static int notifIdFor(String penId) => 4000 + (penId.hashCode % 1000).abs();

  /// I15: stabilní notif ID jehly per pero (jiný rozsah než náplň).
  static int notifIdForNeedle(String penId) =>
      5000 + (penId.hashCode % 1000).abs();

  // ── Vyhodnocení prahu (volá se po odečtu dávky) ───────────────────────
  /// Po odečtu dávky zkontroluj, zda náplň klesla na/pod práh a (s respektem
  /// k cooldownu/snooze) naplánuj notifikaci. [pen] je už aktualizovaný stav.
  Future<void> evaluateAfterDose(PenConfig pen) async {
    if (!pen.trackingEnabled) return;
    final remaining = pen.cartridgeRemainingU;
    final threshold = pen.lowThresholdU ?? InsulinCartridgeService.defaultThresholdU;
    if (remaining == null) return;
    if (remaining > threshold) return; // ještě je dost

    final prefs = await SharedPreferences.getInstance();

    // Snooze stále aktivní?
    final snoozeUntil = prefs.getInt('insulin_low_snooze_${pen.penId}');
    final nowMs = DateTime.now().millisecondsSinceEpoch;
    if (snoozeUntil != null && nowMs < snoozeUntil) return;

    // Cooldown — neblikej při každé dávce.
    final last = prefs.getInt('insulin_low_last_notif_${pen.penId}');
    if (last != null &&
        DateTime.now().difference(
                DateTime.fromMillisecondsSinceEpoch(last),) <
            _cooldown) {
      return;
    }

    await _show(pen);
  }

  // ── I15: Vyhodnocení jehly (volá se po odečtu/inkrementu) ─────────────
  /// Po dávce zkontroluj, zda počet vpichů dosáhl limitu a (s respektem
  /// k cooldownu/snooze) ukaž jemné upozornění. [pen] je už aktualizovaný.
  Future<void> evaluateNeedleAfterDose(PenConfig pen) async {
    if (!pen.needleTrackingEnabled) return;
    final max = pen.needleMaxInjections ??
        InsulinCartridgeService.defaultNeedleMaxInjections;
    if (pen.needleInjectionCount < max) return; // ještě je čas

    final prefs = await SharedPreferences.getInstance();

    // Snooze stále aktivní?
    final snoozeUntil = prefs.getInt('insulin_needle_snooze_${pen.penId}');
    final nowMs = DateTime.now().millisecondsSinceEpoch;
    if (snoozeUntil != null && nowMs < snoozeUntil) return;

    // Cooldown — neblikej při každé dávce.
    final last = prefs.getInt('insulin_needle_last_notif_${pen.penId}');
    if (last != null &&
        DateTime.now().difference(
                DateTime.fromMillisecondsSinceEpoch(last),) <
            _needleCooldown) {
      return;
    }

    await _showNeedle(pen);
  }

  // ── Vlastní notifikace ────────────────────────────────────────────────
  Future<void> _show(PenConfig pen) async {
    final remaining = pen.cartridgeRemainingU ?? 0;
    final typeLabel = pen.insulinType == 'long' ? 'pomalý' : 'rychlý';

    // Projekce „dávek" (jen informativní, schovat při málo datech).
    String dosesTxt = '';
    try {
      final avgDose = await _cartridge.averageDoseU(pen.insulinType);
      if (avgDose > 0) {
        final doses = (remaining / avgDose).floor();
        dosesTxt = '~$doses dávek (';
      }
    } catch (_) {
      dosesTxt = '';
    }

    final title = '🛢 Dochází ${pen.name} ($typeLabel inzulín)';
    final body = dosesTxt.isNotEmpty
        ? 'Zbývá vám jen $dosesTxt${remaining.toStringAsFixed(0)} U). '
            'Vezměte si k peru novou náplň, až někam půjdete.'
        : 'Zbývá vám jen ${remaining.toStringAsFixed(0)} U. '
            'Vezměte si k peru novou náplň, až někam půjdete.';

    // N-READ (2026-08): `kind`/`penId` MUSÍ zůstat — K3-4: podle nich
    // klepnutí otevře obrazovku per. + histId + rozbalitelný text + historie.
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'insulin_low', 'penId': pen.penId},
    );

    try {
      // K3-4: kanál, důležitost (high) i vibrace beze změny, jen BEZ tlačítek.
      await _gateway.show(
        notifIdFor(pen.penId),
        NotificationSpec(
          title: title,
          body: body,
          channelId: channelId,
          channelName: channelName,
          channelDesc: channelDesc,
          payload: payload,
        ),
      );
      await NotificationCenter.record(
        id: histId,
        type: channelId,
        title: title,
        body: body,
        payload: payload,
      );
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(
        'insulin_low_last_notif_${pen.penId}',
        DateTime.now().millisecondsSinceEpoch,
      );
      dev.log('[Cartridge] low notif shown for ${pen.name} ($remaining U)');
    } catch (e) {
      dev.log('[Cartridge] low notif failed: $e');
    }
  }

  // K3-4 (V4-A): „Odložit 19:00 / zítra" (`_snooze` přes frontu) ZRUŠENO
  // spolu s tlačítky. Už naplánované odložení z dřívějška ve frontě doběhne
  // (bez tlačítek) — nebo ho zruší [resetForPen] po výměně náplně.

  /// Reset stavu po výměně náplně / ruční korekci nad práh.
  ///
  /// ⭐ M54 (patch balíku 14): rušit přes FRONTU, ne jen plugin — dřív
  /// odložené upozornění („Zbývá vám jen 10 U") ve frontě zůstalo a smyčka
  /// ho doručila i PO výměně náplně.
  Future<void> resetForPen(String penId) async {
    await ScheduledNotificationQueue.cancel(
      notifIdFor(penId),
      gateway: _gateway,
    );
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('insulin_low_last_notif_$penId');
    await prefs.remove('insulin_low_snooze_$penId');
    await prefs.remove('insulin_low_pending_action_$penId');
  }

  // ── I15: Jemná notifikace „zvaž výměnu jehly" ─────────────────────────
  Future<void> _showNeedle(PenConfig pen) async {
    final count = pen.needleInjectionCount;
    final max = pen.needleMaxInjections ??
        InsulinCartridgeService.defaultNeedleMaxInjections;

    final l = await l10nProNotifikace();
    final title = l.needleReminderTitle;
    final body = l.needleReminderBody(pen.name, '$count', '$max');

    // N-READ (2026-08): `kind`/`penId` MUSÍ zůstat — K3-4: klepnutí ⇒
    // obrazovka per („Vyměnil jsem jehlu").
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'insulin_needle', 'penId': pen.penId},
    );

    try {
      // Jemné: nižší důležitost, bez vibrací (beze změny), K3-4 bez tlačítek.
      await _gateway.show(
        notifIdForNeedle(pen.penId),
        NotificationSpec(
          title: title,
          body: body,
          channelId: needleChannelId,
          channelName: needleChannelName,
          channelDesc: needleChannelDesc,
          importance: 'default',
          vibrate: false,
          payload: payload,
        ),
      );
      await NotificationCenter.record(
        id: histId,
        type: needleChannelId,
        title: title,
        body: body,
        payload: payload,
      );
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(
        'insulin_needle_last_notif_${pen.penId}',
        DateTime.now().millisecondsSinceEpoch,
      );
      dev.log('[Needle] notif shown for ${pen.name} ($count/$max)');
    } catch (e) {
      dev.log('[Needle] notif failed: $e');
    }
  }

  /// I15: Reset stavu notifikace jehly po výměně jehly.
  Future<void> resetNeedleForPen(String penId) async {
    // M54: stejně jako u náplně přes frontu (patch balíku 14).
    await ScheduledNotificationQueue.cancel(
      notifIdForNeedle(penId),
      gateway: _gateway,
    );
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('insulin_needle_last_notif_$penId');
    await prefs.remove('insulin_needle_snooze_$penId');
    await prefs.remove('insulin_needle_pending_action_$penId');
  }

  // ── Dorovnání při startu / foreground ─────────────────────────────────
  /// Při startu / návratu do popředí: uklid starých příznaků tlačítek
  /// ([uklidStarychAkci]) a přepočet stavu prahu (připomínky dál chodí).
  Future<void> checkPendingOnStartup() async {
    final prefs = await SharedPreferences.getInstance();
    final pens = await _settings.getPenConfigs();

    await uklidStarychAkci(prefs, gateway: _gateway, pens: pens);

    for (final pen in pens) {
      if (!pen.trackingEnabled) continue;
      final remaining = pen.cartridgeRemainingU;
      final threshold =
          pen.lowThresholdU ?? InsulinCartridgeService.defaultThresholdU;
      if (remaining == null) continue;

      // 2) Pokud je nad prahem, nech klid + uklid snooze.
      if (remaining > threshold) {
        await prefs.remove('insulin_low_snooze_${pen.penId}');
        continue;
      }

      // 3) Pod prahem — respektuj (dříve nastavené) snooze, jinak dožeň.
      final snoozeUntil = prefs.getInt('insulin_low_snooze_${pen.penId}');
      final nowMs = DateTime.now().millisecondsSinceEpoch;
      if (snoozeUntil != null && nowMs < snoozeUntil) continue;
      await evaluateAfterDose(pen);
    }

    // I15: samostatná smyčka pro jehlu.
    for (final pen in pens) {
      if (!pen.needleTrackingEnabled) continue;
      final max = pen.needleMaxInjections ??
          InsulinCartridgeService.defaultNeedleMaxInjections;

      // 2) Pod limitem → klid + uklid snooze.
      if (pen.needleInjectionCount < max) {
        await prefs.remove('insulin_needle_snooze_${pen.penId}');
        continue;
      }

      // 3) Na/nad limitem — respektuj snooze, jinak dožeň jemné upozornění.
      final snoozeUntil = prefs.getInt('insulin_needle_snooze_${pen.penId}');
      final nowMs = DateTime.now().millisecondsSinceEpoch;
      if (snoozeUntil != null && nowMs < snoozeUntil) continue;
      await evaluateNeedleAfterDose(pen);
    }
  }

  /// ⭐ V4-OPRAVY (revize V4, nález 1): stisk „Vyměnil jsem náplň / jehlu"
  /// na STARÉ tile po aktualizaci. Volá handler klepnutí — i v background
  /// isolatu ⇒ ⛔ žádný Drift / GetIt. ⛔ Náplň ani jehla se NENULUJÍ.
  /// Nejdřív trvalý příznak (nic nezmizí), pak hned informace „výměna se
  /// NEZAPSALA — potvrď ji na obrazovce per"; úspěch příznak smaže.
  static Future<void> zaznamenatStareTlacitko(
    SharedPreferences prefs, {
    required String penId,
    required bool jehla,
    required NotificationGateway gateway,
    DateTime? now,
  }) async {
    if (penId.isEmpty) return;
    final key =
        '${jehla ? stareVymenaJehlaPrefix : stareVymenaNaplnPrefix}$penId';
    await prefs.setInt(key, (now ?? DateTime.now()).millisecondsSinceEpoch);
    final ukazano = await _ukazInfoNezapsano(
      gateway,
      penId: penId,
      isLow: !jehla,
    );
    if (ukazano) await prefs.remove(key);
  }

  /// Informace „výměna náplně / jehly se NEZAPSALA" (vlastní ID
  /// [infoNaplnNotifId] / [infoJehlaNotifId]). `true` = brána ji přijala.
  /// ⛔ Nikdy nehází.
  static Future<bool> _ukazInfoNezapsano(
    NotificationGateway gateway, {
    required String penId,
    required bool isLow,
    String? nazev,
  }) async {
    final pero = nazev != null ? ' „$nazev"' : '';
    final l = await l10nProNotifikace();
    final title = isLow
        ? l.cartridgeChangeNotSavedTitle
        : l.needleChangeNotSavedTitle;
    final body = isLow
        // 🗣️ RUN8 A20 / U3 (5. 11. 2026): neutrálně, ⛔ rod („Vyměnil jsem").
        ? l.cartridgeChangeNotSavedBody(pero)
        : l.needleChangeNotSavedBody(pero);
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{
        'kind': isLow ? 'insulin_low' : 'insulin_needle',
        'penId': penId,
      },
    );
    try {
      await gateway.show(
        isLow ? infoNaplnNotifId : infoJehlaNotifId,
        NotificationSpec(
          title: title,
          body: body,
          channelId: isLow ? channelId : needleChannelId,
          channelName: isLow ? channelName : needleChannelName,
          channelDesc: isLow ? channelDesc : needleChannelDesc,
          importance: isLow ? 'high' : 'default',
          vibrate: isLow,
          payload: payload,
        ),
      );
    } catch (e) {
      dev.log('[Cartridge] info „nezapsáno" selhalo: $e');
      return false;
    }
    await NotificationCenter.record(
      id: histId,
      type: isLow ? channelId : needleChannelId,
      title: title,
      body: body,
      payload: payload,
    );
    return true;
  }

  /// ⭐ K3-4 / NEW19: jednorázový úklid STARÝCH příznaků tlačítek
  /// (`insulin_low_pending_action_<pero>`, `insulin_needle_pending_action_<pero>`).
  ///
  /// ⛔ Nic se z nich neprovede — ani výměna náplně / jehly (nulování
  /// počítadla), ani odložení. Když uživatel stihl zmáčknout „Vyměnil jsem
  /// náplň / jehlu" a appka to ještě nezpracovala, ukáže se místo toho
  /// informace (DK11 — nic nezmizí potichu), ať výměnu potvrdí v appce;
  /// klepnutí vede na obrazovku per. „Odložit" se jen zahodí (připomínka tak
  /// přijde dřív, ne později — nic se neztiší).
  ///
  /// Vrací počet uklizených příznaků.
  static Future<int> uklidStarychAkci(
    SharedPreferences prefs, {
    required NotificationGateway gateway,
    List<PenConfig> pens = const <PenConfig>[],
  }) async {
    String? nazevPera(String penId) {
      String? nazev;
      for (final p in pens) {
        if (p.penId == penId) nazev = p.name;
      }
      return nazev;
    }

    var pocet = 0;
    for (final key in prefs.getKeys().toList()) {
      // V4-OPRAVY: stisk staré tile PO aktualizaci, informaci se nepodařilo
      // ukázat hned ⇒ ukázat teď; příznak pryč až po úspěšném zobrazení.
      final noveLow = key.startsWith(stareVymenaNaplnPrefix);
      final noveNeedle = key.startsWith(stareVymenaJehlaPrefix);
      if (noveLow || noveNeedle) {
        final penId = key.substring(
          (noveLow ? stareVymenaNaplnPrefix : stareVymenaJehlaPrefix).length,
        );
        pocet++;
        final ukazano = penId.isEmpty ||
            await _ukazInfoNezapsano(
              gateway,
              penId: penId,
              isLow: noveLow,
              nazev: nazevPera(penId),
            );
        if (ukazano) await prefs.remove(key);
        continue;
      }
      final isLow = key.startsWith(legacyLowActionPrefix);
      final isNeedle = key.startsWith(legacyNeedleActionPrefix);
      if (!isLow && !isNeedle) continue;
      final penId = key.substring(
        (isLow ? legacyLowActionPrefix : legacyNeedleActionPrefix).length,
      );
      final akce = prefs.get(key);
      await prefs.remove(key);
      pocet++;
      if (akce != 'changed' || penId.isEmpty) continue;
      await _ukazInfoNezapsano(
        gateway,
        penId: penId,
        isLow: isLow,
        nazev: nazevPera(penId),
      );
    }
    if (pocet > 0) {
      dev.log(
        '[Cartridge] K3-4: uklizeno $pocet starých příznaků tlačítek '
        '— nic neprovedeno',
      );
    }
    return pocet;
  }
}
