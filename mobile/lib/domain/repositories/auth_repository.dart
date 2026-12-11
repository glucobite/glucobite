abstract class AuthRepository {
  /// Returns true if user was auto-logged-in (within 7 days, refresh ok).
  Future<bool> tryAutoLogin();

  /// Login with email/password. Throws on failure.
  Future<void> login({required String email, required String password});

  /// Full logout: clear tokens, cookies, notify server.
  Future<void> logout();

  /// AUDIT-FIX 2026-06 #5: Local-only logout (NO network call).
  /// Used by AuthInterceptor when refresh fails — a server call from inside
  /// the interceptor's onError would re-enter the same queued Dio pipeline.
  Future<void> forceLogout();

  /// D-04 (2026-08-31): úklid PO NEVRATNÉM SMAZÁNÍ ÚČTU na serveru.
  ///
  /// Silnější než [forceLogout]: kromě tokenů, cookies a fotek smaže i lokální
  /// zdravotní databázi, sync kurzory a CGM přihlašovací údaje (Libre/Dexcom) —
  /// tj. přesně to, co se dělá při PŘEPNUTÍ účtu. Účet už na serveru
  /// neexistuje, takže nechat cokoli lokálně by znamenalo, že „smazaná" data
  /// zůstanou v telefonu (a pollery by se marně budily na neexistující účet).
  ///
  /// Volá se AŽ po úspěšné odpovědi serveru. Best-effort: dílčí selhání nesmí
  /// zabránit odhlášení.
  Future<void> purgeLocalAccountData();

  /// Whether we currently hold an access token.
  Future<bool> get isAuthenticated;
}
