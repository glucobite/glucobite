/// M101: Centralized SharedPreferences keys for notification settings.
///
/// Used by both wizard_page.dart and notifications_page.dart to ensure
/// consistent read/write of the same values.
class PrefKeys {
  PrefKeys._();

  // ── CGM alarm enables ──────────────────────────────────────────
  static const notifLowEnabled = 'notif_low_enabled';
  static const notifHighEnabled = 'notif_high_enabled';
  static const notifRisingEnabled = 'notif_rising_enabled';
  static const notifFallingEnabled = 'notif_falling_enabled';
  static const notifRapidRiseEnabled = 'notif_rapid_rise_enabled';
  static const notifRapidFallEnabled = 'notif_rapid_fall_enabled';
  @Deprecated('Use notifRapidFallEnabled')
  static const notifSlowFallEnabled = 'notif_slow_fall_enabled';
  static const notifSignalLossEnabled = 'notif_signal_loss_enabled';

  // ── CGM alarm thresholds ───────────────────────────────────────
  /// Low glucose threshold (mmol/L). Default 3.9.
  static const notifLowThreshold = 'notif_low_threshold';

  /// High glucose threshold (mmol/L). Default 10.0.
  static const notifHighThreshold = 'notif_high_threshold';

  /// Rising alert: absolute glucose above this value (mmol/L).
  /// AUDIT-FIX 2026-06 #4: default sjednocen na 6.5 (dříve 8.0).
  static const notifRisingThreshold = 'notif_rising_threshold';

  /// Falling alert: absolute glucose below this value (mmol/L).
  /// AUDIT-FIX 2026-06 #4: default sjednocen na 4.5 (dříve 4.0).
  static const notifFallingThreshold = 'notif_falling_threshold';

  /// Rapid rise rate (mmol/L/min). Default 0.2.
  static const notifRapidRiseThreshold = 'notif_rapid_rise_threshold';

  /// Rapid fall rate (mmol/L/min). Default 0.2.
  static const notifRapidFallThreshold = 'notif_rapid_fall_threshold';
  @Deprecated('Use notifRapidFallThreshold')
  static const notifSlowFallThreshold = 'notif_slow_fall_threshold';

  /// Signal loss delay (minutes). Default 15.
  static const notifSignalLossMinutes = 'notif_signal_loss_minutes';

  // ── Global toggles ────────────────────────────────────────────
  static const notificationsEnabled = 'notifications_enabled';
  static const backgroundMonitoring = 'background_monitoring_enabled';

  // ── AUDIT-FIX 2026-06 #4: kanonické prahy — jediný zdroj pravdy ──
  //
  // `notif_*` klíče výše (SharedPreferences) jsou KANONICKÉ úložiště prahů
  // glykemických notifikací:
  //   • čte je produkční evaluátor BackgroundCgmService.checkGlucoseAlarm()
  //     (volaný z LibreLinkUpService._pollAndSave),
  //   • zapisují je notifications_page.dart, wizard_cubit.dart a zrcadlící
  //     settery v UserSettingsService (setAlarmHypoThreshold, ...).
  //
  // MAPOVÁNÍ starých → kanonických klíčů (staré = jen fallback/migrace,
  // viz UserSettingsService.migrateLegacyThresholdKeys()):
  //   secure storage:    alarm_hypo_threshold    → notif_low_threshold
  //                      alarm_hyper_threshold   → notif_high_threshold
  //                      glucose_target_high     → notif_high_threshold (wizard)
  //                      alert_rising_threshold  → notif_rising_threshold
  //                      alert_falling_threshold → notif_falling_threshold
  //   SharedPreferences: bgcgm_high_threshold    → notif_high_threshold
  //                      bgcgm_low_threshold     → notif_low_threshold
  //                      bgcgm_signal_loss_enabled → notif_signal_loss_enabled

  /// Legacy klíče (před sjednocením) — NEZAPISOVAT, jen read-fallback.
  static const legacyBgcgmHighThreshold = 'bgcgm_high_threshold';
  static const legacyBgcgmLowThreshold = 'bgcgm_low_threshold';
  static const legacyBgcgmSignalLossEnabled = 'bgcgm_signal_loss_enabled';

