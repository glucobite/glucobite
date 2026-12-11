import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';

/// Expirace senzoru hlášená LibreLinkUpem — musí sedět se zbytkem appky.
///
/// ⚠️ PROČ TENHLE SOUBOR: `LluSensorInfo.expiresAt` měl životnost natvrdo
/// 14 dní „pro všechny Libre senzory". Detail Libre tak u **Libre 2 Plus
/// (15 dní)** ukazoval expiraci o CELÝ DEN dřív než karta životnosti senzoru
/// na dashboardu — dvě obrazovky, dvě různá čísla o témž senzoru.
/// Teď se délka bere z [SensorSessionService.defaultDurationDays].
void main() {
  LluSensorInfo info(int productType) => LluSensorInfo(
        serialNumber: 'SN-1',
        activatedAt: DateTime(2026, 8, 1, 9, 15),
        lifetimeDays: 60, // surové `w` z API — schválně nesmysl, nesmí se použít
        productType: productType,
      );

  test('Libre 2 Plus (pt=3) = 15 dní, ne 14', () {
    expect(info(3).sensorTypeKey, 'libre2plus');
    expect(info(3).modelLifetimeDays, 15);
    expect(info(3).expiresAt, DateTime(2026, 8, 16, 9, 15));
  });

  test('Libre 3 (pt=4) = 14 dní', () {
    expect(info(4).modelLifetimeDays, 14);
    expect(info(4).expiresAt, DateTime(2026, 8, 15, 9, 15));
  });

  test('neznámý productType padá na KRATŠÍ životnost (14), ne na delší', () {
    // Podstřelený odhad pošle člověka měnit o den dřív; přestřelený ho nechá
    // bez senzoru. Fail-safe směr je jasný.
    expect(info(99).modelLifetimeDays, 14);
  });

  test('surové pole `w` se do životnosti NEPROMÍTNE (je to warm-up v minutách)',
      () {
    expect(info(3).lifetimeDays, 60);
    expect(info(3).modelLifetimeDays, isNot(60));
  });

  test('shoda s katalogem, ze kterého počítá karta životnosti', () {
    for (final pt in const [3, 4, 99]) {
      expect(
        info(pt).modelLifetimeDays,
        SensorSessionService.defaultDurationFor(info(pt).sensorTypeKey),
      );
    }
  });

  test('bez času aktivace nevrací expiraci (žádné falešné datum)', () {
    const noActivation = LluSensorInfo(serialNumber: 'SN-1', productType: 3);
    expect(noActivation.expiresAt, isNull);
    expect(noActivation.remaining, isNull);
  });
}
