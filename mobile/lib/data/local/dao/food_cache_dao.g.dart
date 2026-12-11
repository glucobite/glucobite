// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'food_cache_dao.dart';

// ignore_for_file: type=lint
mixin _$FoodCacheDaoMixin on DatabaseAccessor<AppDatabase> {
  $PublicFoodsCacheTableTable get publicFoodsCacheTable =>
      attachedDatabase.publicFoodsCacheTable;
  FoodCacheDaoManager get managers => FoodCacheDaoManager(this);
}

class FoodCacheDaoManager {
  final _$FoodCacheDaoMixin _db;
  FoodCacheDaoManager(this._db);
  $$PublicFoodsCacheTableTableTableManager get publicFoodsCacheTable =>
      $$PublicFoodsCacheTableTableTableManager(
          _db.attachedDatabase, _db.publicFoodsCacheTable);
}
