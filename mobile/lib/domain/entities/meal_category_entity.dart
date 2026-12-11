class MealCategoryEntity {
  final int id;
  final int? serverId;
  final String name;
  final String nameNormalized;
  final String color;
  final String icon;
  final int sortOrder;

  const MealCategoryEntity({
    required this.id,
    this.serverId,
    required this.name,
    required this.nameNormalized,
    required this.color,
    required this.icon,
    required this.sortOrder,
  });
}
