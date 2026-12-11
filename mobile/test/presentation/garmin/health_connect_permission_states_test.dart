// Obrazovka „Nastavení zdraví": TŘI STAVY oprávnění Health Connectu.
//
// PROČ (2026-09-04): kontrola oprávnění vracela `bool` a ⛔ jakoukoli CHYBU
// vydávala za „oprávnění nemáme". Uživatel s kompletně zaškrtnutým Health
// Connectem tak dostával výzvu „udělte znovu oprávnění". Navíc byla
// všechno-nebo-nic: ⛔ nešlo zjistit, CO zaškrtnout.
//
// ⚠️ Doplňuje `garmin_setup_page_test.dart` (ten hlídá tichá selhání kolem
// instalace HC a nekonečné kolečko). Tenhle soubor hlídá VÝHRADNĚ oprávnění.
//
//     cd mobile && flutter test test/presentation/garmin/health_connect_permission_states_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/presentation/pages/garmin/garmin_setup_page.dart';

class MockHealthConnect extends Mock implements HealthConnectService {}

HealthConnectPermissionStatus _statusOf(Set<HealthPermissionGroup> granted) =>
    HealthConnectPermissionStatus.fromAndroidPermissions(
        granted.map((g) => g.androidPermission).toSet(),);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockHealthConnect hc;

  setUp(() {
    hc = MockHealthConnect();
    when(() => hc.isAvailable()).thenAnswer((_) async => true);
    when(() => hc.getCachedData()).thenAnswer((_) async => null);
    when(() => hc.fetchTodayData()).thenAnswer((_) async => null);
    when(() => hc.openSettings()).thenAnswer((_) async {});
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
    if (finder.evaluate().isEmpty) fail('Nedočkal jsem se: $finder');
  }

  Future<void> pumpPage(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1200, 3000);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
    await tester.pumpWidget(
      MaterialApp(home: GarminSetupPage(healthConnect: hc)),
    );
    await tester.pump();
  }

  // ───────────────────────── ❔ NEVÍME ─────────────────────────

  group('❔ stav se nepodařilo ověřit', () {
    setUp(() {
      when(() => hc.checkPermissions()).thenAnswer(
        (_) async => HealthConnectPermissionStatus.unknown('kanál mlčel'),
      );
    });

    testWidgets('⛔ NEUKÁŽE výzvu „Povolit přístup"', (tester) async {
      await pumpPage(tester);
      await pumpUntilFound(tester, find.text('Stav se nepodařilo ověřit'));

      // ⛔ Jádro nálezu: z „nevíme" se NESMÍ stát „nemáte oprávnění".
      expect(find.text('Povolit přístup'), findsNothing);
      expect(find.text('Oprávnění potřeba'), findsNothing);
      // ⭐ Zbývá poctivá cesta ven, ⛔ ne výzva k akci.
      expect(find.text('Zkusit znovu'), findsOneWidget);
      expect(find.text('Otevřít Health Connect nastavení'), findsOneWidget);
    });

    testWidgets('⭐ řekne, že se data přesto zkusí načíst', (tester) async {
      await pumpPage(tester);
      await pumpUntilFound(
          tester, find.textContaining('Data se přesto zkusí načíst'),);
    });
  });

  // ───────────────────────── ⛔ 0/6 ─────────────────────────

  testWidgets('⛔ prokazatelně 0/6 → výzva „Povolit přístup"', (tester) async {
    when(() => hc.checkPermissions())
        .thenAnswer((_) async => _statusOf(const {}));

    await pumpPage(tester);
    await pumpUntilFound(tester, find.text('Oprávnění potřeba'));

    expect(find.text('Povolit přístup'), findsOneWidget);
    expect(find.text('Stav se nepodařilo ověřit'), findsNothing);
  });

  // ───────────────────────── ⚠️ ČÁSTEČNĚ ─────────────────────────

  testWidgets('⭐ částečné udělení VYPÍŠE, co konkrétně chybí', (tester) async {
    when(() => hc.checkPermissions()).thenAnswer(
      (_) async => _statusOf({
        HealthPermissionGroup.steps,
        HealthPermissionGroup.sleep,
        HealthPermissionGroup.heartRate,
        HealthPermissionGroup.restingHeartRate,
      }),
    );

    await pumpPage(tester);
    await pumpUntilFound(tester, find.textContaining('Saturace kyslíkem'));

    // Dřív se všech pět řádků kreslilo jednou barvou podle jediného boolu.
    expect(find.textContaining('Spálené kalorie'), findsWidgets);
    // ⭐ Hlavní tlačítko vede do nastavení HC — systémový dialog už nejspíš
    // nevyskočí (USER_FIXED).
    expect(find.text('Otevřít Health Connect nastavení'), findsOneWidget);
    expect(find.text('Povolit přístup'), findsNothing);
  });

  // ───────────────────────── ✅ VŠE ─────────────────────────

  testWidgets('✅ 6/6 → Připojeno', (tester) async {
    when(() => hc.checkPermissions())
        .thenAnswer((_) async => _statusOf(HealthPermissionGroup.values.toSet()));

    await pumpPage(tester);
    await pumpUntilFound(tester, find.text('Připojeno ✅'));

    expect(find.text('Povolit přístup'), findsNothing);
    expect(find.text('Aktualizovat oprávnění'), findsOneWidget);
  });

  // ───────── „Oprávnění uděleno ✅" už nesmí lhát (MainActivity:168) ─────────

  testWidgets('⛔ dialog nic nezměnil → ⛔ ŽÁDNÉ „Oprávnění uděleno ✅"',
      (tester) async {
    final nothing = _statusOf(const {});
    when(() => hc.checkPermissions()).thenAnswer((_) async => nothing);
    when(() => hc.requestPermissions()).thenAnswer(
      (_) async => HealthConnectRequestResult(
        status: nothing,
        changed: false,
        dialogUnavailable: false,
      ),
    );

    await pumpPage(tester);
    await pumpUntilFound(tester, find.text('Povolit přístup'));
    await tester.ensureVisible(find.text('Povolit přístup'));
    await tester.pump();
    await tester.tap(find.text('Povolit přístup'));
    await tester.pump();

    await pumpUntilFound(
        tester, find.textContaining('Android už dialog nezobrazí'),);
    expect(find.text('Oprávnění uděleno ✅'), findsNothing);

    // Úklid, ⛔ ne čekání na chování: SnackBar si drží vlastní časovač a test
    // by jinak spadl na „A Timer is still pending". Je to FALEŠNÝ čas
    // (`FakeAsync`), takže se tím nic neměří.
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
  });

  // ───────────────────────── text hlášky (čistá funkce) ─────────────────

  group('requestFeedbackMessage', () {
    HealthConnectRequestResult r(
      HealthConnectPermissionStatus status, {
      bool changed = false,
      bool dialogUnavailable = false,
    }) =>
        HealthConnectRequestResult(
          status: status,
          changed: changed,
          dialogUnavailable: dialogUnavailable,
        );

    test('✅ jen při skutečném 6/6', () {
      expect(
        requestFeedbackMessage(
            r(_statusOf(HealthPermissionGroup.values.toSet()), changed: true),),
        'Oprávnění uděleno ✅',
      );
    });

    test('🪤 dialog neproběhl a nic se nezměnilo → pošli do nastavení HC', () {
      final msg = requestFeedbackMessage(r(_statusOf(const {})));
      expect(msg, contains('Android už dialog nezobrazí'));
      expect(msg, contains('Kroky'));
    });

    test('⛔ „nevíme" se nesmí tvářit jako zamítnutí', () {
      final msg = requestFeedbackMessage(
          r(HealthConnectPermissionStatus.unknown('kanál mlčel')),);
      expect(msg, contains('nepodařilo ověřit'));
      expect(msg, isNot(contains('Android už dialog nezobrazí')));
    });

    test('nešel otevřít dialog ≠ Android se už neptá', () {
      final msg = requestFeedbackMessage(
          r(_statusOf(const {}), dialogUnavailable: true),);
      expect(msg, contains('Dialog se nepodařilo otevřít'));
    });

    test('přibylo, ale ne všechno → výčet zbytku', () {
      final msg = requestFeedbackMessage(
        r(_statusOf({HealthPermissionGroup.steps}), changed: true),
      );
      expect(msg, startsWith('Chybí ještě:'));
      expect(msg, contains('Spánek'));
      expect(msg, isNot(contains('Kroky')));
    });
  });
}
