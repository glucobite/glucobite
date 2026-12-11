import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/seed_data.dart';
import 'package:mobile/data/repositories/meal_event_repository_impl.dart';
import 'package:mobile/data/repositories/meal_repository_impl.dart';
import 'package:drift/drift.dart';

void main() {
  late AppDatabase db;

  setUp(() {
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });

  tearDown(() async {
    await db.close();
  });

  group('MealCategoryDao', () {
    test('insertCategory and getAll', () async {
      final now = DateTime.now();
      await db.mealCategoryDao.insertCategory(
        MealCategoriesTableCompanion.insert(
          name: 'Snídaně',
          nameNormalized: 'snidane',
          color: const Value('#f59e0b'),
          icon: const Value('🌅'),
          sortOrder: const Value(1),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final categories = await db.mealCategoryDao.getAll();
      expect(categories, hasLength(1));
      expect(categories.first.name, 'Snídaně');
    });

    test('watchAll emits updates', () async {
      final now = DateTime.now();
      final stream = db.mealCategoryDao.watchAll();

      // Get initial empty state first.
      final first = await stream.first;
      expect(first, isEmpty);

      // Insert and verify the stream picks it up.
      await db.mealCategoryDao.insertCategory(
        MealCategoriesTableCompanion.insert(
          name: 'Oběd',
          nameNormalized: 'obed',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );

      final second = await stream.first;
      expect(second, hasLength(1));
    });
  });

  group('MealDao', () {
    test('insertMeal and getAll', () async {
      final now = DateTime.now();
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Pizza',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final meals = await db.mealDao.getAll();
      expect(meals, hasLength(1));
      expect(meals.first.name, 'Pizza');
    });

    test('watchFavorites returns only favorites', () async {
      final now = DateTime.now();
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'NotFav',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Fav',
          isFavorite: const Value(true),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final stream = db.mealDao.watchFavorites();
      final result = await stream.first;
      expect(result, hasLength(1));
      expect(result.first.name, 'Fav');
    });

    test('inactive meals are excluded from getAll', () async {
      final now = DateTime.now();
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Active',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Deleted',
          isActive: const Value(false),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final meals = await db.mealDao.getAll();
      expect(meals, hasLength(1));
      expect(meals.first.name, 'Active');
    });
  });

  group('MealEventDao', () {
    test('insertEvent and getRecent', () async {
      final now = DateTime.now();
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'uuid-1',
          userId: 1,
          mealId: 1,
          mealNameSnapshot: 'Pizza',
          portionValue: 2.0,
          portionUnit: 'krajíce',
          eventTime: now,
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final events = await db.mealEventDao.getRecent();
      expect(events, hasLength(1));
      expect(events.first.mealNameSnapshot, 'Pizza');
      expect(events.first.syncStatus, 'pending');
    });

    test('deleted events excluded from watchRecent', () async {
      final now = DateTime.now();
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'uuid-visible',
          userId: 1,
          mealId: 1,
          mealNameSnapshot: 'Visible',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: now,
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'uuid-deleted',
          userId: 1,
          mealId: 2,
          mealNameSnapshot: 'Deleted',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: now,
          isDeleted: const Value(true),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final result = await db.mealEventDao.watchRecent().first;
      expect(result, hasLength(1));
      expect(result.first.mealNameSnapshot, 'Visible');
    });

    test('markSynced updates syncStatus and serverId', () async {
      final now = DateTime.now();
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'uuid-sync',
          userId: 1,
          mealId: 1,
          mealNameSnapshot: 'Test',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: now,
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.mealEventDao.markSynced(
        localUuid: 'uuid-sync',
        serverId: 42,
      );
      final row = await db.mealEventDao.getByLocalUuid('uuid-sync');
      expect(row!.syncStatus, 'synced');
      expect(row.serverId, 42);
    });
  });

  group('SyncQueueDao', () {
    test('enqueue and getPending', () async {
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'uuid-1',
        operation: 'create',
      );
      final pending = await db.syncQueueDao.getPending();
      expect(pending, hasLength(1));
      expect(pending.first.entityType, 'meal_event');
      expect(pending.first.operation, 'create');
      expect(pending.first.attempts, 0);
    });

    test('deleteById removes entry', () async {
      final id = await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'uuid-del',
        operation: 'create',
      );
      await db.syncQueueDao.deleteById(id);
      final pending = await db.syncQueueDao.getPending();
      expect(pending, isEmpty);
    });

    test('deleteByEntity removes matching entries', () async {
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'uuid-ent',
        operation: 'create',
      );
      await db.syncQueueDao.deleteByEntity(
        entityType: 'meal_event',
        entityLocalUuid: 'uuid-ent',
      );
      final pending = await db.syncQueueDao.getPending();
      expect(pending, isEmpty);
    });
  });

  group('MealRepositoryImpl', () {
    test('seedIfEmpty populates categories and meals', () async {
      final repo = MealRepositoryImpl(db: db);
      await repo.seedIfEmpty();

      final categories = await repo.getCategories();
      expect(categories, hasLength(SeedData.categories.length));

      final meals = await db.mealDao.getAll(limit: 100);
      expect(meals, hasLength(SeedData.meals.length));
    });

    test('seedIfEmpty is idempotent', () async {
      final repo = MealRepositoryImpl(db: db);
      await repo.seedIfEmpty();
      await repo.seedIfEmpty(); // second call should be a no-op.

      final categories = await repo.getCategories();
      expect(categories, hasLength(SeedData.categories.length));
    });
  });

  group('MealEventRepositoryImpl', () {
    test('addMealEvent inserts event and sync queue entry', () async {
      final repo = MealEventRepositoryImpl(db: db);
      await repo.addMealEvent(
        localUuid: 'uuid-repo-1',
        userId: 1,
        mealId: 1,
        mealNameSnapshot: 'Banán',
        portionValue: 1.0,
        portionUnit: 'ks',
        eventTime: DateTime.now(),
      );

      final events = await db.mealEventDao.getRecent();
      expect(events, hasLength(1));
      expect(events.first.mealNameSnapshot, 'Banán');

      final queue = await db.syncQueueDao.getPending();
      expect(queue, hasLength(1));
      expect(queue.first.entityLocalUuid, 'uuid-repo-1');
    });
  });
}
