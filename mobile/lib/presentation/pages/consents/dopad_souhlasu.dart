/// ⚖️ CO SE STANE, KDYŽ ŘEKNU NE — a ⭐ rozdíl mezi „nedat" a „odvolat".
///
/// ═══════════════════════════════════════════════════════════════════════════
/// 🔴 DVĚ RŮZNÉ SITUACE, ⛔ NE DVĚ FORMULACE TÉHOŽ
/// ═══════════════════════════════════════════════════════════════════════════
///
/// Do 19. 9. 2026 appka znala jen jednu větu: *„Odvolat a zastavit sběr"*.
/// ⚠️ Jenže té se dá rozumět ⛔ jen tehdy, když už člověk souhlas **dal**.
/// Kdo ho nikdy nedal, ⛔ nemá co odvolávat — a nabídka „odvolat" mu tvrdí,
/// že něco ruší, ⭐ přitom jen **nezačíná**.
///
/// ⭐⭐ PRAVIDLO: *„Nedat souhlas" a „odvolat souhlas" jsou dva různé úkony.
/// Mají různý dopad, různý tón a ⛔ nesmí sdílet jednu větu.*
///
///   • [bezSouhlasu]  → stav. Ukazuje se **pod vypnutým přepínačem**, pořád.
///                      Odpovídá na *„co nemám, dokud to nezapnu?"*
///   • [priOdvolani]  → změna. Ukazuje se **v dialogu při vypínání**.
///                      Odpovídá na *„co se stane, když to teď vypnu?"*
///
/// ═══════════════════════════════════════════════════════════════════════════
/// ⚖️ HRANICE, KTEROU TYHLE TEXTY ⛔ NESMÍ PŘEKROČIT
/// ═══════════════════════════════════════════════════════════════════════════
///
/// 🔴 **Souhlas musí být SVOBODNÝ** (GDPR čl. 7). ⇒ Smíme říct, **co se
/// stane**, a smíme říct, že nás mrzí, když někdo nepomůže. ⛔ Nesmíme
/// strašit, ⛔ nesmíme podmiňovat bezpečnost a ⛔ nesmíme tvrdit ztrátu
/// funkce, která se neztrácí.
///
/// ⚠️ **Konkrétní past, na kterou jsem tu narazil:** u `model_training`
/// serverový PRÁVNÍ text říká doslova *„Odvoláním nezískáte ani neztratíte
/// žádnou funkci aplikace."* ⇒ Kdyby tady stálo „přijdete o…", appka by si
/// s právním textem **odporovala** — a u souhlasu je rozpor mezi tím, co
/// člověk čte v dialogu, a tím, na co kývá, ⛔ ta nejhorší možná vada.
/// ⭐ Proto se mluví o ztrátě **příležitosti pomoct**, ⛔ ne o ztrátě funkce.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// ⛔ CO TENHLE SOUBOR ⛔ NENÍ
/// ═══════════════════════════════════════════════════════════════════════════
///
/// ⛔ **Není to text souhlasu.** Ten je a zůstává na serveru
/// (`backend/consent_texts.json`, `GET /consents/texts`) — appka si ho
/// ⛔ nikdy nevymýšlí. Tady je **doprovodná UI kopie**: *„co to pro mě
/// znamená"*. ⇒ Kdyby se ty dva rozešly, platí **server**.
///
/// 🔒 Že má každý účel svůj dopad popsaný, hlídá
/// `test/presentation/consents/dopad_souhlasu_test.dart`.
library;

import 'package:flutter/foundation.dart';

/// Dopad jednoho účelu — ⭐ zvlášť pro „nemám" a zvlášť pro „ruším".
@immutable
class DopadSouhlasu {
  const DopadSouhlasu({
    required this.bezSouhlasu,
    required this.nadpisOdvolani,
    required this.priOdvolani,
    this.prosba,
    this.doporucujeme = false,
  });

  /// Stav: co člověk **nemá**, dokud je přepínač vypnutý.
  /// ⭐ Přítomný čas, ⛔ žádné „přijdete o" — on o nic nepřišel, ⛔ jen to
  /// zatím nezapnul.
  final String bezSouhlasu;

  /// Nadpis dialogu při **vypínání** už uděleného souhlasu.
  final String nadpisOdvolani;

  /// Změna: co se stane **teď**, když přepínač vypne.
  final String priOdvolani;

  /// ⭐ Nepovinná věta „budeme rádi, když…". ⛔ JEN tam, kde člověk pomáhá
  /// nám nebo ostatním — ⛔ nikdy jako nátlak a ⛔ nikdy u bezpečnostní věci.
  final String? prosba;

  /// ⭐ Smíme u toho napsat „doporučujeme". ⛔ Jen tam, kde to je pravda
  /// a kde to člověku ⛔ nic nebere.
  final bool doporucujeme;
}

