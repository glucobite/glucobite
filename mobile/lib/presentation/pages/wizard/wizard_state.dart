import 'package:flutter/foundation.dart';

@immutable
class WizardState {
  const WizardState({
    this.currentStep = 0,
    this.language = 'cs',
    this.glucoseUnit = 'mmol/L',
    this.glucoseTargetLow = 3.8,
    this.glucoseTargetHigh = 7.8,
    this.penType = 'none',
    this.sensorType = 'none',
    this.alertRisingThreshold = 6.5,
    this.alertFallingThreshold = 4.5,
    this.isSaving = false,
    this.lluEmail = '',
    this.lluPassword = '',
    this.lluStatus = LluLoginStatus.notLoggedIn,
    this.lluError = '',
  });

  final int currentStep;
  final String language;
  final String glucoseUnit;
  final double glucoseTargetLow;
  final double glucoseTargetHigh;
  final String penType;
  final String sensorType;
  // 🗑️ 2026-09-17: haWebhookUrl / influxdbUrl / influxdbToken / nightscoutUrl
  // smazány spolu s krokem „Integrace" (wizard v1) — pole se ukládala a
  // ⛔ nikdo je nečetl. Viz
  // docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md
  final double alertRisingThreshold;
  final double alertFallingThreshold;
  final bool isSaving;

  // M88: LibreLinkUp wizard step
  final String lluEmail;
  final String lluPassword;
  final LluLoginStatus lluStatus;
  final String lluError;

  /// 🗑️ 2026-09-17: 7 → 6. Zmizel krok „Integrace" (HA / InfluxDB / Nightscout).
  /// ⚠️ Tohle číslo MUSÍ sedět s počtem dětí v `PageView` ve `wizard_page.dart`
  /// — pohání tečky průběhu i `isLastStep`. 🪤 Kdo přidá/ubere krok a zapomene
  /// na tuhle konstantu, dostane wizard, který nejde dokončit (nebo tečku navíc).
  /// ⭐ Týká se POUZE wizardu v1; v2 si počet kroků drží ve `WizardController`.
  static const totalSteps = 6;

  /// Validation limits per ZADANI section 11, step 2.
  static const glucoseLowMin = 2.0;
  static const glucoseLowMax = 5.0;
  static const glucoseHighMin = 6.0;
  static const glucoseHighMax = 15.0;

  /// mg/dL equivalents for default range.
  /// ⚠️ V2a-OPRAVY: = převod POČÁTEČNÍHO stavu 3,8/7,8 výš, ⛔ NE
  /// „doporučené“ cíle. „Obnovit doporučené“ bere kanonickou dvojici
  /// `UserSettingsService.defaultGlucoseTarget*` (3,9/10,0) v obou jednotkách.
  static const defaultLowMgDl = 68.0;
  static const defaultHighMgDl = 140.0;
  static const mgDlLowMin = 36.0;
  static const mgDlLowMax = 90.0;
  static const mgDlHighMin = 108.0;
  static const mgDlHighMax = 270.0;

  bool get isFirstStep => currentStep == 0;
  bool get isLastStep => currentStep == totalSteps - 1;
  bool get canSkip => currentStep >= 1;

  WizardState copyWith({
    int? currentStep,
    String? language,
    String? glucoseUnit,
    double? glucoseTargetLow,
    double? glucoseTargetHigh,
    String? penType,
    String? sensorType,
    double? alertRisingThreshold,
    double? alertFallingThreshold,
    bool? isSaving,
    String? lluEmail,
    String? lluPassword,
    LluLoginStatus? lluStatus,
    String? lluError,
  }) {
    return WizardState(
      currentStep: currentStep ?? this.currentStep,
      language: language ?? this.language,
      glucoseUnit: glucoseUnit ?? this.glucoseUnit,
      glucoseTargetLow: glucoseTargetLow ?? this.glucoseTargetLow,
      glucoseTargetHigh: glucoseTargetHigh ?? this.glucoseTargetHigh,
      penType: penType ?? this.penType,
      sensorType: sensorType ?? this.sensorType,
      alertRisingThreshold: alertRisingThreshold ?? this.alertRisingThreshold,
      alertFallingThreshold: alertFallingThreshold ?? this.alertFallingThreshold,
      isSaving: isSaving ?? this.isSaving,
      lluEmail: lluEmail ?? this.lluEmail,
      lluPassword: lluPassword ?? this.lluPassword,
      lluStatus: lluStatus ?? this.lluStatus,
      lluError: lluError ?? this.lluError,
    );
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is WizardState &&
          runtimeType == other.runtimeType &&
          currentStep == other.currentStep &&
          language == other.language &&
          glucoseUnit == other.glucoseUnit &&
          glucoseTargetLow == other.glucoseTargetLow &&
          glucoseTargetHigh == other.glucoseTargetHigh &&
          penType == other.penType &&
          sensorType == other.sensorType &&
          alertRisingThreshold == other.alertRisingThreshold &&
          alertFallingThreshold == other.alertFallingThreshold &&
          isSaving == other.isSaving &&
          lluEmail == other.lluEmail &&
          lluPassword == other.lluPassword &&
          lluStatus == other.lluStatus &&
          lluError == other.lluError;

  @override
  int get hashCode => Object.hash(
        currentStep,
        language,
        glucoseUnit,
        glucoseTargetLow,
        glucoseTargetHigh,
        penType,
        sensorType,
        alertRisingThreshold,
        alertFallingThreshold,
        isSaving,
        lluEmail,
        lluPassword,
        lluStatus,
        lluError,
      );
}

/// M88: LLU login status for wizard step.
enum LluLoginStatus { notLoggedIn, loggingIn, loggedIn, error }
