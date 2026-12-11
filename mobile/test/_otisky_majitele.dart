/// 🛡️ Otisky údajů majitele pro strážní testy (F0 skupina A, 3. 11. 2026).
///
/// ⭐ Majitel 3. 11. 2026: A „ano" — strážní testy hlídají, že se údaje
/// majitele (doména, jméno…) ⛔ nevrátí do kódu, ale ⛔ je samy doslova
/// nenesou: jen osolené otisky (SHA-256 ze soli + hodnoty malými písmeny).
///
/// Dartová kopie pomocníka `backend/tests/_otisky_majitele.py` — stejný
/// algoritmus i otisky (hlídá `backend/tests/test_f0_strazni_testy_otisky_2026_11_03.py`).
/// Sůl (⛔ nikdy ven): `tools/export/otisky-majitele-sul.txt` v soukromém repu
/// nebo proměnná prostředí `GB_OTISKY_SUL`.
///
/// Režimy: **master** (sůl je a sedí) = plná kontrola; soukromé repo BEZ soli
/// (je `docs/BACKLOG.md`) ⇒ chyba (⛔ tiché vypnutí pojistky); **veřejné repo**
/// (bez soli i bez `docs/`) ⇒ [najdi] vrací prázdno (❔ obecné vzory rozhodne
/// auditor, F0 §4.7).
library;

import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';

// VEŘEJNÁ NÁHRADA (K7-17, 5. 11. 2026): místo otisků údajů autora neutrální hodnoty
// (SHA-256 jen ze jména konstanty); bez soli běží strážní testy v režimu „veřejné“.

/// otisk('glucobite-otisky-kontrola') — pozná špatnou sůl.
const String kontrola =
    '2aad7dd829f273d8fe5db3761fc660645019ee9c5b36a5b4c015fcfb3871f4c6';
const String domena =
    'e12ae7b18de282815616fa65ab094ffef960386a0d8b9bb4f50c14da1b4819e8';
const String domenaBezTld =
    'fad620362696de2e54d321b26b2806fa5f7444a8b90f49e389f15b3780224a82';
const String domenaZacatek =
    '64ed0c92b93f992671779b12c51c517c89496127600ef13998404d3d8e12be11';
const String lanIp =
    '1dde6a61fae17a61d4be53d62b65f7883dcac03654cd92ec303a417dd0e4ef64';
const String stroj =
    '5bd8c861ad56c72ac1e321da05596c185bac93ca0a966f1363b5612c99e7b61b';
const String smtp =
    'f34d3c707ac26b8a7b3d1b51da9ca8e116564f060c1f79e8ee32d6192feaea89';
const String emailJmeno =
    '320946776cb20b25968b11e3154f59703c4a0e2f664dd409b3d46fb4b9385246';
const String prijmeni =
    '219e208f18fea934f2f87a4b2175fe114da3bd41250d4e7d4b32590e725dc030';
const String jmeno =
    '3e59d28fd58040bb7588a9c78561f88e25f3f61648f21566c366bf757add7b9c';
const String projektNaServeru =
    'bd1cfc203248e83861d5f8404db8874fa608fe0f96195c73fc3574c869b4fd00';
const String provozniUzivatel =
    '80a2d0ad2dc33e88cc12080cb7b4128f44aa2a864ca4b221b38d0bf6ecdc05aa';

/// Popisky pro hlášky (⛔ hodnota — jen co to je).
const Map<String, String> popisky = {
  domena: 'doména serveru majitele',
  domenaBezTld: 'doména serveru majitele (bez koncovky)',
  domenaZacatek: 'začátek domény majitele',
  lanIp: 'LAN IP serveru majitele',
  stroj: 'název stroje majitele',
  smtp: 'SMTP poskytovatel majitele',
  emailJmeno: 'e-mail majitele (část před @)',
  prijmeni: 'příjmení majitele',
  jmeno: 'jméno majitele',
  projektNaServeru: 'cesta projektu na serveru majitele',
  provozniUzivatel: 'provozní uživatel serveru majitele',
};

const String _oddelovace = '.@:/-_';
const int _maxDelka = 80;
final RegExp _slovo = RegExp(r'[\p{L}\p{N}\p{M}_.@:/\-]+', unicode: true);

List<int>? _sulCache;
bool _sulNactena = false;

List<int>? _sul() {
  if (_sulNactena) return _sulCache;
  var hodnota = (Platform.environment['GB_OTISKY_SUL'] ?? '').trim();
  final soubor = File('../tools/export/otisky-majitele-sul.txt');
  if (hodnota.isEmpty && soubor.existsSync()) {
    hodnota = soubor.readAsStringSync().trim();
  }
  if (hodnota.isEmpty) {
    if (File('../docs/BACKLOG.md').existsSync()) {
      throw StateError(
        '⛔ Soukromé repo bez soli otisků (tools/export/otisky-majitele-sul.txt '
        'nebo GB_OTISKY_SUL) — strážní testy by nic nehlídaly.',
      );
    }
    _sulNactena = true;
    return _sulCache = null;
  }
  final sul = utf8.encode(hodnota);
  if (_otiskSeSoli(sul, 'glucobite-otisky-kontrola') != kontrola) {
    throw StateError('⛔ Sůl otisků nesedí s kontrolním otiskem.');
  }
  _sulNactena = true;
  return _sulCache = sul;
}

String _otiskSeSoli(List<int> sul, String hodnota) =>
    sha256.convert([...sul, 0, ...utf8.encode(hodnota.toLowerCase())]).toString();

/// `master` (sůl je a sedí) nebo `verejne`.
String rezim() => _sul() == null ? 'verejne' : 'master';

/// Osolený otisk hodnoty; ve veřejném režimu `null`.
String? otisk(String hodnota) {
  final sul = _sul();
  return sul == null ? null : _otiskSeSoli(sul, hodnota);
}

/// Slova textu a jejich souvislé kousky mezi oddělovači (malými písmeny).
Set<String> kousky(String text) {
  final vysledek = <String>{};
  for (final m in _slovo.allMatches(text).map((m) => m.group(0)!).toSet()) {
    final slovo = m.toLowerCase();
    final zacatky = <int>[0];
    final konce = <int>[];
    for (var i = 0; i < slovo.length; i++) {
      if (_oddelovace.contains(slovo[i])) {
        zacatky.add(i + 1);
        konce.add(i);
      }
    }
    konce.add(slovo.length);
    for (final z in zacatky) {
      for (final k in konce) {
        if (k > z && k - z <= _maxDelka) {
          vysledek.add(_orizni(slovo.substring(z, k)));
        }
      }
    }
  }
  vysledek.remove('');
  return vysledek;
}

String _orizni(String s) {
  var a = 0;
  var b = s.length;
  while (a < b && _oddelovace.contains(s[a])) {
    a++;
  }
  while (b > a && _oddelovace.contains(s[b - 1])) {
    b--;
  }
  return s.substring(a, b);
}

/// Které z [otisky] se v textu objevují (vrací otisky, ⛔ hodnoty).
Set<String> najdi(String text, Set<String> otisky) {
  final sul = _sul();
  if (sul == null) return <String>{};
  return {
    for (final k in kousky(text))
      if (otisky.contains(_otiskSeSoli(sul, k))) _otiskSeSoli(sul, k),
  };
}

/// Čitelná hláška nálezu bez hodnot.
String popis(Iterable<String> nalezene) =>
    (nalezene.map((o) => popisky[o] ?? o.substring(0, 12)).toList()..sort())
        .join(', ');
