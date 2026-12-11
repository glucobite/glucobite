// ════════════════════════════════════════════════════════════════════════
// ⭐ B8-CGM (vlna B8, nález 1 — VM29-02; rozhodnutí majitele 1. 10. 2026:
// O-B8-1 A, O-B8-2 A) — „epocha relace" CGM služby (Dexcom Share,
// LibreLinkUp).
//
// Problém: rozběhnuté přihlášení k CGM cloudu (auto re-login pollera, start
// aplikace) odpoví až PO explicitní akci nad relací — přepnutí účtu
// (`clearCredentials`), novém připojení (`connect`) nebo odpojení. Jeho
// odpověď pak přepsala relaci nového člověka ⇒ Dexcom: glykémie A se
// ukládala pod účet B a šla do jeho alarmů (do restartu aplikace); Libre:
// token, hlavičky a zrcadlo pro pozadí A ⇒ výpadek CGM u B.
//
// Řešení: čítač služby, který mění JEN explicitní akce nad relací.
// Přihlášení si hodnotu zachytí PŘED prvním `await` a před každým zápisem
// ověří, že pořád platí. Neplatí ⇒ výsledek [VysledekPrihlaseniCgm.zahozeno]:
// nic se nezapíše a ⛔ NENÍ to chyba (bez `lastError`, bez odkladu nového
// pokusu, bez červeného banneru).
//
// 🪤 Proč ne generace účtu (`AccountScope`): ta se smí legitimně zvednout
// i pro TÝŽ účet (`account_id_changed`, odhlášení a přihlášení téhož účtu,
// #190 ⇒ údaje CGM zůstávají). Kontrola generace by zahodila SPRÁVNOU
// relaci ⇒ CGM bez dat pro správného člověka (past R1). ⛔ Proto se epocha
// nemění ani ve `stopPolling()`.
// ════════════════════════════════════════════════════════════════════════

/// Výsledek přihlášení k CGM cloudu (interní tři stavy místo `bool`).
enum VysledekPrihlaseniCgm {
  /// Přihlášeno, relace zapsaná.
  ok,

  /// Přihlášení selhalo (údaje, síť, odpověď) — jako dřív `false`.
  selhalo,

  /// Odpověď přišla po explicitní akci nad relací ⇒ zahozeno bez
  /// vedlejších účinků. ⛔ Není to selhání.
  zahozeno,
}

/// Lokální „epocha relace" jedné CGM služby.
class EpochaRelaceCgm {
  int _hodnota = 0;

  /// Aktuální hodnota (zachytit PŘED prvním `await`).
  int get hodnota => _hodnota;

  /// Začne novou epochu ⇒ všechno rozběhnuté se zahodí. Vrací novou hodnotu.
  int nova() => ++_hodnota;

  /// `true` = od zachycení [zachycena] žádná explicitní akce nad relací.
  bool plati(int zachycena) => zachycena == _hodnota;
}
