// Varování před odhlášením (rozhodnutí 2026-08-26).
//
// Co se hlídá (a jak by se to projevilo u pacienta, kdyby test neexistoval):
//   1. Odhlášení se NIKDY nestane na jedno klepnutí. Do 2026-08-26 stačilo
//      v Menu i v Nastavení klepnout na „Odhlásit se" a appka rovnou zastavila
//      pollery → přestaly chodit alarmy na hypo/hyper. Omylem odhlášený
//      uživatel se to dozvěděl až tím, že ho v noci nic nevzbudilo.
//   2. „Zrušit" opravdu NEODHLÁSÍ (kdyby se prohodily návratové hodnoty
//      dialogu, byla by bezpečná volba tou destruktivní).
//   3. „Odhlásit se" v dialogu odhlášení dokončí — varování nesmí funkci
//      rozbít, jen ji předřadit.
//   4. V textu dialogu MUSÍ zaznít alarmy. To je jediný dopad, který může
//      někoho ohrozit; kdyby ho někdo z textu vypustil, zbyde neškodný
//      „opravdu?" dialog, který nikoho neinformuje.
//
//     cd mobile && flutter test test/presentation/logout_confirm_dialog_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/menu/menu_page.dart';

import '../helpers/mock_user_settings_service.dart';

class MockAuthRepository extends Mock implements AuthRepository {}

late MockAuthRepository _auth;

/// Menu je dlouhý seznam — na výchozím testovacím plátně (800×600) by řádek
/// „Odhlásit se" ležel mimo viewport a `tap` by minul. Vyšší plátno je
/// spolehlivější než scrollování konkrétní vzdálenosti.
const _surface = Size(900, 2400);

Widget _app() {
  final router = GoRouter(
    initialLocation: '/menu',
    routes: [
      GoRoute(path: '/menu', builder: (_, __) => const MenuPage()),
      GoRoute(
        path: '/login',
        builder: (_, __) => const Scaffold(body: Text('LOGIN')),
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

/// „Odhlásit se" je v Menu i v dialogu — tohle je ta v dialogu.
Finder get _confirmInDialog => find.descendant(
      of: find.byType(AlertDialog),
      matching: find.text('Odhlásit se'),
    );

void main() {
  setUp(() async {
    _auth = MockAuthRepository();
    when(() => _auth.logout()).thenAnswer((_) async {});
    final settings = createMockUserSettingsService();
    await GetIt.instance.reset();
    GetIt.instance.registerSingleton<AuthRepository>(_auth);
    GetIt.instance.registerSingleton<UserSettingsService>(settings);
  });

  tearDown(() async {
    await GetIt.instance.reset();
  });

  testWidgets('klepnutí na Odhlásit se nejdřív ukáže varování, neodhlásí',
      (tester) async {
    await tester.binding.setSurfaceSize(_surface);
    addTearDown(() => tester.binding.setSurfaceSize(null));

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    await tester.tap(find.text('Odhlásit se'));
    await tester.pumpAndSettle();

    expect(find.byType(AlertDialog), findsOneWidget);
    expect(find.text('Opravdu se odhlásit?'), findsOneWidget);
    // Samotné klepnutí NESMÍ odhlásit.
    verifyNever(() => _auth.logout());
  });

  testWidgets('varování mluví o alarmech (nejdůležitější dopad)',
      (tester) async {
    await tester.binding.setSurfaceSize(_surface);
    addTearDown(() => tester.binding.setSurfaceSize(null));

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();
    await tester.tap(find.text('Odhlásit se'));
    await tester.pumpAndSettle();

    final texts = tester
        .widgetList<Text>(
          find.descendant(of: find.byType(AlertDialog), matching: find.byType(Text)),
        )
        .map((t) => (t.data ?? '').toLowerCase())
        .toList();

    expect(
      texts.any((t) => t.contains('alarmy')),
      isTrue,
      reason: 'Dialog musí říct, že přestanou chodit alarmy.',
    );
    expect(
      texts.any((t) => t.contains('glykémii')),
      isTrue,
      reason: 'Musí být jasné, o jaké alarmy jde (nízká/vysoká glykémie).',
    );
  });

  testWidgets('Zrušit NEodhlásí a nechá uživatele v aplikaci', (tester) async {
    await tester.binding.setSurfaceSize(_surface);
    addTearDown(() => tester.binding.setSurfaceSize(null));

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();
    await tester.tap(find.text('Odhlásit se'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Zrušit'));
    await tester.pumpAndSettle();

    expect(find.byType(AlertDialog), findsNothing);
    verifyNever(() => _auth.logout());
    expect(find.text('LOGIN'), findsNothing);
    expect(find.byType(MenuPage), findsOneWidget);
  });

  testWidgets('Odhlásit se v dialogu odhlášení dokončí', (tester) async {
    await tester.binding.setSurfaceSize(_surface);
    addTearDown(() => tester.binding.setSurfaceSize(null));

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();
    await tester.tap(find.text('Odhlásit se'));
    await tester.pumpAndSettle();

    await tester.tap(_confirmInDialog);
    await tester.pumpAndSettle();

    verify(() => _auth.logout()).called(1);
    expect(find.text('LOGIN'), findsOneWidget);
  });
}
