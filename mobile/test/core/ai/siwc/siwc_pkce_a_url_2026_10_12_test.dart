// 🤖 U5-3 (12. 10. 2026): PKCE S256 a authorize URL „Sign in with ChatGPT".
//
// Dnes padá: `lib/core/ai/siwc/` na HEAD 550380f3 neexistuje (kompilace).
// Po U5-3 projde.

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';
import 'package:mobile/core/ai/siwc/siwc_pkce.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';

void main() {
  group('PKCE S256 (RFC 7636)', () {
    test('testovaci_vektor_rfc7636_dava_spravny_challenge_2026_10_12', () {
      // RFC 7636 příloha B.
      expect(
        SiwcPkce.challengeZ('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'),
        'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
      );
    });

    test('novy_pokus_ma_verifier_43_znaku_bez_vyplne_a_nove_hodnoty_2026_10_12',
        () {
      final a = SiwcPokus.novy();
      final b = SiwcPokus.novy();
      expect(a.codeVerifier.length, 43);
      expect(a.codeVerifier, matches(RegExp(r'^[A-Za-z0-9_-]+$')));
      expect(a.codeChallenge, SiwcPkce.challengeZ(a.codeVerifier));
      expect(a.codeChallenge.contains('='), isFalse);
      // ⭐ každý pokus nové state / nonce / verifier
      expect(a.state, isNot(b.state));
      expect(a.nonce, isNot(b.nonce));
      expect(a.codeVerifier, isNot(b.codeVerifier));
      expect(a.state, isNot(a.nonce));
    });

    test('pokus_neprozradi_tajemstvi_pres_tostring_2026_10_12', () {
      final a = SiwcPokus.novy();
      expect(a.toString().contains(a.codeVerifier), isFalse);
      expect(a.toString().contains(a.state), isFalse);
    });
  });

  group('authorize URL', () {
    final pokus = SiwcPokus(
      codeVerifier: 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk',
      state: 'STAV1',
      nonce: 'NONCE1',
    );
    const redirect = 'http://127.0.0.1:1455/auth/callback';
    const host = 'urn:uuid:0b6f6b4e-1c5a-4d4c-9f2e-1a2b3c4d5e6f';

    test('prvni_registrace_posila_dynamic_client_a_agent_name_hint_2026_10_12',
        () {
      final url = SiwcSluzba.sestavitAuthorizeUrl(
        profil: const SiwcProfil(extAgentHostId: host),
        pokus: pokus,
        redirectUri: redirect,
      );
      expect(
        '${url.scheme}://${url.host}${url.path}',
        SiwcKonstanty.authorizeUrl,
      );
      final q = url.queryParameters;
      expect(q['client_id'], 'dynamic_agent_client');
      expect(q['agent_name_hint'], 'GlucoBite');
      expect(q['ext_agent_host_id'], host);
      expect(q['response_type'], 'code');
      expect(q['redirect_uri'], redirect);
      expect(
        q['scope'],
        'openid profile email offline_access resource.invoke '
        'chatgpt.tokens.use.direct',
      );
      expect(q['resource'], 'https://api.openai.com/v1');
      expect(q['state'], 'STAV1');
      expect(q['nonce'], 'NONCE1');
      expect(q['code_challenge'], 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM');
      expect(q['code_challenge_method'], 'S256');
      expect(q.containsKey('id_token_hint'), isFalse);
      expect(q.containsKey('login_hint'), isFalse);
      // ⛔ verifier nikdy do URL
      expect(url.toString().contains(pokus.codeVerifier), isFalse);
      // mezery jako %20, ne `+`
      expect(url.query.contains('+'), isFalse);
    });

    test('opakovane_prihlaseni_posila_vydany_client_id_a_id_token_hint_2026_10_12',
        () {
      final url = SiwcSluzba.sestavitAuthorizeUrl(
        profil: const SiwcProfil(
          extAgentHostId: host,
          clientId: 'oaiapp_123',
          idToken: 'stary.id.token',
          email: 'pacient@example.com',
        ),
        pokus: pokus,
        redirectUri: redirect,
      );
      final q = url.queryParameters;
      expect(q['client_id'], 'oaiapp_123');
      expect(q['id_token_hint'], 'stary.id.token');
      expect(q['login_hint'], 'pacient@example.com');
      expect(q['ext_agent_host_id'], host);
      // ⛔ bez agent_name_hint při opakovaném přihlášení
      expect(q.containsKey('agent_name_hint'), isFalse);
    });
  });
}
