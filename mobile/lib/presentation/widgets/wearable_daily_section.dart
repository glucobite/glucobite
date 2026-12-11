// „Denní přehled z náramků" — vše, co server dodá z `/api/v1/wearables/daily`.
//
// ═════════════════════════════════════════════════════════════════════════
// TŘI ZÁSADY, KTERÉ TENHLE SOUBOR DRŽÍ
// ═════════════════════════════════════════════════════════════════════════
// 1. ⛔ **NULA NENÍ CHYBĚJÍCÍ HODNOTA.** „0 kroků" (den v posteli) a „kroky
//    neměřeny" jsou dvě různá tvrzení. Nula se proto vykreslí jako `0`,
//    kdežto chybějící metrika se buď nezobrazí vůbec (žádný zdroj ji neumí →
//    seznam „Neměřeno" v patičce), nebo poctivě napíše „neměřeno".
//    ⛔ NIKDY pomlčka a NIKDY dopočtená nula.
// 2. ⭐ **U KAŽDÉ HODNOTY JDE ZJISTIT ZDROJ.** U čísla je decentní odznak
//    („Garmin"), klepnutím se otevře detail se způsobem výpočtu a s tím,
//    kolik dnů dodal který zdroj. Bez toho nejde vysvětlit skok v datech po
//    výměně náramku.
// 3. ⭐ **SpO₂ VŽDY S POČTEM MĚŘENÍ.** „94 % ze 3 vzorků" a „ze 300" jsou
//    dvě jiná tvrzení. Když počet chybí, řekne se to nahlas — průměr se
//    nikdy nezobrazí jako holé číslo bez kontextu.
//
// ⛔ CO TENHLE SOUBOR NEDĚLÁ: nepočítá, nesčítá zdroje a nevstupuje do
// alarmů ani do výpočtu dávky. Jen kreslí, co server rozhodl.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/models/wearable_daily.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';
import 'package:mobile/data/remote/wearables_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

// ═════════════════════════════════════════════════════════════════════════
// ČISTÝ VIEW-MODEL (bez Flutteru v hlavě) — testuje se přímo, bez sítě.
// ═════════════════════════════════════════════════════════════════════════

/// Stav jednoho řádku přehledu.
enum WearableRowState {
  /// Zdroj hodnotu dodal. ⛔ Včetně hodnoty `0`.
  measured,

  /// Metriku některý zdroj běžně dodává, ale pro tenhle den ne → „neměřeno".
  notMeasured,
}

/// Jeden řádek přehledu — už hotový k vykreslení.
class WearableDailyRow {
  const WearableDailyRow({
    required this.metricKey,
    required this.label,
    required this.state,
    this.valueText,
    this.source,
    this.sourceLabel,
    this.note,
    this.noteIsWarning = false,
  });

  final String metricKey;
  final String label;
  final WearableRowState state;

  /// Naformátovaná hodnota. `null` právě tehdy, když [state] je `notMeasured`.
  final String? valueText;

  /// ID zdroje (`garmin` / `oura` / `health_connect`).
  final String? source;

  /// Krátký název zdroje pro odznak.
  final String? sourceLabel;

  /// Doplňující věta pod hodnotou (počet měření u SpO₂, upozornění…).
  final String? note;

  /// Má se poznámka zvýraznit jako varování (chybí kontext k hodnotě)?
  final bool noteIsWarning;

  bool get isMeasured => state == WearableRowState.measured;
}

/// Skupina řádků (Pohyb / Srdce / Spánek / Dýchání).
class WearableDailyGroup {
  const WearableDailyGroup({required this.group, required this.rows});

  final WearableGroup group;
  final List<WearableDailyRow> rows;
}

/// Celý přehled za jeden den.
class WearableDailyView {
  const WearableDailyView({
    required this.date,
    required this.groups,
    required this.notMeasuredLabels,
    required this.hasAnyData,
  });

  /// Den, ze kterého hodnoty jsou (`null` = nejsou žádná data).
  final DateTime? date;

  /// Skupiny, ve kterých je aspoň jeden řádek. ⛔ Prázdná skupina se
  /// nevykresluje — metriky, které náramek neumí, nemají zabírat místo.
  final List<WearableDailyGroup> groups;

  /// Metriky, které v celém okně nedodal ŽÁDNÝ připojený zdroj. Vypíší se
  /// jednou v patičce („Neměřeno: …"), ne jako prázdné řádky.
  final List<String> notMeasuredLabels;

  final bool hasAnyData;

