import 'package:get_it/get_it.dart';

import 'package:mobile/data/remote/auth_storage.dart';

/// AUD7-001 (audit Codex #7): jediný zdroj pravdy „mám aktivní přihlášenou
/// GlucoBite session?" pro write-guardy CGM pollerů (LLU / Dexcom).
///
/// Zdroj pravdy je PŘÍTOMNOST access tokenu v Keystore-backed secure storage
/// ([AuthStorage]). Po odhlášení / force-logoutu `AuthStorage.clearAll()` token
/// smaže → [hasActiveSession] vrátí `false` → in-flight tick pollera účtu A po
/// přepnutí na účet B tiše NEZAPÍŠE CGM do lokální DB. Token je autoritativní i
/// po cold-startu (secure storage persistuje), takže guard nemá false-negative,
/// který by potlačil legitimní (safety-critical) CGM čtení přihlášeného účtu.
///
/// FAIL-OPEN při neurčitelném stavu: pokud DI ještě/vůbec nemá zaregistrovaný
/// [AuthStorage] (unit testy bez injection) nebo čtení vyhodí neočekávanou
/// výjimku, zápis se NEBLOKUJE — CGM alarmy jsou safety-critical a
/// deterministickou ochranu proti přepnutí účtu zajišťuje navíc zastavení
/// pollerů (stopPolling → `_pollingActive=false`) na logout/switch cestě
/// v `AuthRepositoryImpl`. `getAccessToken()` sám vrací `null` (ne výjimku) i
/// při poškozeném úložišti, takže odhlášení se fail-openem nezamaskuje.
class AccountSession {
  AccountSession._();

  /// `true` = existuje uložený access token (přihlášený účet) → lokální zápis
  /// CGM je povolen. `false` = odhlášeno → poller nesmí nic zapsat.
  static Future<bool> hasActiveSession() async {
    try {
      final getIt = GetIt.instance;
      if (!getIt.isRegistered<AuthStorage>()) {
        return true; // bez DI (test) neblokuj — viz fail-open v docstringu
      }
      final token = await getIt<AuthStorage>().getAccessToken();
      return token != null;
    } catch (_) {
      return true; // neurčitelný stav → neblokuj legitimní CGM zápis
    }
  }
}
