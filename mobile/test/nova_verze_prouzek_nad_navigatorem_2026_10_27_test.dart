/// ════════════════════════════════════════════════════════════════════════
/// 🔴 Proužek „Je k dispozici verze X" NAD Navigatorem (Zkušebna Z, 27. 10. 2026)
///
/// V appce je proužek v `MaterialApp.router(builder: …)` (`app.dart`) — tedy
/// NAD Navigatorem, kde ⛔ není Overlay. Tlačítko „Zavřít" mělo `tooltip`, a
/// Tooltip bez Overlay hází „No Overlay widget found" ⇒ v ladicím buildu celá
/// appka pod červenou chybou (Zkušebna: 1.36.0 i 1.37.0, logcat
/// `IconButton-[<'newer_version_notice_dismiss'>]`).
///
/// Starší testy (`nova_verze_oznameni_2026_09_24_test.dart`) dávaly proužek do
/// `home:` (POD Navigator, Overlay tam je) ⇒ chybu neviděly.
///
/// dnes spadne (výjimka „No Overlay widget found") → po opravě projde.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/newer_version_notice.dart';

void main() {
  final gate = AppVersionGate.instance;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  tearDown(() {
    gate.updateOffer.value = null;
  });

  // Přesně jako `app.dart`: proužek v `builder:` (nad Navigatorem).
  Widget appJakoVProdukci() => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        builder: (context, child) =>
            NewerVersionNotice(child: child ?? const SizedBox.shrink()),
        home: const Scaffold(body: Center(child: Text('OBSAH APPKY'))),
      );

  for (final nabidka in const [
    AppUpdateOffer(latestVersion: '1.37.0', updateUrl: null),
    AppUpdateOffer(
      latestVersion: '1.37.0',
      updateUrl: 'https://example.invalid/GlucoBite-1.37.0.apk',
    ),
  ]) {
    testWidgets(
        'proužek nad Navigatorem se vykreslí bez chyby a jde zavřít '
        '(odkaz: ${nabidka.hasDownloadUrl}) _2026_10_27', (tester) async {
      gate.updateOffer.value = nabidka;
      await tester.pumpWidget(appJakoVProdukci());
      await tester.pump();
      await tester.pump();

      expect(tester.takeException(), isNull);
      expect(find.byKey(const Key('newer_version_notice')), findsOneWidget);
      expect(find.text('OBSAH APPKY'), findsOneWidget);
      // ⭐ Čtečka obrazovky pořád ví, co tlačítko dělá.
      expect(find.bySemanticsLabel('Zavřít'), findsOneWidget);

      await tester.tap(find.byKey(const Key('newer_version_notice_dismiss')));
      await tester.pump();
      await tester.pump();
      expect(tester.takeException(), isNull);
      expect(find.byKey(const Key('newer_version_notice')), findsNothing);
      expect(find.text('OBSAH APPKY'), findsOneWidget);
    });
  }
}
