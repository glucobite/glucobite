/// ════════════════════════════════════════════════════════════════════════
/// „D1-5: »Zvací kód (studie)« natvrdo česky (`register_page.dart:214`)"
/// (backlog, balíček B2, 21. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// Registrace je jinak celá přes l10n (EN / CS / SK), jen pole zvacího kódu
/// mělo popisek a nápovědu natvrdo česky — EN/SK uživatel viděl uprostřed
/// přeložené obrazovky české pole. Oprava: klíče `registerInviteCodeLabel`
/// a `registerInviteCodeHelper` ve všech třech ARB souborech.
///
/// CO SE HLÍDÁ
///   1. Obrazovka registrace v EN locale ukazuje anglický popisek i nápovědu
///      a ⛔ žádný český text zvacího kódu.
///   2. V CS locale zůstává původní české znění (nic se nerozbilo).
///   3. Všechny tři jazyky mají překlad neprázdný a vzájemně různý (odhalí
///      copy-paste českého textu do EN/SK).
///
/// MUTACE, kterými se test ověřoval (každá ho zčervenala):
///   * `labelText: 'Zvací kód (studie)'` natvrdo zpátky → test 1.
///   * v `app_localizations_en.dart` český text místo anglického → test 3.
///
///     cd mobile && flutter test test/registrace_zvaci_kod_l10n_2026_09_21_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/register_page.dart';

void main() {
  Widget host(String locale) => MaterialApp(
        locale: Locale(locale),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const RegisterPage(),
      );

  testWidgets('EN: pole zvacího kódu je anglicky, ne česky', (tester) async {
    await tester.pumpWidget(host('en'));
    await tester.pumpAndSettle();

    expect(find.text('Invite code (study)'), findsOneWidget);
    expect(
      find.text('If you have an invite code for the study, enter it here.'),
      findsOneWidget,
    );
    expect(find.text('Zvací kód (studie)'), findsNothing);
    expect(find.textContaining('Máte-li zvací kód'), findsNothing);
  });

  testWidgets('CS: původní české znění zůstává', (tester) async {
    await tester.pumpWidget(host('cs'));
    await tester.pumpAndSettle();

    expect(find.text('Zvací kód (studie)'), findsOneWidget);
    expect(
      find.text('Máte-li zvací kód do studie, zadejte ho sem.'),
      findsOneWidget,
    );
  });

  test('EN / CS / SK mají překlad neprázdný a vzájemně různý', () async {
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    final cs = await AppLocalizations.delegate.load(const Locale('cs'));
    final sk = await AppLocalizations.delegate.load(const Locale('sk'));

    for (final l in [en, cs, sk]) {
      expect(l.registerInviteCodeLabel.trim(), isNotEmpty);
      expect(l.registerInviteCodeHelper.trim(), isNotEmpty);
    }
    expect(en.registerInviteCodeLabel, isNot(cs.registerInviteCodeLabel));
    expect(sk.registerInviteCodeLabel, isNot(cs.registerInviteCodeLabel));
    expect(en.registerInviteCodeHelper, isNot(cs.registerInviteCodeHelper));
    expect(sk.registerInviteCodeHelper, isNot(cs.registerInviteCodeHelper));
  });
}
