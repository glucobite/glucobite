/// ════════════════════════════════════════════════════════════════════════
/// HYPO ALARM MUSÍ PŘEBÍT REŽIM „NERUŠIT" (2026-08-31)
///
/// ## Jakou díru to zavírá
///
/// Do 8/2026 neměla aplikace ani jeden `bypassDnd`. Když si uživatel na noc
/// zapnul Nerušit (nebo mu ho zapnul „režim spánku"), Android hypo alarm
/// **umlčel**. Nefungovalo to o nic líp než žádný alarm — jen se to tvářilo,
/// že to funguje.
///
/// ## Proč to nejde udělat jedním flagem
///
/// Tři nezávislé pasti, všechny ověřené v oficiální dokumentaci:
///
/// 1. **`flutter_local_notifications` 17.2.4 DND bypass VŮBEC NEUMÍ.**
///    `AndroidNotificationChannel` takové pole nemá a nativní
///    `setupNotificationChannel` `setBypassDnd()` nikdy nevolá. Musí se tedy
///    volat vlastní Kotlin kód (`AlarmDndChannel.kt`).
///
/// 2. **`setBypassDnd(true)` se bez oprávnění tiše zahodí.** Dokumentace:
///    „Apps with Do Not Disturb policy access […] can set up their own
///    channels this way […] Otherwise, this value is only modifiable by the
///    system and the notification ranker."
///    → https://developer.android.com/reference/android/app/NotificationChannel#setBypassDnd(boolean)
///    Oprávnění = `android.permission.ACCESS_NOTIFICATION_POLICY` (v manifestu,
///    protection level *normal*, ale je to jen **marker**) + uživatelské
///    udělení v systémovém nastavení přes
///    `Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS`; stav se čte přes
///    `NotificationManager.isNotificationPolicyAccessGranted()`.
///    → https://developer.android.com/reference/android/app/NotificationManager#isNotificationPolicyAccessGranted()
///
/// 3. 🪤 **VLASTNOSTI KANÁLU UŽ NEJDOU ZMĚNIT.** `createNotificationChannel`
///    na existující ID umí přepsat jen jméno, popis, skupinu a *snížení*
///    důležitosti — „All other fields are ignored for channels that already
///    exist."
///    → https://developer.android.com/reference/android/app/NotificationManager#createNotificationChannel(android.app.NotificationChannel)
///    A **smazat a založit znovu NEPOMŮŽE**: „If you create a new channel with
///    this same id, the deleted channel will be un-deleted with all of the same
///    settings it had before it was deleted."
///    → https://developer.android.com/reference/android/app/NotificationManager#deleteNotificationChannel(java.lang.String)
///
/// ## Co z toho plyne za návrh
///
/// Stávající kanál `cgm_alarm_low` (majitel ho na telefonu dávno má, založený
/// BEZ bypassu) už NIKDY bypass mít nebude. Proto:
///
///   * bypass žije na **NOVÉM ID** [bypassLowChannelId],
///   * nativní strana ho založí **jen tehdy, když je oprávnění UŽ udělené** —
///     jinak by se do nového ID natrvalo zapekl `bypassDnd=false` a museli
///     bychom vymýšlet `_v3`,
///   * po založení se stav **přečte zpátky** (`canBypassDnd()`), takže nikdy
///     netvrdíme úspěch, který nemáme,
///   * **přepínač v Nastavení nepřepíná vlastnost kanálu** (to nejde), ale
///     přepíná, KTERÉ ID se pro hypo alarm použije:
///       zapnuto  → [bypassLowChannelId] (přebíjí Nerušit),
///       vypnuto  → [legacyLowChannelId] (chová se jako dosud).
///     Tím funguje obousměrně a bez jediné nevratné operace.
///
/// ## ⛔ Rozsah: JEN hypoglykémie
///
/// [dndBypassChannels] je úmyslně jednoprvková množina. Připomínka dávky,
/// termín u lékaře, docházející zásoby ani vysoká glykémie Nerušit
/// **nepřebíjejí** — budit člověka ve tři ráno kvůli něčemu, co počká do rána,
/// je obtěžování a skončí to tím, že si vypne všechno. Těžká hypoglykémie
/// v noci je naopak přesně ten případ, kvůli kterému Nerušit existuje ve formě,
/// již lze přebít.
///
/// ## Co se tu ZÁMĚRNĚ nedělá
///
///  * **`fullScreenIntent`** — s Nerušit nijak nepomůže (to řeší výhradně
///    `bypassDnd`), na Androidu 14+ je `USE_FULL_SCREEN_INTENT` vyhrazený
///    aplikacím pro hovory a budíky a Play ho ostatním odebírá
///    (→ https://developer.android.com/about/versions/14/behavior-changes-14),
///    a v naší appce by jen v noci otevřel celou aplikaci. Bez důkazu, že to
///    zlepší DORUČENÍ, se toho nedotýkáme.
///  * **`Notification.CATEGORY_ALARM`** naopak přidáváme (je to zdarma
///    a dokumentovaná cesta, jak projít filtrem „pouze budíky") — viz
///    `BackgroundCgmService._showNotification`.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';

