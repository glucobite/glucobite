import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/utils/iob_calculator.dart';

/// H5 (2026-06): Detail jídla s průběhem CGM + IOB.
///
/// Účel: „příprava na odhad bolusu" — uživatel po prokliku z Deníku uvidí,
/// jak konkrétní jídlo + napíchnuté dávky reálně dopadly na glykémii.
///
/// Okno grafu: ~1 h PŘED jídlem až ~5 h PO jídle. Vykresluje se:
///  • CGM křivka (mmol/L, levá osa) — z lokální Drift DB,
///  • IOB křivka (U, pravá osa) — počítaná lokálně z dávek (IobCalculator),
///  • svislý marker času jídla (x=0) a každé napíchnuté dávky.
///
/// MVP: jeden výskyt (ten, na který uživatel klikl). Porovnání víc výskytů
/// stejného jídla je budoucí rozšíření.
class MealDetailPage extends StatefulWidget {
  const MealDetailPage({super.key, required this.meal});

  final MealEventRow meal;

  @override
  State<MealDetailPage> createState() => _MealDetailPageState();
}

/// Načtená data pro graf.
class _MealContext {
  final List<GlucoseReadingRow> cgm;
  final List<InsulinDoseRow> dosesInWindow; // dávky k zobrazení jako markery
  final List<FlSpot> iobSpots; // (minuty od jídla, IOB U)
  const _MealContext({
    required this.cgm,
    required this.dosesInWindow,
    required this.iobSpots,
  });
}

class _MealDetailPageState extends State<MealDetailPage> {
  // Okno kolem jídla.
  static const int _beforeMin = 60; // 1 h před
  static const int _afterMin = 300; // 5 h po
  // Krok vzorkování IOB křivky (minuty).
  static const int _iobStepMin = 5;

  late Future<_MealContext> _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  Future<_MealContext> _load() async {
    final glucoseDao = GetIt.instance<GlucoseReadingDao>();
    final insulinDao = GetIt.instance<InsulinDoseDao>();

    final mealTime = widget.meal.eventTime;
    final windowStart = mealTime.subtract(const Duration(minutes: _beforeMin));
    final windowEnd = mealTime.add(const Duration(minutes: _afterMin));

    // CGM v okně (vzestupně dle času).
    final cgm = await glucoseDao.getByTimeRange(
      from: windowStart,
      to: windowEnd,
    );

    // Dávky pro IOB: musíme nabrat i dávky až DIA (4,5 h) PŘED začátkem okna,
    // aby IOB na začátku grafu zahrnoval i zbytkový insulin z dřívějška.
    // ⭐ B7 / A8: okno = max(DIA) aktivních parametrů (dřív pevných 300).
    final iobFrom = windowStart.subtract(
      Duration(minutes: IobCalculator.oknoMin),
    );
    final dosesForIob = await insulinDao.getByTimeRange(
      from: iobFrom,
      to: windowEnd,
    );

    // Dávky zobrazené jako markery = jen ty uvnitř viditelného okna.
    final dosesInWindow = dosesForIob
        .where(
          (d) =>
              !d.timestamp.isBefore(windowStart) &&
              !d.timestamp.isAfter(windowEnd),
        )
        .toList()
      ..sort((a, b) => a.timestamp.compareTo(b.timestamp));

    // IOB křivka — vzorkuj po _iobStepMin minutách.
    final iobSpots = <FlSpot>[];
    for (var m = -_beforeMin; m <= _afterMin; m += _iobStepMin) {
      final t = mealTime.add(Duration(minutes: m));
      final iob = IobCalculator.calculateIob(dosesForIob, now: t);
      iobSpots.add(FlSpot(m.toDouble(), iob));
    }

    return _MealContext(
      cgm: cgm,
      dosesInWindow: dosesInWindow,
      iobSpots: iobSpots,
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final meal = widget.meal;
    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.mealDetailTitle),
      ),
      body: FutureBuilder<_MealContext>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return const Center(child: CircularProgressIndicator());
          }
          if (snap.hasError) {
            return Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  l10n.mealDetailLoadError('${snap.error}'),
                  style: TextStyle(color: context.gb.text2),
                ),
              ),
            );
          }
          final ctx = snap.data!;
          return ListView(
            // H5 UI-fix: tato stránka žije UVNITŘ StatefulShellRoute (větev
            // Deník), takže nad ní pořád visí centrální „+" FAB z MainScaffoldu
            // (centerDocked). Bez extra spodního odsazení by vyvýšený FAB
            // překrýval legendu grafu (poslední child). 96px = přesah FABu
            // (~31px nad lištou) + jeho záře + komfortní mezera.
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 96),
            children: [
              _MealHeader(meal: meal),
              const SizedBox(height: 16),
              _DosesSection(doses: ctx.dosesInWindow, mealTime: meal.eventTime),
              const SizedBox(height: 20),
              Text(
                l10n.mealDetailChartTitle,
                style: TextStyle(
                  color: context.gb.text,
                  fontSize: 15,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                l10n.mealDetailChartWindow,
                style: TextStyle(color: context.gb.text3, fontSize: 12),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 280,
                child: _MealCgmIobChart(
                  mealTime: meal.eventTime,
                  cgm: ctx.cgm,
                  iobSpots: ctx.iobSpots,
                  doses: ctx.dosesInWindow,
                  beforeMin: _beforeMin,
                  afterMin: _afterMin,
                ),
              ),
              const SizedBox(height: 12),
              const _ChartLegend(),
            ],
          );
        },
      ),
    );
  }
}

