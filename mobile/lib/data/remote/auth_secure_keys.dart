abstract final class AuthSecureKeys {
  static const accessToken = 'access_token';
  static const lastLogin = 'last_login_timestamp';
  static const backgroundRefreshToken = 'background_refresh_token';

  // Legacy plaintext keys; read only for one-time migration, then deleted.
  static const legacyBackgroundAccessToken = 'bg_backend_token';
  static const legacyBackgroundRefreshToken = 'bg_refresh_token';

  /// 🔒 AUD-04 (14. 9. 2026): VŠECHNY klíče v trezoru, které patří PŘIHLÁŠENÍ.
  ///
  /// ⭐⭐ PRAVIDLO, KTERÉ TENHLE SEZNAM DRŽÍ: *úklid po chybě smí sáhnout jen
  /// na to, co jmenuje.* Do 14. 9. tu stálo `deleteAll()` — a protože trezor
  /// sdílí VŠECHNO (šifrovací klíč DB, přihlášení k Dexcomu/LLU, prahy
  /// alarmů, spárování senzoru Libre 3), znamenala „chyba čtení tokenu"
  /// ⛔ **úplný reset aplikace včetně alarmů**.
  ///
  /// ⚠️ Když sem přibude nový auth klíč, patří i do tohohle seznamu.
  /// ⛔ Ale nikdy sem nedávej nic, co není přihlášení k NAŠEMU backendu.
  static const List<String> vsechnyAuthKlice = [
    accessToken,
    lastLogin,
    backgroundRefreshToken,
  ];
}