/// Tenký seam nad nativním kanálem — v testech se podstrčí fake.
///
/// ⚠️ 2026-09-01: návratový typ je `bool?` a `null` znamená **„nevíme"** —
/// nativní kanál neodpověděl (chybí plugin, jiný isolát, nativní chyba).
/// Do 8/2026 se taková situace překládala na `false`, tedy na TVRZENÍ
/// „Nerušit může alarm umlčet". Tvrdit poruchu na základě nedostupného
/// kanálu je stejná chyba jako zelená fajfka nad nulou dat.
abstract class AlarmDndPlatform {
  /// Udělil uživatel přístup k politice Nerušit? (`null` = nevíme)
  Future<bool?> isPolicyAccessGranted();

  /// Otevři systémovou obrazovku, kde se přístup uděluje.
  /// `false` = obrazovka na tomhle zařízení neexistuje, `null` = nevíme.
  Future<bool?> openPolicyAccessSettings();

  /// Založ (je-li to možné) kanál s bypassem a vrať, jestli reálně bypassuje.
  /// (`null` = nevíme)
  Future<bool?> ensureBypassChannel();

  /// Existuje kanál s bypassem a opravdu bypassuje? (Bez zakládání.)
  /// (`null` = nevíme)
  Future<bool?> isBypassChannelReady();
}

/// M45 (2026-09-25): „je kanál hypo alarmu v systému ztlumený?"
///
/// Samostatné rozhraní (ne nové metody v [AlarmDndPlatform]), aby se
/// nerozbily existující fake implementace v testech. Platforma, která ho
/// neimplementuje, prostě stav kanálu nehlásí → `null` = „nevíme"
/// (⛔ netvrdíme poruchu, kterou jsme nezjistili).
///
/// ⛔ JEN ČTENÍ A OTEVŘENÍ SYSTÉMOVÉ OBRAZOVKY. Nastavení kanálu se za
/// uživatele NIKDY nemění (Q0 A: „ukázat ztlumený kanál, nepřepisovat volbu").
abstract class AlarmChannelAudibilityPlatform {
  /// Syrová fakta o kanálu [channelId] (`null` = nativní strana neodpověděla):
  /// `notificationsEnabled` (bool?), `exists` (bool), `importance` (int?),
  /// `hasSound` (bool?). Rozhoduje [AlarmDndService.evaluateChannelAudible].
  Future<Map<String, Object?>?> channelAudibility(String channelId);

  /// Otevři systémové nastavení kanálu [channelId]. `null` = nevíme.
  Future<bool?> openChannelSettings(String channelId);
}

