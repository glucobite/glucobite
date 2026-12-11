import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart'; // N-READ: odkaz na historii
import 'package:shared_preferences/shared_preferences.dart';

import 'package:permission_handler/permission_handler.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/bp_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart'; // M49
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart'; // PenConfig (N7)
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/settings_cubit.dart';
import 'package:mobile/presentation/widgets/data_sources_link_tile.dart'; // M-09
import 'package:mobile/presentation/widgets/settings_restore_status_banner.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // 1611
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// M94: Complete notifications page — all alarm types + thresholds.
class NotificationsPage extends StatelessWidget {
  const NotificationsPage({super.key});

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
      child: const _NotificationsView(),
    );
  }
}

class _NotificationsView extends StatefulWidget {
  const _NotificationsView();

  @override
  State<_NotificationsView> createState() => _NotificationsViewState();
}

class _NotificationsViewState extends State<_NotificationsView> {
  // Thresholds from SharedPreferences
  bool _lowEnabled = true;
  double _lowThreshold = 3.9;
  bool _highEnabled = true;
  double _highThreshold = 10.0;
  // M102: Default ON for trend alerts
  // AUDIT-FIX 2026-06 #4: defaulty sjednoceny s PrefKeys (6.5/4.5).
  bool _risingEnabled = true;
  double _risingThreshold = PrefKeys.defaultRisingThreshold;
  bool _fallingEnabled = true;
  double _fallingThreshold = PrefKeys.defaultFallingThreshold;
  bool _rapidRiseEnabled = true;
  double _rapidRiseThreshold = 0.2;
  bool _rapidFallEnabled = true;
  double _rapidFallThreshold = 0.2;
  bool _signalLossEnabled = true;
  int _signalLossMinutes = 15;
  bool _hypoRiskEnabled = true; // M153b
  bool _nightHypoPatternEnabled = true; // M249
  bool _pizzaEffectEnabled = true; // M264
  bool _hypoPredictionEnabled = true; // M278
  bool _bpReminderEnabled = false; // M310i
  int _bpReminderInterval = 14; // M310i
  int _bpReminderHour = 8; // BUG-008
  int _bpReminderMinute = 0; // BUG-008
  bool _postMealCheckEnabled = true; // Sprint 11
  // ⭐ B9: „Upozornění při korekci" (jen text v appce, výchozí zapnuto).
  bool _upozorneniKorekce = true;
  double _postMealThreshold = 10.0; // Sprint 14 FIX-2 — mmol/L, default 10
  // N7: denní připomínka dávky inzulínu.
  bool _doseReminderEnabled = false;
  int _doseReminderHour = 8;
  int _doseReminderMinute = 0;
  double _doseReminderUnits = 10;
  String _doseReminderType = 'long';
  String? _doseReminderPen;
  String _doseReminderAfter = 'auto'; // auto|nfc
  List<PenConfig> _doseReminderPens = const [];

  @override
  void initState() {
    super.initState();
    _loadAll();
  }

