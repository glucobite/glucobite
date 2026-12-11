import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/app_event_logger.dart'; // F4
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/account_scope.dart'; // VINT-01
import 'package:mobile/core/services/app_settings_sync_service.dart'; // F3
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/presentation/pages/settings/settings_state.dart';

class SettingsCubit extends Cubit<SettingsState> {
  SettingsCubit({
    required UserSettingsService settingsService,
    required AuthRepository authRepository,
    required AppSettingsNotifier appSettingsNotifier,
    required LibreLinkUpService lluService,
    required ProfileRepository profileRepository,
  })  : _settings = settingsService,
        _auth = authRepository,
        _appNotifier = appSettingsNotifier,
        _lluService = lluService,
        _profileRepo = profileRepository,
        super(const SettingsState());

  final UserSettingsService _settings;
  final AuthRepository _auth;
  final AppSettingsNotifier _appNotifier;
  final LibreLinkUpService _lluService;
  final ProfileRepository _profileRepo;

  /// F3 (logging feature): na JAKOUKOLI změnu nastavení pushni (debounced,
  /// coalesced ~2 s) lokální cluster na server. Jeden choke-point pro všechny
  /// settery. Přeskoč čistě „loading" přechod (otevření obrazovky).
  @override
  void onChange(Change<SettingsState> change) {
    super.onChange(change);
    if (change.nextState.isLoading) return;
    try {
      if (GetIt.instance.isRegistered<AppSettingsSyncService>()) {
        GetIt.instance<AppSettingsSyncService>().pushDebounced();
      }
    } catch (_) {
      // fire-and-forget
    }
  }

  /// F4 (logging feature): zaloguj diskrétní změnu nastavení do app-event logu.
  /// Volá se jen z „tap" setterů (přepínače/enum) — NE ze sliderů, ať to nespamuje.
  void _logSettingChanged(String key, Object? value) {
    try {
      if (GetIt.instance.isRegistered<AppEventLogger>()) {
        unawaited(
          GetIt.instance<AppEventLogger>().log(
            'settings_changed',
            payload: {'key': key, 'value': value},
          ),
        );
      }
    } catch (_) {
      // fire-and-forget
    }
  }

  /// Load all values from storage into state.
  Future<void> loadSettings() async {
    emit(state.copyWith(isLoading: true));

    final language = await _settings.getLanguage();
    final glucoseUnit = await _settings.getGlucoseUnit();
    final glucoseTargetLow = await _settings.getGlucoseTargetLow();
    final glucoseTargetHigh = await _settings.getGlucoseTargetHigh();
    final cgmSmoothing = await _settings.isCgmSmoothingEnabled();
    final penType = await _settings.getPenType();
    final sensorType = await _settings.getSensorType();
    final themeMode = await _settings.getThemeMode();
    final biometricAuth = await _settings.isBiometricAuthEnabled();
    final alarmHypoEnabled = await _settings.isAlarmHypoEnabled();
    final alarmHypoThreshold = await _settings.getAlarmHypoThreshold();
    final alarmHyperEnabled = await _settings.isAlarmHyperEnabled();
    final alarmHyperThreshold = await _settings.getAlarmHyperThreshold();
    final alarmRapidRise = await _settings.isAlarmRapidRiseEnabled();
    final alarmRapidFall = await _settings.isAlarmRapidFallEnabled();
    final alertRisingThreshold = await _settings.getAlertRisingThreshold();
    final alertFallingThreshold = await _settings.getAlertFallingThreshold();
    final defaultChartRange = await _settings.getDefaultChartRangeHours();
    final notificationsEnabled = await _settings.isNotificationsEnabled();
    final penConfigs = await _settings.getPenConfigs();
    final connectionMode = await _settings.getConnectionMode();
    final lluEmail = await _settings.getLluEmail() ?? '';
    final lluLoggedIn = _lluService.isLoggedIn;

    emit(SettingsState(
      isLoading: false,
      language: language,
      glucoseUnit: glucoseUnit,
      glucoseTargetLow: glucoseTargetLow,
      glucoseTargetHigh: glucoseTargetHigh,
      cgmSmoothingEnabled: cgmSmoothing,
      penType: penType,
      sensorType: sensorType,
      themeMode: themeMode,
      biometricAuthEnabled: biometricAuth,
      alarmHypoEnabled: alarmHypoEnabled,
      alarmHypoThreshold: alarmHypoThreshold,
      alarmHyperEnabled: alarmHyperEnabled,
      alarmHyperThreshold: alarmHyperThreshold,
      alarmRapidRiseEnabled: alarmRapidRise,
      alarmRapidFallEnabled: alarmRapidFall,
      alertRisingThreshold: alertRisingThreshold,
      alertFallingThreshold: alertFallingThreshold,
      defaultChartRangeHours: defaultChartRange,
      notificationsEnabled: notificationsEnabled,
      penConfigs: penConfigs,
      connectionMode: connectionMode,
      lluEmail: lluEmail,
      lluLoggedIn: lluLoggedIn,
    ),);
  }

