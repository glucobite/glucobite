// R8-C3 (KONTROLA-RUN8, 6. 11. 2026) — Deník ve světlém režimu: ikona tlaku
// v barvě Colors.amber (1,63 : 1) a šedý čas / datum záznamu (2,68 : 1).
// Teď z tématu (gb.bad / warn / gluHigh / good, čas a datum gb.text3).
// „Dnes spadne": `_buildBPTile` / `_TimeChip` mají Colors.* natvrdo.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

const _soubor = 'lib/presentation/pages/record_history/record_history_page.dart';

String _usek(String src, String zacatek, String konec) {
  final i = src.indexOf(zacatek);
  expect(i, isNot(-1), reason: zacatek);
  return src.substring(i, src.indexOf(konec, i));
}

void main() {
  late String src;
  setUpAll(() {
    final f = File(_soubor).existsSync()
        ? File(_soubor)
        : Directory('lib')
            .listSync(recursive: true)
            .whereType<File>()
            .firstWhere((f) => f.path.endsWith('record_history_page.dart'));
    src = f.readAsStringSync();
  });

  test('ikona tlaku: barvy z tématu, prahy beze změny', () {
    final u = _usek(src, 'Widget _buildBPTile(', 'return ListTile(');
    expect(u, isNot(contains('Colors.')));
    for (final s in ['gb.bad', 'gb.warn', 'gb.gluHigh', 'gb.good']) {
      expect(u, contains(s));
    }
    for (final s in ['>= 140', '>= 90', '>= 130', '>= 80', '>= 120']) {
      expect(u, contains(s));
    }
  });

  test('čas a datum záznamu: text3 z tématu', () {
    final u = _usek(src, 'class _TimeChip', '\n}\n');
    expect(u, isNot(contains('Colors.grey')));
    expect(u, contains('context.gb.text3'));
  });
}
