// ════════════════════════════════════════════════════════════════════════
// T2-A (T1-06 + T1-07, 29.–30. 9. 2026) — Garmin karta na přehledu se 4
// volitelnými sloty (O3 A). Dřív `_GarminCIQCard` v `dashboard_page.dart`
// s natvrdo 4 metrikami (TF, Body Battery, stres, kroky).
//
// Kontrakt dat: `docs/tester1/KONTRAKT-GARMIN-METRIKY.md` (blok
// `dashboard_metrics` z `/garmin-ciq/latest`, 11 metrik).
//
// ⭐ Pravidla:
//   • výchozí sloty = dnešní 4 (`GarminMetricKeys.defaultSlots`),
//   • chybějící hodnota ⇒ „—", ⛔ nikdy 0; naměřená 0 ⇒ „0",
//   • `day_total` (kroky, kalorie, patra, aktivní minuty, vzdálenost) patří
//     ke DNI svého `measured_at` (místní čas telefonu). Není-li to dnešek,
//     ⛔ nevydává se za dnešní: „—" a pod tím „včera" (nebo stáří),
//   • starý backend (bez bloku) ⇒ 4 historické metriky z plochých klíčů,
//     zbytek „—",
//   • T1-07: „Body Battery (energie těla)" bez ikony baterie (tester ji
//     četl jako baterii hodinek); hlavička při stáří > 15 min říká PROČ:
//     „hodinky neposlaly data N min (nejsou na ruce?)".
//   • `pause` (M-05) ⇒ bez červené, bez stáří; místo něj „Hlídání
//     pozastaveno" — beze změny.
// ⛔ Jen zobrazení. Alarmy, IOB ani CGM se tudy neřídí.
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Kdy je karta „stará" (červená hlavička) — beze změny proti dřívějšku.
const int kGarminStaleMinutes = 15;

/// Od kolika minut navíc proti hlavičce se u hodnoty ukáže vlastní stáří
/// (= `GarminCIQData.metricAgeThresholdMinutes`, beze změny).
const int kGarminMetricLagMinutes = GarminCIQData.metricAgeThresholdMinutes;

/// „54 min" / „3 h" / „2 d".
String garminDurationText(AppLocalizations l10n, Duration d) {
  final m = d.inMinutes < 0 ? 0 : d.inMinutes;
  if (m < 60) return l10n.t2aDurMinutes(m);
  final h = m ~/ 60;
  if (h < 48) return l10n.t2aDurHours(h);
  return l10n.t2aDurDays(h ~/ 24);
}

/// Popisek metriky (nabídka slotů i karta).
String garminMetricLabel(AppLocalizations l10n, String key) => switch (key) {
      GarminMetricKeys.heartRate => l10n.t2aGarminMetricHeartRate,
      GarminMetricKeys.bodyBattery => l10n.t2aGarminMetricBodyBattery,
      GarminMetricKeys.stress => l10n.t2aGarminMetricStress,
      GarminMetricKeys.steps => l10n.t2aGarminMetricSteps,
      GarminMetricKeys.restingHeartRate => l10n.t2aGarminMetricRestingHr,
      GarminMetricKeys.calories => l10n.t2aGarminMetricCalories,
      GarminMetricKeys.floors => l10n.t2aGarminMetricFloors,
      GarminMetricKeys.activeMinutes => l10n.t2aGarminMetricActiveMinutes,
      GarminMetricKeys.respiration => l10n.t2aGarminMetricRespiration,
      GarminMetricKeys.spo2 => l10n.t2aGarminMetricSpo2,
      GarminMetricKeys.distance => l10n.t2aGarminMetricDistance,
      _ => key,
    };

/// Symbol metriky. ⭐ T1-07: Body Battery ⛔ bez 🔋 (baterie hodinek).
String garminMetricEmoji(String key) => switch (key) {
      GarminMetricKeys.heartRate => '❤',
      GarminMetricKeys.bodyBattery => '💪', // 💪
      GarminMetricKeys.stress => '😰',
      GarminMetricKeys.steps => '👟',
      GarminMetricKeys.restingHeartRate => '💓', // 💓
      GarminMetricKeys.calories => '🔥', // 🔥
      GarminMetricKeys.floors => '🏢', // 🏢
      GarminMetricKeys.activeMinutes => '⏱', // ⏱
      GarminMetricKeys.respiration => '💨', // 💨
      GarminMetricKeys.spo2 => '🩸', // 🩸
      GarminMetricKeys.distance => '📍', // 📍
      _ => '•',
    };

/// Stresová zóna (dřív `GarminCIQData.stressZone`, natvrdo česky).
String garminStressZone(AppLocalizations l10n, num stress) {
  if (stress <= 25) return l10n.t2aGarminStressCalm;
  if (stress <= 50) return l10n.t2aGarminStressLow;
  if (stress <= 75) return l10n.t2aGarminStressMedium;
  return l10n.t2aGarminStressHigh;
}

