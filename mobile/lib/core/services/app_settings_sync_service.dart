import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/priorita_zdroju_server_sync.dart';
import 'package:mobile/core/services/user_settings_service.dart';

/// F3 (logging feature 2026-07): push LOKÁLNÍHO clusteru nastavení na server
/// přes `PUT /api/v1/app-settings` (body `{"settings": { ... }}`), aby bylo
/// chování uživatele reprodukovatelné per-user a živilo budoucí model.
///
/// API vzor mirroruje ProfileRepository.updateProfile (garmin_setup_page):
/// stejný AUTENTIZOVANÝ Dio (apiClient.dio s JWT interceptorem), fire-and-forget,
/// nikdy nevyhazuje.
///
/// ⚠️ BEZPEČNOST: NIKDY neposíláme tajemství — hesla/tokeny Libre (LLU),
/// Dexcom, biometrické přihlašovací údaje ani senzorové klíče Libre (UID/patch/
/// BLE PIN/adresa). Posílají se jen prahy/přepínače/UX + nesenzitivní source
/// prefs (viz [_buildSettingsMap]).
///
/// ⭐⭐ Pravidlo, ⛔ ne seznam: **adresa služby může nést token** (typicky
/// `https://…?token=…`), takže „je to jen URL" NENÍ důvod ji poslat.
///
/// 🗑️ 17. 9. 2026: z výčtu zmizely Nightscout URL, InfluxDB token/URL a
/// Home Assistant webhook — ta pole byla smazána celá.
/// 🪤 A stojí za zapamatování, PROČ tu byla: právě tenhle zákaz byl důkaz, že
/// je nikdo nečte — appka je uložila do trezoru a ⛔ neměla je kam poslat.
/// ⭐ Bezpečnostní pravidlo tak mimoděk odhalilo mrtvou funkci.
/// Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

/// Stav obnovy nastavení ze serveru. ⭐ Tři hodnoty, ne dvě — „nevíme" se
/// NESMÍ tvářit jako „v pořádku" (pravidlo pozitivní detekce).
enum AppSettingsRestoreState {
  /// Server odpověděl a jeho verzi nastavení už máme (nebo server nic nemá
  /// a lokální hodnoty jsou tedy jediná pravda). Prahy jsou ověřené.
  ok,

  /// Stažení se zkoušelo a SELHALO (offline, 401, 5xx). Prahy alarmů mohou
  /// být jen výchozí zástupky. ⛔ Nikdy to nezobrazuj jako „OK".
  problem,

  /// Stažení se ještě nikdy nezkusilo (čerstvá instalace před prvním syncem,
  /// nepřihlášený uživatel). Taky NE „OK".
  unknown,
}

/// Odpověď na otázku „jsou prahy alarmů opravdu ty uživatelovy?".
@immutable
class AppSettingsRestoreStatus {
  const AppSettingsRestoreStatus({
    required this.state,
    this.lastOkAt,
    this.lastAttemptAt,
    this.lastErrorCode,
    this.failures = 0,
    this.serverEmpty = false,
    this.seededKeys = const <String>[],
    this.poPrepnutiUctu = false,
    this.trezorNeobnoven = const <String>[],
  });

  final AppSettingsRestoreState state;
  final DateTime? lastOkAt;
  final DateTime? lastAttemptAt;

  /// Krátký TECHNICKÝ kód poslední chyby (`timeout`, `network`, `http_401`…).
  /// ⛔ Nikdy text výjimky — mohl by nést URL i token.
  final String? lastErrorCode;
  final int failures;

  /// Server odpověděl „nic pro tebe nemám" (404 / prázdný objekt). To je
  /// PLATNÁ odpověď, ne chyba: lokální hodnoty jsou jediná verze, jaká
  /// existuje, a je správné je nahrát nahoru.
  final bool serverEmpty;

  /// Klíče, jejichž lokální hodnota je jen VÝCHOZÍ ZÁSTUPKA zapsaná appkou
  /// (průvodce), ne vědomé rozhodnutí uživatele. Dokud je tenhle seznam
  /// neprázdný a [state] není `ok`, appka nesmí přepsat serverovou zálohu.
  final List<String> seededKeys;

  /// 🔴 AUD-02 (14. 9. 2026): na tomhle telefonu se přepnul účet a nastavení
  /// nového účtu se ještě nestáhlo. Do té doby platí VÝCHOZÍ prahy.
  final bool poPrepnutiUctu;

  /// ⭐ V4-OPRAVY (revize V4, nález 5): klíče z trezoru (`sensor_type`,
  /// `pen_type`, `glucose_unit`), které server měl, ale do telefonu se ani
  /// po [AppSettingsSyncService.maxNeuplnychObnov] pokusech nezapsaly
  /// (trvale rozbitý Keystore). Prahy alarmů se mezitím uvolnily (jsou
  /// v SharedPreferences, ne v trezoru) — tohle je HLASITÝ zbytek:
  /// ⛔ nikdy to nezobrazuj jako „vše v pořádku".
  final List<String> trezorNeobnoven;

  bool get isKnownGood => state == AppSettingsRestoreState.ok;

  /// „Mohou být prahy alarmů jiné, než si uživatel nastavil?"
  ///
  /// ⭐⭐ AUD-02 rozšířil tuhle otázku o druhou cestu, jak se do toho stavu
  /// dostat. Do 14. 9. odpověď stála **výhradně** na `seededKeys` — tedy na
  /// zástupkách, které zapisuje průvodce. Jenže po **přepnutí účtu** je
  /// seznam zástupek prázdný (patřil účtu A a smaže se s ním) a stav není
  /// `ok` ⇒ odpověď vyšla `false`, banner mlčel a — hůř — `push()` prošel
  /// a nahrál výchozí hodnoty do **serverové zálohy nového účtu**.
  ///
  /// ⇒ *Dvě různé cesty do téhož nebezpečného stavu potřebují dvě různá
  /// měřidla. ⛔ Jedno z nich nepozná druhou.*
  bool get thresholdsMayBeDefaults =>
      state != AppSettingsRestoreState.ok &&
      (seededKeys.isNotEmpty || poPrepnutiUctu);
}

