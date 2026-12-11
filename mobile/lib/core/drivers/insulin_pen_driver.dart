// 🩺 Balík P / O9: Echo Plus čte týž NFC driver jako NovoPen 6 (cyklický
// import je v Dartu v pořádku — novopen6_nfc_driver importuje tento soubor).
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';

/// M65: Insulin pen type enumeration.
///
/// Supported pen families:
/// - Novo Nordisk: NovoPen 6, NovoPen Echo Plus
/// - Mock: for development/testing
enum PenType {
  /// NovoPen 6 — NFC (ISO 15693, TI protocol)
  /// ✅ Verified on real hardware (M36)
  novoPen6,

  /// NovoPen Echo Plus — NFC (similar protocol to NovoPen 6)
  novoPenEchoPlus,

  /// Mock pen for testing
  mock,

  /// No pen selected
  none,

  // Legacy aliases
  /// @Deprecated('Use novoPen6 instead')
  novopen6,

  /// @Deprecated('Use specific pen type instead')
  other,
}

/// Extension methods for [PenType].
extension PenTypeExtension on PenType {
  /// Human-readable display name.
  String get displayName => switch (this) {
        PenType.novoPen6 => 'NovoPen 6',
        PenType.novoPenEchoPlus => 'NovoPen Echo Plus',
        PenType.mock => 'Mock Pen',
        PenType.none => 'Žádné pero',
        PenType.novopen6 => 'NovoPen 6 (legacy)',
        PenType.other => 'Jiné pero',
      };

  /// Whether this pen supports NFC scanning.
  bool get supportsNfc => switch (this) {
        PenType.novoPen6 || PenType.novopen6 => true,
        PenType.novoPenEchoPlus => true,
        _ => false,
      };

  /// Manufacturer name for display.
  String get manufacturer => switch (this) {
        PenType.novoPen6 || PenType.novoPenEchoPlus || PenType.novopen6 =>
          'Novo Nordisk',
        _ => '',
      };

  /// User-selectable pen types (excludes mock/none/legacy).
  static List<PenType> get selectableTypes => [
        PenType.novoPen6,
        PenType.novoPenEchoPlus,
      ];
}

/// A single insulin dose record from a pen.
class InsulinDose {
  final double amount; // units
  final String insulinType; // rapid|long|mixed
  final String insulinName;
  /// Immutable subtype snapshot captured from the pen config at scan time.
  final String? insulinSubtype;
  final DateTime timestamp;
  final String source; // novopen6|manual|mock
  final String? penSerial;
  final String idempotencyKey;
  final String? note;

  const InsulinDose({
    required this.amount,
    required this.insulinType,
    required this.insulinName,
    this.insulinSubtype,
    required this.timestamp,
    required this.source,
    this.penSerial,
    required this.idempotencyKey,
    this.note,
  });
}

/// Abstract interface for insulin pen drivers.
abstract class InsulinPenDriver {
  PenType get type;
  Future<List<InsulinDose>> readDoses();
}

/// STUB: NovoPen 6 driver — real NFC implemented in novopen6_nfc_driver.dart.
class NovoPen6Driver extends InsulinPenDriver {
  @override
  PenType get type => PenType.novoPen6;

  // ℹ️ M12: skutečné čtení NovoPen 6 přes NFC je HOTOVÉ v
  // `NovoPen6NfcDriver` (`novopen6_nfc_driver.dart`) a appka ho volá napřímo.
  // Tenhle pahýl zůstal jen kvůli `PenRegistry.getDriver` (v produkci ho
  // nikdo nevolá, jen testy přes Echo Plus) ⇒ nic nečte a hází
  // `UnimplementedError`. Kandidát na úklid (napojit na NFC driver nebo
  // odstranit spolu s `PenRegistry`).
  @override
  Future<List<InsulinDose>> readDoses() =>
      throw UnimplementedError('NovoPen6Driver: real NFC not implemented yet');
}

/// NovoPen Echo Plus driver.
///
/// 🩺 Balík P / O9 (29. 9. 2026): dřív mrtvý pahýl, který vracel `[]` (výběr
/// Echo Plus by „skenoval prázdno"). Echo Plus mluví stejným protokolem
/// (IEEE 11073 přes NFC) jako NovoPen 6, jen s krokem 0,5 U ⇒ čte se TÝMŽ NFC
/// driverem ([NovoPen6NfcDriver]); jednotky přicházejí v desetinách, takže
/// 1,5 U projde beze změny.
class NovoPenEchoPlusDriver extends InsulinPenDriver {
  NovoPenEchoPlusDriver({NovoPen6NfcDriver? nfc})
      : _nfc = nfc ?? NovoPen6NfcDriver();

  final NovoPen6NfcDriver _nfc;

  @override
  PenType get type => PenType.novoPenEchoPlus;

  @override
  Future<List<InsulinDose>> readDoses() => _nfc.readDoses();
}
