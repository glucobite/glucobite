// 🎨 T1-F (T1-13, O7 C + O7b B, noc 29.–30. 9. 2026) — akcentní barva
// a skrytý „Světlý" režim.
//
// Co hlídá:
//  1. výchozí akcent = PŘESNĚ dnešní měděná (stávající uživatel nic nepozná),
//  2. změna akcentu ⛔ nemění barvy glykémie / alarmů / stavů (konkrétní
//     hodnoty tokenů + vykreslený `BigGlucoseReadout`),
//  3. skrytý světlý režim: uložené 'light' / 'system' ⇒ tmavý, bez pádu,
//  4. kontrast (WCAG 2.x) každé předvolby na tmavých plochách.
//
// „Dnes spadne": `AccentPalette` / `AccentPreset` / `AccentStore` /
// `AppSettingsNotifier.accent|setAccent|effectiveThemeMode` /
// `AppTheme.dark(accent:)` neexistují; `AppTheme.light()` je světlé téma
// a uložené 'light' vede na `ThemeMode.light`.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/accent_store.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/presentation/widgets/ds/app_button.dart';
import 'package:mobile/presentation/widgets/ds/big_glucose_readout.dart';

import '../../helpers/mock_user_settings_service.dart';

/// Kontrastní poměr podle WCAG 2.x (stejně jako `kontrast_2026_09_2x_test`).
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
const double _wcagNetextovyPrvek = 3.0;

/// ⛔ Pevné barvy glykémie / alarmů / stavů — hodnoty OPSANÉ natvrdo,
/// ať test chytí i změnu samotného tokenu.
const Map<String, Color> _pevneBarvy = {
  'gluIn': Color(0xFF5BC97C),
  // 🔁 R6 (majitel 6. 11. 2026 „Zesílit") — VĚDOMĚ: červená #E85F57 → #EA6C64
  // (týž odstín, kontrast ≥ 4,5 : 1 i na surface3 a vlastním nádechu).
  'gluLow': Color(0xFFEA6C64),
  // 🔁 U14 / E7 C (UX4, 18. 10. 2026) — VĚDOMĚ: „vysoko" = žlutá #F2D35B.
  'gluHigh': Color(0xFFF2D35B),
  'good': Color(0xFF5BC97C),
  'warn': Color(0xFFE6A93E),
  'bad': Color(0xFFEA6C64),
  'info': Color(0xFF5AA6E0),
};

Map<String, Color> _aktualniPevne() => {
      'gluIn': DT.gluIn,
      'gluLow': DT.gluLow,
      'gluHigh': DT.gluHigh,
      'good': DT.good,
      'warn': DT.warn,
      'bad': DT.bad,
      'info': DT.info,
    };

