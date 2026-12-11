import 'package:drift/drift.dart';

/// PHASE 2: Weight readings (offline-first). Mirrors BloodPressureTable.
/// value = kg (20–300).
@DataClassName('WeightRow')
class WeightTable extends Table {
  @override
  String get tableName => 'weight_readings';

  IntColumn get localId => integer().autoIncrement()();
  IntColumn get serverId => integer().nullable()();
  IntColumn get userId => integer()();
  DateTimeColumn get measuredAt => dateTime()();
  RealColumn get value => real()();
  TextColumn get note => text().nullable()();
  TextColumn get idempotencyKey => text()();
  TextColumn get syncStatus =>
      text().withDefault(const Constant('pending'))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();
}
