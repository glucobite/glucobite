import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';

import 'package:dio/dio.dart';
import 'package:fl_chart/fl_chart.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/data/models/health_connect_data.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_bloc.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';
import 'package:mobile/presentation/pages/dashboard/garmin_slots_card.dart'
    show garminDurationText, kGarminStaleMinutes;
import 'package:mobile/presentation/widgets/wearable_daily_section.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

/// M135: Health & Activity dashboard.
///
/// ⭐ PŘESTAVBA 2026-08: denní hodnoty (kroky, spánek, tep, SpO₂, kalorie…)
/// se UŽ NESKLÁDAJÍ v appce ze tří zdrojů. Bere je hotové z jednoho
/// serverového endpointu `/api/v1/wearables/daily`, který rozhoduje pořadí
/// zdrojů na jednom místě (`services/wearable_source_priority.py`) a KAŽDOU
/// hodnotu vrací se zdrojem. Widget v2 posílá mnohem víc metrik než dřív
/// (kalorie, patra, aktivní minuty, vzdálenost, respirace, SpO₂ vč. počtu
/// měření — migrace 0078) a appka o nich do teď nevěděla.
///
/// ⚠️ ZŮSTÁVÁ V APPCE, protože to nejsou denní souhrny:
///   * živá karta z hodinek (`/garmin-ciq/latest`) — Body Battery a stres
///     „právě teď", ne za den,
///   * grafy Body Battery / stresu z `/garmin-ciq/history`,
///   * graf tepu z LOKÁLNÍHO Health Connectu (minutová řada).
///
/// ⛔ Health Connect se dál čte a synchronizuje na server beze změny — jen se
/// z něj už nekreslí čísla přímo, aby existovala jediná definice toho, která
/// hodnota za den platí.
///
/// TODO M148: Korelační grafy
/// - CGM × TF timeline (24h společný graf)
/// - CGM × stres scatter plot
/// - IOB × CGM timeline
/// Viz docs/phase3/DECISIONS-BACKEND.md — M148/M149
///
/// ⭐ 2026-09-04 — TICHÁ SELHÁNÍ
///   * `_init` neměl `finally`: jediná výjimka z Health Connectu nechala
///     obrazovku ⛔ NAVŽDY v kolečku. Je to PRVNÍ položka, kterou tester
///     v hubu otevře.
///   * `/garmin-ciq/latest` polykalo úplně všechno a karta pak u KAŽDÉ chyby
///     tvrdila „(spusťte Garmin widget)" — i když widget běžel a selhala síť.
///     ⛔ To je „nevíme" vydávané za „víme". Viz [GarminLiveIssue].
///   * `/garmin-ciq/history` selhalo jen do `debugPrint` → grafy prostě
///     nebyly, k nerozeznání od „ještě nemáme data".

/// Proč karta „živě z hodinek" nemá co ukázat.
///
/// ⛔ Pravidlo pozitivní detekce: rozdíl mezi „hodinky zatím nic neposlaly"
/// a „nepodařilo se to načíst" se NESMÍ smazat do jedné věty.
enum GarminLiveIssue {
  /// Server odpověděl 404 = o tomhle uživateli nemá ani jeden vzorek.
  neverSent,

  /// Síť, server, přihlášení… ⛔ o hodinkách to neříká nic.
  fetchFailed,
}

/// Pojmenuje chybu z `GET /api/v1/garmin-ciq/latest`.
GarminLiveIssue classifyGarminLiveError(Object error) {
  if (error is DioException && error.response?.statusCode == 404) {
    return GarminLiveIssue.neverSent;
  }
  return GarminLiveIssue.fetchFailed;
}

/// Věta pod „Nedostupné" v kartě Body Battery / Stres.
///
/// `null` (příčinu neznáme) drží původní, nejčastější znění — ⛔ ale
/// [GarminLiveIssue.fetchFailed] NESMÍ svádět na widget.
String garminLiveIssueLabel(GarminLiveIssue? issue) {
  if (issue == GarminLiveIssue.fetchFailed) {
    return '(data se nepodařilo načíst)';
  }
  return '(spusťte Garmin widget)';
}

class GarminDashboardPage extends StatefulWidget {
  const GarminDashboardPage({super.key});

  @override
  State<GarminDashboardPage> createState() => _GarminDashboardPageState();
}

class _GarminDashboardPageState extends State<GarminDashboardPage> {
  final _hc = GetIt.instance<HealthConnectService>();
  final _dailyKey = GlobalKey<WearableDailySectionState>();
  bool _loading = true;
  bool _refreshing = false;
  bool _available = false;

  /// ⭐ TŘI STAVY. ⛔ „Nevíme" se nesmí tvářit jako „nemáme oprávnění" — jinak
  /// se při každé přechodné chybě dotazu ukáže výzva „udělte oprávnění".
  HealthConnectPermissionStatus _status =
      HealthConnectPermissionStatus.unknown('zatím nezjištěno');
  HealthConnectData? _data;
  GarminCIQData? _garminCIQ; // M145d: local CIQ state for reactivity
  List<GarminCIQReading> _garminHistory = []; // CIQ history for charts
  int _historyHours = 24; // Chart period: 24h or 168h (7d)

