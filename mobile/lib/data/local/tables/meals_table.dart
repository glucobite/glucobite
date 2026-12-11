import 'package:drift/drift.dart';

class MealsTable extends Table {
  @override
  String get tableName => 'meals';

  IntColumn get id => integer().autoIncrement()();
  IntColumn get serverId => integer().nullable()();
  TextColumn get name => text()();
  IntColumn get categoryId => integer().nullable()();
  TextColumn get defaultPortionUnit => text().withDefault(const Constant('porce'))();
  RealColumn get defaultPortionValue => real().withDefault(const Constant(1.0))();
  RealColumn get carbsGrams => real().nullable()(); // M281: optional carbs
  BoolColumn get isFavorite => boolean().withDefault(const Constant(false))();
  BoolColumn get isActive => boolean().withDefault(const Constant(true))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();

  // ⭐ T2-C (T1-09, O4a A, Drift v14): volitelné makroživiny NA VÝCHOZÍ
  // PORCI (stejně jako `carbsGrams`). `null` = „nevím" — ⛔ nikdy 0 za
  // neznámé (0 je platná známá hodnota). ⛔ Do výpočtu dávky NEVSTUPUJÍ
  // (bolus čte jen `carbsGrams` + porci).
  RealColumn get kcal => real().nullable()();
  RealColumn get proteinG => real().nullable()();
  RealColumn get fatG => real().nullable()();
  RealColumn get fiberG => real().nullable()();

  /// Hmotnost výchozí porce v gramech (hlavně u `ks` / `porce`); `null` = nevím.
  RealColumn get portionGrams => real().nullable()();

  /// Původ položky (`manual|import|barcode|food_db`, server `meals.source`);
  /// `null` = neznámý (starší položky). `import` ⇒ značka „z importu".
  TextColumn get source => text().nullable()();
}
