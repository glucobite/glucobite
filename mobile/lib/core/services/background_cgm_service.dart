import 'dart:async';
import 'dart:convert';
// M02 (25. 9. 2026): jen typ výjimky pro klasifikaci selhání LLU (síť).
import 'dart:io' show IOException;
import 'dart:ui';

import 'package:crypto/crypto.dart'; // llu_http_400: account-id = SHA256(userId)
import 'package:glucobite_alarm/glucobite_alarm.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_background_service/flutter_background_service.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart'; // AUDIT-FIX 2026-06 v2: LLU re-login
import 'package:http/http.dart' as http;
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:workmanager/workmanager.dart'; // AUDIT-FIX 2026-06 v2: Doze pojistka

import 'package:get_it/get_it.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server“ (B3)
import 'package:mobile/core/constants/pref_keys.dart';
// 🔁 K2-1 / K3-1 (25. 9. 2026): do 25. 9. tu stálo „NIKDY
// `cgm_source_priority.dart` — alarmová cesta nesmí vidět prioritu zdroje".
// Majitel to výslovně zrušil: *„pokud mám data ze dvou CGM → beru ten
// s prioritou na všechno včetně alarmů"*. Alarmy teď jdou přes TENTÝŽ výběr
// jako obrazovka (`CgmSourceSelector.selectForAlarm`). Vědomý důsledek (DK2):
// prioritní Dexcom 5,5 + Libre 3,2 ⇒ alarm GlucoBite nepřijde.
// 2026-08-31: „přebíjí hypo alarm režim Nerušit?" — isolate-safe (jen
// SharedPreferences; MethodChannel se z pozadí NEVOLÁ, pozadí čte hotový
// výsledek uložený hlavním isolátem).
import 'package:mobile/core/services/alarm_dnd_service.dart';
import 'package:mobile/core/services/alarm_dokola.dart';
import 'package:mobile/core/services/background_monitor_watchdog.dart';
// ⭐ 2026-08-31: provozní tep pro per-pacientský dohled (bez zdravotních dat).
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';
// K2-1: výběr zdroje pro alarmy = výběr obrazovky (čistá logika, bez I/O).
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/dexcom_pozadi.dart'; // 🔴 R1-C (run6)
// Verze APK / OS pro tep. Isolate-safe (memo + cache v SharedPreferences),
// stejně jako ho už používá `ErrorTelemetry`.
import 'package:mobile/core/services/device_context.dart';
// Diagnostická telemetrie (2026-08): sjednocení „poslední chyby" z pozadí.
// Isolate-safe (SharedPreferences + http), žádný GetIt ani Drift — smí se
// tedy importovat i do background isolátu (vzor M154).
import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/garmin_token_service.dart';
// 🩺 B2-a: jen pro kontrolu oprávnění HC z HLAVNÍHO isolátu
// (`refreshPermissionCacheForHeartbeat`). ⛔ Z background isolátu se nevolá.
import 'package:mobile/core/services/health_connect_service.dart';
// ⛔ 2026-09-07: co uživatel VIDÍ u predikce hypo (id 31). Čistá logika bez
// I/O — proč vznikla (nemožné číslo + gramáž při vysoké glykémii) a jak se
// rozhodovalo, je v hlavičce toho souboru.
import 'package:mobile/core/services/hypo_prediction_alert.dart';
import 'package:mobile/core/services/libre_link_up_glucose_parser.dart';
import 'package:mobile/data/remote/auth_secure_keys.dart';
// W-2 (2026-09-09): jen statické `readCachedIntents` (čtení cache záměrů
// wearables z prefs) — ⛔ žádný Dio/síť se odsud v background isolátu nevolá.
import 'package:mobile/data/remote/data_sources_api_client.dart'
    show DataSourcesApiClient;
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/notification_service.dart'
    show
        NotificationService,
        onNotificationResponse,
        onBackgroundNotificationResponse;
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/appointment_reminder_service.dart';
import 'package:mobile/core/services/bp_reminder_service.dart';
// M-03 (2026-09-10): JEN konstanty kanálu „Zdroje dat" + ensureChannel.
// ⛔ Policy/prefs/síť z toho souboru se z pozadí NEvolají.
import 'package:mobile/core/services/data_source_contradiction_notifier.dart'
    show DataSourceContradictionNotifier;
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/platnost_prihlaseni.dart'; // U9
import 'package:mobile/core/services/vynucene_odhlaseni.dart'; // U9
import 'package:mobile/core/services/scheduled_notification_queue.dart';
import 'package:mobile/core/services/supply_monitor_service.dart';
import 'package:mobile/core/services/cgm_bez_senzoru.dart'; // U12 / B2
import 'package:mobile/core/services/syai/syai_krok_pozadi.dart'; // vlna Syai
import 'package:mobile/core/services/syai/syai_fronta.dart'; // vlna Syai
import 'package:mobile/core/services/syai/syai_klice.dart'; // vlna Syai
import 'package:mobile/core/services/syai/syai_nastaveni.dart'; // ZK-3
import 'package:mobile/core/services/syai/syai_server_podpora.dart'; // B-2
import 'package:mobile/core/services/syai/syai_texty.dart'; // vlna Syai
import 'package:mobile/core/services/syai/syai_varovani.dart'; // vlna Syai
import 'package:mobile/core/services/post_meal_kanaly.dart'; // U12 / D1
import 'package:mobile/core/services/texty_alarmu.dart'; // U14 / E2

// AUDIT-FIX 2026-06 v2: WorkManager callback — pojistka proti nočnímu umírání
// (audit §4.2). Timer.periodic ve foreground service Android v Doze přiškrtí
// → noční zástava syncu. WorkManager periodic job (15 min) běží i v Doze
// (maintenance windows) a LLU /graph vrací ~12 h zpět, takže se noční díry
// zacelí i při škrcení. Job zároveň funguje jako watchdog: pokud má
// foreground service běžet a neběží, pokusí se ji restartovat (dříve
// watchdog běžel JEN při otevření appky — M256).
// Top-level funkce: WorkManager ji spouští v samostatném isolate bez GetIt —
// smí používat jen SharedPreferences + HTTP (vzor M154).
@pragma('vm:entry-point')
void cgmWorkmanagerDispatcher() {
  Workmanager().executeTask((taskName, inputData) async {
    DartPluginRegistrant.ensureInitialized();
    // AUD8-005: označ tenhle isolate jako WorkManager cestu (statiky jsou
    // per-isolate) → jeho heartbeat/cyklus se nebude míchat s FGS ani popředím.
    BackgroundCgmService._cyclePath = 'wm';
    try {
      final prefs = await SharedPreferences.getInstance();
      // 2026-08-31: runtime brána čte SKUTEČNOST, ne přání (viz
      // BackgroundCgmService.isMonitoringOn). Nerozhodnutý uživatel se
      // zapíná v enableByDefaultIfUndecided, ne tady.
      if (!BackgroundCgmService.isMonitoringOn(prefs)) return true;

      // T2.1 (baterie): WM = watchdog, ne 2. plánovač. Plný fetch pusť JEN když
      // hlavní služba nedodala čerstvá data (heartbeat > ~11 min = FGS neběží /
      // Doze mu dusí Timer). Když FGS zdravě fetchuje, přeskoč → žádná duplicitní
      // plná sync. POZOR: NEgatovat přes isRunning() (přes den FGS „běží", ale
      // Doze škrtí timer → to by rozbilo denní pokrytí). Watchdog (níže) běží vždy.
      await prefs.reload(); // cross-isolate: čerstvá značka z FGS isolatu
      // AUD8-005: gate čte značku cyklu FGS SLUŽBY, ne sdílené
      // `bg_last_success_at`. To zapisovalo i POPŘEDÍ, takže otevřená appka
      // uspávala pojistku, i když samotná služba nic nedodávala. Fail-open:
      // chybí-li značka (první běh po aktualizaci), fetch se PROVEDE.
      final lastIso = prefs.getString(BackgroundCgmService._prefKeyBgCycleFgs);
      final last = lastIso != null ? DateTime.tryParse(lastIso) : null;
      final heartbeatStale = last == null ||
          DateTime.now().toUtc().difference(last) > const Duration(minutes: 11);
      if (heartbeatStale) {
        // 1) Fetch + push CGM (standalone HTTP — funguje v každém isolate).
        await BackgroundCgmService.runBackgroundFetchOnce();
      } else {
        debugPrint('[BGS-WM] heartbeat čerstvý → přeskakuji plný fetch');
      }

      // AUD8-M2-001 (pacientská bezpečnost): signal-loss/stale detekce i na WM
      // cestě. `_checkAlarms` jinak běží jen z 60s FGS timeru → když OS zabije FGS
      // a jede jen WorkManager + senzor zamrzne, bez tohohle pacient nedostane
      // „ztráta signálu" při klesající glykémii. Idempotentní (cooldown 30 min).
      try {
        await BackgroundCgmService.runAlarmCheckOnce();
      } catch (e) {
        debugPrint('[BGS-WM] alarm check error: $e');
      }

      // 2) Watchdog: foreground service má běžet, ale neběží → restart.
      //    Best-effort: Android 12+ může start FGS z pozadí zamítnout.
      try {
        final service = FlutterBackgroundService();
        if (!await service.isRunning()) {
          await service.startService();
          debugPrint('[BGS-WM] Watchdog: foreground service restarted');
        }
      } catch (e) {
        debugPrint('[BGS-WM] Watchdog restart failed: $e');
      }
    } catch (e) {
      debugPrint('[BGS-WM] Task error: $e');
    }
    return true;
  });
}

/// M92: Background CGM monitoring service.
///
/// Runs as an Android foreground service (dataSync type).
/// Every 60s: fetches LLU API → saves to DB → checks alarm thresholds.
///
/// Notification channels:
/// - cgm_foreground: persistent foreground notification
/// - cgm_alarm_high: high glucose alert
/// - cgm_alarm_low: low glucose alert
/// - cgm_signal_lost: signal loss alert
/// - data_source_contradiction („Zdroje dat", M-03 2026-09-10): informativní
///   výpadky zdrojů dat — sdílený kanál, definice v
///   `DataSourceContradictionNotifier`, ⛔ tichý, ⛔ ne alarm
/// 🔴 DOLNÍ MEZ rozestupu (v sekundách), ze kterého se smí počítat rychlost
/// změny glykémie.
///
/// Rychlost je `(nová − starší) / Δt`. Když je Δt blízko nule, **dělí se
/// nesmyslně malým číslem** a ze šumu senzoru vyjde rychlost o řády mimo.
///
/// 📊 Změřeno 16. 9. 2026 (`glucose_readings`, `source='libre_api'`,
/// 140 556 rozestupů za 5 měsíců):
///   * medián rozteče **60 s** (Libre) × **301 s** (Dexcom)
///     ⇒ ⭐ tatáž odchylka senzoru vyrobí na Libre **5× vyšší** rychlost
///   * **3,13 %** rozestupů je **pod 10 s** — a **74 % z nich má RŮZNOU
///     hodnotu** ⇒ ⛔ není to duplicita
///   * nejhorší doložený rozdíl **1,60 mmol/L za ≤ 9 s**
///
/// ⚠️ ⛔ NEZVYŠOVAT bez rozhodnutí majitele: **60 s je legitimní rozteč
/// Libre**, takže mez nad půl minuty by zahazovala **platná** měření.
/// ⚠️ ⛔ NESNIŽOVAT: pod 30 s jsou v datech už jen vady.
///
/// ⚠️ 17. 9. 2026: serverový protějšek `_MIN_TREND_SPAN_MIN = 0.5`
/// (`backend/services/hypo_prediction_service.py`) **existoval, ⛔ ale ta
/// služba byla mrtvý kód** — poslední volající (`GET /predict-hypo`) byl
/// smazán 16. 9. 2026. ⛔ Samotná služba byla **smazána 23. 9. 2026**
/// (rozhodnutí majitele) — odůvodnění v `backend/routers/bolus_calculator.py`.
/// ⇒ ⭐ **Tenhle soubor je JEDINÁ cesta prediktivního hypo varování.**
/// ⛔ Nespoléhej na to, že „to hlídá i server" — nehlídá, a už ani nemá čím.
const int kMinRateGapSeconds = 30;

// ═══════════════════════════════════════════════════════════════════════════
// 📉 VÝPOČET RYCHLOSTI ZMĚNY GLYKÉMIE — „3 proti 3" (17. 9. 2026)
// ═══════════════════════════════════════════════════════════════════════════
//
// ⭐⭐ CELÝ PŘÍBĚH, ať za rok víme CO, JAK a PROČ:
//
// ## 1. Jak jsme na to přišli
//
// 7. 9. 2026 appka při glykémii **10,0 mmol/L** doporučila **14 g sacharidů**.
// Majitel: *„to je kravina"*. Při hledání příčiny se ukázalo, že vstupem do
// predikce je `rate = (nová − starší) / Δt` ze **dvou sousedních bodů**.
//
// 16. 9. jsme změřili SKUTEČNÁ data (`glucose_readings`, 5 měsíců):
//   * medián rozteče **60 s** u Libre × **301 s** u Dexcomu
//   * ⇒ ⭐⭐ **tatáž odchylka senzoru vyrobí na Libre PĚTKRÁT vyšší rychlost.**
//     Ne proto, že by Libre víc šuměl — ⛔ ale protože se dělí pětkrát menším
//     číslem. *Hustší měření ⛔ neznamená přesnější trend.*
//
// Majitel navrhl dvě opravy: (B) porovnávat body ~5 min od sebe („převést na
// Dexcom") nebo (C) porovnávat **průměr 3 proti průměru 3**.
//
// ## 2. Proč zrovna „3 proti 3" — ⭐ NEHÁDALI jsme, SPOČÍTALI
//
// `scripts/diagnostika/simulace_rychlosti_libre.py` přehrál **140 589
// skutečných bodů za 151 dní** a u každé varianty se podíval, jestli glykémie
// v následujících 30 min **opravdu** spadla pod 3,9. Včetně 30min odstupu mezi
// notifikacemi ⇒ jsou to **skutečné budíčky**, ⛔ ne okamžiky.
//
//   varianta                     plané/den   přesnost   zachyceno epizod
//   A) 2 sousední body (dosud)      19,4       16,4 %      522 / 553
//   B) 2 body ~5 min od sebe        13,9       23,0 %      518 / 553
//   C) průměr 3 proti průměru 3     12,5       25,6 %      505 / 553   ⭐
//   D) průměr 5 proti průměru 5     11,2       27,6 %      491 / 553
//
// ⭐⭐ **Klíčové čtení — kolik planých poplachů zaplatíš za jednu ztracenou
// epizodu:** A→C ušetří 1 042 planých a stojí 17 epizod = **61 : 1**.
// C→D ušetří už jen 196 a stojí dalších 14 = **14 : 1**, tedy 4× horší obchod.
// ⇒ **Návratnost se u pěti láme.** Proto tři, ⛔ ne pět.
//
// 🪤 **Past, do které jsme skoro spadli:** „3 proti 3" NENÍ „nejblíž Dexcomu".
// Dexcom napodobuje varianta **B** — a ta dopadla **hůř**. C vyhrálo jiným
// mechanismem: **průměr z 3 bodů tlumí šum √3 ≈ 1,7×**, kdežto delší odstup
// šum netlumí vůbec, jen ho dělí větším číslem.
// ⭐⭐ *Nekopírujeme Dexcom — děláme něco lepšího, než umí oba.*
//
// ## 3. Co to STOJÍ (⛔ nezamlčet)
//
// Průměr posune těžiště o ~1 min zpět ⇒ varování přijde **o chlup později**:
// **505 místo 522** epizod za 151 dní ≈ jedna za 9 dní.
// ⭐ ALE: ta epizoda ⛔ NEZMIZÍ z alarmů — ohlásí ji normální alarm na 3,9.
// **Platí se NÁSKOKEM, ⛔ ne varováním.** A dnešních 16,4 % přesnosti znamená,
// že **5 ze 6 predikcí je planých** (~19 zbytečných vzbuzení denně) —
// ⭐⭐ únava z alarmů je sama o sobě klinické riziko.
//
// ## 4. 🔴 PROČ SE HUSTOTA MĚŘÍ A NEPŘEDPOKLÁDÁ
//
// ⛔⛔ **Simulace měřila POUZE `libre_api`.** U Dexcomu (bod à 300 s) by
// „3 proti 3" znamenalo těžiště **15 min** od sebe a potřebu **25 min**
// historie ⇒ predikce by mu chodila výrazně později, nebo vůbec.
// ⭐ A to jsme **nikdy neměřili** ⇒ ⛔ nesmíme to na něj pustit.
//
// ⇒ Funkce níž si **změří skutečnou rozteč** a podle ní volí velikost skupiny:
//   * hustý zdroj (rozteč ≤ 90 s, typicky Libre) → **skupiny po 3** (varianta C)
//   * řídký zdroj (Dexcom) → **skupina 1** ⇒ dvoubodový výpočet přes ≥ 5 min,
//     což je přesně to, co u něj dělá kód dnes ⇒ ⭐ **pro Dexcom se nemění nic**
//
// ⭐⭐ PRAVIDLO: *Měření na jednom zdroji ⛔ neopravňuje ke změně u druhého.
// Když neznám číslo, nechám chování být — ⛔ nedopočítávám si ho odhadem.*
//
// ❓ Rozhodnutí majitele 17. 9. 2026 („nasadíme 3 proti 3").
// 📌 Podrobně: `docs/BACKLOG.md` → „ZMĚŘENO 17. 9. 2026".
// 🛡️ Hlídá `test/core/services/rychlost_nedeli_malym_dt_test.dart`.

/// Kolik bodů se zprůměruje do jedné skupiny u **hustého** zdroje.
const int kTrendGroupSize = 3;

/// Nejkratší odstup těžišť obou skupin (min). ⭐ Odpovídá rozteči Dexcomu —
/// pod ním už šum přebíjí signál (varianta A v měření výš).
const double kTrendTargetSpanMin = 5.0;

/// Nejdelší přijatelný odstup těžišť (min). Nad ním už „trend" popisuje
/// minulost, ⛔ ne současnost (typicky po výpadku signálu).
/// ⚠️ Dřív tu bylo 30 min; 15 je **přísnější** — vědomě.
const double kTrendMaxSpanMin = 15.0;

/// Nad touhle roztečí se zdroj považuje za **řídký** a průměrování se vypne.
/// ⭐ Mezi Libre (60 s) a Dexcomem (301 s) je obrovská mezera — 90 s je
/// bezpečně uprostřed a ⛔ nehrozí, že by se Libre omylem označil za řídký
/// (musel by zpomalit 1,5×) ani Dexcom za hustý (musel by zrychlit 3,3×).
const int kDenseSourceMaxGapSeconds = 90;

/// 📉 Rychlost změny glykémie v **mmol/L za minutu** (záporná = klesá).
///
/// [times] i [values] musí být **od nejnovějšího po nejstarší** a stejně
/// dlouhé. Vrací `null`, když se rychlost ⛔ nedá poctivě spočítat — ⭐ a to je
/// plnohodnotná odpověď, ⛔ ne chyba: *„nevíme" se nesmí tvářit jako nula.*
///
/// ⭐ Volně stojící funkce (⛔ ne metoda) **schválně** — jde ji testovat
/// skutečnými daty bez Androidu, plánovače a notifikací.
/// 🪤 Předchozí verze se dala testovat jen čtením zdrojáku jako textu; takový
/// test hlídá, že se řádek nezměnil, ⛔ ale ⛔ NE že počítá správně.
double? trendRateMmolPerMin(List<DateTime> times, List<double> values) {
  if (times.length != values.length || times.length < 2) return null;

  // ── 1. Jak hustě ten zdroj měří? ────────────────────────────────────────
  // Medián z nejvýš 5 nejnovějších rozestupů. ⭐ Medián, ⛔ ne průměr: jediný
  // výpadek (10 min ticha) by průměr vystřelil a hustý zdroj by se tvářil
  // jako řídký — což by tiše vyplo průměrování přesně ve chvíli, kdy data
  // zase začnou chodit.
  final gaps = <int>[];
  for (var i = 0; i + 1 < times.length && gaps.length < 5; i++) {
    final g = times[i].difference(times[i + 1]).inSeconds;
    if (g > 0) gaps.add(g);
  }
  if (gaps.isEmpty) return null;
  gaps.sort();
  final medianGap = gaps[gaps.length ~/ 2];

  // ⛔ Rozestup pod dolní mezí = vada senzoru (3,13 % bodů Libre, 74 % z nich
  // s RŮZNOU hodnotou). Takový zdroj se v tomhle cyklu nevyhodnotí.
  if (medianGap < kMinRateGapSeconds) return null;

  final n = medianGap <= kDenseSourceMaxGapSeconds ? kTrendGroupSize : 1;
  if (times.length < 2 * n) return null;

  // ── 2. Těžiště skupin ───────────────────────────────────────────────────
  double groupTimeMs(int from) {
    var s = 0.0;
    for (var i = from; i < from + n; i++) {
      s += times[i].millisecondsSinceEpoch;
    }
    return s / n;
  }

  double groupValue(int from) {
    var s = 0.0;
    for (var i = from; i < from + n; i++) {
      s += values[i];
    }
    return s / n;
  }

  final newestTimeMs = groupTimeMs(0);
  final newestValue = groupValue(0);

  // Posouvej starší skupinu do minulosti, dokud nejsou těžiště dost daleko.
  for (var k = n; k + n <= times.length; k++) {
    final spanMin = (newestTimeMs - groupTimeMs(k)) / 60000.0;
    if (spanMin >= kTrendTargetSpanMin) {
      if (spanMin > kTrendMaxSpanMin) return null;
      return (newestValue - groupValue(k)) / spanMin;
    }
  }
  // ⭐ Došly body, aniž bychom nasbírali 5 minut ⇒ ⛔ nevíme.
  return null;
}

// ═══════════════════════════════════════════════════════════════════════════
// 🚨 RYCHLOST PRO ALARMOVOU CESTU — sjednoceno s predikcí (22. 9. 2026)
// ═══════════════════════════════════════════════════════════════════════════
//
// ## 1. Co se stalo
//
// 17. 9. 2026 se „3 proti 3" nasadilo na **predikci hypo** (id 31), ⛔ ale
// **trendové alarmy** (id 4/5/6/7) zůstaly na starém dvoubodovém výpočtu.
// ⇒ Appka počítala tutéž veličinu **dvěma různými způsoby** a mohla v jedné
// minutě říct „klesáš pomalu" (predikce) a „⏬ rychlý pokles" (alarm).
//
// 🗣️ Majitel 22. 9. 2026: *„jednoznačně to MUSÍ být navázané na notifikace —
// logicky! tohle musí korespondovat."*
//
// ⭐⭐ PRAVIDLO, které si z toho odnášíme: *Dva výpočty téže veličiny se
// vždycky rozejdou. Otázka není JESTLI, ale KDY si toho někdo všimne.*
//
// ## 2. 📊 ZMĚŘENO PŘED ZMĚNOU — ⛔ neměnilo se naslepo
//
// `scripts/diagnostika/simulace_trendovych_alarmu.py` přehrál **118 280
// skutečných bodů `libre_api` za 106 dní** (export `data/model-b-m0-export/`)
// v **5minutovém rytmu `_bgSyncCGM`**, včetně max-age a newer-wins brány.
//
// ⚠️ Predikční simulace z 17. 9. sem ⛔ NEŠLA použít — měřila jinou větičku
// (`hodnota + rate×30 < 3,9`) než alarmy (`rate < −0,2`).
//
//   alarm              dnes        nově      změna
//   ⏬ rychlý pokles     726        257      **−469  (−65 %)**
//   📉 klesá            669       2001      **+1332 (+199 %)**
//   ⏫ rychlý vzestup    772        283        −489  (−63 %)
//   📈 stoupá          1666       4531       +2865  (+172 %)
//   přesnost pádových  39,2 %    63,5 %      ⭐ +24 p.b.
//
// ## 3. 🔴 PROČ „klesá" NARUSTE — ⭐ tohle je ten skutečný nález
//
// ⛔ Není to zpřísněním prahu (prahy se ⛔ NESAHALY). Je to tím, že **starý
// výpočet 59,7 % cyklů MLČEL** a nikdo o tom nevěděl:
//   * **24,2 %** → `Duration.inMinutes` **ořezává na celé minuty**; rozteč
//     pod 60 s (**25,6 %** bodů Libre!) dá `dtMin = 0` ⇒ `dtMin > 0` neplatí
//     ⇒ **žádný trend, žádný alarm**
//   * **35,5 %** → dva sousední body po 60 s mají při rozlišení 0,1 mmol/L
//     **stejnou hodnotu** ⇒ `trend == 0,0` ⇒ ⛔ ani „stoupá", ani „klesá"
// Nově mlčí jen **13,7 %**.
// ⭐⭐ *Sjednocení alarm ⛔ nezpřísňuje — PROBOUZÍ ho.*
//
// 🪤 A druhá past téhož ořezu: rozteč **90 s** se vydělí **60 s** ⇒ rychlost
// vyjde **o 50 % vyšší**, u 119 s skoro **dvojnásobná**. ⭐ Tím se vysvětluje,
// proč „rychlý pokles" po sjednocení spadne o dvě třetiny — ⛔ neztrácíme
// alarmy, přestáváme **nafukovat rychlost**.
//
// ## 4. 🗣️ ROZHODNUTO MAJITELEM 22. 9. 2026 — COOLDOWN 30 MIN (id 6/7)
//
// Objem 36 → 67 notifikací/den byl na majitele. Rozhodl: **cooldown 30 minut
// na „📉 klesá" (id 7) a „📈 stoupá" (id 6)**.
// ⛔ „⏬ rychlý pokles" (id 5) a „⏫ rychlý vzestup" (id 4) cooldown ⛔ NEDOSTALY
// — to je varování, které ⛔ nesmí čekat, a samo klesá o 65 %.
//
// 📊 ZMĚŘENO znovu, ⛔ neimplementovalo se naslepo — týmž skriptem
// (`--cooldown-min 30`, tytéž body, tentýž 5min rytmus):
//
//   varianta                          notif/den   pokrytí hypo   přesnost
//   dnešní produkce (starý výpočet)      36,1        69,2 %        39,2 %
//   sjednocený výpočet bez cooldownu     66,6        89,3 %        63,5 %
//   ⭐ sjednocený + cooldown 30 min      27,0        78,4 %        47,9 %
//
//   z toho: klesá 18,8 → 7,0/den · stoupá 42,6 → 14,8/den
//   ⛔ rychlý pokles 2,4/den a rychlý vzestup 2,7/den — **beze změny**.
//
// ⭐ „pokrytí hypo" = z 403 SKUTEČNÝCH hypoglykemií v datech kolik jich mělo
// pádové trendové varování do 30 min předem. ⭐⭐ Tohle číslo tu je schválně:
// **přesnost cooldown nutně zhorší** (škrtá i opakovaná TREFENÁ cinknutí
// uvnitř jednoho dlouhého pádu), takže sama o sobě by lhala. Pokrytí
// odpovídá na tu otázku, o kterou jde: *neztratila se tím hypoglykémie?*
//
// ⚖️ Výsledek proti DNEŠNÍ produkci: **o 25 % MÉNĚ cinkání (36,1 → 27,0)
// a přitom +9,2 p.b. pokrytí a +8,7 p.b. přesnosti.** Cooldown tedy nevrací
// stav před sjednocením — je na obou osách lepší.
//
// ⚠️ Cena, kterou to stojí (⛔ nezamlčovat): 44 ze 403 hypoglykemií přijde
// o PŘEDBĚŽNÉ trendové varování (89,3 % → 78,4 %). ⛔ Samotná hypoglykémie
// tichá NENÍ — cinkne prahový alarm id 2 (edge-trigger) + rescue prompt id 21,
// a na rychlý pád „⏬ rychlý pokles" id 5, ⛔ který cooldown nemá.
// 📌 `docs/BACKLOG.md`.

/// 📉 Rychlost změny glykémie pro **ALARMOVOU** cestu (id 4/5/6/7).
///
/// ⭐ Je to [trendRateMmolPerMin] — ⛔ **žádná druhá kopie výpočtu** — plus
/// jedna jediná věc navíc: ⚠️ **pojistka proti ztrátě alarmu**.
///
/// ## ⚠️⚠️ PROČ TA POJISTKA MUSÍ BÝT — ⭐ doloženo měřením
///
/// [trendRateMmolPerMin] vrací `null` („nevíme"), když nemá dost bodů:
/// u **hustého** zdroje potřebuje **6** (2 × [kTrendGroupSize]).
///
/// 🔴 Jenže `pullFromServer` tahá ⛔ **jen 3 body** (`limit=3`) — a to je
/// **primární** cesta pro Dexcom **a záchranná síť, když LLU fetch selže**.
/// (🔁 25. 9. 2026, M01: pull teď bere okno `since = teď − 20 min` a `limit=3`
/// zůstal jen jako záloha pro prázdné okno — pojistka tím ⛔ neztrácí smysl,
/// řídký Dexcom má v okně pořád jen ~4 body.)
/// 📊 Simulace toho scénáře (okno 3 body):
///   * bez pojistky → **96,9 %** cyklů bez trendu, „rychlý pokles" **726 → 7**
///     ⇒ ⛔⛔ **alarm by na té cestě prakticky ZMIZEL**
///   * s pojistkou → do **±2 %** dnešního stavu ⇒ ✅ **alarm zachován**
///
/// ⇒ Když nová metoda řekne „nevíme", spočítá se rychlost **jako dosud**
/// (dva sousední body). Množina alarmů je tím **nadmnožinou** dnešní ⇒
/// ⛔ sjednocením ⛔ nemůže žádný alarm zmizet.
///
/// ⭐⭐ PRAVIDLO: *„Nevím" je správná odpověď pro PREDIKCI (mlčet je tam
/// bezpečné), ⛔ ale ne pro ALARM — tam mlčení ⛔ není neutrální.*
///
/// ⚠️ Tohle je **vědomý rozdíl** proti predikční cestě, ⛔ ne nedopatření:
/// predikce při `null` prostě nevaruje, alarm spadne na starý výpočet.
///
/// [times] i [values] musí být **od nejnovějšího po nejstarší**.
/// 🛡️ Hlídá `test/core/services/trendovy_alarm_se_neztrati_test.dart`.
double? trendRateForAlarm(List<DateTime> times, List<double> values) {
  final unified = trendRateMmolPerMin(times, values);
  if (unified != null) return unified;

  // ── ⚠️ POJISTKA: přesně to, co dělal kód do 22. 9. 2026 ────────────────
  // ⛔ Záměrně VČETNĚ `inMinutes` (ořez na celé minuty) — ⭐ cílem je
  // „chovej se jako dřív", ⛔ ne „chovej se líp". Jakákoli oprava tady by
  // znamenala, že pojistka dělá něco TŘETÍHO — a měli bychom zase dva
  // rozcházející se výpočty, jen o patro níž.
  if (times.length < 2 || values.length < 2) return null;
  final dtMin = times[0].difference(times[1]).inMinutes;
  if (dtMin <= 0 || dtMin >= 30) return null;
  return (values[0] - values[1]) / dtMin;
}

/// NEW04 / K3-1 (25. 9. 2026): co udělat s tichou hláškou „prioritní senzor
/// neměří — hlídám podle druhého" v tomhle cyklu.
enum PreferredFallbackNoticeAction {
  /// Beze změny (nic neukazovat, nic nerušit).
  none,

  /// Ukázat JEDNOU (tichý kanál „Zdroje dat", ⛔ ne hypo kanál).
  show,

  /// Prioritní zase měří — nebo (⭐ VINT-05) zestárla i záloha ⇒ zrušit
  /// příznak (a hlášku), příště smí přijít znovu.
  reset,
}

/// 🔴 R1 / A2 (vlna 27. 10. 2026): výsledek obnovy backend tokenu na pozadí.
enum VysledekObnovyNaPozadi {
  /// Nový access token je uložený.
  ok,

  /// Zrcadlo refresh tokenu chybí (úložiště čitelné) = uživatel odhlášen.
  bezRefreshTokenu,

  /// Server obnovu odmítl (401 / 403) = server tě odhlásil.
  odmitnuto,

  /// Síť / timeout / 5xx / 429 — dočasné, přihlášení trvá.
  sit,

  /// Zabezpečené úložiště nejde přečíst (porucha, ne odhlášení).
  uloziste,

  /// Jiná chyba (jiný kód, nečitelná odpověď) — ⛔ hádat.
  jinaChyba,
}

// 🔴 U12 / K-U11-1 (rozhodnutí majitele 18. 10. 2026 „R1 - A"): anotace
// TŘÍDY, ne jen metody `_onStart`. Plugin předává `onStart: _onStart`
// nativní službě jako handle; engine ho v background isolátu dohledá přes
// `Dart_GetClass` a Dart VM (`verify_entry_points`, platí i v release / AOT)
// pustí statickou metodu jen tehdy, když má pragma i její TŘÍDA. Bez toho
// nativní služba běžela (notifikace, `isRunning`), ale Dart smyčka (60s
// kontrola alarmů, 5min sync) se NIKDY nespustila — logcat „must be
// annotated" (zkušebna U11 B6). ⛔ Jen tahle anotace; logika beze změny.
// Hlídá `test/core/u12_entry_point_pragma_2026_10_18_test.dart`.
@pragma('vm:entry-point')
class BackgroundCgmService {
  BackgroundCgmService._();

  static const _foregroundChannelId = 'cgm_foreground';
  static const _alarmHighChannelId = 'cgm_alarm_high';
  static const _alarmLowChannelId = 'cgm_alarm_low';
  static const _signalLostChannelId = 'cgm_signal_lost';
  // M193: Rescue prompt channel
  static const _rescuePromptChannelId = 'rescue_prompt';
  static const _prefKeyLastRescuePrompt = 'bgcgm_last_rescue_prompt_ts';
  // M249: Night hypo pattern alert channel
  static const _nightHypoPatternChannelId = 'night_hypo_pattern_alert';
  static const _prefKeyLastNightHypoAlert = 'bgcgm_last_night_hypo_pattern_ts';
  static const _prefKeyNightHypoPatternEnabled = 'night_hypo_pattern_notifications';
  // M278: Predictive hypo alert
  static const _hypoPredictionChannelId = 'hypo_prediction_alert';
  static const _prefKeyLastHypoPrediction = 'bgcgm_last_hypo_prediction_ts';
  static const _prefKeyHypoPredictionEnabled = 'hypo_prediction_notifications';

  /// M153 — kanál pro varování „hypo riziko ≥ 70 b" (notifikace id 11).
  ///
  /// ⚠️ 2026-09-01: dřív to chodilo na [_foregroundChannelId], tedy na kanál
  /// TRVALÉ notifikace služby (`Importance.low` → **bez zvuku**). Varování
  /// před hypoglykémií se tak nedalo slyšet ani při vypnutém Nerušit, a kdo si
  /// otravnou trvalou notifikaci vypnul, umlčel si zároveň i tohle.
  ///
  /// ⛔ Není a nesmí být [AlarmDndService.bypassLowChannelId]: skóre je
  /// PREDIKCE (CGM + IOB + Garmin), ne naměřená hypoglykémie. Naměřené
  /// podkročení prahu jde vlastní cestou ([_fireThresholdAlarm]) a Nerušit
  /// přebíjí. Predikce, která budí přes Nerušit, si po prvním falešném
  /// poplachu vyslouží odebrání oprávnění — a tím umlčí i skutečný alarm.
  /// Hlídá to `alarm_default_on_and_dnd_test.dart`.
  @visibleForTesting
  static const String hypoRiskChannelId = _hypoPredictionChannelId;
  // FB-F (2026-07): proaktivní risk surface (poll /alerts/proactive).
  // ⚕️ Jemné INFORMATIVNÍ nudge (F3/F5/F6/F8/F10) — NIC neupravuje inzulín.
  // Master přepínač (default zap.) pro všechny proaktivní surface.
  static const _prefKeyProactiveEnabled = 'proactive_alerts_enabled';
  // Tichý kanál pro jemné informativní nudge (F3/F6/F8/F10).
  static const _proactiveGentleChannelId = 'proactive_gentle';
  // Hlasitější kanál pro F5 (rizikové okno + klesáš), ať si toho uživatel
  // včas všimne; znění zůstává jemné/informativní.
  static const _proactiveHypoWindowChannelId = 'proactive_hypo_window';
  // Throttle síťového pollu — signály jsou denní/týdenní, ne každých 5 min.
  static const _prefKeyProactivePollTs = 'bg_proactive_poll_ts';
  // Mobilní edge-trigger: klíče (type|fired_at) už zobrazených jemných alertů.
  static const _prefKeyProactiveShownKeys = 'bg_proactive_shown_keys';
  // FB-F5: cache personalizovaných rizikových hodin (obnovuje se z pollu),
  // + poslední F5 nudge (edge-trigger/cooldown).
  static const _prefKeyRiskyHours = 'bg_risky_hours';
  static const _prefKeyLastF5Nudge = 'bg_f5_risky_nudge_ts';

  /// Rozhodnutí ČLOVĚKA „monitoring na pozadí zapnutý/vypnutý".
  ///
  /// Veřejný, aby si dashboard, sync a úklid při přepnutí účtu
  /// ⛔ neduplikovali magický řetězec.
  ///
  /// 🔴 AUD-02 (14. 9. 2026): tohle je rozhodnutí konkrétního člověka —
  /// při **přepnutí účtu** se proto maže (`AccountSwitchCleanup`), ať
  /// `enableByDefaultIfUndecided()` vezme účet B jako nerozhodnutý
  /// a zapne mu monitoring podle politiky appky, ⛔ ne podle volby účtu A.
  static const String prefKeyEnabled = 'bgcgm_enabled';

  // ── 2026-08-31: MONITORING JE VÝCHOZÍ ZAPNUTÝ ─────────────────────────────
  //
  // PROČ: po čerstvé instalaci byl `bgcgm_enabled` `false`, `autoStart: false`
  // a wizard službu nezapínal — jediná cesta k alarmům vedla přes přepínač
  // v Nastavení, o kterém tester neví. Tester by tedy usnul s aplikací, která
  // hypo alarm NEVYHODNOCUJE. Pro appku, jejímž smyslem je noční alarm, je to
  // nejhorší možný výchozí stav.
  //
  // ⛔ ROZLIŠUJEME „NIKDY NEROZHODL" OD „VYPNUL":
  //   * klíč CHYBÍ            → uživatel nikdy nerozhodl → [defaultEnabled],
  //   * klíč je `false`       → uživatel VYPNUL          → respektovat,
  //   * klíč je `true`        → uživatel ZAPNUL          → běžet.
  // `getBool(...) ?? false` tenhle rozdíl smazalo, takže nerozhodnutý tester
  // spadl do stejné škatulky jako ten, co si monitoring vědomě vypnul.
  //
  // ⚠️ NÍŽE JSOU DVĚ FUNKCE A TO JE ZÁMĚR — nejsou to „dva různé defaulty":
  //
  //   [isEnabledIn]   = PŘÁNÍ (co má uživatel mít) — jediné místo v celém repu,
  //                     kde se výchozí hodnota vůbec vyskytuje. Používá se
  //                     k rozhodnutí „smíme monitoring zapnout?" a pro UI.
  //   [isMonitoringOn] = SKUTEČNOST (co je opravdu zapnuté). Tohle čtou
  //                     VŠECHNY runtime brány (boot guard, WorkManager,
  //                     watchdog, restart po zabití, dashboard).
  //
  // Most mezi nimi je [enableByDefaultIfUndecided]: v jediném, kontrolovaném
  // okamžiku (appka má session) přání ZHMOTNÍ do klíče. Runtime brány proto
  // nikdy nespustí službu dřív, než má co dělat — a přitom nerozhodnutý
  // uživatel skončí se zapnutými alarmy.

  /// Výchozí stav monitoringu pro uživatele, který o něm NIKDY nerozhodl.
  static const bool defaultEnabled = true;

  /// PŘÁNÍ: má tenhle uživatel mít monitoring zapnutý?
  ///
  /// Chybějící klíč = nerozhodnuto → [defaultEnabled]. Explicitní `false`
  /// (uživatel monitoring vypnul) se **nikdy** nepřebíjí.
  static bool isEnabledIn(SharedPreferences prefs) =>
      prefs.getBool(prefKeyEnabled) ?? defaultEnabled;

  /// SKUTEČNOST: je monitoring zapnutý (rozhodnutí padlo a znělo „ano")?
  ///
  /// Tohle čtou runtime brány. Nerozhodnuto ⇒ `false`, protože službu
  /// zapíná výhradně [enableByDefaultIfUndecided] / [startService] — a ty
  /// klíč zapíšou PŘED startem.
  static bool isMonitoringOn(SharedPreferences prefs) =>
      prefs.getBool(prefKeyEnabled) ?? false;

  /// Rozhodl už uživatel (nebo aplikace za něj) o monitoringu?
  static bool hasEnabledDecision(SharedPreferences prefs) =>
      prefs.containsKey(prefKeyEnabled);

  /// CO SE HLÁSÍ DO DOHLEDU: `true` / `false` / **`null` = „nevíme"**.
  ///
  /// ⛔ 2026-09-01 — PROČ TOHLE NENÍ [isMonitoringOn]:
  /// `isMonitoringOn` je runtime BRÁNA a její `?? false` je tam správně
  /// (nerozhodnutý uživatel nemá rozjíždět službu sám od sebe). Jenže tep to
  /// posílal na server jako TVRZENÍ „⛔ VYPNUTO uživatelem" — a to je o dvou
  /// úplně jiných stavech (chybějící klíč = *nerozhodnuto*, `false` = *uživatel
  /// vypnul*) tatáž lež jako zelená fajfka nad nulou dat. Dohled z toho vyrobil
  /// noční poplach, který nešel umlčet, protože telefon byl v pořádku.
  ///
  /// Server i dohled `null` od `false` odlišit umí (`monitoring_unknown`
  /// vs. `monitoring_disabled`), takže se „nevím" má kam propsat.
  static bool? reportedMonitoringState(SharedPreferences prefs) =>
      hasEnabledDecision(prefs) ? isMonitoringOn(prefs) : null;

  /// CO SE HLÁSÍ DO DOHLEDU o živém CGM zdroji: `false` / **`null` = „nevíme"**.
  ///
  /// 🪤 Do 16. 9. 2026 se posílalo natvrdo `cgmSourceConnected: null` —
  /// trubka natažená naprázdno. Pole existuje na obou koncích
  /// (`monitor_heartbeat_reporter.dart`, `backend/schemas/monitor_heartbeat.py`),
  /// ⛔ ale nikdo do ní nic nedal.
  ///
  /// ⛔⛔ `true` se odsud **NIKDY nevrací** — a to je ten důležitý detail.
  /// Nabízelo se *„chybí značka »žádný živý zdroj« ⇒ zdroj je připojený"*.
  /// ⭐ To by byla lež: `_detectCgmSourceWarning` se dřív otočí na tři jiné
  /// příznaky (`dashboard_bloc.dart:357-382` — reset trezoru, chybějící
  /// backend token, selhaný Dexcom login) a značky se **vůbec nedotkne**.
  /// A na čerstvé instalaci nevznikla nikdy.
  /// ⭐⭐ PRAVIDLO: *Absence značky ⛔ NENÍ důkaz opaku.*
  ///
  /// ⚠️ Proč se to nepočítá z `CgmSourceRegistry` přímo: Dexcom se pozná jen
  /// z trezoru (`FlutterSecureStorage`), do kterého background isolate
  /// ⛔ nevidí. Dexcom-only uživatel by dostal falešné „odpojeno".
  /// ⇒ Bereme zrcátko, které zapisuje POPŘEDÍ (`PrefKeys.cgmNoLiveSourceAt`)
  /// a které background už dnes čte.
  ///
  /// ⭐ Co tím dohled získá: **doložený ⛔ nález** (žádný živý zdroj ⇒
  /// nefungují ani alarmy), a jinak ticho. To je ta informace, co má cenu.
  static bool? reportedCgmSourceConnected(SharedPreferences prefs) =>
      prefs.getInt(PrefKeys.cgmNoLiveSourceAt) != null ? false : null;

  /// Kanonický stav monitoringu pro UI (Nastavení).
  ///
  /// ⚠️ Přepínač v Nastavení dřív ukazoval POUZE `isRunning()` (běží FGS?),
  /// zatímco alarmy i tep se řídí klíčem `bgcgm_enabled`. Když se ty dva
  /// rozešly (boot-resurekce služby, zamítnutý `stopSelf`), obrazovka tvrdila
  /// „✅ Běží" a dohled současně „⛔ VYPNUTO uživatelem" — obojí ze svého
  /// zdroje pravdivě, a uživatel neměl KDE ten rozdíl uvidět.
  static Future<bool> isEnabled() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      return isMonitoringOn(prefs);
    } catch (_) {
      return false;
    }
  }

  /// ČISTÉ ROZHODNUTÍ „smíme monitoring zapnout sami?" (testovatelné bez
  /// platformy).
  ///
  /// `true` jen když: uživatel nikdy nerozhodl **A** výchozí stav je zapnuto
  /// **A** aplikace už má session ([hasSession]).
  ///
  /// Ta poslední podmínka je odpověď na „kdy se má služba reálně rozběhnout".
  /// Bez backend tokenu smyčka stejně nic nenačte ani nepošle (skončí na
  /// `no_backend_token`), zato by na přihlašovací obrazovce nahodila
  /// foreground službu, zapsala chybovou telemetrii a nasadila pojistku
  /// mrtvého muže na něco, co ještě nemá co hlídat.
  @visibleForTesting
  static bool shouldEnableByDefault(
    SharedPreferences prefs, {
    required bool hasSession,
  }) {
    // Pořadí je podstatné: rozhodnutí uživatele se testuje PRVNÍ a vyhrává
    // nad vším ostatním.
    if (hasEnabledDecision(prefs)) return false;
    return defaultEnabled && hasSession;
  }

  /// Zapni monitoring, pokud o něm uživatel NIKDY nerozhodl a appka už má
  /// session. Vrací `true`, když se monitoring právě zapnul.
  ///
  /// Volá se ze dvou míst — obě až ve chvíli, kdy má appka token:
  ///   * [initialize] (start aplikace; pokrývá i restart telefonu a upgrade),
  ///   * `AuthRepositoryImpl.login()` (první přihlášení / registrace testera).
  /// Wizard tudy záměrně NEJDE: dokončit ho lze i opakovaně a přihlášení mu
  /// vždy předchází, takže by to jen přidalo třetí cestu k témuž.
  ///
  /// Nikdy nehází — selhání nesmí zablokovat start aplikace ani login.
  static Future<bool> enableByDefaultIfUndecided() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      // Rychlá zkratka: rozhodnuto ⇒ nesahat (a hlavně NEČÍST zabezpečené
      // úložiště — to je v background/testovém kontextu zbytečná práce).
      if (hasEnabledDecision(prefs)) return false;
      final hasSession = await _loadBackendAccessToken(prefs) != null;
      if (!shouldEnableByDefault(prefs, hasSession: hasSession)) return false;
      debugPrint('[BackgroundCGM] Výchozí zapnutí monitoringu (nerozhodnuto)');
      await startService();
      return true;
    } catch (e) {
      debugPrint('[BackgroundCGM] Výchozí zapnutí selhalo: $e');
      return false;
    }
  }

  // B7+ (2026-07): zapamatování stavu monitoringu přes logout → auto-obnova po loginu.
  //
  // 🔴 AUD-02 (14. 9. 2026): příznak zapsal ÚČET A při odhlášení. Když se
  // pak přihlásil NĚKDO JINÝ, `reenableIfWasEnabled()` mu monitoring zapnul
  // na základě cizího rozhodnutí — a rozběhl ho s prahy účtu A.
  // ⇒ Veřejný, aby ho `AccountSwitchCleanup` uměl při přepnutí smazat.
  static const String prefKeyReenableAfterLogin = 'bgcgm_reenable_after_login';
  // AUDIT-FIX 2026-06 #4: bgcgm_* prahy jsou LEGACY — kanonické jsou
  // PrefKeys.notif* klíče (viz pref_keys.dart). Tyto konstanty zůstávají
  // jen jako read-fallback pro stará data.
  static const _prefKeyHighThreshold = 'bgcgm_high_threshold';
  // N1 (2026-06-18): poslední vyhodnocená CGM hodnota pro edge-trigger prahů.
  static const _prefKeyPrevAlarmValue = 'bgcgm_prev_alarm_value';
  // 2026-07: NEWER-WINS koordinace více CGM zdrojů (Libre/LLU + Dexcom Share).
  // Epoch (ms) NEJNOVĚJŠÍHO čtení, které už řídilo alarm. Když oba zdroje
  // pollují paralelně a oba volají checkGlucoseAlarm, jeden pokles by cinkl 2×.
  // Řešení: alarmy řídí JEN nejčerstvější zdroj — opožděné (STARŠÍ) čtení
  // druhého zdroje se zahodí. Klíč je oddělený od background 'bg_last_alarm_ts'
  // (jiný isolate, jiná dedup logika) → foreground koordinaci neovlivní.
  static const _prefKeyLastAlarmSourceTs = 'cgm_last_alarm_source_ts';
  static const _prefKeyLowThreshold = 'bgcgm_low_threshold';
  static const _prefKeySignalLossEnabled = 'bgcgm_signal_loss_enabled';
  static const _prefKeyLastReadingTimestamp = 'bgcgm_last_reading_ts';

  // O-04 (Codex audit 2026-07): HEARTBEAT / HEALTH background monitoringu.
  // Monitoring může být „running", ale kvůli chybějícím LLU creds / expirovanému
  // backend tokenu / HTTP chybě reálně NEPOSÍLÁ data. Dřív se to jen `debugPrint`
  // a UI ukazovalo pouhé `isRunning()`. Tyto klíče (SharedPreferences — bez
  // schema změny) drží poslední pokus/úspěch/chybu, aby UI mohlo ukázat
  // „běží, ale poslední push selhal před X min (kód)". Zapisuje je background
  // isolate (foreground service i WorkManager), čte je settings_page.
  static const _prefKeyBgLastAttempt = 'bg_last_attempt_at';
  static const _prefKeyBgLastSuccess = 'bg_last_success_at'; // úspěšný CGM fetch

  // ── AUD8-005 (2026-07-31): heartbeat z MĚŘENÍ, ne z HTTP odpovědi ──────────
  //
  // PROBLÉM: `bg_last_success_at` se zapisoval při ÚSPĚŠNÉ HTTP odpovědi a
  // zapisovaly ho VŠECHNY tři cesty (FGS smyčka, WorkManager, popředí přes
  // `checkGlucoseAlarm`). UI z toho dělalo „Poslední CGM: právě teď", i když
  // senzor nedodával data hodiny — server totiž ochotně odpoví 200 i na
  // několik hodin stará data (reálně pozorováno: v Nastavení „právě teď",
  // v grafu „stará data před 23 minutami"). Jedna značka pro tři různé věci
  // = přesně příčina té lži.
  //
  // ŘEŠENÍ: oddělit VĚCI:
  //   * `bg_last_reading_measured_at` — čas MĚŘENÍ nejnovějšího viděného bodu
  //     (monotónní; tohle a nic jiného smí UI ukazovat jako „Poslední CGM"),
  //   * `bg_last_cycle_{fgs,wm,fg}_at` — kdy naposledy doběhl cyklus DANOU
  //     cestou (diagnostika + gate WorkManageru).
  // `bg_last_success_at` zůstává jako LEGACY (diagnostický export, zpětná
  // kompatibilita) — ale UI ho už jako „poslední CGM" nezobrazuje.

  /// Čas MĚŘENÍ nejnovějšího CGM bodu, který appka viděla (UTC ISO).
  static const _prefKeyBgLastReadingAt = 'bg_last_reading_measured_at';

  /// Poslední doběhlý cyklus foreground SLUŽBY (FGS isolate).
  static const _prefKeyBgCycleFgs = 'bg_last_cycle_fgs_at';

  /// Poslední doběhlý cyklus WorkManager pojistky (WM isolate).
  static const _prefKeyBgCycleWm = 'bg_last_cycle_wm_at';

  /// Poslední doběhlý cyklus POPŘEDÍ (hlavní isolate, otevřená appka).
  static const _prefKeyBgCycleFg = 'bg_last_cycle_fg_at';
  static const _prefKeyBgLastPushSuccess =
      'bg_last_push_success_at'; // úspěšný push na server
  static const _prefKeyBgLastErrorCode = 'bg_last_error_code';
  static const _prefKeyBgLastErrorAt = 'bg_last_error_at';
  static const _prefKeyBgLastReadingSource = 'bg_last_reading_source';
  static const _prefKeyBgConsecutiveFailures = 'bg_consecutive_failures';
  // ✅ O-04 (vyřešeno 2026-08-31): health snapshot se kromě UI v Nastavení
  // posílá i na server jako PROVOZNÍ TEP — `_bgSendHeartbeat()` na konci
  // cyklu v `_bgFlushTelemetry()` (za vyhodnocením alarmů). Bývalé
  // `TODO(O-04, backend)`; ponecháno jako odkaz pro komentář níž.

  // AUDIT-FIX 2026-06 v2: WorkManager pojistka (viz cgmWorkmanagerDispatcher)
  static const _wmUniqueName = 'glucobite-cgm-fallback';
  static const _wmTaskName = 'cgmFallbackSync';

  static final FlutterLocalNotificationsPlugin _notifications =
      FlutterLocalNotificationsPlugin();

  /// N-ALARM (2026-08-07): tenký seam nad pluginem — jediné místo, kudy
  /// smyčka plánuje/ověřuje PŘESNÉ budíky. Reaktivní alarmy (hypo/hyper)
  /// tudy ZÁMĚRNĚ NEJDOU a používají `_notifications` napřímo jako dosud.
  static final NotificationGateway _notifGateway =
      PluginNotificationGateway(_notifications);

  /// Initialize notification channels + background service.
  static Future<void> initialize() async {
    // Initialize local notifications
    const initAndroid = AndroidInitializationSettings('@mipmap/ic_launcher');
    const initSettings = InitializationSettings(android: initAndroid);
    await _notifications.initialize(
      initSettings,
      // I11/N7: i background-isolate plugin musí routovat klepnutí na
      // notifikaci (V6-Z / PREDAT V4-3: dřív „akční tlačítka“ — jen text).
      onDidReceiveNotificationResponse: onNotificationResponse,
      onDidReceiveBackgroundNotificationResponse:
          onBackgroundNotificationResponse,
    );

    // Create notification channels
    final androidPlugin =
        _notifications.resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin>();
    if (androidPlugin != null) {
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _foregroundChannelId,
          // ⭐ U14 / E2: český název + popis. ⛔ ID a důležitost beze změny.
          NazvyKanalu.monitorovaniNazev,
          description: NazvyKanalu.monitorovaniPopis,
          importance: Importance.low,
        ),
      );
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _alarmHighChannelId,
          NazvyKanalu.vysokaNazev, // U14 / E2 (dřív „High Glucose Alarm“)
          description: NazvyKanalu.vysokaPopis,
          importance: Importance.high,
          playSound: true,
          enableVibration: true,
        ),
      );
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _alarmLowChannelId,
          NazvyKanalu.nizkaNazev, // U14 / E2 (dřív „Low Glucose Alarm“)
          description: NazvyKanalu.nizkaPopis,
          importance: Importance.max,
          playSound: true,
          enableVibration: true,
        ),
      );
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _signalLostChannelId,
          NazvyKanalu.ztrataSignaluNazev, // U14 / E2 (dřív „Signal Lost“)
          description: NazvyKanalu.ztrataSignaluPopis,
          importance: Importance.defaultImportance,
        ),
      );
      // M193: Rescue prompt channel
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _rescuePromptChannelId,
          'Léčba hypoglykémie',
          description: 'Výzva k záznamu léčby při nízké glykémii',
          importance: Importance.high,
          playSound: true,
          enableVibration: true,
        ),
      );
      // M249: Night hypo pattern alert channel
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _nightHypoPatternChannelId,
          'Noční hypo vzorec',
          description: 'Varování při opakovaném vzorci večerní bolus → noční hypoglykémie',
          importance: Importance.high,
          playSound: true,
          enableVibration: true,
        ),
      );
      // M264c: Pizza effect reminder channel
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          'pizza_effect_reminder',
          'Pizza efekt',
          description: 'Připomínky druhé dávky u jídel s pizza efektem',
          importance: Importance.high,
          playSound: true,
          enableVibration: true,
        ),
      );
      // M278: Predictive hypo alert channel
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _hypoPredictionChannelId,
          'Prediktivn\u00ED hypo varov\u00E1n\u00ED',
          description: 'Varuje p\u0159ed predikovan\u00FDm poklesem CGM pod 3.9',
          importance: Importance.high,
          playSound: true,
          enableVibration: true,
        ),
      );
      // FB-F (2026-07): jemn\u00FD informativn\u00ED kan\u00E1l (F3/F6/F8/F10) \u2014 TICH\u00DD.
      // Proaktivn\u00ED tipy nesm\u00ED b\u00FDt ru\u0161iv\u00E9; nic neupravuj\u00ED na inzul\u00EDnu.
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _proactiveGentleChannelId,
          'Proaktivn\u00ED tipy',
          description: 'Jemn\u00E1 informativn\u00ED upozorn\u011Bn\u00ED (riziko no\u010Dn\u00ED hypo, '
              'po cvi\u010Den\u00ED, t\u00FDdenn\u00ED recovery, kontinuita wearables). '
              'Nic neupravuje inzul\u00EDn.',
          importance: Importance.low,
        ),
      );
      // FB-F5: rizikov\u00E9 \u010Dasov\u00E9 okno pro hypo + klesaj\u00EDc\u00ED glyk\u00E9mie \u2014 hlasit\u011Bj\u0161\u00ED,
      // a\u0165 si toho u\u017Eivatel v\u010Das v\u0161imne (zn\u011Bn\u00ED z\u016Fst\u00E1v\u00E1 jemn\u00E9/informativn\u00ED).
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          _proactiveHypoWindowChannelId,
          'Rizikov\u00E9 okno pro hypo',
          description: '\u010Casn\u00E9 jemn\u00E9 upozorn\u011Bn\u00ED, kdy\u017E jste v rizikov\u00E9m okn\u011B '
              'pro hypoglyk\u00E9mii a glyk\u00E9mie kles\u00E1.',
          importance: Importance.high,
          playSound: true,
          enableVibration: true,
        ),
      );
      // Odpočet ke kontrole u lékaře — připomínky (−14 d / −2 d). Tichý,
      // default importance (informativní, nesmí rušit jako glukózové alarmy).
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          'appointment_reminder',
          'Připomínky kontrol',
          description: 'Připomínky blížící se kontroly u lékaře',
          importance: Importance.defaultImportance,
        ),
      );
      // Hlídání zásob — low-stock notifikace (docházející inzulín / senzory).
      await androidPlugin.createNotificationChannel(
        const AndroidNotificationChannel(
          SupplyMonitorService.channelId,
          SupplyMonitorService.channelName,
          description: SupplyMonitorService.channelDesc,
          importance: Importance.high,
        ),
      );
    }

    // Initialize background service — M93: stable config
    // autoStart=false: user enables via Notifications page toggle.
    // autoStartOnBoot=true: once enabled, survives reboot.
    final service = FlutterBackgroundService();
    await service.configure(
      androidConfiguration: AndroidConfiguration(
        onStart: _onStart,
        autoStart: false,
        isForegroundMode: true,
        autoStartOnBoot: true,
        foregroundServiceNotificationId: 888,
        initialNotificationTitle: 'GlucoBite',
        initialNotificationContent: 'Monitorování glykémie aktivní',
        notificationChannelId: _foregroundChannelId,
        // A15 FGS timeout fix: specialUse místo dataSync (dataSync FGS je na
        // targetSdk 35+ capnutý na ~6 h/den → služba přes noc umřela → žádné
        // noční alarmy). specialUse = průběžný CGM monitoring + časově kritické
        // alarmy, bez 6h capu. Manifest: FOREGROUND_SERVICE_SPECIAL_USE + property.
        foregroundServiceTypes: [AndroidForegroundType.specialUse],
      ),
      iosConfiguration: IosConfiguration(
        autoStart: false,
        onForeground: _onStart,
      ),
    );

    // 2026-08-31: hypo alarm vs. režim Nerušit. Dorovnej nativní kanál
    // a ulož do prefs, na kterém ID se má alarm zobrazovat (background
    // isolate na MethodChannel nedosáhne, čte jen tenhle výsledek).
    // Best-effort — bez toho se hypo alarm chová jako dosud.
    try {
      final dnd = await AlarmDndService.refresh();
      debugPrint('[BackgroundCGM] DND bypass: aktivní=${dnd.active} '
          'kanál=${dnd.lowChannelId} oprávnění=${dnd.policyGranted}');
      // ⭐ 2026-08-31: most pro provozní tep. Oprávnění jdou spolehlivě zjistit
      // jen z HLAVNÍHO isolátu (plugin kanály), ale potřebuje je background
      // smyčka — tak je tady uložíme a ona si je přečte.
      //
      // ⛔ Co se nepodaří zjistit, se ukládá jako `null`, ne `false`. „Nevím"
      // se v dohledu pozná; vymyšlené `false` by vyrobilo falešný poplach
      // a vymyšlené `true` falešnou zelenou.
      await _cachePermissionsForHeartbeat(dnd);
    } catch (e) {
      debugPrint('[BackgroundCGM] DND refresh failed: $e');
    }

    // 2026-08-31: výchozí ZAPNUTO pro uživatele, který nikdy nerozhodl —
    // ale až tady, kdy už appka může mít session (viz
    // [enableByDefaultIfUndecided]). Bez session je to no-op a zkusí se to
    // znovu po přihlášení (`AuthRepositoryImpl.login`).
    await enableByDefaultIfUndecided();

    // M256: Auto-restart service if it was enabled but got killed by OS.
    // On app startup, check if bgcgm_enabled=true but service is not running.
    // This handles: OS process kill, low-memory eviction, Doze mode, app update.
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      if (isMonitoringOn(prefs)) {
        final running = await service.isRunning();
        if (!running) {
          debugPrint('[BackgroundCGM] M256: Service was enabled but not running — restarting');
          await service.startService();
        } else {
          debugPrint('[BackgroundCGM] M256: Service is enabled and running ✅');
        }
      }
    } catch (e) {
      debugPrint('[BackgroundCGM] M256: Auto-restart check failed: $e');
    }

    // AUDIT-FIX 2026-06 v2: inicializace WorkManager pojistky (audit §4.2 —
    // noční umírání). Registrace periodic jobu, pokud byl monitoring zapnutý
    // (ExistingWorkPolicy.keep → idempotentní). Při selhání se chová jako
    // dřív (jen FGS timery).
    try {
      await Workmanager().initialize(cgmWorkmanagerDispatcher);
      final prefs = await SharedPreferences.getInstance();
      if (isMonitoringOn(prefs)) {
        await _registerFallbackWork();
      }
    } catch (e) {
      debugPrint('[BackgroundCGM] WorkManager init failed: $e');
    }

    // N-ALARM2 (2026-08-24): dorovnání ČASOVANÝCH notifikací. MUSÍ být PŘED
    // `checkPendingOnStartup` háky níž — ty markery přeplánovávají, takže by
    // jinak přepsaly stopu „budík už vystřelil" (a připomínka by přišla
    // dvakrát). Zároveň je to hlavní důvod, proč se budíky nově nasazují
    // i bez jediného běhu background smyčky.
    try {
      await reconcileScheduledNotifications();
    } catch (e) {
      debugPrint('[BackgroundCGM] N-ALARM2: reconcile error: $e');
    }

    // M264: Check pending pizza effect reminder on startup
    try {
      await PizzaEffectReminderService.checkPendingOnStartup();
    } catch (e) {
      debugPrint('[BackgroundCGM] M264: Pizza reminder check error: $e');
    }

    // I11: dorovnani notifikaci docházejícího inzulínu (pending akce +
    // preplanovani) — vzor pizza checkPendingOnStartup.
    try {
      await GetIt.instance<InsulinCartridgeReminderService>()
          .checkPendingOnStartup();
    } catch (e) {
      debugPrint('[BackgroundCGM] I11: Cartridge reminder check error: $e');
    }

    // N7: dorovnani denni pripominky davky (pending save/snooze +
    // preplanovani). NFC variantu otevre az UI; auto-log probehne zde.
    try {
      await GetIt.instance<InsulinDoseReminderService>()
          .checkPendingOnStartup();
    } catch (e) {
      debugPrint('[BackgroundCGM] N7: Dose reminder check error: $e');
    }

    // Odpočet ke kontrole u lékaře — přeplánuj připomínky (−14 d / −2 d) dle
    // termínu uloženého v UserSettings (mirror profilu). Vzor: dávka výše.
    try {
      await AppointmentReminderService().checkAndReschedule();
    } catch (e) {
      debugPrint('[BackgroundCGM] Appointment reminder check error: $e');
    }

    // Hlídání zásob — při startu vyhodnoť zrcadlo zásob a fírni low-stock
    // notifikace (edge-trigger). Zrcadlo píše dashboard/obrazovka Zásob.
    try {
      await SupplyMonitorService.checkAndNotify(plugin: _notifications);
    } catch (e) {
      debugPrint('[BackgroundCGM] Supply monitor check error: $e');
    }

    // M144: Daily maintenance — auto-renew Garmin token if needed.
    unawaited(_runDailyMaintenance());
    Timer.periodic(const Duration(hours: 24), (_) {
      unawaited(_runDailyMaintenance());
    });

    // M153 → AUDIT v6: Hypo-risk přesunut do background loopu (_bgSyncCGM).

    // M249 → AUDIT v6: Noční vzorec přesunut do background loopu (_bgSyncCGM).

    // M278 → AUDIT v6: Predikce hypo přesunuta do background loopu (_bgSyncCGM).
  }

  /// M144: Check Garmin token expiry and auto-renew if <=30 days left.
  static Future<void> _runDailyMaintenance() async {
    try {
      final tokenService = GetIt.instance<GarminTokenService>();
      final renewed = await tokenService.checkAndRenewIfNeeded();
      if (renewed) {
        await _showNotification(
          id: 10,
          channelId: 'cgm_foreground', // reuse existing channel
          title: '\u231A Garmin token automaticky obnoven',
          body: 'Nov\u00FD token plat\u00ED 365 dn\u00ED. Zkop\u00EDrujte ho '
              'na hodinky: Nastaven\u00ED \u2192 Garmin Connect IQ.',
        );
        debugPrint('[GARMIN TOKEN] Auto-renewal successful');
      }
    } catch (e) {
      debugPrint('[GARMIN TOKEN] Daily maintenance error: $e');
    }
  }

  // M153/M249/M278 → AUDIT v6: hypo-risk, noční vzorec a predikce hypo
  // přesunuty do background loopu (_bgSyncCGM). Běží i na pozadí.

  /// N5: zaloguj vyvolanou notifikaci na backend (pro zpětné vyhodnocení).
  /// Self-contained (čte creds z prefs) → volatelné z obou isolatů.
  static Future<void> _logNotification(
    String type, {
    double? cgm,
    double? trend,
    double? predicted,
    double? threshold,
    Map<String, dynamic>? extra,
  }) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      // ⭐ „Tvůj server“ (B3): adresa ze zrcadla; neznámá ⇒ nelogovat (O-4).
      final url = await ServerConfig.adresaProIzolat(prefs);
      if (url == null) return;
      final token = await _loadBackendAccessToken(prefs);
      if (token == null) return;
      await _bgClient.post(
        Uri.parse('$url/api/v1/notifications/log'),
        headers: {
          'Authorization': 'Bearer $token',
          'Content-Type': 'application/json',
        },
        body: jsonEncode({
          'type': type,
          'fired_at': DateTime.now().toUtc().toIso8601String(),
          if (cgm != null) 'cgm_value': cgm,
          if (trend != null) 'trend': trend,
          if (predicted != null) 'predicted_value': predicted,
          if (threshold != null) 'threshold': threshold,
          if (extra != null) 'extra': extra,
        }),
      ).timeout(const Duration(seconds: 8));
    } catch (e) {
      debugPrint('[BGS] notif log error: $e');
    }
  }

  /// M93: Request notification permission (Android 13+).
  static Future<bool> requestNotificationPermission() async {
    final status = await Permission.notification.request();
    debugPrint('[BackgroundCGM] Notification permission: $status');
    return status.isGranted;
  }

  /// Je povolení notifikací UDĚLENÉ? (Android 13+ / POST_NOTIFICATIONS)
  ///
  /// Wizard 2026-08: `requestNotificationPermission()` výše se do 2026-08
  /// volalo JEN z ladicí obrazovky, takže běžný uživatel o povolení nikdy
  /// požádán nebyl a na Androidu 13+ mu nepřišel žádný alarm. Krok wizardu
  /// „Aby vás aplikace v noci vzbudila" potřebuje umět stav i **přečíst**,
  /// aby ho ukázal zeleně/červeně, aniž by uživateli vyskočil systémový
  /// dialog při pouhém zobrazení kroku. Proto tenhle read-only protějšek.
  static Future<bool> isNotificationPermissionGranted() async {
    return Permission.notification.isGranted;
  }

  /// M93: Check if battery optimization is ignored.
  static Future<bool> isBatteryOptimizationIgnored() async {
    return Permission.ignoreBatteryOptimizations.isGranted;
  }

  /// M93: Request battery optimization exemption.
  static Future<bool> requestBatteryOptimization() async {
    final status = await Permission.ignoreBatteryOptimizations.request();
    debugPrint('[BackgroundCGM] Battery opt exemption: $status');
    return status.isGranted;
  }

  /// ID testovací notifikace. ⛔ NESMÍ se krýt s žádným ostrým alarmem
  /// ani s pojistkou mrtvého muže (`BackgroundMonitorWatchdog.notifId` = 43).
  /// ⭐ Vystaveno jako konstanta právě proto, aby to šlo **hlídat testem**,
  /// ⛔ ne aby se to porovnávalo očima nad literálem.
  static const int testNotificationId = 99;

  /// 🧪 Pošle JEDNU testovací notifikaci.
  ///
  /// ⚠️⚠️ **CO TAHLE METODA ⛔ NETESTUJE — a proč se tak nesmí jmenovat:**
  /// Jde kanálem `cgm_alarm_high` (`Importance.high`, ⛔ bez `CATEGORY_ALARM`,
  /// ⛔ nepřebíjí Nerušit). **Hypo alarm** jde úplně jinudy:
  /// `AlarmDndService.lowAlarmChannelId(prefs)` (`cgm_alarm_low` /
  /// `cgm_alarm_low_dnd`), `Importance.max`, `CATEGORY_ALARM`, a Nerušit
  /// **přebíjí**. ⇒ Uživatel může mít nízký kanál ztlumený a tenhle test
  /// mu přesto projde **zeleně**.
  ///
  /// ⭐⭐ PRAVIDLO: *Zkouška, která jde jinou cestou než to zkoušené,
  /// ⛔ není zkouška — je to ujištění. A falešné ujištění na alarmové cestě
  /// je horší než přiznaná mezera.*
  /// ⇒ V Nastavení se proto jmenuje **„Vyzkoušet notifikaci"**,
  /// ⛔ NE „Test alarmu". Kdo to přejmenuje, musí nejdřív změnit kanál.
  ///
  /// 🔴 A kdyby to někdo chtěl poslat SKUTEČNÝM nízkým kanálem: ⛔ nikdy
  /// naslepo. Když `cgm_alarm_low_dnd` ještě neexistuje, Android ho založí
  /// sám s `bypassDnd = false` — a to je **nevratné** (vlastnosti kanálu po
  /// založení nejdou změnit, viz `AlarmDndChannel.kt:25-45`). ⇒ Noční alarm
  /// by od té chvíle ⛔ NIKDY nepřebil Nerušit. Nejdřív
  /// `AlarmDndService.refresh()`, teprve pak číst `lowAlarmChannelId`.
  ///
  /// ⛔ Nesahá na dedup (`bgcgm_alarm_shown_*`), na frontu budíků, na snooze
  /// ani na pojistku mrtvého muže.
  static Future<void> sendTestNotification() async {
    await _showNotification(
      id: testNotificationId,
      channelId: _alarmHighChannelId,
      title: '🧪 Test upozornění',
      body: 'Upozornění GlucoBite fungují správně!',
      // ⭐ Bez tohohle by se test zapsal do Centra notifikací jako
      // `cgm_alarm_high` ⇒ v archivu by vypadal jako **„Vysoká glykémie"**.
      // 🪤 Falešná stopa při zpětné rekonstrukci noci.
      type: 'test_notification',
    );
  }

  /// ID ZKOUŠKY alarmu nízké glykémie. ⛔ Jiné než ostrý hypo alarm (id 2) —
  /// zkouška ho tedy ⛔ nepřepíše ani nezruší, když zrovna visí, a obráceně.
  static const int testLowAlarmNotificationId = 98;

  /// Typ zkoušky v lokálním Centru notifikací. ⛔ NE `cgm_alarm_low` — jinak
  /// by se zkouška v archivu tvářila jako skutečná „Nízká glykémie".
  static const String testLowAlarmHistoryType = 'test_alarm_low';

  /// 🧪 RUN9c (10. 11. 2026): ZKOUŠKA alarmu nízké glykémie.
  ///
  /// ⭐ Na rozdíl od [sendTestNotification] jde **stejnou zobrazovací cestou
  /// jako skutečný hypo alarm** v [_fireThresholdAlarm]: stejný kanál
  /// (`AlarmDndService.lowAlarmChannelId` ⇒ `cgm_alarm_low_dnd` s přebitím
  /// Nerušit, nebo `cgm_alarm_low`), stejná funkce [_showNotification]
  /// (⇒ stejná důležitost `Importance.max`, `Priority.max`) a stejné
  /// `asAlarmCategory: true` (⇒ `CATEGORY_ALARM`). Zvuk a vibrace patří
  /// KANÁLU, takže jsou automaticky stejné. ⛔ Žádné vlastní nastavení kanálu.
  ///
  /// 🔴 Nejdřív `AlarmDndService.refresh()` — viz varování u
  /// [sendTestNotification]: bypass kanál smí založit JEN `AlarmDndService`
  /// (s ověřeným oprávněním), jinak by vznikl natrvalo bez přebití Nerušit.
  /// `refresh()` je tatáž funkce, kterou Nastavení volá při každém otevření.
  ///
  /// ⛔ NENÍ to alarm: ⛔ `_logNotification` (server / historie alarmů),
  /// ⛔ dedup `bgcgm_alarm_shown_*`, ⛔ fronta budíků, ⛔ eskalace, ⛔ sdílení.
  /// Jediný zápis je řádek v lokálním Centru notifikací (stejně jako
  /// u [sendTestNotification]) s typem [testLowAlarmHistoryType].
  /// Payload je `kind: info` ⇒ klepnutí jen otevře dialog s textem.
  ///
  /// Vrací ID kanálu, kterým zkouška šla (pro diagnostiku / test).
  static Future<String> sendTestLowAlarm({
    required String title,
    required String body,
    AlarmDndPlatform? platform,
  }) async {
    await AlarmDndService.refresh(platform: platform);
    final prefs = await SharedPreferences.getInstance();
    final channelId = AlarmDndService.lowAlarmChannelId(prefs);
    await _showNotification(
      id: testLowAlarmNotificationId,
      channelId: channelId,
      title: title,
      body: body,
      type: testLowAlarmHistoryType,
      asAlarmCategory: true,
    );
    return channelId;
  }

  // AUDIT-FIX 2026-06 v2: registrace/zrušení WorkManager pojistky.
  // 15 min je minimum pro periodic work; network constraint — bez sítě fetch
  // stejně nemá smysl.
  static Future<void> _registerFallbackWork() async {
    await Workmanager().registerPeriodicTask(
      _wmUniqueName,
      _wmTaskName,
      frequency: const Duration(minutes: 15),
      existingWorkPolicy: ExistingPeriodicWorkPolicy.keep, // workmanager 0.9: periodic policy
      constraints: Constraints(networkType: NetworkType.connected),
    );
    debugPrint('[BackgroundCGM] WorkManager fallback registered (15 min)');
  }

  /// Start the background service.
  static Future<void> startService() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(prefKeyEnabled, true);
    // A4-2: zapnutí monitoringu / nový login = zahoď high-water mark, ať první
    // cyklus pošle CELÉ okno. Kryje i přepnutí účtu (nový účet na serveru naše
    // body nemá, značka po starém účtu by je nechala „potvrzené").
    try {
      await prefs.remove(_prefKeyPushHwmMs);
      await prefs.remove(_prefKeyPushFullAtMs);
    } catch (_) {}
    final service = FlutterBackgroundService();
    await service.startService();
    // 2026-08-30: nasaď pojistku mrtvého muže hned. Kdyby se služba vůbec
    // nerozeběhla (OEM ji zamítne), uživatel se to dozví za 45 min — dřív to
    // nezjistil vůbec, protože jediná hlídka běžela až uvnitř té služby.
    await BackgroundMonitorWatchdog.heartbeat(prefs);
    // AUDIT-FIX 2026-06 v2: zapnout i WorkManager pojistku
    try {
      await _registerFallbackWork();
    } catch (e) {
      debugPrint('[BackgroundCGM] WorkManager register failed: $e');
    }
    debugPrint('[BackgroundCGM] Service started');
  }

  /// Stop the background service.
  ///
  /// 🔴 [vypnulUzivatel] — ZASTAVIL TO ČLOVĚK VĚDOMĚ? (oprava AUD-03, 14. 9. 2026)
  ///
  /// ⛔ Do 14. 9. tenhle parametr neexistoval a pojistka mrtvého muže se
  /// odzbrojovala **vždy**. Komentář u toho řádku přitom tvrdil
  /// *„monitoring vypnul UŽIVATEL"* — ⚠️ **předpoklad, který volající
  /// nezaručoval**: `stopService()` se volá i z `_forceCleanup()`, tedy
  /// z **vynuceného odhlášení po síťové chybě**.
  ///
  /// 🪤 Důsledek (nález externího auditu, ověřeno proti kódu): jedna `401`
  /// + dva neúspěšné pokusy o obnovu kvůli špatné síti ⇒ odhlášení ⇒
  /// zastavený sběr **a zároveň odzbrojená pojistka**, která měla přesně
  /// o tomhle stavu říct. ⇒ ⭐⭐ **Záchranná síť vypnutá tou samou cestou,
  /// která vyrobila pád.** Pacient se nedozvěděl ani to, že se nehlídá.
  ///
  /// ⭐ Výchozí hodnota je `false` **schválně**: kdo neví, jestli to vypnul
  /// člověk, ⛔ nesmí pojistku sundat. Watchdog sám o sobě píše, že
  /// *„směr chyby je vždy radši planý poplach než ticho"* — a tohle to
  /// konečně dodržuje.
  ///
  /// ⚠️ Pojistka ⛔ nic nezapíná a ⛔ nesahá na prahy — umí **jen poslat
  /// jednu notifikaci navíc**. ⇒ Nechat ji ozbrojenou je bezpečné.
  static Future<void> stopService({bool vypnulUzivatel = false}) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(prefKeyEnabled, false);
    final service = FlutterBackgroundService();
    service.invoke('stopService');
    if (vypnulUzivatel) {
      // 2026-08-30: monitoring vypnul UŽIVATEL → sundej pojistku mrtvého muže,
      // jinak by za 45 min hlásila poplach na vlastní vypnutí.
      await BackgroundMonitorWatchdog.disarm(prefs);
    } else {
      // 🔴 AUD-03: zastavilo se to BEZ vůle uživatele (vynucené odhlášení,
      // přepnutí účtu zvenčí…) ⇒ ⛔ pojistku NECHÁVÁME OZBROJENOU.
      // ⭐ Za 45 min řekne „alarmy se nevyhodnocují" — a to je přesně ta
      // informace, kterou v tu chvíli pacient potřebuje.
      debugPrint(
        '[BackgroundCGM] stop bez vule uzivatele -> watchdog ZUSTAVA ozbrojeny',
      );
    }
    // AUDIT-FIX 2026-06 v2: zrušit WorkManager pojistku
    try {
      await Workmanager().cancelByUniqueName(_wmUniqueName);
    } catch (e) {
      debugPrint('[BackgroundCGM] WorkManager cancel failed: $e');
    }
    debugPrint('[BackgroundCGM] Service stopped');
  }

  /// B7+ (2026-07): logout helper — zapamatuje, zda byl monitoring zapnutý, pak
  /// službu zastaví. Po dalším loginu `reenableIfWasEnabled()` zase zapne, ať
  /// uživatel po odhlášení nemusí monitoring ručně obnovovat.
  ///
  /// 🔴 [vypnulUzivatel] se **propouští** do [stopService] (AUD-03, 14. 9. 2026).
  /// ⭐ Výchozí `false` = vynucené odhlášení ⇒ pojistka mrtvého muže
  /// ⛔ **zůstává ozbrojená**.
  static Future<void> rememberEnabledAndStop({
    bool vypnulUzivatel = false,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    // 2026-08-31: PŘÁNÍ, ne skutečnost. Kdo se odhlásí dřív, než se výchozí
    // zapnutí stihlo zhmotnit (klíč ještě nebyl), má po dalším přihlášení
    // dostat monitoring taky — jinak by ho odhlášení tiše připravilo o alarmy.
    final wasEnabled = isEnabledIn(prefs);
    await prefs.setBool(prefKeyReenableAfterLogin, wasEnabled);
    await stopService(vypnulUzivatel: vypnulUzivatel);
  }

  /// B7+ (2026-07): po loginu zapni monitoring, pokud byl před odhlášením
  /// zapnutý (nová session = nový token → bezpečné). Jinak nedělá nic.
  static Future<void> reenableIfWasEnabled() async {
    final prefs = await SharedPreferences.getInstance();
    if (prefs.getBool(prefKeyReenableAfterLogin) ?? false) {
      await prefs.remove(prefKeyReenableAfterLogin);
      await startService();
    }
  }

  /// Check if service is running.
  static Future<bool> isRunning() async {
    final service = FlutterBackgroundService();
    return service.isRunning();
  }

  /// Get/set alarm thresholds.
  /// AUDIT-FIX 2026-06 #4: settery zapisují KANONICKÉ PrefKeys.notif* klíče,
  /// gettery čtou kanonický klíč s fallbackem na legacy bgcgm_* hodnotu.
  static Future<double> getHighThreshold() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getDouble(PrefKeys.notifHighThreshold) ??
        prefs.getDouble(_prefKeyHighThreshold) ??
        PrefKeys.defaultHighThreshold;
  }

  static Future<void> setHighThreshold(double value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(PrefKeys.notifHighThreshold, value);
  }

  static Future<double> getLowThreshold() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getDouble(PrefKeys.notifLowThreshold) ??
        prefs.getDouble(_prefKeyLowThreshold) ??
        PrefKeys.defaultLowThreshold;
  }

  static Future<void> setLowThreshold(double value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble(PrefKeys.notifLowThreshold, value);
  }

  static Future<bool> isSignalLossEnabled() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(PrefKeys.notifSignalLossEnabled) ??
        prefs.getBool(_prefKeySignalLossEnabled) ??
        true;
  }

  static Future<void> setSignalLossEnabled(bool value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(PrefKeys.notifSignalLossEnabled, value);
  }

  // ── Background isolate entry point ────────────────────────

  @pragma('vm:entry-point')
  static void _onStart(ServiceInstance service) async {
    DartPluginRegistrant.ensureInitialized();
    // AUD8-005: tenhle isolate = foreground SLUŽBA (FGS). Statiky jsou
    // per-isolate, takže značka cyklu půjde do vlastního klíče.
    _cyclePath = 'fgs';

    debugPrint('[BackgroundCGM] onStart — background isolate running');

    service.on('stopService').listen((_) {
      service.stopSelf();
      debugPrint('[BackgroundCGM] Service self-stopped');
    });

    // T2.3 (baterie/soukromí): boot guard. autoStartOnBoot=true → OS může službu
    // nahodit po restartu/aktualizaci i po ručním vypnutí (nativní BootReceiver
    // nezná náš flag). Kanonická pravda = `bgcgm_enabled`: když false, hned se
    // ukonči (žádné timery/fetch/wake). Zapínací cesty (startService/M256) flag
    // staví na true PŘED startem → uživatel, co monitoring chce, o alarmy nepřijde.
    try {
      final prefsGuard = await SharedPreferences.getInstance();
      await prefsGuard.reload();
      // 2026-08-31: SKUTEČNOST, ne přání. Nerozhodnutý uživatel (klíč chybí)
      // se sem dostane jen boot-resurekcí — a tehdy se službou nemáme co
      // dělat: zapnutí patří výhradně do enableByDefaultIfUndecided, které
      // navíc ověří, že appka má session.
      if (!isMonitoringOn(prefsGuard)) {
        debugPrint('[BackgroundCGM] onStart: monitoring není zapnutý → self-stop');
        // 2026-08-30: monitoring je vypnutý (boot-resurekce po ručním vypnutí)
        // → pojistka mrtvého muže nemá co hlídat, sundej ji.
        await BackgroundMonitorWatchdog.disarm(prefsGuard);
        service.stopSelf();
        return;
      }
    } catch (_) {}

    // M154: CGM sync every 5 minutes (background LLU fetch + push to backend)
    // M256: Wrap in try/catch — exception must NOT kill background isolate.
    unawaited(_bgSyncCGM());
    Timer.periodic(const Duration(minutes: 5), (_) {
      try {
        unawaited(_bgSyncCGM());
      } catch (e) {
        debugPrint('[BackgroundCGM] M256: CGM sync timer error: $e');
      }
    });

    // Poll every 60 seconds for alarm checks + notification update
    // M256: Wrap in try/catch — exception must NOT kill background isolate.
    Timer.periodic(const Duration(seconds: 60), (_) async {
      try {
        if (service is AndroidServiceInstance) {
          // T1.4 (baterie): trvalou notifikaci nastav JEN 1× (statický text bez
          // hodin) — dřív se přepisovala každou minutu kvůli času = zbytečné buzení.
          if (!_fgNotifShown && await service.isForegroundService()) {
            service.setForegroundNotificationInfo(
              title: 'GlucoBite — CGM',
              content: 'Monitoring aktivn\u00ed',
            );
            _fgNotifShown = true;
          }
        }
        await _checkAlarms();

        // AUDIT-FIX 2026-06 v2: missed-tick recovery (audit §4.2). V Doze
        // Android ticky Timer.periodic odkládá — když se isolate probudí
        // (maintenance window), tickne 60s timer dřív/častěji než 5min CGM
        // timer. Pokud poslední pokus o fetch byl před > 5 min, spustíme ho
        // hned odsud, ať se nečeká na zaspalý 5min timer.
        final last = _lastBgSyncAttempt;
        if (last == null ||
            DateTime.now().difference(last) > const Duration(minutes: 5)) {
          unawaited(_bgSyncCGM());
        }
      } catch (e) {
        debugPrint('[BackgroundCGM] M256: Alarm/notification timer error: $e');
      }
    });
  }

  // M154: Standalone LLU sync for background isolate.
  // Uses SharedPreferences for credentials (mirrored from secure storage
  // by LibreLinkUpService.login() in foreground).
  // Does NOT use GetIt, Dio, or any main-isolate dependencies.
  static const _prefLluToken = 'bg_llu_auth_token';
  static const _prefLluPatientId = 'bg_llu_patient_id';
  static const _prefLluRegion = 'bg_llu_region';

  /// 2026-08-16 (llu_http_400): SHA-256(userId) pro hlavičku `account-id`.
  /// Abbott ji na autentizovaných LLU endpointech (`/llu/connections`,
  /// `/llu/connections/{id}/graph`) VYŽADUJE — bez ní vrátí **HTTP 400**
  /// (špatně poskládaný request, ne špatné creds; ty jsou 401). Foreground
  /// [LibreLinkUpService] i serverový poller ji posílají odjakživa, background
  /// isolate ne → tahle cesta byla rozbitá vždy. Nevšimlo si toho nikdo,
  /// protože při Dexcomu se background větev s LLU vůbec nepoužívá (viz
  /// `hasLlu` v `_bgSyncCGM`) — probudil to až návrat na Libre.
  /// Zrcadlí sem [LibreLinkUpService.login] (foreground) i [_bgLluRelogin].
  static const _prefLluAccountId = 'bg_llu_account_id';

  /// Veřejný alias pro foreground zrcadlení (žádné duplicitní magic stringy).
  static const String prefLluAccountIdKey = _prefLluAccountId;

  /// Abbott `minimumVersion` — DRŽ SHODNĚ s `LibreLinkUpService._lluVersion`
  /// a `LLU_VERSION` v serverovém polleru. LLU API je nezdokumentované a
  /// Abbott verzi občas zvedne; při 4xx napříč cestami zkontroluj tohle první.
  static const String _lluVersion = '4.16.0';

  /// Hlavičky pro autentizované LLU GETy z background isolátu.
  ///
  /// ⚠️ `account-id` (SHA-256 z `user.id`) je od Abbottovy verze 4.7 POVINNÁ
  /// hlavička; bez ní vrací API **HTTP 400** (viz [_prefLluAccountId]).
  /// `login-id` posílá i foreground cesta a serverový poller — držíme paritu.
  /// Čistá funkce (žádné I/O) → jde otestovat, viz
  /// `test/core/services/background_llu_headers_test.dart`.
  @visibleForTesting
  static Map<String, String> lluGraphHeaders({
    required String token,
    String? accountId,
    String? loginId,
  }) {
    return <String, String>{
      'Authorization': 'Bearer $token',
      'product': 'llu.ios',
      'version': _lluVersion,
      'User-Agent': 'LibreLinkUp/$_lluVersion (iPhone; iOS 17.4.1; Scale/3.00)',
      'Accept': 'application/json',
      if (accountId != null && accountId.isNotEmpty) 'account-id': accountId,
      if (loginId != null && loginId.isNotEmpty) 'login-id': loginId,
    };
  }

  /// 2026-07-30: veřejné aliasy, aby dashboard mohl vyhodnotit „je přihlášený
  /// aspoň jeden živý CGM zdroj?" ze STEJNÝCH klíčů jako background loop
  /// (žádná duplikace magických stringů). Read-only použití.
  static const String prefLluTokenKey = _prefLluToken;

  /// U12 / B2: veřejný alias klíče „čas MĚŘENÍ poslední hodnoty, která šla do
  /// alarmů" — pruh na Přehledu podle něj pozná, jestli hodnoty chodí.
  /// ⛔ Jen čtení.
  static const String prefLastReadingTsKey = _prefKeyLastReadingTimestamp;
  static const String prefLluPatientIdKey = _prefLluPatientId;
  // ⭐ „Tvůj server“ (B3): klíč `bg_backend_url` = [ServerConfigKlice.bgBackendUrl]
  // — zapisuje ho `ServerConfig` (hlavní izolát i migrace v izolátu), čte
  // [ServerConfig.adresaProIzolat]. ⛔ Vlastní fallback adresy tu není.

  /// Je [source] doložitelně Dexcom? ⛔ `null`/neznámý ⇒ **`false`** — tohle
  /// se používá k tomu, aby se něco zahodilo, takže musí jít o POZITIVNÍ
  /// důkaz, ne o „nevypadá to na Libre".
  @visibleForTesting
  static bool isDexcomSource(String? source) =>
      source != null && source.toLowerCase().contains('dexcom');

  /// 🔌 SYAI (vlna Syai, fáze 2): je [source] doložitelně JINÝ CGM zdroj než
  /// Libre? Dexcom (i historické hodnoty s `dexcom`) nebo zdroj z registru,
  /// který není Libre (Syai, další). ⛔ `null` / neznámý / Libre ⇒ `false`
  /// (pozitivní důkaz — používá se k tomu, aby se něco zahodilo).
  @visibleForTesting
  static bool isDolozenyJinyZdrojNezLibre(String? source) {
    if (isDexcomSource(source)) return true;
    final d = CgmSourceRegistry.forSourceValue(source);
    return d != null && d.id != 'libre_linkup';
  }

  /// 🔌 SYAI (fáze 2): zápis stavu Syai po kontrole účtu — čas posledního
  /// měření (živost, hlídač stáří), heartbeat „Poslední CGM" (jen když
  /// jiné čtení není) a ověření odesílatele = JEN VAROVÁNÍ (rozhodnutí
  /// majitele 25. 10. 2026: hodnota se BERE VŽDY; nesoulad ⇒ jedna hláška
  /// při změně stavu, nejvýš 1× / 24 h). ⛔ Nikdy nehází.
  static Future<void> _bgZapisStavSyai(
    SharedPreferences prefs,
    SyaiKrokPozadi syai, {
    required bool jineCteni,
  }) async {
    try {
      final nejnovejsi = syai.nejnovejsiMereniMs;
      if (nejnovejsi != null) {
        final stary = prefs.getInt(SyaiKlice.prefPosledniHodnotaTs) ?? 0;
        if (nejnovejsi > stary) {
          await prefs.setInt(SyaiKlice.prefPosledniHodnotaTs, nejnovejsi);
        }
        if (!jineCteni) {
          await _bgRecordCgmSuccess(
            prefs,
            SyaiKlice.zdrojGlykemie,
            measuredAt: DateTime.fromMillisecondsSinceEpoch(nejnovejsi),
          );
        }
      }
      if (syai.nove.isEmpty) return;
      final ted = DateTime.now();
      final vysledek = vyhodnotOvereni(
        polozky: syai.nove,
        ocekavanyOtisk: prefs.getString(SyaiKlice.prefOtiskPodpisu),
        nedavneDatumyMs: <int>[
          for (final m in syai.proAlarm)
            if (DateTime.tryParse(m['timestamp'] as String? ?? '')
                case final DateTime t)
              t.millisecondsSinceEpoch,
        ],
      );
      final oznamit = await SyaiVarovaniStav.uloz(
        prefs: prefs,
        vysledek: vysledek,
        ted: ted,
      );
      if (oznamit) {
        await _showDataSourceInfoNotification(
          id: syaiVarovaniNoticeId,
          fallbackChannelId: _foregroundChannelId,
          title: kSyaiVarovaniNadpis,
          body: kSyaiVarovaniOdesilatel,
        );
      }
    } catch (e) {
      debugPrint('[BGS] Syai stav: $e');
    }
  }

  /// 🔌 SYAI (fáze 2): push měření Syai na server (`POST /glucose/readings/`,
  /// stejný endpoint i tvar jako Libre). Kurzor se posune AŽ po 200/201 —
  /// jinak se stejná měření pošlou příště (server deduplikuje
  /// `idempotency_key`). ⛔ Nikdy nehází, ⛔ nepřepisuje stav Libre pushe.
  ///
  /// ⭐ B-2 (27. 10. 2026): posílá se JEN serveru, který ve `version-info`
  /// hlásí `modules.cgm_syai: true` ([_bgSyaiServerPodporuje]); jinak kurzor
  /// stojí a data čekají ve frontě. Odmítne-li server položku jako
  /// `unknown_source`, kurzor stojí taky. ⛔ Alarm na pushi nezávisí.
  static Future<void> _bgPushSyai(
    SharedPreferences prefs,
    SyaiKrokPozadi syai, {
    required String url,
    required String token,
  }) async {
    try {
      final podpora = await _bgSyaiServerPodporuje(prefs, url);
      if (podpora != true) {
        await syaiZapisStavPushe(
          prefs,
          podpora == false
              ? SyaiKlice.stavPusheServerBezSyai
              : SyaiKlice.stavPusheNevime,
        );
        debugPrint('[BGS] Syai push: server Syai nehlasi -> kurzor stoji');
        return;
      }
      Future<http.Response> post(String t) => _bgClient
          .post(
            Uri.parse('$url/api/v1/glucose/readings/'),
            headers: {
              'Authorization': 'Bearer $t',
              'Content-Type': 'application/json',
            },
            body: jsonEncode({'readings': syai.kOdeslani}),
          )
          .timeout(const Duration(seconds: 15));
      var resp = await post(token);
      if (resp.statusCode == 401 || resp.statusCode == 403) {
        final novy = await _bgRefreshBackendToken(url);
        if (novy != null) resp = await post(novy);
      }
      final kurzor = syai.novyKurzor;
      final prijato = resp.statusCode == 200 || resp.statusCode == 201;
      if (prijato && syaiOdmitnutNeznamyZdroj(resp.body)) {
        // B-2: server Syai nezná (starší verze) ⇒ kurzor STOJÍ, po upgradu
        // serveru se vše pošle znovu (server deduplikuje `idempotency_key`).
        await SyaiServerPodpora.uloz(
          prefs,
          origin: url,
          podporuje: false,
          ted: DateTime.now(),
        );
        await syaiZapisStavPushe(prefs, SyaiKlice.stavPusheServerOdmitl);
        debugPrint('[BGS] Syai push: unknown_source -> kurzor stoji');
      } else if (prijato && kurzor != null) {
        await SyaiFronta.posunKurzor(prefs, kurzor);
        await syaiZapisStavPushe(prefs, null);
        // V-1 (b): staré díly potvrzené OBĚMA kurzory smí pryč.
        try {
          await SyaiFronta.uklidDiluZPrefs(
            prefs: prefs,
            dir: await SyaiNastaveni.slozka(),
          );
        } catch (_) {}
      } else if (!prijato) {
        debugPrint('[BGS] Syai push: HTTP ${resp.statusCode}');
      }
    } catch (e) {
      debugPrint('[BGS] Syai push: $e');
    }
  }

  /// B-2: hlásí server `modules.cgm_syai: true`? Uložené ověření pro týž
  /// server platí 6 h (ne: 1 h); jinak `GET /api/v1/version-info`. Síť
  /// selže ⇒ poslední známá hodnota téhož serveru, jinak `null` (nevíme ⇒
  /// ⛔ posílat). Nehází.
  static Future<bool?> _bgSyaiServerPodporuje(
    SharedPreferences prefs,
    String url,
  ) async {
    final ted = DateTime.now();
    final ulozeno = SyaiServerPodpora.zPrefs(prefs, url);
    if (ulozeno != null && ulozeno.platiK(ted)) return ulozeno.podporuje;
    try {
      final resp = await _bgClient
          .get(Uri.parse('$url/api/v1/version-info'))
          .timeout(const Duration(seconds: 10));
      final podpora =
          resp.statusCode == 200 ? syaiPodporaZVersionInfo(resp.body) : null;
      if (podpora != null) {
        await SyaiServerPodpora.uloz(
          prefs,
          origin: url,
          podporuje: podpora,
          ted: ted,
        );
        return podpora;
      }
    } catch (e) {
      debugPrint('[BGS] Syai version-info: $e');
    }
    return ulozeno?.podporuje;
  }

  // ── W-2 (2026-09-09): záměr uživatele u wearables (dont_use / pause) ─────
  //
  // ⛔ TÝKÁ SE JEN DVOU INFORMATIVNÍCH WEARABLE NOTIFIKACÍ („data
  //    nepřicházejí" à 6 h, „data chybí" à 24 h). Alarmy glykémie, signal-loss,
  //    watchdog ani CGM polling tohle NIKDY nečtou.

  /// Přečte cache záměrů `{key: intent}` z prefs — ⭐ FAIL-OPEN.
  ///
  /// Deleguje na [DataSourcesApiClient.readCachedIntents] (jediná parsovací
  /// logika, ⛔ žádná „skoro stejná" kopie). Ta sama vrací prázdnou mapu při
  /// chybějícím/poškozeném JSONu; tenhle obal navíc chytá i výjimku z prefs
  /// samotných, protože 🪤 v tomhle projektu už jednou spadl celý sběr dat
  /// kvůli výjimce v jedné pomocné cestě — z cyklu služby NESMÍ nic uniknout.
  ///
  /// Prázdná mapa = „nevíme" ⇒ volající nic neumlčí (chová se jako dosud).
  /// ⛔ Jen čtení — do prefs se tu nikdy nezapisuje.
  @visibleForTesting
  static Map<String, String> readWearableIntentsFailOpen(
    SharedPreferences prefs,
  ) {
    try {
      return DataSourcesApiClient.readCachedIntents(prefs);
    } catch (e) {
      debugPrint('[BGS] cache záměrů wearables nejde přečíst (fail-open): $e');
      return const <String, String>{};
    }
  }

  /// Má se zdroj [key] (`oura` / `garmin` / `health_connect` …) UMLČET?
  ///
  /// `true` JEN při výslovném `dont_use` nebo `pause` v [intents]. Chybějící
  /// klíč, `use` i jakákoli neznámá hodnota ⇒ `false` = upozornit jako dosud
  /// (pozitivní detekce: mlčíme jen na doložený záměr, ne na nevědomost).
  /// Čistá funkce (žádné I/O) → jde otestovat.
  @visibleForTesting
  static bool isWearableSourceMuted(Map<String, String> intents, String key) {
    final intent = intents[key];
    return intent == 'dont_use' || intent == 'pause';
  }

  /// Zahoď ZRCADLO přihlášení k LibreLinkUp v SharedPreferences.
  ///
  /// ⛔ Maže se JEN zrcadlo pro background isolát. E-mail a heslo v secure
  /// storage zůstávají netknuté — kdyby se uživatel k Libre vrátil, zrcadlo
  /// si `LibreLinkUpService.login()` obnoví samo. Nejhorší možný následek
  /// omylu je tedy „background cyklus jede přes server-pull", což je cesta,
  /// která pro Libre stejně funguje (serverový poller). Nikdy nehází.
  static Future<void> _bgClearStaleLluMirror(SharedPreferences prefs) async {
    try {
      if (prefs.getString(_prefLluToken) == null &&
          prefs.getString(_prefLluPatientId) == null) {
        return; // není co mazat → žádný zápis, žádný log
      }
      await prefs.remove(_prefLluToken);
      await prefs.remove(_prefLluPatientId);
      await prefs.remove(_prefLluRegion);
      await prefs.remove(_prefLluAccountId);
      debugPrint('[BGS] zahozeno zbytkové LLU zrcadlo — živý zdroj je Dexcom');
    } catch (e) {
      debugPrint('[BGS] úklid LLU zrcadla selhal: $e');
    }
  }

  // AUDIT-FIX 2026-06 v2: čas posledního pokusu o fetch — missed-tick
  // recovery v 60s timeru (audit §4.2).
  // AUD8-033: nastavuje se AŽ PO ZÍSKÁNÍ lease (viz _bgSyncCGM).
  static DateTime? _lastBgSyncAttempt;

  /// AUD8-005: která cesta právě běží. **Statická pole jsou PER-ISOLATE**,
  /// takže tenhle příznak cesty spolehlivě rozliší FGS isolate / WorkManager
  /// isolate / hlavní isolate, aniž bychom museli protahovat parametr přes
  /// všechna volání. Default `fg` = hlavní (foreground) isolate.
  static String _cyclePath = 'fg';

  /// AUD8-033: pořadové číslo lease v rámci isolatu — součást vlastnického
  /// tokenu (dva běhy v TÉMŽE isolatu by jinak mohly mít stejný mikročas).
  static int _leaseSeq = 0;

  /// AUD8-005: klíč „poslední cyklus" pro aktuální cestu.
  static String _cycleKeyForPath() {
    switch (_cyclePath) {
      case 'fgs':
        return _prefKeyBgCycleFgs;
      case 'wm':
        return _prefKeyBgCycleWm;
      default:
        return _prefKeyBgCycleFg;
    }
  }

  /// AUD8-005: heartbeat „poslední CGM" odvozený z ČASU MĚŘENÍ.
  ///
  /// Pravidla:
  ///  * `null` (nemáme čas měření) ⇒ nezapisuj NIC — raději „—" než lež,
  ///  * budoucí čas ⇒ zahoď (vadný vstup: špatná zóna / zamrzlý senzor),
  ///  * **monotónní** ⇒ opožděný nebo opakovaný STARŠÍ bod (druhý CGM zdroj,
  ///    /graph vrací ~12 h zpět) nesmí heartbeat „omladit".
  /// Best-effort — nikdy nehází (nesmí shodit smyčku, a tím alarmy).
  static Future<void> _recordMeasurementHeartbeat(
    SharedPreferences prefs,
    DateTime? measuredAt,
  ) async {
    if (measuredAt == null) return;
    try {
      final utc = measuredAt.toUtc();
      final now = DateTime.now().toUtc();
      if (utc.isAfter(now.add(const Duration(minutes: 2)))) return;
      final prevIso = prefs.getString(_prefKeyBgLastReadingAt);
      final prev = prevIso != null ? DateTime.tryParse(prevIso) : null;
      if (prev != null && !utc.isAfter(prev.toUtc())) return;
      await prefs.setString(_prefKeyBgLastReadingAt, utc.toIso8601String());
    } catch (_) {
      // Telemetrie se nikdy nesmí stát příčinou pádu smyčky.
    }
  }

  // ── A4-2 (baterie, 2026-08-26): HIGH-WATER MARK PRO PUSH NA SERVER ────────
  //
  // PROČ: LLU `/graph` vrací ~12 h zpět (~140 bodů) a do teď se CELÉ okno
  // pushovalo každých 5 minut, i když přibylo pár bodů. Server duplicity
  // zahodí (`idempotency_key`), takže to nic nekazí — jen to zbytečně stojí
  // data a čas rádia.
  //
  // ⛔ SMĚR JE ZÁMĚRNĚ FAIL-OPEN K POSÍLÁNÍ VÍC: raději pár hodnot navíc než
  // o jednu přijít. Značka se posouvá VÝHRADNĚ po POTVRZENÉM pushi (200/201)
  // a při jakékoli nejistotě se pošle CELÉ okno jako dosud (viz
  // [selectReadingsToPush]). Alarmy tudy vůbec neprocházejí — vyhodnocují se
  // z `readings` PŘED tímhle blokem a z PLNÉHO okna, ať se pošle cokoli.

  /// Epoch (ms) MĚŘENÍ nejnovějšího bodu, který server POTVRDIL (200/201).
  static const _prefKeyPushHwmMs = 'bg_push_hwm_ms';

  /// Kdy naposledy šlo na server CELÉ okno (epoch ms) — viz [_pushFullEvery].
  static const _prefKeyPushFullAtMs = 'bg_push_full_at_ms';

  /// Překryv pod značkou: posílá se i posledních ~15 min POD high-water markem.
  /// Pojistka proti hraničním případům (bod, který dorazil se zpožděním, drobná
  /// nepřesnost času) — server je stejně dedupne přes `idempotency_key`.
  static const _pushHwmOverlap = Duration(minutes: 15);

  /// Starší značka než tohle = byl výpadek → pošli celé okno (hojení děr).
  static const _pushHwmMaxAge = Duration(hours: 2);

  /// I při čerstvé značce pošli celé okno aspoň jednou za tuhle dobu.
  /// Samoléčicí pojistka pro případ, že se značka rozejde se serverem
  /// (přepnutí účtu, obnova DB ze zálohy, cokoli nepředvídaného).
  static const _pushFullEvery = Duration(hours: 1);

  /// Které z [readings] se mají poslat na server (A4-2 high-water mark).
  ///
  /// Vrací **týž seznam** (= celé okno), kdykoli si nejsme jistí:
  ///  * značka chybí nebo je nesmyslná (čerstvá instalace / po aktualizaci),
  ///  * značka je starší než [_pushHwmMaxAge] (výpadek → hoj díry),
  ///  * celé okno neslo dlouho ([_pushFullEvery]),
  ///  * cokoli v datech se nepodaří rozparsovat.
  ///
  /// Jinak vybere body novější než `hwm − `[_pushHwmOverlap]. Čistá funkce
  /// (žádné I/O) → testovatelná, viz
  /// `test/core/services/background_push_highwater_test.dart`.
  @visibleForTesting
  static List<Map<String, dynamic>> selectReadingsToPush(
    List<Map<String, dynamic>> readings, {
    required int? hwmMs,
    required int? lastFullPushMs,
    required DateTime now,
  }) {
    if (readings.isEmpty) return readings;
    if (hwmMs == null || hwmMs <= 0) return readings;
    final nowMs = now.millisecondsSinceEpoch;
    // Značka z budoucnosti = nedůvěryhodná (přenastavené hodiny) → celé okno.
    if (hwmMs > nowMs + const Duration(minutes: 2).inMilliseconds) {
      return readings;
    }
    if (nowMs - hwmMs > _pushHwmMaxAge.inMilliseconds) return readings;
    if (lastFullPushMs == null ||
        lastFullPushMs <= 0 ||
        nowMs - lastFullPushMs >= _pushFullEvery.inMilliseconds) {
      return readings;
    }

    final cutoffMs = hwmMs - _pushHwmOverlap.inMilliseconds;
    final selected = <Map<String, dynamic>>[];
    for (final r in readings) {
      final raw = r['timestamp'];
      if (raw is! String) return readings; // neznámý tvar → radši všechno
      final ts = DateTime.tryParse(raw);
      if (ts == null) return readings; // nerozparsovatelné → radši všechno
      if (ts.millisecondsSinceEpoch > cutoffMs) selected.add(r);
    }
    return selected;
  }

  /// A4-2: posuň high-water mark po POTVRZENÉM pushi. Monotónní (starší bod
  /// značku nikdy nesníží). Best-effort — nikdy nehází.
  static Future<void> _recordPushHighWaterMark(
    SharedPreferences prefs,
    List<Map<String, dynamic>> pushed, {
    required bool fullPush,
    required DateTime now,
  }) async {
    try {
      final newest = _newestReadingTs(pushed);
      if (newest != null) {
        final ms = newest.millisecondsSinceEpoch;
        if (ms > (prefs.getInt(_prefKeyPushHwmMs) ?? 0)) {
          await prefs.setInt(_prefKeyPushHwmMs, ms);
        }
      }
      if (fullPush) {
        await prefs.setInt(
          _prefKeyPushFullAtMs,
          now.millisecondsSinceEpoch,
        );
      }
    } catch (_) {
      // Značka je optimalizace, ne klinická data — nikdy nesmí shodit cyklus.
    }
  }

  /// AUD8-005: nejnovější ČAS MĚŘENÍ ze seznamu čtení (null = nic použitelného).
  static DateTime? _newestReadingTs(List<Map<String, dynamic>> readings) {
    DateTime? newest;
    for (final r in readings) {
      final raw = r['timestamp'];
      if (raw is! String) continue;
      final ts = DateTime.tryParse(raw);
      if (ts == null) continue;
      if (newest == null || ts.isAfter(newest)) newest = ts;
    }
    return newest;
  }

  // T1.4 (baterie): trvalá notifikace se má nastavit 1×, ne přepisovat každou
  // minutu (dřív obsahovala hodiny → zbytečný churn à 60 s).
  static bool _fgNotifShown = false;

  // T1.3 (baterie): jeden dlouhoživotní HTTP klient pro background isolate →
  // keep-alive, míň TLS handshaků na cyklus. Žije po dobu isolatu (zavře se
  // s ním). NEzavírat po každém requestu.
  static final http.Client _bgClient = http.Client();

  /// AUDIT-FIX 2026-06 v2: veřejný wrapper pro WorkManager pojistku
  /// (cgmWorkmanagerDispatcher běží mimo třídu).
  static Future<void> runBackgroundFetchOnce() => _bgSyncCGM();

  /// AUD8-M2-001: veřejný wrapper na signal-loss/stale detekci pro WM cestu
  /// (jinak `_checkAlarms` běží jen z 60s foreground timeru → při zabité FGS
  /// by pacient nedostal „ztráta signálu" u zamrzlého senzoru).
  static Future<void> runAlarmCheckOnce() => _checkAlarms();

  // ── O-04: health/heartbeat zápisy (best-effort, nikdy neshodí sync) ───────

  /// Zaznamenej NEÚSPĚCH cyklu: kód chyby + čas. [countAsFailure] rozliší
  /// přechodnou chybu (síť/HTTP/expirace) od pouhého „nenakonfigurováno"
  /// (chybí přihlášení) — druhé nezvyšuje počítadlo `bg_consecutive_failures`.
  static Future<void> _bgRecordFailure(
    SharedPreferences prefs,
    String code, {
    bool countAsFailure = true,
  }) async {
    try {
      await prefs.setString(_prefKeyBgLastErrorCode, code);
      await prefs.setString(
        _prefKeyBgLastErrorAt,
        DateTime.now().toUtc().toIso8601String(),
      );
      if (countAsFailure) {
        final n = (prefs.getInt(_prefKeyBgConsecutiveFailures) ?? 0) + 1;
        await prefs.setInt(_prefKeyBgConsecutiveFailures, n);
      }
    } catch (_) {
      // Health telemetrie se nikdy nesmí stát příčinou pádu smyčky.
    }
    // Diagnostická telemetrie (2026-08): SJEDNOCENÍ „poslední chyby".
    // `bg_last_error_code` dosud žil jen na telefonu (viděl ho leda export
    // diagnostiky). Tady se z něj stane i řádek na serveru, takže jde
    // vyhodnotit „co se na pozadí nejčastěji rozbíjí" napříč verzemi APK.
    // ⚠️ Jen ZÁPIS DO FRONTY (SharedPreferences) — ŽÁDNÁ síť: tohle běží
    // v CGM smyčce a nesmí ji o nic zdržet. Odesílá se až v _bgFlushTelemetry
    // (nejvýš jednou za 15 min) a jen se souhlasem.
    try {
      await ErrorTelemetry.instance.recordBackgroundFailure(
        code,
        context: 'path=$_cyclePath',
        severity: countAsFailure ? 'error' : 'warning',
      );
    } catch (_) {
      // Nikdy neshodit smyčku kvůli telemetrii.
    }
  }

  /// ⭐ AUTH-NIGHT (2026-08-30): nasaď pojistku mrtvého muže — ale VÝHRADNĚ
  /// tehdy, když cyklus prokazatelně DODAL CGM data (a tedy prošel
  /// vyhodnocením prahů).
  ///
  /// ## Proč ne na vstupu cyklu (jak to bylo do 8/2026)
  ///
  /// Pojistka má odpovídat na otázku „**vyhodnocují se alarmy?**", ne
  /// „otočila se smyčka?". Cyklus, který spadl na chybějícím tokenu, mrtvé
  /// síti nebo 500 ze serveru, se otočí úplně stejně jako zdravý — jen
  /// nevyhodnotí ANI JEDEN práh. Heartbeat na vstupu takový cyklus započítal
  /// jako zdraví a pojistku odsunul; hlídka tím kryla přesně ten stav, kvůli
  /// kterému vznikla.
  ///
  /// ## Riziko planého poplachu je záměrně přijaté
  ///
  /// 45 minut bez jediného CGM bodu = alarmy PROKAZATELNĚ neběží, ať je
  /// příčina jakákoli (token, síť, server, senzor). Ohlásit to je správně —
  /// viz doc `BackgroundMonitorWatchdog`: „Směr chyby je vždy radši planý
  /// poplach než ticho." Riziko je navíc malé: server-pull i LLU `/graph`
  /// vracejí i STARŠÍ body (limit=3 / ~12 h zpět), takže rozehřívání senzoru
  /// ani krátká díra v datech `readings` nevyprázdní.
  ///
  /// [readings] prázdné (nebo monitoring vypnutý) ⇒ NEnasazovat — budík
  /// doběhne a uživatel se to dozví.
  @visibleForTesting
  static Future<void> armWatchdogOnDelivery(
    SharedPreferences prefs,
    List<Map<String, dynamic>> readings, {
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    try {
      if (readings.isEmpty) return;
      // Jen když monitoring UŽIVATEL chce: `_bgSyncCGM` volá i popředí (sync
      // při otevření appky), a to běží i s vypnutým monitoringem — pojistka by
      // pak hlásila poplach na něco, co si uživatel vypnul sám.
      if (!isMonitoringOn(prefs)) return;
      await BackgroundMonitorWatchdog.heartbeat(
        prefs,
        gateway: gateway,
        now: now,
      );
    } catch (e) {
      // Pojistka nikdy nesmí shodit smyčku, kterou hlídá.
      debugPrint('[BGS] watchdog arm error: $e');
    }
  }

  /// AUTH-NIGHT (2026-08-30): zvedni TRVALÝ příznak „background smyčka nemá
  /// použitelný backend token" (= alarmy se nevyhodnocují).
  ///
  /// Časové razítko se zapisuje jen POPRVÉ, aby šlo poznat, JAK DLOUHO stav
  /// trvá; kód chyby se přepisuje vždy (poslední pravda). Best-effort.
  static Future<void> _markBackendTokenUnavailable(
    SharedPreferences prefs,
    String code,
  ) async {
    try {
      if (prefs.getInt(PrefKeys.bgBackendTokenUnavailableAt) == null) {
        await prefs.setInt(
          PrefKeys.bgBackendTokenUnavailableAt,
          DateTime.now().millisecondsSinceEpoch,
        );
      }
      await prefs.setString(PrefKeys.bgBackendTokenFaultCode, code);
    } catch (_) {
      // Telemetrie se nikdy nesmí stát příčinou pádu smyčky.
    }
  }

  /// Token je zase použitelný → zhasni příznak i cooldown notifikace, ať
  /// příští výpadek cinkne okamžitě (edge-trigger, vzor `_checkCgmSourceDisconnected`).
  static Future<void> _clearBackendTokenUnavailable(
    SharedPreferences prefs,
  ) async {
    try {
      if (prefs.getInt(PrefKeys.bgBackendTokenUnavailableAt) == null) return;
      await prefs.remove(PrefKeys.bgBackendTokenUnavailableAt);
      await prefs.remove(PrefKeys.bgBackendTokenFaultCode);
    } catch (_) {}
  }

  /// Diagnostická telemetrie (2026-08): pokus o odeslání nasbíraných chyb
  /// z background cyklu. Uvnitř je časový strop (nejvýš 1× za 15 min),
  /// exponenciální backoff a consent gate — tohle je jen spouštěč.
  ///
  /// PROČ TADY: telefon může běžet dny bez otevření appky (FGS/WM cyklus je
  /// jediné, co se spustí). Bez tohohle by chyby z pozadí zůstaly ve frontě,
  /// dokud uživatel appku neotevře — tedy přesně v situaci, kdy je nejvíc
  /// potřebujeme (noc, zabitá služba, mrtvý CGM zdroj).
  static Future<void> _bgFlushTelemetry() async {
    try {
      await ErrorTelemetry.instance.flushIfDue();
    } catch (_) {}
    // ⭐ 2026-08-31: PROVOZNÍ TEP („běží mi ještě sledování?"). Zavírá
    // bývalé `TODO(O-04, backend)` výš. Schválně TADY, na konci cyklu a vedle flushe
    // telemetrie:
    //   * veze se na síti, která už stejně běžela → nebudí rádio navíc,
    //   * je to za vyhodnocením alarmů → nemůže je zdržet,
    //   * jede i tehdy, když uživatel appku dny neotevře (a to je přesně
    //     situace, kdy o něm potřebujeme vědět).
    // Vlastní brzdy (30 min / 5 min při změně stavu) jsou v reportéru.
    try {
      await _bgSendHeartbeat();
    } catch (_) {}
  }

  /// Poskládej provozní snímek a předej ho reportéru.
  ///
  /// ⛔ Sbírá se JEN provozní stav — žádná glykémie, žádné prahy v mmol/L,
  /// jen `true/false`, že je alarm zapnutý. Oprávnění se čtou z cache, kterou
  /// plní HLAVNÍ isolát ([MonitorHeartbeatReporter.cachePermissions]) —
  /// plugin kanály v background isolátu spolehlivě nefungují.
  /// ⭐ Pošli provozní tep OKAMŽITĚ (mimo časovou brzdu).
  ///
  /// Volá se z Nastavení hned po vědomé změně uživatele (monitoring / Nerušit).
  /// Bez tohohle by se server o VYPNUTÍ monitoringu nedozvěděl nikdy — vypnutím
  /// totiž zaniká právě ta smyčka, která tep posílá — a o ZAPNUTÍ až za 30 minut.
  /// Nikdy nehází.
  static Future<void> sendHeartbeatNow() async {
    try {
      await _bgSendHeartbeat(force: true);
    } catch (e) {
      debugPrint('[BackgroundCGM] okamžitý tep selhal: $e');
    }
  }

  static Future<void> _bgSendHeartbeat({bool force = false}) async {
    final prefs = await SharedPreferences.getInstance();
    try {
      await prefs.reload();
    } catch (_) {}

    bool? cachedBool(String key) =>
        prefs.containsKey(key) ? prefs.getBool(key) : null;
    DateTime? parse(String key) {
      final raw = prefs.getString(key);
      return raw == null ? null : DateTime.tryParse(raw);
    }

    Map<String, Object?>? device;
    try {
      device = await DeviceContext.instance.resolve();
    } catch (_) {
      // Bez kontextu zařízení se tep pošle taky — verze APK je bonus,
      // „telefon žije" je to podstatné.
    }

    // ⚠️ `as String?` by na neočekávaném typu VYHODILO. Tep se nesmí rozbít
    // kvůli kosmetickému poli — když je hodnota jiného tvaru, prostě chybí.
    T? typed<T>(Object? value) => value is T ? value : null;

    final tokenFaultSince = prefs.getInt(PrefKeys.bgBackendTokenUnavailableAt);
    final snapshot = MonitorHeartbeatSnapshot(
      appVersion: typed<String>(device?['app_version']),
      osName: typed<String>(device?['platform']),
      osSdk: typed<int>(device?['os_sdk']),
      // ⛔ NE `isMonitoringOn` — to je runtime brána s `?? false`. Tep musí
      // umět říct „nevím" (viz [reportedMonitoringState]).
      monitoringEnabled: reportedMonitoringState(prefs),
      // ⚠️ `isRunning()` je plugin kanál — v background isolátu může selhat.
      // Když nevíme, pošleme `null` („nevím"), NE `false`; falešné „neběží"
      // by v dohledu vyrobilo poplach na zdravý telefon.
      fgsRunning: await _bgIsServiceRunning(),
      lastCycleFgsAt: parse(_prefKeyBgCycleFgs),
      lastCycleWmAt: parse(_prefKeyBgCycleWm),
      lastCycleFgAt: parse(_prefKeyBgCycleFg),
      lastReadingMeasuredAt: parse(_prefKeyBgLastReadingAt),
      lastReadingSource: prefs.getString(_prefKeyBgLastReadingSource),
      lastPushSuccessAt: parse(_prefKeyBgLastPushSuccess),
      consecutiveFailures: prefs.getInt(_prefKeyBgConsecutiveFailures) ?? 0,
      lastErrorCode: prefs.getString(_prefKeyBgLastErrorCode),
      lastErrorAt: parse(_prefKeyBgLastErrorAt),
      backendTokenFaultCode: prefs.getString(PrefKeys.bgBackendTokenFaultCode),
      backendTokenUnavailableSince: tokenFaultSince == null
          ? null
          : DateTime.fromMillisecondsSinceEpoch(tokenFaultSince),
      watchdogArmedFor: BackgroundMonitorWatchdog.armedFor(prefs),
      permNotifications:
          cachedBool(MonitorHeartbeatReporter.prefPermNotifications),
      permBatteryUnrestricted:
          cachedBool(MonitorHeartbeatReporter.prefPermBattery),
      permExactAlarms: cachedBool(MonitorHeartbeatReporter.prefPermExactAlarms),
      permDndPolicy: cachedBool(MonitorHeartbeatReporter.prefPermDndPolicy),
      dndBypassActive:
          cachedBool(MonitorHeartbeatReporter.prefDndBypassActive),
      // 🩺 B2-a (2026-09-21): oprávnění k Health Connectu — z cache, kterou
      // píše HLAVNÍ isolát (`HealthConnectService.checkPermissions` a návrat
      // do popředí). ⛔ Odsud se HC NEVOLÁ (kanál tu není); chybějící klíč
      // = ❔ nevíme = pole se nepošle, ⛔ ne `false`.
      hcPermissionsGranted:
          cachedBool(MonitorHeartbeatReporter.prefHcPermissionsGranted),
      alarmLowEnabled: prefs.getBool(PrefKeys.notifLowEnabled),
      alarmHighEnabled: prefs.getBool(PrefKeys.notifHighEnabled),
      alarmSignalLossEnabled: prefs.getBool(PrefKeys.notifSignalLossEnabled),
      cgmSource: prefs.getString(_prefKeyBgLastReadingSource),
      // 🪤 Do 16. 9. 2026 tu stálo natvrdo `null` — pole existovalo na obou
      // koncích, ⛔ ale nikdo do něj nic nedal. ⭐ Helper vrací jen `false`
      // (doloženo) nebo `null` (nevíme), ⛔ NIKDY `true` — viz jeho komentář.
      cgmSourceConnected: reportedCgmSourceConnected(prefs),
    );
    await MonitorHeartbeatReporter.reportIfDue(prefs, snapshot, force: force);
  }

  /// HLAVNÍ ISOLÁT: zjisti oprávnění a ulož je pro provozní tep.
  ///
  /// Volá se ze [initialize] (start appky). Každé zjištění je v samostatném
  /// `try` — když jedno selže, ostatní se pošlou dál a to nezjištěné zůstane
  /// `null` („nevím"), místo aby se celý blok zahodil.
  static Future<void> _cachePermissionsForHeartbeat(AlarmDndStatus dnd) async {
    final probed = await _probeRuntimePermissions();
    try {
      final prefs = await SharedPreferences.getInstance();
      await MonitorHeartbeatReporter.cachePermissions(
        prefs,
        notifications: probed.notifications,
        batteryUnrestricted: probed.battery,
        exactAlarms: probed.exact,
        dndPolicyGranted: dnd.policyGrantedOrUnknown,
        // ⚠️ `active`, ne `wanted`: zajímá nás, jestli alarm Nerušit
        // PROKAZATELNĚ přebíjí — ne jestli si to uživatel přeje.
        // ⛔ …a `*OrUnknown`, ne `active`: když nativní kanál neodpoví,
        // pošle se „nevím". `false` by tvrdilo poruchu, kterou nemáme čím
        // doložit (a dohled z ní dělá noční poplach).
        dndBypassActive: dnd.activeOrUnknown,
      );
    } catch (e) {
      debugPrint('[BackgroundCGM] cache oprávnění pro tep selhal: $e');
    }
  }

  /// HLAVNÍ ISOLÁT: zjisti tři runtime oprávnění, na kterých stojí alarmy.
  /// Každé v samostatném `try` — co se nepodaří zjistit, je `null` („nevím"),
  /// ⛔ nikdy vymyšlené `false`.
  static Future<({bool? notifications, bool? battery, bool? exact})>
      _probeRuntimePermissions() async {
    bool? notifications;
    bool? battery;
    bool? exact;
    try {
      notifications = await Permission.notification.isGranted;
    } catch (_) {}
    try {
      battery = await Permission.ignoreBatteryOptimizations.isGranted;
    } catch (_) {}
    try {
      exact = await Permission.scheduleExactAlarm.isGranted;
    } catch (_) {}
    return (notifications: notifications, battery: battery, exact: exact);
  }

  /// HLAVNÍ ISOLÁT: obnov cache oprávnění pro tep při NÁVRATU appky do popředí.
  ///
  /// ⭐ 2026-09-21: do té doby se cache plnila JEN při startu appky
  /// ([initialize] → [_cachePermissionsForHeartbeat]). Oprávnění se ale
  /// mění v SYSTÉMOVÉM nastavení — tedy vždycky mimo appku — a jediný
  /// okamžik, o kterém víme, že po takové změně proběhne, je návrat do
  /// popředí. Bez tohohle hlásil tep serveru stav z posledního startu
  /// appky, klidně dny starý: buď falešný poplach (oprávnění dávno uděleno),
  /// nebo — hůř — falešná zelená (oprávnění dávno odebráno, alarmy nemají
  /// jak doručit a dohled o tom neví).
  ///
  /// ⛔ Píše JEN runtime oprávnění (+ Health Connect, níž), Nerušit nechává
  /// na `AlarmDndService.refresh` (ten most dorovnává sám a má nevratnou
  /// operaci — zakládání kanálu — kterou tu nechceme spouštět při každém
  /// přepnutí okna). ⛔ Neposílá tep hned: změnu otisku zachytí příští
  /// cyklus změnovou cestou (≤ 5 min), `force` patří jen vědomé akci
  /// uživatele (viz [MonitorHeartbeatReporter.reportIfDue]).
  /// Nikdy nehází; ⛔ nesahá na alarmovou cestu.
  ///
  /// 🩺 2026-09-21 (B2-a): + oprávnění k Health Connectu. Zjišťuje se TADY,
  /// v hlavním isolátu, přes `HealthConnectService.checkPermissions()`
  /// (Android 14+ = dotaz na PackageManager přes vlastní kanál, ⛔ bez pluginu
  /// `health`; ≤ 13 = plugin za pojistkou). Co se nepodaří zjistit — nebo
  /// co neodpoví do [_hcProbeTimeout] — je `null` (❔ nevíme), ⛔ nikdy
  /// vymyšlené `false`. ⛔ Z background isolátu se tohle nevolá — HC kanál
  /// tam není (`_isUiIsolate` by to stejně zablokoval).
  static Future<void> refreshPermissionCacheForHeartbeat() async {
    try {
      final probed = await _probeRuntimePermissions();
      final hc = await _probeHealthConnectPermissions();
      final prefs = await SharedPreferences.getInstance();
      await MonitorHeartbeatReporter.cacheRuntimePermissions(
        prefs,
        notifications: probed.notifications,
        batteryUnrestricted: probed.battery,
        exactAlarms: probed.exact,
        hcPermissionsGranted: hc,
      );
    } catch (e) {
      debugPrint('[BackgroundCGM] obnova cache oprávnění selhala: $e');
    }
  }

  /// Strop pro kontrolu HC při návratu do popředí. Po vypršení = ❔ nevíme;
  /// `checkPermissions()` most dorovná sám, až (jestli) odpověď dorazí.
  static const Duration _hcProbeTimeout = Duration(seconds: 5);

  /// HLAVNÍ ISOLÁT: má appka oprávnění k Health Connectu?
  /// `true` / `false` / `null` = ❔ nevíme (viz
  /// [HealthConnectPermissionStatus.heartbeatValue]). Nikdy nehází.
  static Future<bool?> _probeHealthConnectPermissions() async {
    try {
      final hc = GetIt.instance.isRegistered<HealthConnectService>()
          ? GetIt.instance<HealthConnectService>()
          : HealthConnectService();
      final status = await hc
          .checkPermissions()
          .then<HealthConnectPermissionStatus?>((s) => s)
          .timeout(_hcProbeTimeout, onTimeout: () => null);
      return status?.heartbeatValue;
    } catch (e) {
      debugPrint('[BackgroundCGM] kontrola oprávnění HC selhala: $e');
      return null;
    }
  }

  /// „Běží foreground služba?" — `null`, když se to nedá zjistit.
  static Future<bool?> _bgIsServiceRunning() async {
    try {
      return await FlutterBackgroundService().isRunning();
    } catch (_) {
      return null;
    }
  }

  /// Zaznamenej ÚSPĚŠNÝ fetch CGM (data máme) — zdroj čtení + značka cyklu.
  ///
  /// AUD8-005: [measuredAt] = čas MĚŘENÍ nejnovějšího staženého bodu. Jen ten
  /// posouvá heartbeat „Poslední CGM"; úspěšná HTTP odpověď sama o sobě NE
  /// (server ochotně vrátí 200 i na hodiny stará data).
  static Future<void> _bgRecordCgmSuccess(
    SharedPreferences prefs,
    String source, {
    DateTime? measuredAt,
  }) async {
    try {
      final nowIso = DateTime.now().toUtc().toIso8601String();
      // LEGACY klíč (diagnostický export, zpětná kompatibilita). Znamená
      // „cyklus doběhl", NE „přišlo nové měření" — UI ho tak už nezobrazuje.
      await prefs.setString(_prefKeyBgLastSuccess, nowIso);
      // AUD8-005: oddělená značka PER CESTĚ (fgs / wm / fg).
      await prefs.setString(_cycleKeyForPath(), nowIso);
      await prefs.setString(_prefKeyBgLastReadingSource, source);
    } catch (_) {}
    await _recordMeasurementHeartbeat(prefs, measuredAt);
  }

  /// Zaznamenej ÚSPĚŠNÝ push na server → vyčisti chybu a vynuluj počítadlo.
  /// [clearError] = smaž navěšenou chybu. `false` použij, když cyklus sice
  /// dopadl dobře, ale JEN díky záchranné síti (viz fallback na server-pull
  /// v `_bgSyncCGM`): data teču, takže počítadlo selhání se nuluje, ale kód
  /// `llu_http_400` musí zůstat vidět — jinak by se ztišením zakryla informace,
  /// že přímá LLU cesta je rozbitá, a nikdo by ji neopravil.
  static Future<void> _bgRecordPushSuccess(
    SharedPreferences prefs, {
    bool clearError = true,
  }) async {
    try {
      await prefs.setString(
        _prefKeyBgLastPushSuccess,
        DateTime.now().toUtc().toIso8601String(),
      );
      await prefs.setInt(_prefKeyBgConsecutiveFailures, 0);
      if (clearError) {
        await prefs.remove(_prefKeyBgLastErrorCode);
        await prefs.remove(_prefKeyBgLastErrorAt);
      }
    } catch (_) {}
  }

  /// BUG1 (2026-07): foreground push heartbeat. Hlavní isolate (SyncService)
  /// úspěšně odeslal glukózu na server → posuň sdílený „poslední odeslání"
  /// heartbeat (`bg_last_push_success_at`, TENTÝŽ klíč jako background isolate),
  /// aby stav v Nastavení/dashboardu neukazoval „--", když se pushuje čistě
  /// z foregroundu. Píše ZÁMĚRNĚ jen timestamp — NEresetuje
  /// `bg_consecutive_failures` ani `bg_last_error_*` (to je health BACKGROUND
  /// monitoringu; úspěšný foreground push o jeho zdraví nevypovídá).
  /// SharedPreferences přežívá napříč isolaty; best-effort — nikdy neshodí sync.
  static Future<void> recordForegroundPushSuccess() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(
        _prefKeyBgLastPushSuccess,
        DateTime.now().toUtc().toIso8601String(),
      );
    } catch (_) {}
  }

  /// O-04: read-only snímek health stavu background monitoringu pro UI
  /// (settings_page). Klíče píše jiný isolate → `reload()` vynutí čerstvá data.
  static Future<BgMonitorHealth> getHealthSnapshot() async {
    final prefs = await SharedPreferences.getInstance();
    try {
      await prefs.reload();
    } catch (_) {}
    DateTime? parse(String key) {
      final raw = prefs.getString(key);
      if (raw == null) return null;
      return DateTime.tryParse(raw)?.toLocal();
    }

    return BgMonitorHealth(
      lastAttemptAt: parse(_prefKeyBgLastAttempt),
      lastCgmSuccessAt: parse(_prefKeyBgLastSuccess),
      // AUD8-005: pravdivý „poslední CGM" = čas MĚŘENÍ + značky per cestě.
      lastReadingAt: parse(_prefKeyBgLastReadingAt),
      lastCycleFgsAt: parse(_prefKeyBgCycleFgs),
      lastCycleWmAt: parse(_prefKeyBgCycleWm),
      lastCycleFgAt: parse(_prefKeyBgCycleFg),
      lastPushSuccessAt: parse(_prefKeyBgLastPushSuccess),
      lastErrorAt: parse(_prefKeyBgLastErrorAt),
      lastErrorCode: prefs.getString(_prefKeyBgLastErrorCode),
      lastReadingSource: prefs.getString(_prefKeyBgLastReadingSource),
      consecutiveFailures: prefs.getInt(_prefKeyBgConsecutiveFailures) ?? 0,
    );
  }

  /// AUDIT-FIX 2026-06 v2: parser Abbott formátu "M/d/yyyy h:mm:ss a".
  ///
  /// AUD8-006 (2026-07-31): logika se sjednotila se popředím i se SERVEREM —
  /// deleguje na sdílený [LibreAbbottTimestamp] (isolate-safe, žádné
  /// main-isolate závislosti, takže vzor M154 platí dál). [zoneName] je
  /// kanonická zóna z profilu (`PrefKeys.cgmLibreTimezone`); `null` ⇒ zóna
  /// zařízení = původní chování, tedy i beze změny `idempotency_key`.
  static DateTime? _parseAbbottTimestampBg(String ts, {String? zoneName}) =>
      LibreAbbottTimestamp.parse(ts, zoneName: zoneName);

  /// AUDIT-FIX 2026-06 v2: auto re-login LLU při 401 v background smyčce
  /// (audit §4.4 — „token expirace se nezotaví automaticky"). Credentials se
  /// čtou přímo z flutter_secure_storage (stejné klíče jako
  /// UserSettingsService: llu_email/llu_password) — best-effort; pokud
  /// secure storage v background isolate selže, chování zůstává jako dřív.
  /// Vrací nový token, nebo null.
  static Future<String?> _bgLluRelogin(SharedPreferences prefs) async {
    try {
      const storage = FlutterSecureStorage();
      final email = await storage.read(key: 'llu_email');
      final password = await storage.read(key: 'llu_password');
      if (email == null || email.isEmpty ||
          password == null || password.isEmpty) {
        debugPrint('[BGS] Re-login: no stored credentials');
        return null;
      }
      var region = prefs.getString(_prefLluRegion) ?? 'api-eu.libreview.io';
      // Max 2 pokusy — druhý po případném region redirectu.
      for (var attempt = 0; attempt < 2; attempt++) {
        final resp = await _bgClient.post(
          Uri.parse('https://$region/llu/auth/login'),
          headers: {
            // 2026-08-16: 'llu.ios' (dřív 'llu.android') — shodně s User-Agentem
            // (iPhone), s foreground [LibreLinkUpService] i se serverovým
            // pollerem. Nekonzistentní dvojice product/User-Agent je zbytečná
            // odchylka od cesty, o které víme, že Abbottovi prochází.
            'product': 'llu.ios',
            'version': _lluVersion,
            'User-Agent':
                'LibreLinkUp/$_lluVersion (iPhone; iOS 17.4.1; Scale/3.00)',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
          },
          body: jsonEncode({'email': email, 'password': password}),
        ).timeout(const Duration(seconds: 15));
        if (resp.statusCode != 200) {
          debugPrint('[BGS] Re-login failed: HTTP ${resp.statusCode}');
          return null;
        }
        final data = jsonDecode(resp.body) as Map<String, dynamic>;
        final inner = data['data'] as Map<String, dynamic>?;
        final redirect = inner?['redirect'] as bool?;
        final newRegion = inner?['region'] as String?;
        if (redirect == true && newRegion != null) {
          region = 'api-$newRegion.libreview.io';
          await prefs.setString(_prefLluRegion, region);
          continue;
        }
        final token =
            (inner?['authTicket'] as Map<String, dynamic>?)?['token']
                as String?;
        if (token != null) {
          await prefs.setString(_prefLluToken, token);
          // llu_http_400: z login odpovědi vytěž `user.id` → SHA-256 =
          // hlavička `account-id`, kterou Abbott na /connections i /graph
          // VYŽADUJE. Bez ní je každý další GET 400 (a background cesta tiše
          // nefunguje, jak se stalo 8/2026 po návratu na Libre).
          final userId = (inner?['user'] as Map<String, dynamic>?)?['id']
              ?.toString();
          if (userId != null && userId.isNotEmpty) {
            await prefs.setString(
              _prefLluAccountId,
              sha256.convert(utf8.encode(userId)).toString(),
            );
          }
          debugPrint('[BGS] Re-login OK');
          return token;
        }
        return null;
      }
    } catch (e) {
      debugPrint('[BGS] Re-login error: $e');
    }
    return null;
  }

  /// C1 (audit 2026-07): obnova BACKEND access tokenu v background isolate.
  ///
  /// Backend access token má 60min expiraci; ve foregroundu ho obnovuje
  /// AuthInterceptor přes refresh_token HttpOnly cookie. Background isolate ale
  /// cookie jar nesdílí, takže refresh token čte z Keystore-backed secure
  /// storage (zapisuje AuthRepositoryImpl při loginu/refreshi). Dřív se při
  /// expiraci backend tokenu jen zalogoval
  /// HTTP status a čtení se NEPUSHLo → noční díry v datech (audit C1).
  ///
  /// Vrací nový access token (a uloží ho do secure storage), nebo null.
  /// Graceful: při jakémkoli selhání vrátí null bez pádu a bez spamu.
  static Future<String?> _bgRefreshBackendToken(
    String backendUrl,
  ) async =>
      (await _bgObnovBackendToken(backendUrl)).token;

  /// 🔴 R1 / A2 (vlna 27. 10. 2026): výsledek obnovy jako TYP místo `null`.
  ///
  /// Dřív `null` znamenalo „odhlášen" i „síť spadla" — a obojí končilo
  /// stejně (smyčka bez CGM). Brána R1 ([smiCistCgmBezTokenu]) potřebuje
  /// rozlišit, jestli smí číst CGM dál bez našeho serveru.
  /// ⛔ Nic se tu nemaže, U9 hlášení 401/403 beze změny.
  static Future<({String? token, VysledekObnovyNaPozadi stav})>
      _bgObnovBackendToken(String backendUrl) async {
    try {
      const storage = FlutterSecureStorage();
      // AUTH-NIGHT: přes [_readSecure] — refresh token leží v TOMTÉŽ úložišti
      // jako access token, takže když je nečitelné, je nečitelné OBOJE.
      // Tenhle scénář je celá pointa: „obnovím z refresh tokenu" NEPOMŮŽE,
      // když je poruchou samo úložiště. Musí to jít vidět ven, ne zmizet.
      final faultPredtim = _secureReadFault;
      _secureReadFault = false;
      final refreshToken =
          await _readSecure(AuthSecureKeys.backgroundRefreshToken);
      final faultCteni = _secureReadFault;
      _secureReadFault = faultPredtim || faultCteni;
      if (refreshToken == null || refreshToken.isEmpty) {
        debugPrint('[BGS] Backend refresh: no mirrored refresh token');
        return (
          token: null,
          stav: klasifikujObnovu(
            chybiRefreshToken: true,
            poruchaUloziste: faultCteni,
          ),
        );
      }
      final resp = await _bgClient.post(
        Uri.parse('$backendUrl/api/v1/auth/refresh'),
        headers: {
          // /auth/refresh čte refresh token z HttpOnly cookie 'refresh_token'.
          // Hodnota je secrets.token_urlsafe (jen A-Za-z0-9_-), bezpečná
          // v Cookie hlavičce bez escapování.
          'Cookie': 'refresh_token=$refreshToken',
          'Content-Type': 'application/json',
        },
      ).timeout(const Duration(seconds: 15));
      if (resp.statusCode != 200) {
        debugPrint('[BGS] Backend refresh: HTTP ${resp.statusCode}');
        // 🔴 U9 (incident 16. 10. 2026): server obnovu PROKAZATELNĚ odmítl
        // (jen 401/403 — síť, 5xx, 429 ⛔ ne). Dřív jen chyba cyklu a
        // ⛔ ticho; teď po 2 odmítnutích po sobě JEDNA notifikace
        // „odhlášeno od serveru" (kanál `ucet_odhlasen`, klepnutí ⇒
        // přihlášení). ⛔ Nic se nemaže ani nezastavuje.
        if (resp.statusCode == 401 || resp.statusCode == 403) {
          await _bgHlasOdmitnutiObnovy();
        }
        return (
          token: null,
          stav: klasifikujObnovu(httpStatus: resp.statusCode),
        );
      }
      final Map<String, dynamic> data;
      try {
        data = jsonDecode(resp.body) as Map<String, dynamic>;
      } catch (_) {
        return (token: null, stav: VysledekObnovyNaPozadi.jinaChyba);
      }
      final newAccess = data['access_token'] as String?;
      if (newAccess == null || newAccess.isEmpty) {
        return (token: null, stav: VysledekObnovyNaPozadi.jinaChyba);
      }
      await storage.write(
        key: AuthSecureKeys.accessToken,
        value: newAccess,
      );
      debugPrint('[BGS] Backend token refreshed');
      await _bgPoUspesneObnove(data);
      return (token: newAccess, stav: VysledekObnovyNaPozadi.ok);
    } catch (e) {
      // Timeout / socket / TLS = síť (R1 Q4: smí se číst CGM dál).
      debugPrint('[BGS] Backend refresh error: $e');
      return (token: null, stav: VysledekObnovyNaPozadi.sit);
    }
  }

  /// 🔴 R1 / A2: čistá klasifikace výsledku obnovy na pozadí (testovatelná).
  ///
  /// * chybí refresh token: porucha úložiště ⇒ [VysledekObnovyNaPozadi.uloziste],
  ///   jinak [VysledekObnovyNaPozadi.bezRefreshTokenu] (= odhlášen);
  /// * HTTP 401 / 403 ⇒ [VysledekObnovyNaPozadi.odmitnuto] (server odhlásil);
  /// * HTTP 5xx / 429 / 408 ⇒ [VysledekObnovyNaPozadi.sit] (dočasné);
  /// * jiný kód ⇒ [VysledekObnovyNaPozadi.jinaChyba] (⛔ hádat „síť").
  @visibleForTesting
  static VysledekObnovyNaPozadi klasifikujObnovu({
    int? httpStatus,
    bool chybiRefreshToken = false,
    bool poruchaUloziste = false,
  }) {
    if (chybiRefreshToken) {
      return poruchaUloziste
          ? VysledekObnovyNaPozadi.uloziste
          : VysledekObnovyNaPozadi.bezRefreshTokenu;
    }
    final kod = httpStatus;
    if (kod == null) return VysledekObnovyNaPozadi.sit;
    if (kod == 200) return VysledekObnovyNaPozadi.ok;
    if (kod == 401 || kod == 403) return VysledekObnovyNaPozadi.odmitnuto;
    if (kod >= 500 || kod == 429 || kod == 408) {
      return VysledekObnovyNaPozadi.sit;
    }
    return VysledekObnovyNaPozadi.jinaChyba;
  }

  /// ╔══════════════════════════════════════════════════════════════════════╗
  /// ║  🔴 R1 — BRÁNA TOKENU (vlna 27. 10. 2026, Q4, podmínky auditora      ║
  /// ║  KONTROLA-R1-NAVRH §1). Smí smyčka bez tokenu NAŠEHO serveru číst   ║
  /// ║  CGM přímo (Libre) a ALARMOVAT? Push na server se vždy přeskočí.    ║
  /// ╚══════════════════════════════════════════════════════════════════════╝
  ///
  /// ✅ ANO jen když:
  ///   (a) zabezpečené úložiště nejde přečíst (`secure_storage_unreadable`),
  ///   (b) obnova selhala na síti / timeoutu / 5xx / 429 a zrcadlo refresh
  ///       tokenu EXISTUJE (= uživatel je přihlášený, jen server nejde).
  /// ⛔ NE: chybí refresh token (= odhlášen), obnova odmítnuta 401/403
  ///   (= server odhlásil — U9 jako dnes), jiná chyba, změna účtu nebo
  ///   serveru během cyklu, appka neví, kam patří, ale je bez lokálního
  ///   zdroje (od run6 / R1-C je lokálním zdrojem i Dexcom Share čtený
  ///   přímo z telefonu — [maLokalniZdrojCgm]).
  /// Prahy, kanály ani texty alarmů se tím ⛔ NEMĚNÍ.
  @visibleForTesting
  static bool smiCistCgmBezTokenu({
    required VysledekObnovyNaPozadi obnova,
    required bool poruchaUloziste,
    required bool maZrcadloRefreshTokenu,
    required bool ucetSeZmenil,
  }) {
    if (ucetSeZmenil) return false;
    if (poruchaUloziste || obnova == VysledekObnovyNaPozadi.uloziste) {
      return true;
    }
    return obnova == VysledekObnovyNaPozadi.sit && maZrcadloRefreshTokenu;
  }

  /// 🔴 R1-C (run6, 3. 11. 2026): má smyčka bez NAŠEHO serveru odkud číst
  /// CGM? Libre (LLU přímo), Syai (fronta v telefonu) a nově i Dexcom Share
  /// čtený přímo z telefonu ([dexcomPrimo] = údaje Dexcomu v trezoru).
  /// Dřív Dexcom-only bez serveru ⇒ `false` ⇒ tichý konec cyklu (bez alarmu).
  @visibleForTesting
  static bool maLokalniZdrojCgm({
    required bool libre,
    required bool syai,
    required bool dexcomPrimo,
  }) =>
      libre || syai || dexcomPrimo;

  /// 🔎 RUN8 A17 / K6-5 (5. 11. 2026): PLÁN hlavní cesty CGM cyklu na
  /// pozadí jako čistá funkce — pořadí, v jakém smyčka zkouší zdroje, když
  /// předchozí nedodá. ⚠️ Jen POPIS dnešního pořadí (run6 R1-C): smyčka ho
  /// ⛔ nečte, test `a17_k6_5_…` hlídá, že kód kroky volá v tomto pořadí.
  /// ⛔ Prahy, texty alarmů ani výběr alarmové řady se tím nemění.
  ///   * Libre v telefonu: LLU ⇒ (selhání) server ⇒ (selhání) Dexcom přímo;
  ///   * bez Libre: Dexcom přímo ⇒ (selhání / bez údajů) server.
  /// [maServer] = token našeho serveru; [maDexcomPrimo] = údaje v trezoru.
  @visibleForTesting
  static List<KrokCestyCgm> planCestyCgm({
    required bool maLlu,
    required bool maDexcomPrimo,
    required bool maServer,
  }) =>
      maLlu
          ? <KrokCestyCgm>[
              KrokCestyCgm.llu,
              if (maServer) KrokCestyCgm.server,
              if (maDexcomPrimo) KrokCestyCgm.dexcomPrimo,
            ]
          : <KrokCestyCgm>[
              if (maDexcomPrimo) KrokCestyCgm.dexcomPrimo,
              if (maServer) KrokCestyCgm.server,
            ];

  /// 🔎 RUN8 A17 / K6-5 (M6-2): zapsat selhání Dexcomu přímo do diagnostiky
  /// CYKLU (`bg_last_error_code`, počítadlo selhání, „push OK“ bez zhasnutí)?
  /// Jako HLAVNÍ cesta ano (DK11 — chyba musí být vidět). Jako DRUHÝ senzor
  /// k alarmu (Libre přes LLU je zdravá) ⛔ — jinak by Dexcom přepsal
  /// diagnostiku zdravé Libre cesty („odpojeno“, i když data tečou).
  /// Stav přihlášení Dexcomu (`dexcomLoginFailedAt`) se zapisuje v obou
  /// případech (týká se jen Dexcomu). ⛔ Alarmy to neovlivní.
  @visibleForTesting
  static bool zapsatSelhaniDexcomuDoDiagnostiky({required bool druhySenzor}) =>
      !druhySenzor;

  /// 🔴 R1-C / DK11: stav přímé cesty Dexcomu do příznaků, které čte UI
  /// (Nastavení → monitorování, banner Přehledu, notifikace id 41).
  ///
  /// * úspěch ⇒ telefon se k Dexcomu prokazatelně přihlásil a čte ⇒
  ///   zhasni `dexcomLoginFailedAt` a kód `dexcom_*` z minula (⛔ jiné kódy
  ///   — patří jiné cestě, např. tokenu serveru);
  /// * Dexcom ODMÍTL údaje (heslo / zámek) ⇒ rozsviť `dexcomLoginFailedAt`
  ///   (banner „Dexcom není přihlášen…“ + id 41), ⛔ přepisovat starší čas;
  /// * ostatní (síť, odklad, výpadek Dexcomu) ⇒ jen kód chyby (zapisuje
  ///   volající) — ⛔ tvrdit „špatné heslo“, když to nevíme.
  /// Nehází (volající to stejně balí).
  @visibleForTesting
  static Future<void> zapisStavDexcomuPrimo(
    SharedPreferences prefs,
    DexcomPozadiVysledek v, {
    required DateTime ted,
  }) async {
    try {
      if (v.uspech) {
        if (prefs.getInt(PrefKeys.dexcomLoginFailedAt) != null) {
          await prefs.remove(PrefKeys.dexcomLoginFailedAt);
        }
        final kod = prefs.getString(_prefKeyBgLastErrorCode);
        if (kod != null && kod.startsWith('dexcom_')) {
          await prefs.remove(_prefKeyBgLastErrorCode);
          await prefs.remove(_prefKeyBgLastErrorAt);
          await prefs.setInt(_prefKeyBgConsecutiveFailures, 0);
        }
      } else if (v.odmitnuto) {
        if (prefs.getInt(PrefKeys.dexcomLoginFailedAt) == null) {
          await prefs.setInt(
            PrefKeys.dexcomLoginFailedAt,
            ted.millisecondsSinceEpoch,
          );
        }
      }
    } catch (_) {
      // Diagnostika nesmí shodit alarmovou cestu.
    }
  }

  /// 🔴 U9: server na pozadí odmítl obnovu (401/403) ⇒ počítadlo
  /// a nejvýš JEDNA notifikace za událost. ⛔ Nikdy nehází.
  static Future<void> _bgHlasOdmitnutiObnovy() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      await VynuceneOdhlaseni.obnovaNaPozadiOdmitnuta(
        prefs,
        gateway: _notifGateway,
      );
    } catch (e) {
      debugPrint('[BGS] hlaseni odmitnute obnovy selhalo: $e');
    }
  }

  /// 🔴 U9: obnova na pozadí prošla ⇒ ulož `refresh_expires_at` (datum,
  /// ⛔ ne token) a vynuluj hlásič odmítnutí. ⛔ Nikdy nehází.
  static Future<void> _bgPoUspesneObnove(Map<String, dynamic> data) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await PlatnostPrihlaseni.ulozZOdpovedi(
        data,
        novePrihlaseni: false,
        prefs: prefs,
      );
      await VynuceneOdhlaseni.obnovaNaPozadiProsla(
        prefs,
        gateway: _notifGateway,
      );
    } catch (e) {
      debugPrint('[BGS] zapis po obnove selhal: $e');
    }
  }

  /// 🔴 U9 (incident 16. 10. 2026): volá `AuthRepositoryImpl.login()` hned
  /// po uložení nového tokenu ⇒ červený pruh „Aplikace není přihlášená
  /// k serveru…" zmizí hned, ⛔ ne až po dalším cyklu pozadí. Když by token
  /// dál nešel použít, smyčka příznak zapíše znovu. ⛔ Nikdy nehází.
  static Future<void> priPrihlaseniZhasniChybejiciToken() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await _clearBackendTokenUnavailable(prefs);
    } catch (_) {}
  }

  /// AUTH-NIGHT (2026-08-30): „zabezpečené úložiště se v TOMHLE cyklu
  /// nepodařilo PŘEČÍST".
  ///
  /// ⚠️ ROZLIŠENÍ, KTERÉ TU DŘÍV CHYBĚLO. `null` token znamenal dvě ÚPLNĚ jiné
  /// věci:
  ///   * „uživatel není přihlášený" — konfigurační stav, čekaný, nevadí,
  ///   * „úložiště hodilo výjimku" — PORUCHA.
  /// Obojí končilo stejným tichým `return` s `countAsFailure: false`. Poruchu
  /// tedy nezvedlo ani počítadlo chyb a v diagnostice vypadala jako odhlášení.
  ///
  /// Statická pole jsou PER-ISOLATE, takže se FGS / WorkManager / popředí
  /// navzájem nepletou. Nuluje se explicitně na začátku každého čtení tokenu.
  static bool _secureReadFault = false;

  /// Jedno místo, kudy background cesta sahá do [FlutterSecureStorage].
  /// Výjimku NEPOLYKÁ tiše — zvedne [_secureReadFault], aby volající uměl
  /// rozlišit „nic tam není" od „nešlo to přečíst".
  static Future<String?> _readSecure(String key) async {
    try {
      return await const FlutterSecureStorage().read(key: key);
    } catch (e) {
      _secureReadFault = true;
      debugPrint('[BGS] secure read "$key" selhalo: $e');
      return null;
    }
  }

  /// Jak se má zachovat cyklus, který NEMÁ použitelný backend token.
  ///
  /// Čistá funkce (žádné I/O) → testovatelná. Obě větve zvedají [authFault]:
  /// odhlášený uživatel i nečitelné úložiště znamenají TOTÉŽ — background
  /// alarmy (pro Dexcom-only jediné noční) se NEVYHODNOCUJÍ. Liší se jen kód
  /// a to, jestli jde o poruchu (počítá se do `bg_consecutive_failures`).
  @visibleForTesting
  static ({String code, bool countAsFailure}) classifyMissingBackendToken({
    required bool secureReadFailed,
  }) {
    return secureReadFailed
        // PORUCHA: úložiště existuje, ale nedalo se přečíst.
        ? (code: 'secure_storage_unreadable', countAsFailure: true)
        // Konfigurační stav: uživatel není přihlášený.
        : (code: 'no_backend_token', countAsFailure: false);
  }

  static Future<String?> _loadBackendAccessToken(
    SharedPreferences prefs,
  ) async {
    const storage = FlutterSecureStorage();
    try {
      var access = await _readSecure(AuthSecureKeys.accessToken);
      final legacyAccess =
          prefs.getString(AuthSecureKeys.legacyBackgroundAccessToken);
      final legacyRefresh =
          prefs.getString(AuthSecureKeys.legacyBackgroundRefreshToken);
      if (access == null && legacyAccess != null) {
        await storage.write(
          key: AuthSecureKeys.accessToken,
          value: legacyAccess,
        );
        access = legacyAccess;
      }
      if (legacyRefresh != null &&
          await _readSecure(AuthSecureKeys.backgroundRefreshToken) == null) {
        await storage.write(
          key: AuthSecureKeys.backgroundRefreshToken,
          value: legacyRefresh,
        );
      }
      return access;
    } catch (e) {
      _secureReadFault = true;
      debugPrint('[BGS] Secure backend token read failed: $e');
      return null;
    } finally {
      // GB-017: plaintext bearer credentials must not survive migration,
      // including when Keystore access fails (fail closed → re-login).
      await prefs.remove(AuthSecureKeys.legacyBackgroundAccessToken);
      await prefs.remove(AuthSecureKeys.legacyBackgroundRefreshToken);
    }
  }

  /// 2026-07 (P1): převede tělo GET /glucose/readings/ (CursorResponse) na
  /// STEJNÝ tvar `readings`, jaký vyrábí LLU parsing (value/timestamp/source/
  /// idempotency_key) → server-pull data projdou týmž downstream alarm blokem.
  /// Best-effort: nevalidní položky tiše přeskočí, nikdy nehází. Vrací počet
  /// přidaných čtení.
  static int _bgParseServerReadings(
    String body,
    List<Map<String, dynamic>> out,
  ) {
    try {
      final decoded = jsonDecode(body) as Map<String, dynamic>;
      final items = decoded['items'] as List<dynamic>?;
      if (items == null) return 0;
      var added = 0;
      for (final raw in items) {
        if (raw is! Map) continue;
        final v = raw['value'];
        final ts = raw['timestamp'];
        if (v is! num || ts is! String) continue;
        final parsedTs = DateTime.tryParse(ts);
        if (parsedTs == null) continue;
        final epochSeconds = parsedTs.millisecondsSinceEpoch ~/ 1000;
        out.add({
          'value': v.toDouble(),
          // Normalizuj na UTC ISO (shodně s LLU parsingem) — DateTime.parse
          // v downstream i checkGlucoseAlarm to pak zpracují identicky.
          'timestamp': parsedTs.toUtc().toIso8601String(),
          'source': (raw['source'] as String?) ?? 'server',
          'idempotency_key':
              (raw['idempotency_key'] as String?) ?? 'server_$epochSeconds',
        });
        added++;
      }
      return added;
    } catch (e) {
      debugPrint('[BGS] server readings parse error: $e');
      return 0;
    }
  }

  // ════════════════════════════════════════════════════════════════════════
  // 🚨 V1-A (25. 9. 2026): PRIORITNÍ SENZOR NA ALARMOVÉ CESTĚ POZADÍ
  //    (M01, M02, M03, NEW03, NEW04 — rozhodnutí majitele K2-1 / K3-1 / Q0)
  // ════════════════════════════════════════════════════════════════════════
  //
  // Rozhodovací kroky jsou vytažené do ČISTÝCH funkcí níž, aby šly testovat
  // „nocí" bez Androidu, sítě a notifikací
  // (`test/core/services/alarm_prioritni_senzor_2026_09_25_test.dart`).
  // `_bgSyncCGM` je jen skládá. ⛔ Brána [acceptAlarmReading], max-age brána
  // v [checkGlucoseAlarm] a pojistka [trendRateForAlarm] se NEMĚNÍ.

  /// M01: okno serverového pullu pro alarmy (`since = teď − 20 min`).
  /// 20 min = práh „prioritní má data" (15 min, `kCgmPreferredStaleAfter`)
  /// + jeden 5min cyklus rezervy, ať se na hraně neztratí poslední bod.
  @visibleForTesting
  static const Duration serverAlarmWindow = Duration(minutes: 20);

  /// ID tiché hlášky NEW04 („prioritní senzor neměří — hlídám podle …").
  /// ⛔ Nekryje se s alarmy (1–7, 11, 21, 22, 31, 33, 41–44, 300–369).
  @visibleForTesting
  static const int preferredFallbackNoticeId = 46;

  /// 🔌 SYAI (vlna Syai, fáze 2): ID hlášky „hodnoty nejsou úplně z aplikace
  /// Syai" (jen VAROVÁNÍ). Existující kanál „Zdroje dat" (jako id 46).
  @visibleForTesting
  static const int syaiVarovaniNoticeId = 47;

  /// Příznak „hláška NEW04 už byla ukázána" (hodnota = ID prioritního zdroje).
  static const _prefKeyPreferredFallbackNotified =
      'bg_alarm_pref_fallback_from';

  /// M01: URI serverového pullu. [0] = okno `since` (obsahuje body OBOU
  /// senzorů — dřívější `limit=3` vracel u dvou senzorů jen 3 body Libre
  /// a Dexcom se k alarmu nedostal). [1] = dřívější `limit=3` jako záloha,
  /// když okno nic nevrátí (zamrzlý senzor) — zachovává dnešní chování
  /// heartbeatu, pojistky mrtvého muže i ztráty signálu (vracejí se i
  /// starší body, max-age brána je pak správně odmítne).
  @visibleForTesting
  static List<Uri> serverReadingsUris(String backendUrl, DateTime now) {
    final base = Uri.parse('$backendUrl/api/v1/glucose/readings/');
    return <Uri>[
      base.replace(
        queryParameters: <String, String>{
          'since': now.toUtc().subtract(serverAlarmWindow).toIso8601String(),
          'newest_first': 'true',
          'limit': '200',
        },
      ),
      base.replace(
        queryParameters: const <String, String>{
          'limit': '3',
          'newest_first': 'true',
        },
      ),
    ];
  }

  /// Převede `readings` (mapy z LLU / serveru) na řádky pro výběr zdroje.
  /// Nevalidní položky tiše přeskočí, nikdy nehází.
  @visibleForTesting
  static List<CgmRowLike> alarmRowsFromReadings(
    Iterable<Map<String, dynamic>> readings,
  ) {
    final out = <CgmRowLike>[];
    for (final r in readings) {
      final v = r['value'];
      final ts = r['timestamp'];
      if (v is! num || ts is! String) continue;
      final parsed = DateTime.tryParse(ts);
      if (parsed == null) continue;
      final src = r['source'];
      out.add(
        CgmRowLike(
          source: src is String ? src : '',
          value: v.toDouble(),
          timestamp: parsed,
        ),
      );
    }
    return out;
  }

  /// M01 / NEW04: má se v tomhle cyklu (po ÚSPĚŠNÉM LLU fetchi) stáhnout
  /// i server, aby alarm viděl prioritní / druhý senzor?
  ///
  /// * režim „nejnovější" ⇒ ANO (obrazovka bere nejnovější ze všech zdrojů;
  ///   bez serveru by pozadí Dexcom vůbec nevidělo),
  /// * prioritní zdroj má v LLU datech bod ≤ 15 min ⇒ NE (není potřeba),
  /// * jinak (prioritní je Dexcom, nebo prioritní Libre mlčí) ⇒ ANO.
  @visibleForTesting
  static bool shouldPullServerForAlarm(
    CgmSourcePreference preference,
    List<Map<String, dynamic>> lluReadings, {
    required DateTime now,
  }) {
    if (preference.isLatest) return true;
    for (final r in alarmRowsFromReadings(lluReadings)) {
      final id = CgmSourceRegistry.forSourceValue(r.source)?.id;
      if (id != preference.preferredId) continue;
      if (now.difference(r.timestamp) <= kCgmPreferredStaleAfter) return false;
    }
    return true;
  }

  /// 🔴 K6-1 (run6 oprava, 3. 11. 2026, majitel *„1 ano“*): po úspěšném
  /// Dexcomu PŘÍMO (telefon bez Libre údajů) dotáhnout i server pro alarm?
  /// Server může nést druhý senzor (Libre chodí jen přes server) — bez něj by
  /// v režimu „nejnovější“ / při prioritě Libre alarm na pozadí jel jen podle
  /// Dexcomu. Stejné pravidlo jako u LLU větve ([shouldPullServerForAlarm]):
  /// priorita Dexcom + čerstvý Dexcom ⇒ NE, priorita Libre / „nejnovější“ ⇒ ANO.
  @visibleForTesting
  static bool dotahnoutServerPoDexcomuPrimo(
    CgmSourcePreference preference,
    List<Map<String, dynamic>> dexcomReadings, {
    required DateTime now,
  }) =>
      shouldPullServerForAlarm(preference, dexcomReadings, now: now);

  /// NEW03: výběr pro alarm z dat tohoto cyklu (LLU + případně server).
  /// Tenký adaptér nad [CgmSourceSelector.selectForAlarm] — ⛔ žádná vlastní
  /// logika výběru.
  @visibleForTesting
  static CgmAlarmSelection selectAlarmSeries(
    Iterable<Map<String, dynamic>> readings, {
    required CgmSourcePreference preference,
    required DateTime now,
  }) =>
      CgmSourceSelector.selectForAlarm(
        alarmRowsFromReadings(readings),
        preference: preference,
        now: now,
      );

  /// M02: strojový kód pro výjimku z LLU (Abbott) cesty.
  @visibleForTesting
  static String classifyLluException(Object e) {
    if (e is TimeoutException) return 'llu_timeout';
    if (e is IOException || e is http.ClientException) return 'llu_network';
    if (e is FormatException || e is TypeError) return 'llu_parse';
    return 'llu_exception';
  }

  /// M02: spustí LLU fetch tak, že JAKÁKOLI výjimka (timeout, síť, rozbitá
  /// odpověď) skončí kódem chyby — a volající tím přepne na server.
  ///
  /// Dřív výjimka z `fetchGraph(...).timeout(15 s)` nebo z `jsonDecode`
  /// propadla až do vnějšího `catch` v `_bgSyncCGM` ⇒ celý cyklus skončil
  /// BEZ vyhodnocení alarmů, i když tatáž data ležela na serveru.
  /// Vrací `null` = úspěch, jinak kód (ten z [fetch], nebo z výjimky).
  @visibleForTesting
  static Future<String?> guardLluFetch(
    Future<String?> Function() fetch, {
    Future<void> Function(String code)? onException,
  }) async {
    try {
      return await fetch();
    } catch (e) {
      final code = classifyLluException(e);
      debugPrint('[BGS] LLU výjimka ($code): $e → přepínám na server');
      if (onException != null) {
        try {
          await onException(code);
        } catch (_) {
          // Záznam chyby nesmí shodit přepnutí na server.
        }
      }
      return code;
    }
  }

  /// M03: body pro PREDIKCI hypo (id 31) — jen čerstvé (≤ [maxAge], tedy
  /// práh ztráty signálu) a jen z JEDNOHO (vybraného) zdroje.
  /// Méně než 3 body ⇒ prázdný seznam ⇒ predikce MLČÍ („nevím").
  ///
  /// Dřív se brala celá odpověď LLU `/graph` (~12 h zpět): senzor zamrzlý
  /// v 1:00 na klesajících hodnotách tak ve 3:00 pořád „předpovídal" hypo
  /// a radil jíst. ⭐ Mlčet je u predikce bezpečné — skutečnou hypo hlásí
  /// prahový alarm a ztrátu dat signal-loss.
  @visibleForTesting
  static List<CgmRowLike> freshSeriesForPrediction(
    List<CgmRowLike> series, {
    required DateTime now,
    required Duration maxAge,
  }) {
    final fresh = <CgmRowLike>[
      for (final r in series)
        if (!r.timestamp.isAfter(now.add(const Duration(minutes: 2))) &&
            now.difference(r.timestamp) <= maxAge)
          r,
    ];
    fresh.sort((a, b) => b.timestamp.compareTo(a.timestamp));
    return fresh.length >= 3 ? fresh : const <CgmRowLike>[];
  }

  /// M03 + 🆕 O1 → c: řady pro predikci — jedna na KAŽDÝ zdroj, podle
  /// kterého se v tomhle cyklu alarmuje ([CgmAlarmSelection.alarmTargets]).
  /// Priorita nastavená / jeden senzor ⇒ jediná řada (jako V1-A).
  /// Režim „oba senzory" ⇒ řada KAŽDÉHO čerstvého senzoru zvlášť.
  /// ⛔ Žádná řada nikdy nemíchá body dvou senzorů. Řady s < 3 čerstvými
  /// body vypadnou (predikce z nich mlčí).
  @visibleForTesting
  static List<List<CgmRowLike>> predictionSeriesForAlarm(
    CgmAlarmSelection selection, {
    required DateTime now,
    required Duration maxAge,
  }) =>
      <List<CgmRowLike>>[
        for (final target in selection.alarmTargets)
          freshSeriesForPrediction(target.series, now: now, maxAge: maxAge),
      ].where((s) => s.isNotEmpty).toList();

  /// NEW04 / K3-1: ukázat / zrušit tichou hlášku „prioritní neměří".
  /// Jednou za výpadek; návrat prioritního příznak vynuluje.
  ///
  /// ⭐ VINT-05 (audit 2026-09-27, rozhodnutí 28. 9. — Q-C4 A): „hlídám podle
  /// zálohy" JEN když je záloha ČERSTVÁ — stejný práh jako brána stáří
  /// prahového alarmu (`checkGlucoseAlarm`, AUD8-M2-001: nejnovější bod
  /// starší než „ztráta signálu po X min" [maxAgeMinutes] se nevyhodnotí).
  /// Dřív: Dexcom mlčí 30 min, Libre 20 min ⇒ hláška tvrdila, že alarmy
  /// běží podle Libre, ale brána stáří je podle něj už nepouštěla (falešné
  /// uklidnění). Zestárne-li i záloha, ukázaná hláška se STÁHNE (`reset`);
  /// o výpadku mluví „Ztráta signálu CGM". ⛔ Žádný alarm se tím nemění —
  /// je to jen tichá informační hláška (kanál „Zdroje dat").
  @visibleForTesting
  static PreferredFallbackNoticeAction preferredFallbackNoticeAction({
    required CgmSourcePreference preference,
    required CgmAlarmSelection selection,
    required bool alreadyShown,
    required DateTime now,
    required int maxAgeMinutes,
  }) {
    final newest = selection.newest;
    // Stejné porovnání jako brána stáří v `checkGlucoseAlarm`
    // (`difference(...).inMinutes > práh` ⇒ nevyhodnotí).
    final zalohaCerstva = newest != null &&
        now.difference(newest.timestamp).inMinutes <= maxAgeMinutes;
    final fellBackNow = !preference.isLatest &&
        selection.fellBack &&
        selection.sourceId != null &&
        zalohaCerstva;
    if (fellBackNow) {
      return alreadyShown
          ? PreferredFallbackNoticeAction.none
          : PreferredFallbackNoticeAction.show;
    }
    // Žádná data vůbec = není čím „hlídat" (to řeší ztráta signálu) ⇒
    // příznak nech, ať se hláška po návratu druhého senzoru neopakuje.
    if (selection.sourceId == null) return PreferredFallbackNoticeAction.none;
    return alreadyShown
        ? PreferredFallbackNoticeAction.reset
        : PreferredFallbackNoticeAction.none;
  }

  /// NEW04: text tiché hlášky. // TODO l10n (texty vlastní balík V1-D)
  ///
  /// ⭐ VINT-05 (Q-C4 A): místo natvrdo „15 min" nastavený práh „ztráta
  /// signálu po X min" ([minuty]). Ustupuje se ale už po
  /// [kCgmPreferredStaleAfter] (15 min) ⇒ volající předá
  /// [minutyHlasky] — ⛔ text nikdy netvrdí víc minut, než je jisté.
  @visibleForTesting
  static ({String title, String body}) preferredFallbackNotice({
    required String preferredLabel,
    required String activeLabel,
    int minuty = PrefKeys.defaultSignalLossMinutes,
  }) =>
      (
        title: '$preferredLabel neměří $minuty min — hlídám podle '
            '$activeLabel',
        body: 'Z $preferredLabel nemám data novější než $minuty minut, '
            'alarmy GlucoBite teď běží podle $activeLabel. Jakmile '
            '$preferredLabel zase měří, vrátím se k němu samo. GlucoBite je '
            'doplněk — hlavní alarmy zajišťuje aplikace vašeho senzoru, nechte '
            'je zapnuté.',
      );

  /// ⭐ VINT-05: kolik minut smí hláška tvrdit. Nastavený práh ztráty signálu,
  /// ale nejvýš [kCgmPreferredStaleAfter] — ustoupí se už po něm, takže
  /// „neměří 30 min" by při prahu 30 min mohlo být nepravda.
  @visibleForTesting
  static int minutyHlasky(int prahZtratySignaluMin) {
    final ustup = kCgmPreferredStaleAfter.inMinutes;
    return prahZtratySignaluMin < ustup ? prahZtratySignaluMin : ustup;
  }

  // ── 🔌 ZK-2 (Zkušebna Z, 27. 10. 2026): Syai alarm do ~60 s ────────────
  //
  // Lease (single-flight, 120 s) se po běhu ZÁMĚRNĚ neuvolňuje (baterie —
  // T2.2). Jenže 60s tik, který uviděl nové měření Syai, se tím přeskočil
  // i tehdy, když předchozí běh už DOBĚHL ⇒ hodnota čekala na 5min časovač
  // (2:46–6:00 min). Oprava: běh si na konci zapíše „lease doběhl"
  // ([_prefLeaseHotovo] = jeho vlastník). Podnět Syai smí lease převzít JEN
  // od doběhlého běhu ⇒ ⛔ dva cykly nikdy souběžně (single-flight zůstává),
  // ostatní cesty (5min časovač, WorkManager, otevření appky) beze změny.

  /// Klíč prefs: vlastník lease, jehož běh DOBĚHL (vč. předčasných návratů).
  static const String _prefLeaseHotovo = 'bg_sync_lease_hotovo';

  /// Podnět Syai pro NEJBLIŽŠÍ volání [_bgSyncCGM] (čte se synchronně na
  /// jeho vstupu — v témže izolátu ho nikdo jiný nepřebere).
  static bool _podnetSyaiCeka = false;

  /// Počet doběhlých běhů z podnětu Syai (pro [SyaiHlidacFronty.tik]).
  static int _syaiBehuDokonceno = 0;

  /// ZK-2: smí tenhle běh vzít lease? Čistá funkce (testy s falešnými
  /// hodinami). Lease vypršel ⇒ ano (jako dřív). Platný lease ⇒ jen podnět
  /// Syai a jen když držitel prokazatelně DOBĚHL ([hotovo] == [vlastnik]).
  /// V nejistotě (chybí vlastník) ⇒ ne — jako dřív, fail-open zajistí TTL.
  @visibleForTesting
  static bool smiVzitLease({
    required int nowMs,
    required int leaseUntilMs,
    required String? vlastnik,
    required String? hotovo,
    required bool podnetSyai,
  }) {
    if (nowMs >= leaseUntilMs) return true;
    if (!podnetSyai) return false;
    return vlastnik != null && vlastnik.isNotEmpty && hotovo == vlastnik;
  }

  /// ZK-2: 60s tik s novým měřením Syai ⇒ cyklus; `true` = cyklus opravdu
  /// proběhl (vzal lease a doběhl). Přeskočený běh ⇒ `false` ⇒ hlídač změnu
  /// nepotvrdí a zkusí to příští tik.
  static Future<bool> _bgSyncCGMZPodnetuSyai() async {
    final pred = _syaiBehuDokonceno;
    _podnetSyaiCeka = true;
    try {
      await _bgSyncCGM();
    } finally {
      _podnetSyaiCeka = false;
    }
    return _syaiBehuDokonceno != pred;
  }

  static Future<void> _bgSyncCGM() async {
    // ZK-2: podnět Syai patří JEN tomuto volání (synchronně před 1. await).
    final podnetSyai = _podnetSyaiCeka;
    _podnetSyaiCeka = false;
    // AUD8-033: `_lastBgSyncAttempt` se ZÁMĚRNĚ nenastavuje tady. Dřív se
    // nastavil hned na vstupu — i pro běh, který o pár řádků níž odpadl na
    // lease. Missed-tick recovery v 60s timeru pak viděla „fetch právě
    // proběhl", ačkoli tenhle běh nefetchoval NIC, a zotavení se odkládalo
    // až o 5 minut. Nastavuje se až po ZÍSKÁNÍ lease (níže).
    try {
      final prefs = await SharedPreferences.getInstance();
      // 2026-06-18: čerstvá data napříč isolaty (nastavení připomínek z hlavního
      // isolatu + fronta naplánovaných notifikací).
      await prefs.reload();

      // T2.2 (baterie): single-flight lease napříč isolaty (FGS 5min × 60s
      // missed-tick × WM isolat × „sync při otevření" se mohou překrýt na pomalé
      // síti). Fail-open přes TTL: zabitý proces uprostřed → lease sama vyprší →
      // NIKDY trvale nezablokuje synce (a tím alarmy). TTL 120 s > nejdelší
      // cyklus, < 5min kadence. Needovoláváme explicitně — necháme vypršet.
      //
      // AUD8-033 (2026-07-31): SharedPreferences neumí compare-and-set, takže
      // read→check→write NENÍ atomické. Nativní mutex by byl neúměrně invazivní
      // (běží to ve 3 isolatech + musí to fungovat i po zabití procesu), proto
      // jen ZMENŠUJEME OKNO: hned po zápisu lease si přes `reload()` ověříme,
      // že v prefs je NÁŠ vlastnický token. Když ne, vyhrál souběžný běh a my
      // se stáhneme. Zbytkové riziko: dva běhy, které se trefí do intervalu
      // kratšího, než trvá zápis + reload (jednotky ms), můžou projít oba —
      // důsledkem je jeden fetch navíc, což je z hlediska pacienta neškodné
      // (server dedupuje přes idempotency_key). Směr je ZÁMĚRNĚ fail-open:
      // pochybnost nikdy nesmí vést k zablokování syncu, a tím alarmů.
      final leaseNow = DateTime.now().millisecondsSinceEpoch;
      final leaseUntil = prefs.getInt('bg_sync_lease_until') ?? 0;
      if (!smiVzitLease(
        nowMs: leaseNow,
        leaseUntilMs: leaseUntil,
        vlastnik: prefs.getString('bg_sync_lease_owner'),
        hotovo: prefs.getString(_prefLeaseHotovo),
        podnetSyai: podnetSyai,
      )) {
        debugPrint('[BGS] single-flight: jiný běh drží lease → přeskakuji');
        return;
      }
      final leaseOwner =
          '${_cyclePath}_${DateTime.now().microsecondsSinceEpoch}_${_leaseSeq++}';
      final myLeaseUntil = leaseNow + 120 * 1000;
      await prefs.setInt('bg_sync_lease_until', myLeaseUntil);
      await prefs.setString('bg_sync_lease_owner', leaseOwner);
      try {
        await prefs.reload();
        final owner = prefs.getString('bg_sync_lease_owner');
        final untilNow = prefs.getInt('bg_sync_lease_until') ?? 0;
        // Ustoupíme JEN při důkazu, že lease přepsal někdo PO nás: cizí
        // vlastník A ostře pozdější expirace. Samotný cizí vlastník nestačí —
        // mohl by to být starý (už vypršelý) zápis a my bychom cyklus zahodili
        // zbytečně (= díra v datech, přesně to, čemu se vyhýbáme).
        if (owner != null && owner != leaseOwner && untilNow > myLeaseUntil) {
          debugPrint('[BGS] single-flight: lease převzal jiný běh → přeskakuji');
          return;
        }
      } catch (_) {
        // Fail-open: nejde-li ověřit, pokračuj (radši fetch navíc než žádný).
      }
      // AUD8-033: TEĎ držíme lease → teprve teď je to skutečný pokus o fetch.
      _lastBgSyncAttempt = DateTime.now();

      // ZK-2: od teď je běh „náš" — na konci (i po předčasném `return` nebo
      // výjimce) se zapíše „lease doběhl" ([_prefLeaseHotovo]). Blok níž je
      // ZÁMĚRNĚ bez přeodsazení (1 400 řádků alarmové cesty beze změny).
      try {

      // O-04 (Codex audit 2026-07): heartbeat — zaznamenej POKUS hned na
      // začátku, i kdyby sync níž spadl na early-returnu (chybí creds, HTTP
      // chyba…). UI (settings_page) tak pozná „běží, ale reálně nic neposílá".
      try {
        await prefs.setString(
          _prefKeyBgLastAttempt,
          DateTime.now().toUtc().toIso8601String(),
        );
      } catch (_) {}

      // 2026-08-30: POJISTKA MRTVÉHO MUŽE se odsouvá AŽ NÍŽE — viz
      // [armWatchdogOnDelivery] za blokem vyhodnocení alarmů.
      //
      // ⛔ AUTH-NIGHT (2026-08-30) — TOHLE BYLA TA DÍRA. Heartbeat stál PŘESNĚ
      // TADY, tedy na VSTUPU do cyklu. Znamenal proto „cyklus se SPUSTIL", ne
      // „cyklus DODAL data a vyhodnotil prahy". Cyklus, který o pár řádků níž
      // odpadl na chybějícím/nečitelném backend tokenu, tak pojistku poslušně
      // odsouval o dalších 45 minut — donekonečna. Uživatel neměl JEDINOU
      // šanci se to v noci dozvědět: bez tokenu se nestáhla data, nevyhodnotil
      // se žádný práh a hlídka mlčela, protože jí stačilo, že se smyčka
      // „otočila". Přesné porušení projektového pravidla „pojistka hlásí STAV,
      // ne příznak selhání".
      //
      // Banner na dashboardu (`_detectCgmSourceWarning`, bod c2) přitom hlídal
      // správnou věc — `bg_last_cycle_{fgs,wm}_at`, které se píší jen při
      // DODANÝCH datech. Notifikační protějšek se s ním teď srovnává.

      // N7 (2026-06-18): denní připomínka dávky inzulínu — fíruje se na POZADÍ
      // přes _showNotification (Samsung/Android 16 zabíjí zonedSchedule i ve
      // foregroundu → jednotná cesta s ostatními notifikacemi). Nezávislé na
      // CGM, proto PŘED LLU early-returny.
      try {
        await _checkDailyDoseReminder(prefs);
      } catch (e) {
        debugPrint('[BGS] dose reminder error: $e');
      }
      // Hlídání zásob — low-stock notifikace (edge-trigger) z lokálního zrcadla
      // zásob. Nezávislé na CGM, proto PŘED LLU early-returny (jako dose reminder).
      try {
        await SupplyMonitorService.checkAndNotify(plugin: _notifications);
      } catch (e) {
        debugPrint('[BGS] supply monitor error: $e');
      }
      // 2026-06-18: vystřel naplánované notifikace, kterým nastal čas (pizza
      // efekt, docházející náplň „odložit", připomínka tlaku) — jednotná fronta
      // místo zonedSchedule, který Samsung/Android 16 zabíjí.
      try {
        await ScheduledNotificationQueue.drain(prefs, _notifications);
      } catch (e) {
        debugPrint('[BGS] scheduled queue drain error: $e');
      }
      // 2026-07-29: notifikace „CGM zdroj odpojen" (id 41) — volá se NÍŽ, až
      // za krokem Syai / ZK-7 (Z5, 28. 10. 2026), ale pořád PŘED předčasnými
      // návraty. Dřív stála TADY ⇒ rozhodovala podle příznaku z MINULA ještě
      // před přečtením nové hodnoty ⇒ falešná „Syai neposílá" po návratu dat.

      final lluToken = prefs.getString(_prefLluToken);
      final patientId = prefs.getString(_prefLluPatientId);
      // ⭐ Vlna „Tvůj server" (B3 / O-4 / A6): adresa ze zrcadla izolátu.
      // `null` = appka po změně serveru neví, kam patří ⇒ ⛔ pád na adresu
      // z buildu (token by šel na cizí server); Libre přímo + alarmy DÁL.
      final String? backendUrl = await ServerConfig.adresaProIzolat(prefs);
      // ⭐ K-VLNA-4 / A3: klíč účtu zachycený na ZAČÁTKU vstupu (po migraci).
      // `null` = stav 1.36 ⇒ chovej se přesně jako dnes (K-VLNA-3).
      final ucetNaZacatku = ServerConfig.klicUctuIzolatu(prefs);
      // AUTH-NIGHT: čistý štít před čtením — příznak musí popisovat TENHLE
      // cyklus, ne zbytek po předchozím.
      _secureReadFault = false;
      final storedBackendToken =
          backendUrl == null ? null : await _loadBackendAccessToken(prefs);

      // Backend token je potřeba pro OBĚ cesty (LLU push i server-pull) → kontrola
      // první. Chybí-li, chováme se jako dosud (konfigurační stav, ne chyba sítě).
      //
      // 2026-08-30: NEJDŘÍV zkus JEDNOU obnovit z zrcadleného refresh tokenu.
      // PROČ: `_loadBackendAccessToken` čte access token z FlutterSecureStorage.
      // Když ho tam nenajde (Keystore chvilkově nedostupný v background isolátu,
      // vymazaný access token po chybě, migrace), vracelo se `null` a smyčka
      // SKONČILA — bez fetche, bez alarmů, a `countAsFailure: false` navíc
      // nezvedlo počítadlo chyb, takže to bylo TICHÉ až do otevření appky.
      // Pro Dexcom-only uživatele je tahle cesta JEDINÝM zdrojem nočních alarmů
      // (bez LLU creds se data tahají ze serveru), takže tichý konec = žádné
      // alarmy. Refresh je stejný krok, jaký se stejně dělá při 401 níž.
      // 🔴 R1 / A2: obnova vrací TYP (síť × odhlášen × odmítnuto × úložiště).
      var obnova = VysledekObnovyNaPozadi.ok;
      var resolvedBackendToken = storedBackendToken;
      if (resolvedBackendToken == null && backendUrl != null) {
        final v = await _bgObnovBackendToken(backendUrl);
        resolvedBackendToken = v.token;
        obnova = v.stav;
      }
      // Bez serveru = „bez tokenu" pro účely cesty (⛔ požadavek, ⛔ token).
      if (backendUrl == null) {
        await _bgRecordFailure(prefs, 'no_server_configured');
        await _markBackendTokenUnavailable(prefs, 'no_server_configured');
      } else if (resolvedBackendToken == null) {
        // ⛔ AUTH-NIGHT (2026-08-30): TADY smyčka končí BEZ JEDINÉHO ALARMU.
        // Pro Dexcom-only uživatele je tohle konec celé noční alarmové cesty,
        // takže se to NESMÍ projevit tichem. Dřív:
        //   * `countAsFailure: false` → počítadlo chyb zůstalo na nule,
        //   * porucha úložiště vypadala stejně jako „odhlášen",
        //   * a pojistka mrtvého muže už měla heartbeat z HORNÍ části cyklu,
        //     takže se odsunula o dalších 45 min — donekonečna.
        // Nově: rozliš poruchu od odhlášení a zvedni TRVALÝ příznak, který
        // umí zobrazit banner i vystřelit notifikaci „senzor není připojený".
        final verdict =
            classifyMissingBackendToken(secureReadFailed: _secureReadFault);
        await _bgRecordFailure(
          prefs,
          verdict.code,
          countAsFailure: verdict.countAsFailure,
        );
        await _markBackendTokenUnavailable(prefs, verdict.code);
      } else {
        // Token je použitelný → zhasni příznak (edge-trigger, ať se banner
        // ani notifikace nezaseknou po obnově přihlášení).
        await _clearBackendTokenUnavailable(prefs);
      }
      final String? backendToken =
          backendUrl == null ? null : resolvedBackendToken;

      // ⭐ K-VLNA-4 / A3: změnil se účet / server od začátku vstupu? Čte
      // čerstvé prefs (hlavní izolát mohl mezitím přepnout). Klíč na začátku
      // chyběl ⇒ `false` = chování 1.36 (K-VLNA-3, alarmy po aktualizaci).
      Future<bool> ucetSeZmenil() async {
        try {
          await prefs.reload();
        } catch (_) {}
        return ucetSeBehemVstupuZmenil(
          naZacatku: ucetNaZacatku,
          ted: ServerConfig.klicUctuIzolatu(prefs),
        );
      }

      // 2026-07 (P1): ZDROJ CGM je pluggable. MÁ-li telefon LLU creds → stávající
      // Libre cesta (telefon čte přímo z LLU a pushuje na server). NEMÁ-li je
      // (např. Dexcom uživatel, kde CGM pooluje SERVER) → místo dřívějšího
      // 'no_llu_creds' early-returnu STÁHNI nejnovější čtení ZE SERVERU a projeď
      // je STEJNÝM downstream alarm blokem → noční/pozadí alarmy fungují i pro
      // Dexcom (a budoucí serverový Libre poller). Libre cesta zůstává beze změny.
      final bool hasLlu = lluToken != null && patientId != null;

      // 🔴 R1-C (run6, 3. 11. 2026): údaje Dexcom Share z trezoru telefonu —
      // LÍNĚ a nejvýš jednou za cyklus (čte se jen tam, kde je cesta potřeba).
      // `null` = Dexcom v telefonu není / trezor nejde přečíst ⇒ vše jako dřív.
      // ⛔ Mimo `_readSecure` záměrně: chyba tady ⛔ nesmí měnit klasifikaci
      // tokenu našeho serveru (`_secureReadFault`).
      DexcomUdajePozadi? dexcomUdaje;
      var dexcomUdajeNacteny = false;
      Future<DexcomUdajePozadi?> udajeDexcomu() async {
        if (!dexcomUdajeNacteny) {
          dexcomUdajeNacteny = true;
          dexcomUdaje = await DexcomPozadiKlient.nactiUdaje();
        }
        return dexcomUdaje;
      }

      // 🔌 SYAI (vlna Syai, fáze 2, 27. 10. 2026): krok fronty Syai — ve
      // VLASTNÍM try/catch s časovým limitem (`nactiKrokSyai` nikdy nehází).
      // Vypnuté Syai ⇒ `SyaiKrokPozadi.vypnuto` ⇒ smyčka přesně jako dřív.
      // Jen ČTENÍ souboru; zápisy do prefs až po kontrole účtu (A3) níž.
      final syai = await nactiKrokSyai(prefs: prefs, ted: DateTime.now());
      // R1: lokální zdroj = Libre (LLU přímo) NEBO zapnuté Syai (fronta
      // v telefonu) — obojí jde číst i bez tokenu našeho serveru.
      final bool maLokalniZdroj = hasLlu || syai.zapnuto;

      // 🔌 ZK-7 (27. 10. 2026): příznak „žádný živý zdroj" i z POZADÍ (dřív
      // jen Přehled ⇒ id 41 „Syai neposílá" v noci nepřišla). Jen zapnuté
      // Syai, krok bez chyby, beze změny účtu (A3); PŘED předčasnými
      // návraty níž (tichá noc = právě ten případ). Text / kanál id 41 ani
      // alarm ztráty signálu id 3 se tu ⛔ nemění. Fail-open.
      if (syai.zapnuto && syai.chyba == null) {
        try {
          if (!await ucetSeZmenil()) {
            final ted = DateTime.now();
            final zadny = zadnyZivyZdrojZPozadi(
              syaiZapnuto: true,
              syaiZive: syaiZiveVKroku(prefs: prefs, krok: syai, ted: ted),
              libreZive: hasLlu &&
                  !(prefs.getBool(
                        CgmSourceRegistry.prefLluPatientMissingKey,
                      ) ??
                      false),
              dexcomZrcadlo: prefs.getBool(PrefKeys.cgmDexcomLiveMirror),
            );
            if (zadny == true) {
              if (prefs.getInt(PrefKeys.cgmNoLiveSourceAt) == null) {
                await prefs.setInt(
                  PrefKeys.cgmNoLiveSourceAt,
                  ted.millisecondsSinceEpoch,
                );
              }
            } else if (zadny == false) {
              await prefs.remove(PrefKeys.cgmNoLiveSourceAt);
            }
          }
        } catch (e) {
          debugPrint('[BGS] ZK-7 zivy zdroj: $e');
        }
      }

      // 2026-07-29: notifikace „CGM zdroj odpojen" — aby se uživatel dozvěděl,
      // že telefonní (živá) cesta je mrtvá, i KDYŽ se do appky nedívá. Dřív
      // tichý stav: server data dodával, takže nic nevarovalo. PŘED
      // předčasnými návraty níž (tichá noc = právě ten případ).
      // 🔌 Z5 (28. 10. 2026): AŽ PO kroku Syai / ZK-7 výš — příznaky
      // (`cgm_no_live_source_at`, token) popisují TENTO cyklus, ne minulý ⇒
      // Syai, které se právě ozvalo, nedostane falešnou id 41; vrácený zdroj
      // starou id 41 zruší. ⛔ Text, kanál ani id beze změny.
      try {
        await _checkCgmSourceDisconnected(prefs);
      } catch (e) {
        debugPrint('[BGS] cgm source check error: $e');
      }

      // 🔴 R1 — BRÁNA TOKENU (Q4). Dřív tady smyčka bez tokenu NAŠEHO serveru
      // skončila dřív, než CGM vůbec přečetla ⇒ při výpadku serveru / sítě
      // tichá noc i pro Libre, které jde číst přímo. Teď: podmínky
      // [smiCistCgmBezTokenu] ⇒ čti Libre přímo a ALARMUJ; všechno serverové
      // (pull, push, chytré notifikace) se přeskočí (`backendToken == null`).
      // Dopush zajistí high-water mark + 12h historie LLU po návratu serveru.
      // A6: appka neví, kam patří (`no_server_configured`) ⇒ Libre přímo dál.
      if (backendToken == null) {
        final zmenaUctu = await ucetSeZmenil();
        final smi = backendUrl == null
            ? !zmenaUctu
            : smiCistCgmBezTokenu(
                obnova: obnova,
                poruchaUloziste: _secureReadFault,
                maZrcadloRefreshTokenu:
                    obnova != VysledekObnovyNaPozadi.bezRefreshTokenu,
                ucetSeZmenil: zmenaUctu,
              );
        // ⛔ Bez lokálního zdroje bez serveru nic nepřečteme — konec jako
        // dřív, příznak výš už svítí. 🔴 R1-C: lokálním zdrojem je nově
        // i Dexcom Share čtený přímo z telefonu (údaje v trezoru).
        // Trezor se čte jen, když smí a nestačí Libre ani Syai.
        final dexcomPrimoBezServeru = smi &&
            !maLokalniZdroj &&
            maLokalniZdrojCgm(
              libre: hasLlu,
              syai: syai.zapnuto,
              dexcomPrimo: await udajeDexcomu() != null,
            );
        if (!dexcomPrimoBezServeru) {
          if (!smi || !maLokalniZdroj) return;
        }
        debugPrint('[BGS] R1: bez tokenu serveru (${obnova.name}) -> '
            'ctu lokalni zdroj primo, push preskocen');
      }

      // Sdílené readings pro downstream (alarmy, chytré notifikace, push).
      // `fromServer` = data přišla ze serveru → NEpushovat je zpět (viz push blok).
      final readings = <Map<String, dynamic>>[];
      // M01 / NEW03 (25. 9. 2026, K2-1): body prioritního / druhého senzoru
      // stažené ze serveru JEN pro výběr alarmu. ⛔ Nepushují se zpět.
      final alarmExtra = <Map<String, dynamic>>[];
      // K2-1: priorita senzoru platí i pro alarmy. Fail-safe načtení —
      // cokoli nečekaného = režim „nejnovější".
      final preference = await CgmSourcePreference.load(prefs);
      var fromServer = false;
      // Non-null = jedeme na záchrannou síť, protože přímá LLU cesta selhala
      // (drží kód chyby, aby ho úspěch přes server nepřepsal — viz push blok).
      String? lluFallbackCode;

      // ===== SERVER-PULL CESTA (Dexcom / obecný serverový zdroj) =====
      // Vytaženo do closure (2026-08-16), aby šla použít DVAKRÁT:
      //   1) jako primární cesta, když telefon LLU creds nemá (Dexcom),
      //   2) jako ZÁCHRANNÁ SÍŤ, když přímý LLU fetch selže (viz níž).
      // Vrací true = v `readings` něco je. Chování v případě (1) je 1:1 stejné
      // jako dřív, jen `return` je teď `return false` u volajícího.
      // M01 (25. 9. 2026): stažení ze serveru do libovolného seznamu —
      // použije ho primární/záchranná cesta (`readings`) i dotažení
      // prioritního / druhého senzoru pro alarm (`alarmExtra`, NEpushuje se).
      // Vrací `null` = něco dorazilo, jinak kód chyby (stejné kódy jako dřív).
      var serverToken = backendToken;
      Future<String?> fetchServerInto(List<Map<String, dynamic>> out) async {
        // 🔴 R1 / A6: bez tokenu nebo bez adresy se server ⛔ volá (žádný
        // „Bearer null", žádný požadavek na neznámý server).
        final url = backendUrl;
        if (url == null) return 'no_server_configured';
        if (serverToken == null) return 'no_backend_token';
        try {
          for (final pullUri in serverReadingsUris(url, DateTime.now())) {
            var pullResp = await _bgClient.get(
              pullUri,
              headers: {'Authorization': 'Bearer $serverToken'},
            ).timeout(const Duration(seconds: 15));
            // Backend access token expiruje po ~60 min → obnov a zkus JEDNOU
            // znovu (stejný vzor jako push níže).
            if (pullResp.statusCode == 401 || pullResp.statusCode == 403) {
              final newToken = await _bgRefreshBackendToken(url);
              if (newToken != null) {
                serverToken = newToken;
                pullResp = await _bgClient.get(
                  pullUri,
                  headers: {'Authorization': 'Bearer $newToken'},
                ).timeout(const Duration(seconds: 15));
              }
            }
            if (pullResp.statusCode != 200) {
              return 'server_http_${pullResp.statusCode}';
            }
            if (_bgParseServerReadings(pullResp.body, out) > 0) return null;
            // Okno `since` prázdné (senzor zamrzl / server ještě nemá data)
            // → zkus dřívější `limit=3` (vrací i starší body, viz URI).
          }
          return 'server_no_readings';
        } catch (e) {
          debugPrint('[BGS] server pull error: $e');
          return 'server_pull_exception';
        }
      }

      Future<bool> pullFromServer() async {
        final pullFailure = await fetchServerInto(readings);
        if (pullFailure != null && pullFailure != 'server_no_readings') {
          await _bgRecordFailure(prefs, pullFailure);
          return false;
        }

        if (readings.isEmpty) {
          // Server zatím nemá čerstvá data (Dexcom poller běží ~5 min) →
          // přechodná chyba (fail-safe, žádný pád; alarmy se zkusí za 5 min).
          //
          // ⛔ 2026-09-01: VLASTNÍ KÓD, ne sdílené `no_readings`. Tenhle stav
          // znamená „serverová cesta zatím nedodala", kdežto `no_readings`
          // z LLU větve znamená „senzor neposílá data". Jeden kód pro obojí
          // překládal UI Dexcom-only uživateli jako poruchu senzoru, který
          // v telefonu vůbec není (návaznost na 30. 8.).
          await _bgRecordFailure(prefs, 'server_no_readings');
          return false;
        }
        // O-04: úspěšný FETCH CGM ze serveru (zdroj z čtení).
        // AUD8-005: heartbeat „Poslední CGM" jen z ČASU MĚŘENÍ — server vrátí
        // 200 i na několik hodin stará data.
        final src = (readings.first['source'] as String?) ?? 'server';
        await _bgRecordCgmSuccess(prefs, src,
            measuredAt: _newestReadingTs(readings),);
        return true;
      }

      // ZÁCHRANNÁ SÍŤ (2026-08-16): přímý LLU fetch selhal → NEODCHÁZEJ z cyklu.
      //
      // Dřív každé LLU selhání ('llu_http_400', 'llu_relogin_failed',
      // 'llu_no_data') znamenalo `return` — a s ním PŘESKOČENÍ celého
      // downstreamu, tedy i vyhodnocení hypo/hyper alarmů. Telefon tak v noci
      // mlčel, přestože tatáž data ležela na serveru (serverový LLU poller +
      // foreground cesta je tam ukládají). Fail-open: zkusíme server, a
      // teprve když ani ten data nemá, cyklus končí.
      //
      // Kód chyby z LLU ('llu_http_400') se ZÁMĚRNĚ nepřepisuje — v diagnostice
      // i v serverové telemetrii musí zůstat vidět, že přímá cesta je rozbitá.
      Future<bool> fallbackToServer(String reason) async {
        debugPrint('[BGS] LLU path failed ($reason) → fallback na server-pull');
        fromServer = true;
        lluFallbackCode = reason;
        // M02: výjimka mohla přijít uprostřed parsování LLU → zahoď
        // polovičatá LLU data, ať se nemíchají se serverovými.
        readings.clear();
        return pullFromServer();
      }

      // ===== 🔴 R1-C: DEXCOM SHARE PŘÍMO Z TELEFONU (run6, 3. 11. 2026) =====
      // Zrcadlo Libre: telefon čte Dexcom Share SÁM, server je záloha.
      // Body mají `source = 'dexcom_share'` a `dexcom_{epoch}` ⇒ brána alarmu
      // per zdroj je dedupuje s popředím i se serverem (necinkne 2×).
      // ⛔ Nehází; selhání = kód (DK11, zůstane vidět) + záloha na server.
      // [dexcomPrimoKod] = poslední kód selhání přímé cesty v TOMTO cyklu.
      String? dexcomPrimoKod;
      // `true` = `readings` jsou z Dexcomu přímo (⛔ push, ⛔ „push OK").
      var dexcomPrimoVReadings = false;
      // 🔎 RUN8 A17 / K6-5: [druhySenzor] = Dexcom jen jako DRUHÝ senzor
      // k alarmu (Libre přes LLU zdravá) ⇒ selhání ⛔ do diagnostiky cyklu
      // (viz [zapsatSelhaniDexcomuDoDiagnostiky]). Data i alarm beze změny.
      Future<bool> nactiDexcomPrimo(
        List<Map<String, dynamic>> out, {
        bool druhySenzor = false,
      }) async {
        final udaje = await udajeDexcomu();
        if (udaje == null) return false;
        DexcomPozadiVysledek v;
        try {
          v = await DexcomPozadiKlient.nacti(
            udaje: udaje,
            prefs: prefs,
            klient: _bgClient,
            // ⭐ A3 / T7: účet se mezitím změnil ⇒ ⛔ přihlášení starými údaji.
            smiPrihlasit: () async => !await ucetSeZmenil(),
          );
        } catch (e) {
          v = const DexcomPozadiVysledek.chyba(DexcomPozadiKlient.kodVyjimka);
        }
        try {
          await zapisStavDexcomuPrimo(prefs, v, ted: DateTime.now());
        } catch (_) {}
        if (!v.uspech) {
          final kod = v.kod ?? DexcomPozadiKlient.kodVyjimka;
          debugPrint('[BGS] R1-C: Dexcom primo selhal ($kod) -> zaloha server'
              '${druhySenzor ? ' (druhy senzor, diagnostika LLU beze zmeny)' : ''}');
          if (zapsatSelhaniDexcomuDoDiagnostiky(druhySenzor: druhySenzor)) {
            dexcomPrimoKod = kod;
            await _bgRecordFailure(
              prefs,
              kod,
              countAsFailure: v.pocitatJakoChybu,
            );
          }
          return false;
        }
        out.addAll(v.cteni);
        return true;
      }

      if (!hasLlu) {
        fromServer = true;
        // 🔴 R1-C: nejdřív Dexcom přímo (jako Libre), server až jako záloha.
        // Bez údajů Dexcomu v telefonu ⇒ `false` ⇒ přesně jako dřív.
        if (await nactiDexcomPrimo(readings)) {
          dexcomPrimoVReadings = true;
          await _bgRecordCgmSuccess(prefs, DexcomPozadiKlient.zdroj,
              measuredAt: _newestReadingTs(readings),);
          // 🔴 K6-1: druhý senzor (např. Libre jen přes server) pro výběr
          // alarmu do `alarmExtra` (⛔ push, ⛔ diagnostika). Selhání ⇒ alarm
          // jen podle Dexcomu (fail-open), stejně jako v LLU větvi níž.
          if (backendToken != null &&
              dotahnoutServerPoDexcomuPrimo(
                preference,
                readings,
                now: DateTime.now(),
              )) {
            final extraFailure = await fetchServerInto(alarmExtra);
            if (extraFailure != null) {
              debugPrint('[BGS] K6-1 alarm server-pull: $extraFailure → alarm '
                  'jen z Dexcomu');
            }
          }
        } else {
          readings.clear();
          // 🔌 SYAI: bez tokenu se server ⛔ volá (R1); se Syai daty se jede
          // dál i bez serveru. Bez Syai dat přesně jako dřív (konec).
          final zeServeru = backendToken != null && await pullFromServer();
          if (!zeServeru && syai.proAlarm.isEmpty) return;
        }
      }

      // ===== LLU CESTA — telefon čte přímo z LLU + push =====
      // 2026-08-16: vytaženo do closure. Vrací `null` při úspěchu, jinak
      // strojový kód chyby — volající pak sáhne po serverové záloze místo
      // dřívějšího `return` (který zabil i vyhodnocení alarmů, viz
      // [fallbackToServer]). Tělo je jinak beze změny.
      Future<String?> fetchFromLlu() async {
      // Promotuje lluToken/patientId na non-null (hasLlu==true ⇒ !fromServer).
      // Defenzivní — reálně sem null nedojde; zachovává i původní 'no_llu_creds'.
      if (lluToken == null || patientId == null) {
        await _bgRecordFailure(prefs, 'no_llu_creds', countAsFailure: false);
        return 'no_llu_creds';
      }
      // llu_http_400 (2026-08-16): `account-id` = SHA-256(userId). Abbott ji
      // na autentizovaných endpointech vyžaduje; bez ní každý GET končí 400.
      // Zrcadlí ji sem foreground login i [_bgLluRelogin]. Když ji ještě
      // nemáme (upgrade APK bez otevření appky), vynutíme re-login PŘED
      // prvním GETem — je levnější než posílat request, o kterém víme, že ho
      // Abbott odmítne.
      var accountId = prefs.getString(_prefLluAccountId);
      var token = lluToken;
      if (accountId == null || accountId.isEmpty) {
        debugPrint('[BGS] LLU: chybí account-id → re-login pro jeho získání');
        final newToken = await _bgLluRelogin(prefs);
        if (newToken != null) {
          token = newToken;
          accountId = prefs.getString(_prefLluAccountId);
        }
      }
      // `login-id` posílá i foreground cesta a serverový poller (parita).
      // Čteme ze secure storage — e-mail ZÁMĚRNĚ nezrcadlíme do prefs
      // (nešifrované úložiště, PII). Best-effort: bez něj se hlavička vynechá.
      String? loginId;
      try {
        loginId = await const FlutterSecureStorage().read(key: 'llu_email');
      } catch (_) {
        loginId = null;
      }

      // 1. Fetch from LLU API
      // AUDIT-FIX 2026-06 v2: region se čte uvnitř (může ho změnit re-login).
      // AUDIT-FIX 2026-07 (3.4): default EU — shodně s _bgLluRelogin i FG
      // službou (LibreLinkUpService._baseUrlEu). Dřívější default 'api'
      // (US) způsobil, že první BG fetch bez uloženého bg_llu_region mířil
      // na jiný region než re-login → selhal.
      Future<http.Response> fetchGraph(String token) {
        final region =
            prefs.getString(_prefLluRegion) ?? 'api-eu.libreview.io';
        return _bgClient.get(
          Uri.parse('https://$region/llu/connections/$patientId/graph'),
          headers: lluGraphHeaders(
            token: token,
            accountId: prefs.getString(_prefLluAccountId),
            loginId: loginId,
          ),
        ).timeout(const Duration(seconds: 15));
      }

      var lluResp = await fetchGraph(token);

      // AUDIT-FIX 2026-06 v2: 401 → auto re-login + 1 retry (audit §4.4 —
      // dřív se po expiraci tokenu background sync tiše zastavil do dalšího
      // otevření appky → noční díry v datech).
      if (lluResp.statusCode == 401) {
        debugPrint('[BGS] LLU 401 — trying re-login');
        final newToken = await _bgLluRelogin(prefs);
        if (newToken == null) {
          await _bgRecordFailure(prefs, 'llu_relogin_failed'); // O-04
          return 'llu_relogin_failed';
        }
        lluResp = await fetchGraph(newToken);
      }

      if (lluResp.statusCode != 200) {
        debugPrint('[BGS] LLU fetch: HTTP ${lluResp.statusCode}');
        await _bgRecordFailure(prefs, 'llu_http_${lluResp.statusCode}'); // O-04
        return 'llu_http_${lluResp.statusCode}';
      }

      final lluData = jsonDecode(lluResp.body) as Map<String, dynamic>;
      final data = lluData['data'] as Map<String, dynamic>?;
      final graphData = data?['graphData'] as List<dynamic>?;
      final connection = data?['connection'] as Map<String, dynamic>?;
      final glucoseMeasurement =
          connection?['glucoseMeasurement'] as Map<String, dynamic>?;
      final glucoseUnits = glucoseMeasurement?['GlucoseUnits'];

      if (graphData == null || graphData.isEmpty || glucoseUnits is! num) {
        debugPrint('[BGS] LLU: no graphData');
        await _bgRecordFailure(prefs, 'llu_no_data'); // O-04
        return 'llu_no_data';
      }

      // 2. Parse readings (přidává do sdíleného `readings` deklarovaného výše)
      // AUD8-006: kanonická zóna serveru pro NAIVNÍ Abbott časy (viz
      // PrefKeys.cgmLibreTimezone). Čte se JEDNOU pro celý batch.
      final abbottTz = prefs.getString(PrefKeys.cgmLibreTimezone);
      for (final item in graphData) {
        if (item is! Map<String, dynamic>) continue;
        final ts = item['Timestamp'] as String?;
        if (ts == null) continue;
        final parsedValue = LibreLinkUpGlucoseParser.parse({
          ...item,
          'GlucoseUnits': item['GlucoseUnits'] ?? glucoseUnits,
        });
        if (parsedValue == null) {
          debugPrint('[BGS] Skip invalid or unit-ambiguous glucose value');
          continue;
        }
        // AUDIT-FIX 2026-06 v2: korektní parse Abbott formátu → UTC ISO
        // (dřív string mangling → 422) + deterministický idempotency_key
        // z normalizovaného UTC času. Pozn.: záměrně NE náhodné UUID v4 —
        // /graph vrací ~12 h zpět a stejný bod se pushuje opakovaně; jen
        // STABILNÍ klíč umožní serveru dedup (ts.hashCode nebyl garantovaně
        // stabilní mezi běhy → duplicity, viz audit §4.4 a bug „29,6 U/den").
        final parsedTs = _parseAbbottTimestampBg(ts, zoneName: abbottTz);
        if (parsedTs == null || parsedTs.isAfter(DateTime.now())) {
          debugPrint('[BGS] Skip unparseable timestamp: $ts');
          continue;
        }
        final utcIso = parsedTs.toUtc().toIso8601String();
        // C2 fix (audit 2026-07): DETERMINISTICKÝ idempotency_key z epoch
        // sekund měření. Shodný s foreground cestou (LibreLinkUpService používá
        // stejné 'libre_api_<epoch>' jako localUuid = idempotency_key) → server
        // dedupne background i foreground kopii TÉHOŽ Libre bodu. Prefix
        // 'libre_api_' odlišuje od Dexcom ('dexcom_<epoch>') → Libre a Dexcom
        // na stejné sekundě zůstanou oddělené (report je filtruje zdrojem).
        final epochSeconds = parsedTs.millisecondsSinceEpoch ~/ 1000;
        readings.add({
          'value': parsedValue.valueMmol,
          'timestamp': utcIso,
          'source': 'libre_api',
          'idempotency_key': 'libre_api_$epochSeconds',
        });
      }

      if (readings.isEmpty) {
        await _bgRecordFailure(prefs, 'no_readings'); // O-04
        return 'no_readings';
      }

      // O-04: úspěšný FETCH CGM (data máme, ještě před pushem) — aby šlo
      // rozlišit „CGM čte, ale push na server selhává".
      // AUD8-005: heartbeat „Poslední CGM" z ČASU MĚŘENÍ. /graph vrací ~12 h
      // zpět, takže úspěšná odpověď NEznamená čerstvý bod — u zamrzlého senzoru
      // je nejnovější Timestamp klidně hodiny starý a heartbeat to teď ukáže.
      await _bgRecordCgmSuccess(prefs, 'libre_api',
          measuredAt: _newestReadingTs(readings),);
      return null; // úspěch přímé LLU cesty
      } // konec closure fetchFromLlu()

      if (!fromServer) {
        // M02 (25. 9. 2026): výjimka Abbottu (timeout, síť, rozbitá odpověď)
        // už NEshodí celý cyklus — [guardLluFetch] z ní udělá kód chyby
        // (`llu_timeout` / `llu_network` / `llu_parse`) a jde se na server.
        final lluFailure = await guardLluFetch(
          fetchFromLlu,
          onException: (code) => _bgRecordFailure(prefs, code),
        );
        if (lluFailure != null) {
          // Přímá cesta selhala. Chybu už máme zaznamenanou (kód zůstává
          // viditelný v diagnostice i telemetrii); teď zkus server, ať se
          // NEZTRATÍ vyhodnocení alarmů. Když ani server data nemá, končíme
          // jako dřív.
          // 🔴 R1: bez tokenu serveru záchranná síť nejde (kód LLU zůstává).
          if (backendToken == null || !await fallbackToServer(lluFailure)) {
            readings.clear();
            // 🔴 R1-C: Libre ani server nedodaly ⇒ zkus Dexcom přímo (má-li
            // ho telefon). `fromServer` ⇒ tato data se ⛔ pushují zpět.
            // ⛔ Zrcadlo LLU se kvůli tomu NEMAŽE (viz push blok).
            if (await nactiDexcomPrimo(readings)) {
              fromServer = true;
              lluFallbackCode = lluFailure;
              dexcomPrimoVReadings = true;
            } else {
              // 🔌 SYAI: Libre ani server nedodaly, ale Syai ano ⇒ alarmy ze
              // Syai DÁL (polovičatá LLU data pryč). Bez Syai jako dřív.
              if (syai.proAlarm.isEmpty) return;
              readings.clear();
            }
          }
        } else if (shouldPullServerForAlarm(
          preference,
          readings,
          now: DateTime.now(),
        )) {
          // M01 / NEW04 (K2-1, K3-1): LLU dodalo Libre, ale alarm potřebuje
          // i druhý senzor — prioritní je Dexcom, prioritní Libre 15 min
          // mlčí, nebo režim „nejnovější" (jako obrazovka).
          // 🔴 R1-C: Dexcom nejdřív PŘÍMO (bez serveru); server jako záloha
          // (a jako dřív pro uživatele bez údajů Dexcomu v telefonu).
          // Selhání tady alarmy NEZASTAVÍ: výběr pak má jen Libre a hlídá
          // podle něj (fail-open). Diagnostiku nepřepisujeme — LLU cesta je
          // zdravá a push pokračuje.
          final dexcomExtra =
              await nactiDexcomPrimo(alarmExtra, druhySenzor: true);
          if (!dexcomExtra) {
            alarmExtra.clear();
            if (backendToken != null) {
              final extraFailure = await fetchServerInto(alarmExtra);
              if (extraFailure != null) {
                debugPrint('[BGS] alarm server-pull: $extraFailure → alarm '
                    'jen z LLU dat');
              }
            }
          }
        }
      }
      // downstream níž běží pro OBĚ cesty

      // ⭐ K-VLNA-4 / A3 (vlna 27. 10. 2026): účet nebo server se během
      // cyklu změnil (přepnutí v hlavním izolátu) ⇒ ⛔ alarm podle dat
      // předchozího účtu a ⛔ zápis. Klíč na začátku chyběl (stav 1.36) ⇒
      // kontrola se neuplatní a alarmuje se jako dnes (K-VLNA-3).
      if (await ucetSeZmenil()) {
        debugPrint('[BGS] A3: ucet / server se behem cyklu zmenil -> '
            'bez alarmu a bez zapisu');
        return;
      }

      // 🔌 SYAI: stav Syai (živost, ověření odesílatele) — AŽ po kontrole
      // účtu výš. Nehází: chyba tady ⛔ zastaví alarmy níž.
      if (syai.zapnuto) {
        await _bgZapisStavSyai(
          prefs,
          syai,
          jineCteni: readings.isNotEmpty,
        );
      }

      // AUDIT-FIX 2026-06 v6 (N1/N2): vyhodnotit GLUKÓZOVÉ ALARMY i na POZADÍ.
      // Dřív _bgSyncCGM jen pushoval na server a NIKDY nevolal checkGlucoseAlarm
      // → prahové (vysoká/nízká) i trendové (rychlé klesání/stoupání) notifikace
      // fungovaly jen s OTEVŘENOU appkou. Teď vyhodnotíme nejnovější čtení
      // (jen pokud je novější než naposledy vyhodnocené — dedup) vč. trendu.
      //
      // 🔁 K2-1 / K3-1 (25. 9. 2026) — PŘEPSÁNO S CITACÍ MAJITELE:
      // *„pokud mám data ze dvou CGM → beru ten s prioritou na všechno včetně
      // alarmů"*. Do 25. 9. se tady vyhodnocoval nejnovější bod KAŽDÉHO zdroje
      // („priorita se tady NEUPLATŇUJE"). Nově se vyhodnocuje JEDEN zdroj —
      // ten, který vybere [CgmSourceSelector.selectForAlarm] (= výběr
      // obrazovky). Prioritní mlčí > 15 min ⇒ vybere se druhý (K3-1).
      // ⚠️ Vědomý důsledek (DK2): prioritní Dexcom 5,5 + Libre 3,2 ⇒ low
      // alarm GlucoBite NEPŘIJDE. Trend se dál počítá z řady TÉHOŽ zdroje.
      // ⛔ Brána per zdroj a max-age brána uvnitř `checkGlucoseAlarm` beze změny.
      // `alarmSelection` níž použije i predikce (M03) a hláška NEW04.
      //
      // 🆕 O1 → c (25. 9. 2026, majitel *„jednoznačně C"*): priorita NENÍ
      // nastavená a čerstvá data (≤ 15 min) mají ≥ 2 senzory ⇒ vyhodnotí se
      // KAŽDÝ čerstvý senzor ZVLÁŠŤ (jeho řada, jeho trend, jeho brána) —
      // `alarmSelection.alarmTargets`. Jinak je v seznamu jediný výběr
      // (K2-1 / K3-1 beze změny). ⛔ Nic se neztiší (DK5).
      var alarmSelection = CgmAlarmSelection.empty;
      try {
        alarmSelection = selectAlarmSeries(
          // 🔌 SYAI: měření Syai jdou do STEJNÉHO výběru jako Libre / Dexcom.
          [...readings, ...alarmExtra, ...syai.proAlarm],
          preference: preference,
          now: DateTime.now(),
        );
        var newestMs = prefs.getInt('bg_last_alarm_ts') ?? 0;
        for (final target in alarmSelection.alarmTargets) {
          final series = target.series; // newest-first, jeden zdroj
          if (series.isNotEmpty) {
            final newest = series.first;
            final newestTs = newest.timestamp;
            // 🚨 SJEDNOCENO S PREDIKCÍ 22. 9. 2026 (rozhodnutí majitele).
            // Dřív se tady počítalo ze DVOU sousedních bodů, zatímco predikce
            // hypo (id 31, volá `trendRateMmolPerMin` níž ve stejném cyklu) už
            // od 17. 9. používala „3 proti 3" ⇒ appka uměla v jedné minutě
            // tvrdit dvě různé rychlosti. Celý příběh + naměřená čísla jsou
            // u [trendRateForAlarm].
            // ⚠️ `trendRateForAlarm`, ⛔ NE holé `trendRateMmolPerMin`: rozdíl je
            // pojistka, bez které by alarm na serverové cestě (`limit=3`) zmizel.
            double? trend;
            if (series.length >= 2) {
              // ⭐ Strop 40 bodů: nová metoda nesáhne dál než
              // `kTrendMaxSpanMin` (15 min) + jedna skupina, a při nejhustší
              // JEŠTĚ PLATNÉ rozteči 30 s (`kMinRateGapSeconds`) je to 30 + 3
              // bodů. ⛔ Nemá smysl parsovat ~720 bodů, které LLU `/graph`
              // vrací za 12 h — a v background isolatu se to dělá à 5 min.
              const maxBodu = 40;
              final pocet = series.length < maxBodu ? series.length : maxBodu;
              final times = <DateTime>[];
              final vals = <double>[];
              for (var i = 0; i < pocet; i++) {
                times.add(series[i].timestamp);
                vals.add(series[i].value);
              }
              trend = trendRateForAlarm(times, vals);
            }
            await checkGlucoseAlarm(
              newest.value,
              trendMmolPerMin: trend,
              readingTimestamp: newestTs,
              // `null` = legacy (žádný zdroj z registru) → sdílená brána
              // `_legacy`, přesně jako dřív. Nikdy nezůstat bez alarmu.
              sourceId: target.sourceId,
            );
            if (newestTs.millisecondsSinceEpoch > newestMs) {
              newestMs = newestTs.millisecondsSinceEpoch;
            }
          }
        } // konec for (alarmTargets) — O1 → c
        // Monotónní značka pro diagnostiku (brána je uvnitř checkGlucoseAlarm).
        if (newestMs > (prefs.getInt('bg_last_alarm_ts') ?? 0)) {
          await prefs.setInt('bg_last_alarm_ts', newestMs);
        }
      } catch (e) {
        debugPrint('[BGS] background alarm eval error: $e');
      }

      // NEW04 / K3-1 (25. 9. 2026): prioritní senzor mlčí > 15 min ⇒ alarmy
      // jedou podle druhého (výběr výš) + JEDNOU tichá hláška na kanálu
      // „Zdroje dat" (⛔ ne hypo kanál, ⛔ bez zvuku). Návrat prioritního
      // příznak vynuluje a hlášku stáhne. ⚠️ AŽ PO vyhodnocení alarmů —
      // informační hláška nesmí alarm zdržet.
      try {
        final shownFrom = prefs.getString(_prefKeyPreferredFallbackNotified);
        // ⭐ VINT-05: stejný práh jako brána stáří alarmu (checkGlucoseAlarm).
        final prahZtratySignalu =
            prefs.getInt(PrefKeys.notifSignalLossMinutes) ??
                PrefKeys.defaultSignalLossMinutes;
        final action = preferredFallbackNoticeAction(
          preference: preference,
          selection: alarmSelection,
          alreadyShown: shownFrom != null,
          now: DateTime.now(),
          maxAgeMinutes: prahZtratySignalu,
        );
        if (action == PreferredFallbackNoticeAction.show) {
          final notice = preferredFallbackNotice(
            preferredLabel: alarmSelection.fellBackFromLabel ??
                preference.preferredLabel ??
                'Prioritní senzor', // TODO l10n
            activeLabel:
                alarmSelection.label ?? 'druhého senzoru', // TODO l10n
            minuty: minutyHlasky(prahZtratySignalu),
          );
          await _showDataSourceInfoNotification(
            id: preferredFallbackNoticeId,
            fallbackChannelId: _foregroundChannelId,
            title: notice.title,
            body: notice.body,
          );
          await prefs.setString(
            _prefKeyPreferredFallbackNotified,
            alarmSelection.fellBackFrom ?? preference.preferredId ?? '',
          );
        } else if (action == PreferredFallbackNoticeAction.reset) {
          await prefs.remove(_prefKeyPreferredFallbackNotified);
          try {
            await _notifications.cancel(preferredFallbackNoticeId);
          } catch (_) {}
        }
      } catch (e) {
        debugPrint('[BGS] preferred fallback notice error: $e');
      }

      // ⭐ AUTH-NIGHT (2026-08-30): POJISTKA MRTVÉHO MUŽE — AŽ TEĎ.
      // Sem se dojde JEN když v `readings` reálně něco je a prahy se
      // vyhodnotily. Teprve to je „monitoring funguje". Viz komentář nahoře.
      // 🔌 SYAI: doručením je i ČERSTVÉ měření Syai (⛔ stará fronta).
      await armWatchdogOnDelivery(
        prefs,
        [...readings, ...syai.cerstve(DateTime.now())],
      );

      // AUDIT-FIX 2026-06 v6: CHYTRÉ notifikace i na POZADÍ (jednotná cesta).
      // Predikce hypo (31) + Hypo-risk skóre (11) — dřív běžely jen v hlavním
      // isolate (timery v initialize() přes GetIt/Dio/Drift) → fungovaly jen
      // s OTEVŘENOU appkou. Teď background-native: 1 HTTP dotaz na risk endpoint
      // (skóre + IOB) + CGM, které už máme v `readings`.
      try {
        int? riskScore;
        double? iobNow;
        double? cgmAgeMin; // U15 / B4 B — jen text notifikace id 11
        try {
          // 🔴 R1: bez tokenu serveru se server ⛔ volá (skóre pak nevíme).
          final riskResp = backendToken == null
              ? null
              : await _bgClient.get(
                  Uri.parse('$backendUrl/api/v1/statistics/hypo-risk'),
                  headers: {'Authorization': 'Bearer $backendToken'},
                ).timeout(const Duration(seconds: 10));
          if (riskResp != null && riskResp.statusCode == 200) {
            final rd = jsonDecode(riskResp.body) as Map<String, dynamic>;
            riskScore = (rd['score'] as num?)?.toInt();
            iobNow = (rd['iob_value'] as num?)?.toDouble();
            // ⭐ U15 / B4 B: stáří dat jen do TEXTU (⛔ ne do podmínky).
            cgmAgeMin = (rd['cgm_age_min'] as num?)?.toDouble();
          }
        } catch (_) {}
        final nowMs = DateTime.now().millisecondsSinceEpoch;

        // Hypo-risk (id 11): skóre >= 70, cooldown 30 min.
        //
        // ⚠️ 2026-09-01 — KANÁL OPRAVEN. Tohle varování dřív chodilo na
        // `cgm_foreground`, což je kanál TRVALÉ notifikace služby na popředí
        // (`_foregroundChannelId`, viz `service.configure(...)`), založený
        // s `Importance.low`. Důsledky byly dva, oba tiché:
        //   1. `Importance.low` = BEZ ZVUKU, bez vibrace, bez heads-up.
        //      Varování „riziko hypoglykémie" se tedy jen mlčky objevilo
        //      v roletce — v noci ho nikdo nemohl slyšet ani při vypnutém
        //      režimu Nerušit.
        //   2. Uživatelé si tu trvalou „Monitorování glykémie aktivní"
        //      notifikaci běžně vypínají (dlouhý stisk → kanál pryč).
        //      Tím si do 8/2026 nevědomky umlčeli i tohle varování.
        // Nově jde na `hypo_prediction_alert` (`Importance.high`, zvuk +
        // vibrace) — kanál, který už v appce existuje a jehož název
        // („Prediktivní hypo varování") přesně odpovídá tomu, co skóre je.
        //
        // ⛔ ZÁMĚRNĚ **NE** na `cgm_alarm_low_dnd` (kanál přebíjející Nerušit).
        // Skóre je PREDIKCE složená z CGM + IOB + Garmin Body Battery/stresu
        // (`backend/routers/statistics.py:634-736`), ne naměřená hypoglykémie.
        // Naměřené podkročení prahu má vlastní cestu (`_fireThresholdAlarm`,
        // id 2), ta Nerušit přebíjí a je označená `CATEGORY_ALARM`. Kdyby
        // Nerušit přebíjela i predikce, první falešný poplach ve tři ráno by
        // uživatele dovedl k odebrání systémového oprávnění „přístup
        // k Nerušit" — a tím by umlčel i ten SKUTEČNÝ alarm. Zdůvodnění
        // a rozsah: `alarm_dnd_service.dart` § „Rozsah: JEN hypoglykémie";
        // hlídá to test `alarm_default_on_and_dnd_test.dart`.
        if ((prefs.getBool('hypo_risk_notifications') ?? true) &&
            riskScore != null && riskScore >= 70) {
          final lastRisk = prefs.getInt('bg_last_hypo_risk_ts') ?? 0;
          if (nowMs - lastRisk >= 30 * 60 * 1000) {
            await _showNotification(
              id: 11,
              channelId: hypoRiskChannelId,
              title: '⚠️ Riziko hypoglykémie (${riskScore}b)',
              // ⭐ U15 / B4 B: + „(data N min stará)", když je známé ≥ 5 min.
              body: TextyAlarmu.rizikoHypoTelo(
                score: riskScore,
                cgmAgeMin: cgmAgeMin,
              ),
            );
            await prefs.setInt('bg_last_hypo_risk_ts', nowMs);
            await _logNotification('hypo_risk',
                threshold: 70, extra: {'score': riskScore, 'iob': iobNow},);
          }
        }

        // Predikce hypo (id 31): klesající trend + predikce < 3.9 + IOB >= 1.
        //
        // ⛔⛔ 2026-09-07 — OPRAVA PO SKUTEČNÉM INCIDENTU. Spouštěč (kdy to
        // fírne) ani výpočet predikce se ⛔ NEZMĚNILY; změnilo se JEN to, co
        // uživatel uvidí. Rozhodování o textu, čísle a gramáži je celé
        // v `HypoPredictionAlert.build()` — tam je i zdůvodnění, citace
        // majitele a proč se mez bere z jeho VLASTNÍHO prahu stoupání.
        //
        // Modelový případ (glykémie 10,0 mmol/L), co dorazilo:
        //   „🔴 POZOR: predikce hypo -0.2 za ~30 min! … ~14 g rychlých
        //    sacharidů" ⇒ ⛔ nemožné číslo + ⛔ sacharidy při 10,0.
        // Majitel opravu výslovně schválil: „záporné CGM je kravina … aby mi
        // aplikace doporučovala jíst sacharidy, jakmile je CGMko nad … 6,5
        // nebo 7 … je kravina … všechno oprav, aby to dávalo smysl."
        // ⛔ Poplach se NERUŠÍ — ve stejné situaci pořád dorazí, jen bez
        // vymyšleného čísla a bez gramáže.
        if ((prefs.getBool(_prefKeyHypoPredictionEnabled) ?? true) &&
            (nowMs - (prefs.getInt(_prefKeyLastHypoPrediction) ?? 0)) >=
                30 * 60 * 1000) {
          // M03 (25. 9. 2026, Q0 A): predikce JEN z čerstvých bodů
          // (≤ práh ztráty signálu, výchozí 15 min) a JEN z vybraného zdroje
          // (K2-1). Dřív `sp = [...readings]` = celá odpověď LLU `/graph`
          // (~12 h) a u dvou senzorů smíchané body ⇒ zamrzlý senzor
          // „předpovídal" hypo ještě hodiny potom. < 3 body ⇒ mlčí.
          final spMaxAgeMin = prefs.getInt(PrefKeys.notifSignalLossMinutes) ??
              PrefKeys.defaultSignalLossMinutes;
          // 🆕 O1 → c: v režimu „oba senzory" (priorita nenastavená) se
          // predikce zkusí z KAŽDÉHO čerstvého senzoru zvlášť — ⛔ nikdy ze
          // směsi bodů dvou senzorů. První, který varuje, nastaví 30min
          // cooldown a smyčka končí (jedno varování, ne dvě).
          final predictionSeries = predictionSeriesForAlarm(
            alarmSelection,
            now: DateTime.now(),
            maxAge: Duration(minutes: spMaxAgeMin),
          );
          for (final sp in predictionSeries) {
            if (sp.length >= 3) {
              final cur = sp[0].value;
              // ⭐ 17. 9. 2026: rychlost počítá `trendRateMmolPerMin` (viz velký
              // blok na začátku souboru) — u hustého zdroje **průměr 3 proti
              // průměru 3**, u řídkého (Dexcom) dvoubodově jako dosud.
              // ⛔ `null` = nevíme ⇒ žádné varování. To je ZÁMĚR, ⛔ ne mezera.
              final rate = trendRateMmolPerMin(
                [for (final r in sp) r.timestamp],
                [for (final r in sp) r.value],
              );
              // 📜 ZDE STÁLA DOLNÍ MEZ Δt (16.–17. 9. 2026). Ponechávám její
              // příběh, protože sám o sobě je poučný:
              //
              // Původní kód dělil `Duration.inMinutes`, což je **celé číslo** a
              // ořezává dolů ⇒ rozestup 1 s dal `dtm = 0` a podmínka `dtm > 0`
              // ho zahodila. ⭐ Ochrana tu tedy **byla** — ⛔ ale jen jako
              // VEDLEJŠÍ ÚČINEK typu. Nikde nebyla napsaná a **nic ji nedrželo**.
              // 🪤 Jedno „zpřesnění" na `inSeconds / 60` (což vypadá jako
              // zlepšení!) by ji **tiše odstranilo** — a pak by platilo:
              //   📊 3,13 % rozestupů Libre je pod 10 s, 74 % z nich s RŮZNOU
              //   hodnotou, nejhorší rozdíl 1,60 mmol/L za ≤ 9 s
              //   ⇒ 1,60 / 0,0167 min = **96 mmol/min** při prahu ~0,1.
              // ⭐⭐ PRAVIDLO: *Pojistka, která funguje NÁHODOU, ⛔ není
              // pojistka — je to čekající regrese.*
              //
              // ⇒ 17. 9. se ta mez přestěhovala **dovnitř**
              // `trendRateMmolPerMin` (`medianGap < kMinRateGapSeconds`), kde ji
              // drží skutečný test s daty, ⛔ ne tvar jednoho řádku.
              // ⭐ Navíc ji nová metoda **pohlcuje**: těžiště skupin musí být
              // ≥ 5 min od sebe, což je 10× přísnější než 30 s.
              //
              // ⚠️ `rate == null` ⇒ ⛔ nevíme ⇒ ticho. `rate >= 0` ⇒ neklesá.
              // ⭐ Horní mez (dřív `dtm < 30`) je nově `kTrendMaxSpanMin = 15`
              //    a řeší se taky uvnitř funkce — ⚠️ je to **přísnější** než dřív.
              if (rate != null) {
                var falling = 0;
                for (var i = 0; i < sp.length - 1 && i < 4; i++) {
                  if (sp[i].value < sp[i + 1].value) {
                    falling++;
                  }
                }
                // ⭐ Mez pro doporučení sacharidů = UŽIVATELŮV VLASTNÍ práh
                // stoupání (Nastavení → Notifikace), výchozí 6,5 mmol/L —
                // ⛔ žádná nová konstanta a ⛔ žádné druhé zrcadlo téhož čísla.
                // Čte se stejným způsobem jako v `checkGlucoseAlarm`.
                // ⛔ Horní mez cílového rozmezí (`notif_high_threshold`,
                // výchozí 10,0) by v popsaném incidentu (glykémie rovných 10,0)
                // NEZASÁHLA — proto ne ona.
                final carbsAdviceMax =
                    prefs.getDouble(PrefKeys.notifRisingThreshold) ??
                        PrefKeys.defaultRisingThreshold;
                final alert = HypoPredictionAlert.build(
                  current: cur,
                  ratePerMin: rate,
                  iob: iobNow,
                  // ⛔ 3,9 shodně s chováním před opravou (čtení uživatelova
                  // `notif_low_threshold` by změnilo SPOUŠTĚČ = jiný model).
                  hypoThreshold: PrefKeys.defaultLowThreshold,
                  carbsAdviceMaxMmol: carbsAdviceMax,
                );
                if (rate < 0 &&
                    falling >= 2 &&
                    alert != null &&
                    (iobNow == null || iobNow >= 1.0)) {
                  await _showNotification(
                    id: 31,
                    channelId: _hypoPredictionChannelId,
                    title: alert.title,
                    body: alert.body,
                  );
                  await prefs.setInt(_prefKeyLastHypoPrediction, nowMs);
                  // ⭐ Do logu jde SUROVÁ predikce (klidně záporná) — jinak by
                  // se zpětně nedalo vyhodnotit, jak často dvoubodový odhad
                  // ujíždí. `extra` říká, co uživatel doopravdy VIDĚL.
                  await _logNotification(
                    'predictive',
                    cgm: cur,
                    trend: rate,
                    predicted: alert.rawPrediction,
                    extra: {
                      'predicted_shown': alert.shownPrediction,
                      'carbs_grams': alert.carbsGrams,
                      'suppress_reason': alert.suppressReason,
                      'carbs_advice_max': carbsAdviceMax,
                    },
                  );
                  // Jedno varování za cyklus (O1 → c: víc senzorů).
                  break;
                }
              }
            }
          } // konec for (predictionSeries) — O1 → c
        }
      } catch (e) {
        debugPrint('[BGS] smart alerts error: $e');
      }

      // AUDIT-FIX v6: Post-meal alerty i na POZADÍ (jednotná cesta).
      // Backend (PostMealMonitor) označí jídlo 2h po jídle; stáhneme pending,
      // zobrazíme a ACKneme (server-side dedup → žádné duplo s FG drainem).
      try {
        if (backendToken != null &&
            (prefs.getBool('post_meal_check_enabled') ?? true)) {
          final pmResp = await _bgClient.get(
            Uri.parse('$backendUrl/api/v1/post-meal-alerts/pending?limit=20'),
            headers: {'Authorization': 'Bearer $backendToken'},
          ).timeout(const Duration(seconds: 10));
          if (pmResp.statusCode == 200) {
            final list = jsonDecode(pmResp.body);
            if (list is List) {
              // AUDIT-FIX 2026-07 (3.1): čerstvé prefs — FG cesta mohla
              // mezitím zapsat dedup klíč postmeal_notified_<id>.
              await prefs.reload();
              for (final raw in list) {
                if (raw is! Map) continue;
                final id = (raw['meal_event_id'] as num?)?.toInt();
                final level = raw['alert_level'] as String?;
                if (id == null || level == null || level.isEmpty) continue;
                final mealName = (raw['meal_name'] as String?) ?? 'jídlo';
                final cgm = (raw['cgm_at_check'] as num?)?.toDouble();
                final isHigh = level.toLowerCase().contains('high');
                // AUDIT-FIX 2026-07 (3.1): STEJNÉ ID jako FG cesta
                // (1000 + mealEventId) → při souběhu Android tile jen
                // nahradí, nezdvojí. Dřívější `200 + (id % 100)` kolidovalo
                // mezi jídly (523 i 623 → 223) a duplo s FG. Prefs dedup
                // (TTL) navíc zajistí, že týž alert nefírne z obou cest.
                final shouldShow =
                    await NotificationService.tryMarkPostMealNotified(
                  prefs,
                  id,
                );
                // ⭐ V1-E / C14 (Q14 A, předáno V1-Z): STEJNÉ pravidlo stáří
                // jako FG cesta. Alert > 30 min po kontrole (stáří z času
                // jídla, KONTRA X2) ⇒ tichý záznam bez pokynu, ⛔ nevydávat
                // za aktuální stav. Bez času jídla ⇒ beze změny (DK5/DK11).
                final mealTsRaw = raw['meal_timestamp'];
                final mealTs = mealTsRaw is String
                    ? DateTime.tryParse(mealTsRaw)
                    : null;
                final isStale = NotificationService.isPostMealAlertStale(
                  mealTimestamp: mealTs,
                  now: DateTime.now(),
                );
                if (shouldShow && isStale) {
                  final String staleTitle;
                  final String staleBody;
                  if (cgm != null) {
                    final text = NotificationService.buildPostMealAlertText(
                      mealName: mealName,
                      alertLevel: level,
                      cgmAtCheck: cgm,
                      linkedDoseTotalU:
                          (raw['linked_dose_total_u'] as num?)?.toDouble(),
                      mealTimestamp: mealTs,
                      now: DateTime.now(),
                    );
                    staleTitle = text.title;
                    staleBody = text.body;
                  } else {
                    // TODO l10n
                    staleTitle = 'ℹ️ Záznam: kontrola po jídle $mealName';
                    staleBody = 'Upozornění dorazilo opožděně — jen záznam, '
                        'NEJDE o aktuální stav.';
                  }
                  // Tichý kanál jako FG (`NotificationService`
                  // `_postMealLateChannelId` = 'post_meal_late', Importance.low,
                  // bez zvuku). ⛔ Ne přes `_showNotification` — ten by kanál
                  // v BG založil s výchozí (hlasitou) důležitostí.
                  final histId = NotificationCenter.newId();
                  final payload = NotificationCenter.payloadFor(
                    histId,
                    base: <String, dynamic>{
                      'kind': 'post_meal',
                      'mealEventId': id,
                    },
                  );
                  await _notifications.show(
                    NotificationService.postMealBaseNotificationId + id,
                    staleTitle,
                    staleBody,
                    NotificationDetails(
                      android: AndroidNotificationDetails(
                        'post_meal_late',
                        'Po jídle — opožděné záznamy', // TODO l10n
                        channelDescription: 'Tiché záznamy kontrol po jídle, '
                            'které dorazily opožděně', // TODO l10n
                        importance: Importance.low,
                        priority: Priority.low,
                        playSound: false,
                        enableVibration: false,
                        styleInformation:
                            NotificationCenter.bigText(staleTitle, staleBody),
                      ),
                    ),
                    payload: payload,
                  );
                  await NotificationCenter.record(
                    id: histId,
                    type: 'post_meal_late',
                    title: staleTitle,
                    body: staleBody,
                    payload: payload,
                  );
                  unawaited(
                      _logNotification('post_meal_$level', cgm: cgm, extra: {
                    'meal_event_id': id,
                    'alert_level': level,
                    'meal_name': mealName,
                    'stale': true,
                  },),);
                } else if (shouldShow) {
                  // ⭐ U12 / D1 A (B14): kanál podle úrovně — STEJNÝ jako
                  // v popředí (`post_meal_kanaly.dart`), dřív `cgm_foreground`
                  // (Importance.low ⇒ i úroveň „hypo" bez zvuku). ⛔ Ne přes
                  // `_showNotification` (ten by kanál založil s názvem = ID
                  // a výchozí důležitostí). ⛔ Texty beze změny (B13).
                  await _showPostMealNotification(
                    id: NotificationService.postMealBaseNotificationId + id,
                    kanal: postMealKanal(level),
                    title: isHigh
                        ? '⚠️ Vysoká glykémie po jídle'
                        : 'ℹ️ Kontrola po jídle: $mealName',
                    // ⭐ U15 / K-U14-2: číslo s čárkou (`texty_alarmu.dart`).
                    body: TextyAlarmu.poJidleTelo(mealName: mealName, cgm: cgm),
                  );
                  // N5/F2: zaloguj post-meal notifikaci (jen když se ZOBRAZÍ,
                  // ne při dedup-skipu druhou cestou).
                  // V1-log fix (audit 2026-07): KONKRÉTNÍ typ post_meal_<level>
                  // (dřív generické 'post_meal' → evaluator spadl do outcome
                  // 'na'). Substring high/low/hypo + extra.alert_level teď
                  // umožní klasifikaci hit/miss. FG cesta loguje symetricky.
                  unawaited(
                      _logNotification('post_meal_$level', cgm: cgm, extra: {
                    'meal_event_id': id,
                    'alert_level': level,
                    'meal_name': mealName,
                  },),);
                }
                // ACK i při dedup skipu — alert už je vyřízený druhou
                // cestou, jen server ještě nedostal /seen.
                try {
                  await _bgClient.post(
                    Uri.parse('$backendUrl/api/v1/post-meal-alerts/$id/seen'),
                    headers: {'Authorization': 'Bearer $backendToken'},
                  ).timeout(const Duration(seconds: 8));
                } catch (_) {}
              }
            }
          }
        }
      } catch (e) {
        debugPrint('[BGS] post-meal drain error: $e');
      }

      // AUDIT-FIX v6: Noční hypo vzorec (id 22) i na POZADÍ. 14denní korelace
      // večerní bolus → noční hypo se počítá na BACKENDU (bg isolate nemá Drift);
      // jen 18–22h, cooldown 24h.
      try {
        final h = DateTime.now().hour;
        if (backendToken != null &&
            (prefs.getBool(_prefKeyNightHypoPatternEnabled) ?? true) &&
            h >= 18 && h < 22) {
          final lastNp = prefs.getInt(_prefKeyLastNightHypoAlert) ?? 0;
          final nowNp = DateTime.now().millisecondsSinceEpoch;
          if (nowNp - lastNp >= 24 * 60 * 60 * 1000) {
            final npResp = await _bgClient.get(
              Uri.parse('$backendUrl/api/v1/statistics/night-hypo-pattern'),
              headers: {'Authorization': 'Bearer $backendToken'},
            ).timeout(const Duration(seconds: 10));
            if (npResp.statusCode == 200) {
              // T1.2 (baterie): throttle na ÚSPĚŠNÝ dotaz (HTTP 200), NE na alert.
              // Když se nedovoláme (ne-200/timeout), klíč se nenastaví → zkusí se
              // zas za 5 min (recovery zachována). Vzorec je 14denní historie
              // (nemění se přes večer) → 1 dotaz/večer stačí místo ~48.
              await prefs.setInt(_prefKeyLastNightHypoAlert, nowNp);
              final nd = jsonDecode(npResp.body) as Map<String, dynamic>;
              final shouldAlert = nd['should_alert'] == true;
              final cnt = (nd['pattern_count'] as num?)?.toInt() ?? 0;
              if (shouldAlert && cnt >= 2) {
                await _showNotification(
                  id: 22,
                  channelId: _nightHypoPatternChannelId,
                  title: '⚠️ Riziko noční hypo',
                  body: 'Za posledních 14 dní $cnt× následovalo hypo po '
                      'večerním bolusu v podobnou dobu. Zvažte nižší dávku '
                      'nebo svačinu před spaním.\n⚠️ Toto není lékařský nástroj.',
                );
                await _logNotification('night_pattern',
                    extra: {'pattern_count': cnt},);
              }
            }
          }
        }
      } catch (e) {
        debugPrint('[BGS] night-pattern error: $e');
      }

      // W-2 (2026-09-09): záměr uživatele u wearables („Nepoužívám" /
      // „Pozastavit") — čte se JEDNOU za cyklus a používají ho OBĚ wearable
      // smyčky níž (výpadek zdroje à 6 h + kontinuita à 24 h). Přesně to appka
      // slibuje textem `dataSourcesHelp`: „zdroje, které nepoužíváte, nehlídáme
      // a neupozorňujeme na ně". Dřív obě smyčky hlásily i zdroj, který
      // uživatel vypnul → falešný poplach, který učí ignorovat upozornění.
      //
      // ⭐ PROČ JE TO JEN DRUHÁ OBRANA: primární pravda je SERVER — od W-1
      //    (`wearable_source_registry.is_watched`) sám nepoužívané zdroje do
      //    `source-freshness` ani `wearables_coverage` NEPOSÍLÁ. Tahle cache
      //    kryje jen okno, kdy server ještě běží starý kód, nebo kdy odpověď
      //    přijde ze staré cache. ⛔ Není to brána a ⛔ nesmí být přísnější
      //    než server.
      //
      // ⭐ PROČ FAIL-OPEN JE POVINNÝ: prázdná mapa = „nevíme" (nikdy nestaženo,
      //    poškozený JSON, prefs vyhodily výjimku), ⛔ NE „uživatel nic
      //    nepoužívá". Při nevědomosti se chováme PŘESNĚ JAKO DOSUD (upozorníme).
      //    Mlčící hlídač je horší než hlučný. Umlčí se JEN zdroj s výslovným
      //    `dont_use` / `pause` v cache.
      //
      // ⛔ JEN ČTENÍ. Do prefs se tady NEZAPISUJE — SharedPreferences se
      //    commitují jako celá mapa per proces, zápis z background isolátu by
      //    mohl přepsat stav UI. (`prefs.reload()` proběhl na začátku cyklu.)
      // ⛔ Alarmů glykémie, signal-loss ani watchdogu se tohle NETÝKÁ — týká se
      //    výhradně dvou informativních wearable notifikací.
      final Map<String, String> wearableIntents =
          readWearableIntentsFailOpen(prefs);

      // AUDIT v6 / N4: notifikace o VÝPADKU zdroje dat (Garmin/Oura/…).
      // Generické — backend vrací `stale` per zdroj přes registr. Notifikujeme
      // jen když zdroj DŘÍV data měl (ever) a teď je stale; cooldown 6 h/zdroj.
      try {
        // 🔴 R1: bez tokenu serveru ⛔ požadavek.
        final sfResp = backendToken == null
            ? null
            : await _bgClient.get(
                Uri.parse('$backendUrl/api/v1/statistics/source-freshness'),
                headers: {'Authorization': 'Bearer $backendToken'},
              ).timeout(const Duration(seconds: 10));
        if (sfResp != null && sfResp.statusCode == 200) {
          final sf = jsonDecode(sfResp.body) as Map<String, dynamic>;
          final sources = (sf['sources'] as List?) ?? [];
          final nowMs2 = DateTime.now().millisecondsSinceEpoch;
          for (final raw in sources) {
            if (raw is! Map) continue;
            final key = raw['key'] as String?;
            if (key == null) continue;
            // W-2: zdroj, který uživatel označil „Nepoužívám"/„Pozastavit",
            // se nehlásí (fail-open — viz komentář nad `wearableIntents`).
            if (isWearableSourceMuted(wearableIntents, key)) continue;
            if (!(raw['stale'] == true && raw['ever'] == true)) continue;
            final ckey = 'bg_outage_${key}_ts';
            if (nowMs2 - (prefs.getInt(ckey) ?? 0) < 6 * 60 * 60 * 1000) {
              continue;
            }
            final label = (raw['label'] as String?) ?? key;
            final age = (raw['age_minutes'] as num?)?.toDouble();
            // ⭐ U15: „1,5 h" s čárkou (dřív „1.5 h").
            final ageStr = age != null ? hodinyCarkou(age) : null;
            // #221: backend posílá `action_hint`. Oura nahrává ring→cloud AŽ po
            // otevření Oura appky → správná akce je „otevři appku" (ne nabíjení,
            // ne re-pairing). Ostatní zdroje = generická hláška jako dosud.
            final actionHint = raw['action_hint'] as String?;
            final bool ouraStale = actionHint == 'open_oura_app';
            final String body;
            if (ouraStale) {
              body = ageStr != null
                  ? 'Poslední data před $ageStr. Otevřete appku Oura, aby se '
                      'prsten synchronizoval do cloudu.'
                  : 'Otevřete appku Oura, aby se prsten synchronizoval do cloudu.';
            } else {
              body = ageStr != null
                  ? 'Poslední data před $ageStr. '
                      'Zkontrolujte připojení / nabití zařízení.'
                  : 'Data ze zdroje $label nepřicházejí.';
            }
            // M-03 (2026-09-10): KANÁL „Zdroje dat" místo `cgm_foreground`.
            // Dřív šla tahle hláška kanálem trvalé notifikace glykémie —
            // uživatel, kterého štve „prsten mlčí", ho nemohl v Androidu
            // ztlumit, aniž by ztlumil i cestu, po které chodí věci
            // o glykémii. ⭐ Mění se JEN kanál; ID, text, cooldown 6 h,
            // podmínky (stale+ever, W-2 záměr) i logování jsou beze změny.
            // ⭐ Fail-open: když kanál nejde založit, odejde na
            // `cgm_foreground` přesně jako dosud (viz helper).
            await _showDataSourceInfoNotification(
              id: 300 + (key.hashCode % 50).abs(),
              fallbackChannelId: _foregroundChannelId,
              title: ouraStale
                  ? '⚠️ $label: data zastaralá'
                  : '⚠️ $label: data nepřicházejí',
              body: body,
            );
            await prefs.setInt(ckey, nowMs2);
            await _logNotification('source_outage', extra: {
              'source': key,
              'age_minutes': age,
              'action_hint': actionHint,
            },);
          }
        }
      } catch (e) {
        debugPrint('[BGS] source freshness error: $e');
      }

      // FB-F (2026-07): PROAKTIVNÍ RISK SURFACE — poll /alerts/proactive.
      // ⚕️ Jemné INFORMATIVNÍ nudge; NIC neupravuje inzulín. Server signály
      // předpočítává + edge-triggeruje (anti-spam) — my je jen zobrazíme a
      // navíc MOBILNĚ dedupneme (klíč type|fired_at v prefs), ať se stejný
      // alert nezopakuje každým pollem. Signály jsou denní/týdenní → throttle
      // 30 min. risky_hours (F5) se tu cachují pro checkGlucoseAlarm.
      try {
        if (backendToken != null &&
            (prefs.getBool(_prefKeyProactiveEnabled) ?? true)) {
          final nowPa = DateTime.now().millisecondsSinceEpoch;
          final lastPa = prefs.getInt(_prefKeyProactivePollTs) ?? 0;
          if (nowPa - lastPa >= 30 * 60 * 1000) {
            await prefs.setInt(_prefKeyProactivePollTs, nowPa);
            final paResp = await _bgClient.get(
              Uri.parse('$backendUrl/api/v1/alerts/proactive'),
              headers: {'Authorization': 'Bearer $backendToken'},
            ).timeout(const Duration(seconds: 10));
            if (paResp.statusCode == 200) {
              final pa = jsonDecode(paResp.body) as Map<String, dynamic>;

              // ── FB-F5: cache rizikových hodin (čte checkGlucoseAlarm) ──
              final rh = pa['risky_hours'] as Map<String, dynamic>?;
              final hours = (rh?['hours'] as List?)
                      ?.map((e) => (e as num).toInt())
                      .toList() ??
                  const <int>[];
              await prefs.setString(_prefKeyRiskyHours, hours.join(','));

              // ── FB-F3/F6/F8: jemné alerty (server-side deduped) ──
              // Mobilní edge-trigger: zobraz každý (type|fired_at) jen 1×.
              final shown =
                  (prefs.getStringList(_prefKeyProactiveShownKeys) ??
                          <String>[])
                      .toList();
              final alerts = (pa['active_alerts'] as List?) ?? const [];
              for (final raw in alerts) {
                if (raw is! Map) continue;
                final type = raw['type'] as String?;
                final firedAt = raw['fired_at'] as String?;
                final message = raw['message'] as String?;
                if (type == null || message == null || message.isEmpty) {
                  continue;
                }
                final key = '$type|${firedAt ?? ''}';
                if (shown.contains(key)) continue; // už zobrazeno → skip
                await _showNotification(
                  id: _proactiveNotifId(type),
                  channelId: _proactiveGentleChannelId,
                  title: _proactiveTitle(type),
                  body: message,
                );
                shown.add(key);
                // Pozn.: NElogovat na /notifications/log — server tyto alerty
                // už zalogoval (přišly Z notification_log); duplo by rozbilo
                // jeho edge-trigger.
              }
              // Ořízni na posledních 50 klíčů (prevence neomezeného růstu).
              if (shown.length > 50) {
                shown.removeRange(0, shown.length - 50);
              }
              await prefs.setStringList(_prefKeyProactiveShownKeys, shown);

              // ── FB-F10: kontinuita wearables — jednorázový prompt/zdroj ──
              final coverage =
                  (pa['wearables_coverage'] as List?) ?? const [];
              for (final raw in coverage) {
                if (raw is! Map) continue;
                if (raw['needs_attention'] != true) continue;
                final source = raw['source'] as String?;
                if (source == null) continue;
                // W-2: „Nepoužívám"/„Pozastavit" → nehlásit (fail-open, viz
                // komentář nad `wearableIntents`; stejné klíče registru
                // `oura`/`garmin`/`health_connect` jako `data-sources`).
                if (isWearableSourceMuted(wearableIntents, source)) continue;
                final label = (raw['label'] as String?) ?? source;
                final ckey = 'bg_proactive_wearable_${source}_ts';
                // Cooldown 24 h/zdroj → „ne každý poll".
                if (nowPa - (prefs.getInt(ckey) ?? 0) <
                    24 * 60 * 60 * 1000) {
                  continue;
                }
                // M-03 (2026-09-10): KANÁL „Zdroje dat" místo
                // `proactive_gentle`. ⚠️ Poctivě: backlog tvrdil, že i tahle
                // hláška chodí na `cgm_foreground` — NEchodila, šla na tichý
                // kanál tipů. Přesouvá se přesto: „zdroj mlčí" je provozní
                // informace o zdroji dat, ne tip, a patří tam, kde si ji
                // uživatel ztlumí spolu s ostatními hláškami o zdrojích
                // (a ne spolu s tipy F3/F6/F8). ⭐ Mění se JEN kanál; ID,
                // text, cooldown 24 h, W-2 záměr i logování beze změny.
                // ⭐ Fail-open: bez kanálu odejde na `proactive_gentle`
                // přesně jako dosud.
                await _showDataSourceInfoNotification(
                  id: 340 + (source.hashCode % 30).abs(),
                  fallbackChannelId: _proactiveGentleChannelId,
                  title: '📡 $label: data chybí',
                  body: 'Data z $label chybí — zkontrolujte připojení. '
                      '(Informativní upozornění.)',
                );
                await prefs.setInt(ckey, nowPa);
                unawaited(_logNotification('wearable_coverage_gap',
                    extra: {'source': source},),);
              }
            }
          }
        }
      } catch (e) {
        debugPrint('[BGS] proactive alerts error: $e');
      }

      // 3. Push to backend (batch) — JEN Libre cesta. Server-pull data už na
      // serveru JSOU (přišla odtud) → NEpushovat zpět (zbytečný round-trip +
      // riziko idempotency šumu). Pro server-pull jen posuň push heartbeat, ať
      // UI ukáže „naposledy odesláno/aktivní" a vynuluje počítadlo selhání.
      //
      // 🔴 R1 (vlna 27. 10. 2026): bez tokenu / bez adresy serveru se push
      // ⛔ zkouší. High-water mark se neposune, LLU vrací ~12 h zpět ⇒ po
      // návratu serveru se data dopushují (server dedupuje idempotency_key).
      // Příznak „server" (`bg_backend_token_fault_code`) svítí dál.
      // ⭐ A3: účet / server se mezitím změnil ⇒ ⛔ zápis pod cizí účet.
      final String? pushUrl = backendUrl;
      if (backendToken == null || pushUrl == null) {
        debugPrint('[BGS] R1: push preskocen (bez tokenu / adresy serveru)');
      } else if (await ucetSeZmenil()) {
        debugPrint('[BGS] A3: ucet se zmenil pred pushem -> push preskocen');
      } else if (dexcomPrimoVReadings) {
        // 🔴 R1-C: data přišla z Dexcomu PŘÍMO. ⛔ Push (server si Dexcom čte
        // sám, high-water mark patří Libre) a ⛔ „push OK" (server mohl
        // být celou dobu dole — heartbeat by lhal, DK11). ⛔ Ani mazání
        // zrcadla LLU: Libre jen chvíli selhalo, ⛔ není to důkaz změny
        // senzoru (pozitivní detekce platí jen pro data ZE SERVERU).
        debugPrint('[BGS] R1-C: data z Dexcomu primo -> bez pushe');
      } else if (fromServer && readings.isEmpty) {
        // 🔌 SYAI: server nic nedodal a cyklus jel jen ze Syai ⇒ ⛔ hlásit
        // „push OK" za data, která nepřišla (stav dřív nedosažitelný).
        debugPrint('[BGS] Syai: server nic nedodal -> bez heartbeatu pushe');
      } else if (fromServer) {
        // Přišli jsme sem přes záchrannou síť? Pak heartbeat ANO, ale kód
        // chyby přímé LLU cesty musí zůstat viset (jinak by fungující fallback
        // zakryl rozbitou cestu — přesně to, co se nesmí stát).
        //
        // ⛔ 2026-09-01 — VÝJIMKA: „viset navěky" platilo i pro uživatele,
        // který Libre VŮBEC NEMÁ. Stačilo, aby v `bg_llu_*` zbylo staré
        // zrcadlo přihlášení z libreovské éry (nic ho při přechodu na Dexcom
        // nemaže): `hasLlu` pak bylo `true`, každý cyklus marně sáhl na LLU,
        // dostal `llu_no_data` — a protože fallback uspěl s `clearError:false`,
        // ten kód se UŽ NIKDY nesmazal. Telefon i dohled tak trvale hlásily
        // poruchu senzoru, který v zařízení není.
        //
        // Pravidlo pozitivní detekce: zrcadlo zahodíme jen na DOLOŽENÝ signál
        // „živý zdroj je Dexcom" (zdroj doručeného čtení), ne na pouhé
        // „nevypadá to na Libre". Maže se JEN zrcadlo v prefs — e-mail/heslo
        // v secure storage zůstávají, takže návrat k Libre se po přihlášení
        // sám obnoví.
        final servedSource = readings.isEmpty
            ? null
            : readings.first['source'] as String?;
        // 🔌 SYAI (fáze 2): zobecněno z „je to Dexcom" na „doložený JINÝ
        // zdroj než Libre" (Dexcom, Syai, další z registru) — jinak by
        // Syai uživateli se starým LLU zrcadlem navždy viselo `llu_no_data`.
        final jinyZdrojZije = isDolozenyJinyZdrojNezLibre(servedSource);
        if (lluFallbackCode != null && jinyZdrojZije) {
          await _bgClearStaleLluMirror(prefs);
        }
        await _bgRecordPushSuccess(
          prefs,
          // 🔴 R1-C: selhala-li přímá cesta Dexcomu, její kód zůstává
          // vidět i přes funkční zálohu ze serveru (stejně jako u Libre).
          clearError: (lluFallbackCode == null || jinyZdrojZije) &&
              dexcomPrimoKod == null,
        );
      } else {
      // A4-2 (baterie): pošli jen to, co server POTVRZENĚ nemá. Při jakékoli
      // nejistotě (chybí značka, po výpadku, jednou za hodinu) jde celé okno
      // jako dosud — viz [selectReadingsToPush]. Alarmy už proběhly VÝŠE nad
      // PLNÝM `readings`, takže filtr na ně nemá žádný vliv.
      final pushNow = DateTime.now();
      final toPush = selectReadingsToPush(
        readings,
        hwmMs: prefs.getInt(_prefKeyPushHwmMs),
        lastFullPushMs: prefs.getInt(_prefKeyPushFullAtMs),
        now: pushNow,
      );
      final isFullPush = toPush.length == readings.length;

      Future<http.Response> doPush(String token) {
        return _bgClient.post(
          Uri.parse('$pushUrl/api/v1/glucose/readings/'),
          headers: {
            'Authorization': 'Bearer $token',
            'Content-Type': 'application/json',
          },
          body: jsonEncode({'readings': toPush}),
        ).timeout(const Duration(seconds: 15));
      }

      if (toPush.isEmpty) {
        // Nic novějšího než POTVRZENÁ značka → server tahle data prokazatelně
        // má (dostali jsme na ně 200/201). Cyklus je úspěšný, jen se neposílá
        // nic. Heartbeat „Poslední CGM" tím netrpí — ten se odvozuje z ČASU
        // MĚŘENÍ (viz _recordMeasurementHeartbeat), ne z pushe.
        debugPrint('[BGS] push: nic nad high-water markem → přeskakuji POST');
        // 🔴 R1-C: kód selhané přímé cesty Dexcomu (druhý senzor) zůstává.
        await _bgRecordPushSuccess(prefs, clearError: dexcomPrimoKod == null);
      } else {
      if (!isFullPush) {
        debugPrint('[BGS] push: ${toPush.length}/${readings.length} bodů '
            '(high-water mark)');
      }
      var pushResp = await doPush(backendToken);

      // C1 (audit 2026-07): backend access token expiruje po 60 min. Dřív se
      // při 401/403 jen zalogoval status a čtení se ZTRATILO → noční díry.
      // Teď: obnov backend token přes /auth/refresh (zrcadlený refresh token)
      // a push JEDNOU zopakuj. Když refresh selže, vzdáme to gracefully
      // (žádný pád, žádný spam) — foreground login/refresh to dožene později.
      if (pushResp.statusCode == 401 || pushResp.statusCode == 403) {
        debugPrint(
            '[BGS] Push: HTTP ${pushResp.statusCode} — refreshing backend token',);
        final newToken = await _bgRefreshBackendToken(pushUrl);
        if (newToken != null) {
          pushResp = await doPush(newToken);
        }
      }

      if (pushResp.statusCode == 200 || pushResp.statusCode == 201) {
        // O-04 (Codex audit 2026-07): úspěšný push → heartbeat
        // (bg_last_push_success_at) + vyčisti navěšenou chybu a vynuluj
        // počítadlo selhání. UI pak ukáže „naposledy odesláno před X min".
        // 🔴 R1-C: kód selhané přímé cesty Dexcomu (druhý senzor) zůstává.
        await _bgRecordPushSuccess(prefs, clearError: dexcomPrimoKod == null);
        // A4-2: značku posouvej AŽ po POTVRZENÍ serverem (nikdy dřív) —
        // jinak by neúspěšný push „zamkl" body jako odeslané a data by
        // nenávratně chyběla.
        await _recordPushHighWaterMark(
          prefs,
          toPush,
          fullPush: isFullPush,
          now: pushNow,
        );
        // jsonDecode zabalené — 200 s nevalidním tělem nesmí propadnout do
        // outer catch a přepsat právě zaznamenaný úspěch chybou 'exception'.
        try {
          final result = jsonDecode(pushResp.body);
          final accepted = result['accepted_count'] ?? 0;
          if (accepted > 0) {
            debugPrint('[BGS] CGM sync: $accepted new readings pushed');
          }
        } catch (_) {}
      } else {
        debugPrint('[BGS] Push: HTTP ${pushResp.statusCode}');
        // O-04: server data odmítl → přechodná chyba (zvýší bg_consecutive_
        // failures), ať UI umí ukázat „běží, ale poslední push selhal (kód)".
        await _bgRecordFailure(prefs, 'push_http_${pushResp.statusCode}');
      }
      } // konec větve „je co poslat"
      } // konec Libre push bloku (if (fromServer) ... else)

      // 🔌 SYAI: push měření Syai (za kurzorem) — samostatně, ať chyba Syai
      // nepokazí stav Libre pushe. Kurzor AŽ po potvrzení serverem.
      if (syai.kOdeslani.isNotEmpty &&
          backendToken != null &&
          pushUrl != null &&
          !await ucetSeZmenil()) {
        await _bgPushSyai(prefs, syai, url: pushUrl, token: backendToken);
      }
      } finally {
        // ZK-2: běh doběhl ⇒ lease smí převzít (jen) podnět Syai. Jen když
        // je lease pořád náš (převzal-li ho mezitím jiný běh, ⛔ přepsat).
        try {
          await prefs.reload();
          if (prefs.getString('bg_sync_lease_owner') == leaseOwner) {
            await prefs.setString(_prefLeaseHotovo, leaseOwner);
          }
        } catch (_) {
          // Fail-open: bez značky lease prostě vyprší (TTL), jako dřív.
        }
        if (podnetSyai) _syaiBehuDokonceno++;
      } // konec ZK-2 try (běh drží lease)
    } catch (e) {
      debugPrint('[BGS] CGM sync error: $e');
      // O-04: neočekávaná výjimka (síť při fetch/push, parse…) → zaznamenej
      // jako přechodnou chybu, ať UI pozná „běží, ale padá". `prefs` z try už
      // není v scope → čerstvá instance; best-effort, catch nesmí sám házet.
      try {
        final prefs = await SharedPreferences.getInstance();
        await _bgRecordFailure(prefs, 'exception');
      } catch (_) {}
    }
    // Diagnostická telemetrie (2026-08): ÚPLNĚ NAKONEC a mimo try/catch
    // klinické části — telefon může běžet dny bez otevření appky, takže
    // background cyklus je jediná šance frontu chyb odeslat. Uvnitř je strop
    // 1× za 15 min + backoff + consent gate; při jakémkoli problému mlčí.
    await _bgFlushTelemetry();
  }

  /// ╔══════════════════════════════════════════════════════════════════════╗
  /// ║  BRÁNA ALARMU — PER CGM ZDROJ. Tady se rozhoduje, jestli se čtení    ║
  /// ║  vůbec dostane k vyhodnocení prahů.                                  ║
  /// ╚══════════════════════════════════════════════════════════════════════╝
  ///
  /// Vrací `true` = pokračuj ve vyhodnocení prahů, `false` = tohle čtení už
  /// tenhle zdroj jednou hlásil (nebo je z budoucnosti).
  ///
  /// ⛔ PROČ JE BRÁNA PER ZDROJ (2026-08-25 — TOHLE JE TA OPRAVA):
  /// Do 8/2026 byl klíč JEDEN společný pro všechny CGM zdroje. Libre chodí
  /// ~1×/min, Dexcom ~1×/5 min → Dexcom měření mělo skoro vždy STARŠÍ razítko
  /// než poslední Libre bod, brána ho zahodila hned na začátku a **Dexcom
  /// alarmy prakticky nikdy nevyhodnotil**. Hypoglykémie viditelná jen na
  /// Dexcomu (Libre 5,0 / Dexcom 3,2) tiše propadla — přesně ta zmeškaná
  /// noční hypoglykémie, kvůli které tenhle mechanismus existuje.
  ///
  /// Původní účel (nezpracovávat opakovaně TOTÉŽ měření, nekazit edge-trigger
  /// baseline opožděným bodem) zůstává — jen se nepletou dva různé senzory.
  ///
  /// 🔁 K2-1 (25. 9. 2026): KTERÝ zdroj se sem dostane, rozhoduje o krok
  /// dřív [CgmSourceSelector.selectForAlarm] (prioritní senzor, „beru ten
  /// s prioritou na všechno včetně alarmů"). Brána sama zůstává BEZ
  /// preference a beze změny — jen nepouští opakovaný / starší / budoucí bod
  /// TÉHOŽ zdroje. Per-zdroj klíč je dál nutný: výběr se mezi zdroji přepíná
  /// (výpadek prioritního, K3-1) a sdílený klíč by pomalejší senzor umlčel.
  ///
  /// [sourceId] == null (mock / starší volající) = sdílená brána `_legacy`,
  /// tedy chování jako dřív. Nikdy ne hůř.
  @visibleForTesting
  static Future<bool> acceptAlarmReading(
    SharedPreferences prefs, {
    required String? sourceId,
    required DateTime readingTimestamp,
    DateTime? now,
  }) async {
    final gateKey = '${PrefKeys.cgmAlarmGateTsPrefix}${sourceId ?? '_legacy'}';
    final ms = readingTimestamp.millisecondsSinceEpoch;
    final lastMs = prefs.getInt(gateKey) ?? 0;
    // GB-009: projde výhradně NOVĚJŠÍ čas měření TOHOTO zdroje. Starší i rovný
    // timestamp je opakovaný bod; budoucí čas je neplatný.
    if (!isNewReadingTimestamp(
      readingTimestamp,
      lastAcceptedMs: lastMs,
      now: now,
    )) {
      return false;
    }
    await prefs.setInt(gateKey, ms);

    // Sdílený klíč zůstává jako MONOTÓNNÍ „poslední alarm-řídící měření"
    // napříč zdroji (diagnostika + zpětná kompatibilita starých instalací).
    if (ms > (prefs.getInt(_prefKeyLastAlarmSourceTs) ?? 0)) {
      await prefs.setInt(_prefKeyLastAlarmSourceTs, ms);
    }
    // ⚠️ SIGNAL-LOSS zůstává SPOLEČNÝ a MONOTÓNNÍ: starší bod z pomalejšího
    // senzoru ho nesmí posunout dozadu, jinak by falešně hlásil ztrátu
    // signálu.
    // 🔁 K2-1 (25. 9. 2026): pozadí sem posílá JEN vybraný (prioritní) zdroj,
    // takže „ztráta signálu" na pozadí = nechodí data ze zdroje, podle
    // kterého se alarmuje. Když prioritní zmlkne, výběr po 15 min přepne na
    // druhý (K3-1) a jeho body čas zase posunou. Proti dřívějšku může ztráta
    // signálu přijít jen ČASTĚJI, nikdy méně (DK5).
    if (ms > (prefs.getInt(_prefKeyLastReadingTimestamp) ?? 0)) {
      await prefs.setInt(_prefKeyLastReadingTimestamp, ms);
    }
    return true;
  }

  /// Zobrazí prahovou notifikaci (nízká / vysoká) a zaloguje ji.
  ///
  /// 2026-08-25: OBA CGM zdroje vyhodnocovaly prahy nezávisle (viz
  /// [checkGlucoseAlarm]). 🔁 Od 25. 9. 2026 (K2-1) pozadí vyhodnocuje jen
  /// vybraný zdroj; pollery popředí přechází balík V1-B. Okno níž zůstává
  /// jako pojistka pro souběh popředí + pozadí.
  /// Když klesnou pod práh oba, uživatel by dostal dvě
  /// cinknutí během pár vteřin. Notifikace mají stejné ID (Android tedy ukáže
  /// JEDNU), ale re-post znovu zvukově upozorní.
  ///
  /// ⛔ TLUMÍ SE JEN ZVUK, NIKDY OBSAH ALARMU — a jen když druhý zdroj hlásí
  /// hodnotu, která NENÍ horší. Přísně fail-open směrem k alarmování:
  ///   * nižší hodnota u „nízké" (nebo vyšší u „vysoké") cinkne VŽDY,
  ///   * po [_crossSourceAlarmWindow] cinkne VŽDY,
  ///   * jiný typ alarmu cinkne VŽDY.
  /// Zmeškaná hypoglykémie je nesrovnatelně horší než cinknutí navíc; tohle
  /// okno je proto krátké a jednosměrné.
  static const Duration _crossSourceAlarmWindow = Duration(seconds: 90);

  static Future<void> _fireThresholdAlarm(
    SharedPreferences prefs, {
    required bool isLow,
    required double value,
    required double threshold,
    String? sourceId,
  }) async {
    final kind = isLow ? 'low' : 'high';
    final tsKey = 'bgcgm_alarm_shown_${kind}_ts';
    final valKey = 'bgcgm_alarm_shown_${kind}_value';
    final nowMs = DateTime.now().millisecondsSinceEpoch;
    final lastMs = prefs.getInt(tsKey) ?? 0;
    final lastValue = prefs.getDouble(valKey);

    final withinWindow =
        lastMs > 0 && nowMs - lastMs < _crossSourceAlarmWindow.inMilliseconds;
    // „Horší" = níž u nízké, výš u vysoké. Horší hodnota cinkne vždy.
    final isWorse = lastValue == null ||
        (isLow ? value < lastValue : value > lastValue);
    if (withinWindow && !isWorse) {
      return;
    }

    await prefs.setInt(tsKey, nowMs);
    await prefs.setDouble(valKey, value);

    // 2026-08-31: hypo alarm jde na kanál, který PROKAZATELNĚ přebíjí Nerušit
    // (pokud takový je — jinak na původní). Vysoká glykémie zůstává na svém
    // kanálu ZÁMĚRNĚ: hyperglykémie ve tři ráno nikoho probouzet nemá.
    // Rozhoduje se ze SharedPreferences, takže to funguje i v pozadí.
    // ⭐ U14 / E2 A: jen TEXT („(práh 3,9)“, desetinná čárka) — kanál, ID,
    // kategorie i podmínky beze změny. TODO l10n
    final text = TextyAlarmu.prahovy(
      isLow: isLow,
      value: value,
      threshold: threshold,
    );
    await _showNotification(
      id: isLow ? 2 : 1,
      channelId: isLow
          ? AlarmDndService.lowAlarmChannelId(prefs)
          : _alarmHighChannelId,
      title: text.title,
      body: text.body,
      // ⚠️ Typ do historie se PŘIPÍNÁ natvrdo. Default je `channelId`, jenže
      // ten se u hypo alarmu teď může lišit (bypass kanál) — a Centrum
      // notifikací i detailní dialog větví právě podle `cgm_alarm_low`
      // (`notification_center.dart`, `notification_detail_dialog.dart`).
      // Bez tohohle by hypo alarm v historii ztratil ikonu i popis.
      type: isLow ? _alarmLowChannelId : _alarmHighChannelId,
      // Jen hypo: „budík" má projít i filtrem „pouze budíky".
      asAlarmCategory: isLow,
    );
    // N5/F2: zaloguj vyvolanou notifikaci (edge-trigger = 1× na překročení).
    // `source` v extra: aby v historii šlo dohledat, KTERÝ senzor alarmoval —
    // právě to bylo dřív nedohledatelné.
    unawaited(_logNotification(
      kind,
      cgm: value,
      threshold: threshold,
      extra: {'cgm_source': sourceId ?? 'unknown'},
    ),);
  }

  // ╔════════════════════════════════════════════════════════════════════════╗
  // ║  COOLDOWN TRENDOVÝCH NOTIFIKACÍ „📉 klesá" (id 7) / „📈 stoupá" (id 6) ║
  // ║  🗣️ Rozhodnutí majitele 22. 9. 2026.                                  ║
  // ╚════════════════════════════════════════════════════════════════════════╝
  //
  // ## ⛔ ČEHO SE TENHLE COOLDOWN ⛔ NIKDY NEDOTKNE
  //
  //   ⛔ **prahových alarmů** (⬇️ nízká id 2 / ⬆️ vysoká id 1) — ty mají od N1
  //      vlastní edge-trigger a vlastní 90s cross-source dedup ve
  //      [_fireThresholdAlarm]; ⛔ tenhle klíč ani jednu z těch cest NEČTE,
  //      ⛔ ani do nich nezapisuje. **Hypo alarm nemůže ztichnout kvůli
  //      cooldownu trendu — nemají spolu jediný společný klíč ani volání.**
  //   ⛔ **„⏬ rychlý pokles" (id 5) a „⏫ rychlý vzestup" (id 4)** — varování
  //      ⛔ nesmí čekat. Tahle funkce se z jejich větví ⛔ NEVOLÁ.
  //   ⛔ **rescue promptu** (id 21, vlastní 60min cooldown) a ⛔ predikce hypo.
  //
  // ⭐⭐ A proč to není jen slib: množiny podmínek jsou **DISJUNKTNÍ**.
  // `rapid_fall` platí právě když `trend < −práh`, `falling` právě když
  // `−práh ≤ trend < 0`. Když se pád zhorší, alarm **propadne do `rapid_fall`**,
  // který cooldown nemá ⇒ cinkne okamžitě. Cooldown tedy umí utlumit
  // **jen setrvalé mírné klesání/stoupání** — přesně to, co spamovalo.
  //
  // ## ⭐ MECHANISMUS JE TENTÝŽ, JAKÝ MAJÍ PRAHOVÉ ALARMY
  //
  // Razítko `epoch ms` v `SharedPreferences` + porovnání okna — doslova to,
  // co dělá [_fireThresholdAlarm] s `bgcgm_alarm_shown_<kind>_ts`
  // (jen s oknem 90 s místo 30 min). ⛔ Žádná druhá myšlenka, žádný timer,
  // ⛔ žádná paměťová proměnná.
  //
  // 🪤 ⛔ PROČ TO PŘESTO ⛔ NENÍ SPOLEČNÉ VOLÁNÍ s [_fireThresholdAlarm]:
  // prahová cesta se podle zadání majitele ⛔ nesmí změnit **ani o řádek**.
  // Kdyby hypo alarm volal tutéž funkci jako trend, budoucí úprava trendového
  // cooldownu by uměla utlumit hypoglykémii — a to je právě ta jediná věc,
  // která se tu stát ⛔ nesmí. ⭐ Sdílení kódu je levnější než chyba; ⛔ ne
  // ale na cestě, kde chyba znamená zmeškanou hypoglykémii.
  //
  // 🧱 Razítko žije v `SharedPreferences` ⇒ **přežije restart appky i zabití
  // procesu**. ⛔ Paměťová proměnná by se po restartu vynulovala a cooldown by
  // po každém probuzení služby začínal znovu od nuly — tedy by nefungoval
  // zrovna v situaci, kdy background isolát startuje dokola.
  //
  // ⚠️ Klíč je JEDEN per druh alarmu (⛔ ne per zdroj) — schválně, stejně jako
  // u [_fireThresholdAlarm]. Když „klesá" ohlásí Libre i Dexcom během chvíle,
  // je to **jedna informace**, ⛔ ne dvě. (U prahových je per-zdroj jen BRÁNA
  // [acceptAlarmReading] a edge-trigger baseline — ⛔ ne dedup cinknutí.)

  /// Jak dlouho po cinknutí „📉 klesá" / „📈 stoupá" smí být ticho.
  /// 🗣️ Majitel 22. 9. 2026: **30 minut**. 📊 Naměřeno: 66,6 → 27,0 notif/den.
  static const Duration _trendAlarmCooldown = Duration(minutes: 30);

  @visibleForTesting
  static const Duration trendAlarmCooldown = _trendAlarmCooldown;

  /// Razítko „kdy naposled cinkl TENHLE trendový alarm" (epoch ms).
  static const _prefKeyTrendShownPrefix = 'bgcgm_trend_shown_';

  @visibleForTesting
  static String trendCooldownKey(String kind) =>
      '$_prefKeyTrendShownPrefix${kind}_ts';

  /// `true` = smí cinknout (a razítko se rovnou posune), `false` = ⛔ ticho.
  ///
  /// ⚠️ Volá se **jako POSLEDNÍ podmínka** `if`u, aby se razítko posunulo
  /// výhradně tehdy, když by notifikace opravdu vyskočila. Kdyby se volala
  /// dřív, „umlčela" by sama sebe i v cyklech, kdy alarm vůbec neplatil.
  ///
  /// 🪤 Hodiny couvly (změna pásma / NTP)? Pak `nowMs < lastMs` a my
  /// **cinkneme** a razítko přepíšeme. ⭐ Fail-open: raději cinknutí navíc než
  /// ticho na hodiny dopředu.
  ///
  /// 🪤🪤 POMOCNÍK UMÍ OBĚ JMÉNA — ⛔ ALE VOLÁ HO JEN JEDNO MÍSTO.
  /// Od 22. 9. 2026 (rozhodnutí majitele po měření) se cooldown nasazuje
  /// **výhradně na „📈 stoupá" (id 6)**. Větev „📉 klesá" (id 7) ho ⛔ NEVOLÁ:
  /// cooldown na obojím srazil pokrytí hypoglykemií z 89,3 % na 78,4 %.
  /// `'falling'` tu zůstává proto, aby klíč i API zůstaly symetrické, ⛔ ne
  /// proto, že by se používalo. Hlídá to `cooldown_trendu_neumlci_hypo_test`.
  @visibleForTesting
  static Future<bool> trendAlarmCooldownElapsed(
    SharedPreferences prefs, {
    required String kind,
    DateTime? now,
  }) async {
    assert(
      kind == 'rising' || kind == 'falling',
      '⛔ Cooldown patří VÝHRADNĚ trendovým „klesá"/„stoupá" (id 6/7). '
      'rapid_fall/rapid_rise ani prahové alarmy ho mít NESMÍ.',
    );
    final key = trendCooldownKey(kind);
    final nowMs = (now ?? DateTime.now()).millisecondsSinceEpoch;
    final lastMs = prefs.getInt(key) ?? 0;
    if (lastMs > 0 &&
        nowMs >= lastMs &&
        nowMs - lastMs < _trendAlarmCooldown.inMilliseconds) {
      return false;
    }
    await prefs.setInt(key, nowMs);
    return true;
  }

  // ╔════════════════════════════════════════════════════════════════════════╗
  // ║  ⭐ U14 / E3 B (N1): OPAKOVÁNÍ alarmu NÍZKÉ glykémie à 15 min           ║
  // ║  🗣️ Majitel 18. 10. 2026: „E3 - B - tohle je jinak hodne otravne ->    ║
  // ║  navic jsme doplnkova apka ne hlavni apka senzoru".                    ║
  // ╚════════════════════════════════════════════════════════════════════════╝
  //
  // Dřív: prahový „⬇️ Nízká glykémie" cinkl JEDNOU na překročení (hrana N1).
  // Teď: dokud je hodnota POD prahem, cinkne TENTÝŽ alarm znovu nejdřív za
  // 15 min od posledního cinknutí. Razítko = `bgcgm_alarm_shown_low_ts`, které
  // [_fireThresholdAlarm] zapisuje při KAŽDÉM skutečném cinknutí (hrana i
  // opakování, oba isoláty) ⇒ žádný druhý klíč, přežije restart, popředí
  // i pozadí se chovají stejně (obě cesty volají [checkGlucoseAlarm]).
  // ⛔ Žádná nová „urgentní" úroveň, ⛔ vysoká glykémie se NEopakuje.

  static const Duration _lowAlarmRepeat = Duration(minutes: 15);

  @visibleForTesting
  static const Duration lowAlarmRepeatInterval = _lowAlarmRepeat;

  /// ⭐ 1.52.0 (N-4, Zkušebna 1.51.0; majitel 7. 12. 2026 „N4 -> udelejme“):
  /// služba kontroluje à ~5 min a kontrola přijde o pár set ms DŘÍV než za
  /// 15 min (14:59,56) ⇒ opakování se posunulo o celý cyklus (~20 min).
  /// Tolerance 30 s ⇒ opakování za 15 min, jak slibuje appka i web.
  /// ⛔ Práh, interval 15 min, stáří měření a ID kanálu beze změny.
  static const Duration _lowAlarmRepeatTolerance = Duration(seconds: 30);

  @visibleForTesting
  static const Duration lowAlarmRepeatTolerance = _lowAlarmRepeatTolerance;

  /// Razítko posledního cinknutí nízké glykémie (zapisuje [_fireThresholdAlarm]).
  @visibleForTesting
  static const String lowAlarmShownTsKey = 'bgcgm_alarm_shown_low_ts';

  /// Max. stáří měření, ze kterého se smí opakovat (auditor U14: jen ČERSTVÁ
  /// hodnota; stará / chybějící ⇒ ticho, to řeší „Ztráta signálu“).
  static const Duration _lowAlarmRepeatMaxAge = Duration(minutes: 15);

  /// ČISTÉ rozhodnutí: má se „⬇️ Nízká glykémie“ zopakovat?
  ///
  /// * chybí čas měření nebo je starší než 15 min (či z budoucnosti) ⇒ ne,
  /// * `prevValue == null` ⇒ ne (první čtení řeší větev A7),
  /// * `prevValue > práh` ⇒ ne (to je PŘEKROČENÍ — řeší ho hrana, okamžitě),
  /// * `value > práh` ⇒ ne (hodnota se vrátila — opakování končí; stejné
  ///   porovnání `<=` jako první alarm),
  /// * žádné předchozí cinknutí (`lastShownMs <= 0`) ⇒ ne (opakuje se jen
  ///   alarm, který zazněl),
  /// * razítko „z budoucnosti“ víc než 15 min (hodiny couvly) ⇒ ano
  ///   (fail-open, jinak by alarm mlčel neomezeně dlouho),
  /// * jinak ano, právě když od posledního cinknutí uběhlo ≥ 15 min − 30 s
  ///   (N-4, 1.52.0: tolerance na kontrolu, která přijde těsně před 15 min).
  @visibleForTesting
  static bool lowAlarmRepeatDue({
    required double? prevValue,
    required double value,
    required double lowThreshold,
    required int lastShownMs,
    required int nowMs,
    required int? readingMs,
  }) {
    if (readingMs == null) return false;
    if (readingMs > nowMs + 60 * 1000) return false;
    if (nowMs - readingMs > _lowAlarmRepeatMaxAge.inMilliseconds) return false;
    if (prevValue == null) return false;
    if (prevValue > lowThreshold) return false;
    if (value > lowThreshold) return false;
    if (lastShownMs <= 0) return false;
    final odstup = nowMs - lastShownMs;
    if (odstup < -_lowAlarmRepeat.inMilliseconds) return true;
    return odstup >=
        _lowAlarmRepeat.inMilliseconds - _lowAlarmRepeatTolerance.inMilliseconds;
  }

  /// Check alarm conditions from SharedPreferences.
  /// Called from both foreground and background.
  static Future<void> _checkAlarms() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      // ⭐ K-VLNA-4 / A3 (vlna 27. 10. 2026): klíč účtu na ZAČÁTKU vstupu
      // (60s časovač i WorkManager). `null` = stav 1.36 ⇒ jako dnes.
      final ucetNaZacatku = ServerConfig.klicUctuIzolatu(prefs);
      final lastTsMs = prefs.getInt(_prefKeyLastReadingTimestamp) ?? 0;
      final lastTs = DateTime.fromMillisecondsSinceEpoch(lastTsMs);

      // Check signal loss (default >15 min without data)
      // AUDIT-FIX 2026-06 #4: kanonický klíč + konfigurovatelný interval
      // (notif_signal_loss_minutes z notifications_page byl dříve ignorován).
      final signalLossEnabled =
          prefs.getBool(PrefKeys.notifSignalLossEnabled) ??
              prefs.getBool(_prefKeySignalLossEnabled) ??
              true;
      final signalLossMinutes =
          prefs.getInt(PrefKeys.notifSignalLossMinutes) ??
              PrefKeys.defaultSignalLossMinutes;
      final now = DateTime.now();
      final minutesAgo = lastTs.isAfter(now)
          ? signalLossMinutes + 1
          : now.difference(lastTs).inMinutes;
      final nowMs = DateTime.now().millisecondsSinceEpoch;
      if (signalLossEnabled && minutesAgo > signalLossMinutes && lastTsMs > 0) {
        // T1.4 (baterie): signal-loss NEspamovat každou minutu. Zobraz při ztrátě
        // a pak připomeň nejdřív po 30 min (dřív se re-showoval à 60 s; cooldown
        // byl jen na serverovém logu). Marker se resetuje v else, jakmile data
        // zas jdou → příští ztráta cinkne hned.
        final lastShown = prefs.getInt('bg_signal_loss_shown_ts') ?? 0;
        if (nowMs - lastShown >= 30 * 60 * 1000) {
          // ⭐ A3: účet / server se mezitím změnil ⇒ ⛔ alarm podle času
          // měření předchozího účtu, ⛔ zápis. (Rozhodnutí výš beze změny.)
          try {
            await prefs.reload();
          } catch (_) {}
          if (ucetSeBehemVstupuZmenil(
            naZacatku: ucetNaZacatku,
            ted: ServerConfig.klicUctuIzolatu(prefs),
          )) {
            debugPrint('[BackgroundCGM] A3: ucet se zmenil -> bez alarmu');
            return;
          }
          await prefs.setInt('bg_signal_loss_shown_ts', nowMs);
          await _showNotification(
            id: 3,
            channelId: _signalLostChannelId,
            title: '📡 Ztráta signálu CGM', // TODO l10n
            body: 'Poslední data: před $minutesAgo min',
          );
          unawaited(
            _logNotification('signal_loss', extra: {'minutes_ago': minutesAgo}),
          );
        }
      } else {
        // Data zas čerstvá (nebo signal-loss vypnutý) → vynuluj marker, ať příští
        // ztráta cinkne okamžitě.
        if ((prefs.getInt('bg_signal_loss_shown_ts') ?? 0) != 0) {
          await prefs.setInt('bg_signal_loss_shown_ts', 0);
        }
      }

      // 🔌 SYAI (vlna Syai, fáze 2): nové měření ve frontě Syai ⇒ cyklus HNED
      // (alarm do ~60 s od broadcastu, ⛔ čekat na 5min časovač). Levná
      // kontrola `stat` souboru; vlastní try/catch. Souběh s jiným během
      // hlídá lease v `_bgSyncCGM`, účet hlídá `_bgSyncCGM` sám (A3).
      // ⭐ ZK-2: změna se potvrdí jako „viděná" AŽ po proběhlém cyklu;
      // přeskočený běh (lease) ⇒ zkusí se příští tik (⛔ čekat na 5 min).
      try {
        await SyaiHlidacFronty.tik(
          prefs: prefs,
          cyklus: _bgSyncCGMZPodnetuSyai,
        );
      } catch (e) {
        debugPrint('[BackgroundCGM] Syai krok: $e');
      }
    } catch (e) {
      debugPrint('[BackgroundCGM] Alarm check error: $e');
    }
  }

  /// Send glucose alarm notification (call from foreground service).
  /// [trendMmolPerMin] = rate of change in mmol/L per minute (optional).
  ///
  /// AUDIT-FIX 2026-06 #4: TOTO JE JEDINÝ produkční evaluátor prahů.
  /// Čte výhradně kanonické PrefKeys.notif* klíče (legacy bgcgm_* jen jako
  /// read-fallback). Prahy nastavené wizardem i stránkou Notifikace se sem
  /// propisují přes UserSettingsService — viz pref_keys.dart (mapování).
  ///
  /// [readingTimestamp] = čas MĚŘENÍ vyhodnocovaného čtení (NE čas pollu).
  ///
  /// ╔══════════════════════════════════════════════════════════════════════╗
  /// ║  🔁 K2-1 / K3-1 (25. 9. 2026): PRIORITNÍ SENZOR PLATÍ I PRO ALARMY.  ║
  /// ║                                                                      ║
  /// ║  Majitel: „pokud mám data ze dvou CGM → beru ten s prioritou na     ║
  /// ║  všechno včetně alarmů". Pozadí proto volá tuhle funkci jen pro      ║
  /// ║  zdroj z `CgmSourceSelector.selectForAlarm` (= výběr obrazovky).     ║
  /// ║  ⚠️ Vědomý důsledek (DK2): prioritní Dexcom 5,5 + Libre 3,2 ⇒ alarm  ║
  /// ║  nepřijde. Prioritní mlčí > 15 min ⇒ alarmuje se podle druhého.      ║
  /// ║  Tahle funkce sama preferenci NEČTE — brána per zdroj a max-age      ║
  /// ║  brána zůstávají beze změny.                                         ║
  /// ╚══════════════════════════════════════════════════════════════════════╝
  ///
  /// [sourceId] = ID zdroje z `CgmSourceRegistry.catalog`, který tohle čtení
  /// přinesl (`'libre_linkup'` / `'dexcom_share'`). Určuje, do KTERÉ brány se
  /// razítko zapíše.
  ///
  /// NEWER-WINS brána i edge-trigger baseline jsou od 2026-08-25 **PER ZDROJ**.
  /// PROČ: dřív byl jeden společný klíč. Libre chodí ~1×/min, Dexcom ~1×/5 min,
  /// takže Dexcom měření mělo skoro vždy STARŠÍ razítko než poslední Libre →
  /// brána ho zahodila hned na začátku a **Dexcom alarmy prakticky nikdy
  /// nevyhodnotil**. Hypoglykémie viditelná jen na Dexcomu tiše propadla; to je
  /// přesně ta zmeškaná noční hypo, kvůli které tenhle mechanismus existuje.
  /// Per-zdroj brána původní účel (nezpracovávat opakovaně TOTÉŽ měření) plní
  /// dál, jen se nepletou dva různé senzory dohromady.
  ///
  /// [sourceId] == null (mock / starší volající) = jedna sdílená brána pod
  /// klíčem `_legacy` → chování jako dřív, nikdy ne hůř.
  ///
  /// Null [readingTimestamp] (mock-only volání) může vyhodnotit práh, ale NESMÍ
  /// obnovit čas pro signal-loss; ten se vždy odvozuje výhradně z času měření.
  static Future<void> checkGlucoseAlarm(
    double value, {
    double? trendMmolPerMin,
    DateTime? readingTimestamp,
    String? sourceId,
  }) async {
    final prefs = await SharedPreferences.getInstance();

    // B1 fix (2026-07): HEARTBEAT background monitoringu. checkGlucoseAlarm vola
    // JAK foreground poll (LibreLinkUpService._pollAndSave / DexcomShareService,
    // bezi v HLAVNIM isolate, kdyz je appka otevrena), TAK background isolate
    // (_bgSyncCGM). Health klice bg_last_* zapisoval DRIV jen background isolate;
    // settings_page (bg health widget, O-04) je cte v HLAVNIM isolate a pres
    // SharedPreferences.reload() ne vzdy uvidi zapis z jineho isolatu -> i kdyz
    // data realne tecou pres foreground poll, widget vecne ukazoval
    // "monitorovani bezi, cekam na prvni data". Zapis TADY bezi v tomtez isolate,
    // ktery checkGlucoseAlarm zavolal: pri foreground pollu ho zapise HLAVNI
    // isolate a settings_page ho okamzite uvidi (zadna cross-isolate zavislost).
    // V background isolate je to neskodny duplicitni zapis vedle
    // _bgRecordCgmSuccess. Zapisujeme PRED newer-wins early-returnem: i opakovane
    // /stejne cteni znamena, ze jsme se zdrojem CGM uspesne mluvili -> monitoring
    // zije. Jen heartbeat (attempt+success), NEprepisuje bg_last_reading_source.
    //
    // AUD8-005 (2026-07-31): tenhle zápis byl HLAVNÍ zdroj lži „Poslední CGM:
    // právě teď". Volalo ho i POPŘEDÍ a odvozoval se z ÚSPĚCHU requestu, ne
    // z toho, že dorazilo NOVÉ měření. Nově se rozpadá na dvě různé věci:
    //   1) značka „cyklus doběhl" — PER CESTĚ (fg / fgs / wm),
    //   2) heartbeat „poslední CGM" — VÝHRADNĚ z času měření (monotónní).
    final nowIso = DateTime.now().toUtc().toIso8601String();
    await prefs.setString(_prefKeyBgLastAttempt, nowIso);
    await prefs.setString(_prefKeyBgLastSuccess, nowIso); // legacy/diagnostika
    await prefs.setString(_cycleKeyForPath(), nowIso);
    await _recordMeasurementHeartbeat(prefs, readingTimestamp);

    // NEWER-WINS PER ZDROJ (2026-08-25; do 2026-08 sdílená brána — viz doc
    // komentář funkce, tohle byla ta zmeškaná hypoglykémie).
    //
    // Původní účel zůstává: nezpracovávat opakovaně TOTÉŽ měření a nenechat
    // opožděné čtení pokazit edge-trigger baseline. Nově je ale brána vedená
    // ZVLÁŠŤ pro každý zdroj, takže pomalejší senzor (Dexcom) není umlčen tím,
    // že rychlejší (Libre) mezitím poslal novější bod.
    //
    // GB-009: projde výhradně NOVĚJŠÍ čas měření TOHOTO zdroje. Starší i rovný
    // timestamp je opakovaný bod; budoucí čas je neplatný.
    if (readingTimestamp != null) {
      if (!await acceptAlarmReading(
        prefs,
        sourceId: sourceId,
        readingTimestamp: readingTimestamp,
      )) {
        return;
      }

      // AUD8-M2-001 (pacientská bezpečnost): max-age gate. NEvyhodnocuj práh na
      // ZASTARALÉM čtení (senzor zamrzl / vypršel). Když je nejnovější čtení starší
      // než signal-loss práh, terapeuticky ho nehodnotíme — o „staré hypo" pod
      // starým bodem informuje signal-loss (_checkAlarms), ne falešný prahový alarm
      // na neaktuální hodnotě. lastReadingTimestamp jsme výše aktualizovali → signal
      // -loss uvidí správné stáří a cinkne.
      final slMinGate = prefs.getInt(PrefKeys.notifSignalLossMinutes) ??
          PrefKeys.defaultSignalLossMinutes;
      if (DateTime.now().difference(readingTimestamp).inMinutes > slMinGate) {
        return;
      }
    }

    final highThreshold = prefs.getDouble(PrefKeys.notifHighThreshold) ??
        prefs.getDouble(_prefKeyHighThreshold) ??
        PrefKeys.defaultHighThreshold;
    final lowThreshold = prefs.getDouble(PrefKeys.notifLowThreshold) ??
        prefs.getDouble(_prefKeyLowThreshold) ??
        PrefKeys.defaultLowThreshold;
    // AUDIT-FIX 2026-06 #4: respektovat enable přepínače z notifications_page
    // (dříve se ukládaly, ale produkční cesta je nikdy nečetla).
    final highEnabled = prefs.getBool(PrefKeys.notifHighEnabled) ?? true;
    final lowEnabled = prefs.getBool(PrefKeys.notifLowEnabled) ?? true;

    // N1 (2026-06-18): EDGE-TRIGGERED prahy — notifikace JEN při PŘEKROČENÍ
    // prahu, ne každý cyklus (dřív se opakovala a překrývala s trendovou).
    // Nahoru: prev < high && now >= high. Dolů: prev > low && now <= low.
    //
    // 2026-08-25: baseline je PER ZDROJ. Se sdíleným klíčem si dva senzory
    // baseline navzájem přepisovaly (Libre 5,0 → Dexcom 3,2 → Libre 5,0 …),
    // takže hrana buď zmizela, nebo cinkala pořád dokola. Každý senzor má teď
    // vlastní historii a svoji hranu si hlídá sám. Starý sdílený klíč slouží
    // jako jednorázový SEED, aby po aktualizaci appky neproběhla u obou zdrojů
    // falešná „první hodnota mimo pásmo" (viz A7 níž).
    final prevKey = '${PrefKeys.cgmAlarmPrevValuePrefix}${sourceId ?? '_legacy'}';
    final prevValue =
        prefs.getDouble(prevKey) ?? prefs.getDouble(_prefKeyPrevAlarmValue);

    // A7 (audit 2026-07): PRVNÍ vyhodnocení po instalaci / clear prefs má
    // prevValue == null. Dřív jsme jen uložili hodnotu → když bylo PRVNÍ čtení
    // už NAD high nebo POD low prahem (např. stabilní hyperglykemie), žádný
    // alarm se nespustil až do dalšího skutečného překročení. Teď: při prvním
    // čtení mimo pásmo cinkneme JEDNOU (níž se uloží value → edge-trigger
    // převezme a už znovu necinká, takže to nespamuje). Hypo <3.9 řeší navíc
    // rescue prompt níž (vlastní 60min cooldown) — stejně jako u běžného
    // překročení.
    if (prevValue == null) {
      if (highEnabled && value >= highThreshold) {
        await _fireThresholdAlarm(
          prefs, isLow: false, value: value, threshold: highThreshold,
          sourceId: sourceId,
        );
      }
      if (lowEnabled && value <= lowThreshold) {
        await _fireThresholdAlarm(
          prefs, isLow: true, value: value, threshold: lowThreshold,
          sourceId: sourceId,
        );
      }
    }
    if (highEnabled &&
        prevValue != null &&
        prevValue < highThreshold &&
        value >= highThreshold) {
      await _fireThresholdAlarm(
        prefs, isLow: false, value: value, threshold: highThreshold,
        sourceId: sourceId,
      );
    }
    if (lowEnabled &&
        prevValue != null &&
        prevValue > lowThreshold &&
        value <= lowThreshold) {
      await _fireThresholdAlarm(
        prefs, isLow: true, value: value, threshold: lowThreshold,
        sourceId: sourceId,
      );
    }
    // ⭐ U14 / E3 B (N1, majitel 18. 10. 2026): hodnota ZŮSTÁVÁ pod prahem ⇒
    // TENTÝŽ alarm „⬇️ Nízká glykémie" (id 2, stejný kanál vč. Nerušit,
    // stejná kategorie, aktuální hodnota v textu) znovu à 15 min. Hrana výš
    // (první překročení) zůstává beze změny; tohle je jen DALŠÍ větev pro
    // „pořád nízko". ⛔ Vysoká glykémie, trendy, predikce ani výzva k léčbě
    // se neopakují. 90s cross-source dedup v [_fireThresholdAlarm] platí dál.
    // ⚠️ Razítko se čte až PO `reload()`: FGS (60 s), WorkManager i popředí
    // sdílí JEDEN klíč ⇒ nejvýš 1 opakování za 15 min napříč isoláty.
    if (lowEnabled && readingTimestamp != null && value <= lowThreshold) {
      await prefs.reload();
    }
    if (lowEnabled &&
        lowAlarmRepeatDue(
          prevValue: prevValue,
          value: value,
          lowThreshold: lowThreshold,
          lastShownMs: prefs.getInt(lowAlarmShownTsKey) ?? 0,
          nowMs: DateTime.now().millisecondsSinceEpoch,
          readingMs: readingTimestamp?.millisecondsSinceEpoch,
        )) {
      await _fireThresholdAlarm(
        prefs, isLow: true, value: value, threshold: lowThreshold,
        sourceId: sourceId,
      );
    }
    // Zapamatuj aktuální hodnotu pro příští edge-detekci — PER ZDROJ (+ sdílený
    // klíč kvůli zpětné kompatibilitě a diagnostice).
    await prefs.setDouble(prevKey, value);
    await prefs.setDouble(_prefKeyPrevAlarmValue, value);

    // M193: Rescue prompt — při hypo < 3.9 nabídni záznam léčby (cooldown 60 min)
    if (value < 3.9) {
      final lastPromptTs = prefs.getInt(_prefKeyLastRescuePrompt) ?? 0;
      final now = DateTime.now().millisecondsSinceEpoch;
      const cooldownMs = 60 * 60 * 1000; // 60 minut
      if (now - lastPromptTs >= cooldownMs) {
        // U14 / E1 (vykání) + E2 (čárka): jen text.
        final text = TextyAlarmu.zachrannaVyzva(value: value);
        await _showNotification(
          id: 21,
          channelId: _rescuePromptChannelId,
          title: text.title,
          body: text.body,
        );
        await prefs.setInt(_prefKeyLastRescuePrompt, now);
        // N5/F2: rescue prompt = hypo notifikace (cooldown 60 min → 1× log).
        unawaited(_logNotification('hypo', cgm: value, threshold: 3.9));
      }
    }

    // M131: Trend-based notifications (rate of change)
    if (trendMmolPerMin != null) {
      final risingEnabled =
          prefs.getBool(PrefKeys.notifRisingEnabled) ?? true;
      final fallingEnabled =
          prefs.getBool(PrefKeys.notifFallingEnabled) ?? true;
      final rapidRiseEnabled =
          prefs.getBool(PrefKeys.notifRapidRiseEnabled) ?? true;
      final rapidFallEnabled =
          prefs.getBool(PrefKeys.notifRapidFallEnabled) ?? true;

      // AUDIT-FIX 2026-06 #4: sjednocené defaulty z PrefKeys (dříve zde byly
      // odlišné defaulty 8.0/4.0 než ve wizardu 6.5/4.5).
      // Rapid rise threshold is in mmol/L per minute
      final rapidRiseThreshold =
          prefs.getDouble(PrefKeys.notifRapidRiseThreshold) ??
              PrefKeys.defaultRapidRiseThreshold;
      // Rapid fall threshold is in mmol/L per minute
      final rapidFallThreshold =
          prefs.getDouble(PrefKeys.notifRapidFallThreshold) ??
              PrefKeys.defaultRapidFallThreshold;

      // Rising threshold is absolute glucose (mmol/L) — check if
      // current value exceeds it AND trend is positive
      final risingThreshold =
          prefs.getDouble(PrefKeys.notifRisingThreshold) ??
              PrefKeys.defaultRisingThreshold;
      // Falling threshold is absolute glucose (mmol/L) — check if
      // current value is below it AND trend is negative
      final fallingThreshold =
          prefs.getDouble(PrefKeys.notifFallingThreshold) ??
              PrefKeys.defaultFallingThreshold;

      debugPrint('[BackgroundCGM] TREND CHECK: trend=$trendMmolPerMin, '
          'rapidRise=$rapidRiseThreshold, rapidFall=$rapidFallThreshold');

      // Rapid rise: trend > +rapidRiseThreshold (higher priority)
      if (rapidRiseEnabled && trendMmolPerMin > rapidRiseThreshold) {
        // U14 / E2: jen text (desetinná čárka). TODO l10n
        final text = TextyAlarmu.rychlyVzestup(
          value: value,
          trend: trendMmolPerMin,
        );
        await _showNotification(
          id: 4,
          channelId: _alarmHighChannelId,
          title: text.title,
          body: text.body,
        );
        // N5/F2: zaloguj trendovou notifikaci.
        unawaited(_logNotification('rapid_rise',
            cgm: value, trend: trendMmolPerMin, threshold: rapidRiseThreshold,),);
      }
      // Rapid fall: trend < -rapidFallThreshold (higher priority)
      else if (rapidFallEnabled && trendMmolPerMin < -rapidFallThreshold) {
        // U14 / E2: jen text (desetinná čárka). TODO l10n
        final text = TextyAlarmu.rychlyPokles(
          value: value,
          trend: trendMmolPerMin,
        );
        await _showNotification(
          id: 5,
          channelId: _alarmLowChannelId,
          title: text.title,
          body: text.body,
        );
        // N5/F2: zaloguj trendovou notifikaci.
        unawaited(_logNotification('rapid_fall',
            cgm: value, trend: trendMmolPerMin, threshold: rapidFallThreshold,),);
      }
      // BUG-009 fix: Rising/falling checks INDEPENDENT (not else-if with rapid)
      // Rising: value > risingThreshold AND positive trend
      if (risingEnabled &&
          value > risingThreshold &&
          trendMmolPerMin > 0 &&
          trendMmolPerMin <= rapidRiseThreshold &&
          // ⭐ COOLDOWN 30 min (majitel 22. 9. 2026) — ZÁMĚRNĚ jako POSLEDNÍ
          //   podmínka: razítko se smí posunout jen když by to cinklo.
          //   ⛔ Pro id 4/5 (rychlý vzestup/pokles) tahle řádka ⛔ NENÍ a
          //   ⛔ nikdy být nesmí — varování nesmí čekat.
          await trendAlarmCooldownElapsed(prefs, kind: 'rising')) {
        await _showNotification(
          id: 6,
          channelId: _alarmHighChannelId,
          // ⭐ U14 / E2 A (B13): „📈 Glykémie nad 6,5 a stoupá“ + „7,8 mmol/L“.
          // ⚠️ Text se skládá AŽ tady (ne v proměnné nad voláním): gate
          // cooldownu musí zůstat hned před `_showNotification` (test).
          title: TextyAlarmu.stoupa(value: value, threshold: risingThreshold)
              .title,
          body: TextyAlarmu.stoupa(value: value, threshold: risingThreshold)
              .body,
        );
        // N5/F2: zaloguj trendovou notifikaci.
        unawaited(_logNotification('rising',
            cgm: value, trend: trendMmolPerMin, threshold: risingThreshold,),);
      }
      // Falling: value < fallingThreshold AND negative trend
      if (fallingEnabled &&
          value < fallingThreshold &&
          trendMmolPerMin < 0 &&
          trendMmolPerMin >= -rapidFallThreshold) {
        // 🔴🔴 COOLDOWN ZDE ZÁMĚRNĚ **NENÍ** — rozhodnutí majitele
        //   22. 9. 2026, a ⛔ není to opomenutí.
        //
        //   📊 Nejdřív tu cooldown byl na obou trendech — až měření
        //   na **118 280 skutečných Libre bodech** (106 dní) ukázalo cenu:
        //     • s cooldownem na obojím  → 27,0 notifikací/den,
        //       ale pokrytí hypo **78,4 %** (⇒ **44 ze 403 hypoglykemií**
        //       přišlo o předběžné varování)
        //     • cooldown JEN na „stoupá"    → 38,8/den při pokrytí **89,3 %**
        //
        //   ⭐⭐ **Stoupající glykémie hypoglykémii ⛔ NEPŘEDCHÁZÍ** — utlumit
        //   ji tedy nic nestojí. **Klesání je to jediné, co před hypem
        //   varuje dopředu** ⇒ tady se ⛔ NETLUMÍ.
        //   🪤 *Úspora cinkání, která se platí zmeškaným varováním,
        //   ⛔ není úspora.*
        //   📌 Změřeno: `scripts/diagnostika/simulace_trendovych_alarmu.py`
        //   `--cooldown-min 30 --cooldown-kinds rising`
        // ⭐ U14 / E2 A (B13): „📉 Glykémie pod 4,5 a klesá“ + „4,2 mmol/L“.
        final text = TextyAlarmu.klesa(
          value: value,
          threshold: fallingThreshold,
        );
        await _showNotification(
          id: 7,
          channelId: _alarmLowChannelId,
          title: text.title,
          body: text.body,
        );
        // N5/F2: zaloguj trendovou notifikaci.
        unawaited(_logNotification('falling',
            cgm: value, trend: trendMmolPerMin, threshold: fallingThreshold,),);
      }
    }

    // FB-F5 (2026-07): ČASNÝ jemný heads-up v personalizovaném rizikovém okně.
    // ⚕️ NEMĚNÍ prahy ani dávku — jen PŘIDÁ dřívější kontextové upozornění,
    // když jsi v rizikové hodině (cache z /alerts/proactive) A glykémie klesá
    // směrem k hypo, ale ještě je NAD falling prahem (tj. dřív než běžný
    // falling alarm). Edge-triggered: cooldown 30 min. Master přepínač.
    if ((prefs.getBool(_prefKeyProactiveEnabled) ?? true) &&
        trendMmolPerMin != null &&
        trendMmolPerMin < -0.02) {
      final riskyRaw = prefs.getString(_prefKeyRiskyHours);
      if (riskyRaw != null && riskyRaw.isNotEmpty) {
        final riskyHours = riskyRaw
            .split(',')
            .map((s) => int.tryParse(s.trim()))
            .whereType<int>()
            .toSet();
        final nowHour = DateTime.now().hour; // lokální = pražská (uživatel v CZ)
        // Práh „klesání" (default 4.5). Okno F5 je (falling, falling+1,5],
        // tj. ještě NAD běžným falling alarmem → dřívější heads-up.
        final fallingThr = prefs.getDouble(PrefKeys.notifFallingThreshold) ??
            PrefKeys.defaultFallingThreshold;
        if (riskyHours.contains(nowHour) &&
            value > fallingThr &&
            value <= fallingThr + 1.5) {
          final nowMs = DateTime.now().millisecondsSinceEpoch;
          final lastF5 = prefs.getInt(_prefKeyLastF5Nudge) ?? 0;
          if (nowMs - lastF5 >= 30 * 60 * 1000) {
            // ⭐ U15 / K-U14-2: text s čárkou z `texty_alarmu.dart`;
            // ⛔ ID, kanál, podmínky a cooldown beze změny.
            final t = TextyAlarmu.rizikoveOkno(value: value);
            await _showNotification(
              id: 33,
              channelId: _proactiveHypoWindowChannelId,
              title: t.title,
              body: t.body,
            );
            await prefs.setInt(_prefKeyLastF5Nudge, nowMs);
            unawaited(_logNotification('f5_risky_hour',
                cgm: value, trend: trendMmolPerMin,),);
          }
        }
      }
    }
  }

  @visibleForTesting
  static bool isNewReadingTimestamp(
    DateTime candidate, {
    required int lastAcceptedMs,
    DateTime? now,
  }) {
    final current = now ?? DateTime.now();
    final candidateMs = candidate.millisecondsSinceEpoch;
    return !candidate.isAfter(current) && candidateMs > lastAcceptedMs;
  }

  /// N7 (2026-06-18): denní připomínka dávky inzulínu z background loopu.
  /// Robustní náhrada za zonedSchedule (Samsung/Android 16 ho zabíjí). Cinkne
  /// jednou denně po nastaveném čase; flag last_fired_date brání duplicitě.
  /// Respektuje i „Odložit" (snooze timestamp z InsulinDoseReminderService).
  ///
  /// P-04 (2026-07, timezone audit): `DateTime.now()` níže je lokální čas
  /// ZAŘÍZENÍ (aktuální OS zóna) — ŽÁDNÉ hardcoded Europe/Prague tu není.
  /// Je to tatáž zóna, kterou appka posílá do profilu na server
  /// (main._syncTimezoneToProfile), takže „den"/„8:00" připomínky sedí s
  /// per-user zónou backendu. Při cestování se připomínka řídí aktuální OS
  /// zónou telefonu, což je pro „ranní dávku" žádoucí — záměrně BEZE ZMĚNY.
  /// 2026-07-29: notifikace „CGM zdroj odpojen". Řeší TICHÝ stav, kdy telefonní
  /// (živá) cesta k senzoru je mrtvá — např. Dexcom odhlášen po přenosu na nový
  /// telefon (secure storage se NEPŘENÁŠÍ: Keystore je per-zařízení +
  /// `data_extraction_rules.xml` vylučuje sharedpref z backup/device-transfer),
  /// nebo po resetu úložiště. Data přitom dál vozí SERVER, takže „stará data"
  /// varování se nespustí a uživatel o ztrátě real-time cesty nevěděl.
  /// Edge-trigger + 12h cooldown (nespamovat každých 5 min). Nikdy nehází.
  static Future<void> _checkCgmSourceDisconnected(
    SharedPreferences prefs,
  ) async {
    // Příznaky zapisuje main.dart (reset úložiště) a injection.dart (selhaný
    // auto-login) — SharedPreferences, protože přežijí i vyprázdnění secure storage.
    final resetAt = prefs.getInt(PrefKeys.secureStorageResetAt);
    final loginFailedAt = prefs.getInt(PrefKeys.dexcomLoginFailedAt);
    // 2026-07-30 OPRAVA (smoke test majitele): obě podmínky výše jsou příznaky
    // SELHÁNÍ — nastaví se jen když přihlášení EXISTOVALO a rozbilo se.
    // Při čerstvé instalaci / novém telefonu žádné creds nejsou → auto-login se
    // ani nezkusí (`if (dexcomConnected)` v injection.dart) → příznak nikdy
    // nevznikne → notifikace ANI banner se NIKDY neobjevily, přesně v tom
    // stavu, kde jsou nejpotřebnější. Třetí (pozitivní) příznak píše popředí.
    final noLiveSourceAt = prefs.getInt(PrefKeys.cgmNoLiveSourceAt);
    // ⭐ AUTH-NIGHT (2026-08-30): ČTVRTÝ příznak — background smyčka nemá
    // použitelný backend token. Pro uživatele bez Libre creds (jen Dexcom)
    // je `GET /glucose/readings/` JEDINÝM zdrojem nočních alarmů, takže tenhle
    // stav znamená „alarmy se nevyhodnocují" úplně stejně jako odpojený senzor
    // — jen ho žádná z existujících tří podmínek nezachytila. Píše ho
    // `_bgSyncCGM` (od Z5 28. 10. 2026 už v TOMTO cyklu — kontrola běží až
    // za krokem tokenu a Syai), takže se to projeví do ~5 minut.
    final tokenUnavailableAt =
        prefs.getInt(PrefKeys.bgBackendTokenUnavailableAt);
    final oznamenoAt = prefs.getInt(PrefKeys.cgmSourceDisconnectedNotifiedAt);
    final nowMs = DateTime.now().millisecondsSinceEpoch;
    final jinyPriznak = resetAt != null ||
        loginFailedAt != null ||
        tokenUnavailableAt != null;
    final nejakyPriznak = jinyPriznak || noLiveSourceAt != null;
    // 🔌 R-1 (29. 10. 2026): hystereze — od kdy je cesta bez příznaku.
    // Příznak (i čerstvý) souvislou „živost" přeruší.
    int? ziveOd = prefs.getInt(PrefKeys.cgmId41ZiveOd);
    if (nejakyPriznak) {
      if (ziveOd != null) {
        await prefs.remove(PrefKeys.cgmId41ZiveOd);
        ziveOd = null;
      }
    } else if (oznamenoAt != null && ziveOd == null) {
      ziveOd = nowMs;
      await prefs.setInt(PrefKeys.cgmId41ZiveOd, nowMs);
    }
    final krok = id41Krok(
      jinyPriznak: jinyPriznak,
      bezZivehoZdrojeOdMs: noLiveSourceAt,
      oznamenoAtMs: oznamenoAt,
      ziveOdMs: ziveOd,
      nowMs: nowMs,
    );
    if (!nejakyPriznak) {
      if (oznamenoAt == null) {
        // Nic neoznámeno, nic nevisí.
        await prefs.remove(PrefKeys.cgmId41ZiveOd);
        return;
      }
      if (krok != Id41Krok.zrusit) {
        // R-1: zdroj žije teprve chvíli ⇒ id 41 i cooldown nechat (⛔
        // blikání). Zruší se, až je živý ≥ [kId41Hystereze].
        return;
      }
      // Vše OK souvisle ≥ 10 min → zahoď cooldown, ať příští odpojení
      // cinkne hned.
      await prefs.remove(PrefKeys.cgmSourceDisconnectedNotifiedAt);
      await prefs.remove(PrefKeys.cgmId41ZiveOd);
      // 🔌 Z5 (28. 10. 2026): zdroj zase dodává ⇒ dřív zobrazená id 41
      // ⛔ nesmí viset. Jen zrušení TÉTO notifikace (alarmy id 2/3 ne).
      try {
        await _notifications.cancel(41);
      } catch (e) {
        debugPrint('[BGS] cancel id 41: $e');
      }
      return;
    }
    if (krok != Id41Krok.zobrazit) return;

    final notice = cgmDisconnectNotice(
      resetAt: resetAt,
      loginFailedAt: loginFailedAt,
      tokenUnavailableAt: tokenUnavailableAt,
      tokenFaultCode: prefs.getString(PrefKeys.bgBackendTokenFaultCode),
      // U12 / B2: čas MĚŘENÍ poslední hodnoty, která šla do alarmů.
      posledniMereniMs: prefs.getInt(_prefKeyLastReadingTimestamp),
      syaiStav: _syaiStavNehazi(prefs),
      // 🌐 Z6: jazyk aplikace (zrcadlo v prefs), jinak čeština; nikdy nehází.
      l10n: await l10nProNotifikace(prefs: prefs),
    );
    await _showNotification(
      id: 41,
      channelId: _signalLostChannelId,
      title: notice.title,
      body: notice.body,
    );
    await prefs.setInt(PrefKeys.cgmSourceDisconnectedNotifiedAt, nowMs);
  }

  /// ZK-3: stav Syai pro text notifikace id 41; chyba ⇒ `null` (text beze
  /// změny). ⛔ Nemění kanál, prioritu ani podmínku zobrazení.
  static SyaiStavPripojeni? _syaiStavNehazi(SharedPreferences prefs) {
    try {
      return SyaiNastaveni.stav(prefs, DateTime.now());
    } catch (_) {
      return null;
    }
  }

  /// 🔌 Z5 (Zkušebna, 28. 10. 2026): co udělat s notifikací id 41 v tomto
  /// cyklu. Čistá funkce (testovatelná bez pluginu):
  ///   * žádný příznak + id 41 byla oznámena ⇒ [Id41Krok.zrusit] (zdroj zase
  ///     dodává ⇒ ⛔ nechat viset),
  ///   * žádný příznak, nic oznámeno ⇒ [Id41Krok.nic],
  ///   * příznak + 12h cooldown běží ⇒ [Id41Krok.nic],
  ///   * příznak po cooldownu ⇒ [Id41Krok.zobrazit].
  ///
  /// 🔌 R-1 (29. 10. 2026) hystereze (dřív id 41 „blikala" u Syai, které
  /// dorazilo jednou o pár minut později — příznak „žádný živý zdroj" se
  /// zapisuje i maže každý cyklus):
  ///   * příznak „žádný živý zdroj" ([bezZivehoZdrojeOdMs]) se počítá, až
  ///     trvá ≥ [kId41Hystereze]; ostatní příznaky ([jinyPriznak] — reset
  ///     úložiště, přihlášení Dexcomu, token) hned jako dřív;
  ///   * zrušit až po ≥ [kId41Hystereze] souvisle bez příznaku
  ///     ([ziveOdMs]); dřív ⇒ [Id41Krok.nic] (notifikace i cooldown zůstanou).
  /// ⛔ Podmínky příznaků, text, kanál i id beze změny.
  @visibleForTesting
  static Id41Krok id41Krok({
    required bool jinyPriznak,
    required int? bezZivehoZdrojeOdMs,
    required int? oznamenoAtMs,
    required int? ziveOdMs,
    required int nowMs,
  }) {
    final hysterezeMs = kId41Hystereze.inMilliseconds;
    final nejakyPriznak = jinyPriznak || bezZivehoZdrojeOdMs != null;
    if (!nejakyPriznak) {
      if (oznamenoAtMs == null) return Id41Krok.nic;
      if (ziveOdMs == null || nowMs - ziveOdMs < hysterezeMs) {
        return Id41Krok.nic;
      }
      return Id41Krok.zrusit;
    }
    final priznakPlati = jinyPriznak ||
        nowMs - bezZivehoZdrojeOdMs! >= hysterezeMs;
    if (!priznakPlati) return Id41Krok.nic;
    const cooldownMs = 12 * 60 * 60 * 1000; // 12 h
    if (nowMs - (oznamenoAtMs ?? 0) < cooldownMs) return Id41Krok.nic;
    return Id41Krok.zobrazit;
  }

  /// 🔌 R-1 (29. 10. 2026): jak dlouho musí stav trvat, než id 41 přijde
  /// (příznak „žádný živý zdroj") nebo zmizí (zdroj zase živý).
  static const Duration kId41Hystereze = Duration(minutes: 10);

  /// Text notifikace „něco na cestě k alarmům je rozbité" (id 41).
  ///
  /// Vytaženo do ČISTÉ funkce (2026-08-30), aby šlo otestovat, že se žádný ze
  /// stavů neztratí — texty jsou tady jediná informace, kterou uživatel v noci
  /// dostane. Volá se JEN když je aspoň jeden příznak aktivní (viz
  /// [_checkCgmSourceDisconnected]).
  ///
  /// Pořadí je záměrné: `tokenUnavailableAt` má PŘEDNOST, protože bez tokenu
  /// se nestáhne NIC (ani ze serveru) a nevyhodnotí se žádný práh — je to
  /// přísně horší stav než „chybí živý senzor, data jdou aspoň ze serveru".
  /// Titulek „Senzor není připojený" by v tom případě lhal.
  @visibleForTesting
  static ({String title, String body}) cgmDisconnectNotice({
    required int? resetAt,
    required int? loginFailedAt,
    required int? tokenUnavailableAt,
    required String? tokenFaultCode,
    // U12 / B2: `null` = nevíme o žádné hodnotě ⇒ původní text beze změny.
    int? posledniMereniMs,
    DateTime? ted,
    // 🔌 ZK-3 (Zkušebna Z, 27. 10. 2026): stav Syai. Zapnuté Syai, které
    // mlčí, je PŘESNÝ důvod „žádného živého zdroje" ⇒ notifikace řekne totéž
    // co pruh na Přehledu (`dashboard_bloc`, `textSyaiNedodava`), ⛔ obecné
    // „není přihlášený žádný senzor". `null` = nevíme ⇒ text beze změny.
    SyaiStavPripojeni? syaiStav,
    // 🌐 Z6: jazyk pro větu „není přihlášený žádný senzor" (z pozadí přes
    // `l10nProNotifikace`); `null` ⇒ čeština jako dřív.
    AppLocalizations? l10n,
  }) {
    if (tokenUnavailableAt != null) {
      return (
        title: 'Alarmy se nevyhodnocují — otevřete GlucoBite',
        body: tokenFaultCode == 'secure_storage_unreadable'
            ? 'Aplikace nedokázala přečíst zabezpečené přihlášení, takže '
                'nestahuje data ze serveru. Noční alarmy (včetně hypo) '
                'NEFUNGUJÍ. Otevřete aplikaci; pokud to nepomůže, '
                'přihlaste se znovu.'
            : 'Aplikace není přihlášená k serveru, takže nestahuje data '
                'a nevyhodnocuje prahy. Noční alarmy (včetně hypo) '
                'NEFUNGUJÍ. Otevřete aplikaci a přihlaste se.',
      );
    }
    // ZK-3: konkrétní selhání (reset úložiště, přihlášení Dexcomu) mají dál
    // přednost; jinak zapnuté a mlčící Syai ⇒ věta o Syai (co zkontrolovat).
    final syaiText =
        resetAt == null && loginFailedAt == null && syaiStav != null
            ? textSyaiNedodava(syaiStav)
            : null;
    if (syaiText != null) {
      return (
        title: 'Syai neposílá hodnoty', // TODO l10n (izolát bez kontextu)
        body: '$syaiText.',
      );
    }
    return (
      title: 'Senzor není připojený k této aplikaci',
      body: resetAt != null
          ? 'Zabezpečené úložiště bylo resetováno — přihlaste se znovu '
              'k senzoru (Menu → Senzor). Zatím data jdou jen ze serveru.'
          : loginFailedAt != null
              ? 'Přihlášení k Dexcomu na tomto telefonu selhalo — chybí hodnoty '
                  'v reálném čase. Přihlaste se: Menu → Senzor.'
              // 2026-07-30: nejčastější reálný případ (čerstvá instalace).
              // ⭐ U12 / B2: „alarmy nefungují" JEN bez nedávných hodnot —
              // hodnoty ze serveru alarmy rozjedou (zkušebna U11 B1).
              : textNotifikaceBezSenzoru(
                  // 🔌 SYAI: zdroje z registru (dnes „Libre, Dexcom ani Syai").
                  zdroje: spojZdrojeDoVety(
                    <String>[
                      for (final d in CgmSourceRegistry.catalog) d.label,
                    ],
                    l10n: l10n,
                  ),
                  l10n: l10n,
                  nedavnaData: maNedavnaCgmData(
                    posledniMereniMs: posledniMereniMs,
                    ted: ted ?? DateTime.now(),
                  ),
                ),
    );
  }

  /// N-ALARM2 (2026-08-24): dorovnání ČASOVANÝCH notifikací z míst, o kterých
  /// VÍME, že proběhnou — start appky a návrat do popředí.
  ///
  /// ## Proč to nejde přes [runBackgroundFetchOnce]
  ///
  /// [_bgSyncCGM] drží single-flight lease (120 s), takže „sync při otevření
  /// appky" se běžně PŘESKOČÍ, když FGS zrovna doběhl — a s ním se přeskočí
  /// i připomínky. Do teď to znamenalo, že jediným spolehlivým místem, kde se
  /// budík nasazoval, byla background smyčka. Ta je ale v Doze přiškrcená
  /// a na Androidu 15 přes noc umírala, takže si opasek zapínal ty samé
  /// kšandy, které povoluje. Tahle metoda proto **lease nebere**.
  ///
  /// ## Čeho se NEDOTÝKÁ
  ///
  ///  * **Reaktivních hypo/hyper alarmů** — ty se počítají z PŘÍCHOZÍCH CGM
  ///    dat uvnitř [_bgSyncCGM] a tudy vůbec neprocházejí. Tady se nedělá
  ///    nic síťového, nic CGM a nesahá se na žádný glykemický stav.
  ///  * **Wake locků, timerů ani WorkManageru** — nezavádí to žádné nové
  ///    periodické buzení. Je to práce navázaná na akci uživatele
  ///    (start / otevření appky).
  ///
  /// ## Pořadí je podstatné
  ///
  /// Nejdřív DORUČENÍ + úklid dedup markerů, teprve pak NASAZOVÁNÍ nových
  /// budíků. Opačně by se přepsala stopa „budík vystřelil" a připomínka by
  /// přišla dvakrát.
  static Future<void> reconcileScheduledNotifications() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();

      // 1) Denní připomínka dávky — dedup, záložní doručení a (uvnitř
      //    `ensureAlarmArmed`) budíky na celý příští týden.
      try {
        await _checkDailyDoseReminder(prefs);
      } catch (e) {
        debugPrint('[BGS] reconcile: dose reminder error: $e');
      }

      // 2) Fronta — doruč, co propadlo, dokud appka nešla…
      try {
        await ScheduledNotificationQueue.drain(prefs, _notifications);
      } catch (e) {
        debugPrint('[BGS] reconcile: queue drain error: $e');
      }

      // 3) …a nasaď budíky tomu, co teprve přijde (pizza efekt, odložená
      //    náplň pera, tlak, konec životnosti senzoru, kontrola u lékaře).
      try {
        await ScheduledNotificationQueue.reconcileAlarms(
          prefs,
          gateway: _notifGateway,
        );
      } catch (e) {
        debugPrint('[BGS] reconcile: queue alarms error: $e');
      }

      // 4) Připomínka tlaku se do teď přeplánovala JEN ze stránky nastavení,
      //    takže po prvním cinknutí už nikdy nepřišla. Tady se obnoví.
      try {
        await BpReminderService().checkAndReschedule();
      } catch (e) {
        debugPrint('[BGS] reconcile: bp reminder error: $e');
      }
    } catch (e) {
      debugPrint('[BGS] reconcileScheduledNotifications failed: $e');
    }
  }

  /// N-ALARM (2026-08-07): smyčka je nově POJISTKA, ne jediná cesta.
  ///
  /// Primárně připomínku doručí přesný OS budík
  /// ([InsulinDoseReminderService.ensureAlarmArmed]); tahle metoda ho jen
  /// udržuje nasazený a doručí připomínku sama, když budík selže.
  @visibleForTesting
  static Future<void> checkDailyDoseReminderForTest(
    SharedPreferences prefs, {
    required NotificationGateway gateway,
    DateTime? now,
  }) =>
      _checkDailyDoseReminder(prefs, gateway: gateway, now: now);

  static Future<void> _checkDailyDoseReminder(
    SharedPreferences prefs, {
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    final enabled =
        prefs.getBool(InsulinDoseReminderService.kEnabled) ?? false;
    if (!enabled) {
      // V4-OPRAVY (revize V4, nález 4): budík nasazený v okně přepnutí účtu
      // (nebo těsně před vypnutím) by jinak visel a účtu B přišla cizí
      // připomínka. Bez stopy nasazení žádné volání platformy.
      await InsulinDoseReminderService.uklidPoVypnuti(
        prefs,
        gateway ?? _notifGateway,
      );
      return;
    }
    final gw = gateway ?? _notifGateway;
    final at = now ?? DateTime.now();

    // Snooze z akce „Odložit" — cinkni až po uplynutí.
    final snoozeUntil =
        prefs.getInt(InsulinDoseReminderService.kSnoozeUntilMs) ?? 0;
    if (snoozeUntil > 0) {
      if (at.millisecondsSinceEpoch >= snoozeUntil) {
        final handled = await _deliverDoseReminder(
          prefs,
          gw,
          targetMs: snoozeUntil,
          now: at,
        );
        if (handled) {
          await prefs.remove(InsulinDoseReminderService.kSnoozeUntilMs);
          await InsulinDoseReminderService.ensureAlarmArmed(
            prefs,
            gateway: gw,
            now: at,
          );
        }
      }
      return; // dokud běží snooze, denní logiku neřeš
    }

    final todayStr = InsulinDoseReminderService.dayKey(at);
    if (prefs.getString(InsulinDoseReminderService.kLastFiredDate) ==
            todayStr ||
        // ⭐ B11 (M-089): dnešní výskyt zrušil zápis dávky ⇒ jako „dnes
        // vyřízeno" (⛔ glukózové alarmy ani pořadí smyčky beze změny).
        InsulinDoseReminderService.dnesniZrusena(prefs, at)) {
      // Dnes už cinklo — jen se ujisti, že je nasazený budík na zítřek.
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: at,
      );
      return;
    }
    final hour = prefs.getInt(InsulinDoseReminderService.kHour) ?? 8;
    final minute = prefs.getInt(InsulinDoseReminderService.kMinute) ?? 0;
    final target = DateTime(at.year, at.month, at.day, hour, minute);
    if (at.isBefore(target)) {
      // Čas ještě nenastal — udrž budík nasazený (i po restartu/aktualizaci).
      await InsulinDoseReminderService.ensureAlarmArmed(
        prefs,
        gateway: gw,
        now: at,
      );
      return;
    }
    await _deliverDoseReminder(
      prefs,
      gw,
      targetMs: target.millisecondsSinceEpoch,
      now: at,
      markDay: todayStr,
    );
    await InsulinDoseReminderService.ensureAlarmArmed(
      prefs,
      gateway: gw,
      now: at,
    );
  }

  /// Doruč (nebo jen zaeviduj) JEDNU instanci připomínky dávky.
  ///
  /// Vrací `true`, když je instance vyřízená — buď ji vystřelila tahle smyčka,
  /// nebo je prokazatelně doručil budík. `false` = ještě nech běžet
  /// (čekáme na budík / nárok si vzal jiný isolate).
  ///
  /// Pořadí je crash-safe stejně jako u [ScheduledNotificationQueue.drain]:
  /// marker „už cinklo" se zapisuje PŘED `show()`.
  static Future<bool> _deliverDoseReminder(
    SharedPreferences prefs,
    NotificationGateway gw, {
    required int targetMs,
    required DateTime now,
    String? markDay,
  }) async {
    const id = InsulinDoseReminderService.notifId;

    // 1) Dej přednost budíku, je-li na tenhle okamžik nasazený. Bez budíku
    //    se nečeká ani vteřinu (chování jako dosud).
    //
    // N-ALARM2: budík na tenhle okamžik může být PRIMÁRNÍ (id 4500), nebo
    // některý z NÁSLEDNÝCH ze série nasazené až týden dopředu. Kdyby se
    // smyčka ptala jen na primární, po dvou dnech bez svého běhu by doručila
    // DUPLIKÁT k budíku, který mezitím vystřelil.
    final occ = ExactAlarmScheduler.armedOccurrenceFor(
      prefs,
      id,
      targetMs,
      primaryHistId: prefs.getString(InsulinDoseReminderService.kAlarmHistId),
    );
    final armed = occ != null;
    if (armed &&
        now.millisecondsSinceEpoch <
            targetMs + ExactAlarmScheduler.fallbackGrace.inMilliseconds) {
      return false;
    }

    // 2) Cross-isolate nárok — smyčka běží ve FGS, WorkManageru i hlavním
    //    isolatu. Kdo prohraje, mlčí (doručí vítěz).
    final claimed = await ExactAlarmScheduler.tryClaim(
      prefs,
      key: InsulinDoseReminderService.claimKey,
      stamp: targetMs,
    );
    if (!claimed) {
      debugPrint('[BGS] dose reminder: nárok má jiný isolate → mlčím');
      return false;
    }
    // V4-OPRAVY (revize V4, nález 4): `tryClaim` dělal reload() ⇒ když
    // mezitím úklid při přepnutí účtu připomínku smazal, ⛔ nedoručit
    // (byla by to připomínka PŘEDCHOZÍHO účtu).
    if (!(prefs.getBool(InsulinDoseReminderService.kEnabled) ?? false)) {
      await ExactAlarmScheduler.releaseClaim(
        prefs,
        InsulinDoseReminderService.claimKey,
      );
      return false;
    }
    // `tryClaim` dělal reload() → ověř znovu, že mezitím nikdo nezapsal
    // „už cinklo" (idempotence).
    if (markDay != null &&
        prefs.getString(InsulinDoseReminderService.kLastFiredDate) ==
            markDay) {
      return false;
    }

    // 3) Důkaz o doručení budíkem (fail-open: null → doručíme my).
    var deliveredByAlarm = false;
    if (armed) {
      final pending = await gw.pendingAlarmIds();
      deliveredByAlarm = ExactAlarmScheduler.wasDelivered(pending, occ.notifId);
    }

    // 4) WRITE-AHEAD: markery PŘED zobrazením — pád procesu mezi zápisem a
    //    zobrazením tak po restartu nezpůsobí druhé cinknutí.
    final prevDay =
        prefs.getString(InsulinDoseReminderService.kLastFiredDate);
    if (markDay != null) {
      await prefs.setString(
        InsulinDoseReminderService.kLastFiredDate,
        markDay,
      );
    }
    // N-ALARM2: vyškrtni JEN tenhle výskyt (primární marker NEBO položku
    // v sérii) — zbytek nasazeného týdne musí zůstat.
    await ExactAlarmScheduler.forgetOccurrence(prefs, id, targetMs);

    var ok = true;
    try {
      if (deliveredByAlarm) {
        // Budík notifikaci ukázal sám. Dopíšeme jen historii — a to pod
        // histId, které je zapečené v payloadu budíku, ať klepnutí na tu
        // notifikaci otevře správný záznam.
        final histId = occ?.histId ??
            prefs.getString(InsulinDoseReminderService.kAlarmHistId) ??
            NotificationCenter.newId();
        final spec = InsulinDoseReminderService.buildSpec(prefs);
        await NotificationCenter.record(
          id: histId,
          type: InsulinDoseReminderService.channelId,
          title: spec.title,
          body: spec.body,
          payload: NotificationCenter.payloadFor(
            histId,
            base: <String, dynamic>{'kind': 'insulin_dose'},
          ),
        );
        debugPrint('[BGS] dose reminder: doručil budík → jen historie');
      } else {
        final histId = NotificationCenter.newId();
        final payload = NotificationCenter.payloadFor(
          histId,
          base: <String, dynamic>{'kind': 'insulin_dose'},
        );
        final spec =
            InsulinDoseReminderService.buildSpec(prefs, payload: payload);
        // Byl nasazený budík, který (zatím) nedoručil? Zruš ho PŘED
        // zobrazením — jinak by ho OEM mohl pustit se zpožděním a připomínka
        // by přišla dvakrát. `cancel` zavírá i případnou visící tile, proto
        // až těsně před `show`.
        if (armed) await gw.cancel(occ.notifId);
        await gw.show(id, spec);
        // AŽ PO show() — historie nikdy nesmí zdržet notifikaci.
        await NotificationCenter.record(
          id: histId,
          type: InsulinDoseReminderService.channelId,
          title: spec.title,
          body: spec.body,
          payload: payload,
        );
      }
    } catch (e) {
      // ⚠️ Write-ahead marker se ZAHODÍ, když zobrazení selhalo. Bez toho by
      //    jediná chyba `show()` znamenala, že připomínka na pomalý inzulín
      //    ten den nepřijde VŮBEC (marker by tvrdil „už cinklo"). Takhle to
      //    příští cyklus smyčky zkusí znovu. Ticho je horší než duplikát.
      ok = false;
      if (markDay != null) {
        if (prevDay == null) {
          await prefs.remove(InsulinDoseReminderService.kLastFiredDate);
        } else {
          await prefs.setString(
            InsulinDoseReminderService.kLastFiredDate,
            prevDay,
          );
        }
      }
      debugPrint('[BGS] dose reminder show failed: $e');
    } finally {
      await ExactAlarmScheduler.releaseClaim(
        prefs,
        InsulinDoseReminderService.claimKey,
      );
    }
    return ok;
  }

  /// FB-F: stabilní notif ID per typ jemného alertu (ať se navzájem nepřepisují
  /// a zůstávají oddělené od ostatních CGM notifikací).
  static int _proactiveNotifId(String type) {
    switch (type) {
      case 'night_hypo_nudge': // FB-F3
        return 321;
      case 'post_exercise_watch': // FB-F6
        return 322;
      case 'weekly_recovery': // FB-F8
        return 323;
      default:
        return 320;
    }
  }

  /// FB-F: krátký CZ titulek per typ (tělo = jemné znění ze serveru).
  static String _proactiveTitle(String type) {
    switch (type) {
      case 'night_hypo_nudge': // FB-F3
        return '🌙 Večerní tip';
      case 'post_exercise_watch': // FB-F6
        return '🏃 Po cvičení';
      case 'weekly_recovery': // FB-F8
        return '📉 Týdenní souhrn';
      default:
        return 'ℹ️ Tip';
    }
  }

  /// Jediná cesta pro VŠECHNY CGM notifikace (alarmy, trendy, predikce,
  /// vzorce, výpadky zdrojů, proaktivní tipy).
  ///
  /// N-READ (2026-08): tři přídavky, které NEmění kdy/zda se notifikace
  /// zobrazí, jen jak je čitelná:
  ///  * `styleInformation: BigTextStyleInformation` → dlouhé tělo jde rozbalit
  ///    přímo v centru notifikací (dřív Android ořízl na 1 řádek),
  ///  * `payload` s `histId` → po klepnutí umí appka ukázat plný text,
  ///  * zápis do lokální historie AŽ PO `show()` (nezdržuje alarm; chyba
  ///    zápisu je uvnitř [NotificationCenter.record] spolknutá).
  /// [type] = logický typ do historie; default = channelId.
  /// [asAlarmCategory] = označit notifikaci jako `CATEGORY_ALARM`.
  /// ⛔ VÝHRADNĚ pro překročení hypo prahu. Kategorie „budík" projde
  /// systémovým filtrem „pouze budíky" — u trendových hlášek („glykémie
  /// klesá") ani u připomínek by to bylo obtěžování, ne bezpečnost.
  /// M-03 (2026-09-10): informativní hláška o ZDROJI DAT („data nepřicházejí",
  /// „data chybí") na společném kanálu „Zdroje dat"
  /// ([DataSourceContradictionNotifier.channelId], `Importance.low`, ⛔ bez
  /// zvuku, ⛔ bez vibrace, ⛔ bez DND bypassu, ⛔ bez full-screen intentu).
  ///
  /// ⭐ FAIL-OPEN, a to je celý smysl tohohle helperu: kanál se nejdřív
  /// idempotentně založí ([DataSourceContradictionNotifier.ensureChannel],
  /// nikdy nehází). Když se to NEPOVEDE (`false`), hláška odejde na
  /// [fallbackChannelId] — tedy PŘESNĚ tam, kam chodila do 1.3.0 — ⛔ nesmí
  /// zmizet. Kdyby se místo toho poslala na kanál, který neexistuje, plugin
  /// by si ho založil sám s výchozí důležitostí a ZVUKEM — tichá hláška by
  /// začala pípat.
  ///
  /// ⛔ Alarmy glykémie, signal-loss, watchdog ani žádná jiná notifikace
  ///    tudy NEJDOU — pořád volají [_showNotification] napřímo.
  /// ⛔ Kdo volá, ⛔ NEMĚNÍ podmínky, kdy se posílá, ani ID/cooldown/logování.
  static Future<void> _showDataSourceInfoNotification({
    required int id,
    required String fallbackChannelId,
    required String title,
    required String body,
  }) async {
    var channelId = fallbackChannelId;
    try {
      final ok =
          await DataSourceContradictionNotifier.ensureChannel(_notifications);
      if (ok) channelId = DataSourceContradictionNotifier.channelId;
    } catch (e) {
      // `ensureChannel` sám nehází; tohle je pásek k šlím — hláška musí
      // odejít i tak.
      debugPrint('[BGS] kanál „Zdroje dat" nejde založit, jde jako dosud: $e');
    }
    await _showNotification(
      id: id,
      channelId: channelId,
      title: title,
      body: body,
    );
  }

  /// ⭐ U12 / D1 A: upozornění „po jídle" z pozadí na kanálu podle úrovně.
  /// Kanál i vlastnosti ze sdíleného [PostMealKanal] (jako popředí).
  /// Historie a payload STEJNĚ jako dřív přes [_showNotification]
  /// (`kind: info`, typ `cgm_foreground`) — mění se jen kanál.
  static Future<void> _showPostMealNotification({
    required int id,
    required PostMealKanal kanal,
    required String title,
    required String body,
  }) async {
    final histId = NotificationCenter.newId();
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'info'},
    );
    await _notifications.show(
      id,
      title,
      body,
      NotificationDetails(
        android: AndroidNotificationDetails(
          kanal.id,
          kanal.nazev,
          channelDescription: kanal.popis,
          importance: kanal.importance,
          priority: kanal.priority,
          enableVibration: kanal.vibrace,
          styleInformation: NotificationCenter.bigText(title, body),
        ),
      ),
      payload: payload,
    );
    // AŽ PO zobrazení — historie nikdy nesmí zdržet upozornění.
    await NotificationCenter.record(
      id: histId,
      type: _foregroundChannelId,
      title: title,
      body: body,
      payload: payload,
    );
  }

  static Future<void> _showNotification({
    required int id,
    required String channelId,
    required String title,
    required String body,
    String? type,
    bool asAlarmCategory = false,
  }) async {
    final histId = NotificationCenter.newId(); // synchronní, bez I/O
    final payload = NotificationCenter.payloadFor(
      histId,
      base: <String, dynamic>{'kind': 'info'},
    );
    // 2026-08-31: hypo alarm může běžet na DVOU ID (původní kanál nebo kanál
    // přebíjející Nerušit — vlastnosti kanálu už po založení nejdou změnit,
    // viz `AlarmDndService`). Odvození důležitosti proto NESMÍ porovnávat
    // s jedním konkrétním ID, jinak by se alarm na novém kanálu tiše propadl
    // na `defaultImportance`.
    final isLowAlarm = AlarmDndService.isLowAlarmChannel(channelId);
    // ⭐ Web 10. kolo (25. 11. 2026): volitelně „hraje dokola“ — jen prahový
    // alarm / zkouška na kanálu přes Nerušit, výchozí VYPNUTO. Prefs se čtou
    // jen v téhle větvi (jiné notifikace beze změny); chyba ⇒ vypnuto.
    var dokola = false;
    if (asAlarmCategory && channelId == AlarmDndService.bypassLowChannelId) {
      try {
        final prefs = await SharedPreferences.getInstance();
        await prefs.reload(); // přepínač mohl změnit hlavní isolát
        dokola = AlarmDokola.hratDokola(
          zapnuto: AlarmDokola.zapnuto(prefs),
          channelId: channelId,
          asAlarmCategory: asAlarmCategory,
        );
      } catch (_) {
        dokola = false;
      }
    }
    // ⭐ 1.50.0 (ostrý telefon 26. 11.: cizí upozornění smyčku přerušilo):
    // „dokola“ hraje VLASTNÍ přehrávač (zvuk budíku + vibrace, sám skončí po
    // mezi / když upozornění zmizí z lišty). Upozornění je pak TICHÉ (jinak
    // by zahrál i kanál). Přehrávač nezačal hrát (chyba, Nerušit, kanál bez
    // zvuku) ⇒ `false` ⇒ upozornění POSTARU se zvukem a smyčkou (1.49.1).
    var prehravac = false;
    if (dokola) {
      prehravac = await GlucobiteAlarm.start(
        idUpozorneni: id,
        mez: AlarmDokola.mez,
      );
    }
    // ⭐ 1.51.0 (V5-4, KONTROLA-VYDANI-1.50.0 N-2): když právě hraje vlastní
    // přehrávač alarmu „dokola“, doprovodná upozornění GlucoBite (trend
    // „klesá“, ostatní hlášky) přijdou TIŠE — v liště jsou, ale zvukem alarm
    // na ~2,4 s neztlumí. ⛔ Prahový alarm sám (asAlarmCategory) beze změny.
    // Chyba / nevíme ⇒ `false` ⇒ zvuk jako dosud (směrem k „je slyšet“).
    // ⭐ 1.51.0 (K51-2, majitel 2. 12. 2026 „a“): čas PRVNÍHO zobrazení. Tichý
    // přepis po mezi ho dá do `when`, ať lišta ukazuje čas alarmu, ⛔ ne čas
    // přepisu (hodnota by vypadala o 5 min čerstvější).
    final kdyPrvniZobrazeni = DateTime.now().millisecondsSinceEpoch;
    var doprovodTise = false;
    if (!asAlarmCategory) {
      try {
        doprovodTise = await GlucobiteAlarm.hraje();
      } catch (_) {
        doprovodTise = false;
      }
    }
    AndroidNotificationDetails detaily({required bool tise}) =>
        AndroidNotificationDetails(
          channelId,
          // ⭐ U14 / E2: český NÁZEV pro případ, že kanál ještě neexistuje
          // a plugin ho založí sám. ⛔ ID (1. argument) beze změny.
          NazvyKanalu.nazev(channelId),
          importance: isLowAlarm
              ? Importance.max
              : channelId == _alarmHighChannelId
                  ? Importance.high
                  : Importance.defaultImportance,
          priority: isLowAlarm ? Priority.max : Priority.high,
          // Dokumentovaná (a zdarma) cesta, jak projít filtrem „pouze budíky":
          // `INTERRUPTION_FILTER_ALARMS` potlačí všechno kromě CATEGORY_ALARM.
          // Rozhoduje o tom VOLAJÍCÍ, ne kanál — na `cgm_alarm_low` totiž
          // chodí i trendové hlášky („glykémie klesá"), a ty budit nemají.
          category: asAlarmCategory ? AndroidNotificationCategory.alarm : null,
          styleInformation: NotificationCenter.bigText(title, body),
          additionalFlags:
              tise || prehravac ? null : AlarmDokola.priznaky(dokola),
          onlyAlertOnce: tise,
          // V-1 (1.49.1): `silent` = Android nezahraje ani nezavibruje, i když
          // má kanál zvuk (samotné onlyAlertOnce hrající smyčku nezastavilo).
          // 1.50.0: tiché i když hraje vlastní přehrávač.
          // 1.51.0 (V5-4): doprovodná upozornění tiše, dokud přehrávač hraje.
          silent: tise || prehravac || doprovodTise,
          // K51-2 (1.51.0): tichý přepis po mezi drží čas prvního zobrazení.
          when: tise ? kdyPrvniZobrazeni : null,
          showWhen: true,
        );
    try {
      await _notifications.show(
        id,
        title,
        body,
        NotificationDetails(android: detaily(tise: false)),
        payload: payload,
      );
    } catch (_) {
      if (prehravac) await GlucobiteAlarm.stop();
      rethrow;
    }
    if (prehravac) {
      // Mez i ztišení po odsunutí hlídá přehrávač sám; starší tichý přepis
      // stejného ID (z dřívějšího zobrazení postaru) už nic nepřepíše.
      AlarmDokola.zaznamenej(id);
    } else if (AlarmDokola.hlidatMez(
      dokola: dokola,
      prehravac: prehravac,
      asAlarmCategory: asAlarmCategory,
      kanalNizke: isLowAlarm,
    )) {
      // 1.51.0: mez platí i při VYPNUTÉM „dokola“ (tón budíku se smyčkou v souboru).
      // Horní mez: po [AlarmDokola.mez] stejné ID TIŠE přepsat ⇒ zvuk utichne,
      // upozornění zůstane. Jen když je pořád v liště (uživatel ho neodsunul)
      // a mezitím nepřišlo novější zobrazení. Chyba ⇒ nic (hraje dál, dokud
      // ho uživatel neotevře — směrem k „alarm je slyšet“).
      final generace = AlarmDokola.zaznamenej(id);
      unawaited(Future<void>.delayed(AlarmDokola.mez, () async {
        try {
          if (!AlarmDokola.jePosledni(id, generace)) return;
          final aktivni = await _notifications
              .resolvePlatformSpecificImplementation<
                  AndroidFlutterLocalNotificationsPlugin>()
              ?.getActiveNotifications();
          if (aktivni == null || !aktivni.any((n) => n.id == id)) return;
          // V-1 (auditor KONTROLA-VYDANI-1.49.0, Zkušebna 26. 11.): tichý přepis
          // TÉHOŽ upozornění hrající smyčku nezastavil (zvuk patří kanálu) ⇒
          // nejdřív ZRUŠIT (Android tím zastaví zvuk i vibrace) a hned zobrazit
          // znovu tiše — upozornění v liště zůstane.
          await _notifications.cancel(id);
          await _notifications.show(
            id,
            title,
            body,
            NotificationDetails(android: detaily(tise: true)),
            payload: payload,
          );
        } catch (e) {
          debugPrint('[AlarmDokola] tichý přepis po mezi selhal: $e');
        }
      },),);
    } else if (asAlarmCategory) {
      AlarmDokola.zaznamenej(id); // starší mez stejného ID už nic nepřepíše
    }
    // AŽ PO zobrazení — historie nikdy nesmí zdržet alarm.
    await NotificationCenter.record(
      id: histId,
      type: type ?? channelId,
      title: title,
      body: body,
      payload: payload,
    );
  }
}

/// O-04 (Codex audit 2026-07): read-only snímek health/heartbeat stavu
/// background monitoringu pro UI (settings_page). Plní ho
/// [BackgroundCgmService.getHealthSnapshot] ze SharedPreferences klíčů
/// (`bg_last_*`), které zapisuje background isolate. Časy jsou už převedené na
/// LOKÁLNÍ čas. Immutable, bez závislostí — bezpečné napříč isolaty.
class BgMonitorHealth {
  const BgMonitorHealth({
    this.lastAttemptAt,
    this.lastCgmSuccessAt,
    this.lastReadingAt,
    this.lastCycleFgsAt,
    this.lastCycleWmAt,
    this.lastCycleFgAt,
    this.lastPushSuccessAt,
    this.lastErrorAt,
    this.lastErrorCode,
    this.lastReadingSource,
    this.consecutiveFailures = 0,
  });

  /// Kdy naposledy background smyčka BĚŽELA (bez ohledu na výsledek).
  final DateTime? lastAttemptAt;

  /// LEGACY (O-04): kdy naposledy doběhl cyklus s HTTP úspěchem — **NEříká**,
  /// že dorazilo nové měření. Ponecháno pro diagnostiku; UI má ukazovat
  /// [lastReadingAt] (AUD8-005).
  final DateTime? lastCgmSuccessAt;

  /// AUD8-005: čas MĚŘENÍ nejnovějšího CGM bodu, který appka viděla.
  /// Tohle (a nic jiného) smí UI prezentovat jako „Poslední CGM".
  final DateTime? lastReadingAt;

  /// AUD8-005: poslední doběhlý cyklus foreground SLUŽBY (FGS).
  final DateTime? lastCycleFgsAt;

  /// AUD8-005: poslední doběhlý cyklus WorkManager pojistky.
  final DateTime? lastCycleWmAt;

  /// AUD8-005: poslední doběhlý cyklus POPŘEDÍ (otevřená appka).
  final DateTime? lastCycleFgAt;

  /// Kdy naposledy ÚSPĚŠNĚ prošel push čtení na server.
  final DateTime? lastPushSuccessAt;

  /// Kdy nastala poslední chyba.
  final DateTime? lastErrorAt;

  /// Strojový kód poslední chyby (např. 'no_llu_creds', 'llu_http_429',
  /// 'push_http_401', 'exception'). Null = žádná / vyčištěná úspěšným pushem.
  final String? lastErrorCode;

  /// Zdroj posledního úspěšného čtení (dnes jen 'libre_api').
  final String? lastReadingSource;

  /// Počet chyb po sobě od posledního úspěšného pushe (0 = zdravé).
  final int consecutiveFailures;

  /// Byla vůbec kdy zaznamenána nějaká aktivita (poznáme „ještě neběželo").
  bool get hasActivity =>
      lastAttemptAt != null ||
      lastCgmSuccessAt != null ||
      lastReadingAt != null ||
      lastCycleFgsAt != null ||
      lastCycleWmAt != null ||
      lastCycleFgAt != null ||
      lastPushSuccessAt != null ||
      lastErrorAt != null;

  /// True, když je aktuálně navěšená chyba (od posledního úspěšného pushe).
  bool get hasError => lastErrorCode != null;
}

/// 🔌 Z5 (28. 10. 2026): rozhodnutí o notifikaci id 41 v jednom cyklu
/// (viz `BackgroundCgmService.id41Krok`).
enum Id41Krok {
  /// Nic nedělat (vše OK a nic nevisí, nebo běží 12h cooldown).
  nic,

  /// Zobrazit id 41 (příznak svítí, cooldown vypršel).
  zobrazit,

  /// Zrušit dříve zobrazenou id 41 (zdroj zase dodává).
  zrusit,
}

/// 🔎 RUN8 A17 / K6-5: krok hlavní cesty CGM cyklu na pozadí
/// ([BackgroundCgmService.planCestyCgm]).
enum KrokCestyCgm {
  /// Libre přímo z LibreLinkUp (telefon).
  llu,

  /// Náš server (záloha / Dexcom-only bez údajů v telefonu).
  server,

  /// Dexcom Share přímo z telefonu (R1-C).
  dexcomPrimo,
}
