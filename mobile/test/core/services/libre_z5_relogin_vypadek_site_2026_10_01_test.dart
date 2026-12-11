// ════════════════════════════════════════════════════════════════════════
// ⭐ Z-5 pro Libre (rozhodnutí majitele 1. 10. 2026: „ta libre oprava -> je
// bezpečná? pokud ano -> udělat taky") — krátký výpadek sítě při tichém
// re-loginu LibreLinkUp ⛔ nesmí spustit 10min odklad.
//
// ⭐ Modelová situace: token LibreLinkUp vyprší a přesně při jeho obnovení
// telefon na chvíli ztratí síť. Dřív ⇒ 10 min bez dalšího pokusu ⇒ až
// 10 min bez čerstvé glykémie ⇒ alarm bez dat.
//
// ⭐ Proč je to bezpečné vůči limitu Abbottu (429): odklad se ruší JEN když
// se spojení vůbec nenavázalo (`connectionError` / `connectionTimeout`) —
// Abbott pak o pokusu neví. 🪤 Pojistky: Abbott odpověděl a odmítl (401),
// nebo timeout PO odeslání (Abbott pokus mohl započítat) ⇒ 10 min zůstává.
//
// Proti kódu PŘED opravou padá Z5-L1; Z5-L2 a Z5-L3 jsou pojistky
// a procházejí i předtím.
//
//     cd mobile && flutter test test/core/services/libre_z5_relogin_vypadek_site_2026_10_01_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/libre_link_up_service.dart';

const String _email = 'a@example.com';
const String _euBase = 'https://api-eu.libreview.io';

/// Abbott na oko: umí shodit spojení jen u přihlášení.
class _AbbottNaOko implements HttpClientAdapter {
  /// Typ výpadku u přihlášení (`null` = síť jede).
  DioExceptionType? vypadek;

  /// `true` ⇒ Abbott odpoví 401 (odmítnuté údaje).
  bool odmitnout = false;

  /// Všechny pokusy o přihlášení (i ty, které síť nepustila).
  int pokusyLogin = 0;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (options.path.endsWith('/llu/auth/login')) {
      pokusyLogin++;
      final v = vypadek;
      if (v != null) {
        throw DioException(
          requestOptions: options,
          type: v,
          message: 'síť na oko: ${v.name}',
        );
      }
      if (odmitnout) return _odpoved(401, <String, dynamic>{});
      return _odpoved(200, <String, dynamic>{
        'data': <String, dynamic>{
          'authTicket': <String, dynamic>{'token': 'tok_A'},
          'user': <String, dynamic>{'id': 'llu-user-A'},
        },
      });
    }
    if (options.path.endsWith('/llu/connections')) {
      return _odpoved(200, <String, dynamic>{
        'data': <dynamic>[
          <String, dynamic>{
            'patientId': 'pacient-A',
            'firstName': 'X',
            'lastName': 'A',
          },
        ],
      });
    }
    return _odpoved(404, <String, dynamic>{});
  }

  ResponseBody _odpoved(int status, Object telo) => ResponseBody.fromString(
        jsonEncode(telo),
        status,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>['application/json'],
        },
      );

  @override
  void close({bool force = false}) {}
}

/// Služba bez tokenu (vypršel) s uloženými údaji ⇒ tik zkusí tichý re-login.
(LibreLinkUpService, _AbbottNaOko) _bezTokenu() {
  final abbott = _AbbottNaOko();
  final svc = LibreLinkUpService(
    dio: Dio(BaseOptions(baseUrl: _euBase))..httpClientAdapter = abbott,
  )..credentialsProvider = () async => (_email, 'heslo-A');
  return (svc, abbott);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test(
      'Z5-L1 ⭐ spojení se nenavázalo ⇒ po návratu sítě se další tik '
      'přihlásí HNED (⛔ 10min odklad)', () async {
    final (svc, abbott) = _bezTokenu();

    abbott.vypadek = DioExceptionType.connectionError;
    await svc.debugPollOnce();
    expect(svc.isLoggedIn, isFalse);
    final pokusy = abbott.pokusyLogin;

    abbott.vypadek = null; // síť je zpátky
    await svc.debugPollOnce(); // další tik (v appce za 60 s)
    svc.stopPolling();

    // Dnes: 10min odklad i po výpadku sítě ⇒ SPADNE.
    expect(
      abbott.pokusyLogin,
      greaterThan(pokusy),
      reason: '⛔ po výpadku sítě se nesmí čekat 10 min (alarm bez dat)',
    );
    expect(svc.isLoggedIn, isTrue);
  });

  test(
      'Z5-L2 🪤 Abbott ODPOVĚDĚL a odmítl (401) ⇒ 10min odklad zůstává',
      () async {
    final (svc, abbott) = _bezTokenu();

    abbott.odmitnout = true;
    await svc.debugPollOnce();
    final pokusy = abbott.pokusyLogin;
    abbott.odmitnout = false;
    await svc.debugPollOnce();
    svc.stopPolling();

    expect(abbott.pokusyLogin, pokusy, reason: 'ochrana limitu Abbottu');
    expect(svc.isLoggedIn, isFalse);
  });

  test(
      'Z5-L3 🪤 timeout PO odeslání (Abbott mohl pokus započítat) ⇒ '
      '10min odklad zůstává', () async {
    final (svc, abbott) = _bezTokenu();

    abbott.vypadek = DioExceptionType.receiveTimeout;
    await svc.debugPollOnce();
    final pokusy = abbott.pokusyLogin;
    abbott.vypadek = null;
    await svc.debugPollOnce();
    svc.stopPolling();

    expect(abbott.pokusyLogin, pokusy);
    expect(svc.isLoggedIn, isFalse);
  });
}
