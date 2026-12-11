/// Re-consent (D-01, 2026-08) — rozhodovací logika „má se uživatel znovu
/// zeptat na souhlas?".
///
/// KONTEXT: server v `GET /api/v1/consents` u každého účelu vrací
/// `needs_reconsent = true`, když je AKTIVNÍ verze textu novější než ta, na
/// kterou uživatel kdysi kýval. Do 2026-08 to mobil nikdy nepřečetl → po bumpu
/// znění 2.0 → 3.0 se v appce neobjevilo nic a auditní stopa říkala „granted
/// v2", zatímco appka zobrazovala v3. To je blokátor klinické studie: platí
/// souhlas s tím textem, který člověk **skutečně viděl**.
///
/// ČTYŘI ZÁSADY, které tahle třída drží (a testy je hlídají):
///  1. **Nic neblokuje.** Je to čistě čtecí kontrola volaná z dashboardu.
///     Alarmy, CGM a background služba na ni nikde nečekají — souhlas se týká
///     sdílení dat, ne toho, že appka v noci vzbudí hypoglykémie.
///  2. **Fail-open.** Cokoli selže (offline, 401, divný tvar odpovědi, chybějící
///     texty) ⇒ [check] vrátí `null` a appka se chová jako dosud.
///  3. **Odvolání je plnohodnotná volba.** Tahle vrstva jen říká „zeptej se";
///     odpovědi „souhlasím" i „odvolávám" jsou rovnocenné a obě se počítají
///     jako rozhodnutí.
///  4. **Neotravuje donekonečna.** Rozhodnutý účel se pro danou verzi už
///     nenabízí a celý dotaz má strop [maxPromptsPerVersion] + odstup
///     [minPromptInterval]. Odklikávání naslepo snižuje kvalitu souhlasu.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/reconsent_notifikace.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';

/// Jeden účel, na který se ptáme, i s TEXTEM ze serveru.
class ReconsentItem {
  const ReconsentItem({
    required this.purpose,
    required this.text,
    required this.grantedVersion,
    this.currentlyGranted = true,
  });

  final String purpose;

  /// Aktuální znění ze serveru (nikdy ne natvrdo z appky).
  final ConsentTextEntry text;

  /// Verze, na kterou uživatel kýval dřív (může být null u starých záznamů).
  final int? grantedVersion;

  /// T1-16 / O8 A (29. 9. 2026): je souhlas **teď** udělený?
  ///
  /// `true` = klasický re-consent (udělený, ale na starší znění).
  /// `false` = souhlas chybí nebo je odvolaný, a přesto se sbírá (server
  /// `_doplnit_obnoveni_sberu`, typicky nový uživatel s Dexcomem) ⇒ obrazovka
  /// ⛔ nesmí tvrdit „text, na který jste kdysi kývl(a), se změnil".
  /// Výchozí `true` = chování jako dřív.
  final bool currentlyGranted;
}

/// Co má obrazovka ukázat. Nikdy není prázdný — když není co ukazovat,
/// [ReconsentService.check] vrátí rovnou `null`.
class ReconsentPrompt {
  const ReconsentPrompt({
    required this.version,
    required this.locale,
    required this.items,
    this.lhuta = const LhutaObnoveni(),
  });

  /// **Globální** verze textů ze serveru.
  ///
  /// ⚖️ UX02 (V3-F): při `grant` se ⛔ neposílá napřímo — posílá se
  /// [verzePolozky] (verze **zobrazeného účelu**). Globální číslo je jen
  /// záchrana pro starší server, který per-účel verzi neposílá, a klíč
  /// připomínek (`ReconsentNotifikace`).
  final int version;

  /// Jazyk, ve kterém server texty skutečně vydal.
  final String locale;

  final List<ReconsentItem> items;

  /// ⏱️ Lhůta a následek — ⭐ **ze serveru**.
  ///
  /// 🔴 19. 9. 2026: do dneška tahle informace v celém dialogu ⛔ **nebyla**.
  /// Člověk mohl dostat tři výzvy *„potvrďte nové znění"*, ⛔ ani jednou se
  /// nedozvědět, že na to má lhůtu, a pak mu něco přestalo fungovat.
  /// ⭐⭐ *Souhlas, u kterého jsme zamlčeli následek, ⛔ není informovaný.*
  ///
  /// ⛔ Výchozí = **vypnuto** ⇒ dialog o zastavení ⛔ nepromluví ani slovo.
  /// ⭐⭐ *Nesmíme hrozit něčím, co neuděláme.*
  final LhutaObnoveni lhuta;

