// ════════════════════════════════════════════════════════════════════════
// 🆕 O1 → c (25. 9. 2026) — výzva „který senzor je pro tebe hlavní?"
//
// Majitel, doslova *„jednoznačně C"*: vidí-li appka dva
// senzory s čerstvými daty a priorita NENÍ nastavená ⇒ alarmuje z obou
// a JEDNOU se zeptá (hlavní obrazovka). „Později" ⇒ 24 h klid, mezitím
// nenápadný řádek. Volba uloží prioritu stejně jako Nastavení.
//
//     cd mobile && flutter test test/presentation/dashboard/vyzva_prioritni_senzor_2026_09_25_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';

final DateTime t0 = DateTime(2026, 9, 25, 20);

const List<String> oba = <String>['libre_linkup', 'dexcom_share'];

Widget _app(
  List<String> fresh, {
  required DateTime Function() clock,
  List<CgmSourcePreference>? mirrored,
  VoidCallback? onChosen,
}) =>
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: ListView(
          children: [
            CgmPriorityPromptCard(
              freshSourceIds: fresh,
              clock: clock,
              onChosen: onChosen,
              mirrorToServer: (next) async => mirrored?.add(next),
            ),
          ],
        ),
      ),
    );

// 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
Finder get _otazka => find.textContaining('který je pro vás hlavní?');

/// PA-P3a: texty výzvy jsou v ARB (`cgmPriorityPrompt…`); test běží v cs.
final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

Finder get _radek => find.text(_cs.cgmPriorityPromptReminder);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  testWidgets('⭐ dva čerstvé senzory + priorita nenastavená ⇒ otázka',
      (tester) async {
    await tester.pumpWidget(_app(oba, clock: () => t0));
    await tester.pumpAndSettle();

    expect(_otazka, findsOneWidget);
    expect(
      find.text(
        'Vidím dva senzory (Libre, Dexcom) — který je pro vás hlavní? '
        'Podle něj se budou řídit alarmy, dávky i graf.',
      ),
      findsOneWidget,
    );
    expect(find.byKey(const ValueKey<String>('cgm_priority_libre_linkup')),
        findsOneWidget,);
    expect(find.byKey(const ValueKey<String>('cgm_priority_dexcom_share')),
        findsOneWidget,);
    expect(find.text(_cs.cgmPriorityPromptLater), findsOneWidget);
  });

  testWidgets('jen jeden čerstvý senzor ⇒ nic', (tester) async {
    await tester.pumpWidget(_app(<String>['libre_linkup'], clock: () => t0));
    await tester.pumpAndSettle();

    expect(_otazka, findsNothing);
    expect(_radek, findsNothing);
  });

  testWidgets('priorita už nastavená ⇒ nic', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      PrefKeys.cgmPriorityMode: 'prefer',
      PrefKeys.cgmPreferredSource: 'dexcom_share',
    });
    await tester.pumpWidget(_app(oba, clock: () => t0));
    await tester.pumpAndSettle();

    expect(_otazka, findsNothing);
    expect(_radek, findsNothing);
  });

  testWidgets(
      '⭐ volba Dexcom ⇒ priorita uložená STEJNĚ jako v Nastavení + zrcadlo '
      'na server + výzva zmizí', (tester) async {
    final mirrored = <CgmSourcePreference>[];
    var chosen = 0;
    await tester.pumpWidget(
      _app(
        oba,
        clock: () => t0,
        mirrored: mirrored,
        onChosen: () => chosen++,
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(
      find.byKey(const ValueKey<String>('cgm_priority_dexcom_share')),
    );
    await tester.pumpAndSettle();

    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString(PrefKeys.cgmPriorityMode), 'prefer');
    expect(prefs.getString(PrefKeys.cgmPreferredSource), 'dexcom_share');
    final loaded = await CgmSourcePreference.load(prefs);
    expect(loaded.isLatest, isFalse);
    expect(loaded.preferredId, 'dexcom_share');
    expect(mirrored.single.toJson(), <String, dynamic>{
      'mode': 'prefer',
      'preferred': 'dexcom_share',
    });
    expect(chosen, 1);
    expect(_otazka, findsNothing);
    expect(_radek, findsNothing);
  });

  testWidgets('⭐ „Později" ⇒ 24 h jen nenápadný řádek, potom znovu otázka',
      (tester) async {
    var ted = t0;
    await tester.pumpWidget(_app(oba, clock: () => ted));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey<String>('cgm_priority_later')));
    await tester.pumpAndSettle();

    expect(_otazka, findsNothing);
    expect(_radek, findsOneWidget);
    final prefs = await SharedPreferences.getInstance();
    expect(
      prefs.getInt(CgmPriorityPrompt.prefSnoozeUntilKey),
      t0.add(const Duration(hours: 24)).millisecondsSinceEpoch,
    );
    expect(prefs.getString(PrefKeys.cgmPriorityMode), isNull,
        reason: '„Později" prioritu NEnastaví — alarmy dál hlídají oba',);

    // Nová obrazovka za 23 h ⇒ pořád jen řádek.
    ted = t0.add(const Duration(hours: 23));
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(_app(oba, clock: () => ted));
    await tester.pumpAndSettle();
    expect(_otazka, findsNothing);
    expect(_radek, findsOneWidget);

    // Za 24 h ⇒ znovu otázka.
    ted = t0.add(const Duration(hours: 24, minutes: 1));
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(_app(oba, clock: () => ted));
    await tester.pumpAndSettle();
    expect(_otazka, findsOneWidget);
  });

  testWidgets('klepnutí na řádek otázku znovu otevře', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      CgmPriorityPrompt.prefSnoozeUntilKey:
          t0.add(const Duration(hours: 5)).millisecondsSinceEpoch,
    });
    await tester.pumpWidget(_app(oba, clock: () => t0));
    await tester.pumpAndSettle();
    expect(_radek, findsOneWidget);

    await tester.tap(_radek);
    await tester.pumpAndSettle();
    expect(_otazka, findsOneWidget);
  });
}
