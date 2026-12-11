// Dexcom detail / připojení — podstránka Senzor hubu.
//
// #189 (2026-07): dotaženo na PARITU s Libre detailem (sensor_libre_page.dart) —
// v mezích toho, co dává Dexcom Share follower API. Ukazuje stav připojení,
// poslední hodnotu + čas + trend, mini-historii posledních čtení a stav
// pollingu (kdy naposledy staženo). Co Share NEDÁVÁ (sériové číslo / aktivace /
// expirace senzoru — na rozdíl od Libre přes NFC) je vědomě vynecháno a
// označeno jako nedostupné.
//
// Data: [DexcomShareService] (živý stav pollingu, poslední chyba) + lokální DB
// přes [GlucoseReadingDao] (persistentní historie source='dexcom_share') +
// [UserSettingsService] (connected flag, region). Připojení / odpojení řeší
// sdílená [DexcomConnectionTile] (beze změny). Heslo se NIKDY neloguje.
import 'package:flutter/material.dart';

import 'package:mobile/core/constants/glucose_display_freshness.dart'; // strop stáří zobrazené hodnoty (10. 9. 2026)
import 'package:mobile/core/services/dexcom_chyba_text.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_session_card.dart';
import 'package:mobile/presentation/widgets/cgm_value_too_old.dart'; // třetí stav místo čísla
import 'package:mobile/presentation/widgets/dexcom_connection_tile.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // 1611
import 'package:mobile/core/theme/gb_colors.dart';

/// Detail Dexcom senzoru: stav + poslední hodnota + historie + připojení.
class SensorDexcomPage extends StatefulWidget {
  const SensorDexcomPage({super.key});

  @override
  State<SensorDexcomPage> createState() => _SensorDexcomPageState();
}

class _SensorDexcomPageState extends State<SensorDexcomPage> {
  static const _source = 'dexcom_share';

  bool _loading = true;

  // Stav připojení / pollingu.
  bool _connected = false;
  bool _isLoggedIn = false;
  bool _isPolling = false;
  String? _region;
  String? _lastError;

  // Poslední hodnota + historie.
  double? _lastValue;
  DateTime? _lastTime;
  GlucoseTrend _trend = GlucoseTrend.unknown;
  List<GlucoseReadingRow> _history = const [];

  // Dnešní statistika (jen Dexcom čtení).
  double? _avgToday;
  double? _minToday;
  double? _maxToday;
  double? _tirToday;
  double _tirLow = 3.9;
  double _tirHigh = 10.0;

  /// Běžící DEXCOM session z „Výměna senzoru" — zdroj pravdy pro odpočet.
  ///
  /// ⚖️ SYMETRIE (8/2026): Libre detail odpočet životnosti ukazoval od začátku,
  /// Dexcom detail žádný neměl — „kolik senzoru zbývá" se tedy dalo přečíst jen
  /// u jednoho ze dvou senzorů, přestože session se vede úplně stejně pro oba.
  /// Share sice sériové číslo ani expiraci nedává (viz poznámka dole na
  /// stránce), ale ZAZNAMENANÁ session je na Share nezávislá.
  SensorSession? _tracked;

  /// Rodiny, ze kterých právě chodí data (viz [liveSensorFamilies]) — aby
  /// přeteklá session, kterou přebral jiný živý senzor, říkala tady totéž co
  /// hub a dashboard.
  Set<String> _liveFamilies = const <String>{};

  @override
  void initState() {
    super.initState();
    _loadData();
  }

