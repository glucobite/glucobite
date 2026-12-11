// ════════════════════════════════════════════════════════════════════════
// N5 / VINT-01 (audit 2026-09-27, rozhodnutí majitele 28. 9. — Q-C1 A) —
// čekající připojení Dexcom / Libre se ⛔ nesmí dokončit do NOVÉHO účtu.
//
// ⭐ Modelová situace (rodinný telefon): připojuješ svoje Libre. Abbott
// odpovídá pomalu; mezitím se odhlásíš a přihlásí se partnerka. Dřív se
// připojení po odpovědi dokončilo: zrcadlo `bg_llu_*` pro pozadí, zvolený
// člověk, poller i serverová 24/7 záloha — vše pod JEJÍM účtem ⇒ tvoje
// glykémie v jejím grafu, reportu, kalkulačce i alarmech. U Dexcomu navíc
// uložené údaje (znovu se přihlásí při každém startu).
//
// Po opravě: generace účtu po každém `await`; změna ⇒ nic se neuloží ani
// nepošle, výsledek `accountChanged` („Mezitím se změnil účet — připoj
// senzor znovu"). POST na server nese generaci (AuthInterceptor).
//
// ⭐ Revize R1 (29. 9.): start aplikace zahazuje přihlášení JEN když údaje
// zmizely A ZÁROVEŇ se změnila generace účtu — `null` z `_safeRead` (chyba
// čtení) bez změny generace ⇒ poller běží a zrcadlo zůstane.
//
//     cd mobile && flutter test test/core/services/cgm_pripojeni_zmena_uctu_2026_09_28_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/cgm_start_po_prihlaseni.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/remote/generace_uctu_pozadavku.dart';

const String _email = 'pacient-a@example.test';
const String _dexAccount = '12345678-1234-1234-1234-123456789abc';

/// HTTP na oko. Odpověď na cestu končící [drzetCestu] se drží, dokud ji test
/// nepustí ([pustit]).
class _Http implements HttpClientAdapter {
  _Http(this.route, {this.drzetCestu});

