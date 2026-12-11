/// ════════════════════════════════════════════════════════════════════════
/// T1-04 / O1 A (29. 9. 2026) — Menu se otevře jako Menu + opětovné ťuknutí
/// na aktivní záložku vrátí na její začátek.
///
/// PROČ: tester zůstal viset v „Propojování Garminu" — ťuknutí na Menu
/// obnovilo poslední podstránku (`goBranch(index)` bez `initialLocation`).
///
/// Test staví SKUTEČNÝ GoRouter se `StatefulShellRoute.indexedStack` (stejná
/// stavba jako `app_router.dart`: 4 větve, podstránky Menu jako sourozenecké
/// routy otevírané přes `push`) a spodní lištu, která volá
/// [TabNavigace.onTabTapped] — tutéž funkci jako `MainScaffold`.
///
/// CO SE HLÍDÁ
///   1. Menu → push `/garmin-pair` → Přehled → Menu ⇒ vidím MENU
///      (dnes GARMIN).
///   2. Opětovné ťuknutí na aktivní Menu / Přehled ⇒ kořen záložky.
///   3. Deník a Statistiky z jiné záložky ⇒ obnoví se jako dřív.
///      ⚠️ B7 (M4, 30. 9. 2026): Přehled z jiné záložky ⇒ hlavní stránka (3b).
///   4. ⛔ Rozpracovaný formulář se nezahodí: vyplněné pole, stránka přes
///      `Navigator.push` (průvodce perem) i `PopScope(canPop: false)`.
///
/// MUTACE (každá test zčervená):
///   * `shell.goBranch(index)` natvrdo (dnešní chování) ⇒ test 1, 2.
///   * `vypadaRozpracovane` vrací vždy `false` ⇒ testy 4a–4c.
///
///     cd mobile && flutter test test/presentation/t1a_menu_navigace_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/presentation/widgets/tab_back_handler.dart';

class _Stranka extends StatelessWidget {
  const _Stranka(this.nazev, {this.prazdnePole = false});

  final String nazev;
  final bool prazdnePole;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: Column(
          children: [
            Text(nazev),
            // Prázdné pole ⛔ nesmí bránit návratu na Menu.
            if (prazdnePole) const TextField(),
          ],
        ),
      );
}

/// Stránka s vyplněným polem (jako profil / účet / tlak).
class _Formular extends StatefulWidget {
  const _Formular();

  @override
  State<_Formular> createState() => _FormularState();
}

class _FormularState extends State<_Formular> {
  final _ctrl = TextEditingController(text: 'Jan Novák');

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        body: Column(
          children: [
            const Text('PROFIL'),
            TextField(controller: _ctrl),
          ],
        ),
      );
}

class _TestShell extends StatelessWidget {
  const _TestShell({required this.shell, required this.keys});

  final StatefulNavigationShell shell;
  final List<GlobalKey<NavigatorState>> keys;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: shell,
        bottomNavigationBar: Row(
          children: [
            for (var i = 0; i < 4; i++)
              Expanded(
                child: TextButton(
                  key: Key('tab$i'),
                  onPressed: () => TabNavigace.onTabTapped(
                    shell: shell,
                    index: i,
                    branchNavigatorKeys: keys,
                  ),
                  child: Text('T$i'),
                ),
              ),
          ],
        ),
      );
}

