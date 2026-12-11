/// ⭐ VINT-01 + revize R1 (29. 9. 2026): co udělat po automatickém
/// přihlášení Libre / Dexcomu při STARTU aplikace (`injection.dart`).
///
/// 🪤 Past, kterou tu hlídáme: `UserSettingsService._safeRead` chybu čtení
/// úložiště SPOLKNE a vrátí `null` ⇒ „údaje zmizely" nejde od chyby čtení
/// rozlišit. Samotné `null` proto ⛔ NESMÍ zastavit CGM (poller, zrcadlo
/// `bg_llu_*` pro pozadí) — GlucoBite nesmí falešně zůstat bez glykémií
/// a alarmů. Zahazuje se JEN, když údaje zmizely A ZÁROVEŇ se od začátku
/// auto-loginu změnila generace účtu (každé odhlášení / přepnutí ji zvedá).
/// Ve všech ostatních případech se start chová jako před VINT-01.
library;

/// Stav uložených přihlašovacích údajů CGM po auto-loginu při startu.
enum StavUlozenychUdajuCgm {
  /// Pořád stejné údaje, se kterými se přihlašovalo.
  stejne,

  /// Údaje nejsou (úklid při odhlášení / přepnutí účtu — ⚠️ ALE taky chyba
  /// čtení úložiště, `_safeRead` ji vrací jako `null`).
  zmizely,

  /// Jiné údaje (mezitím ruční připojení) — službu vlastní ono.
  jine,
}

/// Co má start aplikace po auto-loginu udělat.
enum RozhodnutiStartuCgm {
  /// Pokračovat jako dřív: poller spustit, zrcadlo pro pozadí nechat.
  pokracovat,

  /// Zahodit přihlášení v paměti (LLU i zrcadlo `bg_llu_*`), ⛔ poller.
  zahodit,

  /// Nic neměnit (ruční připojení mezitím převzalo službu i poller).
  nechat,
}

/// Stav uložených údajů LibreLinkUp. [email] / [heslo] = co je v úložišti
/// TEĎ (`null` i při chybě čtení), `ocekavany…` = s čím se přihlašovalo.
StavUlozenychUdajuCgm stavUlozenychUdajuLlu({
  required String? email,
  required String? heslo,
  required String ocekavanyEmail,
  required String ocekavaneHeslo,
}) {
  if (email == null || email.isEmpty || heslo == null || heslo.isEmpty) {
    return StavUlozenychUdajuCgm.zmizely;
  }
  return email == ocekavanyEmail && heslo == ocekavaneHeslo
      ? StavUlozenychUdajuCgm.stejne
      : StavUlozenychUdajuCgm.jine;
}

/// Stav uložených údajů Dexcom Share. [pripojen] = příznak „Dexcom připojen"
/// (`false` i při chybě čtení), [uzivatel] = uložené jméno / Account ID.
StavUlozenychUdajuCgm stavUlozenychUdajuDexcom({
  required bool pripojen,
  required String? uzivatel,
  required String ocekavanyUzivatel,
}) {
  if (!pripojen || uzivatel == null || uzivatel.isEmpty) {
    return StavUlozenychUdajuCgm.zmizely;
  }
  return uzivatel == ocekavanyUzivatel
      ? StavUlozenychUdajuCgm.stejne
      : StavUlozenychUdajuCgm.jine;
}

/// ⭐ Rozhodnutí po auto-loginu při startu (R1).
///
/// [ucetSeZmenil] = `!AccountScope.isCurrent(g0)`, kde `g0` se zachytí
/// PŘED `login`.
///  * `zmizely` + změna účtu ⇒ [RozhodnutiStartuCgm.zahodit] (opravdové
///    odhlášení / přepnutí během přihlašování — ⛔ poller pod novým účtem),
///  * `zmizely` BEZ změny účtu ⇒ [RozhodnutiStartuCgm.pokracovat] — může
///    to být jen chyba čtení (`_safeRead` ⇒ `null`); ⛔ falešně bez CGM,
///  * `jine` ⇒ [RozhodnutiStartuCgm.nechat] (údaje se přečetly — ruční
///    připojení mezitím spustilo vlastní poller),
///  * `stejne` ⇒ [RozhodnutiStartuCgm.pokracovat] (i když obnova session
///    téhož účtu generaci zvedla).
RozhodnutiStartuCgm rozhodnoutStartCgm({
  required StavUlozenychUdajuCgm stav,
  required bool ucetSeZmenil,
}) {
  if (stav == StavUlozenychUdajuCgm.jine) return RozhodnutiStartuCgm.nechat;
  if (stav == StavUlozenychUdajuCgm.zmizely && ucetSeZmenil) {
    return RozhodnutiStartuCgm.zahodit;
  }
  return RozhodnutiStartuCgm.pokracovat;
}
