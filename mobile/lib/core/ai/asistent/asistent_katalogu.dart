import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_limit.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/ai/asistent/sse_parser.dart';
import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';

/// Zrušení běžícího dotazu (tlačítko „Zastavit").
class ZruseniDotazu {
  final Completer<void> _c = Completer<void>();

  bool get zruseno => _c.isCompleted;
  Future<void> get kdyz => _c.future;

  void zrusit() {
    if (!_c.isCompleted) _c.complete();
  }
}

/// 🔒 Jediné místo, kudy asistent píše do logu (návrh §5 bod 5): jen
/// událost, HTTP status, bezpečný kód, `x-request-id` a model.
/// ⛔ Nikdy token, text uživatele, odpověď modelu ani `detail`.
abstract final class AsistentLog {
  static void udalost(
    String udalost, {
    int? status,
    String? kod,
    String? requestId,
    String? model,
  }) {
    final req = SiwcLog.bezpecnyKod(requestId);
    final mod = SiwcLog.bezpecnyKod(model);
    debugPrint(
      '[AI] $udalost'
      '${status == null ? '' : ' status=$status'}'
      '${kod == null ? '' : ' kod=${SiwcLog.bezpecnyKod(kod)}'}'
      '${req == null ? '' : ' req=$req'}'
      '${mod == null ? '' : ' model=$mod'}',
    );
  }
}

/// Chyba HTTP odpovědi OpenAI před streamem (interní).
class _HttpChyba implements Exception {
  const _HttpChyba(this.status, {this.kod, this.param, this.detail, this.req});

  final int status;
  final String? kod;
  final String? param;
  final String? detail;
  final String? req;
}

/// 🤖 U5-6 (12. 10. 2026): AI asistent katalogu jídel — klient Responses
/// API přes plán ChatGPT uživatele (návrh U5 §2, §5).
///
/// 🔒 Bezpečí:
/// * ⛔ samostatný `package:http` klient (NIKDY `ApiClient` / dio): token
///   GlucoBite ⛔ k OpenAI, token OpenAI ⛔ na náš server ani do logů,
/// * model dostane JEN text uživatele (+ předchozí tahy z obrazovky),
/// * ⛔ nic se neukládá — výstup je dokument pro náhled importu,
/// * 1 dotaz najednou, místní limit `AsistentKonstanty.maxDotazu` dotazů
///   za 24 h,
/// * ⛔ žádná práce na pozadí (alarmová cesta beze změny).
class AsistentKatalogu {
  AsistentKatalogu({
    required SiwcSluzba siwc,
    http.Client? klient,
    AsistentLimit? limit,
    Future<void> Function(Duration)? cekej,
    DateTime Function()? hodiny,
    Duration limitOdpovedi = AsistentKonstanty.limitOdpovedi,
  })  : _siwc = siwc,
        _klient = klient ?? http.Client(),
        _limit = limit ?? AsistentLimit(hodiny: hodiny),
        _cekej = cekej ?? Future<void>.delayed,
        _hodiny = hodiny ?? DateTime.now,
        _limitOdpovedi = limitOdpovedi;

  final SiwcSluzba _siwc;
  final http.Client _klient;
  final AsistentLimit _limit;
  final Future<void> Function(Duration) _cekej;
  final DateTime Function() _hodiny;
  final Duration _limitOdpovedi;

  bool _bezi = false;
  bool _pozastavenoLimitem = false;

  // Keš seznamu modelů (v paměti, per účet = `sub`).
  String? _kesUcet;
  DateTime? _kesCas;
  List<AiModel>? _kesModely;

  /// Po 429 limitu plánu je odesílání pozastavené (návrh §2.7) do ručního
  /// „Zkusit znovu" ([obnovitPoLimitu]).
  bool get pozastavenoLimitemPlanu => _pozastavenoLimitem;

