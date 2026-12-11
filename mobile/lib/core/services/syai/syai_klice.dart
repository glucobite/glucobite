/// 🔌 SYAI (vlna Syai + R1 + Tvůj server, S0, 27. 10. 2026): JEDINÉ místo
/// s klíči, cestami a konstantami příjmu glykémie z oficiální aplikace Syai.
///
/// ## Proč samostatný soubor (S0)
/// Konstanty potřebují TŘI strany, které spolu jinak nesdílí kód:
///   * Kotlin přijímač `SyaiBroadcastReceiver.kt` (cesty k souborům — musí
///     sedět ZNAK NA ZNAK s konstantami tady; hlídá test
///     `syai_kontrakt_kotlin_dart_2026_10_27_test.dart`),
///   * krok fronty v tiku na pozadí (`background_cgm_service.dart`, fáze 2),
///   * úklid přepnutí účtu / serveru (`account_switch_cleanup.dart`, vlastník
///     agent M) — ten odsud bere [SyaiKlice.prefKlice] a
///     [SyaiKlice.souboryKUklidu], ať Syai stav cizího člověka nezůstane
///     dalšímu účtu (runbook vlny §3.3, Q3).
///
/// ## Jak příjem funguje (runbook vlny §3.5, runbook Syai §10.4)
/// appka Syai → Android Intent broadcast → Kotlin přijímač (jen tvar zprávy,
/// ⛔ Flutter, ⛔ DB, ⛔ síť) → fronta `filesDir/syai/fronta.jsonl` (JEN
/// přidávání) → tik na pozadí čte „vše novější než kurzor" → Drift
/// (`source = syai_app`) → dnešní alarmy → server.
///
/// ⚖️ Akce a tvar zprávy jsou FAKTA zjištěná z dokumentace AndroidAPS
/// (runbook Syai §10.1). ⛔ Žádný kód odtud — přijímač je napsaný od nuly.
///
/// ⛔ ID zdroje ([SyaiKlice.idZdroje]) a hodnota sloupce `source`
/// ([SyaiKlice.zdrojGlykemie]) se už NIKDY nemění — pod nimi data leží na
/// serveru i v telefonu (runbook vlny §3.4).
library;

import 'package:mobile/core/constants/glukoza_jednotky.dart'; // jedna konstanta (27. 10.)

/// Konstanty příjmu Syai. Jen hodnoty, žádná logika.
class SyaiKlice {
  SyaiKlice._();

  // ── Identita zdroje (kontrakt server ↔ mobil, §3.4) ─────────────────────

  /// ID zdroje v registru (`CgmSourceRegistry`, server `CgmSourceGuard.id`,
  /// preference priority). ⛔ NIKDY nepřejmenovat.
  static const String idZdroje = 'syai';

  /// Hodnota `glucose_readings.source`. ⛔ NIKDY nepřejmenovat.
  static const String zdrojGlykemie = 'syai_app';

  /// Popisek pro uživatele (vlastní jméno, nepřekládá se).
  static const String popisek = 'Syai';

  /// Model senzoru (životnost 14 dní, rodina `syai`).
  static const String modelSenzoru = 'syai_tag';

  /// Hodnota `sensor_type` z průvodce prvního spuštění (volba ZDROJE).
  static const String typSenzoruPruvodce = 'syai';

  /// Předpona `idempotency_key`: `syai_{date_ms ~/ 1000}` (deterministický,
  /// telefon je jediný zapisovatel; server deduplikuje podle klíče).
  static const String predponaIdempotence = 'syai_';

  /// Deterministický klíč idempotence pro měření v čase [dateMs] (epoch ms).
  static String idempotencyKey(int dateMs) =>
      '$predponaIdempotence${dateMs ~/ 1000}';

  // ── Broadcast (fakta z AndroidAPS, runbook Syai §10.1) ──────────────────

  /// Akce Intentu, kterou posílá oficiální aplikace Syai.
  static const String akceBroadcastu =
      'info.nightscout.androidaps.action.SYAI_TAG_APP';

  /// Balíček oficiální aplikace Syai (odesílatel).
  static const String balicekSyai = 'com.syai.tag';