  /// Flag jednorázové migrace starých klíčů (UserSettingsService).
  static const thresholdsMigratedV1 = 'notif_thresholds_migrated_v1';

  // ── Kanonické defaulty (SJEDNOCENO — dříve měl každý systém jiné) ──

  /// Nízká glykémie / hypo alarm (mmol/L).
  static const double defaultLowThreshold = 3.9;

  /// Vysoká glykémie / hyper alarm (mmol/L).
  static const double defaultHighThreshold = 10.0;

  /// Stoupání — absolutní glykémie (mmol/L). Sjednoceno na wizard default
  /// 6.5 (produkce dříve používala 8.0).
  static const double defaultRisingThreshold = 6.5;

  /// Klesání — absolutní glykémie (mmol/L). Sjednoceno na wizard default
  /// 4.5 (produkce dříve používala 4.0).
  static const double defaultFallingThreshold = 4.5;

  /// Rychlý vzestup — rychlost v mmol/L za MINUTU.
  static const double defaultRapidRiseThreshold = 0.2;

  /// Rychlý pokles — rychlost v mmol/L za MINUTU.
  static const double defaultRapidFallThreshold = 0.2;

  /// Ztráta signálu (minuty).
  static const int defaultSignalLossMinutes = 15;

  // ── CGM zdroj odpojen (2026-07-29) ────────────────────────────────────────
  // PROČ SharedPreferences a ne secure storage: tyhle příznaky musí PŘEŽÍT
  // situaci, kdy se secure storage vyprázdní/resetuje (nový telefon —
  // Keystore je per-zařízení a `data_extraction_rules.xml` vylučuje sharedpref
  // z backup/device-transfer; nebo `deleteAll()` při korupci). Právě tehdy
  // uživateli tiše zmizí přihlášení k Dexcomu/LLU a appka to musí umět říct.

  /// Secure storage byla resetována (prázdná/korupce) → uživatel se musí znovu
  /// přihlásit k CGM. Nastavuje main.dart / auth_storage při deleteAll.
  static const String secureStorageResetAt = 'secure_storage_reset_at';

  /// Poslední selhání auto-loginu k Dexcomu (epoch ms) — tichý no-op dřív.
  static const String dexcomLoginFailedAt = 'dexcom_login_failed_at';

  /// 🔴 R1-C / K-F9D-1 (run6, 3. 11. 2026): kdy naposledy Dexcom ODMÍTL
  /// údaje při přihlášení z POZADÍ (epoch ms) a kolikrát po sobě
  /// ([dexcomOdmitnutoPocet]). Odklad (`DexcomOdklad`) sdílí pozadí
  /// i popředí — ochrana proti zablokování účtu Dexcom (3 čtenáři téhož
  /// účtu: popředí, pozadí, server). ⛔ Výpadek sítě se sem nepočítá (Z-5).
  static const String dexcomOdmitnutoAt = 'dexcom_odmitnuto_at';
  static const String dexcomOdmitnutoPocet = 'dexcom_odmitnuto_pocet';

  /// 🔴 AUD-03 zbytek (16. 9. 2026): appku **vynuceně odhlásil server**
  /// (obnova přihlášení 2× dostala 401/403) — epoch ms. `null` = nestalo se.
  ///
  /// ⭐ Proč SharedPreferences a ⛔ ne trezor: odhlášení právě smazalo
  /// tokeny z trezoru. Zapsat zprávu o tom do téhož trezoru je totéž jako
  /// psát záznam o požáru do hořícího domu.
  ///
  /// ⚠️ Dokud tenhle klíč existuje, **nevyhodnocují se alarmy** — čte ho
  /// přihlašovací obrazovka a maže ho výhradně ÚSPĚŠNÝ login
  /// (`VynuceneOdhlaseni.vyreseno()`).
  static const String vynuceneOdhlaseniAt = 'vynucene_odhlaseni_at';

  // ── AUD-04: ztráta šifrovacího klíče DB (2026-09-14) ──────────────────────
  // 🪤 PROČ ZROVNA SharedPreferences: tyhle tři příznaky popisují stav, kdy
  // secure storage PŘIŠLA O OBSAH. Uložit je do ní by znamenalo psát záznam
  // o požáru do hořícího domu.
  //
  // ⭐⭐ PRAVIDLO: `read()` vrátí `null` jak u „ještě nikdy nebyl", tak
  // u „byl a zmizel". ⛔ To NENÍ totéž — první je čerstvá instalace, druhé
  // je ztráta dat. Rozliší to jedině vnější, trvalý záznam.

