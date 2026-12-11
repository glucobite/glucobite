import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_konstanty.dart';

/// Úspěšný návrat z prohlížeče. ⛔ `toString` bez `code`.
class SiwcCallback {
  const SiwcCallback({required this.code, this.clientId, this.scope});

  final String code;

  /// `client_id` z callbacku (při první registraci vydaný `oaiapp_…`).
  final String? clientId;
  final String? scope;

  @override
  String toString() => 'SiwcCallback(…)';
}

/// Texty stránky, kterou uvidí uživatel v prohlížeči po návratu.
/// (U5-7 může podat lokalizované; výchozí česky, vykání.)
class SiwcLoopbackTexty {
  const SiwcLoopbackTexty({
    this.hotovo = 'Přihlášení proběhlo. Můžete se vrátit do aplikace '
        'GlucoBite — zavřete toto okno (✕).',
    this.nedokonceno = 'Přihlášení nebylo dokončeno. Vraťte se do aplikace '
        'GlucoBite — zavřete toto okno (✕).',
    this.neplatne = 'Neplatný požadavek. Vraťte se do aplikace GlucoBite.',
  });

  final String hotovo;
  final String nedokonceno;
  final String neplatne;
}

/// 🤖 U5-3: jednorázový místní posluchač pro návrat z přihlášení
/// (návrh §1.2 krok 2 + 5, §1.6, §5 bod 7).
///
/// * ⛔ jen `127.0.0.1` (`InternetAddress.loopbackIPv4`), ⛔ nikdy `anyIPv4`;
/// * port 1455, obsazený ⇒ volný od systému;
/// * jen `GET /auth/callback`, jen JEDEN platný callback, pak se zavře;
/// * `state` nesedí ⇒ odmítnout a čekat dál (cizí / starý pokus);
/// * limit 5 min ⇒ [SiwcDuvod.casovyLimit].
class SiwcLoopback {
  SiwcLoopback._(
    this._server, {
    required String ocekavanyState,
    required String? ocekavanyClientId,
    required bool vyzadovatClientId,
    required SiwcLoopbackTexty texty,
    required Duration limit,
  })  : port = _server.port,
        _state = ocekavanyState,
        _ocekavanyClientId = ocekavanyClientId,
        _vyzadovatClientId = vyzadovatClientId,
        _texty = texty {
    // Chyba výsledku bez posluchače (např. zrušeno dřív, než někdo čekal)
    // ⛔ nesmí spadnout jako nezachycená výjimka zóny. Ostatní posluchači
    // chybu dostanou normálně.
    _vysledek.future.ignore();
    _casovac = Timer(limit, () {
      SiwcLog.udalost('callback_casovy_limit');
      _dokoncit(chyba: const SiwcChyba(SiwcDuvod.casovyLimit));
    });
    _server.listen(
      _obsluz,
      onError: (Object _) {},
      cancelOnError: false,
    );
  }

  /// Spustí posluchač. ⭐ Volat PŘED otevřením prohlížeče.
  ///
  /// [ocekavanyClientId] = uložený vydaný `client_id` (opakované přihlášení);
  /// callback s jiným ⇒ [SiwcDuvod.jinyClientId].
  /// [vyzadovatClientId] = první registrace ⇒ callback bez `client_id` je
  /// [SiwcDuvod.chybiClientId].
  static Future<SiwcLoopback> spustit({
    required String ocekavanyState,
    String? ocekavanyClientId,
    bool vyzadovatClientId = false,
    int preferovanyPort = SiwcKonstanty.preferovanyPort,
    Duration limit = SiwcKonstanty.limitPrihlaseni,
    SiwcLoopbackTexty texty = const SiwcLoopbackTexty(),
  }) async {
    HttpServer server;
    try {
      server = await HttpServer.bind(
        InternetAddress.loopbackIPv4,
        preferovanyPort,
      );
    } on SocketException {
      try {
        server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      } on SocketException {
        throw const SiwcChyba(SiwcDuvod.posluchacNejde);
      }
    }
    return SiwcLoopback._(
      server,
      ocekavanyState: ocekavanyState,
      ocekavanyClientId: ocekavanyClientId,
      vyzadovatClientId: vyzadovatClientId,
      texty: texty,
      limit: limit,
    );
  }

  final HttpServer _server;
  final String _state;
  final String? _ocekavanyClientId;
  final bool _vyzadovatClientId;
  final SiwcLoopbackTexty _texty;
  final Completer<SiwcCallback> _vysledek = Completer<SiwcCallback>();
  late final Timer _casovac;

