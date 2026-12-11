import 'dart:convert';
import 'dart:io' show Platform;

import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter/foundation.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/app_build_info.dart';
import 'package:mobile/core/config/app_config.dart';
import 'package:mobile/core/utils/log_redaction.dart' as redaction;

/// Kontext ZAŘÍZENÍ pro diagnostickou telemetrii (2026-08).
///
/// PROČ VZNIKL
/// -----------
/// Bez modelu telefonu, verze systému a verze APK se z nasbíraných chyb nedá
/// odpovědět na otázky, kvůli kterým telemetrie vznikla:
///   * „padá to jen na Samsungu?"
///   * „rozbilo se to od Androidu 15?" — přesně tohle se stalo: Android 15
///     ořízl `dataSync` foreground službu a přišlo se na to až po nocích bez
///     alarmů,
///   * „od které verze APK?"
/// Do 2026-08 se `device_model` neposílal vůbec a `app_version` byl **ručně
/// zrcadlený řetězec** z pubspecu (`1.0.0+1`) — tedy hodnota, která po bumpu
/// verze tiše lhala. Tohle obojí opravuje.
///
/// ⛔ CO SE **NIKDY** NEPOSÍLÁ (a proč)
/// ------------------------------------
/// Žádný identifikátor zařízení ani osoby. Konkrétně se **nesmí** sáhnout na:
///   * `Platform.localHostname` — na Androidu je to jméno telefonu zadané
///     uživatelem („Janin Pixel"), tedy identifikátor OSOBY,
///   * `AndroidDeviceInfo.serialNumber`, IMEI, `androidId`, reklamní ID,
///   * `IosDeviceInfo.name` (uživatelské jméno zařízení),
///     `identifierForVendor`,
///   * `AndroidDeviceInfo.fingerprint` / `host` / `display` / `id` — build
///     otisky jsou sice technické, ale jsou to dlouhé unikátní řetězce, které
///     dokážou zařízení odlišit; pro agregaci nepřinášejí nic navíc.
/// Posílají se JEN **kategorické** údaje, které sdílí desetitisíce telefonů:
/// `samsung SM-S911B`, `Android 15 (SDK 35)`, `1.0.0+1`.
///
/// 📜 SHODA S TEXTEM SOUHLASU
/// ---------------------------
/// Účel `analytics_diagnostics` (viz `backend/consent_texts.json`) slibuje
/// doslova „…**verze aplikace, verze systému, model telefonu**, kdy chyba
/// nastala a kolikrát se opakovala". Sbírá se tedy PŘESNĚ tenhle výčet —
/// nic víc.
///
/// Vědomě se proto **NESBÍRÁ** (i když by to diagnosticky pomohlo):
///   * jazyk/locale, velikost a hustota obrazovky, dostupná RAM / místo na
///     disku, zdroj instalace (`installerStore`), `isPhysicalDevice`,
///     security patch level.
/// Text souhlasu je nic z toho neslibuje a **měnit text bez bumpu
/// `version` v consent_texts.json nelze** — přepsal by se tím `text_hash` u
/// souhlasů, které lidé už udělili (grant by pak končil 409). Kdyby se někdy
/// některá z těch věcí ukázala jako nutná, cesta vede přes NOVOU revizi textu,
/// ne přes rozšíření tohohle souboru.
///
/// ŽELEZNÁ PRAVIDLA
/// ----------------
///  * **Nikdy nevyhazuje.** Každá cesta je v try/catch; když se kontext
///    nepodaří zjistit, chyba se prostě odešle bez něj (sloupce na serveru
///    jsou nullable). Diagnostika nesmí být důvodem pádu.
///  * **Cachuje se.** Zjištění stojí dva plugin round-tripy, takže se dělá
///    JEDNOU za isolát (paměťové memo) a výsledek se ukládá do
///    SharedPreferences — background isolát (FGS/WorkManager), kde plugin
///    nemusí být zaregistrovaný, si ho odtud jen přečte.
///  * **Allowlist.** Mapa se skládá v [compose] z pojmenovaných parametrů;
///    není tu žádná smyčka přes data z pluginu, takže se do payloadu nemůže
///    „přimotat" pole, které nikdo nechtěl. Každý text navíc prochází
///    `sanitizeForTelemetry` (sdílená redakční vrstva) a tvrdým stropem délky.
class DeviceContext {
  DeviceContext._();

  /// Globální singleton (stejný vzor jako `ErrorTelemetry.instance`).
  static final DeviceContext instance = DeviceContext._();

  /// Klíč cache ve SharedPreferences. Verzovaný: kdyby se tvar změnil, starý
  /// obsah se prostě přestane číst (a `compose` ho stejně přefiltruje).
  static const String kCacheKey = 'diag_device_context_v1';

  // Stropy délky — zrcadlí sloupce `app_error_log` na serveru.
  static const int maxAppVersion = 30;
  static const int maxOsVersion = 60;
  static const int maxModel = 60;
  static const int maxManufacturer = 40;

