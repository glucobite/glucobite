import 'dart:async';
import 'dart:io';

import 'package:drift/drift.dart' hide Column;
import 'package:flutter/material.dart';

import 'package:mobile/core/nutrition/puvod_ai_jidla.dart'; // U5-2
import 'package:mobile/core/services/food_photo_service.dart';
import 'package:mobile/core/services/meal_restore_decision_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/nutrition/nutrition_values.dart'; // T2-C
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food/food_search_page.dart';
import 'package:mobile/presentation/pages/food_detail/food_detail_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/asistent_page.dart'; // U5-7
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart'; // T2-C
import 'package:mobile/presentation/pages/quick_add/bolus_offer_after_meal.dart';
import 'package:mobile/presentation/widgets/nutrition_card.dart';
import 'package:mobile/presentation/widgets/day1_empty_state.dart';
import 'package:mobile/presentation/widgets/katalog_rozdil_dialog.dart';
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart'; // U6-1
import 'package:mobile/presentation/widgets/nutrition_fields.dart'; // T2-C
import 'package:mobile/core/theme/semantic_colors.dart';

/// ⭐ V2b-Z2 (V2b-M1 Předat 1a, Q11 / MU01): úprava položky z dialogu
/// katalogu jde — stejně jako z detailu jídla (`ulozitJidloKatalogu`) — do
/// TRVALÉ fronty (`sync_queue`, `meal` / `update`).
///
/// Dřív dialog zavolal jen `updateMealById`: úprava zůstala v telefonu, na
/// server nešlo nic a pull ji tiše vrátil (knedlík 30 → 20 g ⇒ 1 ks 2 U
/// místo 3 U). Odeslání (`PUT /meals/{id}`) obstará sync, i když je teď bez
/// signálu; pull neodeslanou úpravu nepřepíše.
Future<void> ulozitUpravuZKatalogu({
  required AppDatabase db,
  required int mealId,
  required MealsTableCompanion zmeny,
}) =>
    // ⭐ U5-2: AI položka s upravenou výživou ⇒ `source` `ai` → `manual`.
    ulozitUpravuJidlaKatalogu(db: db, mealId: mealId, zmeny: zmeny);

/// ⭐ V2b-OPRAVY (revize V2b bod 2, FOOD01 / Q2i): čísla z dialogu úpravy
/// katalogu — čárka i tečka, stejně jako detail jídla.
///
/// Dřív `double.tryParse(...)`: porce „0,5" ⇒ `null` ⇒ uložila se CELÁ porce
/// (1.0) a přes frontu (`PUT /meals`) odešla i na server; sacharidy „12,5"
/// ⇒ „nevím". Vrací `null`, když je porce neplatná nebo sacharidy nesmyslné
/// (prázdné sacharidy = „nevím" a 0 g jsou v pořádku) ⇒ ⛔ neukládat.
({double porce, double? sacharidy})? hodnotyDialoguKatalogu({
  required String porceText,
  required String sacharidyText,
}) {
  if (chybaDialoguKatalogu(porceText: porceText) != null ||
      chybaDialoguKatalogu(sacharidyText: sacharidyText) != null) {
    return null;
  }
  final porce = parseLocalizedPositive(porceText);
  if (porce == null) return null;
  return (
    porce: porce,
    sacharidy: parseLocalizedNumber(sacharidyText, nulaPovolena: true),
  );
}

/// V2b-OPRAVY bod 2: hláška u pole dialogu katalogu (`null` = v pořádku).
/// Zadej JEDNO z pojmenovaných polí.
String? chybaDialoguKatalogu({String? porceText, String? sacharidyText}) {
  if (porceText != null) return chybaLokalizovanehoCisla(porceText);
  return chybaLokalizovanehoCisla(
    sacharidyText,
    prazdnePovoleno: true,
    nulaPovolena: true,
  );
}

/// ⭐ MU03 (V2b-M2): úspěšnost jídla z `/meals/stats` (V2b-B).
///
/// `success_rate` = úspěšné / VYHODNOCENÉ (0–1). `null`, chybějící klíč
/// (starší server) nebo nesmysl ⇒ `null` = „nevyhodnoceno" (⛔ ne 0 %).
/// Dřív appka dělila `successful_count / occurrence_count`, takže jídla
/// čekající na vyhodnocení táhla úspěšnost dolů (5 úspěšných + 3 čekající
/// = 63 % místo 100 %).
double? uspesnostZeStatistik(Map<String, dynamic> item) {
  final v = item['success_rate'];
  if (v is! num) return null;
  final d = v.toDouble();
  if (d.isNaN || d < 0 || d > 1) return null;
  return d;
}

