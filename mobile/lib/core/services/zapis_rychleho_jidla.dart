// ════════════════════════════════════════════════════════════════════════
// 🍽️ U8-0 / U8-1 (16. 10. 2026): zápis jídla „jedním tlačítkem".
//
// Jídlo se zapíše OFFLINE-FIRST stejně jako z karty potraviny
// (`NutritionCard._recordMeal`): `meal_events` + položka `sync_queue`
// v JEDNÉ transakci + okamžitý sync na pozadí.
//
// KAM PATŘÍ ZÁZNAM (⭐ bez migrace — existující mechanismy):
//  * ⛔ do katalogu NE ⇒ `meal_id = 0` = „jídlo bez katalogu" (stejná
//    hodnota, jakou má pull pro záznam bez katalogu,
//    `SyncService.lokalniMealIdZeServeru`). Push pak pošle
//    `meal_name_override` (server `MealEventCreate`, `meal_id` null) —
//    tak to sync dělá pro každé jídlo bez serverového id odjakživa.
//  * U8-0 ✅ do katalogu ⇒ lokální položka katalogu (`source = 'manual'`,
//    POST /meals přes `_pushLocalMeals`, offline-first) a záznam na ni.
//  * U8-1 ✅ do katalogu (R2) ⇒ `POST /meals/import?source=ai` (přísná
//    validace serveru, `meals.source = 'ai'` — POST /meals `ai` schválně
//    nepovoluje) a záznam se ZÁPORNÝM serverovým id (FOOD05: „jídlo, které
//    lokální katalog ještě nemá"; sync ho po stažení katalogu převede na
//    lokální PK). ⇒ Žádná lokální kopie navíc, žádný souběh s pullem.
//    Nejde-li to (offline, odmítnuto, už v katalogu je) ⇒ záznam bez
//    katalogu + DŮVOD (DK11, ⛔ nic nezmizí potichu).
//
// ⛔ Dávka se tu NEPOČÍTÁ a nic se do kalkulačky neposílá.
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/foundation.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/nutrition/puvod_ai_jidla.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/meal_catalog_api_client.dart';

/// Co se stalo s volbou „Uložit do katalogu na příště".
enum StavUlozeniKatalogu {
  /// Uživatel ukládat nechtěl.
  neukladano,

  /// Položka katalogu založena (lokálně, nebo na serveru přes import AI).
  ulozeno,

  /// Jídlo se stejným názvem v katalogu už je ⇒ znovu se neukládá, záznam
  /// jídla je samostatný.
  uzExistuje,

  /// Server položku odmítl (důvod v [VysledekZapisuJidla.duvodKatalogu]).
  odmitnuto,

  /// Bez spojení / chyba serveru ⇒ do katalogu se neuložilo.
  nepodarilo,
}

/// Výsledek zápisu.
@immutable
class VysledekZapisuJidla {
  const VysledekZapisuJidla({
    required this.mealEventLocalUuid,
    required this.katalog,
    this.lokalniMealId,
    this.duvodKatalogu,
  });

  /// `local_uuid` záznamu jídla (vazba pizza připomínky, karta dávky).
  final String mealEventLocalUuid;

  /// Lokální PK položky katalogu (jen U8-0 s uložením) — historie výskytů.
  final int? lokalniMealId;
  final StavUlozeniKatalogu katalog;

  /// Text důvodu od serveru (jen [StavUlozeniKatalogu.odmitnuto]).
  final String? duvodKatalogu;
}

/// Jídlo k zápisu (už zkontrolované volajícím).
@immutable
class RychleJidlo {
  const RychleJidlo({
    required this.nazev,
    required this.sacharidyG,
    required this.cas,
    this.porce = 1,
    this.jednotka = 'porce',
    this.poznamka,
    this.kcal,
    this.bilkoviny,
    this.tuky,
    this.vlaknina,
    this.gramyPorce,
  });

  final String nazev;

  /// Sacharidy ZA CELOU snědenou porci (= číslo pro kalkulačku).
  final double sacharidyG;
  final DateTime cas;
  final double porce;
  final String jednotka;
  final String? poznamka;
  final double? kcal;
  final double? bilkoviny;
  final double? tuky;
  final double? vlaknina;
  final double? gramyPorce;
}

/// Import jedné položky AI do katalogu na serveru (testy podvrhnou).
typedef ImportovatPolozkuAi = Future<VysledekImportu> Function(
  Map<String, Object?> dokument,
);

/// ⭐ U8: zapíše jídlo (a podle volby položku katalogu).
class ZapisRychlehoJidla {
  ZapisRychlehoJidla({
    required AppDatabase db,
    required int userId,
    MealCatalogApiClient? api,
    ImportovatPolozkuAi? importovatAi,
    Future<void> Function()? spustitSync,
  })  : _db = db,
        _userId = userId,
        _importovatAi = importovatAi ??
            (api == null
                ? null
                : (doc) => api.importovat(
                      doc,
                      dryRun: false,
                      zdroj: kZdrojImportuAi,
                    )),
        _spustitSync = spustitSync;

  final AppDatabase _db;
  final int _userId;
  final ImportovatPolozkuAi? _importovatAi;
  final Future<void> Function()? _spustitSync;

