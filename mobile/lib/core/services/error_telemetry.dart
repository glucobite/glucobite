import 'dart:convert';
import 'dart:io' show Platform;

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server“
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/device_context.dart';
import 'package:mobile/core/utils/log_redaction.dart' as redaction;
import 'package:mobile/data/remote/auth_secure_keys.dart';

/// Diagnostická telemetrie chyb (2026-08) — sbírej chyby appky a pošli je
/// dávkově na server (`POST /api/v1/app-errors`, tabulka `app_error_log`).
///
/// PROČ VZNIKLA
/// -------------
/// Dvakrát během dvou dnů se stalo, že chybu viděl jen uživatel na displeji:
/// jednou HTTP 422, které se nikam nelogovalo (půl hodiny hádání), podruhé
/// klinický incident, který by se v datech nikdy nenašel, kdyby se po něm
/// cíleně nepátralo. Cílem je, aby se chyba **sama** dostala tam, kde ji jde
/// vyhodnotit.
///
/// ŽELEZNÁ PRAVIDLA
/// ----------------
///  * **Nikdy nezdrží ani neshodí volajícího.** [record] je fire-and-forget,
///    celé tělo v try/catch, žádné čekání na síť. Alarmy a CGM cesta se
///    telemetrie nesmí ani dotknout — proto se z horké cesty jen ZAPISUJE do
///    fronty ve SharedPreferences a odesílá se až v [flush]/[flushIfDue].
///  * **Funguje z BACKGROUND isolátu** (FGS / WorkManager), kde neběží GetIt
///    ani Drift: úložiště = SharedPreferences, síť = balíček `http`, token =
///    přímo z `FlutterSecureStorage` (stejný vzor jako
///    `BackgroundCgmService._logNotification` a `NotificationCenter`).
///  * **Souhlas: FAIL-CLOSED.** Odesílá se JEN když je v cache uložen udělený
///    souhlas s účelem [consentPurpose] = `analytics_diagnostics`. Neznámý,
///    zastaralý (> [_consentTtl]) nebo odvolaný souhlas ⇒ **neodesílá se nic**.
///    Lokální zápis do fronty je OK (fronta se při odvolání zahodí).
///    Cache plní `ConsentsRepository` (jediné místo, které zná stav souhlasu)
///    a odpověď serveru 403 (odvolání mezitím).
///  * **Kontext zařízení jednou za dávku.** Model telefonu, výrobce a verze
///    systému staví [DeviceContext] (cachovaně, nikdy nehází) a připojují se
///    k CELÉ dávce v [_send] — ne ke každému záznamu. Jsou to jen KATEGORICKÉ
///    údaje („samsung SM-S911B", „Android 15 (SDK 35)"); **žádný identifikátor
///    zařízení** (viz [privacyNote]).
///  * **ŽÁDNÉ PHI.** Payload má pevný tvar (technická pole) a každý volný text
///    projde `redactTechnical` z `core/utils/log_redaction.dart`. Server to
///    redaguje ještě jednou (klientovi se nevěří) a volný text ukládá
///    šifrovaně.
///  * **Nikdy se nezacyklí.** Odeslání jede přes `http`, NE přes Dio → chyba
///    odeslání telemetrie neprojde interceptorem a nevyrobí další záznam.
///
/// Vztah k ostatním logům:
///  * `CrashReporter` (O-03) = e-mail majiteli o PÁDU. Zůstává beze změny.
///  * `AppEventLogger` (F4) = telemetrie CHOVÁNÍ (co appka nabídla, co
///    uživatel udělal), jde přes Drift + sync. Zůstává beze změny.
///  * `ErrorTelemetry` (tohle) = provozní CHYBY, dotazovatelné a agregovatelné.
class ErrorTelemetry {
  ErrorTelemetry._();

  /// Globální singleton — používají ho globální error handlery v `main.dart`
  /// (nastavené JEŠTĚ PŘED DI), Dio interceptor i background isolát.
  static final ErrorTelemetry instance = ErrorTelemetry._();

  /// Účel souhlasu. **Přesný klíč** dohodnutý se consent vrstvou.
  static const String consentPurpose = 'analytics_diagnostics';

  // ── SharedPreferences klíče ────────────────────────────────────────────
  /// Fronta neodeslaných chyb (JSON řádky, nejstarší první).
  static const String kQueueKey = 'err_telemetry_queue_v1';

