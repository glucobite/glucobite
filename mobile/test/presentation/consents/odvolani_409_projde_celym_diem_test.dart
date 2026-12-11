// 🔬 ZKOUŠKA NAOSTRO: pozná appka 409 tak, jak ho SERVER opravdu posílá?
//
// PROČ TENHLE TEST VZNIKL
// -----------------------
// 🔴 15. 9. 2026 ráno: backend 409 vrátil (doloženo v logu 6×), telefon měl
// nový kód (`app_error_log.app_version = 1.5.0+10`, `screen = consents`)
// — a dialog se přesto ⛔ neukázal. Místo něj obecné „Změnu se nepodařilo
// uložit".
//
// 🪤 Testy, co jsem k tomu napsal 15. 9., tuhle chybu ⛔ nemohly chytit:
// testovaly `ConsentsApiClient` proti **podvrženému Diu** a rozpoznání
// odpovědi proti **ručně poskládané mapě**. Obojí přeskakuje přesně tu
// vrstvu, kde se to láme — **skutečné Dio, které dekóduje skutečné bajty**.
//
// ⭐⭐ PRAVIDLO: *Test, který si vstup vyrobí sám, neověřuje cestu — ověřuje
// jen mou představu o ní.*
//
// Tenhle test proto jede přes **opravdové Dio** s vlastním adaptérem, který
// vrátí **bajt po bajtu to, co posílá FastAPI** (`HTTPException(detail={…})`
// → `{"detail": {…}}`, hlavička `application/json`).
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/presentation/pages/consents/odvolani_s_potvrzenim.dart';

/// Tělo, které FastAPI vrací z `routers/consents.py` (stav 15. 9. 2026).
/// ⚠️ Kdyby se změnilo na serveru, MUSÍ se změnit i tady — jinak tenhle
/// test hlídá minulost.
const String _teloZeServeru = '{"error":{"code":"revoke_stops_data_collection",'
    '"aktivni_integrace":{"dexcom":1,"libre":0,"garmin":0,"oura":0},'
    '"zastavi_se":["Dexcom"],"nejiste":[],'
    '"zprava":"Odvoláním souhlasu se zastaví sběr dat z připojených zdrojů."},'
    '"status_code":409}';

/// Holy FastAPI tvar — kdyby obsluzna rutina v `main.py` zmizela.
/// ⭐ Appka musi umet OBA, jinak by ji rozbila zmena na serveru.
const String _teloBezPrebaleni =
    '{"detail":{"code":"revoke_stops_data_collection",'
    '"aktivni_integrace":{"dexcom":1},"zastavi_se":["Dexcom"],"nejiste":[]}}';

/// Adaptér, který vrátí přesně zadané bajty + hlavičky. ⭐ Žádná mapa,
/// žádná zkratka — tudy teče totéž, co po síti.
class _ServerNaOko implements HttpClientAdapter {
  _ServerNaOko({
    required this.stav,
    required this.telo,
    this.contentType = 'application/json',
  });

