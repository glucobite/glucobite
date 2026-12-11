import 'dart:async';
import 'dart:io';

import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/nutrition/puvod_ai_jidla.dart'; // U5-2
import 'package:mobile/core/services/food_photo_service.dart';
import 'package:mobile/core/services/meal_catalog_photo_sync_service.dart'; // 2026-09-23
import 'package:mobile/core/services/meal_event_photo_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/utils/localized_number.dart'; // FOOD01 / Q2i
import 'package:mobile/core/utils/vyskyty_jidla.dart'; // U2-3
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/models/delayed_absorption.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/delayed_absorption_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart'; // MU01 / Q11 (V2b-M1)
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/katalog_rozdil_dialog.dart'; // Q11 i)
import 'package:mobile/presentation/widgets/meal_occurrence_view.dart';
import 'package:mobile/presentation/widgets/nutrition_fields.dart'; // T2-C
import 'package:image_picker/image_picker.dart';

/// ⭐ MU01 / Q11 (V2b-M1): uložení úpravy položky katalogu — lokálně
/// A do trvalé fronty. Dřív jen lokálně: appka řekla „Uloženo", na server
/// nešlo nic a další pull vrátil starou hodnotu (knedlík 30 → 20 g ⇒
/// 1 ks: 2 U místo 3 U). Odeslání (`PUT /meals/{id}`) obstará sync, i když
/// je teď bez signálu; pull neodeslanou úpravu nepřepíše.
@visibleForTesting
Future<void> ulozitJidloKatalogu({
  required AppDatabase db,
  required int mealId,
  required MealsTableCompanion zmeny,
}) =>
    // ⭐ U5-2: AI položka s upravenou výživou ⇒ `source` `ai` → `manual`.
    ulozitUpravuJidlaKatalogu(db: db, mealId: mealId, zmeny: zmeny);

/// Katalog jídel (2026-06) — DETAIL jednoho jídla (ČÁST 1).
///
/// Otevírá se přes `Navigator.push(MaterialPageRoute(...))` klepnutím na řádek
/// v katalogu. Skládá se ze dvou karet:
///   (a) „Jídlo" — foto (klepnutí = přidat/změnit, ČÁST 2) + editovatelná
///       pole (název, výchozí porce, jednotka, sacharidy, typ/kategorie,
///       oblíbené). Stejná pole jako dialog v katalogu, jen čistá karta.
///   (b) „Historie" — minulé výskyty TOHOTO jídla (meal_events dle mealId /
///       názvu). Klepnutí na výskyt → [MealOccurrencePage] (sdílený widget).
class FoodDetailPage extends StatefulWidget {
  const FoodDetailPage({super.key, required this.mealId});

  /// Lokální id jídla v katalogu (`meals.id`).
  final int mealId;

  @override
  State<FoodDetailPage> createState() => _FoodDetailPageState();
}

class _FoodDetailPageState extends State<FoodDetailPage> {
  MealsTableData? _meal;
  String? _photoPath;
  bool _loading = true;