  Future<void> _loadAll() async {
    final prefs = await SharedPreferences.getInstance();
    if (mounted) {
      setState(() {
        // AUDIT-FIX 2026-06 #4: sjednocené defaulty z PrefKeys — stejné
        // hodnoty, jaké použije produkční evaluátor checkGlucoseAlarm().
        _lowEnabled = prefs.getBool(PrefKeys.notifLowEnabled) ?? true;
        _lowThreshold = prefs.getDouble(PrefKeys.notifLowThreshold) ??
            PrefKeys.defaultLowThreshold;
        _highEnabled = prefs.getBool(PrefKeys.notifHighEnabled) ?? true;
        _highThreshold = prefs.getDouble(PrefKeys.notifHighThreshold) ??
            PrefKeys.defaultHighThreshold;
        // M102: Default ON for trend alerts
        _risingEnabled = prefs.getBool(PrefKeys.notifRisingEnabled) ?? true;
        _risingThreshold = prefs.getDouble(PrefKeys.notifRisingThreshold) ??
            PrefKeys.defaultRisingThreshold;
        _fallingEnabled = prefs.getBool(PrefKeys.notifFallingEnabled) ?? true;
        _fallingThreshold = prefs.getDouble(PrefKeys.notifFallingThreshold) ??
            PrefKeys.defaultFallingThreshold;
        _rapidRiseEnabled = prefs.getBool(PrefKeys.notifRapidRiseEnabled) ?? true;
        _rapidRiseThreshold =
            prefs.getDouble(PrefKeys.notifRapidRiseThreshold) ??
                PrefKeys.defaultRapidRiseThreshold;
        _rapidFallEnabled = prefs.getBool(PrefKeys.notifRapidFallEnabled) ?? true;
        _rapidFallThreshold =
            prefs.getDouble(PrefKeys.notifRapidFallThreshold) ??
                PrefKeys.defaultRapidFallThreshold;
        _signalLossEnabled = prefs.getBool(PrefKeys.notifSignalLossEnabled) ?? true;
        _signalLossMinutes = prefs.getInt(PrefKeys.notifSignalLossMinutes) ?? 15;
        _hypoRiskEnabled = prefs.getBool('hypo_risk_notifications') ?? true;
        _nightHypoPatternEnabled = prefs.getBool('night_hypo_pattern_notifications') ?? true;
        _pizzaEffectEnabled = prefs.getBool('pizza_effect_notifications') ?? true;
        _hypoPredictionEnabled = prefs.getBool('hypo_prediction_notifications') ?? true;
        _bpReminderEnabled = prefs.getBool('bp_reminder_enabled') ?? false;
        _bpReminderInterval = prefs.getInt('bp_reminder_interval') ?? 14;
        _bpReminderHour = prefs.getInt('bp_reminder_hour') ?? 8;
        _bpReminderMinute = prefs.getInt('bp_reminder_minute') ?? 0;
        // N7: denní připomínka dávky.
        _doseReminderEnabled =
            prefs.getBool(InsulinDoseReminderService.kEnabled) ?? false;
        _doseReminderHour =
            prefs.getInt(InsulinDoseReminderService.kHour) ?? 8;
        _doseReminderMinute =
            prefs.getInt(InsulinDoseReminderService.kMinute) ?? 0;
        _doseReminderUnits =
            prefs.getDouble(InsulinDoseReminderService.kUnits) ?? 10;
        _doseReminderType =
            prefs.getString(InsulinDoseReminderService.kType) ?? 'long';
        _doseReminderPen =
            prefs.getString(InsulinDoseReminderService.kPen);
        _doseReminderAfter =
            prefs.getString(InsulinDoseReminderService.kAfter) ?? 'auto';
      });
    }
    // N7: načti pera pro dropdown výběru.
    try {
      final pens = await getIt<UserSettingsService>().getPenConfigs();
      if (mounted) setState(() => _doseReminderPens = pens);
    } catch (e) {
      debugPrint('[NotifPage] N7 load pens error: $e');
    }

    // Sprint 11: post-meal check lives in UserSettingsService (secure_storage)
    // so the async read happens separately from SharedPreferences.
    final postMealEnabled =
        await getIt<UserSettingsService>().isPostMealCheckEnabled();
    if (mounted) {
      setState(() => _postMealCheckEnabled = postMealEnabled);
    }

    // ⭐ B9: vypínač upozornění při korekci (UserSettingsService).
    final upozorneniKorekce =
        await getIt<UserSettingsService>().isUpozorneniKorekceEnabled();
    if (mounted) {
      setState(() => _upozorneniKorekce = upozorneniKorekce);
    }

    // Sprint 14 FIX-2: load the post-meal "high" threshold. Prefer the
    // server copy (user_profiles.post_meal_threshold) so an override
    // made on another device syncs down; fall back to the cached
    // SharedPreferences value if the network is unreachable.
    //
    // ⭐ V1-E / M47: neodeslaná lokální hodnota (PUT dřív selhal) je NOVĚJŠÍ
    // než serverová — nejdřív ji zkusíme dorovnat, a když to nevyjde,
    // loader ji serverovou hodnotou NEpřepíše.
    final prefsPm = await SharedPreferences.getInstance();
    await UserSettingsService.flushPendingPostMealThreshold(
      prefsPm,
      (fields) => getIt<ProfileRepository>().updateProfile(fields),
    );
    double? serverVal;
    try {
      final prof = await getIt<ProfileRepository>().getProfile();
      serverVal = (prof?['post_meal_threshold'] as num?)?.toDouble();
    } catch (e) {
      debugPrint('[NotifPage] post_meal_threshold GET failed: $e');
    }
    final thresholdToUse = UserSettingsService.resolvePostMealThreshold(
      prefsPm,
      serverValue: serverVal,
    );
    if (mounted) {
      setState(() => _postMealThreshold = thresholdToUse);
    }
  }

  /// ⭐ 2026-09-02: každý zápis z TÉHLE obrazovky je VĚDOMÉ rozhodnutí
  /// uživatele. Zaznamenáme to ([AppSettingsSyncService.markUserSet]), aby
  /// pozdější stažení ze serveru hodnotu nepřepsalo — a aby se odlišila od
  /// výchozí zástupky, kterou zapsal průvodce.
  Future<void> _saveBool(String key, bool value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(key, value);
    await AppSettingsSyncService.markUserSet(prefs, key);
  }

  Future<void> _saveDouble(String key, double value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(key, value);
    await AppSettingsSyncService.markUserSet(prefs, key);
  }

