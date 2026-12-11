import 'dart:io';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/nutrition/nutrition_values.dart'; // T2-C
import 'package:mobile/core/services/food_photo_service.dart';
import 'package:mobile/core/services/meal_event_photo_service.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/nutrition_fields.dart'; // T2-C
import 'package:mobile/utils/iob_calculator.dart';

/// H5 + katalog jídel (2026-06): SDÍLENÝ widget pro jeden „výskyt jídla".
///
/// Zobrazí, jak konkrétní zaznamenané jídlo dopadlo na glykémii: CGM křivka
/// (1 h před až 4 h po) + IOB (počítáno lokálně, IobCalculator).
///
/// 2026-07 (UX): kromě cílového jídla + jeho dávek ukáže KOMPLETNÍ obrázek
/// okna — VŠECHNY události, které do okna spadly: ostatní jídla, všechny
/// dávky i léčbu hypo (záchranné cukry). Vykresleny jsou jak v seznamu
/// („Události v okně"), tak jako svislé markery v grafu (odlišené barvou;
/// cílové jídlo zvýrazněné). Zdroj = lokální Drift (meal_events,
/// insulin_doses, rescue_events) filtrované na okno výskytu.
///
/// Používá se na dvou místech bez duplikace logiky:
///  • ČÁST 1 — detail jídla v katalogu (proklik z „Historie"),
///  • ČÁST 3 — carousel historických výskytů u bolus doporučení (H5).
///
/// Pozn.: graf (CGM + IOB) je vytažen z `meal_detail_page.dart`, aby se
/// kód grafu sdílel. Okno je 1 h před → 4 h po (zadání H5).
///
/// Tento widget NEMÁ Scaffold — vkládá se do existujícího layoutu
/// (stránky detailu i stránky carouselu). Pro samostatné otevření přes
/// `Navigator.push` použij [MealOccurrencePage].
class MealOccurrenceView extends StatefulWidget {
  const MealOccurrenceView({
    super.key,
    required this.occurrence,
    this.showHeader = true,
    this.chartHeight = 260,
    this.padding = const EdgeInsets.all(16),
  });

  /// Konkrétní výskyt jídla (řádek z meal_events).
  final MealEventRow occurrence;

  /// Zda zobrazit hlavičku s názvem/porcí/časem (v carouselu se hlavička
  /// řeší vně, takže ji lze vypnout).
  final bool showHeader;

  final double chartHeight;
  final EdgeInsetsGeometry padding;

  @override
  State<MealOccurrenceView> createState() => _MealOccurrenceViewState();
}

/// Načtená data pro jeden výskyt.
///
/// 2026-07 (UX): kromě CGM/IOB a napíchnutých dávek nese i OSTATNÍ události,
/// které padly do stejného okna — jiná jídla a záchranné cukry (léčba hypo).
/// Díky tomu je u každého výskytu vidět kompletní obrázek, ne jen cílové jídlo.
class _OccurrenceContext {
  final List<GlucoseReadingRow> cgm;
  final List<InsulinDoseRow> dosesInWindow;
  // Jiná jídla v okně (BEZ cílového výskytu — ten se řeší zvlášť/zvýrazněně).
  final List<MealEventRow> otherMealsInWindow;
  // Záchranné cukry / léčba hypo v okně.
  final List<RescueEventRow> rescuesInWindow;
  final List<FlSpot> iobSpots;
  const _OccurrenceContext({
    required this.cgm,
    required this.dosesInWindow,
    required this.otherMealsInWindow,
    required this.rescuesInWindow,
    required this.iobSpots,
  });
}

class _MealOccurrenceViewState extends State<MealOccurrenceView> {
  // Okno kolem jídla (H5: 1 h před, 4 h po).
  static const int _beforeMin = 60;
  static const int _afterMin = 240;
  // Krok vzorkování IOB křivky (minuty).
  static const int _iobStepMin = 5;

