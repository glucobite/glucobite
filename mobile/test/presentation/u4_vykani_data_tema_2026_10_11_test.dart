// ⭐ U4 (11. 10. 2026): dokončení vykání mimo ARB + drobnosti z U3
// (rozhodnutí majitele 8. 10.: appka VYKÁ, množné číslo bez rodu;
// majitel 11. 10.: „jdi do U4").
//
// CO SE HLÍDÁ
//   A. Natvrdo psané české texty v převedených souborech (připomínky dávky
//      a náplně, Garmin, Statistiky, profil, náběh IOB, LLU, souhlasy,
//      export, Dexcom, debug…) netykají a nemají rod „(a)" / „jste …l".
//      Sken jen řetězcových literálů, ⛔ ne komentářů. První osoba
//      uživatele („Vyměnil jsem náplň" = název tlačítka) sken nehledá.
//   B. Připomínka dávky vyká (cs i sk) a nese novou verzi obsahu ⇒ budíky
//      zapečené se starým tykacím textem se přenasadí.
//   C. Karta ISF ve Statistikách: texty z ARB se správnou diakritikou
//      (dřív „Rano", „Vecer", „nizka", „Orientacni. Konzultuj s lekarem"
//      natvrdo i v EN / SK). Klíče bloků ze serveru beze změny.
//   D. Statistiky: „Čas v rozmezí" a „z toho pod 3,9" podle jazyka.
//      ⛔ Čísla beze změny.
//   E. Datum podle jazyka: karta senzoru, detail Dexcomu, zdroje dat
//      (dřív český tvar „6. 9. 2026" i v EN).
//   F. Tmavé téma: `onSurfaceVariant` je tlumený (≠ `onSurface`), ale
//      čitelný (kontrast ≥ 4,5 vůči surface i surfaceContainerHigh).
//
// ⛔ Záměrně beze změny: alarmy a jejich notifikace
// (`background_cgm_service.dart`, `hypo_prediction_alert.dart`,
// `notification_service.dart` výzva k léčbě hypo), cesta dávky (pizza,
// zpožděné vstřebávání, karta návrhu, `bolus_calculator_*`), sync,
// AI prompt katalogu jídel, záložní text nemoci (zrcadlo serveru).
//
// „Dnes padá" (HEAD 8bff90d2): klíče `isfCardMorning`, `statsTirCardTitle`,
// `statsTirBelow39`, `sensorDateTime` ani funkce `isfBlokPopisek`,
// `textDatumCasuSenzoru`, `textDneZdrojeDat`, třída `ISFCard` neexistují
// (soubor se nepřeloží); sken A našel na HEAD mj. `insulin_dose_reminder_
// service.dart` „sis / nepíchej / zapiš / máš / otevřeš / zmáčkl(a)",
// `iob_nabeh_karta.dart` „tvých / sis / nastavil(a) sám/sama",
// `reconsent_page.dart` „kývl(a) / vyřídil(a) / souhlasil(a)";
// `AppTheme.dark().colorScheme.onSurfaceVariant` == `onSurface` (#F4EEE6).
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/data/models/statistics_models.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_session_card.dart';
import 'package:mobile/presentation/pages/health/health_hub_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_statistics_page.dart';

/// Soubory, ve kterých U4 převedl natvrdo psané texty na vykání.
const _prevedeneSoubory = [
  'lib/core/services/insulin_dose_reminder_service.dart',
  'lib/core/services/insulin_cartridge_reminder_service.dart',
  'lib/core/services/libre_link_up_service.dart',
  'lib/core/utils/server_error_message.dart',
  'lib/data/models/statistics_models.dart',
  'lib/presentation/pages/garmin/garmin_setup_page.dart',
  'lib/presentation/pages/insulin/insulin_statistics_page.dart',
  'lib/presentation/pages/profile/profile_page.dart',
  'lib/presentation/pages/settings/iob_nabeh_karta.dart',
  'lib/presentation/pages/debug/debug_page.dart',
  'lib/presentation/pages/consents/consents_page.dart',
  'lib/presentation/pages/consents/dopad_souhlasu.dart',
  'lib/presentation/pages/consents/reconsent_page.dart',
  'lib/presentation/pages/export/export_page.dart',
  'lib/presentation/pages/export/vydane_odkazy_page.dart',
  'lib/presentation/widgets/dexcom_connection_tile.dart',
  'lib/presentation/pages/health/health_hub_page.dart',
  'lib/presentation/pages/cgm/sensor_session_card.dart',
  'lib/presentation/pages/cgm/sensor_dexcom_page.dart',
];