  /// Cache stavu souhlasu `analytics_diagnostics` (bool) + kdy byl ověřen.
  /// PROČ SharedPreferences: background isolát se na server ptát nemůže
  /// (nemá DI ani spolehlivě secure storage), a stav souhlasu musí znát.
  static const String kConsentGrantedKey = 'diag_consent_analytics_diagnostics';
  static const String kConsentCheckedAtKey = 'diag_consent_checked_at';

  /// Backoff: dřív než v tenhle čas se o odeslání nepokoušej (epoch ms).
  static const String kNextAttemptKey = 'err_telemetry_next_attempt_at';
  static const String kFailureCountKey = 'err_telemetry_failures';
  static const String kLastSentKey = 'err_telemetry_last_sent_at';
  static const String kLastFlushAtKey = 'err_telemetry_last_flush_at';

  /// Kolik záznamů se zahodilo kvůli přetečení fronty (jen pro diagnostiku).
  static const String kDroppedKey = 'err_telemetry_dropped_count';

  // ── Limity ─────────────────────────────────────────────────────────────
  /// Ring buffer fronty. 200 × ~1 kB ≈ 200 kB v prefs — strop, který přežije
  /// i delší výpadek sítě, ale nezahltí úložiště.
  static const int _maxQueue = 200;

  /// Kolik chyb pošleme v jednom requestu (server bere max 200).
  static const int _batchSize = 50;

  /// Jak často se smí flushovat z „průběžných" spouštěčů (resume, background
  /// cyklus). Chrání baterii i data: víc než 4 requesty/hodinu tahle featura
  /// v klidovém stavu neudělá.
  static const Duration _minFlushInterval = Duration(minutes: 15);

  /// Jak dlouho věříme uložené odpovědi o souhlasu. Po vypršení je stav
  /// „neznámý" ⇒ fail-closed (neodesílá se). Cache obnovuje start appky.
  static const Duration _consentTtl = Duration(days: 45);

  /// Okno, ve kterém se OPAKOVANÁ táž chyba slučuje do jednoho záznamu
  /// (`occurrence_count`) místo tvorby nových řádků.
  static const Duration _coalesceWindow = Duration(minutes: 10);

  // Limity délky jednotlivých polí (server má vlastní, tohle šetří payload).
  static const int _maxMessage = 600;
  static const int _maxStack = 4000;
  static const int _maxBody = 600;
  static const int _maxContext = 300;

  static const _uuid = Uuid();

  /// Klient se sdíleným spojením (keep-alive). Žije po dobu isolátu.
  static final http.Client _client = http.Client();

  /// ⛔ Jen pro testy (V5-E, M44): podvržený HTTP klient (jinak [_client]).
  @visibleForTesting
  static http.Client? debugClient;

  /// ⛔ Jen pro testy (V5-E, M44): podvržené čtení tokenu (jinak trezor —
  /// ten v testech nemá nativní stranu).
  @visibleForTesting
  static Future<String?> Function()? debugAccessToken;

  bool _flushing = false;

  /// Poslední známá obrazovka (nastavuje router / stránky). Jen slug, nikdy
  /// titulek s daty. Statika je per-isolát — v backgroundu prostě null.
  static String? _currentScreen;

  /// Nastav aktuální obrazovku. Přijímá slug (`bolus_calculator`) i cestu
  /// routeru (`/meal-detail/8123`) — cesta se normalizuje na
  /// `meal_detail_id`, tedy **bez konkrétních ID** (ta jsou identifikátory
  /// záznamů a jen by tříštila agregaci).
  static void setCurrentScreen(String? screen) {
    if (screen == null || screen.trim().isEmpty) {
      _currentScreen = null;
      return;
    }
    final segments = screen
        .toLowerCase()
        .split('/')
        .where((s) => s.isNotEmpty)
        .map((s) {
      if (RegExp(r'^\d+$').hasMatch(s)) return 'id';
      if (RegExp(r'^[0-9a-f-]{16,}$').hasMatch(s)) return 'id';
      return s.replaceAll(RegExp('[^a-z0-9_-]+'), '_');
    });
    final slug = segments.join('_');
    _currentScreen = slug.isEmpty
        ? null
        : (slug.length <= 60 ? slug : slug.substring(0, 60));
  }

  static String? get currentScreen => _currentScreen;

  // ── Veřejné vstupní body ────────────────────────────────────────────────

  /// Neošetřená Flutter chyba (`FlutterError.onError`).
  Future<void> recordFlutterError(FlutterErrorDetails details) => record(
        source: 'flutter_error',
        severity: 'fatal',
        errorKind: _kindOf(details.exception),
        message: details.exceptionAsString(),
        stack: details.stack?.toString(),
        context: details.context?.toString(),
      );

