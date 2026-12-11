// AUD7-013 (dokončení 2026-08): odečet z náplně pera po NFC skenu musí být
// „ani dvakrát, ani ani jednou".
//
// Historie, kterou tyhle testy hlídají:
//   1. #232 — náplň mizela ~2× rychleji (odečet se gatoval na RAW timestamp
//      pera, který mezi skeny jitteruje → tatáž dávka se odečetla znovu).
//   2. Oprava #232 způsobila REGRESI opačným směrem (AUD7-013): když odečet
//      selhal, dávka už byla v DB → při dalším skenu duplikát → odečet se
//      NIKDY nedoočetl → zbývající inzulín se NADHODNOTIL.
//   3. Zbytek AUD7-013 (tenhle balík): dluh se nuloval i tehdy, když
//      `onNfcDosesImported` vrátilo `null` — a `null` znamenalo i „pero se
//      nenašlo", tedy „vůbec se neodečetlo".
//
// Testy proto jedou OBA směry: nesmí se odečíst dvakrát ani ztratit.
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockInsulinDoseDao extends Mock implements InsulinDoseDao {}

void main() {
  const serial = 'PEN-SERIAL-1';
  final changedAt = DateTime(2026, 1, 1);

  late MockUserSettingsService settings;
  late InsulinCartridgeService service;

  // „Úložiště" — stavové, ať test vidí reálný dopad, ne jen volání mocku.
  late List<PenConfig> pens;
  late Map<String, double> debts;
  late bool storageBroken;

  double? remaining() =>
      pens.firstWhere((p) => p.penId == serial).cartridgeRemainingU;

  ({double amount, DateTime timestamp}) dose(double u, {int minute = 10}) =>
      (amount: u, timestamp: DateTime(2026, 1, 2, 8, minute));

  setUp(() {
    settings = createMockUserSettingsService();
    storageBroken = false;
    debts = <String, double>{};
    pens = <PenConfig>[
      PenConfig(
        penId: serial,
        name: 'Pero',
        insulinType: 'rapid',
        cartridgeFullU: 300,
        cartridgeRemainingU: 100,
        cartridgeChangedAt: changedAt,
        trackingEnabled: true,
      ),
    ];

    when(() => settings.getPenConfigs()).thenAnswer((_) async => List.of(pens));
    when(() => settings.setPenConfigs(any())).thenAnswer((inv) async {
      if (storageBroken) throw Exception('secure storage down');
      pens = List.of(inv.positionalArguments[0] as List<PenConfig>);
    });
    when(() => settings.getPenPendingDeduct(any())).thenAnswer(
      (inv) async => debts[inv.positionalArguments[0] as String] ?? 0.0,
    );
    when(() => settings.setPenPendingDeduct(any(), any())).thenAnswer(
      (inv) async {
        final s = inv.positionalArguments[0] as String;
        final u = inv.positionalArguments[1] as double;
        if (u <= 0) {
          debts.remove(s);
        } else {
          debts[s] = u;
        }
      },
    );

    service = InsulinCartridgeService(
      settings: settings,
      doseDao: _MockInsulinDoseDao(),
    );
  });

  group('applyNfcDeductWithDebt — směr „neztratit"', () {
    test('úspěšný odečet sníží náplň a nevyrobí dluh', () async {
      final result = await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: [dose(6), dose(4, minute: 20)],
      );

      expect(result.outcome, CartridgeDeductOutcome.applied);
      expect(result.debtSettled, isTrue);
      expect(result.deductedUnits, 10);
      expect(remaining(), 90);
      expect(debts, isEmpty);
    });

    test('CHYBA úložiště → náplň beze změny, dluh se uloží', () async {
      storageBroken = true;

      final result = await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: [dose(8)],
      );

      expect(result.outcome, CartridgeDeductOutcome.failed);
      expect(result.debtSettled, isFalse);
      expect(remaining(), 100, reason: 'zápis selhal → nic se odečíst nesmí');
      expect(debts[serial], 8, reason: 'jednotky nesmí zmizet');
    });

    test('REGRESE AUD7-013: pero se nenašlo → dluh se NESMÍ vynulovat',
        () async {
      debts[serial] = 5; // dluh z minulého (neúspěšného) skenu
      pens = <PenConfig>[]; // pero mezitím zmizelo z konfigurace

      final result = await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: [dose(7)],
      );

      expect(result.outcome, CartridgeDeductOutcome.penNotFound);
      expect(result.debtSettled, isFalse);
      expect(
        debts[serial],
        12,
        reason: 'starý dluh (5) + tenhle neodečtený sken (7)',
      );
    });

    test('dluh z minula se doočte při příštím ÚSPĚŠNÉM skenu', () async {
      debts[serial] = 8;

      final result = await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: [dose(10)],
      );

      expect(result.outcome, CartridgeDeductOutcome.applied);
      expect(result.deductedUnits, 18);
      expect(remaining(), 82);
      expect(debts, isEmpty, reason: 'dluh byl doočten → nuluje se');
    });

    test('dluh přežije i sken bez nových dávek', () async {
      debts[serial] = 4;

      final result = await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );

      expect(result.outcome, CartridgeDeductOutcome.applied);
      expect(remaining(), 96);
      expect(debts, isEmpty);
    });
  });

  group('applyNfcDeductWithDebt — směr „neodečíst dvakrát"', () {
    test('chyba + opakovaný sken odečte jednotky právě JEDNOU', () async {
      // 1. sken: 9 U se uloží do DB, ale odečet selže → dluh 9.
      storageBroken = true;
      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: [dose(9)],
      );
      expect(debts[serial], 9);
      expect(remaining(), 100);

      // 2. sken: tatáž dávka je v DB duplikát → NEpřijde v insertedDoses,
      // odečte se jen dluh.
      storageBroken = false;
      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );
      expect(remaining(), 91);
      expect(debts, isEmpty);

      // 3. sken: znovu nic nového a žádný dluh → náplň se NESMÍ hnout.
      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );
      expect(remaining(), 91, reason: 'dvojí odečet téže dávky');
      expect(debts, isEmpty);
    });

    test('re-sken bez nových dávek a bez dluhu neodečte nic', () async {
      final result = await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: const [],
      );

      expect(result.outcome, CartridgeDeductOutcome.nothingToDeduct);
      expect(result.debtSettled, isTrue);
      expect(remaining(), 100);
      verifyNever(() => settings.setPenConfigs(any()));
    });

    test('dávky před výměnou náplně se neodečtou a dluh nevznikne', () async {
      final result = await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: [(amount: 12, timestamp: DateTime(2025, 12, 30))],
      );

      expect(result.outcome, CartridgeDeductOutcome.nothingToDeduct);
      expect(result.debtSettled, isTrue);
      expect(remaining(), 100);
      expect(debts, isEmpty);
    });

    test('dluh se stropuje na jednu plnou náplň', () async {
      debts[serial] = InsulinCartridgeService.maxPendingDeductU;
      storageBroken = true;

      await service.applyNfcDeductWithDebt(
        penSerial: serial,
        insertedDoses: [dose(20)],
      );

      expect(debts[serial], InsulinCartridgeService.maxPendingDeductU);
    });

    test('výměna náplně zahodí dluh staré náplně', () async {
      debts[serial] = 15;

      await service.changeCartridge(serial, fullU: 300);

      expect(remaining(), 300);
      expect(
        debts,
        isEmpty,
        reason: 'dluh patřil staré náplni — z nové se odečíst nesmí',
      );
    });
  });

  group('onNfcDosesImported — rozlišení výsledků', () {
    test('vypnuté hlídání = trackingOff (a dluh smí zaniknout)', () async {
      pens = <PenConfig>[
        PenConfig(
          penId: serial,
          name: 'Pero',
          insulinType: 'rapid',
          cartridgeRemainingU: 100,
          cartridgeChangedAt: changedAt,
        ),
      ];

      final result = await service.onNfcDosesImported(
        penSerial: serial,
        doses: [dose(5)],
      );

      expect(result.outcome, CartridgeDeductOutcome.trackingOff);
      expect(result.debtSettled, isTrue);
      expect(result.pen, isNull);
    });

    test('prázdné sérium = penNotFound (nikdy „vyřízeno")', () async {
      final result = await service.onNfcDosesImported(
        penSerial: '',
        doses: [dose(5)],
      );

      expect(result.outcome, CartridgeDeductOutcome.penNotFound);
      expect(result.debtSettled, isFalse);
    });
  });
}