  /// ⭐ Sestaví přehled z odpovědi serveru. Čistá funkce — žádná síť, žádný
  /// `BuildContext`, takže se dá testovat přímo.
  factory WearableDailyView.fromResponse(WearableDailyResponse response) {
    final day = response.latestDay;

    if (day == null) {
      return WearableDailyView(
        date: null,
        groups: const <WearableDailyGroup>[],
        notMeasuredLabels: _labelsFor(response.missing),
        hasAnyData: false,
      );
    }

    // Metriky, které server ZNÁ a pro tenhle profil je někdy dodal
    // (`sources` obsahuje jen metriky s aspoň jedním vyřešeným dnem).
    final everDelivered = response.sources.keys.toSet();

    // ⭐ SpO₂: počet měření se vkládá jako poznámka k průměru, aby se průměr
    // nikdy nezobrazil bez kontextu. Vlastní řádek pak už je nadbytečný.
    // ⭐ WST05 (audit 2026-09-23, V4-C): ⛔ jen když průměr i počet jsou ze
    // STEJNÉHO zdroje. 🪤 Dřív: průměr z Oury (priorita serveru) + počet
    // z Garminu ⇒ „Počet měření: 1" u Oura průměru, jako by vznikl z jednoho
    // měření. Počet z jiného zdroje zůstane jako samostatný řádek se svým
    // odznakem zdroje.
    final spo2Avg = day['spo2_avg'];
    final spo2CountAny = day['spo2_measurements'];
    final spo2Count = (spo2Avg != null &&
            spo2CountAny != null &&
            spo2CountAny.source == spo2Avg.source)
        ? spo2CountAny
        : null;
    final foldSpo2Count = spo2Count != null;

    final rowsByGroup = <WearableGroup, List<WearableDailyRow>>{};
    void add(WearableGroup group, WearableDailyRow row) {
      rowsByGroup.putIfAbsent(group, () => <WearableDailyRow>[]).add(row);
    }

    for (final def in kWearableMetrics) {
      if (def.key == 'spo2_measurements' && foldSpo2Count) continue;

      final value = day[def.key];
      if (value != null) {
        // ⛔ Tady se hodnota NEKONTROLUJE na nulu. `0` je platný údaj.
        add(
          def.group,
          WearableDailyRow(
            metricKey: def.key,
            label: def.label,
            state: WearableRowState.measured,
            valueText: formatWearableValue(def.key, value.value),
            source: value.source,
            sourceLabel: WearableSourceIds.label(value.source),
            note: def.key == 'spo2_avg' ? _spo2Note(value, spo2Count) : null,
            noteIsWarning: def.key == 'spo2_avg' && spo2Count == null,
          ),
        );
        continue;
      }

      // Nedodal ji nikdo za celé okno → patička „Neměřeno", ne prázdný řádek.
      if (response.missing.contains(def.key)) continue;

      // Metrika, kterou zdroj běžně dodává, ale zrovna tenhle den ne.
      // ⛔ Ne pomlčka, ne nula — napiš to slovem.
      if (everDelivered.contains(def.key)) {
        add(
          def.group,
          WearableDailyRow(
            metricKey: def.key,
            label: def.label,
            state: WearableRowState.notMeasured,
          ),
        );
      }
    }

    // Metriky, které appka nezná (server je novější). ⭐ Ať se hodnota
    // neztratí — zobrazí se pod svým syrovým klíčem.
    for (final entry in day.metrics.entries) {
      if (wearableMetricDef(entry.key) != null) continue;
      add(
        WearableGroup.movement,
        WearableDailyRow(
          metricKey: entry.key,
          label: entry.key,
          state: WearableRowState.measured,
          valueText: formatWearableValue(entry.key, entry.value.value),
          source: entry.value.source,
          sourceLabel: WearableSourceIds.label(entry.value.source),
        ),
      );
    }

    final groups = <WearableDailyGroup>[
      for (final group in WearableGroup.values)
        if ((rowsByGroup[group] ?? const <WearableDailyRow>[]).isNotEmpty)
          WearableDailyGroup(group: group, rows: rowsByGroup[group]!),
    ];

    return WearableDailyView(
      date: day.date,
      groups: groups,
      notMeasuredLabels: _labelsFor(response.missing),
      hasAnyData: groups.any((g) => g.rows.any((r) => r.isMeasured)),
    );
  }