/// Hlavička: název + porce + čas jídla.
class _MealHeader extends StatelessWidget {
  const _MealHeader({required this.meal});
  final MealEventRow meal;

  @override
  Widget build(BuildContext context) {
    final t = meal.eventTime.isUtc ? meal.eventTime.toLocal() : meal.eventTime;
    final dateStr = '${t.day}.${t.month}.${t.year}';
    final timeStr =
        '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: context.gb.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: context.gb.border),
      ),
      child: Row(
        children: [
          Icon(Icons.restaurant, color: context.gb.gluIn, size: 28),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  meal.mealNameSnapshot,
                  style: TextStyle(
                    color: context.gb.text,
                    fontSize: 17,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  '${desetinnaCarkaVTextuUi(context, '${meal.portionValue}')} '
                  '${meal.portionUnit}  ·  '
                  '$dateStr  $timeStr',
                  style: TextStyle(color: context.gb.text2, fontSize: 13),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Sekce s napíchnutými dávkami v okně.
class _DosesSection extends StatelessWidget {
  const _DosesSection({required this.doses, required this.mealTime});
  final List<InsulinDoseRow> doses;
  final DateTime mealTime;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    if (doses.isEmpty) {
      return Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: context.gb.surface,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: context.gb.border),
        ),
        child: Text(
          l10n.mealDetailNoDoses,
          style: TextStyle(color: context.gb.text3, fontSize: 13),
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          l10n.mealDetailDosesTitle,
          style: TextStyle(
            color: context.gb.text,
            fontSize: 15,
            fontWeight: FontWeight.w700,
          ),
        ),
        const SizedBox(height: 8),
        ...doses.map((d) => _doseRow(context, d, l10n)),
      ],
    );
  }

  Widget _doseRow(BuildContext context, InsulinDoseRow d, AppLocalizations l10n) {
    final offsetMin = d.timestamp.difference(mealTime).inMinutes;
    final String timing;
    if (offsetMin < -5) {
      timing = l10n.mealDetailPreBolus(offsetMin.abs());
    } else if (offsetMin <= 5) {
      timing = l10n.mealDetailAtMeal;
    } else {
      timing = l10n.mealDetailAfterMeal(offsetMin);
    }
    final isRapid = d.insulinType == 'rapid';
    final typeLabel = isRapid
        ? l10n.mealDetailRapid
        : (d.insulinType == 'long' ? l10n.mealDetailLong : d.insulinType);
    final t = d.timestamp.isUtc ? d.timestamp.toLocal() : d.timestamp;
    final timeStr =
        '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: context.gb.surface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: context.gb.border),
      ),
      child: Row(
        children: [
          Icon(Icons.vaccines,
              size: 20, color: isRapid ? context.gb.copper.accent : context.gb.gluHigh,),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${mmolText(d.amount, l10n.localeName.split('_').first)} U $typeLabel'
                  '${d.isPrime ? '  ·  ${l10n.mealDetailPrime}' : ''}',
                  style: TextStyle(
                      color: context.gb.text, fontSize: 14, fontWeight: FontWeight.w600,),
                ),
                Text(timing,
                    style: TextStyle(color: context.gb.text3, fontSize: 12),),
              ],
            ),
          ),
          Text(timeStr,
              style: TextStyle(color: context.gb.text2, fontSize: 13),),
        ],
      ),
    );
  }
}

/// Legenda grafu.
class _ChartLegend extends StatelessWidget {
  const _ChartLegend();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Row(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        _LegendDot(color: context.gb.gluIn, label: 'CGM (mmol/L)'),
        const SizedBox(width: 16),
        _LegendDot(color: context.gb.copper.accent, label: 'IOB (U)'),
        const SizedBox(width: 16),
        _LegendDot(color: context.gb.gluHigh, label: l10n.mealDetailLegendDose),
      ],
    );
  }
}

