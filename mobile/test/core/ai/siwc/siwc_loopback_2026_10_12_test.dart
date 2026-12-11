// 🤖 U5-3 (12. 10. 2026): místní posluchač pro návrat z přihlášení ChatGPT.
// ⭐ Skutečný HttpServer na 127.0.0.1 + skutečný HTTP klient.
//
// Dnes padá: `siwc_loopback.dart` na HEAD 550380f3 neexistuje (kompilace).

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_loopback.dart';

import 'siwc_pomocnik.dart';

Matcher _chyba(SiwcDuvod d) =>
    isA<SiwcChyba>().having((e) => e.duvod, 'duvod', d);

void main() {
  Future<SiwcLoopback> spust({
    String? ocekavanyClientId,
    bool vyzadovatClientId = false,
    Duration limit = const Duration(seconds: 20),
  }) =>
      SiwcLoopback.spustit(
        ocekavanyState: 'STAV',
        ocekavanyClientId: ocekavanyClientId,
        vyzadovatClientId: vyzadovatClientId,
        preferovanyPort: 0, // testy nesmí bojovat o 1455
        limit: limit,
      );

  Uri cb(
    SiwcLoopback lb,
    Map<String, String> q, {
    String cesta = '/auth/callback',
  }) =>
      Uri.parse('http://127.0.0.1:${lb.port}$cesta')
          .replace(queryParameters: q.isEmpty ? null : q);

  test('platny_callback_vrati_kod_a_client_id_a_server_se_zavre_2026_10_12',
      () async {
    final lb = await spust(vyzadovatClientId: true);
    expect(lb.redirectUri, 'http://127.0.0.1:${lb.port}/auth/callback');
    final status = await zavolat(
      cb(lb, {
        'code': 'K1',
        'state': 'STAV',
        'client_id': 'oaiapp_1',
        'scope': 'openid',
      }),
    );
    expect(status, 200);
    final v = await lb.vysledek;
    expect(v.code, 'K1');
    expect(v.clientId, 'oaiapp_1');
    expect(v.scope, 'openid');
    // jednorázový: druhý pokus už neprojde (server zavřený)
    await expectLater(
      zavolat(cb(lb, {'code': 'K2', 'state': 'STAV'})),
      throwsA(anything),
    );
  });

  test('posluchac_je_jen_na_127_0_0_1_2026_10_12', () async {
    final lb = await spust();
    addTearDown(lb.zrusit);
    // Zkusit externí adresu stroje — ⛔ nesmí odpovědět.
    final adresy = await NetworkInterface.list(type: InternetAddressType.IPv4);
    for (final i in adresy) {
      for (final a in i.addresses) {
        if (a.isLoopback) continue;
        await expectLater(
          zavolat(Uri.parse('http://${a.address}:${lb.port}/auth/callback')),
          throwsA(anything),
        );
      }
    }
  });

  test('spatny_state_se_odmitne_a_posluchac_ceka_dal_2026_10_12', () async {
    final lb = await spust();
    final s1 = await zavolat(cb(lb, {'code': 'CIZI', 'state': 'JINY'}));
    expect(s1, 400);
    expect(lb.skonceno, isFalse);
    final s2 = await zavolat(cb(lb, {'code': 'K1', 'state': 'STAV'}));
    expect(s2, 200);
    expect((await lb.vysledek).code, 'K1');
  });

  test('chybejici_kod_skonci_chybou_chybi_kod_2026_10_12', () async {
    final lb = await spust();
    await zavolat(cb(lb, {'state': 'STAV'}));
    await expectLater(lb.vysledek, throwsA(_chyba(SiwcDuvod.chybiKod)));
  });

  test('access_denied_znamena_zruseno_v_chatgpt_2026_10_12', () async {
    final lb = await spust();
    await zavolat(cb(lb, {'error': 'access_denied', 'state': 'STAV'}));
    await expectLater(
      lb.vysledek,
      throwsA(_chyba(SiwcDuvod.zrusenoVChatGpt)),
    );
  });

  test('jina_chyba_od_openai_nese_bezpecny_kod_2026_10_12', () async {
    final lb = await spust();
    await zavolat(cb(lb, {'error': 'server_error', 'state': 'STAV'}));
    await expectLater(
      lb.vysledek,
      throwsA(
        isA<SiwcChyba>()
            .having((e) => e.duvod, 'duvod', SiwcDuvod.chybaOpenAi)
            .having((e) => e.kod, 'kod', 'server_error'),
      ),
    );
  });

  test('chyba_s_cizim_state_se_ignoruje_2026_10_12', () async {
    final lb = await spust();
    await zavolat(cb(lb, {'error': 'access_denied', 'state': 'JINY'}));
    expect(lb.skonceno, isFalse);
    await lb.zrusit();
    await expectLater(
      lb.vysledek,
      throwsA(_chyba(SiwcDuvod.zrusenoVAplikaci)),
    );
  });

  test('jiny_client_id_nez_ulozeny_se_odmitne_2026_10_12', () async {
    final lb = await spust(ocekavanyClientId: 'oaiapp_moje');
    await zavolat(
      cb(lb, {'code': 'K1', 'state': 'STAV', 'client_id': 'oaiapp_cizi'}),
    );
    await expectLater(lb.vysledek, throwsA(_chyba(SiwcDuvod.jinyClientId)));
  });

  test('stejny_nebo_chybejici_client_id_u_opakovaneho_projde_2026_10_12',
      () async {
    final lb = await spust(ocekavanyClientId: 'oaiapp_moje');
    await zavolat(cb(lb, {'code': 'K1', 'state': 'STAV'}));
    final v = await lb.vysledek;
    expect(v.clientId, isNull);
  });

  test('prvni_registrace_bez_client_id_skonci_chybou_2026_10_12', () async {
    final lb = await spust(vyzadovatClientId: true);
    await zavolat(cb(lb, {'code': 'K1', 'state': 'STAV'}));
    await expectLater(lb.vysledek, throwsA(_chyba(SiwcDuvod.chybiClientId)));
  });

  test('jina_cesta_nebo_metoda_dostane_404_a_nic_neukonci_2026_10_12',
      () async {
    final lb = await spust();
    expect(await zavolat(cb(lb, {}, cesta: '/favicon.ico')), 404);
    expect(
      await zavolat(
        cb(lb, {'code': 'K1', 'state': 'STAV'}),
        metoda: 'POST',
      ),
      404,
    );
    expect(lb.skonceno, isFalse);
    await lb.zrusit();
  });

  test('casovy_limit_ukonci_cekani_2026_10_12', () async {
    final lb = await spust(limit: const Duration(milliseconds: 100));
    await expectLater(lb.vysledek, throwsA(_chyba(SiwcDuvod.casovyLimit)));
  });

  test('obsazeny_port_vezme_jiny_volny_2026_10_12', () async {
    final obsazeny = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(obsazeny.close);
    final lb = await SiwcLoopback.spustit(
      ocekavanyState: 'STAV',
      preferovanyPort: obsazeny.port,
    );
    addTearDown(lb.zrusit);
    expect(lb.port, isNot(obsazeny.port));
    expect(lb.port, greaterThan(0));
  });
}
