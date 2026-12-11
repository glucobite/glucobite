import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:permission_handler/permission_handler.dart';

/// Service for requesting BLE and NFC runtime permissions on Android.
///
/// On Android 12+ (API 31), BLUETOOTH_SCAN and BLUETOOTH_CONNECT are
/// runtime permissions. NFC does not require runtime permission (manifest only).
/// On older Android, ACCESS_FINE_LOCATION is needed for BLE scanning.
class PermissionService {
  /// Request BLE scanning permissions.
  ///
  /// Returns true if all required BLE permissions are granted.
  Future<bool> requestBluetoothPermissions() async {
    if (!Platform.isAndroid) return false;

    final statuses = await [
      Permission.bluetoothScan,
      Permission.bluetoothConnect,
      Permission.locationWhenInUse,
    ].request();

    final allGranted = statuses.values.every(
      (s) => s.isGranted || s.isLimited,
    );

    if (!allGranted) {
      debugPrint(
        '[PermissionService] BLE permissions not fully granted: $statuses',
      );
    }

    return allGranted;
  }

  /// Check if BLE permissions are already granted.
  Future<bool> hasBluetoothPermissions() async {
    if (!Platform.isAndroid) return false;

    final scan = await Permission.bluetoothScan.isGranted;
    final connect = await Permission.bluetoothConnect.isGranted;
    return scan && connect;
  }

  /// Check if NFC is available on this device.
  ///
  /// NFC does not require runtime permissions on Android —
  /// the manifest permission is sufficient.
  Future<bool> isNfcAvailable() async {
    // NFC availability is checked via nfc_manager directly,
    // no runtime permission needed. This is a convenience wrapper.
    return Platform.isAndroid;
  }
}
