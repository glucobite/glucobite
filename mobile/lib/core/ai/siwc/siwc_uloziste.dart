import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';

/// 🤖 U5-3: profil „Sign in with ChatGPT" v telefonu (návrh §1.3).
///
/// ⭐ Jeden účet, jeden klíč [SiwcUloziste.klic] = JSON zapisovaný NAJEDNOU
/// (atomicky) — rotující refresh token se nesmí rozejít s access tokenem.
///
/// ⛔ Tokeny NIKDY do `shared_preferences`, logů, `AppErrorLog` (posílá se
/// na náš server!), analytiky, schránky ani URL. `toString` je bez tajemství.
class SiwcProfil {
  const SiwcProfil({
    required this.extAgentHostId,
    this.clientId,
    this.sub,
    this.email,
    this.plan,
    this.idToken,
    this.accessToken,
    this.refreshToken,
    this.expiresAt,
    this.earliestRefreshAt,
    this.scopes = const <String>[],
    this.odhlasenoDuvod,
    this.odhlasenoKod,
    this.model,
    this.uvitaniZobrazeno = false,
    this.webSearch = 'nevime',
  });

  static const int verze = 1;

  /// `urn:uuid:<v4>` — jednou na instalaci (resp. na účet GlucoBite v
  /// telefonu; přepnutí účtu profil maže celý = „čerstvý telefon").
  final String extAgentHostId;

  /// Vydaný `oaiapp_…` (z callbacku první registrace). Přežije odhlášení —
  /// příští přihlášení ⛔ nevytváří novou aplikaci v ChatGPT.
  final String? clientId;
  final String? sub;
  final String? email;

  /// ❔ Plán ChatGPT z ID tokenu (`chatgpt_plan_type`), jen když ho OpenAI
  /// pošle. Jen pro zobrazení.
  final String? plan;

  /// Poslední ověřený ID token — posílá se jako `id_token_hint` (smí být
  /// prošlý). ⛔ Není to přístupový token k API.
  final String? idToken;
  final String? accessToken;
  final String? refreshToken;
  final DateTime? expiresAt;
  final DateTime? earliestRefreshAt;
  final List<String> scopes;

  /// Proč jsme byli odhlášeni bez vůle uživatele (DK11) — přežije restart.
  final SiwcDuvod? odhlasenoDuvod;
  final String? odhlasenoKod;

  // Pro U5-6 / U5-7 (návrh §1.3) — tady se jen přenášejí.
  final String? model;
  final bool uvitaniZobrazeno;
  final String webSearch;

  bool get maTokeny => accessToken != null && refreshToken != null;

  SiwcProfil copyWith({
    String? clientId,
    String? sub,
    String? email,
    String? plan,
    String? idToken,
    String? accessToken,
    String? refreshToken,
    DateTime? expiresAt,
    DateTime? earliestRefreshAt,
    List<String>? scopes,
    String? model,
    bool? uvitaniZobrazeno,
    String? webSearch,
    bool smazatEarliestRefreshAt = false,
    bool smazatOdhlaseni = false,
    bool smazatModel = false,
  }) =>
      SiwcProfil(
        extAgentHostId: extAgentHostId,
        clientId: clientId ?? this.clientId,
        sub: sub ?? this.sub,
        email: email ?? this.email,
        plan: plan ?? this.plan,
        idToken: idToken ?? this.idToken,
        accessToken: accessToken ?? this.accessToken,
        refreshToken: refreshToken ?? this.refreshToken,
        expiresAt: expiresAt ?? this.expiresAt,
        earliestRefreshAt: smazatEarliestRefreshAt
            ? null
            : (earliestRefreshAt ?? this.earliestRefreshAt),
        scopes: scopes ?? this.scopes,
        odhlasenoDuvod: smazatOdhlaseni ? null : odhlasenoDuvod,
        odhlasenoKod: smazatOdhlaseni ? null : odhlasenoKod,
        model: smazatModel ? null : (model ?? this.model),
        uvitaniZobrazeno: uvitaniZobrazeno ?? this.uvitaniZobrazeno,
        webSearch: webSearch ?? this.webSearch,
      );

