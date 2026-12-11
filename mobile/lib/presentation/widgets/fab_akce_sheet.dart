// ════════════════════════════════════════════════════════════════════════
// 🧩 U10 (16. 10. 2026): list pod „+" s vlastním pořadím a skrýváním.
//
// • Mimo režim úprav: dlaždice v uloženém pořadí (dvě vedle sebe, Korekce
//   přes celou šířku — výchozí pořadí ⇒ stejné rozložení jako v 1.31.0).
// • Podržení libovolné dlaždice (nebo „Upravit" / „Skryté dlaždice: N")
//   ⇒ režim úprav: řádky se jemně kývají (⛔ ne při „omezit animace" —
//   pak jen rámeček), jdou přetáhnout i posunout šipkami (alternativa bez
//   tažení pro čtečku obrazovky), oko skryje / zobrazí. Dole „Obnovit
//   výchozí" a „Hotovo".
// • 🔴 Hypo (rychlá pomoc) ⛔ nejde skrýt — místo oka zámek
//   (pojistka v `FabAkceIds.nelzeSkryt`).
// ⛔ JEN ZOBRAZENÍ: co dlaždice dělají, určují definice v `main_scaffold`.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/fab_akce_poradi.dart';

/// ⭐ U12 / B12: systémové písmo ≥ 160 % ⇒ dlaždice pod „+" pod sebou
/// (do poloviny šířky se slovo jako „hypoglykémii" nevejde a láme se).
bool velkePismo(BuildContext context) =>
    MediaQuery.textScalerOf(context).scale(10) >= 16;

/// Jedna dlaždice pod „+" (vzhled + akce). Akce zůstávají v `main_scaffold`.
class FabAkceDef {
  const FabAkceDef({
    required this.id,
    required this.icon,
    required this.color,
    required this.background,
    required this.title,
    required this.subtitle,
    required this.onTap,
    this.klic,
  });

  /// [FabAkceIds].
  final String id;
  final IconData icon;
  final Color color;
  final Color background;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  /// Klíč dlaždice (testy); jinak `fab_akce_<id>`.
  final Key? klic;
}

class FabAkceSheet extends StatefulWidget {
  const FabAkceSheet({
    super.key,
    required this.definice,
    required this.rozvrzeni,
    required this.onZmena,
    this.ukazTip = false,
  });

  final List<FabAkceDef> definice;
  final FabAkceRozvrzeni rozvrzeni;

  /// Každá změna pořadí / skrytí (ukládá volající — hned, ať se nic
  /// neztratí ani při zavření listu přejetím dolů).
  final ValueChanged<FabAkceRozvrzeni> onZmena;

  /// Jednorázový tip „podržením dlaždice…" (U10-5).
  final bool ukazTip;

  @override
  State<FabAkceSheet> createState() => _FabAkceSheetState();
}

