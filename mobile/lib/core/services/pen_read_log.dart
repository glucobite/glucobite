/// ════════════════════════════════════════════════════════════════════════
/// 🩺 Balík P (incident NovoPen Echo Plus 29. 9. 2026, kap. 5 bod 8) —
/// TRVALÝ log NFC čtení pera pro diagnostický export.
///
/// PROČ: po incidentu nešlo zjistit, KDY a JAK čtení proběhlo — Dart log je jen
/// v paměti (restart ho smaže) a Kotlin logoval jen do logcatu. Tady zůstane
/// posledních [PenReadLog.maxEntries] čtení i po restartu appky.
///
/// Co se ukládá (⛔ žádné zdravotní hodnoty — ⛔ jednotky ani časy dávek):
///   čas konce čtení, odkud (sheet / průvodce / debug), výsledek, fáze
///   protokolu, důvod konce (prázdná dávka / watermark / chyba / cancel /
///   timeout / release…), délka, počet výměn, model pera, otisk sériového
///   čísla (`maskSerial`), POČTY záznamů (platné / bez velikosti), stav
///   ukončení asociace (RLRQ/RLRE), třída chyby.
///
/// Úložiště: SharedPreferences (JSON řádky). Nikdy nevyhazuje.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

class PenReadLog {
  PenReadLog._();

  static const String prefsKey = 'pen_nfc_read_log_v1';
  static const int maxEntries = 50;

  /// Klíče, které se ze záznamu nativní relace přebírají (vše počty / stavy).
  static const List<String> nativeKeys = <String>[
    'phase',
    'end_reason',
    'exchanges',
    'transceives',
    'batches',
    'duration_ms',
    'valid_count',
    'unknown_count',
    'exponent_anomalies',
    'non_ok_status',
    'release_sent',
    'release_confirmed',
    'released_by_pen',
    'aborted_by_pen',
    'rlre_sent',
    'error_class',
    'model',
  ];

  /// Přidá jeden záznam. [native] = `read_log` z Kotlinu (nebo `details`
  /// chyby), filtruje se na [nativeKeys].
  static Future<void> append({
    required String source,
    required String outcome,
    String? code,
    String? serialMask,
    Map<Object?, Object?>? native,
    int? dartDurationMs,
    DateTime? now,
  }) async {
    try {
      final entry = <String, Object?>{
        'at': (now ?? DateTime.now()).toIso8601String(),
        'source': source,
        'outcome': outcome,
        if (code != null) 'code': code,
        if (serialMask != null) 'serial': serialMask,
        if (dartDurationMs != null) 'dart_ms': dartDurationMs,
      };
      if (native != null) {
        for (final k in nativeKeys) {
          final v = native[k];
          if (v is num || v is bool || v is String) entry[k] = v;
        }
      }
      final prefs = await SharedPreferences.getInstance();
      final list = List<String>.of(prefs.getStringList(prefsKey) ?? const []);
      list.add(jsonEncode(entry));
      while (list.length > maxEntries) {
        list.removeAt(0);
      }
      await prefs.setStringList(prefsKey, list);
    } catch (_) {
      // Log nesmí nikdy shodit čtení pera.
    }
  }

  /// Uložené záznamy (od nejstaršího).
  static Future<List<Map<String, Object?>>> entries() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getStringList(prefsKey) ?? const <String>[];
      return <Map<String, Object?>>[
        for (final r in raw)
          if (_decode(r) case final Map<String, Object?> m) m,
      ];
    } catch (_) {
      return const <Map<String, Object?>>[];
    }
  }

  static Map<String, Object?>? _decode(String raw) {
    try {
      final v = jsonDecode(raw);
      return v is Map<String, dynamic> ? Map<String, Object?>.from(v) : null;
    } catch (_) {
      return null;
    }
  }

  /// Řádky pro diagnostický export (jeden řádek = jedno čtení).
  static Future<List<String>> exportLines() async {
    final list = await entries();
    return <String>[for (final e in list) formatEntry(e)];
  }

  static String formatEntry(Map<String, Object?> e) {
    final b = StringBuffer()
      ..write(e['at'] ?? '?')
      ..write(' ${e['source'] ?? '?'}')
      ..write(' ${e['outcome'] ?? '?'}');
    void kv(String label, String key) {
      final v = e[key];
      if (v != null && '$v'.isNotEmpty) b.write(' $label=$v');
    }

    kv('code', 'code');
    kv('model', 'model');
    kv('pero', 'serial');
    kv('faze', 'phase');
    kv('konec', 'end_reason');
    kv('ms', 'duration_ms');
    kv('dart_ms', 'dart_ms');
    kv('vymen', 'exchanges');
    kv('apdu', 'transceives');
    kv('davek_zaznamu', 'batches');
    kv('platne', 'valid_count');
    kv('bez_velikosti', 'unknown_count');
    kv('exponent_mimo', 'exponent_anomalies');
    kv('sw_mimo_9000', 'non_ok_status');
    kv('rlrq', 'release_sent');
    kv('rlre_od_pera', 'release_confirmed');
    kv('pero_ukoncilo', 'released_by_pen');
    kv('pero_abrt', 'aborted_by_pen');
    kv('nase_rlre', 'rlre_sent');
    kv('chyba', 'error_class');
    return b.toString();
  }
}