  /// Epoch ms, kdy se POPRVÉ vygeneroval `db_sqlcipher_key`.
  /// Existuje ⇒ klíč tu někdy byl ⇒ jeho zmizení ⛔ není čerstvá instalace.
  static const String dbKeyCreatedAt = 'db_key_created_at';

  /// Epoch ms, kdy se zjistilo, že klíč k EXISTUJÍCÍ DB zmizel.
  static const String dbKeyLostAt = 'db_key_lost_at';

  /// Cesta k odložené (nečitelné) databázi + čas odložení (epoch ms).
  /// 🔒 Dokud tohle drží cestu, ⛔ soubor se NESMÍ mazat automaticky.
  static const String dbQuarantinePath = 'db_quarantine_path';
  static const String dbQuarantineAt = 'db_quarantine_at';

  /// Číslo slotu trezoru (`db_sqlcipher_key` / `db_sqlcipher_key_v<n>`),
  /// jehož klíč otevírá SOUČASNOU databázi. Chybí ⇒ slot 1.
  /// Klíč ZAŘÍZENÍ (V1-F, 25. 9. 2026) — ⛔ při přepnutí účtu se nemaže
  /// (`AccountSwitchCleanup.prefsZarizeni`). Čte/píše `DbEncryptionService`.
  static const String dbKeyActiveSlot = 'db_key_active_slot';

  // ── AUD-02: na telefonu se přepnul účet (2026-09-14) ──────────────────────
  //
  /// Epoch ms posledního PŘEPNUTÍ ÚČTU na tomhle telefonu.
  ///
  /// ⭐⭐ K čemu to je: mezi přepnutím a stažením nastavení nového účtu platí
  /// **výchozí** prahy alarmu. To je v pořádku (appka musí alarmovat vždy),
  /// ⛔ ale NESMÍ to vypadat jako „tvoje nastavení". Tenhle příznak drží ten
  /// mezičas a dělá dvě věci:
  ///   1. rozsvítí banner „nastavení se ještě neobnovilo" (`thresholdsMayBeDefaults`);
  ///   2. ⛔ **zakáže push** — jinak by výchozí hodnoty přepsaly serverovou
  ///      zálohu nového účtu (`PUT /app-settings` nahrazuje CELÝ blob).
  ///
  /// Maže ho až ÚSPĚŠNÝ pull (`AppSettingsSyncService._markOk`).
  static const String accountSwitchedAt = 'account_switched_at';

  /// Edge-trigger: notifikace „CGM zdroj odpojen" už byla zobrazena (epoch ms)
  /// → cooldown, ať nespamuje každých 5 min.
  static const String cgmSourceDisconnectedNotifiedAt =
      'cgm_source_disconnected_notified_at';

  /// 🔌 R-1 (29. 10. 2026): hystereze id 41 — od kdy (epoch ms) pozadí
  /// vidí cestu k alarmům bez příznaku, zatímco id 41 visí. Zrušení id 41
  /// až po `kId41Hystereze` (10 min) souvislé „živosti" (⛔ blikání
  /// u Syai, které dorazí jednou o pár minut později). Jen pozadí.
  static const String cgmId41ZiveOd = 'cgm_id41_zive_od';

  /// 2026-07-30 (oprava smoke testu): zrcátko stavu „ŽÁDNÝ živý CGM zdroj není
  /// přihlášen" (epoch ms), zapisuje POPŘEDÍ (dashboard), čte BACKGROUND isolát.
  ///
  /// PROČ zrcátko a ne přímé čtení: pravdu o Dexcom připojení drží
  /// `UserSettingsService.isDexcomConnected()` = FlutterSecureStorage, ke které
  /// background isolát spolehlivě nepřistupuje. Popředí tedy stav vyhodnotí a
  /// uloží do SharedPreferences, které isolát čte bez problému.
  ///
  /// Původní detekce (`secureStorageResetAt` / `dexcomLoginFailedAt`) hlídala
  /// jen „bylo připojeno a ROZBILO se". Stav „nikdy nepřipojeno / čerstvá
  /// instalace" — tedy ten NEJČASTĚJŠÍ — nezahlásila vůbec.
  static const String cgmNoLiveSourceAt = 'cgm_no_live_source_at';