/// Produkční implementace nad MethodChannelem (`AlarmDndChannel.kt`).
///
/// ⚠️ Volatelné JEN z hlavního isolátu — background isolate nemá k dispozici
/// engine s registrovaným kanálem. Pozadí proto čte jen výsledek uložený
/// v SharedPreferences ([AlarmDndService.lowAlarmChannelId]).
class MethodChannelAlarmDndPlatform
    implements AlarmDndPlatform, AlarmChannelAudibilityPlatform {
  const MethodChannelAlarmDndPlatform();

  static const MethodChannel _channel = MethodChannel('com.glucobite/alarm_dnd');

  Future<bool?> _callBool(String method) async {
    try {
      // ⛔ `null` z kanálu se NEPŘEPISUJE na `false` — nativní strana nic
      // neřekla, tak nemáme co tvrdit.
      return await _channel.invokeMethod<bool>(method);
    } catch (e) {
      // Chybějící plugin (unit testy / iOS / background isolát) i nativní
      // chyba = „NEVÍME". Ne „je to vypnuté".
      debugPrint('[AlarmDnd] $method selhalo: $e');
      return null;
    }
  }

  @override
  Future<bool?> isPolicyAccessGranted() => _callBool('isPolicyAccessGranted');

  @override
  Future<bool?> openPolicyAccessSettings() =>
      _callBool('openPolicyAccessSettings');

  @override
  Future<bool?> ensureBypassChannel() => _callBool('ensureBypassChannel');

  @override
  Future<bool?> isBypassChannelReady() => _callBool('isBypassChannelReady');

  @override
  Future<Map<String, Object?>?> channelAudibility(String channelId) async {
    try {
      final raw = await _channel.invokeMethod<Map<dynamic, dynamic>>(
        'channelAudibility',
        <String, Object?>{'channelId': channelId},
      );
      if (raw == null) return null;
      return <String, Object?>{
        for (final e in raw.entries) e.key.toString(): e.value,
      };
    } catch (e) {
      // Starší nativní strana / jiný isolát = „NEVÍME", ne „ztlumeno".
      debugPrint('[AlarmDnd] channelAudibility selhalo: $e');
      return null;
    }
  }

  @override
  Future<bool?> openChannelSettings(String channelId) async {
    try {
      return await _channel.invokeMethod<bool>(
        'openChannelSettings',
        <String, Object?>{'channelId': channelId},
      );
    } catch (e) {
      debugPrint('[AlarmDnd] openChannelSettings selhalo: $e');
      return null;
    }
  }
}

/// Snímek stavu pro UI. Nic v něm není „možná" — každé pole je zjištěný fakt.
@immutable
class AlarmDndStatus {
  const AlarmDndStatus({
    required this.wanted,
    required this.policyGranted,
    required this.channelReady,
    required this.lowChannelId,
    this.platformKnown = true,
    this.channelAudible,
    this.notificationsEnabled,
  });

  /// Chce uživatel, aby hypo alarm přebíjel Nerušit? (přepínač v Nastavení)
  final bool wanted;

  /// Má aplikace udělený přístup k politice Nerušit?
  final bool policyGranted;

  /// Existuje kanál, který PROKAZATELNĚ přebíjí Nerušit?
  final bool channelReady;

  /// ID kanálu, na kterém se bude hypo alarm reálně zobrazovat.
  final String lowChannelId;

  /// Odpověděl nativní kanál? `false` = stav Nerušit se NEPODAŘILO zjistit.
  ///
  /// [policyGranted] i [channelReady] jsou v takovém případě jen fail-safe
  /// `false` pro UI (radši ukázat „nefunguje" než falešnou zelenou), ale
  /// **do dohledu se v takovém případě musí poslat `null`** — viz
  /// [policyGrantedOrUnknown] / [activeOrUnknown].
  final bool platformKnown;

  /// M45 (2026-09-25): může kanál hypo alarmu ([lowChannelId]) vůbec zaznít?
  ///
  /// `false` = doložený fakt, že je v systému ztlumený (důležitost pod
  /// „Vysoká", bez zvuku, nebo vypnutá oznámení celé aplikace).
  /// `null` = nevíme (kanál ještě neexistuje, nativní strana neodpověděla).
  /// ⛔ Slouží JEN k zobrazení varování — nic se podle toho nepřepíná.
  final bool? channelAudible;

  /// Jsou oznámení aplikace v systému zapnutá? `null` = nevíme.
  final bool? notificationsEnabled;

  /// Ukázat červené varování „Kanál hypo alarmu je v systému ztlumený"?
  /// Jen při DOLOŽENÉM ztlumení — „nevíme" varování neukazuje.
  bool get channelMuted => channelAudible == false;

  /// Přebíjí hypo alarm právě teď Nerušit?
  bool get active => wanted && channelReady;