/// 🧹 R11 (APK 1.48.0, 19. 11. 2026): pevná hodnota klíče `alarm_snooze_minutes`
/// v PUT `/api/v1/app-settings`. Nastavení v appce už není (nikdy nemělo
/// obrazovku, vždy výchozí 15); klíč zůstává kvůli kompatibilitě se serverem
/// (historie parametrů) a se staršími APK. ⛔ Žádná alarmová cesta ho nečte.
const int kAlarmSnoozeMinutesServer = 15;

class AppSettingsSyncService {
  AppSettingsSyncService({
    required Dio dio,
    required UserSettingsService settings,
  })  : _dio = dio,
        _settings = settings;

  final Dio _dio;
  final UserSettingsService _settings;

  static const _path = '/api/v1/app-settings';

  /// Debounce/throttle: neposílej častěji než jednou za [_minInterval],
  /// pokud není [force] (změna nastavení = force).
  static const _minInterval = Duration(minutes: 5);
  DateTime? _lastPush;

  Timer? _debounce;

  // ── Marker „profil se opravdu stáhl" (2026-09-02) ────────────────────────
  // ⭐ Aditivní SharedPreferences klíče, ŽÁDNÁ migrace. Na starší instalaci
  // prostě chybí → stav `unknown`, což je pravda.

  /// Čas posledního ÚSPĚŠNÉHO stažení (ms epoch). Chybí = nikdy neuspělo.
  static const String prefLastOkAtMs = 'app_settings_pull_ok_at_ms';

  /// 🔴 M42 (V1-C, 2026-09-25): serverové user_id účtu, KTERÉMU patří
  /// [prefLastOkAtMs]. Marker „stáhlo se" platí jen pro tentýž účet —
  /// ⛔ úspěch účtu A se nesmí tvářit jako úspěch účtu B. Chybí (starší
  /// instalace, první běh bez uloženého id) = bereme jako „platí" (zpětná
  /// kompatibilita — dřív marker účet neměl vůbec).
  /// ⚠️ Záměrně NENÍ v `PrefKeys` (ten klasifikuje `AccountSwitchCleanup`);
  /// úklid ho mazat nemusí — porovnává se s aktivním id.
  static const String prefLastOkUserId = 'app_settings_pull_ok_user_id';

  /// Čas posledního POKUSU (ms epoch) — odlišuje „nezkoušeno" od „selhalo".
  static const String prefLastAttemptAtMs = 'app_settings_pull_attempt_at_ms';

  /// Krátký technický kód poslední chyby. ⛔ Nikdy `e.toString()`.
  static const String prefLastErrorCode = 'app_settings_pull_error_code';

  /// Počet selhání od posledního úspěchu.
  static const String prefFailures = 'app_settings_pull_failures';

  /// Server nemá co vrátit (404 / prázdný objekt) — platná odpověď.
  static const String prefServerEmpty = 'app_settings_pull_server_empty';

  /// Klíče, které appka zapsala jako VÝCHOZÍ ZÁSTUPKU (uživatel je nikdy
  /// neviděl). ⭐ Tohle je odpověď na otázku „jak poznám, že prahy nikdy
  /// nedorazily, od stavu ‚dorazily a jsou to náhodou výchozí hodnoty'".
  static const String prefSeededKeys = 'app_settings_seeded_default_keys';

  /// Kdy naposled uživatel VĚDOMĚ sáhl na nastavení. Retry se v tom okně
  /// nespustí, aby si pull a uživatel nelezli do zelí.
  static const String prefLocalChangeAtMs = 'app_settings_local_change_at_ms';

  /// ⭐ V4-OPRAVY (revize V4, nález 5): počet NEÚPLNÝCH obnov po sobě
  /// (server odpověděl, prahy se zapsaly, jen trezor ne — `restore_incomplete`).
  static const String prefNeuplneObnovy = 'app_settings_restore_incomplete_count';

  /// ⭐ V4-OPRAVY: JSON `{klíč: hodnota ze serveru}` pro klíče trezoru, které
  /// se ani po [maxNeuplnychObnov] pokusech nezapsaly. Slouží (a) hlasitému
  /// stavu ([AppSettingsRestoreStatus.trezorNeobnoven]) a (b) pushi: dokud
  /// telefon hodnotu nemá, pošle se zpět TA ZE SERVERU, ⛔ ne výchozí —
  /// jinak by push (nahrazuje celý blob) zálohu typu senzoru/pera přemazal.
  static const String prefTrezorNeobnoven =
      'app_settings_secure_restore_failed_v1';

  /// ⭐ V4-OPRAVY: po kolika neúplných obnovách po sobě se prahy uvolní.
  /// Dřív `restore_incomplete` blokoval push prahů NAVŽDY (Keystore rozbitý
  /// trvale ⇒ `_markOk` nikdy ⇒ `thresholdsMayBeDefaults` navždy ⇒ nové
  /// prahy alarmů se nezálohovaly). 3 pokusy ≈ 45 min ([retryInterval]).
  static const int maxNeuplnychObnov = 3;

  /// Jak často smí běžet opakovaný pokus, dokud ani jednou neuspěl.
  static const Duration retryInterval = Duration(minutes: 15);

  /// Ochranné okno po vědomé změně nastavení na telefonu.
  static const Duration localChangeGuard = Duration(minutes: 1);

  /// Single-flight: průvodce a periodický sync se můžou potkat.
  /// 🔴 M42: platí jen v rámci JEDNÉ generace účtu ([_pullGeneration]).
  /// Dřív to byl globální bool ⇒ visící pull účtu A zablokoval pull účtu B.
  bool _pulling = false;

  /// Generace účtu (`AccountScope.generation`), pro kterou běží [_pulling].
  int? _pullGeneration;

  /// Pořadové číslo právě běžícího pullu — `finally` staršího (opuštěného)
  /// pullu ⛔ nesmí uvolnit single-flight pullu novějšího účtu.
  int _pullSeq = 0;
  int? _pullRun;

