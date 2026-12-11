// Consent (D-01) — obrazovka „Souhlasy a soukromí dat".
//
// Načítá stav souhlasů ze serveru (ConsentsRepository → GET /api/v1/consents)
// a pro každý účel nabízí přepínač grant/revoke. Appka je consent-gated:
// citlivá zdravotní data se na server ukládají a zpracovávají jen s vědomým
// souhlasem, který lze kdykoli odvolat. CONSENT_ENFORCED je na serveru false,
// takže NIC neblokujeme — obrazovka je informativní + správcovská.
//
// Texty inline CZ dle konvence nových obrazovek v repu (viz supplies/menu).
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/reconsent_service.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/presentation/pages/consents/dopad_souhlasu.dart';
import 'package:mobile/presentation/pages/consents/odvolani_s_potvrzenim.dart';
import 'package:mobile/presentation/pages/consents/reconsent_page.dart';

/// Verze souhlasného textu odeslaná do těla POST /consents. Zvyš při podstatné
/// změně formulace účelů (server si pamatuje, kterou verzi uživatel odsouhlasil).
/// Verze textů souhlasů, kterou klient posílá při `grant`.
///
/// 2026-08-03: 1.0 → 2.0 na výslovné přání majitele. Důvod: přibyl účel
/// `analytics_diagnostics` (automatické hlášení technických chyb) a majitel
/// chtěl, aby se objevil v re-consent okně **spolu s ostatními souhlasy**,
/// ne jen skrytě v Nastavení.
///
/// Bump verze je záměrný a znamená, že server označí VŠECHNY dosud udělené
/// souhlasy jako `needs_reconsent` → uživatel je odklikne znovu. U aplikace
/// s jedním uživatelem je to v pořádku; **až přibudou pacienti ve studii,
/// zvaž tenhle krok znovu** (re-consent lavina je pro ně otravná a snižuje
/// kvalitu souhlasu — lidi to začnou odklikávat naslepo).
///
/// MUSÍ souhlasit s `version` v `backend/consent_texts.json` (dnes 2).
// 2026-08-04: 2.0 -> 3.0. Rozsah ani ucel zpracovani dat se NEMENI — zmenila se
// pouze formulace (tykani -> vykani, sjednoceni tonu napric aplikaci).
// Bump je PRISNY VYKLAD na vyzadani majitele: jakakoli zmena textu souhlasu =
// nova verze k odsouhlaseni (cistsi auditni stopa pro Branu 2 / klinickou studii).
// ⚠️ MUSI jit ruku v ruce s `backend/consent_texts.json` ("version": 3) a po
// nasazeni je NUTNE spustit `python scripts/seed_consent_versions.py`,
// jinak udeleni souhlasu selze hlaskou „Zmenu se nepodarilo ulozit".
// 2026-08-04 (podruhé): 3.0 -> 4.0. OPRAVA vlastní chyby. Bump 2->3 byl
// odůvodněn sjednocením na VYKÁNÍ, jenže přepsané byly jen inline texty ZDE
// v mobilu — serverové (právně závazné) texty v `backend/consent_texts.json`
// dál TYKALY. Nová re-consent obrazovka je zobrazuje doslova, takže by
// uživatel viděl tykání. Přepsat text při version=3 NELZE: seed skript by
// u téhož čísla změnil `text_hash` a auditní stopa „granted v3 = tenhle text"
// by přestala platit. Proto version 4.
//
// ═══════════════════════════════════════════════════════════════════════
// 🔴 4.0 → 5.0 dne 23. 9. 2026 — TOHLE ČÍSLO MUSÍ SEDĚT SE SERVEREM
// ═══════════════════════════════════════════════════════════════════════
// Důvod bumpu: `backend/consent_texts.json` dostal do textu **lhůtu**.
// Do 23. 9. text o lhůtě ⛔ NEŘÍKAL NIC — a přitom na serveru od 21. 9.
// běží pravidlo, že po 10 dnech bez potvrzení se u čtyř účelů zastaví
// sběr. ⭐⭐ *Text, který neodpovídá chování kódu, je horší než chybějící
// text — vypadá jako doložený souhlas.*
//
// 🪤🪤 PROČ SE TO MUSÍ ZVEDNOUT **ZÁROVEŇ** S `consent_texts.json`:
// appka tímhle číslem říká „souhlasím s verzí N". Kdyby tu zůstala 4.0,
// zatímco server má 5, uživatel by udělil souhlas ke **staré** verzi a
// server by ho okamžitě vrátil do „potřebuje potvrdit" — ⛔ donekonečna.
// ⇒ Uživatel by klikal na potvrzení, které by nikdy nic nepotvrdilo.
//
// ⚠️ A po nasazení backendu se MUSÍ spustit
// `python scripts/seed_consent_versions.py`, jinak `text_hash` v DB
// neodpovídá textu a udělení skončí na `text_hash_mismatch`.
//
// ═══════════════════════════════════════════════════════════════════════
// ⚖️ UX02 (V3-F, 2026-09): TAHLE KONSTANTA UŽ ⛔ NENÍ ZDROJ VERZE
// ═══════════════════════════════════════════════════════════════════════
// Verze je od 18. 9. 2026 **per účel** (rozhodnutí majitele) a server ji
// posílá v `/consents/texts` u každé položky. ⇒ Obrazovka posílá při
// udělení verzi **toho účelu ze serveru** (`_verzeProGrant`); starší server
// bez per-účel verze ⇒ jeho globální `version`.
// ⭐ Sem se sahá ⛔ JEN když texty ze serveru ⛔ nejdou načíst vůbec
// (⇒ chová se přesně jako do V3-F). Zůstává i proto, že ji importuje
// průvodce (`wizard/v2/steps/summary_step.dart`) a hlídá ji serverový
// test `test_verze_souhlasu_mobil_vs_server_2026_09_23.py`.
// ⛔ Verze se tu ⛔ nezvedá — příští změna textu jednoho účelu ji ⛔ nemění.
const String kConsentVersion = '5.0';