  /// ⚖️ UX02: verze znění, které člověk u [item] **opravdu vidí** — ta se
  /// posílá při `grant` a podle ní se klíčuje „rozhodnuto / zobrazeno".
  ///
  /// ⭐ Verze účelu ze serveru; ❔ starší server ji neposílá ⇒ globální
  /// [version] (⛔ přesně jako dosud).
  int verzePolozky(ReconsentItem item) => item.text.version ?? version;
}

typedef PrefsLoader = Future<SharedPreferences> Function();

class ReconsentService {
  ReconsentService({
    required ConsentsRepository repository,
    PrefsLoader? prefsLoader,
    DateTime Function()? now,
  })  : _repo = repository,
        _prefsLoader = prefsLoader ?? SharedPreferences.getInstance,
        _now = now ?? DateTime.now;

  final ConsentsRepository _repo;
  final PrefsLoader _prefsLoader;
  final DateTime Function() _now;

  /// Kolikrát nejvýš se pro jednu verzi textů zeptáme, když uživatel dotaz
  /// zavře bez rozhodnutí. Pak už mlčíme — souhlasy zůstávají dostupné
  /// v Nastavení → Souhlasy a soukromí dat.
  static const int maxPromptsPerVersion = 3;

  /// Minimální odstup mezi dvěma dotazy na tutéž verzi (uživatel appku otevírá
  /// klidně 20× denně — bez tohohle by to byl obtěžující popup).
  static const Duration minPromptInterval = Duration(hours: 20);

  /// „Rozhodnuto" — seznam účelů pod klíčem **verze toho účelu** ⇒ fakticky
  /// klíč (účel, verze). ⭐ Tvar klíče se ⛔ nemění: záznamy ze starší APK
  /// (psané pod globální verzí, která se dnes u všech účelů rovná verzi
  /// účelu) platí dál.
  static String decidedKey(int version) => 'reconsent_decided_v$version';

  /// ⚠️ **Starý** (globální) čítač zobrazení. Nová appka ho ⛔ nepíše
  /// (kromě [markShown] bez položek), jen **čte** — u účelu, jehož verze se
  /// rovná globální, aby se po aktualizaci APK nezačalo počítat od nuly.
  static String shownCountKey(int version) => 'reconsent_shown_count_v$version';
  static String lastShownKey(int version) => 'reconsent_last_shown_v$version';

  /// ⚖️ UX02: čítač a čas zobrazení per (účel, verze). 🔴 Dřív byl jen
  /// globální ⇒ změna textu jednoho účelu (6) při globálu 5 by zdědila
  /// vyčerpaný strop z dřívějška a ⛔ nikdo by se nezeptal.
  static String shownCountKeyUcelu(String purpose, int version) =>
      'reconsent_shown_count_${purpose}_v$version';
  static String lastShownKeyUcelu(String purpose, int version) =>
      'reconsent_last_shown_${purpose}_v$version';

