import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/app_event_logs_table.dart';

part 'app_event_log_dao.g.dart';

/// F4: DAO pro generický app-event log (offline-first, batch sync).
/// Vzor: rescue_event_dao / blood_pressure_dao.
@DriftAccessor(tables: [AppEventLogsTable])
class AppEventLogDao extends DatabaseAccessor<AppDatabase>
    with _$AppEventLogDaoMixin {
  AppEventLogDao(super.db);

  /// Vloží novou událost (z AppEventLogger). Vrací localId.
  Future<int> insertEvent(AppEventLogsTableCompanion entry) {
    return into(appEventLogsTable).insert(entry);
  }

  /// Nesynchronizované události pro push (nejstarší první — chronologie).
  Future<List<AppEventLogRow>> getPending({int limit = 200}) {
    return (select(appEventLogsTable)
          ..where((t) => t.syncStatus.equals('pending'))
          ..orderBy([(t) => OrderingTerm.asc(t.eventTs)])
          ..limit(limit))
        .get();
  }

  /// Označí událost jako synced (batch endpoint nevrací per-item id →
  /// serverId zůstává null, mirror glucose/insulin markSynced).
  Future<int> markSynced({required int localId, int? serverId}) {
    return (update(appEventLogsTable)..where((t) => t.localId.equals(localId)))
        .write(
      AppEventLogsTableCompanion(
        serverId: Value(serverId),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  /// Údržba: smaž staré už zesynchronizované události, ať tabulka neroste
  /// bez omezení (typované tabulky drží to důležité; tohle je jen ocas).
  Future<int> pruneSyncedOlderThan(DateTime cutoff) {
    return (delete(appEventLogsTable)
          ..where(
            (t) =>
                t.syncStatus.equals('synced') &
                t.eventTs.isSmallerThanValue(cutoff),
          ))
        .go();
  }
}
