import 'dart:async';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/nutrition/nutrition_values.dart'; // T2-C
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/utils/localized_number.dart'; // FOOD01 / Q2i
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/meal_dao.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart'; // NUT01
import 'package:uuid/uuid.dart';

/// ⭐ NUT01 / D005 (V2b-M2): sacharidy potraviny jsou „včetně vlákniny".
///
/// Kontrakt V2b-B: `carbs_include_fiber: true` ⇔ `source == 'usda'` (USDA
/// udává „Carbohydrate, by difference"). V2b-Z2: rozhoduje příznak ze
/// serveru (`PublicFood.carbsIncludeFiber`); když ho položka nenese (`null`
/// — lokální cache Drift nemá sloupec, starší server), ⭐ záloha je zdroj
/// `usda`. OFF / seed = `false` = „nevíme" (⛔ neznamená „bez vlákniny")
/// — upozornění se neukáže.
bool sacharidyVcetneVlakniny(PublicFood food) =>
    food.carbsIncludeFiber ?? (food.source == 'usda');

/// ⭐ T2-C (T1-11, O4b A): výživa potraviny z veřejné DB přepočtená na
/// porci [gramy] (jediný přepočet „na 100 g → na porci", stejně jako
/// sacharidy). Chybějící hodnota zdroje = `null` (⛔ ne 0).
///
/// ⚠️ USDA: sacharidy jsou VČETNĚ vlákniny ([sacharidyVcetneVlakniny]) —
/// číslo se tu ⛔ neupravuje (upozornění nese karta návrhu dávky jako dřív),
/// vláknina se jen navíc uloží zvlášť.
NutritionValues vyzivaPotravinyNaPorci(PublicFood food, double gramy) {
  final m = food.macrosForPortion(gramy);
  return NutritionValues(
    carbsG: platneCislo(m['carbs']),
    kcal: platneCislo(m['energy']),
    proteinG: platneCislo(m['protein']),
    fatG: platneCislo(m['fat']),
    fiberG: platneCislo(m['fiber']),
  );
}

/// ⭐ T2-C: původ položky katalogu z veřejné DB (`meals.source` na serveru):
/// s čárovým kódem `barcode`, jinak `food_db`.
String zdrojPolozkyZDb(PublicFood food) =>
    (food.barcode?.trim().isNotEmpty ?? false) ? 'barcode' : 'food_db';

/// ⭐ B8 (POTRAVINY-BLS): zdroj `bls` = obecná tabulka BLS 4.0 (Max
/// Rubner-Institut) — průměrné hodnoty surovin a receptur, ⛔ ne etiketa
/// konkrétního výrobku. Karta u něj ukáže upozornění „průměrná hodnota".
bool jePrumernaHodnotaPotraviny(PublicFood food) => food.source == 'bls';

/// Čitelný název zdroje potraviny (karta potraviny i výsledky hledání).
/// Neznámý zdroj = jeho kód beze změny (jako dřív).
String popisZdrojePotraviny(String source, AppLocalizations l10n) =>
    switch (source) {
      'off' => 'Open Food Facts',
      'usda' => 'USDA',
      'bls' => l10n.b8FoodSourceBls,
      'restaurant' => l10n.nutritionSourceRestaurant,
      'manual' => 'GlucoBite DB',
      _ => source,
    };

/// Ikona zdroje potraviny (karta potraviny i výsledky hledání).
String ikonaZdrojePotraviny(String source) => switch (source) {
      'off' => '📦',
      'usda' => '🏛️',
      'bls' => '📗',
      'restaurant' => '🍔',
      'manual' => '🇨🇿',
      _ => '📊',
    };

/// Text štítku důvěryhodnosti. ⭐ B8: u BLS ⛔ „Etiketové" (B) nesedí —
/// B tam znamená recept / hotové jídlo (průměr), A tabulkovou surovinu.
String popisDuveryPotraviny(
  String source,
  String confidence,
  AppLocalizations l10n,
) {
  if (source == 'bls') {
    switch (confidence) {
      case 'A':
        return l10n.b8FoodConfBlsTable;
      case 'B':
        return l10n.b8FoodConfBlsRecipe;
    }
  }
  return switch (confidence) {
    'A' => l10n.nutritionConfVerified,
    'B' => l10n.nutritionConfLabel,
    'C' => l10n.nutritionConfCommunity,
    _ => l10n.nutritionConfEstimate,
  };
}

