import 'dart:collection';
import 'dart:io' show Platform;

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/app_build_info.dart';
import 'package:mobile/core/config/app_config.dart';
// Diagnostická telemetrie (2026-08): stav fronty/souhlasu do exportu.
import 'package:mobile/core/services/error_telemetry.dart';
// 🩺 Balík P (29. 9. 2026): trvalý log NFC čtení pera.
import 'package:mobile/core/services/pen_read_log.dart';
// AUD8-024: sdílené maskování sériových čísel (bez importního kruhu).
import 'package:mobile/core/utils/log_redaction.dart' as redaction;
import 'package:mobile/core/services/user_settings_service.dart';

/// Diagnostika (2026-07): in-memory ring buffer logů + textový export.
///
/// PROČ: aby uživatel nemusel připojovat telefon k PC/adb, když chce poslat
/// logy k problému. Override `debugPrint` v `main.dart` (nastavený JEŠTĚ PŘED
/// DI) posílá KAŽDÝ log (vč. `[DB]` SQLCipher, `[BackgroundCGM]`, `[main]`…)
/// sem přes [add]. Diagnostická obrazovka pak umí buffer zobrazit, zkopírovat
/// a exportovat/sdílet přes [gatherReport].
///
/// Tvrdá pravidla:
///  • **Nikdy neshodí appku ani logging** — vše je v try/catch, [add] je na
///    horké cestě (volá se z každého `debugPrint`), takže je co nejlevnější a
///    NIKDY nevolá `debugPrint` (žádná rekurze).
///  • **Bounded ring buffer** — drží jen posledních [_maxLines] řádků; při
///    přetečení zahazuje nejstarší (O(1) přes [ListQueue]).
///  • **Redakce citlivých údajů** — tokeny / JWT / hesla / e-maily / klíče se
///    z exportu i z displeje odstraní ([_redact], `caseSensitive: false`).
///    **Šifrovací klíč DB (SQLCipher) se nikdy nesmí objevit** — pokrývá to
///    pravidlo na `PRAGMA key`/`rekey`. Raw log žije jen v RAM (nikdy se
///    neperzistuje), redakce se aplikuje až při čtení (export/zobrazení).
class DiagnosticsService {
  DiagnosticsService({UserSettingsService? settings})
      : _settings = settings ?? UserSettingsService();

  /// Vlastní [UserSettingsService] instance → nezávislé na tom, zda už běží DI
  /// (stejná filozofie jako `CrashReporter`). Jen čte secure storage.
  final UserSettingsService _settings;

  /// Globální singleton — plní ho override `debugPrint` v `main.dart`, čte ho
  /// diagnostická obrazovka. Registrován i v `injection.dart` (týž objekt).
  static final DiagnosticsService instance = DiagnosticsService();

  /// Kolik posledních řádků držet v paměti (task: ~2000).
  static const int _maxLines = 2000;

  /// Tvrdý strop délky jednoho řádku, ať jeden obří log nezhltne paměť.
  static const int _maxLineLen = 2000;

  /// Ring buffer. [ListQueue] = O(1) addLast/removeFirst (na rozdíl od
  /// `List.removeAt(0)`, které je O(n)).
  final ListQueue<String> _buffer = ListQueue<String>();

  /// Počet aktuálně držených řádků.
  int get bufferedLineCount => _buffer.length;

  /// Přidá zprávu do bufferu. Volá se z override `debugPrint` pro KAŽDÝ log.
  /// Víceřádkové zprávy (např. stack trace) se rozdělí, ať „počet řádků" i
  /// zobrazení dávají smysl. NIKDY nevyhazuje výjimku a NIKDY nevolá debugPrint.
  void add(String message) {
    try {
      final ts = _hms(DateTime.now());
      final indent = ' ' * ts.length;
      final lines = message.split('\n');
      for (var i = 0; i < lines.length; i++) {
        var text = lines[i];
        if (text.length > _maxLineLen) {
          text = '${text.substring(0, _maxLineLen)}…(oříznuto)';
        }
        _buffer.addLast('${i == 0 ? ts : indent}  $text');
        if (_buffer.length > _maxLines) {
          _buffer.removeFirst();
        }
      }
    } catch (_) {
      // Logging se nikdy nesmí stát příčinou pádu.
    }
  }

  /// Posledních [limit] řádků, REDIGOVANÝCH — pro zobrazení na obrazovce.
  List<String> recentRedactedLines({int limit = 500}) {
    try {
      final all = _buffer.toList(growable: false);
      final start = all.length > limit ? all.length - limit : 0;
      return <String>[
        for (final line in all.getRange(start, all.length)) _redact(line),
      ];
    } catch (_) {
      return const <String>[];
    }
  }

