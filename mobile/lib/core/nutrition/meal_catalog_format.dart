// ════════════════════════════════════════════════════════════════════════
// T2-C / T1-34 (29. 9. 2026) — JSON KATALOGU JÍDEL v1: validace v telefonu
//
// 🗣️ Majitel: import katalogu ze souboru připraveného přes AI — „muselo by to
// být samozřejmě striktně tak, aby to nemohla být zbraň proti naší aplikaci".
//
// Formát: `docs/tester1/FORMAT-KATALOG-JSON.md`, vzor `katalog-vzor.json`.
// ⭐ Pravidla jsou ZRCADLO serveru `backend/schemas/meal_catalog.py`
//    (telefon kontroluje totéž jako server — náhled nesmí slibovat, co server
//    odmítne). Server je poslední slovo (`dry_run`), telefon jen dřív ukáže.
//
// ⛔ BEZPEČNOST: soubor se čte VÝHRADNĚ jako JSON (`jsonDecode`) — nic se
//    nespouští, neinterpretuje ani nezobrazuje jako HTML. Jen text + čísla,
//    pevné klíče, meze. Názvy s HTML / odkazy / řídicími znaky se odmítnou.
//
// Rozdíly proti serveru (vědomé, server je stejně poslední slovo):
//  * NFC normalizace: Dart ji bez balíčku neumí ⇒ název se neskládá; rozložená
//    diakritika projde lokálně a server ji znormalizuje (duplicitu pak pozná
//    až `dry_run`).
//  * „nepřiřazené" znaky Unicode (Cn) se lokálně nepoznají — server ano.
//  * strop sacharidů uživatele (`carbs_over_user_limit`) zná jen server.
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';

import 'package:flutter/foundation.dart';

const String kFormatKatalogu = 'glucobite-meal-catalog';
const int kVerzeKatalogu = 1;
const int kMaxPolozek = 500;
const int kMaxBajtu = 1024 * 1024;

const List<String> kJednotky = ['g', 'ml', 'ks', 'porce'];

const int kNazevMin = 2;
const int kNazevMax = 120;
const double kPorceMin = 0.01;
const double kPorceMax = 2000;
const double kGramyPorceMax = 5000;
const double kMakroMax = 2000;
const double kKcalMax = 5000;

/// U ml bez udané hmotnosti horní odhad hustoty (sirup, med ≈ 1,4 g/ml).
const double kHustotaMlMax = 1.5;

/// Tolerance zaokrouhlení (součet maker, shoda gramů u jednotky g).
const double kTolerance = 1.05;

const List<String> _klicePovinne = ['name', 'portion', 'unit'];
const List<String> _kliceVolitelne = [
  'portion_grams',
  'carbs_g',
  'kcal',
  'protein_g',
  'fat_g',
  'fiber_g',
];
const List<String> _kliceObalky = ['format', 'version', 'exported_at', 'items'];

final RegExp _url = RegExp(
  r'(?:[a-z][a-z0-9+.\-]*://'
  r'|\bwww\.'
  r'|\b(?:javascript|data|file|vbscript|mailto)\s*:'
  r'|\b[\w\-]+\.(?:cz|sk|com|net|org|eu|io|de|at|pl|info|biz|app|ly|me|co|us|uk|ru|xyz|online|shop)\b)',
  caseSensitive: false,
);
final RegExp _entita = RegExp(r'&(?:#\d+|#x[0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);');
final RegExp _mezery = RegExp(r'\s+');

/// Chyba CELÉHO souboru (⇒ nic se neimportuje). [kod] jako server
/// (`json_invalid`, `format_invalid`, `unknown_field`, `version_unsupported`,
/// `too_many_items`, `payload_too_large`) + telefonní `not_json_file`.
class ChybaSouboruKatalogu implements Exception {
  const ChybaSouboruKatalogu(this.kod, {this.detail});

  final String kod;

  /// Technický doplněk (počet položek, neznámý klíč) — ⛔ ne celý text.
  final String? detail;

  @override
  String toString() => 'ChybaSouboruKatalogu($kod${detail == null ? '' : ': $detail'})';
}

/// Důvod odmítnutí JEDNÉ položky (kódy jako server).
@immutable
class ChybaPolozky {
  const ChybaPolozky(this.kod, {this.pole});

  /// `item_invalid`, `unknown_field`, `missing_field`, `name_invalid`,
  /// `name_length`, `name_forbidden_chars`, `unit_invalid`, `number_invalid`,
  /// `out_of_range`, `exceeds_portion_grams`, `macros_exceed_portion`,
  /// `portion_grams_mismatch`, `duplicate_in_file`.
  final String kod;
  final String? pole;

  @override
  bool operator ==(Object other) =>
      other is ChybaPolozky && other.kod == kod && other.pole == pole;

  @override
  int get hashCode => Object.hash(kod, pole);

  @override
  String toString() => 'ChybaPolozky($kod, $pole)';
}

