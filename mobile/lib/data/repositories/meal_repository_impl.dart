import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/seed_data.dart';
import 'package:mobile/domain/entities/meal_category_entity.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/domain/repositories/meal_repository.dart';

class MealRepositoryImpl implements MealRepository {
  final AppDatabase _db;

  MealRepositoryImpl({required AppDatabase db}) : _db = db;

  @override
  Stream<List<MealEntity>> watchMeals({int? limit}) {
    return _db.mealDao.watchAll(limit: limit).map(
          (rows) => rows.map(_mealFromRow).toList(),
        );
  }

  @override
  Stream<List<MealEntity>> watchByCategory(
    int categoryId, {
    int? limit,
  }) {
    return _db.mealDao
        .watchByCategory(categoryId, limit: limit)
        .map((rows) => rows.map(_mealFromRow).toList());
  }

  @override
  Stream<List<MealEntity>> watchFavorites({int limit = 50}) {
    return _db.mealDao
        .watchFavorites(limit: limit)
        .map((rows) => rows.map(_mealFromRow).toList());
  }

  @override
  Future<MealEntity?> getById(int id) async {
    final row = await _db.mealDao.getById(id);
    return row == null ? null : _mealFromRow(row);
  }

  @override
  Stream<List<MealCategoryEntity>> watchCategories() {
    return _db.mealCategoryDao.watchAll().map(
          (rows) => rows.map(_categoryFromRow).toList(),
        );
  }

  @override
  Future<List<MealCategoryEntity>> getCategories() async {
    final rows = await _db.mealCategoryDao.getAll();
    return rows.map(_categoryFromRow).toList();
  }

  @override
  Future<void> seedIfEmpty() async {
    final existing = await _db.mealCategoryDao.getAll();
    if (existing.isNotEmpty) return;

    await _db.transaction(() async {
      final now = DateTime.now();

      // Insert categories and collect their ids keyed by name.
      final categoryIds = <String, int>{};
      for (final cat in SeedData.categories) {
        final id = await _db.mealCategoryDao.insertCategory(
          MealCategoriesTableCompanion.insert(
            name: cat['name']! as String,
            nameNormalized: cat['nameNormalized']! as String,
            color: Value(cat['color']! as String),
            icon: Value(cat['icon']! as String),
            sortOrder: Value(cat['sortOrder']! as int),
            createdAtLocal: now,
            updatedAtLocal: now,
          ),
        );
        categoryIds[cat['name']! as String] = id;
      }

      // Insert meals linked to their category.
      for (final meal in SeedData.meals) {
        final catName = meal['category'] as String?;
        final catId = catName != null ? categoryIds[catName] : null;

        await _db.mealDao.insertMeal(
          MealsTableCompanion.insert(
            name: meal['name']! as String,
            categoryId: Value(catId),
            defaultPortionUnit: Value(meal['defaultPortionUnit']! as String),
            defaultPortionValue:
                Value(meal['defaultPortionValue']! as double),
            createdAtLocal: now,
            updatedAtLocal: now,
          ),
        );
      }
    });
  }

  MealEntity _mealFromRow(MealsTableData row) => MealEntity(
        id: row.id,
        serverId: row.serverId,
        name: row.name,
        categoryId: row.categoryId,
        defaultPortionUnit: row.defaultPortionUnit,
        defaultPortionValue: row.defaultPortionValue,
        isFavorite: row.isFavorite,
        carbsGrams: row.carbsGrams,
        kcal: row.kcal,
        proteinG: row.proteinG,
        fatG: row.fatG,
        fiberG: row.fiberG,
        portionGrams: row.portionGrams,
        source: row.source,
      );

  MealCategoryEntity _categoryFromRow(MealCategoriesTableData row) =>
      MealCategoryEntity(
        id: row.id,
        serverId: row.serverId,
        name: row.name,
        nameNormalized: row.nameNormalized,
        color: row.color,
        icon: row.icon,
        sortOrder: row.sortOrder,
      );
}