  static List<String> _labelsFor(Set<String> keys) {
    final ordered = <String>[
      for (final def in kWearableMetrics)
        if (keys.contains(def.key)) def.label,
    ];
    // Neznámé klíče (server novější než appka) na konec, ať se nezamlčí.
    for (final key in keys) {
      if (wearableMetricDef(key) == null) ordered.add(key);
    }
    return ordered;
  }
}

/// ⭐ Poznámka k průměru SpO₂. Nikdy nevrací `null` — průměr saturace se bez
/// počtu měření nedá číst („94 % ze 3 vzorků" ≠ „ze 300").
String _spo2Note(WearableValue avg, WearableValue? count) {
  if (count != null) {
    return 'Počet měření: ${formatWearableValue('spo2_measurements', count.value)}';
  }
  if (avg.source == WearableSourceIds.oura) {
    return 'Oura měří přes noc souvisle, počet jednotlivých měření nehlásí.';
  }
  return 'Počet měření zdroj neposlal — z kolika hodnot průměr vznikl, nevíme.';
}

// ═════════════════════════════════════════════════════════════════════════
// VYKRESLENÍ
// ═════════════════════════════════════════════════════════════════════════

/// Bezstavový seznam — dostane hotovou odpověď, nic nenačítá.
/// Díky tomu jde otestovat widgetem bez sítě a bez GetIt.
class WearableDailyList extends StatelessWidget {
  const WearableDailyList({
    super.key,
    required this.response,
    this.showConnectInvite = true,
  });

  final WearableDailyResponse response;

  /// ⭐ M-07: pozvánka „Připojte hodinky nebo prsten" má smysl jen pro
  /// někoho, kdo zdroj CHCE (záměr není u všech tří `dont_use`). Hodnotu
  /// dodává obal [WearableDailySection] ze záměru; tenhle widget zůstává
  /// čistý (testy bez prefs). Default `true` = 🔴 chování jako dnes.
  /// ⛔ Patičky „Neměřeno" se to netýká — ta se řídí seznamem chybějících
  /// metrik, ne záměrem.
  final bool showConnectInvite;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final view = WearableDailyView.fromResponse(response);

    if (!view.hasAnyData) {
      return AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.wearableNoDataYet,
              style: DT.font(color: context.gb.text, fontSize: 14.5, fontWeight: FontWeight.w700),
            ),
            // Pozvánka jen pro toho, kdo zdroj chce a nikdy nic nedorazilo.
            if (showConnectInvite) ...[
              const SizedBox(height: DT.s1),
              Text(
                l10n.wearableConnectInvite,
                style: DT.font(fontSize: 12.5, color: context.gb.text3, height: 1.35),
              ),
            ],
            if (view.notMeasuredLabels.isNotEmpty) ...[
              const SizedBox(height: DT.s3),
              _NotMeasuredFooter(labels: view.notMeasuredLabels),
            ],
          ],
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _DayHeader(date: view.date),
        for (final group in view.groups) ...[
          SectionLabel(
            group.group.title,
            padding: const EdgeInsets.fromLTRB(2, 16, 2, 8),
          ),
          AppCard(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
            child: Column(
              children: [
                for (var i = 0; i < group.rows.length; i++) ...[
                  if (i > 0) Divider(height: 1, color: context.gb.border),
                  _MetricRow(row: group.rows[i], response: response),
                ],
              ],
            ),
          ),
        ],
        if (view.notMeasuredLabels.isNotEmpty) ...[
          const SizedBox(height: DT.s4),
          _NotMeasuredFooter(labels: view.notMeasuredLabels),
        ],
      ],
    );
  }
}

class _DayHeader extends StatelessWidget {
  const _DayHeader({required this.date});

  final DateTime? date;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Padding(
      padding: const EdgeInsets.fromLTRB(2, 0, 2, 0),
      child: Row(
        children: [
          Icon(Icons.event_outlined, size: 15, color: context.gb.text3),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              l10n.wearableValuesFor(formatWearableDayLabel(l10n, date)),
              style: DT.font(fontSize: 12.5, color: context.gb.text2),
            ),
          ),
        ],
      ),
    );
  }
}

