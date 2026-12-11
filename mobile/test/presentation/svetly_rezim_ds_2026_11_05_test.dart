// 🌗 RUN8 B9 (5. 11. 2026) — stavebnice `widgets/ds/*` bere barvy z tématu.
//
//  * TMAVÉ téma ⇒ PŘESNĚ dnešní barvy (`DT.*`, opsané natvrdo).
//  * SVĚTLÉ téma ⇒ barvy `GbColors.light` (žádná tmavá plocha / světlý
//    text na bílé).
//
// „Dnes spadne": ve světlém tématu kreslí `AppCard` / `StatusBadge` /
// `MenuRow` / `BigGlucoseReadout` … natvrdo tmavé `DT.*`.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/app_button.dart';
import 'package:mobile/presentation/widgets/ds/app_card.dart';
import 'package:mobile/presentation/widgets/ds/app_chip.dart';
import 'package:mobile/presentation/widgets/ds/app_toggle.dart';
import 'package:mobile/presentation/widgets/ds/big_glucose_readout.dart';
import 'package:mobile/presentation/widgets/ds/list_rows.dart';
import 'package:mobile/presentation/widgets/ds/stat_tile.dart';
import 'package:mobile/presentation/widgets/ds/status_badge.dart';
import 'package:mobile/presentation/widgets/ds/tir_bar.dart';

Future<void> _pump(WidgetTester tester, ThemeData theme, Widget child) =>
    tester.pumpWidget(
      MaterialApp(
        theme: theme,
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: Padding(padding: const EdgeInsets.all(8), child: child),
          ),
        ),
      ),
    );

Color? _textColor(WidgetTester tester, String text) =>
    tester.widget<Text>(find.text(text)).style?.color;

Color? _boxColor(WidgetTester tester, Finder f) {
  final c = tester.widget<Container>(f);
  final d = c.decoration;
  if (d is BoxDecoration) return d.color;
  return c.color;
}

/// Dnešní tmavé hodnoty (opsané z `DT` před B9).
const _darkSurface = Color(0xFF1E1810);
const _darkSurface2 = Color(0xFF2A2117);
const _darkSurface3 = Color(0xFF352A1D);
const _darkBorder = Color(0xFF34291C);
const _darkText = Color(0xFFF4EEE6);
const _darkText2 = Color(0xFFB8AC9E);
const _darkText3 = Color(0xFFA09383);

