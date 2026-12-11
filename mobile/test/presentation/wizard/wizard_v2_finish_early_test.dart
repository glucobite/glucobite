// Wizard v2 — rozdělení „nutné hned" vs „doplníme později" (analýza §6).
//
// Proč to vzniklo: původní tvrdá brána pouštěla do aplikace až posledním
// krokem. Pro prvního externího testera je dvacetikrokový formulář důvod
// odpadnout dřív, než uvidí první glykémii. Nově je povinné jen to, bez čeho
// appka nefunguje, a od prvního NEPOVINNÉHO kroku se nabízí „Dokončit teď".
//
// Co se hlídá:
//   1. Na povinných krocích se „Dokončit teď" NEUKAZUJE (brána drží).
//   2. Na prvním nepovinném kroku se ukáže.
//   3. Dokončení jde přes `completeWizard` → `setWizardCompleted(true)`.
//      (Kdyby to šlo zkratkou mimo něj, tester by se dostal do appky bez
//      zapsaných prahů notifikací, tedy bez alarmů.)
//   4. `WizardController.canFinishHere` respektuje pořadí „povinné napřed".
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_finish_early_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/target_range_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/thresholds_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/welcome_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_v2_page.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

class _MockAppSettingsSyncService extends Mock
    implements AppSettingsSyncService {}

/// Krok připojení CGM točí spinner „čekáme na první hodnotu", takže
/// `pumpAndSettle` by nikdy nedosedl.
Future<void> _settle(WidgetTester tester) async {
  await tester.pump();
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 350));
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final getIt = GetIt.instance;
  late MockUserSettingsService settings;

  void put<T extends Object>(T instance) {
    if (getIt.isRegistered<T>()) getIt.unregister<T>();
    getIt.registerSingleton<T>(instance);
  }

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    settings = createMockUserSettingsService();

    final notifier = _MockAppSettingsNotifier();
    when(() => notifier.setLocale(any())).thenAnswer((_) async {});
    final profile = _MockProfileRepository();
    when(() => profile.getProfile()).thenAnswer((_) async => null);
    when(() => profile.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
    final sync = _MockAppSettingsSyncService();
    when(() => sync.pull(onlyMissing: any(named: 'onlyMissing')))
        .thenAnswer((_) async => 0);

    put<UserSettingsService>(settings);
    put<AppSettingsNotifier>(notifier);
    put<ProfileRepository>(profile);
    put<AppSettingsSyncService>(sync);
    put<LibreLinkUpService>(LibreLinkUpService());
  });

  tearDown(() {
    for (final unregister in <void Function()>[
      () => getIt.unregister<UserSettingsService>(),
      () => getIt.unregister<AppSettingsNotifier>(),
      () => getIt.unregister<ProfileRepository>(),
      () => getIt.unregister<AppSettingsSyncService>(),
      () => getIt.unregister<LibreLinkUpService>(),
    ]) {
      unregister();
    }
  });

  /// Minimální router: wizard + cíl `dashboard`. Bez něj by `_finish()`
  /// spadl na „No GoRouter found in context" — a my chceme ověřit i to, že
  /// dokončení uživatele reálně pustí dál.
  Widget app() {
    final router = GoRouter(
      routes: [
        GoRoute(path: '/', builder: (_, __) => const WizardV2Page()),
        GoRoute(
          path: '/dashboard',
          name: 'dashboard',
          builder: (_, __) => const Scaffold(body: Text('PŘEHLED')),
        ),
      ],
    );
    return MaterialApp.router(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      routerConfig: router,
    );
  }

  testWidgets('„Dokončit teď" se objeví až za povinnými kroky',
      (tester) async {
    await tester.pumpWidget(app());
    await _settle(tester);

    // Povinné kroky: uvítání → zdroj CGM → připojení → (baterie jen Android,
    // v testu se neukáže) → cílové rozmezí. Tady „Dokončit teď" být NESMÍ.
    expect(find.text('Dokončit teď'), findsNothing);
    for (var i = 0; i < 3; i++) {
      await tester.tap(find.text('Další'));
      await _settle(tester);
      expect(
        find.text('Dokončit teď'),
        findsNothing,
        reason: 'na povinném kroku ${i + 2} se dokončit nesmí',
      );
    }

    // Po cílovém rozmezí následuje první NEPOVINNÝ krok (prahy trendu).
    await tester.tap(find.text('Další'));
    await _settle(tester);
    expect(find.text('Prahy trendu'), findsWidgets);
    expect(find.text('Dokončit teď'), findsOneWidget);

    // A dokončí se řádně přes `completeWizard` (zapíše i prahy notifikací) —
    // NE přes `v1SkipWizard`, který by prahy nezapsal a tester by skončil
    // v aplikaci bez alarmů.
    await tester.tap(find.text('Dokončit teď'));
    await _settle(tester);
    verify(() => settings.setWizardCompleted(true)).called(1);
    // …a uživatel se opravdu dostane dál, ne že jen zmizí tlačítko.
    expect(find.text('PŘEHLED'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('canFinishHere platí až od prvního nepovinného kroku', () async {
    final steps = <WizardStep>[
      const WelcomeStep(), // povinný
      const TargetRangeStep(), // povinný
      const ThresholdsStep(), // nepovinný
      const SummaryStep(), // nepovinný
    ];
    final controller = WizardController(steps: steps, settings: settings);

    expect(controller.firstOptionalIndex, 2);
    expect(controller.canFinishHere, isFalse);
    await controller.next();
    expect(controller.canFinishHere, isFalse);
    await controller.next();
    expect(controller.canFinishHere, isTrue);

    controller.dispose();
  });
}
