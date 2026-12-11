/// ════════════════════════════════════════════════════════════════════════
/// VYNUCENÉ ODHLÁŠENÍ: ⛔ nesmí být tiché, ⭐ a cesta zpátky má být na klik
/// (AUD-03, zbytek — 16. 9. 2026)
///
/// ## Jakou díru to zavírá
///
/// Když serveru dvakrát po sobě selže obnova přihlášení (401/403), zavolá
/// `AuthInterceptor` → `AuthRepositoryImpl.forceLogout()`. Od 14. 9. ta cesta
/// ⭐ **nechává ozbrojenou pojistku mrtvého muže**, takže se po 45 minutách
/// ozve *„sledování na pozadí neběží"*.
///
/// ⛔ Jenže ta hláška **neřekne proč** a hlavně ⛔ **neukáže cestu ven**.
/// Monitoring umí obnovit jedině `login()` (volá `reenableIfWasEnabled()`),
/// takže dokud si člověk sám nevzpomene otevřít appku a přihlásit se,
/// **alarmy se nevyhodnocují** — a on o tom 45 minut neví.
///
/// ## ❓ Rozhodnutí majitele (16. 9. 2026)
///
/// *„⛔ Nikdy tichý retry — ale HLASITĚ a na jeden klik."*
///
/// ⭐ Proč ⛔ žádný automatický pokus o přihlášení: sem se člověk dostane,
/// až když obnova **dvakrát** dostala 401/403 — token je tedy prokazatelně
/// neplatný a další pokusy by jen tloukly na server. ⚠️ A tiché opakované
/// přihlašování na pozadí je vlastní třída rizik (uložené údaje, cykly,
/// nechtěné probuzení účtu).
/// ⭐⭐ PRAVIDLO: *Když se bezpečnostní funkce zastaví, ⛔ nesmí to být
/// ticho — a cesta zpátky musí být kratší než hledání v nastavení.*
///
/// ## Co to dělá
///
///  1. **HNED** (⛔ ne za 45 min) pošle notifikaci, která říká **proč** se to
///     stalo a **co s tím**,
///  2. zapíše **trvalý příznak** do `SharedPreferences` — přežije restart
///     appky i telefonu a přihlašovací obrazovka ho umí zobrazit,
///  3. po úspěšném přihlášení se příznak uklidí a notifikace zmizí;
///     monitoring vrací `reenableIfWasEnabled()`, které už existuje.
///
/// ## ⛔ Čeho se to NEDOTÝKÁ
///
/// Odhlášení **na přání uživatele** (`logout()`), přepnutí účtu ani smazání
/// účtu. Tam je to vědomý krok a varovat před ním by bylo otravné —
/// ⭐ *varovat před stavem, který člověk sám způsobil, je výcvik varování
/// přehlížet.*
///
/// ⚠️ Volá se **zevnitř `onError` QueuedInterceptoru**, takže tenhle kód
/// ⛔ **nikdy nesmí vyhodit výjimku ani zdržet** — všechno je best-effort.
library;

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/notification_center.dart';

class VynuceneOdhlaseni {
  const VynuceneOdhlaseni._();

  /// ID notifikace. ⚠️ 41 = „CGM zdroj odpojen", 42 = tlak,
  /// 43 = pojistka mrtvého muže ⇒ tohle je **44**.
  /// ⛔ Nepoužívat ID pojistky — obě hlášky mohou platit současně a
  /// přebily by se navzájem.
  static const int notifId = 44;

  /// Vlastní kanál. ⭐ Záměrně oddělený od hypo alarmu i od pojistky:
  /// ⛔ nikdo si nesmí ztlumit tohle **spolu s** alarmem.
  static const String channelId = 'ucet_odhlasen';

  @visibleForTesting
  static const NotificationSpec spec = NotificationSpec(
    title: '⚠️ Byli jste odhlášeni — alarmy se nevyhodnocují',
    body: 'GlucoBite ztratil přihlášení k serveru. Dokud se nepřihlásíte '
        'znovu, NEBĚŽÍ sběr dat ze senzoru ani noční hypo alarmy. '
        'Otevřete aplikaci a přihlaste se — monitoring se pak spustí sám.',
    channelId: channelId,
    channelName: 'Odhlášení z účtu',
    channelDesc: 'Upozorní, když aplikace ztratí přihlášení a přestanou '
        'se vyhodnocovat alarmy.',
    importance: 'high',
  );