/// Zvalidovaná položka — hodnoty NA PORCI `porce` × `jednotka`.
@immutable
class PolozkaKatalogu {
  const PolozkaKatalogu({
    required this.nazev,
    required this.porce,
    required this.jednotka,
    this.gramyPorce,
    this.sacharidy,
    this.kcal,
    this.bilkoviny,
    this.tuky,
    this.vlaknina,
  });

  final String nazev;
  final double porce;
  final String jednotka;
  final double? gramyPorce;
  final double? sacharidy;
  final double? kcal;
  final double? bilkoviny;
  final double? tuky;
  final double? vlaknina;

  /// Položka ve formátu v1 (pro odeslání na server). `null` = nevím.
  Map<String, Object?> doJson() => <String, Object?>{
        'name': nazev,
        'portion': porce,
        'unit': jednotka,
        'portion_grams': gramyPorce,
        'carbs_g': sacharidy,
        'kcal': kcal,
        'protein_g': bilkoviny,
        'fat_g': tuky,
        'fiber_g': vlaknina,
      };

  /// Gramy porce pro kontrolu (`G` z FORMAT §3.4): udané gramy, u g porce,
  /// u ml porce × 1,5; u ks/porce bez gramů `null` (nevíme).
  double? get gramyProKontrolu {
    if (gramyPorce != null) return gramyPorce;
    if (jednotka == 'g') return porce;
    if (jednotka == 'ml') return porce * kHustotaMlMax;
    return null;
  }
}

// ─── název ───────────────────────────────────────────────────────────────

/// Zakázané „neviditelné" znaky: řídicí (Cc), formátovací (Cf — zero-width,
/// bidi, BOM…), osamělé náhradní (Cs) a soukromé (Co). Zrcadlo serveru
/// (`unicodedata.category` ∈ Cc/Cf/Cs/Co/Cn), bez Cn (viz hlavička).
bool jeZakazanyZnak(int cp) {
  if (cp <= 0x1F || (cp >= 0x7F && cp <= 0x9F)) return true; // Cc
  if (cp >= 0xD800 && cp <= 0xDFFF) return true; // Cs (osamělý)
  if ((cp >= 0xE000 && cp <= 0xF8FF) ||
      (cp >= 0xF0000 && cp <= 0xFFFFD) ||
      (cp >= 0x100000 && cp <= 0x10FFFD)) {
    return true; // Co
  }
  const cf = <List<int>>[
    [0x00AD, 0x00AD],
    [0x0600, 0x0605],
    [0x061C, 0x061C],
    [0x06DD, 0x06DD],
    [0x070F, 0x070F],
    [0x0890, 0x0891],
    [0x08E2, 0x08E2],
    [0x180E, 0x180E],
    [0x200B, 0x200F],
    [0x202A, 0x202E],
    [0x2060, 0x2064],
    [0x2066, 0x206F],
    [0xFEFF, 0xFEFF],
    [0xFFF9, 0xFFFB],
    [0x110BD, 0x110BD],
    [0x110CD, 0x110CD],
    [0x13430, 0x1343F],
    [0x1BCA0, 0x1BCA3],
    [0x1D173, 0x1D17A],
    [0xE0001, 0xE0001],
    [0xE0020, 0xE007F],
  ];
  for (final r in cf) {
    if (cp >= r[0] && cp <= r[1]) return true;
  }
  return false;
}

/// Ořez + sloučení mezer; odmítne řídicí znaky, HTML a odkazy.
({String? nazev, ChybaPolozky? chyba}) vycistitNazev(Object? raw) {
  if (raw is! String) {
    return (nazev: null, chyba: const ChybaPolozky('name_invalid', pole: 'name'));
  }
  // Osamělé náhradní znaky (lone surrogates) by `runes` tiše změnil na
  // U+FFFD ⇒ procházíme vlastní [_kodoveBody].
  for (final cp in _kodoveBody(raw)) {
    if (jeZakazanyZnak(cp)) {
      return (
        nazev: null,
        chyba: const ChybaPolozky('name_forbidden_chars', pole: 'name'),
      );
    }
  }
  final text = raw.replaceAll(_mezery, ' ').trim();
  final delka = text.runes.length;
  if (delka < kNazevMin || delka > kNazevMax) {
    return (nazev: null, chyba: const ChybaPolozky('name_length', pole: 'name'));
  }
  if (text.contains('<') || text.contains('>') || _entita.hasMatch(text)) {
    return (
      nazev: null,
      chyba: const ChybaPolozky('name_forbidden_chars', pole: 'name'),
    );
  }
  if (_url.hasMatch(text)) {
    return (
      nazev: null,
      chyba: const ChybaPolozky('name_forbidden_chars', pole: 'name'),
    );
  }
  return (nazev: text, chyba: null);
}

/// Kódové body řetězce; OSAMĚLÝ náhradní znak se vrátí jako on sám
/// (`String.runes` by ho tiše změnil na U+FFFD a kontrola by ho minula).
Iterable<int> _kodoveBody(String s) sync* {
  final u = s.codeUnits;
  for (var i = 0; i < u.length; i++) {
    final c = u[i];
    if (c >= 0xD800 && c <= 0xDBFF && i + 1 < u.length) {
      final d = u[i + 1];
      if (d >= 0xDC00 && d <= 0xDFFF) {
        yield 0x10000 + ((c - 0xD800) << 10) + (d - 0xDC00);
        i++;
        continue;
      }
    }
    yield c;
  }
}

