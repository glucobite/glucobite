import 'package:drift/drift.dart';

class MealCategoriesTable extends Table {
  @override
  String get tableName => 'meal_categories';

  IntColumn get id => integer().autoIncrement()();
  IntColumn get serverId => integer().nullable()();
  TextColumn get name => text()();
  TextColumn get nameNormalized => text()();
  TextColumn get color => text().withDefault(const Constant('#888888'))();
  TextColumn get icon => text().withDefault(const Constant('🍽️'))();
  IntColumn get sortOrder => integer().withDefault(const Constant(0))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();
}