  final (int, Object?) Function(RequestOptions o) route;
  final String? drzetCestu;
  final List<RequestOptions> volani = <RequestOptions>[];
  final Completer<void> drzenoOdeslano = Completer<void>();
  final Completer<void> pustit = Completer<void>();

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    volani.add(options);
    final drz = drzetCestu;
    if (drz != null && options.path.contains(drz)) {
      if (!drzenoOdeslano.isCompleted) drzenoOdeslano.complete();
      await pustit.future;
    }
    final (status, body) = route(options);
    return ResponseBody.fromString(
      body is String ? body : jsonEncode(body),
      status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

Dio _dio(_Http http, String baseUrl) =>
    Dio(BaseOptions(baseUrl: baseUrl))..httpClientAdapter = http;

/// Abbott: login + jeden člověk (bez grafu — poller dostane 404).
(int, Object?) _abbott(RequestOptions o) {
  if (o.path.endsWith('/llu/auth/login')) {
    return (
      200,
      <String, dynamic>{
        'data': <String, dynamic>{
          'authTicket': <String, dynamic>{'token': 'tok_A'},
          'user': <String, dynamic>{'id': 'llu-user-A'},
        },
      },
    );
  }
  if (o.path.endsWith('/llu/connections')) {
    return (
      200,
      <String, dynamic>{
        'data': <dynamic>[
          <String, dynamic>{
            'patientId': 'pacient-A',
            'firstName': 'Jana',
            'lastName': 'Č.',
          },
        ],
      },
    );
  }
  return (404, <String, dynamic>{});
}

(int, Object?) _server(RequestOptions o) => (200, <String, dynamic>{});

/// ⭐ R1: totéž pořadí kroků jako start LLU v `injection.dart` (login ⇒
/// rozhodnutí ⇒ fetchConnections ⇒ rozhodnutí ⇒ poller); úložiště „přečte"
/// [ctenyEmail] / [cteneHeslo] (`null` = chyba čtení NEBO zmizelé údaje —
/// `_safeRead` je nerozliší). `syncHistoryIfNeeded` se tu vynechává (síť).
Future<void> _startLluJakoInjection(
  LibreLinkUpService svc, {
  required String? ctenyEmail,
  required String? cteneHeslo,
  required bool prepnoutUcetBehemLoginu,
}) async {
  final g0 = AccountScope.currentGeneration;
  expect(await svc.login(_email, 'x'), isTrue);
  if (prepnoutUcetBehemLoginu) AccountScope.bumpGeneration('test-prepnuti');
  RozhodnutiStartuCgm rozhodnuti() => rozhodnoutStartCgm(
        stav: stavUlozenychUdajuLlu(
          email: ctenyEmail,
          heslo: cteneHeslo,
          ocekavanyEmail: _email,
          ocekavaneHeslo: 'x',
        ),
        ucetSeZmenil: !AccountScope.isCurrent(g0),
      );
  if (rozhodnuti() == RozhodnutiStartuCgm.zahodit) {
    await svc.zahoditPoZmizelychUdajich();
    return;
  }
  if (rozhodnuti() == RozhodnutiStartuCgm.nechat) return;
  final hasConn = await svc.fetchConnections();
  if (rozhodnuti() == RozhodnutiStartuCgm.zahodit) {
    await svc.zahoditPoZmizelychUdajich();
    return;
  }
  if (rozhodnuti() == RozhodnutiStartuCgm.nechat) return;
  if (lluSpustitPollerPoStartu(
    maSpojeni: hasConn,
    stav: svc.patientStatus,
  )) {
    svc.startPolling();
  }
}

/// Dexcom: přihlášení přes Account ID (krok 1 se přeskočí).
(int, Object?) _dexcom(RequestOptions o) {
  if (o.path.contains('LoginPublisherAccountById')) {
    return (200, '"aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"');
  }
  return (404, '');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ Libre (LibreLinkUp)', () {
    test(
        '⭐ odhlášení + jiný účet během přihlašování ⇒ accountChanged, ⛔ '
        'poller, zrcadlo pro pozadí, člověk ani server', () async {
      final abbott = _Http(_abbott, drzetCestu: '/llu/auth/login');
      final server = _Http(_server);
      final svc = LibreLinkUpService(
        dio: _dio(abbott, 'https://api-eu.libreview.io'),
      )..serverDio = _dio(server, 'https://server.test');

      final beh = svc.connectWithResult(_email, 'x');
      await abbott.drzenoOdeslano.future;
      // Odhlášení účtu A + přihlášení B: generace se zvedne PŘED úklidem.
      AccountScope.bumpGeneration('test-prepnuti');
      await svc.clearCredentials();
      abbott.pustit.complete();
      final r = await beh;
      svc.stopPolling();

      // Dnes: login zapíše zrcadlo, spustí poller a pošle údaje na server
      // pod účtem B ⇒ `connected` ⇒ SPADNE.
      expect(r.outcome, LluConnectOutcome.accountChanged);
      expect(r.ok, isFalse);
      expect(svc.isLoggedIn, isFalse, reason: 'session A zahozena');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('bg_llu_auth_token'), isNull);
      expect(prefs.getString(LibreLinkUpService.prefBgPatientId), isNull);
      expect(server.volani, isEmpty, reason: '⛔ údaje A na server pod B');
    });

    test('stráž: bez změny účtu ⇒ připojeno, POST nese generaci účtu',
        () async {
      final g0 = AccountScope.currentGeneration;
      final abbott = _Http(_abbott);
      final server = _Http(_server);
      final svc = LibreLinkUpService(
        dio: _dio(abbott, 'https://api-eu.libreview.io'),
      )..serverDio = _dio(server, 'https://server.test');

      final r = await svc.connectWithResult(_email, 'x');
      final bezelo = svc.isPolling;
      svc.stopPolling();

      expect(r.outcome, LluConnectOutcome.connected);
      expect(bezelo, isTrue);
      expect(server.volani, hasLength(1));
      expect(server.volani.single.extra[GeneraceUctuPozadavku.klic], g0);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('bg_llu_auth_token'), 'tok_A');
    });

    test(
        '🪤 změna účtu během POSTu na server ⇒ accountChanged, ale poller '
        'se ⛔ nezastaví (GlucoBite nesmí zůstat bez CGM)', () async {
      final abbott = _Http(_abbott);
      final server = _Http(_server, drzetCestu: '/');
      final svc = LibreLinkUpService(
        dio: _dio(abbott, 'https://api-eu.libreview.io'),
      )..serverDio = _dio(server, 'https://server.test');

      final beh = svc.connectWithResult(_email, 'x');
      await server.drzenoOdeslano.future;
      AccountScope.bumpGeneration('test-relogin');
      server.pustit.complete();
      final r = await beh;
      final bezi = svc.isPolling;
      svc.stopPolling();

      expect(r.outcome, LluConnectOutcome.accountChanged);
      expect(bezi, isTrue, reason: 'poller zastaví jen úklid účtu');
    });

