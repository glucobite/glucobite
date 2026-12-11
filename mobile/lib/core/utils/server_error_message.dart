// E8 / UI-SAVE (2026-08): jedno místo, které z chyby volání API udělá větu,
// jaká se smí ukázat uživateli.
//
// PROČ: backend má od INCIDENT-PORTION #5 pro KAŽDOU validační chybu českou
// akční hlášku (`utils/validation_messages.py`) a posílá ji v těle odpovědi
// jako `message`. Mobil ji ale zahazoval a lepil do UI `'$e'`, tedy
// „DioException [bad response]: This exception was thrown because the response
// has a status code of 422…". Uživatel z toho nepozná, co má opravit — a když
// hlášku přehlédne, myslí si, že se hodnota uložila.
//
// Pořadí čtení odpovídá tvaru odpovědí backendu:
//   422 → {"error": …, "message": "<česky>", "field", "constraint", "limit"}
//   HTTPException → {"error": "<kód nebo text>", "message": "<česky>"}
//   FastAPI default → {"detail": "…"} nebo {"detail": [{"msg": …}]}
import 'package:dio/dio.dart';

/// Vytáhne lidsky čitelnou hlášku z těla CHYBOVÉ odpovědi.
///
/// `data` NEMUSÍ být mapa: Dio podle content-type (a podle toho, jestli se
/// JSON vůbec podařilo naparsovat) vrací i `String`, `List` nebo `null` —
/// slepé `data['message']` by v takovém případě spadlo a chybu překrylo jinou
/// chybou. Typ proto kontrolujeme na každém kroku.
String? serverMessageFrom(dynamic data) {
  String? pick(dynamic value) {
    if (value is String && value.trim().isNotEmpty) return value.trim();
    return null;
  }

  // Tělo jako holý řetězec: chodí jen z okrajových případů (proxy, starší
  // endpoint). HTML chybovou stránku od nginxu ani dlouhý dump uživateli
  // NEUKAZUJEME — z toho by měl větší zmatek než z obecné hlášky.
  if (data is String) {
    final text = pick(data);
    if (text == null) return null;
    final looksLikeHtml = text.startsWith('<') || text.contains('</');
    if (looksLikeHtml || text.length > 200) return null;
    return text;
  }
  if (data is! Map) return null;

  final direct = pick(data['message']);
  if (direct != null) return direct;

  final dynamic detail = data['detail'];
  final detailText = pick(detail);
  if (detailText != null) return detailText;
  if (detail is Map) {
    final nested = pick(detail['message']) ?? pick(detail['reason']);
    if (nested != null) return nested;
  }
  if (detail is List && detail.isNotEmpty) {
    final first = detail.first;
    if (first is Map) {
      final msg = pick(first['msg']) ?? pick(first['message']);
      if (msg != null) return msg;
    }
  }

  // `error` bývá strojový kód (VALIDATION_ERROR) — ber ho až jako poslední a
  // jen když vypadá jako věta, ne jako KONSTANTA_S_PODTRŽÍTKY.
  final err = pick(data['error']);
  if (err != null && err.contains(' ')) return err;

  return null;
}

/// ⚖️ Je tahle chyba „chybí souhlas"? ⇒ Vrátí **klíč účelu**, jinak `null`.
///
/// Backend posílá `403` s detailem `consent_required:<účel>`
/// (`utils/consent_gate.py`, `utils/diagnostics_consent.py`).
///
/// ⭐ Hledá se **v obou tvarech**, které backend používá: `detail` jako holý
/// řetězec (FastAPI `HTTPException`) i jako `message`/`error` v mapě.
/// ⛔ Jedno čtení by druhý tvar minulo — a minulo by ho **tiše**.
String? consentRequiredPurpose(Object error) {
  if (error is! DioException) return null;
  if (error.response?.statusCode != 403) return null;

  String? zKandidata(dynamic value) {
    if (value is! String) return null;
    final text = value.trim();
    const prefix = 'consent_required:';
    if (!text.startsWith(prefix)) return null;
    final ucel = text.substring(prefix.length).trim();
    return ucel.isEmpty ? null : ucel;
  }

  final data = error.response?.data;
  final primy = zKandidata(data);
  if (primy != null) return primy;
  if (data is! Map) return null;
  for (final klic in const ['detail', 'message', 'error']) {
    final nalez = zKandidata(data[klic]);
    if (nalez != null) return nalez;
  }
  final dynamic detail = data['detail'];
  if (detail is Map) {
    for (final klic in const ['code', 'message', 'error']) {
      final nalez = zKandidata(detail[klic]);
      if (nalez != null) return nalez;
    }
  }
  return null;
}

