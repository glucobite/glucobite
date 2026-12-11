import 'package:drift/drift.dart';

@DataClassName('GlucoseReadingRow')
class GlucoseReadingsTable extends Table {
  @override
  String get tableName => 'glucose_readings';

  IntColumn get localId => integer().autoIncrement()();
  TextColumn get localUuid => text().unique()();
  IntColumn get serverId => integer().nullable()();
  IntColumn get userId => integer()();
  RealColumn get value => real()(); // mmol/L always
  DateTimeColumn get timestamp => dateTime()();
  TextColumn get source =>
      text()(); // libre3|libre2|manual|dexcom_g7|mock
  TextColumn get sensorSerial => text().nullable()();
  IntColumn get rawValue => integer().nullable()();
  BoolColumn get isCalibration =>
      boolean().withDefault(const Constant(false))();
  BoolColumn get isDeleted =>
      boolean().withDefault(const Constant(false))();
  TextColumn get syncStatus =>
      text().withDefault(const Constant('pending'))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();
}
