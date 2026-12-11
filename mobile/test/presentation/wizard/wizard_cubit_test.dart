import 'dart:ui';

import 'package:bloc_test/bloc_test.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../helpers/mock_user_settings_service.dart';

class MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class MockProfileRepository extends Mock implements ProfileRepository {}

void main() {
  // `completeWizard()` zapisuje prahy notifikací do SharedPreferences
  // (`_saveDefaultNotifThresholds`) → bez bindingu „Binding has not yet been
  // initialized" a bez mock hodnot by `SharedPreferences.getInstance()` spadl
  // na MissingPluginException.
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockUserSettingsService mockSettings;
  late MockAppSettingsNotifier mockAppNotifier;
  late MockProfileRepository mockProfileRepo;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    // Defaulty pro VŠECHNY metody UserSettingsService jsou ve sdíleném helperu
    // (produkční hodnoty) — test si přepíše jen to, co zkoumá.
    mockSettings = createMockUserSettingsService();
    mockAppNotifier = MockAppSettingsNotifier();
    mockProfileRepo = MockProfileRepository();
    when(() => mockProfileRepo.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
    // Wizard si tahá cíle i ze serveru (M3-003 prefill). null = „profil není",
    // takže zůstanou lokální hodnoty.
    when(() => mockProfileRepo.getProfile()).thenAnswer((_) async => null);

    // AppSettingsNotifier stubs.
    when(() => mockAppNotifier.setLocale(any())).thenAnswer((_) async {});
    when(() => mockAppNotifier.setThemeMode(any())).thenAnswer((_) async {});
  });

  WizardCubit createCubit() => WizardCubit(
        settingsService: mockSettings,
        appSettingsNotifier: mockAppNotifier,
        lluService: LibreLinkUpService(),
        profileRepository: mockProfileRepo,
      );

  group('WizardCubit', () {
    test('initial state has step 0', () {
      final cubit = createCubit();
      expect(cubit.state.currentStep, equals(0));
      expect(cubit.state.isFirstStep, isTrue);
      cubit.close();
    });

    blocTest<WizardCubit, WizardState>(
      'loadExisting populates state from settings',
      build: () {
        when(() => mockSettings.getLanguage()).thenAnswer((_) async => 'en');
        when(() => mockSettings.getSensorType())
            .thenAnswer((_) async => 'libre3');
        return createCubit();
      },
      act: (cubit) => cubit.loadExisting(),
      expect: () => [
        isA<WizardState>()
            .having((s) => s.language, 'language', 'en')
            .having((s) => s.sensorType, 'sensorType', 'libre3'),
      ],
    );

    blocTest<WizardCubit, WizardState>(
      'v1NextStep increments currentStep',
      build: createCubit,
      act: (cubit) => cubit.v1NextStep(),
      expect: () => [
        isA<WizardState>().having((s) => s.currentStep, 'currentStep', 1),
      ],
    );

    blocTest<WizardCubit, WizardState>(
      'v1PreviousStep decrements currentStep',
      build: createCubit,
      seed: () => const WizardState(currentStep: 2),
      act: (cubit) => cubit.v1PreviousStep(),
      expect: () => [
        isA<WizardState>().having((s) => s.currentStep, 'currentStep', 1),
      ],
    );

    blocTest<WizardCubit, WizardState>(
      'v1PreviousStep does nothing at step 0',
      build: createCubit,
      act: (cubit) => cubit.v1PreviousStep(),
      expect: () => <WizardState>[],
    );

    blocTest<WizardCubit, WizardState>(
      'v1NextStep does nothing at last step',
      build: createCubit,
      seed: () => const WizardState(currentStep: WizardState.totalSteps - 1),
      act: (cubit) => cubit.v1NextStep(),
      expect: () => <WizardState>[],
    );

    blocTest<WizardCubit, WizardState>(
      'setLanguage updates state and persists',
      build: createCubit,
      act: (cubit) => cubit.setLanguage('sk'),
      expect: () => [
        isA<WizardState>().having((s) => s.language, 'language', 'sk'),
      ],
      verify: (_) {
        verify(() => mockAppNotifier.setLocale('sk')).called(1);
      },
    );

    blocTest<WizardCubit, WizardState>(
      'setPenType updates state and persists',
      build: createCubit,
      act: (cubit) => cubit.setPenType('novopen6'),
      expect: () => [
        isA<WizardState>().having((s) => s.penType, 'penType', 'novopen6'),
      ],
      verify: (_) {
        verify(() => mockSettings.setPenType('novopen6')).called(1);
      },
    );

    blocTest<WizardCubit, WizardState>(
      'setSensorType updates state and persists',
      build: createCubit,
      act: (cubit) => cubit.setSensorType('dexcom_g7'),
      expect: () => [
        isA<WizardState>()
            .having((s) => s.sensorType, 'sensorType', 'dexcom_g7'),
      ],
      verify: (_) {
        verify(() => mockSettings.setSensorType('dexcom_g7')).called(1);
      },
    );

    blocTest<WizardCubit, WizardState>(
      'completeWizard sets flag and emits saving states',
      build: createCubit,
      act: (cubit) => cubit.completeWizard(),
      expect: () => [
        isA<WizardState>().having((s) => s.isSaving, 'isSaving', true),
        isA<WizardState>().having((s) => s.isSaving, 'isSaving', false),
      ],
      verify: (_) {
        verify(() => mockSettings.setWizardCompleted(true)).called(1);
      },
    );

    // P1-1 (2026-08): dřív tu bylo holé `return` — tlačítko „Přihlásit"
    // po klepnutí mlčky nic neudělalo a uživatel neměl jak zjistit proč.
    blocTest<WizardCubit, WizardState>(
      'lluLogin s prázdnými poli ŘEKNE proč (nemlčí)',
      build: createCubit,
      act: (cubit) => cubit.lluLogin(),
      expect: () => [
        isA<WizardState>()
            .having((s) => s.lluStatus, 'lluStatus', LluLoginStatus.error)
            .having(
              (s) => s.lluError,
              'lluError',
              WizardCubit.lluMissingCredentials,
            ),
      ],
      verify: (_) {
        // Bez údajů se NESMÍ nic ukládat ani volat síť.
        verifyNever(() => mockSettings.setLluEmail(any()));
        verifyNever(() => mockSettings.setLluPassword(any()));
      },
    );

    blocTest<WizardCubit, WizardState>(
      'lluLogin s vyplněným e-mailem, ale bez hesla → stejná hláška',
      build: createCubit,
      act: (cubit) {
        cubit.setLluEmail('kdo@example.com');
        return cubit.lluLogin();
      },
      skip: 1, // první emit je jen zápis e-mailu do stavu
      expect: () => [
        isA<WizardState>().having(
          (s) => s.lluError,
          'lluError',
          WizardCubit.lluMissingCredentials,
        ),
      ],
    );

    blocTest<WizardCubit, WizardState>(
      'v1SkipWizard marks wizard as completed',
      build: createCubit,
      act: (cubit) => cubit.v1SkipWizard(),
      expect: () => [
        isA<WizardState>().having((s) => s.isSaving, 'isSaving', true),
        isA<WizardState>().having((s) => s.isSaving, 'isSaving', false),
      ],
      verify: (_) {
        verify(() => mockSettings.setWizardCompleted(true)).called(1);
      },
    );

    test('detectLanguage sets supported locale', () {
      final cubit = createCubit();
      cubit.detectLanguage(const Locale('sk'));
      expect(cubit.state.language, equals('sk'));
      cubit.close();
    });

    test('detectLanguage ignores unsupported locale', () {
      final cubit = createCubit();
      cubit.detectLanguage(const Locale('de'));
      expect(cubit.state.language, equals('cs')); // default unchanged
      cubit.close();
    });

    blocTest<WizardCubit, WizardState>(
      // V6-Z (PREDAT V2a-12): cíle se PŘEVÁDĚJÍ (WST01, Q2m), nepřepisují na
      // výchozí — 3,8/7,8 mmol/l ⇒ 68/140 mg/dl (hodnoty výchozích sedí náhodou).
      'setGlucoseUnit switches to mg/dL and converts targets (Q2m)',
      build: createCubit,
      act: (cubit) => cubit.setGlucoseUnit('mg/dL'),
      expect: () => [
        isA<WizardState>()
            .having((s) => s.glucoseUnit, 'glucoseUnit', 'mg/dL')
            .having(
              (s) => s.glucoseTargetLow,
              'low',
              WizardState.defaultLowMgDl,
            )
            .having(
              (s) => s.glucoseTargetHigh,
              'high',
              WizardState.defaultHighMgDl,
            ),
      ],
    );

    test('canSkip is false at step 0, true at step 1+', () {
      expect(const WizardState(currentStep: 0).canSkip, isFalse);
      expect(const WizardState(currentStep: 1).canSkip, isTrue);
      expect(const WizardState(currentStep: 3).canSkip, isTrue);
    });

    test('isLastStep is true only at final step', () {
      expect(
        const WizardState(currentStep: WizardState.totalSteps - 1).isLastStep,
        isTrue,
      );
      expect(const WizardState(currentStep: 0).isLastStep, isFalse);
    });
  });

  // ════════════════════════════════════════════════════════════════════════
  // 2026-09-02: průvodce zapisuje prahy, které NEMÁ ve svém UI. Uživatel je
  // nikdy neviděl → nemůže to být jeho vědomé rozhodnutí. Musí se označit
  // jako VÝCHOZÍ ZÁSTUPKA, jinak je pozdější `AppSettingsSyncService.pull()`
  // (`onlyMissing`) považuje za uživatelovy a NIKDY je nedoplní ze serveru.
  // ════════════════════════════════════════════════════════════════════════
  group('completeWizard × marker výchozích zástupek', () {
    test('prahy zapsané za uživatele jsou označené jako zástupky', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final cubit = createCubit();

      await cubit.completeWizard();

      final prefs = await SharedPreferences.getInstance();
      for (final key in [
        PrefKeys.notifRapidRiseThreshold,
        PrefKeys.notifRapidFallThreshold,
        PrefKeys.notifSignalLossMinutes,
      ]) {
        expect(
          AppSettingsSyncService.isSeededDefault(prefs, key),
          isTrue,
          reason: '$key musí být označen jako výchozí zástupka',
        );
      }
      // A tím pádem se ani nesmí pushnout na server (přemazalo by to zálohu).
      expect(
        AppSettingsSyncService.readStatus(prefs).thresholdsMayBeDefaults,
        isTrue,
      );
      await cubit.close();
    });

    test('opakovaný průvodce NEPŘEPÍŠE uživatelovu ztrátu signálu', () async {
      // ⛔ Regrese, kterou to zavírá: `notif_signal_loss_minutes` se zapisoval
      // BEZPODMÍNEČNĚ → každé projití průvodce (jde spustit z Nastavení)
      // srazilo uživatelových 30 min zpátky na 15, tiše.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.notifSignalLossMinutes: 30,
      });
      final cubit = createCubit();

      await cubit.completeWizard();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt(PrefKeys.notifSignalLossMinutes), 30);
      expect(
        AppSettingsSyncService.isSeededDefault(
          prefs, PrefKeys.notifSignalLossMinutes,
        ),
        isFalse,
      );
      await cubit.close();
    });
  });
}
