/// ════════════════════════════════════════════════════════════════════════
/// U6-5 (13. 10. 2026) — 📸 fotka pro asistenta katalogu (majitel 13. 10.:
/// „z fotky přečíst hodnoty z tabulky přímo z obalu … poznat jídlo, doptat
/// se na velikost porce a odhadnout třeba jídlo z restaurace").
///
/// ⭐ Modelová situace: uživatel vyfotí nutriční tabulku jogurtu a pošle ji
///    bez textu ⇒ do ChatGPT jde poslední tah `[input_text (výchozí dotaz),
///    input_image (data:image/jpeg;base64,…)]`. Další dotaz „a ještě rohlík"
///    už fotku NEposílá — v historii je jen „(fotka obalu)".
///
/// DNES (před U6-5) PADÁ: `asistent_fotka.dart`, `AsistentFotka`,
/// `zeptatSeSFotkou`, parametr `fotka` v `sestavitTeloPozadavku`, důvody
/// `fotka…` ani pravidla FOTKY v instrukcích neexistují (nekompiluje se);
/// odmítnutí modelu (`refusal`) končilo „prázdným výsledkem".
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_limit.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_uloziste.dart';

import '../siwc/siwc_pomocnik.dart';
import 'asistent_pomocnik.dart';

/// Malý „JPEG" (stačí hlavička FF D8 FF + pár bajtů).
Uint8List _jpeg([int delka = 64]) {
  final b = Uint8List(delka);
  b[0] = 0xFF;
  b[1] = 0xD8;
  b[2] = 0xFF;
  b[3] = 0xE0;
  for (var i = 4; i < delka; i++) {
    b[i] = i % 251;
  }
  return b;
}

const _zakazana = <String>['diabet', 'inzul', 'insul', 'glyk', 'dávk', 'davk'];

Matcher _chyba(AsistentDuvod d) =>
    throwsA(isA<AsistentChyba>().having((e) => e.duvod, 'duvod', d));

