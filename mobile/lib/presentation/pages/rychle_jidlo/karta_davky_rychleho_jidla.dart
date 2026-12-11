// ════════════════════════════════════════════════════════════════════════
// 🍽️ U8 (16. 10. 2026): nabídka dávky po zapsání jídla „jedním tlačítkem"
// (U8-0 ručně, U8-1 z odhadu AI).
//
// ⛔⛔ Tady se NIC NEPOČÍTÁ. Rozhodnutí „nabídnout dávku?" je SDÍLENÉ
// `decideBolusOffer` (stejné jako Quick Add a sken / databáze potravin);
// kartu dávky otevře dnešní `MealInsightCard` s JEDNÍM číslem sacharidů
// (`carbsGrams`) a `mealId: 0` — přesně jako cesta z databáze potravin.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

import 'package:mobile/core/services/zapis_rychleho_jidla.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_offer_after_meal.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

/// Vstupy karty dávky po zapsání jídla.
@immutable
class VstupKartyRychlehoJidla {
  const VstupKartyRychlehoJidla({
    required this.nazev,
    required this.porce,
    required this.jednotka,
    required this.sacharidyG,
    required this.cas,
    required this.mealEventLocalUuid,
    this.lokalniMealId,
    this.sacharidyOdhadAi = false,
  });

  final String nazev;
  final double porce;
  final String jednotka;

  /// ⭐ PŘESNĚ číslo, které člověk zadal / potvrdil (⛔ žádný přepočet).
  final double sacharidyG;
  final DateTime cas;
  final String mealEventLocalUuid;
  final int? lokalniMealId;

  /// R3: řádek „Sacharidy: odhad AI, potvrzeno vámi".
  final bool sacharidyOdhadAi;
}

/// Otevření karty dávky (testy podvrhnou).
typedef OtevritKartuDavky = Future<void> Function(
  BuildContext context,
  VstupKartyRychlehoJidla vstup,
);

/// Výchozí: dnešní karta dávky. Jídlo je UŽ zapsané ⇒ potvrzení i zrušení
/// se týká jen dávky (stejně jako `offerBolusAfterFoodDbRecord`).
Future<void> otevritKartuDavkyVychozi(
  BuildContext context,
  VstupKartyRychlehoJidla v,
) =>
    MealInsightCard.show(
      context,
      mealId: 0, // bez serverového id ⇒ server počítá z `carbsGrams`
      localMealId: v.lokalniMealId,
      mealName: v.nazev,
      portions: v.porce,
      portionUnit: v.jednotka,
      carbsGrams: v.sacharidyG,
      mealTime: v.cas,
      mealEventLocalUuid: v.mealEventLocalUuid,
      sacharidyOdhadAi: v.sacharidyOdhadAi,
      onConfirm: (_) {},
      onCancel: () {},
    );

/// ⭐ Po zapsání jídla: nabídnout dávku (sdílené `decideBolusOffer`), jinak
/// říct proč (offline / zpětně > 60 min). Vrací verdikt (pro testy).
Future<BolusOfferVerdict> nabidnoutDavkuPoRychlemJidle(
  BuildContext context, {
  required VstupKartyRychlehoJidla vstup,
  required bool online,
  required DateTime ted,
  OtevritKartuDavky? otevrit,
}) async {
  final verdikt = decideBolusOffer(
    isOnline: online,
    eventTime: vstup.cas,
    now: ted,
    carbsGrams: vstup.sacharidyG,
    hasServerId: false,
  );
  if (verdikt != BolusOfferVerdict.offer) {
    showBolusNotOffered(context, verdikt);
    return verdikt;
  }
  await (otevrit ?? otevritKartuDavkyVychozi)(context, vstup);
  return verdikt;
}

/// Věta o katalogu po zápisu (DK11); `null` = není co říct.
String? textUlozeniKatalogu(AppLocalizations l10n, VysledekZapisuJidla v) =>
    switch (v.katalog) {
      StavUlozeniKatalogu.neukladano => null,
      StavUlozeniKatalogu.ulozeno => l10n.u8CatalogSaved,
      StavUlozeniKatalogu.uzExistuje => l10n.u8CatalogExists,
      StavUlozeniKatalogu.odmitnuto =>
        l10n.u8CatalogRejected(v.duvodKatalogu ?? ''),
      StavUlozeniKatalogu.nepodarilo => l10n.u8CatalogFailed,
    };

/// „HH:MM" (místní čas).
String hhmmRychle(DateTime t) {
  final l = t.toLocal();
  return '${l.hour.toString().padLeft(2, '0')}:'
      '${l.minute.toString().padLeft(2, '0')}';
}

/// Výběr času jídla (dnešní den, jen hodina a minuta — jako Quick Add).
Future<DateTime?> vybratCasJidla(BuildContext context, DateTime cas) async {
  final picked = await showTimePicker(
    context: context,
    initialTime: TimeOfDay.fromDateTime(cas),
  );
  if (picked == null) return null;
  return DateTime(cas.year, cas.month, cas.day, picked.hour, picked.minute);
}
