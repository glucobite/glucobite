import 'dart:convert';

import 'package:flutter/foundation.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart'
    show kPoleShodyKatalogu;
import 'package:mobile/core/ai/asistent/sse_parser.dart';
import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart';

// ════════════════════════════════════════════════════════════════════════
// 🤖 U5-6 (12. 10. 2026): události streamu Responses API → výsledek
// asistenta → dokument formátu v1 pro náhled importu.
//
// ⛔ Nic se tu neukládá. Dokument jde do `MealCatalogImportPage(zdroj:
//    ZdrojImportu.ai, pocatecniDokument: …)` ⇒ STEJNÁ přísná validace
//    (`sestavitNahled`) ⇒ člověk potvrdí ⇒ teprve import.
// ════════════════════════════════════════════════════════════════════════

/// Návrh položek od AI — připravený pro náhled importu.
@immutable
class AsistentNavrh {
  const AsistentNavrh({
    required this.dokument,
    required this.pocetCelkem,
    required this.pocetPlatnych,
    this.poznamka,
  });

  /// Obálka formátu v1 (`format`, `version`, `items`) — max 50 položek.
  /// ⛔ Ne „opravená": položky přesně, jak je model poslal.
  final Map<String, Object?> dokument;

  /// Kolik položek model navrhl (může být víc než 50).
  final int pocetCelkem;

  /// Kolik z ZOBRAZENÝCH položek prošlo validací formátu v1 (zbytek náhled
  /// ukáže červeně s důvodem — DK11).
  final int pocetPlatnych;

  /// Poznámka modelu (zdroj / nejistota) — zobrazit jako PROSTÝ text.
  final String? poznamka;

  int get pocetZobrazeno => (dokument['items']! as List).length;

  /// „AI navrhla N položek, zobrazeno prvních 50" (DK11).
  bool get oriznuto => pocetCelkem > pocetZobrazeno;
}

/// Výsledek jednoho dotazu na asistenta.
@immutable
class AsistentOdpoved {
  const AsistentOdpoved({
    required this.model,
    this.navrh,
    this.text = '',
    this.webSearchPouzit = false,
    this.webSearchNedostupny = false,
    this.requestId,
    this.shodaKatalogu,
  });

  /// Položky k náhledu, nebo `null` (model se jen doptal / odpověděl textem).
  final AsistentNavrh? navrh;

  /// 🔎 U8-3: název jídla z katalogu, který podle AI odpovídá popisu
  /// (pole `shoda_s_katalogem`). ⛔ Neověřené — appka ho musí najít
  /// v katalogu sama (`overitShoduKatalogu`). `null` = žádná shoda.
  final String? shodaKatalogu;

  /// Text asistenta (otázka, vysvětlení) — prostý text, ⛔ nelogovat.
  final String text;
  final String model;
  final bool webSearchPouzit;

  /// Hledání na webu účet / model nedovolil ⇒ štítek „hodnoty jsou z paměti
  /// modelu, ověřte je podle obalu" (`u5WebSearchUnavailable`).
  final bool webSearchNedostupny;
  final String? requestId;

  @override
  String toString() => 'AsistentOdpoved(navrh: ${navrh?.pocetCelkem}, '
      'text: ${text.isNotEmpty})';
}

/// Rozpracované volání funkce ve streamu.
class _Volani {
  _Volani(this.jmeno);

  String? jmeno;
  final StringBuffer delty = StringBuffer();
  String? hotoveArgumenty;

  String get argumenty => hotoveArgumenty ?? delty.toString();
}

/// Konec streamu podle události.
enum KonecStreamu { probiha, hotovo, nedokonceno, selhalo }

/// 🤖 Stav jedné streamované odpovědi (návrh §2.5). Úspěch ⭐ JEN po
/// `response.completed`.
class StavOdpovedi {
  final StringBuffer _text = StringBuffer();
  final Map<String, _Volani> _volani = <String, _Volani>{};
  final List<String> _poradi = <String>[];
  KonecStreamu konec = KonecStreamu.probiha;

  /// Kód chyby z `response.failed` / `error` / důvod `response.incomplete`.
  String? kodChyby;
  bool webSearchPouzit = false;

  String get text => _text.toString();

  void _zapsatVolani(String klic, String? jmeno) {
    final v = _volani[klic];
    if (v == null) {
      _volani[klic] = _Volani(jmeno);
      _poradi.add(klic);
    } else if (jmeno != null) {
      v.jmeno = jmeno;
    }
  }

  _Volani? _najit(Map<dynamic, dynamic> j) {
    final id = j['item_id'];
    if (id is String && _volani.containsKey(id)) return _volani[id];
    final idx = j['output_index'];
    if (idx != null && _volani.containsKey('#$idx')) return _volani['#$idx'];
    if (id is String) {
      _zapsatVolani(id, null);
      return _volani[id];
    }
    return null;
  }

  static String? _kodZ(Object? e) {
    if (e is Map) {
      final k = e['code'] ?? e['type'];
      if (k is String) return SiwcLog.bezpecnyKod(k);
    }
    if (e is String) return SiwcLog.bezpecnyKod(e);
    return null;
  }

