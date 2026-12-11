// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'meal_category_dao.dart';

// ignore_for_file: type=lint
mixin _$MealCategoryDaoMixin on DatabaseAccessor<AppDatabase> {
  $MealCategoriesTableTable get mealCategoriesTable =>
      attachedDatabase.mealCategoriesTable;
  MealCategoryDaoManager get managers => MealCategoryDaoManager(this);
}

class MealCategoryDaoManager {
  final _$MealCategoryDaoMixin _db;
  MealCategoryDaoManager(this._db);
  $$MealCategoriesTableTableTableManager get mealCategoriesTable =>
      $$MealCategoriesTableTableTableManager(
          _db.attachedDatabase, _db.mealCategoriesTable);
}
