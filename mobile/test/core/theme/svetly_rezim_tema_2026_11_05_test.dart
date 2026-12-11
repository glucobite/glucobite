// 🌗 RUN8 B9 (5. 11. 2026) — světlý režim, fáze 1: tokeny a téma.
//
// 🗣️ Majitel 5. 11. 2026: „9 -> zkus to udělat teď jako dlouhý run".
//
// Co hlídá:
//  1. ⭐ TMAVÉ téma je PŘESNĚ dnešní (hodnoty opsané natvrdo z kódu před
//     B9) ⇒ kdo nic nepřepne, nic nepozná.
//  2. `GbColors.dark` = 1 : 1 dnešní `DT.*`.
//  3. `AppTheme.light()` je skutečně SVĚTLÉ téma (dřív vracelo tmavé).
//  4. Volba vzhledu (`AppearanceStore`): výchozí = TMAVÝ; neznámé / poškozené
//     ⇒ tmavý; ⛔ starý klíč `theme_mode` (zálohovaný na server) se nečte —
//     kdo si kdysi zvolil „Světlý" ve staré verzi, světlý NEDOSTANE sám.
//  5. Semafor glykémie: prahy stejné v obou režimech, mění se jen odstín.
//
// „Dnes spadne": `GbColors`, `AccentPreset.lightPalette`, `AppearanceStore`,
// `AppearanceMode` neexistují; `AppTheme.light()` vrací tmavé téma.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/appearance_store.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';

