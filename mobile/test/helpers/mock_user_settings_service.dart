import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/pen_auto_prime_settings.dart';
import 'package:mobile/core/services/user_settings_service.dart';

/// SDÍLENÝ mock [UserSettingsService] pro celou testovou sadu.
///
/// PROČ existuje (2026-08-04): `UserSettingsService` je nejrozvětvenější
/// služba v aplikaci a roste s každou novou funkcí. Dokud si každý testovací
/// soubor stuboval jen „svoje" metody, znamenalo přidání JEDNÉ metody do
/// služby pád v pěti souborech naráz (`type 'Null' is not a subtype of type
/// 'Future<…>'` — mocktail vrací na nestubovanou metodu null). Sada byla proto
/// dlouhodobě červená a v tom šumu se ztratil i reálný nález (únik PHI v
/// redakci logů, jehož test padal celou dobu).
///
/// Pravidlo: **když přidáš metodu do `UserSettingsService`, přidej jí sem
/// default.** Pak zůstane u testů jen to, co daný test opravdu zkoumá.
///
/// Defaulty se berou z produkčních konstant (`UserSettingsService.default*`),
/// takže se nemůžou rozejít s aplikací — když se změní klinický default
/// (cíle glykémie, prahy alarmů), promítne se to i sem.
class MockUserSettingsService extends Mock implements UserSettingsService {}

/// Zaregistruje fallback hodnoty pro `any()` u typů, které mocktail neumí
/// vyrobit sám. Volá se z [createMockUserSettingsService]; je idempotentní,
/// takže se smí volat i ručně (např. před vlastním `registerFallbackValue`).
void registerUserSettingsFallbacks() {
  registerFallbackValue(DateTime.utc(2020));
  registerFallbackValue(
    const PenConfig(penId: 'fallback', name: 'fallback', insulinType: 'rapid'),
  );
  registerFallbackValue(const <PenConfig>[]);
  registerFallbackValue(PenAutoPrimeSettings.off); // PROSTŘIK-AUTO
}

/// Vytvoří mock s defaulty pro VŠECHNY metody služby.
///
/// Test si pak přepíše jen to, co potřebuje — pozdější `when(...)` v mocktail
/// přebije dřívější, takže stačí:
/// ```dart
/// final settings = createMockUserSettingsService();
/// when(() => settings.getSensorType()).thenAnswer((_) async => 'libre3');
/// ```
MockUserSettingsService createMockUserSettingsService() {
  registerUserSettingsFallbacks();
  final mock = MockUserSettingsService();
  stubUserSettingsDefaults(mock);
  return mock;
}