  /// Tlačítko „Zkusit znovu" po vyčerpání limitu plánu.
  void obnovitPoLimitu() => _pozastavenoLimitem = false;

  bool get bezi => _bezi;

  /// Kolik dotazů zbývá v místním limitu (`AsistentKonstanty.maxDotazu`
  /// za 24 h).
  Future<int> zbyvaDotazu() => _limit.zbyva();

  /// `null` = dotaz smí hned; jinak za jak dlouho (místní limit).
  Future<Duration?> casDoDalsihoDotazu() => _limit.casDoDalsiho();

  // ─────────────────────────────────────────────────────────── modely ──

  /// Modely dostupné účtu (`visibility == "list"`, pořadí serveru),
  /// kešované 24 h. [obnovit] = načíst znovu.
  Future<List<AiModel>> nacistModely({
    bool obnovit = false,
    ZruseniDotazu? zruseni,
  }) async {
    final nastaveni = await _siwc.nastaveniAsistenta();
    final ucet = nastaveni?.ucet;
    final ted = _hodiny();
    final kes = _kesModely;
    if (!obnovit &&
        kes != null &&
        _kesUcet == ucet &&
        _kesCas != null &&
        ted.difference(_kesCas!) < AsistentKonstanty.platnostModelu) {
      return kes;
    }
    var token = await _token();
    var obnoveno = false;
    while (true) {
      final zr = zruseni ?? ZruseniDotazu();
      final req = http.AbortableRequest(
        'GET',
        Uri.parse(AsistentKonstanty.modelsUrl),
        abortTrigger: zr.kdyz,
      )..headers.addAll(<String, String>{
          'Authorization': 'Bearer $token',
          'Accept': 'application/json',
        });
      final odp = await _odeslat(req, zr, DateTime.now().add(_limitOdpovedi));
      final telo = await _precist(odp, zr);
      if (odp.statusCode == 401 && !obnoveno) {
        obnoveno = true;
        AsistentLog.udalost('modely_401_obnova', status: 401);
        token = await _token(vynutitObnovu: true);
        continue;
      }
      if (odp.statusCode != 200) {
        final ch = _rozebratChybu(odp, telo);
        AsistentLog.udalost(
          'modely_chyba',
          status: ch.status,
          kod: ch.kod,
          requestId: ch.req,
        );
        throw _mapovat(ch);
      }
      Object? j;
      try {
        j = jsonDecode(telo);
      } catch (_) {
        j = null;
      }
      final modely = rozebratModely(j);
      if (modely.isEmpty) {
        AsistentLog.udalost('modely_prazdne');
        throw AsistentChyba(
          AsistentDuvod.bezModelu,
          requestId: _req(odp.headers),
        );
      }
      _kesUcet = ucet;
      _kesCas = ted;
      _kesModely = modely;
      return modely;
    }
  }

  /// Model pro dotaz: uložený (když je v seznamu), jinak vybraný appkou
  /// ([vybratModel]) a uložený do profilu účtu. Změna modelu ⇒ stav hledání
  /// na webu znovu „nevíme".
  Future<String> zvolenyModel({ZruseniDotazu? zruseni}) async {
    final nastaveni = await _siwc.nastaveniAsistenta();
    final modely = await nacistModely(zruseni: zruseni);
    final model = vybratModel(modely, ulozeny: nastaveni?.model);
    if (model == null) throw const AsistentChyba(AsistentDuvod.bezModelu);
    if (model != nastaveni?.model) {
      await _siwc.ulozitNastaveniAsistenta(model: model, webSearch: 'nevime');
      AsistentLog.udalost('model_zvolen', model: model);
    }
    return model;
  }

  // ─────────────────────────────────────────────────────────── dotaz ──

