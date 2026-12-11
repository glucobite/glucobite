import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:pointycastle/export.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';

/// 🤖 U5-3 + U5-4: ověření ID tokenu OpenAI (návrh §1.4).
///
/// Kontroly: hlavička `alg == RS256`, **podpis RS256 proti JWKS**, `iss`,
/// `aud` obsahuje vydaný `client_id`, `exp` v budoucnu (tolerance 60 s),
/// `iat` přítomen, `nonce` == nonce pokusu, `sub` neprázdný.
/// ⛔ Token se nikam neloguje; chyba nese jen kód kontroly, která padla.
class SiwcIdTokenUdaje {
  const SiwcIdTokenUdaje({
    required this.sub,
    required this.aud,
    required this.exp,
    this.email,
    this.plan,
  });

  final String sub;
  final List<String> aud;
  final DateTime exp;
  final String? email;

  /// ❔ `https://api.openai.com/auth` → `chatgpt_plan_type` (když je).
  final String? plan;

  @override
  String toString() => 'SiwcIdTokenUdaje(…)';
}

/// Sada veřejných klíčů OpenAI (JWKS) s keší. Neznámý `kid` ⇒ jednou znovu
/// stáhnout (rotace klíčů).
class SiwcJwks {
  SiwcJwks({
    http.Client? klient,
    DateTime Function()? hodiny,
    Uri? url,
  })  : _klient = klient ?? http.Client(),
        _hodiny = hodiny ?? DateTime.now,
        _url = url ?? Uri.parse(SiwcKonstanty.jwksUrl);

  final http.Client _klient;
  final DateTime Function() _hodiny;
  final Uri _url;

  Map<String, RSAPublicKey> _klice = const <String, RSAPublicKey>{};
  DateTime? _stazeno;

  /// Pro test: kolikrát se stahovalo.
  int pocetStazeni = 0;

  /// Kandidátní klíče pro [kid] (`null` kid ⇒ všechny RSA klíče).
  Future<List<RSAPublicKey>> klice(String? kid) async {
    final cerstve = _stazeno != null &&
        _hodiny().difference(_stazeno!) < SiwcKonstanty.platnostJwks;
    if (!cerstve || (kid != null && !_klice.containsKey(kid))) {
      await _stahnout();
    }
    if (kid == null) return _klice.values.toList();
    final k = _klice[kid];
    return k == null ? const <RSAPublicKey>[] : <RSAPublicKey>[k];
  }

  Future<void> _stahnout() async {
    pocetStazeni++;
    final http.Response odp;
    try {
      odp = await _klient.get(_url).timeout(SiwcKonstanty.limitPozadavku);
    } on TimeoutException {
      throw const SiwcChyba(SiwcDuvod.sit, kod: 'jwks');
    } on SocketException {
      throw const SiwcChyba(SiwcDuvod.sit, kod: 'jwks');
    } on http.ClientException {
      throw const SiwcChyba(SiwcDuvod.sit, kod: 'jwks');
    }
    if (odp.statusCode != 200) {
      SiwcLog.udalost('jwks_selhalo', status: odp.statusCode);
      throw SiwcChyba(
        odp.statusCode >= 500
            ? SiwcDuvod.serverOpenAi
            : SiwcDuvod.neocekavanaOdpoved,
        kod: 'jwks',
        httpStatus: odp.statusCode,
      );
    }
    final novy = <String, RSAPublicKey>{};
    try {
      final j = jsonDecode(odp.body);
      final keys = (j as Map<String, dynamic>)['keys'] as List<dynamic>;
      var bezKid = 0;
      for (final k in keys) {
        if (k is! Map<String, dynamic>) continue;
        if (k['kty'] != 'RSA') continue;
        if (k['use'] != null && k['use'] != 'sig') continue;
        final n = k['n'];
        final e = k['e'];
        if (n is! String || e is! String) continue;
        final kid = k['kid'] is String
            ? k['kid'] as String
            : '_bez_kid_${bezKid++}';
        novy[kid] = RSAPublicKey(_bigInt(n), _bigInt(e));
      }
    } catch (_) {
      throw const SiwcChyba(SiwcDuvod.neocekavanaOdpoved, kod: 'jwks');
    }
    _klice = novy;
    _stazeno = _hodiny();
  }