  /// Zavolej z `forceLogout()` — tedy JEN při odhlášení, které si člověk
  /// ⛔ nevybral.
  ///
  /// ⚠️ Best-effort a fail-safe: ⛔ nikdy nehází. Když selže notifikace,
  /// příznak se zapíše stejně (a naopak) — ⭐ dvě nezávislé cesty, jak se
  /// to člověk dozví.
  static Future<void> nastalo({
    SharedPreferences? prefs,
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    final kdy = (now ?? DateTime.now()).millisecondsSinceEpoch;

    // 1) Trvalý příznak — ⭐ zapisuje se PRVNÍ. Notifikaci může sežrat
    //    chybějící oprávnění; příznak přežije i to.
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      await p.setInt(PrefKeys.vynuceneOdhlaseniAt, kdy);
    } catch (e) {
      debugPrint('[Odhlaseni] priznak se nepodarilo zapsat: $e');
    }

    // 2) Notifikace HNED.
    try {
      final gw = gateway ?? PluginNotificationGateway();
      await gw.show(notifId, spec);
    } catch (e) {
      debugPrint('[Odhlaseni] notifikace se nepodarila: $e');
    }
  }

  /// Kdy k vynucenému odhlášení došlo — `null` = nedošlo.
  /// ⭐ Čte to přihlašovací obrazovka, aby nemusela hádat, proč tam člověk je.
  static DateTime? kdy(SharedPreferences prefs) {
    final ms = prefs.getInt(PrefKeys.vynuceneOdhlaseniAt);
    return ms == null ? null : DateTime.fromMillisecondsSinceEpoch(ms);
  }

  // ════════════════════════════════════════════════════════════════════
  // 🔴 U9 (incident 16. 10. 2026): ODHLÁŠENÍ ZJIŠTĚNÉ NA POZADÍ
  // ════════════════════════════════════════════════════════════════════
  //
  // Když appka v popředí neběží, obnovu přihlášení dělá jen background
  // isolát (`_bgRefreshBackendToken`). Do 16. 10. odmítnutí (401/403) jen
  // zapsal jako chybu cyklu ⇒ ⛔ žádná notifikace, telefon tiše přestal
  // hlídat. Teď: server obnovu odmítl DVAKRÁT po sobě ⇒ JEDNA notifikace
  // (id 44, kanál `ucet_odhlasen` — ⛔ ne kanál hypo alarmu) s klepnutím na
  // přihlášení. ⛔ Nic se tu nemaže ani nezastavuje — alarmová logika
  // beze změny; je to jen hlásič.

  /// Po kolika odmítnutích PO SOBĚ hlásit (stejně jako `AuthInterceptor`:
  /// 2 pokusy, pak teprve „neplatí").
  static const int odmitnutiNezHlasit = 2;

  /// `kind` v payloadu ⇒ klepnutí vede na přihlášení
  /// (`NotificationCenter.tapTargetFor`).
  static const String kindPrihlaseni = NotificationCenter.kindPrihlaseni;

  @visibleForTesting
  static const String titulekNaPozadi = 'GlucoBite: odhlášeno od serveru — '
      'alarmy na pozadí nefungují';

  @visibleForTesting
  static const String textNaPozadi = 'Přihlaste se. Klepnutím otevřete '
      'přihlášení — monitoring se pak spustí sám.';

  /// Notifikace „odhlášeno na pozadí" s payloadem na přihlášení.
  @visibleForTesting
  static NotificationSpec specNaPozadi(String payload) => NotificationSpec(
        title: titulekNaPozadi,
        body: textNaPozadi,
        channelId: channelId,
        channelName: spec.channelName,
        channelDesc: spec.channelDesc,
        importance: 'high',
        payload: payload,
      );