void main() {
  group('1 — tmavé téma = dnešek (beze změny)', () {
    final t = AppTheme.dark();
    final s = t.colorScheme;

    test('jas a plochy', () {
      expect(t.brightness, Brightness.dark);
      expect(t.useMaterial3, isTrue);
      expect(t.scaffoldBackgroundColor, const Color(0xFF131009));
      expect(t.cardColor, const Color(0xFF1E1810));
      expect(t.dividerColor, const Color(0xFF34291C));
      expect(s.surface, const Color(0xFF1E1810));
      expect(s.onSurface, const Color(0xFFF4EEE6));
      expect(s.onSurfaceVariant, const Color(0xFFB8AC9E));
      expect(s.surfaceContainerLowest, const Color(0xFF131009));
      expect(s.surfaceContainerLow, const Color(0xFF1E1810));
      expect(s.surfaceContainer, const Color(0xFF2A2117));
      expect(s.surfaceContainerHigh, const Color(0xFF2A2117));
      expect(s.surfaceContainerHighest, const Color(0xFF352A1D));
      expect(s.outline, const Color(0xFF463726));
      expect(s.outlineVariant, const Color(0xFF34291C));
    });

    test('akcent, stavy a kontejnery', () {
      expect(s.primary, const Color(0xFFE0954E));
      expect(s.onPrimary, const Color(0xFF221604));
      expect(
        s.primaryContainer,
        Color.alphaBlend(const Color(0x24E0954E), const Color(0xFF1E1810)),
      );
      expect(s.onPrimaryContainer, const Color(0xFFF4EEE6));
      expect(s.secondary, const Color(0xFF5BC97C));
      expect(s.onSecondary, const Color(0xFF0E2316));
      // R6 (majitel 6. 11. 2026 „Zesílit“): červená o 2,5 % světlejší,
      // písmo na ní tmavé (dřív #E85F57 + bílá = 3,38 : 1).
      expect(s.error, const Color(0xFFEA6C64));
      expect(s.onError, const Color(0xFF2A0B08));
      expect(s.tertiary, const Color(0xFF5AA6E0));
      expect(s.tertiaryContainer, const Color(0xFF13212D));
      expect(s.onTertiaryContainer, const Color(0xFFD6E8F7));
    });

    test('komponenty (lišta, karty, pole, snackbar, čip, navigace)', () {
      expect(t.appBarTheme.backgroundColor, const Color(0xFF131009));
      expect(t.appBarTheme.foregroundColor, const Color(0xFFF4EEE6));
      expect(t.appBarTheme.titleTextStyle?.color, const Color(0xFFF4EEE6));
      expect(t.appBarTheme.titleTextStyle?.fontSize, 21);
      expect(t.cardTheme.color, const Color(0xFF1E1810));
      expect(t.inputDecorationTheme.fillColor, const Color(0xFF2A2117));
      expect(t.inputDecorationTheme.hintStyle?.color, const Color(0xFFA09383));
      expect(
        t.inputDecorationTheme.labelStyle?.color,
        const Color(0xFFB8AC9E),
      );
      expect(t.snackBarTheme.backgroundColor, const Color(0xFF352A1D));
      expect(
        t.snackBarTheme.contentTextStyle?.color,
        const Color(0xFFF4EEE6),
      );
      expect(t.chipTheme.backgroundColor, const Color(0xFF1E1810));
      expect(t.chipTheme.selectedColor, const Color(0xFFE0954E));
      expect(t.chipTheme.checkmarkColor, const Color(0xFF221604));
      expect(
        t.bottomNavigationBarTheme.backgroundColor,
        const Color(0xFF131009),
      );
      expect(
        t.bottomNavigationBarTheme.selectedItemColor,
        const Color(0xFFE0954E),
      );
      expect(
        t.bottomNavigationBarTheme.unselectedItemColor,
        const Color(0xFFA09383),
      );
      expect(t.navigationBarTheme.backgroundColor, const Color(0xFF131009));
      expect(t.navigationBarTheme.indicatorColor, const Color(0x24E0954E));
      expect(t.drawerTheme.backgroundColor, const Color(0xFF131009));
      expect(t.bottomSheetTheme.backgroundColor, const Color(0xFF1E1810));
      expect(t.popupMenuTheme.color, const Color(0xFF2A2117));
      expect(t.dividerTheme.color, const Color(0xFF34291C));
      expect(t.listTileTheme.textColor, const Color(0xFFF4EEE6));
      expect(t.listTileTheme.iconColor, const Color(0xFFE0954E));
      expect(t.progressIndicatorTheme.color, const Color(0xFFE0954E));
      expect(t.textTheme.bodyMedium?.color, const Color(0xFFF4EEE6));
      expect(t.textTheme.bodyMedium?.fontFamily, 'HankenGrotesk');
      expect(t.textTheme.headlineMedium?.color, const Color(0xFFF4EEE6));
    });

    test('přepínač (stav vybraný / nevybraný)', () {
      final sel = <WidgetState>{WidgetState.selected};
      final none = <WidgetState>{};
      final sw = t.switchTheme;
      expect(sw.trackColor?.resolve(sel), const Color(0xFFE0954E));
      expect(sw.trackColor?.resolve(none), const Color(0xFF352A1D));
      expect(sw.thumbColor?.resolve(sel), Colors.white);
      expect(sw.thumbColor?.resolve(none), const Color(0xFFCFC3B4));
      expect(sw.trackOutlineColor?.resolve(none), const Color(0xFF463726));
    });

    test('téma nese rozšíření: akcent + tmavé GbColors', () {
      expect(t.extension<AccentPalette>(), AccentPalette.copper);
      expect(t.extension<GbColors>(), GbColors.dark);
    });
  });

  group('2 — GbColors.dark = dnešní DT', () {
    test('každá role má hodnotu z DT', () {
      const d = GbColors.dark;
      expect(d.brightness, Brightness.dark);
      expect(d.bg, DT.bg);
      expect(d.surface, DT.surface);
      expect(d.surface2, DT.surface2);
      expect(d.surface3, DT.surface3);
      expect(d.border, DT.border);
      expect(d.border2, DT.border2);
      expect(d.text, DT.text);
      expect(d.text2, DT.text2);
      expect(d.text3, DT.text3);
      expect(d.gluIn, DT.gluIn);
      expect(d.gluLow, DT.gluLow);
      expect(d.gluHigh, DT.gluHigh);
      expect(d.gluInTint, DT.gluInTint);
      expect(d.gluLowTint, DT.gluLowTint);
      expect(d.gluHighTint, DT.gluHighTint);
      expect(d.good, DT.good);
      expect(d.warn, DT.warn);
      expect(d.bad, DT.bad);
      expect(d.info, DT.info);
      expect(d.infoTint, DT.infoTint);
      expect(d.infoBg, DT.infoBg);
      expect(d.infoText, DT.infoText);
      expect(d.infoLine, DT.infoLine);
    });

    test('bez rozšíření v tématu ⇒ tmavé (holý MaterialApp)', () {
      expect(GbColors.forBrightness(Brightness.dark), GbColors.dark);
    });

    testWidgets('GbColors.of bez rozšíření vrátí tmavé', (tester) async {
      late GbColors c;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) {
              c = context.gb;
              return const SizedBox();
            },
          ),
        ),
      );
      expect(c, GbColors.dark);
    });
  });

  group('3 — světlé téma je opravdu světlé', () {
    for (final preset in AccentPreset.values) {
      test('${preset.id}: světlé plochy, tmavý text, světlý akcent', () {
        final t = AppTheme.light(accent: preset.palette);
        expect(t.brightness, Brightness.light);
        expect(t.colorScheme.brightness, Brightness.light);
        expect(t.scaffoldBackgroundColor, GbColors.light.bg);
        expect(t.colorScheme.surface, GbColors.light.surface);
        expect(t.colorScheme.onSurface, GbColors.light.text);
        expect(t.textTheme.bodyMedium?.color, GbColors.light.text);
        expect(t.appBarTheme.backgroundColor, GbColors.light.bg);
        expect(t.extension<GbColors>(), GbColors.light);
        // ⭐ akcent se ve světlém režimu přepne na světlou variantu
        // TÉŽE předvolby (tmavá by na bílé nebyla čitelná).
        expect(t.extension<AccentPalette>(), preset.lightPalette);
        expect(t.colorScheme.primary, preset.lightPalette.accent);
        expect(t.colorScheme.secondary, GbColors.light.gluIn);
        expect(t.colorScheme.error, GbColors.light.bad);
        expect(t.colorScheme.tertiary, GbColors.light.info);
      });
    }

    test('tmavé předvolby akcentu se NEZMĚNILY', () {
      for (final p in AccentPreset.values) {
        expect(p.paletteFor(Brightness.dark), p.palette);
        expect(p.paletteFor(Brightness.light), p.lightPalette);
        expect(p.lightPalette, isNot(p.palette));
      }
    });
  });

  group('4 — volba vzhledu: výchozí tmavý', () {
    setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

    test('nic uloženo ⇒ tmavý (ThemeMode.dark)', () async {
      final m = await const AppearanceStore().load();
      expect(m, AppearanceMode.dark);
      expect(m.themeMode, ThemeMode.dark);
      expect(AppearanceMode.defaultMode, AppearanceMode.dark);
    });

    test('převod uložené hodnoty; neznámé / poškozené ⇒ tmavý', () {
      expect(AppearanceMode.fromId('dark'), AppearanceMode.dark);
      expect(AppearanceMode.fromId('light'), AppearanceMode.light);
      expect(AppearanceMode.fromId('system'), AppearanceMode.system);
      for (final v in <String?>[null, '', 'LIGHT', 'svetly', 'auto']) {
        expect(AppearanceMode.fromId(v), AppearanceMode.dark, reason: '$v');
      }
      expect(AppearanceMode.light.themeMode, ThemeMode.light);
      expect(AppearanceMode.system.themeMode, ThemeMode.system);
    });

    test('uložení a načtení (světlý, podle systému, zpět tmavý)', () async {
      const store = AppearanceStore();
      for (final m in AppearanceMode.values) {
        await store.save(m);
        expect(await store.load(), m);
      }
    });

    test('⛔ starý klíč theme_mode = "light" světlý NEZAPNE', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'theme_mode': 'light',
      });
      expect(await const AppearanceStore().load(), AppearanceMode.dark);
      expect(AppearanceStore.prefKey, isNot('theme_mode'));
    });

    test('poškozená hodnota typu (int) ⇒ tmavý, bez pádu', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AppearanceStore.prefKey: 42,
      });
      expect(await const AppearanceStore().load(), AppearanceMode.dark);
    });
  });

  group('5 — semafor glykémie: stejné prahy, jiný odstín', () {
    for (final c in <GbColors>[GbColors.dark, GbColors.light]) {
      test('${c.brightness.name}: 3,0 nízko · 6,0 v rozmezí · 12,0 vysoko',
          () {
        expect(c.forGlucose(3.0), c.gluLow);
        expect(c.forGlucose(3.9), c.gluIn); // hranice = v rozmezí (dnes)
        expect(c.forGlucose(6.0), c.gluIn);
        expect(c.forGlucose(10.0), c.gluIn);
        expect(c.forGlucose(12.0), c.gluHigh);
        expect(c.forGlucose(5.0, low: 5.5), c.gluLow);
      });
    }

    test('tmavý semafor = dnešní glucoseColor()', () {
      for (final v in <double>[2.5, 3.9, 7.0, 10.0, 10.1, 15.0]) {
        expect(GbColors.dark.forGlucose(v), glucoseColor(v), reason: '$v');
      }
    });

    test('světlé barvy zón se liší od sebe i od akcentu', () {
      const l = GbColors.light;
      final zony = <Color>[l.gluLow, l.gluIn, l.gluHigh];
      expect(zony.toSet().length, 3);
      for (final p in AccentPreset.values) {
        for (final z in zony) {
          expect(p.lightPalette.accent, isNot(z), reason: p.id);
        }
      }
    });
  });
}