  /// Jeden dotaz na asistenta. [text] = JEN to, co uživatel napsal (názvy
  /// jídel, porce). [historie] = předchozí tahy (z paměti obrazovky).
  /// [priTextu] dostává průběžný text odpovědi (živá bublina).
  ///
  /// Výsledek: [AsistentOdpoved] s návrhem (→ náhled importu) nebo textem.
  /// Chyba: [AsistentChyba] s důvodem (DK11). ⛔ Nic se neukládá.
  Future<AsistentOdpoved> zeptatSe(
    String text, {
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) =>
      _spustit(
        text,
        historie: historie,
        zruseni: zruseni,
        priTextu: priTextu,
      );

  /// 🔎 U8-3 (16. 10. 2026): dotaz z „+ → Jídlo s AI" — navíc [nazvyKatalogu]
  /// = JEN názvy jídel z katalogu (R5); AI může vrátit shodu
  /// ([AsistentOdpoved.shodaKatalogu], ⛔ neověřenou). [fotka] volitelně
  /// (stejně jako [zeptatSeSFotkou]). ⭐ Samostatná metoda: katalogový
  /// asistent (U5 / U6) volá dál [zeptatSe] / [zeptatSeSFotkou] beze změny.
  Future<AsistentOdpoved> zeptatSeSNazvyKatalogu(
    String text, {
    required List<String> nazvyKatalogu,
    AsistentFotka? fotka,
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) =>
      _spustit(
        text,
        fotka: fotka,
        historie: historie,
        zruseni: zruseni,
        priTextu: priTextu,
        nazvyKatalogu: nazvyKatalogu,
      );

  /// 📸 U6-5: dotaz s fotkou, kterou uživatel sám přiložil (etiketa z obalu
  /// / jídlo na talíři). [text] smí být prázdný ⇒ výchozí dotaz podle
  /// záměru ([vychoziTextFotky]). Fotka jde JEN v tomto tahu (⛔ do historie
  /// ji volající nedává — jen [textTahuSFotkou]). ⛔ Fotka se nikam neukládá.
  Future<AsistentOdpoved> zeptatSeSFotkou(
    String text, {
    required AsistentFotka fotka,
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) =>
      _spustit(
        text,
        fotka: fotka,
        historie: historie,
        zruseni: zruseni,
        priTextu: priTextu,
      );

  Future<AsistentOdpoved> _spustit(
    String text, {
    AsistentFotka? fotka,
    required List<AsistentTah> historie,
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
    List<String> nazvyKatalogu = const <String>[],
  }) async {
    if (_bezi) throw const AsistentChyba(AsistentDuvod.jinyDotazBezi);
    _bezi = true;
    try {
      return await _zeptatSe(
        text,
        fotka: fotka,
        historie: historie,
        zruseni: zruseni ?? ZruseniDotazu(),
        priTextu: priTextu,
        nazvyKatalogu: nazvyKatalogu,
      );
    } on AsistentChyba catch (e) {
      if (e.duvod == AsistentDuvod.limitPlanu) _pozastavenoLimitem = true;
      AsistentLog.udalost(
        'dotaz_chyba',
        status: e.httpStatus,
        kod: e.kod ?? e.duvod.name,
        requestId: e.requestId,
      );
      rethrow;
    } finally {
      _bezi = false;
    }
  }

  Future<AsistentOdpoved> _zeptatSe(
    String text, {
    AsistentFotka? fotka,
    required List<AsistentTah> historie,
    required ZruseniDotazu zruseni,
    void Function(String text)? priTextu,
    List<String> nazvyKatalogu = const <String>[],
  }) async {
    final napsano = text.trim();
    if (napsano.length > AsistentKonstanty.maxDelkaDotazu) {
      throw const AsistentChyba(AsistentDuvod.dlouhyDotaz);
    }
    if (fotka != null) {
      // DK11: špatná fotka ⇒ důvod, ⛔ nic se neodešle (ani limit).
      final vada = zkontrolovatFotku(fotka.bajty);
      if (vada != null) throw AsistentChyba(vada);
    } else if (napsano.isEmpty) {
      throw const AsistentChyba(AsistentDuvod.prazdnyDotaz);
    }
    final dotaz = fotka == null ? napsano : textKFotce(napsano, fotka.zamer);
    if (_pozastavenoLimitem) {
      throw const AsistentChyba(AsistentDuvod.limitPlanu, kod: 'pozastaveno');
    }
    await _limit.zkontrolovat();
    var token = await _token();
    _kontrolaZruseni(zruseni);
    final model = await zvolenyModel(zruseni: zruseni);
    final nastaveni = await _siwc.nastaveniAsistenta();
    var web = nastaveni?.webSearch != 'ne';
    final webPredtim = nastaveni?.webSearch ?? 'nevime';
    var webOdmitnut = nastaveni?.webSearch == 'ne';
    _kontrolaZruseni(zruseni);

    // ⭐ Započítat až těsně před odesláním (počítá se odeslaný dotaz).
    await _limit.zapocitat();

    var obnoveno = false;
    var pokus503 = 0;
    while (true) {
      _kontrolaZruseni(zruseni);
      final telo = sestavitTeloPozadavku(
        model: model,
        textUzivatele: dotaz,
        historie: historie,
        webSearch: web,
        fotka: fotka,
        nazvyKatalogu: nazvyKatalogu,
      );
      try {
        final (stav, req) = await _jedenPozadavek(
          telo,
          token: token,
          zruseni: zruseni,
          priTextu: priTextu,
        );
        final ({AsistentNavrh? navrh, String text, String? shoda}) vystup;
        try {
          vystup = zpracovatVystup(stav);
        } on AsistentChyba catch (e) {
          // Neplatný / prázdný výstup modelu ⇒ chyba s kódem požadavku
          // (⛔ nic k uložení).
          throw AsistentChyba(e.duvod, kod: e.kod, requestId: req);
        }
        if (web && webPredtim != 'ano') {
          await _siwc.ulozitNastaveniAsistenta(webSearch: 'ano');
        }
        AsistentLog.udalost(
          vystup.navrh == null ? 'dotaz_text' : 'dotaz_navrh',
          kod: vystup.navrh == null ? null : 'pocet_${vystup.navrh!.pocetCelkem}',
          requestId: req,
          model: model,
        );
        return AsistentOdpoved(
          model: model,
          navrh: vystup.navrh,
          text: vystup.text,
          webSearchPouzit: stav.webSearchPouzit,
          webSearchNedostupny: webOdmitnut,
          requestId: req,
          shodaKatalogu: vystup.shoda,
        );
      } on _HttpChyba catch (e) {
        AsistentLog.udalost(
          'odpoved_chyba',
          status: e.status,
          kod: e.kod,
          requestId: e.req,
          model: model,
        );
        if (e.status == 401 && !obnoveno) {
          // 1× obnova tokenu a 1 pokus (návrh §2.7).
          obnoveno = true;
          token = await _token(vynutitObnovu: true);
          continue;
        }
        // 📸 U6-5: ChatGPT odmítl fotku (formát / velikost / fotky nejsou
        // u účtu dostupné) ⇒ česká věta, ⛔ neopakovat.
        if (fotka != null && e.status == 400 && _jeChybaFotky(e)) {
          throw _chybaFotky(e);
        }
        if (e.status == 400 &&
            e.kod == 'subscription_sharing_unsupported_capability') {
          if (_jeParamModelu(e.param)) {
            // Model už není dostupný ⇒ zapomenout, příště vybrat znovu.
            _kesModely = null;
            await _siwc.ulozitNastaveniAsistenta(smazatModel: true);
            throw AsistentChyba(
              AsistentDuvod.modelNedostupny,
              kod: e.kod,
              httpStatus: e.status,
              requestId: e.req,
            );
          }
          if (web) {
            // ❔ Přesný `param` pro web search docs neuvádějí ⇒ cokoli,
            // co není model, bereme jako odmítnuté hledání na webu:
            // zapamatovat „ne" a JEDNOU zopakovat bez něj (návrh §2.6).
            web = false;
            webOdmitnut = true;
            await _siwc.ulozitNastaveniAsistenta(webSearch: 'ne');
            AsistentLog.udalost(
              'web_search_odmitnut',
              kod: SiwcLog.bezpecnyKod(e.param) ?? 'bez_param',
              requestId: e.req,
            );
            continue;
          }
        }
        // 📸 U6-5: jiná 400 u dotazu s fotkou (i po opakování bez hledání
        // na webu) ⇒ nejspíš fotka; text bez fotky jde dál beze změny.
        if (fotka != null && e.status == 400 && !_jeParamModelu(e.param)) {
          throw _chybaFotky(e);
        }
        if (e.status == 503 &&
            pokus503 < AsistentKonstanty.cekaniPri503.length) {
          await _pockat(AsistentKonstanty.cekaniPri503[pokus503++], zruseni);
          continue;
        }
        throw _mapovat(e);
      }
    }
  }

  static bool _jeParamModelu(String? param) =>
      param != null && param.toLowerCase().contains('model');

  /// 400 se zmínkou o obrázku v kódu nebo `param` (např. `invalid_image`,
  /// `input[0].content[1].image_url`).
  static bool _jeChybaFotky(_HttpChyba e) {
    final kod = e.kod?.toLowerCase() ?? '';
    final param = e.param?.toLowerCase() ?? '';
    return kod.contains('image') || param.contains('image');
  }

  static AsistentChyba _chybaFotky(_HttpChyba e) => AsistentChyba(
        AsistentDuvod.fotkaNepodporovana,
        kod: e.kod,
        httpStatus: e.status,
        requestId: e.req,
      );

  // ──────────────────────────────────────────────────────── HTTP ──

  /// Jeden `POST /v1/responses` se streamem. Ne-200 ⇒ [_HttpChyba];
  /// chyby streamu ⇒ [AsistentChyba].
  Future<(StavOdpovedi, String?)> _jedenPozadavek(
    Map<String, Object?> telo, {
    required String token,
    required ZruseniDotazu zruseni,
    void Function(String text)? priTextu,
  }) async {
    final konec = DateTime.now().add(_limitOdpovedi);
    final req = http.AbortableRequest(
      'POST',
      Uri.parse(AsistentKonstanty.responsesUrl),
      abortTrigger: zruseni.kdyz,
    )
      ..headers.addAll(<String, String>{
        'Authorization': 'Bearer $token',
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream',
      })
      ..body = jsonEncode(telo);
    final odp = await _odeslat(req, zruseni, konec);
    final requestId = _req(odp.headers);
    if (odp.statusCode != 200) {
      final t = await _precist(odp, zruseni);
      throw _rozebratChybu(odp, t);
    }

    final stav = StavOdpovedi();
    final hotovo = Completer<void>();
    late final StreamSubscription<SseUdalost> sub;
    void skoncit([AsistentChyba? chyba]) {
      if (hotovo.isCompleted) return;
      if (chyba == null) {
        hotovo.complete();
      } else {
        hotovo.completeError(chyba);
      }
      unawaited(sub.cancel());
    }

    sub = parsovatSse(odp.stream).listen(
      (u) {
        if (stav.zpracovat(u, priTextu: priTextu)) skoncit();
      },
      onError: (Object _) => skoncit(
        AsistentChyba(
          zruseni.zruseno ? AsistentDuvod.zruseno : AsistentDuvod.preruseno,
          requestId: requestId,
        ),
      ),
      onDone: skoncit,
      cancelOnError: true,
    );
    final zbyva = konec.difference(DateTime.now());
    final casovac = Timer(
      zbyva.isNegative ? Duration.zero : zbyva,
      () => skoncit(
        AsistentChyba(AsistentDuvod.casovyLimit, requestId: requestId),
      ),
    );
    unawaited(
      zruseni.kdyz.then(
        (_) => skoncit(
          AsistentChyba(AsistentDuvod.zruseno, requestId: requestId),
        ),
      ),
    );
    try {
      await hotovo.future;
    } finally {
      casovac.cancel();
    }

    switch (stav.konec) {
      case KonecStreamu.hotovo:
        return (stav, requestId);
      case KonecStreamu.nedokonceno:
        throw AsistentChyba(
          AsistentDuvod.nedokonceno,
          kod: stav.kodChyby,
          requestId: requestId,
        );
      case KonecStreamu.selhalo:
        throw _mapovat(
          _HttpChyba(
            _statusZKodu(stav.kodChyby),
            kod: stav.kodChyby,
            req: requestId,
          ),
          zeStreamu: true,
        );
      case KonecStreamu.probiha:
        // Stream skončil bez `response.completed` ⇒ nic do náhledu.
        throw AsistentChyba(AsistentDuvod.preruseno, requestId: requestId);
    }
  }

  /// Odeslání s časovým limitem a zrušením (i když klient abort neumí).
  Future<http.StreamedResponse> _odeslat(
    http.BaseRequest req,
    ZruseniDotazu zruseni,
    DateTime konec,
  ) async {
    _kontrolaZruseni(zruseni);
    final zbyva = konec.difference(DateTime.now());
    try {
      return await Future.any(<Future<http.StreamedResponse>>[
        _klient.send(req),
        zruseni.kdyz.then<http.StreamedResponse>(
          (_) => throw const AsistentChyba(AsistentDuvod.zruseno),
        ),
      ]).timeout(zbyva.isNegative ? Duration.zero : zbyva);
    } on AsistentChyba {
      rethrow;
    } on TimeoutException {
      throw const AsistentChyba(AsistentDuvod.casovyLimit);
    } catch (_) {
      // SocketException, ClientException, RequestAbortedException …
      if (zruseni.zruseno) throw const AsistentChyba(AsistentDuvod.zruseno);
      AsistentLog.udalost('sit');
      throw const AsistentChyba(AsistentDuvod.sit);
    }
  }

  /// Tělo ne-streamové odpovědi (chyba / modely). Max 10 s.
  Future<String> _precist(
    http.StreamedResponse odp,
    ZruseniDotazu zruseni,
  ) async {
    try {
      final bajty = await odp.stream
          .toBytes()
          .timeout(const Duration(seconds: 10));
      return utf8.decode(bajty, allowMalformed: true);
    } catch (_) {
      if (zruseni.zruseno) throw const AsistentChyba(AsistentDuvod.zruseno);
      if (odp.statusCode == 200) {
        throw AsistentChyba(AsistentDuvod.sit, requestId: _req(odp.headers));
      }
      return '';
    }
  }

  static String? _req(Map<String, String> h) =>
      SiwcLog.bezpecnyKod(h['x-request-id']);

  /// Chybové tělo OpenAI: `{"error": {"code", "param", …}}` nebo
  /// `{"detail": "…"}` (návrh §2.7). ⛔ Nic z toho do logu kromě kódu.
  static _HttpChyba _rozebratChybu(http.StreamedResponse odp, String telo) {
    String? kod;
    String? param;
    String? detail;
    try {
      final j = jsonDecode(telo);
      if (j is Map) {
        final e = j['error'];
        if (e is Map) {
          final k = e['code'] ?? e['type'];
          if (k is String) kod = k;
          final p = e['param'];
          if (p is String) param = p;
        } else if (e is String) {
          kod = e;
        }
        final d = j['detail'];
        if (d is String) {
          detail = d.length > 300 ? d.substring(0, 300) : d;
        }
      }
    } catch (_) {}
    return _HttpChyba(
      odp.statusCode,
      kod: SiwcLog.bezpecnyKod(kod),
      param: param != null && param.length <= 200 ? param : null,
      detail: detail,
      req: _req(odp.headers),
    );
  }

  /// HTTP status, který odpovídá kódu z `response.failed`.
  static int _statusZKodu(String? kod) => switch (kod) {
        'subscription_sharing_usage_limit_exceeded' => 429,
        'subscription_sharing_user_not_eligible' => 403,
        'subscription_sharing_usage_unavailable' ||
        'subscription_sharing_user_unavailable' =>
          503,
        _ => 0,
      };

  /// Mapa chyb → důvod (návrh §2.7).
  static AsistentChyba _mapovat(_HttpChyba e, {bool zeStreamu = false}) {
    final kod = e.kod;
    AsistentChyba ch(AsistentDuvod d) => AsistentChyba(
          d,
          kod: kod,
          httpStatus: zeStreamu ? null : e.status,
          requestId: e.req,
          detail: d == AsistentDuvod.odmitnuto ? e.detail : null,
        );
    switch (kod) {
      case 'subscription_sharing_usage_limit_exceeded':
        return ch(AsistentDuvod.limitPlanu);
      case 'subscription_sharing_user_not_eligible':
        return ch(AsistentDuvod.nemaNarok);
      case 'subscription_sharing_usage_unavailable':
      case 'subscription_sharing_user_unavailable':
        return ch(AsistentDuvod.nedostupne);
      case 'subscription_sharing_unsupported_capability':
        return ch(
          _jeParamModelu(e.param)
              ? AsistentDuvod.modelNedostupny
              : AsistentDuvod.nepodporovanaFunkce,
        );
      case 'subscription_sharing_invalid_user':
        return ch(AsistentDuvod.prihlaseniNeplati);
      case 'subscription_sharing_route_not_supported':
      case 'invalid_client':
        return ch(AsistentDuvod.chybaNastaveni);
    }
    if (kod != null && kod.startsWith('chatpass_v2_')) {
      return ch(AsistentDuvod.chybaNastaveni);
    }
    if (zeStreamu) return ch(AsistentDuvod.chybaOpenAi);
    return switch (e.status) {
      401 => ch(AsistentDuvod.prihlaseniNeplati),
      403 => ch(AsistentDuvod.odmitnuto),
      429 => ch(AsistentDuvod.limitPlanu),
      503 => ch(AsistentDuvod.nedostupne),
      _ => ch(AsistentDuvod.chybaOpenAi),
    };
  }

  // ─────────────────────────────────────────────────────── pomocné ──

  /// Platný token z [SiwcSluzba]; chyby přihlášení → [AsistentChyba].
  Future<String> _token({bool vynutitObnovu = false}) async {
    try {
      return await _siwc.platnyAccessToken(vynutitObnovu: vynutitObnovu);
    } on SiwcChyba catch (e) {
      final d = switch (e.duvod) {
        SiwcDuvod.neprihlaseno => AsistentDuvod.neprihlaseno,
        SiwcDuvod.chybiOpravneni => AsistentDuvod.chybiOpravneni,
        SiwcDuvod.sit => AsistentDuvod.sit,
        SiwcDuvod.serverOpenAi => AsistentDuvod.nedostupne,
        SiwcDuvod.chybaKonfigurace => AsistentDuvod.chybaNastaveni,
        _ => AsistentDuvod.prihlaseniNeplati,
      };
      throw AsistentChyba(
        d,
        kod: e.kod,
        httpStatus: e.httpStatus,
        siwcDuvod: e.duvod,
      );
    }
  }

  static void _kontrolaZruseni(ZruseniDotazu z) {
    if (z.zruseno) throw const AsistentChyba(AsistentDuvod.zruseno);
  }

  Future<void> _pockat(Duration d, ZruseniDotazu zruseni) async {
    await Future.any(<Future<void>>[_cekej(d), zruseni.kdyz]);
    _kontrolaZruseni(zruseni);
  }
}
