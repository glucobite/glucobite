import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/health/health_hub_page.dart';

/// Health hub („Zdraví & wearables") po úklidu starého Garmin napojení
/// (2026-09-04).
///
/// Co se tady hlídá:
///   1. ⛔ řádek **„Garmin — starý widget (token)"** je PRYČ. Byla to past,
///      která selhávala tiše a navíc lživě zeleně: token se vygeneroval,
///      obrazovka hlásila „Platny jeste 365 dni", ale řádek ve widgetu, kam
///      se ten token vkládal, je zakomentovaný — a návod posílal uživatele
///      zkompilovat si widget na PC.
///   2. ⭐ správná cesta („Připojit hodinky Garmin" → párovací kód) zůstala,
///   3. ⭐ zbytek hubu se přitom nerozbil (přehled, priorita zdrojů, Oura,
///      Health Connect, zašedlý placeholder).
///
///     cd mobile && flutter test test/presentation/health/health_hub_page_test.dart
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  /// Hub je delší než výchozí plátno 800×600 — bez zvětšení by se spodní
  /// položky v ListView vůbec nepostavily a test by padal na „nenalezeno"
  /// místo na skutečné chybě.
  Future<void> pumpHub(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1200, 2600);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    // 🪤 PŘEKLADY MUSÍ BÝT (doplněno 2026-09-09). Do té doby si tenhle test
    // stavěl `MaterialApp` BEZ `localizationsDelegates` — a fungovalo to jen
    // proto, že hub měl texty natvrdo česky v kódu. Jakmile v něm vznikla
    // první sekce, která bere texty z `.arb` („Moje zdroje dat"), vrátilo
    // `AppLocalizations.of(context)` null a pět testů spadlo na
    // ⛔ „Null check operator used on a null value".
    //
    // ⭐ Vada byla v TESTU, ⛔ ne v aplikaci: `MaterialApp` bez překladů je
    // sestava, která v produkci ⛔ NEEXISTUJE (kořenový `MaterialApp` je má
    // vždycky). Test tedy ověřoval něco, co nemůže nastat.
    // ⛔ Proto se ⛔ NEOPRAVOVALO `!` v `health_hub_page.dart`: fallback na
    // české literály by znamenal DVĚ pravdy o textech (kód + `.arb`) a přesně
    // to tenhle projekt jednou zaplatil (l10n past, `app_{cs,en,sk}.arb`).
    await tester.pumpWidget(
      const MaterialApp(
        locale: Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: HealthHubPage(),
      ),
    );
    await tester.pump();
  }

  // ───────────────────── odebraná past ─────────────────────

  testWidgets('⛔ hub UŽ NENABÍZÍ „Garmin — starý widget (token)"',
      (tester) async {
    await pumpHub(tester);

    expect(find.text('Garmin — starý widget (token)'), findsNothing);
    expect(find.text('Jen pro hodinky s widgetem před v2'), findsNothing);
  });

  testWidgets('⛔ v hubu není ani ikona klíče, která na past vedla',
      (tester) async {
    await pumpHub(tester);

    expect(find.byIcon(Icons.vpn_key_outlined), findsNothing);
  });

  // ───────────────────── co zůstalo ─────────────────────

  testWidgets('⭐ správná cesta k hodinkám (párovací kód) v hubu zůstala',
      (tester) async {
    await pumpHub(tester);

    expect(find.text('Připojit hodinky Garmin'), findsOneWidget);
    // Popisek MUSÍ říkat OPSAT — kód vydávají hodinky, ne appka.
    expect(find.text('Opište kód z displeje hodinek'), findsOneWidget);
  });

  testWidgets('⭐ zbytek hubu se úklidem nerozbil', (tester) async {
    await pumpHub(tester);

    expect(find.text('Přehled dat (kroky, spánek, tep…)'), findsOneWidget);
    expect(find.text('Zdroje dat – priorita'), findsOneWidget);
    expect(find.text('Oura Ring'), findsOneWidget);
    expect(find.text('Health Connect'), findsOneWidget);
    // Poctivý zašedlý placeholder — nedá se na něj kliknout.
    expect(find.text('Další zařízení (brzy)'), findsOneWidget);
  });

  testWidgets('v sekci „Připojená zařízení" zbyly PRÁVĚ DVĚ Garmin/HC položky',
      (tester) async {
    await pumpHub(tester);

    // Dřív tu byly tři (párování + starý token + Health Connect).
    expect(find.byIcon(Icons.watch_outlined), findsOneWidget);
    expect(find.byIcon(Icons.health_and_safety_outlined), findsOneWidget);
  });
}
