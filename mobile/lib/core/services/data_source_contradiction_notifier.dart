// Notifikace „{label}: data chodí, ale máte je vypnuté" (2026-09).
//
// Server v `GET/PUT /api/v1/data-sources` posílá `receiving_anyway=true`, když
// uživatel zdroj označil `dont_use` / `pause`, a přesto z něj chodí čerstvá
// data, která dorazila AŽ PO jeho volbě. Řádek v hubu
// (`_ReceivingAnywayNotice` v `health_hub_page.dart`) to ukáže jen tomu, kdo
// hub otevře. Tahle služba to řekne i ostatním — ⭐ JEDNOU, tiše, ve dne.
//
// ⛔⛔ TOHLE NENÍ ALARM. Appka v noci budí člověka při hypoglykémii a tahle
//    služba se té cesty NESMÍ dotknout:
//    • vlastní kanál `data_source_contradiction` s `Importance.low`, ⛔ bez
//      zvuku, ⛔ bez vibrace, ⛔ bez DND bypassu, ⛔ bez full-screen intentu;
//    • LOGIKA běží JEN v popředí (dashboard + hub), ⛔ nikdy z
//      `background_cgm_service.dart`, kde běží alarmy, watchdog i FGS;
//    • každý vstup je zabalený v try/catch — ⛔ nic odsud nesmí uniknout do
//      volajícího (dashboard, na kterém visí glykémie).
//
// ⭐ M-03 (2026-09-10): KANÁL JE SDÍLENÝ. Tentýž kanál (`channelId`,
//    [channel], [ensureChannel]) používá i `background_cgm_service.dart` pro
//    dvě informativní hlášky „{zdroj}: data nepřicházejí" a „{zdroj}: data
//    chybí". Dřív chodily na `cgm_foreground` (kanál glykémie — nešlo je
//    ztlumit, aniž by se ztlumila glykémie) a na `proactive_gentle` (tipy).
//    „Zdroj mlčí" i „zdroj mluví, ač nemá" jsou obě PROVOZNÍ informace
//    o zdrojích dat ⇒ pro uživatele je JEDEN kanál v nastavení Androidu
//    srozumitelnější než dva sourozenci. Proto se název kanálu rozšířil
//    z „Rozpory zdrojů dat" na „Zdroje dat" (⛔ ID, důležitost, zvuk ani
//    vibrace se NEZMĚNILY; Android při `createNotificationChannel` název
//    a popis existujícího kanálu aktualizuje, nic víc). Z pozadí se sem
//    sahá VÝHRADNĚ na konstanty a na [ensureChannel] — ⛔ ne na policy,
//    ⛔ ne na prefs, ⛔ ne na síť.
//
// 🔴 PROTI ŠUMU (půlka téhle služby). V tomhle projektu platí: varování nad
//    stavem, který uživatele netrápí, ⛔ není neškodné — je to trénink
//    ignorovat varování. Proto TŘI nezávislé brzdy (čistá logika
//    v [ContradictionPolicy], testovaná bez SDK):
//    1. ⭐ JEDNOU ZA EPIZODU. Epizoda = od chvíle, kdy rozpor naskočí, dokud
//       nespadne. Spadne-li a znovu naskočí, je to nová epizoda.
//    2. ⚠️ STROP: nejvýš jedna notifikace za zdroj za 30 dní — i kdyby
//       epizody blikaly. Strop přežívá konec epizody (drží se
//       `lastNotifiedAt`).
//    3. ⛔ NIKDY V NOCI (22:00–8:00): odloží se, ⛔ nezahodí — stav epizody se
//       nepřepne na „oznámeno" a příští vyhodnocení ve dne notifikaci pošle.
//    Navíc: kdo rozpor VIDĚL v hubu, notifikaci pro tu epizodu už nedostane
//    ([acknowledge]) — řádek v hubu je táž informace.
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/supply_monitor_service.dart'
    show SupplyMonitorService;
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Co se má se zdrojem udělat po vyhodnocení.
enum ContradictionAction {
  /// Nic — žádný rozpor, nebo už oznámeno, nebo strop.
  none,

  /// Poslat tichou notifikaci.
  notify,

  /// Rozpor je, ale je noc → odložit (⛔ ne zahodit) na příští denní běh.
  defer,
}

