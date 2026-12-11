import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';

/// 🤖 U5-3: PKCE S256 (RFC 7636) + `state` / `nonce` jednoho pokusu
/// o přihlášení.
///
/// ⭐ Každý pokus má NOVÉ hodnoty. ⛔ Nic z toho se nesmí logovat ani ukládat
/// mimo paměť (verifier je jednorázové tajemství pokusu).
class SiwcPokus {
  SiwcPokus({
    required this.codeVerifier,
    required this.state,
    required this.nonce,
  }) : codeChallenge = SiwcPkce.challengeZ(codeVerifier);

  /// Nový pokus z kryptograficky bezpečného generátoru.
  factory SiwcPokus.novy([Random? nahoda]) {
    final r = nahoda ?? Random.secure();
    return SiwcPokus(
      codeVerifier: SiwcPkce.nahodnyRetezec(32, r),
      state: SiwcPkce.nahodnyRetezec(24, r),
      nonce: SiwcPkce.nahodnyRetezec(24, r),
    );
  }

  final String codeVerifier;
  final String codeChallenge;
  final String state;
  final String nonce;

  /// ⛔ Bez tajemství — pokus se nesmí dostat do logu ani přes `toString`.
  @override
  String toString() => 'SiwcPokus(…)';
}

abstract final class SiwcPkce {
  /// base64url bez `=` (RFC 7636 příloha A).
  static String base64UrlBezVyplne(List<int> bajty) =>
      base64Url.encode(bajty).replaceAll('=', '');

  /// [pocetBajtu] náhodných bajtů → base64url bez `=`.
  /// 32 bajtů ⇒ 43 znaků (minimum verifieru dle RFC 7636).
  static String nahodnyRetezec(int pocetBajtu, [Random? nahoda]) {
    final r = nahoda ?? Random.secure();
    final bajty = Uint8List(pocetBajtu);
    for (var i = 0; i < pocetBajtu; i++) {
      bajty[i] = r.nextInt(256);
    }
    return base64UrlBezVyplne(bajty);
  }

  /// `code_challenge` = base64url(SHA-256(ASCII(verifier))) bez `=`.
  static String challengeZ(String verifier) =>
      base64UrlBezVyplne(sha256.convert(ascii.encode(verifier)).bytes);
}
