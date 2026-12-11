import 'dart:convert';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/foundation.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/app_event_log_dao.dart';

/// F4 (logging feature 2026-07): lehký logger generických událostí appky.
///
/// Zapíše lokální řádek do `app_event_logs` (idempotency_key = uuid v4),
/// který se pak batchově pushne na `POST /api/v1/app-events`
/// (SyncService._pushAppEvents). Fire-and-forget — chyba zápisu nikdy
/// nesmí shodit volající akci.
///
/// Registrováno jako GetIt singleton (viz injection.dart). Volá se jen z
/// HLAVNÍHO isolatu (má přístup k Drift/GetIt) — NE z background CGM isolatu,
/// který místo toho loguje notifikace přes HTTP do `notification_log`.
///
/// ⚠️ NIKDY sem neposílej tajemství (hesla, tokeny) — jen anonymizovatelnou
/// telemetrii chování (co appka nabídla → co uživatel udělal).
class AppEventLogger {
  AppEventLogger(this._db);

  final AppDatabase _db;
  static const _uuid = Uuid();

  AppEventLogDao get _dao => _db.appEventLogDao;

  /// Zaloguj událost. [eventType] např. 'bolus_suggestion_shown',
  /// 'bolus_suggestion_confirmed', 'meal_logged', 'settings_changed'.
  Future<void> log(String eventType, {Map<String, dynamic>? payload}) async {
    try {
      await _dao.insertEvent(
        AppEventLogsTableCompanion.insert(
          eventType: eventType,
          eventTs: DateTime.now().toUtc(),
          payload: Value(payload == null ? null : jsonEncode(payload)),
          idempotencyKey: _uuid.v4(),
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
        ),
      );
    } catch (e) {
      // Nikdy neblokuj volající akci kvůli logu.
      debugPrint('[AppEventLogger] log("$eventType") error: $e');
    }
  }
}
