import 'package:drift/drift.dart';

/// PHASE 2: HbA1c readings (offline-first). Mirrors BloodPressureTable.
/// value = percent (3.0–20.0).
@DataClassName('Hba1cRow')
class Hba1cTable extends Table {
  @override
  String get tableName => 'hba1c_readings';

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
