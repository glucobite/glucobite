import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/presentation/pages/garmin/garmin_setup_page.dart';

/// Obrazovka „Nastavení zdraví" (Health Connect) — TICHÁ SELHÁNÍ (2026-09-04).
///
/// ⚠️ ROZSAH: tenhle soubor hlídá JEN dvě věci, obě z úklidu Garmin napojení:
///   1. ⛔ „Nainstalovat Health Connect" mělo prázdné `onPressed` s `// TODO`.
///      Tester ho zmáčkl a nestalo se vůbec nic — ani hláška. Teď otevře
///      Obchod Play, a když se to nepovede, ⭐ řekne to.
///   2. ⛔ Výjimka při zjišťování stavu nechala obrazovku NAVŽDY v kolečku.
///      Nekonečné točení je horší než hlasitá chyba: uživatel čeká místo
///      aby zkusil znovu.
///
/// ⛔ Chování OPRÁVNĚNÍ (kolik jich je udělených, co dělá „Povolit přístup")
/// se tady ZÁMĚRNĚ netestuje — drží ho jiná vlna změn (třístavový
/// `HealthConnectPermissionStatus`) a měla by mít vlastní testy. Aby tenhle
/// soubor na ni nebyl citlivý, ⭐ používá se jen scénář „Health Connect není
/// k dispozici" (tehdy se `checkPermissions()` vůbec nevolá) a scénář
/// „dotaz na stav spadl".
///
///     cd mobile && flutter test test/presentation/garmin/garmin_setup_page_test.dart
class MockHealthConnect extends Mock implements HealthConnectService {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockHealthConnect hc;

  setUp(() {
    hc = MockHealthConnect();
    // Health Connect na telefonu chybí — právě tehdy se ukazuje tlačítko
    // „Nainstalovat". ⭐ V téhle větvi se na oprávnění vůbec neptáme.
    when(() => hc.isAvailable()).thenAnswer((_) async => false);
    when(() => hc.getCachedData()).thenAnswer((_) async => null);
  });

  /// ⛔ ŽÁDNÝ pevný `sleep` — pumpuje, dokud podmínka neplatí, s tvrdým
  /// stropem, ať se test nezasekne navždy.
  Future<void> pumpUntilFound(
    WidgetTester tester,
    Finder finder, {
    Duration timeout = const Duration(seconds: 5),
    int maxPumps = 300,
  }) async {
    final deadline = DateTime.now().add(timeout);
    for (var i = 0; i < maxPumps; i++) {
      if (finder.evaluate().isNotEmpty) return;
      if (DateTime.now().isAfter(deadline)) break;
      await tester.pump(const Duration(milliseconds: 20));
    }
    if (finder.evaluate().isEmpty) {
      fail('Nedočkal jsem se: $finder');
    }
  }

  Future<void> pumpPage(WidgetTester tester, {UrlOpener? openUrl}) async {
    // Obrazovka je delší než výchozí plátno 800×600.
    tester.view.physicalSize = const Size(1200, 2600);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    await tester.pumpWidget(
      MaterialApp(home: GarminSetupPage(healthConnect: hc, openUrl: openUrl)),
    );
    await tester.pump(); // dokonči `_checkStatus()`
  }

  Future<void> tapInstall(WidgetTester tester) async {
    await pumpUntilFound(tester, find.text('Nainstalovat Health Connect'));
    await tester.ensureVisible(find.text('Nainstalovat Health Connect'));
    await tester.pump();
    await tester.tap(find.text('Nainstalovat Health Connect'));
    await tester.pump();
  }

  // ────────── 1. tlačítko, které dřív nedělalo NIC ──────────

  testWidgets('⭐ „Nainstalovat Health Connect" otevře stránku v Obchodu Play',
      (tester) async {
    Uri? opened;
    await pumpPage(
      tester,
      openUrl: (url) async {
        opened = url;
        return true;
      },
    );

    await tapInstall(tester);

    expect(opened, isNotNull, reason: 'tlačítko zase nedělá nic');
    expect(opened.toString(), kHealthConnectPlayStoreUrl);
    // Balíček Health Connectu je Googlem daný — překlep by vedl na 404.
    expect(opened!.queryParameters['id'], 'com.google.android.apps.healthdata');
  });

  testWidgets('⛔ neúspěšné otevření Obchodu Play NESMÍ skončit tichem',
      (tester) async {
    await pumpPage(tester, openUrl: (_) async => false);

    await tapInstall(tester);

    await pumpUntilFound(
      tester,
      find.textContaining('Obchod Play se nepodařilo otevřít'),
    );
  });

  testWidgets('⛔ výjimka při otevírání odkazu obrazovku neshodí a řekne to',
      (tester) async {
    await pumpPage(
      tester,
      openUrl: (_) async => throw Exception('no activity found'),
    );

    await tapInstall(tester);

    await pumpUntilFound(
      tester,
      find.textContaining('Obchod Play se nepodařilo otevřít'),
    );
    // Obrazovka žije dál.
    expect(find.text('Android Health Connect'), findsOneWidget);
  });

  // ────────── 2. nekonečné kolečko ──────────

  testWidgets('⛔ výjimka při zjišťování stavu NENECHÁ obrazovku v kolečku',
      (tester) async {
    when(() => hc.isAvailable())
        .thenAnswer((_) async => throw Exception('HC channel died'));

    await pumpPage(tester);
    await pumpUntilFound(tester, find.textContaining('nepodařilo zjistit'));

    // ⛔ Nesmí zbýt spinner…
    expect(find.byType(CircularProgressIndicator), findsNothing);
    // …a NESMÍ to lhát „Health Connect není k dispozici" — to je jiná
    // informace (víme, že není × nevíme nic).
    expect(find.text('Health Connect není k dispozici'), findsNothing);
    // ⛔ Ani nabízet akci, o které nevíme, jestli dává smysl.
    expect(find.text('Nainstalovat Health Connect'), findsNothing);
    // ⭐ Jediná poctivá nabídka: zkusit znovu.
    expect(find.text('Zkusit znovu'), findsOneWidget);
  });

  testWidgets('⭐ „Zkusit znovu" se o stav opravdu zeptá znovu', (tester) async {
    var calls = 0;
    when(() => hc.isAvailable()).thenAnswer((_) async {
      calls++;
      throw Exception('HC channel died');
    });

    await pumpPage(tester);
    await pumpUntilFound(tester, find.text('Zkusit znovu'));
    expect(calls, 1);

    await tester.ensureVisible(find.text('Zkusit znovu'));
    await tester.pump();
    await tester.tap(find.text('Zkusit znovu'));
    await tester.pump();

    // Podmínka, ne pevné čekání.
    final deadline = DateTime.now().add(const Duration(seconds: 5));
    while (calls < 2 && DateTime.now().isBefore(deadline)) {
      await tester.pump(const Duration(milliseconds: 20));
    }
    expect(calls, 2, reason: 'tlačítko „Zkusit znovu" se neptá znovu');
  });
}
