/// ⚖️ UX02 (audit 2026-09-23, vlna V3, balík V3-F → koordinační V3-Z) —
/// PRŮVODCE posílá při udělení souhlasu verzi ÚČELU, ⛔ ne konstantu.
///
/// 🔴 NÁLEZ (V3-F, „Předat"): obrazovka souhlasů už od V3-F posílá verzi
/// účelu ze serveru (`ConsentsPage._verzeProGrant`), ⛔ ale průvodce
/// (`wizard/v2/steps/summary_step.dart`, karta „Pomoct s laděním aplikace")
/// dál posílal `kConsentVersion` natvrdo. Dnes je to latentní (všechny účely
/// dědí 5), ⛔ ale až se změní znění jednoho účelu, server udělení v průvodci
/// odmítne (409 `stale_or_unknown_version`) a přepínač jen cvakne zpět.
///
/// ⭐ Modelová situace (stejná jako V3-F): katalog globál 5, účel
/// `analytics_diagnostics` 6 ⇒ průvodce posílá 6.
/// ⭐ Zpětná kompatibilita: starší server per-účel verzi neposílá ⇒ globální 5;
/// texty nejdou načíst vůbec ⇒ `kConsentVersion` jako dosud.
///
/// Proč by na kódu před V3-Z spadl: `verzeSouhlasuVPruvodci` neexistovala
/// (soubor se nezkompiluje) a karta posílala `version: kConsentVersion`
/// (= '5.0') bez ohledu na server ⇒ widget test by zachytil '5.0' místo '6'.
///
///     cd mobile && flutter test test/presentation/wizard/wizard_souhlas_verze_2026_09_2x_test.dart
library;

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/consents/consents_page.dart'
    show kConsentVersion;
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_setup_status.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockRepo extends Mock implements ConsentsRepository {}

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

const String _ucel = 'analytics_diagnostics';

/// Odpověď `/consents/texts` serveru s per-účel verzí: globál 5,
/// `analytics_diagnostics` 6 (změnilo se jen jeho znění).
Map<String, dynamic> _katalogPoUcelech() => <String, dynamic>{
      'version': 5,
      'locale': 'cs',
      'available': true,
      'purposes': <String, dynamic>{
        _ucel: <String, dynamic>{
          'title': 'Diagnostika aplikace',
          'body': 'Nové znění účelu ve verzi 6.',
          'text_hash': 'hash-v6',
          'version': 6,
        },
        'care_analytics': <String, dynamic>{
          'title': 'Analýza dat pro vaši péči',
          'body': 'Znění beze změny.',
          'text_hash': 'hash-ca',
          'version': 5,
        },
      },
    };