/// ⭐ MU03 (V2b-M2): popisek úspěšnosti v odznaku katalogu.
String popisUspesnosti({
  required double? uspesnost,
  required int vyhodnoceno,
  required AppLocalizations l10n,
}) {
  if (uspesnost == null || vyhodnoceno <= 0) {
    return l10n.mealsCatalogSuccessNotEvaluated;
  }
  return l10n.mealsCatalogSuccessRate((uspesnost * 100).round(), vyhodnoceno);
}

/// ⭐ MU03 (V2b-M2): text odznaku statistik jídla v katalogu.
///
/// „MIDI" se přejmenovalo: server posílá v `avg_midi` jen průměr PRVNÍ
/// zaznamenané dávky u úspěšných jídel (bez přepočtu na porci) — to není
/// naučená dávka „z historie" z karty návrhu. Úspěšnost se ukazuje u každého
/// jídla s výskyty, i když průměr dávky není.
String textOdznakuStatistiky({
  required String stitek,
  required int vyskyty,
  required double? prumerPrvniDavky,
  required double? uspesnost,
  required int vyhodnoceno,
  required AppLocalizations l10n,
  bool pizza = false,
  String? pizzaZdroj,
}) {
  final parts = <String>['$stitek ($vyskyty\u00D7)'];
  if (prumerPrvniDavky != null) {
    parts.add(
      l10n.mealsCatalogAvgFirstDose(
        // 🔢 N10 dotažení: desetinná čárka podle jazyka (jen zobrazení).
        mmolText(prumerPrvniDavky, l10n.localeName.split('_').first),
      ),
    );
  }
  if (vyskyty > 0) {
    parts.add(
      popisUspesnosti(
        uspesnost: uspesnost,
        vyhodnoceno: vyhodnoceno,
        l10n: l10n,
      ),
    );
  }
  // 2026-08-07: pizza efekt nese ZDROJ. Bez něj by seznam u ručně zadaného
  // jídla vypadal stejně jako u naměřeného — a to jsou dvě různá tvrzení.
  if (pizza) {
    switch (pizzaZdroj) {
      case 'declared':
        parts.add(l10n.mealsCatalogPizzaDeclared);
      case 'both':
        parts.add(l10n.mealsCatalogPizzaBoth);
      default:
        parts.add(l10n.mealsCatalogPizza);
    }
  }
  return parts.join('  ');
}

class MealsCatalogPage extends StatefulWidget {
  const MealsCatalogPage({super.key});

  @override
  State<MealsCatalogPage> createState() => _MealsCatalogPageState();
}