  /// Zpracuje jednu událost. Vrací `true`, když stream skončil (terminální
  /// událost). Neznámé / nečitelné události se přeskočí.
  bool zpracovat(SseUdalost u, {void Function(String text)? priTextu}) {
    final Object? j;
    try {
      j = jsonDecode(u.data);
    } catch (_) {
      return false;
    }
    if (j is! Map) return false;
    final typ = j['type'] is String ? j['type'] as String : u.event;
    switch (typ) {
      // 📸 U6-5: odmítnutí modelu (např. nečitelná / nevhodná fotka) se
      // ukáže jako text odpovědi (DK11 — ⛔ ne „prázdný výsledek").
      case 'response.output_text.delta':
      case 'response.refusal.delta':
        final textDelta = j['delta'];
        if (textDelta is String) {
          _text.write(textDelta);
          priTextu?.call(_text.toString());
        }
      case 'response.output_item.added':
      case 'response.output_item.done':
        final item = j['item'];
        if (item is Map) {
          final t = item['type'];
          if (t == 'function_call') {
            final id = item['id'];
            final klic = id is String ? id : '#${j['output_index']}';
            final jmeno = item['name'] is String ? item['name'] as String : null;
            // Index i id (delty mohou nést kterékoli).
            _zapsatVolani(klic, jmeno);
            if (id is String && j['output_index'] != null) {
              _volani['#${j['output_index']}'] = _volani[klic]!;
            }
            final a = item['arguments'];
            if (typ == 'response.output_item.done' && a is String) {
              _volani[klic]!.hotoveArgumenty = a;
            }
          } else if (t == 'web_search_call') {
            webSearchPouzit = true;
          }
        }
      case 'response.function_call_arguments.delta':
        final argDelta = j['delta'];
        if (argDelta is String) _najit(j)?.delty.write(argDelta);
      case 'response.function_call_arguments.done':
        final hotove = j['arguments'];
        if (hotove is String) _najit(j)?.hotoveArgumenty = hotove;
      case 'response.completed':
        _doplnitZOdpovedi(j['response']);
        konec = KonecStreamu.hotovo;
        return true;
      case 'response.incomplete':
        final neuplna = j['response'];
        final detail = neuplna is Map ? neuplna['incomplete_details'] : null;
        kodChyby = detail is Map ? _kodZ(detail['reason']) : null;
        konec = KonecStreamu.nedokonceno;
        return true;
      case 'response.failed':
        final selhala = j['response'];
        kodChyby = (selhala is Map ? _kodZ(selhala['error']) : null) ??
            'unknown_error';
        konec = KonecStreamu.selhalo;
        return true;
      case 'error':
        kodChyby = _kodZ(j['error']) ?? _kodZ(j['code']) ?? 'unknown_error';
        konec = KonecStreamu.selhalo;
        return true;
      default:
        break;
    }
    return false;
  }

  /// Záloha: když delty chyběly, vezmi výstup z `response.completed`.
  void _doplnitZOdpovedi(Object? r) {
    if (r is! Map) return;
    final out = r['output'];
    if (out is! List) return;
    final maVolani = _volani.values.any((v) => v.argumenty.isNotEmpty);
    final maText = _text.isNotEmpty;
    for (var i = 0; i < out.length; i++) {
      final item = out[i];
      if (item is! Map) continue;
      final t = item['type'];
      if (t == 'web_search_call') webSearchPouzit = true;
      if (!maVolani && t == 'function_call') {
        final klic = item['id'] is String ? item['id'] as String : '#$i';
        _zapsatVolani(
          klic,
          item['name'] is String ? item['name'] as String : null,
        );
        final a = item['arguments'];
        if (a is String) _volani[klic]!.hotoveArgumenty = a;
      }
      if (!maText && t == 'message') {
        final obsah = item['content'];
        if (obsah is List) {
          for (final c in obsah) {
            if (c is Map && c['type'] == 'output_text' && c['text'] is String) {
              _text.write(c['text'] as String);
            } else if (c is Map &&
                c['type'] == 'refusal' &&
                c['refusal'] is String) {
              _text.write(c['refusal'] as String); // U6-5
            }
          }
        }
      }
    }
  }

  /// Argumenty všech volání `navrhni_polozky` (v pořadí). Funkce může být
  /// pojmenovaná i s namespace (`glucobite.navrhni_polozky`).
  List<String> argumentyNavrhu() {
    final videne = <_Volani>{};
    final vysledek = <String>[];
    for (final k in _poradi) {
      final v = _volani[k]!;
      if (!videne.add(v)) continue;
      final jmeno = v.jmeno ?? '';
      const f = AsistentKonstanty.jmenoFunkce;
      if (jmeno == f || jmeno.endsWith('.$f') || jmeno.endsWith('__$f')) {
        vysledek.add(v.argumenty);
      }
    }
    return vysledek;
  }
}

