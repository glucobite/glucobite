import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';

// ════════════════════════════════════════════════════════════════════════
// 📸 U6-5 (13. 10. 2026): fotka pro asistenta katalogu (majitel 13. 10.:
// „z fotky přečíst hodnoty z tabulky přímo z obalu … poznat jídlo, doptat
// se na velikost porce a odhadnout třeba jídlo z restaurace").
//
// 🔒 Fotka je JEN v paměti (⛔ žádný soubor, ⛔ žádná DB, ⛔ náš server):
//    přečtou se bajty z výběru, pošlou se jednou s dotazem do ChatGPT
//    a do historie konverzace jde místo nich jen text „(fotka obalu)".
// ════════════════════════════════════════════════════════════════════════

/// Co má asistent s fotkou udělat (volba uživatele u přiložené fotky).
enum ZamerFotky {
  /// 🏷️ Nutriční tabulka z obalu výrobku → přesné hodnoty.
  etiketa,

  /// 🍝 Jídlo na talíři (i z restaurace) → poznat, doptat se na porci,
  /// odhadnout (název končí „ (odhad)").
  talir,
}

/// Přiložená fotka (bajty JPEG / PNG / WEBP / GIF v paměti — jiné formáty
/// se před přiložením převedou na PNG, viz [pripravitFotku]).
/// ⛔ `toString` bez obsahu.
@immutable
class AsistentFotka {
  const AsistentFotka(this.bajty, {required this.zamer});

  final Uint8List bajty;
  final ZamerFotky zamer;

  /// `data:` URL pro `input_image` (Responses API) se správným MIME podle
  /// magických bajtů (U6-8). Neznámý formát sem nedojde — služba ho odmítne
  /// už v [zkontrolovatFotku]; záložně `image/jpeg` (chování U6-5).
  String get dataUrl =>
      'data:${mimeFotky(bajty) ?? 'image/jpeg'};base64,${base64Encode(bajty)}';

  @override
  String toString() => 'AsistentFotka(${zamer.name}, ${bajty.length} B)';
}

// ────────────────────────────────────────── 📸 U6-8 formáty obrázků ──
// Majitel 13. 10. 2026: asistent musí vzít JAKÝKOLI obrázek z galerie
// i fotoaparátu na všech Androidech (ne jen JPEG). OpenAI bere
// PNG / JPEG / WEBP / GIF (neanimovaný) ⇒ ty jdou beze změny se správným
// MIME; cokoli jiného (HEIF/HEIC ze Samsungu, AVIF, BMP, neznámé) se
// dekóduje systémovým dekodérem (`dart:ui`) a pošle jako PNG.

/// Formát obrázku podle magických bajtů.
enum FormatFotky { jpeg, png, webp, gif, heif, bmp, nezname }

bool _ascii(List<int> b, int od, String s) {
  if (b.length < od + s.length) return false;
  for (var i = 0; i < s.length; i++) {
    if (b[od + i] != s.codeUnitAt(i)) return false;
  }
  return true;
}

/// Značky `ftyp` rodiny HEIF (HEIC/HEIF ze Samsungu a iPhonu, AVIF).
const Set<String> _znackyHeif = <String>{
  'heic',
  'heix',
  'hevc',
  'hevx',
  'heim',
  'heis',
  'hevm',
  'hevs',
  'mif1',
  'msf1',
  'avif',
  'avis',
};

/// Rozpozná formát podle magických bajtů (⛔ ne podle přípony / MIME
/// výběru — ty na Androidu lžou).
FormatFotky rozpoznatFormat(List<int> b) {
  if (b.length >= 3 && b[0] == 0xFF && b[1] == 0xD8 && b[2] == 0xFF) {
    return FormatFotky.jpeg;
  }
  if (b.length >= 4 &&
      b[0] == 0x89 &&
      b[1] == 0x50 &&
      b[2] == 0x4E &&
      b[3] == 0x47) {
    return FormatFotky.png;
  }
  if (_ascii(b, 0, 'RIFF') && _ascii(b, 8, 'WEBP')) return FormatFotky.webp;
  if (_ascii(b, 0, 'GIF87a') || _ascii(b, 0, 'GIF89a')) return FormatFotky.gif;
  if (b.length >= 12 && _ascii(b, 4, 'ftyp')) {
    final znacka = String.fromCharCodes(b.sublist(8, 12));
    if (_znackyHeif.contains(znacka)) return FormatFotky.heif;
  }
  if (_ascii(b, 0, 'BM')) return FormatFotky.bmp;
  return FormatFotky.nezname;
}