/// ⚖️ Věta pro člověka, když mu funkci zamkl chybějící souhlas.
///
/// 🔴 Musí splnit tři věci najednou: říct **proč** to nejde, **co** to
/// odemkne a **kam jít**. ⛔ Bez třetí části je to jen konstatování.
String popisChybejicihoSouhlasu(String purpose) {
  const nazvy = <String, String>{
    'care_analytics': 'Analýza dat pro vaši péči',
    'model_training': 'Trénink modelu',
    'labs_docs_processing': 'Zpracování výsledků a dokumentů',
    'third_party_integrations': 'Propojení s dalšími službami',
    'crash_reports': 'Hlášení chyb a pádů',
    'analytics_diagnostics': 'Automatické hlášení technických chyb',
  };
  // ❔ Neznámý účel (novější server) ⇒ ⛔ nevymýšlíme název, ⭐ ale cesta
  // k nápravě je stejná, takže ji řekneme i tak.
  final nazev = nazvy[purpose];
  if (nazev == null) {
    return 'Tahle funkce potřebuje váš souhlas, který zatím není udělený. '
        'Zapnout ho můžete v Nastavení → Souhlasy a soukromí dat.';
  }
  return 'Tahle funkce potřebuje souhlas „$nazev", který zatím nemáte '
      'udělený. Zapnout ho můžete v Nastavení → Souhlasy a soukromí dat — '
      'tam je i popis, co přesně umožní.';
}

/// 🔴🔴 Tělo chybové odpovědi — ⭐ AŤ JE ZABALENÉ JAKKOLI.
///
/// ## Proč to není prosté `data['detail']`
///
/// Router vyhazuje `HTTPException(detail={"code": …})`, ⛔ jenže backend má
/// **globální obslužnou rutinu** (`backend/main.py:610-621`), která každou
/// `HTTPException` přebalí na `{"error": <detail>, "status_code": …}`.
/// ⇒ Na telefon dorazí `{"error": {…}}` a klíč `detail` tam ⛔ **není**.
/// Přesně tohle stálo 15. 9. 2026 celý den (viz `odvolani_s_potvrzenim.dart`).
///
/// ⭐ Rozhoduje přítomnost `code`, ⛔ ne jméno obalu.
/// ⚠️ Tohle je **jediné** místo v appce, kde se tělo 409 rozbaluje —
/// `odvolani_s_potvrzenim.telo409` sem ⭐ jen deleguje.
/// ⭐⭐ *Dvě různá čtení téhož těla se dřív nebo později rozejdou.*
Map<dynamic, dynamic>? konfliktniTelo(DioException e) {
  final data = e.response?.data;
  if (data is! Map) return null;
  for (final kandidat in <dynamic>[
    data['error'], // ⭐ dnešní skutečnost (main.py přebaluje)
    data['detail'], // ⚠️ holá FastAPI odpověď, kdyby rutina zmizela
    data, // ⛔ kdyby někdo přestal balit úplně
  ]) {
    if (kandidat is Map && kandidat['code'] is String) return kandidat;
  }
  return null;
}

