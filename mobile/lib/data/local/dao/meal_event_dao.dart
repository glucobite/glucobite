import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/meal_events_table.dart';

part 'meal_event_dao.g.dart';

@DriftAccessor(tables: [MealEventsTable])
class MealEventDao extends DatabaseAccessor<AppDatabase>
    with _$MealEventDaoMixin {
  MealEventDao(super.db);

  Stream<List<MealEventRow>> watchRecent({int limit = 50}) {
    return (select(mealEventsTable)
          ..where((t) => t.isDeleted.equals(false))
          ..orderBy([(t) => OrderingTerm.desc(t.eventTime)])
          ..limit(limit))
        .watch();
  }

  Future<List<MealEventRow>> getRecent({int limit = 50}) {
    return (select(mealEventsTable)
          ..where((t) => t.isDeleted.equals(false))
          ..orderBy([(t) => OrderingTerm.desc(t.eventTime)])
          ..limit(limit))
        .get();
  }

  Stream<List<MealEventRow>> watchByDateRange({
    required DateTime from,
    required DateTime to,
    int limit = 100,
  }) {
    return (select(mealEventsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.eventTime.isBiggerOrEqualValue(from) &
                t.eventTime.isSmallerOrEqualValue(to),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.eventTime)])
          ..limit(limit))
        .watch();
  }

  /// M257: Get meal events in a date range (non-streaming).
  Future<List<MealEventRow>> getByDateRange({
    required DateTime from,
    required DateTime to,
    int limit = 500,
  }) {
    return (select(mealEventsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.eventTime.isBiggerOrEqualValue(from) &
                t.eventTime.isSmallerOrEqualValue(to),
          )
          ..orderBy([(t) => OrderingTerm.desc(t.eventTime)])
          ..limit(limit))
        .get();
  }

  Future<MealEventRow?> getByLocalUuid(String localUuid) {
    return (select(mealEventsTable)
          ..where((t) => t.localUuid.equals(localUuid)))
        .getSingleOrNull();
  }

  /// H2: lookup by server id — used to dedup server search results against
  /// rows already pulled locally before inserting them into the Deník.
  ///
  /// ⭐⭐ 23. 9. 2026 — PROČ SE ZDE ZÁMĚRNĚ **NEFILTRUJE** `isDeleted`
  /// (prověřeno při auditu; ⛔ chování se NEMĚNÍ, jen se dopisuje důvod).
  ///
  /// Jediný volající v `lib/` je vyhledávání v Deníku
  /// (`record_history_cubit.dart → _upsertSearchResult`) a používá to jako
  /// otázku „**existuje už u mě řádek s tímhle `server_id`?**" — ⛔ ne
  /// „je vidět v Deníku?". Kdyby se tu soft-smazané řádky filtrovaly,
  /// vrátilo by se `null` a hledání by k TÉMUŽ `server_id` vložilo DRUHÝ
  /// řádek ⇒
  ///   * uživatelem smazané jídlo by se **vzkřísilo** jen proto, že si ho
  ///     vyhledal, a
  ///   * v tabulce by vznikl duplicitní `server_id`, na kterém by pak
  ///     `getSingleOrNull()` níže **házel výjimku** a rozbil i budoucí
  ///     hledání.
  /// Tahle metoda tedy hlídá JEDINEČNOST klíče, ⛔ ne viditelnost — a proto
  /// musí vidět i tombstony. Totéž dělají `findByServerId` u ostatních entit
  /// (glukóza, inzulín, tlak, …) — je to konvence, ⛔ ne přehlédnutí.
  ///
  /// ⚠️ Klinická poznámka: jídlo ⛔ NEVSTUPUJE do IOB (to počítají dávky
  /// inzulínu). Riziko „smazaný záznam dál žere IOB" se tu tedy netýká
  /// ničeho; opačné riziko (vzkříšený záznam) reálné je. Kdo potřebuje
  /// „co je vidět", má na to `watchRecent` / `getByDateRange`, které
  /// `isDeleted` filtrují.
  ///
  /// 🪤 `getSingleOrNull()` (bez `limit(1)`) je schválně: duplicitní
  /// `server_id` je **porucha dat**, ne stav, který by se měl tiše
  /// přecházet. Pro tolerantní variantu je [firstByServerId].
  Future<MealEventRow?> findByServerId(int serverId) {
    return (select(mealEventsTable)
          ..where((t) => t.serverId.equals(serverId)))
        .getSingleOrNull();
  }

  /// GB-012 (S1): first row for a server id, INCLUDING soft-deleted rows and
  /// tolerant of (legacy) duplicates (limit(1) → getSingleOrNull never throws).
  /// Used by the v2 change-feed upsert so an edit/tombstone to an OLD or
  /// already-deleted event updates the existing row instead of inserting a
  /// duplicate.
  ///
  /// 🔴 OPRAVA KOMENTÁŘE 23. 9. 2026: dřív tu stálo „Unlike [findByServerId]
  /// this does not filter isDeleted" — to byl ⛔ **nepravdivý popis**.
  /// [findByServerId] `isDeleted` nefiltruje také (a schválně, viz tam).
  /// Skutečný rozdíl je JEN v toleranci k duplicitám: `limit(1)` ⇒ tahle
  /// metoda nikdy nehází, a je proto správná i na plném stahování historie.
  Future<MealEventRow?> firstByServerId(int serverId) {
    return (select(mealEventsTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  Future<int> insertEvent(MealEventsTableCompanion entry) {
    return into(mealEventsTable).insert(entry);
  }

  Future<bool> updateEvent(MealEventsTableCompanion entry) {
    return update(mealEventsTable).replace(entry);
  }

  /// M290: Update specific fields by local ID (for history edit).
  Future<int> updateFieldsByLocalId(
    int localId,
    MealEventsTableCompanion companion,
  ) {
    return (update(mealEventsTable)
          ..where((t) => t.localId.equals(localId)))
        .write(companion);
  }

  Future<int> markSynced({
    required String localUuid,
    required int serverId,
  }) {
    return (update(mealEventsTable)
          ..where((t) => t.localUuid.equals(localUuid)))
        .write(
      MealEventsTableCompanion(
        serverId: Value(serverId),
        syncStatus: const Value('synced'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
  }

  Future<List<MealEventRow>> getPending() {
    return (select(mealEventsTable)
          ..where((t) => t.syncStatus.equals('pending'))
          ..orderBy([(t) => OrderingTerm.asc(t.createdAtLocal)])
          ..limit(100))
        .get();
  }

  /// H1 FIX (2026-06): meal events that were inserted locally but never
  /// pushed (no serverId yet, still pending) — used by the sync engine to
  /// self-heal orphans that are missing a sync_queue entry (e.g. older rows
  /// created via the NutritionCard path before the enqueue fix). Returns
  /// non-deleted rows, oldest first.
  Future<List<MealEventRow>> getUnsyncedWithoutServerId({int limit = 200}) {
    return (select(mealEventsTable)
          ..where(
            (t) =>
                t.isDeleted.equals(false) &
                t.serverId.isNull() &
                t.syncStatus.equals('pending'),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.createdAtLocal)])
          ..limit(limit))
        .get();
  }
}
