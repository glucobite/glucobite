// 🤖 U5-3/4/5 (12. 10. 2026): společné podvrhy pro testy „Sign in with
// ChatGPT" — trezor v paměti, vlastní RSA klíč, podepsané ID tokeny a falešná
// OpenAI (token / revoke / JWKS) přes `MockClient`.
//
// ⛔ Žádná síť: všechno, co by šlo na auth.openai.com, odchytí `MockClient`.
// Jediný skutečný síťový provoz je na 127.0.0.1 (loopback posluchač).

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:pointycastle/export.dart';

import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';

// ───────────────────────────────────────────────────────────── trezor ──

class TrezorVPameti implements FlutterSecureStorage {
  final Map<String, String> data = {};
  bool cteniHazi = false;

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (cteniHazi) throw Exception('BadPaddingException');
    return data[key];
  }

  @override
  Future<void> write({
    required String key,
    required String? value,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (value == null) {
      data.remove(key);
    } else {
      data[key] = value;
    }
  }

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    data.remove(key);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

// ──────────────────────────────────────────────────────────────── RSA ──

String b64u(List<int> b) => base64Url.encode(b).replaceAll('=', '');

List<int> _bigIntBajty(BigInt v) {
  var hex = v.toRadixString(16);
  if (hex.length.isOdd) hex = '0$hex';
  return <int>[
    for (var i = 0; i < hex.length; i += 2)
      int.parse(hex.substring(i, i + 2), radix: 16),
  ];
}

class RsaKlic {
  RsaKlic(this.kid, this.verejny, this.soukromy);

  /// 1024 bitů stačí na ověření logiky podpisu a je rychlé v testu.
  factory RsaKlic.novy(String kid, int seme) {
    final rnd = FortunaRandom()
      ..seed(
        KeyParameter(
          Uint8List.fromList(
            List<int>.generate(32, (i) => (i * 7 + seme) % 256),
          ),
        ),
      );
    final gen = RSAKeyGenerator()
      ..init(
        ParametersWithRandom(
          RSAKeyGeneratorParameters(BigInt.from(65537), 1024, 64),
          rnd,
        ),
      );
    final par = gen.generateKeyPair();
    return RsaKlic(
      kid,
      par.publicKey as RSAPublicKey,
      par.privateKey as RSAPrivateKey,
    );
  }

  final String kid;
  final RSAPublicKey verejny;
  final RSAPrivateKey soukromy;

  Map<String, dynamic> jwk() => <String, dynamic>{
        'kty': 'RSA',
        'use': 'sig',
        'alg': 'RS256',
        'kid': kid,
        'n': b64u(_bigIntBajty(verejny.modulus!)),
        'e': b64u(_bigIntBajty(verejny.publicExponent!)),
      };

  String podepsat(
    Map<String, dynamic> obsah, {
    Map<String, dynamic>? hlavicka,
  }) {
    final h = b64u(
      utf8.encode(
        jsonEncode(hlavicka ?? <String, dynamic>{'alg': 'RS256', 'kid': kid}),
      ),
    );
    final p = b64u(utf8.encode(jsonEncode(obsah)));
    final signer = RSASigner(SHA256Digest(), '0609608648016503040201')
      ..init(true, PrivateKeyParameter<RSAPrivateKey>(soukromy));
    final podpis = signer.generateSignature(
      Uint8List.fromList(ascii.encode('$h.$p')),
    );
    return '$h.$p.${b64u(podpis.bytes)}';
  }
}

Map<String, dynamic> obsahIdTokenu({
  required String aud,
  required String nonce,
  String sub = 'user-abc',
  String email = 'pacient@example.com',
  DateTime? exp,
  String iss = SiwcKonstanty.issuer,
}) {
  final e = exp ?? DateTime.now().add(const Duration(hours: 1));
  return <String, dynamic>{
    'iss': iss,
    'aud': <String>[aud],
    'sub': sub,
    'email': email,
    'exp': e.millisecondsSinceEpoch ~/ 1000,
    'iat': DateTime.now().millisecondsSinceEpoch ~/ 1000,
    'nonce': nonce,
    'https://api.openai.com/auth': <String, dynamic>{
      'chatgpt_plan_type': 'plus',
    },
  };
}

// ────────────────────────────────────────────────────── falešná OpenAI ──

/// Falešný auth.openai.com. Zaznamenává požadavky; odpovědi jdou nastavit.
class FalesnaOpenAi {
  FalesnaOpenAi(this.klic);

  final RsaKlic klic;
  final List<http.Request> pozadavky = <http.Request>[];

  /// Nonce posledního pokusu (nastaví „prohlížeč" z authorize URL).
  String? nonce;
  String vydanyClientId = 'oaiapp_test123';
  String sub = 'user-abc';
  String scope = SiwcKonstanty.scopes.join(' ');

  int citacTokenu = 0;
  String accessToken(int n) => 'AT_TAJNY_$n';
  String refreshToken(int n) => 'RT_TAJNY_$n';
  String? posledniIdToken;

  /// Přepsání odpovědi token endpointu pro refresh (status, tělo).
  (int, String)? odpovedObnovy;

  /// Přepsání odpovědi token endpointu pro výměnu kódu.
  (int, String)? odpovedVymeny;
  int odpovedRevoke = 200;

  /// Zdržení odpovědi obnovy (souběh).
  Completer<void>? brzdaObnovy;

  List<http.Request> tokenPozadavky() => pozadavky
      .where((r) => r.url.toString() == SiwcKonstanty.tokenUrl)
      .toList();
  List<http.Request> revokePozadavky() => pozadavky
      .where((r) => r.url.toString() == SiwcKonstanty.revokeUrl)
      .toList();
  int get pocetJwks => pozadavky
      .where((r) => r.url.toString() == SiwcKonstanty.jwksUrl)
      .length;

  MockClient klient() => MockClient((req) async {
        pozadavky.add(req);
        final url = req.url.toString();
        if (url == SiwcKonstanty.jwksUrl) {
          return http.Response(
            jsonEncode(<String, dynamic>{
              'keys': <dynamic>[klic.jwk()],
            }),
            200,
          );
        }
        if (url == SiwcKonstanty.revokeUrl) {
          return http.Response('', odpovedRevoke);
        }
        if (url == SiwcKonstanty.tokenUrl) {
          final f = req.bodyFields;
          if (f['grant_type'] == 'refresh_token') {
            if (brzdaObnovy != null) await brzdaObnovy!.future;
            final o = odpovedObnovy;
            if (o != null) return http.Response(o.$2, o.$1);
          } else {
            final o = odpovedVymeny;
            if (o != null) return http.Response(o.$2, o.$1);
          }
          citacTokenu++;
          final idt = klic.podepsat(
            obsahIdTokenu(
              aud: f['client_id']!,
              nonce: nonce ?? '',
              sub: sub,
            ),
          );
          posledniIdToken = idt;
          return http.Response(
            jsonEncode(<String, dynamic>{
              'access_token': accessToken(citacTokenu),
              'refresh_token': refreshToken(citacTokenu),
              if (f['grant_type'] == 'authorization_code') 'id_token': idt,
              'token_type': 'Bearer',
              'expires_in': 3600,
              'scope': scope,
            }),
            200,
            headers: const <String, String>{
              'content-type': 'application/json',
            },
          );
        }
        return http.Response('nenalezeno', 404);
      });
}

/// „Prohlížeč" pro testy: z authorize URL vezme `redirect_uri` + `state`
/// a jako OpenAI zavolá loopback s [dotaz] (skutečný HTTP požadavek na
/// 127.0.0.1). Vrací `true` hned (jako `launchUrl`).
class FalesnyProhlizec {
  FalesnyProhlizec(this.openAi);

  final FalesnaOpenAi openAi;
  final List<Uri> otevreno = <Uri>[];

  /// Parametry callbacku navíc (výchozí: kód + vydaný client_id).
  Map<String, String> Function(Uri authorize)? dotaz;
  int? posledniStatus;
  Future<void>? posledniVolani;

  Future<bool> otevrit(Uri url) async {
    otevreno.add(url);
    final q = url.queryParameters;
    openAi.nonce = q['nonce'];
    final parametry = dotaz?.call(url) ??
        <String, String>{
          'code': 'KOD_TAJNY_123',
          'state': q['state']!,
          'client_id': openAi.vydanyClientId,
          'scope': openAi.scope,
        };
    final cil = Uri.parse(q['redirect_uri']!).replace(
      queryParameters: parametry,
    );
    posledniVolani = zavolat(cil).then((s) => posledniStatus = s);
    return true;
  }
}

/// Skutečný GET na loopback; vrací HTTP status.
Future<int> zavolat(Uri cil, {String metoda = 'GET'}) async {
  final c = HttpClient()..connectionTimeout = const Duration(seconds: 3);
  try {
    final req = await c.openUrl(metoda, cil);
    final res = await req.close();
    await res.drain<void>();
    return res.statusCode;
  } finally {
    c.close(force: true);
  }
}
