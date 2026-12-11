// Wizard v2 — závěrečné shrnutí NELŽE (P1-3) a odmítnutá oprávnění se v něm
// objeví (druhá půlka P0-2).
//
// Proč to má vlastní test: shrnutí je poslední pojistka celého návrhu. Když
// jde ve wizardu všechno přeskočit, musí člověk na konci vidět, co mu
// doopravdy nefunguje. Do 2026-08 hlásilo „Senzor: Dexcom" jen podle VOLBY ze
// druhého kroku — i když se uživatel nikdy nepřipojil a žádná data nechodila.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_summary_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_setup_status.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';

import '../../helpers/mock_user_settings_service.dart';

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

  Widget host(WizardCubit c, WizardSetupStatusLoader loader) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: BlocProvider<WizardCubit>.value(
          value: c,
          child: Scaffold(
            body: SingleChildScrollView(
              child: Builder(
                builder: (context) =>
                    SummaryStep(statusLoader: loader).build(context),
              ),
            ),
          ),
        ),
      );

  WizardSetupStatusLoader loaderOf({
    required bool? cgmConnected,
    required bool? notifications,
    required bool? battery,
    bool? icr = true,
    // 2026-09-01: výchozí „funguje", aby testy, které Nerušit neřeší, měřily
    // jen to své. Vlastní chování řádku má test níž.
    bool? dnd = true,
  }) =>
      (sensorType) async => WizardSetupStatus(
            sensorType: sensorType,
            cgmConnected: cgmConnected,
            notificationsGranted: notifications,
            batteryExempt: battery,
            icrSet: icr,
            dndBypassActive: dnd,
          );

  group('WizardSetupStatus', () {
    test('„zvoleno" ještě není „funguje"', () {
      const chosenOnly = WizardSetupStatus(
        sensorType: 'dexcom',
        cgmConnected: false,
        notificationsGranted: true,
        batteryExempt: true,
      );
      expect(chosenOnly.cgmChosen, isTrue);
      expect(chosenOnly.hasWarnings, isTrue);
    });

    test('„nevíme" se za problém NEpovažuje (nestraší bez důvodu)', () {
      const unknown = WizardSetupStatus(
        sensorType: 'dexcom',
        cgmConnected: null,
        notificationsGranted: null,
        batteryExempt: null,
      );
      expect(unknown.hasWarnings, isFalse);
    });

    // 2026-09-01: chybějící ICR = kalkulačka nespočítá dávku na jídlo. Je to
    // problém, o kterém se člověk musí dozvědět TEĎ, ne až u prvního jídla.
    test('chybějící ICR je varování; „nevíme" o ICR není', () {
      const missing = WizardSetupStatus(
        sensorType: 'dexcom',
        cgmConnected: true,
        notificationsGranted: true,
        batteryExempt: true,
        icrSet: false,
      );
      expect(missing.hasWarnings, isTrue);

      const unknownIcr = WizardSetupStatus(
        sensorType: 'dexcom',
        cgmConnected: true,
        notificationsGranted: true,
        batteryExempt: true,
        icrSet: null,
      );
      expect(unknownIcr.hasWarnings, isFalse);
    });

    // 2026-09-01: režim Nerušit umlčí noční hypo alarm. Je to varování stejné
    // váhy jako chybějící oprávnění — a „nevíme" jím ⛔ NENÍ.
    test('umlčující Nerušit je varování; „nevíme" o Nerušit není', () {
      const silenced = WizardSetupStatus(
        sensorType: 'dexcom',
        cgmConnected: true,
        notificationsGranted: true,
        batteryExempt: true,
        dndBypassActive: false,
      );
      expect(silenced.hasWarnings, isTrue);

      const unknownDnd = WizardSetupStatus(
        sensorType: 'dexcom',
        cgmConnected: true,
        notificationsGranted: true,
        batteryExempt: true,
        dndBypassActive: null,
      );
      expect(unknownDnd.hasWarnings, isFalse);
    });
  });

  testWidgets('zvolený, ale nepřipojený Dexcom = varování + „Dodělat"',
      (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(
      host(
        c,
        loaderOf(cgmConnected: false, notifications: true, battery: true),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Dexcom — jen zvoleno, připojení zatím nefunguje'),
      findsOneWidget,
    );
    expect(find.text('Dexcom — připojeno, data chodí'), findsNothing);
    expect(find.text('Dodělat'), findsWidgets);

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });

  testWidgets('připojený Dexcom = zelený řádek bez tlačítka „Dodělat"',
      (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(
      host(
        c,
        loaderOf(cgmConnected: true, notifications: true, battery: true),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Dexcom — připojeno, data chodí'), findsOneWidget);
    expect(find.text('Dodělat'), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });

  testWidgets('odmítnutá oprávnění se ve shrnutí OBJEVÍ jako varování',
      (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(
      host(
        c,
        loaderOf(cgmConnected: true, notifications: false, battery: false),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Upozornění nejsou povolená — žádné vám nepřijde'),
      findsOneWidget,
    );
    expect(
      find.text('Běh na pozadí není povolený — v noci vás systém uspí'),
      findsOneWidget,
    );
    // A hlavně: shrnutí se pořád VYKRESLÍ a „Hotovo" (spodní lišta shellu)
    // nic neblokuje — tenhle krok žádnou bránu nemá.
    expect(find.text('Shrnutí'), findsWidgets);

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });

  // ⭐ Jádro opravy z 1. 9. 2026: bez ICR kalkulačka dávku na jídlo nespočítá.
  // Do téhle změny se to uživatel dozvěděl až ve chvíli, kdy si chtěl píchnout.
  testWidgets('chybějící ICR je ve shrnutí vidět i s cestou k nápravě',
      (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(
      host(
        c,
        loaderOf(
          cgmConnected: true,
          notifications: true,
          battery: true,
          icr: false,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('ICR chybí — dávku na jídlo aplikace nespočítá'),
      findsOneWidget,
    );
    expect(find.text('Dodělat'), findsWidgets);

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });

  testWidgets('vyplněné ICR = zelený řádek bez „Dodělat"', (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(
      host(
        c,
        loaderOf(cgmConnected: true, notifications: true, battery: true),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Kalkulačka dávky: ICR je vyplněné'), findsOneWidget);
    expect(find.text('Dodělat'), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });

  // ⭐ 2026-09-01: bez výjimky z „Nerušit" telefon noční hypo alarm umlčí.
  // Do téhle změny o tom shrnutí mlčelo — tester odešel s pocitem hotovo.
  testWidgets('umlčující „Nerušit" je ve shrnutí vidět i s cestou k nápravě',
      (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(
      host(
        c,
        loaderOf(
          cgmConnected: true,
          notifications: true,
          battery: true,
          dnd: false,
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Režim „Nerušit“ noční alarm na nízkou glykémii umlčí'),
      findsOneWidget,
    );
    expect(find.text('Dodělat'), findsWidgets);

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });

  testWidgets('funkční „Nerušit" = zelený řádek bez „Dodělat"', (tester) async {
    final c = cubit();
    await c.setSensorType('dexcom');
    await tester.pumpWidget(
      host(
        c,
        loaderOf(cgmConnected: true, notifications: true, battery: true),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Režim „Nerušit“: noční alarm na nízkou glykémii vás probudí'),
      findsOneWidget,
    );
    expect(find.text('Dodělat'), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
    await c.close();
  });
}