  /// Background isolát: server na `/auth/refresh` odpověděl 401/403.
  /// Vrací `true`, když se právě ukázala notifikace. ⛔ Nikdy nehází.
  static Future<bool> obnovaNaPozadiOdmitnuta(
    SharedPreferences prefs, {
    NotificationGateway? gateway,
    DateTime? now,
  }) async {
    try {
      final pocet = (prefs.getInt(PrefKeys.bgObnovaOdmitnutaPocet) ?? 0) + 1;
      await prefs.setInt(PrefKeys.bgObnovaOdmitnutaPocet, pocet);
      if (pocet < odmitnutiNezHlasit) return false;
      // ⭐ Jen JEDNOU za událost: už ohlášeno (pozadí) nebo už to ví
      // popředí (`nastalo()` = vynucené odhlášení) ⇒ ⛔ žádný spam.
      if (prefs.getInt(PrefKeys.vynuceneOdhlaseniNaPozadiAt) != null ||
          prefs.getInt(PrefKeys.vynuceneOdhlaseniAt) != null) {
        return false;
      }
      final kdy = (now ?? DateTime.now()).millisecondsSinceEpoch;
      // Příznak PRVNÍ — i když notifikace selže, nespamujeme každý cyklus.
      await prefs.setInt(PrefKeys.vynuceneOdhlaseniNaPozadiAt, kdy);
      final histId = NotificationCenter.newId();
      final payload = NotificationCenter.payloadFor(
        histId,
        base: const <String, dynamic>{'kind': kindPrihlaseni},
      );
      final gw = gateway ?? PluginNotificationGateway();
      await gw.show(notifId, specNaPozadi(payload));
      await NotificationCenter.record(
        id: histId,
        type: channelId,
        title: titulekNaPozadi,
        body: textNaPozadi,
        payload: payload,
      );
      return true;
    } catch (e) {
      debugPrint('[Odhlaseni] hlaseni z pozadi selhalo: $e');
      return false;
    }
  }

  /// Background isolát: obnova PROŠLA ⇒ vynulovat počítadlo; pokud jsme
  /// mezitím hlásili odhlášení, už neplatí ⇒ zhasnout i notifikaci.
  /// ⛔ Nikdy nehází.
  static Future<void> obnovaNaPozadiProsla(
    SharedPreferences prefs, {
    NotificationGateway? gateway,
  }) async {
    try {
      if (prefs.getInt(PrefKeys.bgObnovaOdmitnutaPocet) != null) {
        await prefs.remove(PrefKeys.bgObnovaOdmitnutaPocet);
      }
      if (prefs.getInt(PrefKeys.vynuceneOdhlaseniNaPozadiAt) == null) return;
      await prefs.remove(PrefKeys.vynuceneOdhlaseniNaPozadiAt);
      // Notifikaci 44 sdílí i `nastalo()` z popředí ⇒ rušit jen, když to
      // popředí nehlásí taky.
      if (prefs.getInt(PrefKeys.vynuceneOdhlaseniAt) != null) return;
      final gw = gateway ?? PluginNotificationGateway();
      await gw.cancel(notifId);
    } catch (e) {
      debugPrint('[Odhlaseni] uklid po obnove na pozadi selhal: $e');
    }
  }

  /// Čeká ještě klepnutí „přihlásit se" na vyřízení? (`false` po loginu —
  /// klepnutí doručené až po přihlášení ⛔ nesmí otevřít přihlášení znovu.)
  static bool cekaNaPrihlaseni(SharedPreferences prefs) =>
      prefs.getInt(PrefKeys.vynuceneOdhlaseniNaPozadiAt) != null ||
      prefs.getInt(PrefKeys.vynuceneOdhlaseniAt) != null;

  /// Zavolej po ÚSPĚŠNÉM přihlášení. Uklidí příznak i notifikaci.
  ///
  /// ⚠️ ⛔ Nevolat odjinud než z povedeného loginu — smazat příznak dřív,
  /// než se člověk opravdu přihlásí, znamená **zamlčet mu, že alarmy stojí**.
  static Future<void> vyreseno({
    SharedPreferences? prefs,
    NotificationGateway? gateway,
  }) async {
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      await p.remove(PrefKeys.vynuceneOdhlaseniAt);
      // 🔴 U9: i hlášení z pozadí a počítadlo odmítnutí.
      await p.remove(PrefKeys.vynuceneOdhlaseniNaPozadiAt);
      await p.remove(PrefKeys.bgObnovaOdmitnutaPocet);
    } catch (e) {
      debugPrint('[Odhlaseni] priznak se nepodarilo uklidit: $e');
    }
    try {
      final gw = gateway ?? PluginNotificationGateway();
      await gw.cancel(notifId);
    } catch (e) {
      debugPrint('[Odhlaseni] notifikaci se nepodarilo zrusit: $e');
    }
  }
}
