import 'dart:convert';
import 'dart:developer' as dev;
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/food_photo_service.dart';
import 'package:mobile/data/local/dao/meal_dao.dart';

/// Výsledek jednoho pokusu o nahrání/smazání fotky na serveru — stejné tři
/// stavy jako u [MealPhotoUploadService] (fotky meal_eventů):
///  • [done]   — hotovo (odstraň z fronty).
///  • [retry]  — přechodná chyba (offline, 5xx, 503 vypnuto…) → nech ve
///               frontě, zkus příští sync.
///  • [giveUp] — trvalá chyba pro TENTO soubor (404 jídlo neexistuje, 413
///               příliš velké, 415 poškozený obrázek) → odstraň z fronty.
enum _Outcome { done, retry, giveUp }

/// Synchronizace fotek POLOŽEK KATALOGU jídel (23. 9. 2026).
///
/// 🗣️ Přání majitele: *„když už si někdo dělá nějaký katalog, tak ať se
/// synchronizuje CELÝ kompletně, všechna data o každé položce včetně fotek."*
///
/// Do teď fotka položky katalogu ([FoodPhotoService], `food_photo_<mealsId>`
/// + `app_documents/food_photos/`) žila ⛔ jen v telefonu → po odhlášení /
/// přeinstalaci nenávratně pryč. Fotky ZAPSANÝCH jídel (meal_events) se
/// přitom nahrávaly ([MealPhotoUploadService]) i stahovaly
/// ([MealEventPhotoService]). ⭐ Tohle je TENTÝŽ mechanismus pro katalog,
/// ⛔ ne druhý:
///
///  • UPLOAD = fronta v SharedPreferences (`localMealId → cesta`), kterou sync
///    projde v každém běhu ([processPending]); záznam čeká, dokud jídlo nemá
///    `serverId` (push jídla běží před ním), pak multipart
///    `POST /api/v1/meals/{serverId}/photo`. Úspěch ⇒ z fronty pryč
///    (idempotence). Přechodná chyba ⇒ zůstává ⇒ retry. ⭐ Offline: fotka se
///    nahraje, až bude síť — uložení jídla se ⛔ nikdy neblokuje.
///  • DELETE = druhá fronta (`[localMealId]`) → `DELETE /api/v1/meals/{id}/photo`.
///  • DOWNLOAD = při pullu katalogu ([ensureCached]): má-li serverové jídlo
///    `photo_path` a lokálně fotka není, stáhne se `GET .../photo` (WebP) a
///    uloží PŘÍMO do [FoodPhotoService] (totéž úložiště, které čte UI) ⇒
///    po přihlášení na novém telefonu se fotky katalogu **vrátí**.
///
/// ⭐ FAIL-SAFE: každá veřejná metoda je best-effort a ⛔ nikdy nevyhazuje —
/// fotka je bonus, položka katalogu je data. Selhání fotky ⛔ nesmí shodit
/// sync ani ztratit jídlo. ⛔ ŽÁDNÝ Drift sloupec ⇒ žádná migrace lokální DB.
class MealCatalogPhotoSyncService {
  MealCatalogPhotoSyncService({
    required Dio dio,
    MealCatalogPhotoQueueStore? queue,
    MealCatalogPhotoFiles? files,
  })  : _dio = dio,
        _queue = queue ?? SharedPrefsMealCatalogPhotoQueueStore(),
        _files = files ?? const FoodPhotoServiceFiles();

  final Dio _dio;
  final MealCatalogPhotoQueueStore _queue;
  final MealCatalogPhotoFiles _files;

  /// Horní strop velikosti souboru — MUSÍ sedět se serverem (413 nad 10 MB).
  /// [FoodPhotoService] fotky už při pořízení ořezává (≤1280 px, q85).
  static const int _maxUploadBytes = 10 * 1024 * 1024;

  // ── registrace záměrů (UI) ─────────────────────────────────────────────

  /// Uživatel vybral/vyfotil fotku jídla → zařaď do fronty uploadu.
  /// Volá se hned po [FoodPhotoService.pickAndSave]; ⛔ nic nenahrává
  /// synchronně (může být offline). Best-effort, nikdy nevyhazuje.
  Future<void> registerPendingUpload({
    required int localMealId,
    required String path,
  }) async {
    try {
      final q = await _queue.load();
      q.uploads[localMealId] = path;
      // Nová fotka ruší dřívější záměr smazat.
      q.deletes.remove(localMealId);
      await _queue.save(q);
    } catch (e) {
      dev.log('MealCatalogPhotoSync.registerPendingUpload error (ignored): $e');
    }
  }

