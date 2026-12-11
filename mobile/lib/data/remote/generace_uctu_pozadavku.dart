import 'package:dio/dio.dart';

import 'package:mobile/core/services/account_scope.dart';

/// ⭐ NEW-MOB-01 / VINT-01 (audit 2026-09-27, rozhodnutí majitele 28. 9.:
/// Q1 B, Q-C1 A): požadavek VÁZANÝ NA ÚČET.
///
/// Problém: rozběhnutý sync (nebo připojování Dexcom/Libre) si připraví data
/// účtu A. Mezitím se člověk odhlásí a přihlásí účet B. Další požadavek si
/// v [AuthInterceptor] přečte token až při odeslání ⇒ **token B** ⇒ zdravotní
/// záznam účtu A přistane v účtu B.
///
/// Řešení („epocha účtu"): požadavek si v `RequestOptions.extra[klic]` nese
/// generaci účtu ([AccountScope.currentGeneration]), pod kterou vznikl.
/// `AuthInterceptor` ji ověří AŽ PO načtení tokenu (a znovu před opakováním
/// po 401). `AuthRepositoryImpl.login` zvyšuje generaci DŘÍV, než uloží nový
/// token ⇒ požadavek, který by si přečetl token B, vždy uvidí novější
/// generaci ⇒ ⛔ neodejde. Nic se neztratí: volající dostane
/// [DioException] typu `cancel` (bez odpovědi = dočasná chyba) a záznam
/// zůstane ve frontě na další sync.
///
/// Opt-in: požadavky BEZ klíče se chovají přesně jako dřív.
class GeneraceUctuPozadavku {
  GeneraceUctuPozadavku._();

  /// Klíč v `Options.extra` / `RequestOptions.extra`.
  static const String klic = 'gb_generace';

  /// `Options` s vyznačenou generací účtu (přidá se k [options], pokud jsou).
  static Options oznacit(int generace, [Options? options]) {
    final extra = <String, dynamic>{
      ...?options?.extra,
      klic: generace,
    };
    return options == null
        ? Options(extra: extra)
        : options.copyWith(extra: extra);
  }

  /// Generace, kterou požadavek nese (`null` = požadavek není vázaný).
  static int? zPozadavku(RequestOptions options) {
    final g = options.extra[klic];
    return g is int ? g : null;
  }

  /// `true` = požadavek je vázaný na generaci, která už NEPLATÍ
  /// (mezitím odhlášení / přihlášení / jiný účet).
  static bool jeZastaraly(RequestOptions options) {
    final g = zPozadavku(options);
    return g != null && !AccountScope.isCurrent(g);
  }

  /// Chyba „účet se změnil" — typ `cancel`, bez odpovědi serveru ⇒ všude
  /// v syncu se bere jako DOČASNÁ (záznam zůstane čekat, ⛔ žádný
  /// dead-letter, ⛔ žádné odhlášení v `AuthInterceptor`).
  static DioException chyba(RequestOptions options) => DioException(
        requestOptions: options,
        type: DioExceptionType.cancel,
        error: const ZmenaUctuBehemPozadavku(),
        message: 'Account changed while the request was pending',
      );

  /// `true` = výjimka vznikla kvůli změně účtu (viz [chyba]).
  static bool jeZmenaUctu(Object? e) =>
      e is DioException && e.error is ZmenaUctuBehemPozadavku;
}

/// Důvod zrušení požadavku: účet / session se během něj změnil.
class ZmenaUctuBehemPozadavku implements Exception {
  const ZmenaUctuBehemPozadavku();

  @override
  String toString() => 'ZmenaUctuBehemPozadavku: account generation changed';
}
