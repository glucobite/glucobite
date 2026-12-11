import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';

/// Obnova nastavení po PŘEINSTALACI appky (2026-09-02).
///
/// Kontext: `allowBackup=false` + `data_extraction_rules` (vyloučen `sharedpref`)
/// znamenají, že odinstalace smaže VŠECHNY SharedPreferences i secure storage.
/// Jediná cesta zpátky je `AppSettingsSyncService.pull()`, který volá wizard
/// (`WizardCubit.restoreFromServerThenLoad`) — a ten po reinstalaci vždycky
/// běží, protože `wizard_completed` žije v secure storage a je taky pryč.
///
/// Nález, který tenhle test hlídá: `notif_rapid_rise_threshold`,
/// `notif_rapid_fall_threshold` a `notif_signal_loss_minutes` se na server
/// POSÍLALY (`_buildSettingsMap`), ale `pull()` je NEaplikoval zpět → po
/// reinstalaci tiše spadly na default. Uživatel s citlivějším prahem rychlého
/// poklesu (0.1) dostal 0.2, tedy MÉNĚ varování, než si nastavil.
///
///     cd mobile && flutter test test/core/services/app_settings_sync_pull_test.dart
class _MockDio extends Mock implements Dio {}

class _MockUserSettings extends Mock implements UserSettingsService {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _MockDio dio;
  late _MockUserSettings settings;
  late AppSettingsSyncService service;

  /// Odpověď serveru ve tvaru, jaký reálně posílá `GET /api/v1/app-settings`
  /// (obal `{"settings": {...}}` — viz `backend/routers/app_settings.py`).
  void stubServerSettings(Map<String, dynamic> s) {
    when(() => dio.get<Map<String, dynamic>>(any())).thenAnswer(
      (_) async => Response<Map<String, dynamic>>(
        requestOptions: RequestOptions(path: '/api/v1/app-settings'),
        statusCode: 200,
        data: <String, dynamic>{'settings': s},
      ),
    );
  }

  setUp(() {
    dio = _MockDio();
    settings = _MockUserSettings();
    // Secure-storage větev pull() nás tady nezajímá — ať se tváří „už vyplněno",
    // aby se test soustředil čistě na notif_* prahy v SharedPreferences.
    // V6-Z (PREDAT V4-5): `pull` od M41 čte `get…Raw` (bez výchozí hodnoty)
    // ⇒ stubovat Raw varianty, jinak by stub pro pull nic nedělal. Varianty
    // s výchozí hodnotou zůstávají — čte je `push` (`_buildSettingsMap`).
    when(settings.getSensorType).thenAnswer((_) async => 'libre2plus');
    when(settings.getPenType).thenAnswer((_) async => 'novopen6');
    when(settings.getGlucoseUnit).thenAnswer((_) async => 'mmol/L');
    when(settings.getSensorTypeRaw).thenAnswer((_) async => 'libre2plus');
    when(settings.getPenTypeRaw).thenAnswer((_) async => 'novopen6');
    when(settings.getGlucoseUnitRaw).thenAnswer((_) async => 'mmol/L');
    service = AppSettingsSyncService(dio: dio, settings: settings);
  });

