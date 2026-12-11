import 'package:drift/drift.dart';

/// M257b: Local Drift table for rescue events (offline-first).
@DataClassName('RescueEventRow')
class RescueEventsTable extends Table {
  @override
  String get tableName => 'rescue_events';

  IntColumn get localId => integer().autoIncrement()();
  IntColumn get serverId => integer().nullable()();
  IntColumn get userId => integer()();
  DateTimeColumn get timestamp => dateTime()();
  /// POPISEK jednotky. Historicky whitelist „kostky"/„lzicky"; od gramové
  /// domény (2026-08-05) nese `unit_label` katalogové položky („tableta",
  /// „bonbon", „100 ml"). Nikdy se z něj nic nepočítá — je to jen text.
  TextColumn get unitType => text().nullable()();
  /// POČET KUSŮ (u starých řádků pseudojednotky). Člověk v hypoglykémii
  /// počítá bonbony, ne gramy — převod na gramy dělá aplikace/server.
  RealColumn get amount => real().nullable()();
  TextColumn get note => text().nullable()();

  // ── Gramová doména (server migrace 0071, lokální schema v13) ───────────
  // ⚠️ Tyhle gramy NEVSTUPUJÍ do výpočtu doporučené dávky ani do COB —
  // viz docs/DESIGN-lecba-hypoglykemie-2026-08-05.md. Slouží výhradně
  // k retrospektivnímu vyhodnocení (odpověď na gram, detekce přeléčení).
  /// Gramy sacharidů. `null` = neznáme a NEDOMÝŠLÍME si je.
  RealColumn get carbsGrams => real().nullable()();
  /// Původ gramáže: 'declared' | 'catalog' | 'estimated' (null = neznámý).
  TextColumn get carbsSource => text().nullable()();
  /// Typ sacharidu = nositel rychlosti nástupu:
  /// 'glucose' | 'sucrose' | 'mixed' | 'other'.
  TextColumn get carbType => text().nullable()();
  /// Klíč katalogové položky — SNAPSHOT, ne FK. Oprava katalogu nesmí
  /// zpětně měnit historii léčby.
  TextColumn get rescueItemKey => text().nullable()();
  IntColumn get hypoEventId => integer().nullable()(); // pairing flag
  BoolColumn get paired =>
      boolean().withDefault(const Constant(false))();
  /// 'synced' | 'pending' | 'pending_update' | 'deleted'
  TextColumn get syncStatus =>
      text().withDefault(const Constant('synced'))();
  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();
}
