import 'package:mobile/domain/entities/meal_event_entity.dart';

abstract class MealEventRepository {
  Stream<List<MealEventEntity>> watchRecent({int limit = 50});

  Stream<List<MealEventEntity>> watchByDateRange({
    required DateTime from,
    required DateTime to,
    int limit = 100,
  });

  Future<MealEventEntity?> getByLocalUuid(String localUuid);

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
  });
}