/// JPEG = začíná `FF D8 FF`.
bool jeJpeg(List<int> b) => rozpoznatFormat(b) == FormatFotky.jpeg;

/// Animovaný GIF (rozšíření NETSCAPE2.0 = smyčka) ⇒ převést na PNG
/// (první snímek), OpenAI bere jen neanimovaný.
bool _jeAnimovanyGif(List<int> b) {
  const s = 'NETSCAPE2.0';
  final konec = b.length - s.length;
  for (var i = 6; i <= konec; i++) {
    if (b[i] == 0x4E && _ascii(b, i, s)) return true;
  }
  return false;
}

/// Animovaný WEBP (chunk `VP8X` s příznakem animace) ⇒ převést na PNG.
bool _jeAnimovanyWebp(List<int> b) =>
    b.length > 20 && _ascii(b, 12, 'VP8X') && (b[20] & 0x02) != 0;

/// MIME pro `data:` URL, když jde obrázek poslat beze změny; jinak `null`
/// (⇒ nutný převod na PNG).
String? mimeFotky(List<int> b) => switch (rozpoznatFormat(b)) {
      FormatFotky.jpeg => 'image/jpeg',
      FormatFotky.png => 'image/png',
      FormatFotky.webp => _jeAnimovanyWebp(b) ? null : 'image/webp',
      FormatFotky.gif => _jeAnimovanyGif(b) ? null : 'image/gif',
      FormatFotky.heif || FormatFotky.bmp || FormatFotky.nezname => null,
    };

/// Kontrola fotky těsně před odesláním (služba). `null` = v pořádku, jinak
/// důvod (DK11 — appka řekne proč). Formát, který OpenAI nebere, sem
/// normálně nedojde — převede ho už [pripravitFotku] při přiložení.
AsistentDuvod? zkontrolovatFotku(List<int> bajty) {
  if (bajty.isEmpty || mimeFotky(bajty) == null) {
    return AsistentDuvod.fotkaFormat;
  }
  if (bajty.length > AsistentKonstanty.maxBajtuFotky) {
    return AsistentDuvod.fotkaVelka;
  }
  return null;
}

/// Převod obrázku: dekódovat, zmenšit (delší strana max `maxStrana` px,
/// menší se nezvětšuje) a zakódovat jako PNG. `null` = nejde přečíst.
/// Testy podvrhnou (systémový dekodér HEIF v testech není).
typedef PrevestFotku = Future<Uint8List?> Function(
  Uint8List bajty,
  int maxStrana,
);

/// Výchozí převod přes `dart:ui` — na Androidu systémový dekodér
/// (HEIF/HEIC od Androidu 9, AVIF od 12, BMP, WEBP, GIF …) ⇒ PNG.
/// ⛔ Nic se neukládá, vše jen v paměti.
Future<Uint8List?> prevestFotkuNaPng(Uint8List bajty, int maxStrana) async {
  ui.Codec? codec;
  ui.Image? obraz;
  try {
    // Buffer si převezme a uvolní `instantiateImageCodecWithSize`.
    final buffer = await ui.ImmutableBuffer.fromUint8List(bajty);
    codec = await ui.instantiateImageCodecWithSize(
      buffer,
      getTargetSize: (int w, int h) {
        if (w <= maxStrana && h <= maxStrana) {
          return ui.TargetImageSize(width: w, height: h);
        }
        // Jen jedna strana ⇒ druhá dopočtená v poměru stran.
        return w >= h
            ? ui.TargetImageSize(width: maxStrana)
            : ui.TargetImageSize(height: maxStrana);
      },
    );
    final snimek = await codec.getNextFrame();
    obraz = snimek.image;
    final data = await obraz.toByteData(format: ui.ImageByteFormat.png);
    if (data == null) return null;
    return data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes);
  } catch (_) {
    return null; // ⛔ obsah se neloguje
  } finally {
    obraz?.dispose();
    codec?.dispose();
  }
}

