// PHASE 2: "HbA1c & váha — vývoj" — two fl_chart line charts reading from the
// local Drift DAOs (last 12 months). Mirrors chart usage in meal_detail_page /
// insulin_statistics_page.
import 'dart:async';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/account_scope.dart'; // P-01
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

class Hba1cWeightTrendPage extends StatefulWidget {
  const Hba1cWeightTrendPage({super.key});

  @override
  State<Hba1cWeightTrendPage> createState() => _Hba1cWeightTrendPageState();
}

class _Hba1cWeightTrendPageState extends State<Hba1cWeightTrendPage> {
  List<Hba1cRow> _hba1c = const [];
  List<WeightRow> _weight = const [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final to = DateTime.now();
    final from = DateTime(to.year - 1, to.month, to.day);
    final hba1c = await GetIt.instance<Hba1cDao>()
        .getByTimeRange(from: from, to: to, limit: 500);
    final weight = await GetIt.instance<WeightDao>()
        .getByTimeRange(from: from, to: to, limit: 500);
    // getByTimeRange returns DESC — chart wants chronological (ASC).
    hba1c.sort((a, b) => a.measuredAt.compareTo(b.measuredAt));
    weight.sort((a, b) => a.measuredAt.compareTo(b.measuredAt));
    if (!mounted) return;
    setState(() {
      _hba1c = hba1c;
      _weight = weight;
      _loading = false;
    });
  }