/// Výsledek `NutritionCard.show` — co se s potravinou z veřejné DB stalo.
///
/// 2026-09-23: dřív karta vracela jen `bool` („přidáno do katalogu") a kartu
/// s dávkou (`MealInsightCard`) otvírala SAMA na svém zavíraném contextu.
/// Volající obrazovka (skener / hledání) ji pak vzápětí `Navigator.pop`-em
/// zavřela — dávka se nikdy neukázala. Teď karta jen ŘEKNE, co zapsala, a
/// dávku nabídne obrazovka, která žije (viz
/// `presentation/pages/quick_add/bolus_offer_after_meal.dart`).
class NutritionCardResult {
  const NutritionCardResult({
    required this.recorded,
    required this.mealName,
    required this.portionG,
    required this.carbsGrams,
    required this.eventTime,
    this.mealEventLocalUuid,
    this.carbsIncludeFiber = false,
  });

  /// `true` = zapsán `meal_event` (tlačítko „Zaznamenat jídlo");
  /// `false` = jen řádek v katalogu („Přidat do katalogu (bez záznamu)").
  final bool recorded;
  final String mealName;

  /// Porce v GRAMECH (karta váží vždy v g).
  final double portionG;

  /// Sacharidy UŽ přepočtené na [portionG] (`PublicFood.macrosForPortion`),
  /// tj. z „na 100 g" na „za tuhle porci" — přepočet se děje JEDNOU, tady.
  /// `null` = zdroj sacharidy nezná.
  final double? carbsGrams;

  /// Čas jídla (kotva pizza připomínky) — u záznamu z karty = okamžik zápisu.
  final DateTime eventTime;

  /// `local_uuid` zapsaného `meal_event` (vazba pizza připomínky); `null`,
  /// když se nic nezaznamenalo.
  final String? mealEventLocalUuid;

  /// ⭐ NUT01 / D005: sacharidy jsou z USDA (včetně vlákniny) ⇒ karta
  /// návrhu dávky ukáže výrazné upozornění. Číslo [carbsGrams] je beze změny.
  final bool carbsIncludeFiber;
}

/// M306d: Nutrition detail bottom sheet for a PublicFood item.
/// Shows macros per portion, allows editing portion, and adding to catalog.
class NutritionCard extends StatefulWidget {
  final PublicFood food;

  /// ⭐ FOOD06 / Q10 A (V2b-M2): hodnota je z lokální cache telefonu (bez
  /// spojení, nebo ji server teď neověřil) ⇒ karta ukáže „uloženo dne …".
  /// `null` = čerstvá odpověď serveru.
  final DateTime? ulozenoDne;

  /// FOOD06: telefon byl online, ale server výrobek teď nenašel ⇒ ukazuje
  /// se hodnota z telefonu ([ulozenoDne]) s tímhle vysvětlením.
  final bool serverNenasel;

  const NutritionCard({
    super.key,
    required this.food,
    this.ulozenoDne,
    this.serverNenasel = false,
  });

  /// Show as a modal bottom sheet. Vrací [NutritionCardResult], nebo `null`,
  /// když uživatel kartu jen zavřel.
  static Future<NutritionCardResult?> show(
    BuildContext context,
    PublicFood food, {
    DateTime? ulozenoDne,
    bool serverNenasel = false,
  }) {
    return showModalBottomSheet<NutritionCardResult>(
      context: context,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (_) => NutritionCard(
        food: food,
        ulozenoDne: ulozenoDne,
        serverNenasel: serverNenasel,
      ),
    );
  }

  /// FOOD06: „d. M. yyyy" (české datum bez závislosti na locale).
  static String datum(DateTime t) {
    final l = t.toLocal();
    return '${l.day}. ${l.month}. ${l.year}';
  }

