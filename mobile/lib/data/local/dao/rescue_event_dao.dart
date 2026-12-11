import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/rescue_events_table.dart';

part 'rescue_event_dao.g.dart';

/// M257b: DAO for local rescue events (offline-first).
@DriftAccessor(tables: [RescueEventsTable])
class RescueEventDao extends DatabaseAccessor<AppDatabase>
    with _$RescueEventDaoMixin {
  RescueEventDao(super.db);

  /// Get rescue events in a time range (for RecordHistory).
  Future<List<RescueEventRow>> getByTimeRange({
    required DateTime from,
    required DateTime to,
    int limit = 500,
  }) {
    return (select(rescueEventsTable)
          ..where(
            (t) =>
                t.syncStatus.isNotIn(['deleted']) &
                t.timestamp.isBiggerOrEqualValue(from) &
                t.timestamp.isSmallerOrEqualValue(to),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(limit))
        .get();
  }

  /// Nejnovější záznam léčby od [since] (`null` = žádný).
  ///
  /// Používá se JEN k INFORMATIVNÍMU upozornění u návrhu dávky („před X min
  /// jste léčil(a) hypoglykémii, vzestup může být od ní").
  /// ⛔ NIKDY nesmí ovlivnit výpočet dávky ani COB — viz
  /// `docs/DESIGN-lecba-hypoglykemie-2026-08-05.md`.
  Future<RescueEventRow?> getLatestSince(DateTime since) {
    return (select(rescueEventsTable)
          ..where(
            (t) =>
                t.syncStatus.isNotIn(['deleted']) &
                t.timestamp.isBiggerOrEqualValue(since),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.timestamp)])
          ..limit(1))
        .getSingleOrNull();
  }

  /// Find by local ID (čerstvý stav řádku, který právě držíme v ruce).
  ///
  /// Používá se u poznámky doplněné PO uložení („Přidat poznámku" v potvrzení)
  /// a v push smyčce, aby se rozhodlo mezi POSTem a PATCHem podle toho, jestli
  /// řádek už MÁ `serverId`.
  Future<RescueEventRow?> findByLocalId(int localId) {
    return (select(rescueEventsTable)
          ..where((t) => t.localId.equals(localId))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Find by server ID (for upsert during sync pull).
  Future<RescueEventRow?> findByServerId(int serverId) {
    return (select(rescueEventsTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Insert a rescue event (from sync pull or local creation).
  Future<int> insertRescue(RescueEventsTableCompanion entry) {
    return into(rescueEventsTable).insert(entry);
  }

  /// Update by local ID (for local edits).
  Future<int> updateByLocalId(int localId, RescueEventsTableCompanion data) {
    return (update(rescueEventsTable)
          ..where((t) => t.localId.equals(localId)))
        .write(data);
  }

  /// Update by server ID (for sync pull upsert).
  Future<int> updateByServerId(int serverId, RescueEventsTableCompanion data) {
    return (update(rescueEventsTable)
          ..where((t) => t.serverId.equals(serverId)))
        .write(data);
  }

  /// ⭐ NEW-MOB-02 (audit 2026-09-27, rozhodnutí 28. 9.): potvrzení odeslání
  /// (ACK po `POST /rescue/log` nebo `PATCH /rescue/{id}`) jako
  /// compare-and-set podle vzoru M19 `InsulinDoseDao.markSyncedIfUnchanged`.
  ///
  /// Dřív se po odpovědi serveru BEZPODMÍNEČNĚ zapsalo `synced`. Když člověk
  /// léčbu opravil (15 g → 25 g) nebo smazal ve chvíli, kdy se právě
  /// odesílala, ACK jeho změnu přepsal: oprava se nikdy neodeslala (server
  /// 15 g, telefon 25 g „synchronizováno") a smazaný záznam se v historii
  /// vrátil. Tiše ⇒ DK11.
  ///
  /// Teď, v jedné transakci:
  ///  1. [serverId] se zapíše JEN tam, kde řádek ještě žádné nemá (`NULL`)
  ///     — ⛔ nepřepsat id, které mezitím navázal pull (V2a-OPRAVY nález 10);
  ///  2. `synced` jen když řádek pořád nese STAV i OBSAH odeslaného
  ///     [snimek] (a [vynutitDorovnani] je `false`);
  ///  3. jinak: čekající založení/úprava ⇒ `pending_update` (má už serverId
  ///     ⇒ příští sync pošle PATCH s tím, co je v telefonu), čekající
  ///     smazání `deleted` ZŮSTÁVÁ (teď se serverId ⇒ příští sync DELETE).
  ///
  /// [vynutitDorovnani] = server vrátil DŘÍVE uložený záznam
  /// (`idempotent_replay`) nebo se poznámka změnila ⇒ nikdy `synced`.
  /// ⛔ Neporovnává se `updatedAtLocal` (Drift ho ukládá po sekundách).
  /// Vrací `true`, když se řádek potvrdil jako `synced`.
  Future<bool> potvrditOdeslaniPokudNezmeneno(
    RescueEventRow snimek, {
    int? serverId,
    bool vynutitDorovnani = false,
  }) {
    return transaction(() async {
      if (serverId != null) {
        await (update(rescueEventsTable)
              ..where(
                (t) => t.localId.equals(snimek.localId) & t.serverId.isNull(),
              ))
            .write(RescueEventsTableCompanion(serverId: Value(serverId)));
      }
      if (!vynutitDorovnani) {
        final potvrzeno = await (update(rescueEventsTable)
              ..where((t) => _stejnyObsah(t, snimek)))
            .write(
          const RescueEventsTableCompanion(syncStatus: Value('synced')),
        );
        if (potvrzeno > 0) return true;
      }
      // Změněno během letu požadavku (nebo replay) ⇒ čekající změna musí
      // doputovat. `deleted` se tímto dotazem NEMĚNÍ (zůstává smazáním).
      await (update(rescueEventsTable)
            ..where(
              (t) =>
                  t.localId.equals(snimek.localId) &
                  t.serverId.isNotNull() &
                  t.syncStatus.isIn(['pending', 'pending_update']),
            ))
          .write(
        const RescueEventsTableCompanion(syncStatus: Value('pending_update')),
      );
      return false;
    });
  }

  /// Řádek pořád nese TENTÝŽ stav a obsah jako odeslaný snímek (NEW-MOB-02).
  /// Nullable sloupce přes `isNull()` (⛔ `equals(null)` v SQL nikdy neplatí).
  static Expression<bool> _stejnyObsah(
    $RescueEventsTableTable t,
    RescueEventRow s,
  ) =>
      t.localId.equals(s.localId) &
      t.syncStatus.equals(s.syncStatus) &
      t.timestamp.equals(s.timestamp) &
      _shodne(t.unitType, s.unitType) &
      _shodne(t.amount, s.amount) &
      _shodne(t.note, s.note) &
      _shodne(t.carbsGrams, s.carbsGrams) &
      _shodne(t.carbsSource, s.carbsSource) &
      _shodne(t.carbType, s.carbType) &
      _shodne(t.rescueItemKey, s.rescueItemKey);

  static Expression<bool> _shodne<D extends Object>(
    Expression<D> sloupec,
    D? hodnota,
  ) =>
      hodnota == null ? sloupec.isNull() : sloupec.equals(hodnota);

  /// Mark as deleted (soft-delete for sync push).
  Future<int> markDeleted(int localId) {
    return (update(rescueEventsTable)
          ..where((t) => t.localId.equals(localId)))
        .write(RescueEventsTableCompanion(
      syncStatus: const Value('deleted'),
      updatedAtLocal: Value(DateTime.now()),
    ),);
  }

  /// Get all pending items for sync push.
  Future<List<RescueEventRow>> getPending() {
    return (select(rescueEventsTable)
          ..where(
            (t) => t.syncStatus.isIn(['pending', 'pending_update', 'deleted']),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.createdAtLocal)])
          ..limit(100))
        .get();
  }

  /// Hard-delete by local ID (after server confirms deletion).
  Future<int> hardDelete(int localId) {
    return (delete(rescueEventsTable)
          ..where((t) => t.localId.equals(localId)))
        .go();
  }

  // ── M3-003 Vlna C: v2 change-feed tombstone ──
  //
  // Server má od migrace 0061 soft delete (is_deleted) → tombstone dorazí i na
  // druhé zařízení. Lokální tabulka sloupec isDeleted nemá (syncStatus
  // 'deleted' = PENDING push smazání), takže serverový tombstone aplikujeme
  // jako fyzické smazání řádku. Idempotentní (opakování smaže 0 řádků).
  Future<int> hardDeleteByServerId(int serverId) {
    return (delete(rescueEventsTable)
          ..where((t) => t.serverId.equals(serverId)))
        .go();
  }
}
