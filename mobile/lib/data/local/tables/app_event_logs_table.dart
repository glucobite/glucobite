import 'package:drift/drift.dart';

/// F4 (logging feature 2026-07): generický „app-event log" — catch-all pro
/// dlouhý ocas akcí appky (zobrazené predikce/doporučení, potvrzení, změny
/// nastavení…), které nepokrývají typované tabulky. Offline-first, batch sync
/// s idempotency_key (vzor rescue_events / blood_pressure).
///
/// Payload = JSON string (na serveru JSONB). NIKDY sem neukládat tajemství
/// (hesla/tokeny) — jen anonymizovatelná telemetrie chování.
@DataClassName('AppEventLogRow')
class AppEventLogsTable extends Table {
  @override
  String get tableName => 'app_event_logs';

  IntColumn get localId => integer().autoIncrement()();
  IntColumn get serverId => integer().nullable()();

  /// Typ události, např. 'bolus_suggestion_shown', 'meal_logged',
  /// 'settings_changed'. Max 60 znaků (shodně se serverovým sloupcem).
  TextColumn get eventType => text().withLength(min: 1, max: 60)();

  /// Kdy událost nastala (UTC).
  DateTimeColumn get eventTs => dateTime()();

  /// Volitelný JSON payload (uložený jako string; na serveru JSONB).
  TextColumn get payload => text().nullable()();

  /// UUID pro server-side dedup (UNIQUE(user_id, idempotency_key)).
  TextColumn get idempotencyKey => text()();

  /// 'pending' | 'synced'
  TextColumn get syncStatus =>
      text().withDefault(const Constant('pending'))();

  DateTimeColumn get createdAtLocal => dateTime()();
  DateTimeColumn get updatedAtLocal => dateTime()();
}