  /// ⭐ FOOD06 / Q10 A: text u hodnoty z telefonu.
  static String textUlozeno(
    DateTime ulozenoDne,
    AppLocalizations l10n, {
    bool serverNenasel = false,
  }) {
    final d = datum(ulozenoDne);
    return serverNenasel
        ? l10n.nutritionSavedServerNotFound(d)
        : l10n.nutritionSavedNotVerified(d);
  }

  @override
  State<NutritionCard> createState() => _NutritionCardState();
}

class _NutritionCardState extends State<NutritionCard> {
  late TextEditingController _portionCtrl;
  double _portion = 100;
  bool _saving = false;

  /// FOOD01 (audit 2026-09-25): hláška u pole porce (`null` = v pořádku).
  /// Dřív `double.tryParse('12,5')` selhal a karta potichu počítala
  /// s předchozí porcí (tlačítko ukazovalo jiné gramy, než uživatel psal).
  String? _porceChyba;

  @override
  void initState() {
    super.initState();
    _portion = widget.food.servingSizeG ?? 100;
    _portionCtrl = TextEditingController(text: _portion.toStringAsFixed(0));
    _porceChyba = chybaLokalizovanehoCisla(_portionCtrl.text);
  }

  @override
  void dispose() {
    _portionCtrl.dispose();
    super.dispose();
  }

  Map<String, double?> get _macros => widget.food.macrosForPortion(_portion);

  Color _confColor(String c) => switch (c) {
        'A' => SemanticColors.duveraPotravinyA,
        'B' => SemanticColors.duveraPotravinyB,
        'C' => SemanticColors.duveraPotravinyC,
        _ => SemanticColors.duveraPotravinyJina,
      };