/// ⭐ JEDINÉ místo, kde se popisuje dopad souhlasů v appce.
///
/// ⚠️ Klíče MUSÍ odpovídat `ConsentPurpose` na serveru. Nový účel bez
/// záznamu tady ⇒ spadne test (⭐ pozitivní detekce, ⛔ ne tiché prázdno).
const Map<String, DopadSouhlasu> kDopadySouhlasu = <String, DopadSouhlasu>{
  // ───────────────────────────────────────────────────────────────────────
  'care_analytics': DopadSouhlasu(
    bezSouhlasu:
        'Bez tohoto souhlasu vám aplikace nepočítá statistiky ani přehledy. '
        'Neuvidíte čas v cílovém rozmezí, trendy glykémie, aktivní inzulín, '
        'noční profil, denní shrnutí ani odhady, které z těchto čísel '
        'vycházejí. Záznamy si dál ukládat můžete — jen se z nich nic '
        'nevyhodnocuje.',
    nadpisOdvolani: 'Přestanou se počítat vaše přehledy',
    priOdvolani:
        'Odvoláním se zastaví vyhodnocování vašich dat. Zmizí čas v cílovém '
        'rozmezí, trendy, aktivní inzulín, noční profil i denní shrnutí — '
        'a s nimi i všechno, co se z nich odvozuje.\n\n'
        'Vaše dosud uložené záznamy (glykémie, dávky, jídla) v aplikaci '
        'ZŮSTANOU. Smazat je můžete zvlášť v Nastavení → Moje data.\n\n'
        'Souhlas můžete kdykoli udělit znovu a přehledy se dopočítají.',
  ),

  // ───────────────────────────────────────────────────────────────────────
  // ⚠️ POZOR NA ROZPOR S PRÁVNÍM TEXTEM — viz hlavička souboru.
  // Serverové znění říká: „Odvoláním nezískáte ani neztratíte žádnou funkci
  // aplikace." ⇒ Tady se ⛔ NESMÍ objevit „přijdete o funkci".
  'model_training': DopadSouhlasu(
    bezSouhlasu:
        'Bez tohoto souhlasu vám v aplikaci nic nechybí — všechny funkce '
        'fungují stejně.\n\n'
        'Přicházíte ale o možnost pomoct. Z anonymních dat lidí s diabetem '
        '1. typu se učí modely, které předpovídají glykémii a varují před '
        'hypoglykémií — a čím víc lidí se zapojí, tím jsou přesnější pro '
        'všechny. Vaše data k nám jdou bez jména, e-mailu i adresy.',
    nadpisOdvolani: 'Vaše data přestaneme používat k vývoji',
    priOdvolani:
        'Odvoláním vaše data vyřadíme z dalšího vývoje modelů i z '
        'tréninkového datasetu.\n\n'
        'V aplikaci se tím pro vás NEZMĚNÍ NIC — žádnou funkci tím '
        'neztrácíte a nic nepřestane fungovat.\n\n'
        'Mrzí nás to, protože každý zapojený člověk posouvá přesnost '
        'předpovědí pro všechny. Ale je to čistě dobrovolné a rozhodnutí '
        'je plně na vás — kdykoli ho můžete změnit.',
    prosba:
        'Budeme moc rádi, když nám pomůžete. Vaše anonymní účast je pro nás '
        'velký přínos a pomáhá dělat z aplikace pořádný analytický nástroj '
        'pro lidi s diabetem. Pokud nechcete, vůbec nic se neděje.',
  ),

  // ───────────────────────────────────────────────────────────────────────
  'labs_docs_processing': DopadSouhlasu(
    bezSouhlasu:
        'Bez tohoto souhlasu nemůžete do aplikace nahrávat laboratorní '
        'výsledky ani dokumenty od lékaře a nepropíšou se vám do přehledů '
        '(např. HbA1c do dlouhodobého trendu).',
    nadpisOdvolani: 'Laborky a dokumenty přestanou fungovat',
    priOdvolani:
        'Odvoláním přestane jít nahrávat a zpracovávat laboratorní výsledky '
        'a dokumenty od lékaře.\n\n'
        'Soubory, které jste už nahráli, v aplikaci ZŮSTANOU. Smazat je '
        'můžete zvlášť v Nastavení → Moje data.\n\n'
        'Souhlas můžete kdykoli udělit znovu.',
  ),

  // ───────────────────────────────────────────────────────────────────────
  // 🔴 JEDINÝ ÚČEL S BEZPEČNOSTNÍM DOPADEM. ⛔ Žádná „prosba" — u alarmů
  // by to byl nátlak. ⭐ Jen holá pravda, co nejkonkrétněji.
  //
  // ⚠️ Dialog při odvolání má navíc ŽIVOU verzi ze serveru
  // (`odvolani_s_potvrzenim.dart`), která jmenuje SKUTEČNĚ připojené zdroje.
  // Tenhle text je ⛔ jen pro případ, že server konkrétní seznam nepošle.
  'third_party_integrations': DopadSouhlasu(
    bezSouhlasu:
        'Bez tohoto souhlasu se aplikace nepřipojí k vašemu senzoru ani '
        'hodinkám a nebude z nich stahovat data — Dexcom, LibreLinkUp, '
        'Garmin ani Oura.\n\n'
        'Prakticky to znamená: do aplikace nepřitečou glykémie ze senzoru '
        'automaticky, nebude z čeho počítat trend ani předpověď, hodinky '
        'nebudou ukazovat aktuální hodnotu a nepůjde nasbírat spánek, tep '
        'ani kroky.\n\n'
        'NEJDŮLEŽITĚJŠÍ: pokud je senzor váš jediný zdroj glykémie, '
        'nemá aplikace z čeho vyhodnocovat hypoglykemické alarmy — '
        'ani ty noční.\n\n'
        'Glykémie si můžete dál zapisovat ručně a ruční záznamy alarmy '
        'vyhodnocují normálně.',
    nadpisOdvolani: 'Odvoláním se zastaví sběr dat ze senzoru',
    priOdvolani:
        'Odvoláním se odpojí Dexcom, LibreLinkUp, Garmin i Oura a data z '
        'nich přestanou chodit.\n\n'
        'POKUD JE SENZOR VÁŠ JEDINÝ ZDROJ GLYKÉMIE, přestanou se '
        'vyhodnocovat i noční hypoglykemické alarmy.\n\n'
        'Vaše dosud nasbíraná data v aplikaci ZŮSTANOU — potřebuje je '
        'přehled i report pro lékaře. Smazat je můžete zvlášť v '
        'Nastavení → Moje data.\n\n'
        'Souhlas můžete kdykoli udělit znovu a zdroje připojit zpět.',
  ),

  // ───────────────────────────────────────────────────────────────────────
  'crash_reports': DopadSouhlasu(
    bezSouhlasu:
        'Bez tohoto souhlasu nám nemůžete poslat hlášení, když aplikace '
        'spadne nebo se zasekne.\n\n'
        'Pro vás se tím nic nemění. Pro nás ano: bez hlášení se o pádu '
        'nedozvíme a nemáme podle čeho ho najít — takže ho ani neopravíme.',
    nadpisOdvolani: 'Nepůjde nám poslat hlášení o pádu',
    priOdvolani:
        'Odvoláním přestane jít odeslat hlášení, když aplikace spadne.\n\n'
        'Žádnou funkci tím neztrácíte a nic nepřestane fungovat.\n\n'
        'Souhlas můžete kdykoli udělit znovu.',
    prosba:
        'Doporučujeme nechat zapnuté. Když nám pošlete hlášení o pádu, '
        'vidíme přesně, co se stalo, a chybu umíme opravit — místo abychom '
        'ji hledali naslepo. Je to nejrychlejší cesta k tomu, aby aplikace '
        'fungovala tak, jak má.',
    doporucujeme: true,
  ),

  // ───────────────────────────────────────────────────────────────────────
  'analytics_diagnostics': DopadSouhlasu(
    bezSouhlasu:
        'Bez tohoto souhlasu aplikace sama neposílá nic, když se v ní něco '
        'pokazí. (Tohle je ve výchozím stavu vypnuté.)\n\n'
        'Pro vás se tím nic nemění. Pro nás ano: drobné chyby, kvůli kterým '
        'aplikace nespadne, ale něco se nenačte nebo neuloží, se k nám '
        'nedostanou vůbec — a o takových se jinak nedozvíme.',
    nadpisOdvolani: 'Technické chyby se nám přestanou hlásit',
    priOdvolani:
        'Odvoláním se automatické hlášení technických chyb zastaví a '
        'technické záznamy, které už jsme o vás nasbírali, SMAŽEME.\n\n'
        'Žádnou funkci tím neztrácíte a nic nepřestane fungovat.\n\n'
        'Souhlas můžete kdykoli udělit znovu.',
    prosba:
        'Doporučujeme nechat zapnuté. Posílá se jen druh chyby, obrazovka a '
        'verze aplikace a telefonu — ŽÁDNÉ zdravotní údaje. Díky tomu chyby '
        'najdeme a opravíme dřív, než na ně narazíte vy.',
    doporucujeme: true,
  ),
};

/// Dopad pro daný účel. ❔ `null` = účel, o kterém appka ⛔ nic neví.
///
/// 🔴 Volající to ⛔ NESMÍ spolknout do prázdna — člověk by pak vypínal
/// něco, u čeho mu appka ⛔ neřekne ani slovo. ⭐ Lepší je obecná věta
/// „nevíme přesně, co to vypne" než ticho.
DopadSouhlasu? dopadPro(String purpose) => kDopadySouhlasu[purpose];
