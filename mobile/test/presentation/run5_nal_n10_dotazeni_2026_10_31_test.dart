/// ════════════════════════════════════════════════════════════════════════
/// RUN5-NAL N10 dotažení (31. 10. 2026) — desetinná ČÁRKA v cs / sk i na
/// místech, kde ji přefocení návodu ještě nenašlo: Deník („7.0 U Rychlý",
/// „2.0 kostka"), Přidat jídlo / Katalog („1.0 ks", „19.0"), náhled exportu
/// („TIR 72.6%"), Statistiky („22.3", „2.96"), Pacientský profil („181.0"),
/// karta „Než si dáte korekci" („Ještě vám působí 4.9 U").
///
/// ⛔⛔ JEN ZOBRAZENÍ: hodnota, zaokrouhlení, výpočet ani strojová data se
/// nemění; en zůstává s tečkou. Vstupní pole dál berou čárku i tečku.
///
/// Dnes spadne (HEAD 15d032fd): texty v cs mají tečku („4.9 U", „4.0 %",
/// „19.0 U") a zdroje obrazovek mají `toStringAsFixed(1)` přímo v textu.
/// Po opravě projde.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/core/utils/upozorneni_korekce.dart';
import 'package:mobile/data/models/statistics_models.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';
import 'package:mobile/presentation/pages/meals_catalog/meals_catalog_page.dart';
import 'package:mobile/presentation/widgets/upozorneni_korekce_box.dart';

String _zdroj(String cesta) => File(cesta).readAsStringSync();

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));
  final sk = lookupAppLocalizations(const Locale('sk'));

  group('A. Přehled — „Než si dáte korekci" (N3)', () {
    const n3 = [UpozorneniKorekce(UpozorneniKorekceKod.n3, iobU: 4.9)];

    test('cs_sk_carka_en_tecka_hodnota_stejna_2026_10_31', () {
      expect(textyUpozorneniKorekce(cs, n3).single,
          contains('Ještě vám působí 4,9 U inzulinu'),);
      expect(textyUpozorneniKorekce(sk, n3).single, contains('4,9 U'));
      expect(textyUpozorneniKorekce(en, n3).single, contains('4.9 U'));
      // ⛔ Hodnota beze změny — jen oddělovač.
      expect(n3.single.iobU, 4.9);
    });

    Widget appka(Locale l, Widget child) => MaterialApp(
          locale: l,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: child),
        );

    tearDown(() => UserSettingsService.upozorneniKorekceZapnuto.value = true);

    testWidgets('karta_na_prehledu_cs_carka_2026_10_31', (tester) async {
      UserSettingsService.upozorneniKorekceZapnuto.value = true;
      await tester.pumpWidget(
        appka(const Locale('cs'), const UpozorneniKorekceBox(upozorneni: n3)),
      );
      expect(find.textContaining('4,9 U'), findsOneWidget);
      expect(find.textContaining('4.9 U'), findsNothing);
    });

    testWidgets('karta_na_prehledu_en_tecka_2026_10_31', (tester) async {
      UserSettingsService.upozorneniKorekceZapnuto.value = true;
      await tester.pumpWidget(
        appka(const Locale('en'), const UpozorneniKorekceBox(upozorneni: n3)),
      );
      expect(find.textContaining('4.9 U'), findsOneWidget);
    });
  });

  group('B. Statistiky — „z toho pod 3,9"', () {
    const stats = CGMStats(
      periodDays: 14, avgGlucose: 6.8, sdGlucose: 1.9, cvPercent: 28,
      gmiPercent: 6.3, gmiMmolmol: 45, tirPercent: 83, tbr1Percent: 2.5,
      tbr2Percent: 0, tar1Percent: 16, tar2Percent: 0, totalReadings: 3800,
      sensorActivePercent: 96,
    );

    test('cs_carka_en_tecka_2026_10_31', () {
      expect(textZTohoPod39(stats, cs), 'z toho pod 3,9: 2,5 %');
      expect(textZTohoPod39(stats, en), 'of which below 3.9: 2.5 %');
      expect(textZTohoPod39(stats), 'z toho pod 3,9: 2,5 %');
      expect(stats.tbr1Percent, 2.5);
    });
  });

  group('C. Katalog — průměr první dávky', () {
    String odznak(AppLocalizations l10n) => textOdznakuStatistiky(
          stitek: 'Oběd',
          vyskyty: 3,
          prumerPrvniDavky: 19.0,
          uspesnost: null,
          vyhodnoceno: 0,
          l10n: l10n,
        );

    test('cs_carka_en_tecka_2026_10_31', () {
      expect(odznak(cs), contains('19,0 U'));
      expect(odznak(cs), isNot(contains('19.0')));
      expect(odznak(en), contains('19.0 U'));
    });
  });

  group('D. Obrazovky — číslo v textu už ne natvrdo s tečkou', () {
    test('denik_zaznamy_2026_10_31', () {
      final z = _zdroj(
          'lib/presentation/pages/record_history/record_history_page.dart',);
      expect(z.contains(r"'${dose.amount.toStringAsFixed(1)} U"), isFalse);
      expect(z.contains(r"'${rescue.amount!.toStringAsFixed(1)} $label'"),
          isFalse,);
      expect(z, contains('mmolUi(context, dose.amount)'));
    });

    test('pridat_jidlo_a_katalog_porce_2026_10_31', () {
      for (final f in [
        'lib/presentation/pages/quick_add/quick_add_page.dart',
        'lib/presentation/pages/meals_catalog/meals_catalog_page.dart',
      ]) {
        final z = _zdroj(f);
        expect(
          z.contains(r"'${meal.defaultPortionValue} ${meal.defaultPortionUnit}'"),
          isFalse,
          reason: f,
        );
        expect(z, contains('desetinnaCarkaVTextuUi(context'), reason: f);
      }
    });

    test('nahled_exportu_tir_2026_10_31', () {
      final z = _zdroj('lib/presentation/pages/export/export_page.dart');
      expect(z.contains('tirPercent.toStringAsFixed(1)'), isFalse);
      expect(z, contains('mmolUi(context, _preview!.cgm.tirPercent)'));
    });

    test('statistiky_2026_10_31', () {
      final z = _zdroj(
          'lib/presentation/pages/insulin/insulin_statistics_page.dart',);
      expect(z.contains('stats.avgGlucose.toStringAsFixed(1)'), isFalse);
      expect(z.contains(r"'${isf.toStringAsFixed(2)} mmol/L/U'"), isFalse);
    });

    test('profil_predvyplneni_s_carkou_ukladani_bere_obe_2026_10_31', () {
      final z = _zdroj('lib/presentation/pages/profile/profile_page.dart');
      expect(z.contains(r"_heightCtrl.text = data['height_cm']?.toString() ?? '';"),
          isFalse,);
      expect(z, contains("_heightCtrl.text = _ui(data['height_cm']"));
      // ⛔ Ukládání dál čte čárku i tečku (hodnota stejná).
      expect(z, contains("_heightCtrl.text.replaceAll(',', '.')"));
      expect(z, contains("_isfCtrl.text.replaceAll(',', '.')"));
      expect(z, contains("_icrCtrl.text.replaceAll(',', '.')"));
    });
  });

  group('E. Vstupy — čárka i tečka dál dávají stejné číslo', () {
    test('parser_beze_zmeny_2026_10_31', () {
      expect(parseLocalizedPositive('181,0'), 181.0);
      expect(parseLocalizedPositive('181.0'), 181.0);
      expect(parseLocalizedPositive('2,5'), 2.5);
      expect(parseLocalizedPositive('1,0'), 1.0);
    });
  });
}
