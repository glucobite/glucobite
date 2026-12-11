// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'meal_dao.dart';

// ignore_for_file: type=lint
mixin _$MealDaoMixin on DatabaseAccessor<AppDatabase> {
  $MealsTableTable get mealsTable => attachedDatabase.mealsTable;
  MealDaoManager get managers => MealDaoManager(this);
}

class MealDaoManager {
  final _$MealDaoMixin _db;
  MealDaoManager(this._db);
  $$MealsTableTableTableManager get mealsTable =>
      $$MealsTableTableTableManager(_db.attachedDatabase, _db.mealsTable);
}
