/// ════════════════════════════════════════════════════════════════════════
/// 🩺 Balík P (incident NovoPen Echo Plus 29. 9. 2026, kap. 3.4) —
/// „Dávky neznámé velikosti" z pera.
///
/// PROČ: pero občas zapíše záznam S ČASEM, ale BEZ velikosti (Dexcom ukazuje
/// „---u" / „?"). Appka ho dřív TIŠE zahodila (nvplib i náš plugin) ⇒ uživatel
/// nevěděl, že dávka proběhla, IOB bylo podhodnocené a návrh dávky mohl nabídnout
/// víc inzulinu. Porušení DK11 („nic nezmizí potichu").
///
/// TEĎ: záznam se uloží jako viditelná položka „velikost neznámá — doplň".
///   * ⛔ NENÍ to dávka v DB (`insulin_doses`) — nepočítá se jako 0 U, nesyncuje
///     se, nevstupuje do IOB ani výpočtu dávky (matematika beze změny).
///   * Uživatel ji vyřeší: „Doplnit jednotky" (ruční zápis dávky s tímto časem →
///     stav `resolved`), nebo „Nebyla to dávka" (`dismissed`).
///   * Dokud je otevřená a mladší než [kIobWarningWindow], návrh dávky / IOB
///     ukazuje varování „IOB může být vyšší".
///   * Opakovaný sken téže paměti ji ⛔ nezdvojí a vyřešenou ⛔ nevzkřísí
///     (párování: stejné pero, čas ±[kMatchWindow]).
///
/// Úložiště: secure storage (stejně jako `pen_configs`), klíč [storageKey].
/// Bez migrace Drift. Nikdy nevyhazuje ven (chyba = prázdný seznam).
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Okno, ve kterém otevřená dávka neznámé velikosti vyvolá varování u IOB /
/// návrhu dávky (DIA rychlého inzulinu ≈ 5 h, s rezervou).
const Duration kIobWarningWindow = Duration(hours: 6);

/// Stejné okno párování jako u dávek (`kPenScanMatchWindow`).
const Duration kMatchWindow = Duration(seconds: 90);

/// Starší záznamy se neukládají jako úkol „doplň" (pro IOB nemají význam),
/// jen se spočítají a ukážou v hlášce po skenu (DK11 — nic potichu).
const Duration kUnknownMaxAge = Duration(days: 14);

abstract final class PenUnknownDoseStatus {
  static const String open = 'open';
  static const String resolved = 'resolved';
  static const String dismissed = 'dismissed';
}

@immutable
class PenUnknownDose {
  const PenUnknownDose({
    required this.id,
    required this.penSerial,
    required this.timestamp,
    required this.detectedAt,
    this.status = PenUnknownDoseStatus.open,
    this.resolvedAt,
  });

  final String id;
  final String penSerial;

  /// Čas záznamu z pera (UTC).
  final DateTime timestamp;
  final DateTime detectedAt;
  final String status;
  final DateTime? resolvedAt;

  bool get isOpen => status == PenUnknownDoseStatus.open;

  PenUnknownDose copyWith({String? status, DateTime? resolvedAt}) =>
      PenUnknownDose(
        id: id,
        penSerial: penSerial,
        timestamp: timestamp,
        detectedAt: detectedAt,
        status: status ?? this.status,
        resolvedAt: resolvedAt ?? this.resolvedAt,
      );

  Map<String, Object?> toJson() => <String, Object?>{
        'id': id,
        'penSerial': penSerial,
        'ts': timestamp.toUtc().millisecondsSinceEpoch,
        'detected': detectedAt.toUtc().millisecondsSinceEpoch,
        'status': status,
        if (resolvedAt != null)
          'resolved': resolvedAt!.toUtc().millisecondsSinceEpoch,
      };

  static PenUnknownDose? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['id'];
    final serial = raw['penSerial'];
    final ts = raw['ts'];
    final detected = raw['detected'];
    if (id is! String || serial is! String || ts is! num) return null;
    final resolved = raw['resolved'];
    final status = raw['status'];
    return PenUnknownDose(
      id: id,
      penSerial: serial,
      timestamp: DateTime.fromMillisecondsSinceEpoch(ts.toInt(), isUtc: true),
      detectedAt: DateTime.fromMillisecondsSinceEpoch(
        detected is num ? detected.toInt() : ts.toInt(),
        isUtc: true,
      ),
      status: status is String ? status : PenUnknownDoseStatus.open,
      resolvedAt: resolved is num
          ? DateTime.fromMillisecondsSinceEpoch(resolved.toInt(), isUtc: true)
          : null,
    );
  }
}

/// Výsledek uložení záznamů z jednoho skenu.
@immutable
class PenUnknownImportResult {
  const PenUnknownImportResult({
    required this.added,
    required this.alreadyKnown,
    required this.tooOld,
  });

  static const PenUnknownImportResult none = PenUnknownImportResult(
    added: <PenUnknownDose>[],
    alreadyKnown: 0,
    tooOld: 0,
  );

  /// Nově uložené (otevřené) záznamy.
  final List<PenUnknownDose> added;

  /// Záznamy, které už byly uložené dřív (i vyřešené — ty se nevzkřísí).
  final int alreadyKnown;

  /// Záznamy starší než [kUnknownMaxAge] — neukládají se, jen se hlásí.
  final int tooOld;

