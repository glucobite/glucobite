/// Consent (D-01) — datové modely pro stav souhlasů a jejich TEXTY.
///
/// Dvě věci, které spolu souvisí, ale chodí z jiných endpointů:
///   • [ConsentState]  ← GET /api/v1/consents        (per-user stav + `needs_reconsent`)
///   • [ConsentTexts]  ← GET /api/v1/consents/texts  (VEŘEJNÉ znění + verze + hash)
///
/// PROČ ZVLÁŠŤ: texty souhlasů **nesmí být natvrdo v appce**. Když se znění
/// změní, uživatel musí vidět to, co je právě aktivní na serveru — jinak by
/// auditní stopa („na jaký text kývl") lhala. Appka drží jen popisky přepínačů,
/// ne právní text.
library;

/// Stav JEDNOHO účelu souhlasu tak, jak ho vrací GET /api/v1/consents.
class ConsentState {
  const ConsentState({
    required this.purpose,
    required this.granted,
    this.needsReconsent = false,
    this.version,
  });

  /// Klíč účelu na serveru (`care_analytics`, `model_training`, …).
  final String purpose;

  /// Souhlas je aktuálně udělen.
  final bool granted;

  /// Server řekl, že AKTIVNÍ verze textu je novější než ta odsouhlasená
  /// (`needs_reconsent`). **Jen signál pro UI — nic neblokuje.** Server ho
  /// nastaví jen u účelů, které jsou `granted`; po odvolání zhasne.
  final bool needsReconsent;

  /// Verze textu, na kterou uživatel kývl (u starých záznamů může chybět).
  final int? version;
}

/// ⛔ Účel, u kterého server ZASTAVIL zpracování, protože uplynula lhůta.
///
/// ⚖️ Varianta C3 (18. 9. 2026). ⚠️ ⛔ NENÍ to totéž co „souhlas odvolán":
/// uživatel ⛔ nic neodvolal, ⭐ jen se **nepotvrdil na nové znění** a uplynula
/// lhůta. ⇒ Správná výzva je *„potvrďte nové znění"*, ⛔ ne *„zapněte si
/// souhlas"* — a to je rozdíl, kvůli kterému tahle třída vůbec existuje.
///
/// 🔴 Alarmové účely (`care_analytics`, `third_party_integrations`) se tu
/// ⛔ objevit **nemohou** — server je má na jmenném seznamu nezastavitelných,
/// aby zastavení ⛔ nikdy neumlčelo noční hypo alarmy.
class ConsentStoppedPurpose {
  const ConsentStoppedPurpose({
    required this.purpose,
    required this.duvod,
    this.dnuPoLhute,
  });

  final String purpose;

  /// Česká věta ze serveru — ⭐ smí se zobrazit doslova.
  final String duvod;

  /// O kolik dní je uživatel po lhůtě. ❔ `null` = server to nespočítal.
  final int? dnuPoLhute;
}

/// Lidský název účelu — ⭐ pro nadpisy, seznamy a **notifikace**.
///
/// ⚠️ Primárně se všude bere `title` **ze serveru**; tohle je záchrana pro
/// místa, kde text serveru k dispozici ⛔ není (třeba notifikace naplánovaná
/// na příští týden). ⛔ Účel, který tu chybí, se zobrazí svým klíčem —
/// ⭐ ošklivě, ⛔ ale pravdivě.
///
/// 🪤 Bydlí to v **modelech**, ⛔ ne na obrazovce: potřebuje to i
/// `ReconsentNotifikace`, a import service → page by udělal kruh.
const Map<String, String> kNazvyUcelu = <String, String>{
  'care_analytics': 'Analýza dat pro vaši péči',
  // F9 P7 (23. 10. 2026): pseudonymizovaná data ⛔ nejsou anonymní.
  'model_training': 'Trénink modelu (pseudonymizovaně)',
  'labs_docs_processing': 'Zpracování výsledků a dokumentů',
  'third_party_integrations': 'Propojení s dalšími službami',
  'crash_reports': 'Hlášení chyb a pádů',
  'analytics_diagnostics': 'Automatické hlášení technických chyb',
  // 16. 11. 2026 (snímek majitele po instalaci 1.46.1): obrazovka „Souhlasy se
  // změnily“ ukazovala v seznamu lhůt technické klíče `data_donation`.
  'data_donation': 'Darování dat pro výzkum',
  'data_donation_cycle': 'Darování údajů o cyklu a těhotenství',
};

