/// 🤖 U5-3 (12. 10. 2026): konstanty „Sign in with ChatGPT" (SIWC, open-source
/// cesta s dynamickou registrací).
///
/// Zdroj: `https://auth.openai.com/.well-known/openid-configuration`
/// (ověřeno 11. 10. 2026) + návrh `docs/NAVRH-U5-AI-ASISTENT-SIWC-2026-10.md`
/// §1.1. ⛔ Nic z toho není tajné — tajné jsou jen tokeny (viz
/// `siwc_uloziste.dart`).
///
/// ⛔ Tokeny OpenAI NIKDY na server GlucoBite ani do `ApiClient` / dio —
/// celé přihlášení běží jen v telefonu přes samostatný `package:http` klient.
abstract final class SiwcKonstanty {
  static const String issuer = 'https://auth.openai.com';
  static const String authorizeUrl =
      'https://auth.openai.com/api/accounts/authorize';
  static const String tokenUrl =
      'https://auth.openai.com/api/accounts/oauth/token';
  static const String revokeUrl =
      'https://auth.openai.com/api/accounts/oauth/revoke';
  static const String jwksUrl = 'https://auth.openai.com/.well-known/jwks.json';

  /// Oprávnění, o která žádáme. ⭐ `chatgpt.tokens.use.direct` = smíme
  /// čerpat z plánu ChatGPT uživatele (bez něj asistent nesmí volat API).
  static const List<String> scopes = <String>[
    'openid',
    'profile',
    'email',
    'offline_access',
    'resource.invoke',
    'chatgpt.tokens.use.direct',
  ];

  /// Oprávnění, bez kterého je asistent vypnutý (DK11: řekneme proč).
  static const String scopeDirect = 'chatgpt.tokens.use.direct';

  static const String resource = 'https://api.openai.com/v1';

  /// První přihlášení = dynamická registrace; OpenAI pak vrátí vlastní
  /// `client_id` (`oaiapp_…`) v callbacku.
  static const String dynamickyClientId = 'dynamic_agent_client';

  /// Posílá se JEN při první registraci (všude stejný).
  static const String agentNameHint = 'GlucoBite';

  /// Loopback: ⛔ ne `localhost`, schéma / host / cesta pevné, mění se jen port.
  static const String redirectHost = '127.0.0.1';
  static const String redirectCesta = '/auth/callback';
  static const int preferovanyPort = 1455;

  /// Jak dlouho čeká posluchač na návrat z prohlížeče (návrh §1.6).
  static const Duration limitPrihlaseni = Duration(minutes: 5);

  /// Tolerance posunu hodin telefonu při kontrole `exp` (návrh §1.4).
  static const Duration toleranceHodin = Duration(seconds: 60);

  /// Obnovit access token, když do konce platnosti zbývá méně (návrh §1.5).
  static const Duration obnovitPred = Duration(minutes: 5);

  /// Časový limit jednoho HTTP požadavku na OpenAI.
  static const Duration limitPozadavku = Duration(seconds: 30);

  /// Jak dlouho věříme stažené sadě klíčů (JWKS).
  static const Duration platnostJwks = Duration(hours: 12);

  /// Chyby obnovy, po kterých se tokeny musí zahodit (návrh §1.5).
  static const Set<String> terminalniChybyObnovy = <String>{
    'invalid_grant',
    'invalid_refresh_token',
    'token_expired',
    'refresh_token_expired',
    'refresh_token_invalidated',
    'refresh_token_reused',
  };

  static String redirectUri(int port) =>
      'http://$redirectHost:$port$redirectCesta';
}
