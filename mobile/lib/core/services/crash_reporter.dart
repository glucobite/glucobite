import 'dart:async';
import 'dart:convert';
import 'dart:io' show Platform;

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/config/app_build_info.dart';
import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server“
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';

/// O-03 (Codex audit 2026-07): odesílání crash reportů na backend.
///
/// PROBLÉM z auditu: `FlutterError.onError` i `runZonedGuarded` jen `debugPrint`
/// („In release: send to crash reporting"), ale reálné odeslání chybělo —
/// endpoint `/api/v1/crash-report` (viz [ApiConstants.crashReportPath], backend
/// `routers/crash_report.py`) i UI přepínač existují, jen se nepoužívaly.
///
/// Tato služba to napojuje s několika tvrdými pravidly:
///  • **Consent gate (M57 / Q19 B, 26. 9. 2026):** rozhoduje JEN souhlas
///    `crash_reports` z obrazovky **Souhlasy** (server). Přepínač „Hlášení
///    chyb" v Nastavení byl zrušen — o Souhlasech nevěděl, takže odvolaný
///    souhlas hlášení nezastavil. Lokálně je jen KOPIE serverového stavu
///    ([UserSettingsService.isCrashReportingEnabled]), kterou zapisuje
///    výhradně [updateConsent] (volá ho `ConsentsRepository` při načtení,
///    udělení i odvolání). Bez souhlasu → NEODESÍLÁ ani nefrontí; odvolání
///    frontu hned zahodí a souhlas se kontroluje před KAŽDOU položkou fronty.
///  • **Bearer token (M57):** přihlášený uživatel posílá svůj token, aby
///    server mohl souhlas zkontrolovat i sám (`routers/crash_report.py`).
///    Nepřihlášený / neplatný token = anonymní hlášení jako dřív.
///  • ⛔ **Alarmů se to netýká** — nic z alarmové cesty tu není za souhlasem.
///  • **Sanitizace:** z chybové zprávy i stacku se odstraní e-maily, tokeny,
///    hesla, PINy, Bearer/JWT, authorizace v URL. Payload se ořízne na limity
///    backendu. NEposílá se e-mail uživatele — jen náhodný **pseudonym**
///    (instalační UUID) v poli `extra`.
///  • **Offline fronta:** když POST selže (bez sítě / server nedostupný),
///    report se uloží do SharedPreferences (malý ring buffer) a zkusí se
///    odeslat příště při startu ([flushQueue]). Poslední úspěch = klíč
///    `last_crash_sent_at`.
///  • **Nikdy nesmí sám shodit appku** — vše je v try/catch, best-effort.
///
/// Endpoint je **bez povinné autentizace** (backend: „No authentication
/// required"), takže se dá reportovat i před přihlášením / při pádu během
/// startu. Když token máme, pošle se (M57).
class CrashReporter {
  CrashReporter({
    UserSettingsService? settings,
    http.Client? client,
    Future<String?> Function()? accessToken,
  })  : _settings = settings ?? UserSettingsService(),
        _client = client,
        _accessTokenReader = accessToken;

  final UserSettingsService _settings;

  /// `null` = balíčková funkce `http.post` (dnešní chování).
  final http.Client? _client;

  /// `null` = token ze secure storage ([AuthSecureKeys.accessToken]).
  final Future<String?> Function()? _accessTokenReader;

  /// Globální singleton — používají ho jak globální error handlery v `main.dart`
  /// (nastavené JEŠTĚ PŘED DI), tak i případné ruční hlášení z DI/background
  /// services (`getIt<CrashReporter>().recordError(...)`). Vlastní
  /// [UserSettingsService] instance → nezávislé na tom, zda už běží DI.
  static final CrashReporter instance = CrashReporter();

  // --- SharedPreferences klíče ---
  static const _kQueueKey = 'crash_report_queue';
  static const _kLastSentKey = 'last_crash_sent_at';
  static const _kPseudonymKey = 'crash_reporter_pseudonym';

  /// Ring buffer: max. počet neodeslaných reportů držených offline.
  static const _maxQueue = 20;

  // Limity backendu (routers/crash_report.py) — ořízneme lokálně, ať payload
  // zůstane malý a nic se zbytečně neposílá po drátě.
  static const _maxError = 2000;
  static const _maxStack = 5000;
  static const _maxExtra = 1000;
  static const _maxDevice = 100;