  /// Proč není živá karta. `null` = data jsou, nebo se ještě načítají.
  GarminLiveIssue? _liveIssue;

  /// Poslední načtení historie skončilo chybou. ⛔ Prázdné grafy bez téhle
  /// informace vypadají jako „ještě nic nenaměřeno".
  bool _historyFailed = false;

  /// ⭐ 2026-09-09 (M-04/M-05/M-07): ZÁMĚR uživatele u zdrojů (cache plněná
  /// po GET /data-sources). Čte se synchronně z paměti; při změně se
  /// obrazovka překreslí. Bez cache = `null` = 🔴 kresli jako dnes.
  /// ⛔ Řídí JEN zobrazení wearables — ne alarmy, IOB ani CGM sync.
  WearableIntentCache get _intents => WearableIntentCache.instance;

  @override
  void initState() {
    super.initState();
    _intents.addListener(_onIntentsChanged);
    _init();
  }

  @override
  void dispose() {
    _intents.removeListener(_onIntentsChanged);
    super.dispose();
  }

  void _onIntentsChanged() {
    if (mounted) setState(() {});
  }

  /// ⛔ Obal, který VŽDY sundá kolečko. Bez `finally` tu jediná výjimka
  /// z Health Connectu znamenala nekonečné točení.
  Future<void> _init() async {
    setState(() => _loading = true);
    try {
      await _loadAll();
    } catch (e) {
      debugPrint('[GARMIN] init: $e');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _loadAll() async {
    // Záměr z cache (fail-open — selhání = „nevíme" = kresli jako dnes).
    await _intents.reload(force: true);
    _available = await _hc.isAvailable();
    if (_available) {
      _status = await _hc.checkPermissions();
    }
    // ⭐ Čte se i při ❔ „nevíme" a při částečném udělení — dotaz zadarmo
    // neublíží a plugin typy bez oprávnění sám přeskočí.
    if (_status.canAttemptRead) {
      _data = await _hc.getCachedData();
      if (_data == null) {
        _data = await _hc.fetchTodayData();
        // M138b+M139: Sync to server after fresh fetch (non-blocking)
        if (_data != null) {
          final dio = GetIt.instance<ApiClient>().dio;
          unawaited(_hc.syncDailyToServer(_data!, dio));
          unawaited(_hc.syncHRTimelineToServer(_data!.hrTimeline, dio));
        }
      }
    }
    // M145d: Load Garmin CIQ data — try BloC first, then direct API
    if (!mounted) return;
    try {
      final blocCIQ = context.read<DashboardBloc>().state.garminCIQ;
      if (blocCIQ != null) {
        _garminCIQ = blocCIQ;
      }
    } catch (_) {}
    if (_garminCIQ == null) {
      try {
        final resp = await GetIt.instance<ApiClient>().dio
            .get<Map<String, dynamic>>('/api/v1/garmin-ciq/latest');
        if (resp.data != null) {
          _garminCIQ = GarminCIQData.fromJson(resp.data!);
          _liveIssue = null;
        }
      } catch (e) {
        // ⛔ 404 („nikdy nic neposlaly") a chyba sítě NEJSOU totéž.
        _liveIssue = classifyGarminLiveError(e);
      }
    }

    // Fetch Garmin CIQ history for BB/Stress charts
    unawaited(_fetchGarminHistory(hours: _historyHours));
  }

  Future<void> _fetchGarminHistory({int hours = 24}) async {
    try {
      final resp = await GetIt.instance<ApiClient>().dio
          .get<List<dynamic>>('/api/v1/garmin-ciq/history',
              queryParameters: {'hours': hours},);
      final list = (resp.data ?? [])
          .map((j) => GarminCIQReading.fromJson(j as Map<String, dynamic>))
          .toList();
      if (mounted) {
        setState(() {
          _garminHistory = list;
          _historyFailed = false;
        });
      }
    } catch (e) {
      debugPrint('[GARMIN] History fetch: $e');
      // ⛔ Dřív se tady jen tisklo do konzole a grafy zmizely beze slova.
      if (mounted) setState(() => _historyFailed = true);
    }
  }

  Future<void> _refresh() async {
    setState(() => _refreshing = true);
    try {
      if (_status.canAttemptRead) {
        _data = await _hc.fetchTodayData();
        // M138b+M139: Sync to server after refresh (non-blocking)
        if (_data != null) {
          final dio = GetIt.instance<ApiClient>().dio;
          // ⚠️ POŘADÍ: nejdřív se dosynchronizuje Health Connect na server,
          // teprve pak se čte `/wearables/daily` — jinak by přehled ukazoval
          // stav před synchronizací a uživatel by tažením dolů „nic nezměnil".
          await _hc.syncDailyToServer(_data!, dio);
          unawaited(_hc.syncHRTimelineToServer(_data!.hrTimeline, dio));
        }
      }
      // Refresh Garmin CIQ history too
      unawaited(_fetchGarminHistory(hours: _historyHours));
      // Denní přehled ze serveru — force = obejít TTL cache.
      await _dailyKey.currentState?.load(force: true);
    } catch (e) {
      // ⛔ Bez `finally` tu selhání nechalo `_refreshing == true` — místo
      // tlačítka „Aktualizovat" se točilo kolečko donekonečna.
      debugPrint('[GARMIN] refresh: $e');
    } finally {
      if (mounted) setState(() => _refreshing = false);
    }
  }

  Widget _periodChip(String label, int hours) => GestureDetector(
        onTap: () {
          setState(() => _historyHours = hours);
          _fetchGarminHistory(hours: hours);
        },
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 5),
          decoration: BoxDecoration(
            color: _historyHours == hours
                ? context.gb.surface3
                : context.gb.surface,
            borderRadius: BorderRadius.circular(8),
            border: Border.all(
              // 🎨 T2-A (PŘEDAT T1-F): vybraný rozsah = akcent z tématu.
              color: _historyHours == hours
                  ? AccentPalette.of(context).accent
                  : context.gb.border,
            ),
          ),
          child: Text(label,
              style: TextStyle(
                fontSize: 12,
                color: _historyHours == hours
                    ? context.gb.text
                    : context.gb.text3,
              ),),
        ),
      );