/// „dnes" / „včera" / „25. 8." — hodnoty ze serveru jsou denní souhrny, takže
/// musí být vidět, KTERÝ den se zobrazuje (poslední den bez dat by jinak
/// vypadal jako aktuální stav).
String formatWearableDayLabel(
  AppLocalizations l10n,
  DateTime? date, {
  DateTime? now,
}) {
  if (date == null) return l10n.wearableDayUnknown;
  final today = now ?? DateTime.now();
  // ⭐ WST06 (audit 2026-09-23, V4-C): rozdíl KALENDÁŘNÍCH dnů, ne hodin.
  // 🪤 Dřív místní půlnoci: přes jarní změnu času má den 23 h ⇒
  // `inDays == 0` ⇒ včerejší den (29. 3.) se 30. 3. tvářil jako „dnes".
  // V UTC má každý den 24 h, takže rozdíl je vždy celé číslo dnů.
  final d = DateTime.utc(date.year, date.month, date.day);
  final t = DateTime.utc(today.year, today.month, today.day);
  final diff = t.difference(d).inDays;
  if (diff == 0) return l10n.wearableDayToday;
  if (diff == 1) return l10n.wearableDayYesterday;
  return '${d.day}. ${d.month}.';
}

class _MetricRow extends StatelessWidget {
  const _MetricRow({required this.row, required this.response});

  final WearableDailyRow row;
  final WearableDailyResponse response;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final measured = row.isMeasured;

    return InkWell(
      onTap: measured ? () => _showDetail(context) : null,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 11, horizontal: 2),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    row.label,
                    style: DT.font(
                      fontSize: 13.5,
                      color: measured ? context.gb.text : context.gb.text3,
                    ),
                  ),
                  if (row.note != null) ...[
                    const SizedBox(height: 2),
                    Text(
                      row.note!,
                      style: DT.font(
                        fontSize: 11,
                        color: row.noteIsWarning ? context.gb.warn : context.gb.text3,
                        height: 1.3,
                      ),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(width: DT.s3),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                if (measured)
                  Text(
                    // ⛔ `0` se sem dostane jako „0", ne jako pomlčka.
                    row.valueText!,
                    style: DT.numStyle(color: context.gb.text, fontSize: 15.5),
                  )
                else
                  // ⛔ POZITIVNÍ DETEKCE: slovo, ne pomlčka a ne nula.
                  Text(
                    l10n.wearableNotMeasuredValue,
                    style: DT.font(
                      fontSize: 13,
                      color: context.gb.text3,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                if (measured && row.sourceLabel != null) ...[
                  const SizedBox(height: 3),
                  _SourceBadge(label: row.sourceLabel!),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }

  void _showDetail(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: context.gb.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(DT.rCard)),
      ),
      builder: (_) => _MetricDetailSheet(row: row, response: response),
    );
  }
}

/// Decentní odznak zdroje u hodnoty. ⭐ Nekřičí, ale je vždycky vidět.
class _SourceBadge extends StatelessWidget {
  const _SourceBadge({required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
      decoration: BoxDecoration(
        color: context.gb.surface2,
        borderRadius: BorderRadius.circular(DT.rChip),
        border: Border.all(color: context.gb.border2),
      ),
      child: Text(
        label,
        style: DT.font(fontSize: 10, color: context.gb.text2, fontWeight: FontWeight.w600),
      ),
    );
  }
}

/// Detail hodnoty: odkud je, jak vznikla a kolik dnů dodal který zdroj.
class _MetricDetailSheet extends StatelessWidget {
  const _MetricDetailSheet({required this.row, required this.response});

  final WearableDailyRow row;
  final WearableDailyResponse response;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final aggregation = response.aggregation[row.metricKey];
    final breakdown = response.sources[row.metricKey] ?? const <String, int>{};

    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 16, 20, 20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(row.label, style: DT.title(color: context.gb.text, fontSize: 17)),
            const SizedBox(height: DT.s1),
            Row(
              children: [
                Text(
                  row.valueText ?? l10n.wearableNotMeasuredValue,
                  style: DT.numStyle(color: context.gb.text, fontSize: 22),
                ),
                const SizedBox(width: DT.s2),
                if (row.sourceLabel != null) _SourceBadge(label: row.sourceLabel!),
              ],
            ),
            if (row.note != null) ...[
              const SizedBox(height: DT.s2),
              Text(
                row.note!,
                style: DT.font(
                  fontSize: 12.5,
                  color: row.noteIsWarning ? context.gb.warn : context.gb.text2,
                  height: 1.35,
                ),
              ),
            ],
            if (aggregation != null) ...[
              const SizedBox(height: DT.s3),
              Text(l10n.wearableHowComputed, style: DT.label(color: context.gb.text2, fontSize: 11.5)),
              const SizedBox(height: 3),
              Text(
                aggregation,
                style: DT.font(fontSize: 12.5, color: context.gb.text2, height: 1.35),
              ),
            ],
            if (breakdown.isNotEmpty) ...[
              const SizedBox(height: DT.s3),
              Text(l10n.wearableWhoDelivered, style: DT.label(color: context.gb.text2, fontSize: 11.5)),
              const SizedBox(height: 3),
              Text(
                breakdown.entries
                    .map((e) => _breakdownEntry(l10n, e))
                    .join(' · '),
                style: DT.font(fontSize: 12.5, color: context.gb.text2, height: 1.35),
              ),
            ],
            const SizedBox(height: DT.s3),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.info_outline, size: 14, color: context.gb.text3),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    l10n.wearableSourcesNeverSummed,
                    style: DT.font(fontSize: 11.5, color: context.gb.text3, height: 1.35),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// „Garmin: 12 dnů" — skloňovaná podoba jednoho zdroje v rozpisu