  /// Uživatel fotku jídla odebral → zařaď do fronty mazání na serveru.
  /// Best-effort, nikdy nevyhazuje.
  Future<void> registerPendingDelete({required int localMealId}) async {
    try {
      final q = await _queue.load();
      q.uploads.remove(localMealId);
      q.deletes.add(localMealId);
      await _queue.save(q);
    } catch (e) {
      dev.log('MealCatalogPhotoSync.registerPendingDelete error (ignored): $e');
    }
  }

  // ── sync: push ─────────────────────────────────────────────────────────

  /// Zpracuje obě fronty. Volá sync PO pushi jídel (potřebuje `serverId`)
  /// a PŘED pullem katalogu (ať pull nestahuje, co se má právě smazat).
  /// Vrací počet úspěšně nahraných fotek. Best-effort — ⛔ nikdy nevyhazuje.
  Future<int> processPending(MealDao dao) async {
    var uploaded = 0;
    try {
      final q = await _queue.load();
      if (!q.backfillDone) {
        await _backfillExistingLocalPhotos(dao, q);
      }
      if (q.uploads.isEmpty && q.deletes.isEmpty) {
        if (q.dirty) await _queue.save(q);
        return 0;
      }

      // 1) mazání
      for (final localId in q.deletes.toList()) {
        final meal = await dao.getById(localId);
        final serverId = meal?.serverId;
        if (meal == null) {
          q.deletes.remove(localId); // řádek zmizel → není co mazat
          continue;
        }
        if (serverId == null) continue; // čekej na push jídla
        final outcome = await _deleteOnServer(serverId);
        if (outcome != _Outcome.retry) q.deletes.remove(localId);
      }

      // 2) upload (iterace přes KOPII klíčů — mapu mutujeme)
      for (final localId in q.uploads.keys.toList()) {
        final path = q.uploads[localId];
        if (path == null || path.isEmpty) {
          q.uploads.remove(localId);
          continue;
        }
        final meal = await dao.getById(localId);
        if (meal == null || !meal.isActive) {
          q.uploads.remove(localId); // jídlo pryč → záměr zahoď
          continue;
        }
        final serverId = meal.serverId;
        if (serverId == null) continue; // push jídla ještě neproběhl → příště
        if (!File(path).existsSync()) {
          q.uploads.remove(localId); // soubor zmizel → není co nahrát
          continue;
        }
        final outcome = await _uploadToServer(serverId, path);
        if (outcome == _Outcome.done) {
          q.uploads.remove(localId);
          uploaded++;
        } else if (outcome == _Outcome.giveUp) {
          q.uploads.remove(localId);
        }
        // retry → zůstává ve frontě
      }

      await _queue.save(q);
    } catch (e) {
      dev.log('MealCatalogPhotoSync.processPending error (ignored): $e');
    }
    return uploaded;
  }

  /// Jednorázově (po instalaci téhle verze) projde jídla, která už fotku
  /// lokálně MAJÍ z dob, kdy se nesynchronizovala, a zařadí je do fronty.
  /// Bez toho by přání majitele platilo jen pro fotky pořízené od teď.
  Future<void> _backfillExistingLocalPhotos(
    MealDao dao,
    MealCatalogPhotoQueue q,
  ) async {
    try {
      final meals = await dao.getAll();
      for (final m in meals) {
        if (!m.isActive) continue;
        if (q.uploads.containsKey(m.id) || q.deletes.contains(m.id)) continue;
        final path = await _files.getPhotoPath(m.id);
        if (path == null) continue;
        q.uploads[m.id] = path;
      }
      q.backfillDone = true;
      q.dirty = true;
    } catch (e) {
      // Backfill zkusíme příště — flag zůstává false.
      dev.log('MealCatalogPhotoSync.backfill error (ignored): $e');
    }
  }

