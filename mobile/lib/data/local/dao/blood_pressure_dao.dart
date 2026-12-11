import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/blood_pressure_table.dart';

part 'blood_pressure_dao.g.dart';

/// M295: DAO for blood pressure readings.
@DriftAccessor(tables: [BloodPressureTable])
class BloodPressureDao extends DatabaseAccessor<AppDatabase>
    with _$BloodPressureDaoMixin {
  BloodPressureDao(super.db);

  Future<List<BloodPressureRow>> getByTimeRange({
    required DateTime from,
    required DateTime to,
    int limit = 500,
  }) {
    return (select(bloodPressureTable)
          ..where((t) =>
              t.syncStatus.isNotIn(['deleted']) &
              t.timestamp.isBiggerOrEqualValue(from) &
              t.timestamp.isSmallerOrEqualValue(to),)
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .get();
  }

  Future<int> insertReading(BloodPressureTableCompanion entry) {
    return into(bloodPressureTable).insert(entry);
  }

  Future<int> updateByLocalId(int localId, BloodPressureTableCompanion data) {
    return (update(bloodPressureTable)
          ..where((t) => t.localId.equals(localId)))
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
    BloodPressureRow snimek, {
    int? serverId,
  }) {
    return transaction(() async {
      if (serverId != null) {
        await (update(bloodPressureTable)
              ..where(
                (t) => t.localId.equals(snimek.localId) & t.serverId.isNull(),
              ))
            .write(BloodPressureTableCompanion(serverId: Value(serverId)));
      }
      final potvrzeno = await (update(bloodPressureTable)
            ..where((t) => _stejnyObsah(t, snimek)))
          .write(const BloodPressureTableCompanion(syncStatus: Value('synced')));
      if (potvrzeno > 0) return true;
      await (update(bloodPressureTable)
            ..where(
              (t) =>
                  t.localId.equals(snimek.localId) &
                  t.serverId.isNotNull() &
                  t.syncStatus.isIn(['pending', 'pending_update']),
            ))
          .write(const BloodPressureTableCompanion(syncStatus: Value('pending_update')));
      return false;
    });
  }

  /// Řádek pořád nese TENTÝŽ stav a obsah jako odeslaný snímek (NEW-MOB-02).
  static Expression<bool> _stejnyObsah($BloodPressureTableTable t, BloodPressureRow s) =>
      t.localId.equals(s.localId) &
      t.syncStatus.equals(s.syncStatus) &
      t.timestamp.equals(s.timestamp) &
      t.systolic.equals(s.systolic) &
      t.diastolic.equals(s.diastolic) &
      _shodne(t.pulse, s.pulse) &
      _shodne(t.arm, s.arm) &
      _shodne(t.position, s.position) &
      _shodne(t.note, s.note);

  static Expression<bool> _shodne<D extends Object>(
    Expression<D> sloupec,
    D? hodnota,
  ) =>
      hodnota == null ? sloupec.isNull() : sloupec.equals(hodnota);

  Future<int> markDeleted(int localId) {
    return (update(bloodPressureTable)
          ..where((t) => t.localId.equals(localId)))
        .write(BloodPressureTableCompanion(
      syncStatus: const Value('deleted'),
      updatedAtLocal: Value(DateTime.now()),
    ),);
  }

  Future<BloodPressureRow?> findByServerId(int serverId) {
    return (select(bloodPressureTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  Future<List<BloodPressureRow>> getPending() {
    return (select(bloodPressureTable)
          ..where((t) => t.syncStatus.isIn(['pending', 'pending_update', 'deleted']))
          ..limit(100))
        .get();
  }

  Future<int> hardDelete(int localId) {
    return (delete(bloodPressureTable)
          ..where((t) => t.localId.equals(localId)))
        .go();
  }

  // ── M3-003 Vlna B: v2 change-feed (tombstones + párování dle ikey) ──
  //
  // Tabulka NEMÁ sloupec isDeleted — smazání = fyzické odstranění řádku
  // (syncStatus 'deleted' je jen PENDING push smazání na server). Server-side
  // tombstone tedy aplikujeme jako hard delete: server je autorita a řádek už
  // na něm neexistuje. Idempotentní — opakovaná aplikace téže stránky feedu
  // nesmaže nic dalšího (0 řádků).

  /// Najdi řádek dle idempotency_key (fallback, když serverId ještě není
  /// navázané — např. push proběhl, ale odpověď nedorazila).
  Future<BloodPressureRow?> findByIdempotencyKey(String key) {
    return (select(bloodPressureTable)
          ..where((t) => t.idempotencyKey.equals(key))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Naváž serverId na existující lokální řádek. syncStatus NEMĚNÍ (pending
  /// edit/delete musí dál doputovat na server).
  Future<int> linkServerId({required int localId, required int serverId}) {
    return (update(bloodPressureTable)
          ..where((t) => t.localId.equals(localId)))
        .write(BloodPressureTableCompanion(serverId: Value(serverId)));
  }

  Future<int> hardDeleteByServerId(int serverId) {
    return (delete(bloodPressureTable)
          ..where((t) => t.serverId.equals(serverId)))
        .go();
  }

  Future<int> hardDeleteByIdempotencyKey(String key) {
    return (delete(bloodPressureTable)
          ..where((t) => t.idempotencyKey.equals(key)))
        .go();
  }

  /// Get latest reading (for notification text).
  Future<BloodPressureRow?> getLatest() {
    return (select(bloodPressureTable)
          ..where((t) => t.syncStatus.isNotIn(['deleted']))
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(1))
        .getSingleOrNull();
  }
}