/// Stav JEDNOHO zdroje, jak si ho služba pamatuje mezi běhy (v prefs).
@immutable
class ContradictionSourceState {
  const ContradictionSourceState({
    this.episodeActive = false,
    this.episodeNotified = false,
    this.lastNotifiedAt,
    this.deferred = false,
  });

  /// Při posledním vyhodnocení byl rozpor (`receiving_anyway=true` + záměr
  /// `dont_use`/`pause`). `false` = epizoda skončila / žádná nebyla.
  final bool episodeActive;

  /// Tahle epizoda už byla oznámena (notifikací NEBO viděna v hubu).
  /// Resetuje se, když epizoda skončí.
  final bool episodeNotified;

  /// Kdy naposledy odešla NOTIFIKACE (⛔ ne „viděno v hubu"). ⭐ Přežívá
  /// konec epizody — je to kotva stropu 30 dní.
  final DateTime? lastNotifiedAt;

  /// Minulý běh připadl na noc a notifikace čeká na ráno. Používá se JEN
  /// k obejití brzdy GETu ([DataSourceContradictionNotifier.checkInterval]),
  /// ať odložená notifikace nečeká na ráno + dalších 6 h.
  final bool deferred;

  ContradictionSourceState copyWith({
    bool? episodeActive,
    bool? episodeNotified,
    DateTime? lastNotifiedAt,
    bool? deferred,
  }) =>
      ContradictionSourceState(
        episodeActive: episodeActive ?? this.episodeActive,
        episodeNotified: episodeNotified ?? this.episodeNotified,
        lastNotifiedAt: lastNotifiedAt ?? this.lastNotifiedAt,
        deferred: deferred ?? this.deferred,
      );

  Map<String, dynamic> toJson() => <String, dynamic>{
        'episode_active': episodeActive,
        'episode_notified': episodeNotified,
        'last_notified_ms': lastNotifiedAt?.millisecondsSinceEpoch,
        'deferred': deferred,
      };