/// Hodnota metriky jako text. [decimalSeparator] = ',' (cs/sk) nebo '.' (en).
String garminMetricValueText(
  AppLocalizations l10n,
  String key,
  num value, {
  String decimalSeparator = ',',
}) {
  String whole(num v) => v.round().toString();
  String oneDecimal(num v) {
    if (v == v.roundToDouble()) return v.round().toString();
    return v.toStringAsFixed(1).replaceAll('.', decimalSeparator);
  }

  return switch (key) {
    GarminMetricKeys.heartRate => '${whole(value)} bpm',
    // T1-07: index 0–100, ⛔ ne „%" (nečíst jako baterii).
    GarminMetricKeys.bodyBattery => whole(value),
    GarminMetricKeys.stress =>
      '${whole(value)} (${garminStressZone(l10n, value)})',
    GarminMetricKeys.steps => whole(value),
    GarminMetricKeys.restingHeartRate => '${whole(value)} bpm',
    GarminMetricKeys.calories => '${whole(value)} kcal',
    GarminMetricKeys.floors => whole(value),
    GarminMetricKeys.activeMinutes => '${whole(value)} min',
    GarminMetricKeys.respiration => '${oneDecimal(value)} /min',
    GarminMetricKeys.spo2 => '${whole(value)} %',
    GarminMetricKeys.distance => value < 1000
        ? '${whole(value)} m'
        : '${(value / 1000).toStringAsFixed(1).replaceAll('.', decimalSeparator)} km',
    _ => oneDecimal(value),
  };
}

/// Co ukázat v jednom slotu — čistá funkce (testy).
@immutable
class GarminSlotView {
  const GarminSlotView({required this.value, this.note, required this.missing});

  /// Hodnota („—" = chybí / není dnešní).
  final String value;

  /// Řádek pod hodnotou (stáří, „včera"), nebo `null`.
  final String? note;

  /// `true` ⇒ šedě (žádná barva „v pořádku").
  final bool missing;
}

bool _sameDay(DateTime a, DateTime b) =>
    a.year == b.year && a.month == b.month && a.day == b.day;

/// Vypočítá obsah slotu [key].
///
/// * chybí ⇒ „—",
/// * `day_total` z jiného dne než dnes (místní čas) ⇒ „—" + „včera" / stáří,
/// * jinak hodnota + stáří, když je metrika o [kGarminMetricLagMinutes]+
///   minut starší než hlavička (a karta není pozastavená; u 7denního
///   průměru se stáří neukazuje — je z principu hodiny staré).
GarminSlotView garminSlotView(
  AppLocalizations l10n,
  GarminCIQData data,
  String key, {
  required DateTime now,
  bool paused = false,
  String decimalSeparator = ',',
}) {
  final m = data.metric(key);
  final v = m.value;
  if (v == null) return const GarminSlotView(value: '—', missing: true);

  final age = m.age(now: now, receivedAt: data.receivedAt);

  if (m.kind == GarminMetricKeys.kindDayTotal) {
    // Starý server nemá u plochého klíče čas ⇒ den podle `timestamp`
    // (ploché klíče jsou ≤ 60 min od něj). Radši přísně než vydávat včerejšek
    // za dnešek.
    final ref = (m.measuredAt ?? data.timestamp).toLocal();
    final today = now.toLocal();
    if (!_sameDay(ref, today)) {
      final yesterday = DateTime(today.year, today.month, today.day - 1);
      final note = _sameDay(ref, yesterday)
          ? l10n.t2aGarminYesterday
          : (age != null ? l10n.t2aAgo(garminDurationText(l10n, age)) : null);
      return GarminSlotView(value: '—', note: note, missing: true);
    }
  }

  String? note;
  if (!paused && age != null && m.kind != GarminMetricKeys.kindAvg7d) {
    final headerMinutes = now.toUtc().difference(data.timestamp.toUtc()).inMinutes;
    if (age.inMinutes - headerMinutes >= kGarminMetricLagMinutes) {
      note = l10n.t2aAgo(garminDurationText(l10n, age));
    }
  }
  return GarminSlotView(
    value: garminMetricValueText(
      l10n,
      key,
      v,
      decimalSeparator: decimalSeparator,
    ),
    note: note,
    missing: false,
  );
}

/// Garmin karta přehledu (4 sloty).
class GarminCiqDashboardCard extends StatelessWidget {
  const GarminCiqDashboardCard({
    super.key,
    required this.data,
    this.paused = false,
    this.slots = GarminMetricKeys.defaultSlots,
    this.now,
    this.onLongPress,
  });

  final GarminCIQData data;