  bool _flushing = false;

  // ── Veřejné vstupní body ────────────────────────────────────────────────

  /// Globální Flutter chyba (`FlutterError.onError` v `main.dart`).
  Future<void> recordFlutterError(FlutterErrorDetails details) async {
    await _report(
      error: details.exceptionAsString(),
      stack: details.stack?.toString(),
      source: 'flutter_error',
      context: details.context?.toString(),
    );
  }

  /// Neodchycená zone chyba (`runZonedGuarded` v `main.dart`).
  Future<void> recordZoneError(Object error, StackTrace stack) async {
    await _report(
      error: error.toString(),
      stack: stack.toString(),
      source: 'zone_error',
    );
  }

  /// Ruční hlášení kritické background/sync chyby. Volatelné odkudkoli přes
  /// `getIt<CrashReporter>().recordError(...)` nebo `CrashReporter.instance`.
  Future<void> recordError(
    Object error,
    StackTrace? stack, {
    String source = 'manual',
    String? context,
  }) async {
    await _report(
      error: error.toString(),
      stack: stack?.toString(),
      source: source,
      context: context,
    );
  }

  /// Zkus odeslat reporty, které dřív spadly do offline fronty. Volá se při
  /// startu (`main.dart`). Bez souhlasu frontu jen zahodí.
  Future<void> flushQueue() async {
    if (_flushing) return;
    _flushing = true;
    try {
      final prefs = await SharedPreferences.getInstance();
      if (!await _consentGranted()) {
        // Souhlas odvolán → nikdy neodesílej nic, co se nasbíralo.
        await prefs.remove(_kQueueKey);
        return;
      }
      // Jen SNÍMEK k procházení. ⛔ Zpátky se nezapisuje — viz M58 níž.
      final list = prefs.getStringList(_kQueueKey) ?? <String>[];
      if (list.isEmpty) return;

      for (final raw in list) {
        // ⭐ M57: souhlas se kontroluje před KAŽDOU položkou — odvolání
        // během odesílání fronty musí zastavit i zbytek, ne až příští start.
        if (!await _consentGranted()) {
          await prefs.remove(_kQueueKey);
          return;
        }
        Map<String, String>? payload;
        try {
          final decoded = jsonDecode(raw) as Map<String, dynamic>;
          payload = decoded.map((k, v) => MapEntry(k, '$v'));
        } catch (_) {
          payload = null; // poškozený záznam → přeskoč (bude zahozen)
        }
        if (payload != null) {
          final sent = await _send(payload);
          if (!sent) break; // síť/server mimo → zbytek nech na příště
        }
        // ⭐ M58 (V5-E): z fronty odeber JEN tuhle odeslanou (nebo poškozenou)
        // položku, a to nad AKTUÁLNÍM stavem prefs. Dřív se na konci zapsal
        // zbytek odvozený ze snímku nahoře ⇒ hlášení, které během `await
        // _send` přidal `_enqueue` (nový pád), se tím přepsalo a ztratilo.
        await _odeberZFronty(prefs, raw);
      }
    } catch (e) {
      debugPrint('[CrashReporter] flush failed: $e');
    } finally {
      _flushing = false;
    }
  }

