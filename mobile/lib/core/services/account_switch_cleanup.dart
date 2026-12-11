import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/ai/siwc/siwc_uloziste.dart'; // U5-3
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart' show PenConfig;
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/appointment_reminder_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/bp_reminder_service.dart';
import 'package:mobile/core/services/dashboard_layout_store.dart';
import 'package:mobile/core/services/dvoji_zapis_davky.dart'; // U14 / E4
import 'package:mobile/core/services/cgm_source_priority.dart'
    show CgmPriorityPrompt;
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/iob_parametry_service.dart'; // B7
import 'package:mobile/core/services/korekce_token.dart'; // U2-4 (c)
import 'package:mobile/core/services/pen_unknown_dose_store.dart'
    show PenUnknownDoseStore;
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/services/sensor_reminder_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart'; // N3
import 'package:mobile/core/services/syai/syai_nastaveni.dart'; // vlna Q3
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/utils/async_cache.dart';
import 'package:mobile/utils/iob_calculator.dart'; // B7

/// 🔴 AUD-02 (14. 9. 2026): úklid OSOBNÍCH nastavení při PŘEPNUTÍ ÚČTU.
///
/// ## Co bylo špatně
///
/// `_reconcileAccount` při přepnutí účtu mazal databázi, fotky, CGM
/// přihlášení a synchronizační kurzory — ⛔ **ale ani jedno nastavení**.
/// Účtu B tedy zůstaly viset hodnoty účtu A, mimo jiné:
///
/// * ⚠️ `notif_low_threshold` / `notif_high_threshold` — **hypo a hyper práh**,
///   které čte produkční evaluátor `checkGlucoseAlarm()`;
/// * ⚠️ `notif_signal_loss_minutes` — brána stáří měření; ⛔ když se
///   překročí, práh se **vůbec nevyhodnotí**;
/// * 🔴🔴 `bgcgm_prev_alarm_value_<zdroj>` a `cgm_last_alarm_ts_<zdroj>` —
///   **hodnota glykémie a čas měření předchozího člověka**. Data z databáze
///   se smazala, tyhle klíče ne ⇒ první měření účtu B se porovnalo s cizí
///   základnou a časová brána ho mohla **zahodit jako starší**;
/// * 🔴 `biometric_email` / `biometric_password` — přihlášení účtu A;
///   `clearBiometricCredentials()` ⛔ **neměla v celém `lib/` volajícího**;
/// * `libre3_*`, `pen_configs`, `wizard_completed`, `ha_webhook_url`, …
///
/// ## ⭐⭐ Pravidlo, podle kterého je to postavené
///
/// *Přepnutí účtu má telefon uvést do stavu **ČERSTVÉHO TELEFONU pro účet
/// B** — ⛔ ne do nějakého nového, zvlášť vymyšleného stavu.*
///
/// Ten stav už appka umí: zástupky výchozích hodnot
/// (`app_settings_seeded_default_keys`), `pullIfNeverRestored()`, průvodce
/// a banner „nastavení se ještě neobnovilo". ⇒ ⭐ Nic z toho se nevymýšlí
/// znovu; jen se do toho stavu appka **vrátí**, včetně vynulování značek,
/// které samoopravu blokovaly.
///
/// ## ⚠️ Co se ZÁMĚRNĚ nemaže
///
/// Značky **zařízení** (verze, oprávnění, diagnostika trezoru, karanténa
/// databáze). Ty nepatří člověku, ale telefonu — smazat je znamená zahodit
/// paměť o poruchách, které se právě řeší.
///
/// ⛔ A hlavně: ⛔ **nikdy `prefs.clear()`**. Viz AUD-04 — plošné mazání
/// vypadá jako úklid a je to ztráta dat.
abstract final class AccountSwitchCleanup {
  /// 🔒 OSOBNÍ klíče v **SharedPreferences**. ⚠️ = přímo na alarmové cestě.
  ///
  /// ⚠️ Přibude-li osobní klíč do `PrefKeys`, patří sem. Hlídá to test
  /// `ucet_b_nedostane_prahy_uctu_a_test.dart`, který porovnává tenhle
  /// seznam se seznamem klíčů zařízení — ⭐ nový klíč musí být v jednom
  /// z nich, ⛔ jinak test spadne.
  static const List<String> prefsOsobni = [
    // ⚠️ prahy a spínače alarmu
    PrefKeys.notifLowEnabled,
    PrefKeys.notifHighEnabled,
    PrefKeys.notifLowThreshold,
    PrefKeys.notifHighThreshold,
    PrefKeys.notifSignalLossEnabled,
    PrefKeys.notifSignalLossMinutes,
    // ⚠️ legacy zrcadla — čtou se jako fallback, takže cizí hodnota by
    // prosákla i po smazání těch nových
    PrefKeys.legacyBgcgmLowThreshold,
    PrefKeys.legacyBgcgmHighThreshold,
    PrefKeys.legacyBgcgmSignalLossEnabled,
    // trendové alarmy a předpověď hypo
    PrefKeys.notifRisingEnabled,
    PrefKeys.notifFallingEnabled,
    PrefKeys.notifRapidRiseEnabled,
    PrefKeys.notifRapidFallEnabled,
    PrefKeys.notifSlowFallEnabled,
    PrefKeys.notifRisingThreshold,
    PrefKeys.notifFallingThreshold,
    PrefKeys.notifRapidRiseThreshold,
    PrefKeys.notifRapidFallThreshold,
    PrefKeys.notifSlowFallThreshold,
    // rozhodnutí člověka o notifikacích a monitoringu
    PrefKeys.notificationsEnabled,
    PrefKeys.backgroundMonitoring,
    // 🔴 SKUTEČNÝ spínač monitoringu (⛔ `background_monitoring_enabled`
    // je jen jméno v serverovém blobu). Smazáním se účet B stane
    // „nerozhodnutým" ⇒ `enableByDefaultIfUndecided()` mu monitoring
    // zapne podle politiky appky. ⭐ Alarmy tedy běží dál — ⛔ jen ne
    // podle volby cizího člověka.
    BackgroundCgmService.prefKeyEnabled,
    // 🔴 „Po loginu zase zapni" — rozhodnutí účtu A při jeho odhlášení.
    BackgroundCgmService.prefKeyReenableAfterLogin,
    // volba zdroje dat
    PrefKeys.cgmPriorityMode,
    PrefKeys.cgmPreferredSource,
    // ⭐ V5-OPRAVY / V1O-1: „Později" u výzvy k volbě prioritního senzoru
    // je rozhodnutí ÚČTU A. Bez úklidu by účet B až 24 h viděl výzvu jen
    // jako nenápadný řádek. ⛔ Alarmy beze vlivu (hlídají oba senzory).
    CgmPriorityPrompt.prefSnoozeUntilKey,
    // ⭐ časová zóna přišla ze SERVEROVÉHO PROFILU účtu A
    PrefKeys.cgmLibreTimezone,
    // stav rozporu zdrojů + cache záměrů patří člověku
    PrefKeys.dataSourceContradictionState,
    PrefKeys.dataSourceContradictionLastCheck,
    PrefKeys.dataSourceIntentsCache,
    // kurzory Health Connectu jsou vázané na účet, ⛔ `clearSyncCursors()`
    // se jich netýká
    PrefKeys.hcForegroundLastSyncAt,
    PrefKeys.hcBackfilledThroughDay,
    PrefKeys.hcEmptyDayAttempts, // O-V4O-1 (V5-Z1)
    PrefKeys.hcLastBackfillAt,
    // ⭐ diagnostika, která popisuje ÚČET A — po přepnutí by vyvolala
    // banner o cizím problému
    PrefKeys.dexcomLoginFailedAt,
    // 🔴 R1-C / K-F9D-1: odklad po odmítnutých údajích Dexcomu ÚČTU A
    // (⛔ účet B nesmí čekat kvůli cizímu heslu).
    PrefKeys.dexcomOdmitnutoAt,
    PrefKeys.dexcomOdmitnutoPocet,
    PrefKeys.cgmSourceDisconnectedNotifiedAt,
    PrefKeys.cgmId41ZiveOd, // R-1: hystereze id 41 účtu A
    PrefKeys.cgmNoLiveSourceAt,
    PrefKeys.cgmDexcomLiveMirror, // ZK-7: zrcátko popředí účtu A
    PrefKeys.bgBackendTokenUnavailableAt,
    PrefKeys.bgBackendTokenFaultCode,
    // 🔴 AUD-03: „server tě odhlásil" patří ÚČTU A. ⛔ Účet B tu zprávu
    // dědit nesmí — přihlásil se právě teď a jeho alarmy běží.
    PrefKeys.vynuceneOdhlaseniAt,
    // 🔴 U9: platnost přihlášení a hlášení „odhlášeno na pozadí" patří
    // ÚČTU A (účet B si datum přinese z vlastního loginu).
    PrefKeys.serverPrihlaseniVyprsiAt,
    PrefKeys.bgObnovaOdmitnutaPocet,
    PrefKeys.vynuceneOdhlaseniNaPozadiAt,
    // 🧩 U10: pořadí / skrytí dlaždic pod „+" a jednorázový tip — volba
    // člověka (jako rozvržení Přehledu) ⇒ účet B začne s výchozím.
    // ⛔ Nic z alarmů; Hypo (rychlá pomoc) je vidět vždy.
    PrefKeys.fabAkcePoradi,
    PrefKeys.fabAkceTipZobrazen,
    // ⭐ U15 / B6 B: „Beru na vědomí" u odmítnutých glykémií patří účtu A.
    PrefKeys.odmitnuteGlykemiePotvrzeno,
    // ⚠️ V4-B (PŘEDAT P3): práh kontroly po jídle. `_pending` = „ještě
    // neodesláno na server" ⇒ bez úklidu by `flushPendingPostMealThreshold`
    // odeslal práh účtu A do PROFILU účtu B. ⭐ Konstanty nejsou v
    // `PrefKeys`, proto je hlídací test „každý klíč zařazený" nechytí.
    UserSettingsService.postMealThresholdKey,
    UserSettingsService.postMealThresholdPendingKey,
    // V4-Z (PŘEDAT V4-F2 č. 2, M33): příznaky „volba priority čeká na
    // odeslání na server" — CGM (`CgmPriorityServerSync`) a přehledy
    // z náramků (`WearablePriorityServerSync`). Nesou id účtu a pro jiný
    // účet se samy zneplatní ⇒ tohle je jen úklid, ⛔ ne oprava úniku.
    // ⭐ Samotná volba (`cgmPriorityMode`, `cgmPreferredSource`) se maže
    // výš, takže příznak účtu A už by neměl co poslat.
    // ⛔ Nic z alarmů: alarmy čtou volbu, ⛔ ne tenhle příznak.
    kCgmPriorityPendingPush,
    kWearablePriorityPendingPush,
    // ⭐ B7 (medicínský audit 2026-10): cache parametrů aktivního inzulinu
    // (DIA / vrchol) účtu A. ⛔ Účet B s nimi nesmí počítat IOB (nese i
    // `user_id`, takže by se nepoužila — tohle je úklid navíc). Paměť
    // `IobCalculator` se nuluje níž v [smazOsobniNastaveni].
    IobParametryService.prefKlic,
    // ⭐ U14 / E4: odpovědi „Ne, jsou to dvě dávky“ (UUID dávek účtu A).
    DvojiZapisVolby.prefKlic,
    // 🔴 RUN5-NAL N3 (31. 10. 2026): senzory (životnost) účtu A + jejich
    // vlastník. Bez úklidu účet B viděl na Přehledu cizí senzor, nedostal
    // své ze serveru (obnova jen „do prázdna") a první přidání senzoru by
    // cizí seznam přivlastnilo a nahrálo do účtu B. Senzory účtu A jsou na
    // jeho serveru (záloha). ⛔ Nic z alarmů (jen životnost / připomínka).
    // Čekající smazání (tombstony) jsou per účet ⇒ ⛔ nemazat.
    SensorSessionService.storageKey,
    SensorSessionService.ownerKey,
    // ⭐ N-4 (3. 11. 2026): příznak „senzor neodeslán". Dokud svítí,
    // `pocetNeodeslanych` přepnutí BLOKUJE (sem se tedy dojde jen po
    // odeslání nebo vědomém zahození); úklid jen zametá zbytek.
    SensorSessionService.unsentKey,
  ];