  /// M308a: Record meal — add to catalog, write meal_event, RETURN the result.
  ///
  /// 2026-09-23: dávku tahle metoda už NENABÍZÍ. Dřív tu po
  /// `Navigator.pop(context, true)` následovalo `MealInsightCard.show` na
  /// tomtéž (zavíraném) contextu — a volající obrazovka mezitím vrchní route
  /// zavřela. Výsledek: majitel dávku po skenu / hledání nikdy neviděl.
  /// Teď se vrátí [NutritionCardResult] a dávku nabídne živá obrazovka
  /// (`offerBolusAfterFoodDbRecord`) — stejnou cestou jako ruční zadání.
  Future<void> _recordMeal(BuildContext context) async {
    final l10n = AppLocalizations.of(context)!;
    setState(() => _saving = true);
    try {
      final mealDao = GetIt.instance<MealDao>();
      // ⚠️ JEDINÝ přepočet „na 100 g → na porci" v celé cestě. Do katalogu
      // se ukládá už přepočtená hodnota s `defaultPortionValue = _portion`,
      // takže ruční cesta nad tímhle řádkem (`scaleCarbsGramsForBolus`)
      // násobí poměrem porce/porce = ×1 a nic se nepřepočítává dvakrát.
      final carbsG = _macros['carbs'];
      final eventTime = DateTime.now();
      final vcetneVlakniny = sacharidyVcetneVlakniny(widget.food); // NUT01
      // T2-C (T1-11): makra ze zdroje na tutéž porci (dřív se zahodila).
      final vyziva = vyzivaPotravinyNaPorci(widget.food, _portion);

      // 1. Insert into catalog (or find existing)
      final mealId = await mealDao.insertMeal(MealsTableCompanion.insert(
        name: widget.food.displayName,
        defaultPortionUnit: const Value('g'),
        defaultPortionValue: Value(_portion),
        carbsGrams: Value(carbsG),
        kcal: Value(vyziva.kcal),
        proteinG: Value(vyziva.proteinG),
        fatG: Value(vyziva.fatG),
        fiberG: Value(vyziva.fiberG),
        source: Value(zdrojPolozkyZDb(widget.food)),
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      ),);

      // BUG-027: Also create meal_event so it appears in history.
      // H1 FIX (2026-06): dříve se meal_event vložil jen lokálně, ale
      // NEZAŘADIL do sync_queue a NESPUSTIL sync → jídlo se na server
      // odeslalo až po dalším ručním/automatickém syncu (uživatel hlásil
      // „naskočí až po 2. spuštění"). Nyní: insert + enqueue v jedné
      // transakci + okamžitý background sync (stejně jako QuickAdd).
      final db = GetIt.instance<AppDatabase>();
      final mealEventUuid = const Uuid().v4();
      await db.transaction(() async {
        await db.mealEventDao.insertEvent(MealEventsTableCompanion.insert(
          userId: GetIt.instance<AccountScope>().userId, // P-01
          mealId: mealId,
          mealNameSnapshot: widget.food.displayName,
          portionValue: _portion,
          portionUnit: 'g',
          eventTime: eventTime,
          localUuid: mealEventUuid,
          createdAtLocal: DateTime.now(),
          updatedAtLocal: DateTime.now(),
          // T2-C (O4b A): snímek za snědenou porci (= porce katalogu).
          nutritionCarbsG: Value(vyziva.carbsG),
          nutritionKcal: Value(vyziva.kcal),
          nutritionProteinG: Value(vyziva.proteinG),
          nutritionFatG: Value(vyziva.fatG),
          nutritionFiberG: Value(vyziva.fiberG),
        ),);
        await db.syncQueueDao.enqueue(
          entityType: 'meal_event',
          entityLocalUuid: mealEventUuid,
          operation: 'create',
        );
      });
      // ⭐ NUT01 / D005: příznak nese telefon s jídlem sám — karta návrhu
      // dávky ho najde podle `local_uuid` záznamu jídla.
      if (vcetneVlakniny) UsdaVlakninaRegistr.oznacit(mealEventUuid);
      // H1 FIX: trigger background sync right away (fire-and-forget).
      unawaited(GetIt.instance<SyncService>().sync().then(
        (_) {},
        onError: (e) => debugPrint('[NutritionCard] sync error: $e'),
      ),);

      if (!context.mounted) return;
      // 2. Close NutritionCard a předej, CO se zapsalo. Dávku nabídne
      //    volající živá obrazovka (`offerBolusAfterFoodDbRecord`).
      Navigator.pop(
        context,
        NutritionCardResult(
          recorded: true,
          mealName: widget.food.displayName,
          portionG: _portion,
          carbsGrams: carbsG,
          eventTime: eventTime,
          mealEventLocalUuid: mealEventUuid,
          carbsIncludeFiber: vcetneVlakniny,
        ),
      );
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(l10n.nutritionError('$e'))),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _addToCatalog() async {
    final l10n = AppLocalizations.of(context)!;
    setState(() => _saving = true);
    try {
      final mealDao = GetIt.instance<MealDao>();
      final carbsG = _macros['carbs'];
      final vyziva = vyzivaPotravinyNaPorci(widget.food, _portion); // T2-C
      await mealDao.insertMeal(MealsTableCompanion.insert(
        name: widget.food.displayName,
        defaultPortionUnit: const Value('g'),
        defaultPortionValue: Value(_portion),
        carbsGrams: Value(carbsG),
        kcal: Value(vyziva.kcal),
        proteinG: Value(vyziva.proteinG),
        fatG: Value(vyziva.fatG),
        fiberG: Value(vyziva.fiberG),
        source: Value(zdrojPolozkyZDb(widget.food)),
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
      ),);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              l10n.nutritionAddedToCatalog(widget.food.displayName),
            ),
          ),
        );
        Navigator.pop(
          context,
          NutritionCardResult(
            recorded: false, // jen katalog \u2014 \u017E\u00E1dn\u00FD z\u00E1znam, \u017E\u00E1dn\u00E1 d\u00E1vka
            mealName: widget.food.displayName,
            portionG: _portion,
            carbsGrams: carbsG,
            eventTime: DateTime.now(),
            carbsIncludeFiber: sacharidyVcetneVlakniny(widget.food),
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(l10n.nutritionError('$e'))),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final f = widget.food;
    final carbs = _macros['carbs'];
    final conf = f.confidence;

    return Padding(
      padding: EdgeInsets.only(
        left: 20, right: 20, top: 16,
        bottom: MediaQuery.of(context).viewInsets.bottom + 16,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // Header
            Row(children: [
              Text(ikonaZdrojePotraviny(f.source), style: const TextStyle(fontSize: 24)),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(f.displayName,
                        style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),),
                    if (f.brand != null)
                      Text(f.brand!, style: TextStyle(fontSize: 12, color: context.gb.text3)),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: _confColor(conf).withValues(alpha: 0.15),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: _confColor(conf).withValues(alpha: 0.4)),
                ),
                child: Text(popisDuveryPotraviny(f.source, conf, l10n),
                    style: TextStyle(fontSize: 10, fontWeight: FontWeight.w600,
                        color: _confColor(conf),),),
              ),
            ],),

            const SizedBox(height: 4),
            // Source + barcode
            Text(
              '${popisZdrojePotraviny(f.source, l10n)}${f.barcode != null ? ' | EAN: ${f.barcode}' : ''}',
              style: TextStyle(fontSize: 11, color: context.gb.text3),
            ),

            // ⭐ FOOD06 / Q10 A: hodnota z telefonu ⇒ datum uložení.
            if (widget.ulozenoDne != null) ...[
              const SizedBox(height: 8),
              Container(
                key: const Key('nutrition_card_ulozeno_dne'),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: SemanticColors.potravinaUlozenoDne.withValues(alpha: 0.15),
                  border: Border.all(color: SemanticColors.potravinaUlozenoDne.shade400),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  '\uD83D\uDCF4 ${NutritionCard.textUlozeno(widget.ulozenoDne!, l10n, serverNenasel: widget.serverNenasel)}',
                  style: TextStyle(
                    fontSize: 12,
                    color: Theme.of(context).colorScheme.onSurface,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
            // ⭐ NUT01 / D005: USDA ⇒ výrazné upozornění; číslo beze změny,
            // bez potvrzování.
            if (sacharidyVcetneVlakniny(f)) ...[
              const SizedBox(height: 8),
              // V2b-Z2: hotový text ze serveru (`carbs_note`), jinak výchozí.
              UsdaVlakninaBox(
                key: const Key('nutrition_card_usda_vlaknina'),
                text: f.carbsNote,
              ),
            ],
            // ⭐ B8 (POTRAVINY-BLS): obecná tabulka ⇒ průměrná hodnota, ⛔ ne
            // etiketa výrobku. Jen upozornění, číslo beze změny.
            if (jePrumernaHodnotaPotraviny(f)) ...[
              const SizedBox(height: 8),
              Container(
                key: const Key('nutrition_card_bls_prumer'),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: SemanticColors.potravinaPrumerBls.withValues(alpha: 0.12),
                  border: Border.all(color: SemanticColors.potravinaPrumerBls.shade700),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  'ℹ️ ${l10n.b8FoodBlsAverageNote}',
                  style: TextStyle(
                    fontSize: 12,
                    color: Theme.of(context).colorScheme.onSurface,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],

            const Divider(height: 20),

            // Portion input
            Row(children: [
              Text(
                l10n.nutritionPortionLabel,
                style: const TextStyle(fontWeight: FontWeight.w500),
              ),
              const SizedBox(width: 12),
              SizedBox(
                width: 80,
                child: TextField(
                  key: const Key('nutrition_card_portion'),
                  controller: _portionCtrl,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  textAlign: TextAlign.center,
                  decoration: InputDecoration(
                    isDense: true,
                    contentPadding:
                        const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
                    border: const OutlineInputBorder(),
                    suffixText: 'g',
                    // FOOD01: nesmysl ⇒ červené pole + zašedlá tlačítka.
                    errorText:
                        _porceChyba == null ? null : l10n.nutritionPortionInvalid,
                  ),
                  onChanged: (v) {
                    // FOOD01 / Q2i: čárka i tečka; neplatné ⇒ hláška,
                    // ⛔ ne tiché ponechání předchozí porce.
                    final p = parseLocalizedPositive(v);
                    setState(() {
                      _porceChyba = chybaLokalizovanehoCisla(v);
                      if (p != null) _portion = p;
                    });
                  },
                ),
              ),
              if (f.servingDescription != null) ...[
                const SizedBox(width: 8),
                Expanded(
                  child: Text(f.servingDescription!,
                      style: TextStyle(fontSize: 11, color: context.gb.text3),),
                ),
              ],
            ],),

            // FOOD01: plná hláška pod řádkem (pole je úzké).
            if (_porceChyba != null) ...[
              const SizedBox(height: 6),
              Text(
                _porceChyba!,
                key: const Key('nutrition_card_portion_error'),
                style: TextStyle(fontSize: 12, color: SemanticColors.potravinaChybaPorce.shade700),
              ),
            ],

            const SizedBox(height: 16),

            // Macros grid
            Row(children: [
              _MacroChip('\uD83C\uDF5E', l10n.nutritionCarbs,
                  carbs != null ? '${mmolUi(context, carbs)} g' : '?',
                  SemanticColors.makroSacharidy, f.carbsPer100g != null ? '${desetinnaCarkaVTextuUi(context, '${f.carbsPer100g}')}g/100g' : null,),
              const SizedBox(width: 8),
              _MacroChip('\uD83E\uDD69', l10n.nutritionProtein,
                  _macros['protein'] != null ? '${mmolUi(context, _macros['protein']!)} g' : '?',
                  SemanticColors.makroBilkoviny, null,),
            ],),
            const SizedBox(height: 8),
            Row(children: [
              _MacroChip('\uD83E\uDDC8', l10n.nutritionFat,
                  _macros['fat'] != null ? '${mmolUi(context, _macros['fat']!)} g' : '?',
                  SemanticColors.makroTuky, null,),
              const SizedBox(width: 8),
              _MacroChip('\u26A1', l10n.nutritionEnergy,
                  _macros['energy'] != null ? '${_macros['energy']!.toStringAsFixed(0)} kcal' : '?',
                  SemanticColors.makroEnergie, null,),
            ],),
            // T2-C (T1-11): vláknina — jen když ji zdroj zná (⛔ ne „0").
            if (_macros['fiber'] != null) ...[
              const SizedBox(height: 8),
              Row(children: [
                _MacroChip(
                  '\uD83C\uDF3E',
                  l10n.t2cFiberLabel,
                  '${mmolUi(context, _macros['fiber']!)} g',
                  SemanticColors.makroVlaknina,
                  null,
                ),
              ],),
            ],

            const Divider(height: 24),

            // Actions
            // M308a: "Zaznamenat jídlo" — add to catalog + trigger ICR calculation
            FilledButton.icon(
              key: const Key('nutrition_card_record'),
              onPressed: _saving || _porceChyba != null
                  ? null
                  : () => _recordMeal(context),
              icon: const Icon(Icons.check_circle_outline),
              label: Text(carbs != null
                  ? l10n.nutritionRecordMealWithCarbs(mmolUi(context, carbs))
                  : l10n.nutritionRecordMeal,),
              style: FilledButton.styleFrom(
                backgroundColor: SemanticColors.potravinaZaznamenat.shade700,
              ),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              key: const Key('nutrition_card_catalog'),
              onPressed: _saving || _porceChyba != null ? null : _addToCatalog,
              icon: _saving
                  ? const SizedBox(width: 16, height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),)
                  : const Icon(Icons.star_outline),
              label: Text(
                _saving ? l10n.nutritionSaving : l10n.nutritionAddToCatalogOnly,
              ),
            ),
            const SizedBox(height: 6),

            // Disclaimer
            Text(
              l10n.nutritionDisclaimer,
              style: TextStyle(fontSize: 10, color: context.gb.text3),
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }
}

class _MacroChip extends StatelessWidget {
  final String icon;
  final String label;
  final String value;
  final Color color;
  final String? subtitle;

  const _MacroChip(this.icon, this.label, this.value, this.color, this.subtitle);

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: color.withValues(alpha: 0.08),
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: color.withValues(alpha: 0.2)),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('$icon $label', style: TextStyle(fontSize: 11, color: context.gb.text3)),
          const SizedBox(height: 2),
          Text(value, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
          if (subtitle != null)
            Text(subtitle!, style: TextStyle(fontSize: 10, color: context.gb.text3)),
        ],),
      ),
    );
  }
}