/// SharedPreferences klíč: informativní first-run prompt už byl zobrazen (1×).
const String _kConsentIntroShownKey = 'consent_intro_shown';

/// Katalog účelů souhlasu. `key` MUSÍ odpovídat purpose na serveru.
class _ConsentPurpose {
  const _ConsentPurpose({
    required this.key,
    required this.icon,
    required this.title,
    required this.description,
    this.cesta,
  });

  final String key;
  final IconData icon;
  final String title;
  final String description;

  /// 🧬 F9: účel se ⛔ nepřepíná tady, ale na vlastní stránce (`cesta`).
  /// Tady se jen ukáže stav a odkaz — udělit jde jen v průvodci (náhled,
  /// 18+, odvolací kód), odvolat na stránce darování.
  final String? cesta;
}

const List<_ConsentPurpose> _kPurposes = [
  _ConsentPurpose(
    key: 'care_analytics',
    icon: Icons.insights_outlined,
    title: 'Analýza dat pro vaši péči',
    description:
        'Umožní počítat z vašich glykémií, inzulínu a jídel statistiky, trendy '
        'a upozornění (např. čas v cílovém rozmezí nebo riziko hypoglykémie). '
        'Data zůstávají vaše.',
  ),
  _ConsentPurpose(
    key: 'model_training',
    icon: Icons.model_training_outlined,
    // F9 P7 (23. 10. 2026): „anonymně“ ⇒ „pseudonymizovaně“ — data jsou
    // pseudonymizovaná, ne anonymní (jen UI kopie; text na serveru beze změny).
    title: 'Trénink modelu (pseudonymizovaně)',
    description:
        'Vaše data pseudonymizovaně pomohou trénovat model pro přesnější doporučení '
        'a predikce — pro vás i ostatní lidi s diabetem. Kdykoli odvolatelné.',
  ),
  _ConsentPurpose(
    key: 'labs_docs_processing',
    icon: Icons.description_outlined,
    title: 'Zpracování výsledků a dokumentů',
    description:
        'Umožní nahrát a zpracovat laboratorní výsledky a dokumenty od lékaře '
        '(karta pacienta), aby se propsaly do vašich přehledů.',
  ),
  _ConsentPurpose(
    key: 'third_party_integrations',
    icon: Icons.hub_outlined,
    title: 'Propojení s dalšími službami',
    // ⚖️ 17. 9. 2026: z výčtu odstraněn „Nightscout" — appka ho od tohohle dne
    // vůbec nezná (smazán, viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-
    // 2026-09-17.md). ⭐⭐ Jmenovat u souhlasu službu, kterou neumíme, je
    // nepravdivý text — a to je u souhlasu horší než u kteréhokoli jiného textu.
    // ⭐ Čtyři jména níž = PŘESNĚ ty čtyři zdroje, které odvolání odpojí
    //   (`services/integrations_disconnect.py`). ⛔ Nerozcházet ty dva seznamy.
    description:
        'Umožní propojení a výměnu dat s dalšími službami, které si sami zapojíte '
        '(Dexcom, LibreLinkUp, Garmin, Oura).',
  ),
  _ConsentPurpose(
    key: 'crash_reports',
    icon: Icons.bug_report_outlined,
    title: 'Hlášení chyb a pádů',
    // ⭐ V5-E (PŘEDAT V4-6): dřív „Anonymní technická hlášení…". Od M57
    // (Q19 B) posílá přihlášený uživatel s hlášením svůj token, aby server
    // souhlas ověřil i sám ⇒ server ví, od koho hlášení je ⇒ „anonymní" by
    // byla nepravda. ⛔ Jen popisek v appce — právní text a verze účelu
    // (`backend/consent_texts.json`) se NEMĚNÍ (anonymitu neslibuje).
    description:
        'Technická hlášení o pádech aplikace pomáhají rychleji '
        'opravovat chyby. Neobsahují vaše zdravotní data.',
  ),
  // Opt-in diagnostika (2026-08). ZÁMĚRNĚ oddělené od `crash_reports`: tam
  // jde hlášení o PÁDU aplikace, tady appka sama posílá technický popis
  // i jiných chyb (HTTP, pozadí…).
  // Default VYPNUTO; server je fail-closed (bez souhlasu 403 a nic se neuloží).
  _ConsentPurpose(
    key: 'analytics_diagnostics',
    // POZN.: ikona vybraná ze sady, která je v repu už použitá (Icons.
    // troubleshoot_* v tomhle projektu nikde není ověřená) — „construction"
    // = pracuje se na tom, ne „něco je rozbité".
    icon: Icons.construction,
    title: 'Automatické hlášení technických chyb',
    description:
        'Když se v aplikaci něco pokazí, odešle se sama technická informace '
        'o chybě: druh chyby, obrazovka, verze aplikace a telefonu. '
        'ŽÁDNÁ zdravotní data — glykémie, jídla, dávky ani poznámky se '
        'neodesílají. Pomáhá to chyby najít a opravit dřív, než na ně '
        'narazí někdo další. Vypnutím zároveň smažete, co už bylo odesláno.',
  ),
  // 🧬 F9 (23. 10. 2026): darování dat pro výzkum. ⭐ Přepínač, který
  // v appce chybí, je souhlas, který nejde odvolat ⇒ účel je tu vidět
  // VŽDY; ovládá se ale na stránce „Darování dat" (průvodce + odvolání),
  // protože udělení potřebuje náhled, potvrzení 18+ a odvolací kód.
  // ⛔ Nesouvisí s alarmy ani výpočtem dávky.
  _ConsentPurpose(
    key: 'data_donation',
    icon: Icons.volunteer_activism_outlined,
    title: 'Darování dat pro výzkum',
    description:
        'Dobrovolné darování pseudonymizovaných dat pro výzkum projektu '
        'GlucoBite. Zapíná se jen v průvodci (s náhledem dat), vypnout '
        'a odvolat ho můžete na stránce Darování dat. Bez něj o nic '
        'nepřijdete.',
    cesta: '/donation',
  ),
  // 🧬 F9-M (25. 10. 2026): zvláštní souhlas „cyklus a těhotenství" —
  // podmnožina darování. Uděluje se jen v průvodci darováním (vlastní
  // obrazovka), tady je vidět, aby šel odvolat. ⛔ Nesouvisí s alarmy ani
  // výpočtem dávky.
  _ConsentPurpose(
    key: 'data_donation_cycle',
    icon: Icons.event_note_outlined,
    title: 'Darování: těhotenství a cyklus',
    description:
        'Zvláštní souhlas k darování údajů o těhotenství a menstruačním '
        'cyklu. Zapíná se jen v průvodci darováním; bez něj se tyto '
        'údaje do balíčku nedostanou a darování ostatního běží dál.',
    cesta: '/donation',
  ),
];