  group('pull() po reinstalaci — prahy rychlé změny a ztráty signálu', () {
    test('obnoví rapid_rise / rapid_fall / signal_loss na prázdný telefon',
        () async {
      // Čerstvá instalace = žádné SharedPreferences.
      SharedPreferences.setMockInitialValues(<String, Object>{});
      stubServerSettings(<String, dynamic>{
        'notif_rapid_rise_threshold': 0.15,
        'notif_rapid_fall_threshold': 0.1,
        'notif_signal_loss_minutes': 30,
      });

      final applied = await service.pull();

      final prefs = await SharedPreferences.getInstance();
      // ⛔ Před opravou tyhle tři vrátily null → alarm evaluátor sáhl na
      //    default 0.2 / 0.2 / 15 a uživatel o tom nevěděl.
      expect(prefs.getDouble(PrefKeys.notifRapidRiseThreshold), 0.15);
      expect(prefs.getDouble(PrefKeys.notifRapidFallThreshold), 0.1);
      expect(prefs.getInt(PrefKeys.notifSignalLossMinutes), 30);
      expect(applied, 3);
    });

    test('NEPŘEPÍŠE hodnotu, kterou už uživatel na telefonu má', () async {
      // Guard `onlyMissing: true` — jinak by se push a pull přetahovaly a
      // serverová (starší) hodnota by přebila právě provedenou změnu.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.notifRapidFallThreshold: 0.05,
        PrefKeys.notifSignalLossMinutes: 45,
      });
      stubServerSettings(<String, dynamic>{
        'notif_rapid_rise_threshold': 0.15,
        'notif_rapid_fall_threshold': 0.3,
        'notif_signal_loss_minutes': 15,
      });

      final applied = await service.pull();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(PrefKeys.notifRapidFallThreshold), 0.05);
      expect(prefs.getInt(PrefKeys.notifSignalLossMinutes), 45);
      // Jen ten chybějící se doplní.
      expect(prefs.getDouble(PrefKeys.notifRapidRiseThreshold), 0.15);
      expect(applied, 1);
    });

    test('signal_loss přijatý jako JSON double se uloží jako int', () async {
      // JSON nerozlišuje 30 a 30.0; `getInt` by na double hodnotě vyhodil
      // chybu typu, takže se převádí přes num.toInt().
      SharedPreferences.setMockInitialValues(<String, Object>{});
      stubServerSettings(<String, dynamic>{'notif_signal_loss_minutes': 20.0});

      await service.pull();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(PrefKeys.notifSignalLossMinutes), 20);
    });

    test('chybějící klíče na serveru nic nezapíší (žádné falešné defaulty)',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      stubServerSettings(<String, dynamic>{'notif_low_threshold': 3.5});

      await service.pull();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(PrefKeys.notifLowThreshold), 3.5);
      expect(prefs.containsKey(PrefKeys.notifRapidRiseThreshold), isFalse);
      expect(prefs.containsKey(PrefKeys.notifSignalLossMinutes), isFalse);
    });

    test('výpadek sítě je fail-open — pull nehází a vrátí 0', () async {
      // Wizard na tomhle volání visí; chyba NESMÍ zablokovat přihlášení.
      SharedPreferences.setMockInitialValues(<String, Object>{});
      when(() => dio.get<Map<String, dynamic>>(any())).thenThrow(
        DioException(requestOptions: RequestOptions(path: '/x')),
      );

      expect(await service.pull(), 0);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  // 2026-09-02: „víme OK / víme problém / NEVÍME"
  //
  // Nález: `pull()` byl fail-open a volal se JEN z průvodce. Když průvodce
  // proběhl offline, prahy se neobnovily NIKDY a nic to neřeklo. Navíc
  // průvodce sám zapsal výchozí hodnoty, takže `onlyMissing` guard je od té
  // chvíle považoval za „uživatelovy" a pozdější pull je nedoplnil — a první
  // push je poslal na server, čímž přemazal i ZÁLOHU.
  // ══════════════════════════════════════════════════════════════════════

  DioException http(int code) => DioException(
        requestOptions: RequestOptions(path: '/x'),
        response: Response<dynamic>(
          requestOptions: RequestOptions(path: '/x'),
          statusCode: code,
        ),
        type: DioExceptionType.badResponse,
      );

  group('marker „profil se stáhl" — tři stavy, ne dva', () {
    test('čerstvá instalace bez pokusu = NEVÍME (ne OK)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();

      final status = AppSettingsSyncService.readStatus(prefs);

      expect(status.state, AppSettingsRestoreState.unknown);
      expect(status.isKnownGood, isFalse);
    });

    test('neúspěšný pokus = VÍME PROBLÉM (s technickým kódem)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      when(() => dio.get<Map<String, dynamic>>(any())).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/x'),
          type: DioExceptionType.connectionError,
        ),
      );

      await service.pull();

      final prefs = await SharedPreferences.getInstance();
      final status = AppSettingsSyncService.readStatus(prefs);
      expect(status.state, AppSettingsRestoreState.problem);
      expect(status.isKnownGood, isFalse);
      expect(status.lastErrorCode, 'network');
      expect(status.failures, 1);
    });

    test('úspěšný pull = VÍME OK', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      stubServerSettings(<String, dynamic>{'notif_low_threshold': 3.5});

      await service.pull();

      final prefs = await SharedPreferences.getInstance();
      expect(
        AppSettingsSyncService.readStatus(prefs).state,
        AppSettingsRestoreState.ok,
      );
    });

    test('404 „server nic nemá" je platná odpověď, ne chyba', () async {
      // Nový uživatel: na serveru zatím žádný blob. Kdybychom to brali jako
      // chybu, push by zůstal navždy zablokovaný a záloha by nikdy nevznikla.
      SharedPreferences.setMockInitialValues(<String, Object>{});
      when(() => dio.get<Map<String, dynamic>>(any())).thenThrow(http(404));

      expect(await service.pull(), 0);

      final prefs = await SharedPreferences.getInstance();
      final status = AppSettingsSyncService.readStatus(prefs);
      expect(status.state, AppSettingsRestoreState.ok);
      expect(status.serverEmpty, isTrue);
    });

    test('kód chyby je technický, NIKDY text výjimky (může nést URL)', () {
      expect(AppSettingsSyncService.errorCode(http(401)), 'http_401');
      expect(
        AppSettingsSyncService.errorCode(
          DioException(
            requestOptions: RequestOptions(path: '/x'),
            type: DioExceptionType.receiveTimeout,
          ),
        ),
        'timeout',
      );
      expect(AppSettingsSyncService.errorCode(StateError('boom')),
          'unknown_error',);
    });
  });

  group('výchozí zástupka od průvodce vs. vědomá volba uživatele', () {
    test('zástupku pozdější pull DOPLNÍ (jinak by zůstala navždy)', () async {
      // Přesně stav po přeinstalaci s offline průvodcem: klíč v prefs JE
      // (zapsal ho průvodce), ale je to default, který uživatel nikdy neviděl.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.notifRapidFallThreshold: PrefKeys.defaultRapidFallThreshold,
      });
      final seeded = await SharedPreferences.getInstance();
      await AppSettingsSyncService.markSeededDefault(
        seeded, PrefKeys.notifRapidFallThreshold,
      );
      stubServerSettings(<String, dynamic>{
        'notif_rapid_fall_threshold': 0.1, // uživatelova citlivější hodnota
      });

      final applied = await service.pull();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(PrefKeys.notifRapidFallThreshold), 0.1);
      expect(applied, 1);
      // Po úspěchu už žádná zástupka nezůstává.
      expect(
        AppSettingsSyncService.isSeededDefault(
            prefs, PrefKeys.notifRapidFallThreshold,),
        isFalse,
      );
    });

    test('vědomá změna uživatele zástupku ruší → pull ji NEPŘEPÍŠE', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.notifRapidFallThreshold: PrefKeys.defaultRapidFallThreshold,
      });
      final prefs0 = await SharedPreferences.getInstance();
      await AppSettingsSyncService.markSeededDefault(
        prefs0, PrefKeys.notifRapidFallThreshold,
      );
      // Uživatel si v Nastavení nastaví vlastní hodnotu (notifications_page).
      await prefs0.setDouble(PrefKeys.notifRapidFallThreshold, 0.05);
      await AppSettingsSyncService.markUserSet(
        prefs0, PrefKeys.notifRapidFallThreshold,
      );
      stubServerSettings(<String, dynamic>{
        'notif_rapid_fall_threshold': 0.3, // starší serverová hodnota
      });

      final applied = await service.pull();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getDouble(PrefKeys.notifRapidFallThreshold), 0.05);
      expect(applied, 0);
    });
  });

  group('push nesmí přemazat zálohu výchozími hodnotami', () {
    /// `_buildSettingsMap` sáhne na celý UserSettingsService — tady jen ať
    /// nic nehází; testujeme, jestli PUT vůbec odejde.
    void stubAllGetters() {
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
      // 🟡 B27.5 (3. 10. 2026; změna existujícího testu k potvrzení): stuby
      // getRapidRiseRate / getSlowRiseRate odstraněny — gettery smazány
      // (mrtvá nastavení M-094), `_buildSettingsMap` je už nečte.
      when(settings.isNotificationsEnabled).thenAnswer((_) async => true);
      when(settings.isPostMealCheckEnabled).thenAnswer((_) async => true);
      when(settings.isCrashReportingEnabled).thenAnswer((_) async => false);
      when(settings.isBiometricAuthEnabled).thenAnswer((_) async => false);
      when(settings.getConnectionMode).thenAnswer((_) async => 'nfc');
      // NEW22 (O2 „nepoužívám → … kompletně vymazal“): getter mostu
      // Juggluco zrušen ⇒ stub odstraněn.
      when(settings.isDexcomConnected).thenAnswer((_) async => false);
      when(settings.getDexcomRegion).thenAnswer((_) async => 'eu');
      when(settings.getPenConfigs).thenAnswer((_) async => <PenConfig>[]);
      when(() => dio.put<dynamic>(any(), data: any(named: 'data'))).thenAnswer(
        (_) async => Response<dynamic>(
          requestOptions: RequestOptions(path: '/api/v1/app-settings'),
          statusCode: 200,
        ),
      );
    }

    setUp(stubAllGetters);

    test('dokud profil nedorazil a lokálně jsou zástupky → PUT NEODEJDE',
        () async {
      // ⛔ Tohle je ta nevratná ztráta: PUT nahrazuje CELÝ blob, takže
      //    odeslání defaultů smazalo uživatelovy prahy i ze serveru.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.notifRapidFallThreshold: PrefKeys.defaultRapidFallThreshold,
      });
      final prefs = await SharedPreferences.getInstance();
      await AppSettingsSyncService.markSeededDefault(
        prefs, PrefKeys.notifRapidFallThreshold,
      );

      await service.push(force: true);

      verifyNever(() => dio.put<dynamic>(any(), data: any(named: 'data')));
    });

    test('po úspěšném pullu se push zase odešle', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.notifRapidFallThreshold: PrefKeys.defaultRapidFallThreshold,
      });
      final prefs = await SharedPreferences.getInstance();
      await AppSettingsSyncService.markSeededDefault(
        prefs, PrefKeys.notifRapidFallThreshold,
      );
      stubServerSettings(<String, dynamic>{'notif_rapid_fall_threshold': 0.1});

      await service.pull();
      await service.push(force: true);

      verify(() => dio.put<dynamic>(any(), data: any(named: 'data'))).called(1);
    });

    test('dlouho běžící instalace bez zástupek pushuje jako dřív (bez regrese)',
        () async {
      // Upgrade appky: markery ještě neexistují (stav „nevíme"), ale žádná
      // hodnota není zástupka → chování se NESMÍ změnit.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.notifRapidFallThreshold: 0.05,
      });

      await service.push(force: true);

      verify(() => dio.put<dynamic>(any(), data: any(named: 'data'))).called(1);
    });
  });

  group('opakovaný pokus mimo průvodce', () {
    test('po úspěchu je to no-op (žádná síť navíc)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      stubServerSettings(<String, dynamic>{'notif_low_threshold': 3.5});
      await service.pull();
      clearInteractions(dio);

      expect(await service.pullIfNeverRestored(), 0);
      verifyNever(() => dio.get<Map<String, dynamic>>(any()));
    });

    test('selhalo → pozdější pokus (po intervalu) prahy DOPLNÍ', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      when(() => dio.get<Map<String, dynamic>>(any())).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/x'),
          type: DioExceptionType.connectionError,
        ),
      );
      await service.pull(); // průvodce offline

      stubServerSettings(<String, dynamic>{
        'notif_rapid_fall_threshold': 0.1,
        'notif_signal_loss_minutes': 30,
      });
      // Síť se vrátila; sync běží později než retryInterval.
      final applied = await service.pullIfNeverRestored(
        now: DateTime.now().add(
          AppSettingsSyncService.retryInterval + const Duration(minutes: 1),
        ),
      );

      final prefs = await SharedPreferences.getInstance();
      expect(applied, 2);
      expect(prefs.getDouble(PrefKeys.notifRapidFallThreshold), 0.1);
      expect(prefs.getInt(PrefKeys.notifSignalLossMinutes), 30);
      expect(
        AppSettingsSyncService.readStatus(prefs).state,
        AppSettingsRestoreState.ok,
      );
    });

    test('hned po neúspěchu retry netluče na server (brzda)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      when(() => dio.get<Map<String, dynamic>>(any())).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/x'),
          type: DioExceptionType.connectionError,
        ),
      );
      await service.pull();
      clearInteractions(dio);

      expect(await service.pullIfNeverRestored(), 0);
      verifyNever(() => dio.get<Map<String, dynamic>>(any()));
    });

    test('když uživatel právě mění nastavení, retry počká (souběh)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      when(() => dio.get<Map<String, dynamic>>(any())).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: '/x'),
          type: DioExceptionType.connectionError,
        ),
      );
      await service.pull();
      final prefs = await SharedPreferences.getInstance();
      stubServerSettings(<String, dynamic>{'notif_rapid_fall_threshold': 0.3});
      clearInteractions(dio);

      // Interval už uplynul, ALE uživatel před 5 vteřinami vědomě sáhl na
      // nastavení (`markUserSet` razítkuje `prefLocalChangeAtMs`).
      final stamp = DateTime.now().add(
        AppSettingsSyncService.retryInterval + const Duration(minutes: 1),
      );
      await prefs.setInt(
        AppSettingsSyncService.prefLocalChangeAtMs,
        stamp.millisecondsSinceEpoch - 5000,
      );

      final applied = await service.pullIfNeverRestored(now: stamp);

      expect(applied, 0);
      verifyNever(() => dio.get<Map<String, dynamic>>(any()));
    });
  });
}