  /// M145c: Build BB+Stress card without BlocSelector (safe for any context tree).
  ///
  /// ⭐ M-04/M-05: záměr u Garminu.
  ///   • `dont_use` → ⛔ karta se nekreslí vůbec (volající ji ani nepřidá),
  ///   • `pause`    → karta zůstane, ale bez červené / bez „spusťte widget";
  ///     místo stavu `dataSourceStatePaused`,
  ///   • jinak (vč. `null` = cache není) → 🔴 přesně jako dnes.
  Widget _buildGarminCIQCard(GarminCIQData? ciq, ThemeData theme) {
    final paused = _intents.isPaused(WearableSourceIds.garmin);
    final l10n = AppLocalizations.of(context);
    final pausedLabel = l10n?.dataSourceStatePaused ?? 'Hlídání pozastaveno';
    // T1-07 (T2-A): „Body Battery (energie těla)" — index energie TĚLA,
    // ⛔ ne baterie hodinek.
    final bbLabel = l10n?.t2aGarminMetricBodyBattery ?? 'Body Battery';
    if (ciq == null || (ciq.bodyBattery == null && ciq.stress == null)) {
      // ⛔ Důvod se musí lišit: „widget neběží" × „nevíme, nešlo to načíst".
      // Pozastaveno = ⛔ žádná výzva k akci, jen konstatování stavu.
      final reason =
          paused ? '($pausedLabel)' : garminLiveIssueLabel(_liveIssue);
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(children: [
            Expanded(child: Column(children: [
              // T1-07 (T2-A): ⛔ ne 🔋 — tester to četl jako baterii hodinek.
              Text(
                '💪 $bbLabel',
                style: const TextStyle(fontSize: 12),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 4),
              Text('Nedostupné', style: theme.textTheme.bodySmall?.copyWith(color: context.gb.text3)),
              Text(
                reason,
                style: theme.textTheme.labelSmall?.copyWith(color: context.gb.text3),
                textAlign: TextAlign.center,
              ),
            ],),),
            Container(width: 0.5, height: 40, color: context.gb.border2),
            Expanded(child: Column(children: [
              const Text('😰 Stres', style: TextStyle(fontSize: 12)),
              const SizedBox(height: 4),
              Text('Nedostupné', style: theme.textTheme.bodySmall?.copyWith(color: context.gb.text3)),
              Text(
                reason,
                style: theme.textTheme.labelSmall?.copyWith(color: context.gb.text3),
                textAlign: TextAlign.center,
              ),
            ],),),
          ],),
        ),
      );
    }
    // Pozastaveno = nikdy „stale" — červená se řídí jen tímhle příznakem.
    final stale = !paused && ciq.isStale;
    // T1-07 (T2-A): stáří jako na přehledu — když data nechodí > 15 min,
    // říct proč („hodinky neposlaly data N min (nejsou na ruce?)").
    final ageMinutes = ciq.minutesSinceLastSync < 0 ? 0 : ciq.minutesSinceLastSync;
    final String ageText;
    if (l10n == null) {
      ageText = 'před ${ageMinutes}min';
    } else {
      final dur = garminDurationText(l10n, Duration(minutes: ageMinutes));
      ageText = ageMinutes > kGarminStaleMinutes
          ? l10n.t2aGarminNoDataFor(dur)
          : l10n.t2aAgo(dur);
    }
    return Card(
      color: stale ? null : context.gb.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: stale ? context.gb.bad.withValues(alpha: 0.5) : context.gb.border,
          width: 0.5,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(children: [
          Row(children: [
            const Text('⌚ Garmin hodinky', style: TextStyle(fontSize: 12, fontWeight: FontWeight.w500)),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                paused ? pausedLabel : ageText,
                textAlign: TextAlign.end,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 10, color: stale ? context.gb.bad : context.gb.text3),
              ),
            ),
          ],),
          const SizedBox(height: 8),
          Row(children: [
            Expanded(child: Column(children: [
              // T1-07 (T2-A): ⛔ ne 🔋 — tester to četl jako baterii hodinek.
              Text(
                '💪 $bbLabel',
                style: const TextStyle(fontSize: 11),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 4),
              Text(
                // T1-07 (T2-A): index 0–100, ⛔ ne „%" (nečíst jako baterii).
                ciq.bodyBattery != null ? '${ciq.bodyBattery}' : '—',
                style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold, color: _bbColor(ciq.bodyBattery)),
              ),
              // 2026-09-21: stáří PER METRIKA (blok `metrics` z `/latest`) —
              // hlavička ukazuje nejnovější metriku, tohle přizná, když je
              // Body Battery výrazně starší. `null` → nic navíc.
              if (!paused && ciq.metricAgeLabel(ciq.bodyBatteryAt) != null)
                Text(
                  ciq.metricAgeLabel(ciq.bodyBatteryAt)!,
                  style: TextStyle(fontSize: 10, color: context.gb.text3),
                ),
            ],),),
            Container(width: 0.5, height: 40, color: context.gb.border2),
            Expanded(child: Column(children: [
              const Text('😰 Stres', style: TextStyle(fontSize: 11)),
              const SizedBox(height: 4),
              Text(
                ciq.stress != null ? '${ciq.stress}' : '—',
                style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold, color: _stressColor(ciq.stress)),
              ),
              if (ciq.stress != null)
                Text(ciq.stressZone, style: TextStyle(fontSize: 10, color: _stressColor(ciq.stress))),
              if (!paused && ciq.metricAgeLabel(ciq.stressAt) != null)
                Text(
                  ciq.metricAgeLabel(ciq.stressAt)!,
                  style: TextStyle(fontSize: 10, color: context.gb.text3),
                ),
            ],),),
          ],),
        ],),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    // M145d: Wrap in BlocListener for reactive CIQ updates.
    // Uses try/catch builder pattern — if DashboardBloc is not in tree,
    // falls back to non-reactive mode (data loaded in _init).
    Widget body = Scaffold(
      appBar: AppBar(title: const Text('Zdraví & Aktivita')),
      body: RefreshIndicator(
        onRefresh: _refresh,
        // ⭐ 2026-08: obrazovka se UŽ NEZAMYKÁ za Health Connect. Uživatel
        // s Garminem nebo Ourou a bez Health Connectu tu dřív viděl jen
        // „Health Connect není nainstalován" a žádná data, přestože server
        // jeho hodnoty měl. Chybějící oprávnění je teď informace v patičce.
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : _buildDashboard(theme),
      ),
    );

    // Try to add BlocListener if DashboardBloc is available:
    try {
      // Check if bloc exists (throws if not)
      context.read<DashboardBloc>();
      body = BlocListener<DashboardBloc, DashboardState>(
        listenWhen: (prev, curr) => prev.garminCIQ != curr.garminCIQ,
        listener: (_, state) {
          if (state.garminCIQ != null && mounted) {
            setState(() => _garminCIQ = state.garminCIQ);
          }
        },
        child: body,
      );
    } catch (_) {
      // No DashboardBloc — non-reactive mode OK
    }

    return body;
  }

  /// Poznámka o Health Connectu. ⚠️ Není to prázdná obrazovka — Health
  /// Connect je JEN JEDEN ze tří zdrojů. Když chybí, ostatní data platí dál.
  Widget _buildHealthConnectNotice(
      ThemeData theme, HealthConnectNotice notice,) {
    // ✅ Vše v pořádku → ⛔ nic neříkat.
    if (notice == HealthConnectNotice.none) return const SizedBox.shrink();

    // ⭐ M-04/M-05: záměr u Health Connectu.
    //   • `dont_use` → ⛔ upozornění se neukazuje vůbec — „nemám to" není
    //     věc k řešení a výzva „udělte oprávnění" by byla přesně ten falešný
    //     poplach, který uživatele naučí hlášky ignorovat,
    //   • `pause` → bez varování a bez tlačítka; jen tichá věta
    //     `dataSourceStatePaused`,
    //   • jinak (vč. `null` = cache není) → 🔴 přesně jako dnes.
    if (_intents.isDontUse(WearableSourceIds.healthConnect)) {
      return const SizedBox.shrink();
    }
    if (_intents.isPaused(WearableSourceIds.healthConnect)) {
      final pausedLabel = AppLocalizations.of(context)?.dataSourceStatePaused ??
          'Hlídání pozastaveno';
      return Padding(
        padding: const EdgeInsets.only(top: 16),
        child: Text(
          'Health Connect: $pausedLabel.',
          style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurface.withValues(alpha: 0.6),),
          textAlign: TextAlign.center,
        ),
      );
    }

    // ❔ NEVÍME → tichá věta bez výzvy k akci a ⛔ bez tlačítka „Nastavit".
    // Vyzývat k udělení oprávnění, o kterých nevíme, jestli chybí, je přesně
    // ten falešný poplach, který uživatele naučí hlášky ignorovat.
    if (notice == HealthConnectNotice.unknown) {
      return Padding(
        padding: const EdgeInsets.only(top: 16),
        child: Text(
          'Health Connect: stav připojení se nepodařilo ověřit. '
          'Data se přesto zkusila načíst.',
          style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurface.withValues(alpha: 0.6),),
          textAlign: TextAlign.center,
        ),
      );
    }

    // ⚠️ ČÁSTEČNĚ → řekni KONKRÉTNĚ, co chybí. ⛔ Ne velká karta „nemá
    // oprávnění" — většina dat chodí dál.
    if (notice == HealthConnectNotice.partial) {
      return Padding(
        padding: const EdgeInsets.only(top: 16),
        child: Row(
          children: [
            Expanded(
              child: Text(
                'Health Connect: chybí ${_status.missingLabels}.',
                style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurface.withValues(alpha: 0.7),),
              ),
            ),
            TextButton(
              onPressed: () => context.push('/garmin-setup'),
              child: const Text('Doplnit'),
            ),
          ],
        ),
      );
    }

    return Card(
      margin: const EdgeInsets.only(top: 16),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              const Icon(Icons.health_and_safety_outlined, size: 18),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  notice == HealthConnectNotice.noPermission
                      ? 'Health Connect nemá oprávnění'
                      : 'Health Connect není nainstalován',
                  style: theme.textTheme.titleSmall,
                ),
              ),
            ],),
            const SizedBox(height: 6),
            Text(
              'Data z telefonu se tím pádem nezapočítávají. Hodnoty z hodinek '
              'a prstenu to neovlivňuje — chodí na server přímo.',
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: theme.colorScheme.onSurface.withValues(alpha: 0.6)),
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: () => context.push('/garmin-setup'),
                icon: const Icon(Icons.settings, size: 16),
                label: const Text('Nastavit'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildDashboard(ThemeData theme) {
    final d = _data;

    // M145d: Use local _garminCIQ (loaded in _init + updated via BlocListener)
    final garminCIQ = _garminCIQ;

    // ⭐ M-04: „nemám Garmin" → ⛔ živá karta ani grafy Body Battery/stresu
    // (a hláška o jejich načtení) se nekreslí vůbec. „Dočasně nehlídat" →
    // karta i grafy zůstávají, ale ⛔ bez varování o selhání načtení.
    // `null` (cache není) → 🔴 přesně jako dnes.
    final garminHidden = _intents.isDontUse(WearableSourceIds.garmin);
    final garminQuiet =
        garminHidden || _intents.isPaused(WearableSourceIds.garmin);

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        // ⭐ Denní přehled ze serveru — VŠECHNY metriky, které kterýkoli
        // připojený zdroj dodal, každá se zdrojem. Nahrazuje pět ručně
        // skládaných karet (kroky/spánek/tep/SpO₂/kalorie), které znaly jen
        // Health Connect a u chybějící hodnoty kreslily pomlčku.
        WearableDailySection(key: _dailyKey),

        const SizedBox(height: 6),
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            onPressed: () => context.push('/wearable-source-priority'),
            icon: const Icon(Icons.tune, size: 16),
            label: Text(
              AppLocalizations.of(context)!.garminDashboardChangePriority,
            ),
          ),
        ),

        const SizedBox(height: 10),

        // Živě z hodinek (ne denní souhrn) — Body Battery a stres „teď".
        if (!garminHidden) _buildGarminCIQCard(garminCIQ, theme),

        // M145b: HR timeline chart (from Health Connect)
        if (d != null && d.hrTimeline.length > 2) ...[
          const SizedBox(height: 8),
          _HRTimelineCard(hrPoints: d.hrTimeline),
        ],

        // ⛔ Historie se nenačetla: bez téhle věty by chybějící grafy vypadaly
        // stejně jako „ještě není co kreslit". (Pozastaveno/nemám → ticho.)
        if (!garminQuiet && _historyFailed && _garminHistory.isEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Text(
              'Grafy Body Battery a stresu se nepodařilo načíst. '
              'Zkuste to za chvíli znovu (táhněte dolů).',
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: context.gb.warn),
              textAlign: TextAlign.center,
            ),
          ),

        // Garmin CIQ charts (Body Battery + Stress history)
        if (!garminHidden && _garminHistory.isNotEmpty) ...[
          const SizedBox(height: 16),
          // Period switcher
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            _periodChip('24h', 24),
            const SizedBox(width: 8),
            _periodChip('7 dní', 168),
          ],),
          const SizedBox(height: 8),
          _BodyBatteryChart(readings: _garminHistory, hours: _historyHours),
          const SizedBox(height: 8),
          _StressChart(readings: _garminHistory, hours: _historyHours),
        ],

        // ⚠️ ZACHOVÁNO z původní obrazovky: uvnitř JEDNOHO Health Connectu
        // může tutéž chůzi hlásit hodinek i telefon zároveň. Server to nemá
        // jak poznat (`data_sources` je volný text) — proto to musí říct
        // appka, která ty přispěvatele vidí.
        if (d != null && d.dataSources.length > 1)
          Padding(
            padding: const EdgeInsets.only(top: 16),
            child: Text(
              '⚠️ Health Connect sbírá data z více aplikací '
              '(${d.dataSources.join(", ")}). Tutéž aktivitu tak může hlásit '
              'dvakrát. Doporučujeme v něm nechat jediný zdroj.',
              style: TextStyle(fontSize: 11, color: context.gb.warn),
              textAlign: TextAlign.center,
            ),
          ),

        // Health Connect = jeden ze tří zdrojů. Chybí-li, zbytek platí dál.
        // ⭐ Co se ukáže, rozhoduje čistá funkce `healthConnectNotice` —
        // ⛔ při ❔ „nevíme" se karta s výzvou NEUKÁŽE.
        _buildHealthConnectNotice(
          theme,
          healthConnectNotice(available: _available, status: _status),
        ),

        // Sync footer
        const SizedBox(height: 12),
        Center(
          child: _refreshing
              ? const SizedBox(
                  width: 20, height: 20,
                  child: CircularProgressIndicator(strokeWidth: 2),)
              : IconButton(
                  onPressed: _refresh,
                  icon: const Icon(Icons.sync, size: 24),
                  tooltip: 'Aktualizovat',
                ),
        ),
        const SizedBox(height: 16),
      ],
    );
  }
}

