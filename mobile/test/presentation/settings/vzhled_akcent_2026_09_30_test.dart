// 🎨 T1-F (O7 C + O7b B) — Nastavení → Vzhled: volba akcentu,
// skrytá volba „Světlý".
//
// ⚠️ Používá nové ARB klíče `t1fAccent*` (dávka
// `tool/l10n_batches/T1-F.json`) ⇒ zkompiluje se až po integraci textů.
//
// „Dnes spadne": `AccentColorTile` neexistuje; Nastavení ukazuje
// `_ThemeModeTile` se „Světlý režim".
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/accent_store.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/accent_color_tile.dart';
import 'package:mobile/presentation/widgets/ds/big_glucose_readout.dart';

import '../../helpers/mock_user_settings_service.dart';

/// Obal jako `app.dart`: téma se staví z notifieru ⇒ změna akcentu
/// překreslí celou appku.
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
            children: [
              AccentColorTile(notifier: notifier),
              const BigGlucoseReadout(value: 3.0),
            ],
          ),
        ),
      ),
    );

void main() {
  late AppSettingsNotifier notifier;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    notifier = AppSettingsNotifier(
      settingsService: createMockUserSettingsService(),
    );
  });

  testWidgets('dlaždice ukazuje výchozí měděnou', (tester) async {
    await tester.pumpWidget(_app(notifier));
    await tester.pumpAndSettle();
    expect(find.byKey(AccentColorTile.tileKey), findsOneWidget);
    expect(find.text('Vzhled'), findsOneWidget);
    expect(find.text('Barva zvýraznění: Měděná (výchozí)'), findsOneWidget);
  });

  testWidgets(
      'výběr nabízí 5 barev, ⛔ žádný „Světlý režim"; volba se projeví hned',
      (tester) async {
    await tester.pumpWidget(_app(notifier));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(AccentColorTile.tileKey));
    await tester.pumpAndSettle();

    for (final p in AccentPreset.values) {
      expect(find.byKey(Key('t1f-accent-${p.id}')), findsOneWidget);
    }
    expect(find.text('Světlý režim'), findsNothing);
    expect(find.text('Systémový'), findsNothing);

    await tester.tap(find.byKey(const Key('t1f-accent-teal')));
    await tester.pumpAndSettle();

    expect(notifier.accent, AccentPreset.teal);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString(AccentStore.prefKey), 'teal');

    // téma se přestavělo
    final ctx = tester.element(find.byKey(AccentColorTile.tileKey));
    expect(Theme.of(ctx).colorScheme.primary, AccentPalette.teal.accent);
    expect(find.text('Barva zvýraznění: Tyrkysová'), findsOneWidget);

    // ⛔ glykémie pod hranicí zůstává červená
    // 1611 (28. 10. 2026): cs ⇒ desetinná čárka.
    final hodnota = tester.widget<Text>(find.text('3,0'));
    expect(hodnota.style?.color, DT.gluLow);
  });

  test('Nastavení: dlaždice akcentu je zapojená a volba „Světlý" pryč', () {
    // Stránka Nastavení potřebuje desítky služeb z GetIt ⇒ hlídáme zdroj.
    final zdroj = File(
      'lib/presentation/pages/settings/settings_page.dart',
    ).readAsStringSync();
    expect(zdroj, contains('AccentColorTile(notifier:'));
    expect(zdroj, isNot(contains('l10n.lightMode')));
    expect(zdroj, isNot(contains('class _ThemeModeTile')));
  });
}
