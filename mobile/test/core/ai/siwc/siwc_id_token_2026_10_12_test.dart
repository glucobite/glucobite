// 🤖 U5-3 + U5-4 (12. 10. 2026): ověření ID tokenu OpenAI — podpis RS256
// proti JWKS (vlastní RSA klíč + falešná JWKS) a claims.
//
// Dnes padá: `siwc_id_token.dart` na HEAD 550380f3 neexistuje (kompilace).

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_id_token.dart';

import 'siwc_pomocnik.dart';

Matcher _padaNa(String kod) => throwsA(
      isA<SiwcChyba>()
          .having((e) => e.duvod, 'duvod', SiwcDuvod.neplatnyIdToken)
          .having((e) => e.kod, 'kod', kod),
    );

void main() {
  late RsaKlic klic;
  late RsaKlic cizi;
  late FalesnaOpenAi openAi;
  late SiwcIdTokenOverovac overovac;

  setUpAll(() {
    klic = RsaKlic.novy('kid-1', 1);
    cizi = RsaKlic.novy('kid-1', 99); // stejný kid, jiný klíč
  });

  setUp(() {
    openAi = FalesnaOpenAi(klic);
    overovac = SiwcIdTokenOverovac(jwks: SiwcJwks(klient: openAi.klient()));
  });

  test('platny_token_projde_a_vrati_sub_email_plan_2026_10_12', () async {
    final t = klic.podepsat(obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1'));
    final u = await overovac.overit(t, clientId: 'oaiapp_1', nonce: 'N1');
    expect(u.sub, 'user-abc');
    expect(u.email, 'pacient@example.com');
    expect(u.plan, 'plus');
    expect(u.aud, contains('oaiapp_1'));
  });

  test('podpis_cizim_klicem_neprojde_2026_10_12', () async {
    final t = cizi.podepsat(obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1'));
    await expectLater(
      overovac.overit(t, clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('podpis'),
    );
  });

  test('zmeneny_obsah_po_podpisu_neprojde_2026_10_12', () async {
    final t = klic.podepsat(obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1'));
    final casti = t.split('.');
    final podvrh = b64u(
      utf8.encode(
        jsonEncode(
          obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1', sub: 'utocnik'),
        ),
      ),
    );
    await expectLater(
      overovac.overit(
        '${casti[0]}.$podvrh.${casti[2]}',
        clientId: 'oaiapp_1',
        nonce: 'N1',
      ),
      _padaNa('podpis'),
    );
  });

  test('alg_none_se_odmitne_2026_10_12', () async {
    final h = b64u(utf8.encode(jsonEncode({'alg': 'none'})));
    final p = b64u(
      utf8.encode(jsonEncode(obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1'))),
    );
    await expectLater(
      overovac.overit('$h.$p.', clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('alg'),
    );
  });

  test('spatny_prijemce_aud_neprojde_2026_10_12', () async {
    final t = klic.podepsat(obsahIdTokenu(aud: 'oaiapp_cizi', nonce: 'N1'));
    await expectLater(
      overovac.overit(t, clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('aud'),
    );
  });

  test('prosly_token_neprojde_ani_s_toleranci_60_s_2026_10_12', () async {
    final t = klic.podepsat(
      obsahIdTokenu(
        aud: 'oaiapp_1',
        nonce: 'N1',
        exp: DateTime.now().subtract(const Duration(minutes: 2)),
      ),
    );
    await expectLater(
      overovac.overit(t, clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('exp'),
    );
  });

  test('spatny_nonce_neprojde_2026_10_12', () async {
    final t = klic.podepsat(obsahIdTokenu(aud: 'oaiapp_1', nonce: 'STARY'));
    await expectLater(
      overovac.overit(t, clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('nonce'),
    );
  });

  test('spatny_vydavatel_iss_neprojde_2026_10_12', () async {
    final t = klic.podepsat(
      obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1', iss: 'https://zly.example'),
    );
    await expectLater(
      overovac.overit(t, clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('iss'),
    );
  });

  test('neznamy_kid_stahne_jwks_jen_jednou_znovu_2026_10_12', () async {
    final t1 = klic.podepsat(obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1'));
    await overovac.overit(t1, clientId: 'oaiapp_1', nonce: 'N1');
    expect(openAi.pocetJwks, 1);
    // druhé ověření se známým kid ⇒ z keše
    await overovac.overit(t1, clientId: 'oaiapp_1', nonce: 'N1');
    expect(openAi.pocetJwks, 1);
    // neznámý kid ⇒ jedno nové stažení, pak chyba
    final t2 = klic.podepsat(
      obsahIdTokenu(aud: 'oaiapp_1', nonce: 'N1'),
      hlavicka: {'alg': 'RS256', 'kid': 'kid-neznamy'},
    );
    await expectLater(
      overovac.overit(t2, clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('kid'),
    );
    expect(openAi.pocetJwks, 2);
  });

  test('nesmysl_misto_tokenu_je_chyba_formatu_2026_10_12', () async {
    await expectLater(
      overovac.overit('abc', clientId: 'oaiapp_1', nonce: 'N1'),
      _padaNa('format'),
    );
  });
}
