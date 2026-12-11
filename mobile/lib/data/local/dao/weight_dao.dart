import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/weight_table.dart';

part 'weight_dao.g.dart';

/// PHASE 2: DAO for weight readings. Mirrors BloodPressureDao.
@DriftAccessor(tables: [WeightTable])
class WeightDao extends DatabaseAccessor<AppDatabase> with _$WeightDaoMixin {
  WeightDao(super.db);

  Future<List<WeightRow>> getByTimeRange({
    required DateTime from,
    required DateTime to,
    int limit = 500,
  }) {
    return (select(weightTable)
          ..where((t) =>
              t.syncStatus.isNotIn(['deleted']) &
              t.measuredAt.isBiggerOrEqualValue(from) &
              t.measuredAt.isSmallerOrEqualValue(to),)
          ..orderBy([(t) => OrderingTerm.desc(t.measuredAt)])
          ..limit(limit))
        .get();
  }

  Future<int> insertReading(WeightTableCompanion entry) {
    return into(weightTable).insert(entry);
  }

  Future<int> updateByLocalId(int localId, WeightTableCompanion data) {
    return (update(weightTable)..where((t) => t.localId.equals(localId)))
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
    WeightRow snimek, {
    int? serverId,
  }) {
    return transaction(() async {
      if (serverId != null) {
        await (update(weightTable)
              ..where(
                (t) => t.localId.equals(snimek.localId) & t.serverId.isNull(),
              ))
            .write(WeightTableCompanion(serverId: Value(serverId)));
      }
      final potvrzeno = await (update(weightTable)
            ..where((t) => _stejnyObsah(t, snimek)))
          .write(const WeightTableCompanion(syncStatus: Value('synced')));
      if (potvrzeno > 0) return true;
      await (update(weightTable)
            ..where(
              (t) =>
                  t.localId.equals(snimek.localId) &
                  t.serverId.isNotNull() &
                  t.syncStatus.isIn(['pending', 'pending_update']),
            ))
          .write(const WeightTableCompanion(syncStatus: Value('pending_update')));
      return false;
    });
  }

  /// Řádek pořád nese TENTÝŽ stav a obsah jako odeslaný snímek (NEW-MOB-02).
  static Expression<bool> _stejnyObsah($WeightTableTable t, WeightRow s) =>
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
    return (update(weightTable)..where((t) => t.localId.equals(localId)))
        .write(WeightTableCompanion(
      syncStatus: const Value('deleted'),
      updatedAtLocal: Value(DateTime.now()),
    ),);
  }

  Future<WeightRow?> findByServerId(int serverId) {
    return (select(weightTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  Future<List<WeightRow>> getPending() {
    return (select(weightTable)
          ..where((t) =>
              t.syncStatus.isIn(['pending', 'pending_update', 'deleted']),)
          ..limit(100))
        .get();
  }

  Future<int> hardDelete(int localId) {
    return (delete(weightTable)..where((t) => t.localId.equals(localId))).go();
  }

  // ── M3-003 Vlna B: v2 change-feed (tombstones + párování dle ikey) ──
  // Viz komentář v BloodPressureDao — tabulka nemá isDeleted, serverový
  // tombstone = hard delete lokálního řádku (idempotentní).

  Future<WeightRow?> findByIdempotencyKey(String key) {
    return (select(weightTable)
          ..where((t) => t.idempotencyKey.equals(key))
          ..limit(1))
        .getSingleOrNull();
  }

  Future<int> linkServerId({required int localId, required int serverId}) {
    return (update(weightTable)..where((t) => t.localId.equals(localId)))
        .write(WeightTableCompanion(serverId: Value(serverId)));
  }

  Future<int> hardDeleteByServerId(int serverId) {
    return (delete(weightTable)..where((t) => t.serverId.equals(serverId)))
        .go();
  }

  Future<int> hardDeleteByIdempotencyKey(String key) {
    return (delete(weightTable)..where((t) => t.idempotencyKey.equals(key)))
        .go();
  }

  /// Get latest reading (for profile initial value).
  Future<WeightRow?> getLatest() {
    return (select(weightTable)
          ..where((t) => t.syncStatus.isNotIn(['deleted']))
          ..orderBy([(t) => OrderingTerm.desc(t.measuredAt)])
          ..limit(1))
        .getSingleOrNull();
  }
}