  Future<void> _saveInt(String key, int value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setInt(key, value);
    await AppSettingsSyncService.markUserSet(prefs, key);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return Scaffold(
      appBar: AppBar(title: Text(l10n.notificationsTitle)),
      body: ListView(
        children: [
          // ⭐ 2026-09-02: „jsou prahy níže opravdu tvoje?" Když se profil ze
          // serveru nikdy nestáhl, nesmí obrazovka vypadat jako by čísla pod
          // ní byla uživatelova volba. Když je vše ověřené, tenhle řádek tu
          // NENÍ (žádný šum).
          const SettingsRestoreStatusBanner(),
          // N-READ (2026-08): odsud se uživatel dostane k ARCHIVU notifikací
          // (plný text i po smazání z notifikační lišty). Nastavení prahů
          // níže zůstává beze změny.
          ListTile(
            leading: const Icon(Icons.history),
            title: Text(l10n.notifHistoryTitle),
            subtitle: Text(l10n.notificationsHistorySub),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => context.push('/notification-history'),
          ),
          const Divider(height: 1),
          // M-09 (2026-09-10): „Zdroje dat" — ⭐ JEN ODKAZ do Health hubu,
          // ⛔ ne přepínač (pravda o hlídaných zdrojích je `intent` na
          // serveru; druhý přepínač = dvě pravdy, viz M3-003). Zdůvodnění
          // v `data_sources_link_tile.dart`.
          const DataSourcesLinkTile(),
          const Divider(height: 1),
          // ⭐ V1-E / M48 — rozhodnutí D006 (2026-09-25): dřívější přepínač
          // „Povolit notifikace" jen zapisoval bit do trezoru, který NIC
          // neovládal (alarmy ho nečtou) — a mohl tvrdit „zapnuto", i když
          // systém notifikace zakázal. Teď se ukazuje SKUTEČNÝ stav
          // systémového povolení (`Permission.notification`), obnovuje se
          // při návratu do popředí a „nezjištěno" ≠ „povoleno".
          // ⛔ Nenapojeno na vypnutí alarmů — alarmy mají vlastní přepínače.
          // Dlaždice si stav obnovuje sama (WidgetsBindingObserver).
          const NotificationPermissionTile(),
          const Divider(height: 1),

          // ── CGM ALARMY ─────────────────────────────────
          _SectionHeader(title: l10n.notifCgmAlarmsSection),

          // Low glucose
          _AlarmTile(
            icon: Icons.arrow_downward,
            iconColor: SemanticColors.alarmNizkaGlykemie,
            title: l10n.notifLowGlucose,
            subtitle: l10n.notifLowGlucoseDesc,
            enabled: _lowEnabled,
            onToggle: (v) {
              setState(() => _lowEnabled = v);
              // AUDIT-FIX 2026-06 #4: zápis přes jednotný setter
              // (kanonický klíč + legacy secure kopie pro Nastavení).
              getIt<UserSettingsService>().setAlarmHypoEnabled(v);
            },
          ),
          if (_lowEnabled)
            _ThresholdSlider(
              value: _lowThreshold,
              min: 2.0,
              max: 5.0,
              divisions: 30,
              suffix: 'mmol/L',
              label: l10n.notifThreshold,
              onChanged: (v) {
                setState(() => _lowThreshold = v);
                // AUDIT-FIX 2026-06 #4: jediný zápisový bod místo dvou
                // paralelních klíčů (notif_low + bgcgm_low).
                getIt<UserSettingsService>().setAlarmHypoThreshold(v);
              },
            ),

          // High glucose
          _AlarmTile(
            icon: Icons.arrow_upward,
            iconColor: SemanticColors.alarmVysokaGlykemie,
            title: l10n.notifHighGlucose,
            subtitle: l10n.notifHighGlucoseDesc,
            enabled: _highEnabled,
            onToggle: (v) {
              setState(() => _highEnabled = v);
              // AUDIT-FIX 2026-06 #4: zápis přes jednotný setter.
              getIt<UserSettingsService>().setAlarmHyperEnabled(v);
            },
          ),
          if (_highEnabled)
            _ThresholdSlider(
              value: _highThreshold,
              min: 7.0,
              max: 15.0,
              divisions: 80,
              suffix: 'mmol/L',
              label: l10n.notifThreshold,
              onChanged: (v) {
                setState(() => _highThreshold = v);
                // AUDIT-FIX 2026-06 #4: jediný zápisový bod místo dvou
                // paralelních klíčů (notif_high + bgcgm_high).
                getIt<UserSettingsService>().setAlarmHyperThreshold(v);
              },
            ),

          const Divider(height: 1),

          // Rising
          _AlarmTile(
            icon: Icons.trending_up,
            iconColor: SemanticColors.alarmStoupani,
            title: l10n.notifRising,
            subtitle: l10n.notifRisingDesc,
            enabled: _risingEnabled,
            onToggle: (v) {
              setState(() => _risingEnabled = v);
              _saveBool(PrefKeys.notifRisingEnabled, v);
            },
          ),
          if (_risingEnabled)
            _ThresholdSlider(
              value: _risingThreshold,
              min: 4.0,
              max: 12.0,
              divisions: 16,
              suffix: 'mmol/L',
              label: l10n.notifRisingThreshold,
              onChanged: (v) {
                final r = double.parse(v.toStringAsFixed(1));
                setState(() => _risingThreshold = r);
                // AUDIT-FIX 2026-06 #4: jednotný setter (kanonický klíč
                // + legacy secure kopie alert_rising_threshold).
                getIt<UserSettingsService>().setAlertRisingThreshold(r);
              },
            ),

          // Falling
          _AlarmTile(
            icon: Icons.trending_down,
            iconColor: SemanticColors.alarmKlesani,
            title: l10n.notifFalling,
            subtitle: l10n.notifFallingDesc,
            enabled: _fallingEnabled,
            onToggle: (v) {
              setState(() => _fallingEnabled = v);
              _saveBool(PrefKeys.notifFallingEnabled, v);
            },
          ),
          if (_fallingEnabled)
            _ThresholdSlider(
              value: _fallingThreshold,
              min: 2.5,
              max: 6.0,
              divisions: 35,
              suffix: 'mmol/L',
              label: l10n.notifFallingThreshold,
              onChanged: (v) {
                final r = double.parse(v.toStringAsFixed(1));
                setState(() => _fallingThreshold = r);
                // AUDIT-FIX 2026-06 #4: jednotný setter (kanonický klíč
                // + legacy secure kopie alert_falling_threshold).
                getIt<UserSettingsService>().setAlertFallingThreshold(r);
              },
            ),

          // Rapid rise
          _AlarmTile(
            icon: Icons.flash_on,
            iconColor: SemanticColors.alarmRychleStoupani,
            title: l10n.notifRapidRise,
            subtitle: l10n.notifRapidRiseDesc,
            enabled: _rapidRiseEnabled,
            onToggle: (v) {
              setState(() => _rapidRiseEnabled = v);
              _saveBool(PrefKeys.notifRapidRiseEnabled, v);
            },
          ),
          if (_rapidRiseEnabled)
            _ThresholdSlider(
              value: _rapidRiseThreshold,
              min: 0.1,
              max: 0.5,
              divisions: 8,
              suffix: 'mmol/L/min',
              label: l10n.notifRapidRiseThreshold,
              onChanged: (v) {
                final r = double.parse(v.toStringAsFixed(2));
                setState(() => _rapidRiseThreshold = r);
                _saveDouble(PrefKeys.notifRapidRiseThreshold, r);
              },
            ),

          // M95: Slow fall (renamed from slow rise)
          _AlarmTile(
            icon: Icons.slow_motion_video,
            iconColor: SemanticColors.alarmPomalyPokles,
            title: l10n.notifRapidFall,
            subtitle: l10n.notifRapidFallDesc,
            enabled: _rapidFallEnabled,
            onToggle: (v) {
              setState(() => _rapidFallEnabled = v);
              _saveBool(PrefKeys.notifRapidFallEnabled, v);
            },
          ),
          if (_rapidFallEnabled)
            _ThresholdSlider(
              value: _rapidFallThreshold,
              min: 0.02,
              max: 0.2,
              divisions: 9,
              suffix: 'mmol/L/min',
              label: l10n.notifRapidFallThreshold,
              onChanged: (v) {
                final r = double.parse(v.toStringAsFixed(2));
                setState(() => _rapidFallThreshold = r);
                _saveDouble(PrefKeys.notifRapidFallThreshold, r);
              },
            ),

          const Divider(height: 1),

          // Signal loss
          _AlarmTile(
            icon: Icons.signal_wifi_off,
            iconColor: SemanticColors.alarmZtrataSignalu,
            title: l10n.notifSignalLoss,
            subtitle: l10n.notifSignalLossDesc,
            enabled: _signalLossEnabled,
            onToggle: (v) {
              setState(() => _signalLossEnabled = v);
              // AUDIT-FIX 2026-06 #4: stačí kanonický klíč — duplicitní zápis
              // do bgcgm_signal_loss_enabled odstraněn (zůstává jen fallback
              // při čtení v BackgroundCgmService).
              _saveBool(PrefKeys.notifSignalLossEnabled, v);
            },
          ),
          if (_signalLossEnabled)
            _ThresholdSlider(
              value: _signalLossMinutes.toDouble(),
              min: 5,
              max: 60,
              divisions: 11,
              suffix: 'min',
              label: l10n.notifDelay,
              onChanged: (v) {
                final mins = v.round();
                setState(() => _signalLossMinutes = mins);
                _saveInt(PrefKeys.notifSignalLossMinutes, mins);
              },
            ),

          // M153b: Hypo Risk Alert
          const Divider(height: 24),
          _AlarmTile(
            icon: Icons.warning_amber,
            iconColor: SemanticColors.alarmRizikoHypa,
            title: l10n.notifHypoRiskTitle,
            subtitle: l10n.notifHypoRiskSubtitle,
            enabled: _hypoRiskEnabled,
            onToggle: (v) async {
              setState(() => _hypoRiskEnabled = v);
              final prefs = await SharedPreferences.getInstance();
              await prefs.setBool('hypo_risk_notifications', v);
            },
          ),
          if (_hypoRiskEnabled)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Text(
                l10n.notifHypoRiskDesc,
                style: TextStyle(
                    fontSize: 11,
                    color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.5),),
              ),
            ),

          // M249: Night hypo pattern alert
          const Divider(height: 24),
          _AlarmTile(
            icon: Icons.nightlight_round,
            iconColor: SemanticColors.alarmNocniHypo,
            title: l10n.notifNightHypoPatternTitle,
            subtitle: l10n.notifNightHypoPatternSubtitle,
            enabled: _nightHypoPatternEnabled,
            onToggle: (v) async {
              setState(() => _nightHypoPatternEnabled = v);
              final prefs = await SharedPreferences.getInstance();
              await prefs.setBool('night_hypo_pattern_notifications', v);
            },
          ),
          if (_nightHypoPatternEnabled)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Text(
                l10n.notifNightHypoPatternDesc,
                style: TextStyle(
                    fontSize: 11,
                    color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.5),),
              ),
            ),

