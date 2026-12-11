/// 🌐 Jazyk do profilu na serveru (`user_profiles.locale`) z jazyka telefonu.
///
/// Server umí texty jen česky a anglicky (reporty, hlášky, e-maily).
/// ⭐ RUN8 B1 (5. 11. 2026, majitel „B1 a“): **slovenština ⇒ čeština**
/// (Slováci češtině rozumí, server slovensky neumí). Dřív šla slovenština
/// na „en“ jako každý jiný jazyk.
///
/// ⛔ Jazyk APPKY se tím NEMĚNÍ — appka ve slovenštině zůstává slovensky
/// (to řeší `MaterialApp`, ne profil na serveru).
library;

/// Jazyky, které server umí (shodně s `backend/utils/i18n.py`).
const Set<String> jazykyServeru = {'cs', 'en'};

/// Jazyk telefonu, který se pro texty ze serveru posílá jako jiný.
const Map<String, String> aliasyJazykaServeru = {'sk': 'cs'};

/// Základní kód jazyka telefonu (`cs`, `sk`, `de` …) ⇒ hodnota pro profil:
/// `cs` / `en`; slovenština ⇒ `cs`; ostatní ⇒ `en`.
String jazykProfiluProServer(String zakladJazyka) {
  final z = zakladJazyka.trim().toLowerCase();
  final j = aliasyJazykaServeru[z] ?? z;
  return jazykyServeru.contains(j) ? j : 'en';
}
