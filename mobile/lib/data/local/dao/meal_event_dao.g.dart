// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'meal_event_dao.dart';

// ignore_for_file: type=lint
mixin _$MealEventDaoMixin on DatabaseAccessor<AppDatabase> {
  $MealEventsTableTable get mealEventsTable => attachedDatabase.mealEventsTable;
  MealEventDaoManager get managers => MealEventDaoManager(this);
}

class MealEventDaoManager {
  final _$MealEventDaoMixin _db;
  MealEventDaoManager(this._db);
  $$MealEventsTableTableTableManager get mealEventsTable =>
      $$MealEventsTableTableTableManager(
          _db.attachedDatabase, _db.mealEventsTable);
}
