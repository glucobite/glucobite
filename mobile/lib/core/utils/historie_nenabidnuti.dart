import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// ⭐ U2-1 C (7. 10. 2026): PROČ se dávka „Z historie" nenabízí (DK11 —
/// „návrh / nevíme proč / vědomě nenabízíme proč", nikdy prázdno).
///
/// Vrací řádky textu pro kartu návrhu, nebo `null`, když se historie
/// nabízí (započteno ≥ práh) nebo když návrh skončil dřív z jiného důvodu
/// (ten vysvětluje zpráva návrhu). ⛔ Nic nepočítá — jen skládá čísla, která
/// poslal server (`historie_nabidka`); práh ani pravidla úspěchu nemění.
///
/// [mealId] = serverové id jídla, se kterým se volal `/suggest` (0 = jídlo
/// na serveru zatím není). [zapocteno] = kolik podání návrh započítal
/// (`midi_suggestion.count` / `midi_count`) — použije se jen u staršího
/// serveru bez pole. [poslano] = klíč `historie_nabidka` v odpovědi byl.
List<String>? duvodyNenabidnutiHistorie({
  required AppLocalizations l,
  required int mealId,
  required int zapocteno,
  required bool poslano,
  HistorieNabidka? h,
}) {
  if (mealId <= 0 || (h?.mealIdChybi ?? false)) {
    return [l.historieDuvodBezMealId];
  }
  if (h == null) {
    // Starší server / server pole tentokrát nespočítal ⇒ důvod nevíme.
    const min = 3; // práh serveru `MIDI_PREDVYBER_MIN_PODANI` (jen text)
    if (zapocteno >= min) return null;
    return [
      poslano
          ? l.historieDuvodNespocitano(zapocteno, min)
          : l.historieDuvodServerNeposila(zapocteno, min),
    ];
  }
  final z = h.zapocteno;
  final min = h.minPodani;
  if (z == null || z >= min) return null;
  final jina = h.jinaSkupinaIob ?? 0;
  return [
    l.historieNenabiziSe(z, min),
    if (h.celkem == 0) l.historieDuvodZadnyZaznam,
    if (h.cekaNaVyhodnoceni > 0) l.historieDuvodCeka(h.cekaNaVyhodnoceni),
    if (h.nelzePosoudit > 0) l.historieDuvodNelzePosoudit(h.nelzePosoudit),
    if (h.neuspech > 0) l.historieDuvodNeuspech(h.neuspech),
    if (h.sdilenyBolus > 0) l.historieDuvodSdileny(h.sdilenyBolus),
    if (h.bezVlastniDavky > 0) l.historieDuvodBezDavky(h.bezVlastniDavky),
    if (jina > 0) l.historieDuvodJinaSkupina(jina),
    l.historieDuvodPribude(min),
  ];
}