  /// 🔌 ZK-7 (27. 10. 2026): zrcátko „Dexcom je v TOMTO telefonu přihlášený"
  /// (bool), zapisuje POPŘEDÍ (dashboard), čte BACKGROUND — jen aby pozadí
  /// u zapnutého Syai umělo samo zapsat [cgmNoLiveSourceAt] (notifikace
  /// id 41 v noci bez otevření appky). Chybí ⇒ pozadí ⛔ nic netvrdí.
  static const String cgmDexcomLiveMirror = 'cgm_dexcom_live_mirror';

  /// AUTH-NIGHT (2026-08-30): background smyčka NEMÁ POUŽITELNÝ backend token
  /// (epoch ms prvního takového cyklu; `null` = token je v pořádku).
  ///
  /// PROČ TENHLE KLÍČ EXISTUJE: pro uživatele bez Libre creds (jen Dexcom) je
  /// `GET /glucose/readings/` JEDINÝM zdrojem nočních alarmů. Bez tokenu se
  /// smyčka otočila na `return` a **nevyhodnotila NIC** — a protože se to
  /// značilo `countAsFailure: false`, nezvedlo to ani počítadlo chyb. Tichý
  /// konec alarmové cesty je přesné porušení pravidla „pojistka hlásí STAV".
  ///
  /// Zapisuje background isolát (`_bgSyncCGM`), čte notifikace
  /// (`_checkCgmSourceDisconnected`) i banner na dashboardu.
  static const String bgBackendTokenUnavailableAt =
      'bg_backend_token_unavailable_at';

  /// Poslední kód, proč token nešel použít: `no_backend_token` (odhlášen) nebo
  /// `secure_storage_unreadable` (Keystore/úložiště se NEPODAŘILO PŘEČÍST).
  /// Rozlišení je podstatné — druhé je PORUCHA, ne konfigurační stav.
  static const String bgBackendTokenFaultCode = 'bg_backend_token_fault_code';

  // ── AUD8-006 (2026-07-31): kanonická zóna pro Libre/Abbott timestampy ──────

  /// IANA zóna, kterou používá SERVER (`user_profiles.timezone`) k interpretaci
  /// NAIVNÍCH Abbott timestampů (`M/d/yyyy h:mm:ss a` bez offsetu).
  ///
  /// PROČ: server (`services/libre_link_up_poller._user_tz`) lokalizuje Abbott
  /// čas per-user zónou z profilu, mobil ho dřív lokalizoval zónou ZAŘÍZENÍ.
  /// Z téhož nástěnného času tak mohly vzniknout DVA různé epochy → dva různé
  /// `idempotency_key` (`libre_api_<epoch>`) → posunuté nebo zdvojené body.
  ///
  /// Zapisuje `TimezoneSyncService` (dřív `main._syncTimezoneToProfile`;
  /// hodnotu POTVRZENOU serverem) — při startu i při návratu do popředí.
  /// **null / nevyplněno ⇒ fallback na zónu zařízení = dosavadní chování**, což
  /// zároveň drží idempotenci u existujících instalací (u uživatele, kde se
  /// zóna profilu i zařízení shodují, vychází identický epoch jako dosud).
  static const String cgmLibreTimezone = 'cgm_libre_tz';

  // ── Priorita CGM zdroje (2026-08-25) ──────────────────────────────────────
  //
  // Když měří Libre (~64/h) i Dexcom (~12/h) najednou, pravidlo „nejnovější
  // vyhrává" znamená, že Libre vyhraje prakticky vždy → zobrazená glykémie
  // poskakuje mezi dvěma senzory. Tyhle dva klíče drží uživatelovu volbu.
  //
  // 🔁 K2-1 / K3-1 (25. 9. 2026): TÝKAJÍ SE I ALARMŮ. Majitel: *„pokud mám
  //    data ze dvou CGM → beru ten s prioritou na všechno včetně alarmů"*.
  //    Alarm v `_bgSyncCGM` vyhodnocuje zdroj, který vybere
  //    `CgmSourceSelector.selectForAlarm` (= výběr obrazovky); prioritní mlčí
  //    > 15 min ⇒ alarmuje se podle druhého (K3-1). Vědomý důsledek (DK2):
  //    alarm z neprioritního senzoru, když prioritní měří, nepřijde.
  //    Prahová a max-age brána v `checkGlucoseAlarm` zůstávají per zdroj.
  //    Viz `core/services/cgm_source_priority.dart`.

