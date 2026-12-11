// 🔴🔴 POJISTKA: dočasná chyba sítě ⛔ NESMÍ odhlásit a zastavit alarmy.
//
// ## Co se opravovalo (AUD-03, nález externího auditu Codex, 11. 9. 2026)
//
// `AuthInterceptor.onError` měl u obnovy přihlášení **holý** `on DioException`.
// ⇒ ⛔ Nerozlišoval:
//   * „server řekl, že token neplatí"  (401/403 na obnově) — ⭐ odhlásit je správně
//   * „nebyla síť / server neodpověděl" (timeout, connectionError, 5xx)
//
// Obojí skončilo po **dvou pokusech** `forceLogout()`. A ten v téhle appce
// ⛔ **není jen odhlášení**: `_stopAllAccountPollers()` zastaví foreground
// službu, zruší WorkManager pojistku, zastaví Libre i Dexcom poller —
// a (do 14. 9.) **odzbrojil i pojistku mrtvého muže**, která měla o tom
// stavu říct.
//
// ⇒ 🔴 **Jedna 401 v noci + mizerný signál = do rána nikdo nevyhodnocuje
// hypo alarmy. A nepřijde ani varování.** Návrat byl možný jen ručním
// přihlášením.
//
// ## ⭐⭐ Pravidlo, které tenhle test zamyká
//
// *Cena za špatné zařazení je NESYMETRICKÁ:*
//   * dočasnou chybu označíme za odmítnutí ⇒ **noc bez alarmů**
//   * odmítnutí označíme za dočasné ⇒ **jeden neúspěšný požadavek**
// ⇒ ⭐ Co si nejsme jistí, bereme jako **dočasné**.
//
// ⛔ CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ: ⛔ nespouští foreground službu ani
// watchdog — to jsou nativní věci. Hlídá **rozhodnutí** („odhlásit /
// neodhlásit"), protože právě to rozhodnutí bylo špatně.
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/remote/interceptors/auth_interceptor.dart';

class _MockAuthStorage extends Mock implements AuthStorage {}

/// Zachytí, jestli interceptor požádal o odhlášení.
class _Odhlaseni {
  int pocet = 0;
  Future<void> zavolej() async => pocet++;
}

/// Minimální handler — ⭐ zajímá nás jen, jestli se došlo k `next` (chyba
/// propuštěna volajícímu) nebo `resolve` (požadavek se povedl zopakovat).
class _Handler extends ErrorInterceptorHandler {
  bool nextZavolan = false;
  bool resolveZavolan = false;

  @override
  void next(DioException err) => nextZavolan = true;

  @override
  void resolve(Response<dynamic> response) => resolveZavolan = true;
}

DioException _chyba401() => DioException(
      requestOptions: RequestOptions(path: '/api/v1/profile'),
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/profile'),
        statusCode: 401,
      ),
      type: DioExceptionType.badResponse,
    );

DioException _sit(DioExceptionType typ) => DioException(
      requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
      type: typ,
    );

DioException _odpoved(int kod) => DioException(
      requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: '/api/v1/auth/refresh'),
        statusCode: kod,
      ),
      type: DioExceptionType.badResponse,
    );

