// 🌗 RUN8 B9 (5. 11. 2026), fáze 2 — volba „Tmavý / světlý režim"
// v Nastavení.
//
// Co hlídá:
//  1. výchozí stav = TMAVÝ (nic uloženo ⇒ ThemeMode.dark, tmavé téma),
//  2. volba Světlý / Podle systému / Tmavý se hned projeví a uloží (nový
//     klíč `app_vzhled_rezim`), po „restartu" se načte,
//  3. ⛔ starý klíč `theme_mode` (zálohovaný na server, mohl zůstat na
//     'light') světlý režim NEZAPNE a legacy `setThemeMode` volbu nemění,
//  4. klíč je zařazený jako vzhled ZAŘÍZENÍ (při přepnutí účtu zůstává),
//  5. dlaždice je zapojená v Nastavení.
//
// „Dnes spadne": `AppSettingsNotifier.appearance / setAppearance`,
// `AppearanceModeTile`, `PrefKeys.appVzhledRezim` a texty `b9Rezim*`
// neexistují; appka vždy vrací ThemeMode.dark.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/appearance_store.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/appearance_mode_tile.dart';

import '../../helpers/mock_user_settings_service.dart';

Widget _app(AppSettingsNotifier notifier) => ListenableBuilder(
      listenable: notifier,
      builder: (context, _) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        theme: AppTheme.light(accent: notifier.accent.palette),
        darkTheme: AppTheme.dark(accent: notifier.accent.palette),
        themeMode: notifier.themeMode,
        home: Scaffold(
          body: ListView(
            children: [AppearanceModeTile(notifier: notifier)],
          ),
        ),
      ),
    );

GbColors _barvy(WidgetTester tester) =>
    GbColors.of(tester.element(find.byKey(AppearanceModeTile.tileKey)));

void main() {
  setUp(() => SharedPreferences.setMockInitialValues(<String, Object>{}));

  group('notifier', () {
    test('výchozí = tmavý (i po load bez uložené volby)', () async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      expect(n.appearance, AppearanceMode.dark);
      expect(n.themeMode, ThemeMode.dark);
      await n.load();
      expect(n.appearance, AppearanceMode.dark);
      expect(n.themeMode, ThemeMode.dark);
    });

    test('setAppearance: hned platí, uloží se, přežije restart', () async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      var pinged = 0;
      n.addListener(() => pinged++);
      await n.setAppearance(AppearanceMode.light);
      expect(n.themeMode, ThemeMode.light);
      expect(pinged, 1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(AppearanceStore.prefKey), 'light');

      final poRestartu = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await poRestartu.load();
      expect(poRestartu.appearance, AppearanceMode.light);

      await n.setAppearance(AppearanceMode.system);
      expect(n.themeMode, ThemeMode.system);
      await n.setAppearance(AppearanceMode.system);
      expect(pinged, 2, reason: 'stejná hodnota nepřekresluje');
    });

    test('⛔ starý theme_mode = light světlý nezapne', () async {
      final settings = createMockUserSettingsService();
      when(() => settings.getThemeMode()).thenAnswer((_) async => 'light');
      final n = AppSettingsNotifier(settingsService: settings);
      await n.load();
      expect(n.themeMode, ThemeMode.dark);
    });

    test('legacy setThemeMode (obnova ze zálohy) volbu vzhledu nemění',
        () async {
      final settings = createMockUserSettingsService();
      final n = AppSettingsNotifier(settingsService: settings);
      await n.setAppearance(AppearanceMode.light);
      await n.setThemeMode('dark');
      expect(n.appearance, AppearanceMode.light);
      await n.setAppearance(AppearanceMode.dark);
      await n.setThemeMode('light');
      expect(n.themeMode, ThemeMode.dark);
    });
  });

  test('klíč = AppearanceStore.prefKey a patří k zařízení (nemaže se)', () {
    expect(PrefKeys.appVzhledRezim, AppearanceStore.prefKey);
    expect(AccountSwitchCleanup.prefsZarizeni, contains(PrefKeys.appVzhledRezim));
  });

  group('dlaždice v Nastavení', () {
    testWidgets('výchozí: „Tmavý (výchozí)", appka tmavá', (tester) async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await tester.pumpWidget(_app(n));
      await tester.pumpAndSettle();
      expect(find.text('Tmavý / světlý režim'), findsOneWidget);
      expect(find.text('Tmavý (výchozí)'), findsOneWidget);
      expect(_barvy(tester), GbColors.dark);
    });

    testWidgets('výběr Světlý ⇒ appka světlá; zpět Tmavý ⇒ tmavá',
        (tester) async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await tester.pumpWidget(_app(n));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(AppearanceModeTile.tileKey));
      await tester.pumpAndSettle();
      for (final m in AppearanceMode.values) {
        expect(find.byKey(Key('b9-rezim-${m.id}')), findsOneWidget);
      }
      expect(find.textContaining('nízko červená'), findsOneWidget);

      await tester.tap(find.byKey(const Key('b9-rezim-light')));
      // ⚠️ změna tématu v MaterialApp animuje ⇒ pumpAndSettle.
      await tester.pumpAndSettle();
      expect(n.appearance, AppearanceMode.light);
      expect(_barvy(tester), GbColors.light);
      expect(find.text('Světlý'), findsOneWidget);

      await tester.tap(find.byKey(AppearanceModeTile.tileKey));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('b9-rezim-dark')));
      await tester.pumpAndSettle();
      expect(_barvy(tester), GbColors.dark);
    });

    testWidgets('Podle systému: řídí se jasem telefonu', (tester) async {
      final n = AppSettingsNotifier(
        settingsService: createMockUserSettingsService(),
      );
      await n.setAppearance(AppearanceMode.system);
      tester.platformDispatcher.platformBrightnessTestValue = Brightness.light;
      addTearDown(tester.platformDispatcher.clearPlatformBrightnessTestValue);
      await tester.pumpWidget(_app(n));
      await tester.pumpAndSettle();
      expect(_barvy(tester), GbColors.light);

      tester.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
      await tester.pumpAndSettle();
      expect(_barvy(tester), GbColors.dark);
    });

    test('Nastavení: dlaždice je zapojená', () {
      final zdroj = File(
        'lib/presentation/pages/settings/settings_page.dart',
      ).readAsStringSync();
      expect(zdroj, contains('AppearanceModeTile(notifier:'));
    });
  });
}
