// 🔴🔴 POJISTKA: odvolání souhlasu s integracemi ⛔ NESMÍ proběhnout potichu.
//
// ## Co se opravovalo (AUD-07 část 2, dodělávka, 15. 9. 2026)
//
// Backend 1.13.0 při odvolání `third_party_integrations` **opravdu zastaví
// sběr** (`is_active = False`). Do té doby byl REVOKE prázdné gesto —
// Dexcom sbíral dál.
//
// 🔴 Jenže pro uživatele, který má **jen Dexcom**, je serverový sběr
// JEDINÝM zdrojem nočních alarmů. Mobilní kód si to sám píše:
//
//     „pro uživatele bez Libre creds (jen Dexcom) je `GET /glucose/readings/`
//      JEDINÝM zdrojem nočních alarmů"
//     — background_cgm_service.dart
//
// ⇒ Odvolání souhlasu mu **vypne hypo alarmy**. To je při odvolání správný
// výsledek — ⛔ ale ⭐ **nikdy se to nesmí stát potichu**.
//
// ## ⭐⭐ Pravidlo, které tenhle test zamyká
//
// *Bezpečnostní cestu zavírá jen VÝSLOVNÉ rozhodnutí člověka, ⛔ nikdy tichý
// zámek — a „výslovné" znamená, že mu appka předem řekne KONKRÉTNĚ, co se
// vypne.*
//
// 🪤 Server je proti tichu pojištěný sám: bez příznaku
// `potvrzuji_vypnuti_sberu` vrátí **409**. Tenhle test hlídá druhou půlku —
// že klient ten příznak ⛔ **neposílá automaticky**, protože tím by se
// pojistka obešla a dialog by byl na ozdobu.
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/consents_api_client.dart';

/// Dio, které si pamatuje, co mu kdo poslal.
class _SpyDio implements Dio {
  final List<({String cesta, Object? telo})> pozadavky = [];

  /// Když je nastavené, `post` tím rovnou selže — ⭐ simulace serveru,
  /// který bez potvrzení odmítá.
  DioException? odpovedChyba;

  @override
  Future<Response<T>> post<T>(
    String path, {
    Object? data,
    Map<String, dynamic>? queryParameters,
    Options? options,
    CancelToken? cancelToken,
    ProgressCallback? onSendProgress,
    ProgressCallback? onReceiveProgress,
  }) async {
    pozadavky.add((cesta: path, telo: data));
    if (odpovedChyba != null) throw odpovedChyba!;
    return Response<T>(requestOptions: RequestOptions(path: path));
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

DioException _odmitnuti409() => DioException(
      requestOptions: RequestOptions(path: '/revoke'),
      type: DioExceptionType.badResponse,
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/revoke'),
        statusCode: 409,
        data: {
          'detail': {
            'code': 'revoke_stops_data_collection',
            'aktivni_integrace': {'dexcom': 1, 'libre': 0},
            'zprava': 'Odvoláním souhlasu se zastaví sběr dat…',
          },
        },
      ),
    );

void main() {
  late _SpyDio dio;
  late ConsentsApiClient klient;

  setUp(() {
    dio = _SpyDio();
    klient = ConsentsApiClient(dio: dio);
  });

  group('🔴 klient ⛔ NEPOTVRZUJE sám za uživatele', () {
    test('🔴🔴 výchozí odvolání ⛔ NEPOSÍLÁ potvrzení', () async {
      await klient.revoke('third_party_integrations');

      expect(dio.pozadavky, hasLength(1));
      expect(
        dio.pozadavky.single.telo,
        isNull,
        reason: '🔴🔴 Kdyby klient posílal `potvrzuji_vypnuti_sberu` sám, '
            'serverová pojistka by byla k ničemu a odvolání by člověku '
            'vyplo noční alarmy BEZ VAROVÁNÍ. '
            '⭐⭐ Potvrzení smí vzniknout JEN kliknutím v dialogu.',
      );
    });

    test('✅ s potvrzením se příznak pošle (jinak by odvolání nešlo nikdy)',
        () async {
      await klient.revoke(
        'third_party_integrations',
        potvrzujiVypnutiSberu: true,
      );

      expect(
        dio.pozadavky.single.telo,
        {'potvrzuji_vypnuti_sberu': true},
        reason: '🪤 Kdyby se příznak neposílal ani po potvrzení, server by '
            'odvolání odmítal donekonečna — a člověk by souhlas ⛔ nemohl '
            'odvolat vůbec. To je jiná chyba, stejně vážná.',
      );
    });

    test('⭐ ostatní účely se chovají beze změny', () async {
      await klient.revoke('analytics_diagnostics');
      expect(
        dio.pozadavky.single.telo,
        isNull,
        reason: '⛔ Jen integrace vypínají sběr. U ostatních účelů by '
            'potvrzovací dialog byl varování nad stavem, který nenastane.',
      );
    });
  });

  group('🪤 pojistky pod ostatními testy', () {
    test('⭐ odmítnutí 409 se OPRAVDU dostane k volajícímu', () async {
      // 🪤 Kdyby klient 409 spolkl a tvářil se, že odvolání prošlo,
      // obrazovka by dialog nikdy neukázala — a přepínač by zůstal
      // vypnutý, i když na serveru souhlas pořád platí.
      dio.odpovedChyba = _odmitnuti409();

      expect(
        () => klient.revoke('third_party_integrations'),
        throwsA(isA<DioException>()),
      );
    });

    test('⭐ tělo odmítnutí nese, CO se vypne (jinak nejde napsat dialog)', () {
      final detail = (_odmitnuti409().response!.data as Map)['detail'] as Map;

      expect(detail['code'], 'revoke_stops_data_collection');
      expect(
        detail['aktivni_integrace'],
        isA<Map>(),
        reason: '⭐⭐ Dialog musí říct KONKRÉTNĚ „vypne se Dexcom", '
            '⛔ ne obecné „opravdu chcete?". Obecná otázka se odklikne '
            'bez čtení — a přesně to je ten tichý výsledek, kterému '
            'tahle pojistka brání.',
      );
    });
  });
}
