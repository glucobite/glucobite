import 'package:drift/drift.dart';

/// M295: Blood pressure readings (offline-first).
@DataClassName('BloodPressureRow')
class BloodPressureTable extends Table {
  @override
  String get tableName => 'blood_pressure_readings';

  IntColumn get localId => integer().autoIncrement()();
  IntColumn get serverId => integer().nullable()();
  IntColumn get userId => integer()();
  DateTimeColumn get timestamp => dateTime()();
  IntColumn get systolic => integer()();
  IntColumn get diastolic => integer()();
  IntColumn get pulse => integer().nullable()();
  TextColumn get arm => text().nullable()();
  TextColumn get position => text().nullable()();
  TextColumn get note => text().nullable()();
  TextColumn get idempotencyKey => text()();
  TextColumn get syncStatus =>
      text().withDefault(const Constant('pending'))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();
}
