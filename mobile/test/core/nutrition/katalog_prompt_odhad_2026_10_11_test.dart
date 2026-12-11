/// ════════════════════════════════════════════════════════════════════════
/// U4-K (majitel 11. 10. 2026) — prompt pro AI v importu katalogu jídel:
/// 1. AI odpoví blokem kódu ```json … ``` (v chatu tlačítko „kopírovat"),
/// 2. neověřitelné jídlo AI ODHADNE a do názvu připíše „ (odhad)",
/// 3. vložení odpovědi i s ``` a textem okolo se přečte (⛔ validace beze
///    změny — neznámý klíč dál odmítnut, zlý JSON dál `json_invalid`),
/// 4. položka „… (odhad)" má v náhledu žluté varování `odhad_ai`.
///
/// „Dnes spadne" (HEAD před U4-K): prompt nemá pokyn k bloku kódu ani
/// „(odhad)"; `nacistJsonText` bral jen text, který CELÝ byl jeden blok
/// (regex ukotvený `^…$`) ⇒ věta před / za blokem = `json_invalid`;
/// `vytahnoutJsonZTextu`, `jeOdhadAi` a kód `odhad_ai` neexistovaly.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';

Map<String, Object?> _obalka(List<Object?> items) => <String, Object?>{
      'format': 'glucobite-meal-catalog',
      'version': 1,
      'items': items,
    };

Map<String, Object?> _polozka(
  String name, {
  Map<String, Object?> navic = const {},
}) =>
    <String, Object?>{
      'name': name,
      'portion': 1,
      'unit': 'ks',
      'portion_grams': 50,
      'carbs_g': 10,
      ...navic,
    };

final String _json = jsonEncode(_obalka([_polozka('Rohlík')]));

Matcher _chybaKod(String kod) => throwsA(
      isA<ChybaSouboruKatalogu>().having((e) => e.kod, 'kod', kod),
    );

