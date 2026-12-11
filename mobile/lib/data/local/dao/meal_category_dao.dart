import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/meal_categories_table.dart';

part 'meal_category_dao.g.dart';

@DriftAccessor(tables: [MealCategoriesTable])
class MealCategoryDao extends DatabaseAccessor<AppDatabase>
    with _$MealCategoryDaoMixin {
  MealCategoryDao(super.db);

  Stream<List<MealCategoriesTableData>> watchAll() {
    return (select(mealCategoriesTable)
          ..orderBy([(t) => OrderingTerm.asc(t.sortOrder)]))
        .watch();
  }

  Future<List<MealCategoriesTableData>> getAll() {
    return (select(mealCategoriesTable)
          ..orderBy([(t) => OrderingTerm.asc(t.sortOrder)]))
        .get();
  }

  Future<MealCategoriesTableData?> getById(int id) {
    return (select(mealCategoriesTable)..where((t) => t.id.equals(id)))
        .getSingleOrNull();
  }

  Future<int> insertCategory(MealCategoriesTableCompanion entry) {
    return into(mealCategoriesTable).insert(entry);
  }

  Future<bool> updateCategory(MealCategoriesTableCompanion entry) {
    return update(mealCategoriesTable).replace(entry);
  }

  Future<void> deleteAll() {
    return delete(mealCategoriesTable).go();
  }

  /// Find a category by its server ID.
  Future<MealCategoriesTableData?> findByServerId(int serverId) {
    return (select(mealCategoriesTable)
          ..where((t) => t.serverId.equals(serverId))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Update a category by server ID.
  Future<int> updateByServerId(
    int serverId,
    MealCategoriesTableCompanion companion,
  ) {
    return (update(mealCategoriesTable)
          ..where((t) => t.serverId.equals(serverId)))
        .write(companion);
  }
}
