import 'package:drift/drift.dart';

@DataClassName('InsulinDoseRow')
class InsulinDosesTable extends Table {
  @override
  String get tableName => 'insulin_doses';

  IntColumn get localId => integer().autoIncrement()();
  TextColumn get localUuid => text().unique()();
  IntColumn get serverId => integer().nullable()();
  IntColumn get userId => integer()();
  RealColumn get amount => real()();
  TextColumn get insulinType => text()(); // rapid|long|mixed
  TextColumn get insulinName => text()();
  DateTimeColumn get timestamp => dateTime()();
  TextColumn get source => text()(); // novopen6|manual|mock
  TextColumn get penSerial => text().nullable()();
  TextColumn get idempotencyKey => text().unique()();
  TextColumn get note => text().nullable()();
  // M236c: IOB subtype uložen per-dávka (kazeta se může měnit)
  TextColumn get insulinSubtype => text().nullable()();
  /// Sprint 10 D: server-side meal_event_id pairing (Alembic 0030).
  /// Stored locally so the history UI can render linked doses under
  /// their meal_event without a round-trip to the server. NULL = free
  /// / correction dose.
  IntColumn get mealEventId => integer().nullable()();
  /// F1 (logging feature 2026-07): železný link na bolus_suggestions.id.
  /// Vyplní se při vytvoření dávky z pending_bolus_suggestion_id tokenu
  /// (30 min TTL). Posílá se při ingestu → server nastaví FK
  /// insulin_doses.bolus_suggestion_id (návrh ↔ reálná dávka).
  /// NULL = dávka nevznikla z doporučení kalkulačky.
  IntColumn get bolusSuggestionId => integer().nullable()();
  /// M89: Priming / pen flush — excluded from statistics.
  BoolColumn get isPrime =>
      boolean().withDefault(const Constant(false))();
  BoolColumn get isDeleted =>
      boolean().withDefault(const Constant(false))();
  TextColumn get syncStatus =>
      text().withDefault(const Constant('pending'))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();
}
