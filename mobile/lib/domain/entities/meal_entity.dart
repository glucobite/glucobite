class MealEntity {
  final int id;
  final int? serverId;
  final String name;
  final int? categoryId;
  final String defaultPortionUnit;
  final double defaultPortionValue;
  final bool isFavorite;
  final double? carbsGrams; // M281: optional carbs

  // ⭐ T2-C (O4a A): volitelná makra na výchozí porci; `null` = nevím.
  // ⛔ Do výpočtu dávky nevstupují (kalkulačka čte jen [carbsGrams]).
  final double? kcal;
  final double? proteinG;
  final double? fatG;
  final double? fiberG;
  final double? portionGrams;

  /// Původ položky (`manual|import|barcode|food_db`), `null` = neznámý.
  final String? source;

  const MealEntity({
    required this.id,
    this.serverId,
    required this.name,
    this.categoryId,
    required this.defaultPortionUnit,
    required this.defaultPortionValue,
    required this.isFavorite,
    this.carbsGrams,
    this.kcal,
    this.proteinG,
    this.fatG,
    this.fiberG,
    this.portionGrams,
    this.source,
  });
}
