/// ════════════════════════════════════════════════════════════════════════
/// 🟠 RUN5-K9 (3. 11. 2026) — systémové Zpět nad kartou výpočtu dávky.
///
/// 🗣️ Majitel 1. 11.: karta s výpočtem inzulinu zůstala otevřená a Zpět se
/// „stalo" pod ní (vyjelo z katalogu jídel).
///
/// PROČ: karta (`MealInsightCard.otevritList`, N8 `useRootNavigator: true`)
/// leží na KOŘENOVÉM navigátoru, ale `MainScaffold._handleBack` vracel
/// `false` a go_router 13.x (`GoRouterDelegate.popRoute`) popnul navigátor
/// VĚTVE (katalog) pod kartou.
///
/// Test staví SKUTEČNÝ GoRouter se `StatefulShellRoute.indexedStack`
/// (stejně jako `app_router.dart`) a shell s `BackButtonListener`, který
/// volá [TabNavigace.zpetNadKorenemZalozky] — tutéž funkci jako krok 1
/// `MainScaffold._handleBack`.
///
/// MUTACE: helper vrátí `false`, když kořen může popnout (dřívější chování)
/// ⇒ test 1 zčervená (katalog zmizí, karta zůstane).
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/presentation/widgets/meal_insight_card.dart';
import 'package:mobile/presentation/widgets/tab_back_handler.dart';

class _Stranka extends StatelessWidget {
  const _Stranka(this.nazev);

  final String nazev;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: Column(
          children: [
            Text(nazev),
            TextButton(
              key: Key('otevri_kartu_$nazev'),
              onPressed: () => unawaited(
                MealInsightCard.otevritList<void>(
                  context,
                  (_) => const SizedBox(
                    height: 200,
                    child: Center(child: Text('KARTA_DAVKY')),
                  ),
                ),
              ),
              child: const Text('karta'),
            ),
          ],
        ),
      );
}

/// Shell jako `MainScaffold`: `BackButtonListener` + krok 1 přes helper;
/// kořen záložky ⇒ „zpracováno" (počítá se stisk, jako hláška „ještě
/// jednou").
class _TestShell extends StatelessWidget {
  const _TestShell({
    required this.shell,
    required this.keys,
    required this.rootKey,
    required this.naKoreni,
  });

  final StatefulNavigationShell shell;
  final List<GlobalKey<NavigatorState>> keys;
  final GlobalKey<NavigatorState> rootKey;
  final ValueNotifier<int> naKoreni;

  Future<bool> _zpet() async {
    final vysledek = await TabNavigace.zpetNadKorenemZalozky(
      rootNav: rootKey.currentState,
      branchNav: keys[shell.currentIndex].currentState,
    );
    if (vysledek != null) return vysledek;
    naKoreni.value++;
    return true;
  }

  @override
  Widget build(BuildContext context) => BackButtonListener(
        onBackButtonPressed: _zpet,
        child: Scaffold(body: shell),
      );
}