  // ── Soubory v `filesDir` (Kotlin `context.filesDir` = Dart
  //    `getApplicationSupportDirectory()` na Androidu) ─────────────────────

  /// Podsložka `filesDir`, kde žije všechno ze Syai.
  static const String slozka = 'syai';

  /// Brána „Syai zapnuto": soubor EXISTUJE ⇒ přijímač zprávu zapíše; neexistuje
  /// ⇒ zprávu zahodí a nic nezapisuje (ani čítač). Vlastní malý soubor místo
  /// `FlutterSharedPreferences`, ať se nepereme s cache pluginu (§3.5).
  static const String souborZapnuto = 'zapnuto';

  /// Fronta měření — JSON na řádek, JEN přidávání (Kotlin). Dart ji ⛔ nikdy
  /// nepřepisuje ani nezkracuje (⛔ destruktivní „vyber a zkrať", K-VLNA-4).
  static const String souborFronta = 'fronta.jsonl';

  /// PRVNÍ starý díl fronty (číslo 1). Když [souborFronta] přeroste
  /// [maxBajtuDiluFronty], Kotlin ho ATOMICKY přejmenuje na
  /// `fronta.<N>.jsonl` (N = nejvyšší existující + 1 ⇒ ⛔ nic nepřepíše)
  /// a začne nový. Dart čte VŠECHNY díly (nejnovější první) a filtruje
  /// kurzorem.
  static const String souborFrontaStara = 'fronta.1.jsonl';

  /// Předpona / přípona starých dílů `fronta.<N>.jsonl` (V-1, 27. 10. 2026).
  static const String predponaDilu = 'fronta.';
  static const String priponaDilu = '.jsonl';

  /// Čítače přijímače (přijato / zahozeno tvar …) — jen diagnostika, ⛔ hodnoty.
  static const String souborCitace = 'citace.json';

  /// V-1 (a): poslední připsané `date` (jedno číslo na řádek) — přijímač
  /// podle nich nepřipisuje měření, které už ve frontě je.
  static const String souborPripsano = 'pripsano.txt';

  /// Předpona odložené fronty (třetí pojistka přepnutí účtu, V-3).
  static const String predponaZachrany = 'zachrana_';

  /// Velikost jednoho dílu fronty, po které Kotlin díl otočí. ~190 B na
  /// řádek ⇒ ~1 050 různých měření ≈ 3,6 dne při 5min kadenci (V-1 (a):
  /// každé měření jen jednou). Díly se mažou JEN potvrzené oběma kurzory.
  static const int maxBajtuDiluFronty = 200000;

  /// V-1 (b): očekávaný strop starých dílů (20 × 200 kB ≈ 70 dní). Víc ⇒
  /// ⛔ nemazat, ale ŘÍCT (DK11: stránka Syai, diagnostika) — znamená to, že
  /// se měření dlouho nedostala na server ani do lokální DB.
  static const int maxDiluFronty = 20;

  /// V-1 (b): starý díl se smaže nejdřív tak dlouho po posledním příjmu
  /// (alarm čte okno 12 h — rezerva).
  static const Duration minStariDiluKSmazani = Duration(hours: 24);

  // ── Pole jednoho řádku fronty (Kotlin zapisuje, Dart čte) ───────────────

  /// Čas měření (epoch ms) — `date` ze zprávy Syai.
  static const String poleDate = 'date';

  /// Hodnota v mg/dL — `sgv` ze zprávy Syai (konvence Nightscout, ❔ ověřit
  /// na telefonu v SYAI-2: ~100 = mg/dL, ~5,5 = mmol/L).
  static const String poleSgv = 'sgv';

  /// Šipka trendu od Syai (jen zobrazení / porovnání, ⛔ do výpočtu dávky).
  static const String poleDirection = 'direction';

  /// Odesílatel (Android 14+ `getSentFromPackage`, jinak `null`).
  static const String poleOdesilatel = 'odesilatel';