/// Starší server: per-účel `version` ⛔ neposílá (jen globální).
Map<String, dynamic> _katalogStaryServer() => <String, dynamic>{
      'version': 5,
      'locale': 'cs',
      'available': true,
      'purposes': <String, dynamic>{
        _ucel: <String, dynamic>{
          'title': 'Diagnostika aplikace',
          'body': 'Znění ve verzi 5.',
          'text_hash': 'hash-v5',
        },
      },
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═════════════════════════════════════════════════════════════════════════
  // 1 · FUNKCE — pořadí verze účelu → globální → kConsentVersion
  // ═════════════════════════════════════════════════════════════════════════
  group('verzeSouhlasuVPruvodci — stejné pořadí jako obrazovka souhlasů', () {
    late _MockRepo repo;

    setUp(() {
      repo = _MockRepo();
    });

    test('server s per-účel verzí ⇒ verze účelu 6, ⛔ ne globální 5', () async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogPoUcelech()));

      expect(await verzeSouhlasuVPruvodci(repo, _ucel, locale: 'cs'), '6');
    });

    test('starší server bez per-účel verze ⇒ globální 5', () async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogStaryServer()));

      expect(await verzeSouhlasuVPruvodci(repo, _ucel, locale: 'cs'), '5');
    });

    test('texty nejdou načíst ⇒ kConsentVersion jako dosud (⛔ nehází)',
        () async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenThrow(Exception('offline'));

      expect(
        await verzeSouhlasuVPruvodci(repo, _ucel, locale: 'cs'),
        kConsentVersion,
      );
    });

    test('server texty nemá (available: false) ⇒ kConsentVersion', () async {
      when(() => repo.getTexts(locale: any(named: 'locale'))).thenAnswer(
        (_) async => parseConsentTexts(<String, dynamic>{'available': false}),
      );

      expect(
        await verzeSouhlasuVPruvodci(repo, _ucel, locale: 'cs'),
        kConsentVersion,
      );
    });

    test('jazyk se serveru předá (texty v jazyce, ve kterém je člověk čte)',
        () async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogPoUcelech()));

      await verzeSouhlasuVPruvodci(repo, _ucel, locale: 'en');

      verify(() => repo.getTexts(locale: 'en')).called(1);
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // 2 · KARTA V PRŮVODCI — přepínač opravdu pošle verzi účelu
  // ═════════════════════════════════════════════════════════════════════════
  group('SummaryStep — karta „Pomoct s laděním aplikace" (grant)', () {
    late _MockRepo repo;
    late MockUserSettingsService settings;
    late _MockAppSettingsNotifier notifier;
    late _MockProfileRepository profile;

    setUp(() async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      settings = createMockUserSettingsService();
      notifier = _MockAppSettingsNotifier();
      profile = _MockProfileRepository();
      when(() => notifier.setLocale(any())).thenAnswer((_) async {});
      when(() => profile.getProfile()).thenAnswer((_) async => null);
      when(() => profile.updateProfile(any()))
          .thenAnswer((_) async => <String, dynamic>{});

      repo = _MockRepo();
      when(() => repo.getGrantedMap())
          .thenAnswer((_) async => <String, bool>{});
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

    tearDown(() async {
      await GetIt.I.reset();
    });

    WizardCubit cubit() => WizardCubit(
          settingsService: settings,
          appSettingsNotifier: notifier,
          lluService: LibreLinkUpService(),
          profileRepository: profile,
        );

    Future<WizardSetupStatus> loader(String sensorType) async =>
        WizardSetupStatus(
          sensorType: sensorType,
          cgmConnected: true,
          notificationsGranted: true,
          batteryExempt: true,
          icrSet: true,
          dndBypassActive: true,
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
                  builder: (context) =>
                      SummaryStep(statusLoader: loader).build(context),
                ),
              ),
            ),
          ),
        );

    /// Zapne přepínač diagnostiky a vrátí `[účel, verze, jazyk, otisk]`.
    Future<List<dynamic>> zapniDiagnostiku(WidgetTester t) async {
      final c = cubit();
      await t.pumpWidget(host(c));
      await t.pumpAndSettle();

      final prepinac =
          find.widgetWithText(SwitchListTile, 'Pomoct s laděním aplikace');
      expect(prepinac, findsOneWidget);
      await t.ensureVisible(prepinac);
      await t.pumpAndSettle();
      await t.tap(prepinac);
      await t.pumpAndSettle();

      final captured = verify(
        () => repo.grant(
          captureAny(),
          version: captureAny(named: 'version'),
          locale: captureAny(named: 'locale'),
          textHash: captureAny(named: 'textHash'),
        ),
      ).captured;

      await t.pumpWidget(const SizedBox.shrink());
      await c.close();
      return captured;
    }

    testWidgets('⭐ server s per-účel verzí ⇒ průvodce posílá 6 (bez otisku)',
        (t) async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogPoUcelech()));

      // ⚠️ Otisk ⛔ ne: průvodce ukazuje vlastní popisek, ⛔ ne právní text.
      expect(await zapniDiagnostiku(t), [_ucel, '6', 'cs', null]);
    });

    testWidgets('starší server bez per-účel verze ⇒ globální 5', (t) async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => parseConsentTexts(_katalogStaryServer()));

      expect(await zapniDiagnostiku(t), [_ucel, '5', 'cs', null]);
    });

    testWidgets('texty nejdou načíst ⇒ kConsentVersion jako dosud',
        (t) async {
      when(() => repo.getTexts(locale: any(named: 'locale')))
          .thenThrow(Exception('offline'));

      expect(
        await zapniDiagnostiku(t),
        [_ucel, kConsentVersion, 'cs', null],
      );
    });
  });
}