  /// V4-Z: = `CgmPriorityServerSync.prefKeyPending`
  /// (`presentation/pages/cgm/cgm_source_priority_section.dart`).
  /// ⚠️ Opsané ručně (core nemá importovat obrazovku); shodu hlídá
  /// `test/core/services/prepnuti_uctu_2026_09_2x_test.dart`.
  static const String kCgmPriorityPendingPush = 'cgm_priority_pending_push_v1';

  /// V4-Z: = `WearablePriorityServerSync.prefKeyPending`
  /// (`presentation/widgets/data_source_priority_section.dart`). Shodu hlídá
  /// týž test jako u [kCgmPriorityPendingPush].
  static const String kWearablePriorityPendingPush =
      'health_data_source_pending_push_v1';

  /// 🔴🔴 PREFIXY osobních klíčů — klíč na zdroj, hodnota per člověk.
  ///
  /// ⚠️ Tohle je ta nejnebezpečnější položka celého souboru: nejsou to
  /// preference, ale **naměřená data předchozího člověka**, která řídí
  /// rozhodnutí „vyhlásit alarm?".
  static const List<String> prefsOsobniPrefixy = [
    PrefKeys.cgmAlarmGateTsPrefix,
    PrefKeys.cgmAlarmPrevValuePrefix,
    // ⭐ M07 (V4-B): připomínka dávky inzulinu účtu A — čas, POČET JEDNOTEK,
    // pero a hlavně `insulin_dose_pending_save` („Uložit dávku" z
    // notifikace). Bez úklidu chodila účtu B připomínka „aplikuj 10 U"
    // a klepnutí mu zapsalo CIZÍ dávku do deníku (⇒ i do IOB).
    // (Od V4-A / K3-4 tlačítko neexistuje a příznak dávku nevloží; může ale
    // zbýt ze starého buildu ⇒ úklid dál platí.)
    // ⛔ Nejsou to alarmy glykémie; `InsulinDoseReminderService` má všechny
    // klíče s tímhle prefixem (kEnabled, kHour, kUnits, kPendingSave, …).
    kPrefixPripominkyDavky,
    // M07: nastavení připomínky měření tlaku (spínač, interval, čas) —
    // bez úklidu by ji fronta pro účet B hned znovu naplánovala.
    // V4-Z (PŘEDAT V4-A č. 4): pokrývá i `bp_reminder_enabled_at_ms`
    // (`BpReminderService.kEnabledAtMs`, kotva termínu bez měření, M63) —
    // bez úklidu by se připomínka účtu B počítala od zapnutí účtem A.
    kPrefixPripominkyTlaku,
    // M07: rozplánovaná pizza připomínka (druhá dávka) k jídlu účtu A.
    kPrefixPizzaCeka,
    // V4-OPRAVY (revize V4, nález 1): „výměna náplně / jehly se NEZAPSALA"
    // čekající na zobrazení — týká se pera účtu A.
    InsulinCartridgeReminderService.stareVymenaNaplnPrefix,
    InsulinCartridgeReminderService.stareVymenaJehlaPrefix,
  ];

