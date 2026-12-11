// ════════════════════════════════════════════════════════════════════════
// 🍽️ U8-0 / U8-1 (16. 10. 2026): jídlo „jedním tlačítkem" — bez katalogu
// (sacharidy ručně) a s odhadem AI (kontrola sacharidů).
//
// ⛔⛔ TVRDÝ MANTINEL: tady se dávka NEPOČÍTÁ. Výsledkem je JEDNO číslo
// sacharidů, které člověk VIDÍ a POTVRDÍ; kalkulačka (`/suggest`,
// `bolus_calculator_service.py`) ho dostane beze změny jako dnes
// (`MealInsightCard.show(carbsGrams: …)`).
//
// ⭐ Číslo, které se ukáže, je PŘESNĚ to, které se pošle: přepočet porce
//    (AI položka 2 ks → 3 ks) se zaokrouhlí na 0,1 g HNED a stejné číslo
//    jde do součtu, na obrazovku i do karty dávky (⛔ žádný skrytý rozdíl).
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/foundation.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';

/// Horní mez sacharidů jednoho jídla v telefonu — stejná jako
/// `scaleCarbsGramsForBolus` (Quick Add). Server má navíc vlastní strop
/// `carbs_max_g` z profilu (`/suggest` odmítne víc).
const double kMaxSacharidyJidla = 500;

/// Odkud je číslo sacharidů (jen pro text na kartě dávky — ⛔ výpočet
/// ho nevidí).
enum PuvodSacharidu {
  /// Katalog / databáze potravin (dnešní cesty).
  katalog,

  /// U8-0: člověk zadal sacharidy sám.
  rucne,

  /// U8-1: odhad AI, který člověk zkontroloval a potvrdil.
  odhadAiPotvrzeny,
}

/// Proč sacharidy nejdou použít (DK11 — vždy s důvodem).
enum ChybaSacharidu {
  /// Nic nezadáno / nejde přečíst jako číslo.
  chybi,

  /// ≤ 0 g nebo > [kMaxSacharidyJidla] g, nebo ne konečné číslo.
  mimoRozsah,

  /// Některá zahrnutá položka sacharidy nezná (⛔ chybějící ≠ 0).
  neznamePolozky,

  /// Žádná položka není zahrnutá.
  zadnaPolozka,
}

/// `null` = sacharidy jsou použitelné (0 < g ≤ [kMaxSacharidyJidla]).
ChybaSacharidu? zkontrolovatSacharidy(double? g) {
  if (g == null) return ChybaSacharidu.chybi;
  if (!g.isFinite || g <= 0 || g > kMaxSacharidyJidla) {
    return ChybaSacharidu.mimoRozsah;
  }
  return null;
}

/// Zaokrouhlení na 0,1 (sacharidy i makra po přepočtu porce).
double zaokrouhlitDesetiny(double v) => (v * 10).roundToDouble() / 10;

/// ⭐ Sacharidy k zobrazení PŘESNĚ jako číslo, které jde do karty dávky:
/// jedna desetina (bez „,0"), čárka. ⛔ Ne `cisloVyzivy` — to nad 10 g
/// zaokrouhluje na celé gramy a ukázalo by jiné číslo, než se pošle.
String cisloSacharidu(double v) {
  final t = v.toStringAsFixed(1);
  final bezNuly = t.endsWith('.0') ? t.substring(0, t.length - 2) : t;
  return bezNuly.replaceAll('.', ',');
}

/// Porce k zobrazení v poli (až 2 desetiny, bez koncových nul, čárka).
String cisloPorce(double v) {
  var t = v.toStringAsFixed(2);
  while (t.contains('.') && (t.endsWith('0') || t.endsWith('.'))) {
    t = t.substring(0, t.length - 1);
  }
  return t.replaceAll('.', ',');
}

double? _krat(double? v, double f) =>
    v == null ? null : zaokrouhlitDesetiny(v * f);

/// ⭐ U8-1: jedna položka odhadu AI na obrazovce kontroly.
@immutable
class PolozkaOdhadu {
  const PolozkaOdhadu({
    required this.puvodni,
    required this.porce,
    this.zahrnuta = true,
  });

  /// Položka tak, jak ji AI navrhla (zvalidovaná formátem v1).
  final PolozkaKatalogu puvodni;

  /// Porce, kterou člověk snědl (ve stejné jednotce jako [puvodni]).
  final double porce;

  /// Započítat do jídla? (odškrtnutá položka se nepočítá ani neukládá)
  final bool zahrnuta;

  String get nazev => puvodni.nazev;
  String get jednotka => puvodni.jednotka;

  /// Název končí „(odhad)" (instrukce asistenta u fotky talíře / neověřené).
  bool get jeOdhad => puvodni.nazev.trimRight().endsWith('(odhad)');

  double get _faktor => puvodni.porce > 0 ? porce / puvodni.porce : 1;

  /// Sacharidy za [porce] (zaokrouhleno na 0,1 g); `null` = AI je nezná.
  double? get sacharidy => _krat(puvodni.sacharidy, _faktor);
  double? get kcal => _krat(puvodni.kcal, _faktor);
  double? get bilkoviny => _krat(puvodni.bilkoviny, _faktor);
  double? get tuky => _krat(puvodni.tuky, _faktor);
  double? get vlaknina => _krat(puvodni.vlaknina, _faktor);
  double? get gramyPorce => _krat(puvodni.gramyPorce, _faktor);

  PolozkaOdhadu copyWith({double? porce, bool? zahrnuta}) => PolozkaOdhadu(
        puvodni: puvodni,
        porce: porce ?? this.porce,
        zahrnuta: zahrnuta ?? this.zahrnuta,
      );
}

