import 'dart:convert';
import 'dart:developer' as dev;
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/food_photo_service.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';

/// Výsledek jednoho pokusu o nahrání fotky.
///  • [uploaded] — 200/201, hotovo (odstraň z fronty, započítej).
///  • [retry]    — přechodná chyba (offline, 5xx, 503 vypnuto…) → nech ve
///                 frontě, zkus příště.
///  • [giveUp]   — trvalá chyba pro TENTO soubor (404 event neexistuje, 413
///                 příliš velké, 415 poškozený obrázek) → odstraň z fronty,
///                 opakování nemá smysl.
enum _PhotoUploadOutcome { uploaded, retry, giveUp }

/// Foto k jídlu (2026-07): nahrání LOKÁLNÍ fotky jídla NA SERVER k danému
/// meal_eventu (per-event foto logging).
///
/// Doplněk k [FoodPhotoService] — NEMĚNÍ offline-first lokální chování, jen
/// PŘIDÁVÁ upload. Fotky dál žijí v SharedPreferences mimo Drift/sync vrstvu.
///
/// Návaznost (jak je foto svázáno s meal_eventem):
///  • [FoodPhotoService] drží mapování `katalogové meals.id (LOKÁLNÍ) → cesta`.
///  • Když se meal_event úspěšně PUSHNE na server a dostane `serverId`, sync
///    zavolá [registerPendingPhotoForMeal] s jeho `localUuid` + LOKÁLNÍM
///    katalogovým `mealId`. Má-li katalogové jídlo lokální foto, uloží se
///    intent `localUuid → cesta` do fronty (SharedPreferences JSON mapa).
///  • [uploadPending] pak (v každém syncu) frontu zpracuje: dohledá event dle
///    `localUuid`, a jakmile má `serverId`, multipartem nahraje foto na
///    `POST /api/v1/meal-events/{serverId}/photo`. Po úspěchu záznam z fronty
///    SMAŽE → idempotence (nenahrává se znovu při každém syncu). Při chybě
///    záznam ZŮSTANE ve frontě → retry příští sync.
///
/// PROČ intent zachytáváme až při PUSHi (a ne skenováním všech eventů):
///  • `meal_events.meal_id` je po FOOD05 LOKÁLNÍ PK katalogu (přesně klíč
///    [FoodPhotoService]); `< 0` = serverové id jídla, které lokálně zatím
///    není; `0` = bez katalogu (V2a-10, komentář opraven 2026-09-26 — dřív tu
///    stálo, že stažený event nese SERVEROVÉ meal_id).
///  • Skenování všech eventů by ale nahrálo fotku i k eventům staženým ze
///    serveru (zapsaným na jiném zařízení / dřív). Push-success je jediný
///    bod, kde je jisté, že event vznikl v TOMHLE telefonu s touto položkou
///    katalogu. Kód je bezpečný, změnil se jen komentář.
class MealPhotoUploadService {
  MealPhotoUploadService({required Dio dio}) : _dio = dio;

  final Dio _dio;

  /// Klíč fronty čekajících nahrání v SharedPreferences.
  /// Hodnota = JSON mapa `localUuid → absolutní cesta k fotce`.
  static const String _pendingKey = 'meal_event_pending_photo_v1';

  /// Horní strop velikosti souboru — MUSÍ sedět se serverem (backend odmítá
  /// > 10 MB HTTP 413). Server foto navíc sám zmenší; FoodPhotoService fotky
  /// už při pořízení ořezává (≤1280 px, q85) → typicky pod 1 MB.
  static const int _maxUploadBytes = 10 * 1024 * 1024; // 10 MB (= server cap)

  /// Zaregistruje intent nahrát foto pro daný meal_event, POKUD má jeho
  /// katalogové jídlo lokální foto. Jídlo bez fotky = no-op.
  ///
  /// Voláno ze sync push cesty hned po přiřazení `serverId` (tam je `mealId`
  /// jednoznačně LOKÁLNÍ katalogové id). Best-effort — nikdy nevyhazuje.
  Future<void> registerPendingPhotoForMeal({
    required String localUuid,
    required int catalogMealId,
  }) async {
    try {
      final path = await FoodPhotoService.getPhotoPath(catalogMealId);
      if (path == null) return; // jídlo bez fotky → nic neděláme
      final prefs = await SharedPreferences.getInstance();
      final map = _readMap(prefs);
      if (map[localUuid] == path) return; // už zaregistrováno se stejnou cestou
      map[localUuid] = path;
      await prefs.setString(_pendingKey, jsonEncode(map));
    } catch (e) {
      dev.log('MealPhotoUpload.register error (ignored): $e');
    }
  }

