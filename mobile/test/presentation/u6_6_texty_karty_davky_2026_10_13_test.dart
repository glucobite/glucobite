// ⭐ U6-6 (13. 10. 2026): texty karty dávky VYKAJÍ (množné číslo, bez rodu)
// a mají diakritiku — rozhodnutí majitele 13. 10. 2026. Backendové texty
// (`backend/locales/cs.py`) hlídá `test_u6_6_texty_karty_davky_2026_10_13.py`;
// tady jsou natvrdo náhradní texty v telefonu (karta návrhu + API klient).
//
// ⛔ JEN TEXT — výpočet, podmínky ani čísla se nemění.
//
// CO SE HLÍDÁ
//   A. Řetězce ve zdrojácích `meal_insight_card.dart` a
//      `bolus_calculator_api_client.dart` (mimo komentáře) netykají
//      („zkontroluj", „Máš", „ti", „Zadal jsi", „rozhoduješ"…).
//   B. Náhradní věty, které appka skládá sama (server text neposlal),
//      vykají: strop aktivního inzulinu, nesouhlas ručního ISF, USDA.
//
// „Dnes padá" (HEAD 8e4b64bb): A našel 9 řádků (např. 'Velká dávka —
// zkontroluj zadání', '⚠️ Máš v těle hodně aktivního inzulinu', 'Zadal jsi
// ISF …', '… rozhoduješ ty.'); B — náhradní texty tykaly („Ještě ti
// působí", „Zadal jsi ISF", „ověř na etiketě").
//
//     přes .\scripts\gb.ps1 mobil
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

const _tykani = [
  'jsi', 'tě', 'ti', 'tebe', 'tobě', 'tebou', 'tvůj', 'tvoje', 'tvá', 'tvé',
  'tvého', 'tvém', 'tvou', 'tvoji', 'tvých', 'tvým', 'sis', 'ses', 'abys',
  'klepni', 'ťukni', 'rozhodni', 'zkus', 'zadej', 'zkontroluj', 'nastav',
  'oprav', 'ověř', 'uprav', 'počkej', 'zvaž', 'změř', 'započítej', 'doplň',
  'spočítej', 'odečti', 'vyber', 'potvrď', 'sám', 'sama',
];

/// Slova na -eš / -íš / -áš, která NEJSOU 2. osoba.
const _neDruhaOsoba = {'váš', 'náš', 'příliš', 'nejspíš'};

const _p = r'\p{L}';

final _slova = RegExp(
  '(?<!$_p)(${_tykani.join('|')})(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

final _druhaOsoba = RegExp(
  '(?<!$_p)($_p+(?:eš|íš|áš))(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

/// Hlas appky v 1. os. mužského rodu („Dávku jsem upravil") — bez rodu.
final _jsemMuzsky = RegExp(
  '(?<!$_p)jsem\\s+$_p+l(?!$_p)',
  caseSensitive: false,
  unicode: true,
);

final _literal = RegExp(r"'((?:[^'\\]|\\.)*)'");

List<String> _nalez(String text) => [
      ..._slova.allMatches(text).map((m) => m.group(0)!),
      ..._druhaOsoba
          .allMatches(text)
          .map((m) => m.group(1)!)
          .where((w) => !_neDruhaOsoba.contains(w.toLowerCase())),
      ..._jsemMuzsky.allMatches(text).map((m) => m.group(0)!),
    ];

Map<String, List<String>> _skenuj(String cesta) {
  final out = <String, List<String>>{};
  final radky = File(cesta).readAsLinesSync();
  for (var i = 0; i < radky.length; i++) {
    final r = radky[i].trimLeft();
    if (r.startsWith('//')) continue;
    for (final m in _literal.allMatches(radky[i])) {
      final h = _nalez(m.group(1)!);
      if (h.isNotEmpty) out['$cesta:${i + 1}'] = h;
    }
  }
  return out;
}

void main() {
  group('U6-6 — texty karty dávky vykají', () {
    test('A: zdrojáky karty a API klienta bez tykání (2026_10_13)', () {
      final nalezy = <String, List<String>>{
        ..._skenuj('lib/presentation/widgets/meal_insight_card.dart'),
        ..._skenuj('lib/data/remote/bolus_calculator_api_client.dart'),
      };
      expect(nalezy, isEmpty, reason: 'tykání / rod v řetězcích: $nalezy');
    });

    test('B: náhradní text stropu aktivního inzulinu vyká (2026_10_13)', () {
      const s = IobStrop(
        iob: 6.0,
        davkaBezStropu: 12.0,
        davkaSeStropem: 10.0,
        stropU: 16.0,
      );
      expect(
        s.varovani,
        '🛑 Strop aktivního inzulinu: 10.0 U. Ještě vám působí 6.0 U '
        'inzulinu. Appka nenavrhne víc, než aby aktivní inzulin a nová '
        'dávka dohromady byly nejvýš 40 % vaší denní dávky (16.0 U). Chrání '
        'vás to před ‚dávkou na dávku‘, po které často přijde hypo. Pokud '
        'víte, že potřebujete víc (např. velké jídlo), rozhodujete vy.',
      );
      expect(_nalez(s.varovani), isEmpty);
    });

    test('B: náhradní text nesouhlasu ručního ISF vyká (2026_10_13)', () {
      final n = IsfManualNesouhlas.fromJson(<String, dynamic>{
        'rucni': 3.0,
        'vypocteny': 2.1,
        'pocet_korekci': 22,
      })!;
      expect(
        n.popis,
        'Zadali jste ISF 3,0, z historie (22 korekcí) vychází 2,1. '
        'Smazat ruční, upravit, nebo nechat?',
      );
    });

    test('B: upozornění USDA (vláknina) vyká (2026_10_13)', () {
      expect(
        kUsdaVlakninaText,
        'Sacharidy včetně vlákniny (USDA) — ověřte na etiketě.',
      );
    });
  });
}