  /// Paměťové memo (per isolát). Plní se jen KOMPLETNÍM kontextem.
  static Map<String, Object?>? _memo;

  /// Verze appky, pokud už je známá (`1.0.0+1`). `null` = ještě nezjištěno →
  /// volající pole VYNECHÁ (radši nic než zrcadlená konstanta, která lže).
  static String? get knownAppVersion => _memo?['app_version'] as String?;

  /// Poslední známý kontext bez jakéhokoli I/O (pro diagnostickou obrazovku).
  static Map<String, Object?>? get cached =>
      _memo == null ? null : Map<String, Object?>.from(_memo!);

  /// Zjisti kontext dopředu (volá `main()` po startu). Fire-and-forget.
  Future<void> prime() async {
    await resolve();
  }

  /// Kontext zařízení. Nikdy nevyhazuje; může vrátit i neúplnou mapu
  /// (minimálně `platform`).
  Future<Map<String, Object?>?> resolve() async {
    if (_memo != null) return cached;
    try {
      final ctx = await _fromPlugins();
      if (ctx != null && ctx['device_model'] != null) {
        // Kompletní → memo + cache pro background isolát.
        _memo = ctx;
        await _writeCache(ctx);
        return cached;
      }
      // Plugin nedostupný (typicky background isolát bez registrace pluginů)
      // → poslední známý kontext z prefs.
      final fromCache = await _readCache();
      if (fromCache != null) {
        // Verzi appky, kterou právě VÍME, upřednosti před tou uloženou —
        // po aktualizaci APK je cache o jednu verzi pozadu.
        final fresh = ctx?['app_version'];
        if (fresh is String && fresh.isNotEmpty) {
          fromCache['app_version'] = fresh;
        }
        _memo = fromCache;
        return cached;
      }
      final resolved = ctx ?? _minimal();
      return Map<String, Object?>.from(resolved);
    } catch (e) {
      debugPrint('[DeviceContext] resolve failed: $e');
      return _minimal();
    }
  }

  /// Zapomeň memo (jen pro testy a pro případ „změnila se verze appky").
  @visibleForTesting
  static void resetForTest() {
    _memo = null;
  }

  // ── Skládání mapy (čistá funkce — testovatelná bez pluginů) ──────────────

  /// Poskládej payload z JIŽ ZÍSKANÝCH surových hodnot.
  ///
  /// Tohle je jediné místo, kde payload vzniká — a je to **allowlist**:
  /// vejde se sem jen to, co je vyjmenované v parametrech. Prázdné hodnoty se
  /// vynechávají (nullable sloupce na serveru zůstanou prázdné místo `""`).
  static Map<String, Object?> compose({
    required String platform,
    String? appVersion,
    String? manufacturer,
    String? model,
    String? osVersion,
    int? osSdk,
  }) {
    final out = <String, Object?>{
      'platform': _clean(platform, 16) ?? 'unknown',
    };
    final version = _clean(appVersion, maxAppVersion);
    if (version != null) out['app_version'] = version;
    final os = _clean(osVersion, maxOsVersion);
    if (os != null) out['os_version'] = os;
    // SDK level = strojově porovnatelná verze systému („od Androidu 15" =
    // sdk >= 35). Řetězec `os_version` je pro člověka, tohle pro dotaz.
    if (osSdk != null && osSdk > 0 && osSdk < 1000) out['os_sdk'] = osSdk;
    final maker = _clean(manufacturer, maxManufacturer)?.toLowerCase();
    if (maker != null && maker.isNotEmpty) out['device_manufacturer'] = maker;
    final full = _clean(_withMaker(maker, model), maxModel);
    if (full != null) out['device_model'] = full;
    return out;
  }

  /// `samsung` + `SM-S911B` → `samsung SM-S911B` (a `Xiaomi` + `Xiaomi 13` →
  /// `Xiaomi 13`, ať tam výrobce nestojí dvakrát). Model sám o sobě bývá
  /// nečitelný kód, výrobce z něj dělá lidsky srozumitelnou skupinu.
  static String? _withMaker(String? maker, String? model) {
    final m = (model ?? '').trim();
    if (m.isEmpty) return null;
    if (maker == null || maker.isEmpty) return m;
    return m.toLowerCase().startsWith(maker) ? m : '$maker $m';
  }

  /// Redakce (sdílená vrstva) + tvrdý strop délky. Prázdné → `null`.
  static String? _clean(String? raw, int max) =>
      redaction.sanitizeForTelemetry(raw, max);

  // ── Zdroje ───────────────────────────────────────────────────────────────

