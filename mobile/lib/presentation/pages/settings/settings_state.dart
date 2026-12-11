import 'package:flutter/foundation.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';

@immutable
class SettingsState {
  const SettingsState({
    this.isLoading = true,
    this.language = 'cs',
    this.glucoseUnit = 'mmol/L',
    this.glucoseTargetLow = 3.8,
    this.glucoseTargetHigh = 7.8,
    this.cgmSmoothingEnabled = true,
    this.penType = 'none',
    this.sensorType = 'none',
    this.themeMode = 'system',
    this.biometricAuthEnabled = false,
    this.alarmHypoEnabled = true,
    this.alarmHypoThreshold = 3.9,
    this.alarmHyperEnabled = true,
    this.alarmHyperThreshold = 10.0,
    this.alarmRapidRiseEnabled = true,
    this.alarmRapidFallEnabled = true,
    this.alertRisingThreshold = 6.5,
    this.alertFallingThreshold = 4.5,
    this.defaultChartRangeHours = 3,
    this.notificationsEnabled = true,
    this.penConfigs = const [],
    this.connectionMode = 'auto',
    this.lluEmail = '',
    this.lluLoggedIn = false,
  });

  final bool isLoading;
  final String language;
  final String glucoseUnit;
  final double glucoseTargetLow;
  final double glucoseTargetHigh;
  final bool cgmSmoothingEnabled; // C3
  final String penType;
  final String sensorType;
  final String themeMode;
  final bool biometricAuthEnabled;
  final bool alarmHypoEnabled;
  final double alarmHypoThreshold;
  final bool alarmHyperEnabled;
  final double alarmHyperThreshold;
  final bool alarmRapidRiseEnabled;
  final bool alarmRapidFallEnabled;
  // 🗑️ 2026-09-17: haWebhookUrl / influxdbUrl / influxdbToken / nightscoutUrl
  // smazány — čtyři pole, která se ukládala a ⛔ nikdo je nečetl. Viz
  // docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md
  final double alertRisingThreshold;
  final double alertFallingThreshold;
  // 🗑️ B27.5 (M-094, 3. 10. 2026): rapidRiseRate / slowRiseRate smazány
  // (mrtvá nastavení, nic je nečetlo).
  final int defaultChartRangeHours;
  final bool notificationsEnabled;
  final List<PenConfig> penConfigs;

  // M88: CGM connection
  final String connectionMode; // 'auto', 'ble', 'libreApi'
  final String lluEmail;
  final bool lluLoggedIn;

  bool get isMmol => glucoseUnit == 'mmol/L';

  SettingsState copyWith({
    bool? isLoading,
    String? language,
    String? glucoseUnit,
    double? glucoseTargetLow,
    double? glucoseTargetHigh,
    bool? cgmSmoothingEnabled,
    String? penType,
    String? sensorType,
    String? themeMode,
    bool? biometricAuthEnabled,
    bool? alarmHypoEnabled,
    double? alarmHypoThreshold,
    bool? alarmHyperEnabled,
    double? alarmHyperThreshold,
    bool? alarmRapidRiseEnabled,
    bool? alarmRapidFallEnabled,
    double? alertRisingThreshold,
    double? alertFallingThreshold,
    int? defaultChartRangeHours,
    bool? notificationsEnabled,
    List<PenConfig>? penConfigs,
    String? connectionMode,
    String? lluEmail,
    bool? lluLoggedIn,
  }) {
    return SettingsState(
      isLoading: isLoading ?? this.isLoading,
      language: language ?? this.language,
      glucoseUnit: glucoseUnit ?? this.glucoseUnit,
      glucoseTargetLow: glucoseTargetLow ?? this.glucoseTargetLow,
      glucoseTargetHigh: glucoseTargetHigh ?? this.glucoseTargetHigh,
      cgmSmoothingEnabled: cgmSmoothingEnabled ?? this.cgmSmoothingEnabled,
      penType: penType ?? this.penType,
      sensorType: sensorType ?? this.sensorType,
      themeMode: themeMode ?? this.themeMode,
      biometricAuthEnabled: biometricAuthEnabled ?? this.biometricAuthEnabled,
      alarmHypoEnabled: alarmHypoEnabled ?? this.alarmHypoEnabled,
      alarmHypoThreshold: alarmHypoThreshold ?? this.alarmHypoThreshold,
      alarmHyperEnabled: alarmHyperEnabled ?? this.alarmHyperEnabled,
      alarmHyperThreshold: alarmHyperThreshold ?? this.alarmHyperThreshold,
      alarmRapidRiseEnabled:
          alarmRapidRiseEnabled ?? this.alarmRapidRiseEnabled,
      alarmRapidFallEnabled:
          alarmRapidFallEnabled ?? this.alarmRapidFallEnabled,
      alertRisingThreshold:
          alertRisingThreshold ?? this.alertRisingThreshold,
      alertFallingThreshold:
          alertFallingThreshold ?? this.alertFallingThreshold,
      defaultChartRangeHours:
          defaultChartRangeHours ?? this.defaultChartRangeHours,
      notificationsEnabled: notificationsEnabled ?? this.notificationsEnabled,
      penConfigs: penConfigs ?? this.penConfigs,
      connectionMode: connectionMode ?? this.connectionMode,
      lluEmail: lluEmail ?? this.lluEmail,
      lluLoggedIn: lluLoggedIn ?? this.lluLoggedIn,
    );
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is SettingsState &&
          runtimeType == other.runtimeType &&
          isLoading == other.isLoading &&
          language == other.language &&
          glucoseUnit == other.glucoseUnit &&
          glucoseTargetLow == other.glucoseTargetLow &&
          glucoseTargetHigh == other.glucoseTargetHigh &&
          cgmSmoothingEnabled == other.cgmSmoothingEnabled &&
          penType == other.penType &&
          sensorType == other.sensorType &&
          themeMode == other.themeMode &&
          biometricAuthEnabled == other.biometricAuthEnabled &&
          alarmHypoEnabled == other.alarmHypoEnabled &&
          alarmHypoThreshold == other.alarmHypoThreshold &&
          alarmHyperEnabled == other.alarmHyperEnabled &&
          alarmHyperThreshold == other.alarmHyperThreshold &&
          alarmRapidRiseEnabled == other.alarmRapidRiseEnabled &&
          alarmRapidFallEnabled == other.alarmRapidFallEnabled &&
          alertRisingThreshold == other.alertRisingThreshold &&
          alertFallingThreshold == other.alertFallingThreshold &&
          defaultChartRangeHours == other.defaultChartRangeHours &&
          notificationsEnabled == other.notificationsEnabled &&
          listEquals(penConfigs, other.penConfigs) &&
          connectionMode == other.connectionMode &&
          lluEmail == other.lluEmail &&
          lluLoggedIn == other.lluLoggedIn;

  @override
  int get hashCode => Object.hashAll([
        isLoading,
        language,
        glucoseUnit,
        glucoseTargetLow,
        glucoseTargetHigh,
        cgmSmoothingEnabled,
        penType,
        sensorType,
        themeMode,
        biometricAuthEnabled,
        alarmHypoEnabled,
        alarmHypoThreshold,
        alarmHyperEnabled,
        alarmHyperThreshold,
        alarmRapidRiseEnabled,
        alarmRapidFallEnabled,
        alertRisingThreshold,
        alertFallingThreshold,
        defaultChartRangeHours,
        notificationsEnabled,
        penConfigs,
        connectionMode,
        lluEmail,
        lluLoggedIn,
      ]);
}
