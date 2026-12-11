// ════════════════════════════════════════════════════════════════════════
// ⭐ Z-5 (revize `docs/tester1/zaznamy/REVIZE-B8-MOBIL.md`, rozhodnutí
// majitele 1. 10. 2026: „oprav i Z5") — výpadek sítě při tichém
// re-loginu Dexcomu ⛔ nesmí spustit 5min odklad pro „špatné heslo".
//
// ⭐ Modelová situace: Dexcom session vyprší a přesně při jejím obnovení
// telefon na chvíli ztratí síť (výtah, přepnutí Wi-Fi ⇄ data). Dřív se to
// počítalo jako špatné heslo ⇒ 5 min bez dalšího pokusu ⇒ až 5 min bez
// čerstvé glykémie ⇒ alarm bez dat. Po opravě: síť se vrátí ⇒ další tik
// (60 s) se přihlásí hned.
// 🪤 Pojistky: když Dexcom ODPOVÍ a odmítne (neplatné ID, HTTP 500 — tak
// Dexcom hlásí i špatné heslo), 5min odklad zůstává (ochrana proti
// zablokování účtu opakovaným špatným heslem).
//
// Proti kódu PŘED opravou padá Z5-1; Z5-2 a Z5-3 jsou pojistky a procházejí
// i předtím.
//
//     cd mobile && flutter test test/core/services/dexcom_z5_relogin_vypadek_site_2026_10_01_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/dexcom_share_service.dart';

const String _dexA = '11111111-1111-1111-1111-111111111111';

/// Dexcom na oko: jeden účet, umí vypnout síť jen pro přihlášení
/// a vrátit „neplatné ID" nebo HTTP 500.
class _DexcomNaOko implements HttpClientAdapter {
  /// `true` ⇒ přihlášení skončí výpadkem sítě (bez odpovědi serveru).
  bool sitDole = false;

  /// `true` ⇒ Dexcom odpoví neplatným ID (špatné údaje).
  bool odmitnout = false;

  /// `true` ⇒ Dexcom odpoví HTTP 500 (tak hlásí i špatné heslo).
  bool chyba500 = false;

  /// Všechny pokusy o přihlášení (i ty, které síť nepustila).
  int pokusyLogin = 0;

  /// Session, které Dexcom hlásí jako vypršelé.
  final Set<String> vyprsele = <String>{};

  int _n = 0;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (options.path.contains('LoginPublisherAccountById')) {
      pokusyLogin++;
      if (sitDole) {
        throw DioException(
          requestOptions: options,
          type: DioExceptionType.connectionError,
          message: 'síť na oko je dole',
        );
      }
      if (chyba500) return _odpoved(500, '{"Code":"AccountPasswordInvalid"}');
      if (odmitnout) {
        return _odpoved(200, '"00000000-0000-0000-0000-000000000000"');
      }
      _n++;
      return _odpoved(200, '"sesA$_n"');
    }
    if (options.path.contains('ReadPublisherLatestGlucoseValues')) {
      final ses = options.queryParameters['sessionId'] as String?;
      if (ses == null || vyprsele.contains(ses)) {
        return _odpoved(500, '{"Code":"SessionIdNotFound"}');
      }
      return _odpoved(200, '[]');
    }
    return _odpoved(404, '');
  }

  ResponseBody _odpoved(int status, String telo) => ResponseBody.fromString(
        telo,
        status,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>['application/json'],
        },
      );

  @override
  void close({bool force = false}) {}
}

/// Přihlášený Dexcom, jehož session právě vypršela.
Future<(DexcomShareService, _DexcomNaOko)> _prihlasenySVyprselouSession() async {
  final dex = _DexcomNaOko();
  final svc = DexcomShareService(dio: Dio()..httpClientAdapter = dex);
  expect(await svc.login(_dexA, 'heslo-A'), isTrue);
  dex.vyprsele.add('sesA1');
  return (svc, dex);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test(
      'Z5-1 ⭐ výpadek sítě při re-loginu ⇒ po návratu sítě se další tik '
      'přihlásí HNED (⛔ 5min odklad)', () async {
    final (svc, dex) = await _prihlasenySVyprselouSession();

    dex.sitDole = true;
    await svc.debugPollOnce(); // session vypršela, re-login narazí na síť
    expect(svc.isLoggedIn, isFalse);
    final pokusyPoVypadku = dex.pokusyLogin;

    dex.sitDole = false; // síť je zpátky
    await svc.debugPollOnce(); // další tik (v appce za 60 s)
    svc.stopPolling();

    // Dnes: výpadek sítě = „špatné heslo" ⇒ 5 min bez pokusu ⇒ SPADNE.
    expect(
      dex.pokusyLogin,
      greaterThan(pokusyPoVypadku),
      reason: '⛔ po výpadku sítě se nesmí čekat 5 min (alarm bez dat)',
    );
    expect(svc.isLoggedIn, isTrue);
  });

  test(
      'Z5-2 🪤 Dexcom ODMÍTL údaje (neplatné ID) ⇒ 5min odklad zůstává '
      '(⛔ další pokus hned)', () async {
    final (svc, dex) = await _prihlasenySVyprselouSession();

    dex.odmitnout = true;
    await svc.debugPollOnce();
    final pokusy = dex.pokusyLogin;
    await svc.debugPollOnce();
    svc.stopPolling();

    expect(dex.pokusyLogin, pokusy, reason: 'ochrana proti zablokování účtu');
    expect(svc.isLoggedIn, isFalse);
  });

  test(
      'Z5-3 🪤 Dexcom odpověděl HTTP 500 (i tak hlásí špatné heslo) ⇒ '
      'počítá se jako odmítnutí, 5min odklad zůstává', () async {
    final (svc, dex) = await _prihlasenySVyprselouSession();

    dex.chyba500 = true;
    await svc.debugPollOnce();
    final pokusy = dex.pokusyLogin;
    await svc.debugPollOnce();
    svc.stopPolling();

    expect(dex.pokusyLogin, pokusy);
    expect(svc.isLoggedIn, isFalse);
  });
}