/// Klíč duplicity: bez ohledu na velikost písmen a mezery (diakritika se
/// rozlišuje — „Ryze" ≠ „Rýže", stejně jako server).
String klicNazvu(String nazev) =>
    nazev.replaceAll(_mezery, ' ').trim().toLowerCase();

// ─── čísla ───────────────────────────────────────────────────────────────

({double? hodnota, ChybaPolozky? chyba}) _cislo(Object? raw, String pole) {
  if (raw == null) return (hodnota: null, chyba: null);
  // ⛔ text „12", true/false ⇒ number_invalid (JSON bool není num v Dartu).
  if (raw is! num) {
    return (hodnota: null, chyba: ChybaPolozky('number_invalid', pole: pole));
  }
  final d = raw.toDouble();
  if (d.isNaN || d.isInfinite) {
    return (hodnota: null, chyba: ChybaPolozky('number_invalid', pole: pole));
  }
  return (hodnota: d, chyba: null);
}

/// Meze a vzájemná kontrola čísel (zrcadlo `check_values`). `null` = OK.
ChybaPolozky? zkontrolovatHodnoty({
  required double porce,
  required String jednotka,
  double? gramyPorce,
  double? sacharidy,
  double? kcal,
  double? bilkoviny,
  double? tuky,
  double? vlaknina,
}) {
  if (!kJednotky.contains(jednotka)) {
    return const ChybaPolozky('unit_invalid', pole: 'unit');
  }
  if (porce < kPorceMin || porce > kPorceMax) {
    return const ChybaPolozky('out_of_range', pole: 'portion');
  }
  if (gramyPorce != null && !(gramyPorce > 0 && gramyPorce <= kGramyPorceMax)) {
    return const ChybaPolozky('out_of_range', pole: 'portion_grams');
  }
  final makra = <String, double?>{
    'carbs_g': sacharidy,
    'protein_g': bilkoviny,
    'fat_g': tuky,
    'fiber_g': vlaknina,
  };
  for (final e in makra.entries) {
    final v = e.value;
    if (v != null && !(v >= 0 && v <= kMakroMax)) {
      return ChybaPolozky('out_of_range', pole: e.key);
    }
  }
  if (kcal != null && !(kcal >= 0 && kcal <= kKcalMax)) {
    return const ChybaPolozky('out_of_range', pole: 'kcal');
  }
  if (jednotka == 'g' && gramyPorce != null) {
    final tol = porce * (kTolerance - 1) > 0.01 ? porce * (kTolerance - 1) : 0.01;
    if ((gramyPorce - porce).abs() > tol) {
      return const ChybaPolozky('portion_grams_mismatch', pole: 'portion_grams');
    }
  }
  final double? g;
  if (gramyPorce != null) {
    g = gramyPorce;
  } else if (jednotka == 'g') {
    g = porce;
  } else if (jednotka == 'ml') {
    g = porce * kHustotaMlMax;
  } else {
    g = null;
  }
  if (g != null) {
    for (final e in makra.entries) {
      final v = e.value;
      if (v != null && v > g) {
        return ChybaPolozky('exceeds_portion_grams', pole: e.key);
      }
    }
    final soucet = (sacharidy ?? 0) + (bilkoviny ?? 0) + (tuky ?? 0);
    if (soucet > g * kTolerance) {
      return const ChybaPolozky('macros_exceed_portion');
    }
  }
  return null;
}

/// Zvaliduje jednu položku ze souboru (zrcadlo `validate_item`).
({PolozkaKatalogu? polozka, ChybaPolozky? chyba}) overitPolozku(Object? raw) {
  if (raw is! Map) {
    return (polozka: null, chyba: const ChybaPolozky('item_invalid'));
  }
  final nezname = raw.keys
      .map((k) => '$k')
      .where((k) => !_klicePovinne.contains(k) && !_kliceVolitelne.contains(k))
      .toList()
    ..sort();
  if (nezname.isNotEmpty) {
    final k = nezname.first;
    return (
      polozka: null,
      chyba: ChybaPolozky(
        'unknown_field',
        pole: k.length > 40 ? k.substring(0, 40) : k,
      ),
    );
  }
  for (final k in _klicePovinne) {
    if (raw[k] == null) {
      return (polozka: null, chyba: ChybaPolozky('missing_field', pole: k));
    }
  }
  final n = vycistitNazev(raw['name']);
  if (n.chyba != null) return (polozka: null, chyba: n.chyba);

  final jednotkaRaw = raw['unit'];
  if (jednotkaRaw is! String) {
    return (polozka: null, chyba: const ChybaPolozky('unit_invalid', pole: 'unit'));
  }
  final jednotka = jednotkaRaw.trim().toLowerCase();

  final cisla = <String, double?>{};
  for (final pole in ['portion', ..._kliceVolitelne]) {
    final c = _cislo(raw[pole], pole);
    if (c.chyba != null) return (polozka: null, chyba: c.chyba);
    cisla[pole] = c.hodnota;
  }
  final porce = cisla['portion']!;
  final chyba = zkontrolovatHodnoty(
    porce: porce,
    jednotka: jednotka,
    gramyPorce: cisla['portion_grams'],
    sacharidy: cisla['carbs_g'],
    kcal: cisla['kcal'],
    bilkoviny: cisla['protein_g'],
    tuky: cisla['fat_g'],
    vlaknina: cisla['fiber_g'],
  );
  if (chyba != null) return (polozka: null, chyba: chyba);
  return (
    polozka: PolozkaKatalogu(
      nazev: n.nazev!,
      porce: porce,
      jednotka: jednotka,
      gramyPorce: cisla['portion_grams'],
      sacharidy: cisla['carbs_g'],
      kcal: cisla['kcal'],
      bilkoviny: cisla['protein_g'],
      tuky: cisla['fat_g'],
      vlaknina: cisla['fiber_g'],
    ),
    chyba: null,
  );
}