const _tykaniCs = [
  'jsi', 'tě', 'ti', 'tebe', 'tobě', 'tebou', 'tvůj', 'tvoje', 'tvá', 'tvé',
  'tvého', 'tvém', 'tvou', 'tvoji', 'tvých', 'tvým', 'sis', 'ses', 'abys',
  'klepni', 'ťukni', 'koukni', 'řekni', 'otevři', 'přečti', 'ošetři',
  'rozhodni', 'zkus', 'zadej', 'zkontroluj', 'nastav', 'oprav', 'ověř',
  'označ', 'ulož', 'smaž', 'zapiš', 'vyber', 'potvrď', 'přiřaď', 'počkej',
  'podívej', 'použij', 'nepovažuj', 'naskenuj', 'objednej', 'nech', 'drž',
  'zvaž', 'změř', 'započítej', 'přihlas', 'odpoj', 'připoj', 'nahlas',
  'zapni', 'vypni', 'povol', 'vlož', 'přidej', 'zvol', 'porovnej',
  'konzultuj', 'nepíchej', 'píchni', 'skenuj', 'klikni', 'zaznamenej',
];

const _tykaniSk = [
  'ťa', 'teba', 'tvoj', 'tvoja', 'tvojho', 'tvojom', 'tvojím', 'tvoju',
  'tvojej', 'tvojich', 'vitaj', 'nechaj', 'skontroluj', 'skús', 'zadaj',
  'pripoj', 'otvor', 'zmaž', 'počkaj', 'pozri', 'prečítaj', 'použi',
  'prihlás', 'priraď', 'zváž', 'zmeraj', 'ošetri', 'započítaj', 'zapíš',
  'objednaj', 'pridaj', 'povedz', 'zamkni', 'povoľ', 'chráň', 'nevypínaj',
  'zaregistruj', 'preber', 'nepichaj', 'pichol',
];

/// Slova na -eš / -íš / -áš, která NEJSOU 2. osoba (zkontrolováno ručně).
/// F0 A/B (majitel 3. 11. 2026): jméno majitele z textů zmizelo ⇒ výjimka pryč.
const _vyjimky2os = {'váš', 'náš', 'příliš', 'nejspíš', 'príliš'};

const _p = r'\p{L}';

