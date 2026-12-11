/// Text a doporučení pro notifikaci „predikce hypoglykémie" (id 31).
///
/// ⛔⛔ TENHLE SOUBOR NEPOČÍTÁ PREDIKCI. Predikci (`current + rate * 30`)
/// i podmínky, kdy se vůbec střílí (klesající trend, IOB, cooldown), drží
/// dál `BackgroundCgmService` — ⭐ **matematika se tímhle souborem NEMĚNÍ.**
/// Rozhoduje se tu jediná věc: **CO SMÍ UŽIVATEL VIDĚT.**
///
/// ─────────────────────────────────────────────────────────────────────────
/// ## PROČ TOHLE VZNIKLO (7. 9. 2026, ⚠️ SKUTEČNÝ PROVOZ)
///
/// Majiteli dorazily ráno tyhle dvě notifikace:
/// ```
/// 8:02  ⏬ Rychlý pokles glykémie — 10.0 mmol/L (-0.33/min)
/// 8:06  🔴 POZOR: predikce hypo -0.2 za ~30 min!
///       Aktuálně: 10.0 mmol/L
///       Doporučení: ~14 g rychlých sacharidů
/// ```
/// ⛔ **Glykémie −0,2 mmol/L je fyzikálně nemožná** (a `0,1` z téhož výpočtu
/// taky — žádný senzor takovou hodnotu nevydá). Z toho vymyšleného čísla se
/// pak přes `(3,9 − predikce) / 0,3` odvodilo **14 g rychlých sacharidů —
/// při aktuální glykémii 10,0 mmol/L.**
///
/// Majitel to komentoval a **výslovně schválil opravu**:
/// > *„jednak je kravina, aby mi aplikace doporučovala jíst sacharidy, jakmile
/// > je CGMko nad dejme tomu 6,5 nebo 7 řekněme… stejně tak záporné CGM je
/// > kravina… takže všechno oprav, aby to dávalo smysl."*
///
/// ⭐ Schválený rozsah je **přesně tenhle**: (1) nezobrazovat fyzikálně nemožné
/// číslo, (2) nedoporučovat sacharidy při vysoké glykémii.
/// ⛔ **Poplach jako takový se NERUŠÍ** — varování o prudkém poklesu je
/// užitečné a ve stejné situaci pořád dorazí, jen bez fabulace.
///
/// ─────────────────────────────────────────────────────────────────────────
/// ## ROZHODNUTÍ 1 — ⛔ číslo se NEVYMÝŠLÍ (nikoli „ořezává")
///
/// Zvažované cesty byly tři: (a) místo čísla slovní varování, (b) ořezat na
/// podlahu a označit `≤`, (c) zkrátit horizont.
///
/// ⭐ Zvoleno **(a)**. Ořez na podlahu (b) by z fabulace udělal *uvěřitelnou*
/// fabulaci — „2,2 za 30 min" vypadá jako měření, ale je to pořád jen konec
/// úsečky proložené dvěma body. Zkrácení horizontu (c) je **jiný model**, a na
/// ten se podle pravidla projektu nesahá bez doktorky.
/// 📌 Je to tentýž postoj, který v projektu už jednou padl u extrapolace druhé
/// (pizza) dávky: **„radši žádné číslo než vymyšlené"** — mimo naměřený rozsah
/// se číslo NEUKÁŽE a řekne se proč (`docs/CLAUDE-KNOWLEDGE-GOTCHAS.md`,
/// „Druhá (pizza) dávka — OPRAVA CHYBY ve výpočtu").
///
/// **Podlaha [minPlausibleMmol] = 2,2 mmol/L** — ⛔ není to vycucaná
/// konstanta: je to **dolní mez, kterou vůbec vydají oba podporované senzory**
/// (Dexcom G6/G7/ONE+ i FreeStyle Libre hlásí pod ní jen „LOW", ne číslo).
/// Předpověď pod touhle mezí tedy tvrdí něco, co by appka nedokázala ani
/// naměřit. ⇒ místo čísla přijde slovní varování.
///
/// ─────────────────────────────────────────────────────────────────────────
/// ## ROZHODNUTÍ 2 — ⛔ gramáž se neukáže při vysoké glykémii
///
/// Majitel řekl „nad 6,5 nebo 7". ⭐ **Nezadrátoval jsem ani jedno z těch
/// čísel.** Mez se předává v [carbsAdviceMaxMmol] a volající ji bere
/// z **uživatelova vlastního nastavení** — `PrefKeys.notifRisingThreshold`
/// („varuj mě, když stoupám nad …"), jehož výchozí hodnota je
/// `PrefKeys.defaultRisingThreshold` = **6,5 mmol/L**, tedy přesně to, co
/// majitel jmenoval.
///
/// ⭐ **Proč zrovna tenhle práh a ne horní mez cílového rozmezí:** horní mez
/// (`notif_high_threshold`) má výchozí **10,0** — v popisovaném incidentu byla
/// glykémie **rovných 10,0**, takže by ta brána ⛔ **vůbec nezasáhla**.
/// „Práh stoupání" je naopak přesně ta hodnota, u které si uživatel sám řekl
/// *„odsud nahoru už mi glykémie neroste dobře"*, a je editovatelná
/// v Nastavení → Notifikace. ⇒ ⛔ žádná nová konstanta, ⛔ žádné druhé zrcadlo.
///
/// ⛔ **Když se gramáž neukáže, notifikace pořád varuje** — jen bez čísla.
/// 📌 Sedí to na trvalé pravidlo projektu **„gramáže se NEHÁDAJÍ"** (léčba
/// hypoglykémie v gramech, migrace 0071) a ⛔ nic z tohohle souboru nevstupuje
/// do výpočtu dávky — rescue sacharidy do bolusu nepatří a ani se sem nedávají.
///
/// ⭐ **Vedlejší, ale podstatný důsledek:** gramáž se nově počítá **jen
/// z předpovědi, která je zobrazitelná** (≥ 2,2). Vzorec `(3,9 − p) / 0,3`
/// v tom rozsahu dává 1–6 g ⇒ po `clamp(5, 40)` vždy **5–6 g**. Horní strop 40
/// byl dosažitelný **výhradně přes vymyšlené číslo** (potřeboval by predikci
/// −8,1 mmol/L) — právě tak vzniklo těch „14 g". ⛔ Vzorec ani `clamp` jsem
/// neměnil; jen už do nich nevstupuje nesmysl.
///
/// ─────────────────────────────────────────────────────────────────────────
/// ⛔ **Čistá funkce, žádné I/O ani Flutter** → testovatelná bez zařízení:
/// `test/core/services/hypo_prediction_alert_test.dart`.
library;