/// Obálka souboru (zrcadlo `validate_envelope`). Vrací syrový seznam
/// položek, jinak hodí [ChybaSouboruKatalogu].
List<Object?> overitObalku(Object? doc) {
  if (doc is! Map) throw const ChybaSouboruKatalogu('format_invalid');
  final nezname = doc.keys
      .map((k) => '$k')
      .where((k) => !_kliceObalky.contains(k))
      .toList()
    ..sort();
  if (nezname.isNotEmpty) {
    throw ChybaSouboruKatalogu('unknown_field', detail: nezname.first);
  }
  if (doc['format'] != kFormatKatalogu) {
    throw const ChybaSouboruKatalogu('format_invalid', detail: 'format');
  }
  final verze = doc['version'];
  // `1.0` je v JSONu taky 1 (server: `1.0 == 1`); `true`/`"1"` ne.
  if (verze is! num || verze != kVerzeKatalogu) {
    throw const ChybaSouboruKatalogu('version_unsupported');
  }
  final exportovano = doc['exported_at'];
  if (exportovano != null &&
      (exportovano is! String || exportovano.length > 40)) {
    throw const ChybaSouboruKatalogu('format_invalid', detail: 'exported_at');
  }
  final polozky = doc['items'];
  if (polozky is! List) {
    throw const ChybaSouboruKatalogu('format_invalid', detail: 'items');
  }
  if (polozky.length > kMaxPolozek) {
    throw ChybaSouboruKatalogu('too_many_items', detail: '${polozky.length}');
  }
  return polozky;
}

/// Bajty souboru → dekódovaný JSON. ⛔ Nic se nespouští; jen `jsonDecode`.
/// Hodí [ChybaSouboruKatalogu] (`payload_too_large`, `json_invalid`).
Object? nacistJson(List<int> bajty) {
  if (bajty.length > kMaxBajtu) {
    throw ChybaSouboruKatalogu('payload_too_large', detail: '${bajty.length}');
  }
  final String text;
  try {
    text = utf8.decode(bajty);
  } on FormatException {
    throw const ChybaSouboruKatalogu('json_invalid', detail: 'utf8');
  }
  return nacistJsonText(text);
}

/// Text (např. vložený ze schránky) → JSON. Odstraní BOM a vytáhne JSON
/// z odpovědi chatu (U4-K, 11. 10. 2026):
/// 1. je-li v textu blok kódu ```json … ``` / ``` … ```, vezme se
///    (text před ním i za ním se ignoruje). ⭐ U15 / B9 B (majitel 19. 10.
///    2026): VÍC bloků = nejspíš vložená celá konverzace ⇒ odmítnout
///    (`multiple_code_blocks`, „Vložte jen odpověď AI…"), ⛔ ne tiše vzít
///    první. [povolitViceBloku] = původní chování (jen výstup asistenta),
/// 2. jinak, když text nezačíná `{` / `[`, se vezme úsek od prvního `{` / `[`
///    po poslední odpovídající `}` / `]` (věta před / za JSONem).
/// ⛔ Nic víc se „neopravuje" — výsledek jde do `jsonDecode` a pak do STEJNÉ
/// přísné validace (obálka, položky); nejde-li přečíst ⇒ `json_invalid`.
Object? nacistJsonText(String text, {bool povolitViceBloku = false}) {
  if (utf8.encode(text).length > kMaxBajtu) {
    throw const ChybaSouboruKatalogu('payload_too_large');
  }
  if (!povolitViceBloku && pocetBlokuKodu(text) > 1) {
    throw const ChybaSouboruKatalogu('multiple_code_blocks');
  }
  try {
    return jsonDecode(vytahnoutJsonZTextu(text));
  } on FormatException {
    throw const ChybaSouboruKatalogu('json_invalid');
  }
}

