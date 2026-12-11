/// ════════════════════════════════════════════════════════════════════════
/// T1-16 / O8 A (29. 9. 2026) — souhlas s propojením v kroku „Připojení
/// senzoru" + pravdivý text obrazovky pro PRVNÍ udělení.
///
/// PROČ: nový uživatel s Dexcomem hned po průvodci viděl „Souhlasy se
/// změnily" s větou *„Text souhlasu, na který jste kdysi kývl(a), se
/// změnil"* — nikdy přitom nic neudělil. Průvodce uděloval jen
/// `analytics_diagnostics`; server u aktivní integrace bez souhlasu nastavil
/// `needs_reconsent` pro `third_party_integrations`.
///
/// CO SE HLÍDÁ
///   A) Průvodce, Dexcom, bez souhlasu ⇒ dlaždice připojení se ⛔ neukáže,
///      je tu výslovné zaškrtnutí (⛔ předzaškrtnuté) a právní text ze
///      serveru. Zaškrtnutí ⇒ `grant('third_party_integrations')` s verzí,
///      jazykem a otiskem ZE SERVERU ⇒ dlaždice se ukáže.
///   B) Souhlas už udělený ⇒ dlaždice rovnou, ⛔ žádný grant.
///   C) Udělení selže ⇒ dlaždice zůstane skrytá, uživatel dostane hlášku.
///   D) Libre: přihlášení k LibreLinkUp až po souhlasu.
///   E) ReconsentService: chybějící souhlas ⇒ položka `currentlyGranted=false`.
///   F) ReconsentPage pro nového uživatele ⛔ neříká „kdysi kývl(a)" ani
///      „Souhlasy se změnily"; klasický re-consent zůstává beze změny.
///
/// MUTACE: `WizardIntegrationConsentGate` vrací vždy `child` ⇒ A, D;
/// `_jenNeudelene` vždy `false` ⇒ F.
///
///     cd mobile && flutter test test/presentation/consents/t1a_souhlas_propojeni_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/reconsent_service.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/consents/reconsent_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/cgm_connect_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/widgets/dexcom_connection_tile.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockRepo extends Mock implements ConsentsRepository {}

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

const _ucel = 'third_party_integrations';

ConsentTexts _texty() => const ConsentTexts(
      version: 5,
      locale: 'cs',
      byPurpose: {
        _ucel: ConsentTextEntry(
          purpose: _ucel,
          title: 'Propojení se službami třetích stran',
          body: 'PRÁVNÍ ZNĚNÍ ZE SERVERU.',
          textHash: 'hash-3p',
          version: 3,
        ),
      },
    );

