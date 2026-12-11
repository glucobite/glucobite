/// ════════════════════════════════════════════════════════════════════════
/// T2-C / T1-34 (29. 9. 2026) — import katalogu z AI: LOKÁLNÍ validace,
/// náhled, duplicity, požadavek na server, souhrn, export, prompt.
///
/// 🗣️ Majitel: „…striktně tak, aby to nemohla být zbraň proti naší aplikaci".
/// Pravidla = zrcadlo serveru `backend/schemas/meal_catalog.py` (T2-B).
///
/// „Dnes spadne": modul `meal_catalog_format.dart` před T2-C neexistuje.
///
///     cd mobile && flutter test test/core/nutrition/katalog_import_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';

Map<String, Object?> obalka(List<Object?> items) => <String, Object?>{
      'format': 'glucobite-meal-catalog',
      'version': 1,
      'items': items,
    };

Map<String, Object?> polozka({
  Object? name = 'Rohlík',
  Object? portion = 1,
  Object? unit = 'ks',
  Map<String, Object?> navic = const {},
}) =>
    <String, Object?>{
      'name': name,
      'portion': portion,
      'unit': unit,
      ...navic,
    };

ChybaPolozky? chyba(Map<String, Object?> raw) => overitPolozku(raw).chyba;

void main() {
  group('obálka souboru (chyba = nic se neimportuje)', () {
    test('⭐ zlý JSON ⇒ json_invalid (nic se nespouští, jen jsonDecode)', () {
      expect(
        () => nacistJsonText('{"format": "glucobite-meal-catalog", '),
        throwsA(
          isA<ChybaSouboruKatalogu>().having((e) => e.kod, 'kod', 'json_invalid'),
        ),
      );
      expect(
        () => nacistJson(utf8.encode('<script>alert(1)</script>')),
        throwsA(
          isA<ChybaSouboruKatalogu>().having((e) => e.kod, 'kod', 'json_invalid'),
        ),
      );
      // NaN / Infinity nejsou JSON ⇒ celý soubor pryč.
      expect(
        () => nacistJsonText('{"items": [{"portion": NaN}]}'),
        throwsA(isA<ChybaSouboruKatalogu>()),
      );
    });

    test('neplatné UTF-8 ⇒ json_invalid', () {
      expect(
        () => nacistJson([0xFF, 0xFE, 0x00]),
        throwsA(
          isA<ChybaSouboruKatalogu>().having((e) => e.kod, 'kod', 'json_invalid'),
        ),
      );
    });

    test('⭐ příliš velký soubor (> 1 MiB) ⇒ payload_too_large', () {
      final velky = List<int>.filled(kMaxBajtu + 1, 0x20);
      expect(
        () => nacistJson(velky),
        throwsA(
          isA<ChybaSouboruKatalogu>()
              .having((e) => e.kod, 'kod', 'payload_too_large'),
        ),
      );
    });

    test('odpověď chatu v bloku ```json … ``` se přečte', () {
      final doc = nacistJsonText(
        '```json\n${jsonEncode(obalka([polozka()]))}\n```',
      );
      expect(overitObalku(doc), hasLength(1));
    });

    test('⭐ neznámý klíč v obálce ⇒ unknown_field', () {
      expect(
        () => overitObalku({...obalka([]), 'script': 'x'}),
        throwsA(
          isA<ChybaSouboruKatalogu>()
              .having((e) => e.kod, 'kod', 'unknown_field')
              .having((e) => e.detail, 'detail', 'script'),
        ),
      );
    });

    test('špatný format / verze / items', () {
      expect(
        () => overitObalku({...obalka([]), 'format': 'jiny'}),
        throwsA(
          isA<ChybaSouboruKatalogu>().having((e) => e.kod, 'kod', 'format_invalid'),
        ),
      );
      for (final v in <Object?>['1', true, 2, null]) {
        expect(
          () => overitObalku({...obalka([]), 'version': v}),
          throwsA(
            isA<ChybaSouboruKatalogu>()
                .having((e) => e.kod, 'kod', 'version_unsupported'),
          ),
          reason: 'version = $v',
        );
      }
      expect(
        () => overitObalku({...obalka([]), 'items': 'x'}),
        throwsA(
          isA<ChybaSouboruKatalogu>().having((e) => e.kod, 'kod', 'format_invalid'),
        ),
      );
      expect(() => overitObalku(<Object?>[]), throwsA(isA<ChybaSouboruKatalogu>()));
    });

    test('⭐ 501 položek ⇒ too_many_items; 500 projde', () {
      final p = polozka();
      expect(overitObalku(obalka(List.filled(500, p))), hasLength(500));
      expect(
        () => overitObalku(obalka(List.filled(501, p))),
        throwsA(
          isA<ChybaSouboruKatalogu>()
              .having((e) => e.kod, 'kod', 'too_many_items')
              .having((e) => e.detail, 'detail', '501'),
        ),
      );
    });
  });

  group('položka (odmítnutá jen ona, ostatní jedou dál)', () {
    test('platná položka ⇒ hodnoty na porci, neznámé = null (⛔ ne 0)', () {
      final v = overitPolozku(
        polozka(
          name: '  Rohlík   bílý ',
          unit: 'KS',
          navic: {'portion_grams': 43, 'carbs_g': 24.5, 'fat_g': 0},
        ),
      );
      expect(v.chyba, isNull);
      final p = v.polozka!;
      expect(p.nazev, 'Rohlík bílý', reason: 'ořez + sloučení mezer');
      expect(p.jednotka, 'ks');
      expect(p.sacharidy, 24.5);
      expect(p.tuky, 0.0, reason: '0 je známá hodnota');
      expect(p.kcal, isNull, reason: 'chybějící klíč = nevím');
      expect(p.bilkoviny, isNull);
      expect(p.doJson()['kcal'], isNull);
      expect(p.doJson().containsKey('kcal'), isTrue);
    });

    test('⭐ neznámý klíč v položce ⇒ unknown_field', () {
      expect(
        chyba(polozka(navic: {'sugar_g': 3})),
        const ChybaPolozky('unknown_field', pole: 'sugar_g'),
      );
    });

    test('chybí povinné pole', () {
      expect(chyba(polozka(unit: null)),
          const ChybaPolozky('missing_field', pole: 'unit'),);
      expect(chyba({'name': 'Rohlík', 'unit': 'ks'}),
          const ChybaPolozky('missing_field', pole: 'portion'),);
      expect(overitPolozku('text').chyba, const ChybaPolozky('item_invalid'));
    });

    test('⭐ text místo čísla, bool, jinak ⇒ number_invalid', () {
      expect(chyba(polozka(navic: {'carbs_g': '24'})),
          const ChybaPolozky('number_invalid', pole: 'carbs_g'),);
      expect(chyba(polozka(navic: {'kcal': true})),
          const ChybaPolozky('number_invalid', pole: 'kcal'),);
      expect(chyba(polozka(portion: '1')),
          const ChybaPolozky('number_invalid', pole: 'portion'),);
    });

    test('⭐ HTML / odkaz / řídicí znaky v názvu ⇒ name_forbidden_chars', () {
      const zakazane = [
        '<b>Rohlík</b>',
        'Rohlík &lt;',
        'Rohlík &#60;x',
        'Rohlík https://evil.cz',
        'www.rohlik',
        'javascript:alert(1)',
        'data:text/html,x',
        'rohlik.cz',
        'Roh​lík', // zero-width space
        'Roh\u202Elík', // bidi override
        'Roh\tlík',
        'Roh\nlík',
        'Roh\u0000lík',
        'Roh﻿lík',
      ];
      for (final n in zakazane) {
        expect(
          chyba(polozka(name: n))?.kod,
          'name_forbidden_chars',
          reason: 'název: ${jsonEncode(n)}',
        );
      }
      // Osamělý náhradní znak (z `\ud800` v JSON).
      final osamely = jsonDecode(r'"Roh\ud800lik"') as String;
      expect(chyba(polozka(name: osamely))?.kod, 'name_forbidden_chars');
    });

    test('běžné české názvy projdou (diakritika, čísla, závorky, emoji)', () {
      for (final n in [
        'Svíčková s knedlíkem',
        'Jogurt 3,5 % (bílý)',
        'Pizza — Margherita',
        'Kofola 0.5 l',
        'Čaj 🍵',
      ]) {
        expect(chyba(polozka(name: n)), isNull, reason: n);
      }
    });

    test('délka názvu 2–120 (počítá znaky, ne UTF-16)', () {
      expect(chyba(polozka(name: 'A'))?.kod, 'name_length');
      expect(chyba(polozka(name: '   ')), isNotNull);
      expect(chyba(polozka(name: 'Č' * 120)), isNull);
      expect(chyba(polozka(name: 'Č' * 121))?.kod, 'name_length');
      expect(chyba(polozka(name: '🍵' * 60)), isNull,
          reason: '60 emoji = 60 znaků (120 UTF-16 jednotek)',);
      expect(chyba(polozka(name: 5))?.kod, 'name_invalid');
    });

    test('jednotka jen g/ml/ks/porce', () {
      expect(chyba(polozka(unit: 'kg'))?.kod, 'unit_invalid');
      expect(chyba(polozka(unit: 3))?.kod, 'unit_invalid');
      expect(chyba(polozka(unit: ' Porce ')), isNull);
    });

    test('meze (zrcadlo serveru)', () {
      expect(chyba(polozka(portion: 0))?.kod, 'out_of_range');
      expect(chyba(polozka(portion: 2001))?.kod, 'out_of_range');
      expect(chyba(polozka(navic: {'kcal': 5001}))?.pole, 'kcal');
      expect(chyba(polozka(navic: {'carbs_g': -1}))?.pole, 'carbs_g');
      expect(chyba(polozka(navic: {'portion_grams': 0}))?.pole, 'portion_grams');
      expect(chyba(polozka(navic: {'portion_grams': 5001}))?.kod, 'out_of_range');
    });

    test('⭐ sacharidy / makra > gramy porce ⇒ odmítnuto', () {
      expect(
        chyba(polozka(portion: 100, unit: 'g', navic: {'carbs_g': 101})),
        const ChybaPolozky('exceeds_portion_grams', pole: 'carbs_g'),
      );
      expect(
        chyba(
          polozka(
            navic: {'portion_grams': 43, 'carbs_g': 30, 'fat_g': 20},
          ),
        )?.kod,
        'macros_exceed_portion',
      );
      // ml: horní odhad hustoty 1,5 g/ml ⇒ med 100 ml / 82 g sacharidů projde.
      expect(chyba(polozka(portion: 100, unit: 'ml', navic: {'carbs_g': 82})),
          isNull,);
      // ks bez gramů: jen absolutní meze.
      expect(chyba(polozka(navic: {'carbs_g': 300})), isNull);
      // g + gramy porce musí sedět (±5 %).
      expect(
        chyba(polozka(portion: 100, unit: 'g', navic: {'portion_grams': 120}))
            ?.kod,
        'portion_grams_mismatch',
      );
      expect(
        chyba(polozka(portion: 100, unit: 'g', navic: {'portion_grams': 104})),
        isNull,
      );
    });

    test('vzorový soubor (asset = docs/tester1/katalog-vzor.json) projde celý',
        () {
      final text = File('assets/katalog/katalog-vzor.json').readAsStringSync();
      final radky = sestavitNahled(
        nacistJsonText(text),
        existujiciNazvy: const [],
      );
      expect(radky, hasLength(5));
      expect(radky.every((r) => r.stav == StavRadku.nova), isTrue);
      final jablko = radky.last.polozka!;
      expect(jablko.bilkoviny, isNull, reason: 'vzor: neznámé = null');
    });
  });

  group('žlutá varování (neblokují)', () {
    PolozkaKatalogu p(Map<String, Object?> navic, {String unit = 'ks'}) =>
        overitPolozku(polozka(unit: unit, portion: unit == 'g' ? 100 : 1,
            navic: navic,),).polozka!;

    test('⭐ kcal nesedí s makry o víc než 25 % ⇒ kcal_nesedi', () {
      // 4·24,5 + 4·4 + 9·1,3 + 2·1,2 = 128,1 kcal
      final ok = p({
        'portion_grams': 43,
        'carbs_g': 24.5,
        'protein_g': 4,
        'fat_g': 1.3,
        'fiber_g': 1.2,
        'kcal': 125,
      });
      expect(varovaniPolozky(ok), isNot(contains('kcal_nesedi')));
      final spatne = p({
        'portion_grams': 43,
        'carbs_g': 24.5,
        'protein_g': 4,
        'fat_g': 1.3,
        'kcal': 400,
      });
      expect(varovaniPolozky(spatne), contains('kcal_nesedi'));
    });

    test('ks bez gramů ⇒ ks_bez_gramu; chybí sacharidy ⇒ chybi_sacharidy', () {
      final v = varovaniPolozky(p({}));
      expect(v, containsAll(['ks_bez_gramu', 'chybi_sacharidy']));
      expect(
        varovaniPolozky(p({'portion_grams': 50, 'carbs_g': 10})),
        isEmpty,
      );
    });

    test('makra (s vlákninou) nad gramy porce / sacharidy skoro celá porce',
        () {
      expect(
        varovaniPolozky(p({'carbs_g': 95, 'fiber_g': 10}, unit: 'g')),
        contains('makra_nad_gramy'),
      );
      expect(
        varovaniPolozky(p({'carbs_g': 95}, unit: 'g')),
        contains('sacharidy_skoro_cela_porce'),
      );
    });
  });

  group('náhled + duplicity', () {
    final doc = obalka([
      polozka(name: 'Rohlík', navic: {'portion_grams': 43, 'carbs_g': 24.5}),
      polozka(name: 'KNEDLÍK', navic: {'carbs_g': 20}),
      polozka(name: '<b>zlé</b>'),
      polozka(name: 'rohlík'),
      polozka(name: 'Rýže', unit: 'g', portion: 100, navic: {'carbs_g': 28}),
      polozka(name: 'Chléb', navic: {'carbs_g': 15}),
    ]);

    test('⭐ nové zaškrtnuté, duplicity ne, odmítnuté nejdou vybrat', () {
      final radky = sestavitNahled(
        doc,
        existujiciNazvy: const ['Knedlík', 'Ryze', 'Chléb'],
        nesynchronizovaneNazvy: const ['Chléb'],
      );
      expect(radky, hasLength(6), reason: 'každá položka má řádek');

      expect(radky[0].stav, StavRadku.nova);
      expect(radky[0].vychoziVybrano, isTrue);

      // „KNEDLÍK" = „Knedlík" (velikost písmen se nepočítá).
      expect(radky[1].stav, StavRadku.duplicita);
      expect(radky[1].vychoziVybrano, isFalse);
      expect(radky[1].lzeVybrat, isTrue);
      expect(radky[1].existujiciNazev, 'Knedlík');

      expect(radky[2].stav, StavRadku.odmitnuta);
      expect(radky[2].chyba?.kod, 'name_forbidden_chars');
      expect(radky[2].lzeVybrat, isFalse);

      // Duplicita v SOUBORU (rohlík = Rohlík z řádku 1).
      expect(radky[3].stav, StavRadku.odmitnuta);
      expect(radky[3].chyba, const ChybaPolozky('duplicate_in_file', pole: '1'));

      // Diakritika se rozlišuje: „Rýže" ≠ „Ryze" (jako server).
      expect(radky[4].stav, StavRadku.nova);

      // Stejné jídlo čeká v telefonu na sync ⇒ ⛔ nejde doplnit.
      expect(radky[5].stav, StavRadku.odmitnuta);
      expect(radky[5].chyba?.kod, 'duplicate_unsynced');
    });

    test('⭐ požadavek na server: jen vybrané, doplnění = indexy v NOVÉM '
        'souboru, mapa na původní indexy', () {
      final radky = sestavitNahled(
        doc,
        existujiciNazvy: const ['Knedlík'],
      );
      // Uživatel: Rohlík nechá, Knedlík zaškrtne (doplnit), Rýži odškrtne,
      // zkusí zaškrtnout i odmítnutý řádek 2 (nesmí projít).
      final poz = pozadavekImportu(radky, {0, 1, 2, 5});
      expect(poz.puvodniIndexy, [0, 1, 5]);
      expect(poz.doplnit, [1], reason: 'Knedlík je v novém souboru na indexu 1');
      final items = poz.soubor['items']! as List;
      expect(items.map((i) => (i as Map)['name']), ['Rohlík', 'KNEDLÍK', 'Chléb']);
      expect(poz.soubor['format'], kFormatKatalogu);
      expect(poz.soubor['version'], 1);
      // Poslaný soubor projde vlastní validací (vyčištěná data).
      expect(
        overitObalku(jsonDecode(jsonEncode(poz.soubor)))
            .map((r) => overitPolozku(r).chyba),
        everyElement(isNull),
      );
    });

    test('⭐ souhrn PO POLOŽKÁCH přes celý soubor (DK11 — nic nezmizí)', () {
      final radky = sestavitNahled(doc, existujiciNazvy: const ['Knedlík']);
      final poz = pozadavekImportu(radky, {0, 1, 5});
      // Server: Rohlík vytvořen, Knedlík doplněn, Chléb ⇒ server nic nevrátil.
      final souhrn = souhrnImportu(
        radky: radky,
        puvodniIndexy: poz.puvodniIndexy,
        zeServeru: const [
          VysledekPolozky(index: 0, stav: 'created', nazev: 'Rohlík'),
          VysledekPolozky(
            index: 1,
            stav: 'filled',
            nazev: 'KNEDLÍK',
            doplnenaPole: ['kcal'],
          ),
        ],
      );
      expect(souhrn.map((s) => s.index), [0, 1, 2, 3, 4, 5]);
      expect(souhrn.map((s) => s.stav), [
        'created',
        'filled',
        'rejected_local',
        'rejected_local',
        'not_selected',
        'unknown',
      ]);
      expect(souhrn[1].doplnenaPole, ['kcal']);
      expect(souhrn[2].kodDuvodu, 'name_forbidden_chars');
      final p = poctySouhrnu(souhrn);
      expect(p.vytvoreno, 1);
      expect(p.doplneno, 1);
      expect(p.preskoceno, 1);
      expect(p.odmitnuto, 2);
      expect(p.nevime, 1);
    });

    test('nevybraná duplicita ⇒ „přeskočeno (duplicita)"', () {
      final radky = sestavitNahled(doc, existujiciNazvy: const ['Knedlík']);
      final souhrn = souhrnImportu(
        radky: radky,
        puvodniIndexy: const [],
        zeServeru: const [],
      );
      expect(souhrn[1].stav, 'skipped_duplicate');
      expect(souhrn[1].kodDuvodu, 'duplicate_existing');
    });

    test('odpověď serveru se přečte (index, stav, důvod)', () {
      final v = VysledekPolozky.zeServeru(const <String, dynamic>{
        'index': 2,
        'name': 'X',
        'status': 'rejected',
        'reason_code': 'carbs_over_user_limit',
        'reason': 'Sacharidy…',
        'field': 'carbs_g',
        'filled_fields': <dynamic>[],
      });
      expect(v.index, 2);
      expect(v.stav, 'rejected');
      expect(v.kodDuvodu, 'carbs_over_user_limit');
      expect(v.pole, 'carbs_g');
    });
  });

  group('export + prompt', () {
    test('⭐ název souboru exportu glucobite-katalog-YYYY-MM-DD.json', () {
      expect(
        nazevSouboruExportu(DateTime(2026, 9, 3, 23, 59)),
        'glucobite-katalog-2026-09-03.json',
      );
      expect(jeJsonSoubor('Katalog.JSON'), isTrue);
      expect(jeJsonSoubor('katalog.txt'), isFalse);
      expect(jeJsonSoubor(null), isFalse);
    });

    test('export (formát v1) jde zpátky naimportovat', () {
      const export = {
        'format': 'glucobite-meal-catalog',
        'version': 1,
        'exported_at': '2026-09-29T20:00:00Z',
        'items': [
          {
            'name': 'Rohlík',
            'portion': 1.0,
            'unit': 'ks',
            'portion_grams': 43.0,
            'carbs_g': 24.5,
            'kcal': null,
            'protein_g': null,
            'fat_g': null,
            'fiber_g': null,
          },
        ],
      };
      final radky = sestavitNahled(
        nacistJsonText(jsonEncode(export)),
        existujiciNazvy: const ['Rohlík'],
      );
      expect(radky.single.stav, StavRadku.duplicita);
    });

    test('⭐ prompt: formát v1, hodnoty na porci, nevymýšlet, neznámé = null',
        () {
      expect(kPromptProAi, contains('"format":"glucobite-meal-catalog"'));
      expect(kPromptProAi, contains('"version":1'));
      expect(kPromptProAi, contains('NA JEDNU PORCI'));
      expect(kPromptProAi, contains('NIC NEVYMÝŠLEJ'));
      expect(kPromptProAi, contains('napiš null — NIKDY 0'));
      expect(kPromptProAi, contains('ověř'));
      for (final k in [
        'name',
        'portion',
        'unit',
        'portion_grams',
        'carbs_g',
        'kcal',
        'protein_g',
        'fat_g',
        'fiber_g',
      ]) {
        expect(kPromptProAi, contains('"$k"'), reason: k);
      }
      // Ukázka v promptu musí sama projít validací.
      final ukazka = kPromptProAi
          .split('UKÁZKA:\n')
          .last
          .split('\n\nMOJE JÍDLA')
          .first;
      final radky = sestavitNahled(
        nacistJsonText(ukazka),
        existujiciNazvy: const [],
      );
      expect(radky, hasLength(3));
      expect(radky.every((r) => r.stav == StavRadku.nova), isTrue);
    });
  });
}
