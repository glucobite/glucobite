// ⭐ Web 10. kolo (25. 11. 2026): texty značek telefonů (majitel „doladit“),
// upozornění „neběží“ do ARB (auditor W5) a D-2 (majitel „D-2 ano“).
import 'dart:convert';
import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/background_monitor_watchdog.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_session_card.dart';

Map<String, dynamic> _arb(String jaz) =>
    jsonDecode(File('lib/l10n/app_$jaz.arb').readAsStringSync()) as Map<String, dynamic>;

void main() {
  test('tipy pro telefony jmenují všechny značky ve 3 jazycích', () {
    for (final jaz in ['cs', 'en', 'sk']) {
      final tip = _arb(jaz)['wizardV2BatteryTips'] as String;
      for (final z in ['Xiaomi', 'HyperOS', 'Samsung', 'Huawei', 'Honor', 'Oppo', 'Realme', 'OnePlus', 'Vivo',
        'dontkillmyapp.com',]) {
        expect(tip, contains(z), reason: '$jaz: $z');
      }
    }
  });

  test('cs: tip i diagnostika stejnými slovy (Automatické spouštění, „Bez omezení“)', () {
    final cs = _arb('cs');
    for (final k in ['wizardV2BatteryTips', 'notificationsDiagnosticsHelp']) {
      final t = cs[k] as String;
      expect(t, contains('Automatické spouštění'), reason: k);
      expect(t, contains('„Bez omezení“'), reason: k);
      expect(t, isNot(contains('Autostart')), reason: k);
      expect(t, isNot(contains('(MIUI)')), reason: k);
    }
  });

  test('upozornění „neběží“ z ARB; čeština = záložní text v kódu (byte po bytu)', () {
    final cs = BackgroundMonitorWatchdog.specPro(lookupAppLocalizations(const Locale('cs')));
    expect(cs.title, BackgroundMonitorWatchdog.specZalozni.title);
    expect(cs.body, BackgroundMonitorWatchdog.specZalozni.body);
    expect(cs.body, contains('NEVYHODNOCUJÍ'));
    expect(cs.body, contains('45 minut'));
    expect(cs.body, contains('Automatické spouštění'));
    final en = BackgroundMonitorWatchdog.specPro(lookupAppLocalizations(const Locale('en')));
    expect(en.body, contains('NOT being evaluated'));
    // kanál beze změny
    expect(en.channelId, 'cgm_monitor_watchdog');
    expect(en.channelId, BackgroundMonitorWatchdog.specZalozni.channelId);
    // bez překladu ⇒ záložní čeština (upozornění nesmí selhat)
    expect(BackgroundMonitorWatchdog.specPro(null).body, BackgroundMonitorWatchdog.specZalozni.body);
  });

  test('D-2: zdroj libre2 = obecný „FreeStyle Libre“, v nabídce je Libre 3 Plus s 15 dny', () {
    expect(SensorSessionService.labelFor('libre2'), 'FreeStyle Libre');
    final p = kSensorPresets.firstWhere((p) => p.key == 'libre3plus');
    expect(p.label, 'FreeStyle Libre 3 Plus');
    expect(p.days, 15);
    // ostatní délky beze změny
    expect(kSensorPresets.firstWhere((p) => p.key == 'libre3').days, 14);
    expect(kSensorPresets.firstWhere((p) => p.key == 'libre2plus').days, 15);
  });

  test('nové klíče jsou ve všech 3 jazycích', () {
    final cs = _arb('cs').keys.where((k) => !k.startsWith('@')).toSet();
    for (final jaz in ['en', 'sk']) {
      final k = _arb(jaz).keys.where((k) => !k.startsWith('@')).toSet();
      for (final novy in ['alarmDokolaTitle', 'alarmDokolaDesc', 'alarmDokolaPotrebujeNerusit', 'syncPanelTitle',
        'syncPanelPosledni', 'syncPanelVseOdeslano', 'syncPanelCeka', 'syncPanelZjistuji', 'syncPanelNevime',
        'syncPanelProbiha', 'watchdogTitle', 'watchdogBody',]) {
        expect(cs, contains(novy));
        expect(k, contains(novy), reason: '$jaz: $novy');
      }
    }
  });
}