  // Editovatelná pole.
  final _nameCtrl = TextEditingController();
  final _portionCtrl = TextEditingController();
  final _unitCtrl = TextEditingController();
  final _carbsCtrl = TextEditingController();
  // ⭐ T2-C (T1-09): volitelná makra (prázdné = nevím, ⛔ do dávky ne).
  final _makra = MakraKontrolery();
  bool _isFavorite = false;
  int? _categoryId;
  bool _dirty = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _portionCtrl.dispose();
    _unitCtrl.dispose();
    _carbsCtrl.dispose();
    _makra.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final mealDao = getIt<AppDatabase>().mealDao;
    final meal = await mealDao.getById(widget.mealId);
    final photo = await FoodPhotoService.getPhotoPath(widget.mealId);
    if (!mounted) return;
    setState(() {
      _meal = meal;
      _photoPath = photo;
      if (meal != null) {
        _nameCtrl.text = meal.name;
        _portionCtrl.text = meal.defaultPortionValue.toString();
        _unitCtrl.text = meal.defaultPortionUnit;
        _carbsCtrl.text = meal.carbsGrams?.toString() ?? '';
        _makra.naplnit(meal); // T2-C
        _isFavorite = meal.isFavorite;
        _categoryId = meal.categoryId;
      }
      _loading = false;
    });
    await _zeptatNaRozdilSeServerem();
  }

  bool _rozdilZkontrolovan = false;

  /// ⭐ Q11 i) (V2b-M1): čeká u TÉTO položky rozdíl telefon × server
  /// z jednorázového porovnání? Zeptat se jednou za otevření detailu.
  Future<void> _zeptatNaRozdilSeServerem() async {
    if (_rozdilZkontrolovan || _meal == null || !mounted) return;
    _rozdilZkontrolovan = true;
    final rozhodnuto = await zeptatSeNaRozdilyKatalogu(
      context,
      jenJidlo: widget.mealId,
    );
    if (rozhodnuto && mounted) await _load();
  }

  void _markDirty() {
    // FOOD01: překreslit při KAŽDÉ změně — hláška u čísla a stav tlačítka
    // Uložit se musí přepočítat, ne jen při první úpravě.
    setState(() => _dirty = true);
  }

  /// FOOD01 (audit 2026-09-25): hláška u výchozí porce (povinná).
  String? get _porceChyba => chybaLokalizovanehoCisla(_portionCtrl.text);

  /// FOOD01: hláška u sacharidů (prázdné = „nevím" a 0 g jsou v pořádku,
  /// nesmysl ne).
  String? get _sacharidyChyba => chybaLokalizovanehoCisla(
        _carbsCtrl.text,
        prazdnePovoleno: true,
        nulaPovolena: true,
      );

  bool get _vstupyPlatne =>
      _porceChyba == null &&
      _sacharidyChyba == null &&
      _makra.hodnoty != null; // T2-C

  Future<void> _save() async {
    final l10n = AppLocalizations.of(context)!;
    final meal = _meal;
    if (meal == null) return;
    final name = _nameCtrl.text.trim();
    if (name.isEmpty) return;
    // FOOD01 / Q2i: čárka i tečka. Dřív `double.tryParse('0,5') ?? 1.0`
    // uložil místo 0,5 porce CELOU porci a „12,5 g" sacharidů jako „nevím".
    // ⛔ Neplatné číslo se neukládá (tlačítko je zašedlé, tohle je pojistka).
    if (!_vstupyPlatne) return;
    final portion = parseLocalizedPositive(_portionCtrl.text);
    if (portion == null) return;
    final unit = _unitCtrl.text.trim();
    final carbs = parseLocalizedNumber(_carbsCtrl.text, nulaPovolena: true);
    final makra = _makra.hodnoty; // T2-C
    if (makra == null) return;

    await ulozitJidloKatalogu(
      db: getIt<AppDatabase>(),
      mealId: meal.id,
      zmeny: MealsTableCompanion(
        name: Value(name),
        categoryId: Value(_categoryId),
        defaultPortionValue: Value(portion),
        defaultPortionUnit: Value(unit.isEmpty ? 'ks' : unit),
        isFavorite: Value(_isFavorite),
        carbsGrams: Value(carbs),
        kcal: Value(makra.kcal),
        proteinG: Value(makra.bilkoviny),
        fatG: Value(makra.tuky),
        fiberG: Value(makra.vlaknina),
        portionGrams: Value(makra.gramyPorce),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
    // Online ⇒ úprava odejde hned; offline počká ve frontě.
    if (getIt.isRegistered<SyncService>()) {
      unawaited(
        getIt<SyncService>().sync().then<void>(
              (_) {},
              onError: (Object e) => debugPrint('[FoodDetail] sync: $e'),
            ),
      );
    }
    if (!mounted) return;
    setState(() => _dirty = false);
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(l10n.saved),
          duration: const Duration(seconds: 2),
        ),
      );
    // Obnov lokální kopii, ať historie/název sedí.
    await _load();
  }

  Future<void> _changePhoto() async {
    final l10n = AppLocalizations.of(context)!;
    final action = await showModalBottomSheet<_PhotoAction>(
      context: context,
      backgroundColor: context.gb.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: Icon(Icons.photo_camera, color: context.gb.copper.accent),
              title: Text(
                l10n.foodDetailTakePhoto,
                style: TextStyle(color: context.gb.text),
              ),
              onTap: () => Navigator.pop(ctx, _PhotoAction.camera),
            ),
            ListTile(
              leading: Icon(Icons.photo_library, color: context.gb.copper.accent),
              title: Text(
                l10n.foodDetailFromGallery,
                style: TextStyle(color: context.gb.text),
              ),
              onTap: () => Navigator.pop(ctx, _PhotoAction.gallery),
            ),
            if (_photoPath != null)
              ListTile(
                leading: Icon(Icons.delete_outline, color: context.gb.bad),
                title: Text(
                  l10n.foodDetailRemovePhoto,
                  style: TextStyle(color: context.gb.bad),
                ),
                onTap: () => Navigator.pop(ctx, _PhotoAction.remove),
              ),
          ],
        ),
      ),
    );

    if (!mounted || action == null) return;

    if (action == _PhotoAction.remove) {
      await _removePhoto();
      return;
    }

    final source = action == _PhotoAction.camera
        ? ImageSource.camera
        : ImageSource.gallery;
    try {
      final path = await FoodPhotoService.pickAndSave(
        foodId: widget.mealId,
        source: source,
      );
      if (path != null) {
        // 2026-09-23: fotka katalogu se synchronizuje na server (přání
        // majitele). Jen ZAŘADÍ do fronty — nahraje ji příští sync, až bude
        // síť. ⛔ Neblokuje uložení fotky ani jídla; best-effort.
        await _enqueueCatalogPhotoUpload(path);
      }
      if (!mounted) return;
      if (path != null) {
        setState(() => _photoPath = path);
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(l10n.foodDetailPhotoError('$e')),
          backgroundColor: context.gb.bad,
        ),
      );
    }
  }

  Future<void> _removePhoto() async {
    await FoodPhotoService.removePhoto(widget.mealId);
    // 2026-09-23: odebrání se propíše i na server (fronta; příští sync).
    try {
      if (getIt.isRegistered<MealCatalogPhotoSyncService>()) {
        await getIt<MealCatalogPhotoSyncService>()
            .registerPendingDelete(localMealId: widget.mealId);
      }
    } catch (_) {
      // best-effort — lokální odebrání už proběhlo.
    }
    if (!mounted) return;
    setState(() => _photoPath = null);
  }

  /// 2026-09-23: zařadí novou fotku katalogu do fronty uploadu (sync ji
  /// nahraje, až bude síť). Best-effort — selhání fronty nesmí shodit UI.
  Future<void> _enqueueCatalogPhotoUpload(String path) async {
    try {
      if (getIt.isRegistered<MealCatalogPhotoSyncService>()) {
        await getIt<MealCatalogPhotoSyncService>().registerPendingUpload(
          localMealId: widget.mealId,
          path: path,
        );
      }
    } catch (_) {
      // best-effort — fotka je lokálně uložená, nahraje se po backfillu/později.
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(
          _meal?.name ?? l10n.mealDetailTitle,
          style: DT.title(color: context.gb.text, fontSize: 18),
        ),
        actions: [
          if (_dirty)
            TextButton(
              onPressed: _vstupyPlatne ? _save : null,
              child: Text(
                l10n.save,
                style: TextStyle(
                  color: context.gb.copper.accent,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _meal == null
              ? Center(
                  child: Text(
                    l10n.foodDetailNotFound,
                    style: TextStyle(color: context.gb.text2),
                  ),
                )
              : ListView(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                  children: [
                    _buildFoodCard(l10n),
                    const SizedBox(height: 16),
                    // Pizza efekt: ruční zadání + průhlednost (2026-08-07).
                    // Jen pro jídla, která existují i na serveru — deklarace
                    // žije tam (`meals.second_rise_*`), ne v lokální DB.
                    if (_meal!.serverId != null) ...[
                      _DelayedAbsorptionCard(mealServerId: _meal!.serverId!),
                      const SizedBox(height: 16),
                    ],
                    _HistoryCard(meal: _meal!),
                  ],
                ),
    );
  }

  Widget _buildFoodCard(AppLocalizations l10n) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: context.gb.surface,
        borderRadius: BorderRadius.circular(DT.rCard),
        border: Border.all(color: context.gb.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  l10n.foodDetailMealCardTitle,
                  style: TextStyle(
                    color: context.gb.text,
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              // ⭐ T2-C (T1-34): položka z importu nese značku.
              if (_meal?.source == 'import') const ZImportuZnacka(),
              // ⭐ U5-2: makroživiny navržené AI, zatím nepotvrzené.
              if (jeZdrojAi(_meal?.source)) const ZAiZnacka(),
            ],
          ),
          if (jeZdrojAi(_meal?.source)) ...[
            const SizedBox(height: 10),
            _aiPotvrzeni(l10n),
          ],
          const SizedBox(height: 14),
          // Foto (klepnutí = přidat/změnit).
          Center(
            child: GestureDetector(
              onTap: _changePhoto,
              onLongPress: _photoPath != null ? _removePhoto : null,
              child: _PhotoCircle(path: _photoPath, diameter: 104),
            ),
          ),
          const SizedBox(height: 6),
          Center(
            child: Text(
              _photoPath == null
                  ? l10n.foodDetailPhotoTapToAdd
                  : l10n.foodDetailPhotoTapToChange,
              style: TextStyle(color: context.gb.text3, fontSize: 12),
            ),
          ),
          const SizedBox(height: 18),
          _field(
            controller: _nameCtrl,
            label: l10n.mealsCatalogName,
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                flex: 2,
                child: _field(
                  controller: _portionCtrl,
                  label: l10n.mealsCatalogDefaultPortion,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  errorText: _porceChyba,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _field(
                  controller: _unitCtrl,
                  label: l10n.mealsCatalogUnit,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          _field(
            controller: _carbsCtrl,
            label: l10n.mealsCatalogCarbsLabel,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            errorText: _sacharidyChyba,
          ),
          const SizedBox(height: 16),
          // ⭐ T2-C (T1-09): volitelná makra — ⛔ do dávky nevstupují.
          MakraFormular(kontrolery: _makra, onChanged: _markDirty),
          const SizedBox(height: 12),
          // Typ / kategorie.
          _CategorySelector(
            selectedId: _categoryId,
            onChanged: (id) {
              setState(() => _categoryId = id);
              _markDirty();
            },
          ),
          const SizedBox(height: 4),
          // U5-2 (12. 10. 2026): vlastní průhledný Material — barevná karta
          // jinak schová odezvu klepnutí (assert Flutteru „ListTile background
          // color or ink splashes may be invisible", poprvé viděn ve widget
          // testu detailu).
          Material(
            type: MaterialType.transparency,
            child: SwitchListTile(
              title: Text(
                l10n.favorites,
                style: TextStyle(color: context.gb.text),
              ),
              value: _isFavorite,
              activeThumbColor: context.gb.copper.accent,
              onChanged: (v) {
                setState(() => _isFavorite = v);
                _markDirty();
              },
              contentPadding: EdgeInsets.zero,
            ),
          ),
          if (_dirty) ...[
            const SizedBox(height: 8),
            FilledButton.icon(
              key: const Key('food_detail_save'),
              onPressed: _vstupyPlatne ? _save : null,
              icon: const Icon(Icons.check),
              label: Text(l10n.save),
              style: FilledButton.styleFrom(
                backgroundColor: context.gb.copper.accent,
                foregroundColor: context.gb.copper.onAccent,
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// ⭐ U5-2 (rozhodnutí majitele 11. 10. 2026, 2 + 9): pruh „makroživiny
  /// od AI" + tlačítko „Potvrdit hodnoty". Potvrzuje ULOŽENÉ hodnoty ⇒
  /// s neuloženými změnami je zašedlé a řekne proč (DK11).
  Widget _aiPotvrzeni(AppLocalizations l10n) {
    return Container(
      key: const Key('u5_ai_pruh_detail'),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: context.gb.warn.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(DT.rCard),
        border: Border.all(color: context.gb.warn.withValues(alpha: 0.5)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            l10n.u5AiBadgeLong,
            style: DT.font(color: context.gb.text, fontSize: 13.5, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 4),
          Text(
            l10n.u5AiDetailHint,
            style: DT.font(fontSize: 12.5, color: context.gb.text2),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const Key('u5_potvrdit_hodnoty'),
            onPressed: _dirty ? null : _potvrditHodnotyAi,
            icon: const Icon(Icons.fact_check_outlined),
            label: Text(l10n.u5ConfirmValues),
          ),
          if (_dirty) ...[
            const SizedBox(height: 4),
            Text(
              l10n.u5ConfirmSaveFirst,
              key: const Key('u5_potvrdit_nejdriv_ulozit'),
              style: DT.font(fontSize: 12, color: context.gb.text2),
            ),
          ],
        ],
      ),
    );
  }

  Future<void> _potvrditHodnotyAi() async {
    final l10n = AppLocalizations.of(context)!;
    final ano = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('u5_potvrdit_dialog'),
        title: Text(l10n.u5ConfirmValuesTitle),
        content: Text(l10n.u5ConfirmValuesBody),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(MaterialLocalizations.of(ctx).cancelButtonLabel),
          ),
          FilledButton(
            key: const Key('u5_potvrdit_ano'),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(l10n.u5ConfirmValuesYes),
          ),
        ],
      ),
    );
    if (ano != true || !mounted) return;
    final zapsano = await potvrditHodnotyAi(
      db: getIt<AppDatabase>(),
      mealId: widget.mealId,
    );
    if (!zapsano) return;
    // Online ⇒ potvrzení odejde hned; offline počká ve frontě.
    if (getIt.isRegistered<SyncService>()) {
      unawaited(
        getIt<SyncService>().sync().then<void>(
              (_) {},
              onError: (Object e) => debugPrint('[FoodDetail] sync: $e'),
            ),
      );
    }
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(l10n.u5ConfirmValuesDone),
          duration: const Duration(seconds: 2),
        ),
      );
    await _load();
  }

  Widget _field({
    required TextEditingController controller,
    required String label,
    TextInputType? keyboardType,
    String? errorText,
  }) {
    return TextField(
      controller: controller,
      keyboardType: keyboardType,
      style: TextStyle(color: context.gb.text),
      onChanged: (_) => _markDirty(),
      decoration: InputDecoration(
        labelText: label,
        errorText: errorText, // FOOD01
        labelStyle: TextStyle(color: context.gb.text2),
        border: const OutlineInputBorder(),
        enabledBorder: OutlineInputBorder(
          borderSide: BorderSide(color: context.gb.border2),
        ),
        focusedBorder: OutlineInputBorder(
          borderSide: BorderSide(color: context.gb.copper.accent),
        ),
        isDense: true,
      ),
    );
  }
}

/// ═══════════════════════════════════════════════════════════════════════
/// PIZZA EFEKT (druhý vzestup) — RUČNÍ ZADÁNÍ + PRŮHLEDNOST (2026-08-07)
///
/// Proč to tu je: automatická detekce potřebuje ≥3 vyhodnocené záznamy NA
/// JEDNO jídlo. Kdo má pizzu rozepsanou po pizzeriích, ten se toho prahu
/// nedočká — a hlavně se nikdy nedozví, PROČ mu appka nic nenabízí. Karta
/// dělá obojí: nechá uživatele zapsat, co ví, a ukáže, kolik dat chybí.
///
/// ⛔ Ruční zadání NEMĚNÍ VÝŠI doporučené dávky. Spouští jen připomínku.
///    Jednotky druhé dávky pocházejí výhradně z naměřených dat.
///
/// „Bavení se" s měřením:
///   • data ještě nedorostla  → platí uživatel, appka funguje HNED
///   • data souhlasí          → appka to POTVRDÍ („váš odhad sedí")
///   • data se rozejdou       → appka to OZNÁMÍ a nechá rozhodnout uživatele.
///                              NIKDY nepřepíše potichu (mohl se změnit jeho
///                              zvyk NEBO receptura pizzerie — obojí legitimní)
/// ═══════════════════════════════════════════════════════════════════════
class _DelayedAbsorptionCard extends StatefulWidget {
  const _DelayedAbsorptionCard({required this.mealServerId});

  /// `meals.id` na SERVERU (ne lokální Drift id).
  final int mealServerId;

  @override
  State<_DelayedAbsorptionCard> createState() => _DelayedAbsorptionCardState();
}

class _DelayedAbsorptionCardState extends State<_DelayedAbsorptionCard> {
  late final DelayedAbsorptionApiClient _api = DelayedAbsorptionApiClient(
    dio: getIt<ApiClient>().dio,
  );

  DelayedAbsorptionInfo? _view;
  bool _loading = true;
  bool _saving = false;
  bool _failed = false;

  final _delayCtrl = TextEditingController();
  bool _hasSecondRise = false;
  bool _editing = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _delayCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final v = await _api.get(widget.mealServerId);
      if (!mounted) return;
      setState(() {
        _view = v;
        _failed = false;
        _loading = false;
        _syncControllers(v);
      });
    } catch (_) {
      if (!mounted) return;
      // Offline / starší server: kartu jen skryjeme. Rozhodně tu nesmí
      // viset chybová hláška u jídla, se kterým jinak jde pracovat.
      setState(() {
        _failed = true;
        _loading = false;
      });
    }
  }

  void _syncControllers(DelayedAbsorptionInfo v) {
    _hasSecondRise = v.declared?.hasSecondRise ?? v.detected;
    final delay = v.declared?.delayMin ?? v.suggestedDelayMin;
    _delayCtrl.text = delay?.toString() ?? '';
  }

  Future<void> _save({
    required bool? hasSecondRise,
    int? delayMin,
    bool acknowledge = false,
  }) async {
    final l10n = AppLocalizations.of(context)!;
    setState(() => _saving = true);
    try {
      final v = await _api.set(
        widget.mealServerId,
        hasSecondRise: hasSecondRise,
        delayMin: delayMin,
        acknowledgeMeasurement: acknowledge,
      );
      if (!mounted) return;
      setState(() {
        _view = v;
        _saving = false;
        _editing = false;
        _syncControllers(v);
      });
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(
          content: Text(l10n.pizzaEffectSaved),
          duration: const Duration(seconds: 2),
        ),);
    } catch (_) {
      if (!mounted) return;
      setState(() => _saving = false);
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(
          content: Text(l10n.pizzaEffectSaveError),
          backgroundColor: context.gb.bad,
        ),);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_failed) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final v = _view;

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: context.gb.surface,
        borderRadius: BorderRadius.circular(DT.rCard),
        border: Border.all(color: context.gb.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              const Text('🍕', style: TextStyle(fontSize: 18)),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  l10n.pizzaEffectSectionTitle,
                  style: TextStyle(
                    color: context.gb.text,
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              if (v != null && v.detected) _sourceChip(l10n, v),
            ],
          ),
          const SizedBox(height: 10),
          if (_loading)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 12),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (v != null) ...[
            // ── „Bavení se" mezi zadáním a měřením ────────────────────────
            if (_conversation(l10n, v) case final Widget box) box,
            // ── PRŮHLEDNOST: proč appka (ne)mluví ─────────────────────────
            const SizedBox(height: 10),
            Text(
              _transparencyText(l10n, v),
              style: TextStyle(color: context.gb.text2, fontSize: 12, height: 1.4),
            ),
            const SizedBox(height: 12),
            // ── Ruční zadání ──────────────────────────────────────────────
            SwitchListTile(
              title: Text(
                l10n.pizzaEffectSwitch,
                style: TextStyle(color: context.gb.text, fontSize: 14),
              ),
              subtitle: !v.hasDeclaration && !_editing
                  ? Text(
                      l10n.pizzaEffectNotSet,
                      style: TextStyle(color: context.gb.text3, fontSize: 12),
                    )
                  : null,
              value: _hasSecondRise,
              activeThumbColor: context.gb.copper.accent,
              onChanged: _saving
                  ? null
                  : (val) => setState(() {
                        _hasSecondRise = val;
                        _editing = true;
                      }),
              contentPadding: EdgeInsets.zero,
            ),
            if (_hasSecondRise) ...[
              const SizedBox(height: 4),
              TextField(
                controller: _delayCtrl,
                keyboardType: TextInputType.number,
                style: TextStyle(color: context.gb.text),
                onChanged: (_) => setState(() => _editing = true),
                decoration: InputDecoration(
                  labelText: l10n.pizzaEffectDelayLabel,
                  hintText: l10n.pizzaEffectDelayHint,
                  labelStyle: TextStyle(color: context.gb.text2),
                  hintStyle: TextStyle(color: context.gb.text3),
                  border: const OutlineInputBorder(),
                  enabledBorder: OutlineInputBorder(
                    borderSide: BorderSide(color: context.gb.border2),
                  ),
                  focusedBorder: OutlineInputBorder(
                    borderSide: BorderSide(color: context.gb.copper.accent),
                  ),
                  isDense: true,
                ),
              ),
            ],
            const SizedBox(height: 8),
            Text(
              l10n.pizzaEffectIntro,
              style: TextStyle(color: context.gb.text3, fontSize: 11, height: 1.4),
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                if (v.hasDeclaration)
                  TextButton(
                    onPressed: _saving
                        ? null
                        : () => _save(hasSecondRise: null),
                    child: Text(
                      l10n.pizzaEffectClear,
                      style: TextStyle(color: context.gb.text2),
                    ),
                  ),
                const Spacer(),
                if (_editing)
                  FilledButton.icon(
                    onPressed: _saving ? null : _saveEdit,
                    icon: const Icon(Icons.check),
                    label: Text(l10n.save),
                    style: FilledButton.styleFrom(
                      backgroundColor: context.gb.copper.accent,
                      foregroundColor: context.gb.copper.onAccent,
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  void _saveEdit() {
    final delay = int.tryParse(_delayCtrl.text.trim());
    _save(
      hasSecondRise: _hasSecondRise,
      delayMin: _hasSecondRise ? delay : null,
    );
  }

  /// Odkud údaj pochází. Musí být vidět všude, kde se pizza efekt zobrazuje.
  Widget _sourceChip(AppLocalizations l10n, DelayedAbsorptionInfo v) {
    final label = _sourceLabel(l10n, v.source);
    if (label == null) return const SizedBox.shrink();
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: context.gb.copper.accentTint,
        borderRadius: BorderRadius.circular(DT.rPill),
        border: Border.all(color: context.gb.copper.accent.withValues(alpha: 0.5)),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: context.gb.copper.accentStrong,
          fontSize: 10.5,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }

  static String? _sourceLabel(AppLocalizations l10n, String? source) {
    switch (source) {
      case DelayedAbsorptionSource.declared:
        return l10n.pizzaEffectSourceDeclared;
      case DelayedAbsorptionSource.detected:
        return l10n.pizzaEffectSourceDetected;
      case DelayedAbsorptionSource.both:
        return l10n.pizzaEffectSourceBoth;
      default:
        return null;
    }
  }

  /// Potvrzení při shodě · hlášení rozporu s možností rozhodnout.
  ///
  /// ⚠️ Rozpor se NIKDY neřeší tichým přepsáním — uživateli se nabídnou obě
  /// možnosti a dokud si nevybere, platí ta jeho.
  Widget? _conversation(AppLocalizations l10n, DelayedAbsorptionInfo v) {
    final declaredDelay = v.declared?.delayMin;
    final measuredDelay = v.measured?.delayMin;

    switch (v.status) {
      case DelayedAbsorptionStatus.agreement:
        if (measuredDelay == null) return null;
        return _noteBox(
          color: context.gb.good,
          icon: Icons.check_circle_outline,
          text: l10n.pizzaEffectAgreement(measuredDelay),
        );

      case DelayedAbsorptionStatus.declaredOnly:
        return _noteBox(
          color: context.gb.info,
          icon: Icons.info_outline,
          text: l10n.pizzaEffectDeclaredOnly,
        );

      case DelayedAbsorptionStatus.conflictTiming:
        return _noteBox(
          color: context.gb.warn,
          icon: Icons.compare_arrows,
          text: (declaredDelay != null && measuredDelay != null)
              ? l10n.pizzaEffectConflictTiming(declaredDelay, measuredDelay)
              : l10n.pizzaEffectConflictAppMisses,
          actions: _conflictActions(l10n, v, measuredDelay),
        );

      case DelayedAbsorptionStatus.conflictPresence:
        return _noteBox(
          color: context.gb.warn,
          icon: Icons.compare_arrows,
          text: (v.measured?.detected ?? false)
              ? l10n.pizzaEffectConflictAppSees
              : l10n.pizzaEffectConflictAppMisses,
          actions: _conflictActions(l10n, v, measuredDelay),
        );

      default:
        return null;
    }
  }

  /// „Nechat moje" vs. „Přijmout naměřené".
  ///
  /// Tlačítka mizí, jakmile se uživatel jednou vyjádřil ([needsUserDecision]
  /// je pak `false`) — rozpor zůstane vidět, ale přestane otravovat. Když se
  /// MĚŘENÍ pohne, je to nová informace a appka se zeptá znovu.
  List<Widget>? _conflictActions(
    AppLocalizations l10n,
    DelayedAbsorptionInfo v,
    int? measuredDelay,
  ) {
    if (!v.needsUserDecision) return null;
    return [
      TextButton(
        onPressed: _saving
            ? null
            : () => _save(
                  hasSecondRise: v.declared?.hasSecondRise,
                  delayMin: v.declared?.delayMin,
                  acknowledge: true,
                ),
        child: Text(
          l10n.pizzaEffectKeepMine,
          style: TextStyle(color: context.gb.text2),
        ),
      ),
      const SizedBox(width: 4),
      FilledButton(
        onPressed: _saving
            ? null
            : () => _save(
                  hasSecondRise: v.measured?.detected ?? false,
                  delayMin: measuredDelay,
                  acknowledge: true,
                ),
        style: FilledButton.styleFrom(
          backgroundColor: context.gb.copper.accent,
          foregroundColor: context.gb.copper.onAccent,
          visualDensity: VisualDensity.compact,
        ),
        child: Text(l10n.pizzaEffectAcceptMeasured),
      ),
    ];
  }

  /// Věta, která říká PROČ appka mlčí (nebo proč mluví).
  String _transparencyText(AppLocalizations l10n, DelayedAbsorptionInfo v) {
    final t = v.transparency;
    if ((v.measured?.detected ?? false) && v.measured?.frequency != null) {
      return l10n.pizzaEffectTransparencyDetected(v.measured!.frequency!);
    }
    if (t.protocolsNeeded > 0) {
      return l10n.pizzaEffectTransparencyFewRecords(
        t.protocolCount,
        t.minProtocols,
      );
    }
    return l10n.pizzaEffectTransparencyPattern(
      t.protocolCount,
      t.protocolsWithSecondDose,
      t.occurrencesNeeded,
    );
  }

  Widget _noteBox({
    required Color color,
    required IconData icon,
    required String text,
    List<Widget>? actions,
  }) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(10),
      margin: const EdgeInsets.only(bottom: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.14),
        border: Border.all(color: color.withValues(alpha: 0.55)),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, size: 16, color: color),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  text,
                  style: TextStyle(
                    color: context.gb.text,
                    fontSize: 12,
                    height: 1.4,
                  ),
                ),
              ),
            ],
          ),
          if (actions != null) ...[
            const SizedBox(height: 6),
            Row(mainAxisAlignment: MainAxisAlignment.end, children: actions),
          ],
        ],
      ),
    );
  }
}

