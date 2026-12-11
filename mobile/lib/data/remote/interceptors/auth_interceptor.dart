import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart' show debugPrint;

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/remote/generace_uctu_pozadavku.dart';

/// Attaches Bearer token to requests and handles 401 → refresh → retry.
/// Retry policy: 1× after 2s, then logout on second failure.
class AuthInterceptor extends QueuedInterceptor {
  AuthInterceptor({
    required AuthStorage authStorage,
    required Future<String> Function() onRefresh,
    required Future<void> Function() onLogout,
  })  : _authStorage = authStorage,
        _onRefresh = onRefresh,
        _onLogout = onLogout;

  final AuthStorage _authStorage;
  final Future<String> Function() _onRefresh;
  final Future<void> Function() _onLogout;

  /// Paths that must NOT have an Authorization header attached.
  static const _noAuthPaths = {
    ApiConstants.loginPath,
    ApiConstants.refreshPath,
  };

  /// ⭐ B8-AUTH (vlna B8, nález 2 — VM29-01 + přepis tokenu; rozhodnutí
  /// majitele 1. 10. 2026: O-B8-3 A): klíč v `RequestOptions.extra`, pod
  /// kterým KAŽDÝ požadavek nese generaci účtu ([AccountScope]) zachycenou
  /// hned po načtení tokenu = ke kterému účtu patří token, jímž se
  /// autorizoval. ⛔ Jen značka, nic se podle ní neodmítá (na rozdíl od
  /// opt-in `GeneraceUctuPozadavku.klic` pro zápisy syncu a CGM push).
  static const String klicGeneraceTokenu = 'gb_generace_tokenu';

  @override
  Future<void> onRequest(
    RequestOptions options,
    RequestInterceptorHandler handler,
  ) async {
    final path = options.path;
    if (!_noAuthPaths.contains(path)) {
      final token = await _authStorage.getAccessToken();
      if (token != null) {
        options.headers['Authorization'] = 'Bearer $token';
      }
    }
    // ⭐ B8-AUTH: generace AŽ PO načtení tokenu (login zvyšuje generaci
    // PŘED uložením nového tokenu). Kryje i 401 zařazenou ve frontě
    // `QueuedInterceptor`, která se zpracuje až po přihlášení jiného účtu.
    try {
      options.extra[klicGeneraceTokenu] = AccountScope.currentGeneration;
    } catch (_) {
      // Neměnná mapa `extra` (Dio ji skládá jako novou, takže by nemělo
      // nastat) ⇒ ⛔ kvůli značce neshodit požadavek; `onError` pak vezme
      // generaci v okamžiku chyby.
    }
    // Force-update: server podle X-App-Version pozná starou verzi (může vrátit
    // 426). Prázdné = verze ještě nenačtena → hlavičku vynech.
    if (AppVersionGate.currentVersion.isNotEmpty) {
      options.headers['X-App-Version'] = AppVersionGate.currentVersion;
    }
    // ⭐ NEW-MOB-01 / VINT-01 (Q1 B, Q-C1 A): požadavek vázaný na účet
    // (`extra['gb_generace']`) ověřit AŽ PO načtení tokenu. Login zvyšuje
    // generaci PŘED uložením nového tokenu ⇒ kdo si právě přečetl token
    // jiného účtu, vidí i novější generaci ⇒ ⛔ neodejde (data účtu A se
    // nedostanou do účtu B). `cancel` bez odpovědi = dočasná chyba ⇒ záznam
    // počká na další sync. Nevázané požadavky beze změny.
    if (GeneraceUctuPozadavku.jeZastaraly(options)) {
      debugPrint('[Auth] požadavek z předchozího účtu zrušen: ${options.path}');
      handler.reject(GeneraceUctuPozadavku.chyba(options));
      return;
    }
    handler.next(options);
  }