  /// ⭐ Tolerantně: cokoli, co není přesně očekávaný typ, se bere jako
  /// „nevíme" = výchozí hodnota. ⛔ Nikdy výjimka — poškozený záznam v prefs
  /// nesmí shodit dashboard.
  factory ContradictionSourceState.fromJson(Object? raw) {
    if (raw is! Map) return const ContradictionSourceState();
    final ms = raw['last_notified_ms'];
    return ContradictionSourceState(
      episodeActive: raw['episode_active'] == true,
      episodeNotified: raw['episode_notified'] == true,
      lastNotifiedAt: ms is int
          ? DateTime.fromMillisecondsSinceEpoch(ms)
          : (ms is num ? DateTime.fromMillisecondsSinceEpoch(ms.toInt()) : null),
      deferred: raw['deferred'] == true,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is ContradictionSourceState &&
      other.episodeActive == episodeActive &&
      other.episodeNotified == episodeNotified &&
      other.lastNotifiedAt == lastNotifiedAt &&
      other.deferred == deferred;

  @override
  int get hashCode =>
      Object.hash(episodeActive, episodeNotified, lastNotifiedAt, deferred);

  @override
  String toString() =>
      'ContradictionSourceState(active=$episodeActive, notified=$episodeNotified, '
      'last=$lastNotifiedAt, deferred=$deferred)';
}

/// Výsledek [ContradictionPolicy.decide]: co udělat + nový stav k uložení.
@immutable
class ContradictionDecision {
  const ContradictionDecision(this.action, this.next);

  final ContradictionAction action;
  final ContradictionSourceState next;
}

/// ⭐ ČISTÁ rozhodovací logika — žádné I/O, žádné widgety, žádná síť.
/// Testy: `test/core/services/data_source_contradiction_policy_test.dart`.
class ContradictionPolicy {
  ContradictionPolicy._();

  /// ⚠️ Strop: nejvýš jedna notifikace za zdroj za 30 dní.
  static const Duration cap = Duration(days: 30);

  /// Noční okno [nightStartHour, 24) ∪ [0, nightEndHour) — místní čas.
  /// ⭐ Projekt nemá společné „tiché okno" pro ne-alarmové notifikace
  /// (jen ad-hoc `h >= 18 && h < 22` u nočního hypo vzorce), proto tu je
  /// jednoduché vlastní: ⛔ neposílat 22:00–8:00, odložit na ráno.
  static const int nightStartHour = 22;
  static const int nightEndHour = 8;

  /// `true` mezi 22:00 a 7:59:59 místního času.
  static bool isNight(DateTime now) =>
      now.hour >= nightStartHour || now.hour < nightEndHour;

  /// Rozhodni pro jeden zdroj.
  ///
  /// [contradiction] = server poslal `receiving_anyway=true` A appka rozumí
  /// záměru (`dont_use`/`pause`) — tedy přesně to, co hub kreslí
  /// (`DataSourceReceivingNotice.forSource(...) != none`).
  static ContradictionDecision decide({
    required bool contradiction,
    required ContradictionSourceState prev,
    required DateTime now,
  }) {
    if (!contradiction) {
      // Konec epizody (nebo žádná nebyla). ⭐ `lastNotifiedAt` se DRŽÍ —
      // strop 30 dní má přežít blikání epizod, jinak by byl k ničemu.
      return ContradictionDecision(
        ContradictionAction.none,
        ContradictionSourceState(lastNotifiedAt: prev.lastNotifiedAt),
      );
    }

    // Rozpor trvá a tahle epizoda už byla oznámena ⇒ mlčet.
    if (prev.episodeActive && prev.episodeNotified) {
      return ContradictionDecision(
        ContradictionAction.none,
        prev.copyWith(deferred: false),
      );
    }

    // Strop: od poslední NOTIFIKACE neuplynulo 30 dní ⇒ mlčet, ale epizodu
    // ⛔ NEoznačit jako oznámenou — když rozpor přetrvá i po vypršení stropu,
    // uživatel se o něm má dozvědět (strop je brzda, ne guma).
    // 🪤 Záporný rozdíl (hodiny posunuté zpět) spadne sem taky = bezpečná
    //    strana (radši méně notifikací).
    final last = prev.lastNotifiedAt;
    if (last != null && now.difference(last) < cap) {
      return ContradictionDecision(
        ContradictionAction.none,
        prev.copyWith(
          episodeActive: true,
          episodeNotified: false,
          deferred: false,
        ),
      );
    }

    // Noc ⇒ odložit. Epizoda běží, ale NENÍ oznámená — ráno se vyhodnotí
    // znovu a (pokud rozpor trvá) pošle.
    if (isNight(now)) {
      return ContradictionDecision(
        ContradictionAction.defer,
        prev.copyWith(
          episodeActive: true,
          episodeNotified: false,
          deferred: true,
        ),
      );
    }

    return ContradictionDecision(
      ContradictionAction.notify,
      ContradictionSourceState(
        episodeActive: true,
        episodeNotified: true,
        lastNotifiedAt: now,
      ),
    );
  }

  /// Uživatel rozpor VIDĚL v hubu (řádek `_ReceivingAnywayNotice`) ⇒ epizoda
  /// se označí za oznámenou BEZ notifikace. ⭐ `lastNotifiedAt` se nemění —
  /// strop se počítá jen ze skutečně odeslaných notifikací.
  static ContradictionSourceState acknowledge({
    required bool contradiction,
    required ContradictionSourceState prev,
  }) {
    if (!contradiction) {
      return ContradictionSourceState(lastNotifiedAt: prev.lastNotifiedAt);
    }
    return prev.copyWith(
      episodeActive: true,
      episodeNotified: true,
      deferred: false,
    );
  }
}

/// Popředí: načte zdroje, rozhodne přes [ContradictionPolicy], pošle tichou
/// notifikaci a uloží stav. Všechno fail-open.
class DataSourceContradictionNotifier {
  DataSourceContradictionNotifier._();

  // ⭐ SAMOSTATNÝ kanál — ⛔ ne `cgm_foreground`, ⛔ ne žádný alarmový.
  // ⚠️ ID zůstává historické (`data_source_contradiction`) — kanál je od
  //    M-03 (2026-09-10) společný pro VŠECHNY provozní hlášky o zdrojích dat
  //    (výpadek + rozpor), viz hlavička souboru. ⛔ ID neměnit: Android by
  //    založil druhý kanál a uživatelovo ztlumení toho starého by přestalo
  //    platit.
  static const String channelId = 'data_source_contradiction';
  static const String channelName = 'Zdroje dat';
  static const String channelDesc =
      'Tichá provozní upozornění na zdroje dat: zdroj mlčí, nebo posílá '
      'data, ač je vypnutý';

  /// ⭐ JEDINÁ definice vlastností kanálu — používá ji [ensureChannel] tady
  /// i `BackgroundCgmService` (M-03). Dvě kopie téhož literálu = dvě pravdy,
  /// a přesně tak v tomhle projektu vznikají tiché rozjezdy.
  /// ⛔ `Importance.low`, ⛔ bez zvuku, ⛔ bez vibrace — hlídá to
  /// `test/core/services/data_source_channel_test.dart`.
  static const AndroidNotificationChannel channel = AndroidNotificationChannel(
    channelId,
    channelName,
    description: channelDesc,
    importance: Importance.low,
    playSound: false,
    enableVibration: false,
  );

  /// Base notif ID. Konkrétní id = base + (hash klíče zdroje % 100) → jeden
  /// tile per zdroj, nekoliduje s pizza=30, bp=42, watchdog=43,
  /// appointment=50/51, proaktivní 320–323, post-meal 1000+, dose=4500,
  /// zásoby 5200–5299, senzor 6100+.
  static const int notifIdBase = 5400;

  /// Brzda GETu z dashboardu: nejvýš jednou za 6 h (obejde ji jen odložená
  /// noční notifikace, viz [ContradictionSourceState.deferred]). Rozpor
  /// ⛔ není urgentní — stačí, že si ho appka všimne, až ji uživatel otevře.
  static const Duration checkInterval = Duration(hours: 6);

  static const String _path = '/api/v1/data-sources';

  /// Notif ID pro zdroj [key] — deterministické (Dart `String.hashCode` je
  /// stabilní napříč běhy), takže druhá notifikace téhož zdroje nahradí tile.
  @visibleForTesting
  static int notifIdFor(String key) => notifIdBase + (key.hashCode.abs() % 100);

  // ── Vstup 1: dashboard (studený start + návrat do popředí) ────────────────

  /// Zavolat z popředí (dashboard). Brzda 6 h, GET přímo přes Dio (⭐ schválně
  /// ⛔ ne přes `DataSourcesApiClient.fetchDataSources`, která po úspěchu VŽDY
  /// přepíše cache záměrů — a to je race N-3 s PUTem z wizardu; tahle služba
  /// cache záměrů nepotřebuje a nemá na ni sahat). Nikdy nehází.
  static Future<void> checkFromServer({
    FlutterLocalNotificationsPlugin? plugin,
    DateTime? now,
  }) async {
    try {
      final getIt = GetIt.instance;
      if (!getIt.isRegistered<ApiClient>()) return;
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final nowT = now ?? DateTime.now();
      final states = readStates(prefs);
      if (!shouldCheckNow(
        lastCheckAt: _readLastCheck(prefs),
        states: states,
        now: nowT,
      )) {
        return;
      }
      // Write-ahead: i když GET selže, další pokus až za 6 h — ⛔ žádné
      // bušení do serveru při každém přepnutí okna, když je server dole.
      await prefs.setInt(
        PrefKeys.dataSourceContradictionLastCheck,
        nowT.millisecondsSinceEpoch,
      );
      final resp = await getIt<ApiClient>().dio.get<Map<String, dynamic>>(_path);
      final sources = DataSource.listFromResponse(resp.data);
      await evaluate(sources, plugin: plugin, now: nowT);
    } catch (e) {
      debugPrint('[SourceContradiction] checkFromServer selhal (fail-open): $e');
    }
  }

  /// Čistá brzda: běžet, když nikdy neběželo, nebo uplynulo ≥ 6 h, nebo
  /// existuje odložená (noční) notifikace a teď už není noc.
  @visibleForTesting
  static bool shouldCheckNow({
    required DateTime? lastCheckAt,
    required Map<String, ContradictionSourceState> states,
    required DateTime now,
  }) {
    if (lastCheckAt == null) return true;
    final elapsed = now.difference(lastCheckAt);
    // 🪤 Záporný rozdíl (hodiny posunuté zpět) ⇒ brzda by držela „navždy"
    //    → radši spustit.
    if (elapsed.isNegative || elapsed >= checkInterval) return true;
    final anyDeferred = states.values.any((s) => s.deferred);
    return anyDeferred && !ContradictionPolicy.isNight(now);
  }

  // ── Vstup 2: hub (uživatel řádek VIDÍ) ────────────────────────────────────

  /// Hub po úspěšném GET/PUT: rozpor, který uživatel právě vidí, se označí
  /// za oznámený (⛔ bez notifikace). Nikdy nehází.
  static Future<void> acknowledgeSeen(List<DataSource> sources) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final states = readStates(prefs);
      final next = <String, ContradictionSourceState>{...states};
      for (final s in sources) {
        next[s.key] = ContradictionPolicy.acknowledge(
          contradiction: _isContradiction(s),
          prev: states[s.key] ?? const ContradictionSourceState(),
        );
      }
      await writeStates(prefs, _pruneEnded(next));
    } catch (e) {
      debugPrint('[SourceContradiction] acknowledgeSeen selhal (fail-open): $e');
    }
  }