/// Nastaví defaultní chování na už existujícím mocku (viz
/// [createMockUserSettingsService]).
void stubUserSettingsDefaults(MockUserSettingsService m) {
  // --- Wizard ---
  when(() => m.isWizardCompleted()).thenAnswer((_) async => false);
  when(() => m.setWizardCompleted(any())).thenAnswer((_) async {});
  // 2026-09-10: postup = `id` kroku (null = nic uloženo), ⛔ ne index.
  when(() => m.getWizardProgressStepId()).thenAnswer((_) async => null);
  when(() => m.setWizardProgressStepId(any())).thenAnswer((_) async {});
  when(() => m.resetWizard()).thenAnswer((_) async {});

  // --- Základní preference ---
  when(() => m.getLanguage())
      .thenAnswer((_) async => UserSettingsService.defaultLanguage);
  when(() => m.setLanguage(any())).thenAnswer((_) async {});
  when(() => m.getGlucoseUnit())
      .thenAnswer((_) async => UserSettingsService.defaultGlucoseUnit);
  when(() => m.setGlucoseUnit(any())).thenAnswer((_) async {});
  when(() => m.getGlucoseTargetLow())
      .thenAnswer((_) async => UserSettingsService.defaultGlucoseTargetLow);
  when(() => m.setGlucoseTargetLow(any())).thenAnswer((_) async {});
  when(() => m.getGlucoseTargetHigh())
      .thenAnswer((_) async => UserSettingsService.defaultGlucoseTargetHigh);
  when(() => m.setGlucoseTargetHigh(any())).thenAnswer((_) async {});
  when(() => m.getPenType())
      .thenAnswer((_) async => UserSettingsService.defaultPenType);
  when(() => m.setPenType(any())).thenAnswer((_) async {});
  when(() => m.getSensorType())
      .thenAnswer((_) async => UserSettingsService.defaultSensorType);
  when(() => m.setSensorType(any())).thenAnswer((_) async {});
  // V4-F2 M41: SYROVÉ gettery (bez výchozí hodnoty) — `null` = v trezoru nic
  // není (stav po přeinstalaci). ⛔ Ne default: obnova ze serveru by jinak
  // hodnotu považovala za „telefon ji má" a nic neobnovila.
  when(() => m.getSensorTypeRaw()).thenAnswer((_) async => null);
  when(() => m.getPenTypeRaw()).thenAnswer((_) async => null);
  when(() => m.getGlucoseUnitRaw()).thenAnswer((_) async => null);
  when(() => m.getThemeMode())
      .thenAnswer((_) async => UserSettingsService.defaultThemeMode);
  when(() => m.setThemeMode(any())).thenAnswer((_) async {});

  // --- Termín kontroly u lékaře ---
  when(() => m.getNextAppointmentAt()).thenAnswer((_) async => null);
  when(() => m.setNextAppointmentAt(any())).thenAnswer((_) async {});

  // --- Soukromí / bezpečnost ---
  when(() => m.isCrashReportingEnabled()).thenAnswer((_) async => false);
  when(() => m.setCrashReportingEnabled(any())).thenAnswer((_) async {});
  when(() => m.isBiometricAuthEnabled()).thenAnswer((_) async => false);
  when(() => m.setBiometricAuthEnabled(any())).thenAnswer((_) async {});
  when(
    () => m.saveBiometricCredentials(
      email: any(named: 'email'),
      password: any(named: 'password'),
    ),
  ).thenAnswer((_) async {});
  when(() => m.getBiometricCredentials()).thenAnswer((_) async => null);
  when(() => m.clearBiometricCredentials()).thenAnswer((_) async {});

  // --- Alarmy (klinické — defaulty z produkčních konstant) ---
  when(() => m.isPostMealCheckEnabled()).thenAnswer((_) async => true);
  when(() => m.setPostMealCheckEnabled(any())).thenAnswer((_) async {});
  // ⭐ B9: vypínač „Upozornění při korekci" (výchozí zapnuto).
  when(() => m.isUpozorneniKorekceEnabled()).thenAnswer((_) async => true);
  when(() => m.setUpozorneniKorekceEnabled(any())).thenAnswer((_) async {});
  when(() => m.isAlarmHypoEnabled()).thenAnswer((_) async => true);
  when(() => m.setAlarmHypoEnabled(any())).thenAnswer((_) async {});
  when(() => m.getAlarmHypoThreshold())
      .thenAnswer((_) async => UserSettingsService.defaultAlarmHypoThreshold);
  when(() => m.setAlarmHypoThreshold(any())).thenAnswer((_) async {});
  when(() => m.isAlarmHyperEnabled()).thenAnswer((_) async => true);
  when(() => m.setAlarmHyperEnabled(any())).thenAnswer((_) async {});
  when(() => m.getAlarmHyperThreshold())
      .thenAnswer((_) async => UserSettingsService.defaultAlarmHyperThreshold);
  when(() => m.setAlarmHyperThreshold(any())).thenAnswer((_) async {});
  when(() => m.isAlarmRapidRiseEnabled()).thenAnswer((_) async => true);
  when(() => m.setAlarmRapidRiseEnabled(any())).thenAnswer((_) async {});
  when(() => m.isAlarmRapidFallEnabled()).thenAnswer((_) async => true);
  when(() => m.setAlarmRapidFallEnabled(any())).thenAnswer((_) async {});
  when(() => m.isNotificationsEnabled()).thenAnswer((_) async => false);
  when(() => m.setNotificationsEnabled(any())).thenAnswer((_) async {});

  // --- Trendové prahy ---
  when(() => m.getAlertRisingThreshold())
      .thenAnswer((_) async => UserSettingsService.defaultAlertRisingThreshold);
  when(() => m.setAlertRisingThreshold(any())).thenAnswer((_) async {});
  when(() => m.getAlertFallingThreshold()).thenAnswer(
    (_) async => UserSettingsService.defaultAlertFallingThreshold,
  );
  when(() => m.setAlertFallingThreshold(any())).thenAnswer((_) async {});
  // 🟡 B27.5 (3. 10. 2026; změna existujícího testu k potvrzení): stuby
  // get/setRapidRiseRate a get/setSlowRiseRate odstraněny — metody na
  // `UserSettingsService` už neexistují (mrtvá nastavení M-094).

  // 🗑️ 2026-09-17: sekce „Integrace" (HA / InfluxDB / Nightscout) smazána
  // i z tohohle mocku — ty metody na `UserSettingsService` už neexistují.
  // ⭐ POZOR, ⛔ nemíchat: klíče `nightscout_url` a `influxdb_token` se pořád
  //    testují v `ucet_b_nedostane_prahy_uctu_a_test.dart` — tam jde o ÚKLID
  //    starých hodnot z trezoru při přepnutí účtu, a ten zůstává.
  // Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

  // --- Graf / UI ---
  when(() => m.getDefaultChartRangeHours())
      .thenAnswer((_) async => UserSettingsService.defaultChartRangeHours);
  when(() => m.setDefaultChartRangeHours(any())).thenAnswer((_) async {});
  when(() => m.isCgmSmoothingEnabled()).thenAnswer((_) async => true);
  when(() => m.setCgmSmoothingEnabled(any())).thenAnswer((_) async {});

  // --- Sync kurzory a stav ---
  when(() => m.getLastSyncTimestamp()).thenAnswer((_) async => null);
  when(() => m.setLastSyncTimestamp(any())).thenAnswer((_) async {});
  when(() => m.getLastFullSync()).thenAnswer((_) async => null);
  when(() => m.setLastFullSync(any())).thenAnswer((_) async {});
  when(() => m.getLastInsulinPull()).thenAnswer((_) async => null);
  when(() => m.setLastInsulinPull(any())).thenAnswer((_) async {});
  when(() => m.getLastGlucosePull()).thenAnswer((_) async => null);
  when(() => m.setLastGlucosePull(any())).thenAnswer((_) async {});
  when(() => m.getLastMealEventBackfill()).thenAnswer((_) async => null);
  when(() => m.setLastMealEventBackfill(any())).thenAnswer((_) async {});
  when(() => m.getLastBpPull()).thenAnswer((_) async => null);
  when(() => m.setLastBpPull(any())).thenAnswer((_) async {});
  when(() => m.getLastHba1cPull()).thenAnswer((_) async => null);
  when(() => m.setLastHba1cPull(any())).thenAnswer((_) async {});
  when(() => m.getLastWeightPull()).thenAnswer((_) async => null);
  when(() => m.setLastWeightPull(any())).thenAnswer((_) async {});
  when(() => m.getLastRescuePull()).thenAnswer((_) async => null);
  when(() => m.setLastRescuePull(any())).thenAnswer((_) async {});
  when(() => m.getSyncPullV2Cursor()).thenAnswer((_) async => null);
  when(() => m.setSyncPullV2Cursor(any())).thenAnswer((_) async {});
  when(() => m.clearSyncPullV2Cursor()).thenAnswer((_) async {});
  when(() => m.clearSyncCursors()).thenAnswer((_) async {});
  when(() => m.getLastSyncError()).thenAnswer((_) async => '');
  when(() => m.setLastSyncError(any())).thenAnswer((_) async {});
  when(() => m.getLastSyncAttempt()).thenAnswer((_) async => null);
  when(() => m.setLastSyncAttempt(any())).thenAnswer((_) async {});
  when(() => m.getLastPartialSync()).thenAnswer((_) async => null);
  when(() => m.setLastPartialSync(any())).thenAnswer((_) async {});
  when(() => m.wasLoggedIn()).thenAnswer((_) async => false);
  when(() => m.setWasLoggedIn(any())).thenAnswer((_) async {});

  // --- Libre 3 / Libre 2 Plus ---
  when(() => m.getLibre3SensorUid()).thenAnswer((_) async => null);
  when(() => m.setLibre3SensorUid(any())).thenAnswer((_) async {});
  when(() => m.getLibre3PatchInfo()).thenAnswer((_) async => null);
  when(() => m.setLibre3PatchInfo(any())).thenAnswer((_) async {});
  when(() => m.getLibre3AccountId()).thenAnswer((_) async => null);
  when(() => m.setLibre3AccountId(any())).thenAnswer((_) async {});
  when(() => m.getOrCreateLibre3AccountId()).thenAnswer((_) async => 1);
  when(() => m.getLibre3BlePin()).thenAnswer((_) async => null);
  when(() => m.setLibre3BlePin(any())).thenAnswer((_) async {});
  when(() => m.getLibre3BleAddress()).thenAnswer((_) async => null);
  when(() => m.setLibre3BleAddress(any())).thenAnswer((_) async {});
  when(() => m.getLibre2PlusSensorUid()).thenAnswer((_) async => null);
  when(() => m.setLibre2PlusSensorUid(any())).thenAnswer((_) async {});
  when(() => m.getLibre2PlusPatchInfo()).thenAnswer((_) async => null);
  when(() => m.setLibre2PlusPatchInfo(any())).thenAnswer((_) async {});
  when(() => m.getLibre2PlusBleAddress()).thenAnswer((_) async => null);
  when(() => m.setLibre2PlusBleAddress(any())).thenAnswer((_) async {});

  // --- Pera (NFC) ---
  when(() => m.getPenConfigs()).thenAnswer((_) async => <PenConfig>[]);
  when(() => m.setPenConfigs(any())).thenAnswer((_) async {});
  when(() => m.addPenConfig(any())).thenAnswer((_) async {});
  when(() => m.removePenConfig(any())).thenAnswer((_) async {});
  when(() => m.getPenDoseWatermarks()).thenAnswer((_) async => <String, int>{});
  when(() => m.setPenDoseWatermark(any(), any())).thenAnswer((_) async {});
  when(() => m.getPenPendingDeducts())
      .thenAnswer((_) async => <String, double>{});
  when(() => m.getPenPendingDeduct(any())).thenAnswer((_) async => 0.0);
  when(() => m.setPenPendingDeduct(any(), any())).thenAnswer((_) async {});
  when(() => m.addPenPendingDeduct(any(), any())).thenAnswer((_) async {});
  // 💉 PROSTŘIK-AUTO (29. 9. 2026): výchozí stav každého pera = VYPNUTO.
  when(() => m.getAllPenAutoPrimeSettings())
      .thenAnswer((_) async => <String, PenAutoPrimeSettings>{});
  when(() => m.getPenAutoPrimeSettings(any()))
      .thenAnswer((_) async => PenAutoPrimeSettings.off);
  when(() => m.setPenAutoPrimeSettings(any(), any()))
      .thenAnswer((_) async {});
  when(() => m.removePenAutoPrimeSettings(any())).thenAnswer((_) async {});
  when(() => m.getPenAutoPrimeMarks())
      .thenAnswer((_) async => <String, String>{});
  when(() => m.setPenAutoPrimeMark(any(), any())).thenAnswer((_) async {});

  // --- LibreLinkUp ---
  when(() => m.getLluEmail()).thenAnswer((_) async => null);
  when(() => m.setLluEmail(any())).thenAnswer((_) async {});
  when(() => m.getLluPassword()).thenAnswer((_) async => null);
  when(() => m.setLluPassword(any())).thenAnswer((_) async {});
  when(() => m.clearLluCredentials()).thenAnswer((_) async {});
  when(() => m.getConnectionMode()).thenAnswer((_) async => 'auto');
  when(() => m.setConnectionMode(any())).thenAnswer((_) async {});

  // --- Dexcom Share ---
  when(() => m.getDexcomUsername()).thenAnswer((_) async => null);
  when(() => m.setDexcomUsername(any())).thenAnswer((_) async {});
  when(() => m.getDexcomPassword()).thenAnswer((_) async => null);
  when(() => m.setDexcomPassword(any())).thenAnswer((_) async {});
  when(() => m.getDexcomRegion()).thenAnswer((_) async => 'ous');
  when(() => m.setDexcomRegion(any())).thenAnswer((_) async {});
  when(() => m.isDexcomConnected()).thenAnswer((_) async => false);
  when(() => m.setDexcomConnected(any())).thenAnswer((_) async {});
  when(() => m.clearDexcomCredentials()).thenAnswer((_) async {});

  // 🗑️ NEW22 (O2, 26. 9. 2026): most Juggluco odstraněn — stuby zrušeny.

  // --- Migrace ---
  when(() => m.migrateLegacyThresholdKeys()).thenAnswer((_) async {});
}