  /// M07: prefix klíčů `InsulinDoseReminderService` (tam jako jednotlivé
  /// konstanty `insulin_dose_*`).
  static const String kPrefixPripominkyDavky = 'insulin_dose_';

  /// M07: prefix klíčů připomínky tlaku (`BpReminderService`).
  static const String kPrefixPripominkyTlaku = 'bp_reminder_';

  /// M07: prefix stavu čekající pizza připomínky
  /// (`PizzaEffectReminderService._prefPending*`).
  static const String kPrefixPizzaCeka = 'pizza_pending_';

  /// 🖥️ Klíče ZAŘÍZENÍ / instalace — ⛔ ty se při přepnutí účtu NEMAŽOU.
  ///
  /// ⭐ Existují proto, aby test mohl tvrdit „každý klíč je zařazený".
  /// ⛔ Bez tohohle seznamu by zapomenutý klíč nikdo nezachytil —
  /// *vylučovací seznam je SLIB, že ho budeš udržovat.*
  static const List<String> prefsZarizeni = [
    PrefKeys.thresholdsMigratedV1,
    PrefKeys.secureStorageResetAt,
    PrefKeys.dbKeyCreatedAt,
    PrefKeys.dbKeyLostAt,
    PrefKeys.dbQuarantinePath,
    PrefKeys.dbQuarantineAt,
    // V1-F: slot klíče DB je vlastnost ZAŘÍZENÍ (která DB leží na disku),
    // ⛔ ne účtu — smazání by vedlo k hledání klíče „o slot výš".
    PrefKeys.dbKeyActiveSlot,
    // 🎨 T2-A (PŘEDAT T1-F č. 2): akcentní barva = vzhled telefonu, ⛔ ne
    // osobní údaj ⇒ zůstává (jako tapeta). ❔ Majitel může rozhodnout jinak
    // (záznam T2-A, otázka 1) — pak přesunout do [prefsOsobni].
    PrefKeys.appAccentColor,
    // 🌗 RUN8 B9: „Tmavý / světlý režim" = vzhled telefonu (jako akcent) ⇒
    // zůstává.
    PrefKeys.appVzhledRezim,
    // 💉 B7 (M1): „Zobrazovat prostřik pera" = vzhled výpisů na telefonu,
    // ⛔ ne údaj účtu (IOB ani zásoby se jím neřídí) ⇒ zůstává.
    PrefKeys.showPenPrime,
    // 🧮 U6-7: „Výpočet dávky: zobrazit rozpis automaticky" = vzhled karty
    // na telefonu, ⛔ ne údaj účtu (výpočet dávky ho nečte) ⇒ zůstává.
    PrefKeys.showBolusBreakdown,
  ];