  // ── Jádro ─────────────────────────────────────────────────────────────────

  /// Vyhodnoť seznam zdrojů: rozhodni per zdroj, pošli, ulož stav.
  /// Nikdy nehází.
  static Future<void> evaluate(
    List<DataSource> sources, {
    FlutterLocalNotificationsPlugin? plugin,
    DateTime? now,
  }) async {
    try {
      final nowT = now ?? DateTime.now();
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final states = readStates(prefs);
      final next = <String, ContradictionSourceState>{...states};

      final toNotify = <DataSource>[];
      for (final s in sources) {
        final decision = ContradictionPolicy.decide(
          contradiction: _isContradiction(s),
          prev: states[s.key] ?? const ContradictionSourceState(),
          now: nowT,
        );
        next[s.key] = decision.next;
        if (decision.action == ContradictionAction.notify) toNotify.add(s);
        if (decision.action == ContradictionAction.defer) {
          debugPrint('[SourceContradiction] ${s.key}: noc → odloženo na ráno');
        }
      }

      if (toNotify.isNotEmpty) {
        final notifications = plugin ?? FlutterLocalNotificationsPlugin();
        await ensureChannel(notifications);
        final l10n = await _l10n(prefs);
        for (final s in toNotify) {
          final shown = await _show(notifications, l10n, s);
          if (!shown) {
            // Zobrazení selhalo (např. chybí oprávnění) ⇒ ⛔ nepředstírat, že
            // se oznámilo — epizoda zůstane neoznámená a strop se nezačne
            // počítat; zkusí se příště.
            // 🪤 `copyWith(lastNotifiedAt: null)` by hodnotu NEvymazal (`??`),
            //    proto se stav skládá znovu explicitně z PŮVODNÍHO stropu.
            next[s.key] = ContradictionSourceState(
              episodeActive: true,
              lastNotifiedAt: states[s.key]?.lastNotifiedAt,
            );
          }
        }
      }

      await writeStates(prefs, _pruneEnded(next));
    } catch (e) {
      debugPrint('[SourceContradiction] evaluate selhal (fail-open): $e');
    }
  }