  /// `'latest'` (výchozí, dnešní chování) nebo `'prefer'`.
  static const String cgmPriorityMode = 'cgm_priority_mode';

  /// ID preferovaného zdroje z registru (`CgmSourceRegistry.catalog`), např.
  /// `'dexcom_share'`. Platí jen v režimu `'prefer'`.
  static const String cgmPreferredSource = 'cgm_preferred_source';

  // ── Alarmová brána PER ZDROJ (2026-08-25) ─────────────────────────────────

  /// Prefix klíče „poslední čas měření, který u TOHOTO zdroje řídil alarm".
  /// Skládá se jako `cgm_last_alarm_ts_<sourceId>`.
  ///
  /// PROČ PER ZDROJ: dřív existoval JEDEN společný klíč. Libre chodí ~1×/min,
  /// Dexcom ~1×/5 min → Dexcom měření mělo skoro vždy STARŠÍ razítko než
  /// poslední Libre, brána ho zahodila a Dexcom alarmy prakticky nikdy
  /// nevyhodnotil. Hypoglykémie viditelná jen na Dexcomu tiše propadla.
  static const String cgmAlarmGateTsPrefix = 'cgm_last_alarm_ts_';

  // ── Health Connect: sync v POPŘEDÍ (2026-09-07) ───────────────────────────
  //
  // ⛔ Health Connect se NIKDY nevolá z pozadí (nativní vrstva balíčku `health`
  //    nemá try/catch → pád vezme s sebou proces, ve kterém běží hypo alarm).
  //    Tyhle klíče proto zapisuje VÝHRADNĚ UI isolate.

  /// Poslední ÚSPĚŠNÝ odesílaný sync DNEŠKA na server (epoch ms). Slouží jako
  /// brzda, ať se při každém přepnutí okna nečte Health Connect znovu.
  static const String hcForegroundLastSyncAt = 'hc_fg_last_sync_at';

  /// Poslední ÚSPĚŠNĚ doplněný UZAVŘENÝ den (`yyyy-MM-dd`).
  /// ⛔ Dnešek se sem NEZAPISUJE — dokud den neskončil, je jeho souhrn neúplný
  /// a musel by se stejně poslat znovu.
  static const String hcBackfilledThroughDay = 'hc_backfilled_through_day';

  /// ⭐ O-V4O-1 → B (V5-Z1): kolikrát se který UZAVŘENÝ den přečetl
  /// z Health Connectu PRÁZDNĚ (JSON `{"yyyy-MM-dd": počet}`). Po 3 prázdných
  /// pokusech se den bere jako opravdu prázdný (hodinky v šuplíku).
  static const String hcEmptyDayAttempts = 'hc_backfill_empty_day_attempts';

  /// Poslední POKUS o doplnění mezer (epoch ms) — vlastní, pomalejší brzda.
  static const String hcLastBackfillAt = 'hc_last_backfill_at';

  /// Prefix klíče s předchozí hodnotou pro edge-trigger, taky PER ZDROJ
  /// (`bgcgm_prev_alarm_value_<sourceId>`). Kdyby byl společný, střídání dvou
  /// senzorů by baseline přepisovalo a hrana by se ztrácela nebo cinkala navíc.
  static const String cgmAlarmPrevValuePrefix = 'bgcgm_prev_alarm_value_';