  // --- Profile ---

  Future<void> setLanguage(String lang) async {
    emit(state.copyWith(language: lang));
    await _appNotifier.setLocale(lang);
  }

  Future<void> setThemeMode(String mode) async {
    emit(state.copyWith(themeMode: mode));
    await _appNotifier.setThemeMode(mode);
  }

  // --- Glucose ---

  Future<void> setGlucoseUnit(String unit) async {
    // P-02: jednotka je jen ZOBRAZOVACÍ preference. Kanonické cíle ve storage
    // (mmol/L) se přepnutím jednotky NEMĚNÍ — číselnou editaci cílů vlastní
    // Profil (mmol/L only, BUG-014), který zapisuje kanonicky.
    emit(state.copyWith(glucoseUnit: unit));
    await _settings.setGlucoseUnit(unit);
  }

  Future<void> setGlucoseTargetLow(double value) async {
    // [value] přichází v aktuální ZOBRAZOVACÍ jednotce. P-02: storage + profil
    // jsou kanonicky mmol/L → při mg/dL převeď.
    emit(state.copyWith(glucoseTargetLow: value));
    final mmol = state.glucoseUnit == 'mg/dL'
        ? UserSettingsService.mgdlToMmol(value)
        : value;
    await _settings.setGlucoseTargetLow(mmol);
    // M217: sync to backend (fire-and-forget). P-02: chybu PUT nespolkni tiše.
    _profileRepo
        .updateProfile({'target_low': mmol})
        .catchError((Object e) {
      debugPrint('[Settings] profil sync target_low ($mmol mmol/L) selhal: $e');
      return <String, dynamic>{};
    });
  }

  Future<void> setGlucoseTargetHigh(double value) async {
    emit(state.copyWith(glucoseTargetHigh: value));
    final mmol = state.glucoseUnit == 'mg/dL'
        ? UserSettingsService.mgdlToMmol(value)
        : value;
    await _settings.setGlucoseTargetHigh(mmol);
    // M217: sync to backend (fire-and-forget). P-02: chybu PUT nespolkni tiše.
    _profileRepo
        .updateProfile({'target_high': mmol})
        .catchError((Object e) {
      debugPrint(
          '[Settings] profil sync target_high ($mmol mmol/L) selhal: $e',);
      return <String, dynamic>{};
    });
  }

  // C3: vyhlazování CGM křivky na dashboardu.
  Future<void> setCgmSmoothingEnabled(bool value) async {
    emit(state.copyWith(cgmSmoothingEnabled: value));
    await _settings.setCgmSmoothingEnabled(value);
    // Vynutí re-render odběratelů (dashboard graf načte novou hodnotu).
    _appNotifier.pingListeners();
  }

  // --- Devices ---

  Future<void> setSensorType(String type) async {
    emit(state.copyWith(sensorType: type));
    await _settings.setSensorType(type);
  }

  Future<void> setPenType(String type) async {
    emit(state.copyWith(penType: type));
    await _settings.setPenType(type);
  }

  // --- Alarms ---

  Future<void> setAlarmHypoEnabled(bool value) async {
    emit(state.copyWith(alarmHypoEnabled: value));
    await _settings.setAlarmHypoEnabled(value);
    _logSettingChanged('alarm_hypo_enabled', value); // F4
  }

  Future<void> setAlarmHypoThreshold(double value) async {
    emit(state.copyWith(alarmHypoThreshold: value));
    await _settings.setAlarmHypoThreshold(value);
  }

  Future<void> setAlarmHyperEnabled(bool value) async {
    emit(state.copyWith(alarmHyperEnabled: value));
    await _settings.setAlarmHyperEnabled(value);
    _logSettingChanged('alarm_hyper_enabled', value); // F4
  }

