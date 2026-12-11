// Majitel 13. 11. 2026: karta „Chcete pomoci výzkumu?" na Přehledu
// (24 h po prvním Přehledu, „Teď ne" = za 30 dní, podruhé nikdy).
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/darovani_karta.dart';

void main() {
  final den0 = DateTime(2026, 11, 13, 8);

  DonationStatus stav({bool available = true, bool enabled = false}) =>
      DonationStatus(available: available, enabled: enabled);

  Future<void> pust(
    WidgetTester tester, {
    required DateTime ted,
    required DonationStatus s,
  }) async {
    final router = GoRouter(
      routes: [
        GoRoute(
          path: '/',
          builder: (_, __) => Scaffold(
            body: DarovaniKarta(
              key: UniqueKey(),
              ted: () => ted,
              nactiStav: () async => s,
            ),
          ),
        ),
        GoRoute(
          path: '/donation',
          builder: (_, __) => const Scaffold(body: Text('DAROVANI')),
        ),
      ],
    );
    await tester.pumpWidget(
      MaterialApp.router(
        routerConfig: router,
        locale: const Locale('cs'),
        supportedLocales: AppLocalizations.supportedLocales,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
      ),
    );
    await tester.pump();
    await tester.pump();
  }

  final karta = find.byKey(const ValueKey('darovani-karta'));

  group('smiUkazat (čistá logika)', () {
    test('bez prvního Přehledu nic', () {
      expect(DarovaniKarta.smiUkazat(ted: den0), isFalse);
    });
    test('před 24 h nic, po 24 h ano', () {
      expect(
        DarovaniKarta.smiUkazat(
            ted: den0.add(const Duration(hours: 23)), prvni: den0,),
        isFalse,
      );
      expect(
        DarovaniKarta.smiUkazat(
            ted: den0.add(const Duration(hours: 24)), prvni: den0,),
        isTrue,
      );
    });
    test('odloženo a nikdy', () {
      final ted = den0.add(const Duration(days: 2));
      expect(
        DarovaniKarta.smiUkazat(
          ted: ted,
          prvni: den0,
          odlozenoDo: ted.add(const Duration(days: 1)),
        ),
        isFalse,
      );
      expect(
        DarovaniKarta.smiUkazat(ted: ted, prvni: den0, nikdy: true),
        isFalse,
      );
    });
  });

  testWidgets('první Přehled jen zapamatuje čas, karta se neukáže',
      (tester) async {
    SharedPreferences.setMockInitialValues({});
    await pust(tester, ted: den0, s: stav());
    expect(karta, findsNothing);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getInt(DarovaniKarta.klicPrvni), den0.millisecondsSinceEpoch);
  });

  testWidgets('po 24 h a server darování nabízí ⇒ karta', (tester) async {
    SharedPreferences.setMockInitialValues(
        {DarovaniKarta.klicPrvni: den0.millisecondsSinceEpoch},);
    await pust(tester,
        ted: den0.add(const Duration(hours: 25)), s: stav(),);
    expect(karta, findsOneWidget);
    expect(find.text('Chcete pomoci výzkumu diabetu?'), findsOneWidget);
  });

  testWidgets('server darování nenabízí nebo už daruje ⇒ nic', (tester) async {
    SharedPreferences.setMockInitialValues(
        {DarovaniKarta.klicPrvni: den0.millisecondsSinceEpoch},);
    final ted = den0.add(const Duration(days: 3));
    await pust(tester, ted: ted, s: stav(available: false));
    expect(karta, findsNothing);
    await pust(tester, ted: ted, s: stav(enabled: true));
    expect(karta, findsNothing);
  });

  testWidgets('Teď ne: za 30 dní, podruhé nikdy', (tester) async {
    SharedPreferences.setMockInitialValues(
        {DarovaniKarta.klicPrvni: den0.millisecondsSinceEpoch},);
    final ted = den0.add(const Duration(days: 2));
    await pust(tester, ted: ted, s: stav());
    await tester.tap(find.byKey(const ValueKey('darovani-karta-ted-ne')));
    await tester.pump();
    expect(karta, findsNothing);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getInt(DarovaniKarta.klicOdlozenoDo),
        ted.add(const Duration(days: 30)).millisecondsSinceEpoch,);

    // 29 dní poté nic, 31 dní poté znovu.
    await pust(tester, ted: ted.add(const Duration(days: 29)), s: stav());
    expect(karta, findsNothing);
    final pozdeji = ted.add(const Duration(days: 31));
    await pust(tester, ted: pozdeji, s: stav());
    expect(karta, findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('darovani-karta-ted-ne')));
    await tester.pump();
    expect(prefs.getBool(DarovaniKarta.klicNikdy), isTrue);
  });

  testWidgets('Už se neptat ⇒ nikdy', (tester) async {
    SharedPreferences.setMockInitialValues(
        {DarovaniKarta.klicPrvni: den0.millisecondsSinceEpoch},);
    await pust(tester, ted: den0.add(const Duration(days: 2)), s: stav());
    await tester.tap(find.byKey(const ValueKey('darovani-karta-nikdy')));
    await tester.pump();
    expect(karta, findsNothing);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getBool(DarovaniKarta.klicNikdy), isTrue);
  });

  testWidgets('Zjistit víc otevře darování a počítá se jako Teď ne',
      (tester) async {
    SharedPreferences.setMockInitialValues(
        {DarovaniKarta.klicPrvni: den0.millisecondsSinceEpoch},);
    await pust(tester, ted: den0.add(const Duration(days: 2)), s: stav());
    await tester.tap(find.byKey(const ValueKey('darovani-karta-zjistit')));
    await tester.pumpAndSettle();
    expect(find.text('DAROVANI'), findsOneWidget);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getInt(DarovaniKarta.klicPocetOdlozeni), 1);
  });
}
