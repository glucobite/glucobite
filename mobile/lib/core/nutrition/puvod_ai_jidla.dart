// ════════════════════════════════════════════════════════════════════════
// U5-2 (12. 10. 2026) — položky katalogu navržené AI (`meals.source == 'ai'`)
//
// Rozhodnutí majitele 11. 10. 2026:
//  1. Označené je JEN jídlo samotné (katalog, detail, náhled importu) —
//     ⛔ ne výběr jídla pro kalkulačku / rychlé přidání / nabídka dávky
//     („to by mohlo evokovat, že výpočet dávky je pomocí AI").
//  2. Štítek zmizí, jakmile člověk makroživiny vědomě POTVRDÍ („Potvrdit
//     hodnoty" v detailu) nebo UPRAVÍ a uloží ⇒ `source` `ai` → `manual`
//     lokálně hned + `PUT /meals/{id}` se `source: 'manual'` přes frontu.
// ⛔ Hodnoty, porce ani výpočet dávky se tu NEMĚNÍ — jen původ položky.
// ════════════════════════════════════════════════════════════════════════
import 'package:drift/drift.dart' show Value;

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart';

/// `meals.source` položky navržené AI asistentem (vzniká jen importem
/// `POST /meals/import?source=ai`).
const String kZdrojJidlaAi = 'ai';

/// `meals.source` po potvrzení / úpravě člověkem.
const String kZdrojJidlaRucne = 'manual';

/// Je položka katalogu navržená AI a člověk ji ještě nepotvrdil?
bool jeZdrojAi(String? zdroj) => zdroj == kZdrojJidlaAi;

/// Mění [zmeny] oproti [puvodni] makroživiny nebo porci (= to, co AI
/// navrhla)? Název, kategorie ani oblíbené se nepočítají.
bool meniVyzivuJidla(MealsTableData puvodni, MealsTableCompanion zmeny) {
  bool cislo(Value<double?> v, double? stare) {
    if (!v.present) return false;
    final nove = v.value;
    if (nove == null || stare == null) return nove != stare;
    return (nove - stare).abs() > 1e-9;
  }

  return cislo(zmeny.carbsGrams, puvodni.carbsGrams) ||
      (zmeny.defaultPortionValue.present &&
          (zmeny.defaultPortionValue.value - puvodni.defaultPortionValue)
                  .abs() >
              1e-9) ||
      (zmeny.defaultPortionUnit.present &&
          zmeny.defaultPortionUnit.value.trim() !=
              puvodni.defaultPortionUnit.trim()) ||
      cislo(zmeny.kcal, puvodni.kcal) ||
      cislo(zmeny.proteinG, puvodni.proteinG) ||
      cislo(zmeny.fatG, puvodni.fatG) ||
      cislo(zmeny.fiberG, puvodni.fiberG) ||
      cislo(zmeny.portionGrams, puvodni.portionGrams);
}

/// Uloží úpravu položky katalogu lokálně A do trvalé fronty (MU01 / Q11).
/// ⭐ U5-2: AI položka, které člověk upravil makroživiny / porci ⇒ lokálně
/// `source = 'manual'` (štítek zmizí hned) a PUT ponese `source: 'manual'`.
Future<void> ulozitUpravuJidlaKatalogu({
  required AppDatabase db,
  required int mealId,
  required MealsTableCompanion zmeny,
}) async {
  final puvodni = await db.mealDao.getById(mealId);
  final potvrdit = puvodni != null &&
      jeZdrojAi(puvodni.source) &&
      meniVyzivuJidla(puvodni, zmeny);
  await db.mealDao.updateMealById(
    mealId,
    potvrdit ? zmeny.copyWith(source: const Value(kZdrojJidlaRucne)) : zmeny,
  );
  await SyncService.zaraditUpravuJidlaKatalogu(
    db,
    mealId,
    potvrzeniAi: potvrdit,
  );
}

/// „Potvrdit hodnoty" v detailu jídla: člověk zkontroloval makroživiny AI
/// položky podle obalu ⇒ `source = 'manual'` lokálně + do fronty (offline
/// odejde později). Hodnoty se ⛔ nemění. Vrací `false`, když položka
/// neexistuje nebo není z AI (nic se nezapsalo).
Future<bool> potvrditHodnotyAi({
  required AppDatabase db,
  required int mealId,
}) async {
  final jidlo = await db.mealDao.getById(mealId);
  if (jidlo == null || !jeZdrojAi(jidlo.source)) return false;
  await db.mealDao.updateMealById(
    mealId,
    MealsTableCompanion(
      source: const Value(kZdrojJidlaRucne),
      updatedAtLocal: Value(DateTime.now()),
    ),
  );
  await SyncService.zaraditUpravuJidlaKatalogu(db, mealId, potvrzeniAi: true);
  return true;
}
