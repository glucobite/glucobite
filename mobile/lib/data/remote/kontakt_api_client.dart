// ⭐ U14 / E6 A (B17, rozhodnutí majitele 18. 10. 2026): kontakt v Nastavení
// z KONFIGURACE SERVERU, ⛔ ne natvrdo v appce (GlucoBite Open: každý server
// má svého provozovatele).
//
// Kontrakt (backend U14): `GET /api/v1/app/kontakt` → `{"email": str | null}`.
//  * e-mail ⇒ [KontaktStav.nastaven],
//  * `null` / prázdný / nesmyslný ⇒ [KontaktStav.nenastaven],
//  * 404 (starší backend bez endpointu) ⇒ [KontaktStav.nenastaven],
//  * síť / jiná chyba ⇒ [KontaktStav.nedostupny] (⛔ netvrdit „není nastaven").
import 'package:dio/dio.dart';

enum KontaktStav { nastaven, nenastaven, nedostupny }

class KontaktVysledek {
  const KontaktVysledek(this.stav, {this.email});

  final KontaktStav stav;

  /// Jen u [KontaktStav.nastaven].
  final String? email;
}

/// Je to použitelná e-mailová adresa pro `mailto:`? (jednoduchá kontrola:
/// jedno `@`, tečka v doméně, bez mezer, rozumná délka).
bool jePouzitelnyEmail(String? s) {
  if (s == null) return false;
  final t = s.trim();
  if (t.isEmpty || t.length > 254 || t.contains(RegExp(r'\s'))) return false;
  final at = t.indexOf('@');
  if (at <= 0 || at != t.lastIndexOf('@')) return false;
  final domena = t.substring(at + 1);
  return domena.contains('.') && !domena.startsWith('.') && !domena.endsWith('.');
}

/// Čisté vyhodnocení odpovědi (testovatelné bez sítě).
KontaktVysledek kontaktZOdpovedi(Object? data) {
  if (data is Map) {
    final e = data['email'];
    if (e is String && jePouzitelnyEmail(e)) {
      return KontaktVysledek(KontaktStav.nastaven, email: e.trim());
    }
    return const KontaktVysledek(KontaktStav.nenastaven);
  }
  return const KontaktVysledek(KontaktStav.nenastaven);
}

class KontaktApiClient {
  KontaktApiClient({required this.dio});

  final Dio dio;

  static const String cesta = '/api/v1/app/kontakt';

  /// ⛔ Nikdy nehází.
  Future<KontaktVysledek> nacti() async {
    try {
      final r = await dio.get<dynamic>(cesta);
      return kontaktZOdpovedi(r.data);
    } on DioException catch (e) {
      if (e.response?.statusCode == 404) {
        return const KontaktVysledek(KontaktStav.nenastaven);
      }
      return const KontaktVysledek(KontaktStav.nedostupny);
    } catch (_) {
      return const KontaktVysledek(KontaktStav.nedostupny);
    }
  }
}
