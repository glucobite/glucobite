/// ════════════════════════════════════════════════════════════════════════
/// PROVOZNÍ TEP: „server, běží mi ještě sledování na pozadí?" (2026-08-31)
///
/// ## Jakou díru to zavírá
///
/// Appka o sobě ví úplně všechno — jestli běží foreground služba, kdy naposled
/// doběhl cyklus, jestli je nasazená pojistka mrtvého muže, jestli má
/// oprávnění k notifikacím a jestli hypo alarm přebíjí režim Nerušit.
/// **Jenom to neměla komu říct.** V `background_cgm_service.dart` na to bylo
/// přiznané `TODO(O-04, backend)`.
///
/// U vlastní aplikace to nevadí: majitel si výpadku všimne sám. **U cizího
/// pacienta si ho nevšimne nikdo** — a jde o noční hypoglykemické alarmy.
///
/// ## ⛔ Co se NEPOSÍLÁ
///
/// Ani jedno zdravotní číslo. Žádná glykémie, sacharidy, dávky **ani prahy
/// alarmů v mmol/L** — jen `true/false`, že je alarm zapnutý. V celém payloadu
/// není jediná desetinná hodnota; glykémie je v aplikaci `double`, takže
/// „žádný double" je invariant, který se dá otestovat (a je otestovaný —
/// `test/monitor_heartbeat_reporter_test.dart`). Server totéž vynucuje
/// kontraktem `extra="forbid"` a odmítne request, kde by cokoli navíc bylo.
///
/// ## ⛔ Baterie a rádio
///
/// Tep **nemá vlastní budík ani vlastní timer**. Veze se výhradně na cyklu,
/// který stejně právě běžel a stejně právě sahal na síť. Navíc má dvě brzdy:
///
///   * ve stabilním stavu odejde nejvýš **1× za [defaultIntervalSeconds]**
///     (30 min; server to smí zvednout přes `next_after_seconds` BEZ nového
///     APK — jediná páka na frekvenci, která nepotřebuje release),
///   * když se STAV ZMĚNÍ (odebrané oprávnění, vypnutý monitoring, vystřelená
///     pojistka), odejde dřív, ale nejvýš 1× za [minChangeIntervalSeconds]
///     (5 min). Změna je to, kvůli čemu tep existuje — čekat na ni půl hodiny
///     by bylo hloupé.
///
/// Jeden tep je pár set bajtů JSONu. Proti CGM pollingu à 5 minut je to šum.
///
/// ## ⛔ Čeho se to NEDOTÝKÁ
///
/// Alarmové cesty. Volá se až **za** vyhodnocením prahů, ze stejného místa
/// jako flush telemetrie chyb, je `try/catch` od začátku do konce a má krátký
/// timeout. Nejhorší, co se může stát, je že tep neodejde — a to je situace,
/// kterou dohled umí přečíst jako „telefon mlčí" (nepřítomnost tepu **je**
/// informace).
///
/// ## Proč se oprávnění čtou z cache
///
/// `MethodChannel` (Nerušit) ani spolehlivě `permission_handler` nejsou
/// v background isolátu k dispozici. Stav oprávnění proto zjišťuje HLAVNÍ
/// isolát při startu appky ([cachePermissions]) a ukládá ho do
/// SharedPreferences; tep čte jen ten výsledek. Stejný most, jaký už používá
/// `AlarmDndService` pro ID kanálu.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server“
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';