  Future<void> setAlarmHyperThreshold(double value) async {
    emit(state.copyWith(alarmHyperThreshold: value));
    await _settings.setAlarmHyperThreshold(value);
  }

  Future<void> setAlarmRapidRiseEnabled(bool value) async {
    emit(state.copyWith(alarmRapidRiseEnabled: value));
    await _settings.setAlarmRapidRiseEnabled(value);
  }

  Future<void> setAlarmRapidFallEnabled(bool value) async {
    emit(state.copyWith(alarmRapidFallEnabled: value));
    await _settings.setAlarmRapidFallEnabled(value);
  }

  // 🗑️ 2026-09-17: sekce „Integrations" (setHaWebhookUrl / setInfluxdbUrl /
  // setInfluxdbToken / setNightscoutUrl) smazána — ta pole se ukládala do
  // trezoru a ⛔ nikdo je nikdy nečetl.
  // Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

  // --- Privacy ---
  // V6-Z (PREDAT V4-4): přepínač hlášení pádů zrušen (Q19 B) ⇒ mrtvé
  // `setCrashReportingEnabled` / `SettingsState.crashReportingEnabled` smazány.
  // Souhlas s hlášením pádů řídí obrazovka Souhlasy (`CrashReporter`).

  Future<void> setBiometricAuthEnabled(bool value) async {
    emit(state.copyWith(biometricAuthEnabled: value));
    await _settings.setBiometricAuthEnabled(value);
  }

  // --- Alert thresholds ---

  Future<void> setAlertRisingThreshold(double value) async {
    emit(state.copyWith(alertRisingThreshold: value));
    await _settings.setAlertRisingThreshold(value);
  }

  Future<void> setAlertFallingThreshold(double value) async {
    emit(state.copyWith(alertFallingThreshold: value));
    await _settings.setAlertFallingThreshold(value);
  }

  // 🗑️ B27.5 (M-094, 3. 10. 2026): „Rise rate settings" (setRapidRiseRate /
  // setSlowRiseRate) smazány — mrtvá nastavení bez UI i bez čtenáře.

  // --- Chart range ---

  Future<void> setDefaultChartRangeHours(int value) async {
    emit(state.copyWith(defaultChartRangeHours: value));
    await _settings.setDefaultChartRangeHours(value);
  }

  // --- Notifications ---

  Future<void> setNotificationsEnabled(bool value) async {
    emit(state.copyWith(notificationsEnabled: value));
    await _settings.setNotificationsEnabled(value);
    _logSettingChanged('notifications_enabled', value); // F4
  }

  // --- M27: Pen configs ---

  Future<void> addPenConfig(PenConfig config) async {
    await _settings.addPenConfig(config);
    final updated = await _settings.getPenConfigs();
    emit(state.copyWith(penConfigs: updated));
  }

  Future<void> removePenConfig(String penId) async {
    await _settings.removePenConfig(penId);
    final updated = await _settings.getPenConfigs();
    emit(state.copyWith(penConfigs: updated));
  }

  Future<void> updatePenConfig(PenConfig config) async {
    await _settings.addPenConfig(config); // addPenConfig replaces by penId
    final updated = await _settings.getPenConfigs();
    emit(state.copyWith(penConfigs: updated));
  }

  // --- M88: CGM Connection ---

  Future<void> setConnectionMode(String mode) async {
    emit(state.copyWith(connectionMode: mode));
    await _settings.setConnectionMode(mode);
    _logSettingChanged('connection_mode', mode); // F4
  }

  /// Přihlašovací údaje LLU držené JEN v paměti, dokud uživatel nevybere
  /// člověka (INT01/NEW06: *bez výběru se nic neukládá*).
  (String, String)? _pendingLlu;

  /// ⭐ INT01 (Q16 B): stav výběru člověka v LLU účtu (pro UI).
  LluPatientStatus get lluPatientStatus => _lluService.patientStatus;

  /// Celý seznam lidí z posledního načtení účtu.
  List<LluPatientOption> get lluPatientOptions => _lluService.patientOptions;

  /// Starý záznam (bral se první člověk) u účtu s víc lidmi ⇒ zeptat se.
  bool get lluPatientConfirmationNeeded =>
      _lluService.patientConfirmationNeeded;

