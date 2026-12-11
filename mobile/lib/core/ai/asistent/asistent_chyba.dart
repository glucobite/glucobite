import 'package:flutter/foundation.dart';

import 'package:mobile/core/ai/siwc/siwc_chyba.dart';

/// 🤖 U5-6 (12. 10. 2026): PROČ asistent nic nenavrhl (DK11 — nic nesmí
/// zmizet potichu). U5-7 z toho dělá větu přes ARB (`u5Err…`), návrh U5 §2.7.
///
/// ⛔ Hodnoty jsou jen kódy — nikdy text dotazu, odpověď modelu ani token.
enum AsistentDuvod {
  /// 429 `subscription_sharing_usage_limit_exceeded` (i jako
  /// `response.failed`). „Došel limit, který ChatGPT pro GlucoBite povoluje
  /// … Kdy se obnoví, nevíme." Akce: **Spravovat využití**. Odesílání je
  /// pozastavené do ručního „Zkusit znovu".
  limitPlanu,

  /// 403 `subscription_sharing_user_not_eligible` — účet nemá nárok
  /// (Plus / Pro; firemní účty mohou mít zákaz). Akce: Odhlásit / Spravovat
  /// využití. ⛔ Neopakovat, ⛔ smyčka OAuth.
  nemaNarok,

  /// 503 `subscription_sharing_usage_unavailable` / `_user_unavailable` /
  /// 503 bez kódu (už po 2 automatických opakováních). „Zkuste za chvíli."
  nedostupne,

  /// 400 `subscription_sharing_unsupported_capability` s `param` = model.
  /// Uložený model se zapomene; příště se vybere znovu.
  modelNedostupny,

  /// 400 `subscription_sharing_unsupported_capability` s jiným `param`
  /// (i po opakování bez hledání na webu).
  nepodporovanaFunkce,

  /// 401 i po jedné obnově tokenu — „Přihlášení k ChatGPT už neplatí —
  /// přihlaste se znovu." Detail přihlášení v [AsistentChyba.siwcDuvod].
  prihlaseniNeplati,

  /// Uživatel není přihlášený k ChatGPT.
  neprihlaseno,

  /// Přihlášený účet nemá `chatgpt.tokens.use.direct` (návrh §2.7).
  chybiOpravneni,

  /// 403 `subscription_sharing_route_not_supported`, `chatpass_v2_*`,
  /// `invalid_client` — chyba nastavení aplikace (kód v [AsistentChyba.kod]).
  chybaNastaveni,

  /// 403 bez kódu (`{"detail": …}`) — ChatGPT požadavek odmítl (oblast,
  /// pravidla účtu). Text v [AsistentChyba.detail].
  odmitnuto,

  /// Bez připojení k ChatGPT — nic se neuložilo.
  sit,

  /// Odpověď nepřišla do 120 s.
  casovyLimit,

  /// `response.incomplete` — „Odpověď nebyla dokončena".
  nedokonceno,

  /// Stream skončil bez `response.completed` — „Spojení se přerušilo".
  preruseno,

  /// `response.failed` / událost `error` s jiným kódem, jiné 4xx / 5xx.
  chybaOpenAi,

  /// Model nic nenavrhl ani nenapsal.
  prazdnyVysledek,

  /// Model vrátil data, která nejsou platný katalog formátu v1 (špatný
  /// JSON, chybí `polozky` …). ⛔ Nic se neukáže k uložení.
  neplatnyVystup,

  /// Místní pojistka: `AsistentKonstanty.maxDotazu` dotazů za 24 h.
  /// Kdy zase půjde: [AsistentChyba.dalsiPokusZa].
  mistniLimit,

  /// Uživatel dotaz zastavil.
  zruseno,

  /// `/v1/models` nevrátil žádný použitelný model (`visibility == "list"`).
  bezModelu,

  /// Už běží jiný dotaz (1 najednou).
  jinyDotazBezi,

  /// Prázdný dotaz.
  prazdnyDotaz,

  /// Dotaz delší než 2000 znaků.
  dlouhyDotaz,

  /// 📸 U6-5 / U6-8: obrázek nejde přečíst ani převést na PNG (poškozený,
  /// neznámý formát, HEIC na Androidu bez dekodéru) ⇒ ⛔ neodeslán.
  fotkaFormat,

  /// 📸 U6-5: fotka je i po zmenšení větší než
  /// `AsistentKonstanty.maxBajtuFotky` ⇒ ⛔ neodeslána.
  fotkaVelka,

  /// 📸 U6-5: fotku se nepodařilo načíst (fotoaparát / galerie nedostupné,
  /// chybí povolení).
  fotkaNenactena,

  /// 📸 U6-5: ChatGPT fotku odmítl (400 — formát / velikost / fotky nejsou
  /// u účtu dostupné).
  fotkaNepodporovana,
}

/// Chyba asistenta. ⭐ `toString` neobsahuje nic tajného ani text uživatele.
@immutable
class AsistentChyba implements Exception {
  const AsistentChyba(
    this.duvod, {
    this.kod,
    this.httpStatus,
    this.requestId,
    this.detail,
    this.dalsiPokusZa,
    this.siwcDuvod,
  });

  final AsistentDuvod duvod;

  /// Bezpečný technický kód (prošlý `SiwcLog.bezpecnyKod`).
  final String? kod;
  final int? httpStatus;

  /// `x-request-id` — zobrazit malým písmem „Kód požadavku: …".
  final String? requestId;

  /// Jen u [AsistentDuvod.odmitnuto]: text `detail` od OpenAI (max 300
  /// znaků) k zobrazení. ⛔ Nelogovat.
  final String? detail;

  /// Jen u [AsistentDuvod.mistniLimit]: za jak dlouho půjde další dotaz.
  final Duration? dalsiPokusZa;

  /// Když chyba vznikla v přihlášení (obnova tokenu apod.).
  final SiwcDuvod? siwcDuvod;

  /// Primární akce „Spravovat využití" (návrh §2.7).
  bool get nabidnoutSpravovatVyuziti =>
      duvod == AsistentDuvod.limitPlanu || duvod == AsistentDuvod.nemaNarok;

  /// Akce „Pokračovat s ChatGPT" (přihlásit znovu).
  bool get nabidnoutPrihlaseni =>
      duvod == AsistentDuvod.prihlaseniNeplati ||
      duvod == AsistentDuvod.neprihlaseno ||
      duvod == AsistentDuvod.chybiOpravneni;

  /// Smí uživatel stejný dotaz zkusit znovu tlačítkem?
  bool get lzeZkusitZnovu => switch (duvod) {
        AsistentDuvod.nedostupne ||
        AsistentDuvod.sit ||
        AsistentDuvod.casovyLimit ||
        AsistentDuvod.nedokonceno ||
        AsistentDuvod.preruseno ||
        AsistentDuvod.chybaOpenAi ||
        AsistentDuvod.prazdnyVysledek ||
        AsistentDuvod.neplatnyVystup ||
        AsistentDuvod.zruseno ||
        AsistentDuvod.modelNedostupny ||
        AsistentDuvod.limitPlanu =>
          true,
        _ => false,
      };

  @override
  String toString() => 'AsistentChyba(${duvod.name}'
      '${kod == null ? '' : ', kod=$kod'}'
      '${httpStatus == null ? '' : ', http=$httpStatus'}'
      '${requestId == null ? '' : ', req=$requestId'})';
}
