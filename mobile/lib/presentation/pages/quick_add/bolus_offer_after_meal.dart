// ⭐ Jediné místo, které rozhoduje, jestli se po zapsání jídla NABÍDNE dávka
// — a když ne, tak PROČ (a řekne to nahlas).
//
// 🔴 HLÁŠENÍ MAJITELE (23. 9. 2026): „když se skenuje jídlo pomocí čárového
// kódu → nenabízí to na něj dávku inzulinu … když se hledá v databázi jídel
// → stejné chování."
//
// PROČ TO NEFUNGOVALO (stav před opravou):
//   `NutritionCard._recordMeal` zapsal jídlo, zavřel sám sebe
//   (`Navigator.pop(context, true)`) a HNED NATO na SVÉM (už zavíraném)
//   contextu otevřel `MealInsightCard`. Jenže `true` se mezitím vrátilo
//   volajícímu (`BarcodeScannerPage` / `FoodSearchPage`), který udělal
//   `Navigator.pop(context, food)` — a `NavigatorState.pop` zavře VRCHNÍ
//   route, tj. právě otevřenou kartu s dávkou. Karta zmizela dřív, než se
//   stihla vykreslit; obrazovka skeneru zůstala stát se zastavenou kamerou.
//
// OPRAVA: `NutritionCard` už kartu s dávkou NEOTVÍRÁ. Vrátí
// `NutritionCardResult`, obrazovka DB ho pošle nahoru a teprve obrazovka,
// která ŽIJE (QuickAdd / Katalog), nabídne dávku — přesně tak, jak to dělá
// ruční cesta (`quick_add_page.dart → _handleSave`). Obě cesty jdou přes
// `decideBolusOffer` níže, takže se nemůžou znovu rozejít.
//
// ⛔⛔ TVRDÝ MANTINEL: tady se NIC NEPOČÍTÁ. Dávku počítá server
// (`bolus_calculator_service.py`) a zobrazuje `MealInsightCard`. Tenhle
// soubor jen rozhoduje, JESTLI se kalkulačka vůbec zavolá, a co říct, když ne.
//
// ⭐ Třístavovost (pravidlo majitele): ✅ návrh dávky / ❔ nevíme a proč /
// ⛔ vědomě nenabízíme a proč. ⛔ Prázdno není odpověď — proto má každý
// ne-`offer` verdikt svou větu a `showBolusNotOffered` ji VŽDY ukáže.
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/carbs_scaler.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';

/// Co se s dávkou po zapsání jídla stane.
enum BolusOfferVerdict {
  /// ✅ Otevře se `MealInsightCard` (server rozhodne, jestli má z čeho počítat).
  offer,

  /// ⛔ Bez sítě server nezavoláme — jídlo se uloží offline.
  offline,

  /// ⛔ Jídlo zadané zpětně (> 1 h) — okno pro bolus už pominulo (BUG-025).
  tooOld,

  /// ❔ Jídlo nemá sacharidy ani serverové ID (tj. ani historii) — server by
  /// neměl z čeho počítat, tak ho ani nevoláme a řekneme to rovnou.
  noCarbs,
}

/// Hranice „jídlo zadané zpětně" — shodná s BUG-025 v ruční cestě.
const int bolusOfferMaxAgeMinutes = 60;

/// ⭐ Čisté rozhodnutí bez UI — testovatelné bez widgetů.
///
/// Pořadí podmínek je PŘESNĚ to, které měla ruční cesta před opravou
/// (offline → zpětně → má z čeho počítat?). ⛔ Neměnit pořadí: offline se
/// hlásí i u starého jídla, protože uživatel má vědět hlavně to, že se
/// jídlo uložilo jen lokálně.
BolusOfferVerdict decideBolusOffer({
  required bool isOnline,
  required DateTime eventTime,
  required DateTime now,
  required double? carbsGrams,
  required bool hasServerId,
}) {
  if (!isOnline) return BolusOfferVerdict.offline;
  if (now.difference(eventTime).inMinutes > bolusOfferMaxAgeMinutes) {
    return BolusOfferVerdict.tooOld;
  }
  // BUG-007: karta má smysl, když je serverové ID (historie/MIDI) NEBO
  // sacharidy (ICR větev). Bez obojího by server vrátil „nedostatek dat".
  if (hasServerId || (carbsGrams != null && carbsGrams > 0)) {
    return BolusOfferVerdict.offer;
  }
  return BolusOfferVerdict.noCarbs;
}

