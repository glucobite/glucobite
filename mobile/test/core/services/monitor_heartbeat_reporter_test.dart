/// PROVOZNÍ TEP — testy (2026-08-31).
///
/// Tři věci, které se tu hlídají:
///
/// 1. ⛔ **Tep neobsahuje zdravotní data.** Kontrola je STRUKTURÁLNÍ: glykémie
///    je v aplikaci `double`, takže „v payloadu není jediný `double`" je
///    invariant, který nejde obejít přejmenováním pole.
/// 2. ⛔ **Tep nežere baterii.** Ve stabilním stavu odejde 1× za 30 minut;
///    dřív jen tehdy, když se STAV opravdu změnil.
/// 3. **Časy jsou vždy tz-aware (UTC).** Naivní razítko server odmítne — a je
///    to tak správně, hodiny telefonu se od serverových běžně liší.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';

MonitorHeartbeatSnapshot _snapshot({
  bool? monitoringEnabled = true,
  bool? permNotifications = true,
  String? lastErrorCode,
  DateTime? watchdogLastFiredAt,
}) =>
    MonitorHeartbeatSnapshot(
      appVersion: '1.42.0+142',
      osName: 'android',
      osSdk: 36,
      monitoringEnabled: monitoringEnabled,
      fgsRunning: true,
      lastCycleFgsAt: DateTime.utc(2026, 8, 31, 2, 0),
      lastCycleWmAt: DateTime.utc(2026, 8, 31, 1, 50),
      lastReadingMeasuredAt: DateTime.utc(2026, 8, 31, 1, 58),
      lastReadingSource: 'dexcom_g7',
      lastPushSuccessAt: DateTime.utc(2026, 8, 31, 1, 58),
      consecutiveFailures: 0,
      lastErrorCode: lastErrorCode,
      watchdogArmedFor: DateTime.utc(2026, 8, 31, 2, 45),
      watchdogLastFiredAt: watchdogLastFiredAt,
      watchdogFiredCount: 0,
      permNotifications: permNotifications,
      permBatteryUnrestricted: true,
      permExactAlarms: true,
      permDndPolicy: true,
      dndBypassActive: true,
      alarmLowEnabled: true,
      alarmHighEnabled: true,
      alarmSignalLossEnabled: true,
      cgmSource: 'dexcom_g7',
      cgmSourceConnected: true,
    );

Iterable<MapEntry<String, Object?>> _walk(Object? value, [String path = r'$']) sync* {
  if (value is Map) {
    for (final entry in value.entries) {
      yield* _walk(entry.value, '$path.${entry.key}');
    }
  } else if (value is List) {
    for (var i = 0; i < value.length; i++) {
      yield* _walk(value[i], '$path[$i]');
    }
  } else {
    yield MapEntry(path, value);
  }
}