  /// 🔒 OSOBNÍ klíče ve **FlutterSecureStorage**.
  ///
  /// ⛔ Jména jsou tu opsaná ručně, protože konstanty v
  /// `UserSettingsService` jsou privátní. ⚠️ Test hlídá, že se seznam
  /// s tím souborem nerozejde.
  ///
  /// 🔴🔴 ⛔ Klíč šifrované databáze (`db_sqlcipher_key` i sloty
  /// `db_sqlcipher_key_v<n>`, V1-F) sem **NIKDY** nepatří — je to klíč
  /// ZAŘÍZENÍ k databázi na disku, ⛔ ne údaj účtu. Jeho smazání = databáze
  /// se neotevře (AUD-04). Přepnutí účtu data maže přes
  /// `wipeAllHealthData()`, ⛔ ne výměnou klíče. Hlídá to
  /// `test/core/services/prepnuti_uctu_2026_09_2x_test.dart`.
  static const List<String> trezorOsobni = [
    // průvodce a profil
    'wizard_completed',
    'wizard_progress_step',
    'user_language',
    'glucose_unit',
    'theme_mode',
    'default_chart_range_hours',
    'glucose_target_low',
    'glucose_target_high',
    'pen_type',
    'sensor_type',
    // ⚠️ zrcadla prahů — setter je píše do `notif_*`, takže cizí hodnota
    // by se odtud dala zpátky „opravit" na cizí
    'alarm_hypo_enabled',
    'alarm_hypo_threshold',
    'alarm_hyper_enabled',
    'alarm_hyper_threshold',
    'alarm_rapid_rise_enabled',
    'alarm_rapid_fall_enabled',
    'alarm_snooze_minutes',
    'alert_rising_threshold',
    'alert_falling_threshold',
    // ⚠️ B27.5 (M-094, 3. 10. 2026): `rapid_rise_rate` a `slow_rise_rate`
    // appka už nečte ani nepíše (mrtvá nastavení smazána), ale STARÉ instalace
    // je mají v úložišti ⇒ úklid je maže dál (bezpečnostní úklid B8-AUTH,
    // nic cizího nesmí přežít přepnutí účtu). ⛔ Neodstraňovat.
    'rapid_rise_rate',
    'slow_rise_rate',
    'notifications_enabled',
    'post_meal_check_enabled',
    // ⭐ B9: vypínač „Upozornění při korekci" (UserSettingsService)
    'upozorneni_korekce_enabled',
    // 🔴 přihlášení účtu A na tomhle telefonu
    'biometric_auth_enabled',
    'biometric_email',
    'biometric_password',
    // osobní souhlas
    'crash_reporting_enabled',
    // 🧬 F9 (23. 10. 2026): odvolací kód darování dat účtu A
    // (`OdvolaciKodUloziste.klic`)
    'donation_revocation_code',
    // pero a jeho počítadla
    'pen_configs',
    'pen_pending_deduct',
    // 💉 PROSTŘIK-AUTO (29. 9. 2026): nastavení prostřiku per pero + značky
    // dávek (UUID řádků smazané DB účtu A)
    'pen_auto_prime',
    'pen_auto_prime_marks',
    // spárování senzoru — patří člověku, na kterém je nalepený
    'libre3_sensor_uid',
    'libre3_patch_info',
    'libre3_account_id',
    'libre3_ble_pin',
    'libre3_ble_address',
    'libre2plus_sensor_uid',
    'libre2plus_patch_info',
    'libre2plus_ble_address',
    // integrace s cizími systémy — ⚠️ obsahují adresy a tokeny účtu A
    //
    // 🔴 POZOR — TYHLE ČTYŘI ŘÁDKY ⛔ NEMAZAT, i když ta funkce už neexistuje.
    // 17. 9. 2026 byla obrazovka „Nastavení → Integrace" i celý wizard krok
    // smazán (docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md).
    // ⭐⭐ Jenže na telefonech, které appku měly DŘÍV, ty hodnoty v trezoru
    // pořád LEŽÍ — a nové verze je nemají čím smazat. Kdyby tenhle seznam
    // zkrátil, zůstala by adresa (a token) účtu A v telefonu **navždy** a
    // přežila by i přepnutí na účet B.
    // ⇒ Pravidlo: *kód, který data VYRÁBĚL, smí zmizet hned; kód, který je
    //   UKLÍZÍ, musí přežít o jednu generaci déle.*
    // ⛔ Odstranit až ve verzi, o které víme, že ji minul každý telefon.
    // ✅ Hlídá to test `test/core/services/ucet_b_nedostane_prahy_uctu_a_test.dart`.
    'ha_webhook_url',
    'influxdb_url',
    'influxdb_token',
    'nightscout_url',
    // ostatní volby
    'connection_mode',
    'juggluco_bridge_enabled',
    'cgm_smoothing_enabled',
    'next_appointment_at_ms',
    'last_sync_error',
    // 🩺 T2-A (PŘEDAT balíku P č. 1): dávky pera „bez velikosti" (Echo Plus)
    // patří ÚČTU A — účtu B by jinak svítilo „IOB může být podhodnocené"
    // s cizími dávkami. Jméno z konstanty úložiště, ať se nerozejdou.
    PenUnknownDoseStore.storageKey,
    // 🧩 T2-A (O2 A / O3 A): rozvržení přehledu a Garmin sloty — volba
    // člověka (jako `theme_mode`) ⇒ účet B začne s výchozím (dnešním).
    // Paměť `DashboardLayoutStore` se nuluje níž v [smazOsobniNastaveni].
    UserSettingsService.dashboardLayoutKey,
    UserSettingsService.dashboardGarminSlotsKey,
    // 🤖 U5-3 (12. 10. 2026): přihlášení „Sign in with ChatGPT" účtu A —
    // tokeny jeho plánu ChatGPT, e-mail, vydaný `client_id`. ⛔ Účet B nesmí
    // čerpat z cizího plánu ChatGPT. Maže se CELÝ profil (i host id) ⇒
    // „čerstvý telefon". (Odvolání u OpenAI tady neběží — úklid je bez sítě
    // a fail-open; tokeny jsou pryč z telefonu.) ⛔ Nic z alarmů.
    SiwcUloziste.klic,
  ];