import 'package:mobile/core/services/texty_alarmu.dart';

/// Výsledek rozhodnutí „co se ukáže" pro notifikaci id 31.
class HypoPredictionAlert {
  const HypoPredictionAlert({
    required this.title,
    required this.body,
    required this.rawPrediction,
    required this.shownPrediction,
    required this.carbsGrams,
    required this.urgent,
    required this.suppressReason,
  });

  /// Titulek notifikace.
  final String title;

  /// Tělo notifikace (víceřádkové).
  final String body;

  /// ⛔ **Jen pro log/telemetrii, NIKDY pro uživatele.** Surový výsledek
  /// extrapolace — může být i záporný. Posílá se do
  /// `POST /notifications/log`, aby se dalo zpětně vyhodnotit, jak často
  /// dvoubodový odhad ujíždí (`docs/BACKLOG.md` → „PREDIKCE HYPO: NEMOŽNÉ
  /// ČÍSLO A CUKR PŘI 10,0", bod „rychlost ze dvou bodů").
  final double rawPrediction;

  /// Předpověď, kterou uživatel VIDÍ. `null` = ⛔ číslo se vědomě neukazuje
  /// (vyšlo pod [minPlausibleMmol] ⇒ byla by to fabulace).
  final double? shownPrediction;

  /// Doporučená gramáž rychlých sacharidů. `null` = ⛔ vědomě se neuvádí.
  final int? carbsGrams;

  /// Zvýrazněný („červený") titulek. Pod [urgentBelowMmol] nebo když se číslo
  /// neukazuje (prudký pokles = vždy naléhavé).
  final bool urgent;

  /// Proč se gramáž neukázala — `null` když se ukázala.
  /// `'high_glucose'` = glykémie nad uživatelovým prahem stoupání,
  /// `'unreliable_prediction'` = předpověď mimo měřitelný rozsah.
  final String? suppressReason;

  /// Dolní mez, kterou vůbec vydají podporované senzory (Dexcom i Libre
  /// hlásí pod ní „LOW", ne číslo). ⛔ Pod ní se předpověď NEZOBRAZUJE.
  static const double minPlausibleMmol = 2.2;

  /// Pod touhle predikcí je titulek „červený". ⭐ Beze změny oproti stavu
  /// před 7. 9. 2026 (`urgent = predicted < 3.0`).
  static const double urgentBelowMmol = 3.0;

  /// Horizont predikce v minutách. ⛔ Beze změny (30 min) — zkrácení horizontu
  /// by byl JINÝ MODEL, ne oprava chyby.
  static const int horizonMinutes = 30;

