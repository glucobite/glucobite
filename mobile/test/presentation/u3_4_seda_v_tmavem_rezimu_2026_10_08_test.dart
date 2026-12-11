// ⭐ U3-4 (drobnost 7, 8. 10. 2026): poslední `Colors.grey.shade700` v appce.
//
// Text natvrdo `Colors.grey.shade700` (#616161) byl v tmavém tématu appky
// (pozadí karet / dialogů #1E1810 / #2A2117) skoro nečitelný (kontrast
// ≈ 2,5–3 : 1, WCAG chce ≥ 4,5). Místa: dialog před exportem
// (`export_page.dart` `_dialogSection`), podtitulek typu inzulinu
// v průvodci perem (`add_pen_wizard_page.dart` `_subtypeCard`) a poznámky
// v dialogu nevyužitých zdrojů (`export_unused_sources_dialog.dart`).
// Teď `colorScheme.onSurfaceVariant` z tématu.
//
// „Dnes padá" (HEAD 94f9e755): statická kontrola najde 3× `Colors.grey.shade700`
// v `lib/`; widgetový test dialogu by měl barvu #616161 ⇒ kontrast pod 4,5
// (doklad: záporná kontrola níž počítá kontrast staré barvy).
//
// ⛔ Mění se jen barva textu — texty, pozadí, logika exportu ne.
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/export_unused_sources_dialog.dart';

double _kontrast(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final svetlejsi = la > lb ? la : lb;
  final tmavsi = la > lb ? lb : la;
  return (svetlejsi + 0.05) / (tmavsi + 0.05);
}

void main() {
  final temata = <String, ThemeData>{
    'tmavé': AppTheme.dark(),
    'světlé': AppTheme.light(),
  };

  test('stara_seda_byla_v_tmavem_nectitelna_2026_10_08', () {
    // Záporná kontrola = doklad „dnes padá": dřívější barva neprojde.
    final s = AppTheme.dark().colorScheme;
    expect(_kontrast(Colors.grey.shade700, s.surface), lessThan(4.5));
    expect(
      _kontrast(Colors.grey.shade700, s.surfaceContainerHigh),
      lessThan(4.5),
    );
  });

  for (final e in temata.entries) {
    test('on_surface_variant_kontrast_${e.key}_2026_10_08', () {
      final s = e.value.colorScheme;
      expect(
        _kontrast(s.onSurfaceVariant, s.surface),
        greaterThanOrEqualTo(4.5),
        reason: '${e.key}: karta / průvodce',
      );
      expect(
        _kontrast(s.onSurfaceVariant, s.surfaceContainerHigh),
        greaterThanOrEqualTo(4.5),
        reason: '${e.key}: dialog',
      );
    });

    testWidgets('dialog_nevyuzitych_zdroju_citelny_${e.key}_2026_10_08',
        (tester) async {
      final tema = e.value;
      await tester.pumpWidget(
        MaterialApp(
          theme: tema,
          darkTheme: tema,
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(
            body: ExportUnusedSourcesDialog(
              sources: [
                UnusedSourceWithData(
                  key: 'garmin',
                  label: 'Garmin',
                  intent: 'dont_use',
                  daysWithData: 3,
                ),
              ],
            ),
          ),
        ),
      );
      await tester.pump();
      final l10n = lookupAppLocalizations(const Locale('cs'));
      final pozadi = tema.dialogTheme.backgroundColor ??
          tema.colorScheme.surfaceContainerHigh;
      for (final text in [
        l10n.exportUnusedSourcesNote,
        l10n.exportUnusedSourcesHint,
      ]) {
        final w = tester.widget<Text>(find.text(text));
        final barva = w.style?.color;
        expect(barva, isNotNull, reason: text);
        expect(barva, isNot(Colors.grey.shade700), reason: text);
        expect(
          _kontrast(barva!, pozadi),
          greaterThanOrEqualTo(4.5),
          reason: '${e.key}: $text',
        );
      }
    });
  }

  test('v_lib_neni_natvrdo_grey_shade700_2026_10_08', () {
    final nalezy = <String>[];
    for (final f in Directory('lib').listSync(recursive: true)) {
      if (f is! File || !f.path.endsWith('.dart')) continue;
      final radky = f.readAsLinesSync();
      for (var i = 0; i < radky.length; i++) {
        final r = radky[i];
        final komentar = r.indexOf('//');
        final kod = komentar >= 0 ? r.substring(0, komentar) : r;
        if (kod.contains('Colors.grey.shade700')) {
          nalezy.add('${f.path}:${i + 1}');
        }
      }
    }
    expect(nalezy, isEmpty);
  });

  test('tri_mista_maji_barvu_z_tematu_2026_10_08', () {
    for (final cesta in [
      'lib/presentation/pages/export/export_page.dart',
      'lib/presentation/pages/insulin/add_pen_wizard_page.dart',
      'lib/presentation/widgets/export_unused_sources_dialog.dart',
    ]) {
      expect(
        File(cesta).readAsStringSync().contains('colorScheme.onSurfaceVariant'),
        isTrue,
        reason: cesta,
      );
    }
  });
}