/// Viz `wizard_v2_cgm_connect_test.dart`: živá karta točí indikátor ⇒ ⛔
/// `pumpAndSettle`.
Future<void> _settle(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 350));
  await tester.pump(const Duration(milliseconds: 350));
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _MockRepo repo;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    repo = _MockRepo();
    when(() => repo.getTexts(locale: any(named: 'locale')))
        .thenAnswer((_) async => _texty());
    when(
      () => repo.grant(
        any(),
        version: any(named: 'version'),
        locale: any(named: 'locale'),
        textHash: any(named: 'textHash'),
      ),
    ).thenAnswer((_) async {});
    await GetIt.I.reset();
    GetIt.I.registerSingleton<ConsentsRepository>(repo);
  });

  tearDown(() async => GetIt.I.reset());

  group('Průvodce — krok „Připojení senzoru"', () {
    late MockUserSettingsService settings;
    late _MockAppSettingsNotifier notifier;
    late _MockProfileRepository profile;

    setUp(() {
      settings = createMockUserSettingsService();
      notifier = _MockAppSettingsNotifier();
      profile = _MockProfileRepository();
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

    testWidgets('A) bez souhlasu ⛔ dlaždice; zaškrtnutí ⇒ grant ze serveru',
        (tester) async {
      when(() => repo.getGrantedMap())
          .thenAnswer((_) async => <String, bool>{});
      final c = cubit();
      await c.setSensorType('dexcom');
      await tester.pumpWidget(host(c));
      await _settle(tester);

      expect(find.byType(DexcomConnectionTile), findsNothing);
      expect(find.byKey(const Key('t1a_cgm_souhlas')), findsOneWidget);
      final box = tester.widget<CheckboxListTile>(
        find.byKey(const Key('t1a_cgm_souhlas_zaskrtnout')),
      );
      expect(box.value, isFalse, reason: '⛔ nikdy předzaškrtnuté');

      // Právní text ze serveru jde rozbalit.
      await tester.tap(find.text('Celé znění souhlasu'));
      await _settle(tester);
      expect(find.text('PRÁVNÍ ZNĚNÍ ZE SERVERU.'), findsOneWidget);

      await tester.ensureVisible(
        find.byKey(const Key('t1a_cgm_souhlas_zaskrtnout')),
      );
      await tester.tap(find.byKey(const Key('t1a_cgm_souhlas_zaskrtnout')));
      await _settle(tester);

      verify(
        () => repo.grant(
          _ucel,
          version: '3',
          locale: 'cs',
          textHash: 'hash-3p',
        ),
      ).called(1);
      expect(find.byType(DexcomConnectionTile), findsOneWidget);

      await tester.pumpWidget(const SizedBox.shrink());
      await c.close();
    });

    testWidgets('B) souhlas už udělený ⇒ dlaždice rovnou, ⛔ grant',
        (tester) async {
      when(() => repo.getGrantedMap())
          .thenAnswer((_) async => <String, bool>{_ucel: true});
      final c = cubit();
      await c.setSensorType('dexcom');
      await tester.pumpWidget(host(c));
      await _settle(tester);

      expect(find.byType(DexcomConnectionTile), findsOneWidget);
      expect(find.byKey(const Key('t1a_cgm_souhlas')), findsNothing);
      verifyNever(
        () => repo.grant(
          any(),
          version: any(named: 'version'),
          locale: any(named: 'locale'),
          textHash: any(named: 'textHash'),
        ),
      );

      await tester.pumpWidget(const SizedBox.shrink());
      await c.close();
    });

    testWidgets('C) udělení selže ⇒ dlaždice skrytá + hláška',
        (tester) async {
      when(() => repo.getGrantedMap())
          .thenAnswer((_) async => <String, bool>{});
      when(
        () => repo.grant(
          any(),
          version: any(named: 'version'),
          locale: any(named: 'locale'),
          textHash: any(named: 'textHash'),
        ),
      ).thenThrow(Exception('offline'));
      final c = cubit();
      await c.setSensorType('dexcom');
      await tester.pumpWidget(host(c));
      await _settle(tester);

      await tester.ensureVisible(
        find.byKey(const Key('t1a_cgm_souhlas_zaskrtnout')),
      );
      await tester.tap(find.byKey(const Key('t1a_cgm_souhlas_zaskrtnout')));
      await _settle(tester);

      expect(find.byType(DexcomConnectionTile), findsNothing);
      expect(find.byType(SnackBar), findsOneWidget);

      await tester.pumpWidget(const SizedBox.shrink());
      await c.close();
    });

    testWidgets('D) Libre: přihlášení k LibreLinkUp až po souhlasu',
        (tester) async {
      when(() => repo.getGrantedMap())
          .thenAnswer((_) async => <String, bool>{});
      final c = cubit();
      await c.setSensorType('libre2');
      await tester.pumpWidget(host(c));
      await _settle(tester);

      expect(find.text('Přihlásit k LibreLinkUp'), findsNothing);
      await tester.ensureVisible(
        find.byKey(const Key('t1a_cgm_souhlas_zaskrtnout')),
      );
      await tester.tap(find.byKey(const Key('t1a_cgm_souhlas_zaskrtnout')));
      await _settle(tester);
      expect(find.text('Přihlásit k LibreLinkUp'), findsOneWidget);

      await tester.pumpWidget(const SizedBox.shrink());
      await c.close();
    });
  });

  group('Obrazovka souhlasů — první udělení', () {
    ConsentSnapshot snapshot(ConsentState s) => ConsentSnapshot(
          states: [s],
          stopped: const [],
          lhuta: const LhutaObnoveni(),
        );

    test('E) chybějící souhlas ⇒ currentlyGranted = false', () async {
      when(() => repo.getSnapshot()).thenAnswer(
        (_) async => snapshot(
          const ConsentState(
            purpose: _ucel,
            granted: false,
            needsReconsent: true,
          ),
        ),
      );
      final prompt = await ReconsentService(repository: repo).check();
      expect(prompt, isNotNull);
      expect(prompt!.items.single.purpose, _ucel);
      expect(prompt.items.single.currentlyGranted, isFalse);
    });

    Future<void> otevri(WidgetTester tester, ReconsentPrompt prompt) async {
      tester.view.physicalSize = const Size(1200, 3000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        MaterialApp(
          home: ReconsentPage(
            prompt: prompt,
            repository: repo,
            service: ReconsentService(repository: repo),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    ReconsentPrompt prompt({required bool udeleno}) => ReconsentPrompt(
          version: 5,
          locale: 'cs',
          items: [
            ReconsentItem(
              purpose: _ucel,
              text: _texty().byPurpose[_ucel]!,
              grantedVersion: udeleno ? 2 : null,
              currentlyGranted: udeleno,
            ),
          ],
        );

    testWidgets('F) nový uživatel ⛔ „kdysi kývl(a)", ⛔ „se změnily"',
        (tester) async {
      await otevri(tester, prompt(udeleno: false));

      expect(find.textContaining('kdysi'), findsNothing);
      expect(find.text('Souhlasy se změnily'), findsNothing);
      expect(find.text('Potřebujeme váš souhlas'), findsOneWidget);
      expect(find.textContaining('zatím nemáme platný souhlas'), findsOneWidget);
      expect(find.text('Souhlasím'), findsOneWidget);
      expect(find.text('Nesouhlasím'), findsOneWidget);
      expect(find.text('Odvolat souhlas'), findsNothing);
      expect(find.textContaining('Nové znění'), findsNothing);
    });

    testWidgets('F2) klasický re-consent (udělený, starší znění) beze změny',
        (tester) async {
      await otevri(tester, prompt(udeleno: true));

      expect(find.text('Souhlasy se změnily'), findsOneWidget);
      // 🟡 U4 (11. 10. 2026): vykání v množném čísle bez rodu.
      expect(find.textContaining('kdysi kývli'), findsOneWidget);
      expect(find.text('Souhlasím s novým zněním'), findsOneWidget);
      expect(find.text('Odvolat souhlas'), findsOneWidget);
    });
  });
}