void main() {
  group('1 — výchozí akcent = dnešní měděná', () {
    test('výchozí předvolba je měděná a má PŘESNĚ dnešní hodnoty', () {
      expect(AccentPreset.defaultPreset, AccentPreset.copper);
      const p = AccentPalette.copper;
      expect(p.accent, const Color(0xFFE0954E));
      expect(p.accentStrong, const Color(0xFFEBA45E));
      expect(p.accentPress, const Color(0xFFC47F3E));
      expect(p.accentTint, const Color(0x24E0954E));
      expect(p.accentTint2, const Color(0x38E0954E));
      expect(p.onAccent, const Color(0xFF221604));
      // a DT se nezměnil (legacy konstanty v nedotčených souborech)
      expect(DT.accent, const Color(0xFFE0954E));
      expect(DT.onAccent, const Color(0xFF221604));
    });

    test('AppTheme.dark() bez parametru = dnešní téma (měděná)', () {
      final t = AppTheme.dark();
      expect(t.brightness, Brightness.dark);
      expect(t.colorScheme.primary, DT.accent);
      expect(t.colorScheme.onPrimary, DT.onAccent);
      expect(t.extension<AccentPalette>(), AccentPalette.copper);
      expect(t.progressIndicatorTheme.color, DT.accent);
      expect(t.listTileTheme.iconColor, DT.accent);
      expect(t.navigationBarTheme.indicatorColor, DT.accentTint);
      expect(t.bottomNavigationBarTheme.selectedItemColor, DT.accent);
      expect(
        t.filledButtonTheme.style!.backgroundColor!.resolve(<WidgetState>{}),
        DT.accent,
      );
    });

    test('neznámá / chybějící uložená hodnota ⇒ měděná (⛔ žádná výjimka)',
        () {
      for (final id in <String?>[null, '', 'light', 'COPPER', 'fialova']) {
        expect(AccentPreset.fromId(id), AccentPreset.copper, reason: '$id');
      }
      for (final p in AccentPreset.values) {
        expect(AccentPreset.fromId(p.id), p);
      }
    });

    test('4–6 předvoleb, unikátní id i barvy', () {
      expect(AccentPreset.values.length, inInclusiveRange(4, 6));
      expect(AccentPreset.values.map((p) => p.id).toSet().length,
          AccentPreset.values.length,);
      expect(AccentPreset.values.map((p) => p.palette.accent).toSet().length,
          AccentPreset.values.length,);
    });

    testWidgets('AppButton / ikona bez tématu (holý MaterialApp) = měděná',
        (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(body: AppButton(label: 'OK')),
        ),
      );
      final material = tester.widget<Material>(
        find
            .descendant(
              of: find.byType(AppButton),
              matching: find.byType(Material),
            )
            .first,
      );
      expect(material.color, DT.accent);
    });
  });

  group('1b — uložení (jen lokálně) a notifier', () {
    setUp(() => SharedPreferences.setMockInitialValues({}));

    test('nic uloženo ⇒ měděná', () async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      expect(n.accent, AccentPreset.copper);
      await n.load();
      expect(n.accent, AccentPreset.copper);
    });

    test('uložená „teal" se načte; poškozená hodnota ⇒ měděná', () async {
      SharedPreferences.setMockInitialValues(
        {AccentStore.prefKey: 'teal'},
      );
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await n.load();
      expect(n.accent, AccentPreset.teal);

      SharedPreferences.setMockInitialValues(
        {AccentStore.prefKey: '###'},
      );
      final n2 = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await n2.load();
      expect(n2.accent, AccentPreset.copper);
    });

    test('setAccent uloží, upozorní posluchače a přežije „restart"', () async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      var pinged = 0;
      n.addListener(() => pinged++);
      await n.setAccent(AccentPreset.rose);
      expect(n.accent, AccentPreset.rose);
      expect(pinged, 1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(AccentStore.prefKey), 'rose');

      final poRestartu = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await poRestartu.load();
      expect(poRestartu.accent, AccentPreset.rose);
    });

    test('setAccent se stejnou hodnotou nic nepřekresluje', () async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      var pinged = 0;
      n.addListener(() => pinged++);
      await n.setAccent(AccentPreset.copper);
      expect(pinged, 0);
    });
  });

  group('2 — akcent ⛔ NEMĚNÍ barvy glykémie / alarmů / stavů', () {
    test('tokeny glykémie a stavů mají pevné hodnoty', () {
      expect(_aktualniPevne(), _pevneBarvy);
    });

    for (final preset in AccentPreset.values) {
      test('${preset.id}: téma nechává glykémii/alarmy beze změny', () {
        final t = AppTheme.dark(accent: preset.palette);
        expect(t.colorScheme.primary, preset.palette.accent);
        expect(t.extension<AccentPalette>(), preset.palette);
        // ⛔ pevné role
        expect(t.colorScheme.secondary, const Color(0xFF5BC97C));
        expect(t.colorScheme.error, const Color(0xFFEA6C64));
        expect(t.colorScheme.tertiary, const Color(0xFF5AA6E0));
        // semafor glykémie
        expect(glucoseColor(3.0), const Color(0xFFEA6C64));
        expect(glucoseColor(6.0), const Color(0xFF5BC97C));
        expect(glucoseColor(12.0), const Color(0xFFF2D35B)); // U14 / E7
        // tokeny se nepohnuly
        expect(_aktualniPevne(), _pevneBarvy);
      });

      test('${preset.id}: akcent není žádná z barev glykémie / alarmů', () {
        for (final e in _pevneBarvy.entries) {
          expect(preset.palette.accent, isNot(e.value), reason: e.key);
          expect(preset.palette.accentStrong, isNot(e.value), reason: e.key);
          expect(preset.palette.accentPress, isNot(e.value), reason: e.key);
        }
      });
    }

    testWidgets(
        'BigGlucoseReadout má stejné barvy zón pod měděnou i jiným akcentem',
        (tester) async {
      Future<Color?> barva(AccentPreset preset, double mmol) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.dark(accent: preset.palette),
            home: Scaffold(body: BigGlucoseReadout(value: mmol)),
          ),
        );
        return tester
            .widget<Text>(find.text(mmol.toStringAsFixed(1)))
            .style
            ?.color;
      }

      for (final preset in AccentPreset.values) {
        expect(await barva(preset, 3.0), const Color(0xFFEA6C64),
            reason: '${preset.id} low',);
        expect(await barva(preset, 6.0), const Color(0xFF5BC97C),
            reason: '${preset.id} in',);
        expect(await barva(preset, 12.0), const Color(0xFFF2D35B), // U14 E7
            reason: '${preset.id} high',);
      }
    });

    testWidgets('AppButton s override barvou (hypo akce) zůstává gluLow',
        (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.dark(accent: AccentPalette.teal),
          home: const Scaffold(
            body: AppButton(label: 'Hypo', color: DT.gluLow),
          ),
        ),
      );
      final material = tester.widget<Material>(
        find
            .descendant(
              of: find.byType(AppButton),
              matching: find.byType(Material),
            )
            .first,
      );
      expect(material.color, const Color(0xFFEA6C64));
    });

    testWidgets('AppButton bez override bere akcent z tématu', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.dark(accent: AccentPalette.teal),
          home: const Scaffold(body: AppButton(label: 'OK')),
        ),
      );
      final material = tester.widget<Material>(
        find
            .descendant(
              of: find.byType(AppButton),
              matching: find.byType(Material),
            )
            .first,
      );
      expect(material.color, AccentPalette.teal.accent);
    });
  });

  group('3 — skrytý „Světlý" režim (O7b = B)', () {
    test('uložené light / system / neznámé ⇒ tmavý režim', () {
      for (final v in ['light', 'system', 'dark', '', 'nesmysl']) {
        expect(
          AppSettingsNotifier.effectiveThemeMode(v),
          ThemeMode.dark,
          reason: v,
        );
      }
    });

    test('notifier s uloženým „light" načte tmavý režim (bez pádu)', () async {
      SharedPreferences.setMockInitialValues({});
      final settings = createMockUserSettingsService();
      when(() => settings.getThemeMode()).thenAnswer((_) async => 'light');
      final n = AppSettingsNotifier(settingsService: settings);
      await n.load();
      expect(n.themeMode, ThemeMode.dark);
      // ⭐ uloženou hodnotu nepřepisujeme
      verifyNever(() => settings.setThemeMode(any()));
    });

    // 🔁 RUN8 B9 (5. 11. 2026) — VĚDOMĚ: `AppTheme.light()` je od B9
    // skutečně světlé téma (světlá varianta TÉŽE předvolby akcentu).
    // Uživatel ho ale zatím NEDOSTANE: `effectiveThemeMode` (test výš)
    // pořád vrací tmavý. Podrobně `svetly_rezim_tema_2026_11_05_test.dart`.
    test('AppTheme.light() = světlé téma se světlou variantou akcentu', () {
      final t = AppTheme.light(accent: AccentPalette.lavender);
      expect(t.brightness, Brightness.light);
      expect(t.scaffoldBackgroundColor, isNot(DT.bg));
      expect(t.colorScheme.primary, AccentPalette.lavenderLight.accent);
      expect(
        AppTheme.light().colorScheme.primary,
        AccentPalette.copperLight.accent,
      );
    });
  });

  group('4 — kontrast (WCAG) každé předvolby na tmavých plochách', () {
    for (final preset in AccentPreset.values) {
      final p = preset.palette;
      test('${preset.id}: akcent a akcentStrong jako text ≥ 4,5 : 1', () {
        _plochy.forEach((jmeno, plocha) {
          expect(_kontrast(p.accent, plocha),
              greaterThanOrEqualTo(_wcagAaMalyText),
              reason: 'accent vs $jmeno',);
          expect(_kontrast(p.accentStrong, plocha),
              greaterThanOrEqualTo(_wcagAaMalyText),
              reason: 'accentStrong vs $jmeno',);
        });
      });

      test('${preset.id}: text na akcentu (tlačítko) ≥ 4,5 : 1', () {
        for (final pozadi in [p.accent, p.accentStrong, p.accentPress]) {
          expect(_kontrast(p.onAccent, pozadi),
              greaterThanOrEqualTo(_wcagAaMalyText),
              reason: 'onAccent vs $pozadi',);
        }
      });

      test('${preset.id}: akcent na podkladu tint2 ≥ 3 : 1 (netextový prvek)',
          () {
        for (final plocha in [DT.bg, DT.surface, DT.surface2]) {
          final podklad = Color.alphaBlend(p.accentTint2, plocha);
          expect(_kontrast(p.accent, podklad),
              greaterThanOrEqualTo(_wcagNetextovyPrvek),
              reason: 'accent vs tint2 nad $plocha',);
        }
      });

      test('${preset.id}: tinty mají stejnou průhlednost jako měděná', () {
        expect(p.accentTint.a, closeTo(DT.accentTint.a, 0.001));
        expect(p.accentTint2.a, closeTo(DT.accentTint2.a, 0.001));
      });
    }
  });
}