  @override
  Future<void> onError(
    DioException err,
    ErrorInterceptorHandler handler,
  ) async {
    // Force-update: server odmítl starou verzi za běhu (změna endpointů apod.).
    // Nastav blokující výzvu k aktualizaci (app.dart ji zobrazí) a chybu propusť.
    if (err.response?.statusCode == 426) {
      final body = err.response?.data;
      AppVersionGate.instance.markRequiredFrom426(
        body is Map<String, dynamic> ? body : null,
      );
      return handler.next(err);
    }

    if (err.response?.statusCode != 401) {
      return handler.next(err);
    }

    // Don't retry refresh/login failures.
    final path = err.requestOptions.path;
    if (_noAuthPaths.contains(path)) {
      return handler.next(err);
    }

    // ⭐ B8-AUTH (nález 2): ke kterému účtu patří token, jímž se požadavek
    // autorizoval (značka z [onRequest]; bez ní = účet teď, PŘED prvním
    // `await`). Změna účtu kdykoli během obnovy ⇒ ⛔ uložit token,
    // ⛔ opakovat, ⛔ ODHLÁSIT. Dřív: opožděná obnova účtu A po ručním
    // odhlášení a přihlášení B buď odhlásila B (selhání ⇒ zastavené
    // pollery, alarmy až do nového přihlášení), nebo uložila token A přes
    // token B (úspěch ⇒ B až hodinu volá API jako A).
    final opts0 = err.requestOptions;
    final znacka = opts0.extra[klicGeneraceTokenu];
    final generaceTokenu =
        znacka is int ? znacka : AccountScope.currentGeneration;
    bool zmenaUctu() =>
        !AccountScope.isCurrent(generaceTokenu) ||
        GeneraceUctuPozadavku.jeZastaraly(opts0);

    // AUDIT-FIX 2026-06 #5: fail-fast, pokud už proběhl (force-)logout.
    // Bez této kontroly by KAŽDÝ zafrontovaný 401 znovu spouštěl refresh
    // tanec (2 pokusy × 2 s) a blokoval frontu QueuedInterceptoru —
    // čekající requesty musí po logoutu okamžitě skončit chybou.
    if (await _authStorage.getAccessToken() == null) {
      return handler.next(err);
    }

    // ⭐ NEW-MOB-01 (Q1 B, i opakování po 401): požadavek vázaný na účet,
    // který už neplatí ⇒ ⛔ žádná obnova ani opakování (refresh cookie už
    // může patřit jinému účtu). Volající dostane původní chybu.
    // ⭐ B8-AUTH (a): totéž pro KAŽDÝ požadavek, jehož token patří
    // předchozímu účtu (i 401 zpracovaná z fronty až po přihlášení B).
    if (zmenaUctu()) {
      return handler.next(err);
    }

    // Attempt refresh → retry (max 2 attempts with 2s gap).
    for (var attempt = 0; attempt < 2; attempt++) {
      final String newToken;
      try {
        if (attempt > 0) {
          await Future<void>.delayed(const Duration(seconds: 2));
          // ⭐ B8-AUTH (c): během pauzy se změnil účet ⇒ ⛔ druhá obnova
          // (cookie už patří jinému účtu).
          if (zmenaUctu()) return handler.next(err);
        }
        newToken = await _onRefresh();
        // ⭐ NEW-MOB-01 + B8-AUTH (b): během obnovy se změnil účet ⇒
        // ⛔ neukládat token (nový login si uložil vlastní; po samotném
        // odhlášení nesmí do „odhlášené" aplikace) a neopakovat.
        if (zmenaUctu()) {
          return handler.next(err);
        }
        await _authStorage.saveAccessToken(newToken);
      } on DioException catch (e) {
        // 🔴 AUD-03 (14. 9. 2026) — TADY BYL TEN PÁD.
        // Dřív tu stál holý `on DioException { }`, takže **výpadek sítě
        // skončil stejně jako neplatný token**: odhlášením a zastavením
        // monitoringu. ⇒ Jedna 401 v noci + špatný signál = do rána
        // nikdo nevyhodnocuje alarmy.
        if (_jeDocasnaChyba(e)) {
          debugPrint(
            '[Auth] obnova selhala DOCASNE (${e.type}) -> ⛔ NEODHLASUJI',
          );
          return handler.next(err);
        }
        // ⭐ Server prokazatelně odmítl (401/403 na obnově) ⇒ zkus podruhé
        // a pak teprve odhlásit.
        // B8-AUTH: změnu účtu tady hlídá (c) po pauze před 2. pokusem
        // a (e) před odhlášením — mezi `catch` a nimi není žádný `await`.
        continue;
      } catch (e) {
        // ⚠️ Neznámá chyba (⛔ ne od Dia) — ⭐ zachází se s ní jako s dočasnou.
        // Odhlásit člověka kvůli něčemu, co ani neumíme zařadit, je horší
        // než nechat request spadnout.
        debugPrint('[Auth] obnova selhala NEZNAME ($e) -> ⛔ NEODHLASUJI');
        return handler.next(err);
      }

      // ⭐ Obnova PROŠLA. Od téhle chvíle je token platný — a selhání
      // zopakovaného požadavku ⛔ **není** selhání obnovy.
      // 🪤 Do 14. 9. bylo obojí v jednom `try`, takže spadlý retry
      // (třeba kvůli té samé mizerné síti) se počítal jako „obnova
      // nevyšla" a hnal to k odhlášení.
      try {
        // BUG 2 fix: Use a Dio instance that copies the base URL and headers
        // from the original request, not a bare Dio() which lacks cookies.
        final opts = err.requestOptions;
        // ⭐ NEW-MOB-01 + B8-AUTH (d): poslední kontrola těsně před
        // opakováním.
        if (zmenaUctu()) {
          return handler.next(err);
        }
        opts.headers['Authorization'] = 'Bearer $newToken';
        final retryDio = Dio(
          BaseOptions(
            baseUrl: opts.baseUrl,
            connectTimeout: opts.connectTimeout,
            receiveTimeout: opts.receiveTimeout,
          ),
        );
        final response = await retryDio.fetch<dynamic>(opts);
        return handler.resolve(response);
      } on DioException {
        // ⭐ Token je nový a uložený; neprošel jen tenhle jeden požadavek.
        // ⇒ Vrátíme původní chybu volajícímu, ⛔ ale NEODHLAŠUJEME.
        return handler.next(err);
      }
    }

    // Both refresh attempts failed → force logout.
    // AUDIT-FIX 2026-06 #5: _onLogout je nyní LOKÁLNÍ cleanup
    // (AuthRepositoryImpl.forceLogout — žádné síťové volání zevnitř
    // interceptoru) + nastaví AuthStateNotifier(false) → GoRouter přes
    // refreshListenable okamžitě přesměruje na /login.
    // ⭐ B8-AUTH (e): obnovu odmítl server pro PŘEDCHOZÍ účet (mezitím ruční
    // odhlášení a přihlášení jiného) ⇒ ⛔ NEODHLAŠOVAT — odhlásil by se nový
    // účet a zastavily by se jeho pollery i alarmy. Nový účet má vlastní
    // token; vlastní 401 si vyřeší sám.
    if (zmenaUctu()) {
      debugPrint('[Auth] obnova předchozího účtu selhala -> ⛔ NEODHLASUJI '
          '(účet se mezitím změnil)');
      return handler.next(err);
    }
    await _onLogout();
    handler.next(err);
  }
}

