/// ════════════════════════════════════════════════════════════════════════
/// KDY SE „AKTUÁLNÍ GLYKÉMIE" JEŠTĚ SMÍ NAKRESLIT JAKO ČÍSLO
///
/// 🔴 CO SE STALO (10. 9. 2026)
/// Vypadl cloud Dexcom Share. Appka podle preference zdroje spadla na druhý
/// senzor (Libre) — jenže ten neměřil ~14 dní. Na Přehledu proto svítilo
/// velké zelené `4.7 →`, a vedle drobným písmem „Libre API · před 19987 min"
/// a věta „Dexcom nyní neměří — zobrazená hodnota je z druhého senzoru."
///
/// ⭐ Appka NELHALA. Stáří i zdroj napsala.
/// ⚠️ Ale vizuální hierarchie říkala opak: velké číslo se šipkou trendu JE
/// znak čerstvosti. Kdo se na telefon jen mrkne, přečte „mám 4,7".
///
/// ⭐ PRAVIDLO, KTERÉ Z TOHO PLYNE — PLATÍ PRO CELOU TUTO APPKU:
/// U appky pro diabetika 1. typu ⛔ NESTAČÍ, aby obrazovka neříkala nepravdu —
/// ⛔ nesmí se dát PŘEHLÉDNOUT. Poctivá věta drobným písmem vedle velkého
/// zeleného čísla ⛔ NENÍ třetí stav. Třetí stav musí být vidět stejně silně
/// jako ty dva ostatní, jinak neexistuje.
///
/// 🔴 ROZHODNUTÍ MAJITELE (10. 9. 2026), doslova:
///   „hodnotu starší než hodinu bych prostě zrušil — glykémie se mění fakt
///    hodně, takže i hodnota starší 10–30 minut už je fakt neaktuální, podle
///    toho jestli jíš, sedíš, spíš, sportuješ…"
///
/// ⭐ PROČ PRÁVĚ 60 MINUT (a ne 15 nebo 30):
///   • Klinicky se glykémie mění řádově 0,05–0,17 mmol/L/min; za hodinu tedy
///     klidně o 3–10 mmol/L. Po hodině nemá zobrazené číslo s realitou nic
///     společného — je to jiná zóna, ne jiná desetina.
///   • Nižší práh (15 min) už appka MÁ a používá ho jinak: „zešedni a přidej
///     varování" (`DashboardBloc._isDataStale`) a „nenavrhuj dávku"
///     (freshness guard bolus kalkulačky, 15 min). ⛔ Tyhle prahy tenhle
///     soubor NEMĚNÍ a nenahrazuje — 60 min je TVRDŠÍ, poslední zábrana.
///   • 60 min je záměrně velkorysé: běžný výpadek pollingu (Doze, ztráta
///     signálu, restart telefonu) se do hodiny obvykle srovná, takže se
///     prázdný stav neukazuje zbytečně a uživatel si na něj nezvykne
///     jako na šum.
///
/// ⛔⛔ TENHLE SOUBOR JE ČISTĚ ZOBRAZOVACÍ VRSTVA
/// Rozhoduje JEN o tom, jestli se číslo nakreslí. ⛔ NIKDY nesmí ovlivnit:
///   • alarmy (hypo/hyper/signal-loss/watchdog) — ty jdou úplně jinudy, každý
///     poller volá `BackgroundCgmService.checkGlucoseAlarm(..., sourceId:)`
///     sám za sebe a tenhle soubor se v `background_cgm_service.dart`
///     NEIMPORTUJE (stejná dohoda jako u `cgm_source_priority.dart`),
///   • matematiku bolusu / IOB,
///   • ukládání, sync ani graf historie (historii ukazovat SMÍ — u grafu je
///     zjevné, že jde o minulost).
/// ⭐ Kdyby skrytí čísla umlčelo alarm, je to katastrofa. V téhle appce
/// doslova. Proto: žádný alarmový kód sem nesmí sahat.
/// ════════════════════════════════════════════════════════════════════════
library;

/// Nejvyšší stáří, při kterém se „aktuální glykémie" ještě smí nakreslit jako
/// číslo. Nad tímhle prahem ⛔ žádné číslo, ⛔ žádná šipka trendu, ⛔ žádná
/// barva „v pásmu" — jen prázdný stav, který řekne KDY byla poslední hodnota
/// a CO s tím.
///
/// Rozhodl majitel 10. 9. 2026 po reálném incidentu —
/// ⛔ ne návrh vývojáře. ⚠️ Změna tohohle čísla je klinické rozhodnutí, ne
/// úprava UI: neměň ho bez jeho výslovného pokynu.
const Duration kGlucoseDisplayMaxAge = Duration(minutes: 60);

/// Kolik smí být razítko „v budoucnosti", než ho začneme považovat za rozbité.
///
/// ⭐ PROČ VŮBEC: hodnoty ze serveru/cloudu můžou mít razítko o pár minut
/// napřed (rozjeté hodiny telefonu vs. serveru). To je běžný provoz a nemá
/// smysl kvůli tomu schovávat čerstvou hodnotu.
/// ⛔ Cokoli DÁL v budoucnosti ale znamená, že razítku nerozumíme — a podle
/// pravidla tří stavů se s neznámým stářím zachází jako se STARÝM, nikdy jako
/// s „asi je to čerstvé".
const Duration kGlucoseDisplayFutureTolerance = Duration(minutes: 5);

/// Rozhoduje JEN o kreslení čísla „aktuální glykémie" (viz hlavička souboru).
class GlucoseDisplayGate {
  const GlucoseDisplayGate._();

  /// Smí se hodnota s tímhle razítkem nakreslit jako číslo?
  ///
  /// ⭐ FAIL-SAFE: `null` razítko (chybí, nešlo naparsovat) ⇒ `false`.
  /// ⛔ Chybějící údaj nesmí nikdy vypadat jako „v pořádku" — to je přesně ta
  /// past, kvůli které tenhle soubor vznikl.
  static bool isDisplayable(DateTime? timestamp, {DateTime? now}) {
    if (timestamp == null) return false; // fail-safe: neznámé = staré
    final at = now ?? DateTime.now();
    final age = at.difference(timestamp);
    // Razítko divoce v budoucnosti = rozbité hodiny ⇒ chováme se jako ke starému.
    if (age < -kGlucoseDisplayFutureTolerance) return false;
    return age <= kGlucoseDisplayMaxAge;
  }

  /// Stáří hodnoty, nebo `null` když razítko chybí / je nedůvěryhodné
  /// (budoucnost mimo toleranci). `null` = „stáří neznáme", ⛔ ne „nula".
  static Duration? age(DateTime? timestamp, {DateTime? now}) {
    if (timestamp == null) return null;
    final at = now ?? DateTime.now();
    final age = at.difference(timestamp);
    if (age < -kGlucoseDisplayFutureTolerance) return null;
    return age.isNegative ? Duration.zero : age;
  }
}