/// ⚖️🔴 Věta k **409 od souhlasů** — ⭐ rozhodnutí majitele 18. 9. 2026, bod 10.
///
/// 🔴 PROČ TO NESTAČÍ NECHAT NA OBECNÉ VĚTVI NÍŽ:
///
/// * `consent_text_missing` chodí jako **mapa** (`{"code", "purpose",
///   "duvod", "zprava"}`). `serverMessageFrom` hledá `message`/`detail`,
///   ⛔ ne `zprava` ⇒ větu ze serveru **minul** a uživatel dostal obecné
///   *„Záznam se mezitím změnil jinde"*. ⛔ To ⛔ není pravda: souhlas se
///   ⛔ neuložil, protože pro účel ⛔ **neexistuje znění**.
/// * `consent_version_invalid:…` chodí jako **holý řetězec**. 🪤 A ten by
///   `serverMessageFrom` vzal jako „hlášku ze serveru" ⇒ uživateli by se
///   ukázalo doslova `consent_version_invalid:text_hash_mismatch:…`.
///   ⭐⭐ *Obecné čtení hlášky musí stát AŽ ZA vším, co má vlastní význam.*
///   (Táž past jako u `consent_required:` — viz [describeApiError].)
///
/// ⛔ `revoke_stops_data_collection` se tu ZÁMĚRNĚ neřeší: ten má vlastní
/// **dialog** (`odvolani_s_potvrzenim.dart`) a jeho `zprava` končí návodem
/// `{"potvrzuji_vypnuti_sberu": true}` — ⛔ strojový text do hlášky nepatří.
///
/// Vrací `null`, když to není 409 od souhlasů.
String? popisKonfliktuSouhlasu(Object error) {
  if (error is! DioException) return null;
  if (error.response?.statusCode != 409) return null;

  final telo = konfliktniTelo(error);
  if (telo != null && telo['code'] == 'consent_text_missing') {
    // ⭐ VĚTA ZE SERVERU, doslova. Appka si ji ⛔ nevymýšlí — server jako
    // jediný ví, PROČ se souhlas neuložil.
    final zprava = telo['zprava'];
    if (zprava is String && zprava.trim().isNotEmpty) return zprava.trim();
    // ❔ Starší server kód pošle bez věty ⇒ ⭐ řekneme aspoň pravdu o stavu.
    return 'Pro tenhle účel zatím nemáme znění souhlasu, takže ho aplikace '
        'nesmí uložit — souhlas s textem, který jste neviděli, by nebyl '
        'platný. Zkuste to prosím později.';
  }

  // `ConsentVerificationError` → `detail` je ŘETĚZEC
  // `consent_version_invalid:<duvod>:<ucel>` (`routers/consents.py:341`).
  // ⭐ Hledá se ve všech obalech, ⛔ ne jen v jednom.
  final data = error.response?.data;
  final kandidati = <dynamic>[
    data,
    if (data is Map) data['error'],
    if (data is Map) data['detail'],
  ];
  for (final kandidat in kandidati) {
    if (kandidat is! String) continue;
    final text = kandidat.trim();
    if (!text.startsWith('consent_version_invalid')) continue;
    if (text.contains('text_hash_mismatch')) {
      return 'Znění souhlasu se na serveru mezitím změnilo, takže souhlas '
          'nejde uložit k textu, který právě vidíte. Načtěte prosím '
          'obrazovku znovu a přečtěte si nové znění.';
    }
    if (text.contains('stale_or_unknown_version')) {
      return 'Aplikace nabízí starší verzi znění souhlasu, než jakou má '
          'server. Načtěte prosím obrazovku znovu — souhlas se ukládá jen '
          'k tomu textu, který jste opravdu viděli.';
    }
    // ❔ Neznámý důvod (novější server) ⇒ ⛔ nevymýšlíme si ho, ⭐ ale
    // řekneme, co se stalo a co s tím.
    return 'Souhlas se nepodařilo uložit: znění na serveru se rozešlo '
        's tím, které vidíte v aplikaci. Načtěte prosím obrazovku znovu.';
  }
  return null;
}