void main() {
  late List<GlobalKey<NavigatorState>> keys;
  late GoRouter router;

  setUp(() {
    keys = [
      for (var i = 0; i < 4; i++) GlobalKey<NavigatorState>(debugLabel: 'b$i'),
    ];
    router = GoRouter(
      initialLocation: '/dashboard',
      routes: [
        StatefulShellRoute.indexedStack(
          builder: (context, state, shell) =>
              _TestShell(shell: shell, keys: keys),
          branches: [
            StatefulShellBranch(
              navigatorKey: keys[0],
              routes: [
                GoRoute(
                  path: '/dashboard',
                  builder: (_, __) => const _Stranka('PREHLED'),
                ),
                GoRoute(
                  path: '/detail0',
                  builder: (_, __) => const _Stranka('DETAIL0'),
                ),
              ],
            ),
            StatefulShellBranch(
              navigatorKey: keys[1],
              routes: [
                GoRoute(
                  path: '/record-history',
                  builder: (_, __) => const _Stranka('DENIK'),
                ),
                GoRoute(
                  path: '/detail1',
                  builder: (_, __) => const _Stranka('DETAIL1'),
                ),
              ],
            ),
            StatefulShellBranch(
              navigatorKey: keys[2],
              routes: [
                GoRoute(
                  path: '/insulin-statistics',
                  builder: (_, __) => const _Stranka('STATISTIKY'),
                ),
              ],
            ),
            StatefulShellBranch(
              navigatorKey: keys[3],
              routes: [
                GoRoute(
                  path: '/menu',
                  builder: (_, __) => const _Stranka('MENU'),
                ),
                GoRoute(
                  path: '/garmin-pair',
                  builder: (_, __) =>
                      const _Stranka('GARMIN', prazdnePole: true),
                ),
                GoRoute(
                  path: '/profile',
                  builder: (_, __) => const _Formular(),
                ),
              ],
            ),
          ],
        ),
      ],
    );
  });

  Future<void> start(WidgetTester tester) async {
    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();
  }

  Future<void> tab(WidgetTester tester, int i) async {
    await tester.tap(find.byKey(Key('tab$i')));
    await tester.pumpAndSettle();
  }

  Future<void> push(WidgetTester tester, String location) async {
    unawaited(router.push<void>(location));
    await tester.pumpAndSettle();
  }

  testWidgets('1) Menu → Garmin → Přehled → Menu ⇒ MENU, ne Garmin',
      (tester) async {
    await start(tester);
    await tab(tester, 3);
    await push(tester, '/garmin-pair');
    expect(find.text('GARMIN'), findsOneWidget);

    await tab(tester, 0);
    expect(find.text('PREHLED'), findsOneWidget);

    await tab(tester, 3);
    expect(find.text('MENU'), findsOneWidget);
    expect(find.text('GARMIN', skipOffstage: false), findsNothing);
  });

  testWidgets('2a) opětovné ťuknutí na aktivní Menu ⇒ kořen Menu',
      (tester) async {
    await start(tester);
    await tab(tester, 3);
    await push(tester, '/garmin-pair');
    await tab(tester, 3);
    expect(find.text('MENU'), findsOneWidget);
    expect(find.text('GARMIN', skipOffstage: false), findsNothing);
  });

  testWidgets('2b) opětovné ťuknutí na aktivní Přehled ⇒ kořen Přehledu',
      (tester) async {
    await start(tester);
    await push(tester, '/detail0');
    expect(find.text('DETAIL0'), findsOneWidget);
    await tab(tester, 0);
    expect(find.text('PREHLED'), findsOneWidget);
    expect(find.text('DETAIL0', skipOffstage: false), findsNothing);
  });

  // ⚠️ VĚDOMĚ UPRAVENO B7 (M4, 30. 9. 2026 — majitel): Přehled z jiné
  // záložky už ⛔ NEobnovuje podstránku, vrací se na hlavní stránku (jako
  // Menu). Dřív tu test hlídal opak na Přehledu (`/detail0` ⇒ DETAIL0).
  // „Obnoví se jako dřív" dál platí pro Deník a Statistiky ⇒ test 3 je teď
  // na Deníku; Přehled hlídá test 3b.
  testWidgets('3) Deník (ne Menu / Přehled) se obnoví jako dřív',
      (tester) async {
    await start(tester);
    await tab(tester, 1);
    await push(tester, '/detail1');
    expect(find.text('DETAIL1'), findsOneWidget);
    await tab(tester, 0);
    expect(find.text('PREHLED'), findsOneWidget);
    await tab(tester, 1);
    expect(find.text('DETAIL1'), findsOneWidget);
  });

  testWidgets('3b) ⭐ B7 (M4): Přehled z jiné záložky ⇒ hlavní stránka',
      (tester) async {
    await start(tester);
    await push(tester, '/detail0');
    await tab(tester, 1);
    expect(find.text('DENIK'), findsOneWidget);
    await tab(tester, 0);
    expect(find.text('PREHLED'), findsOneWidget);
    expect(find.text('DETAIL0', skipOffstage: false), findsNothing);
  });

  testWidgets('4a) ⛔ vyplněný formulář se po návratu na Menu nezahodí',
      (tester) async {
    await start(tester);
    await tab(tester, 3);
    await push(tester, '/profile');
    await tab(tester, 0);
    await tab(tester, 3);
    expect(find.text('PROFIL'), findsOneWidget);
    expect(find.text('Jan Novák'), findsOneWidget);

    // Ani opětovné ťuknutí ho nezahodí.
    await tab(tester, 3);
    expect(find.text('Jan Novák'), findsOneWidget);
  });

  testWidgets('4b) ⛔ stránka přes Navigator.push (průvodce perem) zůstane',
      (tester) async {
    await start(tester);
    await tab(tester, 3);
    unawaited(
      keys[3].currentState!.push<void>(
        MaterialPageRoute<void>(builder: (_) => const _Stranka('PRUVODCE')),
      ),
    );
    await tester.pumpAndSettle();
    await tab(tester, 0);
    await tab(tester, 3);
    expect(find.text('PRUVODCE'), findsOneWidget);
  });

  testWidgets('4c) ⛔ PopScope(canPop: false) ⇒ jako Zpět, nic se nezahodí',
      (tester) async {
    var pokusy = 0;
    await start(tester);
    await tab(tester, 3);
    unawaited(
      keys[3].currentState!.push<void>(
        MaterialPageRoute<void>(
          builder: (_) => PopScope(
            canPop: false,
            onPopInvokedWithResult: (didPop, _) {
              if (!didPop) pokusy++;
            },
            child: const _Stranka('HLIDANA'),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tab(tester, 3);
    expect(find.text('HLIDANA'), findsOneWidget);
    expect(pokusy, 1, reason: 'stránka dostala stejnou šanci jako při Zpět');
  });
}
