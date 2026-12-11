import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/meal_event_repository_impl.dart';
import 'package:mobile/data/repositories/meal_repository_impl.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_cubit.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_state.dart';

import '../helpers/mock_sync_service.dart';

void main() {
  late AppDatabase db;
  late MealRepositoryImpl mealRepo;
  late MealEventRepositoryImpl mealEventRepo;

  setUp(() async {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    mealRepo = MealRepositoryImpl(db: db);
    mealEventRepo = MealEventRepositoryImpl(db: db);
    await mealRepo.seedIfEmpty();

    // M133: `QuickAddCubit.save()` po uložení pouští sync přes
    // `GetIt.instance<SyncService>()` — BEZ registrace to hodilo výjimku
    // uvnitř try/catch v `save()` a cubit skončil ve stavu `error` místo
    // `saved`. Testy pak selhávaly na něčem, co v produkci funguje (tam je
    // SyncService vždy registrovaný).
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<SyncService>(createMockSyncService());
  });

  tearDown(() async {
    await GetIt.instance.reset();
    await db.close();
  });

  QuickAddCubit createCubit() => QuickAddCubit(
        mealRepo: mealRepo,
        mealEventRepo: mealEventRepo,
        userId: 1,
      );

  group('QuickAddCubit', () {
    test('initial state loads meals and categories from DB', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      expect(cubit.state.meals, isNotEmpty);
      expect(cubit.state.categories, isNotEmpty);
      expect(cubit.state.selectedMeal, isNull);
      expect(cubit.state.status, QuickAddStatus.idle);

      await cubit.close();
    });

    test('selectMeal updates state with meal defaults', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      final meal = cubit.state.meals.first;
      cubit.selectMeal(meal);

      expect(cubit.state.selectedMeal, isNotNull);
      expect(cubit.state.selectedMeal!.id, meal.id);
      expect(cubit.state.portionValue, meal.defaultPortionValue);
      expect(cubit.state.portionUnit, meal.defaultPortionUnit);

      await cubit.close();
    });

    test('save creates meal event + sync_queue atomically', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      final meal = cubit.state.meals.first;
      cubit.selectMeal(meal);
      cubit.updateEventTime(DateTime(2026, 3, 24, 12, 0));

      await cubit.save();

      expect(cubit.state.status, QuickAddStatus.saved);

      // Verify DB has the event.
      final events = await db.mealEventDao.getRecent(limit: 10);
      expect(events, hasLength(1));
      expect(events.first.mealNameSnapshot, meal.name);
      expect(events.first.syncStatus, 'pending');

      // Verify sync_queue has entry.
      final queue = await db.syncQueueDao.getPending();
      expect(queue, hasLength(1));
      expect(queue.first.entityType, 'meal_event');
      expect(queue.first.operation, 'create');

      await cubit.close();
    });

    test('save resets selectedMeal after success', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      cubit.selectMeal(cubit.state.meals.first);
      cubit.updateEventTime(DateTime(2026, 3, 24, 12, 0));
      await cubit.save();

      expect(cubit.state.selectedMeal, isNull);

      await cubit.close();
    });

    test('duplicate submit is rejected', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      final meal = cubit.state.meals.first;
      final eventTime = DateTime(2026, 3, 24, 12, 0);

      cubit.selectMeal(meal);
      cubit.updateEventTime(eventTime);
      await cubit.save();

      // Try to save same meal at same time.
      cubit.selectMeal(meal);
      cubit.updateEventTime(eventTime);
      await cubit.save();

      expect(cubit.state.status, QuickAddStatus.error);
      expect(cubit.state.errorMessage, 'duplicate');

      // Only one event in DB.
      final events = await db.mealEventDao.getRecent(limit: 10);
      expect(events, hasLength(1));

      await cubit.close();
    });

    test('selectCategory filters meals', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      expect(cubit.state.meals, isNotEmpty);

      // Select first category.
      final category = cubit.state.categories.first;
      cubit.selectCategory(category.id);
      await Future<void>.delayed(const Duration(milliseconds: 100));

      expect(cubit.state.selectedCategoryId, category.id);
      expect(cubit.state.showFavorites, isFalse);

      await cubit.close();
    });

    test('clearSelection resets to meal picker', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      cubit.selectMeal(cubit.state.meals.first);
      expect(cubit.state.selectedMeal, isNotNull);

      cubit.clearSelection();
      expect(cubit.state.selectedMeal, isNull);
      expect(cubit.state.status, QuickAddStatus.idle);

      await cubit.close();
    });

    test('updatePortionValue and updateNote update state', () async {
      final cubit = createCubit();
      await Future<void>.delayed(const Duration(milliseconds: 100));

      cubit.updatePortionValue(2.5);
      expect(cubit.state.portionValue, 2.5);

      cubit.updateNote('test note');
      expect(cubit.state.note, 'test note');

      await cubit.close();
    });
  });

  group('Stream queries for UI refresh', () {
    test('watchRecent stream updates after addMealEvent', () async {
      final meals = await db.mealDao.getAll();
      expect(meals, isNotEmpty);

      final stream = mealEventRepo.watchRecent(limit: 10);
      final first = await stream.first;
      expect(first, isEmpty);

      await mealEventRepo.addMealEvent(
        localUuid: 'test-uuid-1',
        userId: 1,
        mealId: meals.first.id,
        mealNameSnapshot: meals.first.name,
        portionValue: 1.0,
        portionUnit: 'porce',
        eventTime: DateTime(2026, 3, 24, 12, 0),
      );

      final updated = await stream.first;
      expect(updated, hasLength(1));
      expect(updated.first.mealNameSnapshot, meals.first.name);
      expect(updated.first.syncStatus, 'pending');
    });

    test('sync_queue watchPending reflects pending count', () async {
      final pendingStream = db.syncQueueDao.watchPending();
      final initial = await pendingStream.first;
      expect(initial, isEmpty);

      final meals = await db.mealDao.getAll();
      await mealEventRepo.addMealEvent(
        localUuid: 'test-uuid-2',
        userId: 1,
        mealId: meals.first.id,
        mealNameSnapshot: meals.first.name,
        portionValue: 1.0,
        portionUnit: 'porce',
        eventTime: DateTime(2026, 3, 24, 13, 0),
      );

      final updated = await pendingStream.first;
      expect(updated, hasLength(1));
    });
  });
}