const String _kDisclaimer =
    'Souhlasy řídí, jak se vaše data zpracovávají — nenahrazují lékařskou péči. '
    'O léčbě a úpravách dávek se vždy poraďte se svým lékařem.';

class ConsentsPage extends StatefulWidget {
  const ConsentsPage({super.key});

  @override
  State<ConsentsPage> createState() => _ConsentsPageState();
}

class _ConsentsPageState extends State<ConsentsPage> {
  final ConsentsRepository _repo = getIt<ConsentsRepository>();

  bool _loading = true;
  String? _error;
  Map<String, bool> _granted = const {};

  /// Účely, u kterých server hlásí `needs_reconsent` — tj. znění se od
  /// posledního souhlasu změnilo. Trvalá cesta k novému znění i pro případ,
  /// že uživatel startovní dotaz odložil (viz reconsent_page.dart).
  Set<String> _needsReconsent = const {};
  bool _openingReconsent = false;
  final Set<String> _busy = <String>{};

  /// ⚖️ UX02: texty ze serveru — ⭐ jen kvůli **verzi účelu** při udělení.
  /// Načítají se líně až při prvním udělení (⛔ nezdržují načtení obrazovky).
  ConsentTexts _texty = ConsentTexts.empty;

  /// ⚖️ Varianta C3: účely, u kterých server zastavil zpracování po lhůtě.
  /// ⭐ Skoro vždycky prázdné — ⛔ ale když ne, uživatel to MUSÍ vidět.
  List<ConsentStoppedPurpose> _zastavene = const [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final snapshot = await _repo.getSnapshot();
      final states = snapshot.states;
      if (!mounted) return;
      setState(() {
        _granted = {for (final s in states) s.purpose: s.granted};
        _needsReconsent = {
          for (final s in states)
            if (s.needsReconsent) s.purpose,
        };
        // ⚖️ Varianta C3 — co server zastavil, protože uplynula lhůta.
        // ⭐ Prázdné v drtivé většině případů; ⛔ ale když ne, musí to být
        // vidět NAHOŘE, ⛔ ne schované mezi přepínači.
        _zastavene = snapshot.stopped;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Souhlasy se nepodařilo načíst. Zkontrolujte připojení.';
        _loading = false;
      });
    }
  }

  /// Jazyk pro tělo grantu (server si k souhlasu uloží, v jakém jazyce byl dán).
  String _currentLocale() {
    try {
      return getIt<AppSettingsNotifier>().locale.languageCode;
    } catch (_) {
      return 'cs';
    }
  }

  /// ⚖️ UX02 (V3-F): verze, kterou se u [purpose] potvrzuje.
  ///
  /// ⭐ Pořadí: verze **účelu** ze serveru → globální verze serveru (starší
  /// backend bez per-účel verze) → [kConsentVersion] (texty nejdou načíst
  /// vůbec ⇒ ⛔ přesně jako do V3-F). ⛔ Nikdy nehází.
  ///
  /// ⚠️ `text_hash` se odtud ⛔ NEPOSÍLÁ: tahle obrazovka ukazuje vlastní
  /// krátký popisek, ⛔ ne právní text ze serveru ⇒ otisk by tvrdil, že
  /// člověk četl text, který mu ⛔ nikdo neukázal.
  Future<String> _verzeProGrant(String purpose) async {
    if (!_texty.isAvailable) {
      try {
        _texty = await _repo.getTexts(locale: _currentLocale());
      } catch (e) {
        debugPrint('[consents] texty pro verzi účelu nejdou načíst: $e');
      }
    }
    final verze = _texty.verzeUcelu(purpose);
    return verze?.toString() ?? kConsentVersion;
  }

  Future<void> _toggle(String purpose, bool value) async {
    if (_busy.contains(purpose)) return;
    final previous = _granted[purpose] ?? false;
    // Optimistický update — okamžitá odezva přepínače.
    setState(() {
      _granted = {..._granted, purpose: value};
      _busy.add(purpose);
    });
    try {
      if (value) {
        await _repo.grant(
          purpose,
          // ⚖️ UX02: verze účelu ze serveru (⛔ ne konstanta natvrdo).
          version: await _verzeProGrant(purpose),
          locale: _currentLocale(),
        );
      } else {
        // 🔴 AUD-07/2 (15. 9. 2026): odvolání `third_party_integrations`
        // **opravdu zastaví sběr**. U člověka jen s Dexcomem je serverový
        // sběr JEDINÝM zdrojem nočních alarmů ⇒ server odmítne 409, dokud
        // nepotvrdíme, že o tom víme.
        // ⭐⭐ Tenhle dialog je ten „výslovný souhlas". ⛔ Nikdy ho
        // nepřeskakuj automatickým posláním příznaku.
        //
        // ⚠️ 15. 9. 2026: logika se přestěhovala do `odvolani_s_potvrzenim.dart`,
        // protože `revoke()` se volá i z `reconsent_page.dart` — a tam dialog
        // ⛔ NEBYL. ⭐⭐ *Novou kontrolu dáváš tam, kde věc VZNIKÁ.*
        final odvolano = await odvolejSPotvrzenim(
          context: context,
          repo: _repo,
          purpose: purpose,
        );
        if (!odvolano) {
          // ⭐ Člověk couvl ⇒ přepínač zpět a ⛔ ŽÁDNÁ chybová hláška.
          // Zrušení ⛔ není chyba.
          if (mounted) {
            setState(() => _granted = {..._granted, purpose: previous});
          }
          return;
        }
      }
    } catch (e) {
      // ⚖️ 22. 9. 2026 (rozhodnutí majitele 18. 9., bod 10):
      // ⭐ **UKAŽ, CO ŘEKL SERVER.**
      //
      // 🔴 Do dneška tu stála jedna věta pro úplně všechno —
      // *„Změnu se nepodařilo uložit"*. ⛔ A právě kvůli ní bod 10 vznikl:
      // server na `POST /consents` umí odmítnout **409** s konkrétním
      // důvodem (`consent_text_missing` = pro účel ⛔ neexistuje znění;
      // `text_hash_mismatch` = znění se rozešlo), ⭐ ale uživatel viděl
      // obecnou větu a ⛔ nedozvěděl se, že se dá něco udělat.
      //
      // ⚠️ Fallback ⛔ NESMÍ tvrdit, že se uložilo — a přepínač se vrací
      // zpět **vždycky**, ať se ukáže jakákoli věta.
      // ⚖️ UX02: po odmítnutí se texty načtou příště znovu — ⭐ kdyby se
      // mezitím na serveru změnila verze účelu, další pokus pošle novou.
      _texty = ConsentTexts.empty;
      if (mounted) {
        setState(() => _granted = {..._granted, purpose: previous});
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              describeApiError(
                e,
                fallback:
                    'Změnu se nepodařilo uložit. Zkuste to prosím znovu.',
              ),
            ),
          ),
        );
      }
    } finally {
      if (mounted) {
        setState(() => _busy.remove(purpose));
      } else {
        _busy.remove(purpose);
      }
    }
  }

  /// Otevře obrazovku s NOVÝM zněním. Uživatelem vyžádané → bez frekvenčního
  /// stropu a bez ohledu na to, jestli už dotaz jednou odložil.
  Future<void> _openReconsent() async {
    if (_openingReconsent) return;
    setState(() => _openingReconsent = true);
    try {
      final service = ReconsentService(repository: _repo);
      final prompt = await service.check(
        locale: _currentLocale(),
        userInitiated: true,
      );
      if (!mounted) return;
      if (prompt == null) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Nové znění se teď nepodařilo načíst. Zkontrolujte připojení '
              'a zkuste to prosím znovu.',
            ),
          ),
        );
        return;
      }
      await Navigator.of(context, rootNavigator: true).push<void>(
        MaterialPageRoute<void>(
          builder: (_) => ReconsentPage(prompt: prompt, service: service),
        ),
      );
      if (!mounted) return;
      await _load();
    } catch (e) {
      debugPrint('[consents] otevření nového znění selhalo: $e');
    } finally {
      if (mounted) {
        setState(() => _openingReconsent = false);
      } else {
        _openingReconsent = false;
      }
    }
  }

  /// ⚖️ Karta „tohle jsme zastavili a proč" — ⭐ varianta C3.
  ///
  /// 🔴 Zobrazuje se ⛔ JEN když server něco opravdu zastavil. ⚠️ Dokud je
  /// `RECONSENT_ZASTAVIT_PO_LHUTE` na serveru vypnuté, tenhle kus obrazovky
  /// ⛔ nikdy nevznikne — a to je v pořádku.
  ///
  /// ⭐ Důvod se bere **doslova ze serveru**: appka si ho ⛔ nevymýšlí, aby
  /// se text nerozešel s tím, podle čeho se doopravdy rozhodlo.
  Widget _zastavenaKarta(ThemeData theme) {
    return Card(
      key: const Key('consents_zastavene_karta'),
      color: theme.colorScheme.errorContainer,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.pause_circle_filled,
                    color: theme.colorScheme.onErrorContainer,),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Něco jsme pozastavili',
                    style: theme.textTheme.titleMedium?.copyWith(
                      color: theme.colorScheme.onErrorContainer,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              'U těchto účelů jsme zastavili zpracování, protože uplynula '
              'lhůta na potvrzení nového znění souhlasu. Stačí ho potvrdit '
              'a zpracování se obnoví.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onErrorContainer,
              ),
            ),
            const SizedBox(height: 10),
            for (final z in _zastavene)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Text(
                  '• ${_popisUcelu(z.purpose)} — ${z.duvod}',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onErrorContainer,
                  ),
                ),
              ),
            const SizedBox(height: 4),
            // ⭐ Glykemické alarmy běží dál — a je to potřeba říct NAHLAS.
            // ⚠️ Bez téhle věty si člověk může myslet, že přišel i o ně,
            // a začne appce nedůvěřovat v tom jediném, na čem záleží.
            Text(
              '⭐ Glykemické alarmy běží dál — ty se nikdy nezastavují.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onErrorContainer,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerRight,
              child: FilledButton(
                key: const Key('consents_zastavene_potvrdit'),
                onPressed: _openingReconsent ? null : _openReconsent,
                child: const Text('Potvrdit nové znění'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// ⚖️ Panel pod **vypnutým** přepínačem: *co nemám, dokud to nezapnu*.
  ///
  /// ⭐ Záměrně **není** dialog: dialog se odklikne a zmizí, kdežto tohle je
  /// **trvalý stav** a člověk se k němu může kdykoli vrátit.
  ///
  /// ⚠️ ⛔ Nepoužívat tón „přijdete o" — člověk o nic nepřišel, ⭐ jen to
  /// zatím nezapnul. Texty jsou v `dopad_souhlasu.dart`.
  /// 🧬 F9: účel ovládaný na vlastní stránce — stav (ze stejného načtení
  /// `/consents`, ⛔ žádné další síťové volání) + odkaz. Po návratu se stav
  /// načte znovu.
  Widget _odkazNaStranku(ThemeData theme, _ConsentPurpose p) {
    final udeleno = _granted[p.key] ?? false;
    return Card(
      child: ListTile(
        key: Key('consent_link_${p.key}'),
        leading: Icon(p.icon),
        isThreeLine: true,
        title: Text(p.title),
        subtitle: Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(p.description),
              const SizedBox(height: 4),
              Text(
                udeleno ? 'Stav: uděleno' : 'Stav: neuděleno',
                style: theme.textTheme.labelLarge,
              ),
            ],
          ),
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () async {
          await context.push<void>(p.cesta!);
          if (mounted) await _load();
        },
      ),
    );
  }

  Widget _bezSouhlasuPanel(ThemeData theme, String purpose) {
    final dopad = dopadPro(purpose);
    // ❔ Účel, o kterém appka nic neví (novější server). ⛔ Mlčet by znamenalo
    // tvářit se, že vypnutý přepínač nic neznamená. ⭐ Radši přiznat neznalost.
    final text = dopad?.bezSouhlasu ??
        'Tenhle souhlas je vypnutý. Aplikace zatím neumí popsat, co přesně '
            'to vypíná — napište nám prosím, ať to doplníme.';
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: theme.colorScheme.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.toggle_off_outlined,
                    size: 18, color: theme.colorScheme.onSurfaceVariant,),
                const SizedBox(width: 6),
                Text(
                  'Teď je vypnuto — co to znamená',
                  style: theme.textTheme.labelLarge?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              text,
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
            // ⭐ „Budeme rádi, když…" — ⛔ JEN tam, kde člověk pomáhá nám nebo
            // ostatním, a ⛔ nikdy u bezpečnostní věci (senzory). Hlídá test.
            if (dopad?.prosba != null) ...[
              const SizedBox(height: 8),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('⭐ '),
                  Expanded(
                    child: Text(
                      dopad!.prosba!,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                        fontStyle: FontStyle.italic,
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  /// Lidský název účelu. ⛔ Když ho neznáme, ukáže se **klíč** — ⭐ raději
  /// technický řetězec než prázdno, aby šlo dohledat, o co jde.
  String _popisUcelu(String purpose) {
    switch (purpose) {
      case 'model_training':
        return 'Vývoj a zlepšování modelů';
      case 'labs_docs_processing':
        return 'Zpracování laboratorních výsledků';
      case 'crash_reports':
        return 'Hlášení pádů aplikace';
      case 'analytics_diagnostics':
        return 'Diagnostika technických chyb';
      default:
        return purpose;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Souhlasy a soukromí dat')),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _buildBody(),
      ),
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null) {
      return ListView(
        children: [
          const SizedBox(height: 120),
          Center(child: Text(_error!)),
          const SizedBox(height: 12),
          Center(
            child: OutlinedButton(
              onPressed: _load,
              child: const Text('Zkusit znovu'),
            ),
          ),
        ],
      );
    }

    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 32),
      children: [
        // ⚖️ VARIANTA C3 — ⭐ ÚPLNĚ NAHOŘE, ⛔ ne mezi přepínači.
        //
        // 🔴 Zpracování se zastavilo. Kdyby se to člověk nedozvěděl, uvidí
        // jen to, že mu něco přestalo fungovat, a bude hledat poruchu.
        // ⭐⭐ *Zastavení, o kterém se člověk nedozví, je porucha.*
        //
        // ⚠️ Text říká **potvrďte nové znění**, ⛔ ne „zapněte si souhlas" —
        // uživatel souhlas ⛔ neodvolal, jen se nepotvrdil.
        if (_zastavene.isNotEmpty) _zastavenaKarta(theme),
        // Úvodní vysvětlení consent-gatingu.
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(Icons.privacy_tip_outlined,
                        color: theme.colorScheme.primary,),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        'O svých datech rozhodujete vy',
                        style: theme.textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Text(
                  'GlucoBite pracuje s citlivými zdravotními daty. Každý účel '
                  'níže si zapínáte vědomě a můžete ho kdykoli vypnout. '
                  'Aplikaci lze používat i bez udělení souhlasů.',
                  style: theme.textTheme.bodyMedium,
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 4),
        // Re-consent (2026-08): server hlásí, že se u některého účelu změnilo
        // ZNĚNÍ textu. Trvalá cesta k novému znění — startovní dotaz se ptá
        // omezeně (ať neotravuje), tohle je tu vždycky.
        if (_needsReconsent.isNotEmpty)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(Icons.new_releases_outlined,
                          color: theme.colorScheme.primary,),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          'Znění souhlasů se změnilo',
                          style: theme.textTheme.titleMedium
                              ?.copyWith(fontWeight: FontWeight.w700),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'U ${_needsReconsent.length == 1 ? 'jednoho souhlasu' : '${_needsReconsent.length} souhlasů'} '
                    'platí novější text, než na jaký jste kývli. '
                    'Přečtěte si ho prosím a rozhodněte se znovu — souhlasit '
                    'i odvolat je rovnocenná volba.',
                    style: theme.textTheme.bodyMedium,
                  ),
                  const SizedBox(height: 12),
                  FilledButton.tonal(
                    onPressed: _openingReconsent ? null : _openReconsent,
                    child: const Text('Zobrazit nové znění'),
                  ),
                ],
              ),
            ),
          ),
        // Přepínače jednotlivých účelů.
        for (final p in _kPurposes)
          if (p.cesta != null)
            _odkazNaStranku(theme, p)
          else
            Card(
              child: Column(
                children: [
                  SwitchListTile(
                    secondary: Icon(p.icon),
                    isThreeLine: true,
                    title: Text(p.title),
                    subtitle: Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Text(p.description),
                    ),
                    value: _granted[p.key] ?? false,
                    onChanged:
                        _busy.contains(p.key) ? null : (v) => _toggle(p.key, v),
                  ),
                  // ⚖️ 19. 9. 2026 — CO NEMÁM, DOKUD TO NEZAPNU.
                  //
                  // 🔴 Do dneška appka o dopadu mlčela, dokud člověk přepínač
                  // ⛔ nevypínal. ⇒ Kdo souhlas NIKDY nedal, se ⛔ nikdy
                  // nedozvěděl, co mu chybí — a přitom je to přesně ten, kdo
                  // to potřebuje vědět nejvíc.
                  //
                  // ⭐⭐ *„Nedat souhlas" a „odvolat souhlas" jsou dva různé
                  // úkony.* Tohle je ten první: **stav**, ⛔ ne změna.
                  // ⇒ Ukazuje se **pořád**, dokud je přepínač vypnutý —
                  // ⛔ ne jako dialog, který se odklikne a zmizí.
                  if (!(_granted[p.key] ?? false)) _bezSouhlasuPanel(theme, p.key),
                ],
              ),
            ),
        const SizedBox(height: 12),
        // Disclaimer — nenahrazuje lékařskou péči.
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.info_outline, size: 16, color: theme.hintColor),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  _kDisclaimer,
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: theme.hintColor),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// First-run informativní prompt (1×). Vysvětlí, že appka je consent-gated,
/// a nabídne přechod na obrazovku souhlasů. Neblokuje používání — CONSENT_ENFORCED
/// je na serveru false. Gate na SharedPreferences klíči (per zařízení).
///
/// Volá se z dashboardu (první obrazovka po přihlášení) přes post-frame callback.
/// Best-effort: jakékoli selhání se jen zaloguje.
bool _introInFlight = false;