  /// Neodchycená chyba (`runZonedGuarded`, `PlatformDispatcher.onError`).
  Future<void> recordUncaught(
    Object error,
    StackTrace? stack, {
    String source = 'zone_error',
  }) =>
      record(
        source: source,
        severity: 'fatal',
        errorKind: _kindOf(error),
        message: error.toString(),
        stack: stack?.toString(),
      );

  /// Selhání na pozadí (CGM pull, sync, NFC, notifikace). [code] je stabilní
  /// kód chyby, který background smyčka už dnes ukládá do
  /// `bg_last_error_code` — sjednocujeme to, ať „poslední chyba" není jen
  /// lokální řetězec, ale i řádek na serveru.
  Future<void> recordBackgroundFailure(
    String code, {
    Object? error,
    StackTrace? stack,
    String? context,
    String severity = 'error',
  }) =>
      record(
        source: 'background',
        severity: severity,
        errorKind: error == null ? code : _kindOf(error),
        errorCode: code,
        message: error?.toString(),
        stack: stack?.toString(),
        context: context,
      );

  /// HTTP chyba z API vrstvy (volá `ErrorTelemetryInterceptor`).
  /// [responseBody] je TĚLO odpovědi — přesně to, kde je nově česká hláška;
  /// prochází redakcí a ořezem.
  ///
  /// [errorCode] a [severity] jsou **nepovinné přebití**. `null` = odvoď ze
  /// stavového kódu jako dosud (⛔ tudy žádná změna chování). Naplňuje je
  /// jediný volající — `ErrorTelemetryInterceptor` — a jen tehdy, když
  /// `HttpConflictPolicy` označí odpověď za OČEKÁVANÝ provoz (duplicitní
  /// push). ⛔ Nepoužívat jako obecný ztišovač: pravidlo „co je očekávané"
  /// patří do `http_conflict_policy.dart`, ⛔ ne sem a ⛔ ne na volající.
  Future<void> recordHttpError({
    required String errorKind,
    required String method,
    required String endpoint,
    int? statusCode,
    String? message,
    String? responseBody,
    String? stack,
    String? errorCode,
    String? severity,
  }) =>
      record(
        source: 'http',
        severity: severity ??
            ((statusCode != null && statusCode >= 500) ? 'error' : 'warning'),
        errorKind: errorKind,
        errorCode:
            errorCode ?? (statusCode == null ? null : 'http_$statusCode'),
        httpStatus: statusCode,
        httpMethod: method,
        endpoint: endpoint,
        message: message,
        responseBody: responseBody,
        stack: stack,
      );

  /// Ruční hlášení odkudkoli.
  Future<void> recordError(
    Object error,
    StackTrace? stack, {
    String source = 'manual',
    String? code,
    String? context,
  }) =>
      record(
        source: source,
        severity: 'error',
        errorKind: _kindOf(error),
        errorCode: code,
        message: error.toString(),
        stack: stack?.toString(),
        context: context,
      );

  // ── Jádro: zápis do fronty ──────────────────────────────────────────────

  /// Zapiš chybu do lokální fronty. **Nikdy neodesílá** a nikdy nevyhazuje.
  ///
  /// Odesílá se až v [flush] / [flushIfDue] — právě proto, že tohle se volá
  /// i z horkých cest (alarm, CGM smyčka) a nesmí je o nic zdržet.
  Future<void> record({
    required String source,
    required String errorKind,
    String severity = 'error',
    String? errorCode,
    int? httpStatus,
    String? httpMethod,
    String? endpoint,
    String? screen,
    String? message,
    String? stack,
    String? responseBody,
    String? context,
  }) async {
    try {
      final entry = _buildEntry(
        source: source,
        severity: severity,
        errorKind: errorKind,
        errorCode: errorCode,
        httpStatus: httpStatus,
        httpMethod: httpMethod,
        endpoint: endpoint,
        screen: screen ?? _currentScreen,
        message: message,
        stack: stack,
        responseBody: responseBody,
        context: context,
      );
      if (entry == null) return;
      await _enqueue(entry);
    } catch (e) {
      // Telemetrie chyb se NIKDY nesmí stát příčinou další chyby.
      debugPrint('[ErrorTelemetry] record failed: $e');
    }
  }

