/// JEDNO MÍSTO, kde se rozhoduje, jestli je HTTP **409 očekávaný provoz**,
/// nebo **porucha**. ⛔ Nikde jinde se o 409 v telemetrii nerozhoduje.
///
/// ⭐⭐ PRAVIDLO, KVŮLI KTERÉMU TENHLE SOUBOR VZNIKL (2026-09-11)
/// ------------------------------------------------------------
/// > **Chybový log je MĚŘIDLO. ⛔ Když do něj teče očekávaný provoz,
/// > přestane měřit.**
///
/// 10. 9. přišel poplach „1× nová chyba — `_TypeError` (nový)". ⛔ Nikdo ho
/// nedohledal: v chybovém logu kolem něj leželo ~40 řádků
/// `DioException.badResponse.409` a ten jediný skutečný záznam v nich
/// **zapadl**. Našel se až o den později cíleným SQL dotazem.
///
/// Dotaz do `app_error_log` za 4 dny ukázal ~42 výskytů 409 **napříč VŠEMI
/// verzemi APK** (1.1.0+3, 1.2.0+4, 1.3.1+6) ⇒ ⛔ není to regrese, je to
/// dlouhodobý stav. A `SyncService._pushWithRetry`
/// (`mobile/lib/data/remote/sync_service.dart`) přitom tentýž 409 **sám
/// vyhodnotí jako úspěch** („duplikát, server už ten řádek má") ⇒ jedna vrstva
/// to bere jako v pořádku, druhá to hlásí jako chybu.
///
/// 🔴🔴 ⛔ NE KAŽDÉ 409 JE NEŠKODNÉ
/// --------------------------------
/// `text_hash_mismatch` u **souhlasů** je taky 409
/// (`backend/services/consent_service.py:174` → `backend/routers/consents.py:150`)
/// — a to je **skutečná porucha**: text souhlasu se rozešel s tím, proti čemu
/// se ověřuje, a uživatel **nemůže udělit souhlas**. Proto:
///
/// ⛔ **ZAKÁZÁNO rozhodovat podle stavového kódu.** Rozhoduje **endpoint**.
///
/// ⚠️ **FAIL-SAFE:** co není jmenovitě na allowlistu, je **chyba**. Nový
/// endpoint tedy mlčky nezmizí z měřidla — musí ho sem někdo dopsat a
/// zdůvodnit.
///
/// ── INVENTURA: co na serveru umí vrátit 409 (stav 2026-09-11) ────────────
///
/// | endpoint                                   | zdroj                                   | verdikt |
/// |--------------------------------------------|-----------------------------------------|---------|
/// | `POST /api/v1/meals/`                      | `services/meal_service.py:110`          | ⭐ OČEKÁVANÉ — duplicitní `key`; server v těle vrací `id` existujícího jídla **právě proto**, aby si ho klient navázal (M255). Sync to dělá a pokračuje. |
/// | `POST /api/v1/consents`                    | `routers/consents.py:150`               | 🔴 PORUCHA — `text_hash_mismatch` / `stale_or_unknown_version`; uživatel nemůže udělit souhlas. ⛔ NIKDY nefiltrovat. |
/// | `POST /api/v1/bolus-calculator/…/confirm`  | `routers/bolus_calculator.py:411`       | 🔴 PORUCHA (klinické) — `expired` / `inputs_changed` / `revalidation_required`. ⛔ NIKDY nefiltrovat. |
/// | `POST /api/v1/garmin/connect`              | `routers/garmin.py:89`                  | ⚠️ PORUCHA stavu — „už je připojeno"; UI si myslí něco jiného než server. Nefiltrujeme. |
/// | `POST /api/v1/meal-categories/`            | `services/meal_category_service.py:50`  | ⚠️ Uživatelská validace (duplicitní jméno). Mobil endpoint dnes jen ČTE (`sync_service.dart:1327` je GET) ⇒ 409 odtud by byl překvapením. Nefiltrujeme. |
/// | `PUT  /api/v1/meal-categories/{id}`        | `services/meal_category_service.py:78`  | ⚠️ Totéž (přejmenování na existující jméno). Nefiltrujeme. |
///
/// 🪤 `POST /api/v1/meal-events/` v tabulce **NENÍ**, ačkoli
/// `_pushWithRetry` pro něj větev na 409 má: endpoint je **idempotentní**
/// (`routers/meal_events.py:43` — duplicitní `idempotency_key` vrátí existující
/// záznam s 201/200, ⛔ ne 409). 409 odtamtud by tedy znamenal, že se kontrakt
/// změnil ⇒ ⭐ schválně ho necháváme jako plnou chybu (fail-safe).
///
/// ── PROČ SE ZÁZNAM ⛔ NEZAHAZUJE ─────────────────────────────────────────
/// „duplicit je najednou 500" je taky informace — jen ⛔ nesmí ležet v cestě
/// skutečným chybám. Očekávaný 409 se proto pořád zapíše, jen **do vlastního
/// kbelíku**: jiný `error_kind` (dohled agreguje `slices.kind`, viz
/// `admin-dashboard/app/alerting.py:742 _error_counts`) a jiný `error_code`
/// (jde do serverového fingerprintu — `backend/services/app_error_service.py:195`).
/// ⇒ Náraz duplicit poplach pořád vyvolá, ale `DioException.badResponse.409`
/// zase začne znamenat „409 odtamtud, odkud ho nečekáme".
library;