  Future<void> _loadData() async {
    if (mounted) setState(() => _loading = true);

    final service = getIt<DexcomShareService>();
    final settings = getIt<UserSettingsService>();
    final dao = getIt<GlucoseReadingDao>();

    final connected = await settings.isDexcomConnected();
    String? region;
    if (connected) {
      region = await settings.getDexcomRegion();
    }

    // Cílový rozsah pro TIR (fallback 3.9/10.0 z getterů).
    final tirLow = await settings.getGlucoseTargetLow();
    final tirHigh = await settings.getGlucoseTargetHigh();

    // Mini-historie posledních čtení (nejnovější první) — z persistentní DB.
    final history = await dao.getRecentBySource(_source, limit: 12);

    // Dnešní statistika z DB (jen Dexcom čtení).
    final now = DateTime.now();
    final todayStart = DateTime(now.year, now.month, now.day);
    final todayAll = await dao.getByTimeRange(from: todayStart, to: now);
    final todayDexcom =
        todayAll.where((r) => r.source == _source).toList();

    double? avg, min, max, tir;
    if (todayDexcom.isNotEmpty) {
      final values = todayDexcom.map((r) => r.value).toList();
      final sum = values.fold<double>(0, (s, v) => s + v);
      avg = sum / values.length;
      min = values.reduce((a, b) => a < b ? a : b);
      max = values.reduce((a, b) => a > b ? a : b);
      final inRange =
          values.where((v) => v >= tirLow && v <= tirHigh).length;
      tir = (inRange / values.length) * 100;
    }

    // Poslední hodnota: preferuj DB (přežije restart), fallback na in-memory
    // service (čerstvý poll, který ještě nemusí být v DB streamu).
    double? lastValue;
    DateTime? lastTime;
    if (history.isNotEmpty) {
      lastValue = history.first.value;
      lastTime = history.first.timestamp;
    } else if (service.lastReading != null) {
      lastValue = service.lastReading!.value;
      lastTime = service.lastReading!.timestamp;
    }

    // Trend z historie (vzestupně) — stejná logika jako dashboard (#188).
    final ascending = history.reversed
        .map((r) => GlucoseReading(timestamp: r.timestamp, value: r.value))
        .toList();
    final trend = MockCgmService.calculateTrend(ascending);

    // Zaznamenaná session + živé rodiny (fail-open: chyba = prostě bez
    // odpočtu, stránka se kvůli tomu nesmí rozbít).
    // ⚠️ `activeForFamily('dexcom')` — přesně jako Libre detail bere jen svoji
    // rodinu, aby tahle stránka neukázala odpočet LIBRE senzoru. Bere i session
    // bez určeného typu (starší data), takže s jediným senzorem se nic nemění.
    SensorSession? tracked;
    try {
      if (getIt.isRegistered<SensorSessionService>()) {
        tracked = await getIt<SensorSessionService>().activeForFamily('dexcom');
      }
    } catch (_) {
      tracked = null;
    }
    final liveFamilies = await liveSensorFamilies();

    if (mounted) {
      setState(() {
        _loading = false;
        _tracked = tracked;
        _liveFamilies = liveFamilies;
        _connected = connected;
        _region = region;
        _isLoggedIn = service.isLoggedIn;
        _isPolling = service.isPolling;
        _lastError = service.lastError;
        _history = history;
        _lastValue = lastValue;
        _lastTime = lastTime;
        _trend = trend;
        _avgToday = avg;
        _minToday = min;
        _maxToday = max;
        _tirToday = tir;
        _tirLow = tirLow;
        _tirHigh = tirHigh;
      });
    }
  }