void main() {
  group('⛔ tep neobsahuje zdravotní data', () {
    test('v payloadu není jediné desetinné číslo', () {
      // Glykémie, sacharidy i dávky jsou v appce `double`. Když v tepu žádný
      // `double` není, nemá zdravotní údaj kudy projít — a tenhle test to
      // udrží i po budoucím rozšíření snímku.
      final payload = MonitorHeartbeatReporter.buildPayload(
        _snapshot(),
        deviceId: 'iabc123',
        now: DateTime.utc(2026, 8, 31, 2, 0),
      );
      final doubles = _walk(payload)
          .where((e) => e.value is double)
          .map((e) => e.key)
          .toList();
      expect(doubles, isEmpty, reason: 'Do tepu prosáklo desetinné číslo: $doubles');
    });

    test('payload je uzavřený allowlist (žádné prahy v mmol/L)', () {
      final payload = MonitorHeartbeatReporter.buildPayload(
        _snapshot(),
        deviceId: 'iabc123',
      );
      const allowed = {
        'device_id', 'sent_at', 'app_version', 'os_name', 'os_sdk',
        'monitoring_enabled', 'fgs_running', 'last_cycle_fgs_at',
        'last_cycle_wm_at', 'last_cycle_fg_at', 'last_reading_measured_at',
        'last_reading_source', 'last_push_success_at', 'consecutive_failures',
        'last_error_code', 'last_error_at', 'backend_token_fault_code',
        'backend_token_unavailable_since', 'watchdog_armed_for',
        'watchdog_last_fired_at', 'watchdog_fired_count', 'perm_notifications',
        'perm_battery_unrestricted', 'perm_exact_alarms', 'perm_dnd_policy',
        'dnd_bypass_active', 'alarm_low_enabled', 'alarm_high_enabled',
        'alarm_signal_loss_enabled', 'cgm_source', 'cgm_source_connected',
      };
      expect(payload.keys.toSet().difference(allowed), isEmpty);
      // Prahy alarmů se posílají jako zap/vyp, NIKDY jako hodnota.
      expect(payload['alarm_low_enabled'], isA<bool>());
      expect(
        payload.keys.where((k) => k.contains('threshold')),
        isEmpty,
      );
    });

    test('nulová pole se vynechávají, nefabrikují se', () {
      final payload = MonitorHeartbeatReporter.buildPayload(
        const MonitorHeartbeatSnapshot(),
        deviceId: 'iabc123',
      );
      // Jen povinné minimum — „nevím" se posílá jako CHYBĚJÍCÍ pole, ne jako
      // `false`. Falešná zelená je horší než přiznané „nevím".
      expect(payload.keys.toSet(), {'device_id', 'sent_at'});
    });
  });

  group('časy', () {
    test('vždy UTC se Z (naivní razítko server odmítne)', () {
      final iso = MonitorHeartbeatReporter.isoUtc(
        DateTime.utc(2026, 8, 31, 2, 0),
      );
      expect(iso, endsWith('Z'));
      expect(iso!.split('Z').length, 2, reason: 'dvojité Z = rozbitý formát');
      expect(DateTime.parse(iso).isUtc, isTrue);
    });

    test('lokální čas se převede, ne odsekne', () {
      final local = DateTime(2026, 8, 31, 4, 0);
      final iso = MonitorHeartbeatReporter.isoUtc(local)!;
      expect(DateTime.parse(iso).toLocal(), local);
    });
  });

  group('⛔ brzdy proti žrádlu baterie', () {
    const fingerprintA = 'a';
    const fingerprintB = 'b';
    const t0 = 1000000000000;

    test('první tep odejde vždycky', () {
      expect(
        MonitorHeartbeatReporter.shouldSend(
          nowMs: t0,
          lastSentAtMs: null,
          lastFingerprint: null,
          currentFingerprint: fingerprintA,
        ),
        isTrue,
      );
    });

    test('stabilní stav mlčí až do plného intervalu', () {
      bool at(int minutes) => MonitorHeartbeatReporter.shouldSend(
            nowMs: t0 + minutes * 60 * 1000,
            lastSentAtMs: t0,
            lastFingerprint: fingerprintA,
            currentFingerprint: fingerprintA,
          );
      expect(at(5), isFalse);
      expect(at(25), isFalse);
      expect(at(30), isTrue); // 30 min = defaultIntervalSeconds
    });

    test('ZMĚNA stavu prorazí interval, ale ne častěji než po 5 minutách', () {
      bool at(int minutes) => MonitorHeartbeatReporter.shouldSend(
            nowMs: t0 + minutes * 60 * 1000,
            lastSentAtMs: t0,
            lastFingerprint: fingerprintA,
            currentFingerprint: fingerprintB,
          );
      expect(at(1), isFalse); // ⛔ ani změna nesmí tepat každou minutu
      expect(at(5), isTrue); // odebrané oprávnění se nemá dozvídat za půl hodiny
    });

    test('otisk se mění na věcech, které rozhodují o alarmu', () {
      final healthy = MonitorHeartbeatReporter.fingerprint(_snapshot());
      expect(
        MonitorHeartbeatReporter.fingerprint(_snapshot(permNotifications: false)),
        isNot(healthy),
      );
      expect(
        MonitorHeartbeatReporter.fingerprint(_snapshot(monitoringEnabled: false)),
        isNot(healthy),
      );
      expect(
        MonitorHeartbeatReporter.fingerprint(
          _snapshot(watchdogLastFiredAt: DateTime.utc(2026, 8, 31, 1, 0)),
        ),
        isNot(healthy),
      );
    });

    test('otisk se NEmění při každém cyklu (jinak by brzda nefungovala)', () {
      // Časy cyklů se posouvají pořád; kdyby byly v otisku, tep by odcházel
      // každých pět minut a brzda by byla k ničemu.
      const base = MonitorHeartbeatSnapshot(
        monitoringEnabled: true,
        lastCycleFgsAt: null,
      );
      final moved = MonitorHeartbeatSnapshot(
        monitoringEnabled: true,
        lastCycleFgsAt: DateTime.utc(2026, 8, 31, 2, 5),
        lastReadingMeasuredAt: DateTime.utc(2026, 8, 31, 2, 4),
      );
      expect(
        MonitorHeartbeatReporter.fingerprint(moved),
        MonitorHeartbeatReporter.fingerprint(base),
      );
    });

    test('přestavené hodiny dozadu tep neumlčí navždy', () {
      expect(
        MonitorHeartbeatReporter.shouldSend(
          nowMs: t0 - 3600 * 1000,
          lastSentAtMs: t0,
          lastFingerprint: fingerprintA,
          currentFingerprint: fingerprintA,
        ),
        isTrue,
      );
    });
  });
}