  /// Připojí LibreLinkUp. 🔁 V1-B (INT01 + NEW06, Q16 B): když účet sleduje
  /// víc lidí, vrátí výsledek s `needsPatientChoice` a seznamem lidí —
  /// ⛔ NIC se neuloží (ani e-mail/heslo, ani člověk), dokud uživatel
  /// nevybere ([lluChoosePatient]) — pak se připojí jen ten člověk.
  Future<LluConnectResult> lluLogin(
    String email,
    String password, {
    String? patientId,
  }) async {
    // connectWithResult() = mirror Dexcomu: login → fetchConnections (výběr
    // člověka) → startPolling → ZÁROVEŇ push creds + patient_id na server
    // (serverová 24/7 záloha). Push je uvnitř service best-effort.
    // ⭐ VINT-01 (Q-C1 A): generace účtu — údaje LLU se ⛔ neuloží pod účet,
    // který se mezitím přihlásil (dřív se uložily i tehdy).
    final generace = AccountScope.currentGeneration;
    final result = await _lluService.connectWithResult(
      email,
      password,
      patientId: patientId,
    );
    if (result.outcome == LluConnectOutcome.accountChanged ||
        !AccountScope.isCurrent(generace)) {
      _pendingLlu = null;
      if (!isClosed) emit(state.copyWith(lluLoggedIn: false));
      return const LluConnectResult(
        outcome: LluConnectOutcome.accountChanged,
        message: LibreLinkUpService.chybaZmenaUctu,
      );
    }
    if (result.needsPatientChoice) {
      _pendingLlu = (email, password);
      emit(state.copyWith(lluLoggedIn: false));
      return result;
    }
    _pendingLlu = null;
    // Údaje se ukládají jako dřív (i při chybě sítě — příští start to zkusí
    // znovu); jen výběr člověka ukládání zdrží.
    await _settings.setLluEmail(email);
    await _settings.setLluPassword(password);
    if (result.ok) {
      emit(state.copyWith(lluEmail: email, lluLoggedIn: true));
      await _lluService.fetchAndSaveHistory();
      return result;
    }
    emit(state.copyWith(lluLoggedIn: false));
    return result;
  }

  /// INT01: uživatel vybral člověka ⇒ připoj JEN jeho. Údaje bere z paměti
  /// (čerstvé přihlášení), jinak z uložených (potvrzení u starého záznamu).
  Future<LluConnectResult> lluChoosePatient(String patientId) async {
    var creds = _pendingLlu;
    if (creds == null) {
      final email = await _settings.getLluEmail();
      final password = await _settings.getLluPassword();
      if (email == null ||
          email.isEmpty ||
          password == null ||
          password.isEmpty) {
        return LluConnectResult(
          outcome: LluConnectOutcome.loginFailed,
          message: l10nBezKontextu().lluMissingCredentialsMessage,
        );
      }
      creds = (email, password);
    }
    return lluLogin(creds.$1, creds.$2, patientId: patientId);
  }

  /// INT01: uživatel výběr zrušil ⇒ zapomeň údaje z paměti (nic se neuložilo).
  void lluCancelPatientChoice() {
    _pendingLlu = null;
  }

  /// Vrací `true`, když se odpojil i SERVER. 🔁 MCG02: `false` ⇒ UI řekne
  /// „Na serveru se nepodařilo odpojit" a nabídne [lluRetryServerDisconnect].
  Future<bool> lluLogout() async {
    // Explicitní odpojení uživatelem → odpoj i serverovou 24/7 zálohu
    // (disconnect() volá server DELETE). Přepnutí účtu jde jinou cestou
    // (LibreLinkUpService.clearCredentials) a server ZÁMĚRNĚ NEODPOJUJE.
    _pendingLlu = null;
    final serverOk = await _lluService.disconnect();
    await _settings.clearLluCredentials();
    emit(state.copyWith(lluEmail: '', lluLoggedIn: false));
    return serverOk;
  }

  /// MCG02: „Zkusit znovu" po neúspěšném serverovém odpojení.
  Future<bool> lluRetryServerDisconnect() =>
      _lluService.retryServerDisconnect();

  // --- Wizard re-run ---

  Future<void> resetWizard() async {
    await _settings.resetWizard();
  }

  // --- Logout ---

  Future<void> logout() async {
    // BUG 3 fix: Set was_logged_in BEFORE logout so biometric auto-prompt
    // works after restart. Do NOT clear biometric credentials.
    await _settings.setWasLoggedIn(true);
    await _auth.logout();
  }
}