  // ── Statické čtení/zápis markerů (bez instance, i pro UI a testy) ────────

  /// Stav „víme OK / víme problém / nevíme" z uložených markerů.
  static AppSettingsRestoreStatus readStatus(SharedPreferences prefs) {
    // 🔴 M42: marker úspěchu platí jen pro účet, kterému patří.
    final okUserId = prefs.getInt(prefLastOkUserId);
    final aktivniUcet = prefs.getInt(AccountScope.prefKeyActiveAccountUserId);
    final okPatriTomutoUctu =
        okUserId == null || aktivniUcet == null || okUserId == aktivniUcet;
    final okMs = okPatriTomutoUctu ? prefs.getInt(prefLastOkAtMs) : null;
    final attemptMs = prefs.getInt(prefLastAttemptAtMs);
    final AppSettingsRestoreState state;
    if (okMs != null) {
      state = AppSettingsRestoreState.ok;
    } else if (attemptMs != null) {
      // Pokusili jsme se a nemáme `ok` → víme, že je problém.
      state = AppSettingsRestoreState.problem;
    } else {
      state = AppSettingsRestoreState.unknown;
    }
    return AppSettingsRestoreStatus(
      state: state,
      lastOkAt: okMs == null ? null : DateTime.fromMillisecondsSinceEpoch(okMs),
      lastAttemptAt:
          attemptMs == null ? null : DateTime.fromMillisecondsSinceEpoch(attemptMs),
      lastErrorCode: prefs.getString(prefLastErrorCode),
      failures: prefs.getInt(prefFailures) ?? 0,
      serverEmpty: prefs.getBool(prefServerEmpty) ?? false,
      seededKeys: prefs.getStringList(prefSeededKeys) ?? const <String>[],
      poPrepnutiUctu: prefs.getInt(PrefKeys.accountSwitchedAt) != null,
      trezorNeobnoven: _trezorNeobnovenKlice(prefs),
    );
  }

