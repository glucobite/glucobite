// 🤖 U5-6 (12. 10. 2026): AI asistent katalogu — Responses API přes plán
// ChatGPT (návrh U5 §2, §5). Falešné OpenAI přes MockClient, nahrané SSE
// streamy rozsekané po 7 bajtech (rozpůlené řádky i znaky UTF-8).
//
// Hlídá: volání funkce složené z delt → dokument v1 → `sestavitNahled`;
// zálohu textem; `incomplete` / `failed` (limit plánu) / přerušený stream;
// 401 → 1× obnova + 1 pokus; zamítnutý web search → 1 pokus bez něj +
// zapamatováno; 503 → 2 opakování; místní limit 50 / 24 h; 50 položek;
// neplatný výstup = chyba (⛔ nic k uložení); zrušení; časový limit;
// redakci logu (⛔ token, text uživatele, odpověď modelu).
//
// Dnes padá: `lib/core/ai/asistent/` na HEAD 56f0798d neexistuje (kompilace).

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_limit.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart';

import '../siwc/siwc_pomocnik.dart';
import 'asistent_pomocnik.dart';

Matcher _chyba(AsistentDuvod d) =>
    throwsA(isA<AsistentChyba>().having((e) => e.duvod, 'duvod', d));

void main() {
  late RsaKlic klic;
  late FalesnaOpenAi openAi;
  late TrezorVPameti trezor;
  late SiwcSluzba siwc;
  late FalesneResponses api;
  late AsistentLimitVPameti limitUl;
  late List<Duration> cekani;
  late DateTime ted;

  setUpAll(() => klic = RsaKlic.novy('kid-1', 1));

  setUp(() async {
    openAi = FalesnaOpenAi(klic);
    trezor = TrezorVPameti();
    siwc = SiwcSluzba(
      klient: openAi.klient(),
      uloziste: SiwcUloziste(trezor: trezor),
      cekej: (_) async {},
    );
    api = FalesneResponses();
    limitUl = AsistentLimitVPameti();
    cekani = <Duration>[];
    ted = DateTime.utc(2026, 10, 12, 10);
    await ulozPrihlasenyProfil(trezor);
  });

  AsistentKatalogu asistent({
    http.Client? klient,
    Duration limitOdpovedi = AsistentKonstanty.limitOdpovedi,
  }) =>
      AsistentKatalogu(
        siwc: siwc,
        klient: klient ?? api.klient(),
        limit: AsistentLimit(uloziste: limitUl, hodiny: () => ted),
        cekej: (d) async => cekani.add(d),
        hodiny: () => ted,
        limitOdpovedi: limitOdpovedi,
      );

  final rohlik = polozka('Rohlík žitný');
  final snickers = polozka(
    'Snickers (odhad)',
    grams: 50,
    carbs: 30,
    kcal: 244,
    protein: 4.3,
    fat: 12,
    fiber: 1.2,
  );

  group('úspěch', () {
    test('volani_funkce_z_delt_je_dokument_v1_pro_nahled_2026_10_12',
        () async {
      api.fronta.add(
        OdpovedApi.stream(
          streamFunkce(
            argumentyNavrhu([rohlik, snickers], pozn: 'Hodnoty z etikety.'),
          ),
        ),
      );
      final odp = await asistent().zeptatSe('přidej Snickers a rohlík');

      final n = odp.navrh!;
      expect(n.pocetCelkem, 2);
      expect(n.pocetZobrazeno, 2);
      expect(n.oriznuto, isFalse);
      expect(n.pocetPlatnych, 2);
      expect(n.poznamka, 'Hodnoty z etikety.');
      expect(n.dokument.keys.toSet(), {'format', 'version', 'items'});
      expect(n.dokument['format'], kFormatKatalogu);
      expect(n.dokument['version'], kVerzeKatalogu);
      // ⛔ položky přesně jak je model poslal (nic „neopraveno")
      expect(n.dokument['items'], [rohlik, snickers]);
      // ⭐ STEJNÁ validace jako soubor
      final radky = sestavitNahled(
        n.dokument,
        existujiciNazvy: const ['Rohlík žitný'],
        zdrojAi: true,
      );
      expect(radky[0].stav, StavRadku.odmitnuta); // AI duplicitu jen přeskočí
      expect(radky[1].stav, StavRadku.nova);
      expect(radky[1].varovani, containsAll(['zdroj_ai', 'odhad_ai']));

      expect(odp.requestId, 'req_ok1');
      expect(odp.model, 'gpt-6-mini');
      expect(odp.webSearchNedostupny, isFalse);
      // model + web search zapamatované v profilu účtu
      expect(profilVTrezoru(trezor)['model'], 'gpt-6-mini');
      expect(profilVTrezoru(trezor)['web_search'], 'ano');
      // požadavek
      expect(api.tela, hasLength(1));
      expect(api.tela.single['model'], 'gpt-6-mini');
      expect((api.tela.single['tools'] as List).first, {'type': 'web_search'});
      expect(api.autorizace.last, 'Bearer AT_TAJNY_0');
      // započítán 1 dotaz
      expect(limitUl.casy, hasLength(1));
    });

    test('funkce_pojmenovana_s_namespace_2026_10_12', () async {
      api.fronta.add(
        OdpovedApi.stream(
          streamFunkce(
            argumentyNavrhu([rohlik]),
            jmeno: 'glucobite.navrhni_polozky',
          ),
        ),
      );
      final odp = await asistent().zeptatSe('rohlík');
      expect(odp.navrh!.pocetCelkem, 1);
    });

    test('zaloha_json_v_textu_misto_volani_funkce_2026_10_12', () async {
      final json = jsonEncode({
        'format': kFormatKatalogu,
        'version': 1,
        'items': [rohlik],
      });
      api.fronta.add(
        OdpovedApi.stream(streamTextu('Tady je:\n```json\n$json\n```\n')),
      );
      final odp = await asistent().zeptatSe('rohlík');
      expect(odp.navrh!.dokument['items'], [rohlik]);
    });

    test('odpoved_textem_je_otazka_bez_navrhu_2026_10_12', () async {
      const otazka = 'Myslíte Snickers 50 g, nebo 2pack?';
      api.fronta.add(OdpovedApi.stream(streamTextu(otazka)));
      final zive = <String>[];
      final odp = await asistent().zeptatSe('snickers', priTextu: zive.add);
      expect(odp.navrh, isNull);
      expect(odp.text, otazka);
      expect(zive.last, otazka);
      expect(zive.length, greaterThanOrEqualTo(2));
    });

    test('vic_nez_50_polozek_zobrazeno_prvnich_50_2026_10_12', () async {
      final polozky = [
        for (var i = 1; i <= 60; i++) polozka('Jídlo $i', unit: 'g', portion: 100, grams: null),
      ];
      api.fronta.add(OdpovedApi.stream(streamFunkce(argumentyNavrhu(polozky))));
      final n = (await asistent().zeptatSe('60 jídel')).navrh!;
      expect(n.pocetCelkem, 60);
      expect(n.pocetZobrazeno, 50);
      expect(n.oriznuto, isTrue);
      expect((n.dokument['items']! as List).last, polozky[49]);
    });
  });

  group('neplatný výstup = chyba, nic k uložení', () {
    test('spatny_json_argumentu_2026_10_12', () async {
      api.fronta.add(OdpovedApi.stream(streamFunkce('{"polozky": [ nejde')));
      await expectLater(
        asistent().zeptatSe('x'),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.neplatnyVystup)
              .having((e) => e.kod, 'kod', 'json_invalid')
              .having((e) => e.requestId, 'req', 'req_ok1'),
        ),
      );
    });

    test('argumenty_bez_seznamu_polozek_2026_10_12', () async {
      api.fronta.add(
        OdpovedApi.stream(streamFunkce('{"polozky": "Rohlík", "x": 1}')),
      );
      await expectLater(
        asistent().zeptatSe('x'),
        _chyba(AsistentDuvod.neplatnyVystup),
      );
    });

    test('neplatna_polozka_projde_validaci_jako_odmitnuta_2026_10_12',
        () async {
      final zla = polozka('Rohlík www.podvod.cz');
      api.fronta.add(OdpovedApi.stream(streamFunkce(argumentyNavrhu([zla]))));
      final n = (await asistent().zeptatSe('x')).navrh!;
      expect(n.pocetPlatnych, 0);
      final r = sestavitNahled(n.dokument, existujiciNazvy: const []);
      expect(r.single.stav, StavRadku.odmitnuta);
      expect(r.single.lzeVybrat, isFalse);
    });

    test('prazdny_vysledek_2026_10_12', () async {
      api.fronta.add(OdpovedApi.stream(completed()));
      await expectLater(
        asistent().zeptatSe('x'),
        _chyba(AsistentDuvod.prazdnyVysledek),
      );
    });
  });

  group('stream', () {
    test('response_incomplete_2026_10_12', () async {
      api.fronta.add(
        OdpovedApi.stream(
          sse({
                'type': 'response.output_text.delta',
                'delta': 'Rohl',
              }) +
              sse({
                'type': 'response.incomplete',
                'response': {
                  'incomplete_details': {'reason': 'max_output_tokens'},
                },
              }),
        ),
      );
      await expectLater(
        asistent().zeptatSe('x'),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.nedokonceno)
              .having((e) => e.kod, 'kod', 'max_output_tokens'),
        ),
      );
    });

    test('stream_bez_completed_je_preruseni_2026_10_12', () async {
      api.fronta.add(
        OdpovedApi.stream(
          sse({
            'type': 'response.function_call_arguments.delta',
            'item_id': 'fc_1',
            'delta': '{"polozky":[]',
          }),
        ),
      );
      await expectLater(asistent().zeptatSe('x'), _chyba(AsistentDuvod.preruseno));
    });

    test('response_failed_limit_planu_pozastavi_odesilani_2026_10_12',
        () async {
      api.fronta.add(
        OdpovedApi.stream(
          sse({
            'type': 'response.failed',
            'response': {
              'error': {
                'code': 'subscription_sharing_usage_limit_exceeded',
                'message': 'limit',
              },
            },
          }),
        ),
      );
      final a = asistent();
      await expectLater(
        a.zeptatSe('x'),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.limitPlanu)
              .having((e) => e.nabidnoutSpravovatVyuziti, 'spravovat', isTrue),
        ),
      );
      expect(a.pozastavenoLimitemPlanu, isTrue);
      // další dotaz se ⛔ neodešle, dokud uživatel ručně nezkusí znovu
      await expectLater(a.zeptatSe('y'), _chyba(AsistentDuvod.limitPlanu));
      expect(api.tela, hasLength(1));
      a.obnovitPoLimitu();
      api.fronta.add(OdpovedApi.stream(streamFunkce(argumentyNavrhu([rohlik]))));
      expect((await a.zeptatSe('y')).navrh, isNotNull);
      expect(api.tela, hasLength(2));
    });
  });

  group('HTTP chyby', () {
    test('401_jedna_obnova_tokenu_a_jeden_pokus_2026_10_12', () async {
      api.fronta
        ..add(
          OdpovedApi.chyba(401, {
            'error': {'code': 'subscription_sharing_invalid_user'},
          }),
        )
        ..add(OdpovedApi.stream(streamFunkce(argumentyNavrhu([rohlik]))));
      final odp = await asistent().zeptatSe('rohlík');
      expect(odp.navrh, isNotNull);
      expect(openAi.tokenPozadavky(), hasLength(1));
      expect(api.tela, hasLength(2));
      expect(api.autorizace.last, 'Bearer AT_TAJNY_1');
      expect(limitUl.casy, hasLength(1)); // jeden dotaz uživatele
    });

    test('401_podruhe_prihlaseni_neplati_bez_dalsi_obnovy_2026_10_12',
        () async {
      for (var i = 0; i < 3; i++) {
        api.fronta.add(OdpovedApi.chyba(401, {'detail': 'no'}));
      }
      await expectLater(
        asistent().zeptatSe('x'),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.prihlaseniNeplati)
              .having((e) => e.nabidnoutPrihlaseni, 'prihlasit', isTrue),
        ),
      );
      expect(openAi.tokenPozadavky(), hasLength(1));
      expect(api.tela, hasLength(2));
    });

    test('403_bez_naroku_bez_opakovani_2026_10_12', () async {
      api.fronta.add(
        OdpovedApi.chyba(403, {
          'error': {'code': 'subscription_sharing_user_not_eligible'},
        }),
      );
      await expectLater(
        asistent().zeptatSe('x'),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.nemaNarok)
              .having((e) => e.requestId, 'req', 'req_err1')
              .having((e) => e.nabidnoutSpravovatVyuziti, 'sprav', isTrue),
        ),
      );
      expect(api.tela, hasLength(1));
      expect(openAi.tokenPozadavky(), isEmpty);
    });

    test('403_s_detailem_a_chyba_nastaveni_2026_10_12', () async {
      api.fronta
        ..add(OdpovedApi.chyba(403, {'detail': 'Region not supported'}))
        ..add(
          OdpovedApi.chyba(403, {
            'error': {'code': 'chatpass_v2_scope_not_authorized'},
          }),
        );
      final a = asistent();
      await expectLater(
        a.zeptatSe('x'),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.odmitnuto)
              .having((e) => e.detail, 'detail', 'Region not supported'),
        ),
      );
      await expectLater(a.zeptatSe('x'), _chyba(AsistentDuvod.chybaNastaveni));
    });

    test('429_limit_planu_http_2026_10_12', () async {
      api.fronta.add(
        OdpovedApi.chyba(429, {
          'error': {'code': 'subscription_sharing_usage_limit_exceeded'},
        }),
      );
      await expectLater(asistent().zeptatSe('x'), _chyba(AsistentDuvod.limitPlanu));
      expect(api.tela, hasLength(1));
    });

    test('503_dve_opakovani_pak_nedostupne_2026_10_12', () async {
      for (var i = 0; i < 3; i++) {
        api.fronta.add(
          OdpovedApi.chyba(503, {
            'error': {'code': 'subscription_sharing_usage_unavailable'},
          }),
        );
      }
      await expectLater(asistent().zeptatSe('x'), _chyba(AsistentDuvod.nedostupne));
      expect(api.tela, hasLength(3));
      expect(cekani, const [Duration(seconds: 2), Duration(seconds: 8)]);
    });

    test('web_search_odmitnut_jeden_pokus_bez_nej_a_zapamatovano_2026_10_12',
        () async {
      api.fronta
        ..add(
          OdpovedApi.chyba(400, {
            'error': {
              'code': 'subscription_sharing_unsupported_capability',
              'param': 'tools[0]',
            },
          }),
        )
        ..add(OdpovedApi.stream(streamFunkce(argumentyNavrhu([rohlik]))))
        ..add(OdpovedApi.stream(streamFunkce(argumentyNavrhu([snickers]))));
      final a = asistent();
      final odp = await a.zeptatSe('rohlík');
      expect(odp.webSearchNedostupny, isTrue);
      expect(odp.navrh, isNotNull);
      bool maWeb(Map<String, dynamic> t) =>
          (t['tools'] as List).any((x) => (x as Map)['type'] == 'web_search');
      expect(maWeb(api.tela[0]), isTrue);
      expect(maWeb(api.tela[1]), isFalse);
      expect(profilVTrezoru(trezor)['web_search'], 'ne');
      // další dotaz už rovnou bez web search (žádný zbytečný 400)
      final odp2 = await a.zeptatSe('snickers');
      expect(maWeb(api.tela[2]), isFalse);
      expect(odp2.webSearchNedostupny, isTrue);
      expect(api.tela, hasLength(3));
      expect(limitUl.casy, hasLength(2));
    });

    test('nepodporovany_model_zapomenut_2026_10_12', () async {
      await ulozPrihlasenyProfil(trezor, model: 'gpt-6-mini');
      api.fronta.add(
        OdpovedApi.chyba(400, {
          'error': {
            'code': 'subscription_sharing_unsupported_capability',
            'param': 'model',
          },
        }),
      );
      await expectLater(
        asistent().zeptatSe('x'),
        _chyba(AsistentDuvod.modelNedostupny),
      );
      expect(api.tela, hasLength(1)); // ⛔ stejné tělo znovu neposílat
      expect(profilVTrezoru(trezor)['model'], isNull);
    });

    test('bez_site_2026_10_12', () async {
      final klient = MockClient((req) async {
        if (req.url.toString() == AsistentKonstanty.modelsUrl) {
          return http.Response(jsonEncode(api.modely), 200);
        }
        throw http.ClientException('SocketException: offline');
      });
      await expectLater(
        asistent(klient: klient).zeptatSe('x'),
        _chyba(AsistentDuvod.sit),
      );
    });

    test('neprihlaseno_nic_neodesle_2026_10_12', () async {
      trezor.data.clear();
      await expectLater(
        asistent().zeptatSe('x'),
        _chyba(AsistentDuvod.neprihlaseno),
      );
      expect(api.autorizace, isEmpty);
      expect(limitUl.casy, isEmpty);
    });
  });

  // 🟡 U6-3 (13. 10. 2026): limit 50 → 300 ⇒ test bere číslo z
  // `AsistentKonstanty.maxDotazu` (dřív natvrdo 50).
  group('místní limit AsistentKonstanty.maxDotazu / 24 h', () {
    test('51_dotaz_zablokovan_a_po_24_h_se_uvolni_2026_10_12', () async {
      const n = AsistentKonstanty.maxDotazu;
      final limit = AsistentLimit(uloziste: limitUl, hodiny: () => ted);
      for (var i = 0; i < n; i++) {
        await limit.zapocitat();
        ted = ted.add(const Duration(minutes: 1));
      }
      expect(await limit.zbyva(), 0);
      await expectLater(
        limit.zapocitat(),
        throwsA(
          isA<AsistentChyba>()
              .having((e) => e.duvod, 'd', AsistentDuvod.mistniLimit)
              .having(
                (e) => e.dalsiPokusZa,
                'za',
                const Duration(hours: 24) - const Duration(minutes: n),
              ),
        ),
      );
      // nejstarší vypadne z okna ⇒ jeden dotaz zase půjde
      ted = DateTime.utc(2026, 10, 13, 10, 0, 1);
      await limit.zapocitat();
      await expectLater(limit.zapocitat(), _chyba(AsistentDuvod.mistniLimit));
    });

    test('pres_asistenta_nad_limitem_nic_neodejde_2026_10_12', () async {
      const n = AsistentKonstanty.maxDotazu;
      limitUl.casy = [
        for (var i = 0; i < n; i++)
          ted.subtract(Duration(minutes: n + 10 - i)).millisecondsSinceEpoch,
      ];
      await expectLater(
        asistent().zeptatSe('x'),
        _chyba(AsistentDuvod.mistniLimit),
      );
      expect(api.tela, isEmpty);
      ted = ted.add(const Duration(hours: 24));
      api.fronta.add(OdpovedApi.stream(streamFunkce(argumentyNavrhu([rohlik]))));
      expect((await asistent().zeptatSe('x')).navrh, isNotNull);
    });
  });

  group('zrušení a časový limit', () {
    test('zruseni_behem_streamu_2026_10_12', () async {
      final proud = StreamController<List<int>>();
      addTearDown(() => unawaited(proud.close()));
      api.fronta.add(OdpovedApi.visici(proud.stream));
      final zruseni = ZruseniDotazu();
      final prvniText = Completer<void>();
      final a = asistent();
      final f = a.zeptatSe(
        'x',
        zruseni: zruseni,
        priTextu: (_) {
          if (!prvniText.isCompleted) prvniText.complete();
        },
      );
      proud.add(
        utf8.encode(sse({'type': 'response.output_text.delta', 'delta': 'Ro'})),
      );
      await prvniText.future;
      expect(a.bezi, isTrue);
      // druhý dotaz najednou nesmí
      await expectLater(a.zeptatSe('y'), _chyba(AsistentDuvod.jinyDotazBezi));
      zruseni.zrusit();
      await expectLater(f, _chyba(AsistentDuvod.zruseno));
      expect(a.bezi, isFalse);
    });

    test('zruseni_pred_odeslanim_nic_neodesle_2026_10_12', () async {
      final zruseni = ZruseniDotazu()..zrusit();
      await expectLater(
        asistent().zeptatSe('x', zruseni: zruseni),
        _chyba(AsistentDuvod.zruseno),
      );
      expect(api.tela, isEmpty);
      expect(limitUl.casy, isEmpty);
    });

    test('casovy_limit_odpovedi_2026_10_12', () async {
      final proud = StreamController<List<int>>();
      addTearDown(() => unawaited(proud.close()));
      api.fronta.add(OdpovedApi.visici(proud.stream));
      await expectLater(
        asistent(limitOdpovedi: const Duration(milliseconds: 300))
            .zeptatSe('x'),
        _chyba(AsistentDuvod.casovyLimit),
      );
    });

    test('prazdny_a_prilis_dlouhy_dotaz_2026_10_12', () async {
      await expectLater(
        asistent().zeptatSe('   '),
        _chyba(AsistentDuvod.prazdnyDotaz),
      );
      await expectLater(
        asistent().zeptatSe('a' * 2001),
        _chyba(AsistentDuvod.dlouhyDotaz),
      );
      expect(api.autorizace, isEmpty);
    });
  });

  test('zadny_token_text_uzivatele_ani_odpoved_modelu_v_logu_2026_10_12',
      () async {
    final log = <String>[];
    final puvodni = debugPrint;
    debugPrint = (String? zprava, {int? wrapWidth}) => log.add(zprava ?? '');
    addTearDown(() => debugPrint = puvodni);

    final a = asistent();
    api.fronta
      ..add(OdpovedApi.chyba(401, {'detail': 'AT_TAJNY_0 neplati'}))
      ..add(OdpovedApi.stream(streamFunkce(argumentyNavrhu([rohlik, snickers]))))
      ..add(OdpovedApi.chyba(403, {'detail': 'TAJNY_DETAIL pacient@example.com'}))
      ..add(OdpovedApi.stream(streamTextu('Odpověď modelu SNICKERS_TEXT')));
    await a.zeptatSe('přidej Snickers MUJ_TEXT a rohlík');
    await expectLater(a.zeptatSe('MUJ_TEXT 2'), throwsA(isA<AsistentChyba>()));
    await a.zeptatSe('MUJ_TEXT 3');

    final vse = log.join('\n');
    expect(vse, contains('[AI]'));
    expect(vse, contains('req=req_ok1'));
    for (final tajne in [
      'AT_TAJNY',
      'RT_TAJNY',
      'Bearer',
      'MUJ_TEXT',
      'Snickers',
      'Rohlík',
      'SNICKERS_TEXT',
      'TAJNY_DETAIL',
      'pacient@',
    ]) {
      expect(vse.contains(tajne), isFalse, reason: tajne);
    }
    // ⛔ ani v toString chyb / výsledků
    const e = AsistentChyba(
      AsistentDuvod.odmitnuto,
      detail: 'TAJNY_DETAIL',
      requestId: 'req_1',
    );
    expect(e.toString().contains('TAJNY_DETAIL'), isFalse);
  });
}