/// ⏱️ Co appka smí říct o **lhůtě** na potvrzení nového znění.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// 🔴🔴 PROČ TAHLE TŘÍDA VZNIKLA (19. 9. 2026)
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Majitel: *„jde mi o to, aby se to nestalo jakoby náhodou někomu"*.
///
/// A měl pravdu: `reconsent_page.dart` do dneška neobsahoval slovo *„lhůta"*,
/// *„dní"* ani *„zastaví"* ⛔ **ani jednou**. ⇒ Člověk mohl dostat tři dialogy
/// *„potvrďte nové znění"*, ⛔ ani jednou se nedozvědět, že na to má lhůtu,
/// a pak mu něco přestalo fungovat.
///
/// ⭐⭐ *Souhlas, u kterého jsme zamlčeli následek, ⛔ není informovaný souhlas.*
///
/// ═══════════════════════════════════════════════════════════════════════════
/// ⛔ A DRUHÁ POLOVINA PRAVIDLA: NESMÍME HROZIT NAPRÁZDNO
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Dokud má server variantu C **vypnutou**, po lhůtě se ⛔ **nestane nic**
/// ⇒ věta *„za 6 dní vám zastavíme…"* by byla **lež** — jen obráceným směrem
/// než slib, který kód neumí splnit. ⇒ Při [zapnuto] `== false` appka
/// o zastavení ⛔ **nesmí promluvit ani slovo**.
///
/// ⭐ Všechna čísla i seznamy jdou **ze serveru**. ⛔ Appka ⛔ nemá lhůtu
/// natvrdo — *číslo, které někde žije podruhé, se dřív nebo později rozejde*
/// (přesně tak appka měsíce tvrdila „Platnost 7 dni" u 48h odkazu).
class LhutaObnoveni {
  const LhutaObnoveni({
    this.zapnuto = false,
    this.lhutaDnu,
    this.zastavitelne = const [],
    this.nikdyNezastavime = const [],
    this.zbyvaDnu = const {},
  });

  /// ⛔ `false` ⇒ appka o zastavení **mlčí**. Nic se po lhůtě neděje.
  final bool zapnuto;

  /// ❔ `null` = lhůta není stanovená. ⛔ Ne `0`.
  final int? lhutaDnu;

  /// Účely, které se po lhůtě **zastaví** — ⭐ appka je smí vyjmenovat.
  final List<String> zastavitelne;

  /// Účely, které se ⛔ **NIKDY** nezastaví (alarmová cesta).
  /// ⭐ Říct to **nahlas** — bez toho si člověk myslí, že přijde i o alarmy,
  /// a začne appce nedůvěřovat v tom jediném, na čem opravdu záleží.
  final List<String> nikdyNezastavime;

  /// Účel → kolik dní **zbývá**. ⭐ `0` = dnes je poslední den.
  final Map<String, int> zbyvaDnu;

  /// Nejkratší zbývající lhůta napříč účely. ❔ `null` = nic neběží.
  int? get nejmeneDnu {
    if (!zapnuto || zbyvaDnu.isEmpty) return null;
    return zbyvaDnu.values.reduce((a, b) => a < b ? a : b);
  }

  /// ⭐ Smí se vůbec o lhůtě mluvit? ⛔ Vypnuto nebo bez čísel ⇒ mlč.
  bool get maCoRict => zapnuto && lhutaDnu != null && zbyvaDnu.isNotEmpty;
}

/// Jeden text souhlasu ze serveru (položka `purposes` v /consents/texts).
class ConsentTextEntry {
  const ConsentTextEntry({
    required this.purpose,
    required this.title,
    required this.body,
    this.textHash,
    this.version,
  });

  final String purpose;
  final String title;
  final String body;

  /// sha256 otisk `title\n\nbody` spočítaný SERVEREM. Posílá se zpět při
  /// `grant` — server si ověří, že uživatel kýval na text, který je aktivní.
  final String? textHash;