  /// Postav notifikaci, nebo vrať `null`, když není co hlásit.
  ///
  /// [current] aktuální glykémie (mmol/L), [ratePerMin] naměřený trend
  /// (mmol/L za minutu, záporný = klesá), [iob] inzulín na palubě (nepovinný,
  /// jen do textu), [hypoThreshold] mez, pod kterou je predikce hypo
  /// (volající předává `PrefKeys.defaultLowThreshold` = 3,9 — ⛔ shodně
  /// s chováním před opravou), [carbsAdviceMaxMmol] uživatelův práh stoupání:
  /// nad ním se ⛔ gramáž neuvádí.
  ///
  /// ⛔ Podmínky „trend klesá", „poslední body klesají" a „IOB ≥ 1" zůstávají
  /// na volajícím — tenhle soubor je o TEXTU, ne o spouštěči.
  static HypoPredictionAlert? build({
    required double current,
    required double ratePerMin,
    required double hypoThreshold,
    required double carbsAdviceMaxMmol,
    double? iob,
  }) {
    final raw = current + ratePerMin * horizonMinutes;
    // ⛔ Nic k hlášení: predikce nespadne pod mez hypoglykémie.
    // ⭐ Záměrně `!(raw < …)`, ne `raw >= …`: při `NaN` (rozbitá data ze
    //   senzoru) je obojí `false`, takže tenhle zápis vrátí `null` = mlčí,
    //   zatímco `raw >= …` by pustil dál notifikaci s textem „NaN".
    if (!(raw < hypoThreshold)) return null;

    final displayable = raw >= minPlausibleMmol;
    final shown = displayable ? raw : null;

    // ── Gramáž: DVĚ nezávislé brány, obě musí projít ────────────────────
    // 1) Vysoká glykémie (rozhodnutí 2). ⭐ Má přednost — když je uživatel
    //    vysoko, nesmí zaznít ani „ošetři se".
    // 2) Nezobrazitelná predikce (rozhodnutí 1): gramáž z ní počítaná je
    //    stejná fabulace jako to číslo samo — přesně takhle vzniklo „14 g".
    String? suppressReason;
    if (current > carbsAdviceMaxMmol) {
      suppressReason = 'high_glucose';
    } else if (!displayable) {
      suppressReason = 'unreliable_prediction';
    }

    int? carbs;
    if (suppressReason == null) {
      // ⛔⛔ VZOREC BEZE ZMĚNY (včetně `clamp(5, 40)`) — mění se jen to, že
      // do něj už nevstupuje nemožná hodnota. Viz hlavička souboru.
      // (`.toInt()` je no-op nad `clamp(int, int)` — jen ať nezáleží na
      //  speciálním pravidle typové inference pro `num.clamp`.)
      carbs = ((hypoThreshold - raw) / 0.3).round().clamp(5, 40).toInt();
    }

    final urgent = !displayable || raw < urgentBelowMmol;

    final title = displayable
        ? (urgent
            ? '🔴 POZOR: predikce hypo '
                '${_f(raw)} za ~$horizonMinutes min!'
            : '⚠️ CGM klesá — predikce '
                '${_f(raw)} za ~$horizonMinutes min')
        // ⛔ ŽÁDNÉ ČÍSLO. Slovní varování — viz rozhodnutí 1.
        : '🔴 POZOR: prudký pokles — hrozí hypoglykémie';

    final lines = <String>[
      'Aktuálně: ${_f(current)} mmol/L'
          '${iob != null ? " | IOB: ${_f(iob)} U" : ""}',
    ];

    if (!displayable) {
      // ⭐ Rychlost je NAMĚŘENÁ veličina (tutéž ukazuje i varování „rychlý
      // pokles"), takže ji uvést smíme — na rozdíl od predikce z ní odvozené.
      lines.add(
        'Měřený pokles ${_f2(ratePerMin.abs())} mmol/L/min. '
        'Předpověď neuvádím — vyšla mimo měřitelný rozsah senzoru.',
      );
    }

    if (suppressReason == 'high_glucose') {
      lines.add(
        'Sacharidy zatím nedoporučuji — glykémie je nad '
        '${_f(carbsAdviceMaxMmol)} mmol/L. Sledujte vývoj a v případě '
        'potřeby se změřte.',
      );
    } else if (suppressReason == 'unreliable_prediction') {
      lines.add(
        'Gramáž neuvádím — při takhle prudkém poklesu není odhad '
        'spolehlivý. Změřte se a řiďte se svým plánem pro hypoglykémii.',
      );
    } else {
      lines.add('Doporučení: ~${carbs}g rychlých sacharidů');
    }

    return HypoPredictionAlert(
      title: title,
      body: lines.join('\n'),
      rawPrediction: raw,
      shownPrediction: shown,
      carbsGrams: carbs,
      urgent: urgent,
      suppressReason: suppressReason,
    );
  }

  // 🔢 Z5 (28. 10. 2026): desetinná ČÁRKA jako ostatní notifikace
  // (K-U14-2, `alarmMmol`). ⛔ Jen zobrazení — hodnoty, zaokrouhlení,
  // podmínky, text věty, kanál ani id beze změny.
  static String _f(double v) => alarmMmol(v);

  static String _f2(double v) => v.toStringAsFixed(2).replaceAll('.', ',');
}
