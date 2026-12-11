// GlucoBite Open - VEREJNA NAHRADA souboru mobile/lib/core/drivers/sensor_registry.dart
// (tools/export/nahrady-core.toml). Bez primeho ovladace Libre NFC / BLE.
import 'package:mobile/core/config/app_config.dart';
import 'package:mobile/core/drivers/cgm_sensor_driver.dart';
import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/core/drivers/mock_cgm_driver.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/permission_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';

/// M65: Factory for CGM sensor drivers.
class SensorRegistry {
  static CgmSensorDriver getDriver({
    required SensorType type,
    required MockCgmService mockCgmService,
    required GlucoseReadingDao glucoseReadingDao,
    required PermissionService permissionService,
    required UserSettingsService settingsService,
  }) {
    if (AppConfig.mockCgm) {
      return MockCgmDriver(
        cgmService: mockCgmService,
        dao: glucoseReadingDao,
      );
    }

    // Resolve legacy aliases
    final canonical = type.canonical;

    switch (canonical) {
      // Verejna verze (GlucoBite Open): primy ovladac Libre pres NFC / BLE
      // v exportu NENI (rozhodnuti 4. 11. 2026). Libre se cte pres cloud
      // LibreLinkUp; tady proto Libre padne do vychoziho (mock) ovladace.

      // Dexcom types — not yet implemented
      case SensorType.dexcomG6:
      case SensorType.dexcomG7:
      case SensorType.dexcomOnePlus:
        // TODO(future): DexcomBleDriver
        return MockCgmDriver(
          cgmService: mockCgmService,
          dao: glucoseReadingDao,
        );

      default:
        return MockCgmDriver(
          cgmService: mockCgmService,
          dao: glucoseReadingDao,
        );
    }
  }
}

/// M65: Factory for insulin pen drivers.
class PenRegistry {
  static InsulinPenDriver getDriver({
    required PenType type,
  }) {
    switch (type) {
      case PenType.novoPen6:
        return NovoPen6Driver();
      case PenType.novoPenEchoPlus:
        return NovoPenEchoPlusDriver();
      default:
        return NovoPen6Driver(); // default
    }
  }
}
