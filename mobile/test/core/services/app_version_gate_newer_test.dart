import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/newer_version_tile.dart';

/// Neblokující varování „máš starou verzi" (N2 z
/// `docs/prirucka/40-VERZE-A-KOMPATIBILITA.md`).
///
/// ⭐ Závazné rozhodnutí majitele: **VAROVAT, ⛔ NIKDY NEBLOKOVAT.**
/// Každý test tady proto kromě svého vlastního tvrzení kontroluje i to,
/// že `updateRequired` **zůstalo `null`** — tedy že se nikde nezrodila cesta,
/// která by zavřela appku (a s ní alarmy) kvůli číslu verze.
void main() {
  final gate = AppVersionGate.instance;

  setUp(() {
    AppVersionGate.currentVersion = '1.0.1';
    AppVersionGate.currentBuild = '2';
    gate.newerAvailable.value = null;
    gate.updateRequired.value = null;
  });

  tearDown(() {
    AppVersionGate.currentVersion = '';
    AppVersionGate.currentBuild = '';
    gate.newerAvailable.value = null;
    gate.updateRequired.value = null;
  });

  group('varování o novější verzi', () {
    test('server hlásí novější verzi → varování, ⛔ ŽÁDNÁ blokace', () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': '1.0.2',
        'update_url': '',
        'message': '',
      });

      expect(gate.newerAvailable.value, equals('1.0.2'));
      expect(gate.updateRequired.value, isNull); // ⛔ nic se nezablokovalo
    });

    test('jsme aktuální → nic se nezobrazí', () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': '1.0.1',
      });

      expect(gate.newerAvailable.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test('jsme novější než server → nic se nezobrazí', () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': '1.0.0',
      });

      expect(gate.newerAvailable.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test('build číslo se do porovnání nepočítá (1.0.1+2 vs 1.0.1)', () {
      AppVersionGate.currentVersion = '1.0.1';
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': '1.0.1+9',
      });

      expect(gate.newerAvailable.value, isNull);
    });

    test(
      '🪤 PAST: prázdné min_supported_version NESMÍ varování spolknout',
      () {
        // Příručka doporučuje `MIN_SUPPORTED_APP_VERSION` na serveru vůbec
        // nemít. Kdyby se `latest_version` četlo AŽ ZA předčasným `return`
        // u `minV`, tenhle stav by varování navždy umlčel — a vypadalo by to,
        // že server nic nevrací.
        gate.applyVersionInfo(<String, dynamic>{
          'min_supported_version': '',
          'latest_version': '1.0.2',
        });

        expect(gate.newerAvailable.value, equals('1.0.2'));
        expect(gate.updateRequired.value, isNull);
      },
    );

    test('opakovaná kontrola varování zase sundá, když se přestane hlásit', () {
      gate.applyVersionInfo(<String, dynamic>{'latest_version': '1.0.2'});
      expect(gate.newerAvailable.value, equals('1.0.2'));

      gate.applyVersionInfo(<String, dynamic>{'latest_version': '1.0.1'});
      expect(gate.newerAvailable.value, isNull);
    });
  });

  group('⭐ FAIL-OPEN — nedostupná / rozbitá verze = beze změny chování', () {
    test('prázdná odpověď serveru → žádné varování, žádná blokace', () {
      gate.applyVersionInfo(<String, dynamic>{});

      expect(gate.newerAvailable.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test('latest_version je nesmysl (číslo místo řetězce) → nespadne', () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': 42, // špatný typ z rozbitého serveru
      });

      expect(gate.newerAvailable.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test('nečitelné číslo verze → radši nic netvrdit', () {
      gate.applyVersionInfo(<String, dynamic>{
        'latest_version': 'nightly-build',
      });

      expect(gate.newerAvailable.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test('vlastní verzi neznáme → ⛔ netvrdit „jsi starý"', () {
      AppVersionGate.currentVersion = '';
      gate.applyVersionInfo(<String, dynamic>{'latest_version': '9.9.9'});

      expect(gate.newerAvailable.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test(
      'checkAtStartup bez pluginu i bez sítě = appka jede beze změny',
      () async {
        TestWidgetsFlutterBinding.ensureInitialized();
        AppVersionGate.currentVersion = ''; // package_info v testu nedosáhne

        await gate.checkAtStartup();

        expect(gate.newerAvailable.value, isNull);
        expect(gate.updateRequired.value, isNull);
      },
    );
  });

  group('⛔ REGRESE: blokující větev se nezměnila', () {
    test('pod minimem → force update (a varování se s tím neplete)', () {
      AppVersionGate.currentVersion = '1.0.1';
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '2.0.0',
        'update_url': 'https://example.invalid/apk',
        'message': 'Novou verzi získáte od správce studie.',
      });

      expect(gate.updateRequired.value, isNotNull);
      expect(
        gate.updateRequired.value!.updateUrl,
        equals('https://example.invalid/apk'),
      );
    });

    test('nad minimem → ⛔ NIKDY neblokovat (přihlášení, sync, alarmy jedou)',
        () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': '5.0.0', // i když je server o čtyři verze dál
      });

      expect(gate.updateRequired.value, isNull);
      expect(gate.newerAvailable.value, equals('5.0.0'));
    });

    test('rozbité min_supported_version → fail-open, neblokuje', () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': 'ROZBITO',
      });

      expect(gate.updateRequired.value, isNull);
    });
  });

  group('řádek v Nastavení', () {
    Widget wrap() => const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: NewerVersionTile()),
        );

    testWidgets('bez varování je řádek neviditelný (nic nepřekrývá)',
        (tester) async {
      gate.newerAvailable.value = null;
      await tester.pumpWidget(wrap());

      expect(find.byKey(const Key('settings_newer_version_tile')), findsNothing);
      expect(find.byType(ListTile), findsNothing);
    });

    testWidgets('při starší verzi se řádek zobrazí i s číslem verze',
        (tester) async {
      gate.newerAvailable.value = '1.0.2';
      await tester.pumpWidget(wrap());
      await tester.pump();

      expect(find.byKey(const Key('settings_newer_version_tile')), findsOneWidget);
      expect(
        // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
        // ⭐ B7 (vlna „Tvůj server", 27. 10. 2026): o APK se žádá správce
        // vlastního serveru (⛔ jméno majitele v textu appky).
        find.text(
          'Je k dispozici novější verze — řekněte si o nové APK správci svého serveru.',
        ),
        findsOneWidget,
      );
      expect(find.text('Nejnovější verze: 1.0.2'), findsOneWidget);

      // ⛔ Je to ŘÁDEK, ne dialog ani modální překryv.
      expect(find.byType(Dialog), findsNothing);
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.byType(MaterialBanner), findsNothing);
    });

    testWidgets('řádek reaguje živě (dorazí až po vykreslení obrazovky)',
        (tester) async {
      gate.newerAvailable.value = null;
      await tester.pumpWidget(wrap());
      expect(find.byKey(const Key('settings_newer_version_tile')), findsNothing);

      gate.newerAvailable.value = '2.0.0';
      await tester.pump();

      expect(find.byKey(const Key('settings_newer_version_tile')), findsOneWidget);
    });
  });
}
