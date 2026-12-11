// ════════════════════════════════════════════════════════════════════════
// 🔎 U8-2 / U8-3 (16. 10. 2026): hledání jídla v MÉM katalogu podle názvu.
//
// * [normalizovatNazev]: malá písmena, bez diakritiky, jen písmena / číslice
//   a jedna mezera mezi slovy („Svíčková  na smetaně!" → „svickova na
//   smetane").
// * [odpovidaHledani]: Quick Add — každé slovo dotazu je ČÁSTÍ názvu, v
//   libovolném pořadí, bez ohledu na diakritiku a velikost písmen. ⭐ Je to
//   nadmnožina dřívějšího `name.toLowerCase().contains(q)` (co se našlo
//   dřív, najde se i teď).
// * [podobnaJidla]: U8-2 — popis jídla od uživatele („svíčková s knedlíkem")
//   × názvy v katalogu („Svíčková"). Slova se porovnávají přes společný
//   začátek (české koncovky: knedlík / knedlíkem, svíčková / svíčkovou).
// * [nazvyProAi] / [overitShoduKatalogu]: U8-3 — AI smí dostat JEN názvy
//   jídel (R5) a shodu, kterou vrátí, appka ověří proti katalogu (⛔ nevěřit
//   slepě).
//
// ⛔ Nic se tu nepočítá ani neukládá — jen se vybírá, co se NABÍDNE.
// ════════════════════════════════════════════════════════════════════════
import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/domain/entities/meal_entity.dart';

const Map<String, String> _bezDiakritiky = <String, String>{
  'á': 'a', 'ä': 'a', 'à': 'a', 'â': 'a', 'ã': 'a', 'å': 'a', 'ą': 'a',
  'č': 'c', 'ç': 'c', 'ć': 'c',
  'ď': 'd',
  'é': 'e', 'ě': 'e', 'ë': 'e', 'è': 'e', 'ê': 'e', 'ę': 'e',
  'í': 'i', 'ï': 'i', 'ì': 'i', 'î': 'i',
  'ĺ': 'l', 'ľ': 'l', 'ł': 'l',
  'ň': 'n', 'ñ': 'n', 'ń': 'n',
  'ó': 'o', 'ô': 'o', 'ö': 'o', 'ò': 'o', 'õ': 'o', 'ø': 'o', 'ő': 'o',
  'ŕ': 'r', 'ř': 'r',
  'š': 's', 'ś': 's', 'ß': 'ss',
  'ť': 't',
  'ú': 'u', 'ů': 'u', 'ü': 'u', 'ù': 'u', 'û': 'u', 'ű': 'u',
  'ý': 'y', 'ÿ': 'y',
  'ž': 'z', 'ź': 'z', 'ż': 'z',
};

final RegExp _neslovo = RegExp(r'[^a-z0-9]+');

/// Malá písmena, bez diakritiky, mezi slovy jedna mezera, bez interpunkce.
String normalizovatNazev(String text) {
  final male = text.toLowerCase();
  final b = StringBuffer();
  for (final r in male.runes) {
    final z = String.fromCharCode(r);
    b.write(_bezDiakritiky[z] ?? z);
  }
  return b.toString().replaceAll(_neslovo, ' ').trim();
}

/// Slova normalizovaného textu (prázdný text ⇒ žádná).
List<String> slovaNazvu(String text) {
  final n = normalizovatNazev(text);
  if (n.isEmpty) return const <String>[];
  return n.split(' ');
}

/// ⭐ Quick Add (U8-2): každé slovo [dotaz] je částí názvu [nazev]
/// (libovolné pořadí, bez diakritiky, bez ohledu na velikost písmen).
/// Prázdný dotaz ⇒ `true` (nic se nefiltruje).
bool odpovidaHledani(String nazev, String dotaz) {
  final slova = slovaNazvu(dotaz);
  if (slova.isEmpty) return true;
  final n = normalizovatNazev(nazev);
  return slova.every(n.contains);
}

/// Slova, která o jídle nic neříkají (spojky, předložky, „odhad" z názvů AI).
const Set<String> _vyplnova = <String>{
  'bez', 'pro', 'nebo', 'and', 'the', 'with', 'odhad', 'porce', 'kus', 'kusy',
};

/// Slova pro porovnání: aspoň 3 znaky, ne číslo, ne výplňová.
List<String> _vyznamnaSlova(String text) => <String>[
      for (final s in slovaNazvu(text))
        if (s.length >= 3 &&
            !_vyplnova.contains(s) &&
            int.tryParse(s) == null)
          s,
    ];

/// Dvě slova jsou „totéž jídlo": stejná, nebo mají společný začátek
/// dlouhý aspoň `max(4, kratší − 2)` znaků (české koncovky).
bool _stejneSlovo(String a, String b) {
  if (a == b) return true;
  final kratsi = a.length < b.length ? a.length : b.length;
  if (kratsi < 4) return false;
  var spolecne = 0;
  while (spolecne < kratsi && a[spolecne] == b[spolecne]) {
    spolecne++;
  }
  final potreba = kratsi - 2 > 4 ? kratsi - 2 : 4;
  return spolecne >= potreba;
}

/// Jedna nabídka „Máte v katalogu …".
class PodobneJidlo {
  const PodobneJidlo(this.jidlo, this.skore);