          // M264c: Pizza effect reminder toggle
          const Divider(height: 24),
          _AlarmTile(
            icon: Icons.local_pizza,
            iconColor: SemanticColors.pripominkaPizza,
            title: l10n.notifPizzaTitle,
            subtitle: l10n.notifPizzaSubtitle,
            enabled: _pizzaEffectEnabled,
            onToggle: (v) async {
              setState(() => _pizzaEffectEnabled = v);
              final prefs = await SharedPreferences.getInstance();
              await prefs.setBool('pizza_effect_notifications', v);
              if (v) return;
              // ⭐ V4-A / M49 — Q15 A: vypnutí zruší i UŽ naplánovanou
              // připomínku a appka to řekne. Dřív se jen uložila preference
              // a potvrzená připomínka (např. ve 21:30) přišla stejně.
              final zrusena =
                  await PizzaEffectReminderService.onNotificationsDisabled();
              if (zrusena == null || !context.mounted) return;
              ScaffoldMessenger.maybeOf(context)?.showSnackBar(
                SnackBar(
                  key: const ValueKey('pizza-zrusena-pripominka'),
                  content: Text(
                    PizzaEffectReminderService.textZrusenePripominky(
                      zrusena,
                      DateTime.now(),
                    ),
                  ),
                ),
              );
            },
          ),
          if (_pizzaEffectEnabled)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Text(
                l10n.notifPizzaDesc,
                style: TextStyle(
                  fontSize: 11,
                  color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.5),
                ),
              ),
            ),

          // M278c: Predictive hypo alert toggle
          const Divider(height: 24),
          _AlarmTile(
            icon: Icons.trending_down,
            iconColor: SemanticColors.alarmPredikceHypa,
            title: l10n.notifHypoPredictionTitle,
            subtitle: l10n.notifHypoPredictionSubtitle,
            enabled: _hypoPredictionEnabled,
            onToggle: (v) async {
              setState(() => _hypoPredictionEnabled = v);
              final prefs = await SharedPreferences.getInstance();
              await prefs.setBool('hypo_prediction_notifications', v);
            },
          ),
          if (_hypoPredictionEnabled)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Text(
                l10n.notifHypoPredictionDesc,
                style: TextStyle(
                  fontSize: 11,
                  color: Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.5),
                ),
              ),
            ),

          // ⭐ B9 (medicínský audit 2026-10): upozornění při korekci.
          // Jen text na hlavní obrazovce a u návrhu dávky — ⛔ žádná
          // notifikace, ⛔ nic z alarmové cesty. Výchozí zapnuto.
          _SectionHeader(title: l10n.upozorneniKorekceSekce),
          _AlarmTile(
            icon: Icons.medical_information_outlined,
            iconColor: SemanticColors.upozorneniKorekce,
            title: l10n.upozorneniKorekceNastaveni,
            subtitle: l10n.upozorneniKorekceNastaveniPopis,
            enabled: _upozorneniKorekce,
            onToggle: (v) async {
              setState(() => _upozorneniKorekce = v);
              await getIt<UserSettingsService>()
                  .setUpozorneniKorekceEnabled(v);
            },
          ),

          // Sprint 11: Post-meal smart check ───────────────────
          _SectionHeader(title: l10n.notifPostMealSection),
          _AlarmTile(
            icon: Icons.restaurant,
            iconColor: SemanticColors.kontrolaPoJidle,
            title: l10n.notifPostMealTitle,
            subtitle: l10n.notifPostMealSubtitle,
            enabled: _postMealCheckEnabled,
            onToggle: (v) async {
              setState(() => _postMealCheckEnabled = v);
              await getIt<UserSettingsService>()
                  .setPostMealCheckEnabled(v);
            },
          ),
          // Sprint 14 FIX-2: configurable "high" threshold. Only shown when
          // the feature is on so it doesn't distract from the toggle.
          if (_postMealCheckEnabled)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Text(
                        l10n.notifPostMealThresholdLabel,
                        style: const TextStyle(
                            fontSize: 13, fontWeight: FontWeight.w600,),
                      ),
                      const Spacer(),
                      Text(
                        '${mmolUi(context, _postMealThreshold)} mmol/L',
                        style: const TextStyle(
                            fontSize: 13, fontWeight: FontWeight.w700,),
                      ),
                    ],
                  ),
                  Slider(
                    value: _postMealThreshold,
                    min: 5.0,
                    max: 15.0,
                    divisions: 20, // 0.5 mmol/L step
                    label:
                        '${mmolUi(context, _postMealThreshold)} mmol/L',
                    onChanged: (val) =>
                        setState(() => _postMealThreshold = val),
                    onChangeEnd: (val) async {
                      // ⭐ V1-E / M47: lokálně + příznak „čeká na odeslání"
                      // PŘED síťí; post_meal_monitor na serveru čte
                      // user_profiles.post_meal_threshold. Když PUT selže,
                      // hodnota se dorovná při dalším cyklu kontroly po
                      // jídle (PostMealCheckService) nebo otevření obrazovky.
                      final prefs = await SharedPreferences.getInstance();
                      final ok =
                          await UserSettingsService.pushPostMealThreshold(
                        prefs,
                        val,
                        (fields) =>
                            getIt<ProfileRepository>().updateProfile(fields),
                      );
                      if (!ok && context.mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(
                            content: Text(
                              l10n.notificationsPostMealSavedLocally,
                            ),
                          ),
                        );
                      }
                    },
                  ),
                  Text(
                    l10n.notifPostMealThresholdDesc(
                      mmolUi(context, _postMealThreshold),
                    ),
                    style: TextStyle(
                        fontSize: 11,
                        color: Theme.of(context)
                            .colorScheme
                            .onSurface
                            .withValues(alpha: 0.65),),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    l10n.notifPostMealRecommendation,
                    style: TextStyle(
                      fontSize: 11,
                      color: Theme.of(context)
                          .colorScheme
                          .onSurface
                          .withValues(alpha: 0.5),
                    ),
                  ),
                ],
              ),
            ),

          // ── M310i: Blood pressure reminder ────────────────────
          // 🟡 RUN5-NAL N11: texty z ARB (dřív bez diakritiky).
          _SectionHeader(title: l10n.run5BpSekce),
          _AlarmTile(
            icon: Icons.monitor_heart_outlined,
            iconColor: SemanticColors.pripominkaTlaku,
            title: l10n.run5BpTitulek,
            subtitle: l10n.run5BpPodtitulek,
            enabled: _bpReminderEnabled,
            onToggle: (v) async {
              setState(() => _bpReminderEnabled = v);
              final p = await SharedPreferences.getInstance();
              await p.setBool('bp_reminder_enabled', v);
              final svc = BpReminderService();
              await svc.checkAndReschedule();
            },
          ),
          if (_bpReminderEnabled) ...[
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(l10n.notifBpIntervalLabel, style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w500)),
                  const SizedBox(height: 4),
                  SegmentedButton<int>(
                    segments: [
                      for (final dni in const [7, 14, 30])
                        ButtonSegment(
                          value: dni,
                          label: Text(l10n.notifBpIntervalDays(dni)),
                        ),
                    ],
                    selected: {_bpReminderInterval},
                    onSelectionChanged: (v) async {
                      setState(() => _bpReminderInterval = v.first);
                      final p = await SharedPreferences.getInstance();
                      await p.setInt('bp_reminder_interval', v.first);
                      final svc = BpReminderService();
                      await svc.checkAndReschedule();
                    },
                  ),
                  const SizedBox(height: 12),
                  // BUG-008: Time picker for BP reminder
                  Text(l10n.notifReminderTimeLabel, style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w500)),
                  const SizedBox(height: 4),
                  InkWell(
                    onTap: () async {
                      final p = await SharedPreferences.getInstance();
                      if (!context.mounted) return;
                      final time = await showTimePicker(
                        context: context,
                        initialTime: TimeOfDay(
                          hour: p.getInt('bp_reminder_hour') ?? 8,
                          minute: p.getInt('bp_reminder_minute') ?? 0,
                        ),
                      );
                      if (time != null) {
                        await p.setInt('bp_reminder_hour', time.hour);
                        await p.setInt('bp_reminder_minute', time.minute);
                        final svc = BpReminderService();
                        await svc.checkAndReschedule();
                        // BUG-026: Update local state so UI shows new time
                        setState(() {
                          _bpReminderHour = time.hour;
                          _bpReminderMinute = time.minute;
                        });
                      }
                    },
                    child: Builder(builder: (ctx) {
                      final h = _bpReminderHour;
                      final m = _bpReminderMinute;
                      return Container(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                        decoration: BoxDecoration(
                          border: Border.all(color: context.gb.border2),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Row(children: [
                          const Icon(Icons.access_time, size: 20),
                          const SizedBox(width: 8),
                          Text('${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}',
                              style: const TextStyle(fontSize: 14),),
                        ],),
                      );
                    },),
                  ),
                  const SizedBox(height: 8),
                ],
              ),
            ),
          ],

          // ── N7: Denní připomínka dávky inzulínu ────────────────
          _SectionHeader(title: l10n.notifDoseReminderSection),
          _AlarmTile(
            icon: Icons.medication_outlined,
            iconColor: SemanticColors.pripominkaDavky,
            title: l10n.notifDoseReminderTitle,
            subtitle: l10n.notifDoseReminderSubtitle,
            enabled: _doseReminderEnabled,
            onToggle: (v) async {
              setState(() => _doseReminderEnabled = v);
              final p = await SharedPreferences.getInstance();
              await p.setBool(InsulinDoseReminderService.kEnabled, v);
              await getIt<InsulinDoseReminderService>().checkAndReschedule();
            },
          ),
          if (_doseReminderEnabled)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Align(
                    alignment: Alignment.centerLeft,
                    child: OutlinedButton.icon(
                      icon: const Icon(Icons.notifications_active, size: 16),
                      label: Text(l10n.notificationsDiagnostics),
                      onPressed: () async {
                        final res = await getIt<InsulinDoseReminderService>()
                            .runNotificationDiagnostics();
                        if (!context.mounted) return;
                        await showDialog<void>(
                          context: context,
                          builder: (dctx) => AlertDialog(
                            title: Text(l10n.notificationsDiagnostics),
                            content: SingleChildScrollView(
                              child: Column(
                                mainAxisSize: MainAxisSize.min,
                                crossAxisAlignment:
                                    CrossAxisAlignment.start,
                                children: [
                                  Text(res),
                                  const SizedBox(height: 12),
                                  Text(
                                    l10n.notificationsDiagnosticsHelp,
                                    style: const TextStyle(fontSize: 12),
                                  ),
                                ],
                              ),
                            ),
                            actions: [
                              TextButton(
                                onPressed: () => Navigator.pop(dctx),
                                child: Text(l10n.notificationsClose),
                              ),
                            ],
                          ),
                        );
                      },
                    ),
                  ),
                  const SizedBox(height: 8),
                  // Čas
                  const Text('Čas připomínky:',
                      style: TextStyle(
                          fontSize: 12, fontWeight: FontWeight.w500,),),
                  const SizedBox(height: 4),
                  InkWell(
                    onTap: () async {
                      final time = await showTimePicker(
                        context: context,
                        initialTime: TimeOfDay(
                          hour: _doseReminderHour,
                          minute: _doseReminderMinute,
                        ),
                      );
                      if (time == null) return;
                      final p = await SharedPreferences.getInstance();
                      await p.setInt(
                          InsulinDoseReminderService.kHour, time.hour,);
                      await p.setInt(
                          InsulinDoseReminderService.kMinute, time.minute,);
                      await getIt<InsulinDoseReminderService>()
                          .checkAndReschedule();
                      setState(() {
                        _doseReminderHour = time.hour;
                        _doseReminderMinute = time.minute;
                      });
                    },
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 16, vertical: 12,),
                      decoration: BoxDecoration(
                        border: Border.all(color: context.gb.border2),
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Row(children: [
                        const Icon(Icons.access_time, size: 20),
                        const SizedBox(width: 8),
                        Text(
                          '${_doseReminderHour.toString().padLeft(2, '0')}:'
                          '${_doseReminderMinute.toString().padLeft(2, '0')}',
                          style: const TextStyle(fontSize: 14),
                        ),
                      ],),
                    ),
                  ),
                  const SizedBox(height: 12),
                  // Počet jednotek
                  Text('Dávka: ${_doseReminderUnits.toStringAsFixed(0)} U',
                      style: const TextStyle(
                          fontSize: 12, fontWeight: FontWeight.w500,),),
                  Slider(
                    value: _doseReminderUnits.clamp(1.0, 60.0),
                    min: 1,
                    max: 60,
                    divisions: 59,
                    label: '${_doseReminderUnits.toStringAsFixed(0)} U',
                    onChanged: (v) {
                      setState(() => _doseReminderUnits = v.roundToDouble());
                    },
                    onChangeEnd: (v) async {
                      final p = await SharedPreferences.getInstance();
                      await p.setDouble(
                          InsulinDoseReminderService.kUnits,
                          v.roundToDouble(),);
                      await getIt<InsulinDoseReminderService>()
                          .checkAndReschedule();
                    },
                  ),
                  const SizedBox(height: 8),
                  // Typ inzulínu
                  const Text('Typ inzulínu:',
                      style: TextStyle(
                          fontSize: 12, fontWeight: FontWeight.w500,),),
                  const SizedBox(height: 4),
                  SegmentedButton<String>(
                    segments: const [
                      ButtonSegment(value: 'rapid', label: Text('Rychlý')),
                      ButtonSegment(value: 'long', label: Text('Pomalý')),
                    ],
                    selected: {_doseReminderType},
                    onSelectionChanged: (v) async {
                      setState(() => _doseReminderType = v.first);
                      final p = await SharedPreferences.getInstance();
                      await p.setString(
                          InsulinDoseReminderService.kType, v.first,);
                      await getIt<InsulinDoseReminderService>()
                          .checkAndReschedule();
                    },
                  ),
                  const SizedBox(height: 12),
                  // Pero
                  const Text('Pero:',
                      style: TextStyle(
                          fontSize: 12, fontWeight: FontWeight.w500,),),
                  const SizedBox(height: 4),
                  DropdownButtonFormField<String?>(
                    initialValue: _doseReminderPens
                            .any((p) => p.penId == _doseReminderPen)
                        ? _doseReminderPen
                        : null,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      border: OutlineInputBorder(),
                      contentPadding: EdgeInsets.symmetric(
                          horizontal: 12, vertical: 10,),
                    ),
                    items: [
                      const DropdownMenuItem<String?>(
                        value: null,
                        child: Text('Bez pera'),
                      ),
                      ..._doseReminderPens.map(
                        (pen) => DropdownMenuItem<String?>(
                          value: pen.penId,
                          child: Text(
                            pen.name,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ),
                    ],
                    onChanged: (v) async {
                      setState(() => _doseReminderPen = v);
                      final p = await SharedPreferences.getInstance();
                      if (v == null) {
                        await p.remove(InsulinDoseReminderService.kPen);
                      } else {
                        await p.setString(
                            InsulinDoseReminderService.kPen, v,);
                      }
                    },
                  ),
                  const SizedBox(height: 12),
                  // Po aplikaci: auto / NFC
                  const Text('Po aplikaci:',
                      style: TextStyle(
                          fontSize: 12, fontWeight: FontWeight.w500,),),
                  const SizedBox(height: 4),
                  SegmentedButton<String>(
                    segments: const [
                      ButtonSegment(
                          value: 'auto', label: Text('Uložit do DB'),),
                      ButtonSegment(
                          value: 'nfc', label: Text('Načíst přes NFC'),),
                    ],
                    selected: {_doseReminderAfter},
                    onSelectionChanged: (v) async {
                      setState(() => _doseReminderAfter = v.first);
                      final p = await SharedPreferences.getInstance();
                      await p.setString(
                          InsulinDoseReminderService.kAfter, v.first,);
                    },
                  ),
                  const SizedBox(height: 8),
                ],
              ),
            ),

          const SizedBox(height: 16),
        ],
      ),
    );
  }
}

