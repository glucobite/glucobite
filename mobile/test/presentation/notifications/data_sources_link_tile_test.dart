// M-09 (2026-09-10): řádek „Zdroje dat" na stránce Notifikace.
//
// Hlídá dvě věci:
//   1. ⭐ řádek NAVIGUJE do Health hubu (`/health-hub`, táž routa jako z Menu),
//   2. 🔴 ⛔ řádek NIC NEPŘEPÍNÁ — žádný Switch. Pravda o hlídaných zdrojích
//      je `intent` na serveru; druhý přepínač = dvě pravdy = reset prahů
//      alarmů (M3-003) podruhé.
//
// Testuje se samostatný widget, ⛔ ne celá `NotificationsPage` — ta vyžaduje
// pět služeb v GetIt a `SettingsCubit`, a to s odkazem nijak nesouvisí.
//
//     cd mobile && flutter test test/presentation/notifications/data_sources_link_tile_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/data_sources_link_tile.dart';

Widget _app({String locale = 'cs'}) {
  final router = GoRouter(
    initialLocation: '/notifications',
    routes: [
      GoRoute(
        path: '/notifications',
        // 🪤 ⛔ `const Scaffold(...)` tu být NESMÍ: `ListView(children: …)`
        // ⛔ NEMÁ const konstruktor (má ho jen `ListView.builder`/`.custom`
        // přes `SliverChildDelegate`), takže `const` na Scaffoldu shodí
        // PŘEKLAD celého souboru — `const_with_non_const`.
        // ⚠️ A to je horší než spadlý test: soubor, který se nepřeloží,
        // ⛔ **neběží vůbec** ⇒ pět testů níž mlčky zmizí a povinný blok
        // `flutter test` v `build-apk.ps1` zabije build APK.
        // ⭐ Správně: `const` patří na tu položku, která ho unese.
        builder: (_, __) => Scaffold(
          body: ListView(children: const [DataSourcesLinkTile()]),
        ),
      ),
      GoRoute(
        path: DataSourcesLinkTile.route,
        builder: (_, __) => const Scaffold(body: Text('HUB')),
      ),
    ],
  );
  return MaterialApp.router(
    locale: Locale(locale),
    localizationsDelegates: AppLocalizations.localizationsDelegates,
    supportedLocales: AppLocalizations.supportedLocales,
    routerConfig: router,
  );
}

void main() {
  testWidgets('routa je táž jako z Menu (/health-hub)', (tester) async {
    expect(DataSourcesLinkTile.route, '/health-hub');
  });

  testWidgets('ukazuje titulek i podtitulek (CS, vykání)', (tester) async {
    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    expect(find.text('Zdroje dat'), findsOneWidget);
    expect(
      find.text(
        'Které zdroje hlídáme a upozorňujeme na jejich výpadky, nastavíte '
        'v Menu → Zdraví & wearables.',
      ),
      findsOneWidget,
    );
    expect(find.byIcon(Icons.chevron_right), findsOneWidget);
  });

  testWidgets('⭐ klepnutí NAVIGUJE do Health hubu', (tester) async {
    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    await tester.tap(find.byType(DataSourcesLinkTile));
    await tester.pumpAndSettle();

    expect(find.text('HUB'), findsOneWidget);
  });

  testWidgets('🔴 ⛔ NIC nepřepíná — žádný Switch, žádný SwitchListTile',
      (tester) async {
    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    expect(find.byType(Switch), findsNothing);
    expect(find.byType(SwitchListTile), findsNothing);
    expect(find.byType(Checkbox), findsNothing);
    expect(find.byType(ListTile), findsOneWidget);
  });

  testWidgets('EN a SK překlady existují (ne fallback na klíč)',
      (tester) async {
    await tester.pumpWidget(_app(locale: 'en'));
    await tester.pumpAndSettle();
    expect(find.text('Data sources'), findsOneWidget);

    await tester.pumpWidget(_app(locale: 'sk'));
    await tester.pumpAndSettle();
    expect(find.text('Zdroje dát'), findsOneWidget);
  });
}