void main() {
  late _MockAuthStorage storage;
  late _Odhlaseni odhlaseni;

  setUp(() {
    storage = _MockAuthStorage();
    odhlaseni = _Odhlaseni();
    // ⭐ Token existuje ⇒ interceptor projde fail-fast bránou a pustí se
    // do obnovy. (Bez tohohle by se test minul cílem a mlčel.)
    when(() => storage.getAccessToken()).thenAnswer((_) async => 'starý');
    when(() => storage.saveAccessToken(any())).thenAnswer((_) async {});
  });

  Future<_Handler> spust({required Future<String> Function() obnova}) async {
    final i = AuthInterceptor(
      authStorage: storage,
      onRefresh: obnova,
      onLogout: odhlaseni.zavolej,
    );
    final h = _Handler();
    await i.onError(_chyba401(), h);
    return h;
  }

  group('⛔ DOČASNÁ chyba NESMÍ odhlásit', () {
    for (final typ in [
      DioExceptionType.connectionError,
      DioExceptionType.connectionTimeout,
      DioExceptionType.receiveTimeout,
      DioExceptionType.sendTimeout,
      DioExceptionType.unknown,
    ]) {
      test('🔴 $typ ⇒ žádné odhlášení', () async {
        final h = await spust(obnova: () async => throw _sit(typ));
        expect(
          odhlaseni.pocet,
          0,
          reason: '🔴 `$typ` je VÝPADEK SÍTĚ, ⛔ ne neplatný token. '
              'Odhlášení tu zastaví sběr dat i vyhodnocování hypo alarmů '
              'a vrátit se to dá jen ručním přihlášením. '
              '⇒ ⛔ NIKDY neodhlašovat kvůli síti.',
        );
        expect(h.nextZavolan, isTrue,
            reason: '⭐ Chyba se má propustit volajícímu.',);
      });
    }

    test('🔴 server 500 na obnově ⇒ žádné odhlášení', () async {
      final h = await spust(obnova: () async => throw _odpoved(500));
      expect(odhlaseni.pocet, 0,
          reason: '⭐ 5xx znamená „server má problém", ⛔ ne „nejsi přihlášený".',);
      expect(h.nextZavolan, isTrue);
    });

    test('🔴 429 (rate limit) ⇒ žádné odhlášení', () async {
      await spust(obnova: () async => throw _odpoved(429));
      expect(odhlaseni.pocet, 0,
          reason: '⭐ Omezení provozu je dočasné z definice.',);
    });

    test('⭐ neznámá výjimka (⛔ ne od Dia) ⇒ taky žádné odhlášení', () async {
      // ⚠️ Odhlásit člověka kvůli chybě, kterou ani neumíme zařadit,
      // je horší než nechat spadnout jeden požadavek.
      await spust(obnova: () async => throw StateError('něco divného'));
      expect(odhlaseni.pocet, 0);
    });
  });

  group('✅ PROKAZATELNÉ odmítnutí odhlásit MÁ', () {
    test('✅ 401 na obnově (2× po sobě) ⇒ odhlášení', () async {
      var pokusy = 0;
      await spust(obnova: () async {
        pokusy++;
        throw _odpoved(401);
      },);
      expect(pokusy, 2, reason: '⭐ Dva pokusy, jak bylo odjakživa.');
      expect(
        odhlaseni.pocet,
        1,
        reason: '⛔ Když server DVAKRÁT řekne 401 na obnovu, přihlášení '
            'opravdu neplatí ⇒ ⭐ odhlásit je správně. '
            '🪤 Kdyby tenhle test zmizel, „oprava" AUD-03 by mohla '
            'odhlašování vypnout úplně — a to je jiná chyba.',
      );
    });

    test('✅ 403 na obnově ⇒ odhlášení', () async {
      await spust(obnova: () async => throw _odpoved(403));
      expect(odhlaseni.pocet, 1);
    });
  });

  group('🪤 selhání ZOPAKOVANÉHO požadavku ⛔ není selhání obnovy', () {
    test('obnova projde, retry spadne na síti ⇒ žádné odhlášení', () async {
      // 🪤 Do 14. 9. byla obnova i retry v JEDNOM `try`, takže spadlý retry
      // (klidně kvůli té samé mizerné síti) se počítal jako „obnova nevyšla".
      // ⭐ Nový token je přitom uložený a platný.
      final h = await spust(obnova: () async => 'nový-token');
      expect(
        odhlaseni.pocet,
        0,
        reason: '🔴 Obnova PROŠLA (token se uložil). Selhal jen zopakovaný '
            'požadavek — ⛔ to není důvod k odhlášení.',
      );
      expect(h.nextZavolan, isTrue);
      verify(() => storage.saveAccessToken('nový-token')).called(1);
    });
  });

  group('🪤 pojistky pod ostatními testy', () {
    test('⭐ obnova se OPRAVDU spouští — jinak testy výš netvrdí nic', () async {
      // 🪤 Kdyby fail-fast brána (`getAccessToken() == null`) zabírala vždycky,
      // obnova by se nikdy nezavolala, `odhlaseni.pocet` by byl vždy 0
      // a **všechny testy „NESMÍ odhlásit" by prošly nad nespuštěným kódem**.
      // ⇒ Tohle měří, že se do obnovy vůbec dojde.
      var volano = 0;
      await spust(obnova: () async {
        volano++;
        throw _sit(DioExceptionType.connectionError);
      },);
      expect(volano, 1,
          reason: '⛔ Obnova se nespustila ⇒ testy výš neměří chování.',);
    });

    test('⭐ bez tokenu se obnova NEspouští (fail-fast zůstává)', () async {
      when(() => storage.getAccessToken()).thenAnswer((_) async => null);
      var volano = 0;
      await spust(obnova: () async {
        volano++;
        return 'nemělo se stát';
      },);
      expect(
        volano,
        0,
        reason: '⛔ Po (force-)logoutu musí zafrontované 401 skončit hned. '
            'Bez téhle brány by každý spouštěl refresh tanec (2 pokusy × 2 s) '
            'a blokoval frontu QueuedInterceptoru.',
      );
      expect(odhlaseni.pocet, 0,
          reason: '⭐ A už vůbec se nemá odhlašovat podruhé.',);
    });
  });
}