/// Česká hláška pro uživatele k libovolné chybě z API.
///
/// [fallback] = co říct, když ze serveru nic použitelného nepřišlo (např.
/// „Údaje se nepodařilo uložit."). Text NIKDY nesmí tvrdit, že se uložilo.
String describeApiError(Object error, {required String fallback}) {
  if (error is! DioException) return fallback;

  // ⚖️ 19. 9. 2026 — 🔴 TOHLE MUSÍ BÝT ÚPLNĚ PRVNÍ.
  //
  // 🪤 PAST, DO KTERÉ JSEM SÁM SPADL: nejdřív jsem kontrolu souhlasu dal
  // dolů, k ostatním stavovým kódům. ⛔ Jenže `serverMessageFrom` níž vezme
  // `detail` jako „hlášku ze serveru" — a `detail` je tady doslova
  // **`consent_required:care_analytics`**. ⇒ Uživatel by místo věty dostal
  // **strojový řetězec**. Odhalil to až test, ⛔ ne čtení kódu.
  //
  // ⭐⭐ *Obecné čtení hlášky musí stát AŽ ZA všemi případy, které mají
  // vlastní význam — jinak jim ten význam sebere.*
  final ucelSouhlasu = consentRequiredPurpose(error);
  if (ucelSouhlasu != null) {
    return popisChybejicihoSouhlasu(ucelSouhlasu);
  }

  // ⚖️ 22. 9. 2026 — ⭐ A ZE STEJNÉHO DŮVODU I 409 OD SOUHLASŮ.
  // 🪤 `consent_version_invalid:…` je holý řetězec v `detail` ⇒ obecné
  // čtení níž by ho uživateli ukázalo **doslova**. Viz
  // [popisKonfliktuSouhlasu].
  final konfliktSouhlasu = popisKonfliktuSouhlasu(error);
  if (konfliktSouhlasu != null) return konfliktSouhlasu;

  final serverText = serverMessageFrom(error.response?.data);
  if (serverText != null) return serverText;

  switch (error.type) {
    case DioExceptionType.connectionTimeout:
    case DioExceptionType.sendTimeout:
    case DioExceptionType.receiveTimeout:
      return 'Server neodpověděl včas. Zkuste to prosím znovu.';
    case DioExceptionType.connectionError:
      return 'Nejste připojeni k serveru. Zkontrolujte internet a zkuste to '
          'znovu.';
    case DioExceptionType.cancel:
      return 'Požadavek byl zrušen.';
    case DioExceptionType.badCertificate:
      return 'Nepodařilo se ověřit zabezpečené spojení se serverem.';
    case DioExceptionType.badResponse:
    case DioExceptionType.unknown:
      break;
  }

  final code = error.response?.statusCode;
  if (code == null) return fallback;
  // ⚖️ Chybějící souhlas se řeší NAHOŘE, ⛔ ne tady — jinak by ho
  // `serverMessageFrom` přebil strojovým řetězcem. Viz komentář výš.
  if (code == 401 || code == 403) {
    return 'Přihlášení vypršelo. Přihlaste se prosím znovu.';
  }
  if (code == 404) {
    return 'Server tenhle záznam nenašel.';
  }
  if (code == 409) {
    return 'Záznam se mezitím změnil jinde. Načtěte ho znovu a zkuste to '
        'zase.';
  }
  if (code == 413) {
    return 'Data jsou příliš velká — server je odmítl.';
  }
  if (code == 422 || code == 400) {
    // 422 bez `message` = starší endpoint; aspoň řekni, že jde o hodnotu.
    return 'Server hodnotu odmítl jako neplatnou. Zkontrolujte prosím '
        'vyplněná čísla.';
  }
  if (code == 429) {
    return 'Příliš mnoho požadavků. Zkuste to prosím za chvíli.';
  }
  if (code >= 500) {
    return 'Server má potíže (chyba $code). Zkuste to prosím za chvíli.';
  }
  return fallback;
}

/// 🐞 TP-7 (zkouška Tailscale 24. 11. 2026): server VŮBEC neodpověděl —
/// nedostupný (vypnutá VPN / Tailscale, výpadek sítě, špatná adresa), vypršel
/// čas spojení nebo čtení. Pak ⛔ věta „zkontrolujte údaje" (server heslo
/// nikdy neviděl) ⇒ volající ukáže větu o nedostupném serveru.
/// Odpověď serveru (i 4xx / 5xx) ⇒ `false` (rozhoduje její obsah).
bool serverNeodpovedel(DioException e) {
  if (e.response != null) return false;
  switch (e.type) {
    case DioExceptionType.connectionError:
    case DioExceptionType.connectionTimeout:
    case DioExceptionType.receiveTimeout:
    case DioExceptionType.sendTimeout:
      return true;
    case DioExceptionType.unknown:
      // Starší Dio / jiné platformy hlásí odmítnuté spojení jako `unknown`
      // s chybou socketu — bez odpovědi serveru je to taky nedostupnost.
      return e.error != null;
    case DioExceptionType.badCertificate:
    case DioExceptionType.badResponse:
    case DioExceptionType.cancel:
      return false;
  }
}
