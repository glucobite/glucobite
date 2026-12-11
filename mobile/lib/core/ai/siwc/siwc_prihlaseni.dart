import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;
import 'package:url_launcher/url_launcher.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_id_token.dart';
import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';
import 'package:mobile/core/ai/siwc/siwc_loopback.dart';
import 'package:mobile/core/ai/siwc/siwc_pkce.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';

/// Otevře přihlašovací stránku OpenAI v prohlížeči. `false` = nešlo.
typedef SiwcOtevritProhlizec = Future<bool> Function(Uri url);

/// Výsledek odhlášení (návrh §1.5).
class SiwcVysledekOdhlaseni {
  const SiwcVysledekOdhlaseni({required this.odvolaniPotvrzeno});

  /// `false` ⇒ OpenAI odvolání nepotvrdila (síť / 5xx). Tokeny jsou v
  /// telefonu smazané STEJNĚ; UI řekne: „Odvolání se nepodařilo potvrdit —
  /// přístup můžete odpojit v ChatGPT → Nastavení." (DK11)
  final bool odvolaniPotvrzeno;
}

/// 🤖 U5-6: nastavení AI asistenta z profilu účtu ChatGPT. ⛔ Bez tokenů.
class SiwcNastaveniAsistenta {
  const SiwcNastaveniAsistenta({
    required this.webSearch,
    required this.uvitaniZobrazeno,
    this.ucet,
    this.model,
  });

  /// `sub` účtu ChatGPT (klíč keše seznamu modelů). ⛔ Nelogovat.
  final String? ucet;
  final String? model;

  /// `nevime` | `ano` | `ne`.
  final String webSearch;
  final bool uvitaniZobrazeno;
}

/// 🤖 U5-3 + U5-4 + U5-5: „Sign in with ChatGPT" — přihlášení, obnova
/// a odhlášení (návrh `docs/NAVRH-U5-AI-ASISTENT-SIWC-2026-10.md` §1, §5).
///
/// 🔒 Bezpečí:
/// * ⛔ samostatný `package:http` klient — NIKDY `ApiClient` / dio (token
///   GlucoBite ⛔ k OpenAI, tokeny OpenAI ⛔ na náš server);
/// * ⛔ tokeny, `code`, verifier ani URL přihlášení do logu (jen [SiwcLog]);
/// * ⛔ žádná práce na pozadí, žádný foreground service — alarmová cesta
///   beze změny.
class SiwcSluzba {
  SiwcSluzba({
    http.Client? klient,
    SiwcUloziste? uloziste,
    SiwcJwks? jwks,
    SiwcOtevritProhlizec? otevritProhlizec,
    DateTime Function()? hodiny,
    Future<void> Function(Duration)? cekej,
    String Function()? noveHostId,
    Random? nahoda,
    int preferovanyPort = SiwcKonstanty.preferovanyPort,
    Duration limitPrihlaseni = SiwcKonstanty.limitPrihlaseni,
  })  : _klient = klient ?? http.Client(),
        _uloziste = uloziste ?? SiwcUloziste(),
        _hodiny = hodiny ?? DateTime.now,
        _cekej = cekej ?? Future<void>.delayed,
        _noveHostId = noveHostId ?? _vychoziHostId,
        _nahoda = nahoda,
        _port = preferovanyPort,
        _limit = limitPrihlaseni,
        _otevrit = otevritProhlizec ?? otevritVProhlizeci {
    _overovac = SiwcIdTokenOverovac(
      jwks: jwks ?? SiwcJwks(klient: _klient, hodiny: _hodiny),
      hodiny: _hodiny,
    );
  }

  final http.Client _klient;
  final SiwcUloziste _uloziste;
  final DateTime Function() _hodiny;
  final Future<void> Function(Duration) _cekej;
  final String Function() _noveHostId;
  final Random? _nahoda;
  final int _port;
  final Duration _limit;
  final SiwcOtevritProhlizec _otevrit;
  late final SiwcIdTokenOverovac _overovac;

  SiwcLoopback? _aktivniLoopback;
  Future<SiwcProfil>? _obnova;
  Future<void> _fronta = Future<void>.value();

  static String _vychoziHostId() => 'urn:uuid:${const Uuid().v4()}';

