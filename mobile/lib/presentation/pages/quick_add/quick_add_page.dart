import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/core/services/connectivity_service.dart'; // AUDIT-FIX 2026-06 v2
import 'package:mobile/core/utils/localized_number.dart'; // FOOD01 / Q2i
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/domain/repositories/meal_event_repository.dart';
import 'package:mobile/domain/repositories/meal_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_offer_after_meal.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_cubit.dart';
import 'package:mobile/presentation/pages/quick_add/carbs_scaler.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_state.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/pages/food/barcode_scanner_page.dart';
import 'package:mobile/presentation/pages/food/food_search_page.dart';
import 'package:mobile/presentation/widgets/day1_empty_state.dart';
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart'; // U6-1
import 'package:mobile/presentation/widgets/nutrition_card.dart';
import 'package:uuid/uuid.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Otevře obrazovku veřejné DB potravin (skener / hledání) a po návratu:
///   1. obnoví katalog (řádek mohl přibýt),
///   2. ⭐ když se ZAZNAMENALO jídlo, nabídne dávku — na contextu TÉHLE
///      (živé) obrazovky, stejně jako ruční cesta v `_handleSave`.
///
/// 2026-09-23: dřív se tu jen obnovil katalog; kartu s dávkou zkoušela
/// otevřít `NutritionCard` sama a skener/hledání ji vzápětí zavřely.
Future<void> _openFoodDbAndOfferBolus(
  BuildContext context,
  QuickAddCubit cubit,
  Widget page,
) async {
  // 🔴 U6-1 (13. 10. 2026): skener / hledání přes celou obrazovku (nad
  // spodní lištou a FABem shellu). Výsledek `pop(result)` se vrací stejně.
  final result = await otevritPresCelouObrazovku<dynamic>(
    context,
    (_) => page,
  );
  if (!context.mounted) return;
  if (result != null) {
    // Food was added to catalog — refresh
    cubit.selectCategory(null);
  }
  if (result is NutritionCardResult && result.recorded) {
    await offerBolusAfterFoodDbRecord(context, result);
  }
}

/// Vstupy, se kterými se otevře karta s dávkou (FOOD01 + MU02).
class VstupyKartyDavky {
  const VstupyKartyDavky({
    required this.porce,
    required this.sacharidyG,
    this.bezSacharidu = false,
  });

  /// Porce PŘESNĚ podle zadání (MU02 / Q2j: 0,1 ≠ 1).
  final double porce;

  /// Sacharidy přepočtené na [porce]; `null` = jídlo sacharidy nezná.
  final double? sacharidyG;

  /// 🟠 V2a-OPRAVY (revize V2a, nález 7): jídlo má v katalogu PŘESNĚ 0 g
  /// sacharidů ⇒ uložit ho jde, ale dávka na jídlo se ⛔ nenabízí (karta by
  /// neměla z čeho počítat; `scaleCarbsGramsForBolus` 0 g odmítá).
  final bool bezSacharidu;
}

// Věta po uložení jídla s 0 g sacharidů (dávka se nenabízí) je v ARB
// pod klíčem `quickAddMealNoCarbsSaved` (PA-P3a).

/// FOOD01 / Q2i + MU02 / Q2j (audit 2026-09-25): z textu pole „Porce"
/// spočítá porci a sacharidy pro kartu s dávkou.
///
/// * čárka i tečka (`'0,5'` = `'0.5'`); nesmysl / prázdné / 0 ⇒ `null`
///   (volající zablokuje uložení s hláškou). Dřív `double.tryParse('0,5')`
///   selhal a počítalo se s PŘEDCHOZÍ porcí (pizza 80 g: 8 U místo 4 U).
/// * porce se použije PŘESNĚ — dřív `porce > 0,1 ? porce : 1,0` udělalo
///   z 0,1 ks celou porci (50 g: 5 U místo 0,5 U).
///
/// Vyhazuje [CarbsValidationException] (sacharidy mimo 0–500 g) jako dřív.
VstupyKartyDavky? vstupyKartyDavky({
  required String porceText,
  required MealEntity meal,
}) {
  final porce = parseLocalizedPositive(porceText);
  if (porce == null) return null;
  // 🟠 V2a-OPRAVY: 0 g sacharidů (pseudojednotky, sacharidy nepovinné —
  // majitel) ⇒ ⛔ nevyhazovat; jídlo se uloží bez nabídky dávky. Dřív
  // `scaleCarbsGramsForBolus(0)` hodil výjimku a neuložilo se ani jídlo.
  if (meal.carbsGrams == 0) {
    return VstupyKartyDavky(porce: porce, sacharidyG: 0, bezSacharidu: true);
  }
  final sacharidy = scaleCarbsGramsForBolus(
    meal.carbsGrams,
    meal.defaultPortionValue,
    porce,
  );
  return VstupyKartyDavky(porce: porce, sacharidyG: sacharidy);
}

