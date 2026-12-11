// ⭐ U3-5 (8. 10. 2026): oslovení — appka VYKÁ (rozhodnutí majitele,
// jako report). Množné číslo bez rodu („Kdy jste měřili?", ne
// „měřil(a) jste" ani „měřil jsi").
//
// CO SE HLÍDÁ
//   A. app_cs.arb: žádné tykání (jsi, ti, tvůj…, rozkaz „zkus / zadej /
//      ťukni…", 2. os. „máš / najdeš…"). Výjimky jen výslovně níž
//      (`_vyjimky2os`: „váš", „příliš", „nejspíš"…).
//   B. app_cs.arb: oslovení bez rodu — žádné „jste přidal(a)" ani
//      „jste zvolil". ⛔ Výjimka: první osoba uživatele o sobě
//      („Gramáž jsem ověřil(a)") — `_prvniOsoba`.
//   C. app_sk.arb: totéž pro slovenštinu (dřív tykala ještě víc než cs).
//   D. Obrazovka ruční glykémie: texty z ARB (en v angličtině), datum
//      podle jazyka; ⛔ žádná natvrdo česká slova ve zdrojáku.
//
// ⛔ Texty alarmů a jejich notifikací se v U3-5 neměnily (natvrdo
// v `background_cgm_service.dart` / `hypo_prediction_alert.dart`, ne v ARB).
//
// „Dnes padá" (HEAD 05594bb2): klíče `manualGlucoseWhenMeasured`,
// `manualGlucoseAtWhatTime`, `manualGlucoseFutureTime`, `manualGlucoseDate`
// neexistují (soubor se nepřeloží); sken A+B našel na HEAD 80 klíčů
// v app_cs.arb (např. `historieJidlaNedostupna` „Najdeš", `syncZnovuOffline`
// „Jsi offline", `rescueRecentDisclaimer` „jste léčil(a)") a sken C 93
// v app_sk.arb; zdroják obrazovky obsahoval 'Kdy jste měřili?'.
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/manual_glucose_entry_page.dart';

const _tykaniCs = [
  'jsi', 'tě', 'ti', 'tebe', 'tobě', 'tebou', 'tvůj', 'tvoje', 'tvá', 'tvé',
  'tvého', 'tvém', 'tvou', 'tvoji', 'tvých', 'tvým', 'sis', 'ses', 'abys',
  'klepni', 'ťukni', 'koukni', 'řekni', 'otevři', 'přečti', 'ošetři',
  'rozhodni', 'zkus', 'zadej', 'zkontroluj', 'nastav', 'oprav', 'ověř',
  'označ', 'ulož', 'smaž', 'zapiš', 'vyber', 'potvrď', 'přiřaď', 'počkej',
  'podívej', 'použij', 'nepovažuj', 'naskenuj', 'objednej', 'nech', 'drž',
  'zvaž', 'změř', 'započítej', 'přihlas', 'odpoj', 'připoj', 'nahlas',
  'zapni', 'vypni', 'povol', 'vlož', 'přidej', 'zvol',
];

const _tykaniSk = [
  'ťa', 'ti', 'teba', 'tebe', 'tebou', 'tvoj', 'tvoja', 'tvoje', 'tvojho',
  'tvojom', 'tvojím', 'tvoju', 'tvojej', 'tvojich', 'vitaj', 'nechaj',
  'skontroluj', 'skús', 'zadaj', 'vyber', 'pripoj', 'odpoj', 'otvor', 'over',
  'označ', 'oprav', 'zmaž', 'ulož', 'ťukni', 'nahlás', 'počkaj', 'pozri',
  'prečítaj', 'použi', 'prihlás', 'potvrď', 'priraď', 'drž', 'zváž',
  'zmeraj', 'ošetri', 'započítaj', 'zapíš', 'objednaj', 'pridaj',
  'naskenuj', 'povedz', 'zapni', 'vypni', 'zamkni', 'povoľ', 'chráň',
  'rozhodni', 'nevypínaj', 'nepovažuj', 'zaregistruj', 'preber',
];

/// Slova na -eš / -íš / -áš, která NEJSOU 2. osoba (zkontrolováno ručně).
const _vyjimky2os = {
  // F0 B (majitel 3. 11. 2026): jméno majitele z ARB zmizelo ⇒ výjimka pryč.
  'cs': {'váš', 'náš', 'příliš', 'nejspíš'},
  'sk': {'váš', 'náš', 'príliš'},
};