  final int stav;
  final String telo;
  final String? contentType;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    return ResponseBody.fromString(
      telo,
      stav,
      headers: <String, List<String>>{
        if (contentType != null)
          Headers.contentTypeHeader: <String>[contentType!],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

Dio _dio(_ServerNaOko adapter) {
  // ⚠️ ZÁMĚRNĚ stejné BaseOptions jako `ApiClient.create` — kdyby tam byl
  // rozdíl (třeba responseType), test by ho měl odhalit, ⛔ ne zamaskovat.
  final dio = Dio(BaseOptions(
    baseUrl: 'https://example.invalid',
    contentType: 'application/json',
  ),);
  dio.httpClientAdapter = adapter;
  return dio;
}

void main() {
  group('🔬 409 ze serveru projde celým Diem', () {
    test('🔴 TA ZKOUŠKA: appka odmítnutí POZNÁ', () async {
      final klient = ConsentsApiClient(
        dio: _dio(_ServerNaOko(stav: 409, telo: _teloZeServeru)),
      );

      DioException? chycena;
      try {
        await klient.revoke('third_party_integrations');
      } on DioException catch (e) {
        chycena = e;
      }

      expect(chycena, isNotNull,
          reason: '⛔ Dio 409 vůbec nevyhodilo — pak by se dialog nikdy '
              'nespustil a odvolání by se tvářilo jako úspěch.',);
      expect(
        jeZastaveniSberu(chycena!),
        isTrue,
        reason: '🔴🔴 TOHLE je ta chyba z 15. 9.: server 409 poslal, appka '
            'ho nepoznala a ukázala obecné „Změnu se nepodařilo uložit". '
            'Tvar těla: ${chycena.response?.data.runtimeType}',
      );
    });

    test('⭐ a přečte z něj KONKRÉTNÍ zdroj', () async {
      final klient = ConsentsApiClient(
        dio: _dio(_ServerNaOko(stav: 409, telo: _teloZeServeru)),
      );
      try {
        await klient.revoke('third_party_integrations');
        fail('mělo to vyhodit DioException');
      } on DioException catch (e) {
        final dopad = rozeberDopad(e);
        expect(dopad.zastaviSe, <String>['Dexcom']);
        expect(dopad.popis, contains('Dexcom'));
      }
    });

    test('🪤 tělo bez hlavičky application/json — Dio ho NEDEKÓDUJE', () async {
      // ⭐ Tohle je nejpodezřelejší varianta reálného selhání: kdyby někde
      // v cestě (reverzní proxy) hlavička zmizela, Dio nechá tělo jako
      // ŘETĚZEC a `data is Map` selže ⇒ appka odmítnutí nepozná.
      final klient = ConsentsApiClient(
        dio: _dio(_ServerNaOko(
          stav: 409,
          telo: _teloZeServeru,
          contentType: null,
        ),),
      );
      try {
        await klient.revoke('third_party_integrations');
        fail('mělo to vyhodit DioException');
      } on DioException catch (e) {
        // ⚠️ Dokumentujeme SKUTEČNÉ chování, ⛔ nepřejeme si ho.
        // Když je tělo řetězec, `jeZastaveniSberu` vrátí false — a přesně
        // tak vypadala chyba z 15. 9.
        final jeMapa = e.response?.data is Map;
        if (!jeMapa) {
          expect(jeZastaveniSberu(e), isFalse,
              reason: '⭐ Když tělo není mapa, appka to poznat NEMŮŽE. '
                  'Pak je viník v cestě k telefonu, ⛔ ne v appce.',);
        }
      }
    });

    test('⛔ 409 z JINÉHO důvodu se za tohle nevydává', () async {
      final klient = ConsentsApiClient(
        dio: _dio(_ServerNaOko(
          stav: 409,
          telo: '{"detail":"consent_version_invalid:stale"}',
        ),),
      );
      try {
        await klient.revoke('care_analytics');
        fail('mělo to vyhodit DioException');
      } on DioException catch (e) {
        expect(jeZastaveniSberu(e), isFalse);
      }
    });

    test('⭐ appka zvládne i tvar BEZ přebalení (kdyby rutina zmizela)',
        () async {
      final klient = ConsentsApiClient(
        dio: _dio(_ServerNaOko(stav: 409, telo: _teloBezPrebaleni)),
      );
      try {
        await klient.revoke('third_party_integrations');
        fail('mělo to vyhodit DioException');
      } on DioException catch (e) {
        expect(jeZastaveniSberu(e), isTrue);
        expect(rozeberDopad(e).zastaviSe, <String>['Dexcom']);
      }
    });

    test('⭐ potvrzené odvolání projde (200) a ⛔ nic se neptá', () async {
      final klient = ConsentsApiClient(
        dio: _dio(_ServerNaOko(stav: 200, telo: '{"purpose":"x"}')),
      );
      await klient.revoke(
        'third_party_integrations',
        potvrzujiVypnutiSberu: true,
      );
      // Bez výjimky = hotovo.
    });
  });

  group('🪤 pojistka pod tímhle testem', () {
    test('tělo v testu je opravdu platný JSON serverového tvaru', () {
      final rozebrano = jsonDecode(_teloZeServeru) as Map<String, dynamic>;
      final detail = rozebrano['error'] as Map<String, dynamic>;
      expect(detail['code'], kKodZastaveniSberu);
      expect(detail['zastavi_se'], isA<List<dynamic>>());
    });
  });
}