  /// Značky, které BLOKOVALY samoopravu.
  ///
  /// 🪤 `app_settings_pull_ok_at_ms` říká „nastavení už jsme jednou
  /// úspěšně stáhli". Platilo to o účtu A — a protože se nic nemazalo,
  /// `pullIfNeverRestored()` se pro účet B ⛔ **nikdy nespustil**
  /// (`app_settings_sync_service.dart:407`).
  ///
  /// 🪤 A `app_settings_local_change_at_ms` říká „člověk to vědomě
  /// nastavil" — o účtu A. Nechat ho tam znamená tvrdit, že účet B své
  /// hodnoty potvrdil, i když je nikdy neviděl.
  ///
  /// ⭐ Jména se berou z konstant té služby, ⛔ ne jako opsané řetězce —
  /// jinak by je přejmenování tiše rozpojilo.
  static const List<String> prefsZnackyObnovy = [
    AppSettingsSyncService.prefLastOkAtMs,
    AppSettingsSyncService.prefLastAttemptAtMs,
    AppSettingsSyncService.prefLastErrorCode,
    AppSettingsSyncService.prefFailures,
    AppSettingsSyncService.prefServerEmpty,
    AppSettingsSyncService.prefSeededKeys,
    AppSettingsSyncService.prefLocalChangeAtMs,
    // V4-B (PŘEDAT P3, volitelné): komu patří [prefLastOkAtMs]. Sám o sobě
    // neškodí (`readStatus` ho porovnává s aktivním účtem), ale bez
    // [prefLastOkAtMs] nemá co popisovat.
    AppSettingsSyncService.prefLastOkUserId,
    // V4-OPRAVY (revize V4, nález 5): počítadlo neúplných obnov a hodnoty
    // trezoru ze serveru, které se nezapsaly — patří ÚČTU A (hlavně ty
    // hodnoty: jinak by push účtu B poslal typ senzoru/pera účtu A).
    AppSettingsSyncService.prefNeuplneObnovy,
    AppSettingsSyncService.prefTrezorNeobnoven,
  ];

