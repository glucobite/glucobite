class ApiConstants {
  ApiConstants._();

  // ⭐ Vlna „Tvůj server" (27. 10. 2026, VV-B1/B2, Q1): adresa serveru tu
  // UŽ NENÍ. Jediný zdroj pravdy = `lib/core/config/server_config.dart`
  // (uložená adresa → výchozí z buildu `--dart-define-from-file=
  // glucobite.config.json` → jinak „appka neví" DK11). Doména majitele
  // žije jen v konfiguraci mimo git (F1a). Tady zůstávají jen CESTY.
  static const String loginPath = '/api/v1/auth/login';
  // K3 severka: self-service registrace. Neenumerující — server vrací 202 pro
  // nový i existující e-mail, BEZ tokenu (žádný auto-login). Endpoint je za
  // serverovým flagem (ENABLE_REGISTRATION) → dokud OFF, vrací 404.
  static const String registerPath = '/api/v1/auth/register';
  static const String refreshPath = '/api/v1/auth/refresh';
  static const String logoutPath = '/api/v1/auth/logout';
  static const String mePath = '/api/v1/auth/me';
  // ⭐ R3-9 (3. 11. 2026): přihlášený uživatel si znovu pošle odkaz k ověření
  // e-mailu (backend `routers/auth.py` `resend_verification`).
  static const String resendVerificationPath =
      '/api/v1/auth/resend-verification';
  static const String mealEventsPath = '/api/v1/meal-events/';
  static const String mealsPath = '/api/v1/meals/';
  static const String mealCategoriesPath = '/api/v1/meal-categories/';
  static const String glucoseReadingsPath = '/api/v1/glucose/readings/';
  static const String insulinDosesPath = '/api/v1/insulin/doses/';
  // M1 fix (audit 2026-07): syncPushPath ('/api/v1/sync/push/') ODSTRANĚN —
  // byl mrtvý (mobil používá přímé per-entity endpointy). Byl to přesně ten
  // osiřelý legacy kontrakt, kvůli kterému vznikl is_prime bug (oprava v jedné
  // větvi, mobil volal druhou). Direct endpointy jsou jediná sync cesta.
  static const String syncPullPath = '/api/v1/sync/pull/';
  // GB-012 (S1): change-feed pull v2 — cursor-based, INCLUDES tombstones,
  // per-stream ordered by change-time (updated_at, id). Guarantees
  // "new phone + login = same data" for glucose/insulin/meal_events. No
  // trailing slash (backend router.get("/pull/v2")).
  static const String syncPullV2Path = '/api/v1/sync/pull/v2';
  static const String requestResetPath = '/api/v1/auth/request-reset';
  static const String resetPasswordPath = '/api/v1/auth/reset-password';
  // U4/D1 (2026-07): změna hesla přihlášeného uživatele (account obrazovka).
  static const String changePasswordPath = '/api/v1/auth/change-password';
  static const String crashReportPath = '/api/v1/crash-report';

  // Diagnostická telemetrie chyb (2026-08). Dávkový ingest — vyžaduje souhlas
  // `analytics_diagnostics` (bez něj server vrací 403 a NIC neuloží).
  // POZOR: bez koncového lomítka (router.app_errors má @post("")).
  static const String appErrorsPath = '/api/v1/app-errors';

  // ⭐ PROVOZNÍ TEP sledování na pozadí (2026-08-31). Jediná cesta, jak se
  // server dozví, že uživateli přestaly fungovat noční hypo alarmy.
  // ⛔ Neposílá ŽÁDNÁ zdravotní data — jen časy, příznaky a počty; server
  // kontrakt odmítá cokoli navíc (`extra="forbid"`).
  // POZOR: bez koncového lomítka (router.monitor_heartbeat má @post("")).
  static const String monitorHeartbeatPath = '/api/v1/monitor-heartbeat';

  // Dexcom Share (2026-07) — mobil provisní i serverovou 24/7 zálohu.
  // POZOR: bez koncového lomítka (router.dexcom má @post("/connect")).
  static const String dexcomConnectPath = '/api/v1/dexcom/connect';
  static const String dexcomDisconnectPath = '/api/v1/dexcom/disconnect';
  static const String dexcomStatusPath = '/api/v1/dexcom/status';

  // LibreLinkUp (2026-07) — jedno přihlášení v appce provisní i serverovou
  // 24/7 zálohu (mirror Dexcom). POZOR: bez koncového lomítka (router.libre
  // má @post("/connect")).
  static const String libreConnectPath = '/api/v1/libre/connect';
  static const String libreDisconnectPath = '/api/v1/libre/disconnect';
  static const String libreStatusPath = '/api/v1/libre/status';

  static const Duration connectTimeout = Duration(seconds: 15);
  static const Duration receiveTimeout = Duration(seconds: 15);
}
