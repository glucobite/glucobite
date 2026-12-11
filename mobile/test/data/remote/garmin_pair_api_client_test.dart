import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/remote/garmin_pair_api_client.dart';

/// Klient párování hodinek po OTOČENÍ směru (2026-08-27) a po ROZDĚLENÍ
/// claimu na lookup + confirm (tentýž den, druhá vlna).
///
/// Hlídá smlouvu se serverem (`backend/routers/garmin_ciq.py`,
/// `backend/services/garmin_pair_service.py`):
///   1. abeceda kódu se NESMÍ rozejít se serverovou `CODE_ALPHABET`,
///   2. `/pair-lookup` a `/pair-confirm` jdou na správné cesty a posílají
///      očištěný osmiznakový kód — ⛔ zrušený `/pair-claim` by dal 404,
///   3. `pairing_id` z lookupu se do confirmu přenáší BEZE ZMĚNY,
///   4. `device_model` se překládá na čitelný název, ale neznámý zůstává
///      SYROVÝ — ⛔ nikdy „neznámé zařízení".
///
///     cd mobile && flutter test test/data/remote/garmin_pair_api_client_test.dart
class MockDio extends Mock implements Dio {}

const _lookupPath = '/api/v1/garmin-ciq/pair-lookup';
const _confirmPath = '/api/v1/garmin-ciq/pair-confirm';