  /// ⭐ M57 / Q19 B: JEDINÉ místo, které mění lokální kopii souhlasu
  /// s hlášením pádů. Volá ho `ConsentsRepository` se stavem účtu
  /// `crash_reports` ze SERVERU (načtení souhlasů, udělení, odvolání).
  /// Odvolání zároveň hned zahodí offline frontu — nic nasbíraného
  /// už neodejde. **Nikdy nevyhazuje.**
  Future<void> updateConsent(bool granted) async {
    try {
      await _settings.setCrashReportingEnabled(granted);
    } catch (e) {
      debugPrint('[CrashReporter] zápis souhlasu selhal: ${e.runtimeType}');
    }
    if (granted) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_kQueueKey);
    } catch (e) {
      debugPrint('[CrashReporter] zahození fronty selhalo: ${e.runtimeType}');
    }
  }

  // ── Jádro ────────────────────────────────────────────────────────────────

  Future<void> _report({
    required String error,
    String? stack,
    required String source,
    String? context,
  }) async {
    try {
      // 1) Consent gate — bez souhlasu neodesílej ani nefronti.
      if (!await _consentGranted()) return;

      final payload = await _buildPayload(
        error: error,
        stack: stack,
        source: source,
        context: context,
      );

      final sent = await _send(payload);
      if (!sent) {
        await _enqueue(payload);
      }
    } catch (e) {
      // Crash reporter se NIKDY nesmí sám stát příčinou pádu.
      debugPrint('[CrashReporter] report failed: $e');
    }
  }

  Future<bool> _consentGranted() async {
    try {
      // Fail-safe: když čtení souhlasu selže (např. poškozené secure storage),
      // isCrashReportingEnabled vrátí false → NEODESÍLÁME. Soukromí má přednost.
      return await _settings.isCrashReportingEnabled();
    } catch (_) {
      return false;
    }
  }

  Future<Map<String, String>> _buildPayload({
    required String error,
    String? stack,
    required String source,
    String? context,
  }) async {
    final pseudonym = await _pseudonym();

    final extra = <String, dynamic>{
      'source': source,
      'ts': DateTime.now().toUtc().toIso8601String(),
      'pseudonym': pseudonym,
      if (context != null && context.isNotEmpty)
        'context': _sanitize(context, 200),
    };

    return {
      'app_version': _appVersion,
      'platform': _platform,
      'device': _clip(_device, _maxDevice),
      'error': _sanitize(error, _maxError),
      'stack_trace': _sanitize(stack ?? '', _maxStack),
      // extra je na backendu String (max 1000) → JSON zabalíme do stringu.
      'extra': _clip(jsonEncode(extra), _maxExtra),
    };
  }

  // ── Sanitizace ─────────────────────────────────────────────────────────

  /// Odstraní z textu potenciální PHI / tajemství (e-maily, tokeny, hesla,
  /// PINy, Bearer/JWT, authorizaci v URL) a ořízne na [max] znaků.
  ///
  /// Záměrně NEredigujeme čísla obecně (rozbilo by to stack trace); cílíme na
  /// jasně identifikovatelné vzory. Backend navíc payload sanitizuje ještě
  /// jednou (bleach), tohle je první obranná linie na zařízení.
  static String _sanitize(String input, int max) {
    if (input.isEmpty) return input;
    var s = input;
    // Bearer tokeny.
    s = s.replaceAll(
      RegExp(r'[Bb]earer\s+[A-Za-z0-9._\-]+'),
      'Bearer <redacted>',
    );
    // JWT (three base64url segmenty).
    s = s.replaceAll(
      RegExp(r'eyJ[A-Za-z0-9._\-]{10,}'),
      '<redacted-jwt>',
    );
    // key=value / key: value pro citlivé klíče.
    s = s.replaceAllMapped(
      RegExp(
        r'\b(password|passwd|pwd|pin|token|secret|authorization|auth|api[_-]?key|access[_-]?token|refresh[_-]?token)\b\s*[:=]\s*"?[^"\s,;}&]+',
        caseSensitive: false,
      ),
      (m) => '${m.group(1)}=<redacted>',
    );
    // Authorizace / tokeny v URL query.
    s = s.replaceAllMapped(
      RegExp(
        r'([?&](?:password|token|access_token|refresh_token|api_key|auth)=)[^&\s]+',
        caseSensitive: false,
      ),
      (m) => '${m.group(1)}<redacted>',
    );
    // E-maily (adresa uživatele je identifikátor — nesmí do reportu).
    s = s.replaceAll(
      RegExp(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}'),
      '<redacted-email>',
    );
    return _clip(s, max);
  }

  static String _clip(String s, int max) =>
      s.length <= max ? s : s.substring(0, max);

  // ── Metadata ─────────────────────────────────────────────────────────────

  /// Verze aplikace — ⭐ jediný zdroj je [AppBuildInfo] (hlídaný testem proti
  /// `pubspec.yaml`). ⛔ **Nepřepisovat na `package_info_plus`:** ten je
  /// asynchronní a crash reporter musí umět zapsat verzi ve chvíli pádu, kdy
  /// na `await` není prostor.
  static String get _appVersion => AppBuildInfo.display;

  static String get _platform {
    try {
      return Platform.operatingSystem; // 'android' / 'ios'
    } catch (_) {
      return 'unknown';
    }
  }

  static String get _device {
    try {
      return Platform.operatingSystemVersion; // např. 'Android 14 (API 34)'
    } catch (_) {
      return 'unknown';
    }
  }

  /// Stabilní náhodný pseudonym instalace (UUID) — koreluje reporty jednoho
  /// zařízení BEZ vazby na identitu (žádný e-mail/user_id). Generuje se jednou.
  Future<String> _pseudonym() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      var id = prefs.getString(_kPseudonymKey);
      if (id == null || id.isEmpty) {
        id = const Uuid().v4();
        await prefs.setString(_kPseudonymKey, id);
      }
      return id;
    } catch (_) {
      return 'anon';
    }
  }

  // ── Síť + fronta ─────────────────────────────────────────────────────────

  /// Token přihlášeného uživatele, jinak `null`. **Nikdy nevyhazuje.**
  Future<String?> _token() async {
    try {
      final reader = _accessTokenReader;
      final token = reader != null
          ? await reader()
          : await const FlutterSecureStorage()
              .read(key: AuthSecureKeys.accessToken);
      return (token != null && token.isNotEmpty) ? token : null;
    } catch (_) {
      return null; // bez tokenu = anonymní hlášení (jako dřív)
    }
  }

  Future<bool> _send(Map<String, String> payload) async {
    try {
      // ⭐ M57: přihlášený ⇒ Bearer, aby server souhlas `crash_reports`
      // zkontroloval i sám (anonymní hlášení server nekontroluje).
      final token = await _token();
      final headers = <String, String>{
        'Content-Type': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
      };
      final uri =
          Uri.parse('${await _adresaServeru()}${ApiConstants.crashReportPath}');
      final body = jsonEncode(payload);
      final client = _client;
      final resp = await (client != null
              ? client.post(uri, headers: headers, body: body)
              : http.post(uri, headers: headers, body: body))
          .timeout(const Duration(seconds: 10));
      if (resp.statusCode >= 200 && resp.statusCode < 300) {
        try {
          final prefs = await SharedPreferences.getInstance();
          await prefs.setString(
            _kLastSentKey,
            DateTime.now().toUtc().toIso8601String(),
          );
        } catch (_) {}
        return true;
      }
      debugPrint('[CrashReporter] send HTTP ${resp.statusCode}');
      return false;
    } catch (e) {
      debugPrint('[CrashReporter] send error: $e');
      return false;
    }
  }

  /// ⭐ M58: odebere z AKTUÁLNÍ fronty jeden výskyt [raw] (odeslaný nebo
  /// poškozený záznam). Co mezitím přibylo, zůstane.
  ///
  /// * Fronta mezitím zmizela (odvolání souhlasu ji zahodilo) ⇒ ⛔ nic
  ///   nezapisovat — jinak by se zahozená fronta vrátila.
  /// * [raw] už ve frontě není (ring buffer ho vytlačil) ⇒ nic.
  /// * Prázdná fronta ⇒ klíč se smaže.
  Future<void> _odeberZFronty(SharedPreferences prefs, String raw) async {
    final current = prefs.getStringList(_kQueueKey);
    if (current == null) return;
    final copy = List<String>.from(current);
    if (!copy.remove(raw)) return;
    if (copy.isEmpty) {
      await prefs.remove(_kQueueKey);
    } else {
      await prefs.setStringList(_kQueueKey, copy);
    }
  }

  Future<void> _enqueue(Map<String, String> payload) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final list = prefs.getStringList(_kQueueKey) ?? <String>[];
      list.add(jsonEncode(payload));
      if (list.length > _maxQueue) {
        // Ring buffer: zahoď nejstarší.
        list.removeRange(0, list.length - _maxQueue);
      }
      await prefs.setStringList(_kQueueKey, list);
    } catch (e) {
      debugPrint('[CrashReporter] enqueue failed: $e');
    }
  }
}

/// ⭐ Vlna „Tvůj server“ (27. 10. 2026): adresa serveru z [ServerConfig].
/// Neznámá ⇒ `''` ⇒ relativní URI selže a záznam zůstane ve frontě
/// (⛔ odeslat jinam, ⛔ adresa natvrdo v kódu).
Future<String> _adresaServeru() async =>
    await ServerConfig.adresaProOdeslani() ?? '';
