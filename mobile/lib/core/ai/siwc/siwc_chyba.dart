import 'package:flutter/foundation.dart';

/// 🤖 U5-3/5: PROČ přihlášení k ChatGPT nejde / skončilo (DK11 — nic nesmí
/// zmizet potichu). Obrazovky (U5-7) z toho dělají českou větu přes ARB.
///
/// ⛔ Hodnoty jsou jen kódy — nikdy text odpovědi OpenAI ani token.
enum SiwcDuvod {
  /// Uživatel přihlášení v ChatGPT odmítl (`error=access_denied`).
  zrusenoVChatGpt,

  /// Uživatel pokus zrušil tlačítkem v appce.
  zrusenoVAplikaci,

  /// Za 5 minut se prohlížeč nevrátil.
  casovyLimit,

  /// Nepodařilo se otevřít prohlížeč.
  prohlizecNejde,

  /// Nepodařilo se otevřít místní posluchač (port).
  posluchacNejde,

  /// Callback bez `code`.
  chybiKod,

  /// První registrace: OpenAI nevrátila vlastní `client_id`.
  chybiClientId,

  /// Callback nese jiný `client_id` než uložený.
  jinyClientId,

  /// Callback s jinou chybou od OpenAI (kód v [SiwcChyba.kod]).
  chybaOpenAi,

  /// Výměna kódu za tokeny odmítnuta (např. `invalid_grant`).
  vymenaKoduOdmitnuta,

  /// Bez připojení / časový limit požadavku.
  sit,

  /// OpenAI vrátila 5xx.
  serverOpenAi,

  /// ID token neprošel kontrolou (podpis, vydavatel, příjemce, platnost,
  /// nonce …). Detail v [SiwcChyba.kod].
  neplatnyIdToken,

  /// Přihlásil se jiný účet ChatGPT, než který je uložený.
  jinyUcet,

  /// Relace vypršela / byla odvolána — obnova tokenu skončila terminální
  /// chybou (`refresh_token_reused` …). Je potřeba se přihlásit znovu.
  relaceVyprsela,

  /// `invalid_client` — chyba konfigurace (⛔ ne smyčka OAuth).
  chybaKonfigurace,

  /// Úložiště tokenů v telefonu nejde přečíst (např. po obnově zálohy).
  ulozisteNecitelne,

  /// Uživatel není přihlášený.
  neprihlaseno,

  /// Přihlášený účet nemá oprávnění `chatgpt.tokens.use.direct` ⇒ asistent
  /// ⛔ nesmí čerpat z plánu ChatGPT (DK11: řekneme proč).
  chybiOpravneni,


  /// Odpověď OpenAI nejde přečíst.
  neocekavanaOdpoved,
}

/// Chyba přihlášení. ⭐ `toString` neobsahuje nic tajného — smí do logu.
@immutable
class SiwcChyba implements Exception {
  const SiwcChyba(this.duvod, {this.kod, this.httpStatus});

  final SiwcDuvod duvod;

  /// Bezpečný technický kód (např. `invalid_grant`, `aud`), už prošlý
  /// [SiwcLog.bezpecnyKod]. Může být `null`.
  final String? kod;
  final int? httpStatus;

  @override
  String toString() => 'SiwcChyba(${duvod.name}'
      '${kod == null ? '' : ', kod=$kod'}'
      '${httpStatus == null ? '' : ', http=$httpStatus'})';
}

/// 🔒 Jediné místo, kudy SIWC píše do logu.
///
/// ⛔ Nikdy tokeny, `code`, `code_verifier`, `id_token_hint`, e-mail ani text
/// odpovědi — jen událost, HTTP status a bezpečný kód chyby. Hlídá to test
/// `siwc_redakce_2026_10_12_test.dart`.
abstract final class SiwcLog {
  static void udalost(String udalost, {int? status, String? kod}) {
    debugPrint(
      '[SIWC] $udalost'
      '${status == null ? '' : ' status=$status'}'
      '${kod == null ? '' : ' kod=${bezpecnyKod(kod)}'}',
    );
  }

  /// Kód chyby od OpenAI omezený na bezpečné znaky (`[a-z0-9_.-]`).
  /// ⭐ Kódy OpenAI jsou krátké (`invalid_grant`). Cokoli delšího než 64 znaků
  /// (např. omylem token) se ⛔ nevypíše vůbec — ani jeho kus.
  static String? bezpecnyKod(String? kod) {
    if (kod == null) return null;
    if (kod.length > 64) return 'kod_prilis_dlouhy';
    final cisty = kod.toLowerCase().replaceAll(RegExp(r'[^a-z0-9_.\-]'), '');
    return cisty.isEmpty ? null : cisty;
  }
}