  static List<String> _trezorNeobnovenKlice(SharedPreferences prefs) {
    final raw = prefs.getString(prefTrezorNeobnoven);
    if (raw == null || raw.isEmpty) return const <String>[];
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map) return const <String>[];
      return <String>[
        for (final k in decoded.keys)
          if (k is String) k,
      ]..sort();
    } catch (_) {
      return const <String>[];
    }
  }

  /// Označ klíč za VÝCHOZÍ ZÁSTUPKU — hodnotu, kterou zapsala appka a uživatel
  /// ji nikdy neviděl. Volá průvodce u prahů, které ve svém UI vůbec nemá.
  static Future<void> markSeededDefault(
    SharedPreferences prefs,
    String key,
  ) async {
    final list = prefs.getStringList(prefSeededKeys) ?? <String>[];
    if (list.contains(key)) return;
    await prefs.setStringList(prefSeededKeys, [...list, key]);
  }

  static bool isSeededDefault(SharedPreferences prefs, String key) =>
      (prefs.getStringList(prefSeededKeys) ?? const <String>[]).contains(key);

  /// Uživatel hodnotu VĚDOMĚ nastavil → od téhle chvíle ji `pull()` nesmí
  /// přepsat, i kdyby ji předtím zapsal průvodce jako default.
  static Future<void> markUserSet(SharedPreferences prefs, String key) async {
    await prefs.setInt(
      prefLocalChangeAtMs,
      DateTime.now().millisecondsSinceEpoch,
    );
    final list = prefs.getStringList(prefSeededKeys);
    if (list == null || !list.contains(key)) return;
    await prefs.setStringList(
      prefSeededKeys,
      list.where((k) => k != key).toList(),
    );
  }

  /// Po úspěšném stažení už žádná hodnota není „nepotvrzená zástupka":
  /// buď přišla ze serveru, nebo ji server nemá a lokální default je jediná
  /// existující verze (a je správné ji nahrát nahoru).
  static Future<void> clearSeededDefaults(SharedPreferences prefs) async {
    if (prefs.getStringList(prefSeededKeys) == null) return;
    await prefs.remove(prefSeededKeys);
  }

  /// Push nastavení. [force] = ignoruj throttle (použij při reálné změně).
  ///
  /// ⛔ 2026-09-02 — POJISTKA PROTI ZNIČENÍ ZÁLOHY. `PUT /app-settings`
  /// **nahrazuje CELÝ blob** (viz `UserAppSettingsRepository.upsert`:
  /// `existing.settings = settings`), takže push je destruktivní operace.
  /// Po přeinstalaci s neúspěšným `pull()` (offline průvodce) měla appka
  /// v `SharedPreferences` jen VÝCHOZÍ hodnoty — a první sync je poslal
  /// nahoru, čímž **přemazal uživatelovy prahy i na serveru**. Od té chvíle
  /// už je nemohl obnovit ani úspěšný pull; záloha byla pryč.
  /// Proto: dokud [readStatus] není `ok` A ZÁROVEŇ máme lokálně nepotvrzené
  /// zástupky, push se NEODEŠLE. Nic se tím neztrácí — jen se odloží, dokud
  /// nevíme, co na serveru vlastně je.
  Future<void> push({bool force = false}) async {
    try {
      if (!force &&
          _lastPush != null &&
          DateTime.now().difference(_lastPush!) < _minInterval) {
        return;
      }
      // ⚠️ ZÁMĚRNĚ bez `reload()`: markery zapisuje TENTÝŽ isolát (průvodce,
      // sync, Nastavení), takže jsou v keši. `reload()` v každém pushi by
      // zbytečně přepisoval keš nastavení pod rukama běžícím zápisům.
      final prefs = await SharedPreferences.getInstance();
      // ⭐ V1-E / M47 (předáno V1-Z): retry neodeslaného prahu po jídle jde
      // i přes app-settings sync. Práh žije v PROFILU (`PUT /api/v1/profile`),
      // ne v blobu `/app-settings`, takže ho pojistka proti přemazání zálohy
      // níž neblokuje; příznak „čeká" nastavuje jen VĚDOMÁ volba uživatele.
      // Nikdy nehází.
      await UserSettingsService.flushPendingPostMealThreshold(
        prefs,
        (fields) => _dio.put<dynamic>('/api/v1/profile', data: fields),
      );
      // ⭐ V4-OPRAVY (revize V4, nález 2): offline volba priority CGM
      // (⚠️ podle ní jedou alarmy, K2-1) a zdrojů z náramků se dopošle
      // i MIMO obrazovku Senzorů. Stejný profilový endpoint jako práh výš
      // (mělký merge `data_source_preferences`), NE záloha `/app-settings`
      // ⇒ pojistka proti přemazání zálohy níž ji neblokuje. Příznak nese
      // id účtu (cizí se neposílá). Nic nečeká ⇒ žádná síť. Nikdy nehází.
      Future<void> putProfil(Map<String, dynamic> body) async {
        await _dio.put<dynamic>('/api/v1/profile', data: body);
      }

      await CgmPriorityServerSync.flushPending(prefs, put: putProfil);
      if (prefs.getString(WearablePriorityServerSync.prefKeyPending) != null) {
        await WearablePriorityServerSync.flushPending(prefs, put: putProfil);
      }
      if (readStatus(prefs).thresholdsMayBeDefaults) {
        debugPrint('[AppSettingsSync] push ODLOŽEN — profil se ještě nestáhl '
            'a lokálně jsou jen výchozí zástupky (nepřepíšeme zálohu)');
        return;
      }
      final map = await _buildSettingsMap();
      await _dio.put<dynamic>(_path, data: {'settings': map});
      _lastPush = DateTime.now();
      debugPrint('[AppSettingsSync] pushed ${map.length} settings keys');
    } catch (e) {
      // Fire-and-forget — síťová/401 chyba nesmí ovlivnit UI ani sync.
      debugPrint('[AppSettingsSync] push error: $e');
    }
  }

  /// Sloučí rychlé změny (tažení slideru) do jednoho PUTu za ~2 s.
  /// Volá se z paths, kde se nastavení mění (SettingsCubit.onChange).
  void pushDebounced() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(seconds: 2), () {
      unawaited(push(force: true));
    });
  }

  /// M3-003 FIX (2026-07-29): STAŽENÍ nastavení ze serveru. Dřív byl tenhle
  /// cluster **write-only** (jen PUT) → na novém telefonu / po reinstalaci se
  /// prahy, cíle, `sensor_type` a `pen_type` resetovaly na DEFAULTY. To je
  /// bezpečnostně relevantní (uživatel má hypo práh 3.5 a dostane 3.9!) a
  /// zároveň to znemožňovalo „wizard předvyplní ze serveru".
  ///
  /// ⚠️ KONZERVATIVNĚ: aplikujeme JEN klíče, které lokálně **chybí**
  /// (`onlyMissing: true`, default) → nikdy nepřepíšeme hodnotu, kterou právě
  /// nastavil uživatel na tomhle telefonu (push/pull by se přetahovaly).
  /// Restore po reinstalaci má lokálně prázdno → doplní se vše.
  /// Vrací počet reálně aplikovaných klíčů. Nikdy nehází.
  ///
  /// 🔴 M42 (V1-C, 2026-09-25): stažení je vázané na ÚČET. Generace účtu
  /// (`AccountScope.generation`) se zachytí PŘED požadavkem a ověří se před
  /// KAŽDÝM zápisem. Když se mezitím účet přepnul / odhlásil, výsledek se
  /// zahodí: ⛔ žádná hodnota, ⛔ žádný marker úspěchu ani chyby,
  /// ⛔ nesmaže se `accountSwitchedAt` (banner „po přepnutí účtu" zůstane).
  /// Single-flight platí jen v rámci jedné generace ⇒ pull nového účtu
  /// neblokuje visící pull starého.
  Future<int> pull({bool onlyMissing = true}) async {
    final generace = AccountScope.currentGeneration;
    // single-flight (průvodce × sync) — jen pro TENTÝŽ účet
    if (_pulling && _pullGeneration == generace) return 0;
    final beh = ++_pullSeq;
    _pullRun = beh;
    _pulling = true;
    _pullGeneration = generace;

    /// ⛔ Hází [_UcetSeZmenil], když výsledek už patří jinému účtu.
    void hlidejUcet() {
      if (!AccountScope.isCurrent(generace)) throw const _UcetSeZmenil();
    }

    try {
      final prefsForMarker = await SharedPreferences.getInstance();
      // Účet, pro který se stahuje (marker úspěchu se k němu váže).
      final ucet = prefsForMarker.getInt(AccountScope.prefKeyActiveAccountUserId);
      hlidejUcet();
      await prefsForMarker.setInt(
        prefLastAttemptAtMs,
        DateTime.now().millisecondsSinceEpoch,
      );
      final Map<dynamic, dynamic> s;
      try {
        // ⚠️ Bez `cancelToken`: běžící požadavek se fyzicky neruší, jeho
        // výsledek se ale po přepnutí účtu zahodí (viz `hlidejUcet`).
        final res = await _dio.get<Map<String, dynamic>>(_path);
        hlidejUcet();
        final data = res.data;
        // Server vrací {"settings": {...}} (stejný obal jako PUT), tolerujeme i
        // plochý objekt.
        final raw = data == null ? null : data['settings'];
        s = raw is Map ? raw : (data ?? const <String, dynamic>{});
      } on DioException catch (e) {
        hlidejUcet();
        if (e.response?.statusCode == 404) {
          // ⭐ „Nic pro tebe nemám" je PLATNÁ odpověď, ne chyba. Nový uživatel
          //   → lokální hodnoty jsou jediná existující verze a je správné je
          //   nahrát nahoru (jinak by push zůstal navždy zablokovaný).
          await _markOk(
            prefsForMarker,
            serverEmpty: true,
            generace: generace,
            ucet: ucet,
          );
          debugPrint('[AppSettingsSync] pull → server nemá nic (404)');
          return 0;
        }
        rethrow;
      }
      if (s.isEmpty) {
        await _markOk(
          prefsForMarker,
          serverEmpty: true,
          generace: generace,
          ucet: ucet,
        );
        return 0;
      }
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      hlidejUcet();
      var applied = 0;

      /// ⭐ „Chybí" = klíč tam není, NEBO tam je jen výchozí zástupka, kterou
      /// zapsala appka (průvodce) a uživatel ji nikdy neviděl. Bez téhle
      /// druhé větve platilo: průvodce zapsal default → `containsKey` je
      /// `true` → pozdější pull už uživatelovu hodnotu NIKDY nedoplnil.
      bool missing(String prefKey) =>
          !prefs.containsKey(prefKey) || isSeededDefault(prefs, prefKey);

      // Pomocníci: zapiš do SharedPreferences jen když klíč chybí.
      Future<void> setD(String prefKey, Object? v) async {
        if (v is! num) return;
        if (onlyMissing && !missing(prefKey)) return;
        hlidejUcet();
        await prefs.setDouble(prefKey, v.toDouble());
        applied++;
      }
      Future<void> setB(String prefKey, Object? v) async {
        if (v is! bool) return;
        if (onlyMissing && !missing(prefKey)) return;
        hlidejUcet();
        await prefs.setBool(prefKey, v);
        applied++;
      }
      Future<void> setI(String prefKey, Object? v) async {
        if (v is! num) return;
        if (onlyMissing && !missing(prefKey)) return;
        hlidejUcet();
        await prefs.setInt(prefKey, v.toInt());
        applied++;
      }

      // ── Kanonické notif_* prahy/přepínače (čte produkční alarm evaluátor) ──
      await setB(PrefKeys.notifLowEnabled, s['notif_low_enabled']);
      await setB(PrefKeys.notifHighEnabled, s['notif_high_enabled']);
      await setB(PrefKeys.notifRisingEnabled, s['notif_rising_enabled']);
      await setB(PrefKeys.notifFallingEnabled, s['notif_falling_enabled']);
      await setB(PrefKeys.notifRapidRiseEnabled, s['notif_rapid_rise_enabled']);
      await setB(PrefKeys.notifRapidFallEnabled, s['notif_rapid_fall_enabled']);
      await setB(
          PrefKeys.notifSignalLossEnabled, s['notif_signal_loss_enabled'],);
      await setD(PrefKeys.notifLowThreshold, s['notif_low_threshold']);
      await setD(PrefKeys.notifHighThreshold, s['notif_high_threshold']);
      await setD(PrefKeys.notifRisingThreshold, s['notif_rising_threshold']);
      await setD(PrefKeys.notifFallingThreshold, s['notif_falling_threshold']);
      // 2026-09-02 (přeinstalace): tyhle TŘI se do `_buildSettingsMap` posílaly
      // od začátku (viz níže `notif_rapid_*_threshold` / `notif_signal_loss_
      // minutes`), ale `pull()` je NEaplikoval zpět → po reinstalaci tiše
      // spadly na default (0.2 mmol/L/min, 15 min). Uživatel s citlivějším
      // prahem rychlého poklesu tak dostával MÉNĚ varování, než si nastavil,
      // a nikde se to nedozvěděl — přesně ta třída chyby, kterou popisuje
      // docstring `pull()` výše. Stejný `onlyMissing` guard jako u ostatních
      // prahů: nikdy nepřepíšeme hodnotu zadanou na tomhle telefonu.
      // ⚠️ `migrateLegacyThresholdKeys()` se těchto klíčů NEDOTÝKÁ (řeší jen
      // low/high/rising/falling), takže tu není žádná interakce s migrací.
      await setD(
          PrefKeys.notifRapidRiseThreshold, s['notif_rapid_rise_threshold'],);
      await setD(
          PrefKeys.notifRapidFallThreshold, s['notif_rapid_fall_threshold'],);
      await setI(
          PrefKeys.notifSignalLossMinutes, s['notif_signal_loss_minutes'],);

      // ── Secure-storage nastavení (přes UserSettingsService) ──
      // Tady „chybí" poznáme podle null (secure storage nemá containsKey).
      //
      // 🔴 M41 (audit 2026-09-23, V4-F2): [getRaw] MUSÍ být SYROVÝ getter
      // (`get…Raw`, bez výchozí hodnoty). Dřív se sem dávaly `getSensorType`
      // / `getPenType` / `getGlucoseUnit`, které místo `null` vrací default
      // ⇒ `cur` nebyl nikdy prázdný ⇒ po přeinstalaci se typ senzoru, pera
      // ani jednotka NIKDY neobnovily, a přesto se ohlásil úspěch (`_markOk`)
      // a další pokus už nepřišel.
      //
      // ⭐ Vrací `false`, když server hodnotu MĚL, telefon ji nemá a po zápisu
      // ji pořád nemá (zápis do trezoru se nepovedl) ⇒ obnova NENÍ úplná
      // a `_markOk` se nesmí zapsat (viz `neuplne` níž).
      Future<bool> restoreString(
        Future<String?> Function() getRaw,
        Future<void> Function(String) set,
        Object? v,
      ) async {
        if (v is! String || v.isEmpty) return true; // server nic nemá
        if (onlyMissing) {
          final cur = await getRaw();
          if (cur != null && cur.isNotEmpty) return true; // telefon ji má
        }
        hlidejUcet();
        try {
          await set(v);
        } catch (e) {
          debugPrint('[AppSettingsSync] obnova klíče selhala: '
              '${e.runtimeType}');
          return false;
        }
        final po = await getRaw();
        if (po == null || po.isEmpty) return false; // zápis se neujal
        applied++;
        return true;
      }

      // sensor_type / pen_type — KLÍČOVÉ pro wizard (jinak se tváří jako nový
      // uživatel, i když má senzor i pero dávno nastavené).
      final senzorOk = await restoreString(
        _settings.getSensorTypeRaw, _settings.setSensorType, s['sensor_type'],
      );
      final peroOk = await restoreString(
        _settings.getPenTypeRaw, _settings.setPenType, s['pen_type'],
      );
      final jednotkaOk = await restoreString(
        _settings.getGlucoseUnitRaw,
        _settings.setGlucoseUnit,
        s['glucose_unit'],
      );

      // ⭐ M41: „obnoveno" jen když telefon opravdu má, co server měl.
      // ⛔ Jinak NE `_markOk` — zapíše se chyba `restore_incomplete`, stav
      // zůstane „problém" a `pullIfNeverRestored` to za 15 min zkusí znovu.
      // Prahy v SharedPreferences, které se uložit povedly, zůstávají.
      hlidejUcet();
      if (!senzorOk || !peroOk || !jednotkaOk) {
        // ⭐ V4-OPRAVY (revize V4, nález 5): strop pokusů. Prahy alarmů
        // (SharedPreferences) se zapsat POVEDLY — jen trezor ne. Po
        // [maxNeuplnychObnov] neúspěších po sobě se prahy uvolní (`_markOk`
        // ⇒ push záloh prahů zase jde; prahy v telefonu jsou pravda)
        // a zbytek zůstane HLASITĚ vidět ([prefTrezorNeobnoven] ⇒ banner).
        final neuplne = (prefs.getInt(prefNeuplneObnovy) ?? 0) + 1;
        final chybi = <String, String>{
          if (!senzorOk) 'sensor_type': s['sensor_type'] as String,
          if (!peroOk) 'pen_type': s['pen_type'] as String,
          if (!jednotkaOk) 'glucose_unit': s['glucose_unit'] as String,
        };
        if (neuplne >= maxNeuplnychObnov) {
          await _markOk(
            prefs,
            serverEmpty: false,
            generace: generace,
            ucet: ucet,
          );
          await prefs.setString(prefTrezorNeobnoven, jsonEncode(chybi));
          debugPrint(
            '[AppSettingsSync] pull NEÚPLNÝ už $neuplne× — prahy uvolněny, '
            'trezor (${chybi.keys.join(", ")}) hlášen jako neobnovený',
          );
          return applied;
        }
        await prefs.setInt(prefNeuplneObnovy, neuplne);
        await _markFailure(const _ObnovaNeuplna());
        debugPrint(
          '[AppSettingsSync] pull NEÚPLNÝ — typ senzoru/pera/jednotka se '
          'nezapsaly; zkusí se znovu ($neuplne/$maxNeuplnychObnov)',
        );
        return applied;
      }

      // ⭐ Server odpověděl a jeho verzi máme → žádná hodnota už není
      // nepotvrzená zástupka a push se odblokuje.
      hlidejUcet();
      await _markOk(
        prefs,
        serverEmpty: false,
        generace: generace,
        ucet: ucet,
      );
      debugPrint('[AppSettingsSync] pulled → applied $applied keys');
      return applied;
    } catch (e) {
      if (e is _UcetSeZmenil || !AccountScope.isCurrent(generace)) {
        // 🔴 M42: výsledek (i chyba) patří PŘEDCHOZÍMU účtu ⇒ ⛔ nic
        // nezapisovat, ani marker chyby — stav nového účtu je jeho vlastní.
        debugPrint('[AppSettingsSync] pull zahozen — účet se mezitím změnil');
        return 0;
      }
      // Fail-open: chyba/offline NESMÍ zablokovat login ani wizard.
      // ⭐ ALE zapíšeme, že to selhalo — mlčky se tvářit „vše v pořádku" je
      // přesně ta tichá chyba, kvůli které tenhle marker vznikl.
      await _markFailure(e);
      debugPrint('[AppSettingsSync] pull error: $e');
      return 0;
    } finally {
      // ⛔ Opuštěný pull starého účtu nesmí uvolnit single-flight nového.
      if (_pullRun == beh) {
        _pulling = false;
        _pullGeneration = null;
        _pullRun = null;
      }
    }
  }

  /// Opakovaný pokus MIMO průvodce (volá běžný sync po přihlášení i periodicky).
  ///
  /// ⛔ Nesmí to být „stahuj pořád": jakmile jednou uspěje, je to no-op navždy
  /// (žádná síť navíc). Do té doby nejvýš 1× za [retryInterval] — a nikdy
  /// v okně [localChangeGuard] po vědomé změně nastavení na telefonu, aby si
  /// `pull()` a uživatel nepřepsali navzájem hodnotu.
  Future<int> pullIfNeverRestored({DateTime? now}) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      // Rychlá cesta z keše — po prvním úspěchu tohle běží při každém syncu
      // a nemá smysl kvůli tomu sahat na disk.
      if (readStatus(prefs).isKnownGood) return 0;
      await prefs.reload();
      final status = readStatus(prefs);
      if (status.isKnownGood) return 0; // už jednou dorazilo → hotovo
      final stamp = now ?? DateTime.now();
      final lastAttempt = status.lastAttemptAt;
      if (lastAttempt != null &&
          stamp.difference(lastAttempt) < retryInterval &&
          stamp.isAfter(lastAttempt)) {
        return 0;
      }
      final localChangeMs = prefs.getInt(prefLocalChangeAtMs);
      if (localChangeMs != null) {
        final diff = stamp
            .difference(DateTime.fromMillisecondsSinceEpoch(localChangeMs));
        if (!diff.isNegative && diff < localChangeGuard) {
          debugPrint('[AppSettingsSync] retry odložen — uživatel právě mění '
              'nastavení');
          return 0;
        }
      }
      return await pull();
    } catch (e) {
      // Fail-open jako všechno ostatní na téhle cestě.
      debugPrint('[AppSettingsSync] retry error: $e');
      return 0;
    }
  }

  /// [generace] a [ucet] (M42): marker se zapíše jen pro účet, pro který
  /// se stahovalo — a jen dokud je pořád přihlášený.
  Future<void> _markOk(
    SharedPreferences prefs, {
    required bool serverEmpty,
    required int generace,
    required int? ucet,
  }) async {
    if (!AccountScope.isCurrent(generace)) throw const _UcetSeZmenil();
    try {
      if (ucet != null) {
        await prefs.setInt(prefLastOkUserId, ucet);
      } else {
        await prefs.remove(prefLastOkUserId);
      }
      await prefs.setInt(
        prefLastOkAtMs,
        DateTime.now().millisecondsSinceEpoch,
      );
      await prefs.setBool(prefServerEmpty, serverEmpty);
      await prefs.setInt(prefFailures, 0);
      await prefs.remove(prefLastErrorCode);
      // V4-OPRAVY: úplná obnova (nebo uvolnění po stropu, které si
      // [prefTrezorNeobnoven] zapíše samo hned potom) ⇒ počítadlo od nuly.
      await prefs.remove(prefNeuplneObnovy);
      await prefs.remove(prefTrezorNeobnoven);
      await clearSeededDefaults(prefs);
      // 🔴 AUD-02: TEĎ teprve mají prahy majitele. Mezičas po přepnutí
      // účtu končí — banner zhasne a push se zase povolí.
      // ⚠️ Jedině tady; ⛔ nikdy „po chvíli" nebo „při startu".
      // 🔴 M42: a jen když stažení pořád patří přihlášenému účtu.
      if (AccountScope.isCurrent(generace)) {
        await prefs.remove(PrefKeys.accountSwitchedAt);
      }
    } catch (e) {
      debugPrint('[AppSettingsSync] zápis markeru selhal: $e');
    }
  }

  Future<void> _markFailure(Object error) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(prefLastErrorCode, errorCode(error));
      await prefs.setInt(prefFailures, (prefs.getInt(prefFailures) ?? 0) + 1);
    } catch (e) {
      debugPrint('[AppSettingsSync] zápis chyby selhal: $e');
    }
  }

  /// Krátký technický kód chyby. ⛔ ZÁMĚRNĚ ne `e.toString()` — ten by mohl
  /// nést URL serveru i hlavičky (tenhle řetězec může skončit na obrazovce).
  @visibleForTesting
  static String errorCode(Object error) {
    if (error is DioException) {
      final code = error.response?.statusCode;
      if (code != null) return 'http_$code';
      switch (error.type) {
        case DioExceptionType.connectionTimeout:
        case DioExceptionType.sendTimeout:
        case DioExceptionType.receiveTimeout:
          return 'timeout';
        case DioExceptionType.connectionError:
          return 'network';
        case DioExceptionType.cancel:
          return 'cancel';
        case DioExceptionType.badCertificate:
          return 'tls';
        case DioExceptionType.badResponse:
        case DioExceptionType.unknown:
          return 'unknown_error';
      }
    }
    if (error is TimeoutException) return 'timeout';
    if (error is _ObnovaNeuplna) return 'restore_incomplete';
    return 'unknown_error';
  }

  void dispose() {
    _debounce?.cancel();
  }

  /// Sestaví mapu NESENZITIVNÍCH nastavení. Kombinuje secure-storage
  /// (UserSettingsService) + kanonické `notif_*` SharedPreferences klíče +
  /// background přepínače. Žádná hesla/tokeny/senzorové klíče.
  Future<Map<String, dynamic>> _buildSettingsMap() async {
    final prefs = await SharedPreferences.getInstance();

    // ── UX / jednotky ──
    final map = <String, dynamic>{
      'language': await _settings.getLanguage(),
      'glucose_unit': await _settings.getGlucoseUnit(),
      'theme_mode': await _settings.getThemeMode(),
      'default_chart_range_hours': await _settings.getDefaultChartRangeHours(),
      'cgm_smoothing_enabled': await _settings.isCgmSmoothingEnabled(),

      // ── Cílové rozmezí ──
      'glucose_target_low': await _settings.getGlucoseTargetLow(),
      'glucose_target_high': await _settings.getGlucoseTargetHigh(),

      // ── Alarmy: přepínače + prahy (secure mirror; kanonické níže) ──
      'alarm_hypo_enabled': await _settings.isAlarmHypoEnabled(),
      'alarm_hypo_threshold': await _settings.getAlarmHypoThreshold(),
      'alarm_hyper_enabled': await _settings.isAlarmHyperEnabled(),
      'alarm_hyper_threshold': await _settings.getAlarmHyperThreshold(),
      'alarm_rapid_rise_enabled': await _settings.isAlarmRapidRiseEnabled(),
      'alarm_rapid_fall_enabled': await _settings.isAlarmRapidFallEnabled(),
      // 🧹 R11 (APK 1.48.0, 19. 11. 2026): nastavení smazáno (žádná obrazovka,
      // vždy výchozí 15). Klíč se dál posílá s pevnou 15: server ho sleduje
      // v historii parametrů (SLEDOVANE_KLICE_NASTAVENI) a PUT nahrazuje celý
      // blob ⇒ vynechání by zapsalo falešnou změnu 15 → nic (a s druhým
      // telefonem se starší APK by se přepínalo tam a zpět).
      'alarm_snooze_minutes': kAlarmSnoozeMinutesServer,
      'alert_rising_threshold': await _settings.getAlertRisingThreshold(),
      'alert_falling_threshold': await _settings.getAlertFallingThreshold(),
      // 🗑️ B27.5 (M-094, 3. 10. 2026): `rapid_rise_rate` a `slow_rise_rate`
      // se už neposílají (mrtvá nastavení). PUT nahrazuje celý blob ⇒ staré
      // hodnoty ze serveru zmizí při dalším pushi; server je nečte (bez
      // migrace). ⛔ Nezaměnit s `notif_rapid_rise_threshold` (B16.2) níže.

      // ── Globální přepínače ──
      'notifications_enabled': await _settings.isNotificationsEnabled(),
      'post_meal_check_enabled': await _settings.isPostMealCheckEnabled(),
      'crash_reporting_enabled': await _settings.isCrashReportingEnabled(),
      'biometric_auth_enabled': await _settings.isBiometricAuthEnabled(),

      // ── Zdroje / zařízení (NEsenzitivní source prefs) ──
      'pen_type': await _settings.getPenType(),
      'sensor_type': await _settings.getSensorType(),
      'connection_mode': await _settings.getConnectionMode(),
      // 🗑️ NEW22 (O2): `juggluco_bridge_enabled` se už neposílá (most odstraněn).
      'dexcom_connected': await _settings.isDexcomConnected(),
      'dexcom_region': await _settings.getDexcomRegion(),
    };

    // ⭐ V4-OPRAVY (revize V4, nález 5): klíč trezoru, který se ze zálohy
    // nepodařilo zapsat (rozbitý Keystore), telefon NEZNÁ — getter by vrátil
    // výchozí hodnotu a push (nahrazuje celý blob) by zálohu přemazal. Dokud
    // ho telefon nemá, pošle se zpět hodnota ZE SERVERU.
    final neobnoveno = prefs.getString(prefTrezorNeobnoven);
    if (neobnoveno != null && neobnoveno.isNotEmpty) {
      try {
        final zaloha = jsonDecode(neobnoveno);
        if (zaloha is Map) {
          final syrove = <String, Future<String?> Function()>{
            'sensor_type': _settings.getSensorTypeRaw,
            'pen_type': _settings.getPenTypeRaw,
            'glucose_unit': _settings.getGlucoseUnitRaw,
          };
          for (final e in syrove.entries) {
            final zeServeru = zaloha[e.key];
            if (zeServeru is! String || zeServeru.isEmpty) continue;
            final lokalne = await e.value();
            if (lokalne == null || lokalne.isEmpty) map[e.key] = zeServeru;
          }
        }
      } catch (e) {
        debugPrint('[AppSettingsSync] záloha neobnovených klíčů: $e');
      }
    }

    // ── Kanonické `notif_*` prahy/přepínače (čte je produkční evaluátor) ──
    // Jediný zdroj pravdy pro glykemické notifikace — posíláme efektivní
    // hodnotu (s produkčním defaultem), ať je chování reprodukovatelné.
    map['notif_low_enabled'] =
        prefs.getBool(PrefKeys.notifLowEnabled) ?? true;
    map['notif_high_enabled'] =
        prefs.getBool(PrefKeys.notifHighEnabled) ?? true;
    map['notif_rising_enabled'] =
        prefs.getBool(PrefKeys.notifRisingEnabled) ?? true;
    map['notif_falling_enabled'] =
        prefs.getBool(PrefKeys.notifFallingEnabled) ?? true;
    map['notif_rapid_rise_enabled'] =
        prefs.getBool(PrefKeys.notifRapidRiseEnabled) ?? true;
    map['notif_rapid_fall_enabled'] =
        prefs.getBool(PrefKeys.notifRapidFallEnabled) ?? true;
    map['notif_signal_loss_enabled'] =
        prefs.getBool(PrefKeys.notifSignalLossEnabled) ?? true;
    map['notif_low_threshold'] = prefs.getDouble(PrefKeys.notifLowThreshold) ??
        PrefKeys.defaultLowThreshold;
    map['notif_high_threshold'] =
        prefs.getDouble(PrefKeys.notifHighThreshold) ??
            PrefKeys.defaultHighThreshold;
    map['notif_rising_threshold'] =
        prefs.getDouble(PrefKeys.notifRisingThreshold) ??
            PrefKeys.defaultRisingThreshold;
    map['notif_falling_threshold'] =
        prefs.getDouble(PrefKeys.notifFallingThreshold) ??
            PrefKeys.defaultFallingThreshold;
    map['notif_rapid_rise_threshold'] =
        prefs.getDouble(PrefKeys.notifRapidRiseThreshold) ??
            PrefKeys.defaultRapidRiseThreshold;
    map['notif_rapid_fall_threshold'] =
        prefs.getDouble(PrefKeys.notifRapidFallThreshold) ??
            PrefKeys.defaultRapidFallThreshold;
    map['notif_signal_loss_minutes'] =
        prefs.getInt(PrefKeys.notifSignalLossMinutes) ??
            PrefKeys.defaultSignalLossMinutes;

    // ── Background monitoring + chytré notifikace přepínače ──
    // 2026-08-31: stav monitoringu se čte JEDNÍM kanonickým způsobem
    // (BackgroundCgmService), ne duplicitním `?? false` s magickým stringem.
    // Posílá se SKUTEČNOST („běží to?"), ne přání.
    map['background_monitoring_enabled'] =
        BackgroundCgmService.isMonitoringOn(prefs);
    map['night_hypo_pattern_notifications'] =
        prefs.getBool('night_hypo_pattern_notifications') ?? true;
    map['hypo_prediction_notifications'] =
        prefs.getBool('hypo_prediction_notifications') ?? true;
    map['hypo_risk_notifications'] =
        prefs.getBool('hypo_risk_notifications') ?? true;

    // ── Souhrn per config (BEZ tajemství; sériové č. už jsou na serveru
    //    přes insulin_doses.pen_serial). Jen typ/subtyp + hlídání. ──
    try {
      final pens = await _settings.getPenConfigs();
      map['pen_count'] = pens.length;
      map['pens'] = pens
          .map((p) => <String, dynamic>{
                'pen_id': p.penId,
                'name': p.name,
                'insulin_type': p.insulinType,
                'insulin_subtype': p.insulinSubtype,
                'cartridge_tracking': p.trackingEnabled,
                'needle_tracking': p.needleTrackingEnabled,
              },)
          .toList();
    } catch (_) {
      // pen configs nepovinné
    }

    return map;
  }
}

/// 🔴 M42: interní signál „výsledek stažení patří předchozímu účtu".
/// ⛔ Nikdy neopustí [AppSettingsSyncService.pull] (zachytí se tam).
class _UcetSeZmenil implements Exception {
  const _UcetSeZmenil();
}

/// ⭐ M41: server hodnotu (typ senzoru / pera / jednotku) měl, ale na telefon
/// se nezapsala. ⛔ Nikdy se nevyhazuje — jen se předá do `_markFailure`,
/// aby stav zůstal „problém" s kódem `restore_incomplete`.
class _ObnovaNeuplna implements Exception {
  const _ObnovaNeuplna();
}