    test('start aplikace: údaje zmizely ⇒ zrcadlo i session zahozeny',
        () async {
      final abbott = _Http(_abbott);
      final svc = LibreLinkUpService(
        dio: _dio(abbott, 'https://api-eu.libreview.io'),
      );
      // Start: login BEZ generace (past — obnova session ji smí zvednout).
      AccountScope.bumpGeneration('test-obnova-session');
      expect(await svc.login(_email, 'x'), isTrue);
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getString('bg_llu_auth_token'),
        'tok_A',
        reason: 'start se generací NEzastavuje',
      );

      await svc.zahoditPoZmizelychUdajich();

      expect(svc.isLoggedIn, isFalse);
      expect(prefs.getString('bg_llu_auth_token'), isNull);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ Dexcom Share', () {
    test(
        '⭐ změna účtu během přihlašování ⇒ ⛔ údaje neuloženy, poller ani '
        'server', () async {
      final dex = _Http(_dexcom, drzetCestu: 'LoginPublisherAccountById');
      final server = _Http(_server);
      var ulozeno = 0;
      final svc = DexcomShareService(
        dio: _dio(dex, ''),
        serverDio: _dio(server, 'https://server.test'),
      )..credentialsSaver = (u, p, r) async {
          ulozeno++;
        };

      final beh = svc.connect(_dexAccount, 'x');
      await dex.drzenoOdeslano.future;
      AccountScope.bumpGeneration('test-prepnuti');
      dex.pustit.complete();
      final ok = await beh;

      // Dnes: údaje A uložené pod B, poller běží, POST na server ⇒ SPADNE.
      expect(ok, isFalse);
      expect(svc.lastError, DexcomShareService.chybaZmenaUctu);
      expect(ulozeno, 0);
      expect(svc.isPolling, isFalse);
      expect(svc.isLoggedIn, isFalse, reason: 'session A zahozena');
      expect(server.volani, isEmpty);
    });

    test('změna účtu během ukládání údajů ⇒ ⛔ poller ani server', () async {
      final dex = _Http(_dexcom);
      final server = _Http(_server);
      final svc = DexcomShareService(
        dio: _dio(dex, ''),
        serverDio: _dio(server, 'https://server.test'),
      )..credentialsSaver = (u, p, r) async {
          AccountScope.bumpGeneration('test-prepnuti-behem-ukladani');
        };

      final ok = await svc.connect(_dexAccount, 'x');

      // Dnes: poller + POST na server pod účtem B ⇒ SPADNE.
      expect(ok, isFalse);
      expect(svc.isPolling, isFalse);
      expect(server.volani, isEmpty);
    });
  });
  // ══════════════════════════════════════════════════════════════════════
  group('⭐ R1 — start aplikace: rozhodnutí po auto-loginu', () {
    test('údaje: null / prázdné ⇒ zmizely, stejné ⇒ stejne, jiné ⇒ jine',
        () {
      for (final (e, p) in <(String?, String?)>[
        (null, null),
        (_email, null),
        (null, 'x'),
        ('', 'x'),
        (_email, ''),
      ]) {
        expect(
          stavUlozenychUdajuLlu(
            email: e,
            heslo: p,
            ocekavanyEmail: _email,
            ocekavaneHeslo: 'x',
          ),
          StavUlozenychUdajuCgm.zmizely,
          reason: '$e / $p',
        );
      }
      expect(
        stavUlozenychUdajuLlu(
          email: _email,
          heslo: 'x',
          ocekavanyEmail: _email,
          ocekavaneHeslo: 'x',
        ),
        StavUlozenychUdajuCgm.stejne,
      );
      expect(
        stavUlozenychUdajuLlu(
          email: 'jina@example.com',
          heslo: 'x',
          ocekavanyEmail: _email,
          ocekavaneHeslo: 'x',
        ),
        StavUlozenychUdajuCgm.jine,
      );
      expect(
        stavUlozenychUdajuDexcom(
          pripojen: false,
          uzivatel: _dexAccount,
          ocekavanyUzivatel: _dexAccount,
        ),
        StavUlozenychUdajuCgm.zmizely,
      );
      expect(
        stavUlozenychUdajuDexcom(
          pripojen: true,
          uzivatel: null,
          ocekavanyUzivatel: _dexAccount,
        ),
        StavUlozenychUdajuCgm.zmizely,
      );
      expect(
        stavUlozenychUdajuDexcom(
          pripojen: true,
          uzivatel: _dexAccount,
          ocekavanyUzivatel: _dexAccount,
        ),
        StavUlozenychUdajuCgm.stejne,
      );
      expect(
        stavUlozenychUdajuDexcom(
          pripojen: true,
          uzivatel: 'jiny-ucet',
          ocekavanyUzivatel: _dexAccount,
        ),
        StavUlozenychUdajuCgm.jine,
      );
    });

    test(
        '🪤 zmizely BEZ změny generace (= i chyba čtení) ⇒ pokračovat; '
        'zmizely + změna generace ⇒ zahodit', () {
      // Dnes (N5): „zmizely" ⇒ zahodit vždy ⇒ chyba čtení = bez CGM.
      expect(
        rozhodnoutStartCgm(
          stav: StavUlozenychUdajuCgm.zmizely,
          ucetSeZmenil: false,
        ),
        RozhodnutiStartuCgm.pokracovat,
      );
      expect(
        rozhodnoutStartCgm(
          stav: StavUlozenychUdajuCgm.zmizely,
          ucetSeZmenil: true,
        ),
        RozhodnutiStartuCgm.zahodit,
      );
      // Obnova session téhož účtu generaci zvedne ⇒ pořád pokračovat.
      for (final zmena in <bool>[false, true]) {
        expect(
          rozhodnoutStartCgm(
            stav: StavUlozenychUdajuCgm.stejne,
            ucetSeZmenil: zmena,
          ),
          RozhodnutiStartuCgm.pokracovat,
          reason: 'stejne, změna=$zmena',
        );
        expect(
          rozhodnoutStartCgm(
            stav: StavUlozenychUdajuCgm.jine,
            ucetSeZmenil: zmena,
          ),
          RozhodnutiStartuCgm.nechat,
          reason: 'jine, změna=$zmena',
        );
      }
    });

    test(
        '🪤 LLU: čtení vrátí null BEZ změny generace ⇒ poller běží '
        'a zrcadlo pro pozadí zůstane', () async {
      final abbott = _Http(_abbott);
      final svc = LibreLinkUpService(
        dio: _dio(abbott, 'https://api-eu.libreview.io'),
      );

      await _startLluJakoInjection(
        svc,
        ctenyEmail: null,
        cteneHeslo: null,
        prepnoutUcetBehemLoginu: false,
      );
      final bezi = svc.isPolling;
      final prihlasen = svc.isLoggedIn;
      svc.stopPolling();

      // Dnes (N5): null ⇒ „zmizely" ⇒ zahoditPoZmizelychUdajich ⇒ SPADNE
      // (poller neběží, zrcadlo `bg_llu_*` smazané).
      expect(bezi, isTrue, reason: '⛔ GlucoBite falešně bez CGM');
      expect(prihlasen, isTrue);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('bg_llu_auth_token'), 'tok_A');
    });

    test('LLU: změna generace + údaje zmizely ⇒ zrcadlo i session zahozeny',
        () async {
      final abbott = _Http(_abbott);
      final svc = LibreLinkUpService(
        dio: _dio(abbott, 'https://api-eu.libreview.io'),
      );

      await _startLluJakoInjection(
        svc,
        ctenyEmail: null,
        cteneHeslo: null,
        prepnoutUcetBehemLoginu: true,
      );
      final bezi = svc.isPolling;
      svc.stopPolling();

      expect(bezi, isFalse, reason: '⛔ poller pod novým účtem');
      expect(svc.isLoggedIn, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('bg_llu_auth_token'), isNull);
    });

    test(
        'injection.dart: generace zachycená PŘED login, rozhoduje '
        'rozhodnoutStartCgm', () {
      final s = File('lib/injection.dart').readAsStringSync();
      expect(s, isNot(contains('_StavUlozenychUdaju')));
      expect(
        'rozhodnoutStartCgm('.allMatches(s).length,
        2,
        reason: 'LLU + Dexcom',
      );
      final gLlu = s.indexOf('final generaceStartuLlu = AccountScope');
      final gDex = s.indexOf('final generaceStartuDex = AccountScope');
      expect(gLlu, greaterThan(0));
      expect(gDex, greaterThan(0));
      expect(gLlu, lessThan(s.indexOf('lluService.login(lluEmail')));
      expect(gDex, lessThan(s.indexOf('dexcomService.login(dexUser')));
    });
  });
}
