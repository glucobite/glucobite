/// ════════════════════════════════════════════════════════════════════════
/// POJISTKA MRTVÉHO MUŽE: „BĚŽÍ VŮBEC SBĚR DAT A VYHODNOCOVÁNÍ ALARMŮ?"
/// (2026-08-30)
///
/// ## Jakou díru to zavírá
///
/// Appka měla dvě hlídky a OBĚ běžely UVNITŘ toho, co mají hlídat:
///
///  * `BackgroundCgmService._checkAlarms` (ztráta signálu, „poslední data před
///    X min") tiká z 60s timeru FOREGROUND SLUŽBY a z WorkManager pojistky,
///  * `_checkCgmSourceDisconnected` (notifikace „senzor není připojený") běží
///    ze smyčky `_bgSyncCGM`.
///
/// Když tedy OS službu zabije, uspí ji („Sleeping apps“), Doze jí zadusí timery
/// nebo isolát spadne, **nezbude nikdo, kdo by to ohlásil**. Uživatel se to
/// dozví až ráno, když otevře appku — po noci bez hypo alarmu. Přesně tenhle
/// scénář hlásil majitel 8/2026 („nechodí notifikace, a jak apku zapnu, tak
/// dorazí se zpožděním“).
///
/// Navíc: `_checkCgmSourceDisconnected` hlídá jen „je zdroj PŘIHLÁŠENÝ“. Dexcom
/// zůstává přihlášený i ve chvíli, kdy z něj hodiny nic nepřiteklo — mlčí tedy
/// v případě, který je pro pacienta nejnebezpečnější.
///
/// ## Jak to funguje
///
/// Klasický dead-man switch, který ale hlídá **STAV** („cyklus proběhl“), ne
/// příznak selhání (pravidlo projektu, `docs/KB-PRAVIDLO-pozitivni-detekce`):
///
///   1. každý doběhlý cyklus sběru **odsune** OS budík o [timeout] dopředu,
///   2. když cyklus nedoběhne, budík vystřelí a řekne to uživateli.
///
/// Budík je `AlarmManager` (`exactAllowWhileIdle`, oprávnění `USE_EXACT_ALARM`
/// je v manifestu) — tedy cesta **NEZÁVISLÁ** na foreground službě, na jejích
/// timerech i na Dart isolátu. Doručí ho broadcast receiver pluginu i tehdy,
/// když je proces mrtvý. To je celá pointa: hlídač nesmí žít uvnitř hlídaného.
///
/// ## ⛔ Čeho se to NEDOTÝKÁ
///
/// Reaktivních hypo/hyper alarmů. Nesahá na `checkGlucoseAlarm`, na prahy, na
/// brány zdrojů ani na CGM data. Jediné, co to umí, je **poslat jednu notifikaci
/// navíc**. Směr chyby je proto vždy „radši planý poplach než ticho“.
///
/// ## Proč zrovna [timeout]
///
/// Smyčka jede à 5 min (FGS) a WorkManager pojistka à 15 min. 45 minut je
/// bezpečně nad běžným Doze jitterem obou, ale pořád řádově dřív, než stihne
/// vzniknout těžká noční hypoglykémie. Kdyby se sběr zastavil na 45 minut,
/// alarmy v tu chvíli PROKAZATELNĚ nefungují — hlásit to je správně, i když je
/// služba formálně „naživu“, jen zmrzlá.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:mobile/l10n/app_localizations.dart';

class BackgroundMonitorWatchdog {
  BackgroundMonitorWatchdog._();

  /// ID notifikace. 41 = „CGM zdroj odpojen“, 42 = připomínka tlaku, proto 43.
  static const int notifId = 43;

  /// Vlastní kanál, ať si ho uživatel může ztlumit zvlášť od hypo alarmu —
  /// a hlavně ať ho NEMŮŽE ztlumit společně s ním.
  static const String channelId = 'cgm_monitor_watchdog';

  /// Okamžik (epoch ms), na který je budík právě nasazený. `null` = nenasazený.
  static const String prefArmedForMs = 'bg_watchdog_armed_for_ms';

  /// Jak dlouhé ticho ze smyčky znamená „sběr neběží“.
  /// (Jedno číslo pro práh i pro text notifikace — nesmí se rozejít.)
  static const int timeoutMinutes = 45;
  static const Duration timeout = Duration(minutes: timeoutMinutes);

  /// Přenasazuje se, až když je do výstřelu míň než tohle. Bez toho by se budík
  /// přeplánoval každých 5 minut (zbytečné zápisy do flash + buzení
  /// AlarmManageru). S tímhle to vyjde ~1× za 25 min a nejhorší možné zpoždění
  /// detekce zůstává [timeout].
  static const Duration rearmWhenCloserThan = Duration(minutes: 20);