  /// Region → čitelný popisek.
  static String _regionLabel(AppLocalizations l10n, String? region) =>
      switch (region) {
        'us' => 'USA',
        'jp' => l10n.sensorDexcomRegionJapan,
        _ => l10n.sensorDexcomRegionEu,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Dexcom')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _loadData,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  // ── Identita ──
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Row(
                        children: [
                          Icon(
                            Icons.bloodtype_outlined,
                            size: 40,
                            color: theme.colorScheme.primary,
                          ),
                          const SizedBox(width: 16),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Dexcom (Share)',
                                  style: theme.textTheme.titleMedium,
                                ),
                                Text(
                                  // Share = cloud follower, ne přímý senzor.
                                  'Cloud follower · Dexcom Share',
                                  style: theme.textTheme.bodySmall,
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),

                  // ── Stav připojení ──
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            l10n.sensorConnectionStatus,
                            style: theme.textTheme.titleSmall,
                          ),
                          const SizedBox(height: 8),
                          _InfoRow(
                            label: l10n.sensorDataSource,
                            value: _connected
                                ? 'Dexcom Share'
                                : l10n.settingsLluDisconnected,
                            icon: _connected
                                ? Icons.check_circle
                                : Icons.cancel,
                            iconColor:
                                _connected ? context.gb.good : context.gb.bad,
                          ),
                          if (_connected)
                            _InfoRow(
                              label: l10n.sensorDexcomRegion,
                              value: _regionLabel(l10n, _region),
                            ),
                          _InfoRow(
                            label: l10n.sensorDexcomStatus,
                            value: _isPolling
                                ? l10n.sensorDexcomPollingActive
                                : (_connected
                                    ? l10n.sensorDexcomConnectedPollingStopped
                                    : l10n.sensorPollingStopped),
                            icon: _isPolling
                                ? Icons.sync
                                : Icons.sync_disabled,
                            iconColor:
                                _isPolling ? context.gb.good : context.gb.text3,
                          ),
                          _InfoRow(
                            label: l10n.sensorDexcomSession,
                            value: _isLoggedIn
                                ? l10n.sensorDexcomLoggedIn
                                : (_connected
                                    ? l10n.sensorDexcomRenewOnNextFetch
                                    : '—'),
                          ),
                          _InfoRow(
                            label: l10n.sensorDexcomLastFetch,
                            value: _lastTime != null
                                ? _timeAgo(_lastTime!)
                                : l10n.sensorDexcomNoneYet,
                          ),
                          if (_lastError != null && _connected)
                            _InfoRow(
                              label: l10n.sensorDexcomLastError,
                              // 1.51.0: česká věta místo syrového textu knihovny
                              value: DexcomChybaText.text(l10n, _lastError!),
                              icon: Icons.warning_amber_rounded,
                              iconColor: context.gb.warn,
                            ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),

                  // ── Životnost senzoru ──
                  // ⚖️ SYMETRIE s Libre detailem: JEDEN zdroj čísel
                  // (`SensorSessionService`), jeden widget, stejné věty.
                  // Karta se ukáže, jen když uživatel výměnu zaznamenal —
                  // „nenastaveno = neotravuje" (Share sám o životnosti nic
                  // neví, takže tu není na co padnout).
                  if (_tracked != null) ...[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              l10n.sensorLifetime,
                              style: theme.textTheme.titleSmall,
                            ),
                            const SizedBox(height: 8),
                            _InfoRow(
                              label: l10n.sensorDexcomApplied,
                              value: _fmtDate(l10n, _tracked!.startedAt),
                            ),
                            _InfoRow(
                              label: l10n.sensorDexcomEnd,
                              value: _fmtDate(
                                l10n,
                                SensorSessionService.evaluate(_tracked!).endsAt,
                              ),
                            ),
                            const SizedBox(height: 8),
                            TrackedSensorLifetime(
                              session: _tracked!,
                              liveFamilies: _liveFamilies,
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],

                  // ── Aktuální hodnota ──
                  // 🔴 10. 9. 2026: i tady se kreslilo velké barevné číslo se
                  // šipkou a stáří jen drobným písmem pod ním — stejná past
                  // jako na Přehledu (14 dní staré `4.7 →`). Nad hodinu se
                  // číslo ⛔ NEKRESLÍ; místo něj prázdný stav s faktem.
                  // ⛔ Jen zobrazení — statistiky dne, historie ani alarmy se
                  // tím neřídí.
                  if (_lastValue != null) ...[
                    if (!GlucoseDisplayGate.isDisplayable(_lastTime))
                      CgmValueTooOldPanel(
                        lastTimestamp: _lastTime,
                        sourceLabel: 'Dexcom',
                        // Na detailu čidla je řeč o JEDNOM senzoru, ne o
                        // hlídání jako takovém → větu o alarmech neopakujeme.
                        showAlarmsNote: false,
                      )
                    else
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                l10n.sensorCurrentValue,
                                style: theme.textTheme.titleSmall,
                              ),
                              const SizedBox(height: 8),
                              Row(
                                crossAxisAlignment: CrossAxisAlignment.baseline,
                                textBaseline: TextBaseline.alphabetic,
                                children: [
                                  Text(
                                    '${mmolUi(context, _lastValue!)} mmol/L',
                                    style: theme.textTheme.headlineMedium
                                        ?.copyWith(
                                      fontWeight: FontWeight.bold,
                                      color: _glucoseColor(_lastValue!),
                                    ),
                                  ),
                                  if (_trend != GlucoseTrend.unknown) ...[
                                    const SizedBox(width: 10),
                                    Text(
                                      MockCgmService.trendArrow(_trend),
                                      style: theme.textTheme.headlineSmall
                                          ?.copyWith(
                                        color: _glucoseColor(_lastValue!),
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                              if (_lastTime != null)
                                Text(
                                  '${l10n.sensorUpdated}: ${_timeAgo(_lastTime!)}',
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: theme.colorScheme.onSurface
                                        .withValues(alpha: 0.6),
                                  ),
                                ),
                            ],
                          ),
                        ),
                      ),
                    const SizedBox(height: 12),
                  ],