  Future<_Outcome> _uploadToServer(int serverMealId, String path) async {
    try {
      final file = File(path);
      final lenBytes = await file.length();
      if (lenBytes > _maxUploadBytes) {
        dev.log('MealCatalogPhotoSync: skip oversized ($lenBytes B) '
            'meal=$serverMealId');
        return _Outcome.giveUp;
      }
      final formData = FormData.fromMap({
        'file': await MultipartFile.fromFile(path, filename: p.basename(path)),
      });
      final resp = await _dio.post(
        '${ApiConstants.mealsPath}$serverMealId/photo',
        data: formData,
      );
      final code = resp.statusCode ?? 0;
      return (code == 200 || code == 201) ? _Outcome.done : _Outcome.retry;
    } on DioException catch (e) {
      final code = e.response?.statusCode ?? 0;
      // Trvalé chyby TOHOTO souboru/jídla → vzdej to (odstraň z fronty):
      // 404 jídlo neexistuje, 413 příliš velké, 415 poškozený obrázek.
      if (code == 404 || code == 413 || code == 415) {
        dev.log('MealCatalogPhotoSync: give up meal=$serverMealId HTTP $code');
        return _Outcome.giveUp;
      }
      dev.log('MealCatalogPhotoSync: upload failed meal=$serverMealId '
          '${e.type} $code');
      return _Outcome.retry;
    } catch (e) {
      dev.log('MealCatalogPhotoSync: upload error meal=$serverMealId $e');
      return _Outcome.retry;
    }
  }

  Future<_Outcome> _deleteOnServer(int serverMealId) async {
    try {
      final resp = await _dio.delete(
        '${ApiConstants.mealsPath}$serverMealId/photo',
      );
      final code = resp.statusCode ?? 0;
      return (code == 200 || code == 204) ? _Outcome.done : _Outcome.retry;
    } on DioException catch (e) {
      final code = e.response?.statusCode ?? 0;
      if (code == 404) return _Outcome.giveUp; // jídlo pryč → není co mazat
      return _Outcome.retry;
    } catch (_) {
      return _Outcome.retry;
    }
  }

  // ── sync: pull ─────────────────────────────────────────────────────────

  /// Best-effort: má-li serverové jídlo fotku (`photo_path`) a lokálně
  /// žádná není, stáhne WebP z `GET /api/v1/meals/{serverMealId}/photo` a
  /// uloží ji do [FoodPhotoService] (totéž úložiště, které čte UI).
  ///
  /// Idempotentní: lokálně existující fotka se ⛔ znovu nestahuje (šetří
  /// data; stejně jako `MealEventPhotoService.ensureCached`). Přeskočí
  /// jídla s čekajícím uploadem/mazáním (lokální úmysl má přednost).
  /// ⛔ NIKDY nevyhazuje — selhání nesmí rozbít sync.
  Future<String?> ensureCached({
    required int localMealId,
    required int serverMealId,
  }) async {
    try {
      final existing = await _files.getPhotoPath(localMealId);
      if (existing != null) return existing;

      final q = await _queue.load();
      if (q.uploads.containsKey(localMealId) ||
          q.deletes.contains(localMealId)) {
        return null;
      }

      final resp = await _dio.get<List<int>>(
        '${ApiConstants.mealsPath}$serverMealId/photo',
        options: Options(responseType: ResponseType.bytes),
      );
      final code = resp.statusCode ?? 0;
      final bytes = resp.data;
      if (code != 200 || bytes == null || bytes.isEmpty) return null;
      return await _files.saveDownloaded(foodId: localMealId, bytes: bytes);
    } catch (e) {
      dev.log('MealCatalogPhotoSync.ensureCached error (ignored): $e');
      return null;
    }
  }

  /// Logout/switch účtu: zahoď fronty (fotky samotné maže
  /// `FoodPhotoService.clearAll`). Best-effort + idempotentní.
  Future<void> clearAll() async {
    try {
      await _queue.clear();
    } catch (e) {
      dev.log('MealCatalogPhotoSync.clearAll error (ignored): $e');
    }
  }
}

// ═══════════════════════════════════════════════════════════════════════════
// Úložiště fronty — produkce SharedPreferences, testy paměť.
// ═══════════════════════════════════════════════════════════════════════════

/// Stav front (uploady, mazání, backfill flag). Interní tvar; ven jde jen
/// přes [MealCatalogPhotoQueueStore].
class MealCatalogPhotoQueue {
  MealCatalogPhotoQueue({
    Map<int, String>? uploads,
    Set<int>? deletes,
    this.backfillDone = false,
  })  : uploads = uploads ?? <int, String>{},
        deletes = deletes ?? <int>{};

  final Map<int, String> uploads;
  final Set<int> deletes;
  bool backfillDone;

