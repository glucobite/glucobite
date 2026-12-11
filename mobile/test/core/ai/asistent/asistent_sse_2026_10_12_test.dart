// 🤖 U5-6 (12. 10. 2026): parser SSE (návrh U5 §2.5) — rozpůlené řádky,
// rozpůlené znaky UTF-8, víc `data:` řádků, `[DONE]`, komentáře, CRLF,
// nedokončená událost na konci streamu.
//
// Dnes padá: `lib/core/ai/asistent/` na HEAD 56f0798d neexistuje (kompilace).

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/asistent/sse_parser.dart';

Future<List<SseUdalost>> _parsovat(List<List<int>> kousky) =>
    parsovatSse(Stream<List<int>>.fromIterable(kousky)).toList();

void main() {
  test('rozpuleny_radek_i_znak_utf8_mezi_bloky_2026_10_12', () async {
    const text = 'event: response.output_text.delta\n'
        'data: {"delta":"Rohlík žitný 🥖"}\n\n';
    final b = utf8.encode(text);
    // po jednom bajtu ⇒ rozpůlí každý řádek i každý vícebajtový znak
    final udalosti = await _parsovat([
      for (final x in b) [x],
    ]);
    expect(udalosti, hasLength(1));
    expect(udalosti.single.event, 'response.output_text.delta');
    expect(
      (jsonDecode(udalosti.single.data) as Map)['delta'],
      'Rohlík žitný 🥖',
    );
  });

  test('vice_data_radku_done_komentar_crlf_2026_10_12', () async {
    const text = ': keep-alive\r\n'
        'data: {"a":\r\n'
        'data: 1}\r\n'
        '\r\n'
        'data: [DONE]\r\n'
        '\r\n'
        'event: x\n'
        'id: 5\n'
        'data:{"b":2}\n'
        '\n';
    final u = await _parsovat([utf8.encode(text)]);
    expect(u, hasLength(2));
    expect(u[0].event, isNull);
    expect(jsonDecode(u[0].data), {'a': 1});
    expect(u[1].event, 'x');
    expect(u[1].data, '{"b":2}');
  });

  test('nedokoncena_udalost_na_konci_se_zahodi_2026_10_12', () async {
    final u = await _parsovat([
      utf8.encode('data: {"a":1}\n\ndata: {"type":"response.completed"}'),
    ]);
    expect(u, hasLength(1));
    expect(jsonDecode(u.single.data), {'a': 1});
  });

  test('to_string_bez_obsahu_2026_10_12', () {
    const u = SseUdalost(event: 'e', data: 'TAJNY TEXT');
    expect(u.toString().contains('TAJNY'), isFalse);
  });
}