  /// ⭐ Výchozí otevření: Chrome Custom Tab (sdílí přihlášení Chrome), když
  /// ho telefon opravdu umí; jinak externí prohlížeč.
  /// ⛔ NIKDY `LaunchMode.inAppWebView` (OAuth poskytovatelé WebView blokují
  /// a je to bezpečnostně špatně).
  static Future<bool> otevritVProhlizeci(Uri url) async {
    var rezim = LaunchMode.externalApplication;
    try {
      if (await supportsLaunchMode(LaunchMode.inAppBrowserView)) {
        rezim = LaunchMode.inAppBrowserView;
      }
    } catch (_) {
      // Nevíme ⇒ bezpečnější je externí prohlížeč.
    }
    return launchUrl(url, mode: rezim);
  }

  // ───────────────────────────────────────────────────────────── stav ──

  /// Aktuální stav pro obrazovky. Nečitelné úložiště ⇒ profil se smaže
  /// a stav řekne proč (⛔ ne pád).
  Future<SiwcStav> stav() async {
    final SiwcProfil? p;
    try {
      p = await _uloziste.nacist();
    } on SiwcChyba catch (e) {
      await _smazatNecitelne();
      return SiwcNeprihlaseno(duvod: e.duvod, kod: e.kod);
    }
    return stavZProfilu(p);
  }

  static SiwcStav stavZProfilu(SiwcProfil? p) {
    if (p == null) return const SiwcNeprihlaseno();
    if (!p.maTokeny) {
      return SiwcNeprihlaseno(
        duvod: p.odhlasenoDuvod,
        kod: p.odhlasenoKod,
        znamyUcet: p.clientId != null,
      );
    }
    return SiwcPrihlaseno(
      email: p.email,
      plan: p.plan,
      asistentPovolen: p.scopes.contains(SiwcKonstanty.scopeDirect),
    );
  }

  // ─────────────────────────────────────────────────────── authorize ──

  /// Authorize URL (návrh §1.2 krok 3).
  /// * první registrace: `client_id=dynamic_agent_client` + `agent_name_hint`;
  /// * opakované: vydaný `client_id` + `id_token_hint` (smí být prošlý)
  ///   + `login_hint`; ⛔ bez `agent_name_hint`.
  static Uri sestavitAuthorizeUrl({
    required SiwcProfil profil,
    required SiwcPokus pokus,
    required String redirectUri,
  }) {
    final prvni = profil.clientId == null;
    final parametry = <String, String>{
      'response_type': 'code',
      'client_id': prvni ? SiwcKonstanty.dynamickyClientId : profil.clientId!,
      'redirect_uri': redirectUri,
      'scope': SiwcKonstanty.scopes.join(' '),
      'resource': SiwcKonstanty.resource,
      'state': pokus.state,
      'nonce': pokus.nonce,
      'code_challenge': pokus.codeChallenge,
      'code_challenge_method': 'S256',
      'ext_agent_host_id': profil.extAgentHostId,
      if (prvni) 'agent_name_hint': SiwcKonstanty.agentNameHint,
      if (!prvni && profil.idToken != null) 'id_token_hint': profil.idToken!,
      if (!prvni && profil.email != null) 'login_hint': profil.email!,
    };
    // ⭐ Mezery jako %20 (ne `+`) — každá hodnota zvlášť URL-encoded.
    final dotaz = parametry.entries
        .map(
          (e) =>
              '${Uri.encodeComponent(e.key)}=${Uri.encodeComponent(e.value)}',
        )
        .join('&');
    return Uri.parse('${SiwcKonstanty.authorizeUrl}?$dotaz');
  }

  // ─────────────────────────────────────────────────────── přihlášení ──

