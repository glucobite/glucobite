// ════════════════════════════════════════════════════════════════════════
// ⭐ B8-AUTH (vlna B8, nález 2 — VM29-01 + navazující přepis tokenu;
// rozhodnutí majitele 1. 10. 2026: O-B8-3 A jen mobil, obě větve; O-B8-8 A
// jen automatické testy) — opožděná obnova přihlášení účtu A ⛔ nesmí
// odhlásit účet B ani přepsat jeho token.
//
// ⭐ Modelová situace: požadavek účtu A dostane 401 a interceptor obnovuje
// token. Síť visí. Mezitím se A ručně odhlásí a přihlásí se B.
//   * Větev SELHÁNÍ: obnova A vrátí 401/403 ⇒ dřív `_onLogout()` ⇒ odhlásil
//     se B ⇒ zastavené pollery a alarmy do nového přihlášení.
//   * Větev ÚSPĚCHU: obnova A projde ⇒ dřív `saveAccessToken(tok_A)` přes
//     token B ⇒ B až hodinu volá API jako A (pull syncu A do DB B).
//
// Po opravě: KAŽDÝ požadavek nese v `extra['gb_generace_tokenu']` generaci
// účtu z okamžiku načtení tokenu; změna ⇒ ⛔ uložit, ⛔ opakovat,
// ⛔ odhlásit, původní chyba volajícímu.
// 🪤 Pozitivní kontroly: bez změny účtu se odhlašuje i obnovuje jako dřív
// (AUD-03 v `auth_interceptor_docasna_chyba_test.dart` beze změny).
//
//     cd mobile && flutter test test/data/remote/interceptors/b8_auth_zmena_uctu_2026_10_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/remote/interceptors/auth_interceptor.dart';

/// Úložiště tokenu v paměti.
class _Uloziste extends Fake implements AuthStorage {
  _Uloziste(this.token);

  String? token;
  final List<String> ulozeno = <String>[];

  @override
  Future<String?> getAccessToken() async => token;

  @override
  Future<void> saveAccessToken(String t) async {
    token = t;
    ulozeno.add(t);
  }

  @override
  Future<void> clearAll() async {
    token = null;
  }
}

/// Počítadlo vynuceného odhlášení.
class _Odhlaseni {
  int pocet = 0;
  Future<void> zavolej() async => pocet++;
}

/// Handler požadavku — zachytí, co interceptor pustil dál.
class _Pozadavek extends RequestInterceptorHandler {
  RequestOptions? dal;

  @override
  void next(RequestOptions requestOptions) => dal = requestOptions;
}

/// Handler chyby — `next` (chyba volajícímu) / `resolve` (opakování prošlo).
class _Chyba extends ErrorInterceptorHandler {
  bool nextZavolan = false;
  bool resolveZavolan = false;

  @override
  void next(DioException err) => nextZavolan = true;

  @override
  void resolve(Response<dynamic> response) => resolveZavolan = true;
}

/// Nevázaný GET projde `onRequest` (jako v Diu) ⇒ dostane značku generace.
Future<RequestOptions> _odeslat(AuthInterceptor i) async {
  final h = _Pozadavek();
  await i.onRequest(
    RequestOptions(path: '/api/v1/profile', extra: <String, dynamic>{}),
    h,
  );
  return h.dal!;
}

DioException _chyba401(RequestOptions o) => DioException(
      requestOptions: o,
      response: Response<dynamic>(requestOptions: o, statusCode: 401),
      type: DioExceptionType.badResponse,
    );

/// Server odmítl obnovu (401/403) = „přihlášení opravdu neplatí".
DioException _odmitnuti(int kod) => DioException(
      requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
        statusCode: kod,
      ),
      type: DioExceptionType.badResponse,
    );

/// Ruční odhlášení A a přihlášení B (pořadí jako `AuthRepositoryImpl`:
/// generace se zvedá PŘED uložením nového tokenu).
void _prepnoutNaB(_Uloziste ul) {
  AccountScope.bumpGeneration('test-logout');
  ul.token = null;
  AccountScope.bumpGeneration('test-login-B');
  ul.token = 'tok_B';
}