  late Future<_OccurrenceContext> _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  @override
  void didUpdateWidget(covariant MealOccurrenceView oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Pokud carousel přepne na jiný výskyt do stejného State, načti znovu.
    if (oldWidget.occurrence.localId != widget.occurrence.localId) {
      _future = _load();
    }
  }

  Future<_OccurrenceContext> _load() async {
    final glucoseDao = GetIt.instance<GlucoseReadingDao>();
    final insulinDao = GetIt.instance<InsulinDoseDao>();
    final mealEventDao = GetIt.instance<MealEventDao>();
    final rescueDao = GetIt.instance<RescueEventDao>();

    final mealTime = widget.occurrence.eventTime;
    final windowStart = mealTime.subtract(const Duration(minutes: _beforeMin));
    final windowEnd = mealTime.add(const Duration(minutes: _afterMin));

    // CGM v okně (vzestupně dle času).
    final cgm = await glucoseDao.getByTimeRange(
      from: windowStart,
      to: windowEnd,
    );

    // Dávky pro IOB: musíme nabrat i dávky až DIA PŘED začátkem okna,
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

    // 2026-07 (UX): OSTATNÍ jídla ve stejném okně (BEZ cílového výskytu).
    // Filtrujeme dle localId, ať se cílové jídlo neduplikuje s hlavičkou/x=0.
    final mealsInWindow = await mealEventDao.getByDateRange(
      from: windowStart,
      to: windowEnd,
    );
    final otherMeals = mealsInWindow
        .where((m) => m.localId != widget.occurrence.localId)
        .toList()
      ..sort((a, b) => a.eventTime.compareTo(b.eventTime));

    // Záchranné cukry / léčba hypo ve stejném okně.
    final rescues = (await rescueDao.getByTimeRange(
      from: windowStart,
      to: windowEnd,
    ))..sort((a, b) => a.timestamp.compareTo(b.timestamp));

    // IOB křivka — vzorkuj po _iobStepMin minutách.
    final iobSpots = <FlSpot>[];
    for (var m = -_beforeMin; m <= _afterMin; m += _iobStepMin) {
      final t = mealTime.add(Duration(minutes: m));
      final iob = IobCalculator.calculateIob(dosesForIob, now: t);
      iobSpots.add(FlSpot(m.toDouble(), iob));
    }

    return _OccurrenceContext(
      cgm: cgm,
      dosesInWindow: dosesInWindow,
      otherMealsInWindow: otherMeals,
      rescuesInWindow: rescues,
      iobSpots: iobSpots,
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final meal = widget.occurrence;
    return FutureBuilder<_OccurrenceContext>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return SizedBox(
            height: widget.chartHeight + 120,
            child: const Center(child: CircularProgressIndicator()),
          );
        }
        if (snap.hasError) {
          return Padding(
            padding: widget.padding,
            child: Text(
              l10n.mealDetailLoadError('${snap.error}'),
              style: TextStyle(color: context.gb.text2),
            ),
          );
        }
        final ctx = snap.data!;
        return ListView(
          padding: widget.padding,
          children: [
            if (widget.showHeader) ...[
              _OccurrenceHeader(meal: meal),
              const SizedBox(height: 16),
            ],
            // 2026-07 (UX): kompletní časová osa VŠECH událostí v okně —
            // cílové jídlo (zvýrazněné), ostatní jídla, dávky i léčba hypo.
            _WindowEventsSection(
              occurrence: meal,
              doses: ctx.dosesInWindow,
              otherMeals: ctx.otherMealsInWindow,
              rescues: ctx.rescuesInWindow,
              mealTime: meal.eventTime,
            ),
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
              l10n.mealOccurrenceChartWindow,
              style: TextStyle(color: context.gb.text3, fontSize: 12),
            ),
            const SizedBox(height: 12),
            SizedBox(
              height: widget.chartHeight,
              child: _MealCgmIobChart(
                mealTime: meal.eventTime,
                cgm: ctx.cgm,
                iobSpots: ctx.iobSpots,
                doses: ctx.dosesInWindow,
                otherMeals: ctx.otherMealsInWindow,
                rescues: ctx.rescuesInWindow,
                beforeMin: _beforeMin,
                afterMin: _afterMin,
              ),
            ),
            const SizedBox(height: 12),
            const _ChartLegend(),
          ],
        );
      },
    );
  }
}