  // ── „Moje zdroje dat" — záměr uživatele per wearable (2026-09) ────────────
  //
  // ⭐ K ČEMU TO JE: background isolát si tím umí odfiltrovat zdroje, které
  //    uživatel NEPOUŽÍVÁ, i BEZ SÍTĚ. Je to DRUHÁ OBRANA, ⛔ ne primární
  //    pravda — primární pravda je server (`GET /api/v1/data-sources`).
  //    Zapisuje se po každém úspěšném GET/PUT (`DataSourcesApiClient`).
  //
  // ⛔ ALARMŮ GLYKÉMIE SE NETÝKÁ. Záměr u wearables je popisná/dohledová
  //    vrstva; hypo/hyper cesta tenhle klíč nikdy nečte.
  //
  // 🪤 SharedPreferences jsou per-PROCES a commitují CELOU mapu → tenhle klíč
  //    se zapisuje jako JEDEN JSON řetězec (`{"garmin":"use",...}`), nikdy jako
  //    několik klíčů, a zápis nikdy nesahá na jiné klíče.

  /// JSON mapa `{key: intent}` — `intent` ∈ `use` · `dont_use` · `pause`;
  /// zdroj s `intent == null` (uživatel se nevyjádřil) se do mapy NEZAPISUJE.
  static const String dataSourceIntentsCache = 'data_source_intents_cache';

  // ── Rozpor u zdroje dat: „data chodí, ale máte je vypnuté" (2026-09) ──────
  //
  // ⭐ Tichá notifikace (`DataSourceContradictionNotifier`) — jednou za
  //    epizodu, nejvýš 1× za 30 dní per zdroj, nikdy v noci. Stav epizod se
  //    drží tady, ať se po restartu appky nezačne oznamovat znovu.
  //
  // ⛔ ALARMŮ GLYKÉMIE SE NETÝKÁ; zapisuje VÝHRADNĚ popředí (dashboard, hub).
  //
  // 🪤 Stejně jako cache záměrů: JEDEN JSON řetězec per účel, ⛔ nikdy
  //    několik klíčů per zdroj, zápis nesahá na jiné klíče.

  /// JSON mapa `{key: {episode_active, episode_notified, last_notified_ms,
  /// deferred}}` — viz `ContradictionSourceState.toJson`.
  static const String dataSourceContradictionState =
      'data_source_contradiction_state';

  /// Epoch ms posledního POKUSU o GET z dashboardu (brzda 6 h; write-ahead,
  /// takže i neúspěšný GET brzdu nastaví).
  static const String dataSourceContradictionLastCheck =
      'data_source_contradiction_last_check';

  // ── 🎨 T1-F / T2-A: akcentní barva aplikace (29.–30. 9. 2026) ─────────────
  //
  // Zapisuje `AccentStore` (`core/theme/accent_store.dart`, tam jako
  // `AccentStore.prefKey` — shodu hlídá test T2-A). Je to VZHLED TELEFONU,
  // ⛔ ne osobní / zdravotní údaj ⇒ při přepnutí účtu se NEMAŽE
  // (`AccountSwitchCleanup.prefsZarizeni`; ❔ otázka pro majitele v záznamu T2-A).
  static const String appAccentColor = 'app_accent_color';

  // ── 🌗 RUN8 B9 (5. 11. 2026): volba „Tmavý / světlý režim" ─────────────────
  //
  // Zapisuje `AppearanceStore` (`core/theme/appearance_store.dart`, tam jako
  // `AppearanceStore.prefKey` — shodu hlídá `svetly_rezim_volba_2026_11_05`).
  // Hodnoty 'dark' (výchozí) / 'light' / 'system'. Je to VZHLED TELEFONU jako
  // akcent ⇒ při přepnutí účtu se NEMAŽE (`AccountSwitchCleanup.prefsZarizeni`).
  // ⛔ NENÍ to starý `theme_mode` (secure storage, zálohuje se na server).
  static const String appVzhledRezim = 'app_vzhled_rezim';

  // ── 💉 B7 (M1, 30. 9. 2026): zobrazovat prostřik pera ve výpisech ─────────
  //
  // `true` = Deník a „Poslední záznamy" ukazují prostřik (test průtoku) jako
  // řádek (chování do 1.20.0). ⭐ Výchozí (nic uloženo) = `false` ⇒ místo
  // prostřiků jeden šedý řádek „N prostřiků skryto · zobrazit".
  // Zapisuje `PenPrimeDisplayStore` (`core/services/pen_prime_display_store.dart`).
  // ⛔ JEN ZOBRAZENÍ — prostřik se dál počítá do zásob a nepočítá do IOB.
  // Je to VZHLED TELEFONU (jako akcent) ⇒ při přepnutí účtu se NEMAŽE
  // (`AccountSwitchCleanup.prefsZarizeni`).
  static const String showPenPrime = 'show_pen_prime';

