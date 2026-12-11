import 'package:drift/drift.dart';

@DataClassName('MealEventRow')
class MealEventsTable extends Table {
  @override
  String get tableName => 'meal_events';

  IntColumn get localId => integer().autoIncrement()();
  TextColumn get localUuid => text().unique()();
  IntColumn get serverId => integer().nullable()();
  IntColumn get userId => integer()();
  IntColumn get mealId => integer()();
  TextColumn get mealNameSnapshot => text()();
  TextColumn get categorySnapshot => text().nullable()();
  RealColumn get portionValue => real()();
  TextColumn get portionUnit => text()();
  DateTimeColumn get eventTime => dateTime()();
  TextColumn get note => text().nullable()();
  BoolColumn get isDeleted =>
      boolean().withDefault(const Constant(false))();
  TextColumn get syncStatus =>
      text().withDefault(const Constant('pending'))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();

  // ⭐ T2-C (O4b A, Drift v14): SNÍMEK výživy v okamžiku zápisu — za
  // SNĚDENOU porci (už přepočtený). Pozdější oprava katalogu historii
  // nepřepíše. `null` = nevím (⛔ ne 0). Server: `nutrition_*` u meal_events.
  RealColumn get nutritionCarbsG => real().nullable()();
  RealColumn get nutritionKcal => real().nullable()();
  RealColumn get nutritionProteinG => real().nullable()();
  RealColumn get nutritionFatG => real().nullable()();
  RealColumn get nutritionFiberG => real().nullable()();
}