  /// M-05: záměr `pause` („dočasně nehlídat") — karta zůstává, ale ⛔ bez
  /// červené a bez stáří; místo stáří `dataSourceStatePaused`.
  final bool paused;

  /// 4 klíče metrik (`GarminMetricKeys`).
  final List<String> slots;

  /// Hodiny (testy).
  final DateTime Function()? now;

  /// Dlouhý stisk ⇒ výběr hodnot (editor přehledu).
  final VoidCallback? onLongPress;

  // RUN9b P5: text z tématu (dřív krémová natvrdo = nečitelná na bílé
  // ploše světlého režimu); červená = význam (tep / zastaralost), beze změny.
  static const Color _red = SemanticColors.garminHigh;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final clock = (now ?? DateTime.now)();
    final minutes = clock.toUtc().difference(data.timestamp.toUtc()).inMinutes;
    // Pozastaveno = nikdy „stale" (červená se řídí jen tímhle příznakem).
    final isStale = !paused && minutes > kGarminStaleMinutes;
    final sep =
        Localizations.localeOf(context).languageCode == 'en' ? '.' : ',';
    final safeSlots = GarminMetricKeys.sanitizeSlots(slots);

    // 🎨 T1-F akcent: pod výchozí měděnou 1:1 dnešní barvy karty, jinak
    // neutrální plocha s nádechem zvoleného akcentu.
    final palette = AccentPalette.of(context);
    final copper = palette == AccentPalette.copper;
    final bg = copper ? SemanticColors.garminCardCopperBg : context.gb.surface;
    final border = copper ? SemanticColors.garminCardCopperBorder : palette.accentTint2;

    final Duration headerAge = Duration(minutes: minutes < 0 ? 0 : minutes);
    final String headerRight = paused
        ? l10n.dataSourceStatePaused
        : isStale
            ? l10n.t2aGarminNoDataFor(garminDurationText(l10n, headerAge))
            : l10n.t2aAgo(garminDurationText(l10n, headerAge));

    Widget slot(String key) {
      final view = garminSlotView(
        l10n,
        data,
        key,
        now: clock,
        paused: paused,
        decimalSeparator: sep,
      );
      final v = data.metric(key).value;
      return _GarminSlot(
        key: ValueKey<String>('garmin_slot_$key'),
        label: '${garminMetricEmoji(key)} ${garminMetricLabel(l10n, key)}',
        value: view.value,
        note: view.note,
        color: view.missing || v == null
            ? context.gb.text3
            : _valueColor(context, key, v),
      );
    }

    return GestureDetector(
      onLongPress: onLongPress,
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: isStale ? _red.withValues(alpha: 0.5) : border,
            width: 0.5,
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Text('⌚', style: TextStyle(fontSize: 14)),
                const SizedBox(width: 6),
                Text(
                  l10n.t2aGarminTitle,
                  style: TextStyle(
                    fontSize: 13,
                    color: isStale ? _red : context.gb.text,
                    fontWeight: FontWeight.w500,
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    headerRight,
                    key: const ValueKey<String>('garmin_card_header_age'),
                    textAlign: TextAlign.end,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 11,
                      color: isStale ? _red : context.gb.text3,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(child: slot(safeSlots[0])),
                Expanded(child: slot(safeSlots[1])),
              ],
            ),
            const SizedBox(height: 8),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(child: slot(safeSlots[2])),
                Expanded(child: slot(safeSlots[3])),
              ],
            ),
          ],
        ),
      ),
    );
  }

  static Color _valueColor(BuildContext context, String key, num v) {
    switch (key) {
      case GarminMetricKeys.heartRate:
        return SemanticColors.heartRate;
      case GarminMetricKeys.bodyBattery:
        if (v >= 75) return SemanticColors.garminCalm;
        if (v >= 50) return SemanticColors.garminLow;
        if (v >= 25) return SemanticColors.garminMedium;
        return _red;
      case GarminMetricKeys.stress:
        if (v <= 25) return SemanticColors.garminCalm;
        if (v <= 50) return SemanticColors.garminLow;
        if (v <= 75) return SemanticColors.garminMedium;
        return _red;
      default:
        return context.gb.text;
    }
  }
}

class _GarminSlot extends StatelessWidget {
  const _GarminSlot({
    super.key,
    required this.label,
    required this.value,
    required this.color,
    this.note,
  });

  final String label;
  final String value;
  final Color color;
  final String? note;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontSize: 10, color: context.gb.text3),
        ),
        const SizedBox(height: 2),
        Text(
          value,
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: color,
          ),
          overflow: TextOverflow.ellipsis,
        ),
        if (note != null)
          Text(
            note!,
            style: TextStyle(fontSize: 9, color: context.gb.text3),
          ),
      ],
    );
  }
}