// ── Reusable widgets ─────────────────────────────────────────────

class _SectionHeader extends StatelessWidget {
  const _SectionHeader({required this.title});
  final String title;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
      child: Text(
        title.toUpperCase(),
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
              color: Theme.of(context).colorScheme.primary,
              fontWeight: FontWeight.bold,
              letterSpacing: 1.2,
            ),
      ),
    );
  }
}

class _AlarmTile extends StatelessWidget {
  const _AlarmTile({
    required this.icon,
    required this.iconColor,
    required this.title,
    required this.subtitle,
    required this.enabled,
    required this.onToggle,
  });

  final IconData icon;
  final Color iconColor;
  final String title;
  final String subtitle;
  final bool enabled;
  final ValueChanged<bool> onToggle;

  @override
  Widget build(BuildContext context) {
    return SwitchListTile(
      secondary: Icon(icon, color: iconColor),
      title: Text(title),
      subtitle: Text(
        subtitle,
        style: Theme.of(context).textTheme.bodySmall,
      ),
      value: enabled,
      onChanged: onToggle,
    );
  }
}

/// 🩸 MD-4 (29. 10. 2026): počet desetinných míst prahu podle jednotky —
/// `mmol/L/min` (krok 0,02 / 0,05) ⇒ 2, ostatní ⇒ 1. Jen zobrazení.
int mistaPrahuNotifikace(String jednotka) =>
    jednotka == 'mmol/L/min' ? 2 : 1;