  /// Sestaví kompletní textový report: hlavička (čas / verze / platforma),
  /// stav syncu, health background monitoringu a redigovaný ring buffer logů.
  /// Best-effort — každá sekce má vlastní try/catch, ať dílčí selhání nezruší
  /// celý export.
  Future<String> gatherReport() async {
    final buf = StringBuffer();
    final nowUtc = DateTime.now().toUtc();

    buf.writeln('=== GlucoBite — Diagnostika ===');
    buf.writeln('Čas (UTC):        ${nowUtc.toIso8601String()}');
    buf.writeln('Čas (lokální):    ${DateTime.now().toIso8601String()}');
    buf.writeln('Verze:            $_appVersion');
    buf.writeln('Build:            ${AppConfig.isDebugMode ? "Debug" : "Release"}');
    buf.writeln('Platforma:        $_platform ($_osVersion)');
    buf.writeln('Řádků v bufferu:  ${_buffer.length} (max $_maxLines)');
    buf.writeln('');

    // --- Stav syncu (UserSettingsService) ---
    buf.writeln('--- Stav syncu ---');
    try {
      final full = await _settings.getLastSyncTimestamp();
      final attempt = await _settings.getLastSyncAttempt();
      final partial = await _settings.getLastPartialSync();
      final error = await _settings.getLastSyncError();
      buf.writeln('Poslední PLNÝ úspěch:  ${_iso(full)}');
      buf.writeln('Poslední pokus:        ${_iso(attempt)}');
      buf.writeln('Poslední částečný:     ${_iso(partial)}');
      buf.writeln('Poslední chyba:        ${error.isEmpty ? "—" : _redact(error)}');
    } catch (e) {
      buf.writeln('(nepodařilo se načíst stav syncu: ${_redact(e.toString())})');
    }
    buf.writeln('');

    // --- Health background monitoringu (SharedPreferences, klíče bg_*) ---
    // Pozn.: periodický CGM fetch běží v samostatném isolate (jeho debugPrint
    // logy sem NEtečou), proto se jeho stav čte z těchto health klíčů, které
    // background isolate zapisuje (O-04).
    buf.writeln('--- Background monitoring (health) ---');
    try {
      final prefs = await SharedPreferences.getInstance();
      String g(String key) => prefs.getString(key) ?? '—';
      buf.writeln('bg_last_attempt_at:       ${g('bg_last_attempt_at')}');
      // AUD8-005: `bg_last_success_at` = jen „cyklus doběhl" (LEGACY, umí
      // lhát). Pravdivý heartbeat je čas MĚŘENÍ + značky per cestě.
      buf.writeln('bg_last_success_at:       ${g('bg_last_success_at')} '
          '(legacy = cyklus, NE měření)');
      buf.writeln(
        'bg_last_reading_measured:  ${g('bg_last_reading_measured_at')}',
      );
      buf.writeln('bg_last_cycle_fgs_at:     ${g('bg_last_cycle_fgs_at')}');
      buf.writeln('bg_last_cycle_wm_at:      ${g('bg_last_cycle_wm_at')}');
      buf.writeln('bg_last_cycle_fg_at:      ${g('bg_last_cycle_fg_at')}');
      buf.writeln('cgm_libre_tz:            ${g('cgm_libre_tz')}');
      buf.writeln('bg_last_push_success_at:  ${g('bg_last_push_success_at')}');
      buf.writeln('bg_last_error_code:       ${g('bg_last_error_code')}');
      buf.writeln('bg_last_error_at:         ${g('bg_last_error_at')}');
      buf.writeln('bg_last_reading_source:   ${g('bg_last_reading_source')}');
      buf.writeln(
        'bg_consecutive_failures:  ${prefs.getInt('bg_consecutive_failures') ?? 0}',
      );
    } catch (e) {
      buf.writeln('(nepodařilo se načíst background health: ${_redact(e.toString())})');
    }
    buf.writeln('');

    // --- Diagnostická telemetrie chyb (2026-08) ---
    // POZITIVNÍ DETEKCE: nestačí, že se „nic nehlásí". Tady je vidět STAV —
    // kolik chyb čeká ve frontě, jestli je souhlas `analytics_diagnostics`
    // udělen (bez něj se ZÁMĚRNĚ neodesílá nic) a kdy se naposledy povedlo
    // odeslat. Ticho bez těchhle čísel by se dalo splést s „všechno funguje".
    buf.writeln('--- Telemetrie chyb (app_error_log) ---');
    try {
      final snap = await ErrorTelemetry.instance.healthSnapshot();
      buf.writeln('Souhlas (analytics_diagnostics): ${snap['consent'] ?? '—'}');
      buf.writeln('Ve frontě k odeslání:            ${snap['queued'] ?? '—'}');
      buf.writeln('Poslední úspěšné odeslání:       ${snap['last_sent_at'] ?? '—'}');
      buf.writeln('Neúspěšných pokusů v řadě:       ${snap['failures'] ?? '—'}');
      buf.writeln('Zahozeno (přetečení fronty):     ${snap['dropped'] ?? '—'}');
    } catch (e) {
      buf.writeln('(nepodařilo se načíst stav telemetrie: ${_redact(e.toString())})');
    }
    buf.writeln('');

    // --- 🩺 Balík P: NFC čtení pera (trvalý log, přežije restart) ---
    // Jen fáze, důvody konce, počty a stav ukončení asociace — ⛔ žádné
    // jednotky ani časy dávek. Pero jen jako otisk (maskSerial).
    buf.writeln('--- NFC čtení pera (posledních ${PenReadLog.maxEntries}) ---');
    try {
      final lines = await PenReadLog.exportLines();
      if (lines.isEmpty) buf.writeln('(žádné záznamy)');
      for (final line in lines) {
        buf.writeln(_redact(line));
      }
    } catch (e) {
      buf.writeln('(nepodařilo se načíst log pera: ${_redact(e.toString())})');
    }
    buf.writeln('');

    // --- Logy (redigované) ---
    // Snapshot do listu → žádné riziko concurrent-modification, kdyby během
    // exportu přišel nový log.
    final snapshot = _buffer.toList(growable: false);
    buf.writeln(
      '--- Logy (posledních ${snapshot.length} řádků, '
      'citlivé údaje redigovány) ---',
    );
    try {
      for (final line in snapshot) {
        buf.writeln(_redact(line));
      }
    } catch (e) {
      buf.writeln('(chyba při čtení bufferu: ${_redact(e.toString())})');
    }

    return buf.toString();
  }