class _LegendDot extends StatelessWidget {
  const _LegendDot({required this.color, required this.label});
  final Color color;
  final String label;
  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 12,
          height: 4,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(2),
          ),
        ),
        const SizedBox(width: 6),
        Text(label,
            style: TextStyle(color: context.gb.text3, fontSize: 11),),
      ],
    );
  }
}

/// Dvouosý graf: CGM (levá osa, mmol/L) + IOB (pravá osa, U).
/// Osa X = minuty relativně k času jídla (0 = jídlo).
class _MealCgmIobChart extends StatelessWidget {
  const _MealCgmIobChart({
    required this.mealTime,
    required this.cgm,
    required this.iobSpots,
    required this.doses,
    required this.beforeMin,
    required this.afterMin,
  });

  final DateTime mealTime;
  final List<GlucoseReadingRow> cgm;
  final List<FlSpot> iobSpots;
  final List<InsulinDoseRow> doses;
  final int beforeMin;
  final int afterMin;

  // Cílové pásmo (default — shodné s dashboardem).
  static const double _targetLow = 3.9;
  static const double _targetHigh = 10.0;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    // CGM body → (minuty od jídla, mmol/L).
    final cgmSpots = <FlSpot>[];
    for (final r in cgm) {
      final m = r.timestamp.difference(mealTime).inMinutes.toDouble();
      cgmSpots.add(FlSpot(m, r.value));
    }
    cgmSpots.sort((a, b) => a.x.compareTo(b.x));

    if (cgmSpots.isEmpty && iobSpots.every((s) => s.y == 0)) {
      return Center(
        child: Text(
          l10n.mealDetailNoData,
          style: TextStyle(color: context.gb.text3, fontSize: 13),
        ),
      );
    }

    // Levá osa (CGM): dynamický rozsah s ohledem na prahy.
    double cgmMin = 3.0, cgmMax = 12.0;
    if (cgmSpots.isNotEmpty) {
      final ys = cgmSpots.map((s) => s.y);
      final dMin = ys.reduce((a, b) => a < b ? a : b);
      final dMax = ys.reduce((a, b) => a > b ? a : b);
      cgmMin = (dMin - 1.0).clamp(2.0, 20.0);
      cgmMax = (dMax + 1.0).clamp(4.0, 24.0);
      if (cgmMin > _targetLow - 0.5) cgmMin = _targetLow - 0.5;
      if (cgmMax < _targetHigh + 0.5) cgmMax = _targetHigh + 0.5;
    }
    if (cgmMax - cgmMin < 4.0) cgmMax = cgmMin + 4.0;

    // Pravá osa (IOB): 0..max(IOB) s drobným paddingem.
    final iobMaxRaw =
        iobSpots.fold<double>(0, (m, s) => s.y > m ? s.y : m);
    final iobMax = iobMaxRaw < 1.0 ? 1.0 : (iobMaxRaw * 1.2);

    // Přemapuj IOB na měřítko levé osy, ať obě křivky bydlí v jednom plátně.
    // y_left = cgmMin + (iob / iobMax) * (cgmMax - cgmMin)
    double iobToLeft(double iob) =>
        cgmMin + (iob / iobMax) * (cgmMax - cgmMin);
    final iobScaled =
        iobSpots.map((s) => FlSpot(s.x, iobToLeft(s.y))).toList();

    const timeInterval = 60.0; // popisek po hodině

