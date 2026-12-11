import 'dart:async';
import 'dart:convert';
import 'dart:developer' as dev;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart';
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Rozhodnutí „obnovit dřív smazané jídlo?" (23. 9. 2026).
///
/// PROČ TOHLE EXISTUJE
/// Push jídla bez `serverId` může narazit na 409 + `is_active=false`: na
/// serveru už JE jídlo se stejným klíčem (`_mealNameToKey` = lowercase bez
/// diakritiky ⇒ „Zmrzlina"/„zmrzlina" jsou totéž), ale uživatel ho kdysi
/// smazal. Ten signál nese DVA různé úmysly, které nejde rozlišit strojově:
///   • „smazal jsem to na jiném telefonu / před reinstalem — ať se to nevrací"
///     (Sprint 8 P1; sync dřív lokální řádek rovnou tvrdě smazal),
///   • „zadal jsem si to znovu, protože to zase chci" (a sync mu to smazal
///     pod rukama = ztráta dat, kterou nešlo poznat).
/// Rozhodl majitel: appka se ZEPTÁ. Jenže sync běží na pozadí, kde se není
/// koho zeptat → sync řádek ⛔ nesmaže, ⛔ nepošle znovu a jen ho ODLOŽÍ sem
/// (`markPending`). Otázka se položí až z obrazovky katalogu jídel
/// ([pending] → dialog → [restore] / [keepDeleted]).
///
/// ⭐ Fail-safe je NECHAT ŘÁDEK LEŽET. Nemazat smí být výsledek nejistoty;
/// smazat nikdy. Proto každá chyba v téhle službě končí „nic se nestalo".
///
/// Úložiště: SharedPreferences (JSON seznam) — ⛔ ŽÁDNÁ migrace Drift DB.
/// Vazba na lokální řádek je přes jeho `id`; když řádek mezitím zmizí nebo
/// dostane `serverId` jinou cestou, záznam se při čtení sám vyřadí.
class PendingMealRestore {
  const PendingMealRestore({
    required this.localId,
    required this.serverId,
    required this.name,
  });

  /// Drift `meals.id` lokálního řádku, který čeká na rozhodnutí.
  final int localId;

  /// `id` smazaného jídla na serveru (z těla 409).
  final int serverId;

  /// Název pro dialog („Jídlo »X« jste dřív smazal…").
  final String name;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'local_id': localId,
        'server_id': serverId,
        'name': name,
      };

  static PendingMealRestore? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final localId = raw['local_id'];
    final serverId = raw['server_id'];
    final name = raw['name'];
    if (localId is! int || serverId is! int) return null;
    return PendingMealRestore(
      localId: localId,
      serverId: serverId,
      name: name is String ? name : '',
    );
  }
}

/// Kde žije seznam čekajících rozhodnutí. Produkce = SharedPreferences,
/// testy = paměť (viz [InMemoryMealRestorePendingStore]).
abstract class MealRestorePendingStore {
  Future<List<PendingMealRestore>> load();
  Future<void> save(List<PendingMealRestore> items);
}

class SharedPrefsMealRestorePendingStore implements MealRestorePendingStore {
  /// Klíč v SharedPreferences. Hodnota = JSON pole [PendingMealRestore].
  static const String prefsKey = 'meal_restore_pending_v1';

  @override
  Future<List<PendingMealRestore>> load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(prefsKey);
    if (raw == null || raw.isEmpty) return const <PendingMealRestore>[];
    final decoded = jsonDecode(raw);
    if (decoded is! List) return const <PendingMealRestore>[];
    return decoded
        .map(PendingMealRestore.fromJson)
        .whereType<PendingMealRestore>()
        .toList();
  }

  @override
  Future<void> save(List<PendingMealRestore> items) async {
    final prefs = await SharedPreferences.getInstance();
    if (items.isEmpty) {
      await prefs.remove(prefsKey);
      return;
    }
    await prefs.setString(
      prefsKey,
      jsonEncode(items.map((e) => e.toJson()).toList()),
    );
  }
}

/// Úložiště v paměti — pro testy (bez pluginu SharedPreferences).
class InMemoryMealRestorePendingStore implements MealRestorePendingStore {
  List<PendingMealRestore> items = [];

  @override
  Future<List<PendingMealRestore>> load() async => List.of(items);

  @override
  Future<void> save(List<PendingMealRestore> newItems) async {
    items = List.of(newItems);
  }
}

class MealRestoreDecisionService {
  MealRestoreDecisionService({
    required Dio dio,
    required AppDatabase db,
    MealRestorePendingStore? store,
  })  : _dio = dio,
        _db = db,
        _store = store ?? SharedPrefsMealRestorePendingStore();

  final Dio _dio;
  final AppDatabase _db;
  final MealRestorePendingStore _store;

  final _changes = StreamController<void>.broadcast();

