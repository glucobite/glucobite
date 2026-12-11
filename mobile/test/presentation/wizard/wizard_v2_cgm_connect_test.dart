// Wizard v2 — připojení CGM se odehraje UVNITŘ wizardu (P0-1, P0-3).
//
// Co se hlídá a proč:
//   1. Dexcom větev kroku „Připojení senzoru" vykreslí VESTAVĚNOU dlaždici
//      `DexcomConnectionTile` — tutéž, jaká je v Nastavení. Do 2026-08-06 tu
//      bylo `context.push('/sensor-dexcom')`, jenže globální redirect vrací
//      nedokončený wizard zpátky na `/wizard` → slepá větev a JEDINÁ cesta ke
//      CGM ve wizardu. Test proto ověřuje, že se připojovací UI otevře, aniž by
//      se z wizardu kamkoli navigovalo (v tomhle stromu žádný router není —
//      kdyby se `push` vrátil, test spadne na „no GoRouter found").
//   2. Nápověda, na které lidé s G7 reálně ztroskotávají (Share + aspoň jeden
//      sledující, Account ID z uam2.dexcom.com), je z wizardu vidět.
//   3. Prázdný LibreLinkUp formulář ŘEKNE PROČ (P1-1) — dřív tlačítko mlčelo.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_cgm_connect_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/cgm_connect_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/widgets/dexcom_connection_tile.dart';

import '../../helpers/mock_user_settings_service.dart';

/// `pumpAndSettle` tu použít NELZE: krok obsahuje živou kartu s glykémií a ta
/// točí `CircularProgressIndicator`, dokud hodnota nedorazí — animace nikdy
/// „nedosedne". Pár ručních snímků stačí na dokončení `Future`s i přechodu
/// dialogu.
Future<void> _settle(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 350));
  await tester.pump(const Duration(milliseconds: 350));
}

class MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class MockProfileRepository extends Mock implements ProfileRepository {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockUserSettingsService settings;
  late MockAppSettingsNotifier notifier;
  late MockProfileRepository profile;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    settings = createMockUserSettingsService();
    notifier = MockAppSettingsNotifier();
    profile = MockProfileRepository();
    when(() => notifier.setLocale(any())).thenAnswer((_) async {});
    when(() => profile.getProfile()).thenAnswer((_) async => null);
    when(() => profile.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
  });

  WizardCubit cubit() => WizardCubit(
        settingsService: settings,
        appSettingsNotifier: notifier,
        lluService: LibreLinkUpService(),
        profileRepository: profile,
      );

  Widget host(WizardCubit c) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: BlocProvider<WizardCubit>.value(
          value: c,
          child: Scaffold(
            body: SingleChildScrollView(
              child: Builder(
                builder: (context) => const CgmConnectStep().build(context),
              ),
            ),
          ),
        ),
      );

  testWidgets('Dexcom se připojuje PŘÍMO v kroku wizardu (žádná navigace ven)',
      (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(host(c));
    await _settle(tester);

    // Vestavěná dlaždice — tatáž, jakou má Nastavení → Senzory.
    expect(find.byType(DexcomConnectionTile), findsOneWidget);

    await tester.tap(find.text('Připojit Dexcom'));
    await _settle(tester);

    // Přihlašovací dialog je nad wizardem, ne na jiné routě: krok wizardu
    // (nadpis) je pořád ve stromu.
    expect(find.byType(AlertDialog), findsOneWidget);
    expect(find.byType(DexcomConnectionTile), findsOneWidget);

    // P0-3: nápověda, na které to lidem s G7 padá, je vidět rovnou tady.
    expect(
      find.textContaining('sledujícího', findRichText: true),
      findsWidgets,
    );
    expect(
      find.textContaining('uam2.dexcom.com', findRichText: true),
      findsWidgets,
    );

    await tester.pumpWidget(const SizedBox.shrink()); // uklidí časovače
    await c.close();
  });

  testWidgets('prázdný LibreLinkUp formulář řekne PROČ se nic nestalo',
      (tester) async {
    final c = cubit();
    await c.setSensorType('libre2');
    await tester.pumpWidget(host(c));
    await _settle(tester);

    // Nic vyplněného → klepnutí na „Přihlásit k LibreLinkUp".
    await tester.tap(find.text('Přihlásit k LibreLinkUp'));
    await tester.pump();

    expect(
      find.text('Vyplňte e-mail i heslo — bez nich se přihlásit nedá.'),
      findsOneWidget,
    );

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });
}