  /// SHA-256 otisk podpisu NAINSTALOVANÉ `com.syai.tag` v okamžiku příjmu
  /// (malá hex písmena, víc podepisujících ⇒ seřazené a spojené čárkou);
  /// `null` = appka Syai není nainstalovaná / není vidět.
  static const String polePodpis = 'podpis_sha256';

  /// Čas přijetí (epoch ms) — MONOTÓNNÍ v rámci fronty (Kotlin hlídá, že
  /// každý další řádek má větší číslo). Podle něj jde kurzor, ne podle
  /// `date` — jinak by se ztratil pozdě doručený backfill starších měření.
  static const String polePrijato = 'prijato';

  // ── Klíče SharedPreferences (§3.3) ──────────────────────────────────────

  /// bool, výchozí `false` — uživatel Syai zapnul (potvrzením). Zrcadlo
  /// souboru [souborZapnuto] pro Dart (UI, tik, živost).
  static const String prefZapnuto = 'syai_enabled';

  /// int epoch ms — kdy uživatel Syai zapnul („čekám na první hodnotu",
  /// DK11: nepřišla do [mlciPo] ⇒ appka řekne proč).
  static const String prefZapnutoOd = 'syai_enabled_at';

  /// String — očekávaný otisk podpisu `com.syai.tag` (uložený při zapnutí /
  /// z první hodnoty, nebo z buildu [otiskZKonfigurace]).
  /// ⛔ Synchronizovat na server.
  static const String prefOtiskPodpisu = 'syai_signer_sha256';

  /// String — stav ověření: [stavOvereniOk] / [stavOvereniVarovani].
  static const String prefVarovaniStav = 'syai_varovani_stav';

  /// int epoch ms — kdy naposledy odešla notifikace varování (max 1× / 24 h).
  static const String prefVarovaniCas = 'syai_varovani_cas';

  /// int epoch ms — čas MĚŘENÍ poslední převzaté hodnoty (živost, hlídač).
  static const String prefPosledniHodnotaTs = 'syai_posledni_hodnota_ts';

  /// int — kurzor fronty: největší [polePrijato] už převzatého řádku.
  /// (Název klíče z kontraktu §3.3; obsah = čas PŘIJETÍ, viz [polePrijato].)
  static const String prefKurzor = 'syai_kurzor_date';

  /// int — kurzor přenosu fronta → lokální DB v POPŘEDÍ (`SyaiDoDb`).
  /// Samostatný: push z pozadí posouvá [prefKurzor] jen po potvrzení serverem.
  static const String prefKurzorDb = 'syai_kurzor_db';

  /// int — V-2 (27. 10. 2026): řádky fronty s `prijato` ≤ hranice patří
  /// PŘEDCHOZÍMU účtu (úklid přepnutí je nesměl smazat). `SyaiFronta.vyber`
  /// je ⛔ nevrací (alarm, DB, push). ⚠️ ZÁMĚRNĚ NENÍ v [prefKlice]: úklid
  /// ji přepíše, nesmaže.
  static const String prefHranicePrijato = 'syai_hranice_prijato';

  /// String — B-2 (27. 10. 2026): podpora Syai na serveru podle
  /// `version-info` `modules.cgm_syai` (`<origin>|<1/0>|<ms ověření>`).
  static const String prefServerPodpora = 'syai_server_cgm_syai';

  /// String — B-2: proč push Syai stojí ([stavPusheServerBezSyai] /
  /// [stavPusheServerOdmitl] / [stavPusheNevime]); chybí = v pořádku.
  static const String prefStavPushe = 'syai_push_stav';

  /// int epoch ms — ⭐ V-4 diagnostika (29. 10. 2026, DK11): od kdy se
  /// zápis hodnot Syai do lokální DB nedaří (`syai_db_zapis`); chybí =
  /// v pořádku. Hodnoty zůstávají ve frontě a zkouší se znovu.
  static const String prefDbZapisChybaOd = 'syai_db_zapis_chyba_od';

  /// int — V-4: kolik hodnot při posledním pokusu čekalo na zápis do DB.
  static const String prefDbZapisChybaPocet = 'syai_db_zapis_chyba_pocet';