/// Provozní stav v jednom neměnném balíčku. **Žádné `double`** — viz doc výš.
@immutable
class MonitorHeartbeatSnapshot {
  const MonitorHeartbeatSnapshot({
    this.appVersion,
    this.osName,
    this.osSdk,
    this.monitoringEnabled,
    this.fgsRunning,
    this.lastCycleFgsAt,
    this.lastCycleWmAt,
    this.lastCycleFgAt,
    this.lastReadingMeasuredAt,
    this.lastReadingSource,
    this.lastPushSuccessAt,
    this.consecutiveFailures,
    this.lastErrorCode,
    this.lastErrorAt,
    this.backendTokenFaultCode,
    this.backendTokenUnavailableSince,
    this.watchdogArmedFor,
    this.watchdogLastFiredAt,
    this.watchdogFiredCount,
    this.permNotifications,
    this.permBatteryUnrestricted,
    this.permExactAlarms,
    this.permDndPolicy,
    this.dndBypassActive,
    this.hcPermissionsGranted,
    this.alarmLowEnabled,
    this.alarmHighEnabled,
    this.alarmSignalLossEnabled,
    this.cgmSource,
    this.cgmSourceConnected,
  });

  final String? appVersion;
  final String? osName;
  final int? osSdk;

  final bool? monitoringEnabled;
  final bool? fgsRunning;
  final DateTime? lastCycleFgsAt;
  final DateTime? lastCycleWmAt;
  final DateTime? lastCycleFgAt;
  final DateTime? lastReadingMeasuredAt;
  final String? lastReadingSource;
  final DateTime? lastPushSuccessAt;

  final int? consecutiveFailures;
  final String? lastErrorCode;
  final DateTime? lastErrorAt;
  final String? backendTokenFaultCode;
  final DateTime? backendTokenUnavailableSince;

  final DateTime? watchdogArmedFor;
  final DateTime? watchdogLastFiredAt;
  final int? watchdogFiredCount;

  final bool? permNotifications;
  final bool? permBatteryUnrestricted;
  final bool? permExactAlarms;
  final bool? permDndPolicy;
  final bool? dndBypassActive;

  /// 🩺 Má appka oprávnění k Health Connectu? (2026-09-21, B2-a; backend
  /// 1.24.0 / migrace 0085 pole přijímá.)
  ///
  /// ⭐ TŘI STAVY: `true` = všech šest čtených oprávnění uděleno · `false` =
  /// systém odpověděl a aspoň jedno chybí (i částečné udělení — data z toho
  /// typu nechodí a dohled má vědět proč) · `null` = ❔ nevíme (kanál
  /// neodpověděl, pojistka po pádu HC, background isolát). ⛔ `null` NENÍ
  /// `false`: nepošle se vůbec (viz [MonitorHeartbeatReporter.buildPayload]).
  /// ⛔ Netýká se alarmu — HC nenese glykémii; dohled z `false` dělá jen
  /// `degraded`, ⛔ ne poplach.
  final bool? hcPermissionsGranted;

  final bool? alarmLowEnabled;
  final bool? alarmHighEnabled;
  final bool? alarmSignalLossEnabled;

  final String? cgmSource;
  final bool? cgmSourceConnected;
}

class MonitorHeartbeatReporter {
  MonitorHeartbeatReporter._();

  // ── SharedPreferences klíče ─────────────────────────────────────────────
  /// Náhodný identifikátor INSTALACE. ⛔ Nikdy IMEI, Android ID ani sériové
  /// číslo — server potřebuje jen rozlišit „vyměnil telefon" od „má dva".
  static const String prefDeviceId = 'mh_device_id';
  static const String prefLastSentAtMs = 'mh_last_sent_at_ms';
  static const String prefLastFingerprint = 'mh_last_fingerprint';

  /// Interval, který si vyžádal SERVER (`next_after_seconds`). Umožní změnit
  /// frekvenci bez nového APK.
  static const String prefIntervalSeconds = 'mh_interval_seconds';

  // Most hlavní isolát → background isolát (plugin kanály tam nefungují).
  static const String prefPermNotifications = 'mh_perm_notifications';
  static const String prefPermBattery = 'mh_perm_battery_unrestricted';
  static const String prefPermExactAlarms = 'mh_perm_exact_alarms';
  static const String prefPermDndPolicy = 'mh_perm_dnd_policy';
  static const String prefDndBypassActive = 'mh_dnd_bypass_active';