  /// Přebíjí hypo alarm Nerušit? `null` = nevíme.
  ///
  /// Když uživatel bypass NECHCE, je `false` doložený fakt (přání čteme
  /// z prefs, ne z kanálu) — „nevíme" se vrací jen tam, kde opravdu nevíme.
  bool? get activeOrUnknown => !wanted ? false : (platformKnown ? active : null);

  /// Má aplikace přístup k politice Nerušit? `null` = nevíme.
  bool? get policyGrantedOrUnknown => platformKnown ? policyGranted : null;

  /// Uživatel to chce, ale nefunguje to → v UI je potřeba říct proč.
  bool get needsPermission => wanted && !policyGranted;
}

/// Pravidla + perzistence pro „hypo alarm přebíjí Nerušit".
class AlarmDndService {
  AlarmDndService._();

  /// Přání uživatele (přepínač v Nastavení). Chybí = nikdy nerozhodl →
  /// [defaultEnabled].
  static const String prefEnabled = 'alarm_bypass_dnd';

  /// Výchozí stav pro nerozhodnutého uživatele: ZAPNUTO. Alarm, který
  /// Nerušit umlčí, je alarm, který neexistuje.
  static const bool defaultEnabled = true;

  /// Výsledek poslední [refresh] — ID kanálu pro hypo alarm. Tenhle klíč je
  /// jediný most do background isolátu (ten na MethodChannel nedosáhne).
  static const String prefLowChannelId = 'alarm_low_channel_id';

  /// Původní kanál hypo alarmu. Založený bez bypassu a už se to nezmění
  /// (viz doc nahoře) — slouží jako stav „vypnuto".
  static const String legacyLowChannelId = 'cgm_alarm_low';

  /// Nový kanál hypo alarmu s `setBypassDnd(true)`.
  /// ⚠️ ID se NESMÍ recyklovat: kdyby vznikl bez bypassu, zůstane bez něj
  /// napořád (i po smazání a znovuzaložení).
  static const String bypassLowChannelId = 'cgm_alarm_low_dnd';

  /// ⛔ ÚPLNÝ seznam kanálů, které smí přebít Nerušit. Jednoprvkový záměrně —
  /// viz „Rozsah: JEN hypoglykémie" v doc nahoře. Test to hlídá.
  static const Set<String> dndBypassChannels = <String>{bypassLowChannelId};

  /// Je [channelId] kanál hypo alarmu (ať už s bypassem, nebo bez)?
  /// Používá se tam, kde se z ID odvozuje důležitost/kategorie notifikace.
  static bool isLowAlarmChannel(String channelId) =>
      channelId == legacyLowChannelId || channelId == bypassLowChannelId;

  /// `NotificationManager.IMPORTANCE_HIGH` (Android). Pod ní kanál nevyskočí
  /// a od „Tichý" (LOW = 2) ani nezazní.
  static const int androidImportanceHigh = 4;

  /// M45 — ČISTÉ ROZHODNUTÍ: může kanál hypo alarmu zaznít?
  ///
  /// * `false`, když je doloženo cokoli z: oznámení appky vypnutá,
  ///   důležitost kanálu < [androidImportanceHigh], kanál bez zvuku;
  /// * `null` (nevíme), když kanál neexistuje (plugin ho založí sám při
  ///   prvním alarmu s důležitostí max) nebo chybí některý údaj;
  /// * jinak `true`.
  static bool? evaluateChannelAudible({
    required bool? notificationsEnabled,
    required bool channelExists,
    required int? importance,
    required bool? hasSound,
  }) {
    if (notificationsEnabled == false) return false;
    if (!channelExists) return null;
    if (importance != null && importance < androidImportanceHigh) return false;
    if (hasSound == false) return false;
    if (notificationsEnabled == null || importance == null || hasSound == null) {
      return null;
    }
    return true;
  }

  /// Totéž nad syrovou mapou z nativní strany (`AlarmDndChannel.kt`
  /// `channelAudibility`). `null` mapa = nevíme.
  static bool? channelAudibleFromFacts(Map<String, Object?>? facts) {
    if (facts == null) return null;
    final enabled = facts['notificationsEnabled'];
    final importance = facts['importance'];
    final hasSound = facts['hasSound'];
    return evaluateChannelAudible(
      notificationsEnabled: enabled is bool ? enabled : null,
      channelExists: facts['exists'] == true,
      importance: importance is num ? importance.toInt() : null,
      hasSound: hasSound is bool ? hasSound : null,
    );
  }

