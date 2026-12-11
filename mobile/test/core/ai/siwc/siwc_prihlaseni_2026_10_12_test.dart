// 🤖 U5-3 + U5-5 (12. 10. 2026): celé přihlášení „Sign in with ChatGPT"
// (falešná OpenAI přes MockClient + skutečný loopback), výměna kódu, obnova
// (serializace, rotace, terminální chyby), odhlášení + revoke, úklid při
// přepnutí účtu.
//
// Dnes padá: `lib/core/ai/siwc/` na HEAD 550380f3 neexistuje (kompilace).

import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_cubit.dart';
import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';
import 'package:mobile/core/ai/siwc/siwc_pkce.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';

import 'siwc_pomocnik.dart';

Matcher _chyba(SiwcDuvod d) =>
    throwsA(isA<SiwcChyba>().having((e) => e.duvod, 'duvod', d));

void main() {
  late RsaKlic klic;
  late FalesnaOpenAi openAi;
  late FalesnyProhlizec prohlizec;
  late TrezorVPameti trezor;
  late SiwcUloziste uloziste;
  late List<Duration> cekani;

  setUpAll(() => klic = RsaKlic.novy('kid-1', 1));

  setUp(() {
    openAi = FalesnaOpenAi(klic);
    prohlizec = FalesnyProhlizec(openAi);
    trezor = TrezorVPameti();
    uloziste = SiwcUloziste(trezor: trezor);
    cekani = <Duration>[];
  });

  SiwcSluzba sluzba({DateTime Function()? hodiny}) => SiwcSluzba(
        klient: openAi.klient(),
        uloziste: uloziste,
        otevritProhlizec: prohlizec.otevrit,
        hodiny: hodiny,
        cekej: (d) async => cekani.add(d),
        noveHostId: () => 'urn:uuid:11111111-2222-4333-8444-555555555555',
        preferovanyPort: 0,
        limitPrihlaseni: const Duration(seconds: 20),
      );

  Map<String, dynamic> ulozeny() =>
      jsonDecode(trezor.data[SiwcUloziste.klic]!) as Map<String, dynamic>;

  /// Profil přímo v trezoru (pro testy obnovy / odhlášení).
  Future<void> ulozPrihlaseny({
    DateTime? expiresAt,
    List<String>? scopes,
  }) =>
      uloziste.ulozit(
        SiwcProfil(
          extAgentHostId: 'urn:uuid:host',
          clientId: 'oaiapp_test123',
          sub: 'user-abc',
          email: 'pacient@example.com',
          idToken: 'stary.id.token',
          accessToken: 'AT_STARY',
          refreshToken: 'RT_STARY',
          expiresAt: expiresAt ??
              DateTime.now().toUtc().add(const Duration(minutes: 1)),
          scopes: scopes ?? SiwcKonstanty.scopes,
        ),
      );

  group('přihlášení', () {
    test('prvni_prihlaseni_ulozi_vydany_client_id_tokeny_a_host_id_2026_10_12',
        () async {
      final p = await sluzba().prihlasit();
      expect(p.clientId, 'oaiapp_test123');
      expect(p.sub, 'user-abc');
      expect(p.email, 'pacient@example.com');
      expect(p.plan, 'plus');
      expect(p.accessToken, 'AT_TAJNY_1');
      expect(p.refreshToken, 'RT_TAJNY_1');
      expect(prohlizec.posledniStatus ?? await _status(prohlizec), 200);

      final j = ulozeny();
      expect(
        j['ext_agent_host_id'],
        'urn:uuid:11111111-2222-4333-8444-555555555555',
      );
      expect(j['client_id'], 'oaiapp_test123');
      expect(j['access_token'], 'AT_TAJNY_1');
      expect(j['refresh_token'], 'RT_TAJNY_1');
      expect(
        (j['scopes'] as List).contains('chatgpt.tokens.use.direct'),
        isTrue,
      );
      final stav = SiwcSluzba.stavZProfilu(p) as SiwcPrihlaseno;
      expect(stav.asistentPovolen, isTrue);
      expect(stav.email, 'pacient@example.com');
    });

    test('vymena_kodu_je_form_encoded_s_resource_a_bez_secretu_2026_10_12',
        () async {
      await sluzba().prihlasit();
      final r = openAi.tokenPozadavky().single;
      expect(r.method, 'POST');
      expect(
        r.headers['content-type'],
        startsWith('application/x-www-form-urlencoded'),
      );
      final f = r.bodyFields;
      final authorize = prohlizec.otevreno.single.queryParameters;
      expect(f['grant_type'], 'authorization_code');
      expect(f['client_id'], 'oaiapp_test123'); // vydaný, ne dynamic
      expect(f['code'], 'KOD_TAJNY_123');
      expect(f['redirect_uri'], authorize['redirect_uri']);
      expect(f['resource'], 'https://api.openai.com/v1');
      expect(f['code_verifier']!.length, 43);
      // PKCE: verifier sedí k challenge z authorize URL
      expect(
        authorize['code_challenge'],
        SiwcPkce.challengeZ(f['code_verifier']!),
      );
      expect(f.containsKey('client_secret'), isFalse);
      expect(r.headers.containsKey('authorization'), isFalse);
    });

    test('opakovane_prihlaseni_pouzije_vydany_client_id_a_hint_2026_10_12',
        () async {
      final s = sluzba();
      await s.prihlasit();
      await s.odhlasit();
      await s.prihlasit();
      final q = prohlizec.otevreno.last.queryParameters;
      expect(q['client_id'], 'oaiapp_test123');
      expect(q.containsKey('agent_name_hint'), isFalse);
      expect(q['id_token_hint'], isNotNull);
      expect(
        q['ext_agent_host_id'],
        prohlizec.otevreno.first.queryParameters['ext_agent_host_id'],
      );
    });

    test('jiny_client_id_v_callbacku_opakovaneho_se_odmitne_2026_10_12',
        () async {
      final s = sluzba();
      await s.prihlasit();
      await s.odhlasit();
      openAi.vydanyClientId = 'oaiapp_cizi';
      await expectLater(s.prihlasit(), _chyba(SiwcDuvod.jinyClientId));
      expect(ulozeny()['client_id'], 'oaiapp_test123');
      expect(ulozeny()['access_token'], isNull);
    });

    test('jiny_ucet_chatgpt_neprepise_ulozeny_2026_10_12', () async {
      final s = sluzba();
      await s.prihlasit();
      await s.odhlasit();
      openAi.sub = 'user-jiny';
      await expectLater(s.prihlasit(), _chyba(SiwcDuvod.jinyUcet));
      expect(ulozeny()['sub'], 'user-abc');
      expect(ulozeny()['access_token'], isNull);
    });

    test('bez_opravneni_direct_zustane_prihlaseno_ale_asistent_ne_2026_10_12',
        () async {
      openAi.scope = 'openid profile email offline_access';
      final s = sluzba();
      final p = await s.prihlasit();
      final stav = SiwcSluzba.stavZProfilu(p) as SiwcPrihlaseno;
      expect(stav.asistentPovolen, isFalse);
      await expectLater(
        s.platnyAccessToken(),
        _chyba(SiwcDuvod.chybiOpravneni),
      );
    });

    test('zamitnuti_v_chatgpt_vrati_duvod_a_nic_neulozi_2026_10_12', () async {
      prohlizec.dotaz = (u) => {
            'error': 'access_denied',
            'state': u.queryParameters['state']!,
          };
      await expectLater(
        sluzba().prihlasit(),
        _chyba(SiwcDuvod.zrusenoVChatGpt),
      );
      expect(openAi.tokenPozadavky(), isEmpty);
      expect(ulozeny()['access_token'], isNull);
    });

    test('prohlizec_nejde_otevrit_rekne_proc_2026_10_12', () async {
      final s = SiwcSluzba(
        klient: openAi.klient(),
        uloziste: uloziste,
        otevritProhlizec: (_) async => false,
        preferovanyPort: 0,
      );
      await expectLater(s.prihlasit(), _chyba(SiwcDuvod.prohlizecNejde));
    });

    test('vymena_kodu_invalid_grant_je_odmitnuti_2026_10_12', () async {
      openAi.odpovedVymeny = (400, jsonEncode({'error': 'invalid_grant'}));
      await expectLater(
        sluzba().prihlasit(),
        _chyba(SiwcDuvod.vymenaKoduOdmitnuta),
      );
      // ⭐ vydaný client_id je uložený i tak (další pokus ⛔ nová registrace)
      expect(ulozeny()['client_id'], 'oaiapp_test123');
    });

    test('necitelny_trezor_se_smaze_a_stav_rekne_proc_2026_10_12', () async {
      trezor.data[SiwcUloziste.klic] = '{rozbite';
      final stav = await sluzba().stav();
      expect(stav, isA<SiwcNeprihlaseno>());
      expect(
        (stav as SiwcNeprihlaseno).duvod,
        SiwcDuvod.ulozisteNecitelne,
      );
      expect(trezor.data.containsKey(SiwcUloziste.klic), isFalse);
    });
  });

  group('obnova', () {
    test('dve_soubezne_obnovy_udelaji_jediny_pozadavek_2026_10_12', () async {
      await ulozPrihlaseny(); // vyprší za 1 min ⇒ obnova
      openAi.brzdaObnovy = Completer<void>();
      final s = sluzba();
      final a = s.platnyAccessToken();
      final b = s.platnyAccessToken();
      await Future<void>.delayed(const Duration(milliseconds: 50));
      openAi.brzdaObnovy!.complete();
      final vysledky = await Future.wait([a, b]);
      expect(vysledky, ['AT_TAJNY_1', 'AT_TAJNY_1']);
      expect(openAi.tokenPozadavky().length, 1);
    });

    test('obnova_neposila_scope_a_ulozi_rotovany_refresh_2026_10_12',
        () async {
      await ulozPrihlaseny();
      final t = await sluzba().platnyAccessToken();
      expect(t, 'AT_TAJNY_1');
      final f = openAi.tokenPozadavky().single.bodyFields;
      expect(f['grant_type'], 'refresh_token');
      expect(f['refresh_token'], 'RT_STARY');
      expect(f['client_id'], 'oaiapp_test123');
      expect(f['resource'], 'https://api.openai.com/v1');
      expect(f.containsKey('scope'), isFalse);
      expect(ulozeny()['refresh_token'], 'RT_TAJNY_1');
      expect(ulozeny()['access_token'], 'AT_TAJNY_1');
    });

    test('platny_token_se_neobnovuje_zbytecne_2026_10_12', () async {
      await ulozPrihlaseny(
        expiresAt: DateTime.now().toUtc().add(const Duration(minutes: 30)),
      );
      expect(await sluzba().platnyAccessToken(), 'AT_STARY');
      expect(openAi.tokenPozadavky(), isEmpty);
    });

    test('refresh_token_reused_odhlasi_s_duvodem_a_necha_client_id_2026_10_12',
        () async {
      await ulozPrihlaseny();
      openAi.odpovedObnovy = (
        401,
        jsonEncode({
          'error': {'code': 'refresh_token_reused', 'message': 'x'},
        }),
      );
      final s = sluzba();
      await expectLater(
        s.platnyAccessToken(),
        _chyba(SiwcDuvod.relaceVyprsela),
      );
      final j = ulozeny();
      expect(j['access_token'], isNull);
      expect(j['refresh_token'], isNull);
      expect(j['client_id'], 'oaiapp_test123');
      expect(j['ext_agent_host_id'], 'urn:uuid:host');
      final stav = await s.stav();
      expect(stav, isA<SiwcNeprihlaseno>());
      expect((stav as SiwcNeprihlaseno).duvod, SiwcDuvod.relaceVyprsela);
      expect(stav.kod, 'refresh_token_reused');
      expect(stav.znamyUcet, isTrue);
    });

    test('invalid_grant_jako_text_je_take_terminalni_2026_10_12', () async {
      await ulozPrihlaseny();
      openAi.odpovedObnovy = (400, jsonEncode({'error': 'invalid_grant'}));
      await expectLater(
        sluzba().platnyAccessToken(),
        _chyba(SiwcDuvod.relaceVyprsela),
      );
      expect(ulozeny()['refresh_token'], isNull);
    });

    test('docasna_chyba_5xx_tokeny_necha_2026_10_12', () async {
      await ulozPrihlaseny();
      openAi.odpovedObnovy = (503, 'nedostupne');
      await expectLater(
        sluzba().platnyAccessToken(),
        _chyba(SiwcDuvod.serverOpenAi),
      );
      expect(ulozeny()['refresh_token'], 'RT_STARY');
    });

    test('invalid_client_je_chyba_konfigurace_a_tokeny_necha_2026_10_12',
        () async {
      await ulozPrihlaseny();
      openAi.odpovedObnovy = (401, jsonEncode({'error': 'invalid_client'}));
      await expectLater(
        sluzba().platnyAccessToken(),
        _chyba(SiwcDuvod.chybaKonfigurace),
      );
      expect(ulozeny()['refresh_token'], 'RT_STARY');
    });

    test('neprihlaseny_nedostane_token_2026_10_12', () async {
      await expectLater(
        sluzba().platnyAccessToken(),
        _chyba(SiwcDuvod.neprihlaseno),
      );
    });
  });

  group('odhlášení', () {
    test('odhlaseni_odvola_refresh_token_a_smaze_tokeny_2026_10_12', () async {
      await ulozPrihlaseny();
      final v = await sluzba().odhlasit();
      expect(v.odvolaniPotvrzeno, isTrue);
      final r = openAi.revokePozadavky().single;
      expect(r.bodyFields, {
        'token': 'RT_STARY',
        'token_type_hint': 'refresh_token',
        'client_id': 'oaiapp_test123',
      });
      final j = ulozeny();
      expect(j['access_token'], isNull);
      expect(j['refresh_token'], isNull);
      expect(j['client_id'], 'oaiapp_test123');
      expect(j['odhlaseno_duvod'], isNull); // odhlásil se sám
    });

    test('odvolani_5xx_zkusi_3x_a_tokeny_smaze_stejne_2026_10_12', () async {
      await ulozPrihlaseny();
      openAi.odpovedRevoke = 503;
      final v = await sluzba().odhlasit();
      expect(v.odvolaniPotvrzeno, isFalse);
      expect(openAi.revokePozadavky().length, 3);
      expect(cekani.length, 2);
      expect(ulozeny()['refresh_token'], isNull);
      expect(ulozeny()['access_token'], isNull);
    });

    test('zapomenout_vse_smaze_cely_profil_2026_10_12', () async {
      await ulozPrihlaseny();
      await sluzba().zapomenoutVse();
      expect(trezor.data.containsKey(SiwcUloziste.klic), isFalse);
      expect(openAi.revokePozadavky().length, 1);
    });

    test('prepnuti_uctu_glucobite_maze_profil_chatgpt_2026_10_12', () {
      // ⛔ Účet B nesmí čerpat z plánu ChatGPT účtu A.
      expect(AccountSwitchCleanup.trezorOsobni, contains('siwc_profil_v1'));
      expect(SiwcUloziste.klic, 'siwc_profil_v1');
    });
  });

  group('cubit', () {
    test('cubit_prihlaseni_projde_stavy_prihlasuje_a_prihlaseno_2026_10_12',
        () async {
      final c = SiwcCubit(sluzba());
      addTearDown(c.close);
      final stavy = <SiwcStav>[];
      final sub = c.stream.listen(stavy.add);
      addTearDown(sub.cancel);
      await c.prihlasit();
      await Future<void>.delayed(Duration.zero);
      expect(stavy.first, isA<SiwcPrihlasuje>());
      expect(c.state, isA<SiwcPrihlaseno>());
      expect(stavy.last, isA<SiwcPrihlaseno>());
      await c.odhlasit();
      expect(c.state, isA<SiwcNeprihlaseno>());
      expect(c.posledniOdhlaseni?.odvolaniPotvrzeno, isTrue);
    });

    test('cubit_chyba_prihlaseni_nese_duvod_2026_10_12', () async {
      prohlizec.dotaz = (u) => {
            'error': 'access_denied',
            'state': u.queryParameters['state']!,
          };
      final c = SiwcCubit(sluzba());
      addTearDown(c.close);
      await c.prihlasit();
      expect(c.state, isA<SiwcChybaStav>());
      expect((c.state as SiwcChybaStav).duvod, SiwcDuvod.zrusenoVChatGpt);
    });
  });
}

Future<int?> _status(FalesnyProhlizec p) async {
  await p.posledniVolani;
  return p.posledniStatus;
}

