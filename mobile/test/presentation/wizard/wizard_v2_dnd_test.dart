// Wizard v2 — krok „Aby vás vzbudilo i přes Nerušit" (2026-09-01).
//
// Díra, kterou to zavírá: wizard provedl uživatele notifikacemi i během na
// pozadí, ale o režimu „Nerušit" MLČEL. Tester si na noc zapnul Nerušit (nebo
// mu ho zapnul režim spánku) a Android hypo alarm umlčel — appka přitom
// vypadala hotová. Naklikat se to dalo jedině v Nastavení.
//
// ⛔ Nejcitlivější věc na celém kroku je POŘADÍ: notifikační kanál má na
// Androidu neměnné vlastnosti, takže kanál vzniklý bez oprávnění už bypass
// NIKDY nezíská (nespraví to smazání ani nové APK, jen nové ID). Na testerově
// telefonu je to jednorázová šance. Testy níž proto hlídají hlavně to, že se
// `ensureBypassChannel()` bez uděleného oprávnění ⛔ ani NEZAVOLÁ.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_dnd_test.dart
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/dnd_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/summary_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/welcome_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

import '../../helpers/mock_user_settings_service.dart';

// Přesné texty z `app_cs.arb` — kdyby je někdo změkčil, test to má chytit.
const _missing =
    'Zatím nepovoleno — se zapnutým „Nerušit“ vás telefon v noci neprobudí';
const _granted =
    'Povoleno — nízká glykémie vás vzbudí i při zapnutém „Nerušit“';
const _off =
    'Máte to vypnuté — při zapnutém „Nerušit“ vás nízká glykémie v noci '
    'neprobudí';
