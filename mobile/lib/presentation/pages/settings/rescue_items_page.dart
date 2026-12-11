/// Nastavení → „Čím léčím hypoglykémii".
///
/// Katalog položek (název · gramů na kus · typ cukru · výchozí), editovatelný
/// stejně jako katalog jídel. Kanonicky žije NA SERVERU (`/api/v1/rescue/items`,
/// migrace 0071), aby přežil nový telefon; lokálně je jen cache.
///
/// PROČ EDUKACE PRÁVĚ TADY: je to klidný moment, kdy si člověk vybírá, co bude
/// používat. Při samotné léčbě se NEPOUČUJE — v hypoglykémii je snížená
/// schopnost soustředit se a text nikdo nečte.
///
/// ⚠️ GRAMÁŽE SE NEHÁDAJÍ. Položka bez doložené hodnoty má prázdné pole =
/// povinný vstup uživatele; `gramsVerified == false` → „ověřte na obalu".
///
/// ⛔ Gramy z léčby hypoglykémie NEVSTUPUJÍ do výpočtu doporučené dávky ani
/// do COB — viz docs/DESIGN-lecba-hypoglykemie-2026-08-05.md.
library;

import 'package:flutter/material.dart';

import 'package:mobile/core/utils/localized_number.dart'; // DK11 kolo 3
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/domain/entities/rescue_item.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';
import 'package:mobile/presentation/widgets/rescue_dialog.dart' show carbTypeLabel;

class RescueItemsPage extends StatefulWidget {
  const RescueItemsPage({super.key});

  @override
  State<RescueItemsPage> createState() => _RescueItemsPageState();
}

