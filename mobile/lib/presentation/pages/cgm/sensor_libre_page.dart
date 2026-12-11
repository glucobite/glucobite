// FreeStyle Libre detail — podstránka Senzor hubu.
//
// Vznikla přejmenováním původní SensorPage (M92). Obsahuje:
//   1) stavové karty senzoru (identita, připojení, životnost, aktuální
//      hodnota, dnešní statistika) — čtou přímo z LibreLinkUpService,
//   2) sekci „CGM připojení" přesunutou z Nastavení (režim připojení +
//      LibreLinkUp přihlášení/odhlášení).
// POZOR: přihlašovací logika je beze změny — jen přesun. SettingsCubit se
// poskytuje přes BlocProvider stejně jako v settings_page.dart, takže
// lluLogin/lluLogout fungují identicky.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import 'package:mobile/core/constants/glucose_display_freshness.dart'; // strop stáří zobrazené hodnoty (10. 9. 2026)
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_session_card.dart';
import 'package:mobile/presentation/widgets/cgm_value_too_old.dart'; // třetí stav místo čísla
import 'package:mobile/presentation/pages/settings/settings_cubit.dart';
import 'package:mobile/presentation/pages/settings/settings_state.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // 1611
import 'package:mobile/core/theme/gb_colors.dart';

/// Libre detail page — status senzoru + přesunutá sekce CGM připojení.
///
/// SettingsCubit poskytujeme přes BlocProvider (identicky jako SettingsPage),
/// aby přesunuté přihlašovací dlaždice měly cubit + stav k dispozici.
class SensorLibrePage extends StatelessWidget {
  const SensorLibrePage({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => SettingsCubit(
        settingsService: getIt<UserSettingsService>(),
        authRepository: getIt<AuthRepository>(),
        appSettingsNotifier: getIt<AppSettingsNotifier>(),
        lluService: getIt<LibreLinkUpService>(),
        profileRepository: getIt<ProfileRepository>(),
      )..loadSettings(),
      child: const _SensorLibreView(),
    );
  }
}

/// M92: Sensor info page — shows active sensor details from LLU API.
class _SensorLibreView extends StatefulWidget {
  const _SensorLibreView();

  @override
  State<_SensorLibreView> createState() => _SensorLibreViewState();
}

class _SensorLibreViewState extends State<_SensorLibreView> {
  bool _loading = true;
  LluSensorInfo? _sensor;
  double? _lastGlucose;
  DateTime? _lastReadingTime;
  double? _avgToday;
  double? _minToday;
  double? _maxToday;
  double? _tirToday;
  // B: konfigurovatelný TIR rozsah (z UserSettingsService; fallback 3.9–10.0).
  double _tirLow = 3.9;
  double _tirHigh = 10.0;

  /// Běžící session z „Výměna senzoru" — zdroj pravdy pro odpočet, když
  /// existuje. null = uživatel výměnu nezaznamenal → padáme na LLU odhad.
  SensorSession? _tracked;

  /// Rodiny, ze kterých právě chodí data (viz [liveSensorFamilies]).
  /// Kvůli tomu, aby přeteklá session, kterou přebral JINÝ živý senzor, říkala
  /// i tady totéž co hub a dashboard — ne „zapomněl(a) jste zaznamenat výměnu".
  Set<String> _liveFamilies = const <String>{};

  /// INT01: stav výběru člověka NA SERVERU (`GET /libre/status`,
  /// `patient_status`). `null` = neověřeno / server nedostupný.
  String? _serverPatientStatus;

  @override
  void initState() {
    super.initState();
    _loadData();
    unawaited(_loadServerPatientStatus());
  }