  /// Smaže všechno osobní. ⛔ Nikdy nevyhazuje — přihlášení na tomhle
  /// ⛔ NESMÍ uváznout (fail-open, stejně jako ostatní kroky přepnutí).
  ///
  /// [brana] = notifikační brána pro zrušení připomínek účtu A (M07).
  /// V produkci `null` ⇒ `PluginNotificationGateway` (tentýž plugin jako
  /// všude jinde); v testech podvrh.
  ///
  /// [tempAdresar] = mezipaměť appky pro [smazExporty]; v produkci `null`
  /// (⇒ `getTemporaryDirectory()`), v testech dočasný adresář.
  static Future<void> smazOsobniNastaveni({
    FlutterSecureStorage? trezor,
    SharedPreferences? prefsInstance,
    NotificationGateway? brana,
    Directory? tempAdresar,
  }) async {
    final t = trezor ?? const FlutterSecureStorage();

    // ⭐ V4O-1 (revize V4 nález 11 → V5-Z1): ID „Dochází náplň" (4000+)
    // a jehly (5000+) se počítají z `penId` pera ⇒ přečíst `pen_configs`
    // z trezoru TEĎ, než se níž smaže. Chyba čtení ⇒ prázdný seznam
    // (fail-open, ostatní úklid běží dál).
    var idPer = const <int>[];
    try {
      idPer = idPripominekPer(await t.read(key: 'pen_configs'));
    } catch (e) {
      debugPrint('[PrepnutiUctu] pen_configs nejde precist (fail-open): $e');
    }

    // ⭐ M07: NEJDŘÍV zrušit naplánované připomínky účtu A — dokud jejich
    // stav v prefs ještě leží (budíky série čte `disarmAll` odtamtud).
    try {
      await _zrusPripominkyUctu(
        brana ?? PluginNotificationGateway(),
        idPer: idPer,
      );
    } catch (e) {
      debugPrint('[PrepnutiUctu] zruseni pripominek selhalo (fail-open): $e');
    }

    // ⭐ B7: parametry aktivního inzulinu účtu A pryč z paměti výpočtu IOB
    // (⇒ „nenačteno" = dnešní tabulka s upozorněním, dokud se nenačtou
    // parametry účtu B). Cache v prefs maže seznam [prefsOsobni] níž.
    try {
      IobCalculator.resetNaNenactene();
    } catch (e) {
      debugPrint('[PrepnutiUctu] parametry IOB (fail-open): $e');
    }

    // 🔒 M64: odpovědi serveru v paměti (léčby hypo, Oura, …) patří účtu A.
    // (Pojistka navíc: záznamy z jiné generace účtu cache nevrací vůbec.)
    try {
      AsyncTtlCache.clear();
    } catch (e) {
      debugPrint('[PrepnutiUctu] cache selhala (fail-open): $e');
    }

    try {
      final prefs = prefsInstance ?? await SharedPreferences.getInstance();
      for (final klic in [
        ...prefsOsobni,
        ...prefsZnackyObnovy,
        // 🔒 M50: katalog „Čím léčím hypo" účtu A (položky, gramy, fronta
        // neodeslaných úprav). Paměť služby hlídá generace účtu.
        ...RescueCatalogService.klicePrefs,
        // ⭐ U2-4 (c) (majitel 7. 10. 2026): čekající přijatý návrh (korekce
        // i jídlo — klíče jsou společné) patří účtu A ⇒ ⛔ dávka účtu B se
        // k němu nesmí přiřadit. ⛔ Nic z alarmů.
        ...PendingNavrhKlice.vsechny,
      ]) {
        await prefs.remove(klic);
      }
      // Prefixové klíče se jmenují podle zdroje (`..._dexcom`, `..._libre`),
      // takže se musí najít podle začátku. ⭐ Kopie seznamu klíčů je nutná —
      // maže se během procházení.
      final kProjiti = prefs.getKeys().toList();
      for (final klic in kProjiti) {
        if (prefsOsobniPrefixy.any(klic.startsWith)) {
          await prefs.remove(klic);
        }
      }
      // 🔒 AŽ NAKONEC: příznak mezičasu. Od téhle chvíle platí VÝCHOZÍ
      // prahy — banner o tom mluví nahlas a `push()` je zakázaný, ať
      // výchozí hodnoty ⛔ nepřepíšou serverovou zálohu nového účtu.
      // Maže ho až ÚSPĚŠNÝ pull (`AppSettingsSyncService._markOk`).
      await prefs.setInt(
        PrefKeys.accountSwitchedAt,
        DateTime.now().millisecondsSinceEpoch,
      );
    } catch (e) {
      debugPrint('[PrepnutiUctu] uklid prefs selhal (fail-open): $e');
    }

    // ⭐ V4-OPRAVY (revize V4, nález 4): připomínku dávky zrušit JEŠTĚ
    // JEDNOU — teď, když už její nastavení v prefs NENÍ. FGS isolate mohl
    // mezi prvním zrušením (výš) a smazáním prefs budík účtu A znovu nasadit
    // (četl ještě staré `enabled=true`). Druhou stranu okna hlídá
    // `InsulinDoseReminderService.ensureAlarmArmed` (po nasazení znovu čte
    // prefs a cizí budíky ruší). ⛔ Jen ID připomínky dávky, alarmy ne.
    try {
      final prefs = prefsInstance ?? await SharedPreferences.getInstance();
      await InsulinDoseReminderService.zrusVseVcetnePevnychId(
        prefs,
        brana ?? PluginNotificationGateway(),
      );
    } catch (e) {
      debugPrint(
        '[PrepnutiUctu] druhe zruseni pripominky selhalo (fail-open): $e',
      );
    }

    for (final klic in trezorOsobni) {
      try {
        await t.delete(key: klic);
      } catch (e) {
        debugPrint('[PrepnutiUctu] delete("$klic") selhalo: $e');
      }
    }

    // 🧩 T2-A: rozvržení přehledu účtu A drží i paměť (dashboard ho čte
    // synchronně) ⇒ vrátit na výchozí; příští načtení čte už uklizený trezor.
    try {
      DashboardLayoutStore.instance.resetInMemory();
    } catch (e) {
      debugPrint('[PrepnutiUctu] rozvrzeni prehledu (fail-open): $e');
    }

    // ⭐ Vlna „Tvůj server" (Q3, 27. 10. 2026): Syai patří účtu A — brána,
    // fronta, kurzor, otisk podpisu, varování (seznamy v `SyaiKlice`, úklid
    // vlastní agent S). ⛔ Značka migrace `server_config_migrace_v1` a klíče
    // `bg_backend_url` / `bg_account_key` se tu NEMAŽOU — úklid je PŘEPISUJE
    // (`ServerConfig.zapisUcet` po přihlášení), O-4. Fail-open.
    try {
      final prefs = prefsInstance ?? await SharedPreferences.getInstance();
      final slozka = await SyaiNastaveni.slozka();
      // ⭐ „Nikdy o žádná data nepřijít" (ZK-4, 27. 10. 2026): neodeslaná
      // měření Syai sem běžně NEDOJDOU — přihlášení jiného účtu je předtím
      // převede do DB a pojistka Q3 ho odmítne. Kdyby přesto něco zbylo
      // (nebo to nejde zjistit), fronta se ⛔ nesmaže, ale ODLOŽÍ
      // (`zachrana_*`, nic ji nečte ani neodesílá pod cizí účet).
      final zachrana = await SyaiNastaveni.zachranNeodeslanouFrontu(
        prefs: prefs,
        dir: slozka,
      );
      if (zachrana.pocet != 0) {
        debugPrint('[PrepnutiUctu] Syai: fronta odlozena (neodeslano: '
            '${zachrana.pocet}, ponechana: ${zachrana.ponechatFrontu})');
      }
      final nesmazano = await SyaiNastaveni.smazVse(
        prefs: prefs,
        dir: slozka,
        ponechatFrontu: zachrana.ponechatFrontu,
      );
      if (nesmazano > 0) {
        debugPrint('[PrepnutiUctu] Syai: $nesmazano souboru nejde smazat');
      }
    } catch (e) {
      debugPrint('[PrepnutiUctu] Syai uklid selhal (fail-open): $e');
    }

    // ⭐ M59 (V5-E): export VŠECH dat účtu A (ZIP/JSON z „Moje data") leží
    // v mezipaměti appky — ⛔ účet B ho nemá zdědit. `smazExporty` nikdy
    // nevyhazuje. Jako poslední krok, ať případné čekání na systém nic
    // z výše uvedeného nezdrží.
    await smazExporty(tempAdresar: tempAdresar);

    debugPrint(
      '[PrepnutiUctu] ✅ osobni nastaveni smazana -> telefon je pro novy '
      'ucet CERSTVY. ⭐ Do stazeni prahu plati VYCHOZI hodnoty a banner '
      'o tom mluvi nahlas.',
    );
  }

