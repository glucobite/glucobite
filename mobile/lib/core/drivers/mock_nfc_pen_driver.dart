import 'dart:math';

import 'package:drift/drift.dart';
import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:uuid/uuid.dart';

/// Mock NFC pen driver that simulates reading insulin doses from a pen.
/// Generates random mock doses and persists to InsulinDosesTable.
class MockNfcPenDriver extends InsulinPenDriver {
  MockNfcPenDriver({required InsulinDoseDao dao}) : _dao = dao;

  final InsulinDoseDao _dao;
  final _uuid = const Uuid();
  final _random = Random(42);

  @override
  PenType get type => PenType.mock;

  /// Simulate an NFC scan — generate 3–5 mock doses from the last 24h
  /// and persist them to DB.
  @override
  Future<List<InsulinDose>> readDoses() async {
    final now = DateTime.now();
    final count = 3 + _random.nextInt(3); // 3–5 doses
    final doses = <InsulinDose>[];
    final companions = <InsulinDosesTableCompanion>[];

    for (var i = 0; i < count; i++) {
      final hoursAgo = _random.nextInt(24);
      final minutesAgo = _random.nextInt(60);
      final ts = now.subtract(Duration(hours: hoursAgo, minutes: minutesAgo));
      final isRapid = _random.nextBool();
      final amount = isRapid
          ? (2 + _random.nextInt(10)).toDouble() // 2–11 units rapid
          : (6 + _random.nextInt(20)).toDouble(); // 6–25 units long

      final dose = InsulinDose(
        amount: amount,
        insulinType: isRapid ? 'rapid' : 'long',
        insulinName: isRapid ? 'NovoRapid' : 'Tresiba',
        timestamp: ts,
        source: 'mock',
        penSerial: 'MOCK-PEN-001',
        idempotencyKey: _uuid.v4(),
      );
      doses.add(dose);

      companions.add(InsulinDosesTableCompanion(
        localUuid: Value(_uuid.v4()),
        userId: const Value(1),
        amount: Value(dose.amount),
        insulinType: Value(dose.insulinType),
        insulinName: Value(dose.insulinName),
        timestamp: Value(dose.timestamp),
        source: Value(dose.source),
        penSerial: Value(dose.penSerial),
        idempotencyKey: Value(dose.idempotencyKey),
        isDeleted: const Value(false),
        syncStatus: const Value('pending'),
        createdAtLocal: Value(now),
        updatedAtLocal: Value(now),
      ),);
    }

    await _dao.insertBatch(companions);
    return doses;
  }
}