/// Blok kódu: ``` + volitelný jazyk (`json`) + obsah až po nejbližší ```.
final RegExp _blokKodu = RegExp(r'```[A-Za-z0-9_-]*[^\S\n]*\n?([\s\S]*?)```');

/// Počet uzavřených bloků kódu ``` … ``` v textu (U15 / B9 B).
int pocetBlokuKodu(String text) => _blokKodu.allMatches(text.trim()).length;

/// Vytáhne z textu (odpověď chatu) kandidáta na JSON — viz [nacistJsonText].
/// ⛔ Jen ořez obalu; obsah se nemění.
String vytahnoutJsonZTextu(String text) {
  var t = text.trim();
  if (t.startsWith('﻿')) t = t.substring(1).trim();
  final m = _blokKodu.firstMatch(t);
  if (m != null) return m.group(1)!.trim();
  if (t.startsWith('{') || t.startsWith('[')) return t;
  final zacatek = t.indexOf(RegExp(r'[{\[]'));
  if (zacatek < 0) return t;
  final konec = t.lastIndexOf(t[zacatek] == '{' ? '}' : ']');
  if (konec <= zacatek) return t;
  return t.substring(zacatek, konec + 1);
}

// ─── žlutá varování (jen telefon, neblokují) ──────────────────────────────

/// Kódy varování: `makra_nad_gramy`, `sacharidy_skoro_cela_porce`,
/// `kcal_nesedi`, `ks_bez_gramu`, `chybi_sacharidy`, `odhad_ai`
/// (+ `zdroj_ai` z [sestavitNahled] u návrhu AI asistenta, U5-2).
List<String> varovaniPolozky(PolozkaKatalogu p) {
  final vysledek = <String>[];
  // U4-K (11. 10. 2026): prompt žádá AI, ať k odhadnutým hodnotám připíše
  // „(odhad)" ⇒ žluté upozornění „ověřte podle obalu" (⛔ neblokuje).
  if (jeOdhadAi(p.nazev)) vysledek.add('odhad_ai');
  final g = p.gramyPorce ??
      (p.jednotka == 'g' ? p.porce : (p.jednotka == 'ml' ? p.porce : null));
  if (g != null) {
    final vse = (p.sacharidy ?? 0) +
        (p.bilkoviny ?? 0) +
        (p.tuky ?? 0) +
        (p.vlaknina ?? 0);
    if (vse > g) {
      vysledek.add('makra_nad_gramy');
    } else if (p.sacharidy != null && p.sacharidy! > g * 0.9) {
      vysledek.add('sacharidy_skoro_cela_porce');
    }
  }
  if (p.kcal != null &&
      p.sacharidy != null &&
      p.bilkoviny != null &&
      p.tuky != null) {
    final ocekavano = 4 * p.sacharidy! +
        4 * p.bilkoviny! +
        9 * p.tuky! +
        2 * (p.vlaknina ?? 0);
    final tolerance = ocekavano * 0.25 > 20 ? ocekavano * 0.25 : 20;
    if ((p.kcal! - ocekavano).abs() > tolerance) vysledek.add('kcal_nesedi');
  }
  if ((p.jednotka == 'ks' || p.jednotka == 'porce') && p.gramyPorce == null) {
    vysledek.add('ks_bez_gramu');
  }
  if (p.sacharidy == null) vysledek.add('chybi_sacharidy');
  return vysledek;
}

/// Značka odhadu AI na konci názvu: „… (odhad)" (bez ohledu na velikost
/// písmen a mezery v závorce).
final RegExp _znackaOdhadu = RegExp(r'\(\s*odhad\s*\)$', caseSensitive: false);

/// Je název položky označený jako odhad AI („Guláš (odhad)")? (U4-K)
bool jeOdhadAi(String nazev) => _znackaOdhadu.hasMatch(nazev.trim());

// ─── náhled importu ──────────────────────────────────────────────────────

/// Stav řádku náhledu.
enum StavRadku {
  /// Nová položka — výchozí ZAŠKRTNUTÁ.
  nova,

  /// Název už v katalogu je — výchozí NEZAŠKRTNUTÁ; zaškrtnutí = „doplnit
  /// prázdná pole" (`fill_empty`).
  duplicita,

  /// Odmítnutá (neplatná / duplicita v souboru) — nejde zaškrtnout.
  odmitnuta,
}

/// Jeden řádek náhledu (= jedna položka souboru, [index] od 0).
@immutable
class RadekNahledu {
  const RadekNahledu({
    required this.index,
    required this.stav,
    this.nazevZeSouboru,
    this.polozka,
    this.chyba,
    this.varovani = const [],
    this.existujiciNazev,
  });

  final int index;
  final StavRadku stav;

  /// Surový název (k zobrazení i u odmítnuté položky; ⛔ nikdy jako HTML).
  final String? nazevZeSouboru;
  final PolozkaKatalogu? polozka;
  final ChybaPolozky? chyba;
  final List<String> varovani;

  /// U duplicity: název existující položky v katalogu.
  final String? existujiciNazev;

  bool get vychoziVybrano => stav == StavRadku.nova;
  bool get lzeVybrat => stav != StavRadku.odmitnuta;
}

