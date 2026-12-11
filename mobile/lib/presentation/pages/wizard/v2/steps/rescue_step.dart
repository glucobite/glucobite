import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/utils/localized_number.dart'; // DK11 kolo 3
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/domain/entities/rescue_item.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

/// D6 — „Čím léčíte hypoglykémii" (přidáno 2026-08-26).
///
/// PROČ VE WIZARDU: hypoglykémie je jediná situace, kdy se v aplikaci počítají
/// vteřiny. Když má člověk katalog nastavený PŘEDEM, je záznam léčby na dvě
/// klepnutí; když ne, luští v hypoglykémii formulář. Nastavovat se to musí
/// v klidu — přesně tady.
///
/// ⛔ **Gramy z léčby hypoglykémie NEVSTUPUJÍ do výpočtu doporučené dávky ani
/// do COB.** Je to vědomé klinické rozhodnutí (rebound smyčka + dvojí
/// započtení se změřenou glykémií), viz
/// `docs/DESIGN-lecba-hypoglykemie-2026-08-05.md`. Tenhle krok jen PLNÍ
/// katalog — do žádného výpočtu nesahá a sahat nesmí.
///
/// ⚠️ **Gramáže se nehádají.** Návrhy chodí ze serveru
/// ([RescueCatalogService.suggestions]); položka bez doložené gramáže se uloží
/// s prázdným polem a aplikace si o číslo řekne. Nikdy nedosazujeme odhad.
///
/// Fail-safe: krok je nepovinný, nic neblokuje, a když katalogová služba není
/// k dispozici (starší DI), krok se vůbec nezobrazí ([showFor]).
class RescueStep extends WizardStep {
  const RescueStep();

  @override
  String get id => 'rescue';

  @override
  bool get optional => true;

  @override
  bool showFor(WizardStepContext ctx) => ctx.hasRescueCatalog;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2RescueTitle;

  @override
  Widget build(BuildContext context) => const _RescueStepBody();
}

class _RescueStepBody extends StatefulWidget {
  const _RescueStepBody();

  @override
  State<_RescueStepBody> createState() => _RescueStepBodyState();
}

class _RescueStepBodyState extends State<_RescueStepBody> {
  List<RescueItem> _items = const [];
  List<RescueItem> _suggestions = const [];
  bool _loading = true;

  RescueCatalogService? get _catalog =>
      getIt.isRegistered<RescueCatalogService>()
          ? getIt<RescueCatalogService>()
          : null;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  /// Nejdřív cache (okamžitě), pak refresh ze serveru. Vše fail-open — offline
  /// znamená „bez návrhů", ne rozbitý krok.
  Future<void> _load() async {
    final catalog = _catalog;
    if (catalog == null) {
      if (mounted) setState(() => _loading = false);
      return;
    }
    await _readCache(catalog);
    if (mounted) setState(() => _loading = false);
    await catalog.refresh(force: true);
    if (!mounted) return;
    await _readCache(catalog);
    if (mounted) setState(() {});
  }

  Future<void> _readCache(RescueCatalogService catalog) async {
    final items = await catalog.items();
    final suggestions = await catalog.suggestions();
    final ownKeys = items.map((i) => i.itemKey).toSet();
    if (!mounted) return;
    _items = items;
    // Návrh, který uživatel už má, se znovu nenabízí.
    _suggestions =
        suggestions.where((s) => !ownKeys.contains(s.itemKey)).toList();
  }

  /// Přidání/úprava jedné položky. „Výchozí je jen jedna" řeší služba
  /// ([RescueCatalogService.save]) stejně jako server — tady se to neduplikuje.
  Future<void> _addOrEdit(RescueItem draft) async {
    final result = await showModalBottomSheet<RescueItem>(
      context: context,
      isScrollControlled: true,
      builder: (_) => _RescueQuickEditor(item: draft),
    );
    if (result == null) return;
    final next = [..._items];
    final idx = next.indexWhere((i) => i.itemKey == result.itemKey);
    if (idx >= 0) {
      next[idx] = result;
    } else {
      next.add(result);
    }
    setState(() => _items = next);
    await _catalog?.save(next);
    final catalog = _catalog;
    if (catalog != null) {
      await _readCache(catalog);
      if (mounted) setState(() {});
    }
  }