  /// ⭐ M59 (V5-E): podadresář mezipaměti (`<temp>/exports/`), kam
  /// „Moje data" ukládá export všech dat před sdílením. ⭐ JEDINÉ místo,
  /// kde to jméno je — obrazovka si cestu bere přes [adresarExportu].
  static const String exportyPodadresar = 'exports';

  /// Jak dlouho smí export ležet, než ho [smazExporty] se `starsiNez`
  /// uklidí i bez přepnutí účtu (sdílení si soubor přečte hned; hodina je
  /// rezerva pro pomalé nahrávání do cloudu / e-mailu).
  static const Duration exportyLhuta = Duration(hours: 1);

  /// `<temp>/exports` — adresář exportů (nemusí existovat).
  static Future<Directory> adresarExportu({Directory? tempAdresar}) async {
    final temp = tempAdresar ?? await getTemporaryDirectory();
    return Directory(
      '${temp.path}${Platform.pathSeparator}$exportyPodadresar',
    );
  }

  /// ⭐ M59 (V5-E): smaže soubory exportu dat z mezipaměti appky.
  ///
  /// * bez [starsiNez] ⇒ VŠECHNY (přepnutí účtu, smazání účtu);
  /// * se [starsiNez] ⇒ jen ty, které leží déle (průběžný úklid) — čerstvý
  ///   export, který si zrovna čte aplikace pro sdílení, se ⛔ nesmaže.
  ///
  /// Maže JEN obsah `<temp>/exports/` (⛔ nic jiného z mezipaměti). Vrací
  /// počet smazaných souborů. ⛔ Nikdy nevyhazuje — úklid nesmí zastavit
  /// přihlášení ani smazání účtu.
  static Future<int> smazExporty({
    Directory? tempAdresar,
    Duration? starsiNez,
    DateTime? ted,
  }) async {
    var smazano = 0;
    try {
      final dir = await adresarExportu(tempAdresar: tempAdresar);
      if (!await dir.exists()) return 0;
      final hranice = starsiNez == null
          ? null
          : (ted ?? DateTime.now()).subtract(starsiNez);
      await for (final polozka in dir.list()) {
        if (polozka is! File) continue;
        try {
          if (hranice != null &&
              !(await polozka.lastModified()).isBefore(hranice)) {
            continue; // čerstvý export ⇒ nech (sdílení ho může ještě číst)
          }
          await polozka.delete();
          smazano++;
        } catch (e) {
          debugPrint('[Exporty] smazání ${polozka.path} selhalo: $e');
        }
      }
    } catch (e) {
      debugPrint('[Exporty] úklid exportů selhal (fail-open): $e');
    }
    return smazano;
  }