  // ── 🧮 U6-7 (13. 10. 2026): rozpis výpočtu na kartě dávky ────────────────
  //
  // `true` = karta „Doporučená dávka" ukáže rozpis (Jídlo / Úpravy / rovnice)
  // hned rozbalený. ⭐ Výchozí (nic uloženo) = `false` ⇒ rozpis sbalený,
  // tlačítko „Zobrazit výpočet". Zapisuje `RozpisVypoctuStore`.
  // ⛔ JEN ZOBRAZENÍ — výpočet dávky ani varování tuhle hodnotu nečtou.
  // Je to VZHLED TELEFONU (jako prostřik pera) ⇒ při přepnutí účtu se NEMAŽE
  // (`AccountSwitchCleanup.prefsZarizeni`).
  static const String showBolusBreakdown = 'show_bolus_breakdown';

  // ── 🔴 U9 (incident 16. 10. 2026): platnost přihlášení k serveru ─────────
  //
  // Do kdy platí refresh token (ISO 8601 UTC z `refresh_expires_at`
  // odpovědi `/auth/login` a `/auth/refresh`). ⛔ NENÍ to tajemství (jen
  // datum, ⛔ ne hodnota tokenu) ⇒ SharedPreferences, ať ho čte i background
  // isolát a Přehled. Chybí = server datum neposílá (starší backend) ⇒
  // ⛔ žádné varování (nevymýšlet). Zapisuje `PlatnostPrihlaseni`, maže
  // odhlášení (`AuthStorage.clearAll`) a přepnutí účtu.
  static const String serverPrihlaseniVyprsiAt = 'server_prihlaseni_vyprsi_at';

  // Kolikrát PO SOBĚ server na pozadí odmítl obnovu (401/403 na
  // `/auth/refresh` z background isolátu). Úspěšná obnova nuluje.
  static const String bgObnovaOdmitnutaPocet = 'bg_obnova_odmitnuta_pocet';

  // Kdy (epoch ms) background isolát ohlásil notifikací „odhlášeno od
  // serveru" — ⭐ jen JEDNOU za událost. Maže úspěšný login
  // (`VynuceneOdhlaseni.vyreseno()`) a úspěšná obnova na pozadí.
  static const String vynuceneOdhlaseniNaPozadiAt =
      'vynucene_odhlaseni_na_pozadi_at';

  // ── 🧩 U10 (16. 10. 2026): vlastní pořadí a skrývání dlaždic pod „+" ────
  //
  // JSON `{v: 1, order: [...], hidden: [...]}` — zapisuje a čte
  // `FabAkceUloziste` (`presentation/widgets/fab_akce_poradi.dart`).
  // Chybí = výchozí (dnešní) pořadí, nic skryté. ⛔ JEN ZOBRAZENÍ — co
  // dlaždice dělají, se tím nemění; ⛔ Hypo (rychlá pomoc) skrýt nejde.
  // ⭐ Volba ČLOVĚKA (jako rozvržení Přehledu `dashboard_layout_v1`) ⇒ při
  // přepnutí účtu se MAŽE (`AccountSwitchCleanup.prefsOsobni`) ⇒ účet B
  // začne s výchozím pořadím.
  static const String fabAkcePoradi = 'fab_akce_poradi_v1';

  // `true` = jednorázový tip „podržením dlaždice můžete změnit pořadí…"
  // už se ukázal. Maže přepnutí účtu (nový člověk tip uvidí znovu).
  static const String fabAkceTipZobrazen = 'fab_akce_tip_zobrazen';

  // ⭐ U15 / B6 B: trvale odmítnuté glykémie, které člověk „vzal na vědomí"
  // (StringList klíčů `localUuid@ms`, `OdmitnuteGlykemiePotvrzeni`). Jen
  // skryje ⚠ — ⛔ záznamy se nemažou. Maže přepnutí účtu (`prefsOsobni`).
  static const String odmitnuteGlykemiePotvrzeno =
      'odmitnute_glykemie_potvrzeno_v1';
}