  /// Nová vlastní položka. Klíč = stabilní identita (upsert na serveru), proto
  /// se odvozuje od času vzniku a nikdy se nemění — nikdy ne od textu.
  RescueItem _blankItem() => RescueItem(
        itemKey: 'custom_${DateTime.now().microsecondsSinceEpoch}',
        name: '',
        isDefault: _items.isEmpty,
      );

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2RescueTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2RescueHow),
        const SizedBox(height: 12),
        // ⛔ Bezpečnostní věta, která se NESMÍ ztratit: rescue sacharidy do
        // dávky nevstupují.
        WizardDoDontCard(dontItems: [l10n.wizardV2RescueWarn]),
        const SizedBox(height: 12),
        if (_loading)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: LinearProgressIndicator(),
          )
        else ...[
          Text(l10n.rescueMyItemsLabel, style: textTheme.titleSmall),
          const SizedBox(height: 4),
          if (_items.isEmpty)
            Text(l10n.rescueItemsEmpty, style: textTheme.bodySmall)
          else
            for (final item in _items) _itemTile(context, l10n, item),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: () => unawaited(_addOrEdit(_blankItem())),
            icon: const Icon(Icons.add),
            label: Text(l10n.rescueAddCustom),
          ),
          if (_suggestions.isNotEmpty) ...[
            const SizedBox(height: 16),
            Text(l10n.rescueSuggestionsLabel, style: textTheme.titleSmall),
            const SizedBox(height: 4),
            for (final s in _suggestions) _suggestionTile(context, l10n, s),
          ] else if (_items.isEmpty) ...[
            const SizedBox(height: 8),
            Text(l10n.wizardV2RescueUnavailable, style: textTheme.bodySmall),
          ],
        ],
        const SizedBox(height: 12),
        Text(l10n.wizardV2RescueOptional, style: textTheme.bodySmall),
      ],
    );
  }

  Widget _itemTile(
    BuildContext context,
    AppLocalizations l10n,
    RescueItem item,
  ) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      elevation: 0,
      margin: const EdgeInsets.symmetric(vertical: 3),
      color: scheme.surfaceContainerHighest,
      child: ListTile(
        dense: true,
        leading: Icon(Icons.check_circle, color: scheme.primary),
        title: Text(item.name.isEmpty ? item.unitLabel : item.name),
        subtitle: Text(
          item.hasGrams
              // ⚠️ Gramáž bez potvrzení uživatele je jen NÁVRH — musí to být
              // vidět, aby se z návrhu nestalo „ověřené číslo".
              ? '${l10n.rescuePerUnit(desetinnaCarkaVTextuUi(context, _fmtGrams(item.gramsPerUnit!)), item.unitLabel)}'
                  '${item.gramsVerified ? '' : ' · ${l10n.rescueItemGramsUnverified}'}'
              : l10n.rescueGramsUnknown,
          style: TextStyle(
            color: item.hasGrams ? null : Theme.of(context).colorScheme.error,
          ),
        ),
        trailing: const Icon(Icons.edit_outlined),
        onTap: () => unawaited(_addOrEdit(item)),
      ),
    );
  }

  Widget _suggestionTile(
    BuildContext context,
    AppLocalizations l10n,
    RescueItem suggestion,
  ) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      elevation: 0,
      margin: const EdgeInsets.symmetric(vertical: 3),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: scheme.outline),
      ),
      child: ListTile(
        dense: true,
        title: Text(suggestion.name),
        subtitle: Text(
          suggestion.hasGrams
              ? l10n.rescuePerUnit(
                  desetinnaCarkaVTextuUi(context, _fmtGrams(suggestion.gramsPerUnit!)),
                  suggestion.unitLabel,
                )
              : l10n.rescueGramsUnknown,
        ),
        trailing: Icon(Icons.add_circle_outline, color: scheme.primary),
        onTap: () => unawaited(
          // Když je katalog prázdný, první přidaná položka je rovnou výchozí
          // (= předvybraná v dialogu léčby).
          _addOrEdit(suggestion.copyWith(isDefault: _items.isEmpty)),
        ),
      ),
    );
  }
}

String _fmtGrams(double grams) => grams == grams.roundToDouble()
    ? grams.toStringAsFixed(0)
    : grams.toStringAsFixed(1);

/// Zkrácený editor položky pro wizard: název, popisek kusu, gramáž.
///
/// Typ sacharidu se dědí z návrhu a nechává se na obrazovce v Nastavení —
/// v onboardingu je to o jedno rozhodnutí navíc, které nikoho neposune.
class _RescueQuickEditor extends StatefulWidget {
  const _RescueQuickEditor({required this.item});

