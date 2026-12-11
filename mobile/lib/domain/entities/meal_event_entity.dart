class MealEventEntity {
  final int localId;
  final String localUuid;
  final int? serverId;
  final int userId;
  final int mealId;
  final String mealNameSnapshot;
  final String? categorySnapshot;
  final double portionValue;
  final String portionUnit;
  final DateTime eventTime;
  final String? note;
  final bool isDeleted;
  final String syncStatus;
  final DateTime createdAtLocal;
  final DateTime updatedAtLocal;

  /// ⭐ T2-C (O4b A): snímek výživy za snědenou porci; `null` = nevím.
  final double? nutritionCarbsG;
  final double? nutritionKcal;
  final double? nutritionProteinG;
  final double? nutritionFatG;
  final double? nutritionFiberG;

  const MealEventEntity({
    required this.localId,
    required this.localUuid,
    this.serverId,
    required this.userId,
    required this.mealId,
    required this.mealNameSnapshot,
    this.categorySnapshot,
    required this.portionValue,
    required this.portionUnit,
    required this.eventTime,
    this.note,
    required this.isDeleted,
    required this.syncStatus,
    required this.createdAtLocal,
    required this.updatedAtLocal,
    this.nutritionCarbsG,
    this.nutritionKcal,
    this.nutritionProteinG,
    this.nutritionFatG,
    this.nutritionFiberG,
  });
}