  int get total => added.length + alreadyKnown + tooOld;
}

class PenUnknownDoseStore {
  PenUnknownDoseStore({FlutterSecureStorage? storage})
      : _storage = storage ?? storageOverride ?? const FlutterSecureStorage();

  /// Testy: úložiště pro instance vytvořené bez parametru (sheet, karta).
  @visibleForTesting
  static FlutterSecureStorage? storageOverride;

  static const String storageKey = 'pen_unknown_doses';

  /// Strop uložených položek (nejdřív se zahazují nejstarší VYŘEŠENÉ).
  static const int maxEntries = 300;

  final FlutterSecureStorage _storage;

  Future<List<PenUnknownDose>> all() async {
    try {
      final raw = await _storage.read(key: storageKey);
      if (raw == null || raw.isEmpty) return <PenUnknownDose>[];
      final list = jsonDecode(raw);
      if (list is! List) return <PenUnknownDose>[];
      return <PenUnknownDose>[
        for (final e in list)
          if (PenUnknownDose.fromJson(e) case final PenUnknownDose d) d,
      ]..sort((a, b) => b.timestamp.compareTo(a.timestamp));
    } catch (e) {
      debugPrint('[PenUnknown] čtení selhalo: $e');
      return <PenUnknownDose>[];
    }
  }

  /// Otevřené (nevyřešené) záznamy, volitelně jen pro jedno pero, od nejnovějšího.
  Future<List<PenUnknownDose>> open({String? penSerial}) async {
    final list = await all();
    return <PenUnknownDose>[
      for (final d in list)
        if (d.isOpen && (penSerial == null || d.penSerial == penSerial)) d,
    ];
  }

  /// Otevřené záznamy mladší než [window] — pro varování u IOB / návrhu dávky.
  Future<List<PenUnknownDose>> openWithin(
    Duration window, {
    DateTime? now,
  }) async {
    final ref = (now ?? DateTime.now()).toUtc();
    final list = await open();
    return <PenUnknownDose>[
      for (final d in list)
        if (!d.timestamp.isBefore(ref.subtract(window)) &&
            !d.timestamp.isAfter(ref.add(const Duration(minutes: 5))))
          d,
    ];
  }

  /// Uloží záznamy „bez velikosti" z jednoho skenu (dedup proti všem dříve
  /// uloženým, i vyřešeným). Nikdy nevyhazuje.
  Future<PenUnknownImportResult> addFromScan(
    List<({String penSerial, DateTime timestamp})> records, {
    DateTime? now,
  }) async {
    if (records.isEmpty) return PenUnknownImportResult.none;
    final ref = (now ?? DateTime.now()).toUtc();
    try {
      final existing = await all();
      final added = <PenUnknownDose>[];
      var known = 0;
      var tooOld = 0;
      for (final r in records) {
        final ts = r.timestamp.toUtc();
        final match = [...existing, ...added].any(
          (d) =>
              d.penSerial == r.penSerial &&
              d.timestamp.difference(ts).abs() <= kMatchWindow,
        );
        if (match) {
          known++;
          continue;
        }
        if (ts.isBefore(ref.subtract(kUnknownMaxAge))) {
          tooOld++;
          continue;
        }
        added.add(
          PenUnknownDose(
            id: '${r.penSerial}@${ts.millisecondsSinceEpoch}',
            penSerial: r.penSerial,
            timestamp: ts,
            detectedAt: ref,
          ),
        );
      }
      if (added.isNotEmpty) await _write([...existing, ...added]);
      return PenUnknownImportResult(
        added: added,
        alreadyKnown: known,
        tooOld: tooOld,
      );
    } catch (e) {
      debugPrint('[PenUnknown] uložení selhalo: $e');
      return PenUnknownImportResult.none;
    }
  }

  /// „Doplnit jednotky" — dávka byla zapsána ručně.
  Future<void> markResolved(String id, {DateTime? now}) =>
      _setStatus(id, PenUnknownDoseStatus.resolved, now);

  /// „Nebyla to dávka" — uživatel záznam vědomě zavřel.
  Future<void> markDismissed(String id, {DateTime? now}) =>
      _setStatus(id, PenUnknownDoseStatus.dismissed, now);

  Future<void> _setStatus(String id, String status, DateTime? now) async {
    try {
      final list = await all();
      final updated = <PenUnknownDose>[
        for (final d in list)
          if (d.id == id)
            d.copyWith(status: status, resolvedAt: (now ?? DateTime.now()).toUtc())
          else
            d,
      ];
      await _write(updated);
    } catch (e) {
      debugPrint('[PenUnknown] změna stavu selhala: $e');
    }
  }

  Future<void> _write(List<PenUnknownDose> list) async {
    final sorted = [...list]..sort((a, b) => b.timestamp.compareTo(a.timestamp));
    // Strop: zahoď nejstarší VYŘEŠENÉ; otevřené se ⛔ nezahazují (DK11).
    while (sorted.length > maxEntries) {
      final idx = sorted.lastIndexWhere((d) => !d.isOpen);
      if (idx < 0) break;
      sorted.removeAt(idx);
    }
    await _storage.write(
      key: storageKey,
      value: jsonEncode([for (final d in sorted) d.toJson()]),
    );
  }
}
