import 'dart:async';

import 'package:drift/drift.dart';
import 'package:get_it/get_it.dart';
import 'package:mobile/core/nutrition/nutrition_values.dart'; // T2-C
import 'package:mobile/core/services/app_event_logger.dart'; // F4
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/domain/entities/meal_event_entity.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';

class MealEventRepositoryImpl implements MealEventRepository {
  final AppDatabase _db;

  MealEventRepositoryImpl({required AppDatabase db}) : _db = db;

  @override
  Stream<List<MealEventEntity>> watchRecent({int limit = 50}) {
    return _db.mealEventDao.watchRecent(limit: limit).map(
          (rows) => rows.map(_fromRow).toList(),
        );
  }

  @override
  Stream<List<MealEventEntity>> watchByDateRange({
    required DateTime from,
    required DateTime to,
    int limit = 100,
  }) {
    return _db.mealEventDao
        .watchByDateRange(from: from, to: to, limit: limit)
        .map((rows) => rows.map(_fromRow).toList());
  }

  @override
  Future<MealEventEntity?> getByLocalUuid(String localUuid) async {
    final row = await _db.mealEventDao.getByLocalUuid(localUuid);
    return row == null ? null : _fromRow(row);
  }

  @override
  Future<void> addMealEvent({
    required String localUuid,
    required int userId,
    required int mealId,
    required String mealNameSnapshot,
    String? categorySnapshot,
    required double portionValue,
    required String portionUnit,
    required DateTime eventTime,
    String? note,
  }) async {
    final now = DateTime.now();
    await _db.transaction(() async {
      // ⭐ T2-C (O4b A): snímek výživy za SNĚDENOU porci z katalogu v tuhle
      // chvíli (jen když sedí jednotka, jinak „nevím"). Pozdější oprava
      // katalogu historii nepřepíše. ⛔ Dávku to neovlivní.
      final snimek = snimekZKatalogu(
        jidlo: await _db.mealDao.getById(mealId),
        snedenaPorce: portionValue,
        jednotka: portionUnit,
      );
      await _db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: localUuid,
          userId: userId,
          mealId: mealId,
          mealNameSnapshot: mealNameSnapshot,
          categorySnapshot: Value(categorySnapshot),
          portionValue: portionValue,
          portionUnit: portionUnit,
          eventTime: eventTime,
          note: Value(note),
          createdAtLocal: now,
          updatedAtLocal: now,
          nutritionCarbsG: Value(snimek.carbsG),
          nutritionKcal: Value(snimek.kcal),
          nutritionProteinG: Value(snimek.proteinG),
          nutritionFatG: Value(snimek.fatG),
          nutritionFiberG: Value(snimek.fiberG),
        ),
      );
      await _db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: localUuid,
        operation: 'create',
      );
    });

    // F4 (logging feature): zaznamenej zalogované jídlo (per-event signál pro
    // model). Fire-and-forget; bez tajemství. AppEventLogger žije v hlavním
    // isolatu — guard přes GetIt, kdyby nebyl registrován (testy).
    try {
      if (GetIt.instance.isRegistered<AppEventLogger>()) {
        unawaited(
          GetIt.instance<AppEventLogger>().log('meal_logged', payload: {
            'meal_id': mealId,
            'portion_value': portionValue,
            'portion_unit': portionUnit,
            'has_note': note != null && note.isNotEmpty,
            'event_time': eventTime.toUtc().toIso8601String(),
          },),
        );
      }
    } catch (_) {
      // fire-and-forget
    }
  }

  MealEventEntity _fromRow(MealEventRow row) => MealEventEntity(
        localId: row.localId,
        localUuid: row.localUuid,
        serverId: row.serverId,
        userId: row.userId,
        mealId: row.mealId,
        mealNameSnapshot: row.mealNameSnapshot,
        categorySnapshot: row.categorySnapshot,
        portionValue: row.portionValue,
        portionUnit: row.portionUnit,
        eventTime: row.eventTime,
        note: row.note,
        isDeleted: row.isDeleted,
        syncStatus: row.syncStatus,
        createdAtLocal: row.createdAtLocal,
        updatedAtLocal: row.updatedAtLocal,
        nutritionCarbsG: row.nutritionCarbsG,
        nutritionKcal: row.nutritionKcal,
        nutritionProteinG: row.nutritionProteinG,
        nutritionFatG: row.nutritionFatG,
        nutritionFiberG: row.nutritionFiberG,
      );
}