void main() {
  // ─────────────────────────────────────────────── tělo požadavku ──
  group('U6-5 tělo požadavku s fotkou', () {
    test('posledni_tah_je_text_a_obrazek_data_url_2026_10_13', () {
      final foto = _jpeg();
      final telo = sestavitTeloPozadavku(
        model: 'gpt-6-mini',
        textUzivatele: 'jogurt',
        historie: const <AsistentTah>[
          AsistentTah.uzivatel('rohlík'),
          AsistentTah.asistent('(navrženo 1 položek k náhledu)'),
        ],
        webSearch: true,
        fotka: AsistentFotka(foto, zamer: ZamerFotky.etiketa),
      );
      final input = telo['input']! as List;
      expect(input, hasLength(3));
      // historie jen text
      expect(input[0], {'role': 'user', 'content': 'rohlík'});
      expect(input[1]['content'], isA<String>());
      final posledni = input.last as Map;
      expect(posledni['role'], 'user');
      final obsah = posledni['content'] as List;
      expect(obsah, hasLength(2));
      expect(obsah[0], {'type': 'input_text', 'text': 'jogurt'});
      expect(obsah[1]['type'], 'input_image');
      final url = obsah[1]['image_url'] as String;
      expect(url, startsWith('data:image/jpeg;base64,'));
      expect(
        base64Decode(url.substring('data:image/jpeg;base64,'.length)),
        foto,
      );
      // ⛔ zakázaná pole pořád ne
      for (final k in AsistentKonstanty.zakazanaPole) {
        expect(telo.containsKey(k), isFalse, reason: k);
      }
    });

    test('bez_fotky_tah_zustava_textem_2026_10_13', () {
      final telo = sestavitTeloPozadavku(
        model: 'm',
        textUzivatele: 'rohlík',
        webSearch: false,
      );
      expect((telo['input']! as List).last, {
        'role': 'user',
        'content': 'rohlík',
      });
    });

    test('obrazek_jen_jednou_v_celem_tele_2026_10_13', () {
      final telo = jsonEncode(
        sestavitTeloPozadavku(
          model: 'm',
          textUzivatele: 'x',
          historie: <AsistentTah>[
            AsistentTah.uzivatel(textTahuSFotkou('', ZamerFotky.talir)),
          ],
          webSearch: false,
          fotka: AsistentFotka(_jpeg(), zamer: ZamerFotky.talir),
        ),
      );
      expect('input_image'.allMatches(telo), hasLength(1));
      expect(telo, contains('(fotka jídla)'));
    });
  });

  // ──────────────────────────────────────── texty a kontrola fotky ──
  group('U6-5 výchozí dotazy, zástupci, kontrola', () {
    test('vychozi_dotaz_podle_zameru_2026_10_13', () {
      expect(vychoziTextFotky(ZamerFotky.etiketa), contains('nutriční tabulka'));
      expect(vychoziTextFotky(ZamerFotky.talir), contains('jídlo na talíři'));
      expect(vychoziTextFotky(ZamerFotky.talir), contains('zeptej se'));
      // prázdný text ⇒ výchozí dotaz; jinak uvození + text
      expect(textKFotce('  ', ZamerFotky.etiketa),
          vychoziTextFotky(ZamerFotky.etiketa),);
      expect(textKFotce('jogurt Pilos', ZamerFotky.etiketa),
          allOf(contains('nutriční tabulky'), endsWith('jogurt Pilos')),);
      expect(textKFotce('pizza', ZamerFotky.talir),
          allOf(contains('jídla na talíři'), endsWith('pizza')),);
    });

    test('zastupce_fotky_v_historii_2026_10_13', () {
      expect(textTahuSFotkou('', ZamerFotky.etiketa), '(fotka obalu)');
      expect(textTahuSFotkou(' kuře ', ZamerFotky.talir), '(fotka jídla) kuře');
    });

    test('kontrola_jpeg_a_velikosti_2026_10_13', () {
      expect(AsistentKonstanty.maxBajtuFotky, 1500000); // = „1,5 MB" v ARB
      expect(zkontrolovatFotku(_jpeg()), isNull);
      expect(
        zkontrolovatFotku(_jpeg(AsistentKonstanty.maxBajtuFotky)),
        isNull,
      );
      expect(
        zkontrolovatFotku(_jpeg(AsistentKonstanty.maxBajtuFotky + 1)),
        AsistentDuvod.fotkaVelka,
      );
      // 🟡 U6-8 (13. 10.): PNG (‰PNG) už projde (dřív `fotkaFormat`);
      // neznámé / prázdné ⇒ formát
      expect(zkontrolovatFotku(<int>[0x89, 0x50, 0x4E, 0x47, 1, 2]), isNull);
      expect(zkontrolovatFotku(<int>[1, 2, 3, 4, 5]), AsistentDuvod.fotkaFormat);
      expect(zkontrolovatFotku(const <int>[]), AsistentDuvod.fotkaFormat);
    });

    test('tostring_fotky_bez_obsahu_2026_10_13', () {
      final f = AsistentFotka(_jpeg(), zamer: ZamerFotky.etiketa);
      expect(f.toString(), 'AsistentFotka(etiketa, 64 B)');
      expect(f.toString(), isNot(contains('base64')));
    });
  });

  // ──────────────────────────────────────────────────── instrukce ──
  group('U6-5 instrukce pro fotky', () {
    test('instrukce_maji_pravidla_fotek_2026_10_13', () {
      final i = kInstrukceAsistenta;
      expect(i, contains('FOTKY'));
      expect(i, contains('nutriční tabulky z obalu'));
      expect(i, contains('na porci'));
      expect(i, contains('100 g'));
      expect(i, contains('NIKDY neodhaduj'));
      expect(i, contains('zeptej se'));
      expect(i, contains('" (odhad)"'));
      expect(i, contains('nikdy nepopisuj lidi'));
    });

    test('instrukce_i_telo_s_fotkou_bez_zdravotnich_slov_2026_10_13', () {
      final telo = jsonEncode(
        sestavitTeloPozadavku(
          model: 'gpt-6-mini',
          textUzivatele: textKFotce('', ZamerFotky.talir),
          webSearch: true,
          fotka: AsistentFotka(_jpeg(), zamer: ZamerFotky.talir),
        ),
      ).toLowerCase();
      for (final slovo in _zakazana) {
        expect(
          kInstrukceAsistenta.toLowerCase().contains(slovo),
          isFalse,
          reason: 'instrukce obsahují „$slovo"',
        );
        expect(telo.contains(slovo), isFalse, reason: 'tělo obsahuje „$slovo"');
      }
      for (final z in ZamerFotky.values) {
        final t = '${vychoziTextFotky(z)} ${textKFotce('x', z)} '
                '${textTahuSFotkou('', z)}'
            .toLowerCase();
        for (final slovo in _zakazana) {
          expect(t.contains(slovo), isFalse, reason: '${z.name}: „$slovo"');
        }
      }
    });
  });

  // ─────────────────────────────────────────────── služba (HTTP) ──
  group('U6-5 služba zeptatSeSFotkou', () {
    late RsaKlic klic;
    late TrezorVPameti trezor;
    late SiwcSluzba siwc;
    late FalesneResponses api;
    late AsistentLimitVPameti limitUl;
    final ted = DateTime.utc(2026, 10, 13, 10);

    setUpAll(() => klic = RsaKlic.novy('kid-1', 1));

    setUp(() async {
      trezor = TrezorVPameti();
      siwc = SiwcSluzba(
        klient: FalesnaOpenAi(klic).klient(),
        uloziste: SiwcUloziste(trezor: trezor),
        cekej: (_) async {},
      );
      api = FalesneResponses();
      limitUl = AsistentLimitVPameti();
      await ulozPrihlasenyProfil(trezor);
    });

    AsistentKatalogu asistent() => AsistentKatalogu(
          siwc: siwc,
          klient: api.klient(),
          limit: AsistentLimit(uloziste: limitUl, hodiny: () => ted),
          cekej: (_) async {},
          hodiny: () => ted,
        );

    test('prazdny_text_s_fotkou_projde_s_vychozim_dotazem_2026_10_13',
        () async {
      api.fronta.add(
        OdpovedApi.stream(
          streamFunkce(
            argumentyNavrhu([polozka('Jogurt bílý')], pozn: 'Z fotky obalu.'),
          ),
        ),
      );
      final odp = await asistent().zeptatSeSFotkou(
        '',
        fotka: AsistentFotka(_jpeg(), zamer: ZamerFotky.etiketa),
      );
      expect(odp.navrh, isNotNull);
      final posledni = (api.tela.single['input'] as List).last as Map;
      final obsah = posledni['content'] as List;
      expect(obsah[0]['text'], vychoziTextFotky(ZamerFotky.etiketa));
      expect(
        obsah[1]['image_url'] as String,
        startsWith('data:image/jpeg;base64,'),
      );
      expect(limitUl.casy, hasLength(1));
    });

    test('bez_fotky_prazdny_text_porad_chyba_2026_10_13', () async {
      await expectLater(
        asistent().zeptatSe('  '),
        _chyba(AsistentDuvod.prazdnyDotaz),
      );
    });

    test('velka_fotka_se_neodesle_ani_nezapocita_2026_10_13', () async {
      await expectLater(
        asistent().zeptatSeSFotkou(
          'jogurt',
          fotka: AsistentFotka(
            _jpeg(AsistentKonstanty.maxBajtuFotky + 1),
            zamer: ZamerFotky.etiketa,
          ),
        ),
        _chyba(AsistentDuvod.fotkaVelka),
      );
      expect(api.tela, isEmpty);
      expect(limitUl.casy, isEmpty);
    });

    // 🟡 U6-8 (13. 10.): dřív `png_se_neodesle` — PNG se teď odešle
    // s `image/png`; neznámý formát se pořád neodešle ani nezapočítá.
    test('png_se_odesle_neznamy_format_ne_2026_10_13', () async {
      api.fronta.add(
        OdpovedApi.stream(
          streamFunkce(argumentyNavrhu([polozka('Pizza (odhad)')])),
        ),
      );
      await asistent().zeptatSeSFotkou(
        '',
        fotka: AsistentFotka(
          Uint8List.fromList(<int>[0x89, 0x50, 0x4E, 0x47, 0, 0]),
          zamer: ZamerFotky.talir,
        ),
      );
      final posledni = (api.tela.single['input'] as List).last as Map;
      expect(
        ((posledni['content'] as List)[1] as Map)['image_url'] as String,
        startsWith('data:image/png;base64,'),
      );
      expect(limitUl.casy, hasLength(1));

      await expectLater(
        asistent().zeptatSeSFotkou(
          '',
          fotka: AsistentFotka(
            Uint8List.fromList(<int>[1, 2, 3, 4, 5, 6]),
            zamer: ZamerFotky.talir,
          ),
        ),
        _chyba(AsistentDuvod.fotkaFormat),
      );
      expect(api.tela, hasLength(1)); // ⛔ nic dalšího neodešlo
      expect(limitUl.casy, hasLength(1)); // ⛔ ani nezapočítalo
    });

    test('400_obrazek_je_fotka_nepodporovana_bez_opakovani_2026_10_13',
        () async {
      api.fronta.add(
        OdpovedApi.chyba(400, {
          'error': {
            'code': 'invalid_image_format',
            'param': 'input[0].content[1].image_url',
          },
        }),
      );
      await expectLater(
        asistent().zeptatSeSFotkou(
          '',
          fotka: AsistentFotka(_jpeg(), zamer: ZamerFotky.etiketa),
        ),
        _chyba(AsistentDuvod.fotkaNepodporovana),
      );
      expect(api.tela, hasLength(1)); // ⛔ žádné opakování
      // ⛔ hledání na webu se kvůli fotce nezakázalo
      expect(profilVTrezoru(trezor)['web_search'], isNot('ne'));
    });

    test('400_capability_s_fotkou_po_opakovani_bez_webu_2026_10_13',
        () async {
      for (var i = 0; i < 2; i++) {
        api.fronta.add(
          OdpovedApi.chyba(400, {
            'error': {
              'code': 'subscription_sharing_unsupported_capability',
              'param': 'input',
            },
          }),
        );
      }
      await expectLater(
        asistent().zeptatSeSFotkou(
          'kuře s rýží',
          fotka: AsistentFotka(_jpeg(), zamer: ZamerFotky.talir),
        ),
        _chyba(AsistentDuvod.fotkaNepodporovana),
      );
      expect(api.tela, hasLength(2));
    });

    test('odmitnuti_modelu_se_ukaze_jako_text_2026_10_13', () async {
      const odmitnuti = 'Na fotce nevidím žádné jídlo.';
      api.fronta.add(
        OdpovedApi.stream(
          sse({
                'type': 'response.refusal.delta',
                'output_index': 0,
                'delta': odmitnuti,
              }) +
              completed(),
        ),
      );
      final odp = await asistent().zeptatSeSFotkou(
        '',
        fotka: AsistentFotka(_jpeg(), zamer: ZamerFotky.talir),
      );
      expect(odp.navrh, isNull);
      expect(odp.text, odmitnuti);
    });

    test('odmitnuti_jen_v_completed_se_ukaze_jako_text_2026_10_13', () async {
      api.fronta.add(
        OdpovedApi.stream(
          completed(
            output: [
              {
                'type': 'message',
                'content': [
                  {'type': 'refusal', 'refusal': 'Tohle nedokážu přečíst.'},
                ],
              },
            ],
          ),
        ),
      );
      final odp = await asistent().zeptatSeSFotkou(
        '',
        fotka: AsistentFotka(_jpeg(), zamer: ZamerFotky.etiketa),
      );
      expect(odp.text, 'Tohle nedokážu přečíst.');
    });
  });
}