class QuickAddPage extends StatelessWidget {
  const QuickAddPage({super.key, this.predvybraneJidlo, this.casJidla});

  /// 🔎 U8-2 / U8-3 (16. 10. 2026): „Máte v katalogu … — použít?" ⇒ Quick
  /// Add rovnou s tímhle jídlem (klasická cesta s historií dávek).
  final MealEntity? predvybraneJidlo;

  /// ⏰ U8: čas jídla zachycený při startu toku „Jídlo s AI" (⛔ ne až po
  /// odpovědi AI — jinak hrozí „zadáno zpětně", BUG-025).
  final DateTime? casJidla;

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) {
        final cubit = QuickAddCubit(
          mealRepo: getIt<MealRepository>(),
          mealEventRepo: getIt<MealEventRepository>(),
          // P-01 (Codex audit 2026-07): aktivní účet místo natvrdo 1.
          userId: getIt<AccountScope>().userId,
        );
        final jidlo = predvybraneJidlo;
        if (jidlo != null) cubit.selectMeal(jidlo);
        final cas = casJidla;
        if (cas != null) cubit.updateEventTime(cas);
        return cubit;
      },
      child: const _QuickAddView(),
    );
  }
}

class _QuickAddView extends StatelessWidget {
  const _QuickAddView();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return BlocConsumer<QuickAddCubit, QuickAddState>(
      listener: (context, state) {
        if (state.status == QuickAddStatus.saved) {
          ScaffoldMessenger.of(context)
            ..hideCurrentSnackBar()
            ..showSnackBar(
              SnackBar(
                content: Text(l10n.mealSaved),
                duration: const Duration(seconds: 2),
              ),
            );
          context.read<QuickAddCubit>().resetStatus();
        }
        if (state.status == QuickAddStatus.error &&
            state.errorMessage == 'duplicate') {
          ScaffoldMessenger.of(context)
            ..hideCurrentSnackBar()
            ..showSnackBar(
              SnackBar(
                content: Text(l10n.duplicateWarning),
                backgroundColor: SemanticColors.snackVarovaniSvetle,
              ),
            );
          context.read<QuickAddCubit>().resetStatus();
        }
      },
      builder: (context, state) {
        final cubit = context.read<QuickAddCubit>();
        return Scaffold(
          appBar: AppBar(title: Text(l10n.quickAddTitle)),
          body: state.selectedMeal == null
              ? _MealSelector(state: state, cubit: cubit)
              : _MealForm(state: state, cubit: cubit),
        );
      },
    );
  }
}

/// Prázdný katalog ≠ „hledání nic nenašlo". Rozlišení mění text i ikonu.
bool _isFiltering(QuickAddState state) =>
    state.searchQuery.trim().isNotEmpty ||
    state.selectedCategoryId != null ||
    state.showFavorites;

class _MealSelector extends StatelessWidget {
  final QuickAddState state;
  final QuickAddCubit cubit;

