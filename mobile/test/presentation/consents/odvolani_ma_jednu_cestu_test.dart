// 🛡️ Odvolání souhlasu má v UI JEDNU cestu — a ta se ptá PŘEDEM.
//
// PROČ TENHLE TEST EXISTUJE
// -------------------------
// 🔎 Nález 15. 9. 2026. Dialog „odvoláním se zastaví sběr dat" byl napsaný
// přímo v `consents_page.dart`. Jenže `revoke()` se volá i z
// `reconsent_page.dart`, která prochází **všechny** účely včetně
// `third_party_integrations`.
//
// ⇒ Z Nastavení → Souhlasy appka varovala. Z obrazovky nového znění ⛔ NE —
// a člověk si tudy mohl potichu vypnout sběr, a s ním i **noční hypo alarmy**.
//
// ⭐⭐ PRAVIDLO: *Novou kontrolu dáváš tam, kde věc VZNIKÁ, ⛔ ne tam, kde
// ses na ni zrovna díval.*
//
// 🪤 A druhá chyba ze stejného dne: mobil si jméno zdroje překládal sám
// (`klic == 'dexcom' ? 'Dexcom' : 'FreeStyle Libre'`) ⇒ **Garmin by se
// uživateli ukázal jako „FreeStyle Libre"**.
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/presentation/pages/consents/odvolani_s_potvrzenim.dart';

/// Soubory v `presentation/`, které smějí volat `repo.revoke(` přímo —
/// ⭐ jmenovitě a **s důvodem**. ⛔ Přidávat sem něco bez důvodu je ta samá
/// chyba, jakou tenhle test hlídá.
const Map<String, String> vyjimky = <String, String>{
  'odvolani_s_potvrzenim.dart':
      'To JE ta jedna cesta — dialog je uvnitř ní.',
  'summary_step.dart':
      'Prepina JEN analytics_diagnostics, u ktereho server 409 nevraci. '
          'Sahat do pruvodce kvuli stavu, ktery nenastane, je zbytecne riziko.',
};

DioException _konflikt(Map<String, dynamic> detail) => DioException(
      requestOptions: RequestOptions(path: '/api/v1/consents/x/revoke'),
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/consents/x/revoke'),
        statusCode: 409,
        // 🔴 SKUTECNY tvar: `main.py:638` prebaluje na `{"error": …}`.
        data: <String, dynamic>{'error': detail, 'status_code': 409},
      ),
      type: DioExceptionType.badResponse,
    );