// ─── Color helpers ──────────────────────────────────────────────────

Color _bbColor(int? bb) {
  if (bb == null) return SemanticColors.garminUnknown;
  if (bb >= 75) return SemanticColors.garminCalm;
  if (bb >= 50) return SemanticColors.garminLow;
  if (bb >= 25) return SemanticColors.garminMedium;
  return SemanticColors.garminHigh;
}

Color _stressColor(int? stress) {
  if (stress == null) return SemanticColors.garminUnknown;
  if (stress <= 25) return SemanticColors.garminCalm;
  if (stress <= 50) return SemanticColors.garminLow;
  if (stress <= 75) return SemanticColors.garminMedium;
  return SemanticColors.garminHigh;
}

// ─── M145b: HR Timeline Chart ──────────────────────────────────────

class _HRTimelineCard extends StatelessWidget {
  final List<HRDataPoint> hrPoints;
  const _HRTimelineCard({required this.hrPoints});

  @override
  Widget build(BuildContext context) {
    if (hrPoints.isEmpty) return const SizedBox.shrink();

    final now = DateTime.now();
    final startTime = now.subtract(const Duration(hours: 24));

    final spots = hrPoints
        .where((p) => p.timestamp.isAfter(startTime))
        .map((p) {
      final x = p.timestamp.difference(startTime).inMinutes.toDouble();
      return FlSpot(x, p.heartRate.toDouble());
    }).toList();

    if (spots.isEmpty) return const SizedBox.shrink();

    final maxHr = spots.map((s) => s.y).reduce((a, b) => a > b ? a : b);
    final minHr = spots.map((s) => s.y).reduce((a, b) => a < b ? a : b);
    final theme = Theme.of(context);

    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              const Icon(Icons.favorite, color: SemanticColors.heartRate, size: 18),
              const SizedBox(width: 6),
              Text('Tepová frekvence — 24h', style: theme.textTheme.titleSmall),
              const Spacer(),
              Text(
                '${minHr.toInt()}–${maxHr.toInt()} bpm',
                style: theme.textTheme.labelSmall?.copyWith(color: context.gb.text3),
              ),
            ],),
            const SizedBox(height: 10),
            SizedBox(
              height: 100,
              child: LineChart(LineChartData(
                gridData: FlGridData(
                  show: true,
                  horizontalInterval: 20,
                  getDrawingHorizontalLine: (_) => FlLine(
                    color: theme.dividerColor.withValues(alpha: 0.2),
                    strokeWidth: 0.5,
                  ),
                  drawVerticalLine: false,
                ),
                titlesData: FlTitlesData(
                  leftTitles: AxisTitles(
                    sideTitles: SideTitles(
                      showTitles: true,
                      reservedSize: 28,
                      interval: 20,
                      getTitlesWidget: (val, _) => Text(
                        '${val.toInt()}',
                        style: TextStyle(fontSize: 9, color: context.gb.text3),
                      ),
                    ),
                  ),
                  bottomTitles: AxisTitles(
                    sideTitles: SideTitles(
                      showTitles: true,
                      reservedSize: 14,
                      interval: 240, // every 4 hours
                      getTitlesWidget: (val, _) {
                        final t = startTime.add(Duration(minutes: val.toInt()));
                        return Text(
                          '${t.hour}:00',
                          style: TextStyle(fontSize: 8, color: context.gb.text3),
                        );
                      },
                    ),
                  ),
                  topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                  rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                ),
                borderData: FlBorderData(show: false),
                minY: (minHr - 10).clamp(30, 200),
                maxY: (maxHr + 10).clamp(50, 220),
                lineBarsData: [
                  LineChartBarData(
                    spots: spots,
                    isCurved: true,
                    color: SemanticColors.heartRate,
                    barWidth: 1.5,
                    dotData: const FlDotData(show: false),
                    belowBarData: BarAreaData(
                      show: true,
                      color: SemanticColors.heartRate.withValues(alpha: 0.08),
                    ),
                  ),
                ],
              ),),
            ),
          ],
        ),
      ),
    );
  }
}