class _MealsCatalogPageState extends State<MealsCatalogPage>
    with WidgetsBindingObserver {
  final _searchCtrl = TextEditingController();
  int? _selectedCategoryId;
  String _searchQuery = '';
  // M289: Meal stats cache (meal_id → stats)
  Map<int, _MealStat> _mealStats = {};

  // 2026-09-23: otázka „obnovit dřív smazané jídlo?". Sync ji položit NEMŮŽE
  // (běží na pozadí) — jen řádek odloží do čekárny. Tahle obrazovka je
  // místo, kde je uživatel U TOHO: ptáme se při otevření, po návratu do
  // popředí a když sync doběhne (mohl něco odložit právě teď).
  StreamSubscription<void>? _restoreChangesSub;
  StreamSubscription<bool>? _syncingSub;
  bool _askingRestore = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _loadStats();
    if (getIt.isRegistered<MealRestoreDecisionService>()) {
      _restoreChangesSub = getIt<MealRestoreDecisionService>()
          .changes
          .listen((_) => _askPendingRestores());
    }
    if (getIt.isRegistered<SyncService>()) {
      _syncingSub = getIt<SyncService>().syncingStream.listen((syncing) {
        if (!syncing) _askPendingRestores();
      });
    }
    WidgetsBinding.instance.addPostFrameCallback((_) => _askPendingRestores());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _askPendingRestores();
  }

  /// Projde čekárnu a pro každé jídlo položí otázku. Dialogy se nestohují
  /// (`_askingRestore`); zavření dialogu bez volby = „zeptej se příště".
  ///
  /// ⭐ V2b-Z2 (V2b-M1 Předat 1b, Q11 i): potom se zeptá i na čekající
  /// rozdíly katalogu „v telefonu X, na serveru Y — co platí?". Dřív se
  /// ptal jen detail jídla při otevření té položky, jinak rozdíl jen svítil
  /// jako „blokovaná položka".
  Future<void> _askPendingRestores() async {
    if (_askingRestore || !mounted) return;
    _askingRestore = true;
    try {
      final pokracovat = await _askMealRestores();
      // Zavřeno bez volby ⇒ dnes už další dialog nevnucovat.
      if (!pokracovat) return;
      if (!mounted) return;
      if (!getIt.isRegistered<AppDatabase>()) return;
      await zeptatSeNaRozdilyKatalogu(context);
    } finally {
      _askingRestore = false;
    }
  }

  /// Otázky „obnovit dřív smazané jídlo?". Vrací `false`, když uživatel
  /// dialog zavřel bez volby (nebo obrazovka zmizela) — pak se dál neptáme.
  Future<bool> _askMealRestores() async {
    if (!getIt.isRegistered<MealRestoreDecisionService>()) return true;
    final service = getIt<MealRestoreDecisionService>();
    final items = await service.pending();
    for (final item in items) {
      if (!mounted) return false;
      final decision = await _showRestoreDialog(item);
      if (!mounted) return false;
      switch (decision) {
        case _RestoreDecision.restore:
          final ok = await service.restore(item);
          if (!ok && mounted) {
            // Offline / server: záznam zůstává čekat, zeptáme se příště.
            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(
                content: Text(AppLocalizations.of(context)!.errorGeneric),
              ),
            );
          }
        case _RestoreDecision.keepDeleted:
          await service.keepDeleted(item);
        case null:
          // Zavřeno bez volby → nechat ležet, ⛔ nic nemazat.
          return false;
      }
    }
    return true;
  }

  Future<_RestoreDecision?> _showRestoreDialog(PendingMealRestore item) {
    final l10n = AppLocalizations.of(context)!;
    return showDialog<_RestoreDecision>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('meal_restore_dialog'),
        title: Text(l10n.mealRestoreTitle),
        content: Text(l10n.mealRestoreBody(item.name)),
        actions: [
          TextButton(
            key: const Key('meal_restore_keep_deleted'),
            onPressed: () => Navigator.pop(ctx, _RestoreDecision.keepDeleted),
            child: Text(l10n.mealRestoreKeepDeleted),
          ),
          FilledButton(
            key: const Key('meal_restore_restore'),
            onPressed: () => Navigator.pop(ctx, _RestoreDecision.restore),
            child: Text(l10n.mealRestoreRestore),
          ),
        ],
      ),
    );
  }

  Future<void> _loadStats() async {
    try {
      final dio = getIt<ApiClient>().dio;
      final r = await dio.get<List<dynamic>>('/api/v1/meals/stats');
      if (r.data != null && mounted) {
        final map = <int, _MealStat>{};
        for (final item in r.data!) {
          if (item is Map<String, dynamic>) {
            final id = item['meal_id'] as int?;
            if (id != null) {
              map[id] = _MealStat(
                occurrences: item['occurrence_count'] as int? ?? 0,
                // MU03: úspěšnost z VYHODNOCENÝCH (V2b-B).
                evaluated: (item['evaluated_count'] as num?)?.toInt() ?? 0,
                successRate: uspesnostZeStatistik(item),
                confidence: item['midi_confidence'] as String? ?? 'low',
                avgMidi: (item['avg_midi'] as num?)?.toDouble(),
                pizza: item['delayed_absorption'] as bool? ?? false,
                pizzaSource: item['delayed_absorption_source'] as String?,
              );
            }
          }
        }
        setState(() => _mealStats = map);
      }
    } catch (e) {
      debugPrint('[MealsCatalog] Stats load error: $e');
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _restoreChangesSub?.cancel();
    _syncingSub?.cancel();
    _searchCtrl.dispose();
    super.dispose();
  }

  /// „Den 1": z katalogu se dřív nedalo do veřejné databáze potravin dostat
  /// (jen z QuickAdd), takže nový uživatel neměl odkud vzít OVĚŘENÉ sacharidy.
  Future<void> _openFoodSearch() async {
    // Seznam jídel visí na Drift streamu → po přidání se obnoví sám.
    // 🔴 U6-1: přes celou obrazovku (nad lištou a FABem).
    final result = await otevritPresCelouObrazovku<dynamic>(
      context,
      (_) => const FoodSearchPage(),
    );
    // 2026-09-23: „Zaznamenat jídlo" v kartě potraviny zapíše jídlo i odsud
    // — a dávka se musí nabídnout STEJNĚ jako z QuickAdd (dřív ji tady
    // nikdo nenabídl a nikdo neřekl proč).
    if (!mounted) return;
    if (result is NutritionCardResult && result.recorded) {
      await offerBolusAfterFoodDbRecord(context, result);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final mealDao = getIt<AppDatabase>().mealDao;
    final categoryDao = getIt<AppDatabase>().mealCategoryDao;

    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.mealsCatalogTitle),
        actions: [
          IconButton(
            icon: const Icon(Icons.add),
            onPressed: () => _showMealDialog(context),
          ),
          // ⭐ T2-C (T1-34): ⋮ → „Import z AI" / „Exportovat katalog".
          PopupMenuButton<_KatalogAkce>(
            key: const Key('t2c_katalog_menu'),
            onSelected: (akce) {
              switch (akce) {
                case _KatalogAkce.importAi:
                  // 🔴 U6-1: přes celou obrazovku (nad lištou a FABem).
                  unawaited(
                    otevritPresCelouObrazovku<void>(
                      context,
                      (_) => const MealCatalogImportPage(),
                    ),
                  );
                case _KatalogAkce.export:
                  unawaited(exportovatKatalog(context));
              }
            },
            itemBuilder: (_) => [
              PopupMenuItem(
                key: const Key('t2c_menu_import'),
                value: _KatalogAkce.importAi,
                child: Text(l10n.t2cMenuImportAi),
              ),
              PopupMenuItem(
                key: const Key('t2c_menu_export'),
                value: _KatalogAkce.export,
                child: Text(l10n.t2cMenuExport),
              ),
            ],
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            // Search bar
            Padding(
              padding: const EdgeInsets.all(12),
              child: TextField(
                controller: _searchCtrl,
                decoration: InputDecoration(
                  hintText: l10n.mealsCatalogSearch,
                  prefixIcon: const Icon(Icons.search),
                  border: const OutlineInputBorder(),
                  isDense: true,
                  suffixIcon: _searchQuery.isNotEmpty
                      ? IconButton(
                          icon: const Icon(Icons.clear),
                          onPressed: () {
                            _searchCtrl.clear();
                            setState(() => _searchQuery = '');
                          },
                        )
                      : null,
                ),
                onChanged: (v) => setState(() => _searchQuery = v.trim().toLowerCase()),
              ),
            ),

            // 🤖 U5-7: „Zeptat se ChatGPT" (rozhodnutí majitele 11. 10.
            // 2026: vidět vždy; bez přihlášení obrazovka řekne proč a vede
            // do Nastavení). ⛔ Nic se neuloží bez náhledu a potvrzení.
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
              child: SizedBox(
                width: double.infinity,
                child: OutlinedButton(
                  key: const Key('u5_katalog_zeptat_chatgpt'),
                  // 🔴 U6-1: přes celou obrazovku (nad lištou a FABem).
                  onPressed: () => otevritPresCelouObrazovku<void>(
                    context,
                    (_) => const AsistentPage(),
                  ),
                  child: Text(l10n.u5AskChatgptButton),
                ),
              ),
            ),

            // Category filter
            SizedBox(
              height: 40,
              child: StreamBuilder<List<MealCategoriesTableData>>(
                stream: categoryDao.watchAll(),
                builder: (context, snapshot) {
                  final categories = snapshot.data ?? [];
                  return ListView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: FilterChip(
                          label: Text(l10n.allCategories),
                          selected: _selectedCategoryId == null,
                          onSelected: (_) =>
                              setState(() => _selectedCategoryId = null),
                        ),
                      ),
                      ...categories.map(
                        (cat) => Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: FilterChip(
                            label: Text(cat.name),
                            selected: _selectedCategoryId == cat.id,
                            onSelected: (_) => setState(
                              () => _selectedCategoryId =
                                  _selectedCategoryId == cat.id
                                      ? null
                                      : cat.id,
                            ),
                          ),
                        ),
                      ),
                    ],
                  );
                },
              ),
            ),
            const SizedBox(height: 8),

            // Meal list
            Expanded(
              child: StreamBuilder<List<MealsTableData>>(
                stream: _selectedCategoryId != null
                    ? mealDao.watchByCategory(_selectedCategoryId!)
                    : mealDao.watchAll(),
                builder: (context, snapshot) {
                  var meals = snapshot.data ?? [];

                  // Filter by search
                  if (_searchQuery.isNotEmpty) {
                    meals = meals
                        .where(
                          (m) => m.name.toLowerCase().contains(_searchQuery),
                        )
                        .toList();
                  }

                  if (meals.isEmpty) {
                    // „Den 1": prázdný katalog není totéž co „hledání nic
                    // nenašlo". Nový uživatel musí vidět, CO má udělat —
                    // jinak zůstane koukat na šedý nápis a appku odloží.
                    final isFiltering = _searchQuery.isNotEmpty ||
                        _selectedCategoryId != null;
                    return Day1EmptyState(
                      key: const Key('meals_catalog_empty'),
                      icon: isFiltering
                          ? Icons.search_off
                          : Icons.restaurant_menu,
                      title: isFiltering
                          ? l10n.noMealsFound
                          : l10n.day1EmptyMealsTitle,
                      body: isFiltering
                          ? l10n.day1NoSearchMatch
                          : l10n.day1EmptyMealsBody,
                      primaryLabel: l10n.day1EmptyMealsAddOwn,
                      onPrimary: () => _showMealDialog(context),
                      secondaryLabel: l10n.day1EmptyMealsSearchDb,
                      onSecondary: _openFoodSearch,
                    );
                  }

                  return ListView.builder(
                    padding: EdgeInsets.only(
                      // M20: Bottom inset fix — max of viewInsets + viewPadding + systemGestureInsets
                      bottom: [
                        MediaQuery.of(context).viewInsets.bottom,
                        MediaQuery.of(context).viewPadding.bottom,
                        MediaQuery.of(context).systemGestureInsets.bottom,
                      ].reduce((a, b) => a > b ? a : b) + 16,
                    ),
                    itemCount: meals.length,
                    itemBuilder: (context, index) {
                      final meal = meals[index];
                      return _MealTile(
                        meal: meal,
                        stat: _mealStats[meal.serverId],
                        // Klepnutí na ŘÁDEK → detail jídla (push).
                        onTap: () async {
                          // 🔴 U6-1: přes celou obrazovku (nad lištou
                          // a FABem).
                          await otevritPresCelouObrazovku<void>(
                            context,
                            (_) => FoodDetailPage(mealId: meal.id),
                          );
                          // Po návratu obnov statistiky (foto/úpravy se řeší
                          // přes StreamBuilder z DB automaticky).
                          if (mounted) _loadStats();
                        },
                        // Smazání zůstává dostupné podržením řádku (bez
                        // trailing menu „tři tečky").
                        onDelete: () => _confirmDelete(context, meal),
                      );
                    },
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _showMealDialog(BuildContext context, {MealsTableData? meal}) {
    final l10n = AppLocalizations.of(context)!;
    final nameCtrl = TextEditingController(text: meal?.name ?? '');
    // 🔢 N10 kolo 2: předvyplnění s čárkou podle jazyka (ukládání:
    // parseLocalizedPositive — čárka i tečka, hodnota stejná).
    final portionCtrl = TextEditingController(
      text: desetinnaCarkaVTextuUi(
        context,
        meal?.defaultPortionValue.toString() ?? '1.0',
      ),
    );
    final unitCtrl = TextEditingController(
      text: meal?.defaultPortionUnit ?? 'ks',
    );
    // M288/M281d: Optional carbs field
    final carbsCtrl = TextEditingController(
      text: meal?.carbsGrams?.toString() ?? '',
    );
    var isFavorite = meal?.isFavorite ?? false;
    int? selectedCategoryId = meal?.categoryId;
    // ⭐ T2-C (T1-09): volitelná makra (prázdné = nevím).
    final makra = MakraKontrolery(meal);

    showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(
            meal == null ? l10n.mealsCatalogAdd : l10n.mealsCatalogEdit,
          ),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: nameCtrl,
                  decoration: InputDecoration(
                    labelText: l10n.mealsCatalogName,
                    border: const OutlineInputBorder(),
                  ),
                  autofocus: meal == null,
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: portionCtrl,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  // V2b-OPRAVY bod 2: hláška a stav Uložit při každé změně.
                  onChanged: (_) => setDialogState(() {}),
                  decoration: InputDecoration(
                    labelText: l10n.mealsCatalogDefaultPortion,
                    border: const OutlineInputBorder(),
                    errorText: chybaDialoguKatalogu(
                      porceText: portionCtrl.text,
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: unitCtrl,
                  decoration: InputDecoration(
                    labelText: l10n.mealsCatalogUnit,
                    border: const OutlineInputBorder(),
                  ),
                ),
                // M288/M281d: Optional carbs field
                const SizedBox(height: 12),
                TextField(
                  controller: carbsCtrl,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  onChanged: (_) => setDialogState(() {}),
                  decoration: InputDecoration(
                    labelText: l10n.mealsCatalogCarbsLabel,
                    hintText: l10n.mealsCatalogCarbsHint,
                    border: const OutlineInputBorder(),
                    errorText: chybaDialoguKatalogu(
                      sacharidyText: carbsCtrl.text,
                    ),
                  ),
                ),
                // ⭐ T2-C (T1-09): volitelná makra — ⛔ do dávky nevstupují.
                const SizedBox(height: 16),
                MakraFormular(
                  kontrolery: makra,
                  onChanged: () => setDialogState(() {}),
                ),
                // BUG-016: Category selector
                const SizedBox(height: 12),
                StreamBuilder<List<MealCategoriesTableData>>(
                  stream: getIt<AppDatabase>().mealCategoryDao.watchAll(),
                  builder: (ctx, snap) {
                    final cats = snap.data ?? [];
                    if (cats.isEmpty) {
                      // Dřív se sekce beze slova schovala → uživatel nevěděl,
                      // jestli kategorie chybí, nebo je appka rozbitá.
                      return Text(
                        l10n.day1NoCategoriesHint,
                        style: TextStyle(
                          fontSize: 12,
                          color: Theme.of(ctx)
                              .colorScheme
                              .onSurface
                              .withValues(alpha: 0.6),
                        ),
                      );
                    }
                    return Wrap(
                      spacing: 6,
                      children: cats.map((cat) => ChoiceChip(
                        label: Text('${cat.icon} ${cat.name}', style: const TextStyle(fontSize: 12)),
                        selected: selectedCategoryId == cat.id,
                        onSelected: (sel) => setDialogState(
                            () => selectedCategoryId = sel ? cat.id : null,),
                      ),).toList(),
                    );
                  },
                ),
                const SizedBox(height: 12),
                SwitchListTile(
                  title: Text(l10n.favorites),
                  value: isFavorite,
                  onChanged: (v) => setDialogState(() => isFavorite = v),
                  contentPadding: EdgeInsets.zero,
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: Text(MaterialLocalizations.of(ctx).cancelButtonLabel),
            ),
            FilledButton(
              // V2b-OPRAVY bod 2 (FOOD01): neplatné číslo ⇒ Uložit zašedlé.
              onPressed: hodnotyDialoguKatalogu(
                            porceText: portionCtrl.text,
                            sacharidyText: carbsCtrl.text,
                          ) ==
                          null ||
                      makra.hodnoty == null // T2-C: neplatné makro
                  ? null
                  : () async {
                final name = nameCtrl.text.trim();
                if (name.isEmpty) return;
                // FOOD01: čárka i tečka; ⛔ neplatné se neukládá (pojistka).
                final hodnoty = hodnotyDialoguKatalogu(
                  porceText: portionCtrl.text,
                  sacharidyText: carbsCtrl.text,
                );
                if (hodnoty == null) return;
                final portion = hodnoty.porce;
                final unit = unitCtrl.text.trim();
                final carbs = hodnoty.sacharidy;
                // T2-C: makra (prázdné = nevím); neplatné ⇒ neukládat.
                final m = makra.hodnoty;
                if (m == null) return;

                final db = getIt<AppDatabase>();
                final mealDao = db.mealDao;
                if (meal != null) {
                  // V2b-Z2 (Q11): úprava do trvalé fronty, ne jen lokálně.
                  await ulozitUpravuZKatalogu(
                    db: db,
                    mealId: meal.id,
                    zmeny: MealsTableCompanion(
                      name: Value(name),
                      categoryId: Value(selectedCategoryId),
                      defaultPortionValue: Value(portion),
                      defaultPortionUnit:
                          Value(unit.isEmpty ? 'ks' : unit),
                      isFavorite: Value(isFavorite),
                      carbsGrams: Value(carbs),
                      kcal: Value(m.kcal),
                      proteinG: Value(m.bilkoviny),
                      fatG: Value(m.tuky),
                      fiberG: Value(m.vlaknina),
                      portionGrams: Value(m.gramyPorce),
                      updatedAtLocal: Value(DateTime.now()),
                    ),
                  );
                  // Online ⇒ úprava odejde hned; offline počká ve frontě.
                  if (getIt.isRegistered<SyncService>()) {
                    unawaited(
                      getIt<SyncService>().sync().then<void>(
                            (_) {},
                            onError: (Object e) =>
                                debugPrint('[MealsCatalog] sync: $e'),
                          ),
                    );
                  }
                } else {
                  await mealDao.insertMeal(
                    MealsTableCompanion.insert(
                      name: name,
                      categoryId: Value(selectedCategoryId),
                      defaultPortionValue: Value(portion),
                      defaultPortionUnit:
                          Value(unit.isEmpty ? 'ks' : unit),
                      isFavorite: Value(isFavorite),
                      carbsGrams: Value(carbs),
                      kcal: Value(m.kcal),
                      proteinG: Value(m.bilkoviny),
                      fatG: Value(m.tuky),
                      fiberG: Value(m.vlaknina),
                      portionGrams: Value(m.gramyPorce),
                      source: const Value('manual'),
                      createdAtLocal: DateTime.now(),
                      updatedAtLocal: DateTime.now(),
                    ),
                  );
                }
                if (ctx.mounted) Navigator.pop(ctx);
              },
              child: Text(l10n.save),
            ),
          ],
        ),
      ),
    );
  }

  /// Smazání jídla s potvrzením (volá se z podržení řádku — „tři tečky"
  /// z řádků byly odstraněny).
  Future<void> _confirmDelete(BuildContext context, MealsTableData meal) async {
    final l10n = AppLocalizations.of(context)!;
    final mealDao = getIt<AppDatabase>().mealDao;
    final confirm = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.mealsCatalogDeleteTitle),
        content: Text(l10n.mealsCatalogDeleteConfirm(meal.name)),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(MaterialLocalizations.of(ctx).cancelButtonLabel),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(l10n.mealsCatalogDelete),
          ),
        ],
      ),
    );
    if (confirm == true) {
      // BUG6 fix: Delete on server first (fire-and-forget)
      if (meal.serverId != null) {
        try {
          await getIt<ApiClient>()
              .dio
              .delete('/api/v1/meals/${meal.serverId}');
        } catch (_) {
          // Server delete failed — still remove locally
        }
      }
      // ČÁST 2: ukliď i případnou fotku jídla.
      await FoodPhotoService.removePhoto(meal.id);
      await mealDao.deleteMeal(meal.id);
    }
  }
}

