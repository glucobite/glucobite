// Wizard v2 — shell: průchod kroky + Android tlačítko Zpět (P1-4).
//
// Co se hlídá:
//   1. Volba „Dexcom" v kroku 2 vede v kroku 3 na VESTAVĚNÉ připojení
//      (`DexcomConnectionTile`) — uživatel se ke CGM dostane, aniž by wizard
//      opustil. Kdyby se vrátilo `context.push('/sensor-dexcom')`, test spadne
//      („no GoRouter found in context"), protože v tomhle stromu router není.
//   2. Systémové Zpět uvnitř wizardu = KROK zpět.
//   3. Systémové Zpět na PRVNÍM kroku aplikaci NEZAVŘE (do 2026-08 zavíralo).
//      Wizard je tvrdá brána — ven se jde jen dokončením — takže se jen řekne
//      proč. Použit `PopScope`, ne `BackButtonListener`: gotcha o
//      `BackButtonListener` platí pro `StatefulShellRoute`, ve kterém wizard
//      NENÍ (viz komentář ve `wizard_v2_page.dart`).
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_page_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_v2_page.dart';
import 'package:mobile/presentation/widgets/dexcom_connection_tile.dart';

import '../../helpers/mock_user_settings_service.dart';

class MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class MockProfileRepository extends Mock implements ProfileRepository {}

class MockAppSettingsSyncService extends Mock
    implements AppSettingsSyncService {}

/// Krok wizardu obsahuje živou kartu s glykémií — ta točí spinner, dokud
/// hodnota nedorazí, takže `pumpAndSettle` by nikdy nedosedl.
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

    final notifier = MockAppSettingsNotifier();
    when(() => notifier.setLocale(any())).thenAnswer((_) async {});
    final profile = MockProfileRepository();
    when(() => profile.getProfile()).thenAnswer((_) async => null);
    when(() => profile.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
    final sync = MockAppSettingsSyncService();
    when(() => sync.pull(onlyMissing: any(named: 'onlyMissing')))
        .thenAnswer((_) async => 0);

    put<UserSettingsService>(settings);
    put<AppSettingsNotifier>(notifier);
    put<ProfileRepository>(profile);
    put<AppSettingsSyncService>(sync);
    put<LibreLinkUpService>(LibreLinkUpService());
  });

  tearDown(() async {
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

  Widget app() => const MaterialApp(
        locale: Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: WizardV2Page(),
      );

  testWidgets('tester dojde ke CGM připojení, aniž by opustil wizard',
      (tester) async {
    await tester.pumpWidget(app());
    await _settle(tester);

    // 1. Vítejte → Další
    expect(find.text('Vítejte v GlucoBite 👋'), findsWidgets);
    await tester.tap(find.text('Další'));
    await _settle(tester);

    // 2. Odkud berete glykémii → Dexcom
    await tester.tap(find.text('Dexcom'));
    await _settle(tester);
    await tester.tap(find.text('Další'));
    await _settle(tester);

    // 3. Připojení senzoru — dlaždice je TADY, žádná navigace ven.
    expect(find.byType(DexcomConnectionTile), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('systémové Zpět: uvnitř krok zpět, na prvním kroku NEZAVŘE app',
      (tester) async {
    await tester.pumpWidget(app());
    await _settle(tester);

    await tester.tap(find.text('Další'));
    await _settle(tester);
    expect(find.text('Odkud berete glykémii?'), findsWidgets);

    // Zpět z druhého kroku → zpátky na uvítání.
    await tester.binding.handlePopRoute();
    await _settle(tester);
    expect(find.text('Vítejte v GlucoBite 👋'), findsWidgets);

    // Zpět na prvním kroku → wizard se NEOPUSTÍ, jen se řekne proč.
    await tester.binding.handlePopRoute();
    await _settle(tester);
    expect(find.text('Vítejte v GlucoBite 👋'), findsWidgets);
    expect(
      find.textContaining('Nastavení dokončete'),
      findsOneWidget,
    );

    await tester.pumpWidget(const SizedBox.shrink());
  });
}
