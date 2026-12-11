// A11Y01 + A11Y02 (audit 2026-09-23, vlna V6-E) — přístupnost:
//  * A11Y01: token `DT.text3` (drobné šedé popisky, osy, nevybraná spodní
//    lišta, hláška o záložním senzoru) musí mít vůči tmavým plochám kontrast
//    aspoň 4,5 : 1 (WCAG AA pro malý text). Dnešní `#82766A` má 4,3 / 4,0 /
//    3,6 / 3,2 : 1 ⇒ testy níž spadnou.
//  * A11Y02: otazníček `InfoButton` (vysvětlení statistik) musí mít cíl
//    klepnutí aspoň 48×48 dp a popisek pro čtečku obrazovky. Dnes je to
//    18×18 dp bez popisku ⇒ testy níž spadnou.
// ⭐ Mění se jen vzhled/klikací plocha — texty ani chování (dialog) ne.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/stat_tile.dart';
import 'package:mobile/presentation/widgets/info_button.dart';

/// Kontrastní poměr podle WCAG 2.x: (L_světlejší + 0,05) / (L_tmavší + 0,05).
double _kontrast(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final svetlejsi = la > lb ? la : lb;
  final tmavsi = la > lb ? lb : la;
  return (svetlejsi + 0.05) / (tmavsi + 0.05);
}

const Map<String, Color> _plochy = {
  'bg': DT.bg,
  'surface': DT.surface,
  'surface2': DT.surface2,
  'surface3': DT.surface3,
};

const double _wcagAaMalyText = 4.5;

// InfoButton bere popisek pro čtečku z ARB (l10n) ⇒ překlady + čeština.
Widget _obal(Widget child) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: Center(child: child)),
    );

void main() {
  group('A11Y01 — kontrast textových tokenů', () {
    test('text3 má vůči bg / surface / surface2 / surface3 kontrast ≥ 4,5 : 1',
        () {
      _plochy.forEach((jmeno, plocha) {
        final pomer = _kontrast(DT.text3, plocha);
        expect(
          pomer,
          greaterThanOrEqualTo(_wcagAaMalyText),
          reason: 'DT.text3 vs DT.$jmeno = ${pomer.toStringAsFixed(2)} : 1',
        );
      });
    });

    test('text a text2 splňují 4,5 : 1 na všech plochách (regrese)', () {
      _plochy.forEach((jmeno, plocha) {
        expect(
          _kontrast(DT.text, plocha),
          greaterThanOrEqualTo(_wcagAaMalyText),
          reason: 'DT.text vs DT.$jmeno',
        );
        expect(
          _kontrast(DT.text2, plocha),
          greaterThanOrEqualTo(_wcagAaMalyText),
          reason: 'DT.text2 vs DT.$jmeno',
        );
      });
    });

    test('hierarchie textu zůstává: text3 je tlumenější než text2 a text', () {
      expect(
        DT.text3.computeLuminance(),
        lessThan(DT.text2.computeLuminance()),
      );
      expect(
        DT.text2.computeLuminance(),
        lessThan(DT.text.computeLuminance()),
      );
    });

    testWidgets(
        'StatTile: popisek 11 px v text3 na surface splní textContrastGuideline',
        (tester) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            backgroundColor: DT.surface,
            body: Center(
              child: StatTile(label: 'Průměr', value: '7,2'),
            ),
          ),
        ),
      );
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      handle.dispose();
    });
  });

  group('A11Y02 — InfoButton: cíl klepnutí a popisek', () {
    const titulek = 'Test metrika';
    const popis = 'Popis metriky pro test.';

    testWidgets('cíl klepnutí je aspoň 48×48 dp', (tester) async {
      await tester.pumpWidget(
        _obal(const InfoButton(title: titulek, description: popis)),
      );
      final velikost = tester.getSize(find.byType(InfoButton));
      expect(velikost.width, greaterThanOrEqualTo(48));
      expect(velikost.height, greaterThanOrEqualTo(48));
    });

    testWidgets('viditelný kroužek zůstává 18×18 (jen vzhled se nemění)',
        (tester) async {
      await tester.pumpWidget(
        _obal(const InfoButton(title: titulek, description: popis)),
      );
      final kruh = find.descendant(
        of: find.byType(InfoButton),
        matching: find.byType(DecoratedBox),
      );
      expect(tester.getSize(kruh), const Size(18, 18));
    });

    testWidgets('klepnutí na okraj cíle (mimo kroužek) otevře vysvětlení',
        (tester) async {
      await tester.pumpWidget(
        _obal(const InfoButton(title: titulek, description: popis)),
      );
      final plocha = tester.getRect(find.byType(InfoButton));
      // Levý horní roh cíle — dnes (18×18 kruh) mimo kruh ⇒ nic se neotevře.
      await tester.tapAt(plocha.topLeft + const Offset(2, 2));
      await tester.pumpAndSettle();
      expect(find.text(popis), findsOneWidget);
      expect(find.text(titulek), findsOneWidget);
    });

    testWidgets('čtečka obrazovky: tlačítko s popiskem „Vysvětlení: …"',
        (tester) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        _obal(const InfoButton(title: titulek, description: popis)),
      );
      expect(
        tester.getSemantics(find.byType(InfoButton)),
        isSemantics(
          label: 'Vysvětlení: $titulek',
          isButton: true,
          hasTapAction: true,
        ),
      );
      handle.dispose();
    });

    testWidgets('splňuje androidTapTargetGuideline a labeledTapTargetGuideline',
        (tester) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        _obal(const InfoButton(title: titulek, description: popis)),
      );
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      handle.dispose();
    });
  });
}