/// Thin Scaffold wrapper — pro otevření jednoho výskytu přes Navigator.push
/// (ČÁST 1: proklik z „Historie" v detailu jídla).
class MealOccurrencePage extends StatelessWidget {
  const MealOccurrencePage({super.key, required this.occurrence});

  final MealEventRow occurrence;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(AppLocalizations.of(context)!.mealOccurrenceTitle),
      ),
      body: MealOccurrenceView(occurrence: occurrence),
    );
  }
}

/// Hlavička: název + porce/sacharidy + čas jídla.
class _OccurrenceHeader extends StatelessWidget {
  const _OccurrenceHeader({required this.meal});
  final MealEventRow meal;

  String? _textSnimku(BuildContext context) => kratkyTextVyzivy(
        AppLocalizations.of(context)!,
        NutritionValues.zeZaznamu(meal),
        sacharidy: true,
      );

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
          // V5 (audit 2026-07): serverová fotka KONKRÉTNÍHO výskytu (dle
          // serverId) má přednost; fallback = lokální katalogová fotka jídla.
          _OccurrenceThumb(occurrence: meal),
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
                // ⭐ T2-C (O4b A): snímek výživy z doby zápisu — jen známé
                // hodnoty; bez snímku se řádek nekreslí (⛔ žádné nuly).
                if (_textSnimku(context) case final snimek?) ...[
                  const SizedBox(height: 2),
                  Text(
                    snimek,
                    key: const Key('t2c_snimek_vyzivy'),
                    style: TextStyle(color: context.gb.text3, fontSize: 12),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// V5 (audit 2026-07): miniatura fotky výskytu jídla. Preferuje serverovou
/// fotku meal_eventu (staženou do cache dle serverId), jinak lokální
/// katalogovou fotku (FoodPhotoService dle mealId), jinak ikonu jídla.
class _OccurrenceThumb extends StatelessWidget {
  const _OccurrenceThumb({required this.occurrence});
  final MealEventRow occurrence;

  /// Hrana miniatury v logických pixelech. Dřív volitelný parametr, který
  /// žádné volání nikdy nepředalo — hodnota se nemění.
  final double size = 44;

  Future<String?> _resolve() async {
    final sid = occurrence.serverId;
    if (sid != null) {
      final server = await MealEventPhotoService.getPhotoPath(sid);
      if (server != null) return server;
    }
    return FoodPhotoService.getPhotoPath(occurrence.mealId);
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<String?>(
      future: _resolve(),
      builder: (ctx, snap) {
        final path = snap.data;
        if (path != null) {
          return ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: Image.file(
              File(path),
              width: size,
              height: size,
              fit: BoxFit.cover,
            ),
          );
        }
        return Icon(Icons.restaurant, color: context.gb.gluIn, size: size * 0.64);
      },
    );
  }
}

/// Druh události v okně výskytu (řídí ikonu/barvu + zvýraznění cílového jídla).
enum _EvKind { targetMeal, meal, dose, rescue }

/// Jedna položka časové osy okna výskytu (sjednocený model pro jídla, dávky
/// i léčbu hypo, ať se seznam vykreslí jedním řádkovým builderem).
class _WindowEvent {
  const _WindowEvent({
    required this.time,
    required this.kind,
    required this.icon,
    required this.color,
    required this.title,
    this.subtitle,
  });
  final DateTime time;
  final _EvKind kind;
  final IconData icon;
  final Color color;
  final String title;
  final String? subtitle;
}

/// Časový offset obecné události vůči jídlu (kladné = po jídle).
String _casUdalosti(
  AppLocalizations l10n, {
  required DateTime t,
  required DateTime mealTime,
}) {
  final off = t.difference(mealTime).inMinutes;
  if (off < -1) return l10n.mealOccurrenceBeforeMeal(off.abs());
  if (off <= 1) return l10n.mealDetailAtMeal;
  return l10n.mealDetailAfterMeal(off);
}

/// ⭐ RUN5-NAL N7 (31. 10. 2026): čas dávky vůči jídlu. „Pre-bolus" jen
/// u RYCHLÉHO inzulinu — dlouhý (bazál) dostal dřív „pre-bolus 47 min před
/// jídlem", ač s jídlem nesouvisí ⇒ teď obyčejné „47 min před jídlem".
/// ⛔ Jen text, nic se tím nepočítá.
@visibleForTesting
String casDavkyUJidla(
  AppLocalizations l10n, {
  required String? insulinType,
  required DateTime t,
  required DateTime mealTime,
}) {
  if (insulinType != 'rapid') {
    return _casUdalosti(l10n, t: t, mealTime: mealTime);
  }
  final off = t.difference(mealTime).inMinutes;
  if (off < -5) return l10n.mealDetailPreBolus(off.abs());
  if (off <= 5) return l10n.mealDetailAtMeal;
  return l10n.mealDetailAfterMeal(off);
}

/// 2026-07 (UX): sekce „Události v okně" — KOMPLETNÍ časová osa všeho, co padlo
/// do okna výskytu (1 h před → 4 h po). Neomezuje se na cílové jídlo + jeho
/// dávky: ukáže i ostatní jídla, všechny dávky a léčbu hypo (záchranné cukry),
/// ať má uživatel u každého výskytu úplný obrázek. Cílové jídlo je zvýrazněné.
class _WindowEventsSection extends StatelessWidget {
  const _WindowEventsSection({
    required this.occurrence,
    required this.doses,
    required this.otherMeals,
    required this.rescues,
    required this.mealTime,
  });

  final MealEventRow occurrence;
  final List<InsulinDoseRow> doses;
  final List<MealEventRow> otherMeals;
  final List<RescueEventRow> rescues;
  final DateTime mealTime;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final events = <_WindowEvent>[];

    // Cílové jídlo (zvýrazněné, x=0).
    events.add(_WindowEvent(
      time: occurrence.eventTime,
      kind: _EvKind.targetMeal,
      icon: Icons.restaurant,
      color: context.gb.gluIn,
      title:
          '${occurrence.mealNameSnapshot}  ·  ${l10n.mealOccurrenceThisMeal}',
      subtitle:
          '${_num(occurrence.portionValue, l10n)} ${occurrence.portionUnit}',
    ),);

    // Ostatní jídla v okně.
    for (final m in otherMeals) {
      events.add(_WindowEvent(
        time: m.eventTime,
        kind: _EvKind.meal,
        icon: Icons.lunch_dining,
        color: context.gb.info,
        title: m.mealNameSnapshot,
        subtitle: '${_num(m.portionValue, l10n)} ${m.portionUnit}'
            '  ·  ${_timing(m.eventTime, l10n)}',
      ),);
    }

    // Dávky inzulínu v okně.
    for (final d in doses) {
      final isRapid = d.insulinType == 'rapid';
      final typeLabel = isRapid
          ? l10n.mealDetailRapid
          : (d.insulinType == 'long' ? l10n.mealDetailLong : d.insulinType);
      events.add(_WindowEvent(
        time: d.timestamp,
        kind: _EvKind.dose,
        icon: Icons.vaccines,
        color: context.gb.gluHigh,
        // 🔢 N10 (31. 10. 2026): desetinná čárka podle jazyka.
        title: '${mmolText(d.amount, _jazyk(l10n))} U $typeLabel'
            '${d.isPrime ? '  ·  ${l10n.mealDetailPrime}' : ''}',
        // ⭐ RUN5-NAL N7 (31. 10. 2026): „pre-bolus" jen u rychlého
        // inzulinu — dlouhý (bazál) dostane obyčejné „X min před jídlem".
        subtitle: casDavkyUJidla(
          l10n,
          insulinType: d.insulinType,
          t: d.timestamp,
          mealTime: mealTime,
        ),
      ),);
    }

    // Léčba hypo / záchranné cukry v okně.
    for (final r in rescues) {
      final unitLabel = r.unitType == 'kostky'
          ? l10n.mealOccurrenceSugarCubes
          : r.unitType == 'lzicky'
              ? l10n.mealOccurrenceHoneySpoons
              : '';
      final amountStr = r.amount != null
          ? '${mmolText(r.amount!, _jazyk(l10n))} $unitLabel'.trim()
          : l10n.mealOccurrenceHypoTreatment;
      events.add(_WindowEvent(
        time: r.timestamp,
        kind: _EvKind.rescue,
        icon: Icons.healing,
        color: context.gb.gluLow,
        title: amountStr,
        subtitle: r.note != null && r.note!.isNotEmpty
            ? '${_timing(r.timestamp, l10n)}  ·  ${r.note}'
            : _timing(r.timestamp, l10n),
      ),);
    }

    events.sort((a, b) => a.time.compareTo(b.time));

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Text(
              l10n.mealOccurrenceEventsTitle,
              style: TextStyle(
                color: context.gb.text,
                fontSize: 15,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(width: 6),
            Text(
              '(${events.length})',
              style: TextStyle(color: context.gb.text3, fontSize: 13),
            ),
          ],
        ),
        const SizedBox(height: 8),
        ...events.map((e) => _eventRow(context, e)),
      ],
    );
  }

  /// Časový offset události vůči jídlu (kladné = po jídle).
  String _timing(DateTime t, AppLocalizations l10n) =>
      _casUdalosti(l10n, t: t, mealTime: mealTime);

  /// Hezčí čísla porcí (1.0 → „1", 1.5 → „1.5").
  String _num(double v, AppLocalizations l10n) => v == v.roundToDouble()
      ? v.toInt().toString()
      : desetinnaCarkaVTextu(v.toString(), _jazyk(l10n)); // 🔢 N10

  /// 🔢 N10: jazyk aplikace pro desetinnou čárku (cs / sk čárka, en tečka).
  static String _jazyk(AppLocalizations l10n) =>
      l10n.localeName.split('_').first;

  Widget _eventRow(BuildContext context, _WindowEvent e) {
    final t = e.time.isUtc ? e.time.toLocal() : e.time;
    final timeStr =
        '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
    final highlighted = e.kind == _EvKind.targetMeal;
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: highlighted ? context.gb.gluInTint : context.gb.surface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: highlighted ? context.gb.gluIn.withValues(alpha: 0.45) : context.gb.border,
        ),
      ),
      child: Row(
        children: [
          Icon(e.icon, size: 20, color: e.color),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  e.title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: context.gb.text,
                    fontSize: 14,
                    fontWeight:
                        highlighted ? FontWeight.w700 : FontWeight.w600,
                  ),
                ),
                if (e.subtitle != null && e.subtitle!.isNotEmpty)
                  Text(
                    e.subtitle!,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: context.gb.text3, fontSize: 12),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          Text(
            timeStr,
            style: TextStyle(color: context.gb.text2, fontSize: 13),
          ),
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
    // 2026-07 (UX): legenda pokrývá i markery ostatních událostí v okně.
    // Wrap (ne Row) — 5 položek se na úzkém displeji zalomí místo overflow.
    final l10n = AppLocalizations.of(context)!;
    return Wrap(
      alignment: WrapAlignment.center,
      spacing: 14,
      runSpacing: 6,
      children: [
        _LegendDot(
          color: context.gb.gluIn,
          label: 'CGM · ${l10n.mealOccurrenceThisMeal}',
        ),
        _LegendDot(color: context.gb.copper.accent, label: 'IOB (U)'),
        _LegendDot(color: context.gb.gluHigh, label: l10n.mealDetailLegendDose),
        _LegendDot(color: context.gb.info, label: l10n.mealOccurrenceOtherMeal),
        _LegendDot(color: context.gb.gluLow, label: l10n.mealOccurrenceLegendHypo),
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
        Text(
          label,
          style: TextStyle(color: context.gb.text3, fontSize: 11),
        ),
      ],
    );
  }
}