  /// PHASE 2: "+ add with date" — bottom sheet to log a dated HbA1c or weight
  /// reading. Writes offline-first via the DAO then fires a background sync.
  void _showAddSheet() {
    var isHba1c = true;
    final valC = TextEditingController();
    var date = DateTime.now();

    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.only(
            bottom: MediaQuery.of(ctx).viewInsets.bottom,
            left: 16, right: 16, top: 16,
          ),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            const Text('Přidat záznam',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),),
            const SizedBox(height: 12),
            SegmentedButton<bool>(
              segments: const [
                ButtonSegment(value: true, label: Text('HbA1c'),
                    icon: Icon(Icons.bloodtype),),
                ButtonSegment(value: false, label: Text('Váha'),
                    icon: Icon(Icons.monitor_weight),),
              ],
              selected: {isHba1c},
              onSelectionChanged: (s) => setSheet(() => isHba1c = s.first),
            ),
            const SizedBox(height: 12),
            ListTile(
              leading: const Icon(Icons.calendar_today),
              title: Text('${date.day}.${date.month}.${date.year}  '
                  '${date.hour.toString().padLeft(2, '0')}:${date.minute.toString().padLeft(2, '0')}'),
              trailing: const Icon(Icons.edit, size: 18),
              onTap: () async {
                final d = await showDatePicker(
                  context: ctx, initialDate: date,
                  firstDate: DateTime(2000),
                  lastDate: DateTime.now(),
                );
                if (d == null || !ctx.mounted) return;
                final t = await showTimePicker(
                  context: ctx, initialTime: TimeOfDay.fromDateTime(date),
                );
                if (t == null) return;
                setSheet(() =>
                    date = DateTime(d.year, d.month, d.day, t.hour, t.minute),);
              },
            ),
            const SizedBox(height: 8),
            TextField(
              controller: valC,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(
                labelText: isHba1c ? 'HbA1c (%)' : 'Váha (kg)',
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: () async {
                final v = double.tryParse(valC.text.replaceAll(',', '.'));
                final ok = isHba1c
                    ? (v != null && v >= 3.0 && v <= 20.0)
                    : (v != null && v >= 20 && v <= 300);
                if (!ok) {
                  ScaffoldMessenger.of(ctx).showSnackBar(
                    SnackBar(content: Text(isHba1c
                        ? 'HbA1c musí být 3–20 %'
                        : 'Váha musí být 20–300 kg',),),
                  );
                  return;
                }
                final now = DateTime.now();
                if (isHba1c) {
                  await GetIt.instance<Hba1cDao>().insertReading(
                    Hba1cTableCompanion.insert(
                      userId: GetIt.instance<AccountScope>().userId, // P-01
                      measuredAt: date,
                      value: v,
                      idempotencyKey: const Uuid().v4(),
                      createdAtLocal: now,
                      updatedAtLocal: now,
                    ),
                  );
                } else {
                  await GetIt.instance<WeightDao>().insertReading(
                    WeightTableCompanion.insert(
                      userId: GetIt.instance<AccountScope>().userId, // P-01
                      measuredAt: date,
                      value: v,
                      idempotencyKey: const Uuid().v4(),
                      createdAtLocal: now,
                      updatedAtLocal: now,
                    ),
                  );
                }
                unawaited(GetIt.instance<SyncService>()
                    .sync()
                    .then((_) {}, onError: (_) {}),);
                if (ctx.mounted) Navigator.pop(ctx);
                await _load();
              },
              icon: const Icon(Icons.check),
              label: const Text('Uložit'),
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(48),
              ),
            ),
            const SizedBox(height: 16),
          ],),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('HbA1c & váha — vývoj')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _showAddSheet,
        icon: const Icon(Icons.add),
        label: const Text('Přidat'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _load,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  const _SectionTitle('HbA1c (%) — posledních 12 měsíců'),
                  const SizedBox(height: 8),
                  _hba1c.isEmpty
                      ? const _EmptyHint('Zatím žádné hodnoty HbA1c.')
                      : SizedBox(
                          height: 220,
                          child: _buildChart(
                            points: _hba1c
                                .map((r) => (r.measuredAt, r.value))
                                .toList(),
                            color: SemanticColors.grafHba1c,
                            unit: '%',
                          ),
                        ),
                  const SizedBox(height: 32),
                  const _SectionTitle('Váha (kg) — posledních 12 měsíců'),
                  const SizedBox(height: 8),
                  _weight.isEmpty
                      ? const _EmptyHint('Zatím žádné hodnoty váhy.')
                      : SizedBox(
                          height: 220,
                          child: _buildChart(
                            points: _weight
                                .map((r) => (r.measuredAt, r.value))
                                .toList(),
                            color: SemanticColors.grafVaha,
                            unit: 'kg',
                          ),
                        ),
                  const SizedBox(height: 24),
                  Text(
                    'Body v grafu vznikají uložením váhy / HbA1c v profilu '
                    'nebo přidáním záznamu s datem.',
                    style: TextStyle(
                      fontSize: 12,
                      color: Theme.of(context)
                          .colorScheme
                          .onSurface
                          .withValues(alpha: 0.6),
                    ),
                  ),
                ],
              ),
            ),
    );
  }

  Widget _buildChart({
    required List<(DateTime, double)> points,
    required Color color,
    required String unit,
  }) {
    final first = points.first.$1;
    final spots = points
        .map((p) => FlSpot(
              p.$1.difference(first).inDays.toDouble(),
              p.$2,
            ),)
        .toList();

    final values = points.map((p) => p.$2).toList();
    var minY = values.reduce((a, b) => a < b ? a : b);
    var maxY = values.reduce((a, b) => a > b ? a : b);
    // Pad the y-axis so the line isn't glued to the edges.
    final pad = ((maxY - minY).abs() * 0.15).clamp(0.5, 1e9);
    minY -= pad;
    maxY += pad;
    final maxX = spots.last.x == 0 ? 1.0 : spots.last.x;

    return LineChart(
      LineChartData(
        minY: minY,
        maxY: maxY,
        minX: 0,
        maxX: maxX,
        gridData: const FlGridData(show: true, drawVerticalLine: false),
        borderData: FlBorderData(show: false),
        titlesData: FlTitlesData(
          topTitles:
              const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          rightTitles:
              const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 40,
              getTitlesWidget: (v, meta) => Text(
                mmolUi(context, v), // 🔢 N10
                style: TextStyle(fontSize: 9, color: context.gb.text3),
              ),
            ),
          ),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 28,
              interval: (maxX / 4).clamp(1, 1e9),
              getTitlesWidget: (v, meta) {
                final d = first.add(Duration(days: v.round()));
                return Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    '${d.day}.${d.month}.',
                    style: TextStyle(fontSize: 9, color: context.gb.text3),
                  ),
                );
              },
            ),
          ),
        ),
        lineTouchData: LineTouchData(
          touchTooltipData: LineTouchTooltipData(
            getTooltipItems: (spots) => spots
                .map((s) => LineTooltipItem(
                      '${mmolUi(context, s.y)} $unit',
                      const TextStyle(
                          color: Colors.white,
                          fontWeight: FontWeight.w600,),
                    ),)
                .toList(),
          ),
        ),
        lineBarsData: [
          LineChartBarData(
            spots: spots,
            isCurved: spots.length > 2,
            preventCurveOverShooting: true,
            color: color,
            barWidth: 2.5,
            dotData: FlDotData(show: spots.length <= 24),
            belowBarData: BarAreaData(
              show: true,
              color: color.withValues(alpha: 0.08),
            ),
          ),
        ],
      ),
    );
  }
}

class _SectionTitle extends StatelessWidget {
  const _SectionTitle(this.text);
  final String text;
  @override
  Widget build(BuildContext context) => Text(
        text,
        style: Theme.of(context).textTheme.titleSmall?.copyWith(
              color: Theme.of(context).colorScheme.primary,
              fontWeight: FontWeight.w700,
            ),
      );
}

class _EmptyHint extends StatelessWidget {
  const _EmptyHint(this.text);
  final String text;
  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: Theme.of(context)
              .colorScheme
              .surfaceContainerHighest
              .withValues(alpha: 0.3),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Text(
          text,
          style: TextStyle(fontSize: 13, color: context.gb.text3),
        ),
      );
}