  /// Vrátí, na co se zeptat — nebo `null`, když se ptát nemá.
  ///
  /// NIKDY nehází výjimku a nikdy netrvá „napořád" (síťové timeouty řeší Dio).
  ///
  /// [userInitiated] = uživatel si nové znění vyžádal SÁM (tlačítko v
  /// Nastavení → Souhlasy). Pak neplatí ani frekvenční strop, ani lokální
  /// značka „už rozhodnuto" — ptá se on nás, ne my jeho.
  Future<ReconsentPrompt?> check({
    String locale = 'cs',
    bool userInitiated = false,
  }) async {
    ConsentSnapshot snapshot;
    try {
      // ⭐ `getSnapshot` místo `getStates` — přinese i blok `lhuta` ⭐ ze
      // **stejného volání**. ⛔ Druhý dotaz by se dřív nebo později vynechal
      // a dialog by ukazoval odpočet, který už neplatí.
      // ⭐⭐ *Dva seznamy téhož se vždycky rozejdou.*
      snapshot = await _repo.getSnapshot();
    } catch (e) {
      // Offline / 401 / server mimo ⇒ NIC neblokuj, chovej se jako dosud.
      debugPrint('[reconsent] stav souhlasů se nepodařilo načíst: $e');
      return null;
    }
    final states = snapshot.states;

    final pending = states.where((s) => s.needsReconsent).toList();
    if (pending.isEmpty) return null;

    ConsentTexts texts;
    try {
      texts = await _repo.getTexts(locale: locale);
    } catch (e) {
      debugPrint('[reconsent] texty souhlasů se nepodařilo načíst: $e');
      return null;
    }
    // Bez textů ze serveru se ptát NESMÍME — uživatel by odsouhlasil něco,
    // co mu appka neukázala.
    if (!texts.isAvailable) return null;
    final version = texts.version!;

    // ⚖️ UX02 (V3-F): „rozhodnuto" i frekvenční strop se počítají per
    // (účel, VERZE TOHO ÚČELU). 🔴 Dřív se klíčovalo jen globální verzí ⇒
    // po změně textu jednoho účelu (6 při globálu 5) by ho zablokovalo
    // staré „rozhodnuto v5" nebo vyčerpaný strop z dřívějška.
    SharedPreferences? prefs;
    if (!userInitiated) {
      try {
        prefs = await _prefsLoader();
      } catch (e) {
        // Prefs nejdou (exotické) — ptát se smíme, jen bez stropu.
        debugPrint('[reconsent] prefs nedostupné: $e');
      }
    }

    final items = <ReconsentItem>[];
    for (final s in pending) {
      final text = texts.byPurpose[s.purpose];
      if (text == null) continue; // není co ukázat → přeskoč
      final verze = text.version ?? version;
      if (prefs != null && _uzNeptat(prefs, s.purpose, verze, version)) {
        continue;
      }
      items.add(ReconsentItem(
        purpose: s.purpose,
        text: text,
        grantedVersion: s.version,
        currentlyGranted: s.granted,
      ),);
    }
    if (items.isEmpty) return null;

    // 🔴🔴 TADY BYLO PLÁNOVÁNÍ NOTIFIKACÍ — a ⛔ NESMÍ TU BÝT.
    //
    // 19. 9. 2026 jsem sem dal `ReconsentNotifikace.naplanujJednou(...)`.
    // ⇒ Spadly tři testy. Příčina ⛔ nebyla v testech:
    //
    //   **`check()` je podle zásady č. 1 v hlavičce téhle třídy „čistě
    //   čtecí kontrola". Plánování ale ZAPISUJE do SharedPreferences** —
    //   tedy do téhož úložiště, ze kterého si `check()` o dva řádky výš
    //   čte frekvenční strop. Dvě asynchronní cesty nad jedním klíčem.
    //
    // ⭐⭐ *Vedlejší účinek ve funkci, jejíž dokumentace tvrdí, že žádný
    // nemá, je chyba ⛔ i když zrovna projde.*
    //
    // ⇒ Plánuje se ⭐ tam, kde se **opravdu ptáme** — v `maybeShowReconsent`
    // hned po `markShown()`. ⛔ Sem to ⛔ nevracet.

    return ReconsentPrompt(
      version: version,
      locale: texts.locale,
      items: items,
      lhuta: snapshot.lhuta,
    );
  }

  /// Má se účel [purpose] ve verzi [verze] přeskočit? (už rozhodnuto /
  /// vyčerpaný strop / krátce po posledním dotazu). ⛔ Nikdy nehází —
  /// chyba prefs ⇒ `false` (ptát se smíme, jen bez stropu).
  bool _uzNeptat(
    SharedPreferences prefs,
    String purpose,
    int verze,
    int globalni,
  ) {
    try {
      final decided = prefs.getStringList(decidedKey(verze)) ?? const <String>[];
      if (decided.contains(purpose)) return true;

      var shown = prefs.getInt(shownCountKeyUcelu(purpose, verze)) ?? 0;
      DateTime? last = _parseTime(prefs.getString(lastShownKeyUcelu(purpose, verze)));
      // ⭐ Zpětná kompatibilita: starší APK počítala zobrazení jen pod
      // globální verzí. U účelu, jehož verze se s ní shoduje (= dnešní stav
      // všech účelů), se ten čítač ⛔ nezahazuje.
      if (verze == globalni) {
        final stary = prefs.getInt(shownCountKey(globalni)) ?? 0;
        if (stary > shown) shown = stary;
        final staryCas = _parseTime(prefs.getString(lastShownKey(globalni)));
        if (staryCas != null && (last == null || staryCas.isAfter(last))) {
          last = staryCas;
        }
      }
      if (shown >= maxPromptsPerVersion) return true;
      if (last != null &&
          _now().toUtc().difference(last.toUtc()) < minPromptInterval) {
        return true;
      }
      return false;
    } catch (e) {
      debugPrint('[reconsent] prefs nečitelné: $e');
      return false;
    }
  }