  /// Zpracuje frontu čekajících fotek. Pro každý záznam dohledá event dle
  /// `localUuid`; jakmile má `serverId`, nahraje foto a záznam z fronty
  /// odstraní. Vrací počet úspěšně nahraných fotek. Best-effort — nikdy
  /// nevyhazuje (selhání nesmí rozbít sync jídel).
  Future<int> uploadPending(MealEventDao dao) async {
    var uploaded = 0;
    try {
      final prefs = await SharedPreferences.getInstance();
      final map = _readMap(prefs);
      if (map.isEmpty) return 0;

      var changed = false;
      // Iterujeme přes KOPII klíčů — mapu během průchodu mutujeme.
      for (final localUuid in map.keys.toList()) {
        final path = map[localUuid];
        if (path == null || path.isEmpty) {
          map.remove(localUuid);
          changed = true;
          continue;
        }

        final event = await dao.getByLocalUuid(localUuid);
        // Event zmizel nebo byl smazán → intent zahoď.
        if (event == null || event.isDeleted) {
          map.remove(localUuid);
          changed = true;
          continue;
        }
        // Ještě nemá serverId (push neproběhl) → nech ve frontě, zkusíme příště.
        final serverId = event.serverId;
        if (serverId == null) continue;

        // Soubor mezitím zmizel → není co nahrát, zahoď intent.
        if (!File(path).existsSync()) {
          map.remove(localUuid);
          changed = true;
          continue;
        }

        final outcome =
            await _uploadPhoto(serverEventId: serverId, photoPath: path);
        if (outcome == _PhotoUploadOutcome.uploaded) {
          map.remove(localUuid);
          changed = true;
          uploaded++;
        } else if (outcome == _PhotoUploadOutcome.giveUp) {
          // Trvalá chyba tohoto souboru → odstraň, ať fronta neroste.
          map.remove(localUuid);
          changed = true;
        }
        // _PhotoUploadOutcome.retry → PONECHÁME ve frontě → retry příští sync.
      }

      if (changed) {
        if (map.isEmpty) {
          await prefs.remove(_pendingKey);
        } else {
          await prefs.setString(_pendingKey, jsonEncode(map));
        }
      }
    } catch (e) {
      dev.log('MealPhotoUpload.uploadPending error (ignored): $e');
    }
    return uploaded;
  }

  /// Multipart POST fotky na server (`file` field). Mapování stavů viz
  /// [_PhotoUploadOutcome].
  Future<_PhotoUploadOutcome> _uploadPhoto({
    required int serverEventId,
    required String photoPath,
  }) async {
    try {
      final file = File(photoPath);
      if (!file.existsSync()) return _PhotoUploadOutcome.giveUp;
      final lenBytes = await file.length();
      if (lenBytes > _maxUploadBytes) {
        // Server by stejně vrátil 413 → nemá smysl to zkoušet.
        dev.log('MealPhotoUpload: skip oversized photo ($lenBytes B) '
            'event=$serverEventId');
        return _PhotoUploadOutcome.giveUp;
      }

      // Endpoint: POST /api/v1/meal-events/{event_id}/photo (multipart `file`).
      // Dio při FormData sám nastaví Content-Type multipart/form-data +
      // boundary (přebije application/json z BaseOptions). Auth Bearer +
      // cookies doplní interceptory sdíleného Dia.
      final formData = FormData.fromMap({
        'file': await MultipartFile.fromFile(
          photoPath,
          filename: p.basename(photoPath),
        ),
      });

      final resp = await _dio.post(
        '${ApiConstants.mealEventsPath}$serverEventId/photo',
        data: formData,
      );
      final code = resp.statusCode ?? 0;
      return (code == 200 || code == 201)
          ? _PhotoUploadOutcome.uploaded
          : _PhotoUploadOutcome.retry;
    } on DioException catch (e) {
      final code = e.response?.statusCode ?? 0;
      // Trvalé chyby TOHOTO souboru/eventu → vzdej to (odstraň z fronty):
      //  404 = event neexistuje (smazán), 413 = příliš velké,
      //  415 = poškozený/nepodporovaný obrázek.
      if (code == 404 || code == 413 || code == 415) {
        dev.log('MealPhotoUpload: give up event=$serverEventId HTTP $code');
        return _PhotoUploadOutcome.giveUp;
      }
      // Ostatní (offline, timeout, 5xx, 503 vypnuto…) = přechodné → retry.
      dev.log('MealPhotoUpload: upload failed event=$serverEventId '
          '${e.type} $code');
      return _PhotoUploadOutcome.retry;
    } catch (e) {
      dev.log('MealPhotoUpload: upload error event=$serverEventId $e');
      return _PhotoUploadOutcome.retry;
    }
  }

  /// Bezpečné načtení JSON mapy fronty ze SharedPreferences.
  Map<String, String> _readMap(SharedPreferences prefs) {
    final raw = prefs.getString(_pendingKey);
    if (raw == null || raw.isEmpty) return <String, String>{};
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map) {
        return decoded.map(
          (k, v) => MapEntry(k.toString(), v.toString()),
        );
      }
    } catch (_) {
      // Poškozený JSON → začni s prázdnou frontou.
    }
    return <String, String>{};
  }
}