/// (skloňování přes ICU plural v ARB `wearableBreakdownEntry`).
String _breakdownEntry(AppLocalizations l10n, MapEntry<String, int> entry) {
  return l10n.wearableBreakdownEntry(
    WearableSourceIds.label(entry.key),
    entry.value,
  );
}

/// Patička se seznamem metrik, které nikdo nedodává.
/// ⭐ POZITIVNÍ DETEKCE: uživatel se nemá dohadovat, proč něco chybí.
class _NotMeasuredFooter extends StatelessWidget {
  const _NotMeasuredFooter({required this.labels});

  final List<String> labels;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AppCard(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 13),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.help_outline, size: 15, color: context.gb.text3),
              const SizedBox(width: 6),
              Text(
                l10n.wearableNotMeasuredTitle,
                style: DT.label(color: context.gb.text2, fontSize: 11.5),
              ),
            ],
          ),
          const SizedBox(height: 5),
          Text(
            l10n.wearableNotMeasuredFooter(labels.join(', ')),
            style: DT.font(fontSize: 12, color: context.gb.text3, height: 1.35),
          ),
        ],
      ),
    );
  }
}

// ═════════════════════════════════════════════════════════════════════════
// Načítací obal
// ═════════════════════════════════════════════════════════════════════════

/// Sekce, která si data sama natáhne. Chyba sítě NENÍ prázdný přehled —
/// řekne se nahlas, ať uživatel nečte staré/žádné hodnoty jako aktuální.
class WearableDailySection extends StatefulWidget {
  const WearableDailySection({super.key, this.days = 14});

  final int days;

  @override
  State<WearableDailySection> createState() => WearableDailySectionState();
}

class WearableDailySectionState extends State<WearableDailySection> {
  WearableDailyResponse? _response;
  bool _loading = true;
  bool _failed = false;

  /// M-07: záměr u zdrojů (řídí jen pozvánku „Připojte…"). Fail-open —
  /// bez cache se pozvánka ukazuje jako dnes.
  WearableIntentCache get _intents => WearableIntentCache.instance;

  @override
  void initState() {
    super.initState();
    _intents.addListener(_onIntentsChanged);
    unawaited(_intents.reload());
    unawaited(load());
  }

  @override
  void dispose() {
    _intents.removeListener(_onIntentsChanged);
    super.dispose();
  }

  void _onIntentsChanged() {
    if (mounted) setState(() {});
  }

  /// Veřejné, aby ho mohl zavolat „potáhnout pro obnovení" na stránce.
  Future<void> load({bool force = false}) async {
    if (mounted) setState(() => _loading = true);
    try {
      final data = await GetIt.instance<WearablesApiClient>()
          .getDaily(days: widget.days, force: force);
      if (!mounted) return;
      setState(() {
        _response = data;
        _failed = false;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _failed = true;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading && _response == null) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 28),
        child: Center(
          child: SizedBox(
            width: 22,
            height: 22,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        ),
      );
    }

    if (_failed && _response == null) {
      return AppCard(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(Icons.cloud_off_outlined, size: 18, color: context.gb.warn),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                // ⛔ Nezobrazuj prázdný přehled — vypadal by jako „nic se
                // nenaměřilo". Řekni, že se nepodařilo načíst.
                AppLocalizations.of(context)!.wearableLoadFailed,
                style: DT.font(fontSize: 12.5, color: context.gb.text2, height: 1.35),
              ),
            ),
          ],
        ),
      );
    }

    return WearableDailyList(
      response: _response ?? WearableDailyResponse.empty,
      showConnectInvite: _intents.wantsAnyWearable,
    );
  }
}