  static DateTime? _parseTime(String? raw) =>
      raw == null ? null : DateTime.tryParse(raw);

  /// Zaznamenej, že jsme se ZEPTALI (počítadlo + čas). Best-effort.
  ///
  /// ⚠️ Starý tvar — jen **globální** čítač. Appka od V3-F volá
  /// [markPromptShown]; tahle metoda zůstává kvůli zpětné kompatibilitě
  /// (a existujícím testům frekvenčního stropu).
  Future<void> markShown(int version) async {
    try {
      final prefs = await _prefsLoader();
      final shown = prefs.getInt(shownCountKey(version)) ?? 0;
      await prefs.setInt(shownCountKey(version), shown + 1);
      await prefs.setString(
        lastShownKey(version),
        _now().toUtc().toIso8601String(),
      );
    } catch (e) {
      debugPrint('[reconsent] markShown selhal (nekritické): $e');
    }
  }

  /// ⚖️ UX02: zaznamenej zobrazení **per (účel, verze)** pro každou položku
  /// dotazu. Best-effort.
  Future<void> markPromptShown(ReconsentPrompt prompt) async {
    try {
      final prefs = await _prefsLoader();
      final ted = _now().toUtc().toIso8601String();
      for (final item in prompt.items) {
        final verze = prompt.verzePolozky(item);
        final klic = shownCountKeyUcelu(item.purpose, verze);
        final shown = prefs.getInt(klic) ?? 0;
        await prefs.setInt(klic, shown + 1);
        await prefs.setString(lastShownKeyUcelu(item.purpose, verze), ted);
      }
    } catch (e) {
      debugPrint('[reconsent] markPromptShown selhal (nekritické): $e');
    }
  }

  /// Zaznamenej, že se uživatel pro daný účel VĚDOMĚ rozhodl — ať už souhlasil,
  /// nebo odvolal. Pro tuhle verzi se ho už neptáme.
  ///
  /// Server sám po rozhodnutí `needs_reconsent` zhasne (grant zapíše novou
  /// verzi, revoke shodí status). Tenhle lokální záznam je druhá pojistka pro
  /// případ, kdy server odpoví jinak, než čekáme.
  Future<void> markDecided(int version, String purpose) async {
    try {
      final prefs = await _prefsLoader();
      final key = decidedKey(version);
      final current = prefs.getStringList(key) ?? const <String>[];
      if (current.contains(purpose)) return;
      await prefs.setStringList(key, <String>[...current, purpose]);
    } catch (e) {
      debugPrint('[reconsent] markDecided selhal (nekritické): $e');
    }
    // 🔔 19. 9. 2026: ⭐ ZRUŠIT naplánované připomínky.
    //
    // 🔴 Bez tohohle by člověku, který souhlas před hodinou potvrdil, za pár
    // dní přišlo *„zítra pozastavíme…"*. ⭐⭐ *Notifikace, která lže o stavu,
    // je horší než žádná — učí ignorovat i ty pravdivé.*
    //
    // ⚠️ Ruší se **všechny tři** najednou, i když se člověk rozhodl jen
    // o jednom účelu. Je to schválně: text připomínky mluví o lhůtě jako
    // celku a ⛔ přeplánovat ho per účel by znamenalo druhý seznam téhož.
    // ⭐ Kdo zbytek nevyřídil, uvidí ho v appce i na trvalém pásku.
    //
    // 🔴 ⛔ `unawaited`, ⛔ NE `await` — a ⛔ není to kosmetika:
    // rušení sahá na notifikační plugin (platform channel). V testu ten
    // kanál ⛔ nikdy neodpoví ⇒ `await` **zablokoval zavření obrazovky**
    // a dva widget testy skončily na *„Found 0 widgets with text
    // 'dashboard'"*. A v appce by to bylo totéž na pomalém telefonu.
    // ⭐⭐ *Rozhodnutí o souhlasu ⛔ nesmí čekat na notifikaci.*
    unawaited(ReconsentNotifikace.zrus());
  }
}
