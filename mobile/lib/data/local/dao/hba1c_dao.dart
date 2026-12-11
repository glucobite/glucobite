import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/hba1c_table.dart';

part 'hba1c_dao.g.dart';

/// PHASE 2: DAO for HbA1c readings. Mirrors BloodPressureDao.
@DriftAccessor(tables: [Hba1cTable])
class Hba1cDao extends DatabaseAccessor<AppDatabase> with _$Hba1cDaoMixin {
  Hba1cDao(super.db);

  Future<List<Hba1cRow>> getByTimeRange({
    required DateTime from,
    required DateTime to,
    int limit = 500,
  }) {
    return (select(hba1cTable)
          ..where((t) =>
              t.syncStatus.isNotIn(['deleted']) &
              t.measuredAt.isBiggerOrEqualValue(from) &
              t.measuredAt.isSmallerOrEqualValue(to),)
          ..orderBy([(t) => OrderingTerm.desc(t.measuredAt)])
          ..limit(limit))
        .get();
  }

  Future<int> insertReading(Hba1cTableCompanion entry) {
    return into(hba1cTable).insert(entry);
  }

  Future<int> updateByLocalId(int localId, Hba1cTableCompanion data) {
    return (update(hba1cTable)..where((t) => t.localId.equals(localId)))
        .write(data);
  }

  /// ⭐ NEW-MOB-02 (sourozenec léčby hypa, rozhodnutí 28. 9.): potvrzení
  /// odeslání (ACK po POST / PATCH) jako compare-and-set — vzor M19
  /// `InsulinDoseDao.markSyncedIfUnchanged` a
  /// `RescueEventDao.potvrditOdeslaniPokudNezmeneno`.
  ///
  /// Dřív se po odpovědi BEZPODMÍNEČNĚ zapsalo `synced` ⇒ oprava nebo
  /// smazání uložené během letu požadavku se nikdy neodeslaly (smazaný
  /// záznam se v historii vrátil). Teď: [serverId] jen tam, kde je `NULL`;
  /// `synced` jen při shodě stavu i obsahu se [snimek]; jinak čekající
  /// založení/úprava ⇒ `pending_update`, `deleted` zůstává (příště DELETE).
  /// ⛔ Neporovnává se `updatedAtLocal`. Vrací `true` = potvrzeno `synced`.
  Future<bool> potvrditOdeslaniPokudNezmeneno(
    Hba1cRow snimek, {
    int? serverId,
  }) {
    return transaction(() async {
      if (serverId != null) {
        await (update(hba1cTable)
              ..where(
                (t) => t.localId.equals(snimek.localId) & t.serverId.isNull(),
              ))
            .write(Hba1cTableCompanion(serverId: Value(serverId)));
      }
      final potvrzeno = await (update(hba1cTable)
            ..where((t) => _stejnyObsah(t, snimek)))
          .write(const Hba1cTableCompanion(syncStatus: Value('synced')));
      if (potvrzeno > 0) return true;
      await (update(hba1cTable)
            ..where(
              (t) =>
                  t.localId.equals(snimek.localId) &
                  t.serverId.isNotNull() &
                  t.syncStatus.isIn(['pending', 'pending_update']),
            ))
          .write(const Hba1cTableCompanion(syncStatus: Value('pending_update')));
      return false;
    });
  }

  /// Řádek pořád nese TENTÝŽ stav a obsah jako odeslaný snímek (NEW-MOB-02).
  static Expression<bool> _stejnyObsah($Hba1cTableTable t, Hba1cRow s) =>
      t.localId.equals(s.localId) &
      t.syncStatus.equals(s.syncStatus) &
      t.measuredAt.equals(s.measuredAt) &
      t.value.equals(s.value) &
      _shodne(t.note, s.note);

  static Expression<bool> _shodne<D extends Object>(
    Expression<D> sloupec,
    D? hodnota,
  ) =>
      hodnota == null ? sloupec.isNull() : sloupec.equals(hodnota);

  Future<int> markDeleted(int localId) {
    return (update(hba1cTable)..where((t) => t.localId.equals(localId)))
        .write(Hba1cTableCompanion(
      syncStatus: const Value('deleted'),
      updatedAtLocal: Value(DateTime.now()),
    ),);
  }

  Future<Hba1cRow?> findByServerId(int serverId) {
    return (select(hba1cTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  Future<List<Hba1cRow>> getPending() {
    return (select(hba1cTable)
          ..where((t) =>
              t.syncStatus.isIn(['pending', 'pending_update', 'deleted']),)
          ..limit(100))
        .get();
  }

  Future<int> hardDelete(int localId) {
    return (delete(hba1cTable)..where((t) => t.localId.equals(localId))).go();
  }

  // ── M3-003 Vlna B: v2 change-feed (tombstones + párování dle ikey) ──
  // Viz komentář v BloodPressureDao — tabulka nemá isDeleted, serverový
  // tombstone = hard delete lokálního řádku (idempotentní).

  Future<Hba1cRow?> findByIdempotencyKey(String key) {
    return (select(hba1cTable)
          ..where((t) => t.idempotencyKey.equals(key))
          ..limit(1))
        .getSingleOrNull();
  }

  Future<int> linkServerId({required int localId, required int serverId}) {
    return (update(hba1cTable)..where((t) => t.localId.equals(localId)))
        .write(Hba1cTableCompanion(serverId: Value(serverId)));
  }

  Future<int> hardDeleteByServerId(int serverId) {
    return (delete(hba1cTable)..where((t) => t.serverId.equals(serverId))).go();
  }

  Future<int> hardDeleteByIdempotencyKey(String key) {
    return (delete(hba1cTable)..where((t) => t.idempotencyKey.equals(key)))
        .go();
  }

  /// Get latest reading (for profile initial value).
  Future<Hba1cRow?> getLatest() {
    return (select(hba1cTable)
          ..where((t) => t.syncStatus.isNotIn(['deleted']))
          ..orderBy([(t) => OrderingTerm.desc(t.measuredAt)])
          ..limit(1))
        .getSingleOrNull();
  }
}
