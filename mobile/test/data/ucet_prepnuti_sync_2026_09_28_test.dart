/// ════════════════════════════════════════════════════════════════════════
/// N5 / NEW-MOB-01 (audit 2026-09-27, rozhodnutí majitele 28. 9. — Q1 B) —
/// léčba hypa účtu A ⛔ nesmí odejít pod účtem B.
///
/// ⭐ Modelová situace (rodinný telefon): sync právě odesílá tvoje dvě léčby
/// hypa (15 g a 30 g). Během prvního POSTu se odhlásíš a přihlásí se
/// partnerka. Druhý POST by si v `AuthInterceptor` přečetl už JEJÍ token ⇒
/// tvoje léčba hypa by skončila v jejím účtu.
///
/// Po opravě:
///  * generace účtu v kroku syncu: po změně účtu další POST ⛔ neodejde
///    a odpověď předchozího účtu se ⛔ nezapíše do DB; záznamy zůstanou
///    `pending` (nic se neztratí, nejhůř se odeslání odloží);
///  * pojistka v `AuthInterceptor`: požadavek vázaný na generaci, který si
///    po přepnutí přečetl token jiného účtu, ⛔ neodejde; po 401 se ⛔
///    neobnovuje ani neopakuje.
///
///     cd mobile && flutter test test/data/ucet_prepnuti_sync_2026_09_28_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/remote/generace_uctu_pozadavku.dart';
import 'package:mobile/data/remote/interceptors/auth_interceptor.dart';
import 'package:mobile/data/remote/sync_service.dart';

import '../helpers/mock_user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockConnectivity extends Mock implements ConnectivityService {}

class _MockAuthStorage extends Mock implements AuthStorage {}

/// HTTP na oko: zaznamená, co opravdu odešlo (a s jakým tokenem).
class _ZaznamHttp implements HttpClientAdapter {
  _ZaznamHttp(this.kod);

