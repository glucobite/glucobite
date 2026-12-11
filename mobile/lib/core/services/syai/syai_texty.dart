/// 🔌 SYAI (S1, 27. 10. 2026): texty pruhu na Přehledu a notifikací Syai.
///
/// Stejný vzor jako `cgm_bez_senzoru.dart`: pruh (`dashboard_bloc.dart`)
/// i notifikace z pozadí (fáze 2, izolát bez `BuildContext`) berou text
/// z čistých funkcí ⇒ obě místa říkají totéž (DK11) a texty jdou testovat.
/// Texty obrazovek (stránka Syai, průvodce, hub) jsou v l10n dávce
/// `tool/l10n_batches/VLNA-SYAI.json`.
library;

import 'package:mobile/core/services/cgm_bez_senzoru.dart'
    show maNedavnaCgmData;
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_nastaveni.dart';

/// Kde v appce Syai se zapíná sdílení (fakta z dokumentace AndroidAPS).
const String kSyaiCestaSdileni =
    'Profil → Syai Health Ecosystem → Connect Now with AAPS → povolit sdílení';

/// ⭐ Text varování podle rozhodnutí majitele 25. 10. 2026 (doslova smysl:
/// „hele vypadá to, že CGM hodnoty nejsou úplně z aplikace Syai — prověřte").
/// Hodnoty se přitom BEROU dál.
const String kSyaiVarovaniOdesilatel =
    'Vypadá to, že hodnoty CGM nejsou úplně z aplikace Syai — prověřte to '
    'prosím (Menu → Senzor → Syai). Hodnoty se dál zobrazují '
    'a hlídají alarmy.';

/// Nadpis notifikace varování (tělo = [kSyaiVarovaniOdesilatel]).
const String kSyaiVarovaniNadpis = 'Syai: prověřte zdroj hodnot';

/// D-6 (27. 10. 2026): dovětek, když hodnoty CGM odjinud (jiný senzor,
/// server) prokazatelně chodí ⇒ alarmy z nich běží ⇒ pruh je INFORMACE
/// (žlutě, pravidlo U12 / B2), ⛔ poplach.
const String kSyaiDovetekJineHodnotyChodi =
    'Ostatní hodnoty CGM zatím chodí a alarmy se počítají z nich';

/// 🔌 MD-1 (29. 10. 2026, DK11): chodí ČERSTVÉ hodnoty CGM z JINÉHO zdroje
/// než Syai? Jen tehdy smí pruh říct [kSyaiDovetekJineHodnotyChodi].
///
/// Dřív stačila jakákoli hodnota za 30 min — včetně poslední hodnoty
/// samotného Syai ⇒ jen se Syai mezi 15. a 30. min ticha žlutá uklidňující
/// věta, zatímco alarmy z ničeho neběžely (id 41 z pozadí přitom červená).
///
///  • [posledniMereniMs] = nejnovější hodnota, která šla do Přehledu / alarmů
///    (z jakéhokoli zdroje);
///  • [syaiPosledniMs] = čas měření poslední hodnoty Syai
///    (`SyaiKlice.prefPosledniHodnotaTs`); hodnota, která NENÍ novější, je
///    (nejspíš) ta samá ze Syai ⇒ ⛔ důkaz jiného zdroje;
///  • čerstvost = kadence CGM (≤ [SyaiKlice.mlciPo] = 15 min, stejně jako
///    „Syai mlčí" a ztráta signálu), ⛔ 30 min.
/// Nevíme ⇒ `false` (červená, pravdivá věta o Syai). ⛔ Alarmy se nemění.
bool jineHodnotyNezSyaiChodi({
  required int? posledniMereniMs,
  required int? syaiPosledniMs,
  required DateTime ted,
}) {
  if (posledniMereniMs == null || posledniMereniMs <= 0) return false;
  if (syaiPosledniMs != null &&
      syaiPosledniMs > 0 &&
      posledniMereniMs <= syaiPosledniMs) {
    return false;
  }
  return maNedavnaCgmData(
    posledniMereniMs: posledniMereniMs,
    ted: ted,
    okno: SyaiKlice.mlciPo,
  );
}

/// Text pruhu / notifikace pro stav, kdy Syai nedodává hodnoty; `null` =
/// není co hlásit (vypnuto, připojeno, nebo se teprve čeká < 15 min).
///
/// [jineHodnotyChodi] (D-6, jen pruh Přehledu): místo „nemůže z nich
/// GlucoBite hlídat alarmy" řekne, že alarmy jdou z ostatních hodnot.
/// Výchozí `false` = text beze změny (notifikace id 41 z pozadí ⛔ mění).
String? textSyaiNedodava(
  SyaiStavPripojeni stav, {
  bool jineHodnotyChodi = false,
}) {
  final dovetek = jineHodnotyChodi
      ? kSyaiDovetekJineHodnotyChodi
      : 'Dokud hodnoty nepřijdou, nemůže z nich GlucoBite hlídat alarmy';
  switch (stav) {
    case SyaiStavPripojeni.vypnuto:
    case SyaiStavPripojeni.pripojeno:
    case SyaiStavPripojeni.cekamNaPrvniHodnotu:
      return null;
    case SyaiStavPripojeni.nicNeprislo:
      return 'Ze Syai zatím nepřišla žádná hodnota — zkontrolujte, že '
          'aplikace Syai běží, senzor je s ní spojený (Bluetooth) a sdílení '
          'je zapnuté ($kSyaiCestaSdileni). $dovetek';
    case SyaiStavPripojeni.mlci:
      return 'Syai neposílá data déle než 15 minut — otevřete aplikaci Syai '
          'a zkontrolujte spojení se senzorem a sdílení. $dovetek';
  }
}

/// D-6 (27. 10. 2026): je pruh Syai jen INFORMACE (žlutě)? Varování
/// „odesílatel" (hodnoty se berou dál, alarmy běží) a mlčící Syai, když
/// ostatní hodnoty chodí. ⛔ Červeně zůstává jen „alarmy z toho neběží".
bool jeSyaiPruhInformativni(String zprava) =>
    zprava == kSyaiVarovaniOdesilatel ||
    zprava.endsWith(kSyaiDovetekJineHodnotyChodi);
