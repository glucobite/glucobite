// ════════════════════════════════════════════════════════════════════════
// T2-A (T1-05 + T1-06) — obrazovka „Upravit přehled".
//
// Otevírá se z přehledu (ikona v horní liště, patička „Skryté karty: N",
// dlouhý stisk Garmin karty) a z Nastavení. Změny se ukládají HNED
// (`DashboardLayoutStore`) a přehled se překreslí bez restartu.
//
// ⛔ Pevný horní blok (O2 A) tu NENÍ jako přepínač — jen jako informace
// „Vždy nahoře". Rozhodnutí a pravidla: `core/services/dashboard_layout_store.dart`.
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/dashboard_layout_store.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/garmin_slots_card.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

/// Otevře editor přehledu.
Future<void> openDashboardLayoutEditor(
  BuildContext context, {
  DashboardLayoutStore? store,
}) {
  return Navigator.of(context).push<void>(
    MaterialPageRoute<void>(
      builder: (_) => DashboardLayoutEditorPage(store: store),
    ),
  );
}

/// Název karty v editoru.
String dashboardCardLabel(AppLocalizations l10n, String id) => switch (id) {
      DashboardCardIds.iob => l10n.t2aDashCardIob,
      DashboardCardIds.cartridge => l10n.t2aDashCardCartridge,
      DashboardCardIds.sensor => l10n.t2aDashCardSensor,
      DashboardCardIds.supplies => l10n.t2aDashCardSupplies,
      DashboardCardIds.garmin => l10n.t2aDashCardGarmin,
      DashboardCardIds.oura => l10n.t2aDashCardOura,
      DashboardCardIds.morningStrain => l10n.t2aDashCardMorningStrain,
      DashboardCardIds.tir => l10n.t2aDashCardTir,
      DashboardCardIds.appointment => l10n.t2aDashCardAppointment,
      DashboardCardIds.recent => l10n.t2aDashCardRecent,
      _ => id,
    };

class DashboardLayoutEditorPage extends StatefulWidget {
  const DashboardLayoutEditorPage({super.key, this.store});

  /// `null` ⇒ [DashboardLayoutStore.instance].
  final DashboardLayoutStore? store;

  @override
  State<DashboardLayoutEditorPage> createState() =>
      _DashboardLayoutEditorPageState();
}

class _DashboardLayoutEditorPageState extends State<DashboardLayoutEditorPage> {
  late final DashboardLayoutStore _store =
      widget.store ?? DashboardLayoutStore.instance;

  @override
  void initState() {
    super.initState();
    unawaited(_store.ensureLoaded());
  }

  Future<void> _reset() async {
    final messenger = ScaffoldMessenger.maybeOf(context);
    final text = AppLocalizations.of(context)!.t2aDashEditResetDone;
    await _store.resetToDefaults();
    messenger?.showSnackBar(SnackBar(content: Text(text)));
  }

  void _setSlot(List<String> current, int index, String? metric) {
    if (metric == null) return;
    final next = List<String>.of(current);
    // Metrika už je v jiném slotu ⇒ prohodit (žádná dvakrát, nic nezmizí).
    final other = next.indexOf(metric);
    if (other >= 0 && other != index) next[other] = next[index];
    next[index] = metric;
    unawaited(_store.saveGarminSlots(next));
  }