/// 🔴 AUD-03 (14. 9. 2026): je tahle chyba **dočasná** (síť, server), nebo
/// **prokazatelné odmítnutí přihlášení**?
///
/// ⭐ Rozdíl je ten nejdůležitější v celém souboru. Dočasná chyba ⛔ NESMÍ
/// vést k odhlášení, protože odhlášení u téhle appky **zastaví sběr dat
/// a vyhodnocování hypo alarmů** — a vrátit se to dá jen ručním přihlášením.
///
/// ⚠️ Klasifikace je ZÁMĚRNĚ opatrná: ⭐ **co si nejsme jistí, bereme jako
/// dočasné.** Špatně zařazená dočasná chyba = jeden neúspěšný požadavek.
/// Špatně zařazené odmítnutí = noc bez alarmů. ⇒ Nesymetrická cena,
/// nesymetrické rozhodování.
///
/// ⛔ Za „prokazatelné odmítnutí" se považuje **jen** odpověď serveru
/// `401` nebo `403` na samotné obnově. Všechno ostatní — timeouty,
/// `connectionError`, `5xx`, zrušení, chybějící odpověď — je dočasné.
bool _jeDocasnaChyba(DioException e) {
  switch (e.type) {
    case DioExceptionType.connectionTimeout:
    case DioExceptionType.sendTimeout:
    case DioExceptionType.receiveTimeout:
    case DioExceptionType.connectionError:
    case DioExceptionType.cancel:
    case DioExceptionType.unknown:
      return true;
    case DioExceptionType.badCertificate:
      // ⚠️ Podezřelé, ⛔ ale není to „server řekl, že nejsi přihlášený".
      // ⭐ Radši neodhlašovat; requesty stejně neprojdou.
      return true;
    case DioExceptionType.badResponse:
      final kod = e.response?.statusCode;
      if (kod == null) return true; // ❔ nevíme ⇒ dočasné
      // ⭐ JEN tyhle dva znamenají „přihlášení opravdu neplatí".
      return !(kod == 401 || kod == 403);
  }
}