  final MealEntity jidlo;

  /// 0–1: kolik slov popisu jídlo pokrývá (víc = lepší).
  final double skore;
}

/// ⭐ U8-2: jídla z katalogu podobná [popis] (nejvýš [max], nejlepší první).
///
/// Shoda, když
///  * všechna slova POPISU jsou v názvu („rohlík" ⇒ „Rohlík celozrnný"), nebo
///  * všechna slova NÁZVU jsou v popisu a pokrývají aspoň polovinu slov
///    popisu („Svíčková" ⇒ „svíčková s knedlíkem", ⛔ ale „Brambory" ⇒
///    „kuřecí řízek s bramborem" ne — to by byla jen příloha).
List<PodobneJidlo> podobnaJidla(
  String popis,
  Iterable<MealEntity> katalog, {
  int max = 3,
}) {
  final dotaz = _vyznamnaSlova(popis);
  if (dotaz.isEmpty) return const <PodobneJidlo>[];
  final vysledek = <PodobneJidlo>[];
  for (final j in katalog) {
    final nazev = _vyznamnaSlova(j.name);
    if (nazev.isEmpty) continue;
    final dotazVNazvu =
        dotaz.where((d) => nazev.any((n) => _stejneSlovo(d, n))).length;
    final nazevVDotazu =
        nazev.where((n) => dotaz.any((d) => _stejneSlovo(d, n))).length;
    final celyDotaz = dotazVNazvu == dotaz.length;
    final celyNazev = nazevVDotazu == nazev.length &&
        nazevVDotazu * 2 >= dotaz.length;
    if (!celyDotaz && !celyNazev) continue;
    vysledek.add(PodobneJidlo(j, dotazVNazvu / dotaz.length));
  }
  vysledek.sort((a, b) {
    final s = b.skore.compareTo(a.skore);
    if (s != 0) return s;
    if (a.jidlo.isFavorite != b.jidlo.isFavorite) {
      return a.jidlo.isFavorite ? -1 : 1;
    }
    return a.jidlo.name.length.compareTo(b.jidlo.name.length);
  });
  return vysledek.length > max ? vysledek.sublist(0, max) : vysledek;
}

// ─── U8-3: názvy pro AI a ověření shody ─────────────────────────────────

/// Strop počtu názvů, které AI dostane (R5: jen názvy).
const int kMaxNazvuProAi = 200;

/// Strop délky jednoho názvu pro AI.
const int kMaxDelkaNazvuProAi = 80;

/// ⭐ U8-3 (R5): JEN názvy jídel z katalogu, nejvýš [max]: oblíbená, pak
/// nejčastěji zapisovaná ([pocetZaznamu] = lokální id → počet záznamů),
/// pak novější. ⛔ Nic jiného (sacharidy, porce, čísla, časy) se neposílá.
/// Název s neviditelnými / zakázanými znaky, HTML nebo odkazem se vynechá
/// (`vycistitNazev`, stejná pravidla jako import); duplicity jednou.
List<String> nazvyProAi(
  Iterable<MealEntity> katalog, {
  Map<int, int> pocetZaznamu = const <int, int>{},
  int max = kMaxNazvuProAi,
}) {
  final serazeno = List<MealEntity>.of(katalog)
    ..sort((a, b) {
      if (a.isFavorite != b.isFavorite) return a.isFavorite ? -1 : 1;
      final p = (pocetZaznamu[b.id] ?? 0).compareTo(pocetZaznamu[a.id] ?? 0);
      if (p != 0) return p;
      return b.id.compareTo(a.id);
    });
  final videne = <String>{};
  final vysledek = <String>[];
  for (final j in serazeno) {
    if (vysledek.length >= max) break;
    final cisty = vycistitNazev(j.name).nazev;
    if (cisty == null) continue;
    final r = cisty.runes.toList();
    final kratky = r.length > kMaxDelkaNazvuProAi
        ? String.fromCharCodes(r.sublist(0, kMaxDelkaNazvuProAi))
        : cisty;
    if (videne.add(klicNazvu(kratky))) vysledek.add(kratky);
  }
  return vysledek;
}

/// ⭐ U8-3: AI tvrdí „tohle je vaše [shoda]". Vrátí jídlo z katalogu jen
/// tehdy, když ten název AI opravdu dostala ([odeslaneNazvy]) A jídlo
/// s tím názvem v katalogu pořád je (porovnání bez ohledu na velikost
/// písmen a mezery — `klicNazvu`). Jinak `null` (⛔ nevěřit slepě).
MealEntity? overitShoduKatalogu(
  String? shoda,
  Iterable<String> odeslaneNazvy,
  Iterable<MealEntity> katalog,
) {
  if (shoda == null) return null;
  final klic = klicNazvu(shoda);
  if (klic.isEmpty) return null;
  final odeslano = odeslaneNazvy.map(klicNazvu).toSet();
  if (!odeslano.contains(klic)) return null;
  for (final j in katalog) {
    final cisty = vycistitNazev(j.name).nazev;
    if (cisty == null) continue;
    final r = cisty.runes.toList();
    final kratky = r.length > kMaxDelkaNazvuProAi
        ? String.fromCharCodes(r.sublist(0, kMaxDelkaNazvuProAi))
        : cisty;
    if (klicNazvu(kratky) == klic) return j;
  }
  return null;
}