  Future<void> _loadData() async {
    setState(() => _loading = true);

    final lluService = getIt<LibreLinkUpService>();
    final glucoseDao = getIt<GlucoseReadingDao>();
    final settings = getIt<UserSettingsService>();

    // B: cílový rozsah pro TIR z nastavení (fallback 3.9/10.0 zajišťují
    // defaulty getterů, když uživatel rozsah nenastavil).
    final tirLow = await settings.getGlucoseTargetLow();
    final tirHigh = await settings.getGlucoseTargetHigh();

    // Sensor info from LLU
    final sensor = lluService.sensorInfo;
    final lastReading = lluService.lastReading;

    // Zaznamenaná session (fail-open: chyba = prostě padneme na LLU odhad,
    // stránka se kvůli tomu nesmí rozbít).
    SensorSession? tracked;
    try {
      if (getIt.isRegistered<SensorSessionService>()) {
        // ⚠️ Tohle je detail LIBRE, takže i session musí být LIBRE. Dřív se
        // brala „poslední běžící" — jenže od chvíle, kdy smí běžet Libre
        // i Dexcom zároveň, by tahle stránka klidně ukázala odpočet DEXCOMU.
        // `activeForFamily` bere i session bez určeného typu (starší data),
        // takže s jediným senzorem se nic nemění.
        tracked = await getIt<SensorSessionService>().activeForFamily('libre');
      }
    } catch (_) {
      tracked = null;
    }

    // Které rodiny senzorů REÁLNĚ měří (pozitivní detekce). Fail-safe uvnitř:
    // jakákoli chyba → prázdná množina → texty zůstanou jako dřív.
    final liveFamilies = await liveSensorFamilies();

    // Today's statistics from DB
    final now = DateTime.now();
    final todayStart = DateTime(now.year, now.month, now.day);
    final todayReadings = await glucoseDao.getByTimeRange(
      from: todayStart,
      to: now,
    );

    double? avg, min, max, tir;
    if (todayReadings.isNotEmpty) {
      final values = todayReadings.map((r) => r.value).toList();
      final sum = values.fold<double>(0, (s, v) => s + v);
      avg = sum / values.length;
      min = values.reduce((a, b) => a < b ? a : b);
      max = values.reduce((a, b) => a > b ? a : b);
      final inRange =
          values.where((v) => v >= tirLow && v <= tirHigh).length;
      tir = (inRange / values.length) * 100;
    }

    if (mounted) {
      setState(() {
        _loading = false;
        _sensor = sensor;
        _tracked = tracked;
        _liveFamilies = liveFamilies;
        _lastGlucose = lastReading?.value;
        _lastReadingTime = lastReading?.timestamp;
        _avgToday = avg;
        _minToday = min;
        _maxToday = max;
        _tirToday = tir;
        _tirLow = tirLow;
        _tirHigh = tirHigh;
      });
    }
  }