/// Kulatý avatar/foto. Foto pokud je, jinak placeholder (ikona jídla
/// v barevném kolečku — jako iniciálový avatar kontaktu).
class _PhotoCircle extends StatelessWidget {
  const _PhotoCircle({required this.path, this.diameter = 48});
  final String? path;
  final double diameter;

  @override
  Widget build(BuildContext context) {
    if (path != null) {
      return Container(
        width: diameter,
        height: diameter,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          border: Border.all(color: context.gb.border2),
          image: DecorationImage(
            image: FileImage(File(path!)),
            fit: BoxFit.cover,
          ),
        ),
      );
    }
    return Container(
      width: diameter,
      height: diameter,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [context.gb.copper.accentStrong, context.gb.copper.accentPress],
        ),
      ),
      alignment: Alignment.center,
      child: Icon(
        Icons.restaurant,
        size: diameter * 0.42,
        color: context.gb.copper.onAccent,
      ),
    );
  }
}

/// Výběr kategorie (typ jídla) jako ChoiceChip wrap.
class _CategorySelector extends StatelessWidget {
  const _CategorySelector({required this.selectedId, required this.onChanged});
  final int? selectedId;
  final ValueChanged<int?> onChanged;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final categoryDao = getIt<AppDatabase>().mealCategoryDao;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          l10n.foodDetailType,
          style: TextStyle(color: context.gb.text2, fontSize: 13),
        ),
        const SizedBox(height: 6),
        StreamBuilder<List<MealCategoriesTableData>>(
          stream: categoryDao.watchAll(),
          builder: (ctx, snap) {
            final cats = snap.data ?? [];
            if (cats.isEmpty) {
              // „Den 1": holé „Žádné kategorie" vypadalo jako chyba appky.
              // Řekni, odkud se vezmou, a že jídlo jde uložit i bez nich.
              return Text(
                AppLocalizations.of(ctx)!.day1NoCategoriesHint,
                style: TextStyle(color: context.gb.text3, fontSize: 12),
              );
            }
            return Wrap(
              spacing: 6,
              runSpacing: 6,
              children: cats
                  .map(
                    (cat) => ChoiceChip(
                      label: Text(
                        '${cat.icon} ${cat.name}',
                        style: const TextStyle(fontSize: 12),
                      ),
                      selected: selectedId == cat.id,
                      onSelected: (sel) => onChanged(sel ? cat.id : null),
                    ),
                  )
                  .toList(),
            );
          },
        ),
      ],
    );
  }
}