  Map<String, dynamic>? _buildEntry({
    required String source,
    required String errorKind,
    required String severity,
    String? errorCode,
    int? httpStatus,
    String? httpMethod,
    String? endpoint,
    String? screen,
    String? message,
    String? stack,
    String? responseBody,
    String? context,
  }) {
    // POZOR: každý volný text jde přes redakci. Struktura je pevná — klient
    // nemá kam přidat vlastní pole (server má stejný allowlist).
    final kind = redaction.sanitizeForTelemetry(errorKind.split('\n').first, 80);
    if (kind == null) return null;

    final detail = <String, String>{};
    void put(String key, String? value, int max) {
      final cleaned = redaction.sanitizeForTelemetry(value, max);
      if (cleaned != null) detail[key] = cleaned;
    }

    put('message', message, _maxMessage);
    put('stack', stack, _maxStack);
    put('response_excerpt', responseBody, _maxBody);
    put('context', context, _maxContext);

    return <String, dynamic>{
      'occurred_at': DateTime.now().toUtc().toIso8601String(),
      'source': source,
      'severity': severity,
      'error_kind': kind,
      if (errorCode != null)
        'error_code': redaction.sanitizeForTelemetry(errorCode, 60),
      if (httpStatus != null) 'http_status': httpStatus,
      if (httpMethod != null) 'http_method': httpMethod.toUpperCase(),
      if (endpoint != null) 'endpoint': _templatePath(endpoint),
      if (screen != null) 'screen': screen,
      // ── Kontext prostředí ────────────────────────────────────────────────
      // Model telefonu, výrobce a verze systému se posílají JEDNOU ZA DÁVKU
      // (klíč `device` v [_send]), ne u každého záznamu — jsou pro celé
      // zařízení stejné a opakování se navíc slučuje do `occurrence_count`.
      //
      // VÝJIMKA: `app_version` zůstává U ZÁZNAMU. Je to JEDINÉ z těch polí,
      // které se může uvnitř jedné fronty legitimně lišit — chyba zapsaná
      // před aktualizací APK se může odeslat až po ní a otázka „od které
      // verze se to rozbilo" je přesně ta, kvůli které tohle celé je.
      // Když verzi (ještě) neznáme, pole se VYNECHÁ a server ji doplní
      // z kontextu dávky; radši prázdno než zrcadlená konstanta, která lže.
      if (DeviceContext.knownAppVersion != null)
        'app_version': DeviceContext.knownAppVersion,
      // `platform` je zadarmo z `dart:io` a funguje i v background isolátu bez
      // pluginů — necháváme ho u záznamu jako pojistku, kdyby kontext dávky
      // chyběl.
      'platform': _platform,
      'occurrence_count': 1,
      if (detail.isNotEmpty) 'detail': detail,
      'idempotency_key': _uuid.v4(),
    };
  }

  /// Ulož do fronty. Opakování téže chyby v okně [_coalesceWindow] jen zvýší
  /// `occurrence_count` — jinak by zacyklený retry vyrobil tisíce řádků
  /// (a spálil baterii i data).
  Future<void> _enqueue(Map<String, dynamic> entry) async {
    final prefs = await SharedPreferences.getInstance();
    // Cross-isolate: frontu může plnit i background isolát → čti čerstvá data.
    try {
      await prefs.reload();
    } catch (_) {}

    // Defenzivní kopie: `getStringList` může vrátit list navázaný na interní
    // cache pluginu — mutovat ho přímo je nedefinované chování.
    final list = List<String>.from(
      prefs.getStringList(kQueueKey) ?? const <String>[],
    );
    final fp = _fingerprint(entry);
    final now = DateTime.now().toUtc();

    for (var i = list.length - 1; i >= 0; i--) {
      try {
        final existing = jsonDecode(list[i]) as Map<String, dynamic>;
        if (_fingerprint(existing) != fp) continue;
        final ts = DateTime.tryParse('${existing['occurred_at']}');
        if (ts == null || now.difference(ts) > _coalesceWindow) break;
        existing['occurrence_count'] =
            ((existing['occurrence_count'] as int?) ?? 1) + 1;
        // occurred_at ZŮSTÁVÁ na prvním výskytu — ať je vidět, kdy to začalo.
        list[i] = jsonEncode(existing);
        await prefs.setStringList(kQueueKey, list);
        return;
      } catch (_) {
        // poškozený záznam → ignoruj (zahodí se při odesílání)
      }
    }

    list.add(jsonEncode(entry));
    if (list.length > _maxQueue) {
      final dropped = list.length - _maxQueue;
      list.removeRange(0, dropped);
      await prefs.setInt(
        kDroppedKey,
        (prefs.getInt(kDroppedKey) ?? 0) + dropped,
      );
    }
    await prefs.setStringList(kQueueKey, list);
  }