  /// INT01 (Q16 B): „zmizí-li ⇒ … appka to řekne" — i za serverovou cestu.
  /// Mimo [_loadData], ať pomalý server nezdrží zbytek stránky.
  Future<void> _loadServerPatientStatus() async {
    final status =
        await getIt<LibreLinkUpService>().fetchServerPatientStatus();
    if (mounted) setState(() => _serverPatientStatus = status);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final lluService = getIt<LibreLinkUpService>();

    return Scaffold(
      appBar: AppBar(title: const Text('FreeStyle Libre')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _loadData,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  // Sensor identity card
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Row(
                        children: [
                          Icon(
                            Icons.sensors,
                            size: 40,
                            color: theme.colorScheme.primary,
                          ),
                          const SizedBox(width: 16),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  _sensor?.modelName ?? 'FreeStyle Libre',
                                  style: theme.textTheme.titleMedium,
                                ),
                                if (_sensor?.serialNumber.isNotEmpty == true)
                                  Text(
                                    '${l10n.sensorSerial}: ${_sensor!.serialNumber}',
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

                  // Connection status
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
                            value: lluService.isLoggedIn
                                ? 'Libre API'
                                : l10n.sensorNotConnected,
                            icon: lluService.isLoggedIn
                                ? Icons.check_circle
                                : Icons.cancel,
                            iconColor: lluService.isLoggedIn
                                ? context.gb.good
                                : context.gb.bad,
                          ),
                          _InfoRow(
                            label: l10n.sensorLibreStatus,
                            value: lluService.isPolling
                                ? l10n.sensorPollingActive
                                : l10n.sensorPollingStopped,
                            icon: lluService.isPolling
                                ? Icons.sync
                                : Icons.sync_disabled,
                            iconColor: lluService.isPolling
                                ? context.gb.good
                                : context.gb.text3,
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),

                  // ── INT01 (Q16 B): server hlásí, že člověk chybí ─────
                  if (_serverPatientStatus == 'patient_missing' ||
                      _serverPatientStatus ==
                          'patient_selection_required') ...[
                    LluPatientWarningCard(
                      text: _serverPatientStatus == 'patient_missing'
                          ? l10n.sensorLibreServerPatientMissing
                          : l10n.sensorLibreServerSelectionRequired,
                    ),
                    const SizedBox(height: 12),
                  ],

                  // ── Životnost senzoru ────────────────────────────────
                  // ⚠️ JEDEN ZDROJ ČÍSEL. Když má uživatel zaznamenanou
                  // session (Menu → Senzory → Výměna senzoru), počítá se
                  // odpočet z NÍ — stejnou funkcí, jakou kreslí karta na
                  // dashboardu. Dřív tahle karta počítala vlastní odpočet
                  // s natvrdo 14 dny, takže o témž senzoru tvrdila jiné číslo
                  // než dashboard (u Libre 2 Plus přesně o den míň).
                  // Údaje z LibreLinkUp (aktivace/expirace) zůstávají vidět
                  // jako to, co hlásí Abbott — ale odpočet už je jen jeden.
                  if (_tracked != null || _sensor?.activatedAt != null) ...[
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
                            if (_sensor?.activatedAt != null)
                              _InfoRow(
                                label: l10n.sensorActivated,
                                value: _formatDate(_sensor!.activatedAt!),
                              ),
                            if (_tracked != null) ...[
                              _InfoRow(
                                label: l10n.sensorExpires,
                                value: _formatDate(
                                  SensorSessionService.evaluate(_tracked!)
                                      .endsAt,
                                ),
                              ),
                              const SizedBox(height: 8),
                              // Společný widget pro VŠECHNY detaily senzorů —
                              // Libre i Dexcom říkají o životnosti totéž.
                              TrackedSensorLifetime(
                                session: _tracked!,
                                liveFamilies: _liveFamilies,
                              ),
                            ] else ...[
                              if (_sensor!.expiresAt != null)
                                _InfoRow(
                                  label: l10n.sensorExpires,
                                  value: _formatDate(_sensor!.expiresAt!),
                                ),
                              if (_sensor!.remaining != null) ...[
                                const SizedBox(height: 8),
                                _RemainingBar(
                                  remaining: _sensor!.remaining!,
                                  totalDays: _sensor!.modelLifetimeDays,
                                ),
                              ],
                            ],
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],

                  // Current value
                  // 🔴 10. 9. 2026: přesně tenhle senzor (Libre) po 14 dnech
                  // mlčení dodal číslo, které appka vykreslila jako aktuální.
                  // Nad hodinu se ⛔ nekreslí; místo něj prázdný stav s faktem.
                  // ⛔ Jen zobrazení — statistiky dne, historie ani alarmy se
                  // tím neřídí.
                  if (_lastGlucose != null)
                    if (!GlucoseDisplayGate.isDisplayable(_lastReadingTime))
                      CgmValueTooOldPanel(
                        lastTimestamp: _lastReadingTime,
                        sourceLabel: 'Libre',
                        // Detail čidla mluví o JEDNOM senzoru, ne o hlídání
                        // jako takovém → větu o alarmech neopakujeme.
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
                              Text(
                                '${mmolUi(context, _lastGlucose!)} mmol/L',
                                style: theme.textTheme.headlineMedium?.copyWith(
                                  fontWeight: FontWeight.bold,
                                  color: _glucoseColor(_lastGlucose!),
                                ),
                              ),
                              if (_lastReadingTime != null)
                                Text(
                                  '${l10n.sensorUpdated}: ${_timeAgo(_lastReadingTime!)}',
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

                  // Today's stats
                  if (_avgToday != null)
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              l10n.sensorStatsToday,
                              style: theme.textTheme.titleSmall,
                            ),
                            const SizedBox(height: 8),
                            _InfoRow(
                              label: l10n.sensorAvg,
                              value:
                                  '${mmolUi(context, _avgToday!)} mmol/L',
                            ),
                            _InfoRow(
                              label: 'Min / Max',
                              value:
                                  '${mmolUi(context, _minToday!)} / ${mmolUi(context, _maxToday!)} mmol/L',
                            ),
                            if (_tirToday != null)
                              _InfoRow(
                                label: 'TIR',
                                value:
                                    '${_tirToday!.toStringAsFixed(0)}% '
                                    '(${mmolUi(context, _tirLow)}–'
                                    '${mmolUi(context, _tirHigh)})',
                              ),
                          ],
                        ),
                      ),
                    ),
                  const SizedBox(height: 16),

                  // Refresh button
                  FilledButton.icon(
                    onPressed: _loadData,
                    icon: const Icon(Icons.refresh),
                    label: Text(l10n.sensorRefresh),
                  ),
                  const SizedBox(height: 24),

                  // ── CGM připojení (přesunuto z Nastavení) ──
                  // Režim připojení + LibreLinkUp přihlášení/odhlášení. Čte
                  // SettingsCubit poskytnutý přes BlocProvider výše.
                  Text(
                    l10n.settingsCgmSection,
                    style: theme.textTheme.titleSmall,
                  ),
                  const LibreConnectionSection(),
                ],
              ),
            ),
    );
  }

  String _formatDate(DateTime dt) {
    final local = dt.toLocal();
    return '${local.day}.${local.month}.${local.year} '
        '${local.hour.toString().padLeft(2, '0')}:'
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
    return context.gb.forGlucose(value, low: 3.9, high: 10.0);
  }
}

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
        children: [
          if (icon != null) ...[
            Icon(icon, size: 16, color: iconColor),
            const SizedBox(width: 8),
          ],
          SizedBox(
            width: 100,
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

/// Záložní odpočet z LibreLinkUp, když uživatel výměnu nezaznamenal.
///
/// ⚠️ [totalDays] je POVINNÝ a bere se z modelu senzoru
/// ([LluSensorInfo.modelLifetimeDays]) — dřív tu bylo natvrdo 14 pro všechno.
class _RemainingBar extends StatelessWidget {
  const _RemainingBar({required this.remaining, required this.totalDays});

  final Duration remaining;
  final int totalDays;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final remainingDays = remaining.inHours / 24.0;
    final fraction = (remainingDays / totalDays).clamp(0.0, 1.0);
    final days = remaining.inDays;
    final hours = remaining.inHours % 24;

    final color = fraction > 0.3
        ? context.gb.good
        : fraction > 0.1
            ? context.gb.warn
            : context.gb.bad;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(
            value: fraction,
            backgroundColor: theme.colorScheme.surfaceContainerHighest,
            valueColor: AlwaysStoppedAnimation<Color>(color),
            minHeight: 10,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          '${days}d ${hours}h',
          style: theme.textTheme.bodySmall?.copyWith(
            color: color,
            fontWeight: FontWeight.bold,
          ),
        ),
      ],
    );
  }
}