  const _MealSelector({required this.state, required this.cubit});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return Column(
      children: [
        // Category filter chips
        SizedBox(
          height: 48,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 8),
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: FilterChip(
                  label: Text(l10n.allCategories),
                  selected: state.selectedCategoryId == null &&
                      !state.showFavorites,
                  onSelected: (_) => cubit.selectCategory(null),
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: FilterChip(
                  label: Text(l10n.favorites),
                  selected: state.showFavorites,
                  onSelected: (_) => cubit.showFavorites(),
                  avatar: const Icon(Icons.star, size: 16),
                ),
              ),
              ...state.categories.map(
                (cat) => Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  child: FilterChip(
                    label: Text('${cat.icon} ${cat.name}'),
                    selected: state.selectedCategoryId == cat.id,
                    onSelected: (_) => cubit.selectCategory(cat.id),
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 8),
        // M125: Search field
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: TextField(
            decoration: InputDecoration(
              hintText: l10n.searchMeals,
              prefixIcon: const Icon(Icons.search, size: 20),
              isDense: true,
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
              ),
              contentPadding: const EdgeInsets.symmetric(
                horizontal: 12, vertical: 10,),
            ),
            onChanged: cubit.updateSearch,
          ),
        ),
        const SizedBox(height: 8),
        // M306: Barcode scan + food search buttons
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: Row(children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: () => _openFoodDbAndOfferBolus(
                  context,
                  cubit,
                  const BarcodeScannerPage(),
                ),
                icon: const Icon(Icons.qr_code_scanner, size: 18),
                label: const Text('Skenovat'),
                style: OutlinedButton.styleFrom(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: OutlinedButton.icon(
                onPressed: () => _openFoodDbAndOfferBolus(
                  context,
                  cubit,
                  const FoodSearchPage(),
                ),
                icon: const Icon(Icons.search, size: 18),
                label: const Text('Hledat v DB'),
                style: OutlinedButton.styleFrom(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                ),
              ),
            ),
          ],),
        ),
        const SizedBox(height: 8),
        // Meal list (filtered by search)
        Expanded(
          child: state.filteredMeals.isEmpty
              // „Den 1": u nového uživatele je katalog prázdný VŽDY (lokální
              // seed je vypnutý, viz injection.dart). Hláška „Žádná jídla
              // nenalezena" byla navíc věcně lživá — nic se nehledalo.
              ? Day1EmptyState(
                  key: const Key('quick_add_empty'),
                  icon: _isFiltering(state)
                      ? Icons.search_off
                      : Icons.restaurant_menu,
                  title: _isFiltering(state)
                      ? l10n.noMealsFound
                      : l10n.day1EmptyMealsTitle,
                  body: _isFiltering(state)
                      ? l10n.day1NoSearchMatch
                      : l10n.day1EmptyMealsBody,
                  primaryLabel: l10n.day1EmptyMealsSearchDb,
                  primaryIcon: Icons.search,
                  onPrimary: () => _openFoodDbAndOfferBolus(
                    context,
                    cubit,
                    const FoodSearchPage(),
                  ),
                  secondaryLabel: l10n.day1EmptyMealsAddOwn,
                  secondaryIcon: Icons.add,
                  onSecondary: () => context.push('/meals-catalog'),
                )
              : ListView.builder(
                  itemCount: state.filteredMeals.length,
                  itemBuilder: (context, index) {
                    final meal = state.filteredMeals[index];
                    return _MealTile(
                      meal: meal,
                      onTap: () => cubit.selectMeal(meal),
                    );
                  },
                ),
        ),
      ],
    );
  }
}

class _MealTile extends StatelessWidget {
  final MealEntity meal;
  final VoidCallback onTap;

  const _MealTile({required this.meal, required this.onTap});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ListTile(
      title: Text(meal.name),
      subtitle: Text(
        '${desetinnaCarkaVTextuUi(context, '${meal.defaultPortionValue}')} '
        '${meal.defaultPortionUnit}',
        style: theme.textTheme.bodySmall,
      ),
      trailing: meal.isFavorite
          ? Icon(Icons.star, color: theme.colorScheme.primary, size: 20)
          : null,
      onTap: onTap,
    );
  }
}

class _MealForm extends StatefulWidget {
  final QuickAddState state;
  final QuickAddCubit cubit;

  const _MealForm({required this.state, required this.cubit});

  @override
  State<_MealForm> createState() => _MealFormState();
}

class _MealFormState extends State<_MealForm> {
  late TextEditingController _portionController;
  late TextEditingController _noteController;

  /// FOOD01: hláška u pole „Porce" (`null` = číslo je v pořádku).
  String? _porceChyba;

  @override
  void initState() {
    super.initState();
    _portionController = TextEditingController(
      text: widget.state.portionValue.toString(),
    );
    _porceChyba = chybaLokalizovanehoCisla(_portionController.text);
    _noteController = TextEditingController(text: widget.state.note);
  }