  /// ⛔ Záložní ČESKÝ text — použije se, když překlad z jakéhokoli důvodu
  /// selže (upozornění kvůli překladu nesmí nikdy nepřijít). Shodu s ARB
  /// `watchdogTitle` / `watchdogBody` (cs) hlídá test.
  @visibleForTesting
  static const NotificationSpec specZalozni = NotificationSpec(
    title: '⚠️ Sledování glykémie na pozadí neběží',
    body: 'GlucoBite už $timeoutMinutes minut nesbírá data ze senzoru. '
        'Alarmy (včetně nočního hypo) se teď NEVYHODNOCUJÍ. '
        'Otevřete aplikaci. Pokud se to opakuje, zkontrolujte '
        'Nastavení → Monitoring na pozadí a vypnutí optimalizace baterie; '
        'u telefonů Xiaomi, Huawei, Honor, Oppo, Realme, OnePlus a Vivo '
        'i Automatické spouštění.',
    channelId: channelId,
    channelName: 'Kontrola sledování na pozadí',
    channelDesc: 'Upozorní, když se zastaví sběr dat a vyhodnocení alarmů.',
    importance: 'high',
  );

  /// ⭐ Web 10. kolo (25. 11. 2026, auditor W5): text v jazyce aplikace (ARB
  /// `watchdogTitle` / `watchdogBody`). Kanál (ID, název) beze změny.
  /// ⛔ Nikdy nehází — chyba ⇒ [specZalozni].
  static NotificationSpec specPro(AppLocalizations? l10n) {
    if (l10n == null) return specZalozni;
    try {
      return NotificationSpec(
        title: l10n.watchdogTitle,
        body: l10n.watchdogBody(timeoutMinutes),
        channelId: specZalozni.channelId,
        channelName: specZalozni.channelName,
        channelDesc: specZalozni.channelDesc,
        importance: specZalozni.importance,
      );
    } catch (_) {
      return specZalozni;
    }
  }

  /// Česká podoba (pro testy a jako dosud).
  @visibleForTesting
  static NotificationSpec get spec =>
      specPro(lookupAppLocalizations(const Locale('cs')));

  /// Zavolej po KAŽDÉM doběhlém cyklu sběru (z libovolného isolátu).
  /// Best-effort — nikdy nehází, nikdy nesmí zdržet ani shodit smyčku.
  static Future<void> heartbeat(
    SharedPreferences prefs, {
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    try {
      final at = now ?? DateTime.now();
      final armedFor = prefs.getInt(prefArmedForMs);
      if (armedFor != null &&
          armedFor - at.millisecondsSinceEpoch >
              (timeout - rearmWhenCloserThan).inMilliseconds) {
        return; // budík je pořád dost daleko → nepřenasazuj
      }
      final fireAt = at.add(timeout);
      final gw = gateway ?? PluginNotificationGateway();
      AppLocalizations? l10n;
      try {
        l10n = await l10nProNotifikace(prefs: prefs);
      } catch (_) {
        l10n = null; // ⇒ záložní čeština
      }
      final ok = await gw.scheduleExact(notifId, fireAt, specPro(l10n));
      if (ok) {
        await prefs.setInt(prefArmedForMs, fireAt.millisecondsSinceEpoch);
      } else {
        // Nepodařilo se nasadit (chybí oprávnění / mimo Android) → nelži si do
        // prefs, že hlídáme. Příští cyklus to zkusí znovu.
        await prefs.remove(prefArmedForMs);
      }
    } catch (e) {
      debugPrint('[Watchdog] heartbeat selhal: $e');
    }
  }

  /// Zavolej, když monitoring uživatel VYPNE (nebo se služba korektně ukončí) —
  /// jinak by pojistka za 45 min hlásila poplach na něco, co vypnul sám.
  static Future<void> disarm(
    SharedPreferences prefs, {
    NotificationGateway? gateway,
  }) async {
    try {
      final gw = gateway ?? PluginNotificationGateway();
      await gw.cancel(notifId);
      await prefs.remove(prefArmedForMs);
    } catch (e) {
      debugPrint('[Watchdog] disarm selhal: $e');
    }
  }

  /// Diagnostika pro UI: je pojistka právě nasazená a na kdy?
  static DateTime? armedFor(SharedPreferences prefs) {
    final ms = prefs.getInt(prefArmedForMs);
    return ms == null ? null : DateTime.fromMillisecondsSinceEpoch(ms);
  }
}