void main() {
  late _Uloziste ul;
  late _Odhlaseni odhlaseni;

  setUp(() {
    ul = _Uloziste('tok_A_stary');
    odhlaseni = _Odhlaseni();
  });

  group('⭐ změna účtu během obnovy', () {
    test(
        'T1 ⭐ větev SELHÁNÍ: 2. obnova A drží → přepnutí na B → 401 ⇒ '
        '⛔ odhlášení B', () async {
      final druhaZacala = Completer<void>();
      final druha = Completer<String>();
      var obnovy = 0;
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () {
          obnovy++;
          if (obnovy == 1) return Future<String>.error(_odmitnuti(401));
          druhaZacala.complete();
          return druha.future;
        },
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);
      final h = _Chyba();

      final beh = i.onError(_chyba401(opts), h);
      await druhaZacala.future; // po 2s pauze
      _prepnoutNaB(ul);
      druha.completeError(_odmitnuti(401));
      await beh;

      // Dnes: `_onLogout()` bezpodmínečně ⇒ odhlásí B ⇒ SPADNE.
      expect(odhlaseni.pocet, 0, reason: '⛔ odhlásit nový účet');
      expect(ul.token, 'tok_B');
      expect(h.nextZavolan, isTrue, reason: 'původní chyba volajícímu');
    });

    test(
        'T1b ⭐ přepnutí na B během 1. obnovy (401) ⇒ 2. obnova se ⛔ '
        'neodešle (cookie už patří B)', () async {
      var obnovy = 0;
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () async {
          obnovy++;
          if (obnovy == 1) _prepnoutNaB(ul);
          throw _odmitnuti(401);
        },
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);
      final h = _Chyba();

      await i.onError(_chyba401(opts), h);

      // Dnes: 2 obnovy + odhlášení B ⇒ SPADNE.
      expect(obnovy, 1);
      expect(odhlaseni.pocet, 0);
      expect(ul.token, 'tok_B');
    });

    test(
        'T2 ⭐ větev ÚSPĚCHU: obnova A drží → přepnutí na B → tok_A ⇒ '
        '⛔ uložit, ⛔ opakovat', () async {
      final zacala = Completer<void>();
      final obnova = Completer<String>();
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () {
          zacala.complete();
          return obnova.future;
        },
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);
      final h = _Chyba();

      final beh = i.onError(_chyba401(opts), h);
      await zacala.future;
      _prepnoutNaB(ul);
      obnova.complete('tok_A');
      await beh;

      // Dnes: tok_A přes tok_B + opakování s tok_A ⇒ SPADNE.
      expect(ul.token, 'tok_B');
      expect(ul.ulozeno, isEmpty);
      expect(opts.headers['Authorization'], isNot('Bearer tok_A'));
      expect(h.resolveZavolan, isFalse);
      expect(h.nextZavolan, isTrue);
      expect(odhlaseni.pocet, 0);
    });

    test(
        'T3 ⭐ jen ruční odhlášení během obnovy ⇒ tok_A se ⛔ uloží do '
        '„odhlášené" aplikace', () async {
      final zacala = Completer<void>();
      final obnova = Completer<String>();
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () {
          zacala.complete();
          return obnova.future;
        },
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);
      final h = _Chyba();

      final beh = i.onError(_chyba401(opts), h);
      await zacala.future;
      AccountScope.bumpGeneration('test-logout');
      await ul.clearAll();
      obnova.complete('tok_A');
      await beh;

      // Dnes: uloží tok_A ⇒ SPADNE.
      expect(ul.token, isNull);
      expect(ul.ulozeno, isEmpty);
      expect(odhlaseni.pocet, 0);
    });

    test(
        'T4 ⭐ fronta: 401 požadavku odeslaného pod A se zpracuje až po '
        'přihlášení B ⇒ ⛔ obnova (s cookie B) ani opakování', () async {
      var obnovy = 0;
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () async {
          obnovy++;
          return 'tok_z_cookie_B';
        },
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i); // token A, generace A
      _prepnoutNaB(ul);
      final h = _Chyba();

      await i.onError(_chyba401(opts), h);

      // Dnes: obnova s cookie B + opakování požadavku A tokenem B ⇒ SPADNE.
      expect(obnovy, 0);
      expect(ul.ulozeno, isEmpty);
      expect(h.nextZavolan, isTrue);
      expect(odhlaseni.pocet, 0);
    });

    test('značka: KAŽDÝ požadavek nese generaci účtu z načtení tokenu',
        () async {
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () async => 'x',
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);
      // Literál (ne `AuthInterceptor.klicGeneraceTokenu`), aby se soubor
      // přeložil i nad kódem před opravou a testy tam SPADLY chováním.
      expect(
        opts.extra['gb_generace_tokenu'],
        AccountScope.currentGeneration,
      );
      expect(opts.headers['Authorization'], 'Bearer tok_A_stary');
    });
  });

  // ── Pozitivní kontroly (projdou dnes i po opravě) ────────────────────
  group('✅ bez změny účtu beze změny chování', () {
    test('P1 dvě 401/403 na obnově BEZ změny účtu ⇒ odhlášení 1×', () async {
      var obnovy = 0;
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () async {
          obnovy++;
          throw _odmitnuti(obnovy == 1 ? 401 : 403);
        },
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);

      await i.onError(_chyba401(opts), _Chyba());

      expect(obnovy, 2);
      expect(odhlaseni.pocet, 1, reason: 'přihlášení opravdu neplatí');
    });

    test('P2 úspěšná obnova BEZ změny ⇒ token uložen a požadavek se opakuje',
        () async {
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () async => 'tok_novy',
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);

      // Opakování jde přes vlastní Dio interceptoru (bez serveru spadne) —
      // tady jde o to, že k uložení a opakování DOJDE.
      await i.onError(_chyba401(opts), _Chyba());

      expect(ul.ulozeno, <String>['tok_novy']);
      expect(opts.headers['Authorization'], 'Bearer tok_novy');
      expect(odhlaseni.pocet, 0);
    });

    test('P3 relogin TÉHOŽ účtu před odesláním ⇒ nová značka, obnova běží',
        () async {
      AccountScope.bumpGeneration('test-relogin');
      var obnovy = 0;
      final i = AuthInterceptor(
        authStorage: ul,
        onRefresh: () async {
          obnovy++;
          return 'tok_novy';
        },
        onLogout: odhlaseni.zavolej,
      );
      final opts = await _odeslat(i);

      await i.onError(_chyba401(opts), _Chyba());

      expect(obnovy, 1);
      expect(ul.ulozeno, <String>['tok_novy']);
    });
  });
}