  /// Lokální grupovací klíč pro slučování opakování. Server si počítá vlastní
  /// fingerprint — tomuhle se nevěří, je jen na dedup ve frontě.
  static String _fingerprint(Map<String, dynamic> e) =>
      '${e['error_kind']}|${e['error_code']}|${e['http_status']}'
      '|${e['endpoint']}|${e['screen']}|${e['source']}';

  static int _pocetVyskytu(Map<String, dynamic> e) {
    final n = e['occurrence_count'];
    return (n is int && n > 0) ? n : 1;
  }

  /// ⭐ M44 (V5-E): co z [current] (aktuální fronta po odeslání) zůstane.
  ///
  /// [odeslano] = idempotency_key → kolik výskytů (`occurrence_count`) pod
  /// tím klíčem ODEŠLO. Mezitím mohl [_enqueue] stejnou chybu sloučit do
  /// téhož řádku (počet +1) — ⛔ ty nové výskyty ale na serveru nejsou.
  ///
  /// * klíč odeslán a počet se nezměnil ⇒ řádek pryč (hotovo);
  /// * klíč odeslán, ale počet mezitím VZROSTL ⇒ řádek zůstane jen s
  ///   ROZDÍLEM a s NOVÝM klíčem ([novyKlic]) — pod starým ho server už má
  ///   (idempotence) a druhé odeslání by zahodil;
  /// * klíč neodeslán ⇒ beze změny;
  /// * poškozený řádek ⇒ pryč (nikdy se neodešle, jen by tam hnil).
  @visibleForTesting
  static List<String> zbytekFrontyPoOdeslani(
    List<String> current,
    Map<String, int> odeslano, {
    required String Function() novyKlic,
  }) {
    final remaining = <String>[];
    for (final raw in current) {
      try {
        final decoded = jsonDecode(raw) as Map<String, dynamic>;
        final key = decoded['idempotency_key'];
        final poslano = key is String ? odeslano[key] : null;
        if (poslano == null) {
          remaining.add(raw); // neodesláno → nech být
          continue;
        }
        final nyni = _pocetVyskytu(decoded);
        if (nyni <= poslano) continue; // odesláno celé
        decoded['occurrence_count'] = nyni - poslano;
        decoded['idempotency_key'] = novyKlic();
        remaining.add(jsonEncode(decoded));
      } catch (_) {
        // poškozený řádek → zahoď
      }
    }
    return remaining;
  }

  // ── Odesílání ───────────────────────────────────────────────────────────