/// Dokončený stream → odpověď asistenta (návrh §2.4).
///
/// 1. volání `navrhni_polozky`: argumenty `jsonDecode` → `{polozky,
///    poznamka}` → obálka v1 (max 50) → `overitObalku` + `sestavitNahled`
///    (stejná validace jako soubor). Špatný JSON / tvar ⇒
///    [AsistentDuvod.neplatnyVystup] (⛔ nic k uložení).
/// 2. jinak text: když obsahuje JSON katalogu (`vytahnoutJsonZTextu` +
///    `nacistJsonText`), použije se jako návrh; jinak je to odpověď textem
///    (otázka / vysvětlení).
/// 3. nic ⇒ [AsistentDuvod.prazdnyVysledek].
({AsistentNavrh? navrh, String text, String? shoda}) zpracovatVystup(
  StavOdpovedi stav,
) {
  final argumenty = stav.argumentyNavrhu();
  final text = stav.text.trim();
  if (argumenty.isNotEmpty) {
    final polozky = <Object?>[];
    final poznamky = <String>[];
    String? shoda; // 🔎 U8-3
    for (final a in argumenty) {
      final Object? j;
      try {
        j = jsonDecode(a);
      } on FormatException {
        throw const AsistentChyba(
          AsistentDuvod.neplatnyVystup,
          kod: 'json_invalid',
        );
      }
      if (j is! Map || j['polozky'] is! List) {
        throw const AsistentChyba(
          AsistentDuvod.neplatnyVystup,
          kod: 'format_invalid',
        );
      }
      polozky.addAll(j['polozky'] as List);
      final p = j['poznamka'];
      if (p is String && p.trim().isNotEmpty) poznamky.add(p.trim());
      final sh = j[kPoleShodyKatalogu];
      if (shoda == null && sh is String && sh.trim().isNotEmpty) {
        shoda = sh.trim();
      }
    }
    if (polozky.isEmpty) {
      if (text.isNotEmpty || shoda != null) {
        return (navrh: null, text: text, shoda: shoda);
      }
      throw const AsistentChyba(AsistentDuvod.prazdnyVysledek);
    }
    return (
      navrh: _navrhZPolozek(polozky, poznamky.join(' ')),
      text: text,
      shoda: shoda,
    );
  }

  if (text.isEmpty) throw const AsistentChyba(AsistentDuvod.prazdnyVysledek);

  // Záloha: model odpověděl textem s JSONem (jako ruční cesta U4-K).
  final kandidat = vytahnoutJsonZTextu(text);
  if (kandidat.startsWith('{') || kandidat.startsWith('[')) {
    Object? j;
    try {
      // U15 / B9 B: výstup asistenta (ne vložená konverzace) ⇒ původní
      // chování „první blok".
      j = nacistJsonText(text, povolitViceBloku: true);
    } on ChybaSouboruKatalogu {
      j = null; // není to JSON ⇒ obyčejná odpověď textem
    }
    if (j is Map && j['format'] == kFormatKatalogu) {
      try {
        final polozky = overitObalku(j);
        if (polozky.isEmpty) {
          throw const AsistentChyba(AsistentDuvod.prazdnyVysledek);
        }
        return (navrh: _navrhZPolozek(polozky, null), text: '', shoda: null);
      } on ChybaSouboruKatalogu catch (e) {
        throw AsistentChyba(
          AsistentDuvod.neplatnyVystup,
          kod: SiwcLog.bezpecnyKod(e.kod),
        );
      }
    }
    if (j is Map && j['polozky'] is List) {
      final polozky = j['polozky'] as List;
      if (polozky.isEmpty) {
        throw const AsistentChyba(AsistentDuvod.prazdnyVysledek);
      }
      final p = j['poznamka'];
      return (
        navrh: _navrhZPolozek(polozky, p is String ? p.trim() : null),
        text: '',
        shoda: null,
      );
    }
  }
  return (navrh: null, text: text, shoda: null);
}

AsistentNavrh _navrhZPolozek(List<Object?> polozky, String? poznamka) {
  final zobrazit = polozky.length > AsistentKonstanty.maxPolozek
      ? polozky.sublist(0, AsistentKonstanty.maxPolozek)
      : polozky;
  final dokument = <String, Object?>{
    'format': kFormatKatalogu,
    'version': kVerzeKatalogu,
    'items': List<Object?>.of(zobrazit),
  };
  final int platnych;
  try {
    // ⭐ STEJNÁ validace jako soubor (bez katalogu — duplicity řeší až
    // náhled importu s aktuálním katalogem).
    platnych = sestavitNahled(
      dokument,
      existujiciNazvy: const <String>[],
      zdrojAi: true,
    ).where((r) => r.stav != StavRadku.odmitnuta).length;
  } on ChybaSouboruKatalogu catch (e) {
    throw AsistentChyba(
      AsistentDuvod.neplatnyVystup,
      kod: SiwcLog.bezpecnyKod(e.kod),
    );
  }
  final pozn = poznamka == null || poznamka.isEmpty
      ? null
      : (poznamka.length > 500 ? poznamka.substring(0, 500) : poznamka);
  return AsistentNavrh(
    dokument: dokument,
    pocetCelkem: polozky.length,
    pocetPlatnych: platnych,
    poznamka: pozn,
  );
}