    return LineChart(
      LineChartData(
        minX: -beforeMin.toDouble(),
        maxX: afterMin.toDouble(),
        minY: cgmMin,
        maxY: cgmMax,
        lineTouchData: const LineTouchData(enabled: false),
        gridData: FlGridData(
          show: true,
          drawVerticalLine: true,
          verticalInterval: timeInterval,
          getDrawingVerticalLine: (v) => FlLine(
            color: context.gb.border.withValues(alpha: 0.6),
            strokeWidth: 0.8,
            dashArray: const [3, 5],
          ),
          drawHorizontalLine: true,
          horizontalInterval: 2.0,
          getDrawingHorizontalLine: (v) {
            if ((v - _targetLow).abs() < 0.01 ||
                (v - _targetHigh).abs() < 0.01) {
              return FlLine(
                color: v < (_targetLow + _targetHigh) / 2
                    ? context.gb.gluLow.withValues(alpha: 0.5)
                    : context.gb.gluHigh.withValues(alpha: 0.5),
                strokeWidth: 1.2,
                dashArray: const [5, 3],
              );
            }
            return FlLine(
              color: context.gb.border.withValues(alpha: 0.7),
              strokeWidth: 0.7,
              dashArray: const [3, 5],
            );
          },
        ),
        borderData: FlBorderData(show: false),
        titlesData: FlTitlesData(
          // Levá osa = CGM mmol/L
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 30,
              interval: 2.0,
              getTitlesWidget: (value, _) {
                if (value <= cgmMin || value >= cgmMax) {
                  return const SizedBox.shrink();
                }
                if (value == value.roundToDouble()) {
                  return Text(
                    value.toInt().toString(),
                    style: TextStyle(fontSize: 10, color: context.gb.text3),
                  );
                }
                return const SizedBox.shrink();
              },
            ),
          ),
          // Pravá osa = IOB U (přepočet zpět z měřítka levé osy)
          rightTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 30,
              interval: (cgmMax - cgmMin) / 4,
              getTitlesWidget: (value, _) {
                if (value <= cgmMin || value >= cgmMax) {
                  return const SizedBox.shrink();
                }
                final iobVal = (value - cgmMin) / (cgmMax - cgmMin) * iobMax;
                return Text(
                  mmolUi(context, iobVal), // 🔢 N10
                  style: TextStyle(fontSize: 9, color: context.gb.copper.accent),
                );
              },
            ),
          ),
          topTitles:
              const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 22,
              interval: timeInterval,
              getTitlesWidget: (value, _) {
                final m = value.round();
                if (m % 60 != 0) return const SizedBox.shrink();
                final h = m ~/ 60;
                final label = h == 0
                    ? l10n.mealDetailMealMarker
                    : '${h > 0 ? "+" : ""}${h}h';
                return Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    label,
                    style: TextStyle(fontSize: 9, color: context.gb.text3),
                  ),
                );
              },
            ),
          ),
        ),
        rangeAnnotations: RangeAnnotations(
          horizontalRangeAnnotations: [
            HorizontalRangeAnnotation(
              y1: cgmMin,
              y2: _targetLow,
              color: context.gb.gluLow.withValues(alpha: 0.06),
            ),
            HorizontalRangeAnnotation(
              y1: _targetLow,
              y2: _targetHigh,
              color: context.gb.gluIn.withValues(alpha: 0.05),
            ),
            HorizontalRangeAnnotation(
              y1: _targetHigh,
              y2: cgmMax,
              color: context.gb.gluHigh.withValues(alpha: 0.06),
            ),
          ],
        ),
        extraLinesData: ExtraLinesData(
          verticalLines: _buildMarkers(context, l10n),
        ),
        lineBarsData: [
          // IOB křivka (accent) — kreslíme první, ať je pod CGM.
          LineChartBarData(
            spots: iobScaled,
            isCurved: true,
            preventCurveOverShooting: true,
            color: context.gb.copper.accent.withValues(alpha: 0.9),
            barWidth: 2.0,
            dotData: const FlDotData(show: false),
            belowBarData: BarAreaData(
              show: true,
              color: context.gb.copper.accent.withValues(alpha: 0.08),
            ),
            dashArray: const [4, 3],
          ),
          // CGM křivka (zelená), jen pokud máme data.
          if (cgmSpots.isNotEmpty)
            LineChartBarData(
              spots: cgmSpots,
              isCurved: cgmSpots.length > 2,
              preventCurveOverShooting: true,
              color: context.gb.gluIn,
              barWidth: 2.5,
              dotData: FlDotData(show: cgmSpots.length == 1),
            ),
        ],
      ),
    );
  }

  /// Svislé markery: čas jídla (x=0) + každá dávka.
  List<VerticalLine> _buildMarkers(BuildContext context, AppLocalizations l10n) {
    final lines = <VerticalLine>[
      VerticalLine(
        x: 0,
        color: context.gb.gluIn.withValues(alpha: 0.8),
        strokeWidth: 1.6,
        label: VerticalLineLabel(
          show: true,
          alignment: Alignment.topLeft,
          padding: const EdgeInsets.only(left: 2, bottom: 2),
          style: TextStyle(
            fontSize: 8,
            color: context.gb.gluIn,
            fontWeight: FontWeight.w700,
          ),
          labelResolver: (_) => l10n.mealDetailMealMarker,
        ),
      ),
    ];
    for (final d in doses) {
      final x = d.timestamp.difference(mealTime).inMinutes.toDouble();
      if (x < -beforeMin || x > afterMin) continue;
      lines.add(
        VerticalLine(
          x: x,
          color: context.gb.gluHigh.withValues(alpha: 0.7),
          strokeWidth: 1.2,
          dashArray: const [4, 4],
          label: VerticalLineLabel(
            show: true,
            alignment: Alignment.topRight,
            padding: const EdgeInsets.only(left: 2, bottom: 2),
            style: TextStyle(
              fontSize: 8,
              color: context.gb.gluHigh,
              fontWeight: FontWeight.w600,
            ),
            labelResolver: (_) => '${d.amount.toStringAsFixed(0)}U',
          ),
        ),
      );
    }
    return lines;
  }
}
