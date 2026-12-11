import 'dart:async';

import 'package:drift/drift.dart';
import 'package:mobile/core/drivers/cgm_sensor_driver.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/notification_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:uuid/uuid.dart';

/// Mock CGM driver that generates sinusoidal data and persists to DB.
/// Wraps MockCgmService for data generation, then saves each reading
/// into GlucoseReadingsTable via GlucoseReadingDao.
class MockCgmDriver extends CgmSensorDriver {
  MockCgmDriver({
    required MockCgmService cgmService,
    required GlucoseReadingDao dao,
    this.notificationService,
  })  : _cgmService = cgmService,
        _dao = dao;

  final MockCgmService _cgmService;
  final GlucoseReadingDao _dao;
  final NotificationService? notificationService;
  final _uuid = const Uuid();
  StreamSubscription<GlucoseReading>? _sub;
  bool _initialized = false;

  @override
  SensorType get type => SensorType.mock;

  @override
  Stream<GlucoseReading> get glucoseStream => _cgmService.glucoseStream;

  @override
  Future<void> startScanning() async {
    _cgmService.start();

    if (!_initialized) {
      _initialized = true;
      // Persist the pre-filled 3h history to DB.
      await _persistHistory();
    }

    // Subscribe to new readings and persist each one.
    _sub ??= _cgmService.glucoseStream.listen(_persistReading);
  }

  @override
  Future<void> stopScanning() async {
    await _sub?.cancel();
    _sub = null;
    _cgmService.stop();
  }

  @override
  Future<bool> activateSensor(Uint8List nfcData) async {
    // Mock driver doesn't need NFC activation.
    return true;
  }

  /// Persist pre-filled history to DB in a single batch.
  Future<void> _persistHistory() async {
    final readings = _cgmService.readings;
    if (readings.isEmpty) return;

    final entries = readings.map((r) => _toCompanion(r)).toList();
    await _dao.insertBatch(entries);
  }

  /// Persist a single new reading to DB and check thresholds.
  void _persistReading(GlucoseReading reading) {
    _dao.insertReading(_toCompanion(reading));
    // Check glucose thresholds for notifications.
    final readings = _cgmService.readings;
    final trend = MockCgmService.trendName(
      MockCgmService.calculateTrend(readings),
    );
    notificationService?.checkGlucoseReading(
      value: reading.value,
      trend: trend,
    );
  }

  GlucoseReadingsTableCompanion _toCompanion(GlucoseReading r) {
    final now = DateTime.now();
    return GlucoseReadingsTableCompanion(
      localUuid: Value(_uuid.v4()),
      userId: const Value(1),
      value: Value(r.value),
      timestamp: Value(r.timestamp),
      source: const Value('mock'),
      isCalibration: const Value(false),
      isDeleted: const Value(false),
      syncStatus: const Value('pending'),
      createdAtLocal: Value(now),
      updatedAtLocal: Value(now),
    );
  }
}