final _slova = RegExp(
  '(?<!$_p)(${[..._tykaniCs, ..._tykaniSk].join('|')})(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

final _druhaOsoba = RegExp(
  '(?<!$_p)($_p+(?:eš|íš|áš|ieš))(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

final _rod = RegExp('$_p\\((?:a|la)\\)|sám/sama', unicode: true);

/// „jste zvolil", „jste kdysi kývl" — jednotné číslo mužského rodu.
final _jsteMuzsky = RegExp(
  '(?<!$_p)(?:jste|ste)\\s+(?:(?:si|se|ho|ji|je|už|dřív|kdysi|senzor|'
  'predtým)\\s+)*$_p+l(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

/// Řetězcové literály (jednořádkové, '…' i "…") mimo řádkové komentáře.
final _literal = RegExp(r"'(?:[^'\\]|\\.)*'" '|' r'"(?:[^"\\]|\\.)*"');

List<String> _nalezy(String cesta) {
  final out = <String>[];
  final radky = File(cesta).readAsLinesSync();
  for (var i = 0; i < radky.length; i++) {
    final r = radky[i];
    if (r.trimLeft().startsWith('//')) continue;
    for (final m in _literal.allMatches(r)) {
      final t = m.group(0)!;
      final h = <String>[
        ..._slova.allMatches(t).map((x) => x.group(0)!),
        ..._druhaOsoba
            .allMatches(t)
            .map((x) => x.group(0)!)
            .where((w) => !_vyjimky2os.contains(w.toLowerCase())),
        ..._rod.allMatches(t).map((x) => x.group(0)!),
        ..._jsteMuzsky.allMatches(t).map((x) => x.group(0)!),
      ];
      if (h.isNotEmpty) out.add('$cesta:${i + 1}: $h');
    }
  }
  return out;
}

double _kontrast(Color a, Color b) {
  final la = a.computeLuminance();
  final lb = b.computeLuminance();
  final svetlejsi = la > lb ? la : lb;
  final tmavsi = la > lb ? lb : la;
  return (svetlejsi + 0.05) / (tmavsi + 0.05);
}

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));
  final sk = lookupAppLocalizations(const Locale('sk'));

  String zdroj(String cesta) => File(cesta).readAsStringSync();

  group('A. natvrdo psané texty vykají', () {
    test('prevedene_soubory_bez_tykani_a_rodu_2026_10_11', () {
      final vse = <String>[
        for (final f in _prevedeneSoubory) ..._nalezy(f),
      ];
      expect(vse, isEmpty, reason: vse.join('\n'));
    });

    test('sken_umi_najit_tykani_zaporna_kontrola_2026_10_11', () {
      // Doklad, že sken není slepý: staré věty z HEAD by našel.
      final tmp = Directory.systemTemp.createTempSync('u4_sken');
      try {
        final f = File('${tmp.path}/x.dart')
          ..writeAsStringSync(
            "const a = 'Pokud sis dnešní dávku už píchl, nic dalšího "
            "nepíchej';\n"
            "const b = 'Text, na který jste kdysi kývl(a).';\n"
            "const c = 'Hotovo — vše jste vyřídil.';\n"
            "const d = 'jestli máš dávku zapsanou';\n"
            '// komentář: zkontroluj tohle — ⛔ nehledá se\n',
          );
        final n = _nalezy(f.path);
        expect(n, hasLength(4), reason: n.join('\n'));
      } finally {
        tmp.deleteSync(recursive: true);
      }
    });

    test('vybrane_vety_vykaji_2026_10_11', () {
      final r = zdroj('lib/presentation/pages/consents/reconsent_page.dart');
      expect(r, contains('na který jste kdysi kývli'));
      expect(r, contains('Hotovo — vše jste vyřídili.'));
      expect(
        zdroj('lib/presentation/pages/garmin/garmin_setup_page.dart'),
        contains('Otevřete nastavení Health Connectu'),
      );
      expect(
        zdroj('lib/presentation/pages/settings/iob_nabeh_karta.dart'),
        contains('Hodnoty jste si nastavili sami'),
      );
    });
  });

  group('B. připomínka dávky', () {
    test('pripominka_vyka_cs_sk_en_beze_zmeny_2026_10_11', () {
      final c = InsulinDoseReminderService.textPripominky(
        jednotky: 10,
        typ: 'long',
      );
      expect(c.title, '💉 Připomínka: 10 U pomalého inzulinu');
      expect(
        c.body,
        'Pokud jste si dnešní dávku už píchli, nic dalšího nepíchejte '
        '— jen ji zapište nebo naskenujte pero. Pokud ne, je čas.',
      );
      final s = InsulinDoseReminderService.textPripominky(
        jednotky: 10,
        typ: 'long',
        jazyk: 'sk',
      );
      expect(s.body, startsWith('Ak ste si dnešnú dávku už pichli'));
      final e = InsulinDoseReminderService.textPripominky(
        jednotky: 10,
        typ: 'long',
        jazyk: 'en',
      );
      expect(e.body, contains('do not inject anything more'));
    });

    test('nova_verze_obsahu_prenasadi_budiky_2026_10_11', () {
      // Budíky jsou zapečené až týden dopředu — bez nové verze by do té
      // doby chodil starý tykací text.
      expect(InsulinDoseReminderService.specVersion, 'u4-vykani-1');
    });
  });

  group('C. karta ISF ve Statistikách', () {
    test('popisky_bloku_a_spolehlivosti_z_arb_2026_10_11', () {
      expect(isfBlokPopisek(cs, 'rano'), 'Ráno (6–12 h)');
      expect(isfBlokPopisek(cs, 'vecer'), 'Večer (18–24 h)');
      expect(isfBlokPopisek(en, 'odpoledne'), 'Afternoon (12–18 h)');
      expect(isfBlokPopisek(sk, 'odpoledne'), 'Popoludnie (12–18 h)');
      // DK11: neznámý blok ze serveru se ukáže tak, jak přišel.
      expect(isfBlokPopisek(cs, 'svitani'), 'svitani');
      expect(isfSpolehlivostPopisek(cs, 'low'), 'nízká');
      expect(isfSpolehlivostPopisek(cs, 'medium'), 'střední');
      expect(isfSpolehlivostPopisek(en, 'high'), 'high');
      expect(isfSpolehlivostPopisek(cs, null), '');
      expect(cs.isfCardDisclaimer, contains('Konzultujte s lékařem'));
    });

    test('zdrojak_bez_textu_bez_diakritiky_2026_10_11', () {
      // Jen kód — doc komentář staré texty cituje (proč se to měnilo).
      final z = zdroj('lib/presentation/pages/insulin/insulin_statistics_page.dart')
          .split('\n')
          .where((r) => !r.trimLeft().startsWith('//'))
          .join('\n');
      for (final s in [
        'Rano (6-12h)',
        'Vecer (18-24h)',
        'Orientacni',
        'malo dat',
        "'vysoka'",
        "'stredni'",
        "'nizka'",
        'glykem po',
      ]) {
        expect(z.contains(s), isFalse, reason: s);
      }
    });

    Future<void> karta(WidgetTester tester, Locale loc) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: loc,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(
            body: SingleChildScrollView(
              child: ISFCard(
                estimates: [
                  {
                    'time_block': 'rano',
                    'isf_value': 2.5,
                    'confidence_score': 'high',
                  },
                ],
              ),
            ),
          ),
        ),
      );
      await tester.pump();
    }

    testWidgets('karta_cesky_s_diakritikou_2026_10_11', (tester) async {
      await karta(tester, const Locale('cs'));
      expect(find.text('Ráno (6–12 h)'), findsOneWidget);
      expect(find.text('vysoká'), findsOneWidget);
      // ostatní bloky bez dat ⇒ „málo dat", ⛔ ne nula (DK11)
      expect(find.text('— (málo dat)'), findsNWidgets(3));
      expect(find.text(cs.isfCardDisclaimer), findsOneWidget);
      expect(find.text(cs.isfCardSubtitle), findsOneWidget);
      // ⛔ hodnota beze změny
      expect(find.text('2,50 mmol/L/U'), findsOneWidget);
    });

    testWidgets('karta_anglicky_2026_10_11', (tester) async {
      await karta(tester, const Locale('en'));
      expect(find.text('Morning (6–12 h)'), findsOneWidget);
      expect(find.text('high'), findsOneWidget);
      expect(find.text('— (not enough data)'), findsNWidgets(3));
      expect(find.textContaining('Rano'), findsNothing);
      expect(find.textContaining('Ráno'), findsNothing);
    });
  });

  group('D. Statistiky — čas v rozmezí', () {
    const stats = CGMStats(
      periodDays: 14, avgGlucose: 6.8, sdGlucose: 1.9, cvPercent: 28,
      gmiPercent: 6.3, gmiMmolmol: 45, tirPercent: 83, tbr1Percent: 4,
      tbr2Percent: 0, tar1Percent: 16, tar2Percent: 0, totalReadings: 3800,
      sensorActivePercent: 96,
    );

    test('pod_3_9_podle_jazyka_cislo_beze_zmeny_2026_10_11', () {
      expect(textZTohoPod39(stats, cs), 'z toho pod 3,9: 4,0 %');
      expect(textZTohoPod39(stats, en), 'of which below 3.9: 4.0 %');
      expect(textZTohoPod39(stats), 'z toho pod 3,9: 4,0 %');
      expect(en.statsTirCardTitle, 'Time in range');
      expect(cs.statsTirCardTitle, 'Čas v rozmezí');
    });

    test('nadpis_neni_natvrdo_2026_10_11', () {
      final z = zdroj('lib/presentation/pages/insulin/insulin_statistics_page.dart');
      expect(z.contains("Text('Čas v rozmezí'"), isFalse);
      expect(z.contains("'z toho pod 3,9:"), isFalse);
      expect(z, contains('.statsTirCardTitle'));
    });
  });

  group('E. datum podle jazyka', () {
    final d = DateTime(2026, 9, 6, 8, 5);

    test('karta_senzoru_a_dexcom_datum_cas_2026_10_11', () {
      expect(textDatumCasuSenzoru(cs, d), '6. 9. 2026 08:05');
      expect(textDatumCasuSenzoru(sk, d), '6. 9. 2026 08:05');
      expect(textDatumCasuSenzoru(en, d), '6/9/2026 08:05');
    });

    test('zdroje_dat_den_2026_10_11', () {
      expect(textDneZdrojeDat(cs, d), '6. 9.');
      expect(textDneZdrojeDat(en, d), '6/9');
      // DK11: chybějící čas ⇒ „—", ⛔ nikdy smyšlené datum.
      expect(textDneZdrojeDat(en, null), '—');
    });

    test('zdrojaky_bez_natvrdo_ceskeho_data_2026_10_11', () {
      expect(
        zdroj('lib/presentation/pages/cgm/sensor_session_card.dart')
            .contains(r"'${d.day}. ${d.month}. ${d.year}"),
        isFalse,
      );
      expect(
        zdroj('lib/presentation/pages/cgm/sensor_dexcom_page.dart')
            .contains(r"'${local.day}.${local.month}.${local.year}"),
        isFalse,
      );
      expect(
        zdroj('lib/presentation/pages/health/health_hub_page.dart')
            .contains("return DateFormat('d. M.')"),
        isFalse,
      );
    });
  });

  group('F. tmavé téma — tlumený text', () {
    for (final e in <String, ThemeData>{
      'tmavé': AppTheme.dark(),
      'světlé': AppTheme.light(),
    }.entries) {
      test('on_surface_variant_tlumeny_a_citelny_${e.key}_2026_10_11', () {
        final s = e.value.colorScheme;
        expect(s.onSurfaceVariant, isNot(s.onSurface),
            reason: 'tlumený text nesmí být plná barva textu',);
        expect(
          _kontrast(s.onSurfaceVariant, s.surface),
          lessThan(_kontrast(s.onSurface, s.surface)),
        );
        expect(
          _kontrast(s.onSurfaceVariant, s.surface),
          greaterThanOrEqualTo(4.5),
        );
        expect(
          _kontrast(s.onSurfaceVariant, s.surfaceContainerHigh),
          greaterThanOrEqualTo(4.5),
        );
        // ⛔ ostatní barvy tématu beze změny
        // 🔁 RUN8 B9 (5. 11. 2026) — VĚDOMĚ: `AppTheme.light()` je od B9
        // skutečně světlé (dřív vracelo tmavé) ⇒ u „světlé" hlídáme nové
        // světlé hodnoty, u „tmavé" dál dnešní.
        if (e.key == 'tmavé') {
          expect(s.onSurface, const Color(0xFFF4EEE6));
          expect(s.surface, const Color(0xFF1E1810));
        } else {
          expect(s.onSurface, const Color(0xFF1E1810));
          expect(s.surface, const Color(0xFFFFFFFF));
        }
      });
    }
  });
}