  /// Port zapamatovaný při startu (po zavření ho `HttpServer` už neřekne).
  final int port;
  String get redirectUri => SiwcKonstanty.redirectUri(port);

  /// Výsledek: [SiwcCallback] nebo chyba [SiwcChyba].
  Future<SiwcCallback> get vysledek => _vysledek.future;

  bool get skonceno => _vysledek.isCompleted;

  /// Zrušení z appky (tlačítko „Zrušit").
  Future<void> zrusit() async {
    _dokoncit(chyba: const SiwcChyba(SiwcDuvod.zrusenoVAplikaci));
  }

  void _dokoncit({SiwcCallback? ok, SiwcChyba? chyba}) {
    if (_vysledek.isCompleted) return;
    _casovac.cancel();
    if (ok != null) {
      _vysledek.complete(ok);
    } else {
      _vysledek.completeError(chyba!);
    }
    // Až po odeslání odpovědi (volající čeká na `close` odpovědi před tímhle).
    unawaited(_server.close(force: true).catchError((Object _) {}));
  }

  Future<void> _obsluz(HttpRequest req) async {
    try {
      if (_vysledek.isCompleted ||
          req.method != 'GET' ||
          req.uri.path != SiwcKonstanty.redirectCesta) {
        await _odpovez(req, HttpStatus.notFound, _texty.neplatne);
        return;
      }
      final q = req.uri.queryParameters;
      if (q['state'] != _state) {
        // ⛔ Cizí nebo starý pokus — odmítnout, čekat dál do limitu.
        SiwcLog.udalost('callback_spatny_state');
        await _odpovez(req, HttpStatus.badRequest, _texty.neplatne);
        return;
      }

      final chybaOpenAi = q['error'];
      if (chybaOpenAi != null) {
        SiwcLog.udalost('callback_chyba', kod: chybaOpenAi);
        await _odpovez(req, HttpStatus.ok, _texty.nedokonceno);
        _dokoncit(
          chyba: chybaOpenAi == 'access_denied'
              ? const SiwcChyba(SiwcDuvod.zrusenoVChatGpt)
              : SiwcChyba(
                  SiwcDuvod.chybaOpenAi,
                  kod: SiwcLog.bezpecnyKod(chybaOpenAi),
                ),
        );
        return;
      }

      final clientId = q['client_id'];
      if (_ocekavanyClientId != null &&
          clientId != null &&
          clientId != _ocekavanyClientId) {
        SiwcLog.udalost('callback_jiny_client_id');
        await _odpovez(req, HttpStatus.ok, _texty.nedokonceno);
        _dokoncit(chyba: const SiwcChyba(SiwcDuvod.jinyClientId));
        return;
      }
      if (_vyzadovatClientId && (clientId == null || clientId.isEmpty)) {
        SiwcLog.udalost('callback_chybi_client_id');
        await _odpovez(req, HttpStatus.ok, _texty.nedokonceno);
        _dokoncit(chyba: const SiwcChyba(SiwcDuvod.chybiClientId));
        return;
      }

      final code = q['code'];
      if (code == null || code.isEmpty) {
        SiwcLog.udalost('callback_chybi_kod');
        await _odpovez(req, HttpStatus.ok, _texty.nedokonceno);
        _dokoncit(chyba: const SiwcChyba(SiwcDuvod.chybiKod));
        return;
      }

      SiwcLog.udalost('callback_ok');
      await _odpovez(req, HttpStatus.ok, _texty.hotovo);
      _dokoncit(
        ok: SiwcCallback(
          code: code,
          clientId: (clientId == null || clientId.isEmpty) ? null : clientId,
          scope: q['scope'],
        ),
      );
    } catch (_) {
      // Rozbitý požadavek / zavřené spojení — posluchač běží dál do limitu.
      SiwcLog.udalost('callback_vyjimka');
    }
  }

  static Future<void> _odpovez(HttpRequest req, int status, String text) async {
    final esc = const HtmlEscape().convert(text);
    final res = req.response
      ..statusCode = status
      ..headers.set(HttpHeaders.contentTypeHeader, 'text/html; charset=utf-8')
      ..headers.set(HttpHeaders.cacheControlHeader, 'no-store')
      ..headers.set('Referrer-Policy', 'no-referrer')
      ..write(
        '<!doctype html><html lang="cs"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>GlucoBite</title></head>'
        '<body style="font-family:sans-serif;padding:24px;font-size:18px">'
        '<p>$esc</p></body></html>',
      );
    await res.close();
  }
}