/// Výsledek přípravy fotky: buď `bajty` k přiložení, nebo `vada` (DK11).
typedef PripravenaFotka = ({Uint8List? bajty, AsistentDuvod? vada});

/// 📸 U6-8: připravit vybraný obrázek k přiložení.
/// 1. JPEG / PNG / WEBP / GIF (neanimované) do limitu ⇒ beze změny.
/// 2. Jiný formát (HEIF/HEIC, BMP, neznámý …) nebo nad limit ⇒ převod na
///    PNG postupně menší ([AsistentKonstanty.stranyPrevoduFotky]), dokud
///    se nevejde pod [AsistentKonstanty.maxBajtuFotky].
/// 3. Nejde přečíst ⇒ `fotkaFormat`; ani nejmenší se nevejde ⇒
///    `fotkaVelka`. ⛔ Nic se neodešle ani nezapočítá do limitu.
Future<PripravenaFotka> pripravitFotku(
  Uint8List bajty, {
  PrevestFotku? prevest,
}) async {
  if (bajty.isEmpty) return (bajty: null, vada: AsistentDuvod.fotkaFormat);
  if (mimeFotky(bajty) != null &&
      bajty.length <= AsistentKonstanty.maxBajtuFotky) {
    return (bajty: bajty, vada: null);
  }
  final p = prevest ?? prevestFotkuNaPng;
  var nekdyPrecteno = false;
  for (final strana in AsistentKonstanty.stranyPrevoduFotky) {
    Uint8List? png;
    try {
      png = await p(bajty, strana);
    } catch (_) {
      png = null;
    }
    if (png == null || png.isEmpty || mimeFotky(png) == null) {
      // Nejde přečíst (ani jednou) ⇒ formát; jinak už jen velikost.
      return (
        bajty: null,
        vada: nekdyPrecteno
            ? AsistentDuvod.fotkaVelka
            : AsistentDuvod.fotkaFormat,
      );
    }
    nekdyPrecteno = true;
    if (png.length <= AsistentKonstanty.maxBajtuFotky) {
      return (bajty: png, vada: null);
    }
  }
  return (bajty: null, vada: AsistentDuvod.fotkaVelka);
}

/// Výchozí dotaz, když uživatel pošle fotku bez textu. ⛔ Záměrně ne v ARB
/// (jde modelu, ne uživateli — stejně jako instrukce).
String vychoziTextFotky(ZamerFotky z) => switch (z) {
      ZamerFotky.etiketa =>
        'Na fotce je nutriční tabulka z obalu výrobku. Přečti z ní hodnoty '
            'a navrhni položku katalogu.',
      ZamerFotky.talir =>
        'Na fotce je jídlo na talíři. Poznej, co to je, a odhadni hodnoty na '
            'porci. Když není jasná velikost porce, zeptej se.',
    };

/// Uvození textu uživatele, aby model věděl, o jakou fotku jde.
String _uvodFotky(ZamerFotky z) => switch (z) {
      ZamerFotky.etiketa => '(Přikládám fotku nutriční tabulky z obalu.)',
      ZamerFotky.talir => '(Přikládám fotku jídla na talíři.)',
    };

/// Text, který jde modelu spolu s fotkou: prázdný ⇒ [vychoziTextFotky],
/// jinak uvození + text uživatele.
String textKFotce(String text, ZamerFotky z) {
  final t = text.trim();
  if (t.isEmpty) return vychoziTextFotky(z);
  return '${_uvodFotky(z)} $t';
}

/// Zástupný text fotky v historii konverzace (fotka se ⛔ neposílá znovu).
String zastupceFotky(ZamerFotky z) => switch (z) {
      ZamerFotky.etiketa => '(fotka obalu)',
      ZamerFotky.talir => '(fotka jídla)',
    };

/// Text tahu uživatele pro historii: zástupce fotky + co napsal.
String textTahuSFotkou(String text, ZamerFotky z) {
  final t = text.trim();
  return t.isEmpty ? zastupceFotky(z) : '${zastupceFotky(z)} $t';
}

