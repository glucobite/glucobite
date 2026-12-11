import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/public_foods_cache_table.dart';

part 'food_cache_dao.g.dart';

/// M307b: DAO for offline food cache.
@DriftAccessor(tables: [PublicFoodsCacheTable])
class FoodCacheDao extends DatabaseAccessor<AppDatabase>
    with _$FoodCacheDaoMixin {
  FoodCacheDao(super.db);

  /// Lookup by barcode (exact match).
  Future<PublicFoodCacheRow?> getByBarcode(String barcode) {
    return (select(publicFoodsCacheTable)
          ..where((t) => t.barcode.equals(barcode))
          ..limit(1))
        .getSingleOrNull();
  }

  /// Search by name (LIKE pattern).
  Future<List<PublicFoodCacheRow>> searchByName(String query, {int limit = 15}) {
    return (select(publicFoodsCacheTable)
          ..where((t) =>
              t.name.like('%$query%') | t.nameCz.like('%$query%') | t.brand.like('%$query%'),)
          ..orderBy([(t) => OrderingTerm.asc(t.confidence)])
          ..limit(limit))
        .get();
  }

  /// Upsert a food item (by barcode or name+source).
  Future<void> upsert(PublicFoodsCacheTableCompanion entry) async {
    final barcode = entry.barcode.value;
    if (barcode != null) {
      final existing = await getByBarcode(barcode);
      if (existing != null) {
        await (update(publicFoodsCacheTable)
              ..where((t) => t.localId.equals(existing.localId)))
            .write(entry);
        return;
      }
    }
    await into(publicFoodsCacheTable).insert(entry,
        mode: InsertMode.insertOrReplace,);
  }

  /// Get recently cached items (for "Nedavne" section).
  Future<List<PublicFoodCacheRow>> getRecent({int limit = 10}) {
    return (select(publicFoodsCacheTable)
          ..orderBy([(t) => OrderingTerm.desc(t.cachedAt)])
          ..limit(limit))
        .get();
  }
}