  /// Byl změněn backfill flag bez jiné změny (ať se uloží).
  bool dirty = false;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'uploads': uploads.map((k, v) => MapEntry(k.toString(), v)),
        'deletes': deletes.toList(),
        'backfill_done': backfillDone,
      };

  static MealCatalogPhotoQueue fromJson(Object? raw) {
    if (raw is! Map) return MealCatalogPhotoQueue();
    final uploads = <int, String>{};
    final rawUp = raw['uploads'];
    if (rawUp is Map) {
      rawUp.forEach((k, v) {
        final id = int.tryParse(k.toString());
        if (id != null && v is String && v.isNotEmpty) uploads[id] = v;
      });
    }
    final deletes = <int>{};
    final rawDel = raw['deletes'];
    if (rawDel is List) {
      for (final d in rawDel) {
        if (d is int) deletes.add(d);
      }
    }
    return MealCatalogPhotoQueue(
      uploads: uploads,
      deletes: deletes,
      backfillDone: raw['backfill_done'] == true,
    );
  }
}

/// Kde žijí fronty fotek katalogu.
abstract class MealCatalogPhotoQueueStore {
  Future<MealCatalogPhotoQueue> load();
  Future<void> save(MealCatalogPhotoQueue q);
  Future<void> clear();
}

class SharedPrefsMealCatalogPhotoQueueStore
    implements MealCatalogPhotoQueueStore {
  /// Klíč v SharedPreferences. Hodnota = JSON `{uploads, deletes, backfill_done}`.
  static const String prefsKey = 'meal_catalog_photo_queue_v1';

  @override
  Future<MealCatalogPhotoQueue> load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(prefsKey);
    if (raw == null || raw.isEmpty) return MealCatalogPhotoQueue();
    try {
      return MealCatalogPhotoQueue.fromJson(jsonDecode(raw));
    } catch (_) {
      return MealCatalogPhotoQueue(); // poškozený JSON → prázdná fronta
    }
  }

  @override
  Future<void> save(MealCatalogPhotoQueue q) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(prefsKey, jsonEncode(q.toJson()));
  }

  @override
  Future<void> clear() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(prefsKey);
  }
}

/// Fronta v paměti — pro testy (bez pluginu SharedPreferences).
class InMemoryMealCatalogPhotoQueueStore
    implements MealCatalogPhotoQueueStore {
  String? _json;

  /// Testovací náhled: `localMealId → cesta` čekající na upload.
  Map<int, String> get pendingUploads =>
      _json == null ? <int, String>{} : MealCatalogPhotoQueue.fromJson(jsonDecode(_json!)).uploads;

  /// Testovací náhled: lokální id čekající na smazání na serveru.
  Set<int> get pendingDeletes =>
      _json == null ? <int>{} : MealCatalogPhotoQueue.fromJson(jsonDecode(_json!)).deletes;

  @override
  Future<MealCatalogPhotoQueue> load() async =>
      _json == null ? MealCatalogPhotoQueue() : MealCatalogPhotoQueue.fromJson(jsonDecode(_json!));

  @override
  Future<void> save(MealCatalogPhotoQueue q) async {
    _json = jsonEncode(q.toJson());
  }

  @override
  Future<void> clear() async {
    _json = null;
  }
}

// ═══════════════════════════════════════════════════════════════════════════
// Přístup k lokálním souborům fotek — produkce FoodPhotoService (path_provider),
// testy dočasný adresář.
// ═══════════════════════════════════════════════════════════════════════════

abstract class MealCatalogPhotoFiles {
  Future<String?> getPhotoPath(int localMealId);
  Future<String> saveDownloaded({required int foodId, required List<int> bytes});
}

/// Produkce: deleguje na [FoodPhotoService] (totéž úložiště, které čte UI).
class FoodPhotoServiceFiles implements MealCatalogPhotoFiles {
  const FoodPhotoServiceFiles();

  @override
  Future<String?> getPhotoPath(int localMealId) =>
      FoodPhotoService.getPhotoPath(localMealId);

  @override
  Future<String> saveDownloaded({
    required int foodId,
    required List<int> bytes,
  }) =>
      FoodPhotoService.saveDownloaded(foodId: foodId, bytes: bytes);
}

/// Testy: mapa v paměti + soubory v zadaném adresáři.
class InMemoryMealCatalogPhotoFiles implements MealCatalogPhotoFiles {
  InMemoryMealCatalogPhotoFiles(this.dir);

  final Directory dir;
  final Map<int, String> paths = <int, String>{};

  @override
  Future<String?> getPhotoPath(int localMealId) async {
    final path = paths[localMealId];
    if (path == null || !File(path).existsSync()) return null;
    return path;
  }

  @override
  Future<String> saveDownloaded({
    required int foodId,
    required List<int> bytes,
  }) async {
    final path = p.join(dir.path, 'food_$foodId.webp');
    await File(path).writeAsBytes(bytes, flush: true);
    paths[foodId] = path;
    return path;
  }
}