/// Rozhodnutí o jednom HTTP 409. ⭐ Konstanty jsou tady, ⛔ ne roztroušené.
class HttpConflictPolicy {
  const HttpConflictPolicy._();

  /// `error_kind` pro OČEKÁVANÝ duplikát. ⭐ Vlastní kbelík v agregaci dohledu.
  ///
  /// ⚠️ Tvar musí projít serverovou normalizací `normalize_error_kind`
  /// (`backend/utils/log_redaction.py:249`, `_RE_KIND_TOKEN =
  /// ^[A-Za-z0-9_][A-Za-z0-9_.\-+/]*$`) **beze změny** — tenhle řetězec ji
  /// splňuje (písmena, tečka, číslice, žádná mezera ani dvojtečka).
  static const String duplicateErrorKind = 'SyncDuplicate.409';

  /// `error_code` pro očekávaný duplikát (místo obecného `http_409`).
  static const String duplicateErrorCode = 'sync_duplicate';

  /// ⚠️ `severity` zůstává **`warning`** — a to je ZÁMĚR, ⛔ ne nedodělek.
  ///
  /// 🪤 PAST: server má **allowlist** `SEVERITIES = {"warning", "error",
  /// "fatal"}` (`backend/services/app_error_service.py:65`) a cokoli mimo něj
  /// `_norm_enum` přepíše na **`"error"`**. Kdybychom tu „pro klid" poslali
  /// `info` nebo `debug`, skončilo by to v DB jako `error` — tedy PŘESNĚ
  /// NAOPAK, než jsme chtěli. `warning` je nejnižší povolený stupeň a HTTP 4xx
  /// ho stejně už dnes dostávají (`ErrorTelemetry.recordHttpError`).
  /// ⇒ Rozlišení nese `error_kind` + `error_code`, ⛔ ne `severity`.
  static const String duplicateSeverity = 'warning';

  /// ⛔⛔ NIKDY očekávané — ani kdyby to někdo omylem dopsal na allowlist.
  /// Kontroluje se JAKO PRVNÍ (viz [isExpectedDuplicate]), takže tenhle seznam
  /// vždy přebije ten druhý. Porovnává se na **prefix cesty**, aby to platilo
  /// i pro podcesty (`/api/v1/consents/{purpose}/revoke`).
  static const Set<String> neverExpectedPrefixes = <String>{
    '/api/v1/consents', // 🔴 text_hash_mismatch = uživatel nemůže dát souhlas
    '/api/v1/bolus-calculator', // 🔴 klinika: expired / inputs_changed
  };

  /// ⭐ Allowlist ENDPOINTŮ (⛔ ne kódů), kde je 409 protokolem očekávaný.
  /// Klíč = HTTP metoda (velkými), hodnota = cesty **bez** koncového lomítka
  /// (normalizuje [normalizePath]). Viz inventura v hlavičce souboru.
  static const Map<String, Set<String>> expectedDuplicateEndpoints =
      <String, Set<String>>{
    'POST': <String>{
      // `services/meal_service.py:110` — duplicitní `key`; tělo nese `id`
      // existujícího jídla a `SyncService._pushLocalOnlyMeals` ho navazuje
      // (`sync_service.dart:858`). Pro appku je to úspěšný konec cesty.
      '/api/v1/meals',
    },
  };

  /// Cesta → porovnatelný tvar: bez query/fragmentu, bez hostitele, malými
  /// písmeny, bez koncového lomítka.
  ///
  /// ⚠️ `err.requestOptions.path` je obvykle relativní (`/api/v1/meals/`), ale
  /// při absolutní URL by tam byl celý `https://…` — proto ten `Uri` krok.
  static String normalizePath(String? raw) {
    var p = (raw ?? '').trim();
    if (p.isEmpty) return '';
    final q = p.indexOf('?');
    if (q >= 0) p = p.substring(0, q);
    final h = p.indexOf('#');
    if (h >= 0) p = p.substring(0, h);
    if (p.contains('://')) {
      final uri = Uri.tryParse(p);
      if (uri != null) p = uri.path;
    }
    p = p.toLowerCase();
    if (!p.startsWith('/')) p = '/$p';
    while (p.length > 1 && p.endsWith('/')) {
      p = p.substring(0, p.length - 1);
    }
    return p;
  }

  /// ⭐ Je tohle 409 očekávaný duplikát? ⛔ Ve všech ostatních případech `false`
  /// (fail-safe: neurčíš ⇒ chovej se jako k chybě).
  ///
  /// Pořadí je závazné:
  ///   1. ⛔ není to 409 ⇒ `false` (o jiných kódech tahle třída nerozhoduje),
  ///   2. ⛔ [neverExpectedPrefixes] ⇒ `false` (souhlasy a bolus VŽDY plná chyba),
  ///   3. ⭐ jmenovitý allowlist metoda+cesta ⇒ `true`,
  ///   4. ⛔ cokoli jiného ⇒ `false`.
  static bool isExpectedDuplicate({
    required int? statusCode,
    required String? method,
    required String? path,
  }) {
    if (statusCode != 409) return false;

    final normalized = normalizePath(path);
    if (normalized.isEmpty) return false; // neznámá cesta ⇒ fail-safe

    for (final prefix in neverExpectedPrefixes) {
      if (normalized == prefix || normalized.startsWith('$prefix/')) {
        return false;
      }
    }

    final allowed =
        expectedDuplicateEndpoints[(method ?? '').trim().toUpperCase()];
    if (allowed == null) return false;
    return allowed.contains(normalized);
  }
}