  /// 🩺 Oprávnění k Health Connectu (B2-a, 2026-09-21). Píše ho VÝHRADNĚ
  /// hlavní isolát — z background isolátu HC kanál není. Chybějící klíč =
  /// ❔ nevíme.
  static const String prefHcPermissionsGranted = 'mh_hc_permissions_granted';
  static const String prefPermCachedAtMs = 'mh_perm_cached_at_ms';

  /// Stabilní stav → nejvýš jeden tep za tuhle dobu.
  static const int defaultIntervalSeconds = 1800;

  /// ZMĚNA stavu → smí odejít dřív, ale ne častěji než tohle.
  static const int minChangeIntervalSeconds = 300;

  /// Server smí interval zvednout, ne ale pod tuhle mez (obrana proti
  /// překlepu v .env, který by z tepu udělal žrouta baterie).
  static const int minAllowedIntervalSeconds = 300;

  static final http.Client _client = http.Client();
  static bool _sending = false;

  /// 🔴 M43 (audit 2026-09-23, V4-F2): vynucený tep, který přišel, když jiný
  /// právě běžel. Dřív se zahodil (`if (_sending) return;`) ⇒ „monitoring
  /// VYPNUT" z Nastavení se do dohledu nedostal a ten dál ukazoval „sleduje
  /// se". ⭐ Drží se jen NEJNOVĚJŠÍ (poslední stav je pravda); odešle se hned
  /// po doběhnutí běžícího tepu.
  static _OdlozenyTep? _odlozenyForce;

  /// Dokončí se, až doběhne běžící tep i všechny odložené vynucené tepy.
  static Completer<void>? _beh;

  /// ⛔ Jen pro testy: podvržený HTTP klient (jinak skutečný [_client]).
  @visibleForTesting
  static http.Client? debugClient;

  /// ⛔ Jen pro testy: podvržené čtení tokenu (jinak secure storage).
  @visibleForTesting
  static Future<String?> Function()? debugAccessToken;

  // ── Oprávnění: zápis z HLAVNÍHO isolátu ─────────────────────────────────