/// Sestaví náhled: validace každé položky, duplicity podle názvu proti
/// [existujiciNazvy] (aktivní jídla v telefonu) a proti dřívějším položkám
/// souboru, varování. Hodí [ChybaSouboruKatalogu] u chyby celého souboru.
///
/// [nesynchronizovaneNazvy] = jídla, která server ještě nezná (bez
/// `serverId`). Duplicitu s nimi ⛔ nejde „doplnit" (server by založil druhé
/// jídlo téhož jména) ⇒ odmítnuto s důvodem `duplicate_unsynced`.
///
/// ⭐ U5-2 [zdrojAi] (návrh AI asistenta, návrh U5 §3.3): každá platná
/// položka dostane varování `zdroj_ai` a duplicita s katalogem se jen
/// PŘESKOČÍ (`duplicate_existing`, nejde zaškrtnout) — „doplnit prázdná
/// pole" by do existující položky tiše přidalo hodnoty AI bez štítku.
List<RadekNahledu> sestavitNahled(
  Object? doc, {
  required Iterable<String> existujiciNazvy,
  Iterable<String> nesynchronizovaneNazvy = const [],
  bool zdrojAi = false,
}) {
  final polozky = overitObalku(doc);
  final existujici = <String, String>{};
  for (final n in existujiciNazvy) {
    existujici.putIfAbsent(klicNazvu(n), () => n);
  }
  final nesynchronizovane = nesynchronizovaneNazvy.map(klicNazvu).toSet();
  final videne = <String, int>{};
  final radky = <RadekNahledu>[];
  for (var i = 0; i < polozky.length; i++) {
    final raw = polozky[i];
    final surovyNazev = raw is Map && raw['name'] is String
        ? _zkratit(raw['name'] as String)
        : null;
    final v = overitPolozku(raw);
    if (v.chyba != null) {
      radky.add(
        RadekNahledu(
          index: i,
          stav: StavRadku.odmitnuta,
          nazevZeSouboru: surovyNazev,
          chyba: v.chyba,
        ),
      );
      continue;
    }
    final p = v.polozka!;
    final k = klicNazvu(p.nazev);
    if (videne.containsKey(k)) {
      radky.add(
        RadekNahledu(
          index: i,
          stav: StavRadku.odmitnuta,
          nazevZeSouboru: p.nazev,
          polozka: p,
          chyba: ChybaPolozky('duplicate_in_file', pole: '${videne[k]! + 1}'),
        ),
      );
      continue;
    }
    videne[k] = i;
    if (nesynchronizovane.contains(k)) {
      radky.add(
        RadekNahledu(
          index: i,
          stav: StavRadku.odmitnuta,
          nazevZeSouboru: p.nazev,
          polozka: p,
          chyba: const ChybaPolozky('duplicate_unsynced'),
          existujiciNazev: existujici[k],
        ),
      );
      continue;
    }
    final dup = existujici[k];
    if (zdrojAi && dup != null) {
      radky.add(
        RadekNahledu(
          index: i,
          stav: StavRadku.odmitnuta,
          nazevZeSouboru: p.nazev,
          polozka: p,
          chyba: const ChybaPolozky('duplicate_existing'),
          existujiciNazev: dup,
        ),
      );
      continue;
    }
    radky.add(
      RadekNahledu(
        index: i,
        stav: dup == null ? StavRadku.nova : StavRadku.duplicita,
        nazevZeSouboru: p.nazev,
        polozka: p,
        varovani: [
          if (zdrojAi) 'zdroj_ai',
          ...varovaniPolozky(p),
        ],
        existujiciNazev: dup,
      ),
    );
  }
  return radky;
}

String _zkratit(String s) {
  final r = s.runes.toList();
  final kratky = r.length > kNazevMax ? r.sublist(0, kNazevMax) : r;
  // Řídicí znaky se v náhledu nezobrazí (nahrazeny mezerou).
  return String.fromCharCodes(
    kratky.map((c) => jeZakazanyZnak(c) ? 0x20 : c),
  ).trim();
}

/// Požadavek na server z vybraných řádků: nový soubor v1 jen s VYBRANÝMI
/// položkami (už vyčištěnými) + indexy duplicit k doplnění (v NOVÉM souboru)
/// + mapa nový index → původní index souboru.
({Map<String, Object?> soubor, List<int> doplnit, List<int> puvodniIndexy})
    pozadavekImportu(List<RadekNahledu> radky, Set<int> vybrane) {
  final polozky = <Map<String, Object?>>[];
  final doplnit = <int>[];
  final puvodni = <int>[];
  for (final r in radky) {
    if (!r.lzeVybrat || !vybrane.contains(r.index) || r.polozka == null) {
      continue;
    }
    if (r.stav == StavRadku.duplicita) doplnit.add(polozky.length);
    puvodni.add(r.index);
    polozky.add(r.polozka!.doJson());
  }
  return (
    soubor: <String, Object?>{
      'format': kFormatKatalogu,
      'version': kVerzeKatalogu,
      'items': polozky,
    },
    doplnit: doplnit,
    puvodniIndexy: puvodni,
  );
}