// ─── CGM připojení (přesunuto ze settings_page.dart) ─────────────
//
// Sekce vykreslí režim připojení + LibreLinkUp přihlášení. Stav bere přes
// BlocBuilder ze SettingsCubit, který poskytuje SensorLibrePage.
//
// 🔁 V1-B (25. 9. 2026):
//   * MCG04 (Q17 A): volba „Pouze BLE" / „Automaticky (BLE → API)" je
//     schovaná — appka čte Libre jen přes LibreLinkUp (potřebuje internet).
//   * NEW06 + INT01 (Q16 B): upozornění „jeden účet = jeden člověk" při
//     připojování a povinný výběr člověka, když účet sleduje víc lidí.
//     Majitel: *„je to celé postavené na tom, že jeden LibreLinkUp účet =
//     jeden člověk, ale pokud to umíme řešit → řešme to"*.
//   * MCG02: odpojení, které na serveru selže, to řekne („Zkusit znovu").

// PA-P3a: texty LLU upozornění (dřív konstanty `kLlu…`) jsou v ARB:
//   * NEW06 (Q16 🔁) upozornění při připojování LLU, znění z rozhodnutí
//     → `sensorLibreOnePersonWarning`,
//   * INT01 uložený člověk z účtu zmizel (telefon) → `sensorLibrePatientMissing`,
//   * INT01 totéž hlásí server (`patient_status`) →
//     `sensorLibreServerPatientMissing`,
//   * INT01 server má starý záznam bez člověka a účet s víc lidmi →
//     `sensorLibreServerSelectionRequired`,
//   * INT01 starý záznam („bral se první") u účtu s víc lidmi →
//     `sensorLibreConfirmPatient`,
//   * MCG02 → `sensorLibreServerDisconnectFailed` + `sensorLibreRetry`.