/// Karta „Historie" — výskyty tohoto jídla z meal_events.
class _HistoryCard extends StatefulWidget {
  const _HistoryCard({required this.meal});
  final MealsTableData meal;

  @override
  State<_HistoryCard> createState() => _HistoryCardState();
}

class _HistoryCardState extends State<_HistoryCard> {
  late Future<List<VyskytJidla>> _future;

  @override
  void initState() {
    super.initState();
    _future = _loadOccurrences();
  }

  /// Načte výskyty TOHOTO jídla. DAO nemá filtr dle mealId, takže vezmeme
  /// poslední záznamy a vyfiltrujeme je lokálně jedním sdíleným pravidlem
  /// [jeVyskytemJidla] (⭐ U2-3: dřív `mealId == id || stejný název` ⇒
  /// staré řádky se serverovým id a jiná jídla stejného jména se ukázala
  /// jako výskyty tohoto). Nesaháme tím do sdílených DAO/DB souborů.
  /// ⭐ F1-3 (majitel 7. 10. „b"): za výskyty podle id i záznamy se stejným
  /// názvem (např. dřívější skeny téže potraviny = jiné položky katalogu),
  /// označené štítkem „podle názvu".
  Future<List<VyskytJidla>> _loadOccurrences() async {
    final dao = getIt<AppDatabase>().mealEventDao;
    final recent = await dao.getRecent(limit: 500);
    return vyskytyJidlaVcetneNazvu(
      recent,
      localMealId: widget.meal.id,
      serverMealId: widget.meal.serverId,
      nazevJidla: widget.meal.name,
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: context.gb.surface,
        borderRadius: BorderRadius.circular(DT.rCard),
        border: Border.all(color: context.gb.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            l10n.historyTitle,
            style: TextStyle(
              color: context.gb.text,
              fontSize: 16,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            l10n.foodDetailHistorySubtitle,
            style: TextStyle(color: context.gb.text3, fontSize: 12),
          ),
          const SizedBox(height: 12),
          FutureBuilder<List<VyskytJidla>>(
            future: _future,
            builder: (context, snap) {
              if (snap.connectionState != ConnectionState.done) {
                return const Padding(
                  padding: EdgeInsets.symmetric(vertical: 20),
                  child: Center(child: CircularProgressIndicator()),
                );
              }
              final occ = snap.data ?? [];
              if (occ.isEmpty) {
                return Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  child: Text(
                    l10n.foodDetailNoOccurrences,
                    style: TextStyle(color: context.gb.text3, fontSize: 13),
                  ),
                );
              }
              return Column(
                children: [
                  for (var i = 0; i < occ.length; i++) ...[
                    if (i > 0)
                      Divider(height: 1, color: context.gb.border),
                    _OccurrenceRow(
                      occurrence: occ[i].zaznam,
                      jenPodleNazvu: occ[i].jenPodleNazvu,
                    ),
                  ],
                  // ⭐ F1-3: vysvětlení štítku „podle názvu".
                  if (occ.any((v) => v.jenPodleNazvu))
                    Padding(
                      key: const Key('historie_jidla_podle_nazvu_vysvetleni'),
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(
                        l10n.historieJidlaPodleNazvuVysvetleni,
                        style: TextStyle(color: context.gb.text3, fontSize: 12),
                      ),
                    ),
                ],
              );
            },
          ),
        ],
      ),
    );
  }
}