/// ⭐ T2-C (T1-34): položky menu ⋮ katalogu.
enum _KatalogAkce { importAi, export }

/// Volba uživatele v dialogu „obnovit dřív smazané jídlo?" (2026-09-23).
/// `null` (zavřeno) = rozhodnout později; řádek zůstává ležet.
enum _RestoreDecision { restore, keepDeleted }

/// Řádek katalogu ve stylu „kontaktu": vlevo kulatý avatar (foto jídla nebo
/// placeholder), vedle název + stručná info (porce/sacharidy). Klepnutí na
/// řádek → detail jídla. Bez trailing „tří teček".
class _MealTile extends StatelessWidget {
  final MealsTableData meal;
  final _MealStat? stat; // M289
  final VoidCallback onTap;
  final VoidCallback onDelete;

  const _MealTile({
    required this.meal,
    this.stat,
    required this.onTap,
    required this.onDelete,
  });

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    // Info řádek: porce + (volitelně) sacharidy.
    final carbsStr = meal.carbsGrams != null
        ? '  ·  ${l10n.mealsCatalogCarbsShort(meal.carbsGrams!.toStringAsFixed(0))}'
        : '';
    // T2-C: kcal jen když jsou známé (⛔ žádné „0 kcal" za nevím).
    final kcalStr = meal.kcal != null
        ? '  ·  ${l10n.t2cKcalShort(cisloVyzivy(meal.kcal!))}'
        : '';
    return InkWell(
      onTap: onTap,
      onLongPress: onDelete,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          children: [
            _MealAvatar(mealId: meal.id, name: meal.name),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Flexible(
                        child: Text(
                          meal.name,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: DT.font(
                            color: context.gb.text, fontSize: 15.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      if (meal.isFavorite) ...[
                        const SizedBox(width: 6),
                        Icon(Icons.star,
                            size: 15, color: context.gb.copper.accent,),
                      ],
                      // ⭐ T2-C (T1-34): položka z importu nese značku.
                      if (meal.source == 'import') ...[
                        const SizedBox(width: 6),
                        const ZImportuZnacka(),
                      ],
                      // ⭐ U5-2: makroživiny navržené AI, zatím nepotvrzené.
                      if (jeZdrojAi(meal.source)) ...[
                        const SizedBox(width: 6),
                        const ZAiZnacka(),
                      ],
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${desetinnaCarkaVTextuUi(context, '${meal.defaultPortionValue}')} '
                    '${meal.defaultPortionUnit}'
                    '$carbsStr$kcalStr',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: DT.font(fontSize: 12.5, color: context.gb.text2),
                  ),
                  // M289: Stats badge
                  if (stat != null) ...[
                    const SizedBox(height: 2),
                    _buildStatBadge(stat!, l10n),
                  ],
                ],
              ),
            ),
            const SizedBox(width: 8),
            Icon(Icons.chevron_right, size: 20, color: context.gb.text3),
          ],
        ),
      ),
    );
  }

  Widget _buildStatBadge(_MealStat s, AppLocalizations l10n) {
    final Color confColor;
    final String confIcon;
    final String confLabel;
    if (s.confidence == 'high') {
      confColor = SemanticColors.katalogJistotaVysoka;
      confIcon = '\uD83D\uDFE2';
      confLabel = l10n.mealsCatalogConfReliable;
    } else if (s.confidence == 'medium') {
      confColor = SemanticColors.katalogJistotaPriblizna;
      confIcon = '\uD83D\uDFE1';
      confLabel = l10n.mealsCatalogConfApproximate;
    } else if (s.occurrences > 0) {
      confColor = SemanticColors.katalogNoveJidlo;
      confIcon = '\u26AA';
      confLabel = l10n.mealsCatalogConfNewMeal;
    } else {
      confColor = SemanticColors.katalogBezVyskytu;
      confIcon = '\u26AA';
      confLabel = l10n.mealsCatalogConfNoData;
    }
    return Text(
      textOdznakuStatistiky(
        stitek: '$confIcon $confLabel',
        vyskyty: s.occurrences,
        prumerPrvniDavky: s.avgMidi,
        uspesnost: s.successRate,
        vyhodnoceno: s.evaluated,
        l10n: l10n,
        pizza: s.pizza,
        pizzaZdroj: s.pizzaSource,
      ),
      key: const Key('katalog_odznak_statistiky'),
      style: TextStyle(fontSize: 10, color: confColor),
    );
  }
}