/// Věta pro uživatele, když se dávka NENABÍZÍ. `null` jen pro [offer].
///
/// Texty pro `offline` a `tooOld` jsou DOSLOVA ty, které ruční cesta
/// ukazovala už před opravou — jen se přestěhovaly sem, aby je viděla i
/// cesta ze skeneru / databáze.
String? bolusNotOfferedMessage(
  AppLocalizations l10n,
  BolusOfferVerdict verdict,
) =>
    switch (verdict) {
      BolusOfferVerdict.offer => null,
      BolusOfferVerdict.offline => l10n.bolusOfferNotOfferedOffline,
      BolusOfferVerdict.tooOld => l10n.bolusOfferNotOfferedTooOld,
      BolusOfferVerdict.noCarbs => l10n.bolusOfferNotOfferedNoCarbs,
    };

/// Ukáže větu z [bolusNotOfferedMessage]. Pro [offer] neudělá nic.
void showBolusNotOffered(BuildContext context, BolusOfferVerdict verdict) {
  final text = bolusNotOfferedMessage(AppLocalizations.of(context)!, verdict);
  if (text == null) return;
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(
      content: Text(text),
      // Offline = oranžově a déle, stejně jako v ruční cestě před opravou.
      backgroundColor:
          verdict == BolusOfferVerdict.offline ? SemanticColors.snackOffline : null,
      duration: const Duration(seconds: 4),
    ),
  );
}

/// ⭐ Cesta ze SKENERU / HLEDÁNÍ V DB: jídlo už je zapsané (`NutritionCard`
/// vložilo řádek do katalogu + `meal_event`), teď se nabídne dávka — na
/// contextu obrazovky, která ŽIJE (QuickAdd / Katalog).
///
/// Sacharidy v [NutritionCardResult.carbsGrams] jsou UŽ přepočtené na
/// zadanou porci (`PublicFood.macrosForPortion` — ze 100 g na `portionG`).
/// Tady se volá `scaleCarbsGramsForBolus` s poměrem `portionG / portionG`
/// = ×1 — ⚠️ ZÁMĚRNĚ: ⛔ nepřepočítává se podruhé, jen se pustí TÁŽ
/// validace (konečné číslo, 0 < g ≤ 500), kterou má ruční cesta. Kdyby se
/// místo toho poslalo `portionG / 100`, dávka by vyšla DVAKRÁT přepočtená.
/// Test: `test/sken_a_db_nabidka_davky_2026_09_23_test.dart`.
Future<void> offerBolusAfterFoodDbRecord(
  BuildContext context,
  NutritionCardResult result,
) async {
  double? carbs;
  try {
    carbs = scaleCarbsGramsForBolus(
      result.carbsGrams,
      result.portionG,
      result.portionG,
    );
  } on CarbsValidationException catch (e) {
    // ⛔ Nemlčet: neplatné sacharidy = žádný návrh, ale s důvodem.
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text('Jídlo uloženo. Doporučení dávky '
            'nenabízím: ${e.message}'),
        backgroundColor: SemanticColors.snackChyba,
        duration: const Duration(seconds: 4),
      ),
    );
    return;
  }

  final verdict = decideBolusOffer(
    isOnline: getIt<ConnectivityService>().isOnline,
    eventTime: result.eventTime,
    now: DateTime.now(),
    carbsGrams: carbs,
    // Řádek katalogu právě vznikl lokálně — serverové ID ještě nemá (stejně
    // jako ruční cesta posílá `meal.serverId ?? 0`).
    hasServerId: false,
  );
  if (verdict != BolusOfferVerdict.offer) {
    showBolusNotOffered(context, verdict);
    return;
  }

  await MealInsightCard.show(
    context,
    mealId: 0, // 0 = bez serverového ID, server počítá jen z `carbsGrams`
    // ⭐ U2-3: `localMealId` ZÁMĚRNĚ chybí — každý zápis z karty potraviny
    // zakládá novou položku katalogu, historie by nebyla jednoznačná.
    // ⛔ Dřív karta ukázala všechna jídla s `meal_id == 0` a každý stejný
    // název. ⭐ F1-3 (majitel 7. 10. „b"): karta ukáže dřívější záznamy se
    // STEJNÝM názvem se štítkem „podle názvu" (právě zapsané jídlo
    // `mealEventLocalUuid` vynechá); bez shody řekne proč (DK11).
    mealName: result.mealName,
    portions: result.portionG,
    portionUnit: 'g', // NutritionCard váží vždy v gramech
    carbsGrams: carbs,
    mealTime: result.eventTime,
    mealEventLocalUuid: result.mealEventLocalUuid,
    // ⭐ NUT01 / D005 (V2b-Z2, V2b-M2 Předat 1): příznak „sacharidy včetně
    // vlákniny" nese přímo výsledek karty potraviny — nezávisle na
    // `UsdaVlakninaRegistr` (funguje i bez `local_uuid`). Číslo se nemění.
    sacharidyVcetneVlakniny: result.carbsIncludeFiber,
    // Jídlo je už zapsané (viz `NutritionCard._recordMeal`) — potvrzení
    // i zrušení se týká jen DÁVKY, ⛔ ne záznamu jídla.
    onConfirm: (_) {},
    onCancel: () {},
  );
}