/// MCG03 (V4-C, mantinel „e-mail LLU nikdy celý v UI", doplněno V4-Z):
/// podtitulek přihlášeného účtu LibreLinkUp. E-mail jde VÝHRADNĚ přes
/// [maskLluEmail] (`jana.novak@gmail.com` ⇒ `ja***@g***.com`) — obrazovku
/// může vidět kdokoli přes rameno nebo na snímku obrazovky.
String lluPripojenoPodtitulek(String pripojeno, String email) =>
    '$pripojeno — ${maskLluEmail(email)}';

/// Sekce „CGM připojení" pro Libre (veřejná kvůli widget testům).
class LibreConnectionSection extends StatelessWidget {
  const LibreConnectionSection({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<SettingsCubit, SettingsState>(
      builder: (context, state) {
        // Dokud se cubit načítá, nic nezobrazuj (krátký okamžik).
        if (state.isLoading) return const SizedBox.shrink();
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const _ConnectionModeTile(),
            _LluCredentialsTile(state: state),
          ],
        );
      },
    );
  }
}

// ─── M88: CGM Connection tiles (přesunuto z settings_page.dart) ──────

/// MCG04 (Q17 A): jen informace, ⛔ žádná volba. Uložená hodnota
/// `connectionMode` se nemění (nikdo ji kromě UI/exportu nečte).
class _ConnectionModeTile extends StatelessWidget {
  const _ConnectionModeTile();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ListTile(
      leading: const Icon(Icons.cloud_sync),
      title: Text(l10n.settingsConnectionMode),
      // „Libre přes LibreLinkUp (potřebuje internet)" (V1-D, MCG04).
      subtitle: Text(l10n.wizardV2CgmLibreSub),
    );
  }
}

class _LluCredentialsTile extends StatelessWidget {
  const _LluCredentialsTile({required this.state});

  final SettingsState state;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final cubit = context.read<SettingsCubit>();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ListTile(
          leading: const Icon(Icons.cloud),
          title: Text(l10n.settingsLluCredentials),
          subtitle: Text(
            state.lluLoggedIn
                ? lluPripojenoPodtitulek(
                    l10n.settingsLluConnected,
                    state.lluEmail,
                  )
                : l10n.settingsLluDisconnected,
          ),
          trailing: state.lluLoggedIn
              ? Icon(Icons.check_circle, color: theme.colorScheme.primary)
              : null,
        ),
        if (state.lluLoggedIn &&
            cubit.lluPatientStatus == LluPatientStatus.missing)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: LluPatientWarningCard(text: l10n.sensorLibrePatientMissing),
          ),
        if (state.lluLoggedIn && cubit.lluPatientConfirmationNeeded)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: LluPatientWarningCard(
              text: l10n.sensorLibreConfirmPatient,
              actionLabel: l10n.sensorLibreChoosePerson,
              onAction: () => _chooseAndConnect(
                context,
                cubit,
                LluConnectResult(
                  outcome: LluConnectOutcome.selectionRequired,
                  patients: cubit.lluPatientOptions,
                ),
              ),
            ),
          ),
        if (!state.lluLoggedIn)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Column(
              children: [
                // NEW06: upozornění VŽDY při připojování.
                LluPatientWarningCard(
                  text: l10n.sensorLibreOnePersonWarning,
                  icon: Icons.info_outline,
                ),
                const SizedBox(height: 8),
                _LluLoginForm(cubit: cubit),
              ],
            ),
          )
        else
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: OutlinedButton(
              onPressed: () => _logoutLlu(context, cubit),
              child: Text(l10n.settingsLluLogout),
            ),
          ),
      ],
    );
  }
}

/// Upozornění k LLU (NEW06 / INT01) — jednotný vzhled.
class LluPatientWarningCard extends StatelessWidget {
  const LluPatientWarningCard({
    super.key,
    required this.text,
    this.icon = Icons.warning_amber_rounded,
    this.actionLabel,
    this.onAction,
  });

