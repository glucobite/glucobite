import 'package:mobile/domain/entities/meal_category_entity.dart';
import 'package:mobile/domain/entities/meal_entity.dart';

abstract class MealRepository {
  // 2026-09-23: `limit == null` = bez ořezu (dřív default 100 tiše uřízl
  // konec abecedy při >100 jídlech; viz MealDao.watchAll).
  Stream<List<MealEntity>> watchMeals({int? limit});
  Stream<List<MealEntity>> watchByCategory(int categoryId, {int? limit});
  Stream<List<MealEntity>> watchFavorites({int limit = 50});
  Future<MealEntity?> getById(int id);

  Stream<List<MealCategoryEntity>> watchCategories();
  Future<List<MealCategoryEntity>> getCategories();

  Future<void> seedIfEmpty();
}
