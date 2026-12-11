/// ════════════════════════════════════════════════════════════════════════
/// ⭐ B7 (M3 + M4, 30. 9. 2026) — Menu i Přehled po ťuknutí na záložku
/// vždy nahoře.
///
/// 🗣️ Tester: po návratu na záložku Menu zůstalo Menu odscrollované tam,
/// kde byl naposled. Majitel: ťuknutí na Přehled ⇒ hlavní stránka nahoře
/// na grafu, i když už na Přehledu je („tap to top").
///
/// Test staví SKUTEČNÝ GoRouter se `StatefulShellRoute.indexedStack` (jako
/// `t1a_menu_navigace_2026_09_29_test.dart`) a kořenové stránky s dlouhým
/// seznamem napojeným přes [NavratNaZacatek] — totéž, co dělají `MenuPage`
/// a `DashboardPage` (hlídá zdrojová pojistka dole).
///
/// „Dnes spadne": `NavratNaZacatek` / `TabNavigace.naZacatek` před B7
/// neexistují; Menu po návratu zůstalo dole, Přehled se nikdy nevrátil.
///
///     cd mobile && flutter test test/presentation/b7_zalozky_nahoru_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/presentation/widgets/tab_back_handler.dart';

/// Kořenová stránka záložky s dlouhým seznamem.
class _Seznam extends StatefulWidget {
  const _Seznam(this.nazev, this.zalozka, {this.animovat = false});

  final String nazev;
  final int zalozka;
  final bool animovat;

  @override
  State<_Seznam> createState() => _SeznamState();
}

class _SeznamState extends State<_Seznam> {
  final ScrollController _c = ScrollController();
  late final NavratNaZacatek _navrat;

  @override
  void initState() {
    super.initState();
    _navrat = NavratNaZacatek(
      zalozka: widget.zalozka,
      controller: _c,
      animovat: widget.animovat,
    );
  }

  @override
  void dispose() {
    _navrat.dispose();
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        body: ListView.builder(
          key: Key('seznam_${widget.nazev}'),
          controller: _c,
          itemCount: 100,
          itemBuilder: (_, i) => SizedBox(
            height: 60,
            child: Text('${widget.nazev} $i'),
          ),
        ),
      );
}

class _Stranka extends StatelessWidget {
  const _Stranka(this.nazev);

  final String nazev;

  @override
  Widget build(BuildContext context) => Scaffold(body: Text(nazev));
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
                  builder: (_, __) => const _Seznam(
                    'PREHLED',
                    TabNavigace.prehledIndex,
                    animovat: true,
                  ),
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
                  builder: (_, __) => const _Seznam('DENIK', 1),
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
                  builder: (_, __) =>
                      const _Seznam('MENU', TabNavigace.menuIndex),
                ),
                GoRoute(
                  path: '/garmin-pair',
                  builder: (_, __) => const _Stranka('GARMIN'),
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

  ScrollPosition pozice(WidgetTester tester, String nazev) => tester
      .state<ScrollableState>(
        find.descendant(
          of: find.byKey(Key('seznam_$nazev'), skipOffstage: false),
          matching: find.byType(Scrollable, skipOffstage: false),
          skipOffstage: false,
        ),
      )
      .position;

  Future<void> odscrolluj(WidgetTester tester, String nazev) async {
    pozice(tester, nazev).jumpTo(1500);
    await tester.pump();
    expect(pozice(tester, nazev).pixels, 1500);
  }

  testWidgets('⭐ M3: Menu dole → Přehled → Menu ⇒ Menu nahoře',
      (tester) async {
    await start(tester);
    await tab(tester, 3);
    await odscrolluj(tester, 'MENU');

    await tab(tester, 0);
    await tab(tester, 3);
    expect(pozice(tester, 'MENU').pixels, 0);
    expect(find.text('MENU 0'), findsOneWidget);
  });

  testWidgets('M3: Menu → podstránka → Přehled → Menu ⇒ kořen Menu nahoře',
      (tester) async {
    await start(tester);
    await tab(tester, 3);
    await odscrolluj(tester, 'MENU');
    unawaited(router.push<void>('/garmin-pair'));
    await tester.pumpAndSettle();
    await tab(tester, 0);
    await tab(tester, 3);
    expect(find.text('GARMIN', skipOffstage: false), findsNothing);
    expect(pozice(tester, 'MENU').pixels, 0);
  });

  testWidgets('⭐ M4: opětovné ťuknutí na Přehled ⇒ nahoru na graf',
      (tester) async {
    await start(tester);
    await odscrolluj(tester, 'PREHLED');
    await tab(tester, 0); // už je na Přehledu
    expect(pozice(tester, 'PREHLED').pixels, 0);
  });

  testWidgets('⭐ M4: Přehled z jiné záložky ⇒ hlavní stránka nahoře',
      (tester) async {
    await start(tester);
    await odscrolluj(tester, 'PREHLED');
    unawaited(router.push<void>('/detail0'));
    await tester.pumpAndSettle();
    await tab(tester, 1);
    await tab(tester, 0);
    expect(find.text('DETAIL0', skipOffstage: false), findsNothing);
    expect(pozice(tester, 'PREHLED').pixels, 0);
  });

  testWidgets('Deník se chová jako dřív (zůstane, kde byl)', (tester) async {
    await start(tester);
    await tab(tester, 1);
    await odscrolluj(tester, 'DENIK');
    await tab(tester, 0);
    await tab(tester, 1);
    expect(pozice(tester, 'DENIK').pixels, 1500);
  });

  testWidgets('💉 M1: přepnutí záložky oznámí „opuštění obrazovky"',
      (tester) async {
    await start(tester);
    final pred = TabNavigace.zmenaZalozky.value;
    await tab(tester, 1);
    expect(TabNavigace.zmenaZalozky.value, pred + 1);
    await tab(tester, 1); // opětovné ťuknutí není odchod
    expect(TabNavigace.zmenaZalozky.value, pred + 1);
  });

  test('zdrojová pojistka: Menu a Přehled opravdu poslouchají signál', () {
    final menu =
        File('lib/presentation/pages/menu/menu_page.dart').readAsStringSync();
    expect(menu.contains('zalozka: TabNavigace.menuIndex'), isTrue);
    expect(menu.contains('controller: _scroll'), isTrue);
    final prehled = File('lib/presentation/pages/dashboard/dashboard_page.dart')
        .readAsStringSync();
    expect(prehled.contains('zalozka: TabNavigace.prehledIndex'), isTrue);
    expect(prehled.contains('controller: scrollController'), isTrue);
  });
}