  void _setUpozorneniKorekce(bool value) {
    final gi = GetIt.instance;
    if (gi.isRegistered<UserSettingsService>()) {
      unawaited(gi<UserSettingsService>().setUpozorneniKorekceEnabled(value));
    } else {
      UserSettingsService.upozorneniKorekceZapnuto.value = value;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.t2aDashEditTitle),
        actions: [
          TextButton(
            key: const ValueKey<String>('t2a_edit_reset'),
            onPressed: _reset,
            child: Text(l10n.t2aDashEditReset),
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
          children: [
            _FixedTopInfo(l10n: l10n),
            SectionLabel(l10n.t2aDashEditCardsTitle),
            ValueListenableBuilder<DashboardLayout>(
              valueListenable: _store.layout,
              builder: (context, layout, _) => _CardsList(
                layout: layout,
                onChanged: (next) => unawaited(_store.saveLayout(next)),
              ),
            ),
            // ⭐ UX 2026-10-02 (majitel): rady ke korekci jdou vypnout
            // natrvalo i tady — tentýž vypínač jako Nastavení → Notifikace.
            SectionLabel(l10n.upozorneniKorekceSekce),
            ValueListenableBuilder<bool>(
              valueListenable: UserSettingsService.upozorneniKorekceZapnuto,
              builder: (context, zapnuto, _) => SwitchListTile(
                key: const ValueKey<String>('editor_upozorneni_korekce'),
                contentPadding: EdgeInsets.zero,
                title: Text(l10n.upozorneniKorekceNastaveni),
                subtitle: Text(
                  l10n.upozorneniKorekceNastaveniPopis,
                  style: DT.font(fontSize: 12.5, color: context.gb.text3),
                ),
                value: zapnuto,
                onChanged: _setUpozorneniKorekce,
              ),
            ),
            SectionLabel(l10n.t2aGarminSlotsTitle),
            Text(
              l10n.t2aGarminSlotsHint,
              style: DT.font(fontSize: 12.5, color: context.gb.text3),
            ),
            const SizedBox(height: 8),
            ValueListenableBuilder<List<String>>(
              valueListenable: _store.garminSlots,
              builder: (context, slots, _) => Column(
                children: [
                  for (var i = 0; i < GarminMetricKeys.slotCount; i++)
                    ListTile(
                      key: ValueKey<String>('t2a_garmin_slot_$i'),
                      contentPadding: EdgeInsets.zero,
                      title: Text(l10n.t2aGarminSlotLabel(i + 1)),
                      trailing: SizedBox(
                        width: 220,
                        child: DropdownButton<String>(
                          key: ValueKey<String>('t2a_garmin_dropdown_$i'),
                          isExpanded: true,
                          value: slots[i],
                          onChanged: (v) => _setSlot(slots, i, v),
                          items: [
                            for (final key in GarminMetricKeys.all)
                              DropdownMenuItem<String>(
                                value: key,
                                child: Text(
                                  garminMetricLabel(l10n, key),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _FixedTopInfo extends StatelessWidget {
  const _FixedTopInfo({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      key: const ValueKey<String>('t2a_edit_fixed_info'),
      padding: const EdgeInsets.all(14),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.lock_outline, size: 20, color: context.gb.text2),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  l10n.t2aDashEditFixedTitle,
                  style: DT.font(color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 4),
                Text(
                  l10n.t2aDashEditFixedBody,
                  style: DT.font(fontSize: 12.5, color: context.gb.text2),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _CardsList extends StatelessWidget {
  const _CardsList({required this.layout, required this.onChanged});

  final DashboardLayout layout;
  final ValueChanged<DashboardLayout> onChanged;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ReorderableListView(
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      buildDefaultDragHandles: false,
      // REVIZE 30. 9.: `onReorder` je od Flutteru 3.41 @Deprecated (analyze
      // by hlásil deprecated_member_use). `onReorderItem` dává newIndex PO
      // odebrání položky ⇒ převod na sémantiku `DashboardLayout.move`.
      onReorderItem: (oldIndex, newIndex) => onChanged(
        layout.move(oldIndex, newIndex > oldIndex ? newIndex + 1 : newIndex),
      ),
      children: [
        for (var i = 0; i < layout.order.length; i++)
          _cardTile(context, l10n, i, layout.order[i]),
      ],
    );
  }

  Widget _cardTile(
    BuildContext context,
    AppLocalizations l10n,
    int index,
    String id,
  ) {
    final hidden = layout.isHidden(id);
    final warns = DashboardCardIds.warningCapable.contains(id);
    final subtitle = <String>[
      if (hidden) l10n.t2aDashEditHidden,
      if (warns) l10n.t2aDashEditWarningNote,
    ].join(' · ');
    return Material(
      key: ValueKey<String>('t2a_edit_card_$id'),
      color: Colors.transparent,
      child: ListTile(
        contentPadding: EdgeInsets.zero,
        leading: ReorderableDragStartListener(
          index: index,
          child: Semantics(
            label: l10n.t2aDashEditDragHandle,
            child: const SizedBox(
              width: 48,
              height: 48,
              child: Icon(Icons.drag_handle),
            ),
          ),
        ),
        title: Text(
          dashboardCardLabel(l10n, id),
          style: TextStyle(color: hidden ? context.gb.text3 : null),
        ),
        subtitle: subtitle.isEmpty ? null : Text(subtitle),
        trailing: Switch(
          key: ValueKey<String>('t2a_edit_switch_$id'),
          value: !hidden,
          onChanged: (show) => onChanged(layout.setHidden(id, hide: !show)),
        ),
      ),
    );
  }
}

/// Patička přehledu „Skryté karty: N · Upravit" (DK11 — nic nezmizí potichu).
class DashboardHiddenFooter extends StatelessWidget {
  const DashboardHiddenFooter({
    super.key,
    required this.count,
    required this.onEdit,
  });

  final int count;
  final VoidCallback onEdit;

  @override
  Widget build(BuildContext context) {
    if (count <= 0) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Center(
        child: TextButton.icon(
          key: const ValueKey<String>('t2a_dash_hidden_footer'),
          onPressed: onEdit,
          style: TextButton.styleFrom(foregroundColor: context.gb.text2),
          icon: const Icon(Icons.visibility_off_outlined, size: 16),
          label: Text(l10n.t2aDashFooterHidden(count)),
        ),
      ),
    );
  }
}

/// Poznámka nad skrytou kartou, která se ukázala kvůli varování (O2b A).
class DashboardHiddenWarningNote extends StatelessWidget {
  const DashboardHiddenWarningNote({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Padding(
      key: const ValueKey<String>('t2a_dash_hidden_warning_note'),
      padding: const EdgeInsets.fromLTRB(2, 2, 2, 4),
      child: Row(
        children: [
          Icon(Icons.visibility_off_outlined, size: 13, color: context.gb.text3),
          const SizedBox(width: 5),
          Expanded(
            child: Text(
              l10n.t2aDashHiddenShownWarning,
              style: DT.font(fontSize: 11.5, color: context.gb.text3),
            ),
          ),
        ],
      ),
    );
  }
}
