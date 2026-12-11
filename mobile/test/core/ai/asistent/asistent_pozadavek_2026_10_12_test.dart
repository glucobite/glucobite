// 🤖 U5-6 (12. 10. 2026): tělo požadavku Responses API, instrukce asistenta,
// schéma funkce `navrhni_polozky`, seznam a výběr modelu (návrh U5 §2.2–2.4).
//
// Dnes padá: `lib/core/ai/asistent/` na HEAD 56f0798d neexistuje (kompilace).

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart';

void main() {
  Map<String, dynamic> telo({
    bool web = true,
    List<AsistentTah> historie = const <AsistentTah>[],
  }) =>
      jsonDecode(
        jsonEncode(
          sestavitTeloPozadavku(
            model: 'gpt-6-mini',
            textUzivatele: 'přidej Snickers a rohlík',
            historie: historie,
            webSearch: web,
          ),
        ),
      ) as Map<String, dynamic>;

  test('telo_ma_presny_tvar_store_false_stream_true_2026_10_12', () {
    final t = telo();
    expect(
      t.keys.toSet(),
      {'model', 'store', 'stream', 'instructions', 'input', 'tools'},
    );
    expect(t['store'], isFalse);
    expect(t['stream'], isTrue);
    expect(t['model'], 'gpt-6-mini');
    expect(t['instructions'], kInstrukceAsistenta);
  });

  test('telo_bez_zakazanych_poli_a_bez_system_zpravy_2026_10_12', () {
    final t = telo(
      historie: const [
        AsistentTah.uzivatel('Snickers'),
        AsistentTah.asistent('Myslíte 50 g?'),
      ],
    );
    for (final z in AsistentKonstanty.zakazanaPole) {
      expect(t.containsKey(z), isFalse, reason: z);
    }
    final text = jsonEncode(t);
    expect(text.contains('defer_loading'), isFalse);
    expect(text.contains('"system"'), isFalse);
    expect(text.contains('tool_search'), isFalse);
  });

  test('input_obsahuje_jen_text_uzivatele_2026_10_12', () {
    final t = telo();
    expect(t['input'], [
      {'role': 'user', 'content': 'přidej Snickers a rohlík'},
    ]);
    // ⛔ nic z appky: žádná glykémie, dávka, katalog, identita
    final s = jsonEncode(t['input']);
    for (final zakazane in ['mmol', 'glyk', 'IOB', 'inzul', 'email', '@']) {
      expect(s.contains(zakazane), isFalse, reason: zakazane);
    }
  });

  test('historie_jen_text_a_max_6_tahu_2026_10_12', () {
    final h = [
      for (var i = 0; i < 8; i++)
        i.isEven
            ? AsistentTah.uzivatel('u$i')
            : AsistentTah.asistent('a$i'),
    ];
    final input = telo(historie: h)['input'] as List;
    expect(input.length, 7); // 6 tahů + aktuální dotaz
    expect(input.first, {'role': 'user', 'content': 'u2'});
    expect(input.last, {'role': 'user', 'content': 'přidej Snickers a rohlík'});
    for (final i in input) {
      expect((i as Map).keys.toSet(), {'role', 'content'});
    }
  });

  test('nastroje_web_search_a_namespace_se_strict_funkci_2026_10_12', () {
    final tools = telo()['tools'] as List;
    expect(tools.first, {'type': 'web_search'});
    final ns = tools.last as Map;
    expect(ns['type'], 'namespace');
    expect(ns['name'], 'glucobite');
    final fns = ns['tools'] as List;
    expect(fns, hasLength(1));
    final f = fns.single as Map;
    expect(f['type'], 'function');
    expect(f['name'], 'navrhni_polozky');
    expect(f['strict'], isTrue);
    expect(f.containsKey('defer_loading'), isFalse);

    final p = f['parameters'] as Map;
    expect(p['additionalProperties'], isFalse);
    expect(p['required'], ['polozky', 'poznamka']);
    final item = ((p['properties'] as Map)['polozky'] as Map)['items'] as Map;
    expect(item['additionalProperties'], isFalse);
    const v1 = [
      'name',
      'portion',
      'unit',
      'portion_grams',
      'carbs_g',
      'kcal',
      'protein_g',
      'fat_g',
      'fiber_g',
    ];
    expect(item['required'], v1);
    expect((item['properties'] as Map).keys.toList(), v1);
    expect(
      ((item['properties'] as Map)['unit'] as Map)['enum'],
      ['g', 'ml', 'ks', 'porce'],
    );
    expect(
      ((item['properties'] as Map)['carbs_g'] as Map)['type'],
      ['number', 'null'],
    );
  });

  test('bez_web_search_kdyz_ucet_odmitl_2026_10_12', () {
    final tools = telo(web: false)['tools'] as List;
    expect(tools, hasLength(1));
    expect((tools.single as Map)['type'], 'namespace');
  });

  test('instrukce_z_pravidel_promptu_odhad_null_50_polozek_2026_10_12', () {
    final i = kInstrukceAsistenta;
    expect(i, contains('navrhni_polozky'));
    expect(i, contains(' (odhad)'));
    expect(i, contains('napiš null — NIKDY 0'));
    expect(i, contains('Nejvýš 50 položek'));
    expect(i.contains('Nejvýš 500 položek'), isFalse);
    expect(i, contains('Řeš jen jídlo'));
    // pravidla jsou PŘESNĚ z vydaného promptu (každý řádek pravidel 1–7)
    final od = kPromptProAi.indexOf('PRAVIDLA:');
    final po = kPromptProAi.indexOf('8. Nejvýš');
    expect(od, greaterThan(0));
    expect(po, greaterThan(od));
    expect(i, contains(kPromptProAi.substring(od, po)));
    // ⛔ ruční cesta (vydaná funkce) beze změny
    expect(kPromptProAi, contains('Nejvýš 500 položek'));
    expect(kPromptProAi, contains('VÝSTUP: odpověz JEN jedním blokem kódu'));
    // ⛔ instrukce nežádají blok kódu (výstup je volání funkce)
    expect(i.contains('VÝSTUP: odpověz JEN'), isFalse);
  });

  test('modely_jen_visibility_list_v_poradi_serveru_2026_10_12', () {
    final m = rozebratModely({
      'models': [
        {'slug': 'b-model', 'visibility': 'list', 'display_name': 'B'},
        {'slug': 'skryty', 'visibility': 'hide'},
        {'slug': 'a-model', 'visibility': 'list'},
        {'visibility': 'list'},
      ],
    });
    expect(m.map((e) => e.slug), ['b-model', 'a-model']);
    expect(m.first.nazev, 'B');
    expect(rozebratModely({'data': 'x'}), isEmpty);
    expect(rozebratModely(null), isEmpty);
  });

  test('vyber_modelu_ulozeny_preferovany_mini_prvni_2026_10_12', () {
    List<AiModel> l(List<String> s) => [for (final x in s) AiModel(slug: x)];
    expect(vybratModel(l(['x', 'y']), ulozeny: 'y'), 'y');
    expect(vybratModel(l(['x', 'gpt-5-mini']), ulozeny: 'zmizel'), 'gpt-5-mini');
    expect(vybratModel(l(['big', 'codex-mini', 'nano', 'g-mini'])), 'g-mini');
    expect(vybratModel(l(['prvni', 'druhy'])), 'prvni');
    expect(vybratModel(const []), isNull);
  });
}
