import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/utils/iob_calculator.dart';

/// A2 (audit 2026-07): ověřuje, že mobilní biexponenciální IOB SEDÍ na serverový
/// `backend/services/iob_service.py`. Očekávané hodnoty jsou spočítané ze
/// STEJNÉHO vzorce (OpenAPS oref0 / Walsh 2014) a stejné DIA/peak tabulky —
/// když se rozejdou, jeden ze zdrojů se změnil a je potřeba je zase srovnat.
///
/// Klíčový kontrast: 10 U NovoRapid ve 120 min = biexp ≈ 4.1 U (ne starých
/// lineárních ≈ 5.6 U).
InsulinDoseRow _dose({
  required double amount,
  required DateTime timestamp,
  String insulinType = 'rapid',
  String insulinName = 'NovoRapid',
  String? insulinSubtype,
  bool isPrime = false,
}) {
  final DateTime t0 = DateTime.utc(2020);
  final String key = '${timestamp.microsecondsSinceEpoch}-$amount-$insulinName';
  return InsulinDoseRow(
    localId: 1,
    localUuid: 'uuid-$key',
    userId: 1,
    amount: amount,
    insulinType: insulinType,
    insulinName: insulinName,
    timestamp: timestamp,
    source: 'manual',
    idempotencyKey: 'idem-$key',
    insulinSubtype: insulinSubtype,
    isPrime: isPrime,
    isDeleted: false,
    syncStatus: 'synced',
    createdAtLocal: t0,
    updatedAtLocal: t0,
  );
}

void main() {
  final DateTime now = DateTime(2026, 7, 9, 12, 0, 0);

  group('IobCalculator biexponenciální (server parita)', () {
    test('10 U NovoRapid ve 120 min ≈ 4.1 U (biexp, NE lineárních 5.6)', () {
      final doses = [
        _dose(amount: 10, timestamp: now.subtract(const Duration(minutes: 120))),
      ];
      // Server iob_service._iob_fraction_biexp(120, 300, 75) = 0.4105799…
      // → 4.1058 U (viz raw test níže).
      expect(IobCalculator.calculateIob(doses, now: now), closeTo(4.1, 0.05));
    });

    test('t=0 → plná dávka (10 U)', () {
      final doses = [_dose(amount: 10, timestamp: now)];
      expect(IobCalculator.calculateIob(doses, now: now), closeTo(10.0, 0.05));
    });

    test('10 U NovoRapid v 60 min ≈ 7.6 U', () {
      final doses = [
        _dose(amount: 10, timestamp: now.subtract(const Duration(minutes: 60))),
      ];
      expect(IobCalculator.calculateIob(doses, now: now), closeTo(7.6, 0.05));
    });

    test('t = DIA (300 min NovoRapid) → 0', () {
      final doses = [
        _dose(amount: 10, timestamp: now.subtract(const Duration(minutes: 300))),
      ];
      expect(IobCalculator.calculateIob(doses, now: now), 0.0);
    });

    // PARITA MOBIL ↔ SERVER (ověřeno 2026-08-04).
    //
    // Očekávaná hodnota byla v testu ŠPATNĚ (0.4114). Ani mobil, ani server se
    // nemýlí — oba počítají 0.41057994214803406. Ověřeno tak, že se serverový
    // `backend/services/iob_service.py::_iob_fraction_biexp` spustil na
    // stejných vstupech (t=120, dia=300, peak=75) a vrátil PŘESNĚ tutéž
    // hodnotu jako mobilní `insulinActivityFractionBiexp` (bit za bitem —
    // vzorec i pořadí operací jsou v obou identické).
    //
    // 0.4114 odpovídá dia≈301 min / peak≈75.2 min, tedy nepřesnému ručnímu
    // dopočtu, ne žádnému reálnému nastavení. Toleranci ±0.0005 nechávám
    // přísnou schválně — právě ta rozdíl (0.00082) odhalila. Do produkčního
    // výpočtu (mobil ani server) se NESAHALO.
    test('raw frakce insulinActivityFractionBiexp(120, 300, 75) = 0.4105799…',
        () {
      expect(
        IobCalculator.insulinActivityFractionBiexp(120, 300, 75),
        closeTo(0.4105799421480341, 0.000001),
      );
    });
  });

  group('IobCalculator subtypy (server parita DIA/peak + priorita výběru)', () {
    test('Fiasp per-dávka subtype: 10 U ve 120 min ≈ 2.4 U (dia 240/peak 55)', () {
      final doses = [
        _dose(
          amount: 10,
          timestamp: now.subtract(const Duration(minutes: 120)),
          insulinName: 'Fiasp',
          insulinSubtype: 'fiasp',
        ),
      ];
      // Server _iob_fraction_biexp(120, 240, 55) ≈ 0.2394 → 2.394 U.
      expect(IobCalculator.calculateIob(doses, now: now), closeTo(2.4, 0.05));
    });

    test('Fiasp detekovaný z NÁZVU (bez per-dávka subtype) → stejné 2.4 U', () {
      final doses = [
        _dose(
          amount: 10,
          timestamp: now.subtract(const Duration(minutes: 120)),
          insulinName: 'Fiasp',
        ),
      ];
      expect(IobCalculator.calculateIob(doses, now: now), closeTo(2.4, 0.05));
    });

    test('per-dávka subtype (priorita 1) přebije název', () {
      // Název NovoRapid, ale per-dávka subtype fiasp → jako fiasp (2.4, ne 4.1).
      final doses = [
        _dose(
          amount: 10,
          timestamp: now.subtract(const Duration(minutes: 120)),
          insulinName: 'NovoRapid',
          insulinSubtype: 'fiasp',
        ),
      ];
      expect(IobCalculator.calculateIob(doses, now: now), closeTo(2.4, 0.05));
    });

    test('pen mapa (priorita 2) když chybí per-dávka subtype', () {
      final doses = [
        _dose(
          amount: 10,
          timestamp: now.subtract(const Duration(minutes: 120)),
          insulinName: 'MojePero',
        ),
      ];
      final iob = IobCalculator.calculateIob(
        doses,
        now: now,
        penSubtypes: {'MojePero': 'fiasp'},
      );
      expect(iob, closeTo(2.4, 0.05));
    });
  });

  group('IobCalculator vyloučení (long/mixed/prime/budoucí)', () {
    test('long + mixed + prime se nepočítají → 0', () {
      final doses = [
        _dose(amount: 10, timestamp: now, insulinType: 'long', insulinName: 'Tresiba'),
        _dose(amount: 10, timestamp: now, insulinType: 'mixed', insulinName: 'NovoMix'),
        _dose(amount: 10, timestamp: now, isPrime: true),
      ];
      expect(IobCalculator.calculateIob(doses, now: now), 0.0);
    });

    test('budoucí dávka se nepočítá → 0', () {
      final doses = [
        _dose(amount: 10, timestamp: now.add(const Duration(minutes: 30))),
      ];
      expect(IobCalculator.calculateIob(doses, now: now), 0.0);
    });

    test('více dávek se sčítá (10 U teď + 10 U na hraně DIA)', () {
      final doses = [
        _dose(amount: 10, timestamp: now), // 10.0 U
        _dose(amount: 10, timestamp: now.subtract(const Duration(minutes: 300))), // 0 U
      ];
      expect(IobCalculator.calculateIob(doses, now: now), closeTo(10.0, 0.05));
    });
  });
}
