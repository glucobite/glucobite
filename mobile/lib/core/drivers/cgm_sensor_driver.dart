import 'dart:typed_data';

import 'package:mobile/core/services/mock_cgm_service.dart';

/// M65: CGM sensor type enumeration.
///
/// Supported sensor families:
/// - FreeStyle Libre: Libre 2 Plus (Gen2), Libre 3
/// - Dexcom: G6, G7, ONE+
/// - Mock: for development/testing
enum SensorType {
  /// FreeStyle Libre 2 Plus (Gen2) — NFC + BLE
  /// NFC protocol: ISO 15693, custom A1 subcommands, Feistel auth
  freestyleLibre2Plus,

  /// FreeStyle Libre 3 — NFC + BLE (different protocol from Libre 2 Plus!)
  /// NFC: 0xA0/0xA8 commands, ECDH P-256 handshake
  freestyleLibre3,

  /// Dexcom G6 — BLE only (no NFC)
  dexcomG6,

  /// Dexcom G7 — BLE only (no NFC)
  dexcomG7,

  /// Dexcom ONE+ — BLE only (no NFC)
  dexcomOnePlus,

  /// Mock sensor for testing
  mock,

  /// No sensor selected
  none,

  // Legacy aliases (kept for backward compat with existing code)
  /// @Deprecated('Use freestyleLibre3 instead')
  libre3,

  /// @Deprecated('Use freestyleLibre2Plus instead')
  libre2,
}

/// Extension methods for [SensorType].
extension SensorTypeExtension on SensorType {
  /// Human-readable display name.
  String get displayName => switch (this) {
        SensorType.freestyleLibre2Plus => 'FreeStyle Libre 2 Plus',
        SensorType.freestyleLibre3 => 'FreeStyle Libre 3',
        SensorType.dexcomG6 => 'Dexcom G6',
        SensorType.dexcomG7 => 'Dexcom G7',
        SensorType.dexcomOnePlus => 'Dexcom ONE+',
        SensorType.mock => 'Mock Sensor',
        SensorType.none => 'Žádný senzor',
        SensorType.libre3 => 'FreeStyle Libre 3 (legacy)',
        SensorType.libre2 => 'FreeStyle Libre 2 (legacy)',
      };

  /// Whether this sensor supports NFC activation/scanning.
  bool get supportsNfc => switch (this) {
        SensorType.freestyleLibre2Plus => true,
        SensorType.freestyleLibre3 => true,
        SensorType.libre3 => true,
        SensorType.libre2 => true,
        _ => false,
      };

  /// Whether this sensor supports BLE data streaming.
  bool get supportsBle => switch (this) {
        SensorType.none => false,
        SensorType.mock => false,
        _ => true,
      };

  /// Manufacturer name for display.
  String get manufacturer => switch (this) {
        SensorType.freestyleLibre2Plus ||
        SensorType.freestyleLibre3 ||
        SensorType.libre3 ||
        SensorType.libre2 =>
          'Abbott',
        SensorType.dexcomG6 ||
        SensorType.dexcomG7 ||
        SensorType.dexcomOnePlus =>
          'Dexcom',
        _ => '',
      };

  /// Canonical type (resolves legacy aliases).
  SensorType get canonical => switch (this) {
        SensorType.libre3 => SensorType.freestyleLibre3,
        SensorType.libre2 => SensorType.freestyleLibre2Plus,
        _ => this,
      };

  /// User-selectable sensor types (excludes legacy/mock/none).
  static List<SensorType> get selectableTypes => [
        SensorType.freestyleLibre2Plus,
        SensorType.freestyleLibre3,
        SensorType.dexcomG6,
        SensorType.dexcomG7,
        SensorType.dexcomOnePlus,
      ];
}

/// Abstract interface for CGM sensor drivers.
abstract class CgmSensorDriver {
  SensorType get type;
  Stream<GlucoseReading> get glucoseStream;
  Future<void> startScanning();
  Future<void> stopScanning();
  Future<bool> activateSensor(Uint8List nfcData);
}

/// M65: Result of NFC sensor activation.
class SensorActivationResult {
  final bool success;
  final String? bleMacAddress;
  final String? blePin;
  final String? sensorUid;
  final String? error;

  const SensorActivationResult({
    required this.success,
    this.bleMacAddress,
    this.blePin,
    this.sensorUid,
    this.error,
  });
}