  /// Sesbírej z pluginů. Nikdy nevyhazuje; při nedostupnosti vrátí aspoň to,
  /// co jde zjistit z `dart:io`.
  static Future<Map<String, Object?>?> _fromPlugins() async {
    final appVersion = await _appVersion();
    String? manufacturer;
    String? model;
    String? osVersion;
    int? osSdk;
    try {
      final plugin = DeviceInfoPlugin();
      if (Platform.isAndroid) {
        final info = await plugin.androidInfo;
        manufacturer = info.manufacturer; // "samsung", "Xiaomi", "motorola"
        model = info.model; // "SM-S911B", "Pixel 8"
        osSdk = info.version.sdkInt; // 35
        osVersion = 'Android ${info.version.release} (SDK $osSdk)';
      } else if (Platform.isIOS) {
        final info = await plugin.iosInfo;
        manufacturer = 'apple';
        // utsname.machine = "iPhone14,3" — označení MODELU, ne konkrétního
        // kusu. `name` (jméno od uživatele) ani `identifierForVendor` se
        // nečtou ZÁMĚRNĚ.
        model = info.utsname.machine;
        osVersion = 'iOS ${info.systemVersion}';
      }
    } catch (e) {
      // Plugin není zaregistrovaný (background isolát) nebo selhal kanál.
      debugPrint('[DeviceContext] device info unavailable: $e');
    }
    return compose(
      platform: _platform(),
      appVersion: appVersion,
      manufacturer: manufacturer,
      model: model,
      osVersion: osVersion ?? _osVersionFallback(),
      osSdk: osSdk,
    );
  }

  /// Verze aplikace včetně build čísla (`1.0.1+2`, v debug buildu `-dev`).
  /// Primární zdroj je `package_info_plus` — čte se **skutečná** verze
  /// nainstalované APK (`flutter.versionName`), tedy i kdyby se konstanta
  /// v kódu někdy rozešla s buildem.
  ///
  /// ⭐ **Záchrana pro dohled (2026-09-02):** když plugin nedosáhne — což je
  /// typický stav **background isolátu**, kde se heartbeat skládá — vracelo se
  /// dřív `null`. Pole `app_version` pak z payloadu vypadlo a `resolve()`
  /// sáhlo do cache, která je **po aktualizaci APK o jednu verzi pozadu**.
  /// ⇒ V dohledu se dala přečíst verze, kterou tester **už nemá**.
  /// [AppBuildInfo] je zakompilovaný přímo do běžícího APK, takže je jako
  /// náhrada vždycky přesnější než cache. ⛔ Nikdy nevyhazuje.
  static Future<String?> _appVersion() async {
    try {
      final info = await PackageInfo.fromPlatform();
      final version = info.version.trim();
      if (version.isEmpty) return AppBuildInfo.display;
      final build = info.buildNumber.trim();
      final base = build.isEmpty ? version : '$version+$build';
      return AppConfig.isDebugMode ? '$base-dev' : base;
    } catch (e) {
      debugPrint('[DeviceContext] package info unavailable: $e');
      return AppBuildInfo.display;
    }
  }

  static String _platform() {
    try {
      return Platform.operatingSystem; // 'android' / 'ios'
    } catch (_) {
      return 'unknown';
    }
  }

  /// Náhrada, když `device_info_plus` nedosáhne: `Platform.operatingSystemVersion`
  /// vrací na Androidu „Android 15, Linux …" — verzi systému tedy zachrání,
  /// model ne. **Není to identifikátor** (na rozdíl od `localHostname`).
  static String? _osVersionFallback() {
    try {
      return Platform.operatingSystemVersion;
    } catch (_) {
      return null;
    }
  }

  static Map<String, Object?> _minimal() {
    try {
      return compose(
        platform: _platform(),
        osVersion: _osVersionFallback(),
      );
    } catch (_) {
      return <String, Object?>{'platform': 'unknown'};
    }
  }

  // ── Cache (kvůli background isolátu) ─────────────────────────────────────

  static Future<void> _writeCache(Map<String, Object?> ctx) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(kCacheKey, jsonEncode(ctx));
    } catch (e) {
      debugPrint('[DeviceContext] cache write failed: $e');
    }
  }

  static Future<Map<String, Object?>?> _readCache() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      try {
        await prefs.reload();
      } catch (_) {}
      final raw = prefs.getString(kCacheKey);
      if (raw == null || raw.isEmpty) return null;
      final decoded = jsonDecode(raw);
      if (decoded is! Map) return null;
      final sdk = decoded['os_sdk'];
      // ZNOVU přes allowlist: v prefs mohl zůstat starší (nebo poškozený)
      // tvar a do payloadu se smí dostat jen to, co zná `compose`.
      final ctx = compose(
        platform: '${decoded['platform'] ?? 'unknown'}',
        appVersion: decoded['app_version'] as String?,
        manufacturer: decoded['device_manufacturer'] as String?,
        model: decoded['device_model'] as String?,
        osVersion: decoded['os_version'] as String?,
        osSdk: sdk is int ? sdk : null,
      );
      return ctx['device_model'] == null ? null : ctx;
    } catch (e) {
      debugPrint('[DeviceContext] cache read failed: $e');
      return null;
    }
  }
}