/// ⛔ První osoba uživatele o sobě (zaškrtávátko „Gramáž jsem ověřil(a)
/// na obalu") — není to oslovení, U3-5 ji nemění (❔ pro majitele).
const _prvniOsoba = {'rescueItemGramsVerify'};

Map<String, String> _hodnoty(String loc) {
  final arb = jsonDecode(File('lib/l10n/app_$loc.arb').readAsStringSync())
      as Map<String, dynamic>;
  return {
    for (final e in arb.entries)
      if (!e.key.startsWith('@') && e.value is String)
        e.key: e.value as String,
  };
}

const _p = r'\p{L}';

RegExp _slova(List<String> slova) => RegExp(
      '(?<!$_p)(${slova.join('|')})(?!$_p)',
      caseSensitive: false,
      unicode: true,
    );

final _druhaOsoba = RegExp(
  '(?<!$_p)($_p+(?:eš|íš|áš|ieš))(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

final _rodVZavorce = RegExp('$_p\\((?:a|la)\\)', unicode: true);

/// „jste zvolil", „ste si ho … odpočítal" — oslovení v jednotném čísle
/// mužského rodu (vykání má být množné bez rodu).
final _jsteMuzsky = RegExp(
  '(?<!$_p)(?:jste|ste)\\s+(?:(?:si|se|ho|ji|je|už|dřív|senzor|predtým)\\s+)*'
  '$_p+l(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

Map<String, List<String>> _nalezTykani(String loc) {
  final slova = _slova(loc == 'cs' ? _tykaniCs : _tykaniSk);
  final out = <String, List<String>>{};
  _hodnoty(loc).forEach((k, v) {
    final h = <String>[
      ...slova.allMatches(v).map((m) => m.group(0)!),
      ..._druhaOsoba
          .allMatches(v)
          .map((m) => m.group(0)!)
          .where((w) => !_vyjimky2os[loc]!.contains(w.toLowerCase())),
      if (loc == 'sk' && v.contains(RegExp(r'(?<!\p{L})Si offline', unicode: true)))
        'Si offline',
    ];
    if (h.isNotEmpty) out[k] = h;
  });
  return out;
}

Map<String, List<String>> _nalezRodu(String loc) {
  final out = <String, List<String>>{};
  _hodnoty(loc).forEach((k, v) {
    if (_prvniOsoba.contains(k)) return;
    final h = [
      ..._rodVZavorce.allMatches(v).map((m) => m.group(0)!),
      ..._jsteMuzsky.allMatches(v).map((m) => m.group(0)!),
    ];
    if (h.isNotEmpty) out[k] = h;
  });
  return out;
}

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));
  final sk = lookupAppLocalizations(const Locale('sk'));

  group('A+B. čeština vyká, bez rodu', () {
    test('cs_arb_bez_tykani_2026_10_08', () {
      expect(_nalezTykani('cs'), isEmpty);
    });

    test('cs_arb_osloveni_bez_rodu_2026_10_08', () {
      expect(_nalezRodu('cs'), isEmpty);
    });

    test('cs_vybrane_texty_vykaji_2026_10_08', () {
      expect(cs.historieJidlaNedostupna, contains('Najdete je v historii'));
      // ⭐ B7 (vlna „Tvůj server", 27. 10. 2026): řádek „novější verze"
      // ukazuje `vsNovejsiVerzeSpravce` (správce serveru, ⛔ jméno majitele).
      expect(cs.vsNovejsiVerzeSpravce,
          'Je k dispozici novější verze — řekněte si o nové APK správci svého serveru.',);
      expect(cs.rescueRecentDisclaimer(15), contains('jste léčili'));
      expect(cs.suppliesRestockQuestion, 'Kolik kusů jste přidali?');
      expect(cs.addPenSeededDosesDesc, contains('jste vybrali'));
      expect(cs.wizardV2ProfileIcrNoValue, contains('dávku zadáte sami.'));
      expect(cs.menuNotifHistorySub, 'Přečtěte si, co vám appka poslala');
      // ⛔ čísla a jednotky beze změny
      expect(
        cs.upozorneniKorekceN3('0.6'),
        '💉 Ještě vám působí 0.6 U inzulinu. Korekce se k němu přičte — '
        'započítejte ho.',
      );
    });

    test('vyjimka_prvni_osoba_zustava_2026_10_08', () {
      // ⭐ U15 (19. 10. 2026, „U3 drobnosti — rod tlačítek"): první osoba
      // s rodem „(a)" nahrazena bezrodým tvarem (hlídá i
      // `u15_rizika_drobnosti_2026_10_19_test.dart`).
      expect(cs.rescueItemGramsVerify, 'Gramáž ověřena na obalu');
    });
  });

  group('C. slovenština vyká, bez rodu', () {
    test('sk_arb_bez_tykania_2026_10_08', () {
      expect(_nalezTykani('sk'), isEmpty);
    });

    test('sk_arb_oslovenie_bez_rodu_2026_10_08', () {
      expect(_nalezRodu('sk'), isEmpty);
    });

    test('sk_vybrane_texty_vykaju_2026_10_08', () {
      expect(sk.wizardV2WelcomeTitle, 'Vitajte v GlucoBite');
      expect(sk.syncZnovuOffline(1), startsWith('Ste offline.'));
      expect(sk.historieJidlaNedostupna, contains('Nájdete ich'));
      expect(sk.rescueRecentDisclaimer(15), contains('ste liečili'));
    });
  });

  group('D. obrazovka ruční glykémie', () {
    test('texty_v_arb_ve_3_jazycich_2026_10_08', () {
      expect(cs.manualGlucoseWhenMeasured, 'Kdy jste měřili?');
      expect(cs.manualGlucoseAtWhatTime, 'V kolik hodin?');
      expect(cs.manualGlucoseFutureTime, contains('Vyberte prosím čas'));
      expect(en.manualGlucoseWhenMeasured, 'When did you measure?');
      expect(en.manualGlucoseAtWhatTime, 'At what time?');
      expect(en.manualGlucoseFutureTime, contains('in the future'));
      expect(sk.manualGlucoseWhenMeasured, 'Kedy ste merali?');
      expect(cs.manualGlucoseDate(8, 10, 2026), '8. 10. 2026');
      expect(en.manualGlucoseDate(8, 10, 2026), '8/10/2026');
      expect(sk.manualGlucoseDate(8, 10, 2026), '8. 10. 2026');
      for (final t in [
        en.manualGlucoseWhenMeasured,
        en.manualGlucoseAtWhatTime,
        en.manualGlucoseFutureTime,
      ]) {
        expect(t, isNot(matches(RegExp('[ěščřžýáíéůúňťď]'))), reason: t);
      }
    });

    test('zdrojak_bez_natvrdo_cestiny_2026_10_08', () {
      final z = File('lib/presentation/pages/cgm/manual_glucose_entry_page.dart')
          .readAsStringSync();
      for (final s in [
        "'Kdy jste měřili?'",
        "'V kolik hodin?'",
        'Tenhle čas je v budoucnosti',
        r"'${_time.day}.${_time.month}.${_time.year}'",
      ]) {
        expect(z.contains(s), isFalse, reason: s);
      }
      expect(z, contains('l10n.manualGlucoseWhenMeasured'));
      expect(z, contains('l10n.manualGlucoseAtWhatTime'));
      expect(z, contains('l10n.manualGlucoseFutureTime'));
      expect(z, contains('l10n.manualGlucoseDate('));
    });

    bool stejnyText(Widget w, String t) =>
        w is Text && (w.data == t || w.data == t.toUpperCase());

    testWidgets('en_obrazovka_datum_a_vyber_casu_anglicky_2026_10_08',
        (tester) async {
      final ted = DateTime.now();
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('en'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: ManualGlucoseEntryPage(),
        ),
      );
      await tester.pump();

      expect(find.text('${ted.day}/${ted.month}/${ted.year}'), findsOneWidget);

      await tester.tap(find.byIcon(Icons.edit_calendar));
      await tester.pumpAndSettle();
      expect(
        find.byWidgetPredicate(
          (w) => stejnyText(w, 'When did you measure?'),
        ),
        findsOneWidget,
      );
      expect(find.text('Kdy jste měřili?'), findsNothing);

      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      expect(
        find.byWidgetPredicate((w) => stejnyText(w, 'At what time?')),
        findsOneWidget,
      );
      expect(find.text('V kolik hodin?'), findsNothing);

      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
    });
  });
}
