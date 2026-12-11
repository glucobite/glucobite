import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart' show debugPrint;

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/platnost_prihlaseni.dart';

/// Jméno refresh cookie (backend `routers/auth.py` `REFRESH_COOKIE`).
const String kRefreshCookie = 'refresh_token';

/// 🍪 U9-F1-2: hodnota, kterou smíme dát do hlavičky `Cookie` (token
/// ze serveru je URL-safe; ⛔ mezery, `;`, `,`, uvozovky ani řídicí znaky
/// ⇒ hodnota nemůže přidat další cookie ani hlavičku).
final RegExp _bezpecnaHodnotaCookie = RegExp(r'^[A-Za-z0-9._~+/=-]{1,1024}$');

class AuthApi {
  /// [cookieJar] + [nactiZrcadloRefreshTokenu] (U9-F1-2, K-U9-2): když jar
  /// refresh cookie nemá, obnova pošle zrcadlo ze secure storage
  /// (`AuthSecureKeys.backgroundRefreshToken`). Bez nich (testy, starší
  /// zapojení) je obnova PŘESNĚ jako dřív.
  AuthApi({
    required this.dio,
    this.cookieJar,
    this.nactiZrcadloRefreshTokenu,
    this.jazykAplikace,
  });

  final Dio dio;
  final CookieJar? cookieJar;
  final Future<String?> Function()? nactiZrcadloRefreshTokenu;

  /// ⭐ N-7 (3. 11. 2026): jazyk appky (`cs` / `en` / `sk`) pro hlavičku
  /// `Accept-Language` u přihlášení a registrace — server podle ní volí
  /// jazyk vět o prvním správci (`auth_service.py` `_jazyk_prvniho_spravce`).
  /// ⛔ Pole `locale` v těle registrace se NEposílá: to by navíc nastavilo
  /// výchozí jazyk profilu. `null` / prázdné ⇒ bez hlavičky (= dřív, česky).
  final String? Function()? jazykAplikace;

  /// Hlavička `Accept-Language` z [jazykAplikace]; ⛔ nikdy nehází.
  Options? _jazykovaHlavicka() {
    String? jazyk;
    try {
      jazyk = jazykAplikace?.call()?.trim();
    } catch (_) {
      jazyk = null;
    }
    if (jazyk == null || !RegExp(r'^[A-Za-z]{2,3}$').hasMatch(jazyk)) {
      return null;
    }
    return Options(
      headers: <String, Object>{'Accept-Language': jazyk.toLowerCase()},
    );
  }

  /// POST /api/v1/auth/login
  /// Returns access_token on success. Server sets refresh_token cookie.
  Future<String> login({
    required String email,
    required String password,
  }) async {
    final response = await dio.post<Map<String, dynamic>>(
      ApiConstants.loginPath,
      data: {'email': email, 'password': password},
      options: _jazykovaHlavicka(),
    );
    final token = response.data!['access_token'] as String;
    // ⭐ U9: do kdy platí přihlášení (`refresh_expires_at`, aditivní pole
    // backendu 1.40.0; starý server ho neposílá ⇒ datum se smaže).
    await PlatnostPrihlaseni.ulozZOdpovedi(response.data, novePrihlaseni: true);
    return token;
  }

  /// POST /api/v1/auth/register — self-service signup (K1/severka).
  /// Neenumerující: server vrací 202 pro nový i existující e-mail, BEZ tokenu
  /// (nedělá auto-login záměrně). Volající po úspěchu navede uživatele na login.
  /// Slabé heslo → 422; vypnutá registrace (server flag OFF) → 404.
  Future<void> register({
    required String email,
    required String password,
    // Studijní režim (invite-only): jednorázový zvací kód od admina. Když je
    // server ve `study_mode`, je povinný (jinak 403). Ve veřejném režimu se
    // ignoruje. Posílá se jen když je vyplněný.
    String? inviteCode,
  }) async {
    await dio.post<void>(
      ApiConstants.registerPath,
      data: {
        'email': email,
        'password': password,
        if (inviteCode != null && inviteCode.trim().isNotEmpty)
          'invite_code': inviteCode.trim(),
      },
      options: _jazykovaHlavicka(),
    );
  }

  /// POST /api/v1/auth/refresh
  /// Cookie refresh_token is sent automatically by CookieJar.
  /// Returns new access_token.
  ///
  /// 🍪 U9-F1-2 (16. 10. 2026, K-U9-2): jar cookie po `max_age` zahodí,
  /// i když server platnost mezitím posunul (obnovy z pozadí jdou mimo jar).
  /// ⇒ Když jar cookie `refresh_token` nemá, pošle se zrcadlo ze secure
  /// storage (totéž, co používá background isolát). O platnosti rozhoduje
  /// server: neplatné / revokované ⇒ 401 jako dřív. Po odhlášení je jar
  /// prázdný (`deleteAll`) A zrcadlo smazané (`AuthStorage.clearAll`)
  /// ⇒ ⛔ nic se nepošle. Odpověď s `Set-Cookie` jar zase opraví.
  Future<String> refresh() async {
    final zrcadlo = await _zrcadloKdyzJarCookieNema();
    final response = await dio.post<Map<String, dynamic>>(
      ApiConstants.refreshPath,
      options: zrcadlo == null
          ? null
          : Options(
              headers: <String, Object>{
                'cookie': '$kRefreshCookie=$zrcadlo',
              },
            ),
    );
    final token = response.data!['access_token'] as String;
    // ⭐ U9: obnova posunula platnost na serveru (backend 1.40.0) ⇒ ulož
    // nové datum. Bez pole (starý server) ⇒ beze změny, nic se nerozbije.
    await PlatnostPrihlaseni.ulozZOdpovedi(
      response.data,
      novePrihlaseni: false,
    );
    return token;
  }

  /// Zrcadlo refresh tokenu jen tehdy, když ho jar pro adresu obnovy nemá.
  /// Cokoli selže ⇒ `null` = obnova jako dřív (⛔ nikdy nehází).
  Future<String?> _zrcadloKdyzJarCookieNema() async {
    final jar = cookieJar;
    final nacti = nactiZrcadloRefreshTokenu;
    if (jar == null || nacti == null) return null;
    try {
      final uri = Uri.parse(dio.options.baseUrl).resolve(
        ApiConstants.refreshPath,
      );
      final cookies = await jar.loadForRequest(uri);
      final maCookie =
          cookies.any((c) => c.name == kRefreshCookie && c.value.isNotEmpty);
      if (maCookie) return null;
      final hodnota = await nacti();
      if (hodnota == null || !_bezpecnaHodnotaCookie.hasMatch(hodnota)) {
        return null;
      }
      debugPrint('[Auth] refresh: cookie v jaru chybi -> posilam zrcadlo');
      return hodnota;
    } catch (e) {
      debugPrint('[Auth] refresh: zrcadlo nejde pouzit ($e)');
      return null;
    }
  }

  /// POST /api/v1/auth/logout
  Future<void> logout(String accessToken) async {
    await dio.post<void>(
      ApiConstants.logoutPath,
      options: Options(
        headers: {'Authorization': 'Bearer $accessToken'},
      ),
    );
  }
}