// ─── Body Battery 24h Chart ──────────────────────────────────────
//
// (2026-08: `_DataCard`, `_StatItem` a `_PhaseChip` odstraněny — kreslily
// denní hodnoty z Health Connectu, které teď dodává `WearableDailySection`
// z jednoho serverového endpointu.)

class _BodyBatteryChart extends StatelessWidget {
  final List<GarminCIQReading> readings;
  final int hours;

  const _BodyBatteryChart({required this.readings, required this.hours});

  @override
  Widget build(BuildContext context) {
    final startTime = DateTime.now().subtract(Duration(hours: hours));
    final spots = readings
        .where((r) => r.bodyBattery != null && r.timestamp.isAfter(startTime))
        .map((r) => FlSpot(
              r.timestamp.difference(startTime).inMinutes.toDouble(),
              r.bodyBattery!.toDouble(),
            ),)
        .toList();

    if (spots.length < 2) return const SizedBox.shrink();

    return Card(
      color: context.gb.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: context.gb.border, width: 0.5),
      ),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(children: [
          Row(children: [
            // T1-07 (T2-A): ⛔ ne 🔋 (baterie hodinek).
            const Text('💪', style: TextStyle(fontSize: 14)),
            const SizedBox(width: 6),
            Text('Body Battery — ${hours}h',
                style: TextStyle(
                    fontSize: 13,
                    color: context.gb.text,
                    fontWeight: FontWeight.w500,),),
            const Spacer(),
            // T1-07 (T2-A): index, ⛔ ne „%".
            Text('${spots.last.y.toInt()}',
                style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.bold,
                    color: _bbChartColor(spots.last.y.toInt()),),),
          ],),
          const SizedBox(height: 10),
          SizedBox(
            height: 100,
            child: LineChart(LineChartData(
              gridData: FlGridData(
                show: true,
                horizontalInterval: 25,
                getDrawingHorizontalLine: (val) => FlLine(
                    color: context.gb.border, strokeWidth: 0.5,),
                drawVerticalLine: false,
              ),
              titlesData: FlTitlesData(
                leftTitles: AxisTitles(
                    sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 28,
                  interval: 25,
                  getTitlesWidget: (val, _) => Text('${val.toInt()}',
                      style: TextStyle(
                          fontSize: 8, color: context.gb.text3,),),
                ),),
                bottomTitles: AxisTitles(
                    sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 16,
                  interval: hours == 24 ? 240 : 1440,
                  getTitlesWidget: (val, _) {
                    final t = startTime.add(Duration(minutes: val.toInt()));
                    return Text(
                        hours <= 24 ? '${t.hour}:00' : '${t.day}.${t.month}.',
                        style: TextStyle(
                            fontSize: 8, color: context.gb.text3,),);
                  },
                ),),
                topTitles:
                    const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                rightTitles:
                    const AxisTitles(sideTitles: SideTitles(showTitles: false)),
              ),
              borderData: FlBorderData(show: false),
              minY: 0,
              maxY: 100,
              rangeAnnotations: RangeAnnotations(
                horizontalRangeAnnotations: [
                  HorizontalRangeAnnotation(
                      y1: 0,
                      y2: 25,
                      color: SemanticColors.garminHigh.withValues(alpha: 0.05),),
                  HorizontalRangeAnnotation(
                      y1: 75,
                      y2: 100,
                      color: SemanticColors.garminCalm.withValues(alpha: 0.05),),
                ],
              ),
              lineBarsData: [
                LineChartBarData(
                  spots: spots,
                  isCurved: true,
                  color: SemanticColors.garminCalm,
                  barWidth: 2,
                  dotData: const FlDotData(show: false),
                  belowBarData: BarAreaData(
                      show: true,
                      color: SemanticColors.garminCalm.withValues(alpha: 0.08),),
                ),
              ],
            ),),
          ),
        ],),
      ),
    );
  }

  Color _bbChartColor(int bb) {
    if (bb >= 75) return SemanticColors.garminCalm;
    if (bb >= 50) return SemanticColors.garminLow;
    if (bb >= 25) return SemanticColors.garminMedium;
    return SemanticColors.garminHigh;
  }
}