  /// Chce uživatel bypass? (klíč chybí = nikdy nerozhodl → [defaultEnabled])
  static bool wantsBypass(SharedPreferences prefs) =>
      prefs.getBool(prefEnabled) ?? defaultEnabled;

  /// ČISTÉ ROZHODNUTÍ: na kterém kanálu se má hypo alarm zobrazit.
  ///
  /// Fail-safe směrem k „alarm se aspoň zobrazí": když bypass kanál není
  /// prokazatelně připravený, použije se původní kanál — ten na zařízení
  /// existuje vždy (a plugin ho v nejhorším založí sám).
  @visibleForTesting
  static String resolveLowChannelId({
    required bool wanted,
    required bool bypassReady,
  }) =>
      (wanted && bypassReady) ? bypassLowChannelId : legacyLowChannelId;

  /// ID kanálu pro hypo alarm — čtení z prefs, bezpečné i v background isolátu.
  ///
  /// Neznámou/poškozenou hodnotu ignoruje a vrací původní kanál. Nikdy nehází.
  static String lowAlarmChannelId(SharedPreferences prefs) {
    try {
      final stored = prefs.getString(prefLowChannelId);
      if (stored == bypassLowChannelId) {
        // Druhá pojistka: i kdyby v prefs zůstala stará hodnota po vypnutí
        // přepínače, přání uživatele má přednost.
        return wantsBypass(prefs) ? bypassLowChannelId : legacyLowChannelId;
      }
      return legacyLowChannelId;
    } catch (_) {
      return legacyLowChannelId;
    }
  }