  final String text;
  final IconData icon;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, color: theme.colorScheme.error),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(text, style: theme.textTheme.bodyMedium),
                  if (actionLabel != null && onAction != null)
                    Align(
                      alignment: Alignment.centerRight,
                      child: TextButton(
                        onPressed: onAction,
                        child: Text(actionLabel!),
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

/// INT01: dokud služba chce výběr člověka, ukazuj výběr; zrušení ⇒ nic se
/// neuloží. Jiný výsledek (připojeno / chyba) se jen vrátí.
Future<void> _chooseAndConnect(
  BuildContext context,
  SettingsCubit cubit,
  LluConnectResult result,
) async {
  // l10n načíst PŘED prvním await (dál se context jen kontroluje).
  final l10n = AppLocalizations.of(context)!;
  var current = result;
  while (current.needsPatientChoice) {
    if (!context.mounted) return;
    final chosen = await showLluPatientChoiceDialog(
      context,
      current.patients,
      notFound: current.outcome == LluConnectOutcome.patientNotFound,
    );
    if (chosen == null) {
      cubit.lluCancelPatientChoice();
      if (context.mounted) {
        ScaffoldMessenger.maybeOf(context)?.showSnackBar(
          SnackBar(
            content: Text(l10n.sensorLibreNothingSaved),
          ),
        );
      }
      return;
    }
    current = await cubit.lluChoosePatient(chosen);
  }
  // Web 15. kolo 1.2 (25. 11. 2026): LibreLinkUp omezil přihlašování ⇒ řekni
  // to (dřív se při neúspěchu neukázalo nic).
  if (current.outcome == LluConnectOutcome.loginFailed &&
      jeOmezeniLlu(current.message) &&
      context.mounted) {
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
      SnackBar(content: Text(l10n.lluOmezeniPrihlaseni)),
    );
  }
  // ⭐ VINT-01 (Q-C1 A): během připojování se změnil účet ⇒ nic se
  // neuložilo — řekni to (⛔ ne potichu).
  if (current.outcome == LluConnectOutcome.accountChanged &&
      context.mounted) {
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
      SnackBar(content: Text(l10n.cgmConnectAccountChanged)),
    );
  }
}

/// MCG02: odpojení; když selže server, řekni to a nabídni „Zkusit znovu".
Future<void> _logoutLlu(BuildContext context, SettingsCubit cubit) async {
  final l10n = AppLocalizations.of(context)!;
  final messenger = ScaffoldMessenger.maybeOf(context);
  final serverOk = await cubit.lluLogout();
  if (serverOk || messenger == null) return;
  _showServerDisconnectFailed(messenger, cubit, l10n);
}

void _showServerDisconnectFailed(
  ScaffoldMessengerState messenger,
  SettingsCubit cubit,
  AppLocalizations l10n,
) {
  messenger.showSnackBar(
    SnackBar(
      content: Text(l10n.sensorLibreServerDisconnectFailed),
      duration: const Duration(seconds: 10),
      action: SnackBarAction(
        label: l10n.sensorLibreRetry,
        onPressed: () async {
          final ok = await cubit.lluRetryServerDisconnect();
          if (ok) {
            messenger.showSnackBar(
              SnackBar(content: Text(l10n.sensorLibreServerBackupDisconnected)),
            );
          } else {
            _showServerDisconnectFailed(messenger, cubit, l10n);
          }
        },
      ),
    ),
  );
}

/// ⭐ INT01 (Q16 B): výběr „koho sledovat". Vrací `patientId`, nebo `null`
/// (zrušeno ⇒ nic se neukládá).
Future<String?> showLluPatientChoiceDialog(
  BuildContext context,
  List<LluPatientOption> patients, {
  bool notFound = false,
}) {
  return showDialog<String>(
    context: context,
    barrierDismissible: false,
    builder: (_) => LluPatientChoiceDialog(
      patients: patients,
      notFound: notFound,
    ),
  );
}

class LluPatientChoiceDialog extends StatefulWidget {
  const LluPatientChoiceDialog({
    super.key,
    required this.patients,
    this.notFound = false,
  });

  final List<LluPatientOption> patients;
  final bool notFound;

  @override
  State<LluPatientChoiceDialog> createState() => _LluPatientChoiceDialogState();
}