  /// Stejná brána jako řádek v hubu: `receiving_anyway=true` A záměr
  /// `dont_use`/`pause`. `use`/`null` ⇒ žádný rozpor (nemá smysl říkat „máte
  /// to vypnuté", když nevíme, že to je vypnuté).
  static bool _isContradiction(DataSource s) =>
      s.receivingNotice != DataSourceReceivingNotice.none;

  /// Zdroje bez epizody a bez stropu se z mapy vyhodí, ať prefs nerostou
  /// (klíče zdrojů přicházejí ze serveru a mohou přibývat/mizet).
  static Map<String, ContradictionSourceState> _pruneEnded(
    Map<String, ContradictionSourceState> m,
  ) =>
      <String, ContradictionSourceState>{
        for (final e in m.entries)
          if (e.value.episodeActive ||
              e.value.lastNotifiedAt != null ||
              e.value.deferred)
            e.key: e.value,
      };

  static Future<bool> _show(
    FlutterLocalNotificationsPlugin notifications,
    AppLocalizations l10n,
    DataSource s,
  ) async {
    try {
      final title = l10n.sourceContradictionNotifTitle(s.label);
      final body = l10n.sourceContradictionNotifBody;
      // N-READ (2026-08): rozbalitelný text + histId v payloadu + historie.
      // Klik na tělo otevře appku a MainScaffold ukáže plný text (obecná
      // cesta v `handleNotificationTap` (`notification_service.dart`), žádný
      // vlastní router).
      final histId = NotificationCenter.newId();
      final payload = NotificationCenter.payloadFor(
        histId,
        base: <String, dynamic>{
          'kind': 'data_source_contradiction',
          'source_key': s.key,
        },
      );
      await notifications.show(
        notifIdFor(s.key),
        title,
        body,
        NotificationDetails(
          android: AndroidNotificationDetails(
            channelId,
            channelName,
            channelDescription: channelDesc,
            // ⭐ TICHÉ A NENALÉHAVÉ — viz hlavička souboru. ⛔ Žádný
            //    `fullScreenIntent`, ⛔ žádný `audioAttributesUsage` alarmu.
            importance: Importance.low,
            priority: Priority.low,
            playSound: false,
            enableVibration: false,
            styleInformation: NotificationCenter.bigText(title, body),
          ),
        ),
        payload: payload,
      );
      await NotificationCenter.record(
        id: histId,
        type: channelId,
        title: title,
        body: body,
        payload: payload,
      );
      debugPrint('[SourceContradiction] notifikace odeslána: ${s.key}');
      return true;
    } catch (e) {
      debugPrint('[SourceContradiction] show selhal: $e');
      return false;
    }
  }