  /// Odešli frontu, pokud od posledního pokusu uplynul [_minFlushInterval]
  /// a neběží backoff. Tohle volají PRŮBĚŽNÉ spouštěče (resume appky,
  /// background cyklus) — je to levné a nikdy to nezdrží volajícího.
  Future<void> flushIfDue() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      try {
        await prefs.reload();
      } catch (_) {}
      final last = prefs.getInt(kLastFlushAtKey) ?? 0;
      final elapsed = DateTime.now().millisecondsSinceEpoch - last;
      if (elapsed < _minFlushInterval.inMilliseconds) return;
      await flush();
    } catch (e) {
      debugPrint('[ErrorTelemetry] flushIfDue failed: $e');
    }
  }

  /// Odešli frontu na server. Best-effort, single-flight, nikdy nevyhazuje.
  ///
  /// Volá se při startu appky (po přihlášení) a z [flushIfDue]. Bez souhlasu
  /// NEODESÍLÁ (a při odvolání frontu zahodí).
  Future<void> flush() async {
    if (_flushing) return;
    _flushing = true;
    try {
      final prefs = await SharedPreferences.getInstance();
      try {
        await prefs.reload();
      } catch (_) {}
      await prefs.setInt(
        kLastFlushAtKey,
        DateTime.now().millisecondsSinceEpoch,
      );

      // 1) CONSENT GATE — fail-closed.
      final consent = _consentState(prefs);
      if (consent != _Consent.granted) {
        if (consent == _Consent.revoked) {
          // Odvolaný souhlas → co se nasbíralo, zahoď (neodesílat NIKDY).
          await prefs.remove(kQueueKey);
        }
        // Neznámý stav (nikdy neověřeno / prošlá cache) → nech ve frontě,
        // ale NEODESÍLEJ. Cache obnoví ConsentsRepository při startu.
        return;
      }

      // 2) Backoff po předchozím selhání.
      final nextAt = prefs.getInt(kNextAttemptKey) ?? 0;
      if (DateTime.now().millisecondsSinceEpoch < nextAt) return;

      final list = prefs.getStringList(kQueueKey) ?? <String>[];
      if (list.isEmpty) return;

      final token = await _accessToken(prefs);
      if (token == null) return; // nepřihlášen → zkusíme příště

      // Kontext zařízení (model / výrobce / verze systému / verze APK).
      // Zjišťuje se JEDNOU za isolát (memo + cache v prefs) a připojí se
      // k CELÉ dávce. Když se ho nepodaří zjistit, je `null` a dávka se pošle
      // bez něj — sloupce na serveru jsou nullable a chyba je cennější než
      // její kontext.
      Map<String, Object?>? device;
      try {
        device = await DeviceContext.instance.resolve();
      } catch (e) {
        debugPrint('[ErrorTelemetry] device context failed: $e');
      }

      var sentUpTo = 0;
      // Klíče, které JSME odeslali (nebo zahodili jako poškozené), a ⭐ M44
      // KOLIK výskytů (`occurrence_count`) jsme pod každým odeslali. Frontu
      // pak uklidíme podle NICH, ne podle indexů — mezitím do ní totiž mohl
      // přibýt záznam z background isolátu a index-based sublist by ho snědl.
      final doneCounts = <String, int>{};
      while (sentUpTo < list.length) {
        final chunk = list.skip(sentUpTo).take(_batchSize).toList();
        final payload = <Map<String, dynamic>>[];
        final chunkCounts = <String, int>{};
        for (final raw in chunk) {
          try {
            final decoded = jsonDecode(raw) as Map<String, dynamic>;
            payload.add(decoded);
            final key = decoded['idempotency_key'];
            if (key is String) {
              chunkCounts[key] = _pocetVyskytu(decoded);
            }
          } catch (_) {
            // poškozený řádek → tiše zahoď (bere se jako odeslaný)
          }
        }
        final result = payload.isEmpty
            ? _SendResult.ok
            : await _send(payload, token, device);
        if (result == _SendResult.consentDenied) {
          // Souhlas byl mezitím odvolán na serveru → sjednoť lokální stav.
          await prefs.setBool(kConsentGrantedKey, false);
          await prefs.setString(
            kConsentCheckedAtKey,
            DateTime.now().toUtc().toIso8601String(),
          );
          await prefs.remove(kQueueKey);
          return;
        }
        if (result != _SendResult.ok) {
          break; // síť/server mimo → zbytek nech na příště
        }
        sentUpTo += chunk.length;
        doneCounts.addAll(chunkCounts);
      }

      // Úklid fronty podle ODESLANÝCH KLÍČŮ nad ČERSTVÝM stavem prefs — co
      // mezitím přibylo (jiný isolát), zůstane. Bez tohohle by se záznam
      // vzniklý během odesílání ztratil.
      try {
        await prefs.reload();
      } catch (_) {}
      final current = prefs.getStringList(kQueueKey) ?? const <String>[];
      final remaining = zbytekFrontyPoOdeslani(
        current,
        doneCounts,
        novyKlic: _uuid.v4,
      );
      await prefs.setStringList(kQueueKey, remaining);

      if (sentUpTo > 0) {
        await prefs.setInt(kFailureCountKey, 0);
        await prefs.remove(kNextAttemptKey);
        await prefs.setString(
          kLastSentKey,
          DateTime.now().toUtc().toIso8601String(),
        );
      } else {
        await _backoff(prefs);
      }
    } catch (e) {
      debugPrint('[ErrorTelemetry] flush failed: $e');
    } finally {
      _flushing = false;
    }
  }

  /// [device] = kontext zařízení pro CELOU dávku (viz [DeviceContext]).
  /// Obsahuje jen kategorické údaje (model, výrobce, verze systému, verze
  /// APK) — NIKDY identifikátor zařízení ani osoby.
  Future<_SendResult> _send(
    List<Map<String, dynamic>> errors,
    String token,
    Map<String, Object?>? device,
  ) async {
    try {
      final resp = await (debugClient ?? _client)
          .post(
            Uri.parse('${await _adresaServeru()}${ApiConstants.appErrorsPath}'),
            headers: {
              'Authorization': 'Bearer $token',
              'Content-Type': 'application/json',
            },
            body: jsonEncode(<String, dynamic>{
              'errors': errors,
              if (device != null && device.isNotEmpty) 'device': device,
            }),
          )
          .timeout(const Duration(seconds: 12));
      if (resp.statusCode >= 200 && resp.statusCode < 300) {
        return _SendResult.ok;
      }
      if (resp.statusCode == 403) return _SendResult.consentDenied;
      // 400/422 = server dávku nepřijme (kontrakt); zahodit ji je lepší než
      // zacyklit se na ní navždy. 401/404/5xx = zkusíme znovu později.
      if (resp.statusCode == 400 || resp.statusCode == 422) {
        debugPrint('[ErrorTelemetry] batch rejected ${resp.statusCode}');
        return _SendResult.ok;
      }
      debugPrint('[ErrorTelemetry] send HTTP ${resp.statusCode}');
      return _SendResult.retryLater;
    } catch (e) {
      debugPrint('[ErrorTelemetry] send error: $e');
      return _SendResult.retryLater;
    }
  }

  /// Exponenciální backoff: 1, 2, 4, 8 … min, strop 6 hodin. Bez toho by
  /// offline telefon zkoušel odeslat při každém cyklu a jedl baterii.
  Future<void> _backoff(SharedPreferences prefs) async {
    final failures = (prefs.getInt(kFailureCountKey) ?? 0) + 1;
    await prefs.setInt(kFailureCountKey, failures);
    final minutes = failures >= 9 ? 360 : (1 << (failures - 1));
    final delayMs = (minutes > 360 ? 360 : minutes) * 60 * 1000;
    await prefs.setInt(
      kNextAttemptKey,
      DateTime.now().millisecondsSinceEpoch + delayMs,
    );
  }

  // ── Consent cache ───────────────────────────────────────────────────────

  /// Ulož stav souhlasu `analytics_diagnostics` do cache (volá
  /// `ConsentsRepository` — jediné místo, které stav zná).
  ///
  /// Při odvolání se fronta OKAMŽITĚ zahodí (nic, co se nasbíralo, se už
  /// neodešle).
  Future<void> updateConsentCache(bool granted) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(kConsentGrantedKey, granted);
      await prefs.setString(
        kConsentCheckedAtKey,
        DateTime.now().toUtc().toIso8601String(),
      );
      if (!granted) await prefs.remove(kQueueKey);
    } catch (e) {
      debugPrint('[ErrorTelemetry] consent cache write failed: $e');
    }
  }

  /// Odvolání souhlasu → smaž i to, co už na serveru leží.
  ///
  /// PROČ: bez tohohle by odvolaný souhlas znamenal „už nic nepřibude", ale
  /// nasbíraná diagnostika by na serveru ležela až do konce retence (30 dní).
  /// Volá se z `ConsentsRepository.revoke`. Best-effort — když to selže
  /// (offline), data zmizí nejpozději retencí; NIKDY to nesmí shodit odvolání
  /// souhlasu jako takové.
  Future<void> purgeServerSide() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final token = await _accessToken(prefs);
      if (token == null) return;
      await _client
          .delete(
            Uri.parse('${await _adresaServeru()}${ApiConstants.appErrorsPath}'),
            headers: {'Authorization': 'Bearer $token'},
          )
          .timeout(const Duration(seconds: 12));
    } catch (e) {
      debugPrint('[ErrorTelemetry] server purge failed: $e');
    }
  }

  /// Pomocník pro `ConsentsRepository`: vezmi celou mapu purpose→granted.
  /// Když v ní účel CHYBÍ, znamená to „neudělen" ⇒ fail-closed.
  Future<void> updateConsentCacheFromMap(Map<String, bool> granted) =>
      updateConsentCache(granted[consentPurpose] == true);

  _Consent _consentState(SharedPreferences prefs) {
    try {
      final granted = prefs.getBool(kConsentGrantedKey);
      if (granted == false) return _Consent.revoked;
      if (granted != true) return _Consent.unknown;
      final checked = DateTime.tryParse(
        prefs.getString(kConsentCheckedAtKey) ?? '',
      );
      if (checked == null) return _Consent.unknown;
      if (DateTime.now().toUtc().difference(checked) > _consentTtl) {
        // Prošlá cache: nevíme, jestli souhlas pořád platí → neodesílej.
        return _Consent.unknown;
      }
      return _Consent.granted;
    } catch (_) {
      return _Consent.unknown; // fail-closed
    }
  }

  /// Read-only snímek pro diagnostickou obrazovku (nikdy nehází).
  Future<Map<String, Object?>> healthSnapshot() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      try {
        await prefs.reload();
      } catch (_) {}
      return <String, Object?>{
        'queued': (prefs.getStringList(kQueueKey) ?? const <String>[]).length,
        'consent': _consentState(prefs).name,
        'last_sent_at': prefs.getString(kLastSentKey),
        'failures': prefs.getInt(kFailureCountKey) ?? 0,
        'dropped': prefs.getInt(kDroppedKey) ?? 0,
      };
    } catch (_) {
      return const <String, Object?>{};
    }
  }

  // ── Pomocné ─────────────────────────────────────────────────────────────

  /// Token pro background-safe odeslání. Stejná cesta jako
  /// `BackgroundCgmService._loadBackendAccessToken` (secure storage), jen bez
  /// legacy migrace — tu dělá background smyčka.
  Future<String?> _accessToken(SharedPreferences prefs) async {
    try {
      final podvrh = debugAccessToken;
      const storage = FlutterSecureStorage();
      final token = podvrh != null
          ? await podvrh()
          : await storage.read(key: AuthSecureKeys.accessToken);
      if (token != null && token.isNotEmpty) return token;
      return null;
    } catch (e) {
      // V background isolátu může Keystore selhat → prostě neodesíláme.
      debugPrint('[ErrorTelemetry] token read failed: $e');
      return null;
    }
  }

  static String _kindOf(Object? error) {
    if (error == null) return 'unknown';
    final type = error.runtimeType.toString();
    return type.isEmpty ? 'unknown' : type;
  }

  /// URL/cesta → šablona bez query a bez ID. Server to dělá znovu (a je
  /// autoritativní), tady je to hlavně proto, aby query s tokenem vůbec
  /// neopustila zařízení.
  static String _templatePath(String raw) {
    var s = raw.trim();
    final scheme = s.indexOf('://');
    if (scheme >= 0) {
      final rest = s.substring(scheme + 3);
      final slash = rest.indexOf('/');
      s = slash >= 0 ? rest.substring(slash) : '/';
    }
    s = s.split('?').first.split('#').first;
    if (!s.startsWith('/')) s = '/$s';
    final parts = s.split('/').map((seg) {
      if (seg.isEmpty) return seg;
      if (RegExp(r'^\d+$').hasMatch(seg)) return '{id}';
      if (RegExp(r'^[0-9a-fA-F-]{16,}$').hasMatch(seg)) return '{id}';
      return seg;
    }).toList();
    final out = parts.join('/');
    return out.length <= 120 ? out : out.substring(0, 120);
  }

  /// Verze aplikace (`1.0.0+1`), pokud už je známá — zjišťuje ji
  /// [DeviceContext] z `package_info_plus` (balíček, který v projektu už je
  /// kvůli force-update bráně). `null` = ještě nezjištěno ⇒ pole se v payloadu
  /// VYNECHÁ a server ho doplní z kontextu dávky.
  ///
  /// ⚠️ Dřív tu byla ručně zrcadlená konstanta z `pubspec.yaml`. Ta po každém
  /// bumpu verze tiše lhala — a „od které verze APK se to rozbilo" je jedna
  /// z hlavních otázek, na které má telemetrie odpovídat.
  static String? get appVersion => DeviceContext.knownAppVersion;

  static String get _platform {
    try {
      return Platform.operatingSystem;
    } catch (_) {
      return 'unknown';
    }
  }

  /// ⛔ **Do payloadu nepatří žádný identifikátor zařízení.** Model, výrobce
  /// a verze systému se berou z [DeviceContext] (allowlist + redakce);
  /// `Platform.localHostname` je na Androidu jméno telefonu zadané uživatelem
  /// („Janin Pixel"), tedy identifikátor OSOBY — a proto se nikde v téhle
  /// cestě nesmí objevit.
  static const String privacyNote =
      'device kontext = jen kategorické údaje (model, výrobce, verze systému, '
      'verze APK); žádný identifikátor zařízení';
}

enum _Consent { granted, revoked, unknown }

enum _SendResult { ok, retryLater, consentDenied }

/// ⭐ Vlna „Tvůj server“ (27. 10. 2026): adresa serveru z [ServerConfig].
/// Neznámá ⇒ `''` ⇒ relativní URI selže a záznam zůstane ve frontě
/// (⛔ odeslat jinam, ⛔ adresa natvrdo v kódu).
Future<String> _adresaServeru() async =>
    await ServerConfig.adresaProOdeslani() ?? '';