  final RescueItem item;

  @override
  State<_RescueQuickEditor> createState() => _RescueQuickEditorState();
}

class _RescueQuickEditorState extends State<_RescueQuickEditor> {
  late final TextEditingController _name;
  late final TextEditingController _unit;
  late final TextEditingController _grams;
  String? _nameError;

  @override
  void initState() {
    super.initState();
    _name = TextEditingController(text: widget.item.name);
    _unit = TextEditingController(text: widget.item.unitLabel);
    // ⚠️ Prázdné pole u položky bez doložené gramáže = gramáž NEUVEDENA
    // (hodnota se nesmí uhodnout, uživatel ji opíše z obalu). 🔴 DK11 /
    // N10 kolo 3 (majitel „oprav vsecko" 31. 10. 2026): NEČITELNÉ číslo
    // („abc", „0") se ale ⛔ neuloží potichu jako neznámá gramáž — chyba
    // u pole a zablokované „Uložit" ([chybaGramuLecbyHypo]).
    _grams = TextEditingController(
      text: widget.item.hasGrams ? _fmtGrams(widget.item.gramsPerUnit!) : '',
    );
  }

  bool _lokalizovano = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // 🔢 N10 kolo 2: předvyplněné číslo s čárkou podle jazyka (cs / sk). V
    // `initState` jazyk z kontextu číst nejde ⇒ jednou tady. ⛔ Jen zobrazení —
    // ukládání čte čárku i tečku (`replaceAll(',', '.')`), hodnota stejná.
    if (_lokalizovano) return;
    _lokalizovano = true;
    _grams.text = desetinnaCarkaVTextuUi(context, _grams.text);
  }

  @override
  void dispose() {
    _name.dispose();
    _unit.dispose();
    _grams.dispose();
    super.dispose();
  }

  void _save() {
    final l10n = AppLocalizations.of(context)!;
    final name = _name.text.trim();
    if (name.isEmpty) {
      setState(() => _nameError = l10n.rescueItemNameRequired);
      return;
    }
    // 🔴 DK11 / N10 kolo 3: nečitelná gramáž ⛔ potichu jako „neznámá".
    if (chybaGramuLecbyHypo(_grams.text) != null) return;
    final grams = gramyLecbyHypoZTextu(_grams.text);
    final unit = _unit.text.trim();
    Navigator.of(context).pop(
      widget.item.copyWith(
        name: name,
        unitLabel: unit.isEmpty ? 'ks' : unit,
        // Prázdné → `null` (gramáž neuvedena). Nedosazujeme nulu ani odhad.
        gramsPerUnit: (grams != null && grams > 0) ? grams : null,
        clearGrams: !(grams != null && grams > 0),
        // Gramáž, kterou uživatel právě opsal/potvrdil, je „declared".
        gramsVerified: grams != null && grams > 0,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        18,
        18,
        18,
        MediaQuery.of(context).viewInsets.bottom + 18,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextField(
              controller: _name,
              maxLength: 80,
              decoration: InputDecoration(
                labelText: l10n.rescueItemName,
                errorText: _nameError,
                counterText: '',
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _unit,
              maxLength: 20,
              decoration: InputDecoration(
                labelText: l10n.rescueItemUnitLabel,
                hintText: l10n.rescueItemUnitHint,
                counterText: '',
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('pruvodce_lecba_hypo_gramy'),
              controller: _grams,
              keyboardType:
                  const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(
                labelText: l10n.rescueItemGrams,
                hintText: l10n.rescueItemGramsHint,
                // 🔴 DK11: nečitelné číslo ⇒ chyba u pole, ne tiché null.
                errorText: chybaGramuLecbyHypo(_grams.text),
                border: const OutlineInputBorder(),
              ),
              onChanged: (_) => setState(() {}),
            ),
            const SizedBox(height: 4),
            Text(
              l10n.rescueItemGramsUnverified,
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                TextButton(
                  onPressed: () => Navigator.of(context).pop(),
                  child: Text(l10n.rescueCancel),
                ),
                const Spacer(),
                FilledButton(
                  key: const Key('pruvodce_lecba_hypo_ulozit'),
                  onPressed:
                      chybaGramuLecbyHypo(_grams.text) != null ? null : _save,
                  child: Text(l10n.rescueItemSave),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
