// Wizard v2 — krok „Prahy trendu" a JEDNOTKY (nález analýzy 2026-08-06).
//
// Co tohle napravuje: rozsahy posuvníků i popisky byly natvrdo v mmol/L, bez
// ohledu na zvolenou jednotku. Uživatel s mg/dL (první externí tester může být
// právě takový) si tedy nastavoval prahy ALARMU v cizí jednotce — a neměl jak
// to poznat. Bezpečnostní věc, ne kosmetika.
//
// Co se hlídá:
//   1. mmol/L uživatel vidí mmol/L (nic se nerozbilo).
//   2. mg/dL uživatel vidí mg/dL a čísla odpovídají převodu (6,5 → 117).
//   3. Do STORAGE se pořád ukládá KANONICKÁ mmol/L — i když uživatel hýbe
//      posuvníkem v mg/dL. Kdyby tudy propadla mg/dL hodnota, produkční
//      evaluátor alarmů (`BackgroundCgmService`, čte mmol/L) by ji přečetl
//      jako nesmyslně vysokou.
//   4. Krok je NEPOVINNÝ → z něj se smí průvodce dokončit („Dokončit teď").
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_thresholds_unit_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/thresholds_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockUserSettingsService settings;
  late WizardCubit cubit;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    settings = createMockUserSettingsService();
    final notifier = _MockAppSettingsNotifier();
    when(() => notifier.setLocale(any())).thenAnswer((_) async {});
    final profile = _MockProfileRepository();
    when(() => profile.getProfile()).thenAnswer((_) async => null);
    when(() => profile.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
    cubit = WizardCubit(
      settingsService: settings,
      appSettingsNotifier: notifier,
      lluService: LibreLinkUpService(),
      profileRepository: profile,
    );
  });

  tearDown(() async => cubit.close());

  Widget host() => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: BlocProvider<WizardCubit>.value(
          value: cubit,
          child: Scaffold(
            body: SingleChildScrollView(
              child: Builder(
                builder: (context) => const ThresholdsStep().build(context),
              ),
            ),
          ),
        ),
      );

  testWidgets('mmol/L uživatel vidí mmol/L', (tester) async {
    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    // Výchozí prahy 6,5 / 4,5 mmol/L.
    // 🔢 RUN5-NAL N10 (31. 10. 2026): v cs desetinná čárka (jen zobrazení).
    expect(find.text('6,5 mmol/L'), findsOneWidget);
    expect(find.text('4,5 mmol/L'), findsOneWidget);
    expect(find.textContaining('mg/dL'), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('mg/dL uživatel vidí mg/dL, ne cizí jednotku', (tester) async {
    await cubit.setGlucoseUnit('mg/dL');
    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    // 6,5 mmol/L = 117 mg/dL, 4,5 mmol/L = 81 mg/dL (faktor 18).
    expect(find.text('117 mg/dL'), findsOneWidget);
    expect(find.text('81 mg/dL'), findsOneWidget);
    // A hlavně: nikde už nesmí svítit mmol/L u čísla, které je v mg/dL.
    expect(find.text('6.5 mmol/L'), findsNothing);
    expect(find.text('4.5 mmol/L'), findsNothing);
    expect(find.text('6,5 mmol/L'), findsNothing); // N10: ani s čárkou
    expect(find.text('4,5 mmol/L'), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('posun v mg/dL uloží KANONICKOU mmol/L', (tester) async {
    await cubit.setGlucoseUnit('mg/dL');
    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    // Posun prvního posuvníku (stoupání) doprava na maximum → 12 mmol/L.
    final sliders = find.byType(Slider);
    expect(sliders, findsNWidgets(2));
    await tester.drag(sliders.first, const Offset(1000, 0));
    await tester.pumpAndSettle();

    // Zobrazení je v mg/dL…
    expect(find.text('216 mg/dL'), findsOneWidget);
    // …ale do stavu i do storage jde mmol/L. Kdyby sem propadlo 216,
    // alarmy by se de facto vypnuly.
    expect(cubit.state.alertRisingThreshold, closeTo(12.0, 0.05));
    final captured = verify(() => settings.setAlertRisingThreshold(captureAny()))
        .captured
        .cast<double>();
    expect(captured, isNotEmpty);
    expect(captured.every((v) => v <= 20), isTrue,
        reason: 'do storage musí jít mmol/L, ne raw mg/dL',);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('krok je nepovinný → smí se z něj „Dokončit teď"', () {
    expect(const ThresholdsStep().optional, isTrue);
  });
}