// ─── výsledek serveru ────────────────────────────────────────────────────

/// Jeden řádek výsledku importu (`items[]` odpovědi serveru).
@immutable
class VysledekPolozky {
  const VysledekPolozky({
    required this.index,
    required this.stav,
    this.nazev,
    this.kodDuvodu,
    this.duvod,
    this.pole,
    this.doplnenaPole = const [],
    this.mealId,
  });

  factory VysledekPolozky.zeServeru(Map<String, dynamic> m) => VysledekPolozky(
        index: (m['index'] as num?)?.toInt() ?? -1,
        stav: m['status'] is String ? m['status'] as String : 'rejected',
        nazev: m['name'] is String ? m['name'] as String : null,
        kodDuvodu: m['reason_code'] is String ? m['reason_code'] as String : null,
        duvod: m['reason'] is String ? m['reason'] as String : null,
        pole: m['field'] is String ? m['field'] as String : null,
        doplnenaPole: m['filled_fields'] is List
            ? (m['filled_fields'] as List).whereType<String>().toList()
            : const [],
        // ⭐ U8-1 (16. 10. 2026): serverové id položky (`meal_id` v
        // `MealImportItemResult`) — záznam jídla z AI se na ni naváže.
        mealId: (m['meal_id'] is num) ? (m['meal_id'] as num).toInt() : null,
      );

  final int index;

  /// `created` · `filled` · `skipped_duplicate` · `rejected` (+ telefonní
  /// `not_selected` = uživatel nezaškrtl, `rejected_local` = odmítl telefon).
  final String stav;
  final String? nazev;
  final String? kodDuvodu;
  final String? duvod;
  final String? pole;
  final List<String> doplnenaPole;

  /// Serverové id položky katalogu (`null` = server ho neposlal).
  final int? mealId;
}

/// ⭐ DK11: souhrn PO POLOŽKÁCH přes CELÝ původní soubor — každá položka má
/// právě jeden řádek (vytvořeno / doplněno / přeskočeno / odmítnuto), i ta,
/// kterou telefon odmítl nebo uživatel nezaškrtl. Nic nezmizí potichu.
List<VysledekPolozky> souhrnImportu({
  required List<RadekNahledu> radky,
  required List<int> puvodniIndexy,
  required List<VysledekPolozky> zeServeru,
}) {
  final podlePuvodniho = <int, VysledekPolozky>{};
  for (final v in zeServeru) {
    if (v.index < 0 || v.index >= puvodniIndexy.length) continue;
    final puvodni = puvodniIndexy[v.index];
    podlePuvodniho[puvodni] = VysledekPolozky(
      index: puvodni,
      stav: v.stav,
      nazev: v.nazev,
      kodDuvodu: v.kodDuvodu,
      duvod: v.duvod,
      pole: v.pole,
      doplnenaPole: v.doplnenaPole,
    );
  }
  final vysledek = <VysledekPolozky>[];
  for (final r in radky) {
    final zeSite = podlePuvodniho[r.index];
    if (zeSite != null) {
      vysledek.add(zeSite);
    } else if (r.stav == StavRadku.odmitnuta) {
      vysledek.add(
        VysledekPolozky(
          index: r.index,
          stav: 'rejected_local',
          nazev: r.nazevZeSouboru,
          kodDuvodu: r.chyba?.kod,
          pole: r.chyba?.pole,
        ),
      );
    } else if (puvodniIndexy.contains(r.index)) {
      // Odesláno, ale server k ní nevrátil řádek ⇒ ❔ nevíme (⛔ ne „ok").
      vysledek.add(
        VysledekPolozky(
          index: r.index,
          stav: 'unknown',
          nazev: r.nazevZeSouboru,
        ),
      );
    } else {
      vysledek.add(
        VysledekPolozky(
          index: r.index,
          stav: r.stav == StavRadku.duplicita
              ? 'skipped_duplicate'
              : 'not_selected',
          nazev: r.nazevZeSouboru,
          kodDuvodu:
              r.stav == StavRadku.duplicita ? 'duplicate_existing' : null,
        ),
      );
    }
  }
  return vysledek;
}

/// Počty do hlavičky souhrnu.
({int vytvoreno, int doplneno, int preskoceno, int odmitnuto, int nevime})
    poctySouhrnu(List<VysledekPolozky> v) => (
          vytvoreno: v.where((x) => x.stav == 'created').length,
          doplneno: v.where((x) => x.stav == 'filled').length,
          preskoceno: v
              .where(
                (x) =>
                    x.stav == 'skipped_duplicate' || x.stav == 'not_selected',
              )
              .length,
          odmitnuto: v
              .where((x) => x.stav == 'rejected' || x.stav == 'rejected_local')
              .length,
          nevime: v.where((x) => x.stav == 'unknown').length,
        );