class _RescueItemsPageState extends State<RescueItemsPage> {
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
    _load();
  }

  Future<void> _load() async {
    final catalog = _catalog;
    if (catalog == null) {
      if (mounted) setState(() => _loading = false);
      return;
    }
    // Nejdřív cache (okamžitě), pak refresh ze serveru (fail-open).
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
    // Návrh, který už uživatel má, se znovu nenabízí.
    _suggestions =
        suggestions.where((s) => !ownKeys.contains(s.itemKey)).toList();
  }

  Future<void> _persist(List<RescueItem> items) async {
    setState(() => _items = items);
    await _catalog?.save(items);
    final catalog = _catalog;
    if (catalog != null) {
      await _readCache(catalog);
      if (mounted) setState(() {});
    }
  }

  // ── akce ────────────────────────────────────────────────────────────────
  Future<void> _edit(RescueItem item) async {
    final result = await showModalBottomSheet<RescueItem>(
      context: context,
      isScrollControlled: true,
      backgroundColor: context.gb.surface,
      builder: (_) => _RescueItemEditor(item: item),
    );
    if (result == null) return;
    final next = [..._items];
    final idx = next.indexWhere((i) => i.itemKey == result.itemKey);
    if (idx >= 0) {
      next[idx] = result;
    } else {
      next.add(result);
    }
    // „Výchozí je jen jedna" — normalizaci dělá služba (stejně jako server).
    if (result.isDefault) {
      for (var i = 0; i < next.length; i++) {
        if (next[i].itemKey != result.itemKey && next[i].isDefault) {
          next[i] = next[i].copyWith(isDefault: false);
        }
      }
    }
    await _persist(next);
  }

  Future<void> _delete(RescueItem item) async {
    final l10n = AppLocalizations.of(context)!;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        content: Text(l10n.rescueItemDeleteConfirm(item.name)),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.rescueCancel),
          ),
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.rescueItemDelete),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    setState(() => _items = _items.where((i) => i.itemKey != item.itemKey).toList());
    await _catalog?.delete(item.itemKey);
  }

  /// Nová vlastní položka. Klíč je stabilní identita (upsert na serveru),
  /// ne text — proto se odvozuje od času vzniku a nikdy se nemění.
  RescueItem _blankItem() => RescueItem(
        itemKey: 'custom_${DateTime.now().microsecondsSinceEpoch}',
        name: '',
        isDefault: _items.isEmpty,
      );

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.rescueItemsTitle, style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.fromLTRB(18, 8, 18, 40),
              children: [
                _eduCard(l10n),
                Padding(
                  padding: const EdgeInsets.fromLTRB(2, 14, 2, 0),
                  child: Text(
                    l10n.rescueItemsIntro,
                    style: DT.font(fontSize: 13, color: context.gb.text2),
                  ),
                ),
                SectionLabel(l10n.rescueMyItemsLabel),
                if (_items.isEmpty)
                  Text(
                    l10n.rescueItemsEmpty,
                    style: DT.font(fontSize: 13, color: context.gb.text2),
                  )
                else
                  for (final item in _items) _itemCard(l10n, item),
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  onPressed: () => _edit(_blankItem()),
                  icon: const Icon(Icons.add),
                  label: Text(l10n.rescueAddCustom),
                ),
                if (_suggestions.isNotEmpty) ...[
                  SectionLabel(l10n.rescueSuggestionsLabel),
                  for (final s in _suggestions) _suggestionCard(l10n, s),
                ],
              ],
            ),
    );
  }

  /// Edukace — krátce a lidsky, ne jako učebnice.
  Widget _eduCard(AppLocalizations l10n) {
    return AppCard(
      color: context.gb.surface2,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            l10n.rescueEduTitle,
            style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 6),
          Text(
            l10n.rescueEduBody,
            style: DT.font(fontSize: 13, color: context.gb.text2),
          ),
        ],
      ),
    );
  }

  Widget _itemCard(AppLocalizations l10n, RescueItem item) {
    final missingGrams = !item.hasGrams;
    return AppCard(
      margin: const EdgeInsets.only(bottom: 8),
      onTap: () => _edit(item),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text(
                        item.name.isEmpty ? item.unitLabel : item.name,
                        overflow: TextOverflow.ellipsis,
                        style: DT.font(
                          color: context.gb.text, fontSize: 15,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    if (item.isDefault) ...[
                      const SizedBox(width: 8),
                      _badge(l10n.rescueItemDefaultBadge, context.gb.copper.accent),
                    ],
                  ],
                ),
                const SizedBox(height: 4),
                Text(
                  item.hasGrams
                      ? l10n.rescuePerUnit(
                          desetinnaCarkaVTextuUi(context, _fmtGrams(item.gramsPerUnit!)),
                          item.unitLabel,
                        )
                      : l10n.rescueGramsUnknown,
                  style: DT.font(
                    fontSize: 13,
                    color: missingGrams ? context.gb.bad : context.gb.text2,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  carbTypeLabel(l10n, item.carbType),
                  style: DT.font(fontSize: 12, color: context.gb.text3),
                ),
                // ⚠️ Gramáž bez potvrzení uživatele je jen NÁVRH.
                if (missingGrams)
                  _warn(l10n.rescueItemGramsMissing)
                else if (!item.gramsVerified)
                  _warn(l10n.rescueItemGramsUnverified),
              ],
            ),
          ),
          IconButton(
            onPressed: () => _delete(item),
            icon: Icon(Icons.delete_outline, color: context.gb.text3),
            tooltip: l10n.rescueItemDelete,
          ),
        ],
      ),
    );
  }

  Widget _suggestionCard(AppLocalizations l10n, RescueItem suggestion) {
    return AppCard(
      margin: const EdgeInsets.only(bottom: 8),
      color: context.gb.surface2,
      onTap: () => _edit(suggestion.copyWith(isDefault: _items.isEmpty)),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  suggestion.name,
                  style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 3),
                Text(
                  suggestion.hasGrams
                      ? l10n.rescuePerUnit(
                          desetinnaCarkaVTextuUi(context, _fmtGrams(suggestion.gramsPerUnit!)),
                          suggestion.unitLabel,
                        )
                      : l10n.rescueGramsUnknown,
                  style: DT.font(fontSize: 12, color: context.gb.text2),
                ),
                if (suggestion.note != null && suggestion.note!.isNotEmpty) ...[
                  const SizedBox(height: 3),
                  Text(
                    suggestion.note!,
                    style: DT.font(fontSize: 12, color: context.gb.text3),
                  ),
                ],
              ],
            ),
          ),
          Icon(Icons.add_circle_outline, color: context.gb.copper.accent),
        ],
      ),
    );
  }

  Widget _warn(String text) => Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Row(
          children: [
            Icon(Icons.info_outline, size: 14, color: context.gb.warn),
            const SizedBox(width: 5),
            Flexible(
              child: Text(
                text,
                style: DT.font(fontSize: 12, color: context.gb.warn),
              ),
            ),
          ],
        ),
      );

  Widget _badge(String text, Color color) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
        decoration: BoxDecoration(
          color: context.gb.copper.accentTint,
          borderRadius: BorderRadius.circular(DT.rPill),
        ),
        child: Text(text, style: DT.font(fontSize: 11, color: color)),
      );
}

String _fmtGrams(double grams) => grams == grams.roundToDouble()
    ? grams.toStringAsFixed(0)
    : grams.toStringAsFixed(1);

/// Editor jedné položky katalogu.
class _RescueItemEditor extends StatefulWidget {
  const _RescueItemEditor({required this.item});

  final RescueItem item;

  @override
  State<_RescueItemEditor> createState() => _RescueItemEditorState();
}