const _openSettings = 'Otevřít nastavení telefonu';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  Widget host(AlarmDndPlatform platform) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: Builder(
              builder: (context) => DndStep(platform: platform).build(context),
            ),
          ),
        ),
      );

  /// Návrat ze systémového nastavení. Posílá se skutečná zpráva na
  /// `flutter/lifecycle`, aby proběhly i mezistavy — `handleAppLifecycleState-
  /// Changed` je `@protected` a volat ji přímo by rozbilo `flutter analyze`.
  Future<void> returnFromSettings(WidgetTester tester) async {
    for (final state in <String>[
      'AppLifecycleState.paused',
      'AppLifecycleState.resumed',
    ]) {
      await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
        'flutter/lifecycle',
        const StringCodec().encodeMessage(state),
        (_) {},
      );
    }
    await tester.pumpAndSettle();
  }

  // ─────────────────────────────────────────────────────────────────────────
  // ⭐ JÁDRO: nevratná operace se nesmí stát dřív než oprávnění
  // ─────────────────────────────────────────────────────────────────────────
  testWidgets(
      '⛔ bez oprávnění se kanál ANI NEZKUSÍ založit — a krok to řekne nahlas',
      (tester) async {
    final platform = _FakeDnd();
    await tester.pumpWidget(host(platform));
    await tester.pumpAndSettle();

    expect(platform.ensureCalls, 0, reason: 'nevratná operace bez oprávnění');
    expect(platform.created, isFalse);

    // ⛔ Ne tichá zelená: uživatel musí vidět, co mu nefunguje a proč.
    expect(find.text(_missing), findsOneWidget);
    expect(find.text(_granted), findsNothing);
    expect(find.text(_openSettings), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
      'odchod do nastavení a návrat BEZ udělení → pořád červeně, pořád nic '
      'nevzniklo', (tester) async {
    final platform = _FakeDnd();
    await tester.pumpWidget(host(platform));
    await tester.pumpAndSettle();

    await tester.tap(find.text(_openSettings));
    await tester.pump();
    await tester.pumpAndSettle();
    expect(platform.openCalls, 1);

    await returnFromSettings(tester);

    expect(platform.ensureCalls, 0);
    expect(platform.created, isFalse);
    expect(find.text(_missing), findsOneWidget);
    expect(
      find.text(_openSettings),
      findsOneWidget,
      reason: 'cesta k nápravě musí zůstat nabídnutá, ne zmizet',
    );

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('⭐ kanál vznikne AŽ PO udělení a stav se přečte zpátky',
      (tester) async {
    final platform = _FakeDnd();
    await tester.pumpWidget(host(platform));
    await tester.pumpAndSettle();
    expect(platform.ensureCalls, 0);

    // Uživatel to v systémovém nastavení povolil a vrátil se.
    platform.granted = true;
    await returnFromSettings(tester);

    expect(platform.ensureCalls, 1);
    expect(platform.created, isTrue);
    expect(find.text(_granted), findsOneWidget);
    expect(
      find.text(_openSettings),
      findsNothing,
      reason: 'hotovo = žádná další akce k nabízení',
    );

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
      'uživatel se z nastavení NEVRÁTÍ → nic se nezaloží a nic se netvrdí',
      (tester) async {
    final platform = _FakeDnd();
    await tester.pumpWidget(host(platform));
    await tester.pumpAndSettle();

    await tester.tap(find.text(_openSettings));
    await tester.pumpAndSettle();

    // Žádný `resumed`. Kdyby krok cokoli předpokládal, projevilo by se to tady.
    expect(platform.ensureCalls, 0);
    expect(platform.created, isFalse);
    expect(find.text(_granted), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('telefon obrazovku nemá → řekne se to, ⛔ nezamlčí se',
      (tester) async {
    final platform = _FakeDnd(canOpenSettings: false);
    await tester.pumpWidget(host(platform));
    await tester.pumpAndSettle();

    await tester.tap(find.text(_openSettings));
    await tester.pump();
    await tester.pumpAndSettle();

    expect(
      find.textContaining('Najděte ji ručně'),
      findsOneWidget,
      reason: 'slepá ulička: tlačítko, po kterém se nestane nic',
    );

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
      'vědomě vypnuté přebíjení = jiný text a jiné tlačítko '
      '(⛔ neposílat ho do systému kvůli přepínači v appce)', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      AlarmDndService.prefEnabled: false,
    });
    SharedPreferences.resetStatic();
    final platform = _FakeDnd(granted: true);

    await tester.pumpWidget(host(platform));
    await tester.pumpAndSettle();

    expect(find.text(_off), findsOneWidget);
    expect(find.text('Zapnout'), findsOneWidget);
    expect(find.text(_openSettings), findsNothing);
    expect(
      platform.ensureCalls,
      0,
      reason: 'vypnutý přepínač nezakládá kanál ani s oprávněním',
    );

    await tester.tap(find.text('Zapnout'));
    await tester.pump();
    await tester.pumpAndSettle();

    expect(platform.ensureCalls, 1);
    expect(find.text(_granted), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  // ─────────────────────────────────────────────────────────────────────────
  // Most do provozního tepu (dohled) — „co neumíš zjistit, pošli NEVÍM"
  // ─────────────────────────────────────────────────────────────────────────
  testWidgets('stav se propíše do mostu pro dohled (`mh_dnd_*`)',
      (tester) async {
    final platform = _FakeDnd();
    await tester.pumpWidget(host(platform));
    await tester.pumpAndSettle();

    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    expect(prefs.getBool(MonitorHeartbeatReporter.prefPermDndPolicy), isFalse);
    expect(prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive), isFalse);

    platform.granted = true;
    await returnFromSettings(tester);
    await prefs.reload();
    expect(prefs.getBool(MonitorHeartbeatReporter.prefPermDndPolicy), isTrue);
    expect(prefs.getBool(MonitorHeartbeatReporter.prefDndBypassActive), isTrue);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
      '⛔ nativní strana neodpoví → do dohledu jde „nevím" (chybějící klíč), '
      'NE `false`', (tester) async {
    // Předchozí (zastaralá) pravda v mostu — musí zmizet, ne zůstat viset.
    SharedPreferences.setMockInitialValues(<String, Object>{
      MonitorHeartbeatReporter.prefPermDndPolicy: true,
      MonitorHeartbeatReporter.prefDndBypassActive: true,
    });
    SharedPreferences.resetStatic();

    await tester.pumpWidget(host(_ThrowingDnd()));
    await tester.pumpAndSettle();

    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    expect(
      prefs.containsKey(MonitorHeartbeatReporter.prefPermDndPolicy),
      isFalse,
    );
    expect(
      prefs.containsKey(MonitorHeartbeatReporter.prefDndBypassActive),
      isFalse,
      reason: 'falešné „nefunguje" udělá z dohledu noční planý poplach',
    );

    // A krok to ustojí — žádný pád, žádná zelená nad nulou dat.
    expect(find.text(_granted), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  // ─────────────────────────────────────────────────────────────────────────
  // Zařazení v průvodci
  // ─────────────────────────────────────────────────────────────────────────
  test('krok Nerušit je Android-only (na iOS se nezobrazí)', () {
    const step = DndStep();
    expect(step.showFor(const WizardStepContext(isAndroid: true)), isTrue);
    expect(step.showFor(const WizardStepContext(isAndroid: false)), isFalse);
  });

  test('⭐ krok je POVINNÝ a leží PŘED prvním nepovinným krokem', () {
    // Kdyby byl `optional`, ukázalo by se u něj „Dokončit teď" a tester by
    // směl průvodce ukončit, aniž by Nerušit kdy viděl.
    expect(const DndStep().optional, isFalse);

    final steps = <WizardStep>[
      const WelcomeStep(),
      const DndStep(),
      const SummaryStep(), // první `optional`
    ];
    final controller = WizardController(
      steps: steps,
      settings: createMockUserSettingsService(),
    );
    expect(controller.firstOptionalIndex, 2);
    expect(controller.indexOfId('dnd'), 1);
    expect(
      controller.indexOfId('dnd') < controller.firstOptionalIndex,
      isTrue,
      reason: 'za hranicí „Dokončit teď" by šel krok nikdy neuvidět',
    );
    controller.dispose();
  });

  test('krok NIC neblokuje — dál se jde i bez oprávnění', () async {
    final settings = createMockUserSettingsService();
    final steps = <WizardStep>[
      const WelcomeStep(),
      const DndStep(),
      const SummaryStep(),
    ];
    final controller = WizardController(steps: steps, settings: settings);

    await controller.goTo(1);
    await controller.next();
    expect(controller.index, 2);

    // Shrnutí umí poslat zpátky („Dodělat").
    expect(await controller.goToId('dnd'), isTrue);
    expect(controller.index, 1);

    controller.dispose();
  });
}

/// Nativní strana bez Androidu. Zrcadlí `AlarmDndChannel.kt`: bez uděleného
/// oprávnění kanál NEVZNIKNE, i kdyby se o to někdo pokusil.
class _FakeDnd implements AlarmDndPlatform {
  _FakeDnd({this.granted = false, this.canOpenSettings = true});

  bool granted;
  final bool canOpenSettings;
  bool created = false;
  int ensureCalls = 0;
  int openCalls = 0;

  @override
  Future<bool?> isPolicyAccessGranted() async => granted;

  @override
  Future<bool?> openPolicyAccessSettings() async {
    openCalls++;
    return canOpenSettings;
  }

  @override
  Future<bool?> ensureBypassChannel() async {
    ensureCalls++;
    if (granted) created = true;
    return created;
  }

  @override
  Future<bool?> isBypassChannelReady() async => created;
}

/// Nativní kanál neodpoví (chybí plugin / nativní chyba) → všude „nevíme".
class _ThrowingDnd implements AlarmDndPlatform {
  @override
  Future<bool?> isPolicyAccessGranted() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool?> openPolicyAccessSettings() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool?> ensureBypassChannel() async =>
      throw StateError('nativní strana selhala (simulace)');

  @override
  Future<bool?> isBypassChannelReady() async =>
      throw StateError('nativní strana selhala (simulace)');
}
