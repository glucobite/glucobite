import 'package:mobile/core/nutrition/hledani_jidel.dart'; // U8-2
import 'package:mobile/domain/entities/meal_category_entity.dart';
import 'package:mobile/domain/entities/meal_entity.dart';

enum QuickAddStatus { idle, saving, saved, error }

class QuickAddState {
  final List<MealEntity> meals;
  final List<MealCategoryEntity> categories;
  final int? selectedCategoryId;
  final MealEntity? selectedMeal;
  final double portionValue;
  final String portionUnit;
  final DateTime eventTime;
  final String note;
  final QuickAddStatus status;
  final String? errorMessage;
  final bool showFavorites;
  final String searchQuery; // M125

  QuickAddState({
    this.meals = const [],
    this.categories = const [],
    this.selectedCategoryId,
    this.selectedMeal,
    this.portionValue = 1.0,
    this.portionUnit = 'porce',
    DateTime? eventTime,
    this.note = '',
    this.status = QuickAddStatus.idle,
    this.errorMessage,
    this.showFavorites = false,
    this.searchQuery = '',
  }) : eventTime = eventTime ?? DateTime.now();

  /// M125: Meals filtered by search query (client-side filter).
  /// 🔎 U8-2 (16. 10. 2026): bez diakritiky, bez ohledu na velikost písmen,
  /// slova v libovolném pořadí, každé slovo jako část názvu
  /// ([odpovidaHledani]) — nadmnožina dřívějšího `contains`.
  List<MealEntity> get filteredMeals {
    if (searchQuery.isEmpty) return meals;
    return meals.where((m) => odpovidaHledani(m.name, searchQuery)).toList();
  }

  QuickAddState copyWith({
    List<MealEntity>? meals,
    List<MealCategoryEntity>? categories,
    int? Function()? selectedCategoryId,
    MealEntity? Function()? selectedMeal,
    double? portionValue,
    String? portionUnit,
    DateTime? eventTime,
    String? note,
    QuickAddStatus? status,
    String? Function()? errorMessage,
    bool? showFavorites,
    String? searchQuery,
  }) {
    return QuickAddState(
      meals: meals ?? this.meals,
      categories: categories ?? this.categories,
      selectedCategoryId: selectedCategoryId != null
          ? selectedCategoryId()
          : this.selectedCategoryId,
      selectedMeal:
          selectedMeal != null ? selectedMeal() : this.selectedMeal,
      portionValue: portionValue ?? this.portionValue,
      portionUnit: portionUnit ?? this.portionUnit,
      eventTime: eventTime ?? this.eventTime,
      note: note ?? this.note,
      status: status ?? this.status,
      errorMessage:
          errorMessage != null ? errorMessage() : this.errorMessage,
      showFavorites: showFavorites ?? this.showFavorites,
      searchQuery: searchQuery ?? this.searchQuery,
    );
  }
}