  /// Celé přihlášení: posluchač → prohlížeč → callback → výměna kódu →
  /// ověření ID tokenu → uložení. Chyba ⇒ [SiwcChyba] s důvodem (DK11).
  Future<SiwcProfil> prihlasit({
    SiwcLoopbackTexty texty = const SiwcLoopbackTexty(),
  }) async {
    // Předchozí nedokončený pokus zavřít (jeho `prihlasit` skončí zrušením).
    await _aktivniLoopback?.zrusit();

    var p = await _nacistNeboSmazat();
    if (p == null) {
      p = SiwcProfil(extAgentHostId: _noveHostId());
      // ⭐ Host id hned uložit — opakovaný pokus musí poslat stejné.
      await _poRade(() => _uloziste.ulozit(p!));
    }
    final prvni = p.clientId == null;
    final pokus = SiwcPokus.novy(_nahoda);

    final lb = await SiwcLoopback.spustit(
      ocekavanyState: pokus.state,
      ocekavanyClientId: p.clientId,
      vyzadovatClientId: prvni,
      preferovanyPort: _port,
      limit: _limit,
      texty: texty,
    );
    _aktivniLoopback = lb;
    SiwcLog.udalost(prvni ? 'prihlaseni_start_prvni' : 'prihlaseni_start');
    try {
      final url = sestavitAuthorizeUrl(
        profil: p,
        pokus: pokus,
        redirectUri: lb.redirectUri,
      );
      var otevreno = false;
      try {
        otevreno = await _otevrit(url);
      } catch (_) {
        otevreno = false;
      }
      if (!otevreno) {
        SiwcLog.udalost('prohlizec_nejde');
        throw const SiwcChyba(SiwcDuvod.prohlizecNejde);
      }

      final cb = await lb.vysledek;
      final clientId = cb.clientId ?? p.clientId!;
      if (prvni) {
        // ⭐ Vydaný client_id uložit HNED — i když výměna kódu selže, další
        // pokus už ⛔ nevytváří novou aplikaci v ChatGPT (návrh §1.2 krok 6).
        p = p.copyWith(clientId: clientId);
        final ulozit = p;
        await _poRade(() => _uloziste.ulozit(ulozit));
      }

      final tokeny = await _vymenitKod(
        code: cb.code,
        verifier: pokus.codeVerifier,
        redirectUri: lb.redirectUri,
        clientId: clientId,
      );
      final idToken = tokeny.idToken;
      if (idToken == null) {
        throw const SiwcChyba(SiwcDuvod.neocekavanaOdpoved, kod: 'id_token');
      }
      final udaje = await _overovac.overit(
        idToken,
        clientId: clientId,
        nonce: pokus.nonce,
      );
      if (p.sub != null && p.sub != udaje.sub) {
        // ⛔ Jiný účet ChatGPT — uložený nepřepisovat. Nové tokeny zahodit
        // a zkusit je odvolat (jeden pokus, výsledek nerozhoduje).
        SiwcLog.udalost('prihlaseni_jiny_ucet');
        await _odvolat(tokeny.refreshToken, clientId, pokusu: 1);
        throw const SiwcChyba(SiwcDuvod.jinyUcet);
      }

      final scopes = _rozdelitScope(tokeny.scope ?? cb.scope);
      final ted = _hodiny().toUtc();
      final novy = p.copyWith(
        clientId: clientId,
        sub: udaje.sub,
        email: udaje.email,
        plan: udaje.plan,
        idToken: idToken,
        accessToken: tokeny.accessToken,
        refreshToken: tokeny.refreshToken,
        expiresAt: ted.add(Duration(seconds: tokeny.expiresIn)),
        earliestRefreshAt: tokeny.earliestRefreshAt,
        smazatEarliestRefreshAt: tokeny.earliestRefreshAt == null,
        scopes: scopes,
        smazatOdhlaseni: true,
      );
      await _poRade(() => _uloziste.ulozit(novy));
      SiwcLog.udalost(
        'prihlaseno',
        kod: scopes.contains(SiwcKonstanty.scopeDirect)
            ? 'direct_ok'
            : 'bez_direct',
      );
      return novy;
    } finally {
      if (identical(_aktivniLoopback, lb)) _aktivniLoopback = null;
      if (!lb.skonceno) await lb.zrusit();
    }
  }

  /// Tlačítko „Zrušit" během čekání na prohlížeč.
  Future<void> zrusitPrihlaseni() async => _aktivniLoopback?.zrusit();

  // ────────────────────────────────────────────────────────── obnova ──

