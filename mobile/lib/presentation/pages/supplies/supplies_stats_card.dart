// ZÁSOBY v2 — vizuální karta „Zásoby" pro obrazovku Statistiky.
//
// Ve stylu dashboardových / Garmin karet (AppCard + řádky s ikonami v dlaždici,
// tabulkové číslice, barevné zvýraznění „Dochází"). Záměrně NEjde na hlavní
// dashboard (ten nepřehlcovat) — patří do Statistik, ať jsou zásoby „na očích".
//
// Data z existujícího /api/v1/supplies (SuppliesRepository). Karta se CELÁ
// skryje (SizedBox.shrink), když uživatel nemá žádné zásoby. Podporuje víc
// řádků / druhů (Libre + Dexcom, víc inzulínů) — renderuje vše, co server vrátí.
library;

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/supply_monitor_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

class SuppliesStatsCard extends StatefulWidget {
  const SuppliesStatsCard({super.key});

  @override
  State<SuppliesStatsCard> createState() => _SuppliesStatsCardState();
}

class _SuppliesStatsCardState extends State<SuppliesStatsCard> {
  List<Map<String, dynamic>> _supplies = const [];
  bool _loaded = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final list = await getIt<SuppliesRepository>().list();
      // Zrcadlo pro background low-stock monitor (konzistentní s dashboardem).
      await SupplyMonitorService.saveMirror(list);
      if (mounted) {
        setState(() {
          _supplies = list;
          _loaded = true;
        });
      }
    } catch (_) {
      // Tichá chyba — karta se prostě nezobrazí (jako dashboardová varianta).
      if (mounted) setState(() => _loaded = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    // Skryj, dokud nemáme data, i když nejsou žádné zásoby.
    if (!_loaded || _supplies.isEmpty) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final anyLow = _supplies.any((s) => s['is_low'] == true);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // Hlavička ve stylu SectionLabel + „vše →".
        Padding(
          padding: const EdgeInsets.fromLTRB(2, 4, 2, 10),
          child: Row(
            children: [
              Text(
                l10n.suppliesTitle.toUpperCase(),
                style: DT.font(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: context.gb.copper.accent,
                  letterSpacing: 1.4,
                ),
              ),
              if (anyLow) ...[
                const SizedBox(width: 8),
                _LowPill(text: l10n.supplyRunningLow),
              ],
            ],
          ),
        ),
        AppCard(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 2),
          onTap: () => context.push('/supplies'),
          child: Column(
            children: [
              for (var i = 0; i < _supplies.length; i++) ...[
                if (i > 0) Divider(height: 1, color: context.gb.border),
                _SupplyStatRow(data: _supplies[i]),
              ],
            ],
          ),
        ),
        const SizedBox(height: 24),
      ],
    );
  }
}

/// Malý štítek „Dochází" (červený tint) do hlavičky.
class _LowPill extends StatelessWidget {
  const _LowPill({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: context.gb.gluLowTint,
        borderRadius: BorderRadius.circular(DT.rPill),
      ),
      child: Text(
        text.toUpperCase(),
        style: DT.font(
          fontSize: 10,
          fontWeight: FontWeight.w700,
          color: context.gb.bad,
          letterSpacing: 0.6,
        ),
      ),
    );
  }
}

/// Jeden řádek zásoby: ikona v dlaždici + štítek/typ + vpravo „vydrží ~X dní"
/// / „zbývá N". Barevně zvýrazněný, když dochází.
class _SupplyStatRow extends StatelessWidget {
  const _SupplyStatRow({required this.data});

  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final isSensor = (data['kind'] as String?) == 'sensor';
    final isLow = data['is_low'] == true;
    final rawLabel = (data['label'] as String?)?.trim();
    final title = (rawLabel != null && rawLabel.isNotEmpty)
        ? rawLabel
        : (isSensor ? l10n.supplySensor : l10n.supplyInsulin);

    final accent = isLow ? context.gb.bad : (isSensor ? context.gb.info : context.gb.copper.accent);
    final daysLeft = (data['days_left'] as num?)?.toDouble();

    // Vpravo: primární hodnota (velká) + doplňkový řádek (malý).
    String bigVal;
    String? smallVal;
    if (isSensor) {
      final qty = ((data['quantity'] as num?)?.toDouble() ?? 0).round();
      bigVal = l10n.supplySensorsCount(qty); // „N senzorů"
      smallVal = daysLeft != null ? l10n.supplyLastsApprox(daysLeft.round()) : null;
    } else {
      bigVal = daysLeft != null ? l10n.supplyLastsApprox(daysLeft.floor()) : '—';
      final avgUse = (data['avg_daily_use'] as num?)?.toDouble();
      if (daysLeft == null) {
        smallVal = l10n.supplyReserveUnknown;
      } else if (avgUse != null && avgUse > 0) {
        smallVal = l10n.suppliesStatsDailyUse(
          desetinnaCarkaVTextu(_fmtUse(avgUse), l10n.localeName.split('_').first),
        );
      }
    }

    final meta =
        isSensor ? null : _insulinTypeLabel(l10n, data['insulin_type'] as String?);

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 13),
      child: Row(
        children: [
          Container(
            width: 38,
            height: 38,
            decoration: BoxDecoration(
              color: isLow ? context.gb.gluLowTint : context.gb.surface2,
              borderRadius: BorderRadius.circular(DT.rChip),
            ),
            child: Icon(
              isSensor ? Icons.sensors : Icons.vaccines,
              size: 20,
              color: accent,
            ),
          ),
          const SizedBox(width: 13),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  overflow: TextOverflow.ellipsis,
                  style: DT.font(
                    color: context.gb.text, fontSize: 15,
                    fontWeight: FontWeight.w600,
                    height: 1.2,
                  ),
                ),
                if (meta != null) ...[
                  const SizedBox(height: 2),
                  Text(meta, style: DT.font(fontSize: 12.5, color: context.gb.text2)),
                ],
              ],
            ),
          ),
          const SizedBox(width: 8),
          Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text(
                bigVal,
                style: DT.numStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w800,
                  color: isLow ? context.gb.bad : context.gb.text,
                ),
              ),
              if (smallVal != null) ...[
                const SizedBox(height: 2),
                Text(
                  smallVal,
                  style: DT.font(fontSize: 11.5, color: context.gb.text3),
                ),
              ],
            ],
          ),
        ],
      ),
    );
  }

  static String _fmtUse(double v) =>
      v >= 10 ? v.toStringAsFixed(0) : v.toStringAsFixed(1);

  /// Krátký/dlouhý štítek pro inzulín. null (starý řádek) → nic.
  static String? _insulinTypeLabel(AppLocalizations l10n, String? t) {
    switch (t) {
      case 'rapid':
        return l10n.suppliesStatsRapidInsulin;
      case 'long':
        return l10n.suppliesStatsLongInsulin;
      default:
        return null;
    }
  }
}
