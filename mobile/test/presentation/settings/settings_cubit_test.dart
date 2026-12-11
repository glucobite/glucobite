import 'package:bloc_test/bloc_test.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/presentation/pages/settings/settings_cubit.dart';
import 'package:mobile/presentation/pages/settings/settings_state.dart';

import '../../helpers/mock_user_settings_service.dart';

class MockAuthRepository extends Mock implements AuthRepository {}

class MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class MockProfileRepository extends Mock implements ProfileRepository {}

void main() {
  late MockUserSettingsService mockSettings;
  late MockAuthRepository mockAuth;
  late MockAppSettingsNotifier mockAppNotifier;
  late MockProfileRepository mockProfileRepo;

  setUp(() {
    // Defaulty pro VŠECHNY metody UserSettingsService (produkční hodnoty) žijí
    // ve sdíleném helperu — přidání metody do služby už nerozbije tenhle
    // soubor. Tady zůstává jen to, co je pro Nastavení specifické.
    mockSettings = createMockUserSettingsService();
    mockAuth = MockAuthRepository();
    mockAppNotifier = MockAppSettingsNotifier();
    mockProfileRepo = MockProfileRepository();
    when(() => mockProfileRepo.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});

    when(() => mockAuth.logout()).thenAnswer((_) async {});

    // AppSettingsNotifier stubs.
    when(() => mockAppNotifier.setLocale(any())).thenAnswer((_) async {});
    when(() => mockAppNotifier.setThemeMode(any())).thenAnswer((_) async {});
  });

  SettingsCubit createCubit() => SettingsCubit(
        settingsService: mockSettings,
        authRepository: mockAuth,
        appSettingsNotifier: mockAppNotifier,
        lluService: LibreLinkUpService(),
        profileRepository: mockProfileRepo,
      );

  group('SettingsCubit', () {
    test('initial state isLoading', () {
      final cubit = createCubit();
      expect(cubit.state.isLoading, isTrue);
      cubit.close();
    });

    blocTest<SettingsCubit, SettingsState>(
      'loadSettings populates all fields',
      build: createCubit,
      act: (cubit) => cubit.loadSettings(),
      expect: () => [
        // loading = true
        isA<SettingsState>().having((s) => s.isLoading, 'isLoading', true),
        // loaded
        isA<SettingsState>()
            .having((s) => s.isLoading, 'isLoading', false)
            .having((s) => s.language, 'language', 'cs')
            .having((s) => s.glucoseUnit, 'glucoseUnit', 'mmol/L')
            .having((s) => s.alarmHypoThreshold, 'hypoThreshold', 3.9)
            .having((s) => s.alarmHyperThreshold, 'hyperThreshold', 10.0),
      ],
    );

    blocTest<SettingsCubit, SettingsState>(
      'setLanguage updates and persists',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setLanguage('en'),
      expect: () => [
        isA<SettingsState>().having((s) => s.language, 'language', 'en'),
      ],
      verify: (_) {
        verify(() => mockAppNotifier.setLocale('en')).called(1);
      },
    );

    blocTest<SettingsCubit, SettingsState>(
      'setThemeMode updates and persists',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setThemeMode('dark'),
      expect: () => [
        isA<SettingsState>().having((s) => s.themeMode, 'themeMode', 'dark'),
      ],
      verify: (_) {
        verify(() => mockAppNotifier.setThemeMode('dark')).called(1);
      },
    );

    blocTest<SettingsCubit, SettingsState>(
      'setAlarmHypoEnabled toggles off',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setAlarmHypoEnabled(false),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.alarmHypoEnabled, 'hypoEnabled', false),
      ],
      verify: (_) {
        verify(() => mockSettings.setAlarmHypoEnabled(false)).called(1);
      },
    );

    blocTest<SettingsCubit, SettingsState>(
      'setAlarmHypoThreshold updates value',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setAlarmHypoThreshold(3.5),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.alarmHypoThreshold, 'hypoThreshold', 3.5),
      ],
    );

    blocTest<SettingsCubit, SettingsState>(
      'setAlarmHyperThreshold updates value',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setAlarmHyperThreshold(12.0),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.alarmHyperThreshold, 'hyperThreshold', 12.0),
      ],
    );

    // V6-Z (PREDAT V4-4, Q19 B): test „setCrashReportingEnabled toggles on“
    // odstraněn spolu s mrtvým kódem — přepínač v Nastavení už neexistuje
    // (hlídá `nastaveni_souhlasy_2026_09_2x_test.dart`).

    blocTest<SettingsCubit, SettingsState>(
      'setBiometricAuthEnabled toggles on',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setBiometricAuthEnabled(true),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.biometricAuthEnabled, 'biometricAuth', true),
      ],
    );

    blocTest<SettingsCubit, SettingsState>(
      'setSensorType updates and persists',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setSensorType('libre3'),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.sensorType, 'sensorType', 'libre3'),
      ],
      verify: (_) {
        verify(() => mockSettings.setSensorType('libre3')).called(1);
      },
    );

    blocTest<SettingsCubit, SettingsState>(
      'setPenType updates and persists',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setPenType('novopen6'),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.penType, 'penType', 'novopen6'),
      ],
    );

    blocTest<SettingsCubit, SettingsState>(
      'setAlarmRapidRiseEnabled toggles',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setAlarmRapidRiseEnabled(false),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.alarmRapidRiseEnabled, 'rapidRise', false),
      ],
    );

    blocTest<SettingsCubit, SettingsState>(
      'setAlarmRapidFallEnabled toggles',
      build: createCubit,
      seed: () => const SettingsState(isLoading: false),
      act: (cubit) => cubit.setAlarmRapidFallEnabled(false),
      expect: () => [
        isA<SettingsState>()
            .having((s) => s.alarmRapidFallEnabled, 'rapidFall', false),
      ],
    );

    test('logout calls auth repository', () async {
      final cubit = createCubit();
      await cubit.logout();
      verify(() => mockAuth.logout()).called(1);
      cubit.close();
    });

    test('resetWizard calls settings service', () async {
      final cubit = createCubit();
      await cubit.resetWizard();
      verify(() => mockSettings.resetWizard()).called(1);
      cubit.close();
    });
  });
}
