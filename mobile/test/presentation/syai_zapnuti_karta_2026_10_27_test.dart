// 🔌 SYAI (vlna Syai, S1, 27. 10. 2026): karta zapnutí Syai (Nastavení →
// Senzory → Syai i průvodce).
//
// Q5 (majitel 25. 10. 2026): Syai výchozí NEZAPNUTÁ, zapíná se jen
// POTVRZENÍM „Používám senzory Syai, mám nainstalovanou oficiální aplikaci
// Syai a funguje mi spojení senzoru s ní (Bluetooth)"; po zapnutí karta ukáže
// „Čekám na první hodnotu…" (DK11).
//
// „Dnes spadne → po opravě projde": před S1 karta neexistovala.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/syai_zapnuti_karta.dart';

void main() {
  late Directory base;
  late Directory dir;
  final ted = DateTime(2026, 10, 27, 3, 0);

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    base = await Directory.systemTemp.createTemp('syai_karta_');
    dir = Directory('${base.path}/syai');
  });

  tearDown(() async {
    if (await base.exists()) await base.delete(recursive: true);
  });

  Future<void> postav(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 6000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: SyaiZapnutiKarta(
              nactiSlozku: () async => dir,
              hodiny: () => ted,
              jeAndroid: true,
            ),
          ),
        ),
      ),
    );
    await tester.pump();
  }

  File brana() => File('${dir.path}/${SyaiKlice.souborZapnuto}');

  testWidgets('syai_zapnuti_jen_s_potvrzenim_2026_10_27', (tester) async {
    await postav(tester);
    expect(find.text('Vypnuto'), findsOneWidget, reason: 'výchozí nezapnuto');

    // Bez potvrzení ⇒ nic se nezapne, appka řekne proč (DK11).
    await tester.tap(find.byKey(const ValueKey('syai-zapnout')));
    await tester.pump();
    expect(find.byKey(const ValueKey('syai-chyba')), findsOneWidget);
    expect(brana().existsSync(), isFalse);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getBool(SyaiKlice.prefZapnuto), isNot(true));

    // S potvrzením ⇒ zapnuto + „čekám na první hodnotu".
    await tester.tap(find.byKey(const ValueKey('syai-potvrzeni')));
    await tester.pump();
    // ⭐ RUN8 A12 / RUN5-P6 (5. 11. 2026): dřív pevných 300 ms `runAsync` —
    // při zátěži (celá sada) zápis brány na disk nestihl doběhnout ⇒ občas
    // červený test. Teď se ČEKÁ NA STAV (soubor brány + pref + text karty),
    // s horním stropem 20 s, ať test nikdy nevisí.
    await tester.runAsync(() async {
      await tester.tap(find.byKey(const ValueKey('syai-zapnout')));
      final strop = DateTime.now().add(const Duration(seconds: 20));
      while (DateTime.now().isBefore(strop)) {
        if (brana().existsSync() &&
            prefs.getBool(SyaiKlice.prefZapnuto) == true) {
          break;
        }
        await Future<void>.delayed(const Duration(milliseconds: 20));
      }
    });
    for (var i = 0; i < 200; i++) {
      await tester.pump(const Duration(milliseconds: 10));
      if (find.text('Čekám na první hodnotu…').evaluate().isNotEmpty) break;
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 10)),
      );
    }
    expect(brana().existsSync(), isTrue);
    expect(prefs.getBool(SyaiKlice.prefZapnuto), isTrue);
    expect(find.text('Čekám na první hodnotu…'), findsOneWidget);
    expect(find.byKey(const ValueKey('syai-vypnout')), findsOneWidget);

    await tester.pumpWidget(const SizedBox()); // zruší časovač obnovy
  });
}
