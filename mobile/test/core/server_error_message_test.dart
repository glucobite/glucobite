// E8 / UI-SAVE (2026-08): odmítnutá hodnota se nesmí „tiše neuložit".
//
// Backend má pro každou validační chybu českou akční hlášku
// (`utils/validation_messages.py` → tělo odpovědi `message`). Tenhle test
// hlídá, že ji mobil opravdu vytáhne a nenahradí ji technickým dumpem
// `DioException […] status code of 422`.
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/utils/server_error_message.dart';

DioException _dioError({
  required int statusCode,
  dynamic data,
  DioExceptionType type = DioExceptionType.badResponse,
}) {
  final req = RequestOptions(path: '/api/v1/profile');
  return DioException(
    requestOptions: req,
    type: type,
    response: Response<dynamic>(
      requestOptions: req,
      statusCode: statusCode,
      data: data,
    ),
  );
}

void main() {
  const fallback = 'Změny se NEULOŽILY.';

  group('describeApiError', () {
    test('422 → česká hláška ze serveru (ne technický dump)', () {
      final e = _dioError(
        statusCode: 422,
        data: {
          'error': 'VALIDATION_ERROR',
          'message': 'HbA1c: hodnota 30 je nad mezí 20 %. Zadejte hodnotu '
              'z laboratorní zprávy.',
          'field': 'lab_hba1c',
          'constraint': 'le',
          'limit': 20,
        },
      );

      final msg = describeApiError(e, fallback: fallback);

      expect(msg, startsWith('HbA1c: hodnota 30 je nad mezí'));
      expect(msg, isNot(contains('DioException')));
    });

    test('HTTPException s dict detailem → nested message', () {
      final e = _dioError(
        statusCode: 400,
        data: {
          'detail': {'error': 'BAD_VALUE', 'message': 'Váha musí být 20–300 kg.'},
        },
      );

      expect(
        describeApiError(e, fallback: fallback),
        'Váha musí být 20–300 kg.',
      );
    });

    test('FastAPI default {"detail": "..."} → text detailu', () {
      final e = _dioError(statusCode: 409, data: {'detail': 'Záznam už existuje.'});
      expect(describeApiError(e, fallback: fallback), 'Záznam už existuje.');
    });

    test('strojový kód v `error` se uživateli neukáže', () {
      final e = _dioError(statusCode: 422, data: {'error': 'VALIDATION_ERROR'});
      final msg = describeApiError(e, fallback: fallback);
      expect(msg, isNot(contains('VALIDATION_ERROR')));
      expect(msg, contains('neplatnou'));
    });

    test('422 bez těla → aspoň řekne, že server hodnotu odmítl', () {
      final e = _dioError(statusCode: 422);
      expect(describeApiError(e, fallback: fallback), contains('odmítl'));
    });

    test('bez připojení → srozumitelná offline hláška', () {
      final req = RequestOptions(path: '/api/v1/profile');
      final e = DioException(
        requestOptions: req,
        type: DioExceptionType.connectionError,
      );
      expect(
        describeApiError(e, fallback: fallback),
        contains('Nejste připojeni'),
      );
    });

    test('5xx → hláška o serveru, ne o uživateli', () {
      final e = _dioError(statusCode: 503, data: '<html>gateway</html>');
      final msg = describeApiError(e, fallback: fallback);
      expect(msg, contains('Server'));
    });

    test('neznámá chyba → fallback (nikdy netvrdí, že se uložilo)', () {
      expect(describeApiError(Exception('boom'), fallback: fallback), fallback);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // ⚖️ 22. 9. 2026 — 409 OD SOUHLASŮ (rozhodnutí majitele 18. 9., bod 10)
  // ═════════════════════════════════════════════════════════════════════
  //
  // 🪤 Tvary níž jsou **skutečné tvary po drátě**, ⛔ ne moje domněnka:
  // router vyhazuje `HTTPException(detail=…)`, ⛔ ale `backend/main.py:610`
  // to přebalí na `{"error": <detail>, "status_code": …}`.
  // ⭐⭐ *Test proti tvaru, který si vymyslím, neověřuje server — ověřuje
  // moji domněnku o něm.* (Tahle past stála 15. 9. 2026 celý den.)
  group('409 od souhlasů → věta ze serveru', () {
    test('consent_text_missing → VĚTA SERVERU, ⛔ ne obecné 409', () {
      // MĚŘÍ: appka vytáhne `zprava` z přebaleného těla. Bez toho by
      // uživatel dostal „Záznam se mezitím změnil jinde" — ⛔ nepravdu:
      // souhlas se neuložil proto, že pro účel NEEXISTUJE ZNĚNÍ.
      final e = _dioError(
        statusCode: 409,
        data: {
          'error': {
            'code': 'consent_text_missing',
            'purpose': 'model_training',
            'duvod': 'chybi_uplne',
            'zprava': 'Pro tenhle účel zatím není znění souhlasu.',
          },
          'status_code': 409,
        },
      );

      final msg = describeApiError(e, fallback: fallback);

      expect(msg, 'Pro tenhle účel zatím není znění souhlasu.');
      expect(msg, isNot(contains('mezitím změnil')));
      expect(msg, isNot(contains('consent_text_missing')));
    });

    test('consent_text_missing i v holém `detail` (kdyby main.py přestal balit)',
        () {
      // MĚŘÍ: rozhoduje `code` v těle, ⛔ ne jméno obalu. Fail-safe.
      final e = _dioError(
        statusCode: 409,
        data: {
          'detail': {
            'code': 'consent_text_missing',
            'purpose': 'model_training',
            'zprava': 'Znění souhlasu zatím nemáme.',
          },
        },
      );
      expect(describeApiError(e, fallback: fallback),
          'Znění souhlasu zatím nemáme.',);
    });

    test('consent_text_missing BEZ věty → aspoň pravda o stavu', () {
      // MĚŘÍ: starší server pošle jen kód ⇒ ⛔ nevymýšlíme si jeho větu,
      // ⭐ ale ani nelžeme obecným „záznam se změnil jinde".
      final e = _dioError(
        statusCode: 409,
        data: {
          'error': {'code': 'consent_text_missing', 'purpose': 'model_training'},
        },
      );
      final msg = describeApiError(e, fallback: fallback);
      expect(msg, contains('znění souhlasu'));
      expect(msg, isNot(contains('mezitím změnil')));
    });

    test('🪤 text_hash_mismatch ⛔ NESMÍ ukázat strojový řetězec', () {
      // 🔴 TA PAST: `detail` je tu doslova
      // `consent_version_invalid:text_hash_mismatch:care_analytics` —
      // a obecné čtení hlášky (`serverMessageFrom`) ho bere jako „větu ze
      // serveru". ⇒ Uživatel by dostal STROJOVÝ KÓD.
      // ⭐⭐ *Obecné čtení hlášky musí stát AŽ ZA vším, co má vlastní význam.*
      final e = _dioError(
        statusCode: 409,
        data: {'detail': 'consent_version_invalid:text_hash_mismatch:care_analytics'},
      );

      final msg = describeApiError(e, fallback: fallback);

      expect(msg, isNot(contains('consent_version_invalid')));
      expect(msg, isNot(contains('text_hash_mismatch')));
      expect(msg, contains('znění'));
      // ⭐ A musí říct, CO S TÍM — samo konstatování nestačí.
      expect(msg, contains('znovu'));
    });

    test('stale_or_unknown_version → věta o starší verzi znění', () {
      // MĚŘÍ, že se dva různé důvody ⛔ neslijí v jednu větu — appka má
      // starší text, ⛔ ne rozešlý otisk.
      final e = _dioError(
        statusCode: 409,
        data: {
          'error': 'consent_version_invalid:stale_or_unknown_version:care_analytics:3',
          'status_code': 409,
        },
      );
      final msg = describeApiError(e, fallback: fallback);
      expect(msg, contains('starší verzi'));
      expect(msg, isNot(contains('consent_version_invalid')));
    });

    test('⛔ 409 odjinud (duplicitní jídlo) se tím NEZMĚNÍ', () {
      // 🪤 Kontrolní vzorek: kdyby nová větev brala každé 409, tvrdila by
      // o duplicitním zápisu něco o souhlasech. ⭐ Rozhoduje KÓD, ⛔ ne stav.
      final e = _dioError(statusCode: 409, data: {'error': 'DUPLICATE_KEY'});
      final msg = describeApiError(e, fallback: fallback);
      expect(msg, contains('mezitím změnil'));
      expect(msg, isNot(contains('souhlas')));
    });

    test('⛔ 409 „zastaví se sběr" zůstává na DIALOGU, ⛔ ne v hlášce', () {
      // ⚠️ Jeho `zprava` končí návodem `{"potvrzuji_vypnuti_sberu": true}` —
      // ⛔ strojový text do hlášky nepatří. Tenhle 409 má vlastní dialog
      // (`odvolani_s_potvrzenim.dart`) a hláška se k němu ⛔ nesmí dostat
      // jako „věta ze serveru".
      final e = _dioError(
        statusCode: 409,
        data: {
          'error': {
            'code': 'revoke_stops_data_collection',
            'zastavi_se': ['Dexcom'],
            'zprava': 'Potvrďte opakováním požadavku s '
                '{"potvrzuji_vypnuti_sberu": true}.',
          },
        },
      );
      final msg = describeApiError(e, fallback: fallback);
      expect(msg, isNot(contains('potvrzuji_vypnuti_sberu')));
    });
  });

  group('serverMessageFrom', () {
    test('nemapová těla nespadnou', () {
      expect(serverMessageFrom(null), isNull);
      expect(serverMessageFrom(<dynamic>[1, 2]), isNull);
      expect(serverMessageFrom('  '), isNull);
    });

    test('seznam Pydantic chyb → první msg', () {
      expect(
        serverMessageFrom({
          'detail': [
            {'loc': ['body', 'icr'], 'msg': 'Input should be ≥ 0.1'},
          ],
        }),
        'Input should be ≥ 0.1',
      );
    });
  });
}
