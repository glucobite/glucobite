// ⭐ B27.5 (3. 10. 2026, runbook B27.5, M-094): mrtvá nastavení smazána.
//
// `rapid_rise_rate` a `slow_rise_rate` se ukládala a synchronizovala na
// server, ale žádná alarmová cesta je nečetla a v UI nebyla.
//
// Dnes spadne: `_buildSettingsMap` posílá v PUT `/api/v1/app-settings` oba
// klíče (a stub getterů by tu chyběl ⇒ push by vůbec neodešel).
// Po opravě projde: PUT odejde a smazané klíče v něm nejsou.
//
// 🧹 R11 (APK 1.48.0, 19. 11. 2026): `alarm_snooze_minutes` jako nastavení
// smazán (getter/setter v UserSettingsService, stav Nastavení); mock vstup
// má místní konstantu. Klíč v PUT ZŮSTÁVÁ s pevnou 15 (historie parametrů
// na serveru ⇒ žádná falešná změna) — hlídá to konec testu.
// ⛔ Nezaměnit s `notif_rapid_rise_threshold` (B16.2) — ten se posílat MUSÍ.
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockUserSettings extends Mock implements UserSettingsService {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _MockDio dio;
  late _MockUserSettings settings;
  late AppSettingsSyncService service;

  setUp(() {
    dio = _MockDio();
    settings = _MockUserSettings();
    when(settings.getSensorType).thenAnswer((_) async => 'libre2plus');
    when(settings.getPenType).thenAnswer((_) async => 'novopen6');
    when(settings.getGlucoseUnit).thenAnswer((_) async => 'mmol/L');
    when(settings.getLanguage).thenAnswer((_) async => 'cs');
    when(settings.getThemeMode).thenAnswer((_) async => 'system');
    when(settings.getDefaultChartRangeHours).thenAnswer((_) async => 6);
    when(settings.isCgmSmoothingEnabled).thenAnswer((_) async => false);
    when(settings.getGlucoseTargetLow).thenAnswer((_) async => 3.9);
    when(settings.getGlucoseTargetHigh).thenAnswer((_) async => 10.0);
    when(settings.isAlarmHypoEnabled).thenAnswer((_) async => true);
    when(settings.getAlarmHypoThreshold).thenAnswer((_) async => 3.9);
    when(settings.isAlarmHyperEnabled).thenAnswer((_) async => true);
    when(settings.getAlarmHyperThreshold).thenAnswer((_) async => 10.0);
    when(settings.isAlarmRapidRiseEnabled).thenAnswer((_) async => true);
    when(settings.isAlarmRapidFallEnabled).thenAnswer((_) async => true);
    when(settings.getAlertRisingThreshold).thenAnswer((_) async => 6.5);
    when(settings.getAlertFallingThreshold).thenAnswer((_) async => 4.5);
    when(settings.isNotificationsEnabled).thenAnswer((_) async => true);
    when(settings.isPostMealCheckEnabled).thenAnswer((_) async => true);
    when(settings.isCrashReportingEnabled).thenAnswer((_) async => false);
    when(settings.isBiometricAuthEnabled).thenAnswer((_) async => false);
    when(settings.getConnectionMode).thenAnswer((_) async => 'nfc');
    when(settings.isDexcomConnected).thenAnswer((_) async => false);
    when(settings.getDexcomRegion).thenAnswer((_) async => 'eu');
    when(settings.getPenConfigs).thenAnswer((_) async => <PenConfig>[]);
    when(() => dio.put<dynamic>(any(), data: any(named: 'data'))).thenAnswer(
      (_) async => Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/app-settings'),
        statusCode: 200,
      ),
    );
    service = AppSettingsSyncService(dio: dio, settings: settings);
  });

  test('test_nastaveni_bez_mrtvych_klicu_2026_10_03', () async {
    // Dlouho běžící instalace bez zástupek ⇒ push odejde (viz
    // app_settings_sync_pull_test.dart). Rychlý vzestup B16.2 nastavený.
    SharedPreferences.setMockInitialValues(<String, Object>{
      PrefKeys.notifRapidFallThreshold: 0.05,
      PrefKeys.notifRapidRiseThreshold: 0.15,
    });

    await service.push(force: true);

    final zachyceno = verify(
      () => dio.put<dynamic>(
        '/api/v1/app-settings',
        data: captureAny(named: 'data'),
      ),
    ).captured;
    expect(zachyceno, hasLength(1), reason: 'PUT zálohy musí odejít');
    final telo = zachyceno.single as Map<String, dynamic>;
    final mapa = telo['settings'] as Map<String, dynamic>;

    // Smazaná mrtvá nastavení se neposílají.
    expect(mapa.containsKey('rapid_rise_rate'), isFalse);
    expect(mapa.containsKey('slow_rise_rate'), isFalse);

    // ⛔ Záměna s B16.2: skutečné nastavení rychlého vzestupu zůstává.
    expect(mapa['notif_rapid_rise_threshold'], 0.15);
    expect(mapa.containsKey('alarm_rapid_rise_enabled'), isTrue);
    // R11: klíč pro server dál, pevně 15 (= dřívější výchozí hodnota).
    expect(mapa['alarm_snooze_minutes'], 15);
  });
}
