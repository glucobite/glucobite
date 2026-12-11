import 'dart:developer' as dev;
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';

/// V5 (audit 2026-07): lokální CACHE serverových fotek meal_eventů.
///
/// Doplněk k [FoodPhotoService] (ta drží LOKÁLNÍ katalogové fotky podle
/// `meals.id`). Tahle služba drží fotky STAŽENÉ ZE SERVERU podle meal_event
/// **serverId** — aby se fotka jídla zobrazila i po reinstalaci nebo na jiném
/// zařízení, kde lokální katalogová fotka není.
///
/// Stejný princip jako [FoodPhotoService]: soubor v `app_documents/` +
/// mapování v SharedPreferences (`meal_event_photo_<serverId>` → cesta).
/// ŽÁDNÝ Drift sloupec → žádné migrace / build_runner.
///
/// Návaznost:
///  • Sync (`_upsertMealEventFromServer`) při pullu meal_eventu, který má
///    `photo_path`, zavolá [ensureCached] → jednorázově stáhne WebP fotku.
///  • UI (detail výskytu jídla + historie) čte [getPhotoPath] podle serverId
///    a preferuje serverovou fotku před lokální katalogovou. Best-effort: když
///    fotka není v cache (offline / ještě nestaženo), UI spadne na lokální.
class MealEventPhotoService {
  MealEventPhotoService._();

  /// Prefix klíče v SharedPreferences (klíč = serverId meal_eventu).
  static const String _keyPrefix = 'meal_event_photo_';

  /// Podsložka v app documents dir.
  static const String _dirName = 'meal_event_photos';

  static String _key(int serverEventId) => '$_keyPrefix$serverEventId';

  /// Vrátí absolutní cestu ke STAŽENÉ serverové fotce daného eventu, nebo
  /// `null` když není v cache (případně soubor mezitím zmizel).
  static Future<String?> getPhotoPath(int serverEventId) async {
    final prefs = await SharedPreferences.getInstance();
    final path = prefs.getString(_key(serverEventId));
    if (path == null || path.isEmpty) return null;
    // Defensivně: pokud soubor zmizel, vrať null (UI ukáže fallback).
    if (!File(path).existsSync()) return null;
    return path;
  }

  /// Best-effort: pokud fotka eventu ještě NENÍ v cache, stáhne ji přes authed
  /// [dio] z `GET /api/v1/meal-events/{serverEventId}/photo`, uloží do
  /// `app_documents/` a zapíše mapování. Vrací cestu, nebo `null` při chybě.
  ///
  /// NIKDY nevyhazuje — selhání (offline, 404, 503 vypnuté nahrávání…) nesmí
  /// rozbít sync. Idempotentní: už-stažená fotka se znovu nestahuje.
  static Future<String?> ensureCached({
    required int serverEventId,
    required Dio dio,
  }) async {
    try {
      // Už v cache? → nic nestahuj (idempotence, šetří data).
      final existing = await getPhotoPath(serverEventId);
      if (existing != null) return existing;

      final resp = await dio.get<List<int>>(
        '${ApiConstants.mealEventsPath}$serverEventId/photo',
        options: Options(responseType: ResponseType.bytes),
      );
      final code = resp.statusCode ?? 0;
      final bytes = resp.data;
      if (code != 200 || bytes == null || bytes.isEmpty) return null;

      final docs = await getApplicationDocumentsDirectory();
      final dir = Directory(p.join(docs.path, _dirName));
      if (!dir.existsSync()) {
        dir.createSync(recursive: true);
      }
      // Server vrací WebP (image/webp) — Flutter na Androidu WebP dekóduje.
      final destPath = p.join(dir.path, 'event_$serverEventId.webp');
      await File(destPath).writeAsBytes(bytes, flush: true);

      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_key(serverEventId), destPath);
      return destPath;
    } catch (e) {
      dev.log('MealEventPhoto.ensureCached error (ignored): $e');
      return null;
    }
  }

  /// Smaže cache fotku eventu (soubor + mapování). Volitelné (úklid).
  static Future<void> remove(int serverEventId) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final old = prefs.getString(_key(serverEventId));
      if (old != null && old.isNotEmpty) {
        final f = File(old);
        if (f.existsSync()) f.deleteSync();
      }
      await prefs.remove(_key(serverEventId));
    } catch (_) {
      // Nezáleží — soubor možná už neexistuje.
    }
  }

  /// AUD7-002 (audit Codex #7): smaž VŠECHNY stažené serverové fotky
  /// meal_eventů — soubory na disku i JEJICH SharedPreferences mapování.
  ///
  /// Volá se z wipe/logout cesty při přepnutí/odhlášení účtu
  /// (`AuthRepositoryImpl`). `AppDatabase.wipeAllHealthData()` maže jen DB
  /// tabulky; bez tohoto úklidu by fotky jídel účtu A zůstaly plaintext v app
  /// documents a jejich mapovací klíče v preferences → dalšímu účtu B.
  ///
  /// best-effort + idempotentní: dílčí selhání (chybějící složka/klíč) nesmí
  /// shodit logout; opakované volání je no-op.
  static Future<void> clearAll() async {
    // 1) Smaž všechna mapování v SharedPreferences (prefix meal_event_photo_).
    try {
      final prefs = await SharedPreferences.getInstance();
      final keys = prefs
          .getKeys()
          .where((k) => k.startsWith(_keyPrefix))
          .toList(growable: false);
      for (final k in keys) {
        await prefs.remove(k);
      }
    } catch (e) {
      dev.log('MealEventPhoto.clearAll prefs error (ignored): $e');
    }
    // 2) Smaž celou složku s fotkami (soubory na disku).
    try {
      final docs = await getApplicationDocumentsDirectory();
      final dir = Directory(p.join(docs.path, _dirName));
      if (dir.existsSync()) {
        dir.deleteSync(recursive: true);
      }
    } catch (e) {
      dev.log('MealEventPhoto.clearAll dir error (ignored): $e');
    }
  }
}
