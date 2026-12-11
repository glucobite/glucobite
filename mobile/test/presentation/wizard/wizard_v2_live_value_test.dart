// Wizard v2 — „✅ Vidíme vás: 6,4 mmol/L" na konci kroku připojení CGM.
//
// Proč to existuje: moment, kdy člověk uvěří, že aplikace funguje, je ten,
// kdy uvidí SVOJI glykémii. Do 2026-08-06 na něj čekal až za všemi jedenácti
// kroky. Karta nesmí nic blokovat a hlavně nesmí LHÁT — dokud hodnota
// nedorazí, říká „čekáme", ne „hotovo".
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_live_value_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_cgm_live_value.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Widget host({required WizardCgmProbe probe, String unit = 'mmol/L'}) =>
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: WizardCgmLiveValue(unit: unit, probe: probe),
        ),
      );

  testWidgets('dokud hodnota nedorazí, karta ČEKÁ (netvrdí úspěch)',
      (tester) async {
    await tester.pumpWidget(host(probe: () async => null));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    expect(find.textContaining('Čekáme na první hodnotu'), findsOneWidget);
    expect(find.textContaining('Vidíme vás'), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('první přijatá hodnota se ukáže v mmol/L', (tester) async {
    await tester.pumpWidget(
      host(
        probe: () async => WizardCgmSample(
          mmol: 6.4,
          at: DateTime(2026, 8, 7, 9, 5),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    expect(find.text('✅ Vidíme vás: 6,4 mmol/L'), findsOneWidget);
    expect(find.text('naměřeno v 09:05'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('mg/dL uživatel vidí mg/dL', (tester) async {
    await tester.pumpWidget(
      host(
        unit: 'mg/dL',
        probe: () async => WizardCgmSample(
          mmol: 6.4,
          at: DateTime(2026, 8, 7, 9, 5),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    expect(find.text('✅ Vidíme vás: 115 mg/dL'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });
}