/// Název souboru exportu: `glucobite-katalog-YYYY-MM-DD.json` (místní datum).
String nazevSouboruExportu(DateTime ted) {
  String dva(int v) => v.toString().padLeft(2, '0');
  return 'glucobite-katalog-${ted.year}-${dva(ted.month)}-${dva(ted.day)}.json';
}

/// Je to (podle názvu) soubor `.json`? (výběr souboru přijímá jen .json)
bool jeJsonSoubor(String? nazev) =>
    nazev != null && nazev.trim().toLowerCase().endsWith('.json');

// ─── prompt pro AI (T1-34) ───────────────────────────────────────────────

/// ⭐ Text „Zkopírovat prompt". Česky (formát, jednotky a názvy jsou české);
/// ⛔ ZÁMĚRNĚ není v ARB: obsahuje JSON se složenými závorkami, které ARB
/// bere jako zástupné symboly. Pravidla = `FORMAT-KATALOG-JSON.md` §2–3.
/// U4-K (majitel 11. 10. 2026): odpověď jako blok ```json (tlačítko
/// kopírovat v chatu); neověřitelné jídlo AI ODHADNE a označí „ (odhad)"
/// v názvu ⇒ v náhledu žluté varování `odhad_ai` (⛔ žádný nový klíč).
const String kPromptProAi = '''
Vytvoř JSON soubor pro import katalogu jídel do aplikace GlucoBite (diabetes 1. typu — podle sacharidů se počítá dávka inzulínu, proto musí být hodnoty pravdivé).

VÝSTUP: odpověz JEN jedním blokem kódu ```json … ``` (aby šel zkopírovat jedním tlačítkem). Uvnitř bloku jen čistý JSON — žádné komentáře ani jiný text; mimo blok nic nepiš. JSON musí být přesně v tomto tvaru (formát verze 1):
{"format":"glucobite-meal-catalog","version":1,"items":[ … položky … ]}

KAŽDÁ POLOŽKA má přesně tyto klíče (žádné jiné):
- "name": název česky, 2–120 znaků (včetně případného " (odhad)"), bez odkazů, bez HTML, bez emoji
- "portion": velikost porce (číslo, 0,01–2000)
- "unit": jen "g", "ml", "ks" nebo "porce"
- "portion_grams": kolik gramů ta porce váží (hlavně u "ks" a "porce"), jinak null
- "carbs_g": sacharidy v gramech NA TU PORCI
- "kcal": energie v kcal NA TU PORCI
- "protein_g": bílkoviny v gramech NA TU PORCI
- "fat_g": tuky v gramech NA TU PORCI
- "fiber_g": vláknina v gramech NA TU PORCI

PRAVIDLA:
1. Všechny hodnoty jsou NA JEDNU PORCI "portion" × "unit". Příklad: "portion": 100, "unit": "g", "carbs_g": 28 znamená 28 g sacharidů ve 100 g.
2. Hodnoty přednostně ověř ve spolehlivých zdrojích (etiketa výrobku, oficiální databáze nutričních hodnot). NIC NEVYMÝŠLEJ naslepo.
3. Když jídlo ověřit nejde (domácí jídlo, neznámý výrobek), ODHADNI typickou porci a typické hodnoty podle podobných jídel — a k názvu TAKOVÉ položky na konec připiš " (odhad)", např. "Guláš domácí (odhad)". Značka " (odhad)" patří ke KAŽDÉ položce, jejíž hodnoty nejsou z etikety ani z oficiální databáze. Odhad zaokrouhli (sacharidy na celé gramy), nepředstírej přesnost, kterou nemáš.
4. Když hodnotu nejde ani rozumně odhadnout, napiš null — NIKDY 0. Nula znamená „opravdu nula" (voda, káva bez cukru).
5. Sacharidy uváděj BEZ vlákniny (evropské značení). Pokud zdroj uvádí sacharidy včetně vlákniny (např. americká USDA), vlákninu odečti, nebo napiš null.
6. Čísla piš jako čísla s desetinnou tečkou (24.5), ne jako text ("24,5" je špatně).
7. Sacharidy, bílkoviny, tuky ani vláknina nesmí být víc, než kolik váží celá porce.
8. Nejvýš 500 položek, každý název jen jednou. Žádné další klíče ani poznámky do JSONu nepřidávej (položka s jiným klíčem se neimportuje).

UKÁZKA:
```json
{"format":"glucobite-meal-catalog","version":1,"items":[
{"name":"Rohlík","portion":1,"unit":"ks","portion_grams":43,"carbs_g":24.5,"kcal":125,"protein_g":4.0,"fat_g":1.3,"fiber_g":1.2},
{"name":"Rýže vařená","portion":100,"unit":"g","portion_grams":null,"carbs_g":28.0,"kcal":130,"protein_g":2.7,"fat_g":0.3,"fiber_g":0.4},
{"name":"Jablko (odhad)","portion":1,"unit":"ks","portion_grams":null,"carbs_g":19,"kcal":80,"protein_g":null,"fat_g":null,"fiber_g":3.5}
]}
```

MOJE JÍDLA (doplň hodnoty podle pravidel výše):
-
''';