void main() {
  group('jedna cesta ven', () {
    test('zadna jina obrazovka nevola revoke primo', () {
      final dir = Directory('lib/presentation');
      expect(dir.existsSync(), isTrue,
          reason: '⛔ Nenasel jsem lib/presentation — meridlo je slepe.',);

      final hrisnici = <String>[];
      for (final entity in dir.listSync(recursive: true)) {
        if (entity is! File || !entity.path.endsWith('.dart')) continue;
        final jmeno = entity.uri.pathSegments.last;
        if (vyjimky.containsKey(jmeno)) continue;
        final text = entity.readAsStringSync();
        if (text.contains('.revoke(')) hrisnici.add(jmeno);
      }

      expect(
        hrisnici,
        isEmpty,
        reason: '⛔ Tyhle obrazovky volaji revoke() primo, takze se '
            'NEZEPTAJI pred zastavenim sberu: $hrisnici. Pouzij '
            'odvolejSPotvrzenim() z odvolani_s_potvrzenim.dart.',
      );
    });

    test('meridlo umi zcervenat (pozitivni kontrola)', () {
      // Soubor, ktery vyjimku MA, retezec opravdu obsahuje — kdyby ne,
      // test vyse by prochazel naprazdno.
      final f = File(
        'lib/presentation/pages/consents/odvolani_s_potvrzenim.dart',
      );
      expect(f.existsSync(), isTrue);
      expect(f.readAsStringSync().contains('.revoke('), isTrue);
    });

    test('kazda vyjimka ma poradny duvod', () {
      for (final zaznam in vyjimky.entries) {
        expect(zaznam.value.trim().length, greaterThanOrEqualTo(30),
            reason: '⛔ Vyjimka ${zaznam.key} nema poradny duvod.',);
      }
    });
  });

  group('poznani 409', () {
    test('rozhoduje KOD, ne stavovy kod', () {
      // ⚠️ 409 se v appce pouziva i jinde (text_hash_mismatch).
      expect(jeZastaveniSberu(_konflikt({'code': 'text_hash_mismatch'})),
          isFalse,);
      expect(jeZastaveniSberu(_konflikt({'code': kKodZastaveniSberu})), isTrue);
    });

    test('jina chyba nez 409 to neni', () {
      final e = DioException(
        requestOptions: RequestOptions(path: '/x'),
        type: DioExceptionType.connectionError,
      );
      expect(jeZastaveniSberu(e), isFalse);
    });
  });

  group('veta pro cloveka', () {
    test('pouzije jmena ze SERVERU', () {
      final dopad = rozeberDopad(_konflikt({
        'code': kKodZastaveniSberu,
        'zastavi_se': <String>['Dexcom', 'Garmin Connect'],
        'nejiste': <String>[],
      }),);
      expect(dopad.zastaviSe, <String>['Dexcom', 'Garmin Connect']);
      expect(dopad.popis, contains('Garmin Connect'));
      // 🪤 Ta konkretni chyba: Garmin NESMI byt oznacen jako Libre.
      expect(dopad.popis, isNot(contains('FreeStyle Libre')));
    });

    test('nejiste zdroje rekne jako nejistotu, ⛔ ne jako jistotu', () {
      final dopad = rozeberDopad(_konflikt({
        'code': kKodZastaveniSberu,
        'zastavi_se': <String>['Dexcom'],
        'nejiste': <String>['Oura Ring'],
      }),);
      expect(dopad.popis, contains('Zastaví se sběr dat z: Dexcom.'));
      expect(dopad.popis, contains('se nepodařilo zjistit'));
      expect(dopad.popis, contains('Oura Ring'));
    });

    test('starsi server (jen pocty) porad funguje', () {
      // ⛔ Nouzova cesta nesmi zmizet — appka muze byt nasazena driv nez server.
      final dopad = rozeberDopad(_konflikt({
        'code': kKodZastaveniSberu,
        'aktivni_integrace': <String, dynamic>{
          'dexcom': 1,
          'libre': 0,
          'garmin': 2,
          'oura': -1,
        },
      }),);
      expect(dopad.zastaviSe, containsAll(<String>['Dexcom', 'Garmin Connect']));
      // Nula do varovani NEPATRI.
      expect(dopad.zastaviSe, isNot(contains('FreeStyle Libre')));
      expect(dopad.nejiste, <String>['Oura Ring']);
    });

    test('neznamy klic se ukaze, ⛔ nezmizi a ⛔ nedostane cizi jmeno', () {
      final dopad = rozeberDopad(_konflikt({
        'code': kKodZastaveniSberu,
        'aktivni_integrace': <String, dynamic>{'novy_senzor': 3},
      }),);
      expect(dopad.zastaviSe, <String>['novy_senzor']);
      expect(dopad.zastaviSe, isNot(contains('FreeStyle Libre')));
    });

    test('prazdna odpoved nikdy netvrdi, ze se nic nestane', () {
      final dopad = rozeberDopad(_konflikt({'code': kKodZastaveniSberu}));
      expect(dopad.zastaviSe, isEmpty);
      expect(dopad.nejiste, isEmpty);
      // ⭐ Obecna veta — ⛔ ale porad varovani.
      expect(dopad.popis, contains('Zastaví se sběr dat'));
    });

    test('veta o alarmech je soucasti dialogu, ⛔ ne volitelna', () {
      final zdroj = File(
        'lib/presentation/pages/consents/odvolani_s_potvrzenim.dart',
      ).readAsStringSync();
      expect(zdroj, contains('přestanou se '));
      expect(zdroj, contains('vyhodnocovat i noční alarmy'));
    });
  });
}