  /// Platný access token pro Responses API (U5-6). Obnoví ho, když do konce
  /// zbývá < 5 min (ne dřív než `earliest_refresh_at`), nebo [vynutitObnovu]
  /// (jednou po 401).
  ///
  /// Chyby: [SiwcDuvod.neprihlaseno] / [SiwcDuvod.relaceVyprsela] /
  /// [SiwcDuvod.chybiOpravneni] / [SiwcDuvod.sit] / …
  Future<String> platnyAccessToken({bool vynutitObnovu = false}) async {
    var p = await _nacistNeboSmazat();
    if (p == null || !p.maTokeny) {
      throw SiwcChyba(p?.odhlasenoDuvod ?? SiwcDuvod.neprihlaseno);
    }
    if (!p.scopes.contains(SiwcKonstanty.scopeDirect)) {
      throw const SiwcChyba(SiwcDuvod.chybiOpravneni);
    }
    if (vynutitObnovu || _potrebujeObnovu(p)) {
      p = await _obnovitSerializovane(vynutit: vynutitObnovu);
    }
    return p.accessToken!;
  }

  bool _potrebujeObnovu(SiwcProfil p) {
    final ted = _hodiny().toUtc();
    final exp = p.expiresAt;
    if (exp == null) return true;
    if (!exp.isAfter(ted)) return true; // prošlý ⇒ vždy
    if (exp.difference(ted) >= SiwcKonstanty.obnovitPred) return false;
    final nejdriv = p.earliestRefreshAt;
    return nejdriv == null || !ted.isBefore(nejdriv);
  }

  /// ⭐ Obnovy jsou SERIALIZOVANÉ: souběžní volající dostanou tentýž
  /// výsledek jednoho HTTP požadavku. Dva souběžné refresh by spálily
  /// rotující refresh token (`refresh_token_reused`).
  Future<SiwcProfil> _obnovitSerializovane({required bool vynutit}) {
    final bezi = _obnova;
    if (bezi != null) return bezi;
    final f = _poRade(() => _obnovitJednou(vynutit: vynutit));
    _obnova = f;
    f.then<void>((_) {}, onError: (Object _) {}).whenComplete(() {
      if (identical(_obnova, f)) _obnova = null;
    });
    return f;
  }

  Future<SiwcProfil> _obnovitJednou({required bool vynutit}) async {
    // Číst znovu až uvnitř fronty — mezitím mohlo proběhnout odhlášení.
    final p = await _nacistNeboSmazat();
    if (p == null || !p.maTokeny) {
      throw SiwcChyba(p?.odhlasenoDuvod ?? SiwcDuvod.neprihlaseno);
    }
    if (!vynutit && !_potrebujeObnovu(p)) return p;

    final http.Response odp;
    try {
      odp = await _klient.post(
        Uri.parse(SiwcKonstanty.tokenUrl),
        headers: const <String, String>{'Accept': 'application/json'},
        // ⛔ BEZ `scope` (návrh §1.5) a bez client secretu.
        body: <String, String>{
          'grant_type': 'refresh_token',
          'client_id': p.clientId!,
          'refresh_token': p.refreshToken!,
          'resource': SiwcKonstanty.resource,
        },
      ).timeout(SiwcKonstanty.limitPozadavku);
    } catch (_) {
      // Dočasná chyba ⇒ tokeny ZŮSTÁVAJÍ.
      SiwcLog.udalost('obnova_sit');
      throw const SiwcChyba(SiwcDuvod.sit, kod: 'obnova');
    }

    if (odp.statusCode != 200) {
      final kody = _kodyChyby(odp.body);
      final terminalni = kody.firstWhere(
        SiwcKonstanty.terminalniChybyObnovy.contains,
        orElse: () => '',
      );
      if (terminalni.isNotEmpty) {
        SiwcLog.udalost(
          'obnova_terminalni',
          status: odp.statusCode,
          kod: terminalni,
        );
        await _uloziste.ulozit(
          p.bezTokenu(duvod: SiwcDuvod.relaceVyprsela, kod: terminalni),
        );
        throw SiwcChyba(
          SiwcDuvod.relaceVyprsela,
          kod: terminalni,
          httpStatus: odp.statusCode,
        );
      }
      throw _chybaOdpovedi(odp, kody, 'obnova');
    }

    final tokeny = _Tokeny.zJson(odp.body);
    final ted = _hodiny().toUtc();
    final novy = p.copyWith(
      accessToken: tokeny.accessToken,
      // Rotace: nový refresh token; když ho OpenAI nepošle, platí starý.
      refreshToken: tokeny.refreshToken ?? p.refreshToken,
      expiresAt: ted.add(Duration(seconds: tokeny.expiresIn)),
      earliestRefreshAt: tokeny.earliestRefreshAt,
      smazatEarliestRefreshAt: tokeny.earliestRefreshAt == null,
      scopes: tokeny.scope == null ? null : _rozdelitScope(tokeny.scope),
    );
    // ⭐ Všechno NAJEDNOU (access + rotovaný refresh + platnost).
    await _uloziste.ulozit(novy);
    SiwcLog.udalost('obnoveno');
    return novy;
  }