  static BigInt _bigInt(String b64u) {
    final bajty = base64Url.decode(base64Url.normalize(b64u));
    var v = BigInt.zero;
    for (final b in bajty) {
      v = (v << 8) | BigInt.from(b);
    }
    return v;
  }
}

class SiwcIdTokenOverovac {
  SiwcIdTokenOverovac({required SiwcJwks jwks, DateTime Function()? hodiny})
      : _jwks = jwks,
        _hodiny = hodiny ?? DateTime.now;

  final SiwcJwks _jwks;
  final DateTime Function() _hodiny;

  static Never _chyba(String kod) =>
      throw SiwcChyba(SiwcDuvod.neplatnyIdToken, kod: kod);

  /// Ověří [idToken]. [nonce] = nonce pokusu (při přihlášení povinný).
  Future<SiwcIdTokenUdaje> overit(
    String idToken, {
    required String clientId,
    required String nonce,
  }) async {
    final casti = idToken.split('.');
    if (casti.length != 3) _chyba('format');

    final Map<String, dynamic> hlavicka;
    final Map<String, dynamic> obsah;
    final Uint8List podpis;
    try {
      hlavicka = _json(casti[0]);
      obsah = _json(casti[1]);
      podpis = base64Url.decode(base64Url.normalize(casti[2]));
    } catch (_) {
      _chyba('format');
    }

    // ⛔ `none`, HS256 a spol. nikdy — jen RS256.
    if (hlavicka['alg'] != 'RS256') _chyba('alg');

    final kid = hlavicka['kid'] is String ? hlavicka['kid'] as String : null;
    final kandidati = await _jwks.klice(kid);
    if (kandidati.isEmpty) _chyba('kid');
    final zprava = Uint8List.fromList(ascii.encode('${casti[0]}.${casti[1]}'));
    if (!kandidati.any((k) => _overPodpis(k, zprava, podpis))) {
      _chyba('podpis');
    }

    if (obsah['iss'] != SiwcKonstanty.issuer) _chyba('iss');

    final audRaw = obsah['aud'];
    final aud = audRaw is String
        ? <String>[audRaw]
        : (audRaw is List ? audRaw.whereType<String>().toList() : <String>[]);
    if (!aud.contains(clientId)) _chyba('aud');

    final expRaw = obsah['exp'];
    if (expRaw is! num) _chyba('exp');
    final exp = DateTime.fromMillisecondsSinceEpoch(
      (expRaw * 1000).round(),
      isUtc: true,
    );
    if (!exp.add(SiwcKonstanty.toleranceHodin).isAfter(_hodiny().toUtc())) {
      _chyba('exp');
    }
    if (obsah['iat'] is! num) _chyba('iat');

    if (obsah['nonce'] != nonce) _chyba('nonce');

    final sub = obsah['sub'];
    if (sub is! String || sub.isEmpty) _chyba('sub');

    String? email = obsah['email'] is String ? obsah['email'] as String : null;
    final profil = obsah['https://api.openai.com/profile'];
    if (email == null && profil is Map && profil['email'] is String) {
      email = profil['email'] as String;
    }
    final auth = obsah['https://api.openai.com/auth'];
    final plan = auth is Map && auth['chatgpt_plan_type'] is String
        ? auth['chatgpt_plan_type'] as String
        : null;

    return SiwcIdTokenUdaje(
      sub: sub,
      aud: aud,
      exp: exp,
      email: email,
      plan: plan,
    );
  }

  static Map<String, dynamic> _json(String b64u) {
    final j = jsonDecode(
      utf8.decode(base64Url.decode(base64Url.normalize(b64u))),
    );
    if (j is! Map<String, dynamic>) throw const FormatException('jwt');
    return j;
  }

  static bool _overPodpis(
    RSAPublicKey klic,
    Uint8List zprava,
    Uint8List podpis,
  ) {
    try {
      final signer = RSASigner(SHA256Digest(), '0609608648016503040201')
        ..init(false, PublicKeyParameter<RSAPublicKey>(klic));
      return signer.verifySignature(zprava, RSASignature(podpis));
    } catch (_) {
      return false;
    }
  }
}
