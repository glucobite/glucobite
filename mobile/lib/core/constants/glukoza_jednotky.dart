/// 🩸 JEDINÁ konstanta převodu glykémie mg/dL ↔ mmol/L v celém mobilu.
///
/// ⭐ Rozhodnutí majitele 27. 10. 2026 (doslova): *„ok sjednot to na jednu
/// konstantu"* + volba **„18,0 (Doporučeno)"**. Dřív appka převáděla dvěma
/// čísly — Dexcom, nastavení a část Libre BLE dělily 18,0, LibreLinkUp, Syai,
/// zbytek Libre BLE a nativní NFC 18,0182 ⇒ táž glykémie (např. 72 mg/dL) byla
/// podle zdroje 4,00 nebo 3,996 mmol/L.
///
/// ⛔ Nikde jinde v `lib/` nepsat vlastní 18,0 / 18,0182 — importovat tuhle
/// konstantu (hlídá test `jedna_konstanta_prevodu_glykemie_2026_10_27_test`).
/// Nativní Kotlin (`MainActivity.kt`, NFC) má stejnou hodnotu v konstantě
/// `MGDL_NA_MMOL` (tentýž test ji porovnává).
library;

/// mg/dL na 1 mmol/L: `mmol = mg/dL / kMgdlNaMmol`, `mg/dL = mmol * kMgdlNaMmol`.
const double kMgdlNaMmol = 18.0;
