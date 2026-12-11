import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/libre_link_up_glucose_parser.dart';

void main() {
  group('LibreLinkUpGlucoseParser', () {
    test('mg/dL and mmol/L account payloads normalize identically', () {
      final mmolAccount = LibreLinkUpGlucoseParser.parse({
        'GlucoseUnits': 0,
        'Value': 5.0,
        // 18,0: jedna konstanta převodu (majitel 27. 10. 2026; dřív 90.091
        // = 5 × 18,0182). mmol účet s číselným mg/dL ⇒ mg/dL / 18,0.
        'ValueInMgPerDl': 90.0,
      });
      final mgdlAccount = LibreLinkUpGlucoseParser.parse({
        'GlucoseUnits': 1,
        'Value': 90.0,
        'ValueInMgPerDl': 90.0,
      });

      expect(mmolAccount, isNotNull);
      expect(mgdlAccount, isNotNull);
      expect(mmolAccount!.valueMmol, closeTo(5.0, 0.0001));
      expect(mgdlAccount!.valueMmol, closeTo(5.0, 0.0001));
    });

    test('requires explicit supported units and matching value field', () {
      expect(LibreLinkUpGlucoseParser.parse({'Value': 5.0}), isNull);
      expect(
        LibreLinkUpGlucoseParser.parse({'GlucoseUnits': 1, 'Value': 90}),
        isNull,
      );
      expect(
        LibreLinkUpGlucoseParser.parse({'GlucoseUnits': 9, 'Value': 5.0}),
        isNull,
      );
    });

    test('rejects non-finite and out-of-range values', () {
      expect(
        LibreLinkUpGlucoseParser.parse({
          'GlucoseUnits': 0,
          'Value': double.nan,
        }),
        isNull,
      );
      expect(
        LibreLinkUpGlucoseParser.parse({'GlucoseUnits': 0, 'Value': 50.0}),
        isNull,
      );
    });
  });
}