  /// Všechny klíče SharedPreferences Syai — pro úklid přepnutí účtu /
  /// serveru (agent M, `account_switch_cleanup.dart`).
  static const List<String> prefKlice = <String>[
    prefZapnuto,
    prefZapnutoOd,
    prefOtiskPodpisu,
    prefVarovaniStav,
    prefVarovaniCas,
    prefPosledniHodnotaTs,
    prefKurzor,
    prefKurzorDb,
    prefServerPodpora,
    prefStavPushe,
    prefDbZapisChybaOd,
    prefDbZapisChybaPocet,
  ];

  /// Soubory v `filesDir/[slozka]` k úklidu. ⭐ POŘADÍ JE ZÁMĚRNÉ: nejdřív
  /// brána [souborZapnuto] (přijímač pak už nic nepřidá), teprve potom fronta.
  /// Staré díly `fronta.<N>.jsonl` nad 1 se mažou podle
  /// výpisu složky (`SyaiNastaveni.smazVse`).
  static const List<String> souboryKUklidu = <String>[
    souborZapnuto,
    souborFronta,
    souborFrontaStara,
    souborCitace,
    souborPripsano,
  ];

  /// Hodnoty [prefStavPushe] (B-2).
  static const String stavPusheServerBezSyai = 'server_bez_syai';
  static const String stavPusheServerOdmitl = 'server_odmitl_zdroj';
  static const String stavPusheNevime = 'nevime';

  /// B-2: jak dlouho věřit uloženému `cgm_syai` (pak nové `version-info`).
  static const Duration platnostPodporyAno = Duration(hours: 6);
  static const Duration platnostPodporyNe = Duration(hours: 1);

  /// Hodnoty [prefVarovaniStav].
  static const String stavOvereniOk = 'ok';
  static const String stavOvereniVarovani = 'varovani';

  // ── Pravidla (⛔ nová pravidla pro dávku — jen převzatá existující) ─────

  /// Převod mg/dL → mmol/L — JEDNA konstanta celého mobilu ([kMgdlNaMmol],
  /// 18,0; dřív 18,0182 — rozhodnutí majitele 27. 10. 2026 „sjednot to na
  /// jednu konstantu", 18,0).
  static const double mgdlNaMmol = kMgdlNaMmol;

  /// Dolní mez — STEJNÁ jako Dexcom v mobilu (`dexcom_share_service.dart`),
  /// DB CHECK (`models/glucose_reading.py`) a server (`schemas/glucose.py`).
  static const double minMmol = 0.5;

  /// Horní mez — tamtéž.
  static const double maxMmol = 40.0;

  /// Tolerance „z budoucnosti" — STEJNÁ jako server
  /// (`schemas/glucose.py` `MAX_FUTURE_GLUCOSE_SKEW` = 15 min). Měření
  /// s časem dál v budoucnu se odmítne (rozbité hodiny ⇒ hodnota by byla
  /// navždy „nejnovější").
  static const Duration maxPosunDoBudoucnosti = Duration(minutes: 15);

  /// Hlídač stáří: Syai zapnuté a hodnota starší ⇒ „Syai neposílá data"
  /// (15 min = práh „stará data" CGM v celé appce).
  static const Duration mlciPo = Duration(minutes: 15);

  /// Varování neposílat častěji (DK11: nespamovat).
  static const Duration varovaniNejvysJednouZa = Duration(hours: 24);

  /// Věrohodný rytmus: víc než [rytmusMaxMereniVOkne] - 1 RŮZNÝCH měření
  /// v okně [rytmusOkno] ⇒ nevěrohodné (senzor měří à 5 min). Jen VAROVÁNÍ.
  static const Duration rytmusOkno = Duration(minutes: 4);
  static const int rytmusMaxMereniVOkne = 3;

  /// Očekávaný otisk podpisu z konfigurace buildu (`glucobite.config.json`,
  /// klíč `GB_SYAI_SIGNER_SHA256`, runbook §3.1). Prázdný = nezadán ⇒ otisk
  /// se uloží z první přijaté hodnoty.
  static const String otiskZKonfigurace =
      String.fromEnvironment('GB_SYAI_SIGNER_SHA256');
}