class _OccurrenceRow extends StatelessWidget {
  const _OccurrenceRow({
    required this.occurrence,
    this.jenPodleNazvu = false,
  });
  final MealEventRow occurrence;

  /// ⭐ F1-3: výskyt přiřazený JEN shodou názvu ⇒ štítek „podle názvu".
  final bool jenPodleNazvu;

  @override
  Widget build(BuildContext context) {
    final t = occurrence.eventTime.isUtc
        ? occurrence.eventTime.toLocal()
        : occurrence.eventTime;
    final dateStr = '${t.day}.${t.month}.${t.year}';
    final timeStr =
        '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
    return InkWell(
      onTap: () {
        Navigator.push(
          context,
          MaterialPageRoute<void>(
            builder: (_) => MealOccurrencePage(occurrence: occurrence),
          ),
        );
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Row(
          children: [
            // V5 (audit 2026-07): má-li tento výskyt serverovou fotku v cache,
            // ukaž miniaturu; jinak zůstává původní ikona hodin.
            _OccurrenceLeading(occurrence: occurrence),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '$dateStr  $timeStr',
                    style: TextStyle(
                      color: context.gb.text,
                      fontSize: 14,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${desetinnaCarkaVTextuUi(context, '${occurrence.portionValue}')} '
                    '${occurrence.portionUnit}'
                    '${occurrence.note != null && occurrence.note!.isNotEmpty ? "  ·  ${occurrence.note}" : ""}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: context.gb.text2, fontSize: 12),
                  ),
                ],
              ),
            ),
            if (jenPodleNazvu)
              Container(
                key: const Key('stitek_podle_nazvu'),
                margin: const EdgeInsets.only(right: 6),
                padding:
                    const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: context.gb.border,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  AppLocalizations.of(context)!.historieJidlaPodleNazvu,
                  style: TextStyle(color: context.gb.text2, fontSize: 11),
                ),
              ),
            Icon(Icons.chevron_right, size: 20, color: context.gb.text3),
          ],
        ),
      ),
    );
  }
}

/// V5 (audit 2026-07): leading v řádku historie — miniatura serverové fotky
/// tohoto výskytu (dle serverId), jinak původní ikona hodin. Fallback na ikonu
/// je bezpečný i offline / než se fotka stáhne při syncu.
class _OccurrenceLeading extends StatelessWidget {
  const _OccurrenceLeading({required this.occurrence});
  final MealEventRow occurrence;

  @override
  Widget build(BuildContext context) {
    final sid = occurrence.serverId;
    if (sid == null) {
      return Icon(Icons.schedule, size: 18, color: context.gb.copper.accent);
    }
    return FutureBuilder<String?>(
      future: MealEventPhotoService.getPhotoPath(sid),
      builder: (ctx, snap) {
        final path = snap.data;
        if (path == null) {
          return Icon(Icons.schedule, size: 18, color: context.gb.copper.accent);
        }
        return ClipRRect(
          borderRadius: BorderRadius.circular(8),
          child: Image.file(
            File(path),
            width: 40,
            height: 40,
            fit: BoxFit.cover,
          ),
        );
      },
    );
  }
}

/// Volba ze sheetu pro foto (ČÁST 2).
enum _PhotoAction { camera, gallery, remove }