void main() {
  // ───────────────────── abeceda a formát kódu ─────────────────────

  group('abeceda kódu', () {
    test('sedí na serverovou CODE_ALPHABET', () {
      // ⛔ Kdyby se rozešly, appka by uživateli nepustila do pole znak, který
      // mu na displeji hodinek reálně svítí (nebo naopak).
      expect(kGarminPairAlphabet, 'ABCDEFGHJKMNPQRSTUVWXYZ23456789');
      expect(kGarminPairAlphabet.length, 31);
      expect(kGarminPairCodeLength, 8);
    });

    test('neobsahuje ANI JEDEN znak z matoucích dvojic', () {
      // Server vyhazuje oba znaky z každé dvojice (0/O, 1/I/L). Právě proto
      // se překlep nedá „opravit" — není na co mapovat.
      for (final ch in ['0', 'O', '1', 'I', 'L']) {
        expect(kGarminPairAlphabet.contains(ch), isFalse, reason: ch);
      }
    });
  });

  group('sanitizeGarminPairCode', () {
    test('velká písmena, bez pomlček a mezer', () {
      expect(sanitizeGarminPairCode('k7m4-p2xq'), 'K7M4P2XQ');
      expect(sanitizeGarminPairCode('K7M4 P2XQ'), 'K7M4P2XQ');
      expect(sanitizeGarminPairCode('  K7M4P2XQ  '), 'K7M4P2XQ');
    });

    test('znaky mimo abecedu vypadnou', () {
      expect(sanitizeGarminPairCode('K0O1IL7M4P2XQ'), 'K7M4P2XQ');
      expect(sanitizeGarminPairCode('K7M4P2XQ!?'), 'K7M4P2XQ');
      // Diakritika i písmena mimo abecedu vypadnou stejně jako interpunkce
      // — do kódu se nikdy nedostanou.
      expect(sanitizeGarminPairCode('KÓD K7M4P2'), 'KDK7M4P2');
    });

    test('nikdy nevrátí víc než osm znaků', () {
      expect(sanitizeGarminPairCode('ABCDEFGHJKMN').length, 8);
      expect(sanitizeGarminPairCode('ABCDEFGHJKMN'), 'ABCDEFGH');
    });

    test('prázdný vstup projde bez pádu', () {
      expect(sanitizeGarminPairCode(''), '');
      expect(sanitizeGarminPairCode('---'), '');
    });
  });

  group('formatGarminPairCode', () {
    test('vloží pomlčku až od pátého znaku', () {
      // Kdyby se lepila hned po čtvrtém, backspace by se s ní přetahoval.
      expect(formatGarminPairCode(''), '');
      expect(formatGarminPairCode('K7M4'), 'K7M4');
      expect(formatGarminPairCode('K7M4P'), 'K7M4-P');
      expect(formatGarminPairCode('K7M4P2XQ'), 'K7M4-P2XQ');
    });
  });

  // ───────────────────────── název modelu ─────────────────────────

  group('garminModelLabel', () {
    test('známé Connect IQ product id → marketingový název', () {
      expect(garminModelLabel('venusq2'), 'Venu Sq 2');
      expect(garminModelLabel('VENUSQ2'), 'Venu Sq 2');
      expect(garminModelLabel('fenix8'), 'fēnix 8');
    });

    test('neznámý model zůstane SYROVÝ', () {
      // Widget reálně posílá `partNumber`. T1-25 (T2-A, 30. 9. 2026): čísla
      // dílů 6 podporovaných produktů mají název (test
      // `t2a_garmin_model_partnumber_2026_09_30_test.dart`); NEZNÁMÉ číslo
      // dílu zůstává syrové.
      expect(garminModelLabel('006-B9999-00'), '006-B9999-00');
      expect(garminModelLabel('unknown'), 'unknown');
    });

    test('chybějící model → null (volající to musí ošetřit)', () {
      expect(garminModelLabel(null), isNull);
      expect(garminModelLabel('   '), isNull);
    });
  });

  test('GarminDevice.title používá stejnou mapu názvů jako dialog', () {
    expect(
      GarminDevice.fromJson(const <String, dynamic>{
        'id': 7,
        'device_model': 'venusq2',
      }).title,
      'Garmin Venu Sq 2',
    );
    expect(
      GarminDevice.fromJson(const <String, dynamic>{'id': 7}).title,
      'Hodinky Garmin',
    );
  });

  // ────────────────────────── lookupPairCode ──────────────────────────

  group('lookupPairCode', () {
    late MockDio dio;
    late GarminPairApiClient client;

    Response<Map<String, dynamic>> ok(Map<String, dynamic>? body) =>
        Response<Map<String, dynamic>>(
          statusCode: 200,
          data: body,
          requestOptions: RequestOptions(path: _lookupPath),
        );

    setUp(() {
      dio = MockDio();
      client = GarminPairApiClient(dio: dio);
    });

    test('jde na /pair-lookup a posílá OČIŠTĚNÝ osmiznakový kód', () async {
      when(
        () => dio.post<Map<String, dynamic>>(
          _lookupPath,
          data: any(named: 'data'),
        ),
      ).thenAnswer(
        (_) async => ok(const {
          'device_model': 'venusq2',
          'expires_in_seconds': 248,
          'pairing_id': '3f2a',
        }),
      );

      // Uživatel opsal kód s pomlčkou a malými písmeny.
      final lookup = await client.lookupPairCode('k7m4-p2xq');

      expect(lookup.deviceModel, 'venusq2');
      expect(lookup.modelLabel, 'Venu Sq 2');
      expect(lookup.expiresInSeconds, 248);
      expect(lookup.pairingId, '3f2a');

      final sent = verify(
        () => dio.post<Map<String, dynamic>>(
          _lookupPath,
          data: captureAny(named: 'data'),
        ),
      ).captured.single as Map<String, dynamic>;
      // ⚠️ Server si to sice umí srovnat sám, ale dvě různá „správná" znění
      // téhož kódu jsou zbytečná past.
      // ⛔ Zrušená cesta `/pair-claim` by skončila 404.
      expect(sent, {'code': 'K7M4P2XQ'});
    });

    test('chybějící device_model → null, ne prázdný řetězec', () async {
      // Starší build widgetu model neposílá. `null` je pro obrazovku signál,
      // že MUSÍ varovat — prázdný řetězec by prošel jako „všechno v pořádku".
      when(
        () => dio.post<Map<String, dynamic>>(
          _lookupPath,
          data: any(named: 'data'),
        ),
      ).thenAnswer((_) async => ok(const {'device_model': null}));

      final lookup = await client.lookupPairCode('K7M4P2XQ');
      expect(lookup.deviceModel, isNull);
      expect(lookup.modelLabel, isNull);
    });

    test('prázdné tělo odpovědi neshodí klienta', () async {
      when(
        () => dio.post<Map<String, dynamic>>(
          _lookupPath,
          data: any(named: 'data'),
        ),
      ).thenAnswer((_) async => ok(null));

      final lookup = await client.lookupPairCode('K7M4P2XQ');
      expect(lookup.deviceModel, isNull);
      // Prázdné `pairing_id` skončí na serveru jako běžná chyba párování,
      // ne pádem tady.
      expect(lookup.pairingId, '');
      expect(lookup.expiresInSeconds, 0);
    });

    test('400 invalid_code propadne volajícímu jako DioException', () async {
      // Klient chybu NEPŘEKLÁDÁ — hlášku pro uživatele skládá obrazovka
      // (`{"detail": "invalid_code"}` se uživateli ukázat nesmí).
      when(
        () => dio.post<Map<String, dynamic>>(
          _lookupPath,
          data: any(named: 'data'),
        ),
      ).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: _lookupPath),
          type: DioExceptionType.badResponse,
          response: Response<dynamic>(
            statusCode: 400,
            data: const {'detail': 'invalid_code'},
            requestOptions: RequestOptions(path: _lookupPath),
          ),
        ),
      );

      expect(
        () => client.lookupPairCode('K7M4P2XQ'),
        throwsA(
          isA<DioException>().having(
            (e) => e.response?.statusCode,
            'statusCode',
            400,
          ),
        ),
      );
    });
  });

  // ────────────────────────── confirmPairCode ──────────────────────────

  group('confirmPairCode', () {
    late MockDio dio;
    late GarminPairApiClient client;

    Response<Map<String, dynamic>> ok(Map<String, dynamic>? body) =>
        Response<Map<String, dynamic>>(
          statusCode: 200,
          data: body,
          requestOptions: RequestOptions(path: _confirmPath),
        );

    setUp(() {
      dio = MockDio();
      client = GarminPairApiClient(dio: dio);
    });

    test('jde na /pair-confirm a přenáší pairing_id BEZE ZMĚNY', () async {
      when(
        () => dio.post<Map<String, dynamic>>(
          _confirmPath,
          data: any(named: 'data'),
        ),
      ).thenAnswer((_) async => ok(const {'device_model': 'venusq2'}));

      final confirmation =
          await client.confirmPairCode('k7m4-p2xq', '3f2a-neprůhledné');

      expect(confirmation.deviceModel, 'venusq2');
      expect(confirmation.modelLabel, 'Venu Sq 2');

      final sent = verify(
        () => dio.post<Map<String, dynamic>>(
          _confirmPath,
          data: captureAny(named: 'data'),
        ),
      ).captured.single as Map<String, dynamic>;
      // ⛔ `pairing_id` je neprůhledná spojka — appka ji NESMÍ „očišťovat"
      // stejně jako kód, jinak by na serveru přestala sedět.
      expect(sent, {'code': 'K7M4P2XQ', 'pairing_id': '3f2a-neprůhledné'});
    });

    test('prázdné tělo odpovědi neshodí klienta', () async {
      when(
        () => dio.post<Map<String, dynamic>>(
          _confirmPath,
          data: any(named: 'data'),
        ),
      ).thenAnswer((_) async => ok(null));

      final confirmation = await client.confirmPairCode('K7M4P2XQ', '3f2a');
      expect(confirmation.deviceModel, isNull);
      expect(confirmation.modelLabel, isNull);
    });

    test('400 (vypršelo mezi lookupem a confirmem) propadne volajícímu',
        () async {
      when(
        () => dio.post<Map<String, dynamic>>(
          _confirmPath,
          data: any(named: 'data'),
        ),
      ).thenThrow(
        DioException(
          requestOptions: RequestOptions(path: _confirmPath),
          type: DioExceptionType.badResponse,
          response: Response<dynamic>(
            statusCode: 400,
            data: const {'detail': 'invalid_code'},
            requestOptions: RequestOptions(path: _confirmPath),
          ),
        ),
      );

      expect(
        () => client.confirmPairCode('K7M4P2XQ', '3f2a'),
        throwsA(
          isA<DioException>().having(
            (e) => e.response?.statusCode,
            'statusCode',
            400,
          ),
        ),
      );
    });
  });
}