  @override
  void dispose() {
    _portionController.dispose();
    _noteController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final meal = widget.state.selectedMeal!;
    final isSaving = widget.state.status == QuickAddStatus.saving;

    return Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // Selected meal header
          Card(
            child: ListTile(
              title: Text(
                meal.name,
                style: theme.textTheme.titleMedium,
              ),
              trailing: IconButton(
                icon: const Icon(Icons.close),
                onPressed: () => widget.cubit.clearSelection(),
              ),
            ),
          ),
          const SizedBox(height: 16),

          // Portion
          Row(
            children: [
              Expanded(
                flex: 2,
                child: TextField(
                  controller: _portionController,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(
                    labelText: l10n.portion,
                    border: const OutlineInputBorder(),
                    // FOOD01: nesmysl ⇒ hláška a zašedlé Uložit.
                    errorText: _porceChyba,
                  ),
                  onChanged: (val) {
                    // FOOD01 / Q2i: čárka i tečka; neplatné ⇒ hláška, ⛔ ne
                    // tiché ponechání předchozího čísla.
                    final parsed = parseLocalizedPositive(val);
                    setState(() => _porceChyba = chybaLokalizovanehoCisla(val));
                    if (parsed != null) {
                      widget.cubit.updatePortionValue(parsed);
                    }
                  },
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  widget.state.portionUnit,
                  style: theme.textTheme.bodyLarge,
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),

          // Time picker
          _TimePicker(
            eventTime: widget.state.eventTime,
            onChanged: widget.cubit.updateEventTime,
          ),
          const SizedBox(height: 16),

          // Note
          TextField(
            controller: _noteController,
            decoration: InputDecoration(
              labelText: l10n.note,
              border: const OutlineInputBorder(),
            ),
            onChanged: widget.cubit.updateNote,
          ),
          const SizedBox(height: 24),

          // M263d: Save button — shows insight card if meal has server ID
          FilledButton.icon(
            key: const Key('quick_add_save'),
            onPressed: isSaving || _porceChyba != null
                ? null
                : () => _handleSave(context, widget.state, widget.cubit),
            icon: isSaving
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.check),
            label: Text(l10n.save),
          ),
        ],
      ),
    );
  }

  /// M263d: Show insight card if meal has server ID, otherwise save directly.
  void _handleSave(BuildContext context, QuickAddState state, QuickAddCubit cubit) {
    final meal = state.selectedMeal;
    if (meal == null) return;

    // FOOD01 + MU02 (audit 2026-09-25): porce z TEXTU pole (čárka i tečka)
    // a PŘESNĚ podle zadání. Dřív `porce > 0,1 ? porce : 1,0`.
    VstupyKartyDavky? vstupy;
    try {
      vstupy = vstupyKartyDavky(
        porceText: _portionController.text,
        meal: meal,
      );
    } on CarbsValidationException catch (e) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.message), backgroundColor: SemanticColors.snackChyba),
      );
      return;
    }
    if (vstupy == null) {
      setState(() => _porceChyba = neplatneCisloHlaska);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(neplatneCisloHlaska),
          backgroundColor: SemanticColors.snackChyba,
        ),
      );
      return;
    }
    final effectivePortions = vstupy.porce;
    final scaledCarbs = vstupy.sacharidyG;
    // M27: snímek vstupů z okamžiku otevření karty — uloží se přesně to
    // jídlo, ke kterému byla dávka navržena.
    final snimek = QuickAddSnimek.zeStavu(
      state,
      portionValue: effectivePortions,
    );
    if (snimek == null) return;

    // 🟠 V2a-OPRAVY (nález 7): jídlo s 0 g sacharidů se ULOŽÍ, dávka na
    // jídlo se nenabízí a řekne se proč (⛔ prázdno není odpověď).
    if (vstupy.bezSacharidu) {
      cubit.save(snimek: snimek);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            AppLocalizations.of(context)!.quickAddMealNoCarbsSaved,
          ),
          duration: const Duration(seconds: 4),
        ),
      );
      return;
    }

    // 2026-09-23: rozhodnutí „nabídnout dávku?" je SDÍLENÉ s cestou ze
    // skeneru / databáze (`bolus_offer_after_meal.dart`), aby se obě cesty
    // už nemohly rozejít. Pořadí i texty jsou ty původní:
    //   • AUDIT-FIX 2026-06 v2: offline-first jídlo — lokální uložení
    //     (cubit.save → Drift + sync queue) NEZÁVISÍ na síti, jen doporučení
    //     vyžaduje server → uložit a říct, že bez sítě dávka není.
    //   • BUG-025: jídlo starší než 60 min → okno pro bolus pominulo.
    //   • BUG-007: karta má smysl jen se serverovým ID NEBO se sacharidy.
    //     ⭐ Nově se i tenhle případ ŘEKNE nahlas (dřív tiché uložení).
    final verdict = decideBolusOffer(
      isOnline: getIt<ConnectivityService>().isOnline,
      eventTime: state.eventTime,
      now: DateTime.now(),
      carbsGrams: scaledCarbs,
      hasServerId: meal.serverId != null && meal.serverId! > 0,
    );
    if (verdict != BolusOfferVerdict.offer) {
      cubit.save(snimek: snimek);
      if (context.mounted) showBolusNotOffered(context, verdict);
      return;
    }

    // Sprint 16: scale the catalog's carbs by the user's actual portion.
    // Backend ICR divides carbs_grams by ICR directly, so the value must
    // be the total carbs for the chosen portion — not the catalog default.
    // Same ratio works for "porce" / "ks" (defaultPortion usually 1.0) and
    // for food-DB entries stored in grams (defaultPortion e.g. 100 g).
    // Backend already scales MIDI via meal_dose = avg_first_dose * portions,
    // but carbs come pre-scaled from the client (the catalog row has no
    // per-100g normalisation we could rely on).
    //
    // 2026-09-02: `local_uuid` záznamu jídla se razí TADY, aby ho dostala
    // jak `cubit.save()`, tak pizza připomínka (vazba: úprava času jídla
    // → přeplánování, smazání → zrušení). Kotva připomínky = `eventTime`
    // (čas JÍDLA), ne okamžik potvrzení — jídlo smí být zadané až 60 min
    // zpětně a připomínka pak chodila o těch 60 min později.
    final mealEventLocalUuid = const Uuid().v4();
    MealInsightCard.show(
      context,
      mealId: meal.serverId ?? 0, // 0 = no server ID yet, ICR uses carbsGrams
      // ⭐ U2-3: LOKÁLNÍ PK jen pro historii výskytů (`mealId` výš je
      // serverové pro `/suggest` a s `meal_events.meal_id` se neporovnává).
      localMealId: meal.id,
      mealName: meal.name,
      portions: effectivePortions,
      // Sprint 8 P5: pass the meal's actual unit ("g", "ks", "porce", ...)
      portionUnit: meal.defaultPortionUnit,
      carbsGrams: scaledCarbs,
      mealTime: state.eventTime,
      mealEventLocalUuid: mealEventLocalUuid,
      onConfirm: (_) =>
          cubit.save(localUuid: mealEventLocalUuid, snimek: snimek),
      onCancel: () {},
    );
  }

}

class _TimePicker extends StatelessWidget {
  final DateTime eventTime;
  final ValueChanged<DateTime> onChanged;

  const _TimePicker({required this.eventTime, required this.onChanged});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final timeStr =
        '${eventTime.hour.toString().padLeft(2, '0')}:${eventTime.minute.toString().padLeft(2, '0')}';

    return InkWell(
      onTap: () async {
        final picked = await showTimePicker(
          context: context,
          initialTime: TimeOfDay.fromDateTime(eventTime),
        );
        if (picked != null) {
          onChanged(DateTime(
            eventTime.year,
            eventTime.month,
            eventTime.day,
            picked.hour,
            picked.minute,
          ),);
        }
      },
      borderRadius: BorderRadius.circular(8),
      child: InputDecorator(
        decoration: InputDecoration(
          labelText: l10n.time,
          border: const OutlineInputBorder(),
          suffixIcon: const Icon(Icons.access_time),
        ),
        child: Text(timeStr, style: theme.textTheme.bodyLarge),
      ),
    );
  }
}