  // ─────────────────────────────────────────── nastavení asistenta ──

  /// 🤖 U5-6: nastavení asistenta uložené v profilu účtu (zvolený model,
  /// stav hledání na webu, uvítání). ⛔ Bez tokenů. `null` = žádný profil.
  Future<SiwcNastaveniAsistenta?> nastaveniAsistenta() async {
    final p = await _nacistNeboSmazat();
    if (p == null) return null;
    return SiwcNastaveniAsistenta(
      ucet: p.sub,
      model: p.model,
      webSearch: p.webSearch,
      uvitaniZobrazeno: p.uvitaniZobrazeno,
    );
  }

  /// 🤖 U5-6: uloží nastavení asistenta do profilu (atomicky, ve stejné
  /// frontě jako obnova tokenů ⇒ nepřepíše čerstvě rotovaný refresh token).
  /// Bez profilu nedělá nic. [webSearch] = `nevime` | `ano` | `ne`.
  Future<void> ulozitNastaveniAsistenta({
    String? model,
    bool smazatModel = false,
    String? webSearch,
    bool? uvitaniZobrazeno,
  }) =>
      _poRade(() async {
        final p = await _nacistNeboSmazat();
        if (p == null) return;
        await _uloziste.ulozit(
          p.copyWith(
            model: model,
            smazatModel: smazatModel,
            webSearch: webSearch,
            uvitaniZobrazeno: uvitaniZobrazeno,
          ),
        );
      });

  // ─────────────────────────────────────────────────────── odhlášení ──

  /// Odhlášení: odvolat refresh token (2–3 pokusy) → smazat tokeny.
  /// `client_id`, host id a `sub` ZŮSTÁVAJÍ (příští přihlášení nevytvoří
  /// novou aplikaci v ChatGPT). Tokeny se smažou VŽDY, i když odvolání
  /// selže ([SiwcVysledekOdhlaseni.odvolaniPotvrzeno]).
  Future<SiwcVysledekOdhlaseni> odhlasit() async {
    await _aktivniLoopback?.zrusit();
    // Probíhající obnovu nechat doběhnout, ať po odhlášení nezapíše tokeny.
    final bezi = _obnova;
    if (bezi != null) {
      try {
        await bezi;
      } catch (_) {}
    }
    return _poRade(() async {
      final p = await _nacistNeboSmazat();
      if (p == null) {
        return const SiwcVysledekOdhlaseni(odvolaniPotvrzeno: true);
      }
      var potvrzeno = true;
      final refresh = p.refreshToken;
      if (refresh != null && p.clientId != null) {
        potvrzeno = await _odvolat(refresh, p.clientId!, pokusu: 3);
      }
      await _uloziste.ulozit(p.bezTokenu());
      SiwcLog.udalost(potvrzeno ? 'odhlaseno' : 'odhlaseno_bez_potvrzeni');
      return SiwcVysledekOdhlaseni(odvolaniPotvrzeno: potvrzeno);
    });
  }

  /// Úplné zapomenutí (např. po [SiwcDuvod.jinyUcet]): odhlásit + smazat
  /// celý profil včetně vydaného `client_id` a host id.
  Future<SiwcVysledekOdhlaseni> zapomenoutVse() async {
    SiwcVysledekOdhlaseni v;
    try {
      v = await odhlasit();
    } catch (_) {
      v = const SiwcVysledekOdhlaseni(odvolaniPotvrzeno: false);
    }
    await _poRade(_uloziste.smazat);
    SiwcLog.udalost('profil_zapomenut');
    return v;
  }