class _ThresholdSlider extends StatelessWidget {
  const _ThresholdSlider({
    required this.value,
    required this.min,
    required this.max,
    required this.divisions,
    required this.suffix,
    required this.label,
    required this.onChanged,
  });

  final double value;
  final double min;
  final double max;
  final int divisions;
  final String suffix;
  final String label;
  final ValueChanged<double> onChanged;

  @override
  Widget build(BuildContext context) {
    // 🩸 MD-4 (29. 10. 2026): prahy rychlosti mají krok 0,02 / 0,05 ⇒
    // 2 desetinná místa (dřív 0,02 ⇒ „0,0"). Jen zobrazení.
    final displayValue = suffix == 'min'
        ? '${value.round()}'
        : mmolUi(context, value, mista: mistaPrahuNotifikace(suffix));

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Row(
        children: [
          Text(
            '$label: ',
            style: Theme.of(context).textTheme.bodySmall,
          ),
          Expanded(
            child: Slider(
              value: value.clamp(min, max),
              min: min,
              max: max,
              divisions: divisions,
              label: '$displayValue $suffix',
              onChanged: onChanged,
            ),
          ),
          SizedBox(
            width: 70,
            child: Text(
              '$displayValue $suffix',
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                    fontWeight: FontWeight.bold,
                  ),
            ),
          ),
        ],
      ),
    );
  }
}