  /// Vystřelí, kdykoli se seznam čekajících změní (sync něco odložil,
  /// uživatel rozhodl). UI si podle toho znovu přečte [pending].
  Stream<void> get changes => _changes.stream;

  void dispose() {
    _changes.close();
  }

  /// Seznam jídel, u kterých se má uživatel rozhodnout. Záznamy bez živého
  /// lokálního řádku (smazán jinde) nebo s řádkem, který už `serverId` má
  /// (propojen jinou cestou), se tiše vyřadí — otázka by neměla smysl.
  Future<List<PendingMealRestore>> pending() async {
    try {
      final items = await _store.load();
      if (items.isEmpty) return const <PendingMealRestore>[];
      final alive = <PendingMealRestore>[];
      for (final item in items) {
        final row = await _db.mealDao.getById(item.localId);
        if (row == null || !row.isActive || row.serverId != null) continue;
        alive.add(item);
      }
      if (alive.length != items.length) {
        await _store.save(alive);
      }
      return alive;
    } catch (e) {
      dev.log('MealRestore.pending error (ignored): $e');
      return const <PendingMealRestore>[];
    }
  }

  /// Lokální `id` řádků čekajících na rozhodnutí — sync je při pushi
  /// PŘESKOČÍ (⛔ žádné tlučení na server tím samým 409). Při chybě čtení
  /// vrací prázdno: řádek se pak nanejvýš pošle znovu a dostane stejný 409,
  /// ⛔ nikdy se nesmaže.
  Future<Set<int>> pendingLocalIds() async {
    try {
      final items = await _store.load();
      return items.map((e) => e.localId).toSet();
    } catch (e) {
      dev.log('MealRestore.pendingLocalIds error (ignored): $e');
      return const <int>{};
    }
  }

  /// Sync (pozadí) sem odloží řádek po 409 + `is_active=false`. Idempotentní.
  /// ⛔ NIKDY nesahá na UI a ⛔ nikdy nemaže. Best-effort — nevyhazuje.
  Future<void> markPending({
    required int localId,
    required int serverId,
    required String name,
  }) async {
    try {
      final items = await _store.load();
      final idx = items.indexWhere((e) => e.localId == localId);
      final entry = PendingMealRestore(
        localId: localId,
        serverId: serverId,
        name: name,
      );
      final updated = List.of(items);
      if (idx >= 0) {
        updated[idx] = entry;
      } else {
        updated.add(entry);
      }
      await _store.save(updated);
      _emit();
    } catch (e) {
      dev.log('MealRestore.markPending error (ignored): $e');
    }
  }

  /// Volba „Obnovit": PUT /meals/{serverId} `{is_active: true}` (server od
  /// 23. 9. 2026 smazané jídlo touhle cestou najde), pak `serverId` na
  /// lokální řádek. Vrací `true` při úspěchu; při selhání (offline, 5xx)
  /// záznam ZŮSTÁVÁ čekat — zeptáme se příště znovu, řádek se nemaže.
  Future<bool> restore(PendingMealRestore item) async {
    try {
      final response = await _dio.put(
        '${ApiConstants.mealsPath}${item.serverId}',
        data: {'is_active': true},
      );
      final code = response.statusCode ?? 0;
      if (code != 200) {
        dev.log('MealRestore.restore: HTTP $code for ${item.serverId}');
        return false;
      }
    } on DioException catch (e) {
      final code = e.response?.statusCode;
      if (code == 404) {
        // Serverové jídlo mezitím zmizelo úplně → k čemu se vázat. Lokální
        // řádek necháme jako obyčejné nové jídlo: odebrat z čekárny, ať ho
        // příští sync pošle jako nový POST.
        await _remove(item.localId);
        return true;
      }
      dev.log('MealRestore.restore failed: ${e.type} $code');
      return false;
    } catch (e) {
      dev.log('MealRestore.restore error: $e');
      return false;
    }

    await _db.mealDao.updateByLocalId(
      item.localId,
      MealsTableCompanion(
        serverId: Value(item.serverId),
        isActive: const Value(true),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
    await _remove(item.localId);
    return true;
  }

  /// Volba „Nechat smazané": teprve TEĎ tvrdé smazání lokálního řádku
  /// (dnešní chování Sprint 8 P1, jen s vědomím uživatele).
  Future<void> keepDeleted(PendingMealRestore item) async {
    await _db.mealDao.hardDeleteMeal(item.localId);
    await _remove(item.localId);
  }

  Future<void> _remove(int localId) async {
    try {
      final items = await _store.load();
      final updated = items.where((e) => e.localId != localId).toList();
      await _store.save(updated);
    } catch (e) {
      dev.log('MealRestore._remove error (ignored): $e');
    }
    _emit();
  }

  void _emit() {
    if (!_changes.isClosed) _changes.add(null);
  }
}
