/// 🔗 Testy seznamu vydaných odkazů (19. 9. 2026).
///
/// 🔴 Hlídá se tu **jedna věta, která byla roky lež**: *„odkaz můžete
/// kdykoli zneplatnit"*. Aby zas nebyla, musí platit:
///   1. server = pravda o STAVU (appka si stav ⛔ nedopočítává),
///   2. telefon = URL (server ji ⛔ ukázat NEUMÍ — drží jen SHA-256),
///   3. zneplatnění ⛔ NIKDY neselže potichu.
library;

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'package:mobile/data/repositories/vydane_odkazy_repository.dart';

/// 🔐 Trezor v paměti. ⛔ Žádné platform channels v unit testu.
class _PametovyTrezor implements FlutterSecureStorage {
  final Map<String, String> data = {};

  /// 🪤 Když je `true`, trezor se chová jako rozbitý (zamčené zařízení,
  /// poškozený keystore). ⭐ Appka to ⛔ nesmí odnést pádem.
  bool rozbity = false;

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (rozbity) throw Exception('keystore nedostupny');
    return data[key];
  }

  @override
  Future<void> write({
    required String key,
    required String? value,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (rozbity) throw Exception('keystore nedostupny');
    if (value == null) {
      data.remove(key);
    } else {
      data[key] = value;
    }
  }

  /// ⭐ Zbytek rozhraní se v tomhle testu ⛔ nepoužívá. `noSuchMethod`
  /// dopíše forwardery automaticky — ⛔ a kdyby repozitář někdy sáhl
  /// na něco dalšího, test to ⭐ **hlasitě** shodí, ⛔ nezamlčí.
  @override
  dynamic noSuchMethod(Invocation i) => super.noSuchMethod(i);
}

/// Server, který odpovídá připraveným JSONem — ⛔ žádná síť.
class _FalesnyServer implements Interceptor {
  _FalesnyServer(this.odpoved);

  Map<String, dynamic> odpoved;
  int? chybovyKod;
  final List<String> volani = [];

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    volani.add('${options.method} ${options.path}');
    if (chybovyKod != null) {
      handler.reject(
        DioException(
          requestOptions: options,
          response: Response<dynamic>(
            requestOptions: options,
            statusCode: chybovyKod,
          ),
          type: DioExceptionType.badResponse,
        ),
      );
      return;
    }
    handler.resolve(Response<Map<String, dynamic>>(
      requestOptions: options,
      statusCode: 200,
      data: odpoved,
    ),);
  }

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) =>
      handler.next(err);

  @override
  void onResponse(Response<dynamic> r, ResponseInterceptorHandler handler) =>
      handler.next(r);
}

VydaneOdkazyRepository _repo(_FalesnyServer server, _PametovyTrezor trezor) {
  // ⭐ Repozitář bere rovnou `Dio` ⇒ ⛔ není třeba stavět `ApiClient`
  // (ten sahá na disk kvůli cookie jaru a v unit testu by spadl).
  final dio = Dio()..interceptors.add(server);
  return VydaneOdkazyRepository(dio: dio, uloziste: trezor);
}

Map<String, dynamic> _odkaz({
  int id = 1,
  String stav = 'aktivni',
  int accessCount = 0,
  String? expiresAt,
}) =>
    <String, dynamic>{
      'id': id,
      'period_days': 14,
      'created_at': '2026-09-19T08:00:00+00:00',
      'expires_at': expiresAt ?? '2026-09-21T08:00:00+00:00',
      'revoked_at': null,
      'last_accessed_at': null,
      'access_count': accessCount,
      'excluded_sources': <String>[],
      'stav': stav,
    };

