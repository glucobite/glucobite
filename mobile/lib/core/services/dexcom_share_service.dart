import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' hide JsonKey;
import 'package:flutter/foundation.dart';
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_session.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/dexcom_pozadi.dart'; // 🔴 R1-C (run6)
import 'package:mobile/core/services/epocha_relace_cgm.dart'; // B8-CGM
// V1-B: sdílené alarmové rozhodnutí popředí (ForegroundCgmAlarm, CgmAlarmSink,
// activeCgmUserId) — jedno pravidlo pro Libre i Dexcom poller.
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/remote/generace_uctu_pozadavku.dart'; // VINT-01
import 'package:mobile/core/constants/glukoza_jednotky.dart'; // jedna konstanta (27. 10.)

/// Dexcom Share cloud CGM service (2026-07).
///
/// DRUHÝ CGM zdroj VEDLE Libre/LibreLinkUp (paralelně, NE náhrada). Toto je
/// PRIMÁRNÍ real-time cesta pro alarmy — telefon polluje Dexcom Share cloud
/// přímo (~60 s), zapisuje do lokální Drift DB se `source='dexcom_share'` a
/// synchronizuje na server stejně jako LibreLinkUp (SyncService push).
///
/// Struktura i lifecycle ZRCADLÍ [LibreLinkUpService] (Dio, masquerade
/// hlavičky, login, auto re-login přes [credentialsProvider], poll Timer 60 s,
/// [glucoseStream], zápis přes [GlucoseReadingDao], idempotency, start/stop).
///
/// PLNÁ REDUNDANCE: [connect] ZÁROVEŇ pošle creds na server
/// (POST /api/v1/dexcom/connect) → rozjede serverovou 24/7 záložní cestu.
/// Obě cesty používají stejný deterministický `idempotency_key =
/// dexcom_{epochSeconds}` (WT epoch v sekundách) → server duplicity zahodí,
/// takže telefonní a serverová kopie TÉHOŽ čtení se NEzdvojí.
///
/// Dexcom Share follower/publisher API (stejné jako pydexcom/Nightscout):
/// - POST /General/AuthenticatePublisherAccount → accountId (JSON string UUID)
/// - POST /General/LoginPublisherAccountById    → sessionId (JSON string UUID)
/// - POST /Publisher/ReadPublisherLatestGlucoseValues?sessionId=… → JSON pole
class DexcomShareService {
  DexcomShareService({
    Dio? dio,
    GlucoseReadingDao? glucoseDao,
    Dio? serverDio,
    AccountScope? accountScope,
  })  : _dio = dio ??
            Dio(BaseOptions(
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 15),
              headers: _defaultHeaders,
            ),),
        _glucoseDao = glucoseDao,
        _serverDio = serverDio,
        _accountScope = accountScope;

  /// ID zdroje v registru (`CgmSourceRegistry`) — pro výběr alarmu (K2-1).
  static const String alarmSourceId = 'dexcom_share';

  /// M12: podle čeho se zapisuje `user_id` lokálních čtení. `null` ⇒ GetIt.
  final AccountScope? _accountScope;

  /// Kam poller posílá čtení k vyhodnocení alarmu. Produkčně
  /// [BackgroundCgmService.checkGlucoseAlarm]; testy ho nahradí záznamníkem.
  @visibleForTesting
  CgmAlarmSink alarmSink = BackgroundCgmService.checkGlucoseAlarm;

  // ── Dexcom Share konstanty (přesně dle follower API) ─────────

  /// Hosty dle regionu. Default 'ous' (EU / mimo USA).
  static const _hostOus = 'https://shareous1.dexcom.com';
  static const _hostUs = 'https://share2.dexcom.com';
  static const _hostJp = 'https://share.dexcom.jp';

  /// Společná cesta pro všechny Share endpointy.
  static const _basePath = '/ShareWebServices/Services';

  /// applicationId — povinné v každém těle požadavku.
  static const _applicationId = 'd89443d2-327c-4a6f-89e5-496bbb0317db';

  /// Neplatný UUID = špatné přihlašovací údaje.
  static const _invalidId = '00000000-0000-0000-0000-000000000000';

  /// Account ID (UUID) z `uam2.dexcom.com`. Uživatelé, kteří si Dexcom účet
  /// založili e-mailem nebo telefonem (běžné u G7), se přes „uživatelské
  /// jméno" přihlásit NEMOHOU — zadají sem tenhle kód. Když ho poznáme,
  /// přeskočíme krok 1 (viz [login]).
  static final _accountIdRe = RegExp(
    r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-'
    r'[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
  );

  /// Zdroj čtení v lokální DB (paralelní k 'libre_api').
  static const _source = 'dexcom_share';

  /// Hlavičky maskující se za oficiální Dexcom Share iOS klienta.
  /// CRITICAL: Dexcom odmítá defaultní Dart User-Agent.
  static const _defaultHeaders = <String, String>{
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    'User-Agent': 'Dexcom Share/3.0.2.11 CFNetwork/672.0.2 Darwin/14.0.0',
  };

  final Dio _dio;
  final GlucoseReadingDao? _glucoseDao;

  /// Autentizovaný Dio (JWT) pro server push v [connect]/[disconnect].
  /// Nastavuje injection.dart na `apiClient.dio` (stejný, co používá Sync).
  final Dio? _serverDio;

  String? _sessionId;
  String? _username; // v paměti kvůli re-loginu (Dexcom session je krátká)
  String? _password; // NIKDY neloguj
  String _region = 'ous';
  Timer? _pollTimer;

  /// AUD7-001 (audit Codex #7): deterministický příznak „poller má běžet" —
  /// mirror [LibreLinkUpService]. `true` v [startPolling] (před prvním fetchem),
  /// `false` v [stopPolling]. Write-guard v [_pollAndSave] ho čte synchronně
  /// těsně před zápisem → in-flight tick po logout/přepnutí účtu (stopPolling)
  /// CGM účtu A nezapíše pod účet B. Doplňuje [AccountSession.hasActiveSession].
  bool _pollingActive = false;

  /// Epoch (s) posledního čtení poslaného do streamu/alarmu — Dexcom dává novou
  /// hodnotu po ~5 min, ale pollujeme po 60 s, takže bez tohoto guardu by se
  /// stejné čtení 5× přehrálo do alarmu. DB dedup řeší [_source]+timestamp zvlášť.
  int? _lastEmittedEpoch;

  /// Provider credentials pro tiché auto re-login po vypršení session
  /// (mirror LLU). Vrací (username, password, region) z bezpečného úložiště —
  /// nastavuje injection.dart, aby service nezávisela na UserSettingsService.
  Future<(String, String, String)?> Function()? credentialsProvider;

  /// Uloží creds do bezpečného úložiště (volá [connect]). Stejná dekapling
  /// filozofie jako LLU — persistenci řeší injection.dart přes UserSettings.
  Future<void> Function(String username, String password, String region)?
      credentialsSaver;

  /// Smaže creds z bezpečného úložiště (volá [disconnect]).
  Future<void> Function()? credentialsCleaner;

  /// Kdy naposledy SELHAL auto re-login. Odlišujeme od LLU: Dexcom session
  /// vyprší běžně a re-login po vypršení má proběhnout HNED (real-time alarmy).
  /// Throttlujeme tedy jen NEúspěšné pokusy (špatné/změněné heslo) → 5 min
  /// cooldown proti sevřené smyčce, ne úspěšné obnovení session.
  DateTime? _lastFailedRelogin;

  /// ⭐ B8-CGM (nález 1, VM29-02): epocha relace — mění ji JEN explicitní
  /// akce nad relací ([connect], [clearCredentials], [disconnect],
  /// [zahoditRelaciVPameti]). ⛔ Ne [stopPolling] (odhlášení téhož účtu,
  /// #190) a ⛔ ne generace účtu (past R1). Viz `epocha_relace_cgm.dart`.
  final EpochaRelaceCgm _epocha = EpochaRelaceCgm();

  /// ⭐ Z-1 (revize B8 + audit 1. 10. 2026, rozhodnutí majitele 1. 10.:
  /// opravit): kolik explicitních [connect] právě běží. Epocha chrání jen
  /// přihlášení začatá PŘED připojením — tik pollera, který re-login začne
  /// až BĚHEM `connect(B)`, by si vzal staré údaje A s NOVOU epochou
  /// a doběhnutím po B by telefon dál četl Dexcom A (a z něj alarmy).
  /// Dokud je čítač > 0, [_tryAutoRelogin] se nepřihlašuje (⛔ bez odkladu —
  /// další tik za 60 s to zkusí znovu). Snižuje se ve `finally`, takže
  /// neúspěšné ani předběhnuté připojení polling ⛔ nevyřadí.
  int _pripojeniBezi = 0;

  /// B8-CGM: aktuální epocha relace — volající (start aplikace) si ji
  /// zachytí PŘED [login] a výsledek po změně epochy bere jako zastaralý.
  int get epochaRelace => _epocha.hodnota;

  /// B8-CGM: `true` = od zachycení [zachycena] žádná explicitní akce nad
  /// relací (přepnutí účtu, nové připojení, odpojení).
  bool epochaPlati(int zachycena) => _epocha.plati(zachycena);

  final _glucoseController = StreamController<GlucoseReading>.broadcast();
  final _logController = StreamController<String>.broadcast();

  /// Stream glukózových čtení z Dexcom Share API.
  Stream<GlucoseReading> get glucoseStream => _glucoseController.stream;

  /// Stream log zpráv pro debug obrazovku.
  Stream<String> get logStream => _logController.stream;

  /// Kompletní historie logů.
  final List<String> logHistory = [];

  /// Poslední stažené čtení.
  GlucoseReading? lastReading;

  /// Poslední chyba.
  String? lastError;

  /// Máme platnou session (= přihlášeno).
  bool get isLoggedIn => _sessionId != null && _sessionId != _invalidId;

  /// Připojeno (Dexcom nemá zvláštní pojem „patient" jako LLU → == isLoggedIn).
  bool get isConnected => isLoggedIn;

  /// Běží polling?
  bool get isPolling => _pollTimer != null;

  void _log(String msg) {
    final ts = DateTime.now().toIso8601String().substring(11, 19);
    final entry = '[$ts] DEXCOM: $msg';
    logHistory.add(entry);
    _logController.add(entry);
    debugPrint(entry);
  }

  static String _hostForRegion(String region) => switch (region) {
        'us' => _hostUs,
        'jp' => _hostJp,
        _ => _hostOus,
      };

  // ── Autentizace (2 kroky) ────────────────────────────────────

  /// Přihlášení k Dexcom Share (2-krokové). Vrací true při úspěchu, sessionId
  /// se uloží interně. [region] = 'ous' (EU, default) | 'us' | 'jp'.
  ///
  /// B8-CGM: `true` jen pro [VysledekPrihlaseniCgm.ok]; zahozené přihlášení
  /// (viz [prihlasit]) vrací `false` (zpětná kompatibilita volajících).
  Future<bool> login(String username, String password,
      {String region = 'ous',}) async =>
      (await prihlasit(username, password, region: region)) ==
      VysledekPrihlaseniCgm.ok;

  /// ⭐ B8-CGM (nález 1, VM29-02): přihlášení se třemi výsledky.
  ///
  /// Epocha relace se zachytí PŘED prvním `await` ([epocha] = hodnota
  /// zachycená volajícím ještě dřív, jinak aktuální) a ověří se po KAŽDÉM
  /// `await` — před zápisem session, jména, hesla i [lastError]. Mezitím
  /// přepnutí účtu / nové připojení / odpojení ⇒
  /// [VysledekPrihlaseniCgm.zahozeno]: ⛔ nic se nezapíše (dřív pozdní
  /// odpověď účtu A přepsala relaci účtu B ⇒ glykémie A v alarmech B až do
  /// restartu aplikace).
  ///
  /// ⭐ Z-5: [priVypadkuSite] se zavolá, když selhání nemělo ŽÁDNOU odpověď
  /// serveru (výpadek sítě, timeout) — volající tak odliší síť od
  /// odmítnutých údajů. Zpětné volání je per volání (⛔ sdílený stav služby).
  Future<VysledekPrihlaseniCgm> prihlasit(
    String username,
    String password, {
    String region = 'ous',
    int? epocha,
    void Function()? priVypadkuSite,
  }) async {
    final zachycena = epocha ?? _epocha.hodnota;
    bool plati() => _epocha.plati(zachycena);
    // Zachyceno už dřív (auto re-login před čtením údajů) a mezitím akce ⇒
    // ⛔ ani region / adresa (patří novější relaci).
    if (!plati()) return _prihlaseniZahozeno();
    _region = region;
    _dio.options.baseUrl = _hostForRegion(region) + _basePath;
    _log('Login (region=$region)…'); // NIKDY neloguj heslo

    try {
      // Krok 1: accountName+password → accountId (JSON string = quoted UUID).
      //
      // Když uživatel místo jména zadal rovnou Account ID (jediná cesta pro
      // účty založené e-mailem/telefonem — typicky G7), krok 1 přeskočíme:
      // AuthenticatePublisherAccount pracuje s NÁZVEM účtu a na UUID by
      // vrátil neplatnou odpověď. Stejně to dělá pydexcom přes `account_id=`.
      String? accountId;
      if (_accountIdRe.hasMatch(username)) {
        _log('Login: zadané Account ID → krok 1 se přeskakuje');
        accountId = username;
      } else {
        final accResp = await _dio.post<String>(
          '/General/AuthenticatePublisherAccount',
          data: jsonEncode({
            'accountName': username,
            'password': password,
            'applicationId': _applicationId,
          }),
          options: Options(responseType: ResponseType.plain),
        );
        // ⭐ B8-CGM: krok 1 odpověděl po akci nad relací ⇒ zahodit.
        if (!plati()) return _prihlaseniZahozeno();
        accountId = _unquote(accResp.data);
      }
      if (accountId == null || accountId.isEmpty || accountId == _invalidId) {
        _log('❌ Login: neplatný accountId (špatné údaje?)');
        lastError = 'Bad credentials';
        return VysledekPrihlaseniCgm.selhalo;
      }

      // Krok 2: accountId+password → sessionId (JSON string = quoted UUID).
      final sesResp = await _dio.post<String>(
        '/General/LoginPublisherAccountById',
        data: jsonEncode({
          'accountId': accountId,
          'password': password,
          'applicationId': _applicationId,
        }),
        options: Options(responseType: ResponseType.plain),
      );
      // ⭐ B8-CGM: krok 2 odpověděl po akci nad relací (přepnutí účtu, nové
      // připojení, odpojení) ⇒ ⛔ session, jméno, heslo ani lastError.
      if (!plati()) return _prihlaseniZahozeno();
      final sessionId = _unquote(sesResp.data);
      if (sessionId == null || sessionId.isEmpty || sessionId == _invalidId) {
        _log('❌ Login: neplatný sessionId (špatné údaje?)');
        lastError = 'Bad credentials';
        return VysledekPrihlaseniCgm.selhalo;
      }

      _sessionId = sessionId;
      _username = username;
      _password = password;
      _log('✅ Login OK');
      lastError = null;
      return VysledekPrihlaseniCgm.ok;
    } on DioException catch (e) {
      // B8-CGM: chyba zastaralého přihlášení ⛔ do UI nového účtu.
      if (!plati()) return _prihlaseniZahozeno();
      final msg = e.response?.statusCode != null
          ? 'HTTP ${e.response!.statusCode}'
          : e.message ?? 'Network error';
      _log('❌ Login selhal: $msg');
      lastError = msg;
      // ⭐ Z-5: bez odpovědi serveru ⇒ síť, ⛔ ne údaje. (Dexcom hlásí
      // špatné heslo i jako HTTP 500 — to má odpověď a zůstává „údaje".)
      if (e.response == null) priVypadkuSite?.call();
      return VysledekPrihlaseniCgm.selhalo;
    } catch (e) {
      if (!plati()) return _prihlaseniZahozeno();
      _log('❌ Login chyba: $e');
      lastError = '$e';
      return VysledekPrihlaseniCgm.selhalo;
    }
  }

  /// B8-CGM: zahozené přihlášení — jen řádek do logu, ⛔ žádný stav.
  VysledekPrihlaseniCgm _prihlaseniZahozeno() {
    _log('⏭️ Login zahozen: relace se mezitím změnila (přepnutí účtu / '
        'nové připojení / odpojení) — nic se nezapisuje');
    return VysledekPrihlaseniCgm.zahozeno;
  }

  /// Response bodies jsou JSON string (quoted UUID). Sundá obalové uvozovky;
  /// když už Dio dekódovalo na čistý String, vrátí ho beze změny.
  static String? _unquote(String? raw) {
    if (raw == null) return null;
    var s = raw.trim();
    if (s.length >= 2 && s.startsWith('"') && s.endsWith('"')) {
      s = s.substring(1, s.length - 1);
    }
    return s.trim();
  }

  // ── Fetch + parsování ────────────────────────────────────────

  /// Stáhne posledních ~24 h (max 288 hodnot) z Dexcom Share. Může vyhodit
  /// [DioException] (session/síť) — ošetřuje [_safeFetch].
  Future<List<_DexReading>> _fetchRaw() async {
    final resp = await _dio.post<String>(
      '/Publisher/ReadPublisherLatestGlucoseValues',
      queryParameters: {
        'sessionId': _sessionId,
        'minutes': 1440,
        'maxCount': 288,
      },
      data: '{}',
      options: Options(responseType: ResponseType.plain),
    );

    final body = resp.data;
    if (body == null || body.trim().isEmpty) return <_DexReading>[];
    final decoded = jsonDecode(body);
    if (decoded is! List) return <_DexReading>[];

    final out = <_DexReading>[];
    for (final e in decoded) {
      if (e is! Map) continue;

      // "Value": int mg/dL. mmol/L = Value / kMgdlNaMmol (18,0). Skip Value <= 0.
      final valueMgdl = (e['Value'] as num?)?.toInt();
      if (valueMgdl == null || valueMgdl <= 0) continue;
      final mmol = valueMgdl / kMgdlNaMmol;
      if (mmol < 0.5 || mmol > 40.0) continue; // validní rozsah

      // "WT": "Date(1688123456000)" → epoch MILISEKUNDY v UTC (world/system time).
      final ms = _parseWtMillis(e['WT']?.toString());
      if (ms == null) continue;
      final epochSeconds = ms ~/ 1000; // floor
      // Uloženo jako lokální DateTime téhož okamžiku (mirror LLU); push řeší
      // .toUtc(). Drift ukládá DateTime jako Unix sekundy → dedup i idempotency
      // sedí na TÉŽE zaokrouhlené sekundě.
      final timestamp =
          DateTime.fromMillisecondsSinceEpoch(epochSeconds * 1000);

      out.add(_DexReading(
        timestamp: timestamp,
        valueMmol: mmol,
        epochSeconds: epochSeconds,
      ),);
    }
    return out;
  }

  /// Bezpečný fetch: null = vypršelá session (→ re-login), prázdné = přechodná
  /// chyba (přeskoč tento poll). Mirror LLU logiky detekce expirace.
  Future<List<_DexReading>?> _safeFetch() async {
    if (!isLoggedIn) return null;
    try {
      return await _fetchRaw();
    } on DioException catch (e) {
      final status = e.response?.statusCode;
      final body = e.response?.data?.toString() ?? '';
      if (_isSessionError(status, body)) {
        _log('⚠️ Session vypršela — potřeba re-login');
        _sessionId = null;
        lastError = 'Session expired';
        return null;
      }
      _log('❌ Fetch selhal: ${e.message}');
      lastError = '${e.message}';
      return <_DexReading>[]; // přechodná síťová chyba — neřeš jako session
    } catch (e) {
      _log('❌ Fetch chyba: $e');
      lastError = '$e';
      return <_DexReading>[];
    }
  }

  /// Dexcom hlásí vypršelou session obvykle HTTP 500 + "SessionIdNotFound"
  /// (občas 401, nebo prázdné tělo s 500). Na tyto případy re-autentizujeme.
  static bool _isSessionError(int? status, String body) {
    if (status == 401) return true;
    if (status == 500 && body.trim().isEmpty) return true;
    final b = body.toLowerCase();
    return b.contains('sessionidnotfound') ||
        b.contains('sessionnotvalid') ||
        b.contains('invalidsession') ||
        b.contains('sessionid');
  }

  /// WT parser: "Date(1688123456000)" / "/Date(1688123456000+0000)/" → 1688123456000.
  /// Vezme první celočíselnou skupinu za `Date(` (případný tz offset ignoruje —
  /// WT je už UTC). Fallback: čistě číselný řetězec.
  static int? _parseWtMillis(String? wt) {
    if (wt == null) return null;
    final m = RegExp(r'Date\((-?\d+)').firstMatch(wt);
    if (m != null) return int.tryParse(m.group(1)!);
    return int.tryParse(wt.trim());
  }

  // ── Polling ──────────────────────────────────────────────────

  /// Spustí polling glukózy po 60 s (mirror LLU). Ukládá do lokální DB a hlídá
  /// alarmy.
  void startPolling() {
    if (_pollTimer != null) return;
    // AUD7-001: povol write-guardu zápis PŘED prvním (okamžitým) fetchem.
    _pollingActive = true;
    _log('Spouštím polling (60s)…');
    _pollAndSave(); // hned první fetch + uložení
    _pollTimer = Timer.periodic(
      const Duration(seconds: 60),
      (_) => _pollAndSave(),
    );
  }

  /// Zastaví polling. Idempotentní — opakované volání je bezpečné (`?.cancel()`).
  void stopPolling() {
    // AUD7-001: shoď příznak PŘED zrušením timeru (in-flight tick uvidí false).
    _pollingActive = false;
    _pollTimer?.cancel();
    _pollTimer = null;
    _log('Polling zastaven');
  }

  /// Tiché obnovení session z uložených credentials (mirror LLU). Odlišnost:
  /// throttlujeme jen NEúspěšné pokusy (viz [_lastFailedRelogin]) — vypršení
  /// session je u Dexcomu normální a re-login musí projít hned.
  Future<bool> _tryAutoRelogin() async {
    // ⭐ Z-1: běží explicitní připojení ⇒ ⛔ přihlašovat staré údaje (patří
    // relaci, kterou to připojení právě nahrazuje). ⛔ Ne `_lastFailedRelogin`
    // — není to selhání, další tik to zkusí znovu.
    if (_pripojeniBezi > 0) {
      _log('⏭️ Auto re-login vynechán: právě běží připojení účtu');
      return false;
    }
    // ⭐ B8-CGM: epocha relace PŘED prvním `await` (čtení údajů z úložiště
    // i přihlášení) — akce nad relací mezitím ⇒ výsledek se zahodí.
    final epocha = _epocha.hodnota;
    // Preferuj creds v paměti; fallback na provider (po restartu appky).
    var u = _username;
    var p = _password;
    var r = _region;
    if ((u == null || p == null) && credentialsProvider != null) {
      final creds = await credentialsProvider!();
      if (creds != null) {
        u = creds.$1;
        p = creds.$2;
        r = creds.$3;
      }
    }
    if (u == null || p == null) return false;

    final now = DateTime.now();
    if (_lastFailedRelogin != null &&
        now.difference(_lastFailedRelogin!) < const Duration(minutes: 5)) {
      return false; // cooldown po selhání (nejspíš špatné heslo)
    }
    // 🔴 R1-C / K-F9D-1 (run6): Dexcom odmítl údaje přihlášení z POZADÍ ⇒
    // popředí čeká se stejným odkladem (3 čtenáři téhož účtu ⇒ ochrana
    // proti zablokování účtu). Fail-open: nejde-li prefs číst ⇒ jako dřív.
    if (await DexcomOdklad.jeVOdkladuTed()) {
      _log('⏭️ Auto re-login vynechán: Dexcom nedávno odmítl údaje (odklad)');
      return false;
    }

    try {
      _log('Auto re-login po vypršení session…');
      var vypadekSite = false;
      final vysledek = await prihlasit(
        u,
        p,
        region: r,
        epocha: epocha,
        priVypadkuSite: () {
          vypadekSite = true;
        },
      );
      if (vysledek == VysledekPrihlaseniCgm.zahozeno) {
        // ⭐ B8-CGM: zahozené ⛔ není selhání ⇒ ⛔ 5min odklad. Jinak by nový
        // účet čekal 5 min na vlastní re-login (alarmy bez dat).
        return false;
      }
      final ok = vysledek == VysledekPrihlaseniCgm.ok;
      if (ok) {
        _lastFailedRelogin = null;
        // 🔴 R1-C: údaje platí ⇒ sdílený odklad pryč (⛔ zdržet poller).
        unawaited(DexcomOdklad.vynulujTed());
      } else if (vypadekSite) {
        // ⭐ Z-5 (revize B8, rozhodnutí majitele 1. 10. 2026: „oprav"):
        // výpadek sítě ⛔ není špatné heslo ⇒ ⛔ 5min odklad (dřív až 5 min
        // bez dat ⇒ alarm bez čerstvé hodnoty). Další pokus = další tik za
        // 60 s, takže smyčka nevznikne a Dexcom se síť nedotkne.
        _log('Auto re-login: síť neodpověděla — bez odkladu, další tik');
      } else {
        _lastFailedRelogin = now; // Dexcom odpověděl a odmítl ⇒ 5 min
      }
      return ok;
    } catch (e) {
      _lastFailedRelogin = now;
      _log('Auto re-login chyba: $e');
      return false;
    }
  }

  /// Jeden tik pollera pro testy (bez Timeru): povolí write-guard stejně
  /// jako [startPolling] a počká na doběhnutí [_pollAndSave].
  @visibleForTesting
  Future<void> debugPollOnce() {
    _pollingActive = true;
    return _pollAndSave();
  }

  Future<void> _pollAndSave() async {
    // ⭐ M12 (V1-B, 25. 9. 2026): generace účtu se zachytí PŘED fetchem
    // a ověřuje se před KAŽDÝM insertem, před streamem i před alarmem.
    // Dřív byla jediná kontrola PŘED smyčkou — přepnutí účtu uprostřed
    // zápisu 288 bodů zapsalo zbytek pod nový účet a spustilo jeho alarm.
    final generace = AccountScope.currentGeneration;
    bool porad() => _pollingActive && AccountScope.isCurrent(generace);

    // Vypršelá session → zkus tichý re-login místo čekání na uživatele.
    if (!isLoggedIn) {
      final ok = await _tryAutoRelogin();
      if (!ok) return;
    }

    var items = await _safeFetch();
    // null = session vypršela až teď → re-login + jeden retry (mirror LLU).
    if (items == null) {
      if (await _tryAutoRelogin()) {
        items = await _safeFetch();
      }
    }
    if (items == null || items.isEmpty) return;

    // AUD7-001 (audit Codex #7) write-guard: mezi fetchem a zápisem mohl
    // proběhnout logout / přepnutí účtu (stopPolling → _pollingActive=false,
    // AuthStorage token smazán). In-flight tick pollera účtu A pak NESMÍ zapsat
    // CGM (jinak pod účtem B) ani spustit alarm. Deterministicky hlídá
    // _pollingActive + generace účtu (M12); token (AccountSession) je
    // belt-and-suspenders.
    if (!porad() || !await AccountSession.hasActiveSession()) {
      _log('⏸️ write-guard: poller zastaven / účet se změnil — čtení zahozeno');
      return;
    }

    final dao = _glucoseDao;
    final userId = activeCgmUserId(_accountScope);

    // Ulož VŠECHNA nová čtení (source-aware dedup) + najdi nejnovější. Díky
    // maxCount=288 to zároveň zaceluje díry (redundance jako serverový poller).
    _DexReading? newest;
    for (final it in items) {
      if (newest == null || it.epochSeconds > newest.epochSeconds) newest = it;
      if (dao != null) {
        // SOURCE-AWARE dedup: Libre čtení na stejném timestampu Dexcom NEshodí.
        final exists =
            await dao.existsByTimestampAndSource(it.timestamp, _source);
        if (!exists) {
          // M12: ⛔ účet se změnil ⇒ zbytek se NEZAPÍŠE a NEALARMUJE.
          if (!porad()) {
            _log('⏸️ write-guard: účet se změnil uprostřed zápisu — '
                'zbytek zahozen');
            return;
          }
          final now = DateTime.now();
          try {
            await dao.insertReading(
              GlucoseReadingsTableCompanion(
                // DETERMINISTICKÝ localUuid = idempotency_key (SyncService push
                // posílá idempotency_key = localUuid). MUSÍ sedět se serverem
                // (dexcom_{int(epoch)}) → server telefonní i serverovou kopii
                // TÉHOŽ čtení dedupne → žádné zdvojení dat.
                localUuid: Value('dexcom_${it.epochSeconds}'),
                // M12: user_id aktivního účtu (dřív natvrdo 1).
                userId: Value(userId),
                value: Value(it.valueMmol),
                timestamp: Value(it.timestamp),
                source: const Value(_source),
                syncStatus: const Value('pending'),
                createdAtLocal: Value(now),
                updatedAtLocal: Value(now),
              ),
            );
          } catch (e) {
            // localUuid má unique() → deterministický klíč navíc zajišťuje
            // idempotenci na úrovni DB. Případná kolize (souběh) je bezpečná:
            // zaloguj (viditelné v debug logu), ale NEshoď polling.
            _log('⚠️ Insert dexcom_${it.epochSeconds} přeskočen: $e');
          }
        }
      }
    }

    if (newest == null) return;

    // M12: poslední await byl insert — ověř účet před streamem/alarmem.
    if (!porad()) {
      _log('⏸️ účet se změnil — stream ani alarm se nespustí');
      return;
    }

    // Stream + alarm jen pro GENUINE nové nejnovější čtení (Dexcom ~5min cadence
    // vs 60s poll → jinak by se alarm přehrál vícekrát pro tutéž hodnotu).
    if (_lastEmittedEpoch == newest.epochSeconds) return;
    _lastEmittedEpoch = newest.epochSeconds;

    final reading = GlucoseReading(
      timestamp: newest.timestamp,
      value: newest.valueMmol,
    );
    lastReading = reading;
    _glucoseController.add(reading);
    _log('Glukóza: ${newest.valueMmol.toStringAsFixed(2)} mmol/L');

    // Kontrola prahů + trendových notifikací.
    // 🔁 V1-B (25. 9. 2026) — M04 + K2-1 (stejně jako Libre poller):
    //  * trend „3 proti 3" (`trendRateForAlarm`) z řady TÉHOŽ zdroje, ne ze
    //    dvou bodů `(v − prev) / dtMinutes` — tentýž výpočet jako pozadí;
    //  * alarm jen když Dexcom je zdroj, podle kterého se alarmuje
    //    (`selectForAlarm` = výběr obrazovky). *„pokud mám data ze dvou CGM
    //    → beru ten s prioritou na všechno včetně alarmů"* (K2-1).
    //  * ⭐ DK5: Dexcom jediný zdroj s daty ⇒ výběr = Dexcom ⇒ alarmuje.
    // `sourceId` dál směruje čtení do vlastní brány per zdroj (2026-08-25).
    try {
      final decision = await ForegroundCgmAlarm.evaluate(
        pollerSourceId: alarmSourceId,
        pollerSourceValue: _source,
        readingValue: reading.value,
        readingTimestamp: reading.timestamp,
        // Body z téhle odpovědi (i bez DB) — řada pro trend.
        inMemoryRows: <CgmRowLike>[
          for (final it in items)
            CgmRowLike(
              source: _source,
              value: it.valueMmol,
              timestamp: it.timestamp,
            ),
        ],
        dao: dao,
      );
      if (!porad()) {
        _log('⏸️ alarm: účet se změnil — nevyhodnocuji');
        return;
      }
      if (!decision.drives) {
        _log('alarm: hlídá se podle ${decision.selection.label ?? '?'} '
            '(priorita, K2-1) — Dexcom nealarmuje');
        return;
      }
      await alarmSink(
        reading.value,
        trendMmolPerMin: decision.trend,
        readingTimestamp: reading.timestamp,
        sourceId: alarmSourceId,
      );
    } catch (_) {
      // Selhání notifikace nesmí shodit polling.
    }
  }

  // ── connect / disconnect (provisioning obou cest) ────────────

  /// Připojí Dexcom Share účet: ověří creds přihlášením, uloží je lokálně,
  /// spustí real-time poller A ZÁROVEŇ je pošle na server
  /// (POST /api/v1/dexcom/connect) → rozjede serverovou 24/7 záložní cestu.
  /// JEDNO přihlášení provisní OBĚ cesty (plná redundance).
  ///
  /// Vrací true, pokud telefonní cesta (login) uspěla. Server push je
  /// best-effort (selhání serveru NESHODÍ telefonní real-time cestu).
  ///
  /// ⭐ VINT-01 (audit 2026-09-27, rozhodnutí 28. 9. — Q-C1 A): generace účtu
  /// zachycená na začátku a ověřená po KAŽDÉM `await` (před uložením údajů,
  /// před spuštěním polleru, po POSTu). Dřív: připojuješ Dexcom → mezitím
  /// odhlášení a přihlášení jiného účtu ⇒ údaje prvního člověka se uložily
  /// pod nový účet (a při každém startu se znovu přihlásily) a server dostal
  /// jeho Dexcom pod účtem B ⇒ cizí glykémie. Při přerušení vrací `false`
  /// a [lastError] = [chybaZmenaUctu] (UI: „Mezitím se změnil účet — připoj
  /// senzor znovu").
  ///
  /// ⭐ B8-CGM: připojení začíná NOVOU epochu relace ⇒ rozběhnuté starší
  /// přihlášení (auto re-login, start aplikace) se zahodí. A naopak: když
  /// tohle připojení předběhne novější akce (přepnutí účtu, další
  /// připojení, odpojení), vrátí `false` a ⛔ na relaci nesahá — patří té
  /// novější akci (dřív by `_prerusenoZmenouUctu` zastavil poller a smazal
  /// session NOVÉHO účtu ⇒ CGM bez dat).
  ///
  /// ⭐ Z-1: po celou dobu připojení drží [_pripojeniBezi] ⇒ auto re-login
  /// starými údaji se mezitím nespustí (snížení ve `finally`).
  ///
  /// ⭐ Z-3 (revize B8, majitel 1. 10. 2026: „Z3 udělej"): [priPredbehnuti]
  /// se zavolá, když `false` znamená „připojení předběhla novější akce"
  /// (přepnutí účtu / odpojení), ⛔ ne špatné údaje. [lastError] se tu
  /// záměrně nemění (patří té novější akci) ⇒ dialog by jinak radil
  /// kontrolovat Account ID. Zpětné volání je per volání.
  Future<bool> connect(String username, String password,
      {String region = 'ous', void Function()? priPredbehnuti,}) async {
    _pripojeniBezi++;
    try {
      return await _pripojit(
        username,
        password,
        region: region,
        priPredbehnuti: priPredbehnuti,
      );
    } finally {
      _pripojeniBezi--;
    }
  }

  Future<bool> _pripojit(String username, String password,
      {required String region, void Function()? priPredbehnuti,}) async {
    bool predbehnut() {
      priPredbehnuti?.call();
      return _connectPredbehnut();
    }

    final epocha = _epocha.nova();
    final generace = AccountScope.currentGeneration;
    final vysledek = await prihlasit(
      username,
      password,
      region: region,
      epocha: epocha,
    );
    if (vysledek == VysledekPrihlaseniCgm.zahozeno) {
      return predbehnut();
    }
    if (!AccountScope.isCurrent(generace)) return _prerusenoZmenouUctu();
    if (vysledek != VysledekPrihlaseniCgm.ok) {
      _log('❌ connect: přihlášení k Dexcomu selhalo');
      return false;
    }
    // 🔴 R1-C / K-F9D-1: ručně zadané údaje Dexcom přijal ⇒ sdílený odklad
    // pozadí pryč (pozadí se přihlásí hned v dalším cyklu). `unawaited` ⇒
    // ⛔ nová mezera mezi kontrolou účtu a uložením údajů (VINT-01).
    unawaited(DexcomOdklad.vynulujTed());

    // Ulož creds lokálně (secure storage přes injection callback).
    try {
      await credentialsSaver?.call(username, password, region);
    } catch (e) {
      _log('⚠️ Uložení creds selhalo: $e'); // NIKDY neloguj heslo
    }
    // ⭐ B8-CGM: mezitím novější akce nad relací ⇒ ⛔ poller ani server.
    if (!_epocha.plati(epocha)) return predbehnut();
    // ⭐ VINT-01: změna účtu během ukládání ⇒ ⛔ poller ani server. (Úklid
    // při přepnutí běží až PO zvýšení generace, takže údaje zapsané před
    // ním smaže sám — tady se na úložiště nesahá.)
    if (!AccountScope.isCurrent(generace)) return _prerusenoZmenouUctu();

    // Rozjeď real-time poller (primární cesta pro alarmy).
    startPolling();

    // ZÁROVEŇ pošli creds na server → serverová 24/7 záloha.
    await _pushCredentialsToServer(
      username,
      password,
      region,
      generace: generace,
    );
    // ⭐ B8-CGM: novější akce během POSTu ⇒ poctivě `false`, ⛔ bez zásahu.
    if (!_epocha.plati(epocha)) return predbehnut();
    if (!AccountScope.isCurrent(generace)) {
      // ⛔ Poller se nezastavuje (při přepnutí ho zastavil úklid účtu, při
      // novém přihlášení TÉHOŽ účtu má běžet dál — GlucoBite nesmí zůstat
      // bez CGM). Jen se poctivě řekne, že připojení nedoběhlo.
      _log('⛔ connect: účet se změnil během odesílání na server');
      lastError = chybaZmenaUctu;
      return false;
    }

    return true;
  }

  /// ⭐ VINT-01: strojový kód „účet se během připojování změnil".
  static const String chybaZmenaUctu = 'account_changed';

  /// ⭐ VINT-01: připojení přerušené změnou účtu ⇒ zahodit JEN stav v paměti
  /// (session, jméno, heslo, poller). ⛔ Úložiště patří novému účtu.
  bool _prerusenoZmenouUctu() {
    _log('⛔ connect: účet se mezitím změnil — připojení zahozeno');
    zahoditRelaciVPameti();
    lastError = chybaZmenaUctu;
    return false;
  }

  /// ⭐ B8-CGM: připojení předběhla novější akce nad relací ⇒ ⛔ nesahat na
  /// session, poller ani [lastError] (patří té novější akci).
  bool _connectPredbehnut() {
    _log('⏭️ connect: mezitím novější akce nad relací — připojení zahozeno');
    return false;
  }

  /// ⭐ VINT-01: zastaví poller a zapomene session v paměti — ⛔ bez mazání
  /// uložených údajů a bez serveru (na rozdíl od [clearCredentials] /
  /// [disconnect]). Pro přerušené připojení a start aplikace, kdy údaje
  /// mezitím zmizely z úložiště.
  ///
  /// ⭐ B8-CGM: nová epocha relace ⇒ rozběhnuté přihlášení se zahodí.
  void zahoditRelaciVPameti() {
    _epocha.nova();
    stopPolling();
    _sessionId = null;
    _username = null;
    _password = null;
    _lastEmittedEpoch = null;
    _lastFailedRelogin = null;
    lastReading = null;
  }

  /// Odpojí Dexcom Share: zastaví poller, smaže lokální creds a odpojí i server
  /// (DELETE /api/v1/dexcom/disconnect).
  Future<void> disconnect() async {
    _epocha.nova(); // ⭐ B8-CGM: rozběhnuté přihlášení se zahodí
    stopPolling();
    _sessionId = null;
    _username = null;
    _password = null;
    _lastEmittedEpoch = null;
    _lastFailedRelogin = null;
    lastReading = null;
    lastError = null;

    try {
      await credentialsCleaner?.call();
    } catch (e) {
      _log('⚠️ Smazání creds selhalo: $e');
    }

    await _deleteCredentialsFromServer();
    _log('Odpojeno');
  }

  /// Server push creds — rozjede serverovou 24/7 záložní cestu. Best-effort:
  /// chyba serveru nesmí shodit telefonní real-time cestu. NIKDY neloguj heslo.
  Future<void> _pushCredentialsToServer(
    String username,
    String password,
    String region, {
    int? generace,
  }) async {
    final dio = _serverDio;
    if (dio == null) return;
    // ⭐ VINT-01: účet se změnil ještě před odesláním ⇒ ⛔ neposílat.
    if (generace != null && !AccountScope.isCurrent(generace)) return;
    try {
      await dio.post<dynamic>(
        ApiConstants.dexcomConnectPath,
        data: {
          'username': username,
          'password': password,
          'region': region,
        },
        // ⭐ VINT-01: vázáno na účet ⇒ AuthInterceptor ho po přepnutí ⛔
        // nepustí s tokenem nového účtu.
        options: generace == null
            ? null
            : GeneraceUctuPozadavku.oznacit(generace),
      );
      _log('✅ Server push OK — 24/7 záloha aktivní');
    } on DioException catch (e) {
      _log('⚠️ Server push selhal (HTTP ${e.response?.statusCode}) — '
          'telefonní cesta běží dál');
    } catch (_) {
      _log('⚠️ Server push chyba — telefonní cesta běží dál');
    }
  }

  Future<void> _deleteCredentialsFromServer() async {
    await stopServerConnection();
  }

  /// AUD8-009 (audit #8, 2026-07): zastaví SERVEROVOU 24/7 Dexcom connection
  /// PŘIHLÁŠENÉHO účtu (DELETE /api/v1/dexcom/disconnect).
  ///
  /// Vrací `true` jen při potvrzeném úspěchu; `false` = nepovedlo se (server
  /// nedostupný / chyba) → volající NESMÍ tvrdit, že je zastaveno.
  ///
  /// POZOR: endpoint pracuje s účtem, kterým je klient PRÁVĚ přihlášený. Nedá
  /// se jím proto uklidit connection PŘEDCHOZÍHO účtu po přepnutí — v tu chvíli
  /// už Dio nosí token nového účtu a smazali bychom cizí (jeho vlastní)
  /// napojení. Proto je tohle akce dostupná uživateli, ne automatika switche
  /// (viz `auth_repository_impl._clearCgmCredentials`).
  Future<bool> stopServerConnection() async {
    final dio = _serverDio;
    if (dio == null) return false;
    try {
      await dio.delete<dynamic>(ApiConstants.dexcomDisconnectPath);
      _log('✅ Server odpojen');
      return true;
    } on DioException catch (e) {
      // 404 = na serveru žádná connection není → cíl je splněn.
      if (e.response?.statusCode == 404) {
        _log('Server: žádná connection (404)');
        return true;
      }
      _log('⚠️ Server disconnect selhal (HTTP ${e.response?.statusCode})');
      return false;
    } catch (_) {
      _log('⚠️ Server disconnect chyba');
      return false;
    }
  }

  /// AUD8-009: stav SERVEROVÉ 24/7 connection přihlášeného účtu
  /// (GET /api/v1/dexcom/status).
  ///
  /// Server běží nezávisle na telefonu: přežije odhlášení, přepnutí účtu,
  /// reinstalaci i výměnu telefonu (lokální creds v secure storage se
  /// NEPŘENÁŠEJÍ). Bez tohoto dotazu appka o běžícím serverovém stahování
  /// vůbec neví a tvrdí „nepřipojeno", i když server data dál stahuje.
  ///
  /// `null` = NEVÍME (server nedostupný / starý backend / chybí Dio) — volající
  /// v tom případě NESMÍ tvrdit ani „běží", ani „neběží".
  Future<DexcomServerStatus?> fetchServerStatus() async {
    final dio = _serverDio;
    if (dio == null) return null;
    try {
      final res = await dio.get<dynamic>(ApiConstants.dexcomStatusPath);
      final data = res.data;
      if (data is! Map) return null;
      return DexcomServerStatus(
        connected: data['connected'] == true,
        region: data['region'] as String?,
        lastSync: DateTime.tryParse(data['last_sync'] as String? ?? ''),
      );
    } catch (_) {
      return null; // neznámý stav — fail-open, nic netvrdíme
    }
  }

  // ── Cleanup ──────────────────────────────────────────────────

  /// AUD7-001-residual (audit Codex #7): smaže LOKÁLNÍ Dexcom přihlašovací
  /// údaje při logout/přepnutí účtu. Zrcadlí [disconnect], ale ZÁMĚRNĚ NEVOLÁ
  /// server ([_deleteCredentialsFromServer]) — serverová 24/7 Dexcom connection
  /// se řeší mimo mobil (follow-up); tady jen uzavíráme lokální cestu, aby
  /// injection.dart pollery na PŘÍŠTÍM startu nenastartoval pod cizím účtem.
  /// Maže: in-memory stav + zastaví poller + creds v secure storage (přes
  /// [credentialsCleaner], který zároveň shodí „dexcom connected" flag →
  /// lifecycle auto-start na dalším startu se nespustí).
  /// best-effort — dílčí selhání NESMÍ shodit logout/switch.
  Future<void> clearCredentials() async {
    // ⭐ B8-CGM: přepnutí účtu ⇒ nová epocha relace ⇒ rozběhnuté přihlášení
    // předchozího účtu (auto re-login, start) se po odpovědi ZAHODÍ.
    _epocha.nova();
    stopPolling();
    _sessionId = null;
    _username = null;
    _password = null;
    _lastEmittedEpoch = null;
    _lastFailedRelogin = null;
    lastReading = null;
    lastError = null;
    try {
      await credentialsCleaner?.call();
    } catch (e) {
      _log('clearCredentials: smazání creds selhalo: $e');
    }
  }

  /// Uvolní prostředky.
  void dispose() {
    stopPolling();
    _glucoseController.close();
    _logController.close();
  }
}

/// AUD8-009: stav SERVEROVÉ 24/7 Dexcom connection přihlášeného účtu.
/// Nezávislý na lokálním „dexcom connected" příznaku — server stahuje dál i
/// po odhlášení, přepnutí účtu nebo výměně telefonu.
@immutable
class DexcomServerStatus {
  const DexcomServerStatus({
    required this.connected,
    this.region,
    this.lastSync,
  });

  final bool connected;
  final String? region;
  final DateTime? lastSync;
}

/// Interní parsovaná Dexcom hodnota (mg/dL → mmol/L + WT epoch v sekundách).
class _DexReading {
  const _DexReading({
    required this.timestamp,
    required this.valueMmol,
    required this.epochSeconds,
  });

  final DateTime timestamp;
  final double valueMmol;
  final int epochSeconds;
}