  Future<bool> _odvolat(
    String? refreshToken,
    String clientId, {
    required int pokusu,
  }) async {
    if (refreshToken == null) return true;
    for (var i = 1; i <= pokusu; i++) {
      try {
        final odp = await _klient.post(
          Uri.parse(SiwcKonstanty.revokeUrl),
          body: <String, String>{
            'token': refreshToken,
            'token_type_hint': 'refresh_token',
            'client_id': clientId,
          },
        ).timeout(SiwcKonstanty.limitPozadavku);
        if (odp.statusCode == 200) return true;
        SiwcLog.udalost('odvolani_selhalo', status: odp.statusCode);
        if (odp.statusCode < 500) return false; // 4xx se opakováním nespraví
      } catch (_) {
        SiwcLog.udalost('odvolani_sit');
      }
      if (i < pokusu) await _cekej(Duration(seconds: 2 * i));
    }
    return false;
  }

  // ───────────────────────────────────────────────────── výměna kódu ──

  Future<_Tokeny> _vymenitKod({
    required String code,
    required String verifier,
    required String redirectUri,
    required String clientId,
  }) async {
    final http.Response odp;
    try {
      odp = await _klient.post(
        Uri.parse(SiwcKonstanty.tokenUrl),
        headers: const <String, String>{'Accept': 'application/json'},
        // ⭐ form-encoded; ⛔ bez client secretu (veřejný klient + PKCE).
        body: <String, String>{
          'grant_type': 'authorization_code',
          'client_id': clientId,
          'code': code,
          'code_verifier': verifier,
          'redirect_uri': redirectUri,
          'resource': SiwcKonstanty.resource,
        },
      ).timeout(SiwcKonstanty.limitPozadavku);
    } catch (_) {
      SiwcLog.udalost('vymena_sit');
      throw const SiwcChyba(SiwcDuvod.sit, kod: 'vymena');
    }
    if (odp.statusCode != 200) {
      final kody = _kodyChyby(odp.body);
      SiwcLog.udalost(
        'vymena_selhala',
        status: odp.statusCode,
        kod: kody.isEmpty ? null : kody.first,
      );
      if (odp.statusCode >= 400 &&
          odp.statusCode < 500 &&
          !kody.contains('invalid_client')) {
        throw SiwcChyba(
          SiwcDuvod.vymenaKoduOdmitnuta,
          kod: SiwcLog.bezpecnyKod(kody.isEmpty ? null : kody.first),
          httpStatus: odp.statusCode,
        );
      }
      throw _chybaOdpovedi(odp, kody, 'vymena');
    }
    final t = _Tokeny.zJson(odp.body);
    if (t.refreshToken == null) {
      // Bez refresh tokenu by přihlášení za hodinu potichu skončilo.
      throw const SiwcChyba(SiwcDuvod.neocekavanaOdpoved, kod: 'refresh_token');
    }
    return t;
  }

  // ───────────────────────────────────────────────────────── pomocné ──

  static SiwcChyba _chybaOdpovedi(
    http.Response odp,
    List<String> kody,
    String kde,
  ) {
    if (kody.contains('invalid_client')) {
      return SiwcChyba(
        SiwcDuvod.chybaKonfigurace,
        kod: 'invalid_client',
        httpStatus: odp.statusCode,
      );
    }
    if (odp.statusCode >= 500) {
      SiwcLog.udalost('${kde}_5xx', status: odp.statusCode);
      return SiwcChyba(
        SiwcDuvod.serverOpenAi,
        kod: kde,
        httpStatus: odp.statusCode,
      );
    }
    return SiwcChyba(
      SiwcDuvod.neocekavanaOdpoved,
      kod: SiwcLog.bezpecnyKod(kody.isEmpty ? kde : kody.first),
      httpStatus: odp.statusCode,
    );
  }