  /// Ulož stav oprávnění, aby ho tep mohl přečíst i z background isolátu.
  ///
  /// `null` znamená „nepodařilo se zjistit" a **zapisuje se jako null**, ne
  /// jako `false`. Vymyšlená hodnota by v dohledu vypadala jako fakt; „nevím"
  /// se aspoň pozná (pravidlo pozitivní detekce).
  static Future<void> cachePermissions(
    SharedPreferences prefs, {
    bool? notifications,
    bool? batteryUnrestricted,
    bool? exactAlarms,
    bool? dndPolicyGranted,
    bool? dndBypassActive,
  }) async {
    try {
      await _put(prefs, prefPermNotifications, notifications);
      await _put(prefs, prefPermBattery, batteryUnrestricted);
      await _put(prefs, prefPermExactAlarms, exactAlarms);
      await _put(prefs, prefPermDndPolicy, dndPolicyGranted);
      await _put(prefs, prefDndBypassActive, dndBypassActive);
      await prefs.setInt(
        prefPermCachedAtMs,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (e) {
      debugPrint('[Heartbeat] cache oprávnění selhal: $e');
    }
  }

  /// ČÁSTEČNÝ zápis mostu — JEN stav „Nerušit".
  ///
  /// ⭐ 2026-09-01: `mh_dnd_*` klíče se do 8/2026 psaly VÝHRADNĚ ze startu
  /// aplikace ([cachePermissions] z `BackgroundCgmService.initialize`). Když
  /// uživatel přepnul „Hypo alarm přebije Nerušit" v Nastavení, most se
  /// neaktualizoval a tep hlásil serveru hodnotu z posledního startu appky —
  /// klidně celou noc. Dohled z toho vyrobil `dnd_may_silence` nad telefonem,
  /// na kterém bylo přebíjení zapnuté.
  ///
  /// Proto tenhle úzký zápis: volá ho [AlarmDndService.refresh], tedy JEDINÉ
  /// místo, které stav Nerušit vůbec zjišťuje — každá cesta (start appky,
  /// otevření Nastavení, přepnutí, návrat ze systémového nastavení) tím most
  /// dorovná sama. ⛔ `null` = „nevíme" (nativní kanál neodpověděl) a ukládá se
  /// jako CHYBĚJÍCÍ klíč, ne jako `false`.
  static Future<void> cacheDndState(
    SharedPreferences prefs, {
    required bool? policyGranted,
    required bool? bypassActive,
  }) async {
    try {
      await _put(prefs, prefPermDndPolicy, policyGranted);
      await _put(prefs, prefDndBypassActive, bypassActive);
      await prefs.setInt(
        prefPermCachedAtMs,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (e) {
      debugPrint('[Heartbeat] cache Nerušit selhal: $e');
    }
  }

  /// ČÁSTEČNÝ zápis mostu — JEN runtime oprávnění (notifikace / baterie /
  /// přesné budíky). ⛔ Klíčů `mh_dnd_*` se NEDOTÝKÁ.
  ///
  /// ⭐ 2026-09-21: [cachePermissions] mělo jediné volání — start aplikace
  /// (`BackgroundCgmService.initialize`). Když uživatel odebral oprávnění
  /// v systémovém nastavení (nebo ho naopak udělil po výzvě v Nastavení),
  /// tep hlásil serveru hodnotu z posledního startu appky — klidně dny.
  /// Nerušit tenhle problém už nemá (`AlarmDndService.refresh` píše most
  /// sám přes [cacheDndState]); tohle je stejný úzký zápis pro zbylé tři.
  ///
  /// Proč ne prostě [cachePermissions] s `null` pro DND: ta by chybějící
  /// hodnotu ZAPSALA jako chybějící klíč (viz [_put]) — tedy by smazala
  /// platný stav Nerušit, který tam `AlarmDndService.refresh` uložil.
  /// ⛔ `null` = „nevíme" a ukládá se jako CHYBĚJÍCÍ klíč, ne jako `false`.
  ///
  /// 🩺 2026-09-21 (B2-a): + [hcPermissionsGranted] — oprávnění k Health
  /// Connectu. Patří sem ze stejného důvodu jako ty tři: mění se jen mimo
  /// appku (nastavení Health Connectu) a jediný jistý okamžik po změně je
  /// návrat do popředí. Zdroj = `HealthConnectService.checkPermissions()`
  /// z HLAVNÍHO isolátu; ⛔ `null` = ❔ nevíme = chybějící klíč, ne `false`.
  static Future<void> cacheRuntimePermissions(
    SharedPreferences prefs, {
    required bool? notifications,
    required bool? batteryUnrestricted,
    required bool? exactAlarms,
    required bool? hcPermissionsGranted,
  }) async {
    try {
      await _put(prefs, prefPermNotifications, notifications);
      await _put(prefs, prefPermBattery, batteryUnrestricted);
      await _put(prefs, prefPermExactAlarms, exactAlarms);
      await _put(prefs, prefHcPermissionsGranted, hcPermissionsGranted);
      await prefs.setInt(
        prefPermCachedAtMs,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (e) {
      debugPrint('[Heartbeat] cache runtime oprávnění selhal: $e');
    }
  }

  /// ČÁSTEČNÝ zápis mostu — JEN oprávnění k Health Connectu.
  ///
  /// 🩺 2026-09-21 (B2-a): stejný vzor jako [cacheDndState] — volá ho
  /// `HealthConnectService.checkPermissions()`, tedy JEDINÉ místo, které
  /// stav HC oprávnění vůbec zjišťuje. Každá cesta, která se na oprávnění
  /// zeptá (dashboard při startu, stránka Garmin, dialog po udělení), tím
  /// most dorovná sama — ⛔ bez dalšího volání Health Connectu navíc
  /// (každé volání HC navíc je riziko, viz pojistka v `HealthConnectService`).
  /// ⛔ `null` = ❔ nevíme a ukládá se jako CHYBĚJÍCÍ klíč, ne jako `false`.
  /// ⛔ Ostatních klíčů mostu se NEDOTÝKÁ.
  static Future<void> cacheHealthConnectState(
    SharedPreferences prefs, {
    required bool? granted,
  }) async {
    try {
      await _put(prefs, prefHcPermissionsGranted, granted);
      await prefs.setInt(
        prefPermCachedAtMs,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (e) {
      debugPrint('[Heartbeat] cache Health Connect selhal: $e');
    }
  }

  /// ⛔ `null` NEZAPISUJ jako `false` — „nevím" musí zůstat prázdné pole.
  static Future<void> _put(
    SharedPreferences prefs,
    String key,
    bool? value,
  ) async {
    if (value == null) {
      await prefs.remove(key);
    } else {
      await prefs.setBool(key, value);
    }
  }

  // ── Čistá logika (testovatelná bez pluginů) ─────────────────────────────

  /// Otisk stavu. Když se změní, tep smí odejít dřív než za plný interval.
  ///
  /// Schválně tu NEJSOU časová razítka cyklů — ta se mění pořád a otisk by
  /// se lišil při každém průchodu, takže by brzda nefungovala.
  @visibleForTesting
  static String fingerprint(MonitorHeartbeatSnapshot s) => [
        s.monitoringEnabled,
        s.fgsRunning,
        s.permNotifications,
        s.permBatteryUnrestricted,
        s.permExactAlarms,
        s.permDndPolicy,
        s.dndBypassActive,
        // 🩺 B2-a: bez tohohle by se odebrané oprávnění k HC dostalo na server
        // až s příštím plným intervalem (30 min), ne změnovou cestou (5 min).
        s.hcPermissionsGranted,
        s.alarmLowEnabled,
        s.alarmHighEnabled,
        s.alarmSignalLossEnabled,
        s.cgmSource,
        s.cgmSourceConnected,
        s.lastErrorCode,
        s.backendTokenFaultCode,
        s.appVersion,
        s.watchdogLastFiredAt?.millisecondsSinceEpoch,
      ].join('|');

  /// Má se teď tep odeslat?
  @visibleForTesting
  static bool shouldSend({
    required int nowMs,
    required int? lastSentAtMs,
    required String? lastFingerprint,
    required String currentFingerprint,
    int intervalSeconds = defaultIntervalSeconds,
    int changeIntervalSeconds = minChangeIntervalSeconds,
  }) {
    if (lastSentAtMs == null) return true; // první tep vždycky
    final elapsed = nowMs - lastSentAtMs;
    if (elapsed < 0) return true; // přestavené hodiny → radši poslat
    if (elapsed >= intervalSeconds * 1000) return true;
    final changed = lastFingerprint != currentFingerprint;
    return changed && elapsed >= changeIntervalSeconds * 1000;
  }

  /// Brána, kterou reálně používá [reportIfDue] — [force] přebíjí obě brzdy.
  ///
  /// Vlastní funkce (a ne `force || shouldSend(...)` schované uvnitř odesílání)
  /// proto, aby šlo OTESTOVAT, že vědomé přepnutí v Nastavení projde hned —
  /// tedy že se dohled o vypnutém monitoringu dozví i tehdy, když tím vypnutím
  /// zanikne smyčka, která tep posílá.
  @visibleForTesting
  static bool shouldSendNow({
    required bool force,
    required int nowMs,
    required int? lastSentAtMs,
    required String? lastFingerprint,
    required String currentFingerprint,
    int intervalSeconds = defaultIntervalSeconds,
    int changeIntervalSeconds = minChangeIntervalSeconds,
  }) =>
      force ||
      shouldSend(
        nowMs: nowMs,
        lastSentAtMs: lastSentAtMs,
        lastFingerprint: lastFingerprint,
        currentFingerprint: currentFingerprint,
        intervalSeconds: intervalSeconds,
        changeIntervalSeconds: changeIntervalSeconds,
      );

  /// JSON payload. ⛔ **Allowlist** — vejde se sem jen to, co je tady
  /// vyjmenované. Klíče, které jsou `null`, se vynechávají (server má sloupce
  /// nullable a prázdné pole je čitelnější než `"null"`).
  @visibleForTesting
  static Map<String, Object?> buildPayload(
    MonitorHeartbeatSnapshot s, {
    required String deviceId,
    DateTime? now,
  }) {
    final out = <String, Object?>{
      'device_id': deviceId,
      'sent_at': _iso(now ?? DateTime.now()),
    };
    void put(String key, Object? value) {
      if (value != null) out[key] = value;
    }

    put('app_version', s.appVersion);
    put('os_name', s.osName);
    put('os_sdk', s.osSdk);
    put('monitoring_enabled', s.monitoringEnabled);
    put('fgs_running', s.fgsRunning);
    put('last_cycle_fgs_at', _iso(s.lastCycleFgsAt));
    put('last_cycle_wm_at', _iso(s.lastCycleWmAt));
    put('last_cycle_fg_at', _iso(s.lastCycleFgAt));
    put('last_reading_measured_at', _iso(s.lastReadingMeasuredAt));
    put('last_reading_source', s.lastReadingSource);
    put('last_push_success_at', _iso(s.lastPushSuccessAt));
    put('consecutive_failures', s.consecutiveFailures);
    put('last_error_code', s.lastErrorCode);
    put('last_error_at', _iso(s.lastErrorAt));
    put('backend_token_fault_code', s.backendTokenFaultCode);
    put('backend_token_unavailable_since', _iso(s.backendTokenUnavailableSince));
    put('watchdog_armed_for', _iso(s.watchdogArmedFor));
    put('watchdog_last_fired_at', _iso(s.watchdogLastFiredAt));
    put('watchdog_fired_count', s.watchdogFiredCount);
    put('perm_notifications', s.permNotifications);
    put('perm_battery_unrestricted', s.permBatteryUnrestricted);
    put('perm_exact_alarms', s.permExactAlarms);
    put('perm_dnd_policy', s.permDndPolicy);
    put('dnd_bypass_active', s.dndBypassActive);
    // 🩺 B2-a (2026-09-21): backend ≥ 1.24.0 (migrace 0085) pole zná.
    // ⛔ Starší backend má `extra="forbid"` a shodil by KAŽDÝ tep na 422 —
    // proto to šlo do mobilu až jako poslední krok. `null` se nepošle vůbec.
    put('hc_permissions_granted', s.hcPermissionsGranted);
    put('alarm_low_enabled', s.alarmLowEnabled);
    put('alarm_high_enabled', s.alarmHighEnabled);
    put('alarm_signal_loss_enabled', s.alarmSignalLossEnabled);
    put('cgm_source', s.cgmSource);
    put('cgm_source_connected', s.cgmSourceConnected);
    return out;
  }

  /// ⛔ Časy vždy v UTC s `Z`. Naivní razítko server odmítne — a je to tak
  /// správně: hodiny telefonu se od serverových běžně liší a tiché vyložení
  /// „jako by to bylo UTC" je přesně ta třída chyb, kterou projekt už jednou
  /// zaplatil u CGM dedup.
  @visibleForTesting
  static String? isoUtc(DateTime? value) {
    if (value == null) return null;
    final iso = value.toUtc().toIso8601String();
    // `toIso8601String()` na UTC hodnotě končí `Z` vždy; pojistka je tu proto,
    // aby případná změna chování Dartu nevyrobila naivní razítko potichu.
    return iso.endsWith('Z') ? iso : '${iso}Z';
  }

  static String? _iso(DateTime? value) => isoUtc(value);

  /// Stabilní ID instalace (vytvoří se při prvním použití).
  static Future<String> deviceId(SharedPreferences prefs) async {
    final existing = prefs.getString(prefDeviceId);
    if (existing != null && existing.length >= 4) return existing;
    final generated =
        'i${DateTime.now().microsecondsSinceEpoch.toRadixString(36)}'
        '${identityHashCode(prefs).toRadixString(36)}';
    await prefs.setString(prefDeviceId, generated);
    return generated;
  }

  // ── Odeslání (best-effort, nikdy nehází) ────────────────────────────────

  /// Pošli tep, pokud je čas. **Nikdy nevyhazuje a nikdy nezdrží alarmy.**
  ///
  /// [force] = pošli TEĎ, bez časové brzdy. ⛔ Smí ho zapnout jen **vědomá
  /// akce uživatele** (přepnutí monitoringu / Nerušit v Nastavení), a to
  /// z jednoho konkrétního důvodu:
  ///
  ///   * změnovou cestu (1× za 5 min) rozjede až PŘÍŠTÍ background cyklus —
  ///     a když uživatel monitoring právě VYPNUL, žádný příští cyklus už
  ///     nebude. Server by se změnu nedozvěděl nikdy a hlásil by pořád starý
  ///     stav (přesně to se stalo 1. 9. 2026),
  ///   * a naopak po ZAPNUTÍ nemá smysl nechat dohled tvrdit „vypnuto"
  ///     dalších 30 minut.
  ///
  /// Baterie tím netrpí: frekvenci tady limituje prst uživatele, ne timer.
  static Future<void> reportIfDue(
    SharedPreferences prefs,
    MonitorHeartbeatSnapshot snapshot, {
    DateTime? now,
    bool force = false,
  }) async {
    // Single-flight UVNITŘ isolátu. ⚠️ Statická proměnná je per-isolát, takže
    // FGS a WorkManager si tím nepřekážejí — mezi isoláty to jistí až časová
    // brzda ve `shouldSend` nad SharedPreferences (volající dělá `reload()`).
    if (_sending) {
      // 🔴 M43: běžný (nevynucený) tep se při souběhu zahodí jako dřív —
      // příští cyklus ho pošle. ⛔ Vynucený (vědomá změna v Nastavení) se
      // zahodit NESMÍ: když uživatel vypnul monitoring, příští cyklus už
      // nebude. Uloží se (nejnovější vyhrává) a odejde hned po běžícím.
      if (force) {
        _odlozenyForce = _OdlozenyTep(prefs, snapshot, now);
        final beh = _beh;
        if (beh != null) await beh.future;
      }
      return;
    }
    _sending = true;
    final beh = Completer<void>();
    _beh = beh;
    try {
      await _odesliJeden(prefs, snapshot, now: now, force: force);
      // ⭐ M43: dokud mezitím přišel vynucený tep, pošli ho (vždy ten
      // nejnovější). Jeho otisk přepíše otisk staršího tepu, takže
      // „úspěch staré odpovědi zapíše starý otisk" už neplatí napořád.
      while (_odlozenyForce != null) {
        final dalsi = _odlozenyForce!;
        _odlozenyForce = null;
        await _odesliJeden(
          dalsi.prefs,
          dalsi.snapshot,
          now: dalsi.now,
          force: true,
        );
      }
    } finally {
      _sending = false;
      _beh = null;
      if (!beh.isCompleted) beh.complete();
    }
  }

  /// Jeden pokus o odeslání. **Nikdy nevyhazuje.**
  static Future<void> _odesliJeden(
    SharedPreferences prefs,
    MonitorHeartbeatSnapshot snapshot, {
    DateTime? now,
    required bool force,
  }) async {
    try {
      final stamp = now ?? DateTime.now();
      final stateFingerprint = fingerprint(snapshot);
      final interval =
          (prefs.getInt(prefIntervalSeconds) ?? defaultIntervalSeconds)
              .clamp(minAllowedIntervalSeconds, 24 * 3600)
              .toInt();
      if (!shouldSendNow(
        force: force,
        nowMs: stamp.millisecondsSinceEpoch,
        lastSentAtMs: prefs.getInt(prefLastSentAtMs),
        lastFingerprint: prefs.getString(prefLastFingerprint),
        currentFingerprint: stateFingerprint,
        intervalSeconds: interval,
      )) {
        return;
      }

      final token = await _accessToken();
      if (token == null) return; // nepřihlášen → zkusíme příště

      final payload = buildPayload(
        snapshot,
        deviceId: await deviceId(prefs),
        now: stamp,
      );

      // ⚠️ Čas i otisk zapisujeme AŽ PO úspěchu. Kdyby se zapsaly dopředu,
      // výpadek sítě by tep umlčel na celý interval — a to je přesně stav,
      // kdy ho dohled potřebuje nejvíc. (U telemetrie chyb je to opačně,
      // protože tam jde o frontu, kterou nechceme opakovaně tlačit.)
      final response = await (debugClient ?? _client)
          .post(
            Uri.parse(
              '${await _adresaServeru()}${ApiConstants.monitorHeartbeatPath}',
            ),
            headers: {
              'Content-Type': 'application/json',
              'Authorization': 'Bearer $token',
            },
            body: jsonEncode(payload),
          )
          .timeout(const Duration(seconds: 8));

      if (response.statusCode >= 200 && response.statusCode < 300) {
        await prefs.setInt(prefLastSentAtMs, stamp.millisecondsSinceEpoch);
        await prefs.setString(prefLastFingerprint, stateFingerprint);
        await _applyServerInterval(prefs, response.body);
      } else {
        debugPrint('[Heartbeat] server odmítl tep: ${response.statusCode}');
      }
    } catch (e) {
      // Tep se NIKDY nesmí stát příčinou toho, že se nevyhodnotí alarm.
      debugPrint('[Heartbeat] odeslání selhalo: $e');
    }
    // ⚠️ `_sending` uvolňuje až [reportIfDue] po odložených tepech (M43).
  }

  static Future<void> _applyServerInterval(
    SharedPreferences prefs,
    String body,
  ) async {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map && decoded['next_after_seconds'] is int) {
        await prefs.setInt(
          prefIntervalSeconds,
          decoded['next_after_seconds'] as int,
        );
      }
    } catch (_) {
      // Nečitelná odpověď = necháme dosavadní interval. Není to chyba.
    }
  }

  static Future<String?> _accessToken() async {
    final podvrzeny = debugAccessToken;
    if (podvrzeny != null) return podvrzeny();
    try {
      const storage = FlutterSecureStorage();
      final token = await storage.read(key: AuthSecureKeys.accessToken);
      return (token != null && token.isNotEmpty) ? token : null;
    } catch (e) {
      debugPrint('[Heartbeat] čtení tokenu selhalo: $e');
      return null;
    }
  }
}

/// 🔴 M43: vynucený tep čekající na doběhnutí běžícího (viz
/// [MonitorHeartbeatReporter.reportIfDue]).
class _OdlozenyTep {
  const _OdlozenyTep(this.prefs, this.snapshot, this.now);

  final SharedPreferences prefs;
  final MonitorHeartbeatSnapshot snapshot;
  final DateTime? now;
}

/// ⭐ Vlna „Tvůj server“ (27. 10. 2026): adresa serveru z [ServerConfig].
/// Neznámá ⇒ `''` ⇒ relativní URI selže a záznam zůstane ve frontě
/// (⛔ odeslat jinam, ⛔ adresa natvrdo v kódu).
Future<String> _adresaServeru() async =>
    await ServerConfig.adresaProOdeslani() ?? '';