class _RescueItemEditorState extends State<_RescueItemEditor> {
  late final TextEditingController _nameCtrl;
  late final TextEditingController _unitCtrl;
  late final TextEditingController _gramsCtrl;
  late CarbType _carbType;
  late bool _verified;
  late bool _isDefault;
  String? _nameError;

  @override
  void initState() {
    super.initState();
    _nameCtrl = TextEditingController(text: widget.item.name);
    _unitCtrl = TextEditingController(text: widget.item.unitLabel);
    // ⚠️ Prázdné pole u položky bez doložené gramáže = gramáž NEUVEDENA
    // (hodnota se nesmí uhodnout, uživatel ji musí opsat z obalu). 🔴 DK11 /
    // N10 kolo 3 (majitel „oprav vsecko" 31. 10. 2026): NEČITELNÉ číslo
    // („abc", „0") se ale ⛔ neuloží potichu jako neznámá gramáž — chyba
    // u pole a zablokované „Uložit" ([chybaGramuLecbyHypo]).
    _gramsCtrl = TextEditingController(
      text: widget.item.hasGrams ? _fmtGrams(widget.item.gramsPerUnit!) : '',
    );
    _carbType = widget.item.carbType;
    _verified = widget.item.gramsVerified;
    _isDefault = widget.item.isDefault;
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
    _gramsCtrl.text = desetinnaCarkaVTextuUi(context, _gramsCtrl.text);
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _unitCtrl.dispose();
    _gramsCtrl.dispose();
    super.dispose();
  }

  void _save() {
    final l10n = AppLocalizations.of(context)!;
    final name = _nameCtrl.text.trim();
    if (name.isEmpty) {
      setState(() => _nameError = l10n.rescueItemNameRequired);
      return;
    }
    // 🔴 DK11 / N10 kolo 3: nečitelná gramáž se ⛔ neuloží potichu jako
    // „neznámá" — tlačítko je zablokované a pole ukazuje chybu.
    if (chybaGramuLecbyHypo(_gramsCtrl.text) != null) return;
    final grams = gramyLecbyHypoZTextu(_gramsCtrl.text);
    final unit = _unitCtrl.text.trim();
    Navigator.of(context).pop(
      RescueItem(
        itemKey: widget.item.itemKey,
        name: name,
        unitLabel: unit.isEmpty ? 'ks' : unit,
        // Prázdné → `null` (gramáž neuvedena). Nedosazujeme nulu ani odhad.
        gramsPerUnit: (grams != null && grams > 0) ? grams : null,
        carbType: _carbType,
        // Bez gramáže nemá „ověřeno" smysl.
        gramsVerified: (grams != null && grams > 0) && _verified,
        isDefault: _isDefault,
        sortOrder: widget.item.sortOrder,
        note: widget.item.note,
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
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TextField(
              controller: _nameCtrl,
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
              controller: _unitCtrl,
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
              key: const Key('lecba_hypo_polozka_gramy'),
              controller: _gramsCtrl,
              keyboardType:
                  const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(
                labelText: l10n.rescueItemGrams,
                hintText: l10n.rescueItemGramsHint,
                // 🔴 DK11: nečitelné číslo ⇒ chyba u pole, ne tiché null.
                errorText: chybaGramuLecbyHypo(_gramsCtrl.text),
                border: const OutlineInputBorder(),
              ),
              onChanged: (_) => setState(() {}),
            ),
            const SizedBox(height: 4),
            Text(
              l10n.rescueItemGramsUnverified,
              style: DT.font(fontSize: 12, color: context.gb.warn),
            ),
            const SizedBox(height: 12),
            Text(
              l10n.rescueItemCarbType,
              style: DT.font(color: context.gb.text, fontSize: 13, fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                for (final type in CarbType.values)
                  ChoiceChip(
                    label: Text(carbTypeLabel(l10n, type)),
                    selected: _carbType == type,
                    onSelected: (_) => setState(() => _carbType = type),
                  ),
              ],
            ),
            const SizedBox(height: 6),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              value: _verified,
              onChanged: (v) => setState(() => _verified = v),
              title: Text(
                l10n.rescueItemGramsVerify,
                style: DT.font(color: context.gb.text, fontSize: 13),
              ),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              value: _isDefault,
              onChanged: (v) => setState(() => _isDefault = v),
              title: Text(
                l10n.rescueItemIsDefault,
                style: DT.font(color: context.gb.text, fontSize: 13),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                TextButton(
                  onPressed: () => Navigator.of(context).pop(),
                  child: Text(l10n.rescueCancel),
                ),
                const Spacer(),
                ElevatedButton(
                  key: const Key('lecba_hypo_polozka_ulozit'),
                  onPressed:
                      chybaGramuLecbyHypo(_gramsCtrl.text) != null ? null : _save,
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