void main() {
  late _FalesnyServer server;
  late _PametovyTrezor trezor;

  setUp(() {
    server = _FalesnyServer({'odkazy': <dynamic>[]});
    trezor = _PametovyTrezor();
  });

  group('URL drží telefon, stav drží server', () {
    test('zapamatovaná URL se spáruje se záznamem ze serveru', () async {
      final r = _repo(server, trezor);
      await r.zapamatujUrl(7, 'https://glucobite.example/report/abc');
      server.odpoved = {
        'odkazy': [_odkaz(id: 7)],
      };

      final out = await r.nacti();
      expect(out, hasLength(1));
      expect(out.single.url, 'https://glucobite.example/report/abc');
      expect(out.single.jdeSdilet, isTrue);
    });

    test('⚠️ odkaz z JINÉHO zařízení ⇒ URL ❔ null, ⛔ ale zneplatnit JDE',
        () async {
      // 🔴 Nejdůležitější větev celé funkce: server URL dodat ⛔ NEUMÍ
      // (SHA-256 otisk). ⭐ Zrušit sdílení ale musí jít i tak — jinak je
      // slib v potvrzení pořád částečná lež.
      server.odpoved = {
        'odkazy': [_odkaz(id: 99)],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.url, isNull);
      expect(out.single.jdeSdilet, isFalse,
          reason: '⛔ Bez URL nelze nabízet „Sdílet" — nebylo by co sdílet.',);
      expect(out.single.jdeZneplatnit, isTrue,
          reason: '🔴 Bez URL MUSÍ jít odkaz zneplatnit. Jinak je sdílení '
              'zdravotních dat nevratné.',);
    });

    test('🪤 rozbitý trezor ⇒ seznam se pořád ukáže (bez URL)', () async {
      // ⭐⭐ *Rozbité úložiště ⛔ NESMÍ shodit obrazovku, na které se ruší
      // sdílení zdravotních dat.*
      trezor.rozbity = true;
      server.odpoved = {
        'odkazy': [_odkaz(id: 3)],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.url, isNull);
      expect(out.single.jdeZneplatnit, isTrue);
    });

    test('🪤 zápis URL při rozbitém trezoru ⛔ NEHÁZÍ (report je přednější)',
        () async {
      trezor.rozbity = true;
      // ⭐ Fail-open: report je to, kvůli čemu člověk jde k lékaři.
      await expectLater(
        (_repo(server, trezor)).zapamatujUrl(1, 'https://x/y'),
        completes,
      );
    });

    test('⛔ nesmysly na vstupu se neukládají', () async {
      final r = _repo(server, trezor);
      await r.zapamatujUrl(0, 'https://x/y');
      await r.zapamatujUrl(-5, 'https://x/y');
      await r.zapamatujUrl(5, '');
      expect(trezor.data, isEmpty);
    });

    test('🪤 poškozený JSON v trezoru ⇒ prázdná mapa, ⛔ ne pád', () async {
      trezor.data[VydaneOdkazyRepository.klicUloziste] = '{tohle neni json';
      server.odpoved = {
        'odkazy': [_odkaz(id: 1)],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.url, isNull);
    });
  });

  group('stav ⭐ počítá SERVER, ⛔ ne appka', () {
    test('neznámý stav ⇒ ❔ neznamy, ⛔ NIKDY „aktivni"', () async {
      // 🪤 Novější server, starší appka. Kdyby default byl `aktivni`,
      // appka by ukazovala „platný" u odkazu, který je dávno zrušený.
      server.odpoved = {
        'odkazy': [_odkaz(stav: 'neco_noveho')],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.stav, StavOdkazu.neznamy);
      expect(out.single.jdeZneplatnit, isTrue,
          reason: '⭐ Neznámý stav ⇒ nabídnout zrušení. Horší je nechat '
              'svítit odkaz, o kterém nevíme.',);
    });

    test('⛔ chybějící `stav` se ⛔ nedopočítává z `expires_at`', () async {
      // ⭐⭐ *Dva seznamy téhož se vždycky rozejdou.* Datum tu je a je
      // v budoucnosti — appka by si „aktivní" spočítat MOHLA. ⛔ Nesmí.
      final bezStavu = _odkaz()..remove('stav');
      server.odpoved = {
        'odkazy': [bezStavu],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.stav, StavOdkazu.neznamy);
    });

    test('vypršelý/zneplatněný ⇒ ⛔ nenabízet sdílení', () async {
      await (_repo(server, trezor)).zapamatujUrl(1, 'https://x/y');
      for (final s in ['vyprsel', 'zneplatnen']) {
        server.odpoved = {
          'odkazy': [_odkaz(stav: s)],
        };
        final out = await (_repo(server, trezor)).nacti();
        expect(out.single.jdeSdilet, isFalse, reason: 'stav=$s');
        expect(out.single.jdeZneplatnit, isFalse,
            reason: '⛔ Zneplatňovat mrtvý odkaz nedává smysl (stav=$s).',);
      }
    });

    test('⏱️ `zbyva` u vypršelého data je nula, ⛔ ne záporná', () async {
      server.odpoved = {
        'odkazy': [_odkaz(expiresAt: '2020-01-01T00:00:00+00:00')],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.zbyva, Duration.zero);
    });

    test('❔ nečitelné `expires_at` ⇒ `zbyva` = null, ⛔ ne 0', () async {
      // ⭐ „Nevíme" ⛔ není „už vypršelo".
      server.odpoved = {
        'odkazy': [_odkaz(expiresAt: 'nesmysl')],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.zbyva, isNull);
    });
  });

  group('odolnost proti divné odpovědi', () {
    test('chybějící pole `odkazy` ⇒ prázdný seznam', () async {
      server.odpoved = {'neco': 'jineho'};
      expect(await (_repo(server, trezor)).nacti(), isEmpty);
    });

    test('⛔ záznam bez `id` se přeskočí (⛔ nešel by zneplatnit)', () async {
      final bezId = _odkaz()..remove('id');
      server.odpoved = {
        'odkazy': [bezId, _odkaz(id: 2)],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out, hasLength(1));
      expect(out.single.id, 2);
    });

    test('⭐ access_count 0 je VÝSLEDEK, ⛔ ne „nevíme"', () async {
      server.odpoved = {
        'odkazy': [_odkaz(accessCount: 0)],
      };
      final out = await (_repo(server, trezor)).nacti();
      expect(out.single.accessCount, 0);
    });
  });

  group('zneplatnění ⛔ NIKDY potichu', () {
    test('volá revoke endpoint s ID', () async {
      await (_repo(server, trezor)).zneplatni(42);
      expect(server.volani, contains('POST /api/v1/export/tokens/42/revoke'));
    });

    test('🔴 chyba serveru ⇒ VYHODÍ (⛔ fail-open je tu zakázaný)', () async {
      // ⭐⭐ *Tiché selhání zrušení odkazu je horší než chyba* — uživatel by
      // si myslel, že sdílení vypnul, a ⛔ ono by svítilo dál.
      server.chybovyKod = 500;
      await expectLater(
        (_repo(server, trezor)).zneplatni(1),
        throwsA(isA<DioException>()),
      );
    });
  });
}