// ─── Stress 24h Chart ────────────────────────────────────────────

class _StressChart extends StatelessWidget {
  final List<GarminCIQReading> readings;
  final int hours;

  const _StressChart({required this.readings, required this.hours});

  @override
  Widget build(BuildContext context) {
    final startTime = DateTime.now().subtract(Duration(hours: hours));
    final spots = readings
        .where((r) => r.stress != null && r.timestamp.isAfter(startTime))
        .map((r) => FlSpot(
              r.timestamp.difference(startTime).inMinutes.toDouble(),
              r.stress!.toDouble(),
            ),)
        .toList();

    if (spots.length < 2) return const SizedBox.shrink();

    final avgStress =
        spots.map((s) => s.y).reduce((a, b) => a + b) / spots.length;

    return Card(
      color: context.gb.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: context.gb.border, width: 0.5),
      ),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(children: [
          Row(children: [
            const Text('😰', style: TextStyle(fontSize: 14)),
            const SizedBox(width: 6),
            Text('Stres — ${hours}h',
                style: TextStyle(
                    fontSize: 13,
                    color: context.gb.text,
                    fontWeight: FontWeight.w500,),),
            const Spacer(),
            Text('∅ ${avgStress.toInt()}',
                style: TextStyle(fontSize: 11, color: context.gb.text3),),
          ],),
          const SizedBox(height: 10),
          SizedBox(
            height: 100,
            child: LineChart(LineChartData(
              gridData: FlGridData(
                show: true,
                horizontalInterval: 25,
                getDrawingHorizontalLine: (val) => FlLine(
                    color: context.gb.border, strokeWidth: 0.5,),
                drawVerticalLine: false,
              ),
              titlesData: FlTitlesData(
                leftTitles: AxisTitles(
                    sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 28,
                  interval: 25,
                  getTitlesWidget: (val, _) => Text('${val.toInt()}',
                      style: TextStyle(
                          fontSize: 8, color: context.gb.text3,),),
                ),),
                bottomTitles: AxisTitles(
                    sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 16,
                  interval: hours == 24 ? 240 : 1440,
                  getTitlesWidget: (val, _) {
                    final t = startTime.add(Duration(minutes: val.toInt()));
                    return Text(
                        hours <= 24 ? '${t.hour}:00' : '${t.day}.${t.month}.',
                        style: TextStyle(
                            fontSize: 8, color: context.gb.text3,),);
                  },
                ),),
                topTitles:
                    const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                rightTitles:
                    const AxisTitles(sideTitles: SideTitles(showTitles: false)),
              ),
              borderData: FlBorderData(show: false),
              minY: 0,
              maxY: 100,
              rangeAnnotations: RangeAnnotations(
                horizontalRangeAnnotations: [
                  HorizontalRangeAnnotation(
                      y1: 0,
                      y2: 25,
                      color: SemanticColors.garminCalm.withValues(alpha: 0.05),),
                  HorizontalRangeAnnotation(
                      y1: 50,
                      y2: 75,
                      color: SemanticColors.garminMedium.withValues(alpha: 0.05),),
                  HorizontalRangeAnnotation(
                      y1: 75,
                      y2: 100,
                      color: SemanticColors.garminHigh.withValues(alpha: 0.05),),
                ],
              ),
              lineBarsData: [
                LineChartBarData(
                  spots: spots,
                  isCurved: true,
                  color: SemanticColors.garminMedium,
                  barWidth: 2,
                  dotData: const FlDotData(show: false),
                  belowBarData: BarAreaData(
                      show: true,
                      color: SemanticColors.garminMedium.withValues(alpha: 0.06),),
                ),
              ],
            ),),
          ),
          const SizedBox(height: 6),
          Row(children: [
            _legendDot(context, SemanticColors.garminCalm, 'Klidný'),
            const SizedBox(width: 6),
            _legendDot(context, SemanticColors.garminLow, 'Nízký'),
            const SizedBox(width: 6),
            _legendDot(context, SemanticColors.garminMedium, 'Střední'),
            const SizedBox(width: 6),
            _legendDot(context, SemanticColors.garminHigh, 'Vysoký'),
          ],),
        ],),
      ),
    );
  }

  Widget _legendDot(BuildContext context, Color color, String label) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
              width: 8,
              height: 8,
              decoration:
                  BoxDecoration(color: color, shape: BoxShape.circle),),
          const SizedBox(width: 3),
          Text(label,
              style: TextStyle(fontSize: 9, color: context.gb.text3),),
        ],
      );
}