  /// Jazyk bez BuildContextu — stejný vzor jako `SupplyMonitorService`:
  /// `UserSettingsService` (hlavní isolát), fallback zrcadlo v prefs, pak 'cs'.
  static Future<AppLocalizations> _l10n(SharedPreferences prefs) async {
    String lang = 'cs';
    try {
      lang = await GetIt.instance<UserSettingsService>().getLanguage();
    } catch (_) {
      lang = prefs.getString(SupplyMonitorService.kLangKey) ?? 'cs';
    }
    const supported = {'cs', 'en', 'sk'};
    return lookupAppLocalizations(Locale(supported.contains(lang) ? lang : 'cs'));
  }

  /// Idempotentní založení kanálu (Android `createNotificationChannel` je
  /// upsert; u existujícího kanálu se aktualizuje jen název/popis, důležitost
  /// ani zvuk ne). ⛔ Nesahá na žádný jiný kanál. ⛔ Nikdy nehází.
  ///
  /// Vrací `true`, když kanál na Androidu PROKAZATELNĚ existuje (volání
  /// prošlo). `false` = iOS / plugin bez Android implementace / výjimka.
  /// ⭐ M-03: `BackgroundCgmService` podle toho rozhoduje fail-open — když
  /// kanál nejde založit, hláška o výpadku odejde na kanálu jako dosud,
  /// ⛔ nesmí zmizet. Volající tady v popředí návratovou hodnotu ignorují
  /// (chování beze změny).
  static Future<bool> ensureChannel(
    FlutterLocalNotificationsPlugin plugin,
  ) async {
    try {
      final android = plugin.resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin>();
      if (android == null) return false;
      await android.createNotificationChannel(channel);
      return true;
    } catch (_) {
      // best-effort — iOS / chyba ⇒ jen nevytvoříme kanál.
      return false;
    }
  }

  // ── Perzistence — JEDEN JSON klíč per účel, ⛔ nikdy víc klíčů ───────────

  /// `{key: stateJson}`. Poškozený JSON ⇒ prázdná mapa (⭐ = „nevíme" ⇒ chová
  /// se jako první běh: notifikuje nejvýš jednou a strop se začne počítat).
  @visibleForTesting
  static Map<String, ContradictionSourceState> readStates(
    SharedPreferences prefs,
  ) {
    final raw = prefs.getString(PrefKeys.dataSourceContradictionState);
    if (raw == null || raw.isEmpty) return <String, ContradictionSourceState>{};
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map) return <String, ContradictionSourceState>{};
      final out = <String, ContradictionSourceState>{};
      for (final e in decoded.entries) {
        final k = e.key;
        if (k is! String || k.isEmpty) continue;
        out[k] = ContradictionSourceState.fromJson(e.value);
      }
      return out;
    } catch (e) {
      debugPrint('[SourceContradiction] stav nejde přečíst: $e');
      return <String, ContradictionSourceState>{};
    }
  }

  @visibleForTesting
  static Future<void> writeStates(
    SharedPreferences prefs,
    Map<String, ContradictionSourceState> states,
  ) async {
    final map = <String, dynamic>{
      for (final e in states.entries) e.key: e.value.toJson(),
    };
    await prefs.setString(
      PrefKeys.dataSourceContradictionState,
      jsonEncode(map),
    );
  }

  static DateTime? _readLastCheck(SharedPreferences prefs) {
    final ms = prefs.getInt(PrefKeys.dataSourceContradictionLastCheck);
    return ms == null ? null : DateTime.fromMillisecondsSinceEpoch(ms);
  }
}