class _LluPatientChoiceDialogState extends State<LluPatientChoiceDialog> {
  String? _selected;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      title: Text(l10n.sensorLibreWhoToFollow),
      content: SizedBox(
        width: double.maxFinite,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(l10n.sensorLibreOnePersonWarning),
              if (widget.notFound) ...[
                const SizedBox(height: 8),
                Text(l10n.sensorLibrePatientNotFound),
              ],
              const SizedBox(height: 8),
              for (final p in widget.patients)
                ListTile(
                  key: ValueKey<String>('llu_patient_${p.patientId}'),
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    _selected == p.patientId
                        ? Icons.radio_button_checked
                        : Icons.radio_button_unchecked,
                  ),
                  title: Text(p.label),
                  subtitle: p.displayName.isNotEmpty ? Text(p.initials) : null,
                  onTap: () => setState(() => _selected = p.patientId),
                ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.cancel),
        ),
        FilledButton(
          onPressed: _selected == null
              ? null
              : () => Navigator.of(context).pop(_selected),
          child: Text(l10n.sensorLibreFollow),
        ),
      ],
    );
  }
}

/// ⭐ PA-P5 / V4-15 (V4-C MCG03, pojistka): je [email] na pohled e-mail?
/// Stejné pravidlo jako registrace (`register_page.dart`) + bez mezer a
/// s něčím před i za „@". Hlídá jen překlepy (prázdné pole, chybějící
/// „@"), ⛔ ne existenci účtu — tu ověří LibreLinkUp.
bool jePlatnyLluEmail(String email) {
  final e = email.trim();
  if (e.isEmpty || e.contains(RegExp(r'\s'))) return false;
  final zavinac = e.indexOf('@');
  if (zavinac <= 0 || zavinac != e.lastIndexOf('@')) return false;
  final domena = e.substring(zavinac + 1);
  return domena.contains('.') &&
      !domena.startsWith('.') &&
      !domena.endsWith('.');
}

class _LluLoginForm extends StatefulWidget {
  const _LluLoginForm({required this.cubit});

  final SettingsCubit cubit;

  @override
  State<_LluLoginForm> createState() => _LluLoginFormState();
}

class _LluLoginFormState extends State<_LluLoginForm> {
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  bool _isLoading = false;
  String? _emailChyba;

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  /// ⭐ PA-P5 / V4-15: e-mail se před odesláním zkontroluje a `_isLoading`
  /// se vrací ve `finally` — výjimka z přihlášení už nenechá tlačítko
  /// navždy zašedlé s kolečkem.
  Future<void> _prihlasit() async {
    final l10n = AppLocalizations.of(context)!;
    final email = _emailController.text.trim();
    if (!jePlatnyLluEmail(email)) {
      setState(() => _emailChyba = l10n.registerInvalidEmail);
      return;
    }
    setState(() {
      _emailChyba = null;
      _isLoading = true;
    });
    LluConnectResult? result;
    try {
      result = await widget.cubit.lluLogin(
        email,
        _passwordController.text,
      );
    } catch (e) {
      debugPrint('[LLU] přihlášení selhalo: ${e.runtimeType}');
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
    if (!mounted) return;
    // PA-P5 / V4-15: přihlášení k LLU spadlo výjimkou (pojistka — hlavní
    // příčinu odstranil V4-C) → text `sensorLibreLoginFailed` (ARB).
    if (result == null) {
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(
        SnackBar(content: Text(l10n.sensorLibreLoginFailed)),
      );
      return;
    }
    // INT01: víc lidí v účtu ⇒ výběr (bez něj nic neuloženo).
    await _chooseAndConnect(context, widget.cubit, result);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return Column(
      children: [
        TextField(
          controller: _emailController,
          decoration: InputDecoration(
            labelText: l10n.settingsLluEmail,
            border: const OutlineInputBorder(),
            isDense: true,
            errorText: _emailChyba,
          ),
          keyboardType: TextInputType.emailAddress,
          onChanged: (_) {
            if (_emailChyba != null) setState(() => _emailChyba = null);
          },
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _passwordController,
          decoration: InputDecoration(
            labelText: l10n.settingsLluPassword,
            border: const OutlineInputBorder(),
            isDense: true,
          ),
          obscureText: true,
        ),
        const SizedBox(height: 8),
        SizedBox(
          width: double.infinity,
          child: FilledButton(
            onPressed: _isLoading ? null : _prihlasit,
            child: _isLoading
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : Text(l10n.settingsLluLogin),
          ),
        ),
        const SizedBox(height: 8),
      ],
    );
  }
}