  // ── Redakce ────────────────────────────────────────────────────────────────

  /// Odstraní z textu potenciální tajemství / PHI: Bearer/JWT tokeny, hesla,
  /// PINy, API klíče, e-maily, **SQLCipher klíč DB** (`PRAGMA key/rekey`),
  /// sériová čísla zařízení a klinické hodnoty (glykémie / dávka / sacharidy).
  ///
  /// Diagnostická telemetrie (2026-08): implementace se PŘESTĚHOVALA do
  /// `core/utils/log_redaction.dart::redactTechnical`, aby ruční export
  /// (tahle třída) a automatické odesílání chyb (`ErrorTelemetry`) říkaly
  /// PŘESNĚ TOTÉŽ. Dvě sady pravidel = jedna z nich zaostane; přesně tak
  /// vznikl AUD8-024. Export tím navíc nově maskuje i klinické hodnoty.
  ///
  /// Záměrně NEredigujeme obecná čísla (rozbilo by to stack trace); cílíme na
  /// jasně identifikovatelné vzory.
  static String _redact(String input) => redaction.redactTechnical(input);

  /// AUD8-024: sériové číslo → stabilní neidentifikující otisk.
  /// Implementace žije v `core/utils/log_redaction.dart` (sdílená s driverem
  /// pera, aby log i export říkaly totéž a nevznikl importní kruh).
  static String maskSerial(String? serial) => redaction.maskSerial(serial);

  // ── Metadata ─────────────────────────────────────────────────────────────

  /// Verze aplikace — ⭐ jediný zdroj je [AppBuildInfo], stejně jako
  /// v `CrashReporter` i v Nastavení. Export diagnostiky se tím ⛔ nemůže
  /// rozejít s tím, co vidí tester na obrazovce.
  static String get _appVersion => AppBuildInfo.display;

  static String get _platform {
    try {
      return Platform.operatingSystem; // 'android' / 'ios'
    } catch (_) {
      return 'unknown';
    }
  }

  static String get _osVersion {
    try {
      return Platform.operatingSystemVersion; // např. 'Android 14 (API 34)'
    } catch (_) {
      return 'unknown';
    }
  }

  static String _iso(DateTime? t) => t?.toIso8601String() ?? '—';

  /// `HH:mm:ss.SSS` bez závislosti na `intl`.
  static String _hms(DateTime t) {
    String two(int n) => n.toString().padLeft(2, '0');
    String three(int n) => n.toString().padLeft(3, '0');
    return '${two(t.hour)}:${two(t.minute)}:${two(t.second)}'
        '.${three(t.millisecond)}';
  }
}
