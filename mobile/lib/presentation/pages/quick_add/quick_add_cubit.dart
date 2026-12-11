import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/domain/repositories/meal_repository.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_state.dart';
import 'package:uuid/uuid.dart';

/// M27 (audit 2026-09-25): SNÍMEK vstupů jídla z okamžiku, kdy se otevřela
/// karta s dávkou.
///
/// Proč: `save()` dřív četl AKTUÁLNÍ stav formuláře. Když se karta zavřela
/// během potvrzování a uživatel mezitím vybral jiné jídlo (nebo změnil
/// porci), dokončené potvrzení uložilo TO jiné jídlo — s dávkou k tomu
/// původnímu. Se snímkem se uloží přesně to, k čemu byla dávka navržena.
class QuickAddSnimek {
  const QuickAddSnimek({
    required this.meal,
    required this.portionValue,
    required this.portionUnit,
    required this.eventTime,
    required this.note,
  });

  final MealEntity meal;
  final double portionValue;
  final String portionUnit;
  final DateTime eventTime;
  final String note;

  /// Snímek z aktuálního stavu; `null`, když není vybrané jídlo.
  /// [portionValue] přepíše porci (hodnota rozparsovaná z pole — FOOD01).
  static QuickAddSnimek? zeStavu(
    QuickAddState state, {
    double? portionValue,
  }) {
    final meal = state.selectedMeal;
    if (meal == null) return null;
    return QuickAddSnimek(
      meal: meal,
      portionValue: portionValue ?? state.portionValue,
      portionUnit: state.portionUnit,
      eventTime: state.eventTime,
      note: state.note,
    );
  }
}

class QuickAddCubit extends Cubit<QuickAddState> {
  final MealRepository _mealRepo;
  final MealEventRepository _mealEventRepo;
  final int userId;

  StreamSubscription<dynamic>? _mealsSub;
  StreamSubscription<dynamic>? _categoriesSub;

  /// Tracks last saved (mealId, eventTime) to prevent duplicate submit.
  (int, DateTime)? _lastSaved;

  QuickAddCubit({
    required MealRepository mealRepo,
    required MealEventRepository mealEventRepo,
    required this.userId,
  })  : _mealRepo = mealRepo,
        _mealEventRepo = mealEventRepo,
        super(QuickAddState()) {
    _subscribeToMeals();
    _subscribeToCategories();
  }

  void _subscribeToMeals() {
    _mealsSub = _mealRepo.watchMeals().listen((meals) {
      emit(state.copyWith(meals: meals));
    });
  }

  void _subscribeToCategories() {
    _categoriesSub = _mealRepo.watchCategories().listen((categories) {
      emit(state.copyWith(categories: categories));
    });
  }

  void selectCategory(int? categoryId) {
    emit(state.copyWith(
      selectedCategoryId: () => categoryId,
      showFavorites: false,
    ),);
    _updateMealStream();
  }

  void showFavorites() {
    emit(state.copyWith(
      showFavorites: true,
      selectedCategoryId: () => null,
    ),);
    _updateMealStream();
  }

  void _updateMealStream() {
    _mealsSub?.cancel();
    if (state.showFavorites) {
      _mealsSub = _mealRepo.watchFavorites().listen((meals) {
        emit(state.copyWith(meals: meals));
      });
    } else if (state.selectedCategoryId != null) {
      _mealsSub = _mealRepo
          .watchByCategory(state.selectedCategoryId!)
          .listen((meals) {
        emit(state.copyWith(meals: meals));
      });
    } else {
      _mealsSub = _mealRepo.watchMeals().listen((meals) {
        emit(state.copyWith(meals: meals));
      });
    }
  }

  // M125: Search query for filtering meals
  void updateSearch(String query) {
    emit(state.copyWith(searchQuery: query));
  }

  void selectMeal(MealEntity meal) {
    emit(state.copyWith(
      selectedMeal: () => meal,
      portionValue: meal.defaultPortionValue,
      portionUnit: meal.defaultPortionUnit,
      status: QuickAddStatus.idle,
      errorMessage: () => null,
    ),);
  }

  void updatePortionValue(double value) {
    emit(state.copyWith(portionValue: value));
  }

  void updatePortionUnit(String unit) {
    emit(state.copyWith(portionUnit: unit));
  }

  void updateEventTime(DateTime time) {
    emit(state.copyWith(eventTime: time));
  }

  void updateNote(String note) {
    emit(state.copyWith(note: note));
  }

  /// [localUuid] — 2026-09-02: volající ho smí dodat předem, aby na TENTÝŽ
  /// záznam mohl navázat pizza připomínku (přeplánování po úpravě času,
  /// zrušení po smazání). Bez něj se vygeneruje jako dřív.
  ///
  /// [snimek] — M27: vstupy z okamžiku otevření karty s dávkou. Bez něj se
  /// bere aktuální stav formuláře (jako dřív).
  Future<void> save({String? localUuid, QuickAddSnimek? snimek}) async {
    final snap = snimek ?? QuickAddSnimek.zeStavu(state);
    if (snap == null) return;
    final meal = snap.meal;

    // Duplicate submit guard: same meal + same eventTime (rounded to minute).
    final eventMinute = DateTime(
      snap.eventTime.year,
      snap.eventTime.month,
      snap.eventTime.day,
      snap.eventTime.hour,
      snap.eventTime.minute,
    );
    final key = (meal.id, eventMinute);
    if (_lastSaved == key) {
      emit(state.copyWith(
        status: QuickAddStatus.error,
        errorMessage: () => 'duplicate',
      ),);
      return;
    }

    emit(state.copyWith(status: QuickAddStatus.saving));

    try {
      // Find category name for snapshot.
      String? categorySnapshot;
      if (meal.categoryId != null) {
        final categories = state.categories;
        final cat = categories.where((c) => c.id == meal.categoryId);
        if (cat.isNotEmpty) {
          categorySnapshot = cat.first.name;
        }
      }

      await _mealEventRepo.addMealEvent(
        localUuid: localUuid ?? const Uuid().v4(),
        userId: userId,
        mealId: meal.id,
        mealNameSnapshot: meal.name,
        categorySnapshot: categorySnapshot,
        portionValue: snap.portionValue,
        portionUnit: snap.portionUnit,
        eventTime: snap.eventTime,
        note: snap.note.isEmpty ? null : snap.note,
      );

      _lastSaved = key;

      // M133: Trigger background sync after saving meal
      unawaited(GetIt.instance<SyncService>().sync().then(
          (_) {}, onError: (e) => debugPrint('[QuickAdd] Background sync error: $e'),),);

      // M27: formulář se vyprázdní jen tehdy, když v něm pořád je TOTÉŽ
      // jídlo — rozepsané jiné jídlo se nesmaže.
      final stejneJidlo = state.selectedMeal?.id == meal.id;
      emit(state.copyWith(
        status: QuickAddStatus.saved,
        selectedMeal: stejneJidlo ? () => null : null,
        note: stejneJidlo ? '' : null,
        errorMessage: () => null,
      ),);
    } catch (e) {
      emit(state.copyWith(
        status: QuickAddStatus.error,
        errorMessage: () => e.toString(),
      ),);
    }
  }

  void clearSelection() {
    emit(state.copyWith(
      selectedMeal: () => null,
      status: QuickAddStatus.idle,
      errorMessage: () => null,
    ),);
  }

  void resetStatus() {
    emit(state.copyWith(
      status: QuickAddStatus.idle,
      errorMessage: () => null,
    ),);
  }

  @override
  Future<void> close() {
    _mealsSub?.cancel();
    _categoriesSub?.cancel();
    return super.close();
  }
}
