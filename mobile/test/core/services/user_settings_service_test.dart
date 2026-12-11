import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/user_settings_service.dart';

class MockFlutterSecureStorage extends Mock implements FlutterSecureStorage {}

void main() {
  late MockFlutterSecureStorage mockStorage;
  late UserSettingsService service;

  setUp(() {
    mockStorage = MockFlutterSecureStorage();
    service = UserSettingsService(storage: mockStorage);
  });

  group('UserSettingsService', () {
    group('wizard completed flag', () {
      test('returns false when not set', () async {
        when(() => mockStorage.read(key: 'wizard_completed'))
            .thenAnswer((_) async => null);

        expect(await service.isWizardCompleted(), isFalse);
      });

      test('returns true when set to true', () async {
        when(() => mockStorage.read(key: 'wizard_completed'))
            .thenAnswer((_) async => 'true');

        expect(await service.isWizardCompleted(), isTrue);
      });

      test('setWizardCompleted writes to storage', () async {
        when(
          () => mockStorage.write(
            key: any(named: 'key'),
            value: any(named: 'value'),
          ),
        ).thenAnswer((_) async {});

        await service.setWizardCompleted(true);

        verify(
          () => mockStorage.write(key: 'wizard_completed', value: 'true'),
        ).called(1);
      });

      test('resetWizard deletes the flag', () async {
        when(() => mockStorage.delete(key: any(named: 'key')))
            .thenAnswer((_) async {});

        await service.resetWizard();

        verify(() => mockStorage.delete(key: 'wizard_completed')).called(1);
      });
    });

    group('default values', () {
      test('language defaults to cs', () async {
        when(() => mockStorage.read(key: 'user_language'))
            .thenAnswer((_) async => null);

        expect(await service.getLanguage(), equals('cs'));
      });

      test('glucose unit defaults to mmol/L', () async {
        when(() => mockStorage.read(key: 'glucose_unit'))
            .thenAnswer((_) async => null);

        expect(await service.getGlucoseUnit(), equals('mmol/L'));
      });

      // KLINICKÝ DEFAULT (2026-08-04): 3.9–10.0 mmol/L = mezinárodní konsenzus
      // pro Time in Range (Battelino et al., Diabetes Care 2019). Aplikace to
      // má na JEDNOM místě: `PrefKeys.defaultLow/HighThreshold`, odkud si to
      // bere `UserSettingsService.defaultGlucoseTarget*`. Test dřív čekal
      // 3.8/7.8 (staré hodnoty z wizardu) → padal, ačkoli aplikace byla
      // správně. Očekávání jsou schválně NATVRDO, ne přes konstantu — mají
      // hlídat, že se klinický default nezmění nepozorovaně.
      test('glucose target low defaults to 3.9 (TIR konsenzus)', () async {
        when(() => mockStorage.read(key: 'glucose_target_low'))
            .thenAnswer((_) async => null);

        expect(await service.getGlucoseTargetLow(), equals(3.9));
        expect(UserSettingsService.defaultGlucoseTargetLow, equals(3.9));
        // Jediný zdroj pravdy — nesmí se rozejít s prahy alarmů.
        expect(
          UserSettingsService.defaultAlarmHypoThreshold,
          equals(UserSettingsService.defaultGlucoseTargetLow),
        );
      });

      test('glucose target high defaults to 10.0 (TIR konsenzus)', () async {
        when(() => mockStorage.read(key: 'glucose_target_high'))
            .thenAnswer((_) async => null);

        expect(await service.getGlucoseTargetHigh(), equals(10.0));
        expect(UserSettingsService.defaultGlucoseTargetHigh, equals(10.0));
        expect(
          UserSettingsService.defaultAlarmHyperThreshold,
          equals(UserSettingsService.defaultGlucoseTargetHigh),
        );
      });

      test('pen type defaults to none', () async {
        when(() => mockStorage.read(key: 'pen_type'))
            .thenAnswer((_) async => null);

        expect(await service.getPenType(), equals('none'));
      });

      test('sensor type defaults to none', () async {
        when(() => mockStorage.read(key: 'sensor_type'))
            .thenAnswer((_) async => null);

        expect(await service.getSensorType(), equals('none'));
      });
    });

    group('save and load', () {
      test('setLanguage writes to storage', () async {
        when(
          () => mockStorage.write(
            key: any(named: 'key'),
            value: any(named: 'value'),
          ),
        ).thenAnswer((_) async {});

        await service.setLanguage('en');

        verify(
          () => mockStorage.write(key: 'user_language', value: 'en'),
        ).called(1);
      });

      test('setSensorType writes to storage', () async {
        when(
          () => mockStorage.write(
            key: any(named: 'key'),
            value: any(named: 'value'),
          ),
        ).thenAnswer((_) async {});

        await service.setSensorType('libre3');

        verify(
          () => mockStorage.write(key: 'sensor_type', value: 'libre3'),
        ).called(1);
      });

      test('setGlucoseTargetLow writes to storage', () async {
        when(
          () => mockStorage.write(
            key: any(named: 'key'),
            value: any(named: 'value'),
          ),
        ).thenAnswer((_) async {});

        await service.setGlucoseTargetLow(4.0);

        verify(
          () => mockStorage.write(key: 'glucose_target_low', value: '4.0'),
        ).called(1);
      });

      test('getGlucoseTargetLow parses stored value', () async {
        when(() => mockStorage.read(key: 'glucose_target_low'))
            .thenAnswer((_) async => '4.2');

        expect(await service.getGlucoseTargetLow(), equals(4.2));
      });

      test('getGlucoseTargetLow returns default for invalid string', () async {
        when(() => mockStorage.read(key: 'glucose_target_low'))
            .thenAnswer((_) async => 'not_a_number');

        expect(
          await service.getGlucoseTargetLow(),
          equals(UserSettingsService.defaultGlucoseTargetLow),
        );
      });
    });

    group('alarm defaults', () {
      test('alarm hypo enabled defaults to true (null = on)', () async {
        when(() => mockStorage.read(key: 'alarm_hypo_enabled'))
            .thenAnswer((_) async => null);

        expect(await service.isAlarmHypoEnabled(), isTrue);
      });

      test('alarm hypo enabled returns false when stored', () async {
        when(() => mockStorage.read(key: 'alarm_hypo_enabled'))
            .thenAnswer((_) async => 'false');

        expect(await service.isAlarmHypoEnabled(), isFalse);
      });

      test('alarm hypo threshold defaults to 3.9', () async {
        when(() => mockStorage.read(key: 'alarm_hypo_threshold'))
            .thenAnswer((_) async => null);

        expect(await service.getAlarmHypoThreshold(), equals(3.9));
      });

      test('alarm hyper threshold defaults to 10.0', () async {
        when(() => mockStorage.read(key: 'alarm_hyper_threshold'))
            .thenAnswer((_) async => null);

        expect(await service.getAlarmHyperThreshold(), equals(10.0));
      });

      test('crash reporting defaults to false', () async {
        when(() => mockStorage.read(key: 'crash_reporting_enabled'))
            .thenAnswer((_) async => null);

        expect(await service.isCrashReportingEnabled(), isFalse);
      });

      test('biometric auth defaults to false', () async {
        when(() => mockStorage.read(key: 'biometric_auth_enabled'))
            .thenAnswer((_) async => null);

        expect(await service.isBiometricAuthEnabled(), isFalse);
      });

      // V3 DESIGN (dark-first): default motivu je 'dark', ne 'system'.
      // Viz `UserSettingsService.defaultThemeMode`. Test čekal 'system' ze
      // starší verze → padal na správné aplikaci.
      test('theme mode defaults to dark (dark-first design)', () async {
        when(() => mockStorage.read(key: 'theme_mode'))
            .thenAnswer((_) async => null);

        expect(await service.getThemeMode(), equals('dark'));
      });
    });
  });
}
