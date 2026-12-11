// Wizard v2 — krok „Čím léčíte hypoglykémii" (analýza 2026-08-06 §4).
//
// Co se hlídá:
//   1. ⛔ Bezpečnostní věta „sacharidy z léčby hypoglykémie NIKDY nevstupují do
//      doporučené dávky" je na obrazovce. Je to klinické rozhodnutí (rebound
//      smyčka + dvojí započtení), ne nedodělek — a nesmí z UI vypadnout.
//   2. Krok se NEZOBRAZÍ, když katalogová služba není k dispozici (fail-safe;
//      mizející krok je lepší než krok, který nic neumí).
//   3. Krok je nepovinný — nikoho nedrží.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_rescue_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/rescue_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

  Widget host() => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: Builder(
              builder: (context) => const RescueStep().build(context),
            ),
          ),
        ),
      );

  testWidgets('varování „nevstupuje do dávky" je vidět', (tester) async {
    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    expect(
      find.textContaining('NIKDY nezapočítají do doporučené dávky'),
      findsOneWidget,
    );
    // Bez katalogové služby (v testu není v DI) krok nespadne — jen nemá co
    // nabídnout a řekne to.
    expect(find.textContaining('Nepovinné'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('bez katalogové služby se krok vůbec nenabídne', () {
    const step = RescueStep();
    expect(
      step.showFor(
        const WizardStepContext(isAndroid: true, hasRescueCatalog: true),
      ),
      isTrue,
    );
    expect(
      step.showFor(const WizardStepContext(isAndroid: true)),
      isFalse,
    );
    expect(step.optional, isTrue);
  });
}