  /// ⭐ M07 (V4-B): zruší naplánované (i zobrazené) připomínky účtu A.
  ///
  /// * dávka inzulinu — primární budík 4500 + série 7001–7007
  ///   (`InsulinDoseReminderService.disarmAll` + pro jistotu každé ID
  ///   zvlášť, kdyby se seznam série v prefs ztratil),
  /// * fronta `ScheduledNotificationQueue`: tlak (42), kontrola u lékaře
  ///   (50, 51),
  /// * pizza — druhá dávka k jídlu účtu A (30).
  ///
  /// ⛔ Alarmů glykémie se to NETÝKÁ (jiná ID, jiná cesta) — ty po přepnutí
  /// běží dál s výchozími prahy (AUD-02). Každý krok zvlášť a fail-open.
  /// ⭐ V4O-1: ID připomínek „Dochází náplň" a „Vyměň jehlu" pro všechna pera
  /// z uložené hodnoty `pen_configs` (JSON seznam [PenConfig]). Stejný
  /// výpočet jako `InsulinCartridgeReminderService.notifIdFor` /
  /// `notifIdForNeedle`. Nečitelná / prázdná hodnota ⇒ `[]` (⛔ nevyhazuje).
  static List<int> idPripominekPer(String? penConfigsJson) {
    if (penConfigsJson == null || penConfigsJson.isEmpty) return const <int>[];
    try {
      final seznam = jsonDecode(penConfigsJson);
      if (seznam is! List) return const <int>[];
      final ids = <int>[];
      for (final polozka in seznam) {
        if (polozka is! Map) continue;
        final pen = PenConfig.fromJson(polozka.cast<String, dynamic>());
        if (pen.penId.isEmpty) continue;
        for (final id in <int>[
          InsulinCartridgeReminderService.notifIdFor(pen.penId),
          InsulinCartridgeReminderService.notifIdForNeedle(pen.penId),
        ]) {
          if (!ids.contains(id)) ids.add(id);
        }
      }
      return ids;
    } catch (e) {
      debugPrint('[PrepnutiUctu] pen_configs nejde rozebrat: $e');
      return const <int>[];
    }
  }

  static Future<void> _zrusPripominkyUctu(
    NotificationGateway brana, {
    List<int> idPer = const <int>[],
  }) async {
    Future<void> bezpecne(String co, Future<void> Function() krok) async {
      try {
        await krok();
      } catch (e) {
        debugPrint('[PrepnutiUctu] $co selhalo (fail-open): $e');
      }
    }

    await bezpecne('pripominka davky', () async {
      final prefs = await SharedPreferences.getInstance();
      await InsulinDoseReminderService.disarmAll(prefs, brana);
    });
    final idDavky = <int>[
      InsulinDoseReminderService.notifId,
      for (var i = 1; i <= InsulinDoseReminderService.armWindowOccurrences; i++)
        InsulinDoseReminderService.followUpNotifId(i),
    ];
    for (final id in idDavky) {
      await bezpecne('cancel($id)', () => brana.cancel(id));
    }

    for (final id in const <int>[
      BpReminderService.notifId,
      AppointmentReminderService.notifId14,
      AppointmentReminderService.notifId2,
    ]) {
      await bezpecne(
        'fronta($id)',
        () => ScheduledNotificationQueue.cancel(id, gateway: brana),
      );
    }

    await bezpecne('pizza', PizzaEffectReminderService.cancelReminder);

    // ⭐ V4O-1: „Dochází náplň" / „Vyměň jehlu" účtu A — přes FRONTU
    // (M54: odložené upozornění by jinak smyčka doručila i účtu B).
    // ⛔ Jen tato ID, alarmy glykémie to nejsou.
    for (final id in idPer) {
      await bezpecne(
        'pero($id)',
        () => ScheduledNotificationQueue.cancel(id, gateway: brana),
      );
    }

    // ⭐ V4-OPRAVY (revize V4, nález 11): připomínky konce životnosti
    // senzoru (fronta 6100–6162) patří člověku, na kterém senzor je —
    // účtu B by jinak přišla „senzor končí za 1 den" na cizí senzor.
    // Jde přes plugin (fronta + OS budík); ⛔ ID alarmů glykémie to nejsou.
    await bezpecne(
      'senzor',
      () => const SensorReminderService().cancelAll(),
    );
  }
}