// ═══════════════════════════════════════════════════════════════════════════
// ⭐ V1-E / M48 — skutečný stav systémového povolení notifikací (D006)
// ═══════════════════════════════════════════════════════════════════════════

/// Co ukázat podle stavu `Permission.notification`.
enum NotificationPermissionUiState {
  /// Systém notifikace povolil.
  granted,

  /// Zakázáno, ale appka se ještě smí zeptat systémovým dialogem.
  deniedCanAsk,

  /// Zakázáno natrvalo / omezeno — zbývá jen systémové nastavení.
  deniedGoToSettings,

  /// Stav se nepodařilo zjistit. ⛔ NENÍ to „povoleno" (D006).
  unknown,
}

/// Čisté mapování stavu povolení → UI stav (kvůli testům).
/// `null` = dotaz na stav selhal → [NotificationPermissionUiState.unknown].
NotificationPermissionUiState notificationPermissionUiState(
  PermissionStatus? status,
) {
  if (status == null) return NotificationPermissionUiState.unknown;
  if (status.isGranted || status.isLimited) {
    return NotificationPermissionUiState.granted;
  }
  if (status.isPermanentlyDenied || status.isRestricted) {
    return NotificationPermissionUiState.deniedGoToSettings;
  }
  if (status.isDenied) return NotificationPermissionUiState.deniedCanAsk;
  return NotificationPermissionUiState.unknown;
}