/// Dvouosý graf: CGM (levá osa, mmol/L) + IOB (pravá osa, U).
/// Osa X = minuty relativně k času jídla (0 = jídlo).
///
/// (Vytaženo z meal_detail_page.dart — sdílená logika grafu.)
class _MealCgmIobChart extends StatelessWidget {
  const _MealCgmIobChart({
    required this.mealTime,
    required this.cgm,
    required this.iobSpots,
    required this.doses,
    required this.otherMeals,
    required this.rescues,
    required this.beforeMin,
    required this.afterMin,
  });

  final DateTime mealTime;
  final List<GlucoseReadingRow> cgm;
  final List<FlSpot> iobSpots;
  final List<InsulinDoseRow> doses;
  // 2026-07 (UX): další události v okně, vykreslené jako svislé markery.
  final List<MealEventRow> otherMeals;
  final List<RescueEventRow> rescues;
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
    final iobMaxRaw = iobSpots.fold<double>(0, (m, s) => s.y > m ? s.y : m);
    final iobMax = iobMaxRaw < 1.0 ? 1.0 : (iobMaxRaw * 1.2);

    // Přemapuj IOB na měřítko levé osy, ať obě křivky bydlí v jednom plátně.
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

  /// Svislé markery pro VŠECHNY události v okně (list ↔ graf drží stejné barvy):
  /// zelená = cílové jídlo (x=0), modrá = jiné jídlo, jantarová = dávka,
  /// červená = léčba hypo. Události mimo viditelné okno se přeskočí.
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
    // Ostatní jídla v okně (modrá, tenká, tečkovaná).
    for (final m in otherMeals) {
      final x = m.eventTime.difference(mealTime).inMinutes.toDouble();
      if (x < -beforeMin || x > afterMin) continue;
      lines.add(
        VerticalLine(
          x: x,
          color: context.gb.info.withValues(alpha: 0.75),
          strokeWidth: 1.2,
          dashArray: const [2, 4],
          label: VerticalLineLabel(
            show: true,
            alignment: Alignment.topLeft,
            padding: const EdgeInsets.only(left: 2, bottom: 2),
            style: TextStyle(
              fontSize: 8,
              color: context.gb.info,
              fontWeight: FontWeight.w600,
            ),
            labelResolver: (_) => '🍴',
          ),
        ),
      );
    }
    // Dávky inzulínu (jantarová, čárkovaná).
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
    // Léčba hypo / záchranné cukry (červená, čárkovaná, popisek dole).
    for (final r in rescues) {
      final x = r.timestamp.difference(mealTime).inMinutes.toDouble();
      if (x < -beforeMin || x > afterMin) continue;
      lines.add(
        VerticalLine(
          x: x,
          color: context.gb.gluLow.withValues(alpha: 0.75),
          strokeWidth: 1.2,
          dashArray: const [4, 4],
          label: VerticalLineLabel(
            show: true,
            alignment: Alignment.bottomRight,
            padding: const EdgeInsets.only(left: 2, top: 2),
            style: TextStyle(
              fontSize: 8,
              color: context.gb.gluLow,
              fontWeight: FontWeight.w700,
            ),
            labelResolver: (_) => '🍬',
          ),
        ),
      );
    }
    return lines;
  }
}
