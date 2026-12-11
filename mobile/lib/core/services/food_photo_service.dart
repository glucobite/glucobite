import 'dart:io';

import 'package:image_picker/image_picker.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// H5 / Katalog jídel (2026-06): správa fotek jídel.
///
/// Foto NENÍ uloženo v Drift DB (žádné migrace schématu) — místo toho:
///  • soubor se kopíruje do `app_documents/food_photos/`,
///  • mapování `foodId -> cesta` se ukládá do SharedPreferences pod klíčem
///    `food_photo_<foodId>` (foodId = lokální `meals.id` z katalogu).
///
/// Tím je foto trvalé (přežije restart) a nezasahuje do sync/DB vrstvy.
class FoodPhotoService {
  FoodPhotoService._();

  /// Prefix klíče v SharedPreferences (interní, neukazuje se).
  static const String _keyPrefix = 'food_photo_';

  /// Podsložka v app documents dir.
  static const String _dirName = 'food_photos';

  static String _key(int foodId) => '$_keyPrefix$foodId';

  /// Vrátí absolutní cestu k fotce daného jídla, nebo `null` když není
  /// nastavená (případně byl soubor mezitím smazán).
  static Future<String?> getPhotoPath(int foodId) async {
    final prefs = await SharedPreferences.getInstance();
    final path = prefs.getString(_key(foodId));
    if (path == null || path.isEmpty) return null;
    // Defensivně: pokud soubor zmizel, vrať null (UI ukáže placeholder).
    if (!File(path).existsSync()) return null;
    return path;
  }

  /// Otevře systémový picker (kamera nebo galerie), zkopíruje vybraný
  /// snímek do app documents dir a uloží mapování. Vrací novou cestu,
  /// nebo `null` když uživatel výběr zrušil / nastala chyba.
  static Future<String?> pickAndSave({
    required int foodId,
    required ImageSource source,
  }) async {
    final picker = ImagePicker();
    final XFile? picked = await picker.pickImage(
      source: source,
      // Rozumný strop kvůli velikosti souboru (avatar/detail nepotřebuje víc).
      maxWidth: 1280,
      maxHeight: 1280,
      imageQuality: 85,
    );
    if (picked == null) return null;

    final docs = await getApplicationDocumentsDirectory();
    final dir = Directory(p.join(docs.path, _dirName));
    if (!dir.existsSync()) {
      dir.createSync(recursive: true);
    }

    // Stabilní, ale unikátní jméno (foodId + timestamp) — umožní přepis fotky
    // bez nutnosti řešit cache starého souboru.
    final ext = p.extension(picked.path);
    final fileName =
        'food_${foodId}_${DateTime.now().millisecondsSinceEpoch}$ext';
    final destPath = p.join(dir.path, fileName);

    // Smaž případnou předchozí fotku tohoto jídla (úklid).
    await _deleteExisting(foodId);

    await File(picked.path).copy(destPath);

    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_key(foodId), destPath);
    return destPath;
  }

  /// 2026-09-23 (sync fotek katalogu): uloží fotku STAŽENOU ZE SERVERU
  /// (WebP bytes z `GET /api/v1/meals/{id}/photo`) jako lokální fotku jídla —
  /// do TÉHOŽ úložiště jako [pickAndSave], ať ji UI ([getPhotoPath]) i upload
  /// meal_event fotek vidí beze změny. Přepíše případnou předchozí fotku.
  /// Vrací novou cestu. Vyhazuje při I/O chybě (volající = best-effort).
  static Future<String> saveDownloaded({
    required int foodId,
    required List<int> bytes,
  }) async {
    final docs = await getApplicationDocumentsDirectory();
    final dir = Directory(p.join(docs.path, _dirName));
    if (!dir.existsSync()) {
      dir.createSync(recursive: true);
    }
    final fileName =
        'food_${foodId}_${DateTime.now().millisecondsSinceEpoch}.webp';
    final destPath = p.join(dir.path, fileName);

    await _deleteExisting(foodId);
    await File(destPath).writeAsBytes(bytes, flush: true);

    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_key(foodId), destPath);
    return destPath;
  }

  /// Smaže fotku jídla (soubor i mapování).
  static Future<void> removePhoto(int foodId) async {
    await _deleteExisting(foodId);
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_key(foodId));
  }

  /// AUD7-002 (audit Codex #7): smaž VŠECHNY lokální katalogové fotky jídel —
  /// soubory na disku i JEJICH SharedPreferences mapování.
  ///
  /// Volá se z wipe/logout cesty při přepnutí/odhlášení účtu
  /// (`AuthRepositoryImpl`). Bez tohoto úklidu by fotky jídel účtu A zůstaly
  /// plaintext v app documents a jejich mapovací klíče (`food_photo_<mealsId>`)
  /// v preferences — a protože `meals.id` je lokální autoincrement, po wipe DB
  /// by se nová jídla účtu B mohla trefit na zbylý klíč a zobrazit fotku účtu A.
  ///
  /// best-effort + idempotentní: dílčí selhání nesmí shodit logout.
  static Future<void> clearAll() async {
    // 1) Smaž všechna mapování v SharedPreferences (prefix food_photo_).
    try {
      final prefs = await SharedPreferences.getInstance();
      final keys = prefs
          .getKeys()
          .where((k) => k.startsWith(_keyPrefix))
          .toList(growable: false);
      for (final k in keys) {
        await prefs.remove(k);
      }
    } catch (_) {
      // best-effort — mapování možná neexistuje.
    }
    // 2) Smaž celou složku s fotkami (soubory na disku).
    try {
      final docs = await getApplicationDocumentsDirectory();
      final dir = Directory(p.join(docs.path, _dirName));
      if (dir.existsSync()) {
        dir.deleteSync(recursive: true);
      }
    } catch (_) {
      // best-effort — složka možná neexistuje.
    }
  }

  static Future<void> _deleteExisting(int foodId) async {
    final prefs = await SharedPreferences.getInstance();
    final old = prefs.getString(_key(foodId));
    if (old != null && old.isNotEmpty) {
      try {
        final f = File(old);
        if (f.existsSync()) f.deleteSync();
      } catch (_) {
        // Nezáleží — soubor možná už neexistuje.
      }
    }
  }
}
