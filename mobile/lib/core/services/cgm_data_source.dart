import 'dart:async';

import 'package:mobile/core/services/mock_cgm_service.dart';

/// M83: Connection mode for CGM data.
///
/// AUTO: try BLE first, fallback to LibreLinkUp API.
/// ble: BLE only (direct sensor connection).
/// libreApi: LibreLinkUp cloud API only.
enum ConnectionMode {
  /// AUTO: try BLE → fallback to LibreLinkUp API.
  auto,

  /// BLE only — direct Bluetooth sensor connection.
  ble,

  /// LibreLinkUp API only — cloud data.
  libreApi,
}

/// M83: CGM data source type.
enum CgmSourceType {
  /// BLE GATT notifications from sensor.
  ble,

  /// LibreLinkUp cloud API.
  libreApi,

  /// NFC scan (one-shot, not continuous).
  nfc,

  /// Mock data for development.
  mock,
}

/// M83: CGM data source manager.
///
/// Orchestrates BLE and LibreLinkUp API as glucose data sources.
/// Supports AUTO mode (BLE with API fallback), BLE-only, and API-only.
///
/// Provides validation when both sources are active (diff comparison).
class CgmManager {
  CgmManager({
    this.mode = ConnectionMode.auto,
  });

  /// Current connection mode.
  final ConnectionMode mode;

  /// Which source is currently active.
  CgmSourceType? activeSourceType;

  /// Last BLE glucose reading (for validation).
  GlucoseReading? lastBleReading;

  /// Last API glucose reading (for validation).
  GlucoseReading? lastApiReading;

  final _glucoseController = StreamController<CgmReading>.broadcast();

  /// Stream of CGM readings (from whichever source is active).
  Stream<CgmReading> get glucoseStream => _glucoseController.stream;

  /// Add a reading from a specific source.
  void addReading(GlucoseReading reading, CgmSourceType source) {
    if (source == CgmSourceType.ble) {
      lastBleReading = reading;
    } else if (source == CgmSourceType.libreApi) {
      lastApiReading = reading;
    }

    activeSourceType = source;
    _glucoseController.add(CgmReading(
      reading: reading,
      source: source,
    ),);
  }

  /// Get validation result (BLE vs API comparison).
  ///
  /// Returns null if both sources don't have recent readings.
  GlucoseValidation? get validation {
    if (lastBleReading == null || lastApiReading == null) return null;

    // Only compare if readings are within 5 minutes of each other
    final timeDiff = lastBleReading!.timestamp
        .difference(lastApiReading!.timestamp)
        .abs();
    if (timeDiff > const Duration(minutes: 5)) return null;

    final diff = (lastBleReading!.value - lastApiReading!.value).abs();
    final avg = (lastBleReading!.value + lastApiReading!.value) / 2;
    final diffPercent = avg > 0 ? (diff / avg * 100) : 0.0;

    return GlucoseValidation(
      bleValue: lastBleReading!.value,
      apiValue: lastApiReading!.value,
      diff: diff,
      diffPercent: diffPercent,
      isValid: diff < 0.5, // threshold: 0.5 mmol/L
      bleTimestamp: lastBleReading!.timestamp,
      apiTimestamp: lastApiReading!.timestamp,
    );
  }

  /// Release resources.
  void dispose() {
    _glucoseController.close();
  }
}

/// A glucose reading tagged with its source.
class CgmReading {
  const CgmReading({
    required this.reading,
    required this.source,
  });

  final GlucoseReading reading;
  final CgmSourceType source;
}

/// Validation result comparing BLE vs API glucose readings.
class GlucoseValidation {
  const GlucoseValidation({
    required this.bleValue,
    required this.apiValue,
    required this.diff,
    required this.diffPercent,
    required this.isValid,
    required this.bleTimestamp,
    required this.apiTimestamp,
  });

  /// BLE glucose value in mmol/L.
  final double bleValue;

  /// API glucose value in mmol/L.
  final double apiValue;

  /// Absolute difference in mmol/L.
  final double diff;

  /// Percentage difference.
  final double diffPercent;

  /// Whether the difference is within acceptable threshold (< 0.5 mmol/L).
  final bool isValid;

  final DateTime bleTimestamp;
  final DateTime apiTimestamp;
}