  /// ⚖️ Verze znění **tohohle jednoho účelu** (UX02, V3-F, 2026-09).
  ///
  /// Server ji v `/consents/texts` posílá u každé položky od 18. 9. 2026
  /// (rozhodnutí majitele: verze souhlasu je **per účel**, ne jedna
  /// globální). 🔴 Do V3-F ji appka ⛔ nečetla a při `grant` posílala
  /// **globální** číslo ⇒ až se poprvé změní text jediného účelu (účel 6,
  /// globál 5), server by potvrzení odmítl jako zastaralé a souhlas by
  /// ⛔ nešel uložit.
  ///
  /// ❔ `null` = starší server per-účel verzi neposílá ⇒ platí globální
  /// [ConsentTexts.version] (viz [ConsentTexts.verzeUcelu]).
  final int? version;
}

/// Odpověď GET /api/v1/consents/texts.
class ConsentTexts {
  const ConsentTexts({
    required this.version,
    required this.locale,
    required this.byPurpose,
  });

  /// Číslo verze textů (globální pro celý balík účelů). `null` = server texty
  /// nemá (`available: false`) → nemáme co ukázat.
  final int? version;

  /// Jazyk, který server SKUTEČNĚ použil (může se lišit od vyžádaného —
  /// fallback na `cs`). Posílá se zpět při `grant`, aby audit seděl.
  final String locale;

  final Map<String, ConsentTextEntry> byPurpose;

  /// Máme verzi i aspoň jeden text = je co zobrazit.
  bool get isAvailable => version != null && byPurpose.isNotEmpty;

  /// ⚖️ Verze znění, kterou se u [purpose] potvrzuje (UX02).
  ///
  /// ⭐ Přednost má verze **účelu** ze serveru; ❔ když ji server neposlal
  /// (starší backend), padá se na globální [version] — ⛔ přesně jako dosud.
  /// `null` = nevíme vůbec (texty nejsou načtené).
  int? verzeUcelu(String purpose) => byPurpose[purpose]?.version ?? version;

  static const ConsentTexts empty =
      ConsentTexts(version: null, locale: 'cs', byPurpose: {});
}

/// Parsuje odpověď GET /api/v1/consents/texts. Tolerantní: co nedává smysl,
/// prostě vynechá (raději méně textů než výjimka v cestě, která nic neblokuje).
ConsentTexts parseConsentTexts(dynamic raw, {String fallbackLocale = 'cs'}) {
  if (raw is! Map) return ConsentTexts.empty;
  if (raw['available'] == false) return ConsentTexts.empty;

  final version = _asInt(raw['version']);
  final locale = (raw['locale'] is String && (raw['locale'] as String).isNotEmpty)
      ? raw['locale'] as String
      : fallbackLocale;

  final out = <String, ConsentTextEntry>{};
  final purposes = raw['purposes'];
  if (purposes is Map) {
    purposes.forEach((key, value) {
      if (key is! String || key.isEmpty || value is! Map) return;
      final title = (value['title'] ?? '').toString();
      final body = (value['body'] ?? '').toString();
      if (title.isEmpty && body.isEmpty) return;
      final hash = value['text_hash'];
      // ⚖️ UX02: verze účelu. ⚠️ `bool` ⛔ není verze a nula / záporné číslo
      // taky ne ⇒ ❔ `null` (= platí globální), ⛔ nikdy vymyšlené číslo.
      final rawVerze = value['version'];
      final verzeUcelu = rawVerze is bool ? null : _asInt(rawVerze);
      out[key] = ConsentTextEntry(
        purpose: key,
        title: title,
        body: body,
        textHash: hash is String && hash.isNotEmpty ? hash : null,
        version: verzeUcelu != null && verzeUcelu >= 1 ? verzeUcelu : null,
      );
    });
  }
  return ConsentTexts(version: version, locale: locale, byPurpose: out);
}

/// Číslo verze může přijít jako int, double i string („3", „3.0").
int? _asInt(dynamic value) {
  if (value is int) return value;
  if (value is double) return value.round();
  if (value is String) {
    final direct = int.tryParse(value.trim());
    if (direct != null) return direct;
    final asDouble = double.tryParse(value.trim());
    if (asDouble != null) return asDouble.round();
  }
  return null;
}