/// Dlaždice „Systémové povolení notifikací" — místo dřívějšího přepínače.
///
/// Stav čte ze systému při zobrazení a znovu při každém návratu appky do
/// popředí (uživatel mohl povolení změnit v systémovém nastavení).
/// Seamy [statusReader] / [requester] / [settingsOpener] jsou kvůli testům;
/// v produkci `null` = `Permission.notification` a `openAppSettings()`.
class NotificationPermissionTile extends StatefulWidget {
  const NotificationPermissionTile({
    super.key,
    this.statusReader,
    this.requester,
    this.settingsOpener,
  });

  final Future<PermissionStatus> Function()? statusReader;
  final Future<PermissionStatus> Function()? requester;
  final Future<bool> Function()? settingsOpener;

  @override
  State<NotificationPermissionTile> createState() =>
      _NotificationPermissionTileState();
}

class _NotificationPermissionTileState extends State<NotificationPermissionTile>
    with WidgetsBindingObserver {
  PermissionStatus? _status;
  bool _loaded = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _refresh();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _refresh();
  }

  Future<void> _refresh() async {
    PermissionStatus? status;
    try {
      final reader =
          widget.statusReader ?? (() => Permission.notification.status);
      status = await reader();
    } catch (e) {
      debugPrint('[NotifPage] Permission.notification.status selhal: $e');
      status = null; // ⛔ neznámý ≠ povolený
    }
    if (!mounted) return;
    setState(() {
      _status = status;
      _loaded = true;
    });
  }

  Future<void> _request() async {
    try {
      final req =
          widget.requester ?? (() => Permission.notification.request());
      await req();
    } catch (e) {
      debugPrint('[NotifPage] Permission.notification.request selhal: $e');
    }
    await _refresh();
  }

  Future<void> _openSettings() async {
    try {
      final open = widget.settingsOpener ?? openAppSettings;
      await open();
    } catch (e) {
      debugPrint('[NotifPage] openAppSettings selhal: $e');
    }
    // Stav se obnoví při návratu do popředí (didChangeAppLifecycleState).
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    if (!_loaded) {
      return ListTile(
        leading: const Icon(Icons.notifications_none),
        title: Text(l10n.notificationsPermTitle),
        subtitle: Text(l10n.notificationsPermChecking),
      );
    }
    final ui = notificationPermissionUiState(_status);
    if (ui == NotificationPermissionUiState.granted) {
      return ListTile(
        key: const ValueKey('notif-permission-granted'),
        leading: const Icon(Icons.notifications_active, color: SemanticColors.notifikacePovoleny),
        title: Text(l10n.notificationsPermTitle),
        subtitle: Text(l10n.notificationsPermGranted),
      );
    }
    if (ui == NotificationPermissionUiState.deniedCanAsk) {
      return ListTile(
        key: const ValueKey('notif-permission-denied'),
        leading: const Icon(Icons.notifications_off, color: SemanticColors.notifikaceZakazany),
        title: Text(l10n.notificationsPermTitle),
        subtitle: Text(l10n.notificationsPermDenied),
        trailing: FilledButton(
          onPressed: _request,
          child: Text(l10n.notificationsPermAllow),
        ),
      );
    }
    if (ui == NotificationPermissionUiState.deniedGoToSettings) {
      return ListTile(
        key: const ValueKey('notif-permission-denied-settings'),
        leading: const Icon(Icons.notifications_off, color: SemanticColors.notifikaceZakazany),
        title: Text(l10n.notificationsPermTitle),
        subtitle: Text(l10n.notificationsPermDeniedSettings),
        trailing: FilledButton(
          onPressed: _openSettings,
          child: Text(l10n.openSettings),
        ),
      );
    }
    // NotificationPermissionUiState.unknown — ⛔ nikdy se netváří jako povoleno.
    return ListTile(
      key: const ValueKey('notif-permission-unknown'),
      leading: const Icon(Icons.help_outline, color: SemanticColors.notifikaceNeznamy),
      title: Text(l10n.notificationsPermTitle),
      subtitle: Text(l10n.notificationsPermUnknown),
      trailing: OutlinedButton(
        onPressed: _openSettings,
        child: Text(l10n.openSettings),
      ),
    );
  }
}