  /// Odhlášení: pryč přístupové tokeny; zůstává host id, `client_id`, `sub`,
  /// e-mail a ID token (jen jako nápověda pro příští přihlášení, návrh §1.2).
  SiwcProfil bezTokenu({SiwcDuvod? duvod, String? kod}) => SiwcProfil(
        extAgentHostId: extAgentHostId,
        clientId: clientId,
        sub: sub,
        email: email,
        plan: plan,
        idToken: idToken,
        scopes: const <String>[],
        odhlasenoDuvod: duvod,
        odhlasenoKod: kod,
        model: model,
        uvitaniZobrazeno: uvitaniZobrazeno,
        webSearch: webSearch,
      );

  Map<String, dynamic> toJson() => <String, dynamic>{
        'verze': verze,
        'ext_agent_host_id': extAgentHostId,
        'client_id': clientId,
        'sub': sub,
        'email': email,
        'plan': plan,
        'id_token': idToken,
        'access_token': accessToken,
        'refresh_token': refreshToken,
        'expires_at': expiresAt?.toUtc().toIso8601String(),
        'earliest_refresh_at': earliestRefreshAt?.toUtc().toIso8601String(),
        'scopes': scopes,
        'odhlaseno_duvod': odhlasenoDuvod?.name,
        'odhlaseno_kod': odhlasenoKod,
        'model': model,
        'uvitani_zobrazeno': uvitaniZobrazeno,
        'web_search': webSearch,
      };

  static SiwcProfil fromJson(Map<String, dynamic> j) {
    final host = j['ext_agent_host_id'];
    if (host is! String || host.isEmpty) {
      throw const FormatException('ext_agent_host_id');
    }
    String? s(String k) {
      final v = j[k];
      return v is String && v.isNotEmpty ? v : null;
    }

    DateTime? d(String k) {
      final v = s(k);
      return v == null ? null : DateTime.tryParse(v)?.toUtc();
    }

    final duvodJmeno = s('odhlaseno_duvod');
    SiwcDuvod? duvod;
    for (final dv in SiwcDuvod.values) {
      if (dv.name == duvodJmeno) duvod = dv;
    }
    final sc = j['scopes'];
    return SiwcProfil(
      extAgentHostId: host,
      clientId: s('client_id'),
      sub: s('sub'),
      email: s('email'),
      plan: s('plan'),
      idToken: s('id_token'),
      accessToken: s('access_token'),
      refreshToken: s('refresh_token'),
      expiresAt: d('expires_at'),
      earliestRefreshAt: d('earliest_refresh_at'),
      scopes: sc is List ? sc.whereType<String>().toList() : const <String>[],
      odhlasenoDuvod: duvod,
      odhlasenoKod: s('odhlaseno_kod'),
      model: s('model'),
      uvitaniZobrazeno: j['uvitani_zobrazeno'] == true,
      webSearch: s('web_search') ?? 'nevime',
    );
  }

  /// ⛔ Bez tokenů a e-mailu.
  @override
  String toString() => 'SiwcProfil(clientId: ${clientId != null}, '
      'tokeny: $maTokeny)';
}

/// Čtení a zápis [SiwcProfil] ve `FlutterSecureStorage`.
class SiwcUloziste {
  SiwcUloziste({FlutterSecureStorage? trezor})
      : _trezor = trezor ?? const FlutterSecureStorage();

  /// ⭐ Jméno klíče je i v `AccountSwitchCleanup.trezorOsobni` (přepnutí
  /// účtu GlucoBite = ChatGPT účet předchozího člověka pryč).
  static const String klic = 'siwc_profil_v1';

  final FlutterSecureStorage _trezor;

  /// `null` = nic uloženo. Nečitelné úložiště / poškozený JSON ⇒
  /// [SiwcChyba] s [SiwcDuvod.ulozisteNecitelne] (⛔ ne pád).
  Future<SiwcProfil?> nacist() async {
    String? surovy;
    try {
      surovy = await _trezor.read(key: klic);
    } catch (_) {
      throw const SiwcChyba(SiwcDuvod.ulozisteNecitelne, kod: 'cteni');
    }
    if (surovy == null || surovy.isEmpty) return null;
    try {
      final j = jsonDecode(surovy);
      if (j is! Map<String, dynamic>) throw const FormatException('json');
      return SiwcProfil.fromJson(j);
    } catch (_) {
      throw const SiwcChyba(SiwcDuvod.ulozisteNecitelne, kod: 'json');
    }
  }

  Future<void> ulozit(SiwcProfil profil) =>
      _trezor.write(key: klic, value: jsonEncode(profil.toJson()));

  Future<void> smazat() => _trezor.delete(key: klic);
}
