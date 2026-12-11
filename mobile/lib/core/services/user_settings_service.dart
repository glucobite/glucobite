import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/pen_auto_prime_settings.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/constants/glukoza_jednotky.dart'; // jedna konstanta (27. 10.)

/// Persists user configuration from Setup Wizard and Settings.
///
/// Uses flutter_secure_storage for all values.
/// Provides sensible defaults so the app works without completing the wizard.
/// All reads are wrapped in try/catch — BadPaddingException returns null (not crash).
class UserSettingsService {
  UserSettingsService({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  /// Safe read — catches BadPaddingException from corrupted secure storage.
  Future<String?> _safeRead(String key) async {
    try {
      return await _storage.read(key: key);
    } catch (e) {
      debugPrint('[UserSettings] Read "$key" failed (corrupted?): $e');
      return null;
    }
  }

  // --- Storage keys ---
  static const _wizardCompletedKey = 'wizard_completed';
  // K4/W0: poslední rozdělaný krok wizardu v2 (resumabilita — návrat
  // pokračuje tam, kde uživatel skončil, místo restartu od 0).
  static const _wizardProgressStepKey = 'wizard_progress_step';
  static const _languageKey = 'user_language';
  static const _glucoseUnitKey = 'glucose_unit';
  static const _glucoseTargetLowKey = 'glucose_target_low';
  static const _glucoseTargetHighKey = 'glucose_target_high';
  static const _penTypeKey = 'pen_type';
  static const _sensorTypeKey = 'sensor_type';
  static const _themeModeKey = 'theme_mode';
  static const _crashReportingKey = 'crash_reporting_enabled';
  static const _biometricAuthKey = 'biometric_auth_enabled';
  static const _alarmHypoEnabledKey = 'alarm_hypo_enabled';
  static const _alarmHypoThresholdKey = 'alarm_hypo_threshold';
  static const _alarmHyperEnabledKey = 'alarm_hyper_enabled';
  static const _alarmHyperThresholdKey = 'alarm_hyper_threshold';
  static const _alarmRapidRiseEnabledKey = 'alarm_rapid_rise_enabled';
  static const _alarmRapidFallEnabledKey = 'alarm_rapid_fall_enabled';
  // 🧹 R11 (APK 1.48.0, 19. 11. 2026): `alarm_snooze_minutes` smazán — žádná
  // obrazovka ho nenastavovala, četl ho jen mock CGM (teď místní konstanta
  // v notification_service.dart). Starou hodnotu v trezoru dál maže
  // account_switch_cleanup.dart; na server jde pevná 15 (viz
  // app_settings_sync_service.dart).
  // 🗑️ 2026-09-17: zde byly _haWebhookUrlKey / _influxdbUrlKey /
  // _influxdbTokenKey / _nightscoutUrlKey. Čtyři pole v Nastavení → Integrace,
  // která se uložila do trezoru a ⛔ NIKDO je nikdy nepřečetl (appka je
  // záměrně neposílala na server — viz app_settings_sync_service.dart).
  // ⭐⭐ Slibovat funkci, která neexistuje, je horší než ji nemít.
  // 🔴 Jména klíčů ale ZŮSTÁVAJÍ v account_switch_cleanup.dart — na telefonech
  //    můžou být uložené hodnoty a ty se musí při přepnutí účtu smazat.
  // Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md
  // AUD7-010 (Codex audit #7): TŘI oddělené sync značky (viz i O-02 blok níže):
  //   • _lastSyncTimestampKey     = lastCompleted   — poslední DOKONČENÝ cyklus
  //     (i částečný) → pohání „čas synchronizace" badge na dashboardu.
  //   • _lastFullSyncTimestampKey = lastFullSuccess — poslední cyklus, kde
  //     VŠECHNY domény prošly → pohání 48h okno pull jídel + klinickou čerstvost.
  //     NIKDY se neodvozuje z lastCompleted (načítá se z vlastního klíče/null).
  static const _lastSyncTimestampKey = 'last_sync_timestamp';
  static const _lastFullSyncTimestampKey = 'last_full_sync_timestamp';
  static const _lastInsulinPullKey = 'last_insulin_pull_timestamp';
  static const _lastGlucosePullKey = 'last_glucose_pull_timestamp';
  // H2: cursor for periodic DEEP backfill of meal events (~180 days).
  static const _lastMealEventBackfillKey = 'last_meal_event_backfill_timestamp';
  // V3 (audit 2026-07): per-entita pull kurzory pro BP/HbA1c/weight (dřív se
  // jen pushovaly, nikdy nepullovaly zpět → po reinstalaci chyběly).
  static const _lastBpPullKey = 'last_bp_pull_timestamp';
  static const _lastHba1cPullKey = 'last_hba1c_pull_timestamp';
  static const _lastWeightPullKey = 'last_weight_pull_timestamp';
  // M3-003 Vlna C: pull kurzor pro rescue eventy (léčba hypo). Dřív pevné
  // 30denní okno → na nový telefon nedorazila starší historie léčby.
  static const _lastRescuePullKey = 'last_rescue_pull_timestamp';
  // GB-012 (S1): opaque cursor for the v2 change-feed pull (glucose/insulin/
  // meal_events). Stored as an opaque base64url STRING (NOT a timestamp) —
  // read/write verbatim, never parse it. null/absent = first pull → server
  // streams the FULL history (incl. tombstones), paginated until has_more=false.
  static const _syncPullV2CursorKey = 'sync_pull_v2_cursor';
  static const _biometricEmailKey = 'biometric_email';
  static const _biometricPasswordKey = 'biometric_password';
  static const _defaultChartRangeKey = 'default_chart_range_hours';
  static const _alertRisingThresholdKey = 'alert_rising_threshold';
  static const _alertFallingThresholdKey = 'alert_falling_threshold';
  // 🗑️ B27.5 (M-094, 3. 10. 2026): klíče `rapid_rise_rate` a
  // `slow_rise_rate` (mrtvá nastavení — žádná alarmová cesta je nečetla,
  // v UI nebyla) smazány i s gettery/settery a synchronizací. Staré instalace
  // je mohou mít v úložišti ⇒ maže je dál úklid účtu
  // (`account_switch_cleanup.dart`). Rychlý vzestup/pokles = `PrefKeys.notif*`.
  static const _wasLoggedInKey = 'was_logged_in';
  static const _notificationsEnabledKey = 'notifications_enabled';
  static const _lastSyncErrorKey = 'last_sync_error';
  // O-02 (Codex audit 2026-07) + AUD7-010: rozdělený sync stav. Doplňuje
  // lastCompleted/lastFullSuccess (viz `_lastSyncTimestampKey` /
  // `_lastFullSyncTimestampKey` výše) o:
  //   • _lastSyncAttemptKey — lastAttempt: kdy naposledy sync BĚŽEL (bez ohledu
  //     na výsledek) → debounce dashboardu.
  //   • _lastPartialSyncKey — diagnostika: kdy naposledy sync doběhl, ale část
  //     domén selhala.
  static const _lastSyncAttemptKey = 'last_sync_attempt';
  static const _lastPartialSyncKey = 'last_partial_sync';
  static const _libre3SensorUidKey = 'libre3_sensor_uid';
  static const _libre3PatchInfoKey = 'libre3_patch_info';
  static const _libre3AccountIdKey = 'libre3_account_id';
  static const _libre3BlePinKey = 'libre3_ble_pin';
  static const _libre3BleAddressKey = 'libre3_ble_address';
  // M116: Libre 2 Plus sensor data (separate from Libre 3)
  static const _libre2PlusSensorUidKey = 'libre2plus_sensor_uid';
  static const _libre2PlusPatchInfoKey = 'libre2plus_patch_info';
  static const _libre2PlusBleAddressKey = 'libre2plus_ble_address';
  static const _penConfigsKey = 'pen_configs';
  // NFC-SPEED 2026-07: per-pen incremental-read watermark (JSON: serial → epoch
  // ms of the newest dose already imported for that pen). Keyed by serial →
  // multi-pen safe. Separate from _penConfigsKey so the widely-used PenConfig
  // model stays untouched.
  static const _penDoseWatermarksKey = 'pen_dose_watermarks';
  // AUD7-013: „dluh" odečtu z náplně (jednotky), když onNfcDosesImported selže
  // přechodnou chybou → doočteme při příštím úspěšném skenu (jinak app
  // nadhodnocuje zbývající inzulín).
  static const _penPendingDeductKey = 'pen_pending_deduct';
  // 💉 PROSTŘIK-AUTO (29. 9. 2026): nastavení automatického prostřiku per
  // pero (JSON: serial → PenAutoPrimeSettings) + značky dávek, které pravidlo
  // označilo / uživatel vrátil (JSON: localUuid → 'auto' | 'reverted').
  // Zvlášť od `pen_configs` — ten se zálohuje na server pevným tvarem.
  static const _penAutoPrimeKey = 'pen_auto_prime';
  static const _penAutoPrimeMarksKey = 'pen_auto_prime_marks';

  // Sprint 11: Post-meal smart notifications (2h CGM check after each meal)
  static const _postMealCheckEnabledKey = 'post_meal_check_enabled';

  // M83: LibreLinkUp API
  static const _lluEmailKey = 'llu_email';
  static const _lluPasswordKey = 'llu_password';
  static const _connectionModeKey = 'connection_mode';

  // Dexcom Share API (2026-07) — 2. CGM zdroj vedle Libre (paralelně).
  static const _dexcomUsernameKey = 'dexcom_username';
  static const _dexcomPasswordKey = 'dexcom_password';
  static const _dexcomRegionKey = 'dexcom_region';
  static const _dexcomConnectedKey = 'dexcom_connected';

  // 🗑️ NEW22 (O2, 26. 9. 2026): klíč `juggluco_bridge_enabled` (přepínač
  // mostu Juggluco) zrušen. Starou hodnotu v trezoru uklízí
  // `AccountSwitchCleanup` (seznam klíčů — úklid přežívá o generaci déle).

  // C3: vyhlazování CGM křivky na dashboardu (jen vizuální) — default ON.
  static const _cgmSmoothingEnabledKey = 'cgm_smoothing_enabled';

  // Termín příští kontroly u lékaře — mirror profilu (next_appointment_at).
  // Uloženo jako epoch millis (int) v podobě Stringu; nullable (klíč smazán).
  static const _nextAppointmentAtKey = 'next_appointment_at_ms';

  // --- Default values (per ZADANI 11 / 14.8) ---
  static const defaultLanguage = 'cs';
  static const defaultGlucoseUnit = 'mmol/L';
  static const defaultGlucoseTargetLow = 3.9;
  static const defaultGlucoseTargetHigh = 10.0;
  static const defaultPenType = 'none';
  static const defaultSensorType = 'none';
  // V3 DESIGN: default 'dark' (dark-first) — uživatel může změnit v Nastavení.
  static const defaultThemeMode = 'dark';
  // AUDIT-FIX 2026-06 #4: defaulty prahů odkazují na PrefKeys (jediný zdroj
  // pravdy) — dříve zde žila DRUHÁ sada defaultů nezávislá na produkci.
  static const defaultAlarmHypoThreshold = PrefKeys.defaultLowThreshold;
  static const defaultAlarmHyperThreshold = PrefKeys.defaultHighThreshold;
  static const defaultChartRangeHours = 3;
  static const defaultAlertRisingThreshold = PrefKeys.defaultRisingThreshold;
  static const defaultAlertFallingThreshold = PrefKeys.defaultFallingThreshold;

  // ── P-02 (Codex audit 2026-07): kanonická jednotka glykémie = mmol/L ──────
  // Napříč STORAGE / backendem / výpočty / syncem / reportem je kanonická
  // jednotka mmol/L. UI SMÍ zobrazovat/zadávat mg/dL, ale do storage/profilu/
  // syncu jde VŽDY mmol/L. Používá se JEDEN konzistentní faktor:
  //     mmol/L = mg/dL / 18.0 ([kMgdlNaMmol] — jedna konstanta celého
  //     mobilu, rozhodnutí majitele 27. 10. 2026).
  static const double mgdlPerMmol = kMgdlNaMmol;

  /// mg/dL → mmol/L (kanonická jednotka), zaokrouhleno na 1 desetinné místo.
  static double mgdlToMmol(double mgdl) =>
      double.parse((mgdl / mgdlPerMmol).toStringAsFixed(1));

  /// mmol/L (kanonická) → mg/dL pouze pro ZOBRAZENÍ / vstup (celé mg/dL).
  static double mmolToMgdl(double mmol) => (mmol * mgdlPerMmol).roundToDouble();

  // P-02 heuristika zpětné kompatibility: starší verze mohly do storage uložit
  // cíl v RAW mg/dL (např. 68 / 140) místo mmol/L. Kanonický cíl v mmol/L je
  // vždy ≤ 20 (backend cap 20.0, slidery ≤ 15) → hodnota > 20 je skoro jistě
  // mg/dL a převede se na mmol/L. Aplikuje se při ČTENÍ (pure, bez přepisu),
  // takže dashboard/TIR/zóny i sync dostanou mmol/L i pro už uložená špatná
  // data (dokud je backend SSOT nebo další uložení nepřepíše).
  static const double _mgdlTargetHeuristic = 20.0;
  static double _healTargetToMmol(double stored) =>
      stored > _mgdlTargetHeuristic ? mgdlToMmol(stored) : stored;

  // --- Wizard completed flag ---

  Future<bool> isWizardCompleted() async {
    final raw = await _safeRead(_wizardCompletedKey);
    return raw == 'true';
  }

  Future<void> setWizardCompleted(bool value) async {
    await _storage.write(
      key: _wizardCompletedKey,
      value: value.toString(),
    );
  }

  // --- Wizard v2 progress (resumabilita, K4/W0) ---

  /// Poslední rozdělaný krok wizardu v2 — **syrová** uložená hodnota.
  ///
  /// ⭐ Od 1.3.1+6 je to `id` kroku (např. `target_range`); do 1.3.0+5 to
  /// byl **index** (číslo jako text). Služba hodnotu ⛔ neinterpretuje —
  /// překlad obojího (včetně migrace starého čísla na `id`) dělá
  /// `WizardController.resolveSavedProgress`, aby šel testovat bez prefs.
  /// PROČ zůstal stejný klíč: kdo má rozdělaný wizard právě teď, má pod ním
  /// uložené číslo — nový klíč by ho tiše vyhodil na začátek.
  ///
  /// `null` = nic uloženo (čistý start / po `resetWizard`).
  Future<String?> getWizardProgressStepId() async {
    final raw = await _safeRead(_wizardProgressStepKey);
    return (raw == null || raw.isEmpty) ? null : raw;
  }

  /// Uloží `id` rozdělaného kroku. ⛔ Sem nikdy nepatří index — vložení
  /// kroku před rozdělané místo by uživatele posunulo dopředu a povinný
  /// krok (prahy alarmů) by přeskočil (nález 2026-09-10).
  Future<void> setWizardProgressStepId(String id) async {
    await _storage.write(
      key: _wizardProgressStepKey,
      value: id,
    );
  }

  // --- Language ---

  Future<String> getLanguage() async {
    return await _safeRead(_languageKey) ?? defaultLanguage;
  }

  Future<void> setLanguage(String lang) async {
    await _storage.write(key: _languageKey, value: lang);
  }

  // --- Glucose unit ---

  Future<String> getGlucoseUnit() async {
    return await _safeRead(_glucoseUnitKey) ?? defaultGlucoseUnit;
  }

  /// ⭐ M41 (audit 2026-09-23, V4-F2): SYROVÁ hodnota bez výchozí zástupky.
  /// `null` = na telefonu nic uloženého není (čerstvá instalace).
  ///
  /// Proč existuje: [getGlucoseUnit] nikdy nevrátí `null` (dosadí
  /// [defaultGlucoseUnit]), takže obnova ze serveru
  /// (`AppSettingsSyncService.pull` → `restoreString`) si myslela, že hodnota
  /// na telefonu JE, a nikdy ji neobnovila. ⛔ Pro „chybí na telefonu?" se
  /// smí použít jen tenhle getter, ⛔ ne ten s výchozí hodnotou.
  Future<String?> getGlucoseUnitRaw() => _safeRead(_glucoseUnitKey);

  Future<void> setGlucoseUnit(String unit) async {
    await _storage.write(key: _glucoseUnitKey, value: unit);
  }

  // --- Glucose target range ---

  Future<double> getGlucoseTargetLow() async {
    final raw = await _safeRead(_glucoseTargetLowKey);
    final value = raw != null
        ? double.tryParse(raw) ?? defaultGlucoseTargetLow
        : defaultGlucoseTargetLow;
    // P-02: storage je kanonicky mmol/L; zhoj případná stará raw-mg/dL data.
    return _healTargetToMmol(value);
  }

  Future<void> setGlucoseTargetLow(double value) async {
    await _storage.write(
      key: _glucoseTargetLowKey,
      value: value.toString(),
    );
  }

  Future<double> getGlucoseTargetHigh() async {
    final raw = await _safeRead(_glucoseTargetHighKey);
    final value = raw != null
        ? double.tryParse(raw) ?? defaultGlucoseTargetHigh
        : defaultGlucoseTargetHigh;
    // P-02: storage je kanonicky mmol/L; zhoj případná stará raw-mg/dL data.
    return _healTargetToMmol(value);
  }

  Future<void> setGlucoseTargetHigh(double value) async {
    await _storage.write(
      key: _glucoseTargetHighKey,
      value: value.toString(),
    );
  }

  // --- Termín příští kontroly u lékaře (mirror profilu next_appointment_at) ---
  // Absolutní okamžik (epoch millis) → getter vrací LOKÁLNÍ DateTime.
  // null = žádný termín (offline fallback pro dashboard + zdroj připomínek).

  Future<DateTime?> getNextAppointmentAt() async {
    final raw = await _safeRead(_nextAppointmentAtKey);
    if (raw == null) return null;
    final ms = int.tryParse(raw);
    return ms != null ? DateTime.fromMillisecondsSinceEpoch(ms) : null;
  }

  Future<void> setNextAppointmentAt(DateTime? value) async {
    if (value == null) {
      await _storage.delete(key: _nextAppointmentAtKey);
    } else {
      await _storage.write(
        key: _nextAppointmentAtKey,
        value: value.millisecondsSinceEpoch.toString(),
      );
    }
  }

  // --- Pen type ---

  Future<String> getPenType() async {
    return await _safeRead(_penTypeKey) ?? defaultPenType;
  }

  /// ⭐ M41: syrová hodnota bez [defaultPenType] (viz [getGlucoseUnitRaw]).
  Future<String?> getPenTypeRaw() => _safeRead(_penTypeKey);

  Future<void> setPenType(String type) async {
    await _storage.write(key: _penTypeKey, value: type);
  }

  // --- Sensor type ---

  Future<String> getSensorType() async {
    return await _safeRead(_sensorTypeKey) ?? defaultSensorType;
  }

  /// ⭐ M41: syrová hodnota bez [defaultSensorType] (viz [getGlucoseUnitRaw]).
  Future<String?> getSensorTypeRaw() => _safeRead(_sensorTypeKey);

  Future<void> setSensorType(String type) async {
    await _storage.write(key: _sensorTypeKey, value: type);
  }

  // --- Theme mode ---

  Future<String> getThemeMode() async {
    return await _safeRead(_themeModeKey) ?? defaultThemeMode;
  }

  Future<void> setThemeMode(String mode) async {
    await _storage.write(key: _themeModeKey, value: mode);
  }

  // --- Crash reporting ---
  //
  // ⭐ M57 / Q19 B (audit 2026-09-23, V4-F2, 26. 9. 2026): o hlášení pádů
  // rozhoduje JEN souhlas `crash_reports` na obrazovce Souhlasy (server).
  // Přepínač „Hlášení chyb" v Nastavení byl zrušen. Tahle hodnota je už jen
  // LOKÁLNÍ KOPIE (keš) serverového souhlasu, aby ji `CrashReporter` přečetl
  // i při pádu před přihlášením / bez sítě. Zapisuje ji jen
  // `CrashReporter.updateConsent` (volá `ConsentsRepository`).
  //
  // 🪤 Proč jiná hodnota než dřívější 'true': 'true' zapisoval zrušený
  // přepínač v Nastavení, který o obrazovce Souhlasy nevěděl (tam mohl být
  // souhlas odvolaný). ⛔ Takovou starou hodnotu už nebereme jako souhlas —
  // platí, až ji appka přepíše podle serveru (při dalším načtení souhlasů).
  // Do té doby se nic neposílá (default OFF, soukromí má přednost).
  // ⛔ Alarmů se to netýká.

  /// Hodnota, kterou zapisuje jen zrcadlo serverového souhlasu.
  static const String crashConsentGrantedValue = 'souhlas_crash_reports_v1';

  Future<bool> isCrashReportingEnabled() async {
    final raw = await _safeRead(_crashReportingKey);
    return raw == crashConsentGrantedValue; // default: OFF
  }

  /// ⭐ Volat jen se stavem SERVEROVÉHO souhlasu `crash_reports`
  /// (`CrashReporter.updateConsent`), ⛔ ne z nějakého dalšího přepínače.
  Future<void> setCrashReportingEnabled(bool value) async {
    await _storage.write(
      key: _crashReportingKey,
      value: value ? crashConsentGrantedValue : 'false',
    );
  }

  // --- Biometric auth ---

  Future<bool> isBiometricAuthEnabled() async {
    final raw = await _safeRead(_biometricAuthKey);
    return raw == 'true'; // default: OFF
  }

  Future<void> setBiometricAuthEnabled(bool value) async {
    await _storage.write(key: _biometricAuthKey, value: value.toString());
  }

  // Sprint 11: Post-meal smart check toggle — default ON
  Future<bool> isPostMealCheckEnabled() async {
    final raw = await _safeRead(_postMealCheckEnabledKey);
    return raw != 'false';
  }

  Future<void> setPostMealCheckEnabled(bool value) async {
    await _storage.write(
      key: _postMealCheckEnabledKey,
      value: value.toString(),
    );
  }

  // ⭐ B9 (medicínský audit 2026-10, B11 z NOC-OTAZKY): vypínač „Upozornění
  // při korekci" — JEN v mobilu (server pole `upozorneni_korekce` vrací vždy,
  // karta ho při vypnutí skryje). Výchozí ZAPNUTO. Jen text v appce —
  // ⛔ žádná notifikace, ⛔ nic z alarmové cesty.
  static const upozorneniKorekceKey = 'upozorneni_korekce_enabled';

  /// Živá hodnota vypínače pro dashboard a kartu dávky (překreslí se hned po
  /// přepnutí v Nastavení → Notifikace). Plní ji [isUpozorneniKorekceEnabled]
  /// a [setUpozorneniKorekceEnabled].
  static final ValueNotifier<bool> upozorneniKorekceZapnuto =
      ValueNotifier<bool>(true);

  Future<bool> isUpozorneniKorekceEnabled() async {
    final raw = await _safeRead(upozorneniKorekceKey);
    final zapnuto = raw != 'false'; // výchozí ZAPNUTO
    upozorneniKorekceZapnuto.value = zapnuto;
    return zapnuto;
  }

  Future<void> setUpozorneniKorekceEnabled(bool value) async {
    upozorneniKorekceZapnuto.value = value;
    await _storage.write(
      key: upozorneniKorekceKey,
      value: value.toString(),
    );
  }

  // --- Alarm: Hypo ---

  Future<bool> isAlarmHypoEnabled() async {
    final raw = await _safeRead(_alarmHypoEnabledKey);
    return raw != 'false'; // default: ON
  }

  Future<void> setAlarmHypoEnabled(bool value) async {
    await _storage.write(key: _alarmHypoEnabledKey, value: value.toString());
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče čteného produkcí.
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(PrefKeys.notifLowEnabled, value);
  }

  Future<double> getAlarmHypoThreshold() async {
    final raw = await _safeRead(_alarmHypoThresholdKey);
    return raw != null
        ? double.tryParse(raw) ?? defaultAlarmHypoThreshold
        : defaultAlarmHypoThreshold;
  }

  Future<void> setAlarmHypoThreshold(double value) async {
    await _storage.write(
      key: _alarmHypoThresholdKey,
      value: value.toString(),
    );
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče (notif_low_threshold)
    // čteného produkčním evaluátorem BackgroundCgmService.checkGlucoseAlarm().
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(PrefKeys.notifLowThreshold, value);
  }

  // --- Alarm: Hyper ---

  Future<bool> isAlarmHyperEnabled() async {
    final raw = await _safeRead(_alarmHyperEnabledKey);
    return raw != 'false'; // default: ON
  }

  Future<void> setAlarmHyperEnabled(bool value) async {
    await _storage.write(key: _alarmHyperEnabledKey, value: value.toString());
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče čteného produkcí.
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(PrefKeys.notifHighEnabled, value);
  }

  Future<double> getAlarmHyperThreshold() async {
    final raw = await _safeRead(_alarmHyperThresholdKey);
    return raw != null
        ? double.tryParse(raw) ?? defaultAlarmHyperThreshold
        : defaultAlarmHyperThreshold;
  }

  Future<void> setAlarmHyperThreshold(double value) async {
    await _storage.write(
      key: _alarmHyperThresholdKey,
      value: value.toString(),
    );
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče (notif_high_threshold)
    // čteného produkčním evaluátorem — řeší „notifikuje od 10 místo 7.8".
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(PrefKeys.notifHighThreshold, value);
  }

  // --- Alarm: Rapid rise / fall ---

  Future<bool> isAlarmRapidRiseEnabled() async {
    final raw = await _safeRead(_alarmRapidRiseEnabledKey);
    return raw != 'false'; // default: ON
  }

  Future<void> setAlarmRapidRiseEnabled(bool value) async {
    await _storage.write(
      key: _alarmRapidRiseEnabledKey,
      value: value.toString(),
    );
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče čteného produkcí.
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(PrefKeys.notifRapidRiseEnabled, value);
  }

  Future<bool> isAlarmRapidFallEnabled() async {
    final raw = await _safeRead(_alarmRapidFallEnabledKey);
    return raw != 'false'; // default: ON
  }

  Future<void> setAlarmRapidFallEnabled(bool value) async {
    await _storage.write(
      key: _alarmRapidFallEnabledKey,
      value: value.toString(),
    );
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče čteného produkcí.
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(PrefKeys.notifRapidFallEnabled, value);
  }

  // 🗑️ 2026-09-17: osm metod (get/set HaWebhookUrl, InfluxdbUrl, InfluxdbToken,
  // NightscoutUrl) smazáno. ⛔ Nevracet je bez obrazovky, která ta data
  // opravdu někam pošle — jinak vznikne totéž znovu.

  /// Resets wizard flag so user can re-run the wizard from Settings.
  Future<void> resetWizard() async {
    await _storage.delete(key: _wizardCompletedKey);
    // K4/W0: re-run začíná od začátku — smaž i uložený progres.
    await _storage.delete(key: _wizardProgressStepKey);
  }

  // --- Last sync timestamp ---

  Future<DateTime?> getLastSyncTimestamp() async {
    final raw = await _safeRead(_lastSyncTimestampKey);
    if (raw == null) return null;
    return DateTime.tryParse(raw);
  }

  Future<void> setLastSyncTimestamp(DateTime value) async {
    await _storage.write(
      key: _lastSyncTimestampKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  // AUD7-010: lastFullSuccess — poslední cyklus, kde VŠECHNY domény prošly.
  // Persistováno ZVLÁŠŤ od lastCompleted (`_lastSyncTimestampKey`), takže se po
  // restartu NIKDY neodvozuje z „dokončeno" (jinak by částečný sync po restartu
  // vypadal jako plný a zkrátil 48h okno pull jídel / falešně tvrdil čerstvá
  // klinická data). null = zatím žádný plný úspěch → meal pull jede deep-backfill.
  Future<DateTime?> getLastFullSync() async {
    final raw = await _safeRead(_lastFullSyncTimestampKey);
    if (raw == null) return null;
    return DateTime.tryParse(raw);
  }

  Future<void> setLastFullSync(DateTime value) async {
    await _storage.write(
      key: _lastFullSyncTimestampKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  // --- M106: Per-type pull timestamps ---

  Future<DateTime?> getLastInsulinPull() async {
    final raw = await _safeRead(_lastInsulinPullKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastInsulinPull(DateTime value) async {
    await _storage.write(
      key: _lastInsulinPullKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  Future<DateTime?> getLastGlucosePull() async {
    final raw = await _safeRead(_lastGlucosePullKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastGlucosePull(DateTime value) async {
    await _storage.write(
      key: _lastGlucosePullKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  // H2: timestamp of the last DEEP meal-event backfill (~180 days). Used to
  // re-run the full history pull weekly so the Deník keeps ~6 months of meals
  // locally even after the very first sync (incremental pulls only fetch the
  // last 48h). null = never backfilled → next sync does the full pull.
  Future<DateTime?> getLastMealEventBackfill() async {
    final raw = await _safeRead(_lastMealEventBackfillKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastMealEventBackfill(DateTime value) async {
    await _storage.write(
      key: _lastMealEventBackfillKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  // V3 (audit 2026-07): pull kurzory BP/HbA1c/weight — mirror glukóza/insulin
  // (getLastGlucosePull). null = nikdy nepullováno → první pull vezme široké
  // okno (1 rok), pak inkrementálně od kurzoru s 48h překryvem.

  Future<DateTime?> getLastBpPull() async {
    final raw = await _safeRead(_lastBpPullKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastBpPull(DateTime value) async {
    await _storage.write(
      key: _lastBpPullKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  Future<DateTime?> getLastHba1cPull() async {
    final raw = await _safeRead(_lastHba1cPullKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastHba1cPull(DateTime value) async {
    await _storage.write(
      key: _lastHba1cPullKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  Future<DateTime?> getLastWeightPull() async {
    final raw = await _safeRead(_lastWeightPullKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastWeightPull(DateTime value) async {
    await _storage.write(
      key: _lastWeightPullKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  // M3-003 Vlna C: kurzor pull-u rescue eventů. null = nikdy nepullováno →
  // první (fresh) sync vezme CELOU historii léčby hypo, ne jen 30 dní.
  Future<DateTime?> getLastRescuePull() async {
    final raw = await _safeRead(_lastRescuePullKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastRescuePull(DateTime value) async {
    await _storage.write(
      key: _lastRescuePullKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  // GB-012 (S1): v2 change-feed cursor. Opaque server token — store/return it
  // verbatim (do NOT parse or interpret). null = never pulled → the next v2
  // pull starts from the beginning (full history incl. tombstones). Persisted
  // ONLY after a page is fully processed (see SyncService._pullChangesV2) →
  // crash-safe + idempotent replay.
  Future<String?> getSyncPullV2Cursor() async {
    final raw = await _safeRead(_syncPullV2CursorKey);
    if (raw == null || raw.isEmpty) return null;
    return raw;
  }

  Future<void> setSyncPullV2Cursor(String cursor) async {
    await _storage.write(key: _syncPullV2CursorKey, value: cursor);
  }

  /// GB-012 (S1): drop the v2 cursor. Called when the server rejects it with
  /// HTTP 400 (invalid/garbled) so the next pull restarts from zero.
  Future<void> clearSyncPullV2Cursor() async {
    await _storage.delete(key: _syncPullV2CursorKey);
  }

  /// P-01 (Codex audit 2026-07): vymaž VŠECHNY pull kurzory. Volá se při
  /// PŘEPNUTÍ účtu společně s `AppDatabase.wipeAllHealthData()`, aby další sync
  /// natáhl kompletní historii NOVÉHO účtu od nuly (široké okno), ne jen
  /// inkrement od kurzoru předchozího účtu. null = „nikdy nepullováno".
  Future<void> clearSyncCursors() async {
    await _storage.delete(key: _lastSyncTimestampKey);
    // AUD7-010: lastFullSuccess značka patří k účtu (jako lastCompleted) →
    // při přepnutí účtu smaž, ať nový účet nezdědí čerstvost/48h okno starého.
    await _storage.delete(key: _lastFullSyncTimestampKey);
    await _storage.delete(key: _lastInsulinPullKey);
    await _storage.delete(key: _lastGlucosePullKey);
    await _storage.delete(key: _lastMealEventBackfillKey);
    await _storage.delete(key: _lastBpPullKey);
    await _storage.delete(key: _lastHba1cPullKey);
    await _storage.delete(key: _lastWeightPullKey);
    // M3-003 Vlna C: rescue kurzor patří k účtu (jako BP/HbA1c/váha).
    await _storage.delete(key: _lastRescuePullKey);
    // GB-012 (S1): v2 change-feed cursor patří k účtu → při přepnutí smazat.
    // Bez toho by nový účet po wipe navázal na kurzor PŘEDCHOZÍHO účtu a
    // přeskočil jeho historii (P-01). null = nový účet natáhne vše od začátku
    // vč. tombstonů.
    await _storage.delete(key: _syncPullV2CursorKey);
    // O-02: sync-outcome timestampy patří k účtu → při přepnutí vyčistit.
    await _storage.delete(key: _lastSyncAttemptKey);
    await _storage.delete(key: _lastPartialSyncKey);
    // NFC-SPEED 2026-07: watermarky per pero patří k účtu i k lokální DB (která
    // se při přepnutí wipuje). Bez vyčištění by inkrementální NFC sken nového
    // účtu přeskočil historii pera → smaž je, ať se pero načte celé od nuly.
    await _storage.delete(key: _penDoseWatermarksKey);
  }

  // --- Biometric credentials ---

  Future<void> saveBiometricCredentials({
    required String email,
    required String password,
  }) async {
    await _storage.write(key: _biometricEmailKey, value: email);
    await _storage.write(key: _biometricPasswordKey, value: password);
  }

  Future<({String email, String password})?> getBiometricCredentials() async {
    final email = await _safeRead(_biometricEmailKey);
    final password = await _safeRead(_biometricPasswordKey);
    if (email == null || password == null) return null;
    return (email: email, password: password);
  }

  Future<void> clearBiometricCredentials() async {
    await _storage.delete(key: _biometricEmailKey);
    await _storage.delete(key: _biometricPasswordKey);
  }

  // --- Default chart range (hours) ---

  Future<int> getDefaultChartRangeHours() async {
    final raw = await _safeRead(_defaultChartRangeKey);
    return raw != null
        ? int.tryParse(raw) ?? defaultChartRangeHours
        : defaultChartRangeHours;
  }

  Future<void> setDefaultChartRangeHours(int value) async {
    await _storage.write(key: _defaultChartRangeKey, value: value.toString());
  }

  // --- Alert thresholds (rising/falling) ---

  Future<double> getAlertRisingThreshold() async {
    final raw = await _safeRead(_alertRisingThresholdKey);
    return raw != null
        ? double.tryParse(raw) ?? defaultAlertRisingThreshold
        : defaultAlertRisingThreshold;
  }

  Future<void> setAlertRisingThreshold(double value) async {
    await _storage.write(
      key: _alertRisingThresholdKey,
      value: value.toString(),
    );
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče (notif_rising_threshold)
    // čteného produkčním evaluátorem — řeší „nefungují prahy 4.5/6.5".
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(PrefKeys.notifRisingThreshold, value);
  }

  Future<double> getAlertFallingThreshold() async {
    final raw = await _safeRead(_alertFallingThresholdKey);
    return raw != null
        ? double.tryParse(raw) ?? defaultAlertFallingThreshold
        : defaultAlertFallingThreshold;
  }

  Future<void> setAlertFallingThreshold(double value) async {
    await _storage.write(
      key: _alertFallingThresholdKey,
      value: value.toString(),
    );
    // AUDIT-FIX 2026-06 #4: zrcadlit do kanonického klíče (notif_falling_threshold).
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(PrefKeys.notifFallingThreshold, value);
  }

  // 🗑️ B27.5 (M-094): „Rise rate settings" (getRapidRiseRate / getSlowRiseRate
  // a settery) smazány — mrtvá nastavení, nic je nečetlo.

  // --- Was logged in (for biometric auto-prompt after restart) ---

  Future<bool> wasLoggedIn() async {
    final raw = await _safeRead(_wasLoggedInKey);
    return raw == 'true';
  }

  Future<void> setWasLoggedIn(bool value) async {
    await _storage.write(key: _wasLoggedInKey, value: value.toString());
  }

  // --- Notifications enabled ---

  Future<bool> isNotificationsEnabled() async {
    final raw = await _safeRead(_notificationsEnabledKey);
    return raw == 'true'; // M100: default OFF — user must enable explicitly
  }

  Future<void> setNotificationsEnabled(bool value) async {
    await _storage.write(
      key: _notificationsEnabledKey,
      value: value.toString(),
    );
  }

  // --- ⭐ V1-E / M47 (2026-09-25): práh „kontrola po jídle" — neodeslaná
  // hodnota čeká ve frontě (rozhodnutí Q0 A, varianta b) ---
  //
  // Dřív: slider uložil hodnotu lokálně, PUT na server selhal a obrazovka
  // tvrdila „synchronizace proběhne při dalším online" — jenže žádná fronta
  // neexistovala a při dalším otevření loader přepsal lokální 7,5 serverovou
  // 10,0. Server (post_meal_monitor) tak hlídal jiný práh, než uživatel zvolil.
  // Teď: příznak „čeká na odeslání" v SharedPreferences, retry při každém
  // cyklu kontroly po jídle ([flushPendingPostMealThreshold]) a loader
  // ([resolvePostMealThreshold]) novější neodeslanou hodnotu NEpřepíše.

  /// Lokální kopie prahu (mmol/L) — stejný klíč jako dosud.
  static const String postMealThresholdKey = 'post_meal_threshold';

  /// `true` = lokální hodnota ještě NEBYLA potvrzena serverem.
  static const String postMealThresholdPendingKey =
      'post_meal_threshold_pending';

  static const double defaultPostMealThreshold = 10.0;

  static bool isPostMealThresholdPending(SharedPreferences prefs) =>
      prefs.getBool(postMealThresholdPendingKey) ?? false;

  /// Uloží práh lokálně JAKO NEODESLANÝ a zkusí ho poslat přes [put]
  /// (`PUT /api/v1/profile`). Vrací `true`, když server zápis potvrdil.
  ///
  /// Příznak se zapisuje PŘED síťovým voláním — pád appky uprostřed tak
  /// hodnotu neztratí. Při selhání příznak zůstane a hodnotu dorovná
  /// [flushPendingPostMealThreshold]. Nikdy nehází.
  static Future<bool> pushPostMealThreshold(
    SharedPreferences prefs,
    double value,
    Future<void> Function(Map<String, dynamic> fields) put,
  ) async {
    await prefs.setDouble(postMealThresholdKey, value);
    await prefs.setBool(postMealThresholdPendingKey, true);
    return _sendPostMealThreshold(prefs, value, put);
  }

  /// Retry: je-li práh neodeslaný, pošli lokální hodnotu znovu. Vrací `true`
  /// jen tehdy, když se něco odeslalo a server to potvrdil. Nikdy nehází.
  static Future<bool> flushPendingPostMealThreshold(
    SharedPreferences prefs,
    Future<void> Function(Map<String, dynamic> fields) put,
  ) async {
    if (!isPostMealThresholdPending(prefs)) return false;
    final value = prefs.getDouble(postMealThresholdKey);
    if (value == null) {
      // Příznak bez hodnoty nemá co poslat — uklidit.
      await prefs.remove(postMealThresholdPendingKey);
      return false;
    }
    return _sendPostMealThreshold(prefs, value, put);
  }

  static Future<bool> _sendPostMealThreshold(
    SharedPreferences prefs,
    double value,
    Future<void> Function(Map<String, dynamic> fields) put,
  ) async {
    try {
      await put(<String, dynamic>{'post_meal_threshold': value});
    } catch (e) {
      debugPrint('[UserSettings] post_meal_threshold PUT selhal → čeká: $e');
      return false;
    }
    // Příznak se smí shodit JEN když mezitím uživatel nezvolil jinou hodnotu
    // (jinak by novější hodnota zůstala neodeslaná bez příznaku).
    final current = prefs.getDouble(postMealThresholdKey);
    if (current != null && (current - value).abs() < 1e-9) {
      await prefs.remove(postMealThresholdPendingKey);
    }
    return true;
  }

  /// Který práh ukázat po načtení obrazovky.
  ///
  ///  * neodeslaná lokální hodnota → VYHRÁVÁ (je novější než serverová),
  ///  * jinak serverová (změna z jiného zařízení se propíše dolů),
  ///  * bez serveru lokální cache, jinak výchozí 10,0.
  static double resolvePostMealThreshold(
    SharedPreferences prefs, {
    double? serverValue,
  }) {
    final local = prefs.getDouble(postMealThresholdKey);
    if (isPostMealThresholdPending(prefs) && local != null) return local;
    return serverValue ?? local ?? defaultPostMealThreshold;
  }

  // --- Last sync error (for debug screen) ---

  Future<String> getLastSyncError() async {
    return await _safeRead(_lastSyncErrorKey) ?? '';
  }

  Future<void> setLastSyncError(String error) async {
    await _storage.write(key: _lastSyncErrorKey, value: error);
  }

  // --- O-02: split sync outcome timestamps ---
  // `getLastSyncTimestamp` (výše) = poslední PLNÝ úspěch. Tyto dva jsou navíc
  // pro diagnostiku „poslední pokus" a „poslední částečný úspěch".

  Future<DateTime?> getLastSyncAttempt() async {
    final raw = await _safeRead(_lastSyncAttemptKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastSyncAttempt(DateTime value) async {
    await _storage.write(
      key: _lastSyncAttemptKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  Future<DateTime?> getLastPartialSync() async {
    final raw = await _safeRead(_lastPartialSyncKey);
    return raw != null ? DateTime.tryParse(raw) : null;
  }

  Future<void> setLastPartialSync(DateTime value) async {
    await _storage.write(
      key: _lastPartialSyncKey,
      value: value.toUtc().toIso8601String(),
    );
  }

  // --- Libre 3 sensor data (for BLE key derivation) ---

  Future<void> setLibre3SensorUid(String uidHex) async {
    await _storage.write(key: _libre3SensorUidKey, value: uidHex);
  }

  Future<String?> getLibre3SensorUid() async {
    return _safeRead(_libre3SensorUidKey);
  }

  Future<void> setLibre3PatchInfo(String patchInfoHex) async {
    await _storage.write(key: _libre3PatchInfoKey, value: patchInfoHex);
  }

  Future<String?> getLibre3PatchInfo() async {
    return _safeRead(_libre3PatchInfoKey);
  }

  // --- M39+M44: Libre 3 accountId + blePIN persistence ---

  /// Get or generate accountId for EU Libre 3 NFC 0xA0/0xA8 command.
  ///
  /// M44: If manually set (from Libre app UUID → FNV-32 hash), returns that.
  /// Otherwise generates random uint32 as fallback.
  Future<int> getOrCreateLibre3AccountId() async {
    final stored = await _safeRead(_libre3AccountIdKey);
    if (stored != null) {
      return int.parse(stored);
    }
    // Generate random uint32 as fallback
    final random = DateTime.now().microsecondsSinceEpoch & 0xFFFFFFFF;
    await _storage.write(key: _libre3AccountIdKey, value: random.toString());
    return random;
  }

  Future<int?> getLibre3AccountId() async {
    final stored = await _safeRead(_libre3AccountIdKey);
    return stored != null ? int.parse(stored) : null;
  }

  /// M44: Manually set accountId (e.g. 892581877 = FNV-32 hash of Libre app UUID).
  Future<void> setLibre3AccountId(int accountId) async {
    await _storage.write(
      key: _libre3AccountIdKey,
      value: accountId.toString(),
    );
  }

  /// Store blePIN (hex string) obtained from NFC 0xA0 command.
  Future<void> setLibre3BlePin(String blePinHex) async {
    await _storage.write(key: _libre3BlePinKey, value: blePinHex);
  }

  Future<String?> getLibre3BlePin() async {
    return _safeRead(_libre3BlePinKey);
  }

  /// Store BLE address obtained from NFC 0xA0 command.
  Future<void> setLibre3BleAddress(String bleAddress) async {
    await _storage.write(key: _libre3BleAddressKey, value: bleAddress);
  }

  Future<String?> getLibre3BleAddress() async {
    return _safeRead(_libre3BleAddressKey);
  }

  // --- M116: Libre 2 Plus sensor data ---

  Future<void> setLibre2PlusSensorUid(String uidHex) async {
    await _storage.write(key: _libre2PlusSensorUidKey, value: uidHex);
  }

  Future<String?> getLibre2PlusSensorUid() async {
    return _safeRead(_libre2PlusSensorUidKey);
  }

  Future<void> setLibre2PlusPatchInfo(String patchInfoHex) async {
    await _storage.write(key: _libre2PlusPatchInfoKey, value: patchInfoHex);
  }

  Future<String?> getLibre2PlusPatchInfo() async {
    return _safeRead(_libre2PlusPatchInfoKey);
  }

  Future<void> setLibre2PlusBleAddress(String bleAddress) async {
    await _storage.write(key: _libre2PlusBleAddressKey, value: bleAddress);
  }

  Future<String?> getLibre2PlusBleAddress() async {
    return _safeRead(_libre2PlusBleAddressKey);
  }

  // --- M27: Pen configurations (insulin type per pen serial) ---

  // M3-003 Vlna D (2026-07-30): hooky pro SERVEROVOU ZÁLOHU konfigurace per.
  // `pen_configs` (vč. stavu náplně) žije jen v secure storage, která se
  // NEPŘENÁŠÍ na nový telefon → `PenConfigSyncService` si sem zaregistruje
  // callbacky a po každé změně pushne stav na server.
  //
  // ⚠️ Záměrně statické a volitelné: `UserSettingsService` nesmí mít síťovou
  // závislost (běží i v background isolatu, kde GetIt nemusí být naplněný).
  // null = nikdo neposlouchá → chování je bit-identické s dřívějším stavem.
  // Volání je fire-and-forget v try/catch — chyba syncu NIKDY nesmí shodit
  // lokální zápis (NFC odečet náplně má absolutní prioritu).
  static void Function()? onPenConfigsChanged;
  static void Function(String penId)? onPenConfigRemoved;

  Future<List<PenConfig>> getPenConfigs() async {
    final raw = await _safeRead(_penConfigsKey);
    if (raw == null || raw.isEmpty) return [];
    try {
      final list = jsonDecode(raw) as List<dynamic>;
      return list
          .map((e) => PenConfig.fromJson(e as Map<String, dynamic>))
          .toList();
    } catch (_) {
      return [];
    }
  }

  Future<void> setPenConfigs(List<PenConfig> configs) async {
    final json = jsonEncode(configs.map((c) => c.toJson()).toList());
    await _storage.write(key: _penConfigsKey, value: json);
    // M3-003 Vlna D: zapiš NEJDŘÍV lokálně (kanonicky), pak teprve ohlas změnu
    // k záloze na server. Nikdy nehází.
    try {
      onPenConfigsChanged?.call();
    } catch (e) {
      debugPrint('[UserSettings] pen configs sync hook failed: $e');
    }
  }

  Future<void> addPenConfig(PenConfig config) async {
    final configs = await getPenConfigs();
    // Replace if pen ID already exists
    configs.removeWhere((c) => c.penId == config.penId);
    configs.add(config);
    await setPenConfigs(configs);
  }

  Future<void> removePenConfig(String penId) async {
    final configs = await getPenConfigs();
    configs.removeWhere((c) => c.penId == penId);
    await setPenConfigs(configs);
    // 💉 PROSTŘIK-AUTO: smazané pero si nastavení prostřiku NEnechává — po
    // novém přidání pera je pravidlo zase vypnuté (výchozí stav, rozhodnutí
    // majitele). Chyba úklidu nesmí shodit smazání pera.
    try {
      await removePenAutoPrimeSettings(penId);
    } catch (e) {
      debugPrint('[UserSettings] pen auto-prime cleanup failed: $e');
    }
    // M3-003 Vlna D: push (upsert) server NEMAŽE, takže smazání musí jít zvlášť
    // jako tombstone — jinak by se pero vrátilo při obnově na novém telefonu.
    try {
      onPenConfigRemoved?.call(penId);
    } catch (e) {
      debugPrint('[UserSettings] pen remove sync hook failed: $e');
    }
  }

  // ── NFC-SPEED 2026-07: per-pen dose watermarks (incremental NFC read) ──────
  // The NovoPen NFC driver passes this map to the native scanner; nvplib's
  // stopCondition then aborts the pen's PHD segment transfer once it reaches
  // doses at/below the watermark (stream is newest-first), so an old/full pen
  // no longer re-streams its whole ~3-month log on every scan. Missing serial =
  // full read. See NovoPenPlugin.kt + novopen6_nfc_driver.dart.

  /// Returns { penSerial : epochMs } for every pen with a stored watermark.
  Future<Map<String, int>> getPenDoseWatermarks() async {
    final raw = await _safeRead(_penDoseWatermarksKey);
    if (raw == null || raw.isEmpty) return {};
    try {
      final map = jsonDecode(raw) as Map<String, dynamic>;
      final result = <String, int>{};
      map.forEach((serial, value) {
        final ms = value is int ? value : int.tryParse('$value');
        if (ms != null) result[serial] = ms;
      });
      return result;
    } catch (_) {
      return {};
    }
  }

  /// Advance the watermark for [serial] to [doseTsMs] (epoch millis). MONOTONIC —
  /// never moves backward, so clock jitter in the pen's reconstructed absolute
  /// dose timestamps between scans can't re-open (or, worse, skip) already
  /// imported history. MUST be called only AFTER the scanned doses were
  /// successfully inserted locally (advancing before insert could skip doses if
  /// the insert failed). Unknown pens (wizard flow) do not write a watermark.
  Future<void> setPenDoseWatermark(String serial, int doseTsMs) async {
    if (serial.isEmpty) return;
    final current = await getPenDoseWatermarks();
    final existing = current[serial] ?? 0;
    if (doseTsMs <= existing) return; // keep the newest — monotonic
    current[serial] = doseTsMs;
    await _storage.write(
      key: _penDoseWatermarksKey,
      value: jsonEncode(current),
    );
  }

  // ── AUD7-013: pending „dluh" odečtu z náplně (per-pero, jednotky) ──────────
  // Když odečet z náplně (onNfcDosesImported) selže přechodnou chybou, dávka je
  // už uložená (a při dalším skenu je duplikát → znovu se neodečte). Ukládáme
  // proto DLUŽNÉ jednotky per-pero a při příštím ÚSPĚŠNÉM skenu je doočteme.
  // Idempotence: dluh přičítáme jen při chybě, nulujeme jen při úspěchu.

  /// { penSerial : dlužné jednotky } pro všechna pera s nenulovým dluhem.
  Future<Map<String, double>> getPenPendingDeducts() async {
    final raw = await _safeRead(_penPendingDeductKey);
    if (raw == null || raw.isEmpty) return {};
    try {
      final map = jsonDecode(raw) as Map<String, dynamic>;
      final result = <String, double>{};
      map.forEach((serial, value) {
        final u = value is num ? value.toDouble() : double.tryParse('$value');
        if (u != null && u > 0) result[serial] = u;
      });
      return result;
    } catch (_) {
      return {};
    }
  }

  /// Dlužné jednotky pro [serial] (0, když žádný dluh).
  Future<double> getPenPendingDeduct(String serial) async {
    if (serial.isEmpty) return 0;
    final all = await getPenPendingDeducts();
    return all[serial] ?? 0;
  }

  /// Nastav dlužné jednotky pro [serial] (<=0 dluh smaže).
  Future<void> setPenPendingDeduct(String serial, double units) async {
    if (serial.isEmpty) return;
    final current = await getPenPendingDeducts();
    if (units <= 0) {
      current.remove(serial);
    } else {
      current[serial] = units;
    }
    await _storage.write(
      key: _penPendingDeductKey,
      value: jsonEncode(current),
    );
  }

  /// Přičti [deltaUnits] k dluhu [serial] (po přechodné chybě odečtu).
  Future<void> addPenPendingDeduct(String serial, double deltaUnits) async {
    if (serial.isEmpty || deltaUnits <= 0) return;
    final cur = await getPenPendingDeduct(serial);
    await setPenPendingDeduct(serial, cur + deltaUnits);
  }

  // ── 💉 PROSTŘIK-AUTO (29. 9. 2026): automatické rozpoznání prostřiku ──────
  // Nastavení per pero (klíč = sériové číslo pera ze skenu NFC) a značky
  // dávek, které pravidlo označilo / uživatel vrátil. Vše lokální (viz
  // `pen_auto_prime_settings.dart`). ⛔ Výchozí stav každého pera = VYPNUTO.

  /// { penSerial : nastavení } pro všechna pera s uloženým nastavením.
  Future<Map<String, PenAutoPrimeSettings>> getAllPenAutoPrimeSettings() async {
    final raw = await _safeRead(_penAutoPrimeKey);
    if (raw == null || raw.isEmpty) return {};
    try {
      final map = jsonDecode(raw) as Map<String, dynamic>;
      final result = <String, PenAutoPrimeSettings>{};
      map.forEach((serial, value) {
        if (serial.isEmpty || value is! Map) return;
        result[serial] =
            PenAutoPrimeSettings.fromJson(Map<String, dynamic>.from(value));
      });
      return result;
    } catch (_) {
      // Poškozený záznam ⇒ všechna pera vypnutá (bezpečný směr = dnešek).
      return {};
    }
  }

  /// Nastavení prostřiku pro pero [serial]; neuložené ⇒ [PenAutoPrimeSettings.off].
  Future<PenAutoPrimeSettings> getPenAutoPrimeSettings(String serial) async {
    if (serial.isEmpty) return PenAutoPrimeSettings.off;
    final all = await getAllPenAutoPrimeSettings();
    return all[serial] ?? PenAutoPrimeSettings.off;
  }

  /// Ulož nastavení prostřiku pro pero [serial] (hodnoty se srovnají do mezí).
  Future<void> setPenAutoPrimeSettings(
    String serial,
    PenAutoPrimeSettings settings,
  ) async {
    if (serial.isEmpty) return;
    final current = await getAllPenAutoPrimeSettings();
    current[serial] = settings.normalized();
    await _storage.write(
      key: _penAutoPrimeKey,
      value: jsonEncode(
        current.map((k, v) => MapEntry(k, v.toJson())),
      ),
    );
  }

  /// Zapomeň nastavení prostřiku pera [serial] (smazané pero). Zapisuje jen
  /// když pero nějaké nastavení mělo.
  Future<void> removePenAutoPrimeSettings(String serial) async {
    if (serial.isEmpty) return;
    final current = await getAllPenAutoPrimeSettings();
    if (current.remove(serial) == null) return;
    await _storage.write(
      key: _penAutoPrimeKey,
      value: jsonEncode(
        current.map((k, v) => MapEntry(k, v.toJson())),
      ),
    );
  }

  /// { localUuid dávky : [PenAutoPrimeMark.auto] | [PenAutoPrimeMark.reverted] }.
  Future<Map<String, String>> getPenAutoPrimeMarks() async {
    final raw = await _safeRead(_penAutoPrimeMarksKey);
    if (raw == null || raw.isEmpty) return {};
    try {
      final map = jsonDecode(raw) as Map<String, dynamic>;
      final result = <String, String>{};
      map.forEach((uuid, value) {
        if (uuid.isNotEmpty && value is String) result[uuid] = value;
      });
      return result;
    } catch (_) {
      return {};
    }
  }

  /// Nastav značku dávky [localUuid]; `null` značku smaže. Nejvýš
  /// [PenAutoPrimeMark.maxEntries] značek (nejstarší se zahodí).
  Future<void> setPenAutoPrimeMark(String localUuid, String? state) async {
    if (localUuid.isEmpty) return;
    final current = await getPenAutoPrimeMarks();
    current.remove(localUuid); // ⇒ nově zapsaná jde na konec (nejnovější)
    if (state != null) current[localUuid] = state;
    while (current.length > PenAutoPrimeMark.maxEntries) {
      current.remove(current.keys.first);
    }
    await _storage.write(
      key: _penAutoPrimeMarksKey,
      value: jsonEncode(current),
    );
  }

  // ── M83: LibreLinkUp API credentials ──────────────────────

  Future<String?> getLluEmail() => _safeRead(_lluEmailKey);

  Future<void> setLluEmail(String email) =>
      _storage.write(key: _lluEmailKey, value: email);

  /// Password stored in secure storage (never logged!).
  Future<String?> getLluPassword() => _safeRead(_lluPasswordKey);

  Future<void> setLluPassword(String password) =>
      _storage.write(key: _lluPasswordKey, value: password);

  /// Connection mode: 'auto', 'ble', 'libreApi'.
  Future<String> getConnectionMode() async {
    final raw = await _safeRead(_connectionModeKey);
    return raw ?? 'auto';
  }

  Future<void> setConnectionMode(String mode) =>
      _storage.write(key: _connectionModeKey, value: mode);

  /// Clear LLU credentials on logout.
  Future<void> clearLluCredentials() async {
    await _storage.delete(key: _lluEmailKey);
    await _storage.delete(key: _lluPasswordKey);
  }

  // ── Dexcom Share API credentials (2026-07) ─────────────────
  // Mirror LLU: creds v secure storage; heslo se NIKDY neloguje.

  Future<String?> getDexcomUsername() => _safeRead(_dexcomUsernameKey);

  Future<void> setDexcomUsername(String username) =>
      _storage.write(key: _dexcomUsernameKey, value: username);

  /// Heslo v secure storage (NIKDY neloguj!).
  Future<String?> getDexcomPassword() => _safeRead(_dexcomPasswordKey);

  Future<void> setDexcomPassword(String password) =>
      _storage.write(key: _dexcomPasswordKey, value: password);

  /// Region Dexcom Share: 'ous' (EU/mimo USA, default) | 'us' | 'jp'.
  Future<String> getDexcomRegion() async =>
      (await _safeRead(_dexcomRegionKey)) ?? 'ous';

  Future<void> setDexcomRegion(String region) =>
      _storage.write(key: _dexcomRegionKey, value: region);

  /// Přepínač „Dexcom připojen" — gate pro lifecycle start pollingu.
  Future<bool> isDexcomConnected() async =>
      (await _safeRead(_dexcomConnectedKey)) == 'true';

  Future<void> setDexcomConnected(bool connected) => _storage.write(
        key: _dexcomConnectedKey,
        value: connected ? 'true' : 'false',
      );

  /// Smaže Dexcom creds + shodí connected flag (disconnect).
  Future<void> clearDexcomCredentials() async {
    await _storage.delete(key: _dexcomUsernameKey);
    await _storage.delete(key: _dexcomPasswordKey);
    await _storage.delete(key: _dexcomRegionKey);
    await _storage.write(key: _dexcomConnectedKey, value: 'false');
  }

  // ── C3: CGM křivka — vyhlazování (default ON) ──
  Future<bool> isCgmSmoothingEnabled() async {
    final raw = await _safeRead(_cgmSmoothingEnabledKey);
    return raw != 'false'; // default: ON
  }

  Future<void> setCgmSmoothingEnabled(bool value) async {
    await _storage.write(
      key: _cgmSmoothingEnabledKey,
      value: value.toString(),
    );
  }

  // ── T2-A (O2 A / O3 A): rozvržení přehledu + Garmin sloty ──
  // Jen lokálně, surový JSON (`DashboardLayoutStore` si ho čte / píše).
  // ⭐ Veřejné konstanty kvůli `AccountSwitchCleanup.trezorOsobni`.
  static const String dashboardLayoutKey = 'dashboard_layout_v1';
  static const String dashboardGarminSlotsKey = 'dashboard_garmin_slots_v1';

  /// `null` = nic uloženo / nečitelné ⇒ výchozí (dnešní) rozvržení.
  Future<String?> getDashboardLayoutRaw() => _safeRead(dashboardLayoutKey);

  Future<void> setDashboardLayoutRaw(String value) async {
    await _storage.write(key: dashboardLayoutKey, value: value);
  }

  /// `null` = nic uloženo ⇒ výchozí 4 metriky (TF, Body Battery, stres, kroky).
  Future<String?> getDashboardGarminSlotsRaw() =>
      _safeRead(dashboardGarminSlotsKey);

  Future<void> setDashboardGarminSlotsRaw(String value) async {
    await _storage.write(key: dashboardGarminSlotsKey, value: value);
  }

  // ── AUDIT-FIX 2026-06 #4: jednorázová migrace starých klíčů prahů ──

  /// Překopíruje uživatelem nastavené hodnoty ze STARÝCH úložišť do
  /// KANONICKÝCH `notif_*` klíčů (SharedPreferences), které čte produkční
  /// evaluátor `BackgroundCgmService.checkGlucoseAlarm()`.
  ///
  /// Priorita (vyšší vyhrává):
  ///   low:     alarm_hypo_threshold (secure) → bgcgm_low_threshold → nechat
  ///   high:    alarm_hyper_threshold (secure) → glucose_target_high (secure,
  ///            „hyper hranice" z wizardu, např. uživatelových 7.8)
  ///            → bgcgm_high_threshold → nechat
  ///   rising:  alert_rising_threshold (secure, wizard/nastavení) → nechat
  ///   falling: alert_falling_threshold (secure, wizard/nastavení) → nechat
  ///
  /// Secure hodnoty mají přednost i před existujícím kanonickým klíčem,
  /// protože starý wizard zapisoval do notif_high_threshold natvrdo 10.0
  /// a uživatelovu volbu ignoroval (root cause „notifikuje od 10 místo 7.8").
  ///
  /// Běží jednou (flag [PrefKeys.thresholdsMigratedV1]); volá se ze
  /// `configureDependencies()` v injection.dart. Selhání migrace nesmí
  /// blokovat start aplikace — pak platí defaulty při čtení.
  Future<void> migrateLegacyThresholdKeys() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      if (prefs.getBool(PrefKeys.thresholdsMigratedV1) ?? false) return;

      // Sanity filtr: prahy jsou v mmol/L; hodnoty mimo rozsah (např.
      // glucose_target_high uložené v mg/dL = 140) NEmigrovat.
      double? parseMmol(String? raw) {
        if (raw == null) return null;
        final v = double.tryParse(raw);
        if (v == null || v < 2.0 || v > 30.0) return null;
        return v;
      }

      // LOW — explicitní alarm hodnota, jinak starý produkční klíč.
      final low = parseMmol(await _safeRead(_alarmHypoThresholdKey)) ??
          prefs.getDouble(PrefKeys.legacyBgcgmLowThreshold);
      if (low != null) {
        await prefs.setDouble(PrefKeys.notifLowThreshold, low);
      }

      // HIGH — explicitní alarm hodnota, jinak cílová horní mez z wizardu,
      // jinak starý produkční klíč.
      final high = parseMmol(await _safeRead(_alarmHyperThresholdKey)) ??
          parseMmol(await _safeRead(_glucoseTargetHighKey)) ??
          prefs.getDouble(PrefKeys.legacyBgcgmHighThreshold);
      if (high != null) {
        await prefs.setDouble(PrefKeys.notifHighThreshold, high);
      }

      // RISING / FALLING — hodnoty z wizardu/nastavení (secure) vyhrávají
      // nad starými produkčními defaulty (8.0/4.0), které je ignorovaly.
      final rising = parseMmol(await _safeRead(_alertRisingThresholdKey));
      if (rising != null) {
        await prefs.setDouble(PrefKeys.notifRisingThreshold, rising);
      }
      final falling = parseMmol(await _safeRead(_alertFallingThresholdKey));
      if (falling != null) {
        await prefs.setDouble(PrefKeys.notifFallingThreshold, falling);
      }

      await prefs.setBool(PrefKeys.thresholdsMigratedV1, true);
      debugPrint('[UserSettings] AUDIT-FIX #4: prahy zmigrovány na kanonické '
          'klíče (low=$low high=$high rising=$rising falling=$falling)');
    } catch (e) {
      debugPrint('[UserSettings] Migrace prahů selhala (nekritické): $e');
    }
  }
}
