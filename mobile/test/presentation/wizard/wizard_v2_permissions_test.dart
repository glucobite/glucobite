// Wizard v2 — krok „Aby vás aplikace v noci vzbudila" (P0-2).
//
// Nález, který tohle napravuje: `requestNotificationPermission()` volala JEN
// ladicí obrazovka, takže si aplikace o povolení notifikací nikdy neřekla.
// Na Androidu 13+ tester dojel wizard a nepřišel mu ŽÁDNÝ alarm — u aplikace,
// jejíž hlavní hodnota je noční hypo alarm.
//
// Co se hlídá:
//   1. Krok ukáže OBĚ oprávnění (notifikace + běh na pozadí) s akcí u každého.
//   2. Když se stav zjistit nedá (v testu plugin chybí), nic se netvrdí —
//      ani „povoleno", ani „nepovoleno".
//   3. Krok NIC neblokuje: odmítnutí nesmí zabránit v pokračování. Navigace
//      wizardu (`WizardController`) na oprávnění vůbec nezávisí.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_permissions_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/battery_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/welcome_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

import '../../helpers/mock_user_settings_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockUserSettingsService settings;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    settings = createMockUserSettingsService();
  });

  Widget host() => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: Builder(
              builder: (context) => const BatteryStep().build(context),
            ),
          ),
        ),
      );

  testWidgets('krok nabídne notifikace I běh na pozadí', (tester) async {
    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    expect(find.text('Upozornění'), findsOneWidget);
    expect(find.text('Běh na pozadí (baterie)'), findsOneWidget);
    expect(find.text('Povolit upozornění'), findsOneWidget);
    expect(find.text('Povolit běh na pozadí'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('neznámý stav nic netvrdí a průchod NEBLOKUJE', (tester) async {
    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    // Plugin oprávnění v testu neexistuje → „nevíme". Nesmí to skončit
    // optimistickým „povoleno".
    expect(find.text('Stav se nepodařilo zjistit'), findsNWidgets(2));
    expect(find.text('Povoleno — upozornění vám přijdou'), findsNothing);

    // A hlavně: krok výslovně říká, že se dá pokračovat i bez povolení.
    expect(
      find.text(
        'Pokračovat můžete i bez povolení. Na konci průvodce vám to '
        'připomeneme.',
      ),
      findsOneWidget,
    );

    // Klepnutí na „Povolit" v testu skončí chybějícím pluginem — krok to musí
    // ustát a zůstat použitelný.
    await tester.tap(find.text('Povolit upozornění'));
    // Ne `pumpAndSettle` — během žádosti se točí spinner (nikdy nedosedne).
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 350));
    expect(find.text('Upozornění'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('navigace wizardu nemá na oprávněních žádnou bránu', () async {
    final steps = <WizardStep>[
      const WelcomeStep(),
      const BatteryStep(),
      const SummaryStep(),
    ];
    final controller = WizardController(steps: steps, settings: settings);

    // Z kroku oprávnění se jde dál bez ohledu na cokoli — `next()` žádnou
    // podmínku nezná a znát nesmí.
    await controller.goTo(1);
    expect(controller.index, 1);
    await controller.next();
    expect(controller.index, 2);
    expect(controller.isLast, isTrue);

    // Shrnutí umí poslat uživatele zpátky na konkrétní krok („Dodělat").
    expect(controller.indexOfId('battery'), 1);
    expect(await controller.goToId('battery'), isTrue);
    expect(controller.index, 1);
    expect(await controller.goToId('neexistuje'), isFalse);

    controller.dispose();
    verify(() => settings.setWizardProgressStepId(any()))
        .called(greaterThan(0));
  });

  test('krok oprávnění je Android-only (na iOS se nezobrazí)', () {
    const step = BatteryStep();
    expect(step.showFor(const WizardStepContext(isAndroid: true)), isTrue);
    expect(step.showFor(const WizardStepContext(isAndroid: false)), isFalse);
  });
}
