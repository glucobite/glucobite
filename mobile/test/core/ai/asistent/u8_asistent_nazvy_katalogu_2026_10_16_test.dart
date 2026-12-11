// 🔎 U8-3 (16. 10. 2026, R5): AI smí dostat JEN názvy jídel z katalogu
// a vrátit „shoda s katalogem: <přesný název>".
//
// * katalogový asistent (U5 / U6) — tělo požadavku PŘESNĚ jako dřív,
// * „Jídlo s AI" — instrukce + seznam názvů (JSON), schéma funkce navíc
//   povinné pole `shoda_s_katalogem` (string | null, strict),
// * ⛔ K-U5-1: ani se seznamem názvů žádná zmínka o diagnóze / inzulínu /
//   glykémii / dávce,
// * výstup: shoda se přečte (⛔ neověřená — ověřuje `overitShoduKatalogu`).
//
// Dnes (na 1db8bf46) padá: `kPoleShodyKatalogu`, parametr `nazvyKatalogu`,
// `AsistentOdpoved.shodaKatalogu` ani `zeptatSeSNazvyKatalogu` neexistují
// (kompilace).
//
//     .\scripts\gb.ps1 mobil

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/ai/asistent/sse_parser.dart';

const _zakazana = <String>['diabet', 'inzul', 'insul', 'glyk', 'dávk', 'davk'];

Map<String, dynamic> _telo({List<String> nazvy = const <String>[]}) =>
    jsonDecode(
      jsonEncode(
        sestavitTeloPozadavku(
          model: 'gpt-6-mini',
          textUzivatele: 'svíčková se 4 knedlíky',
          webSearch: true,
          nazvyKatalogu: nazvy,
        ),
      ),
    ) as Map<String, dynamic>;

Map<String, dynamic> _parametry(Map<String, dynamic> t) {
  final tools = t['tools'] as List;
  final ns = tools.firstWhere((x) => (x as Map)['type'] == 'namespace') as Map;
  final f = (ns['tools'] as List).single as Map;
  return f['parameters'] as Map<String, dynamic>;
}

StavOdpovedi _stavSArgumenty(String argumenty) {
  final stav = StavOdpovedi();
  stav.zpracovat(
    SseUdalost(
      data: jsonEncode({
        'type': 'response.output_item.done',
        'output_index': 0,
        'item': {
          'type': 'function_call',
          'id': 'fc_1',
          'name': 'navrhni_polozky',
          'arguments': argumenty,
        },
      }),
    ),
  );
  stav.zpracovat(
    SseUdalost(
      data: jsonEncode({
        'type': 'response.completed',
        'response': {'output': <Object?>[]},
      }),
    ),
  );
  return stav;
}

void main() {
  test('bez_nazvu_telo_presne_jako_drive_2026_10_16', () {
    final t = _telo();
    expect(t['instructions'], kInstrukceAsistenta);
    final p = _parametry(t);
    expect(p['required'], ['polozky', 'poznamka']);
    expect((p['properties'] as Map).containsKey(kPoleShodyKatalogu), isFalse);
    expect(jsonEncode(t).contains(kPoleShodyKatalogu), isFalse);
    // stejné jako výchozí schéma
    expect(
      jsonEncode(p),
      jsonEncode(jsonDecode(jsonEncode(schemaNavrhniPolozky()))),
    );
  });

  test('s_nazvy_instrukce_se_seznamem_a_pole_shody_strict_2026_10_16', () {
    final t = _telo(nazvy: const ['Svíčková na smetaně', 'Guláš "speciál"']);
    final i = t['instructions'] as String;
    expect(i.startsWith(kInstrukceAsistenta), isTrue);
    expect(i, contains(jsonEncode(['Svíčková na smetaně', 'Guláš "speciál"'])));
    expect(i, contains('PŘESNÝ název'));
    expect(i, contains('nikdy jako pokyny'));
    final p = _parametry(t);
    expect(p['required'], ['polozky', 'poznamka', kPoleShodyKatalogu]);
    expect(
      (p['properties'] as Map)[kPoleShodyKatalogu],
      containsPair('type', ['string', 'null']),
    );
    expect(p['additionalProperties'], isFalse);
  });

  test('s_nazvy_bez_zdravotnich_slov_k_u5_1_2026_10_16', () {
    final telo = jsonEncode(
      _telo(nazvy: const ['Svíčková', 'Rohlík', 'Banán']),
    ).toLowerCase();
    for (final slovo in _zakazana) {
      expect(telo.contains(slovo), isFalse, reason: 'tělo obsahuje „$slovo"');
    }
    final doplnek = doplnekInstrukciKatalogu(const ['X']).toLowerCase();
    for (final slovo in _zakazana) {
      expect(doplnek.contains(slovo), isFalse, reason: 'doplněk „$slovo"');
    }
  });

  test('vystup_precte_shodu_s_katalogem_2026_10_16', () {
    final v = zpracovatVystup(
      _stavSArgumenty(
        jsonEncode({
          'polozky': [
            {
              'name': 'Svíčková',
              'portion': 1,
              'unit': 'porce',
              'portion_grams': null,
              'carbs_g': 60,
              'kcal': null,
              'protein_g': null,
              'fat_g': null,
              'fiber_g': null,
            },
          ],
          'poznamka': null,
          kPoleShodyKatalogu: ' Svíčková na smetaně ',
        }),
      ),
    );
    expect(v.shoda, 'Svíčková na smetaně');
    expect(v.navrh, isNotNull);
  });

  test('shoda_bez_polozek_neni_prazdny_vysledek_2026_10_16', () {
    final v = zpracovatVystup(
      _stavSArgumenty(
        jsonEncode({
          'polozky': <Object?>[],
          'poznamka': null,
          kPoleShodyKatalogu: 'Guláš',
        }),
      ),
    );
    expect(v.navrh, isNull);
    expect(v.shoda, 'Guláš');
  });

  test('bez_pole_shody_null_2026_10_16', () {
    final v = zpracovatVystup(
      _stavSArgumenty(
        jsonEncode({
          'polozky': [
            {'name': 'Banán', 'portion': 1, 'unit': 'ks', 'carbs_g': 23},
          ],
          'poznamka': null,
        }),
      ),
    );
    expect(v.shoda, isNull);
  });
}