  /// Zjisti skutečný stav, dorovnej nativní kanál a ulož výsledek do prefs.
  ///
  /// Volat z HLAVNÍHO isolátu (start aplikace, obrazovka Nastavení).
  /// Nikdy nehází — nejhorší možný výsledek je „chová se jako dosud".
  static Future<AlarmDndStatus> refresh({AlarmDndPlatform? platform}) async {
    final p = platform ?? const MethodChannelAlarmDndPlatform();
    bool? granted;
    bool? ready;
    var wanted = defaultEnabled;
    SharedPreferences? prefs;
    try {
      prefs = await SharedPreferences.getInstance();
      wanted = wantsBypass(prefs);
    } catch (e) {
      debugPrint('[AlarmDnd] prefs nedostupné: $e');
    }
    try {
      granted = await p.isPolicyAccessGranted();
      // ⭐ 2026-09-01: POŘADÍ „nejdřív oprávnění, teprve pak kanál" je od téhle
      // změny vynucené i tady v Dartu, ne jen v `AlarmDndChannel.kt`.
      //
      // PROČ dvakrát: `ensureBypassChannel` je JEDINÁ nevratná operace v celé
      // téhle cestě — kanál založený bez oprávnění dostane natrvalo
      // `bypassDnd=false` a nespraví ho smazání ani nové APK, jen nové ID.
      // Nativní strážce zůstává (je poslední instance), ale od chvíle, kdy
      // tuhle metodu volá i onboarding wizard, se na ni dívá víc cest — a
      // jediné místo, kde by šlo pořadí porušit, má být viditelné v jazyce,
      // ve kterém se ta cesta píše.
      //
      // ⛔ `granted == null` (nativní kanál neodpověděl) se chová jako „ne":
      // zakládat nevratnou věc na základě odpovědi, kterou jsme nedostali,
      // je přesně ta chyba, kterou se tenhle soubor snaží nedělat.
      if (wanted && granted == true) {
        // Zakládá jen když to má smysl; jinak jen přečte skutečnost.
        ready = await p.ensureBypassChannel();
      } else {
        ready = await p.isBypassChannelReady();
      }
    } catch (e) {
      debugPrint('[AlarmDnd] refresh selhal: $e');
    }
    // Fail-safe pro UI a pro volbu kanálu: neznámo se chová jako „nefunguje"
    // (hypo alarm pak jde původním kanálem, který na zařízení existuje vždy).
    final platformKnown = granted != null && ready != null;
    final grantedSafe = granted ?? false;
    final readySafe = ready ?? false;
    final id = resolveLowChannelId(wanted: wanted, bypassReady: readySafe);
    // M45 (2026-09-25): je kanál, na kterém hypo alarm REÁLNĚ poběží,
    // v systému ztlumený? Jen čteme (⛔ nic neměníme). Platforma bez
    // [AlarmChannelAudibilityPlatform] → `null` = nevíme, žádné varování.
    bool? audible;
    bool? notificationsEnabled;
    // (Explicitní přetypování: `AlarmChannelAudibilityPlatform` není podtyp
    //  `AlarmDndPlatform`, takže `is` proměnnou sám nepovýší.)
    if (p is AlarmChannelAudibilityPlatform) {
      final audibility = p as AlarmChannelAudibilityPlatform;
      try {
        final facts = await audibility.channelAudibility(id);
        audible = channelAudibleFromFacts(facts);
        final ne = facts?['notificationsEnabled'];
        notificationsEnabled = ne is bool ? ne : null;
      } catch (e) {
        debugPrint('[AlarmDnd] stav kanálu nezjištěn: $e');
      }
    }
    final status = AlarmDndStatus(
      wanted: wanted,
      policyGranted: grantedSafe,
      channelReady: readySafe,
      lowChannelId: id,
      platformKnown: platformKnown,
      channelAudible: audible,
      notificationsEnabled: notificationsEnabled,
    );
    try {
      await prefs?.setString(prefLowChannelId, id);
    } catch (e) {
      debugPrint('[AlarmDnd] zápis kanálu selhal: $e');
    }
    // ⭐ 2026-09-01: MOST DO PROVOZNÍHO TEPU je tady, a jen tady.
    //
    // Dřív ho plnil výhradně start aplikace, takže přepnutí přepínače
    // v Nastavení se do dohledu nepromítlo VŮBEC — server dostával hodnotu
    // z posledního startu appky a hlásil `dnd_may_silence` nad telefonem,
    // kde bypass fungoval. Tenhle `refresh()` je jediné místo v repu, které
    // stav Nerušit zjišťuje; když ho zapíše ono, nemůže žádná cesta
    // (start / otevření Nastavení / přepnutí / návrat ze systému) most minout.
    //
    // ⛔ Do dohledu jde `null`, když kanál neodpověděl — ne `false`.
    if (prefs != null) {
      await MonitorHeartbeatReporter.cacheDndState(
        prefs,
        policyGranted: status.policyGrantedOrUnknown,
        bypassActive: status.activeOrUnknown,
      );
    }
    return status;
  }

  /// Přepni přání uživatele a rovnou dorovnej stav. Vrací nový stav.
  static Future<AlarmDndStatus> setEnabled(
    bool value, {
    AlarmDndPlatform? platform,
  }) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(prefEnabled, value);
    } catch (e) {
      debugPrint('[AlarmDnd] uložení přepínače selhalo: $e');
    }
    return refresh(platform: platform);
  }

  /// M45: otevři systémové nastavení kanálu hypo alarmu [channelId]
  /// (⛔ jen otevřít — uživatel si zvuk/důležitost zapne sám).
  static Future<bool> openLowChannelSettings(
    String channelId, {
    AlarmDndPlatform? platform,
  }) async {
    final p = platform ?? const MethodChannelAlarmDndPlatform();
    if (p is! AlarmChannelAudibilityPlatform) return false;
    final audibility = p as AlarmChannelAudibilityPlatform;
    try {
      return await audibility.openChannelSettings(channelId) ?? false;
    } catch (e) {
      debugPrint('[AlarmDnd] otevření nastavení kanálu selhalo: $e');
      return false;
    }
  }

  /// Otevři systémové nastavení, kde se uděluje přístup k politice Nerušit.
  static Future<bool> openPolicySettings({AlarmDndPlatform? platform}) async {
    final p = platform ?? const MethodChannelAlarmDndPlatform();
    try {
      return await p.openPolicyAccessSettings() ?? false;
    } catch (e) {
      debugPrint('[AlarmDnd] otevření nastavení selhalo: $e');
      return false;
    }
  }
}
