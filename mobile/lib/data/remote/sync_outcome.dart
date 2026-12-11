import 'package:flutter/foundation.dart';

/// O-02 (Codex audit 2026-07): per-doména stav jednoho sync cyklu.
///
/// Dřív `sync()` nastavil `lastSyncTime` a zalogoval „Sync completed", pokud
/// nenastala top-level výjimka — jenže dílčí kroky (push/pull glukózy, BP, …)
/// chyby SPOLKLY (log + return 0). Sync vypadal úspěšně, i když část dat
/// neprošla. `SyncOutcome` agreguje stav KAŽDÉ domény zvlášť, takže:
///   • `lastFullSuccess` se posune JEN když všechny domény projdou,
///   • UI umí varovat „část syncu selhala" / „X položek vyžaduje pozornost".
enum SyncDomainState { ok, failed }

@immutable
class SyncDomainOutcome {
  final String domain;
  final SyncDomainState state;
  final int pushed;
  final int pulled;
  final String? error;

  const SyncDomainOutcome({
    required this.domain,
    required this.state,
    this.pushed = 0,
    this.pulled = 0,
    this.error,
  });

  bool get failed => state == SyncDomainState.failed;

  /// Sloučí nový záznam do stávajícího (doména může hlásit push i pull).
  /// `failed` je „sticky" (jakmile jednou selže, zůstává failed); chyby se
  /// zřetězí, counts se sečtou.
  SyncDomainOutcome merge({
    required SyncDomainState state,
    int pushed = 0,
    int pulled = 0,
    String? error,
  }) {
    final mergedState = (failed || state == SyncDomainState.failed)
        ? SyncDomainState.failed
        : SyncDomainState.ok;
    final mergedError = [this.error, error]
        .where((e) => e != null && e.isNotEmpty)
        .join(' | ');
    return SyncDomainOutcome(
      domain: domain,
      state: mergedState,
      pushed: this.pushed + pushed,
      pulled: this.pulled + pulled,
      error: mergedError.isEmpty ? null : mergedError,
    );
  }
}

/// Agregovaný výsledek jednoho běhu `SyncService.sync()`.
///
/// Mutuje se během běhu (přes [recordOk] / [recordFail]), po dokončení se
/// publikuje jako neměnný snapshot přes `SyncService.outcomeStream`.
class SyncOutcome {
  final DateTime startedAt;
  DateTime? finishedAt;

  /// Počet položek `sync_queue`, které dosáhly `maxSyncAttempts` (dead-letter,
  /// L-04) — vyžadují pozornost, samy se už neopakují.
  int blockedCount = 0;

  final Map<String, SyncDomainOutcome> _domains = {};

  SyncOutcome({DateTime? startedAt})
      : startedAt = startedAt ?? DateTime.now().toUtc();

  Map<String, SyncDomainOutcome> get domains => Map.unmodifiable(_domains);

  void recordOk(String domain, {int pushed = 0, int pulled = 0}) {
    _record(domain, SyncDomainState.ok, pushed: pushed, pulled: pulled);
  }

  void recordFail(
    String domain,
    String error, {
    int pushed = 0,
    int pulled = 0,
  }) {
    _record(
      domain,
      SyncDomainState.failed,
      pushed: pushed,
      pulled: pulled,
      error: error,
    );
  }

  void _record(
    String domain,
    SyncDomainState state, {
    int pushed = 0,
    int pulled = 0,
    String? error,
  }) {
    final existing = _domains[domain];
    if (existing == null) {
      _domains[domain] = SyncDomainOutcome(
        domain: domain,
        state: state,
        pushed: pushed,
        pulled: pulled,
        error: error,
      );
    } else {
      _domains[domain] = existing.merge(
        state: state,
        pushed: pushed,
        pulled: pulled,
        error: error,
      );
    }
  }

  bool get anyFailed => _domains.values.any((d) => d.failed);
  bool get allOk => !anyFailed;
  int get failedCount => _domains.values.where((d) => d.failed).length;
  int get domainCount => _domains.length;

  List<String> get failedDomains =>
      _domains.values.where((d) => d.failed).map((d) => d.domain).toList();

  int get totalPushed => _domains.values.fold(0, (s, d) => s + d.pushed);
  int get totalPulled => _domains.values.fold(0, (s, d) => s + d.pulled);

  /// „Plný úspěch" = KAŽDÁ doména, která v tomto cyklu běžela, dokončila bez
  /// transport/HTTP chyby. Dead-letter položky ([blockedCount]) jsou SAMOSTATNÝ
  /// signál (terminální, mimo živou frontu) — NEblokují plný úspěch, jen se
  /// hlásí jako „vyžaduje pozornost".
  bool get fullSuccess => allOk;

  /// Kompaktní shrnutí pro log / debug screen.
  String summary() {
    if (_domains.isEmpty) return 'no-op';
    final parts = _domains.values.map(
      (d) => '${d.domain}=${d.failed ? "FAIL" : "ok"}(${d.pushed}/${d.pulled})',
    );
    final base = parts.join(', ');
    return blockedCount > 0 ? '$base, blocked=$blockedCount' : base;
  }
}