class _FabAkceSheetState extends State<FabAkceSheet>
    with SingleTickerProviderStateMixin {
  late FabAkceRozvrzeni _r = widget.rozvrzeni;
  bool _upravy = false;

  /// „Rozklepání" v režimu úprav (opakovaně tam a zpět).
  /// ⚠️ Vytváří se v `initState`, ⛔ ne líně (`late final … =`): list
  /// zavřený bez režimu úprav by controller poprvé sáhl až v `dispose`
  /// a založil ticker na deaktivovaném widgetu (výjimka „Looking up
  /// a deactivated widget's ancestor is unsafe").
  late final AnimationController _kyv;

  @override
  void initState() {
    super.initState();
    _kyv = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 260),
    );
  }

  @override
  void dispose() {
    _kyv.dispose();
    super.dispose();
  }

  /// „Omezit animace" (systém) ⇒ bez kývání, jen rámeček.
  bool get _bezAnimaci =>
      MediaQuery.maybeDisableAnimationsOf(context) ?? false;

  void _zapniUpravy() {
    if (_upravy) return;
    HapticFeedback.selectionClick();
    setState(() => _upravy = true);
    if (!_bezAnimaci) _kyv.repeat(reverse: true);
  }

  void _hotovo() {
    _kyv.stop();
    _kyv.value = 0;
    setState(() => _upravy = false);
  }

  void _zmen(FabAkceRozvrzeni next) {
    if (next == _r) return;
    setState(() => _r = next);
    widget.onZmena(next);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final defs = <String, FabAkceDef>{
      for (final d in widget.definice) d.id: d,
    };
    return _upravy ? _rezimUprav(l10n, defs) : _nabidka(l10n, defs);
  }

  // ───────────────────────────────────────────── běžná nabídka ──
  Widget _nabidka(AppLocalizations l10n, Map<String, FabAkceDef> defs) {
    // 🔴 U15 / K-U10-1: ID bez definice se přeskočí (s logem) — ⛔ pád
    // celého listu by vzal i Hypo.
    final viditelne = _r.viditelne;
    final chybi = viditelne.where((id) => !defs.containsKey(id)).toList();
    if (chybi.isNotEmpty) {
      debugPrint('[FabAkceSheet] dlazdice bez definice preskoceny: $chybi');
    }
    final radky = rozlozDoRadku(
      viditelne.where(defs.containsKey).toList(),
    );
    final skrytych = _r.pocetSkrytych;
    return SingleChildScrollView(
      child: Padding(
        padding: const EdgeInsets.only(left: 18, right: 18, top: 10, bottom: 18),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const _Uchyt(),
            Row(
              children: [
                Expanded(
                  child: Text(
                    l10n.navQuickAction,
                    style: DT.title(color: context.gb.text, fontSize: 18),
                  ),
                ),
                // Viditelná cesta do režimu úprav (objevitelnost + přístupnost
                // bez dlouhého podržení).
                TextButton.icon(
                  key: const Key('fab_upravit'),
                  onPressed: _zapniUpravy,
                  style: TextButton.styleFrom(
                    foregroundColor: context.gb.text2,
                    visualDensity: VisualDensity.compact,
                  ),
                  icon: const Icon(Icons.tune, size: 18),
                  label: Text(l10n.u10FabEdit),
                ),
              ],
            ),
            Text(
              l10n.navQuickActionPrompt,
              style: DT.font(fontSize: 13, color: context.gb.text2),
            ),
            if (widget.ukazTip) ...[
              const SizedBox(height: 10),
              _Tip(text: l10n.u10FabTip),
            ],
            const SizedBox(height: 16),
            for (var i = 0; i < radky.length; i++) ...[
              if (i > 0) const SizedBox(height: 12),
              _radek(l10n, radky[i], defs),
            ],
            // DK11: skryté dlaždice nezmizí potichu.
            if (skrytych > 0) ...[
              const SizedBox(height: 8),
              Center(
                child: TextButton.icon(
                  key: const Key('fab_skryte_paticka'),
                  onPressed: _zapniUpravy,
                  style: TextButton.styleFrom(foregroundColor: context.gb.text2),
                  icon: const Icon(Icons.visibility_off_outlined, size: 16),
                  label: Text(l10n.u10FabHiddenFooter(skrytych)),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _radek(
    AppLocalizations l10n,
    List<String> radek,
    Map<String, FabAkceDef> defs,
  ) {
    Widget dlazdice(String id) {
      // 🔴 U15 / K-U10-1: ⛔ žádný vykřičník za `defs[id]` — chybějící
      // definice = prázdné místo, ne výjimka při kreslení (ta by shodila
      // celý list i s Hypo).
      final d = defs[id];
      if (d == null) {
        return SizedBox.shrink(key: ValueKey<String>('fab_akce_chybi_$id'));
      }
      return Semantics(
        onLongPressHint: l10n.u10FabEditHint,
        child: _ActionTile(
          key: d.klic ?? ValueKey<String>('fab_akce_$id'),
          def: d,
          siroka: FabAkceIds.siroke.contains(id),
          onLongPress: _zapniUpravy,
        ),
      );
    }

    if (radek.length == 1 && FabAkceIds.siroke.contains(radek.first)) {
      return dlazdice(radek.first);
    }
    // ⭐ U12 / B12 (zkušebna U11): při velkém písmu (≥ 160 %) se do půlky
    // šířky nevejde ani jedno slovo („hypoglykémi / i" se lámalo uprostřed)
    // ⇒ dlaždice pod sebou přes celou šířku. Pořadí ani akce beze změny.
    if (velkePismo(context)) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (var i = 0; i < radek.length; i++) ...[
            if (i > 0) const SizedBox(height: 12),
            dlazdice(radek[i]),
          ],
        ],
      );
    }
    return Row(
      children: [
        Expanded(child: dlazdice(radek.first)),
        const SizedBox(width: 12),
        Expanded(
          child: radek.length > 1
              ? dlazdice(radek[1])
              : const SizedBox.shrink(),
        ),
      ],
    );
  }

  // ───────────────────────────────────────────── režim úprav ──
  Widget _rezimUprav(AppLocalizations l10n, Map<String, FabAkceDef> defs) {
    final ids = _r.poradi;
    return Padding(
      padding: const EdgeInsets.only(left: 18, right: 18, top: 10, bottom: 18),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const _Uchyt(),
          Text(l10n.u10FabEditTitle, style: DT.title(color: context.gb.text, fontSize: 18)),
          const SizedBox(height: 4),
          Text(
            l10n.u10FabEditPrompt,
            style: DT.font(fontSize: 13, color: context.gb.text2),
          ),
          const SizedBox(height: 12),
          Flexible(
            child: ReorderableListView(
              shrinkWrap: true,
              buildDefaultDragHandles: false,
              // `onReorder` je od Flutteru 3.41 @Deprecated; `onReorderItem`
              // dává newIndex PO odebrání ⇒ převod na sémantiku `presun`
              // (vzor `dashboard_layout_editor_page.dart`).
              onReorderItem: (oldIndex, newIndex) => _zmen(
                _r.presun(
                  oldIndex,
                  newIndex > oldIndex ? newIndex + 1 : newIndex,
                ),
              ),
              children: [
                for (var i = 0; i < ids.length; i++)
                  _radekUpravy(l10n, i, ids.length, ids[i], defs[ids[i]]),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: OutlinedButton(
                  key: const Key('fab_uprava_vychozi'),
                  onPressed: () => _zmen(FabAkceRozvrzeni.vychozi),
                  child: Text(l10n.u10FabReset, textAlign: TextAlign.center),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: FilledButton(
                  key: const Key('fab_uprava_hotovo'),
                  onPressed: _hotovo,
                  child: Text(l10n.u10FabDone),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _radekUpravy(
    AppLocalizations l10n,
    int index,
    int pocet,
    String id,
    FabAkceDef? d,
  ) {
    final klic = ValueKey<String>('fab_uprava_$id');
    if (d == null) return SizedBox.shrink(key: klic);
    final skryta = _r.jeSkryta(id);
    final lzeSkryt = FabAkceRozvrzeni.lzeSkryt(id);
    final accent = AccentPalette.of(context);
    final popis = skryta
        ? l10n.u10FabHiddenLabel
        : (lzeSkryt ? null : l10n.u10FabCannotHide);

    Widget radek = Container(
      margin: const EdgeInsets.symmetric(vertical: 4),
      padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 4),
      decoration: BoxDecoration(
        color: context.gb.surface2,
        borderRadius: BorderRadius.circular(14),
        // Rámeček = signál režimu úprav (i bez kývání při „omezit animace").
        border: Border.all(
          color: skryta ? context.gb.border : accent.accent.withValues(alpha: 0.6),
          width: 1.5,
        ),
      ),
      child: Row(
        children: [
          ReorderableDragStartListener(
            index: index,
            child: Semantics(
              label: l10n.u10FabDrag(d.title),
              child: SizedBox(
                width: 40,
                height: 44,
                child: Icon(Icons.drag_indicator, color: context.gb.text2),
              ),
            ),
          ),
          Container(
            width: 36,
            height: 36,
            decoration: BoxDecoration(
              color: d.background,
              borderRadius: BorderRadius.circular(10),
            ),
            child: Icon(d.icon, size: 20, color: d.color),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  d.title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: DT.font(color: context.gb.text, fontSize: 15, fontWeight: FontWeight.w700),
                ),
                if (popis != null)
                  Text(
                    popis,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: DT.font(fontSize: 12, color: context.gb.text3),
                  ),
              ],
            ),
          ),
          IconButton(
            key: ValueKey<String>('fab_uprava_nahoru_$id'),
            tooltip: l10n.u10FabMoveUp(d.title),
            visualDensity: VisualDensity.compact,
            onPressed:
                index > 0 ? () => _zmen(_r.presun(index, index - 1)) : null,
            icon: const Icon(Icons.arrow_upward, size: 20),
          ),
          IconButton(
            key: ValueKey<String>('fab_uprava_dolu_$id'),
            tooltip: l10n.u10FabMoveDown(d.title),
            visualDensity: VisualDensity.compact,
            onPressed: index < pocet - 1
                ? () => _zmen(_r.presun(index, index + 2))
                : null,
            icon: const Icon(Icons.arrow_downward, size: 20),
          ),
          if (lzeSkryt)
            IconButton(
              key: ValueKey<String>('fab_uprava_skryt_$id'),
              tooltip: skryta ? l10n.u10FabShow(d.title) : l10n.u10FabHide(d.title),
              visualDensity: VisualDensity.compact,
              onPressed: () => _zmen(_r.nastavSkryti(id, skryt: !skryta)),
              icon: Icon(
                skryta
                    ? Icons.visibility_off_outlined
                    : Icons.visibility_outlined,
                size: 20,
              ),
            )
          else
            // 🔴 Hypo: ⛔ žádné skrytí — jen vysvětlení proč (DK11).
            Tooltip(
              key: ValueKey<String>('fab_uprava_zamek_$id'),
              message: l10n.u10FabHypoLocked,
              triggerMode: TooltipTriggerMode.tap,
              child: SizedBox(
                width: 40,
                height: 40,
                child: Icon(Icons.lock_outline, size: 20, color: context.gb.text3),
              ),
            ),
        ],
      ),
    );
    if (skryta) radek = Opacity(opacity: 0.5, child: radek);
    final smer = index.isEven ? 1.0 : -1.0;
    return ReorderableDelayedDragStartListener(
      key: klic,
      index: index,
      child: AnimatedBuilder(
        animation: _kyv,
        child: radek,
        builder: (context, child) => Transform.rotate(
          // ±0,5° — „jemně rozklepat". Při „omezit animace" stojí na 0.
          angle: (_kyv.value - 0.5) * 0.017 * smer * (_kyv.isAnimating ? 1 : 0),
          child: child,
        ),
      ),
    );
  }
}

class _Uchyt extends StatelessWidget {
  const _Uchyt();

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Container(
        width: 38,
        height: 4,
        margin: const EdgeInsets.only(top: 4, bottom: 14),
        decoration: BoxDecoration(
          color: context.gb.border2,
          borderRadius: BorderRadius.circular(2),
        ),
      ),
    );
  }
}

class _Tip extends StatelessWidget {
  const _Tip({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final accent = AccentPalette.of(context);
    return Container(
      key: const Key('fab_tip_poradi'),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: accent.accentTint,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          Icon(Icons.lightbulb_outline, size: 18, color: accent.accent),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              text,
              style: DT.font(fontSize: 12.5, color: context.gb.text2),
            ),
          ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// V3 DESIGN: Dlaždice akčního sheetu (`.action` v core.js). Přesunuto
// z `main_scaffold.dart` (U10) + podržení ⇒ režim úprav.
// ---------------------------------------------------------------------------
class _ActionTile extends StatelessWidget {
  const _ActionTile({
    super.key,
    required this.def,
    required this.siroka,
    required this.onLongPress,
  });

  final FabAkceDef def;

  /// ⭐ UX 2026-10-02: nízká dlaždice přes celou šířku (Korekce).
  final bool siroka;
  final VoidCallback onLongPress;

  @override
  Widget build(BuildContext context) {
    final ikona = Container(
      width: siroka ? 40 : 46,
      height: siroka ? 40 : 46,
      decoration: BoxDecoration(
        color: def.background,
        borderRadius: BorderRadius.circular(siroka ? 12 : 13),
      ),
      child: Icon(def.icon, size: siroka ? 22 : 24, color: def.color),
    );
    final texty = <Widget>[
      Text(
        def.title,
        style: DT.font(color: context.gb.text, fontSize: 16, fontWeight: FontWeight.w700),
      ),
      const SizedBox(height: 2),
      Text(
        def.subtitle,
        style: DT.font(fontSize: 12.5, color: context.gb.text2),
      ),
    ];
    return Material(
      color: context.gb.surface2,
      borderRadius: BorderRadius.circular(16),
      child: InkWell(
        onTap: def.onTap,
        onLongPress: onLongPress,
        borderRadius: BorderRadius.circular(16),
        child: Container(
          padding: siroka
              ? const EdgeInsets.symmetric(horizontal: 17, vertical: 12)
              : const EdgeInsets.all(17),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: context.gb.border),
          ),
          child: siroka
              ? Row(
                  children: [
                    ikona,
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: texty,
                      ),
                    ),
                  ],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    ikona,
                    const SizedBox(height: 12),
                    ...texty,
                  ],
                ),
        ),
      ),
    );
  }
}