void main() {
  late List<GlobalKey<NavigatorState>> keys;
  late GlobalKey<NavigatorState> rootKey;
  late ValueNotifier<int> naKoreni;
  late GoRouter router;

  setUp(() {
    rootKey = GlobalKey<NavigatorState>(debugLabel: 'root');
    naKoreni = ValueNotifier<int>(0);
    keys = [
      for (var i = 0; i < 2; i++) GlobalKey<NavigatorState>(debugLabel: 'b$i'),
    ];
    router = GoRouter(
      navigatorKey: rootKey,
      initialLocation: '/dashboard',
      routes: [
        StatefulShellRoute.indexedStack(
          builder: (context, state, shell) => _TestShell(
            shell: shell,
            keys: keys,
            rootKey: rootKey,
            naKoreni: naKoreni,
          ),
          branches: [
            StatefulShellBranch(
              navigatorKey: keys[0],
              routes: [
                GoRoute(
                  path: '/dashboard',
                  builder: (_, __) => const _Stranka('PREHLED'),
                ),
                GoRoute(
                  path: '/meals-catalog',
                  builder: (_, __) => const _Stranka('KATALOG'),
                ),
              ],
            ),
            StatefulShellBranch(
              navigatorKey: keys[1],
              routes: [
                GoRoute(
                  path: '/menu',
                  builder: (_, __) => const _Stranka('MENU'),
                ),
              ],
            ),
          ],
        ),
        GoRoute(
          parentNavigatorKey: rootKey,
          path: '/profil-nad-shellem',
          builder: (_, __) => const _Stranka('PROFIL'),
        ),
      ],
    );
  });

  tearDown(() => naKoreni.dispose());

  Future<void> start(WidgetTester tester) async {
    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();
  }

  Future<void> push(WidgetTester tester, String location) async {
    unawaited(router.push<void>(location));
    await tester.pumpAndSettle();
  }

  Future<void> zpet(WidgetTester tester) async {
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
  }

  group('RUN5-K9 Zpět nad kartou dávky', () {
    testWidgets('zpet_zavre_kartu_stranka_pod_ni_zustane_2026_11_03',
        (tester) async {
      await start(tester);
      await push(tester, '/meals-catalog');
      expect(find.text('KATALOG'), findsOneWidget);

      await tester.tap(find.byKey(const Key('otevri_kartu_KATALOG')));
      await tester.pumpAndSettle();
      expect(find.text('KARTA_DAVKY'), findsOneWidget);

      await zpet(tester);
      expect(find.text('KARTA_DAVKY'), findsNothing,
          reason: 'Zpět má zavřít kartu',
      );
      expect(find.text('KATALOG'), findsOneWidget,
          reason: 'stránka pod kartou (katalog) musí zůstat',
      );
      expect(naKoreni.value, 0);

      // Další Zpět ⇒ teprve teď katalog ⇒ Přehled.
      await zpet(tester);
      expect(find.text('KATALOG'), findsNothing);
      expect(find.text('PREHLED'), findsOneWidget);
    });

    testWidgets('bez_karty_zpet_jako_drive_2026_11_03', (tester) async {
      await start(tester);
      await push(tester, '/meals-catalog');
      expect(find.text('KATALOG'), findsOneWidget);

      // Detail ve větvi ⇒ popne go_router (o krok zpět).
      await zpet(tester);
      expect(find.text('KATALOG'), findsNothing);
      expect(find.text('PREHLED'), findsOneWidget);
      expect(naKoreni.value, 0);

      // Kořen záložky ⇒ logika záložek (hláška „ještě jednou").
      await zpet(tester);
      expect(find.text('PREHLED'), findsOneWidget);
      expect(naKoreni.value, 1);
    });

    testWidgets('zpet_na_karte_na_koreni_zalozky_jen_zavre_kartu_2026_11_03',
        (tester) async {
      await start(tester);
      await tester.tap(find.byKey(const Key('otevri_kartu_PREHLED')));
      await tester.pumpAndSettle();
      expect(find.text('KARTA_DAVKY'), findsOneWidget);

      await zpet(tester);
      expect(find.text('KARTA_DAVKY'), findsNothing);
      expect(find.text('PREHLED'), findsOneWidget);
      expect(naKoreni.value, 0,
          reason: 'zavření karty ⛔ nesmí počítat stisk „ukončit appku"',
      );
    });

    testWidgets('stranka_nad_shellem_se_popne_prvni_2026_11_03',
        (tester) async {
      await start(tester);
      await push(tester, '/meals-catalog');
      await push(tester, '/profil-nad-shellem');
      expect(find.text('PROFIL'), findsOneWidget);

      await zpet(tester);
      expect(find.text('PROFIL'), findsNothing);
      expect(find.text('KATALOG'), findsOneWidget);
    });
  });
}