void main() {
  final rezimy = <String, (ThemeData, GbColors)>{
    'tmavý': (AppTheme.dark(), GbColors.dark),
    'světlý': (AppTheme.light(), GbColors.light),
  };

  test('tmavá sada = dnešní hodnoty (kontrola konstant testu)', () {
    expect(GbColors.dark.surface, _darkSurface);
    expect(GbColors.dark.surface2, _darkSurface2);
    expect(GbColors.dark.surface3, _darkSurface3);
    expect(GbColors.dark.border, _darkBorder);
    expect(GbColors.dark.text, _darkText);
    expect(GbColors.dark.text2, _darkText2);
    expect(GbColors.dark.text3, _darkText3);
  });

  for (final r in rezimy.entries) {
    final (theme, c) = r.value;
    final jmeno = r.key;

    testWidgets('$jmeno: AppCard bez barvy = karta tématu', (tester) async {
      await _pump(tester, theme, const AppCard(child: Text('obsah')));
      final box = tester
          .widget<Container>(
            find
                .descendant(
                  of: find.byType(AppCard),
                  matching: find.byType(Container),
                )
                .first,
          )
          .decoration! as BoxDecoration;
      expect(box.color, c.surface);
      expect((box.border! as Border).top.color, c.border);
    });

    testWidgets('$jmeno: StatusBadge — podklad a písmo podle druhu',
        (tester) async {
      final ocekavane = <StatusBadgeKind, (Color, Color)>{
        StatusBadgeKind.good: (c.gluInTint, c.good),
        StatusBadgeKind.warn: (c.gluHighTint, c.warn),
        StatusBadgeKind.bad: (c.gluLowTint, c.bad),
        StatusBadgeKind.neutral: (c.surface3, c.text2),
        StatusBadgeKind.info: (c.infoTint, c.info),
      };
      for (final e in ocekavane.entries) {
        await _pump(tester, theme,
            StatusBadge(label: 'b-${e.key.name}', kind: e.key),);
        expect(_textColor(tester, 'b-${e.key.name}'), e.value.$2,
            reason: e.key.name,);
        final box = find.ancestor(
          of: find.text('b-${e.key.name}'),
          matching: find.byType(Container),
        );
        expect(_boxColor(tester, box.first), e.value.$1, reason: e.key.name);
      }
    });

    testWidgets('$jmeno: MenuRow a DsListRow — text tématu', (tester) async {
      await _pump(
        tester,
        theme,
        const Column(
          children: [
            MenuRow(icon: Icons.settings, title: 'menu', sub: 'pod'),
            DsListRow(
              icon: Icons.restaurant,
              title: 'radek',
              meta: 'meta',
              rightVal: '4,0 U',
              time: '12:00',
            ),
          ],
        ),
      );
      expect(_textColor(tester, 'menu'), c.text);
      expect(_textColor(tester, 'pod'), c.text2);
      expect(_textColor(tester, 'radek'), c.text);
      expect(_textColor(tester, 'meta'), c.text2);
      expect(_textColor(tester, '4,0 U'), c.text);
      expect(_textColor(tester, '12:00'), c.text3);
      final chevron = tester.widget<Icon>(find.byIcon(Icons.chevron_right));
      expect(chevron.color, c.text3);
    });

    testWidgets('$jmeno: StatTile — popisek, hodnota, plocha', (tester) async {
      await _pump(
        tester,
        theme,
        const StatTilesRow(
          tiles: [StatTile(label: 'tir', value: '72 %')],
        ),
      );
      expect(_textColor(tester, 'TIR'), c.text3);
      expect(_textColor(tester, '72 %'), c.text);
    });

    testWidgets('$jmeno: AppButton soft, AppChip, AppToggle', (tester) async {
      await _pump(
        tester,
        theme,
        const Column(
          children: [
            AppButton(label: 'soft', variant: AppButtonVariant.soft),
            AppChip(label: 'cip'),
            AppToggle(value: false),
          ],
        ),
      );
      expect(_textColor(tester, 'soft'), c.text);
      expect(_textColor(tester, 'cip'), c.text2);
      final knob = find.descendant(
        of: find.byType(AppToggle),
        matching: find.byType(Container),
      );
      expect(_boxColor(tester, knob.last), c.knobOff);
    });

    testWidgets('$jmeno: BigGlucoseReadout — semafor z tématu',
        (tester) async {
      for (final (v, barva) in <(double, Color)>[
        (3.0, c.gluLow),
        (6.0, c.gluIn),
        (12.0, c.gluHigh),
      ]) {
        await _pump(tester, theme, BigGlucoseReadout(value: v));
        final t = tester.widgetList<Text>(find.byType(Text)).first;
        expect(t.style?.color, barva, reason: '$v');
      }
      expect(_textColor(tester, 'mmol/L'), c.text2);
    });

    testWidgets('$jmeno: TirBar — segmenty a legenda', (tester) async {
      await _pump(
        tester,
        theme,
        const TirBar(inPct: 70, lowPct: 10, highPct: 20),
      );
      final barvy = tester
          .widgetList<Container>(find.byType(Container))
          .map((e) => e.color)
          .whereType<Color>()
          .toSet();
      expect(barvy, containsAll(<Color>[c.gluIn, c.gluLow, c.gluHigh]));
      final legenda = tester
          .widgetList<Text>(find.byType(Text))
          .map((t) => t.style?.color)
          .toSet();
      expect(legenda, <Color?>{c.text2});
    });
  }
}