/// Výběr fotky (fotoaparát / galerie) → bajty v paměti, `null` = zrušeno.
/// Testy podvrhnou.
typedef VybratFotku = Future<Uint8List?> Function(ImageSource zdroj);

/// Výchozí výběr přes `image_picker` (zmenšení jako fotky katalogu:
/// max 1280 px, kvalita 85). ⛔ Nic se neukládá — jen `readAsBytes`.
/// 🧹 U6-F1 (K-U6-2): dočasnou kopii, kterou `image_picker` zapsal do
/// mezipaměti appky (fotoaparát / zmenšení), hned po přečtení smaže
/// ([smazatDocasnouFotku]).
Future<Uint8List?> vybratFotkuImagePicker(ImageSource zdroj) async {
  final x = await ImagePicker().pickImage(
    source: zdroj,
    maxWidth: AsistentKonstanty.maxStranaFotky,
    maxHeight: AsistentKonstanty.maxStranaFotky,
    imageQuality: AsistentKonstanty.kvalitaFotky,
  );
  if (x == null) return null;
  return precistAUkliditFotku(x.path, x.readAsBytes);
}

// ──────────────────────── 🧹 U6-F1 (K-U6-2) úklid dočasné fotky ──
// `image_picker` na Androidu u fotoaparátu a u zmenšení zapisuje kopii
// do mezipaměti appky a nemaže ji. Po přečtení bajtů ji smažeme —
// best-effort, ⛔ nikdy chyba do UI, ⛔ NIKDY soubor mimo
// `getTemporaryDirectory()` appky (originál v galerii se nedotkne).

/// Kořen mezipaměti appky (`getTemporaryDirectory()`); testy podvrhnou.
typedef DocasnaSlozkaAppky = Future<String?> Function();

/// Smazání jednoho souboru; testy podvrhnou.
typedef SmazatSoubor = Future<void> Function(String cesta);

Future<String?> _vychoziDocasnaSlozka() async =>
    (await getTemporaryDirectory()).path;

Future<void> _vychoziSmazat(String cesta) async {
  final f = File(cesta);
  if (f.existsSync()) await f.delete();
}

/// `true` ⇔ [cesta] leží UVNITŘ [slozka] (ne sama složka, ne `..` ven).
bool leziUvnitrSlozky(String cesta, String slozka) {
  if (cesta.trim().isEmpty || slozka.trim().isEmpty) return false;
  final c = p.normalize(p.absolute(cesta));
  final s = p.normalize(p.absolute(slozka));
  return p.isWithin(s, c);
}

/// Smaže dočasnou fotku z výběru, JEN když leží v mezipaměti appky.
/// Vrací `true`, když se mazalo. ⛔ Nikdy nevyhodí výjimku.
Future<bool> smazatDocasnouFotku(
  String cesta, {
  DocasnaSlozkaAppky? docasnaSlozka,
  SmazatSoubor? smazat,
}) async {
  try {
    final temp = await (docasnaSlozka ?? _vychoziDocasnaSlozka)();
    if (temp == null || !leziUvnitrSlozky(cesta, temp)) return false;
    await (smazat ?? _vychoziSmazat)(cesta);
    return true;
  } catch (e) {
    // Best-effort: fotka se pošle normálně, soubor nechá na systému.
    debugPrint('U6-F1: docasnou fotku se nepodarilo smazat: '
        '${e.runtimeType}');
    return false;
  }
}

/// Přečte bajty fotky a pak (best-effort) smaže dočasnou kopii.
/// Chyba ČTENÍ jde dál jako dřív (obrazovka ji ukáže, DK11); chyba
/// MAZÁNÍ nikdy.
Future<Uint8List> precistAUkliditFotku(
  String cesta,
  Future<Uint8List> Function() precist, {
  DocasnaSlozkaAppky? docasnaSlozka,
  SmazatSoubor? smazat,
}) async {
  final bajty = await precist();
  await smazatDocasnouFotku(
    cesta,
    docasnaSlozka: docasnaSlozka,
    smazat: smazat,
  );
  return bajty;
}
