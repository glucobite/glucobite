import 'package:drift/drift.dart';

/// M307b: Offline cache for public food database lookups.
@DataClassName('PublicFoodCacheRow')
class PublicFoodsCacheTable extends Table {
  @override
  String get tableName => 'public_foods_cache';

  IntColumn get localId => integer().autoIncrement()();
  IntColumn get serverId => integer().nullable()();
  TextColumn get barcode => text().nullable()();
  TextColumn get name => text()();
  TextColumn get nameCz => text().nullable()();
  TextColumn get brand => text().nullable()();
  RealColumn get carbsPer100g => real().nullable()();
  RealColumn get fatPer100g => real().nullable()();
  RealColumn get proteinPer100g => real().nullable()();
  RealColumn get energyKcalPer100g => real().nullable()();
  RealColumn get servingSizeG => real().nullable()();
  TextColumn get servingDescription => text().nullable()();
  TextColumn get source => text()();
  TextColumn get confidence => text().withDefault(const Constant('C'))();
  TextColumn get category => text().nullable()();
  DateTimeColumn get cachedAt => dateTime().withDefault(currentDateAndTime)();

  /// ⭐ T2-C (T1-11, Drift v14): vláknina na 100 g — dřív se při uložení do
  /// cache zahodila. `null` = nevím.
  RealColumn get fiberPer100g => real().nullable()();
}