/// M289: Stats per meal (from /api/v1/meals/stats).
class _MealStat {
  final int occurrences;

  /// MU03: počet vyhodnocených výskytů (`evaluated_count`).
  final int evaluated;

  /// MU03: úspěšné / vyhodnocené (0–1); `null` = nevyhodnoceno.
  final double? successRate;
  final String confidence;
  final double? avgMidi;
  final bool pizza;

  /// `declared` (zadal uživatel) · `detected` (naměřila appka) · `both`.
  /// Hodnota bez kontextu lže — stejný důvod jako u `rescue_events.carbs_source`.
  final String? pizzaSource;

  const _MealStat({
    required this.occurrences,
    required this.evaluated,
    this.successRate,
    required this.confidence,
    this.avgMidi,
    this.pizza = false,
    this.pizzaSource,
  });
}

/// Kulatý avatar jídla (styl „kontaktu"): foto pokud je nastavené (ČÁST 2),
/// jinak placeholder — obecná ikona jídla v barevném kolečku.
class _MealAvatar extends StatefulWidget {
  const _MealAvatar({required this.mealId, required this.name});
  final int mealId;
  final String name;

  @override
  State<_MealAvatar> createState() => _MealAvatarState();
}

class _MealAvatarState extends State<_MealAvatar> {
  String? _path;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant _MealAvatar oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.mealId != widget.mealId) _load();
  }

  Future<void> _load() async {
    final path = await FoodPhotoService.getPhotoPath(widget.mealId);
    if (mounted) setState(() => _path = path);
  }

  @override
  Widget build(BuildContext context) {
    const double d = 46;
    if (_path != null) {
      return Container(
        width: d,
        height: d,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          border: Border.all(color: context.gb.border2),
          image: DecorationImage(
            image: FileImage(File(_path!)),
            fit: BoxFit.cover,
          ),
        ),
      );
    }
    return Container(
      width: d,
      height: d,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [context.gb.copper.accentStrong, context.gb.copper.accentPress],
        ),
      ),
      alignment: Alignment.center,
      child: Icon(Icons.restaurant, size: 22, color: context.gb.copper.onAccent),
    );
  }
}