Future<void> maybeShowConsentIntro(BuildContext context) async {
  if (_introInFlight) return;
  _introInFlight = true;
  try {
    final prefs = await SharedPreferences.getInstance();
    if (prefs.getBool(_kConsentIntroShownKey) == true) return;
    if (!context.mounted) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Soukromí a vaše data'),
        content: const SingleChildScrollView(
          child: Text(
            'GlucoBite pracuje s citlivými zdravotními daty (glykémie, '
            'inzulín, jídla). Abychom vám mohli počítat statistiky, trendy '
            'a upozornění — a postupně stavět model pro lepší doporučení — '
            'potřebujeme váš vědomý souhlas se zpracováním těchto dat.\n\n'
            'Sdílení je dobrovolné a každý souhlas můžete kdykoli odvolat '
            'v Nastavení → Souhlasy a soukromí dat.\n\n'
            'Tyto informace nenahrazují odbornou péči — o léčbě se vždy '
            'poraďte s lékařem.',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            child: const Text('Rozumím'),
          ),
          FilledButton(
            onPressed: () {
              Navigator.of(ctx).pop();
              ctx.push('/consents');
            },
            child: const Text('Spravovat souhlasy'),
          ),
        ],
      ),
    );
    // Označ jako zobrazené až po zavření (tlačítko i klepnutí mimo) → ukáže se 1×.
    await prefs.setBool(_kConsentIntroShownKey, true);
  } catch (e) {
    debugPrint('[consents] intro prompt failed (non-critical): $e');
  } finally {
    _introInFlight = false;
  }
}