/// Řádek rozboru návrhu AI: platná položka, nebo důvod, proč ne (DK11).
@immutable
class RadekOdhadu {
  const RadekOdhadu({this.polozka, this.chyba, this.nazevZeVstupu});

  final PolozkaOdhadu? polozka;
  final ChybaPolozky? chyba;

  /// Název z návrhu (i u neplatné položky, když je to text).
  final String? nazevZeVstupu;
}

/// Návrh AI (obálka v1 `items`) → řádky kontroly. Neplatná položka zůstane
/// jako řádek s důvodem (⛔ nezmizí potichu), do součtu se nepočítá.
List<RadekOdhadu> rozebratNavrhAi(Map<String, Object?> dokument) {
  final items = dokument['items'];
  if (items is! List) return const <RadekOdhadu>[];
  return <RadekOdhadu>[
    for (final raw in items) _radek(raw),
  ];
}

RadekOdhadu _radek(Object? raw) {
  final v = overitPolozku(raw);
  final p = v.polozka;
  final jmeno = raw is Map && raw['name'] is String ? raw['name'] as String : null;
  if (p == null) {
    return RadekOdhadu(chyba: v.chyba, nazevZeVstupu: jmeno);
  }
  return RadekOdhadu(
    polozka: PolozkaOdhadu(puvodni: p, porce: p.porce),
    nazevZeVstupu: jmeno,
  );
}

/// Součet sacharidů zahrnutých položek (zaokrouhleno na 0,1 g), nebo důvod,
/// proč součet nejde použít.
({double? gramy, ChybaSacharidu? chyba}) soucetSacharidu(
  Iterable<PolozkaOdhadu> polozky,
) {
  final zahrnute = polozky.where((p) => p.zahrnuta).toList();
  if (zahrnute.isEmpty) {
    return (gramy: null, chyba: ChybaSacharidu.zadnaPolozka);
  }
  var soucet = 0.0;
  for (final p in zahrnute) {
    final s = p.sacharidy;
    if (s == null) return (gramy: null, chyba: ChybaSacharidu.neznamePolozky);
    soucet += s;
  }
  final g = zaokrouhlitDesetiny(soucet);
  return (gramy: g, chyba: zkontrolovatSacharidy(g));
}

double? _soucetZnamych(Iterable<double?> hodnoty) {
  var s = 0.0;
  for (final h in hodnoty) {
    if (h == null) return null; // ⛔ chybějící ≠ 0
    s += h;
  }
  return zaokrouhlitDesetiny(s);
}

/// ⭐ U8-1 / R2: JEDNA položka katalogu za celé jídlo z AI.
///  * jedna zahrnutá položka ⇒ ona sama (porce, kterou člověk snědl),
///  * víc položek ⇒ „A + B + C", 1 porce, makra = součty (jen když je znají
///    všechny, jinak „nevím"), gramy porce = součet (jen když známé).
/// Sacharidy položky = PŘESNĚ potvrzený součet. `null` = nejde sestavit
/// (žádná zahrnutá položka / neplatné hodnoty) ⇒ do katalogu se neukládá
/// a volající řekne proč.
PolozkaKatalogu? polozkaKataloguZOdhadu(Iterable<PolozkaOdhadu> polozky) {
  final z = polozky.where((p) => p.zahrnuta).toList();
  if (z.isEmpty) return null;
  final PolozkaKatalogu kandidat;
  if (z.length == 1) {
    final p = z.single;
    kandidat = PolozkaKatalogu(
      nazev: p.nazev,
      porce: p.porce,
      jednotka: p.jednotka,
      gramyPorce: p.gramyPorce,
      sacharidy: p.sacharidy,
      kcal: p.kcal,
      bilkoviny: p.bilkoviny,
      tuky: p.tuky,
      vlaknina: p.vlaknina,
    );
  } else {
    kandidat = PolozkaKatalogu(
      nazev: nazevSlozenehoJidla(z.map((p) => p.nazev)),
      porce: 1,
      jednotka: 'porce',
      gramyPorce: _soucetZnamych(z.map((p) => p.gramyPorce)),
      sacharidy: _soucetZnamych(z.map((p) => p.sacharidy)),
      kcal: _soucetZnamych(z.map((p) => p.kcal)),
      bilkoviny: _soucetZnamych(z.map((p) => p.bilkoviny)),
      tuky: _soucetZnamych(z.map((p) => p.tuky)),
      vlaknina: _soucetZnamych(z.map((p) => p.vlaknina)),
    );
  }
  final chyba = zkontrolovatHodnoty(
    porce: kandidat.porce,
    jednotka: kandidat.jednotka,
    gramyPorce: kandidat.gramyPorce,
    sacharidy: kandidat.sacharidy,
    kcal: kandidat.kcal,
    bilkoviny: kandidat.bilkoviny,
    tuky: kandidat.tuky,
    vlaknina: kandidat.vlaknina,
  );
  if (chyba != null) return null;
  if (vycistitNazev(kandidat.nazev).nazev == null) return null;
  return kandidat;
}

/// „A + B + C" zkrácené na [kNazevMax] znaků (pravidla názvu formátu v1).
String nazevSlozenehoJidla(Iterable<String> nazvy) {
  final spojeno = nazvy.map((n) => n.trim()).where((n) => n.isNotEmpty).join(' + ');
  final r = spojeno.runes.toList();
  if (r.length <= kNazevMax) return spojeno;
  return '${String.fromCharCodes(r.sublist(0, kNazevMax - 1)).trimRight()}…';
}
