import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/meals_table.dart';

part 'meal_dao.g.dart';

@DriftAccessor(tables: [MealsTable])
class MealDao extends DatabaseAccessor<AppDatabase> with _$MealDaoMixin {
  MealDao(super.db);

  // 2026-09-23: dřív tu bylo tvrdé `LIMIT 100` (default). Seznam je řazený
  // podle názvu ⇒ při >100 aktivních jídlech se TIŠE ořízl konec abecedy
  // (Z…, Č, Š) — v katalogu i v QuickAdd; a `getAll()` v sync pushi pak
  // jídla nad limitem ani neposlal na server. Server stránkuje pull až do
  // 5000 položek, takže lokální DB jich tolik klidně má.
  // `limit == null` = bez ořezu (default). Výkon: obě obrazovky kreslí přes
  // `ListView.builder` (líně) a řádek jídla je pár set bajtů — i tisíce řádků
  // jsou pro Drift stream i UI v pořádku; stránkování by tu bylo jen
  // složitost navíc. Kdo chce strop, předá `limit` explicitně.
  Stream<List<MealsTableData>> watchAll({int? limit}) {
    final q = select(mealsTable)
      ..where((t) => t.isActive.equals(true))
      ..orderBy([(t) => OrderingTerm.asc(t.name)]);
    if (limit != null) q.limit(limit);
    return q.watch();
  }

  Future<List<MealsTableData>> getAll({int? limit}) {
    final q = select(mealsTable)
      ..where((t) => t.isActive.equals(true))
      ..orderBy([(t) => OrderingTerm.asc(t.name)]);
    if (limit != null) q.limit(limit);
    return q.get();
  }

  Stream<List<MealsTableData>> watchByCategory(int categoryId, {int? limit}) {
    final q = select(mealsTable)
      ..where(
        (t) => t.isActive.equals(true) & t.categoryId.equals(categoryId),
      )
      ..orderBy([(t) => OrderingTerm.asc(t.name)]);
    if (limit != null) q.limit(limit);
    return q.watch();
  }

  Stream<List<MealsTableData>> watchFavorites({int limit = 50}) {
    return (select(mealsTable)
          ..where(
            (t) => t.isActive.equals(true) & t.isFavorite.equals(true),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.name)])
          ..limit(limit))
        .watch();
  }

  Future<MealsTableData?> getById(int id) {
    return (select(mealsTable)..where((t) => t.id.equals(id)))
        .getSingleOrNull();
  }

  Future<int> insertMeal(MealsTableCompanion entry) {
    return into(mealsTable).insert(entry);
  }

  Future<bool> updateMeal(MealsTableCompanion entry) {
    return update(mealsTable).replace(entry);
  }

  /// Update specific fields of a meal by its primary key.
  Future<int> updateMealById(int id, MealsTableCompanion companion) {
    return (update(mealsTable)..where((t) => t.id.equals(id)))
        .write(companion);
  }

  /// Soft-delete a meal by marking it inactive.
  Future<int> deleteMeal(int id) {
    return (update(mealsTable)..where((t) => t.id.equals(id))).write(
      const MealsTableCompanion(isActive: Value(false)),
    );
  }

  /// Sprint 7 FIX-3: Hard delete a meal row (used after server confirms deletion).
  Future<int> hardDeleteMeal(int id) {
    return (delete(mealsTable)..where((t) => t.id.equals(id))).go();
  }

  /// Sprint 7 FIX-3: Get all locally soft-deleted meals that still have a serverId.
  /// Sync push uses this to retry server-side DELETE for these tombstones.
  Future<List<MealsTableData>> getDeletedWithServerId() {
    return (select(mealsTable)
          ..where((t) => t.isActive.equals(false) & t.serverId.isNotNull()))
        .get();
  }

  Future<void> deleteAll() {
    return delete(mealsTable).go();
  }

  /// Find a meal by its server ID.
  Future<MealsTableData?> findByServerId(int serverId) {
    return (select(mealsTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Update a meal by server ID.
  Future<int> updateByServerId(
    int serverId,
    MealsTableCompanion companion,
  ) {
    return (update(mealsTable)..where((t) => t.serverId.equals(serverId)))
        .write(companion);
  }

  /// Update a meal by local ID (primary key).
  Future<int> updateByLocalId(
    int localId,
    MealsTableCompanion companion,
  ) {
    return (update(mealsTable)..where((t) => t.id.equals(localId)))
        .write(companion);
  }
}
