// ⭐ NS-1 + Menu pod „+" (29. 10. 2026).
//
// 🗣️ Majitel: v Nastavení po sjetí úplně dolů „nejde vyjet zpět nahoru
// a obrazovka prosakuje"; v Menu leží řádek „Nastavení" pod plovoucím „+"
// (klepnutí otevře Rychlou akci).
//
// Co se hlídá:
//   1. Seznam Nastavení na Androidu NEMÁ efekt roztažení
//      (StretchingOverscrollIndicator) — dnes ho měl.
//   2. Sjet dolů a zpět nahoru ⇒ hlavička PROFIL je zase vidět.
//   3. Poslední položka po sjetí dolů není pod „+" (spodní odsazení ≥ lišta
//      + FAB).
//   4. Menu má Nastavení i v horní liště (mimo „+"), řádek v menu zůstává.
//
// Dnes spadne (settings_page.dart má holý ListView, Menu nemá ikonu) →
// po opravě projde.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/menu/menu_page.dart';
import 'package:mobile/presentation/pages/settings/nastaveni_seznam.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockAuth extends Mock implements AuthRepository {}

const _fabKey = ValueKey<String>('test_fab');
const double _vyskaListy = 64; // V3NavBar (main_scaffold.dart)
const double _fab = 62; // _Fab (main_scaffold.dart)

/// Napodobenina shellu (`main_scaffold.dart`): lišta 64 px + FAB 62 px
/// `centerDocked`, stránka uvnitř `body`.
Widget _shell(Widget stranka) => Scaffold(
      body: stranka,
      floatingActionButton: const SizedBox(
        key: _fabKey,
        width: _fab,
        height: _fab,
      ),
      floatingActionButtonLocation: FloatingActionButtonLocation.centerDocked,
      bottomNavigationBar: const SizedBox(height: _vyskaListy),
    );

Widget _nastaveni() => MaterialApp(
      home: _shell(
        Scaffold(
          appBar: AppBar(title: const Text('Nastavení')),
          body: SafeArea(
            child: NastaveniSeznam(
              children: [
                const Text('PROFIL'),
                for (var i = 0; i < 40; i++)
                  ListTile(title: Text('Položka $i')),
                const ListTile(
                  key: ValueKey<String>('posledni'),
                  title: Text('Poslední'),
                ),
              ],
            ),
          ),
        ),
      ),
    );

void main() {
  testWidgets(
    'ns1_nastaveni_bez_roztazeni_na_androidu_2026_10_29',
    (tester) async {
      await tester.pumpWidget(_nastaveni());
      expect(find.byKey(const ValueKey('settings-list')), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('settings-list')),
          matching: find.byType(StretchingOverscrollIndicator),
        ),
        findsNothing,
      );

      // Kontrola, že test umí roztažení vůbec najít (holý ListView ho má).
      await tester.pumpWidget(
        MaterialApp(home: ListView(children: const [Text('x')])),
      );
      expect(find.byType(StretchingOverscrollIndicator), findsOneWidget);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.android),
  );

  testWidgets(
    'ns1_nastaveni_dolu_a_zpet_nahoru_posledni_nad_fab_2026_10_29',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(400, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(_nastaveni());

      final seznam = find.byKey(const ValueKey('settings-list'));
      await tester.fling(seznam, const Offset(0, -6000), 4000);
      await tester.pumpAndSettle();

      final posledni = find.byKey(const ValueKey('posledni'));
      expect(posledni.hitTestable(), findsOneWidget);
      final fabTop = tester.getRect(find.byKey(_fabKey)).top;
      expect(
        tester.getRect(posledni).bottom,
        lessThanOrEqualTo(fabTop),
        reason: 'poslední položka nesmí ležet pod „+"',
      );
      // ⚠️ 30. 10. 2026 (NS-1 znovu): tahle mez platí už jen pro Menu.
      // Počítá lištu, přestože tělo shellu končí NAD ní ⇒ v Nastavení dělala
      // obří mezeru. Nastavení hlídá
      // ns1_nastaveni_mezera_a_stav_2026_10_30_test.dart.
      expect(
        kSpodniOdsazeniNadFab,
        greaterThanOrEqualTo(_vyskaListy + _fab / 2),
      );

      await tester.fling(seznam, const Offset(0, 6000), 4000);
      await tester.pumpAndSettle();
      expect(find.text('PROFIL').hitTestable(), findsOneWidget);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.android),
  );

  test('ns1_settings_page_pouziva_nastaveni_seznam_2026_10_29', () {
    final src = File('lib/presentation/pages/settings/settings_page.dart')
        .readAsStringSync();
    expect(src.contains('child: NastaveniSeznam('), isTrue);
  });

  group('Menu pod „+"', () {
    setUp(() async {
      await GetIt.instance.reset();
      GetIt.instance.registerSingleton<AuthRepository>(_MockAuth());
      GetIt.instance
          .registerSingleton<UserSettingsService>(createMockUserSettingsService());
    });
    tearDown(() => GetIt.instance.reset());

    Widget menuApp() {
      final router = GoRouter(
        initialLocation: '/menu',
        routes: [
          GoRoute(path: '/menu', builder: (_, __) => _shell(const MenuPage())),
          GoRoute(
            path: '/settings',
            builder: (_, __) => const Scaffold(body: Text('NASTAVENI_STRANKA')),
          ),
        ],
      );
      return MaterialApp.router(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      );
    }

    testWidgets('menu_nastaveni_v_horni_liste_mimo_fab_2026_10_29',
        (tester) async {
      // Vysoké plátno: řádek „Nastavení" musí být postavený (líný ListView).
      await tester.binding.setSurfaceSize(const Size(400, 2400));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(menuApp());
      await tester.pumpAndSettle();

      final ikona = find.byKey(const ValueKey('menu_appbar_settings'));
      expect(ikona, findsOneWidget);
      expect(
        tester.getRect(ikona).overlaps(tester.getRect(find.byKey(_fabKey))),
        isFalse,
      );
      // ⛔ Z menu se nic neubírá — řádek „Nastavení" tam zůstává.
      expect(
        find.descendant(
          of: find.byType(ListView),
          matching: find.text('Nastavení'),
        ),
        findsOneWidget,
      );

      await tester.tap(ikona);
      await tester.pumpAndSettle();
      expect(find.text('NASTAVENI_STRANKA'), findsOneWidget);
    });
  });
}
