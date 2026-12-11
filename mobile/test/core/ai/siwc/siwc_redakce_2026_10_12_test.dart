// 🤖 U5-3/5 (12. 10. 2026): 🔒 tokeny OpenAI, `code`, verifier, state, nonce
// ani e-mail se NIKDY neobjeví v logu (návrh §5 bod 5).
//
// Prožene celé přihlášení, obnovu, terminální chybu obnovy, nepotvrzené
// odvolání i zamítnutý callback a zachytí VŠECHNO, co šlo přes `debugPrint`.
//
// Dnes padá: `lib/core/ai/siwc/` na HEAD 550380f3 neexistuje (kompilace).

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';

import 'siwc_pomocnik.dart';

void main() {
  late RsaKlic klic;
  setUpAll(() => klic = RsaKlic.novy('kid-1', 1));

  test('zadne_tajemstvi_se_nedostane_do_logu_2026_10_12', () async {
    final log = <String>[];
    final puvodni = debugPrint;
    debugPrint = (String? zprava, {int? wrapWidth}) => log.add(zprava ?? '');
    addTearDown(() => debugPrint = puvodni);

    final openAi = FalesnaOpenAi(klic);
    final prohlizec = FalesnyProhlizec(openAi);
    final trezor = TrezorVPameti();
    final s = SiwcSluzba(
      klient: openAi.klient(),
      uloziste: SiwcUloziste(trezor: trezor),
      otevritProhlizec: prohlizec.otevrit,
      cekej: (_) async {},
      preferovanyPort: 0,
    );

    // 1) přihlášení
    await s.prihlasit();
    // 2) vynucená obnova (rotace)
    await s.platnyAccessToken(vynutitObnovu: true);
    // 3) terminální chyba obnovy
    openAi.odpovedObnovy = (
      401,
      jsonEncode({
        'error': {'code': 'refresh_token_reused'},
        'detail': 'RT_TAJNY_2 byl uz pouzit',
      }),
    );
    await expectLater(
      s.platnyAccessToken(vynutitObnovu: true),
      throwsA(isA<SiwcChyba>()),
    );
    // 4) nové přihlášení + nepotvrzené odvolání
    openAi.odpovedObnovy = null;
    await s.prihlasit();
    openAi.odpovedRevoke = 503;
    await s.odhlasit();
    // 5) zamítnutý callback s cizím state
    prohlizec.dotaz = (u) => {
          'code': 'KOD_TAJNY_CIZI',
          'state': 'STATE_CIZI',
        };
    final pokus = SiwcSluzba(
      klient: openAi.klient(),
      uloziste: SiwcUloziste(trezor: trezor),
      otevritProhlizec: prohlizec.otevrit,
      preferovanyPort: 0,
      limitPrihlaseni: const Duration(milliseconds: 300),
    );
    await expectLater(pokus.prihlasit(), throwsA(isA<SiwcChyba>()));

    // Tajemství, která prošla telefonem.
    final authorize = prohlizec.otevreno.map((u) => u.queryParameters);
    final tokenTela = openAi.tokenPozadavky().map((r) => r.bodyFields);
    final tajemstvi = <String>{
      for (var n = 1; n <= openAi.citacTokenu; n++) ...{
        openAi.accessToken(n),
        openAi.refreshToken(n),
      },
      openAi.posledniIdToken!,
      'KOD_TAJNY_123',
      'KOD_TAJNY_CIZI',
      'pacient@example.com',
      for (final q in authorize) ...{q['state']!, q['nonce']!},
      for (final f in tokenTela)
        if (f['code_verifier'] != null) f['code_verifier']!,
    };

    final vse = log.join('\n');
    expect(log, isNotEmpty, reason: 'SIWC má logovat aspoň události');
    for (final t in tajemstvi) {
      expect(
        vse.contains(t),
        isFalse,
        reason: 'v logu je tajemství (délka ${t.length})',
      );
    }
    // ani kus JWT / URL přihlášení
    expect(vse.contains('eyJ'), isFalse);
    expect(vse.contains('auth.openai.com/api/accounts/authorize?'), isFalse);
  });

  test('tostring_profilu_a_chyby_je_bez_tajemstvi_2026_10_12', () {
    const p = SiwcProfil(
      extAgentHostId: 'urn:uuid:x',
      email: 'pacient@example.com',
      accessToken: 'AT_TAJNY',
      refreshToken: 'RT_TAJNY',
      idToken: 'eyJ.tajny.token',
    );
    expect(p.toString().contains('TAJNY'), isFalse);
    expect(p.toString().contains('pacient'), isFalse);
    // dlouhý „kód" (např. omylem token) se do logu nedostane ani kouskem
    expect(
      SiwcLog.bezpecnyKod('eyJhbGciOiJSUzI1NiJ9.${'A' * 80}'),
      'kod_prilis_dlouhy',
    );
    expect(SiwcLog.bezpecnyKod('invalid_grant'), 'invalid_grant');
    const ch = SiwcChyba(SiwcDuvod.sit, kod: 'obnova', httpStatus: 503);
    expect(ch.toString(), 'SiwcChyba(sit, kod=obnova, http=503)');
  });
}