  final int Function() kod;
  final List<RequestOptions> odeslano = <RequestOptions>[];
  void Function()? priOdeslani;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    odeslano.add(options);
    priOdeslani?.call();
    return ResponseBody.fromString(
      '{"id": 1}',
      kod(),
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

final DateTime _kCas = DateTime.utc(2026, 9, 28, 2, 40);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ krok syncu (léčba hypa) — generace účtu', () {
    late AppDatabase db;
    late _MockDio dio;
    late SyncService sync;
    late Completer<Response<dynamic>> prvniOdpoved;
    late Completer<void> prvniOdeslan;
    late List<Options?> moznosti;
    late int posty;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      SharedPreferences.resetStatic();
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dio = _MockDio();
      prvniOdpoved = Completer<Response<dynamic>>();
      prvniOdeslan = Completer<void>();
      moznosti = <Options?>[];
      posty = 0;
      when(
        () => dio.post(
          any(),
          data: any(named: 'data'),
          options: any(named: 'options'),
        ),
      ).thenAnswer((inv) {
        posty++;
        moznosti.add(inv.namedArguments[#options] as Options?);
        if (posty == 1) {
          prvniOdeslan.complete();
          return prvniOdpoved.future;
        }
        return Future<Response<dynamic>>.value(
          Response<dynamic>(
            statusCode: 201,
            requestOptions: RequestOptions(path: '/api/v1/rescue/log'),
            data: <String, dynamic>{'id': 100 + posty},
          ),
        );
      });
      final connectivity = _MockConnectivity();
      when(() => connectivity.isOnline).thenReturn(true);
      when(() => connectivity.onConnectivityChanged)
          .thenAnswer((_) => const Stream<bool>.empty());
      sync = SyncService(
        dio: dio,
        db: db,
        connectivity: connectivity,
        settings: createMockUserSettingsService(),
        glucoseDao: GlucoseReadingDao(db),
        insulinDao: InsulinDoseDao(db),
      );
    });

    tearDown(() async {
      sync.dispose();
      await db.close();
    });

    Future<int> vlozZachranu(double gramy, DateTime zalozeno) =>
        db.rescueEventDao.insertRescue(
          RescueEventsTableCompanion.insert(
            userId: 1,
            timestamp: _kCas,
            carbsGrams: Value(gramy),
            carbsSource: const Value('declared'),
            syncStatus: const Value('pending'),
            createdAtLocal: zalozeno,
            updatedAtLocal: zalozeno,
          ),
        );

    Response<dynamic> ok(int id) => Response<dynamic>(
          statusCode: 201,
          requestOptions: RequestOptions(path: '/api/v1/rescue/log'),
          data: <String, dynamic>{'id': id},
        );

    test(
        '⭐ přepnutí účtu během 1. POSTu ⇒ 2. léčba ⛔ neodejde, odpověď se '
        '⛔ nezapíše, obě zůstanou pending', () async {
      final a = await vlozZachranu(15, _kCas);
      final b = await vlozZachranu(30, _kCas.add(const Duration(minutes: 1)));

      final beh = sync.pushRescueEventsForTest();
      await prvniOdeslan.future;
      // login() účtu B: generace se zvýší PŘED uložením tokenu B.
      AccountScope.bumpGeneration('test-login-B');
      prvniOdpoved.complete(ok(101));
      await beh;

      // Dnes: smyčka pokračuje ⇒ 2 POSTy (30 g odejde s tokenem B) a první
      // řádek se označí `synced` ⇒ SPADNE.
      expect(posty, 1, reason: 'léčba účtu A ⛔ pod účtem B');
      final ra = (await db.rescueEventDao.findByLocalId(a))!;
      final rb = (await db.rescueEventDao.findByLocalId(b))!;
      expect(ra.syncStatus, 'pending');
      expect(ra.serverId, isNull, reason: 'odpověď předchozího účtu ⛔ do DB');
      expect(rb.syncStatus, 'pending');
    });

    test('⭐ zápis nese generaci účtu v options.extra (pro AuthInterceptor)',
        () async {
      final g0 = AccountScope.currentGeneration;
      await vlozZachranu(15, _kCas);
      prvniOdpoved.complete(ok(101));

      await sync.pushRescueEventsForTest();

      // Dnes: `options` = null ⇒ interceptor nemá co ověřit ⇒ SPADNE.
      expect(moznosti.single?.extra?[GeneraceUctuPozadavku.klic], g0);
    });

    test('regrese: bez přepnutí odejdou obě a potvrdí se', () async {
      final a = await vlozZachranu(15, _kCas);
      final b = await vlozZachranu(30, _kCas.add(const Duration(minutes: 1)));
      prvniOdpoved.complete(ok(101));

      await sync.pushRescueEventsForTest();

      expect(posty, 2);
      expect((await db.rescueEventDao.findByLocalId(a))!.syncStatus, 'synced');
      expect((await db.rescueEventDao.findByLocalId(b))!.syncStatus, 'synced');
    });

    test('⭐ po přepnutí (relogin téhož účtu) další sync pošle, co čekalo',
        () async {
      final a = await vlozZachranu(15, _kCas);
      final beh = sync.pushRescueEventsForTest();
      await prvniOdeslan.future;
      AccountScope.bumpGeneration('test-relogin');
      prvniOdpoved.complete(ok(101));
      await beh;
      expect((await db.rescueEventDao.findByLocalId(a))!.syncStatus, 'pending');

      await sync.pushRescueEventsForTest(); // nový sync, nová generace

      expect(posty, 2, reason: 'nic se neztratilo — jen odloženo');
      expect((await db.rescueEventDao.findByLocalId(a))!.syncStatus, 'synced');
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ AuthInterceptor — požadavek vázaný na účet', () {
    late _MockAuthStorage storage;
    late Dio dio;
    late _ZaznamHttp http;
    late int obnovy;
    late int kod;
    late Completer<String?> tokenCteni;

    setUp(() {
      storage = _MockAuthStorage();
      obnovy = 0;
      kod = 201;
      tokenCteni = Completer<String?>()..complete('token_A');
      when(() => storage.getAccessToken()).thenAnswer((_) => tokenCteni.future);
      when(() => storage.saveAccessToken(any())).thenAnswer((_) async {});
      http = _ZaznamHttp(() => kod);
      dio = Dio(BaseOptions(baseUrl: 'http://gb.test'))
        ..httpClientAdapter = http
        ..interceptors.add(
          AuthInterceptor(
            authStorage: storage,
            onRefresh: () async {
              obnovy++;
              return 'token_obnoveny';
            },
            onLogout: () async {},
          ),
        );
    });

    test(
        '⭐ přepnutí účtu během čtení tokenu ⇒ požadavek ⛔ neodejde '
        '(s tokenem B)', () async {
      final g0 = AccountScope.currentGeneration;
      tokenCteni = Completer<String?>();
      final cteni = Completer<void>();
      when(() => storage.getAccessToken()).thenAnswer((_) {
        if (!cteni.isCompleted) cteni.complete();
        return tokenCteni.future;
      });

      final pozadavek = dio.post<dynamic>(
        '/api/v1/rescue/log',
        data: <String, dynamic>{'carbs_grams': 15},
        options: GeneraceUctuPozadavku.oznacit(g0),
      );
      await cteni.future;
      AccountScope.bumpGeneration('test-login-B'); // login: nejdřív generace
      tokenCteni.complete('token_B'); // … pak nový token

      Object? chyba;
      try {
        await pozadavek;
      } catch (e) {
        chyba = e;
      }
      // Dnes: interceptor generaci nezná ⇒ odejde s „Bearer token_B" ⇒
      // SPADNE (chyba == null, odeslano má 1 položku).
      expect(GeneraceUctuPozadavku.jeZmenaUctu(chyba), isTrue);
      expect(http.odeslano, isEmpty);
    });

    test('⭐ 401 po přepnutí účtu ⇒ ⛔ žádná obnova ani opakování', () async {
      final g0 = AccountScope.currentGeneration;
      kod = 401;
      http.priOdeslani = () => AccountScope.bumpGeneration('test-login-B');

      Object? chyba;
      try {
        await dio.post<dynamic>(
          '/api/v1/rescue/log',
          data: <String, dynamic>{'carbs_grams': 15},
          options: GeneraceUctuPozadavku.oznacit(g0),
        );
      } catch (e) {
        chyba = e;
      }
      // Dnes: obnova (refresh cookie už může patřit B) + opakování ⇒ SPADNE.
      expect(obnovy, 0);
      expect(http.odeslano, hasLength(1));
      expect(chyba, isA<DioException>());
    });

    test('regrese: vázaný požadavek bez přepnutí odejde s tokenem', () async {
      final res = await dio.post<dynamic>(
        '/api/v1/rescue/log',
        data: <String, dynamic>{'carbs_grams': 15},
        options: GeneraceUctuPozadavku.oznacit(AccountScope.currentGeneration),
      );
      expect(res.statusCode, 201);
      expect(
        http.odeslano.single.headers['Authorization'],
        'Bearer token_A',
      );
    });

    test('regrese: NEvázaný požadavek se chová jako dřív (opt-in)', () async {
      AccountScope.bumpGeneration('test-jiny-ucet');
      final res = await dio.post<dynamic>('/api/v1/app-events', data: '{}');
      expect(res.statusCode, 201);
      expect(http.odeslano, hasLength(1));
    });

    test('regrese: 401 bez přepnutí ⇒ obnova proběhne jako dřív', () async {
      kod = 401;
      try {
        await dio.post<dynamic>(
          '/api/v1/rescue/log',
          data: <String, dynamic>{'carbs_grams': 15},
          options:
              GeneraceUctuPozadavku.oznacit(AccountScope.currentGeneration),
        );
      } catch (_) {
        // Opakování jde přes vlastní Dio interceptoru (mimo tenhle fake
        // adaptér) — tady nás zajímá jen, že obnova NEBYLA zablokovaná.
      }
      expect(obnovy, 1);
      verify(() => storage.saveAccessToken('token_obnoveny')).called(1);
    });
  });
}
