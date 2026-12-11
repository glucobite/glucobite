// ⭐ Zásady ochrany dat ze SERVERU (17. 11. 2026) — stejný princip jako
// U14 / E6 kontakt: každý server má svého provozovatele, ⛔ text zásad
// natvrdo v appce by pro cizí server lhal.
//
// Kontrakt (backend): `GET /api/v1/app/privacy?lang=cs|en|sk` (bez přihlášení)
// → `{"version": str, "lang": str, "updated": "YYYY-MM-DD", "title": str,
//     "sections": [{"heading": str, "body": str}],
//     "controller_name": str|null, "controller_email": str|null}`.
//  * platná odpověď ⇒ [ZasadyStav.nacteno],
//  * 404 (starší server bez endpointu) ⇒ [ZasadyStav.serverNeposkytuje],
//  * síť / jiná chyba / rozbitá odpověď ⇒ [ZasadyStav.nedostupne].
// DK11: chybějící ≠ prázdné — rozbitá odpověď se ⛔ neukáže jako „zásady
// bez obsahu", ale jako chyba načtení.
import 'package:dio/dio.dart';

enum ZasadyStav { nacteno, serverNeposkytuje, nedostupne }

class ZasadySekce {
  const ZasadySekce({required this.nadpis, required this.text});

  final String nadpis;
  final String text;
}

class ZasadyOchranyDat {
  const ZasadyOchranyDat({
    required this.verze,
    required this.jazyk,
    required this.aktualizovano,
    required this.nazev,
    required this.sekce,
    this.spravceJmeno,
    this.spravceEmail,
  });

  final String verze;
  final String jazyk;

  /// Datum poslední úpravy tak, jak ho poslal server (`YYYY-MM-DD`).
  final String aktualizovano;
  final String nazev;
  final List<ZasadySekce> sekce;
  final String? spravceJmeno;
  final String? spravceEmail;
}

class ZasadyVysledek {
  const ZasadyVysledek(this.stav, {this.zasady});

  final ZasadyStav stav;

  /// Jen u [ZasadyStav.nacteno].
  final ZasadyOchranyDat? zasady;
}

String? _neprazdny(Object? v) {
  if (v is! String) return null;
  final t = v.trim();
  return t.isEmpty ? null : t;
}

/// Čisté vyhodnocení odpovědi (testovatelné bez sítě). Vrací `null`, když
/// odpověď nemá povinná pole (název, verzi, datum, aspoň jednu sekci).
ZasadyOchranyDat? zasadyZOdpovedi(Object? data) {
  if (data is! Map) return null;
  final nazev = _neprazdny(data['title']);
  final verze = _neprazdny(data['version']);
  final aktualizovano = _neprazdny(data['updated']);
  final surove = data['sections'];
  if (nazev == null ||
      verze == null ||
      aktualizovano == null ||
      surove is! List) {
    return null;
  }
  final sekce = <ZasadySekce>[];
  for (final s in surove) {
    if (s is! Map) return null;
    final nadpis = _neprazdny(s['heading']);
    final text = _neprazdny(s['body']);
    if (nadpis == null && text == null) continue;
    sekce.add(ZasadySekce(nadpis: nadpis ?? '', text: text ?? ''));
  }
  if (sekce.isEmpty) return null;
  return ZasadyOchranyDat(
    verze: verze,
    jazyk: _neprazdny(data['lang']) ?? '',
    aktualizovano: aktualizovano,
    nazev: nazev,
    sekce: List.unmodifiable(sekce),
    spravceJmeno: _neprazdny(data['controller_name']),
    spravceEmail: _neprazdny(data['controller_email']),
  );
}

/// Jazyk dotazu: jen to, co server umí (cs/en/sk); jinak cs.
String jazykZasad(String languageCode) =>
    const {'cs', 'en', 'sk'}.contains(languageCode) ? languageCode : 'cs';

class ZasadyOchranyDatApiClient {
  ZasadyOchranyDatApiClient({required this.dio});

  final Dio dio;

  static const String cesta = '/api/v1/app/privacy';

  /// ⛔ Nikdy nehází.
  Future<ZasadyVysledek> nacti(String languageCode) async {
    try {
      final r = await dio.get<dynamic>(
        cesta,
        queryParameters: <String, dynamic>{'lang': jazykZasad(languageCode)},
      );
      final z = zasadyZOdpovedi(r.data);
      if (z == null) return const ZasadyVysledek(ZasadyStav.nedostupne);
      return ZasadyVysledek(ZasadyStav.nacteno, zasady: z);
    } on DioException catch (e) {
      if (e.response?.statusCode == 404) {
        return const ZasadyVysledek(ZasadyStav.serverNeposkytuje);
      }
      return const ZasadyVysledek(ZasadyStav.nedostupne);
    } catch (_) {
      return const ZasadyVysledek(ZasadyStav.nedostupne);
    }
  }
}
