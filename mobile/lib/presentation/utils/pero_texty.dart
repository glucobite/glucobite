// 🟡 RUN5-NAL N13 (31. 10. 2026): lidské texty k peru místo technických.
//
// 1) Pero přidané BEZ načtení přes NFC dostane interní ID
//    `manual-<milisekundy>` (`add_pen_wizard_page.dart`). To ID dál slouží
//    jako klíč (připomínky, dávky) ⛔ a nemění se — jen se uživateli
//    neukazuje „manual-1793396292107", ale „přidáno ručně (bez NFC)".
// 2) Nativní sken (`NovoPenPlugin.kt`) vrací kódy `NFC_UNAVAILABLE`
//    (telefon nemá NFC; starší build `INIT_ERROR` + „NFC not available"),
//    `NFC_DISABLED` (NFC je vypnuté) a `INIT_ERROR` (čtečku se nepodařilo
//    spustit). Dřív se ukázala syrová anglická věta „INIT_ERROR: NFC not
//    available" bez rady.
// ⛔ Jen texty. Dávky, výpočet ani alarmy se tu nemění.
import 'package:mobile/l10n/app_localizations.dart';

/// Předpona interního ID pera přidaného bez skenu.
const String kPredponaRucnihoPera = 'manual-';

/// `true` = pero bylo přidané bez načtení přes NFC (ID je jen interní).
bool jeRucniIdPera(String penId) => penId.startsWith(kPredponaRucnihoPera);

/// ID pera pro zobrazení: sériové číslo z NFC beze změny, interní
/// `manual-…` ⇒ lidský popis.
String zobrazitelneIdPera(AppLocalizations l10n, String penId) =>
    jeRucniIdPera(penId) ? l10n.run5PeroBezNfc : penId;

/// Lidský text chyby NFC podle kódu nativního skenu, nebo `null`, když to
/// není chyba dostupnosti NFC (pak platí dosavadní texty volajícího).
///
/// [zprava] = `message` z nativní vrstvy (jen kvůli starším buildům, kde
/// chybějící NFC neslo kód `INIT_ERROR`).
String? textChybyNfcPera(
  AppLocalizations l10n,
  String? kod, {
  String? zprava,
}) =>
    switch (kod) {
      'NFC_UNAVAILABLE' => l10n.run5NfcNedostupne,
      'NFC_DISABLED' => l10n.run5NfcVypnute,
      'INIT_ERROR' => (zprava ?? '').toLowerCase().contains('not available')
          ? l10n.run5NfcNedostupne
          : l10n.run5NfcNespusteno,
      _ => null,
    };