void main() {
  group('prompt pro AI', () {
    test('⭐ prompt_chce_blok_kodu_json_2026_10_11', () {
      expect(kPromptProAi, contains('jedním blokem kódu ```json'));
      expect(kPromptProAi, contains('mimo blok nic nepiš'));
    });

    test('⭐ prompt_odhad_oznacit_v_nazvu_2026_10_11', () {
      expect(kPromptProAi, contains('ODHADNI'));
      expect(kPromptProAi, contains('připiš " (odhad)"'));
      // Ověřené hodnoty mají přednost; neznámé dál null, nikdy 0.
      expect(kPromptProAi, contains('přednostně ověř'));
      expect(kPromptProAi, contains('napiš null — NIKDY 0'));
      // ⛔ žádný nový klíč (formát v1 beze změny).
      expect(kPromptProAi, contains('Žádné další klíče'));
    });

    test('⭐ ukazka_v_promptu_projde_a_odhad_ma_varovani_2026_10_11', () {
      final ukazka = kPromptProAi
          .split('UKÁZKA:\n')
          .last
          .split('\n\nMOJE JÍDLA')
          .first;
      expect(ukazka.trimLeft(), startsWith('```json'));
      final radky = sestavitNahled(
        nacistJsonText(ukazka),
        existujiciNazvy: const [],
      );
      expect(radky, hasLength(3));
      expect(radky.every((r) => r.stav == StavRadku.nova), isTrue);
      expect(radky.last.nazevZeSouboru, 'Jablko (odhad)');
      expect(radky.last.varovani, contains('odhad_ai'));
      expect(radky.first.varovani, isNot(contains('odhad_ai')));
    });
  });

  group('vložení odpovědi chatu', () {
    test('⭐ blok_json_s_textem_pred_a_za_se_precte_2026_10_11', () {
      final text = 'Tady je váš katalog:\n\n```json\n$_json\n```\n\n'
          'Hodnoty u položek (odhad) si ověřte.';
      expect(overitObalku(nacistJsonText(text)), hasLength(1));
    });

    test('⭐ blok_bez_jazyka_se_precte_2026_10_11', () {
      expect(overitObalku(nacistJsonText('```\n$_json\n```')), hasLength(1));
      expect(
        overitObalku(nacistJsonText('Výsledek:\n```\n$_json\n```')),
        hasLength(1),
      );
    });

    test('⭐ vice_bloku_bere_se_prvni_2026_10_11', () {
      final druhy = jsonEncode(_obalka([_polozka('A1'), _polozka('A2')]));
      final text = '```json\n$_json\n```\na ještě:\n```json\n$druhy\n```';
      // ⭐ U15 / B9 B (majitel 19. 10. 2026): VĚDOMĚ změněno — vložení
      // s víc bloky (celá konverzace) se odmítne; „první blok" zůstává jen
      // pro výstup asistenta (`povolitViceBloku: true`).
      expect(
        () => nacistJsonText(text),
        throwsA(
          isA<ChybaSouboruKatalogu>()
              .having((e) => e.kod, 'kod', 'multiple_code_blocks'),
        ),
      );
      expect(
        overitObalku(nacistJsonText(text, povolitViceBloku: true)),
        hasLength(1),
      );
    });

    test('⭐ json_bez_bloku_s_vetou_okolo_se_precte_2026_10_11', () {
      expect(
        overitObalku(nacistJsonText('Zde: $_json Hotovo.')),
        hasLength(1),
      );
      // Neuzavřený blok (zkopírováno bez koncových ```).
      expect(overitObalku(nacistJsonText('```json\n$_json')), hasLength(1));
    });

    test('⭐ zly_json_v_bloku_dal_json_invalid_2026_10_11', () {
      const zly = 'Tady:\n```json\n{"format": "glucobite-meal-catalog", \n'
          '```\nhotovo';
      expect(() => nacistJsonText(zly), _chybaKod('json_invalid'));
      expect(
        () => nacistJsonText('```json\nNaN\n```'),
        _chybaKod('json_invalid'),
      );
      expect(
        () => nacistJsonText('Bohužel to nevím.'),
        _chybaKod('json_invalid'),
      );
      // Velikost se hlídá dál na CELÉM vloženém textu.
      expect(
        () => nacistJsonText('```json\n$_json\n```${' ' * kMaxBajtu}'),
        _chybaKod('payload_too_large'),
      );
    });

    test('⭐ validace_beze_zmeny_neznamy_klic_v_bloku_odmitnut_2026_10_11', () {
      final soubor = jsonEncode(
        _obalka([
          _polozka('Rohlík', navic: {'poznamka': 'odhad'}),
          _polozka('Chléb (odhad)'),
        ]),
      );
      final radky = sestavitNahled(
        nacistJsonText('```json\n$soubor\n```'),
        existujiciNazvy: const [],
      );
      expect(radky.first.stav, StavRadku.odmitnuta);
      expect(radky.first.chyba?.kod, 'unknown_field');
      expect(radky.last.stav, StavRadku.nova);
      // Neznámý klíč v obálce v bloku ⇒ dál chyba celého souboru.
      final obalkaNavic = jsonEncode({..._obalka([]), 'note': 'x'});
      expect(
        () => overitObalku(nacistJsonText('```json\n$obalkaNavic\n```')),
        _chybaKod('unknown_field'),
      );
    });
  });

  group('varování odhad_ai', () {
    PolozkaKatalogu p(String name) =>
        overitPolozku(_polozka(name)).polozka!;

    test('⭐ nazev_s_odhad_ma_zlute_varovani_2026_10_11', () {
      expect(varovaniPolozky(p('Guláš domácí (odhad)')), contains('odhad_ai'));
      expect(varovaniPolozky(p('Guláš (ODHAD)')), contains('odhad_ai'));
      expect(varovaniPolozky(p('Guláš ( odhad )')), contains('odhad_ai'));
      expect(varovaniPolozky(p('Guláš domácí')), isEmpty);
      // Jen na konci názvu (ne „Odhadnutý…" ani uprostřed).
      expect(varovaniPolozky(p('Odhad (odhad) chléb')), isEmpty);
      expect(jeOdhadAi('Rohlík (odhad)'), isTrue);
      expect(jeOdhadAi('Rohlík'), isFalse);
    });

    test('⭐ odhad_neblokuje_vychozi_zaskrtnuto_2026_10_11', () {
      final radky = sestavitNahled(
        _obalka([_polozka('Guláš (odhad)')]),
        existujiciNazvy: const [],
      );
      expect(radky.single.stav, StavRadku.nova);
      expect(radky.single.vychoziVybrano, isTrue);
      expect(radky.single.varovani, ['odhad_ai']);
      // Hodnoty se nemění (⛔ tichá změna vstupu).
      expect(radky.single.polozka!.sacharidy, 10);
      expect(radky.single.polozka!.nazev, 'Guláš (odhad)');
    });
  });
}