  /// U8-0: jídlo zadané ručně. [doKatalogu] ⇒ lokální položka katalogu
  /// (`source = 'manual'`, offline-first) a záznam na ni.
  Future<VysledekZapisuJidla> zapsatRucne(
    RychleJidlo jidlo, {
    required bool doKatalogu,
  }) async {
    int? lokalni;
    if (doKatalogu) {
      final ted = DateTime.now();
      lokalni = await _db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: jidlo.nazev,
          defaultPortionUnit: Value(jidlo.jednotka),
          defaultPortionValue: Value(jidlo.porce),
          carbsGrams: Value(jidlo.sacharidyG),
          kcal: Value(jidlo.kcal),
          proteinG: Value(jidlo.bilkoviny),
          fatG: Value(jidlo.tuky),
          fiberG: Value(jidlo.vlaknina),
          portionGrams: Value(jidlo.gramyPorce),
          source: const Value(kZdrojJidlaRucne),
          createdAtLocal: ted,
          updatedAtLocal: ted,
        ),
      );
    }
    final uuid = await _zapsatZaznam(jidlo, mealId: lokalni ?? 0);
    return VysledekZapisuJidla(
      mealEventLocalUuid: uuid,
      lokalniMealId: lokalni,
      katalog: doKatalogu
          ? StavUlozeniKatalogu.ulozeno
          : StavUlozeniKatalogu.neukladano,
    );
  }

  /// U8-1: jídlo z odhadu AI (sacharidy potvrzené člověkem).
  /// [polozkaKatalogu] (R2 ✅) ⇒ import `?source=ai`; `null` ⇒ neukládat.
  Future<VysledekZapisuJidla> zapsatZAi(
    RychleJidlo jidlo, {
    PolozkaKatalogu? polozkaKatalogu,
  }) async {
    var mealId = 0;
    var stav = StavUlozeniKatalogu.neukladano;
    String? duvod;
    final importovat = _importovatAi;
    if (polozkaKatalogu != null) {
      if (importovat == null) {
        stav = StavUlozeniKatalogu.nepodarilo;
      } else {
        final doc = <String, Object?>{
          'format': kFormatKatalogu,
          'version': kVerzeKatalogu,
          'items': <Object?>[polozkaKatalogu.doJson()],
        };
        try {
          final vysledek = await importovat(doc);
          final p = vysledek.polozky.isEmpty ? null : vysledek.polozky.first;
          final sid = p?.mealId;
          if (p != null && p.stav == 'created' && sid != null && sid > 0) {
            // FOOD05: záporné serverové id = „katalog ho lokálně ještě nemá".
            mealId = -sid;
            stav = StavUlozeniKatalogu.ulozeno;
          } else if (p != null && p.stav == 'skipped_duplicate') {
            stav = StavUlozeniKatalogu.uzExistuje;
          } else if (p != null && p.stav == 'rejected') {
            stav = StavUlozeniKatalogu.odmitnuto;
            duvod = p.duvod;
          } else {
            // created bez id (starý server) / filled / nic ⇒ ❔ nevíme jisté
            // id ⇒ záznam bez vazby (katalog se stáhne syncem).
            stav = p?.stav == 'created'
                ? StavUlozeniKatalogu.ulozeno
                : StavUlozeniKatalogu.nepodarilo;
          }
        } on ChybaSouboruKatalogu catch (e) {
          debugPrint('[U8] import AI do katalogu: ${e.kod}');
          stav = StavUlozeniKatalogu.nepodarilo;
        } catch (e) {
          debugPrint('[U8] import AI do katalogu selhal: ${e.runtimeType}');
          stav = StavUlozeniKatalogu.nepodarilo;
        }
      }
    }
    final uuid = await _zapsatZaznam(jidlo, mealId: mealId);
    return VysledekZapisuJidla(
      mealEventLocalUuid: uuid,
      katalog: stav,
      duvodKatalogu: duvod,
    );
  }

  /// `meal_events` + `sync_queue` v jedné transakci, pak sync na pozadí.
  Future<String> _zapsatZaznam(RychleJidlo j, {required int mealId}) async {
    final uuid = const Uuid().v4();
    final ted = DateTime.now();
    final poznamka = j.poznamka?.trim();
    await _db.transaction(() async {
      await _db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          userId: _userId,
          mealId: mealId,
          mealNameSnapshot: j.nazev,
          portionValue: j.porce,
          portionUnit: j.jednotka,
          eventTime: j.cas,
          note: Value(poznamka == null || poznamka.isEmpty ? null : poznamka),
          localUuid: uuid,
          createdAtLocal: ted,
          updatedAtLocal: ted,
          // T2-C (O4b A): snímek výživy za snědenou porci — u jídla bez
          // katalogu je to JEDINÉ místo, kde server sacharidy uvidí.
          nutritionCarbsG: Value(j.sacharidyG),
          nutritionKcal: Value(j.kcal),
          nutritionProteinG: Value(j.bilkoviny),
          nutritionFatG: Value(j.tuky),
          nutritionFiberG: Value(j.vlaknina),
        ),
      );
      await _db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: uuid,
        operation: 'create',
      );
    });
    final sync = _spustitSync;
    if (sync != null) {
      unawaited(
        sync().catchError((Object e) => debugPrint('[U8] sync: $e')),
      );
    }
    return uuid;
  }
}