                  // ── Mini-historie ──
                  if (_history.isNotEmpty) ...[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              l10n.sensorDexcomLastReadings,
                              style: theme.textTheme.titleSmall,
                            ),
                            const SizedBox(height: 8),
                            for (final r in _history)
                              Padding(
                                padding:
                                    const EdgeInsets.symmetric(vertical: 3),
                                child: Row(
                                  children: [
                                    SizedBox(
                                      width: 64,
                                      child: Text(
                                        _fmtClock(r.timestamp),
                                        style: theme.textTheme.bodySmall
                                            ?.copyWith(
                                          color: theme.colorScheme.onSurface
                                              .withValues(alpha: 0.6),
                                        ),
                                      ),
                                    ),
                                    Text(
                                      '${mmolUi(context, r.value)} mmol/L',
                                      style:
                                          theme.textTheme.bodyMedium?.copyWith(
                                        fontWeight: FontWeight.w600,
                                        color: _glucoseColor(r.value),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],

                  // ── Dnešní statistika ──
                  if (_avgToday != null) ...[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              l10n.sensorDexcomStatsToday,
                              style: theme.textTheme.titleSmall,
                            ),
                            const SizedBox(height: 8),
                            _InfoRow(
                              label: l10n.sensorAvg,
                              value: '${mmolUi(context, _avgToday!)} mmol/L',
                            ),
                            _InfoRow(
                              label: 'Min / Max',
                              value:
                                  '${mmolUi(context, _minToday!)} / ${mmolUi(context, _maxToday!)} mmol/L',
                            ),
                            if (_tirToday != null)
                              _InfoRow(
                                label: 'TIR',
                                value: '${_tirToday!.toStringAsFixed(0)}% '
                                    '(${mmolUi(context, _tirLow)}–'
                                    '${mmolUi(context, _tirHigh)})',
                              ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],

                  // Refresh
                  if (_connected) ...[
                    FilledButton.icon(
                      onPressed: _loadData,
                      icon: const Icon(Icons.refresh),
                      label: Text(l10n.sensorDexcomRefresh),
                    ),
                    const SizedBox(height: 16),
                  ],

                  // ── Co Share neposkytuje (na rozdíl od Libre NFC) ──
                  Card(
                    color: theme.colorScheme.surfaceContainerHighest
                        .withValues(alpha: 0.4),
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Icon(
                                Icons.info_outline,
                                size: 18,
                                color: theme.colorScheme.onSurface
                                    .withValues(alpha: 0.6),
                              ),
                              const SizedBox(width: 8),
                              Text(
                                'Dexcom Share',
                                style: theme.textTheme.titleSmall,
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          Text(
                            l10n.sensorDexcomShareInfo,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurface
                                  .withValues(alpha: 0.7),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),

                  // ── Připojení / odpojení (sdílená dlaždice) ──
                  const DexcomConnectionTile(),
                ],
              ),
            ),
    );
  }

  /// Datum + HODINA (stejný tvar jako Libre detail).
  ///
  /// ⚠️ Hodina je povinná: odpočet jede v celých 24h blocích, takže samotné
  /// datum svádí ke kalendářnímu počítání a rozchází se s ním o den.
  /// ⭐ U4 (11. 10. 2026): tvar podle jazyka (dřív natvrdo „6.9.2026 08:05"
  /// i v EN) — sdílené s kartou senzoru ([textDatumCasuSenzoru]).
  String _fmtDate(AppLocalizations l10n, DateTime dt) =>
      textDatumCasuSenzoru(l10n, dt.toLocal());

  String _fmtClock(DateTime dt) {
    final local = dt.toLocal();
    return '${local.hour.toString().padLeft(2, '0')}:'
        '${local.minute.toString().padLeft(2, '0')}';
  }

  String _timeAgo(DateTime dt) {
    final diff = DateTime.now().difference(dt);
    if (diff.inMinutes < 1) return '<1 min';
    if (diff.inMinutes < 60) return '${diff.inMinutes} min';
    return '${diff.inHours}h ${diff.inMinutes % 60}min';
  }

  // R8-C2 (KONTROLA-RUN8, 6. 11. 2026): barva glykémie z tématu (světlý i tmavý
  // režim, stejný semafor jako zbytek appky); prahy beze změny.
  Color _glucoseColor(double value) {
    return context.gb.forGlucose(value, low: _tirLow, high: _tirHigh);
  }
}

/// Řádek label → hodnota (kopie vzoru z sensor_libre_page.dart pro parity).
class _InfoRow extends StatelessWidget {
  const _InfoRow({
    required this.label,
    required this.value,
    this.icon,
    this.iconColor,
  });

  final String label;
  final String value;
  final IconData? icon;
  final Color? iconColor;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 16, color: iconColor),
            const SizedBox(width: 8),
          ],
          SizedBox(
            width: 110,
            child: Text(
              label,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
          ),
          Expanded(
            child: Text(value, style: theme.textTheme.bodyMedium),
          ),
        ],
      ),
    );
  }
}