  /// Kódy chyby z těla odpovědi (`error` jako text i jako objekt
  /// `{code, type}`). ⛔ Nikdy celé tělo.
  static List<String> _kodyChyby(String telo) {
    final kody = <String>[];
    try {
      final j = jsonDecode(telo);
      if (j is! Map) return kody;
      void pridat(Object? v) {
        if (v is String && v.isNotEmpty && v.length <= 64) kody.add(v);
      }

      final e = j['error'];
      pridat(e);
      if (e is Map) {
        pridat(e['code']);
        pridat(e['type']);
      }
      pridat(j['code']);
      pridat(j['error_code']);
    } catch (_) {}
    return kody;
  }

  static List<String> _rozdelitScope(String? scope) => scope == null
      ? const <String>[]
      : scope.split(' ').where((s) => s.isNotEmpty).toList();

  Future<SiwcProfil?> _nacistNeboSmazat() async {
    try {
      return await _uloziste.nacist();
    } on SiwcChyba {
      await _smazatNecitelne();
      return null;
    }
  }

  Future<void> _smazatNecitelne() async {
    // ⚠️ Gotcha (návrh §1.3): po obnově zálohy může být trezor nečitelný ⇒
    // profil smazat a nabídnout nové přihlášení (⛔ ne pád).
    SiwcLog.udalost('uloziste_necitelne');
    try {
      await _uloziste.smazat();
    } catch (_) {}
  }

  /// Sériová fronta zápisů (obnova, odhlášení, uložení po přihlášení).
  Future<T> _poRade<T>(Future<T> Function() akce) {
    final c = Completer<T>();
    _fronta = _fronta.then((_) async {
      try {
        c.complete(await akce());
      } catch (e, s) {
        c.completeError(e, s);
      }
    });
    return c.future;
  }
}

/// Odpověď token endpointu. ⛔ `toString` bez tokenů.
class _Tokeny {
  const _Tokeny({
    required this.accessToken,
    required this.expiresIn,
    this.refreshToken,
    this.idToken,
    this.scope,
    this.earliestRefreshAt,
  });

  final String accessToken;
  final String? refreshToken;
  final String? idToken;
  final int expiresIn;
  final String? scope;
  final DateTime? earliestRefreshAt;

  static _Tokeny zJson(String telo) {
    final Object? j;
    try {
      j = jsonDecode(telo);
    } catch (_) {
      throw const SiwcChyba(SiwcDuvod.neocekavanaOdpoved, kod: 'json');
    }
    if (j is! Map<String, dynamic>) {
      throw const SiwcChyba(SiwcDuvod.neocekavanaOdpoved, kod: 'json');
    }
    final Map<String, dynamic> m = j;
    final at = m['access_token'];
    if (at is! String || at.isEmpty) {
      throw const SiwcChyba(
        SiwcDuvod.neocekavanaOdpoved,
        kod: 'access_token',
      );
    }
    String? s(String k) {
      final v = m[k];
      return v is String && v.isNotEmpty ? v : null;
    }

    final ei = m['expires_in'];
    return _Tokeny(
      accessToken: at,
      refreshToken: s('refresh_token'),
      idToken: s('id_token'),
      // Docs: 3600. Chybí ⇒ počítat s hodinou (401 pak vynutí obnovu).
      expiresIn: ei is num && ei > 0 ? ei.toInt() : 3600,
      scope: s('scope'),
      earliestRefreshAt: _cas(m['earliest_refresh_at']),
    );
  }

  /// ❔ `earliest_refresh_at` docs nedefinují — bereme epoch sekundy /
  /// milisekundy nebo ISO 8601. Nečitelné ⇒ `null` (žádné omezení).
  static DateTime? _cas(Object? v) {
    if (v is num) {
      final n = v.toDouble();
      if (n > 1e11) {
        return DateTime.fromMillisecondsSinceEpoch(n.round(), isUtc: true);
      }
      if (n > 1e9) {
        return DateTime.fromMillisecondsSinceEpoch(
          (n * 1000).round(),
          isUtc: true,
        );
      }
      return null;
    }
    if (v is String) {
      final cislo = num.tryParse(v);
      if (cislo != null) return _cas(cislo);
      return DateTime.tryParse(v)?.toUtc();
    }
    return null;
  }

  @override
  String toString() => '_Tokeny(…)';
}
