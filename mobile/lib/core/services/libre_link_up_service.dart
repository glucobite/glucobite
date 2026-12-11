import 'dart:async';
import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:dio/dio.dart';
import 'package:drift/drift.dart' hide JsonKey;
import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_session.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/epocha_relace_cgm.dart'; // B8-CGM
import 'package:mobile/core/services/libre_link_up_glucose_parser.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/remote/generace_uctu_pozadavku.dart'; // VINT-01

/// ⭐ MCG03 (audit 2026-09-23, V4-C): e-mail LibreLinkUp do logu / UI
/// ⛔ NIKDY celý. Čistá funkce, ⛔ nikdy nehází (jakýkoli vstup).
///
///   • `jana.novak@gmail.com` ⇒ `ja***@g***.com`
///   • krátká část před „@" (≤ 3 znaky) ⇒ nic z ní (`a@x.cz` ⇒ `***@x***.cz`)
///   • bez „@" (překlep) ⇒ `***` — mohl by to být celý e-mail
///   • prázdný ⇒ `(prázdný e-mail)`
String maskLluEmail(String email) {
  final e = email.trim();
  if (e.isEmpty) return '(prázdný e-mail)';
  final at = e.indexOf('@');
  if (at < 0) return '***';
  final local = e.substring(0, at);
  final domain = e.substring(at + 1);
  final visibleLocal = local.length >= 4 ? local.substring(0, 2) : '';
  final dot = domain.lastIndexOf('.');
  final String maskedDomain;
  if (domain.isEmpty) {
    maskedDomain = '***';
  } else if (dot <= 0) {
    maskedDomain = '${domain.substring(0, 1)}***';
  } else {
    maskedDomain = '${domain.substring(0, 1)}***${domain.substring(dot)}';
  }
  return '$visibleLocal***@$maskedDomain';
}

/// M83+M85: LibreLinkUp cloud API service.
///
/// Provides CGM glucose readings via Abbott's LibreLinkUp API.
/// Used as backup/validation data source when BLE is unavailable.
///
/// API endpoints (EU region):
/// - POST /llu/auth/login → auth token
/// - GET  /llu/connections → sensor connections
/// - GET  /llu/connections/{patientId}/graph → glucose data
///
/// M85: User-Agent MUST masquerade as iOS/Android app.
/// Dart default User-Agent ("Dart/3.x") triggers 403!
///
/// Polling: every 60s (matches sensor reading interval).
/// Latency: 1-5 min behind real-time BLE data.
class LibreLinkUpService {
  LibreLinkUpService({
    Dio? dio,
    GlucoseReadingDao? glucoseDao,
    AccountScope? accountScope,
  })  : _dio = dio ??
            Dio(BaseOptions(
              baseUrl: _baseUrlEu,
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 15),
              headers: _defaultHeaders,
            ),),
        _glucoseDao = glucoseDao,
        _accountScope = accountScope;

  static const _baseUrlEu = 'https://api-eu.libreview.io';

  /// ID zdroje v registru (`CgmSourceRegistry`) — pro výběr alarmu (K2-1).
  static const String alarmSourceId = 'libre_linkup';

  /// Hodnota sloupce `glucose_readings.source`, kterou tenhle poller zapisuje.
  static const String sourceValue = 'libre_api';

  /// Zrcadlo pro background isolate (čte ho `BackgroundCgmService`).
  static const String prefBgAuthToken = 'bg_llu_auth_token';
  static const String prefBgRegion = 'bg_llu_region';

  /// ⭐ INT01 (Q16 B): ZVOLENÝ člověk. Tentýž klíč čte background isolate
  /// (`BackgroundCgmService.prefLluPatientIdKey`) ⇒ pozadí stahuje jen jeho.
  /// ⛔ Automatika ho NIKDY nepřepíše jiným člověkem — změní ho jen výslovná
  /// volba uživatele (nebo odpojení, které ho smaže).
  static const String prefBgPatientId = 'bg_llu_patient_id';

  /// ID člověka, kterého uživatel VÝSLOVNĚ potvrdil (výběr při připojení
  /// nebo účet s jediným člověkem). Starý záznam z doby „bral se první" ho
  /// nemá ⇒ při > 1 člověku se appka jednou zeptá (V1-G1 `patients_count`).
  static const String prefPatientConfirmedId = 'llu_patient_confirmed_id';

  /// Podle čeho se zapisuje `user_id` lokálních čtení (M12). `null` ⇒ GetIt.
  final AccountScope? _accountScope;

  /// M86: Abbott minimum version (from API response: minimumVersion=4.16.0).
  /// Single constant — change here when Abbott bumps again.
  static const _lluVersion = '4.16.0';

  /// M85+M86: Headers masquerading as iOS LibreLinkUp app.
  /// CRITICAL: User-Agent must NOT contain "Dart" — Abbott rejects it!
  static const _defaultHeaders = <String, String>{
    'User-Agent':
        'LibreLinkUp/$_lluVersion (iPhone; iOS 17.4.1; Scale/3.00)',
    'product': 'llu.ios',
    'version': _lluVersion,
    'content-type': 'application/json',
    'accept-encoding': 'gzip, deflate, br',
    'cache-control': 'no-cache',
    'connection': 'Keep-Alive',
  };

  final Dio _dio;
  final GlucoseReadingDao? _glucoseDao;
  String? _authToken;
  String? _accountId; // M84: SHA256(userId) for account-id header
  String? _loginEmail; // M85: for login-id header
  String? _userId; // M85: raw userId for fallback
  String? _patientId;
  Timer? _pollTimer;

  /// AUD7-001 (audit Codex #7): deterministický příznak „poller má běžet".
  /// Nastaven na `true` v [startPolling] (PŘED prvním fetchem), na `false` v
  /// [stopPolling]. Write-guard v [_pollAndSave] ho čte SYNCHRONNĚ těsně před
  /// zápisem, takže in-flight tick, kterému mezitím logout/přepnutí účtu zavolá
  /// [stopPolling], už CGM do DB NEZAPÍŠE (jinak by čtení účtu A přistálo pod
  /// účtem B). Doplňuje [AccountSession.hasActiveSession] (token) jako
  /// belt-and-suspenders.
  bool _pollingActive = false;

  // AUDIT-FIX 2026-06 v2: auto re-login při 401 v polling smyčce (audit
  // §4.4). Provider vrací (email, password) z bezpečného úložiště — nastavuje
  // ho injection.dart, aby service nezávisela na UserSettingsService.
  Future<(String, String)?> Function()? credentialsProvider;

  /// AUD7-001-residual (audit Codex #7): smaže LLU přihlašovací údaje z
  /// bezpečného úložiště (nastavuje injection.dart → UserSettings). Stejná
  /// dekapling filozofie jako [credentialsProvider] — service nezná
  /// UserSettingsService. Volá ho [clearCredentials] při logout/přepnutí účtu.
  Future<void> Function()? credentialsCleaner;

  /// Autentizovaný Dio (JWT) pro server push v [connect]/[disconnect] — rozjede
  /// serverovou 24/7 LLU zálohu (mirror [DexcomShareService] `_serverDio`).
  /// Nastavuje injection.dart na `apiClient.dio` (stejný, co používá Sync).
  /// Když je null (nenastaveno / bez serveru), server push se tiše přeskočí a
  /// telefonní real-time cesta běží beze změny.
  Dio? serverDio;

  DateTime? _lastAutoReloginAttempt;

  /// ⭐ B8-CGM (nález 1, VM29-02): epocha relace — mění ji JEN explicitní
  /// akce nad relací ([connectWithResult] / [connect] a [logout], který
  /// volají [clearCredentials], [disconnect], přerušené připojení
  /// i [zahoditPoZmizelychUdajich]). ⛔ Ne [stopPolling] (odhlášení téhož
  /// účtu, #190) a ⛔ ne generace účtu (past R1).
  final EpochaRelaceCgm _epocha = EpochaRelaceCgm();

  /// ⭐ Z-1 (revize B8 + audit 1. 10. 2026, rozhodnutí majitele 1. 10.:
  /// opravit): kolik explicitních [connectWithResult] právě běží. Tik
  /// pollera, který re-login začne až BĚHEM připojení B, by z úložiště
  /// vzal údaje A (SettingsCubit ukládá až PO připojení) s NOVOU epochou
  /// a doběhnutím po B přepsal token na A. Dokud je čítač > 0,
  /// [_tryAutoRelogin] se nepřihlašuje a ⛔ nespotřebuje 10min odklad.
  int _pripojeniBezi = 0;

  /// AUD8-006 (2026-07-31): kanonická IANA zóna pro NAIVNÍ Abbott timestampy —
  /// tatáž, kterou používá server (`user_profiles.timezone`). `null` ⇒ fallback
  /// na zónu zařízení = dosavadní chování (a tím i beze změny idempotency klíčů
  /// u uživatele, kde se zóna profilu a zařízení shodují).
  String? _canonicalTz;

  /// Načte kanonickou zónu z prefs. Volá se na začátku každého fetch cyklu —
  /// je to jedno levné čtení z už načtených SharedPreferences. Best-effort:
  /// při jakémkoli selhání zůstane `null` (zóna zařízení).
  Future<void> _refreshCanonicalTz() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final tzName = prefs.getString(PrefKeys.cgmLibreTimezone);
      _canonicalTz = (tzName != null && tzName.isNotEmpty) ? tzName : null;
    } catch (_) {
      // ponech předchozí hodnotu / null
    }
  }

  final _glucoseController = StreamController<GlucoseReading>.broadcast();
  final _logController = StreamController<String>.broadcast();

  /// Stream of glucose readings from LibreLinkUp API.
  Stream<GlucoseReading> get glucoseStream => _glucoseController.stream;

  /// Stream of log messages for debug display.
  Stream<String> get logStream => _logController.stream;

  /// Full log history.
  final List<String> logHistory = [];

  /// Last fetched glucose reading.
  GlucoseReading? lastReading;

  /// Last error message.
  String? lastError;

  /// M92: Sensor info from LLU connections response.
  LluSensorInfo? sensorInfo;

  /// ⭐ INT01 (Q16 B): VŠICHNI lidé, které LLU účet sleduje (pořadí Abbottu),
  /// z posledního [fetchConnections]. Pro výběr „koho sledovat".
  List<LluPatientOption> patientOptions = const <LluPatientOption>[];

  /// ⭐ INT01: výsledek posledního výběru člověka ([fetchConnections]).
  LluPatientStatus patientStatus = LluPatientStatus.unknown;

  /// `true` = účet sleduje víc lidí a uložený člověk nebyl nikdy výslovně
  /// potvrzen (starý záznam z doby „bral se první"). Data se dál berou od
  /// uloženého člověka (⛔ nic nezmizí potichu, DK11), jen se appka zeptá.
  bool patientConfirmationNeeded = false;

  /// Kód chyby posledního pushe na server (`LLU_MULTIPLE_PATIENTS`,
  /// `LLU_PATIENT_NOT_FOUND`, `HTTP 500` …), `null` = OK / nic neposláno.
  String? lastServerPushError;

  /// Kdy se naposledy znovu ověřoval chybějící člověk (throttle, viz
  /// [_pollAndSave]).
  DateTime? _lastPatientRecheck;

  /// Kam poller posílá čtení k vyhodnocení alarmu. Produkčně
  /// [BackgroundCgmService.checkGlucoseAlarm]; testy ho nahradí záznamníkem
  /// (skutečné notifikace v unit testu nejdou).
  @visibleForTesting
  CgmAlarmSink alarmSink = BackgroundCgmService.checkGlucoseAlarm;

  /// Whether we have a valid auth token.
  bool get isLoggedIn => _authToken != null;

  /// Whether we have a connected sensor/patient.
  bool get isConnected => _patientId != null;

  /// Whether polling is active.
  bool get isPolling => _pollTimer != null;

  void _log(String msg) {
    final ts = DateTime.now().toIso8601String().substring(11, 19);
    final entry = '[$ts] LLU: $msg';
    logHistory.add(entry);
    _logController.add(entry);
    debugPrint(entry);
  }

  // ── Authentication ─────────────────────────────────────────

  /// Login to LibreLinkUp API.
  ///
  /// Returns true on success. Token is stored internally.
  /// [email] and [password] are LibreView/LibreLinkUp credentials.
  ///
  /// ⭐ VINT-01 (Q-C1 A): [generace] = generace účtu, pod kterou uživatel
  /// připojení spustil ([connectWithResult]). Změní-li se účet, zatímco
  /// Abbott odpovídá, ⛔ nic se nenastaví ani nezrcadlí do SharedPreferences
  /// (jinak by se zrcadlo `bg_llu_*`, které úklid při odhlášení smazal,
  /// zapsalo znovu pod nový účet). Start aplikace generaci NEpředává (past:
  /// obnova session ji smí zvednout — viz `injection.dart`).
  ///
  /// B8-CGM: `true` jen pro [VysledekPrihlaseniCgm.ok]; zahozené přihlášení
  /// (viz [prihlasit]) vrací `false` (zpětná kompatibilita volajících).
  Future<bool> login(String email, String password, {int? generace}) async =>
      (await prihlasit(email, password, generace: generace)) ==
      VysledekPrihlaseniCgm.ok;

  /// ⭐ B8-CGM (nález 1, VM29-02): přihlášení se třemi výsledky.
  ///
  /// Epocha relace se zachytí PŘED prvním `await` ([epocha] = hodnota
  /// zachycená volajícím ještě dřív, jinak aktuální) a ověří se po KAŽDÉM
  /// `await` — před zápisem tokenu, hlaviček (`authorization`, `account-id`,
  /// `login-id`), zrcadla `bg_llu_*`, adresy při přesměrování regionu
  /// i [lastError]. Mezitím přepnutí účtu / nové připojení / odpojení ⇒
  /// [VysledekPrihlaseniCgm.zahozeno] bez vedlejších účinků (dřív pozdní
  /// odpověď účtu A přepsala token, hlavičky i zrcadlo účtu B ⇒ výpadek
  /// Libre u B na telefonu i na pozadí).
  ///
  /// ⭐ Z-5 (Libre): [priVypadkuSite] se zavolá, jen když se požadavek
  /// prokazatelně NEDOSTAL k Abbottu (spojení se nenavázalo —
  /// `connectionError` / `connectionTimeout`). ⛔ Ne timeout po odeslání:
  /// tam Abbott pokus mohl započítat do limitu (429).
  Future<VysledekPrihlaseniCgm> prihlasit(
    String email,
    String password, {
    int? generace,
    int? epocha,
    void Function()? priVypadkuSite,
  }) async {
    final zachycena = epocha ?? _epocha.hodnota;
    bool plati() => _epocha.plati(zachycena);
    if (!plati()) return _prihlaseniZahozeno();
    // ⭐ B8-CGM: `_loginEmail` (hlavička `login-id`) se nastaví až po
    // ověření odpovědi — dřív se přepsal hned tady, PŘED `await`.
    // ⭐ MCG03 (audit 2026-09-23, V4-C): maskování, které NEUMÍ spadnout.
    // 🪤 Dřív `replaceRange(2, indexOf('@'))` MIMO try: „a@x.cz", prázdný
    // text nebo text bez „@" ⇒ RangeError ⇒ přihlášení se nevrátilo a
    // formulář se točil donekonečna. A u „ab@x.cz" nemaskovalo nic.
    _log('Login attempt: ${maskLluEmail(email)}');
    _log('Headers: ${_dio.options.headers.keys.join(', ')}');

    try {
      final response = await _dio.post<Map<String, dynamic>>(
        '/llu/auth/login',
        data: jsonEncode({
          'email': email,
          'password': password,
        }),
      );

      // ⭐ B8-CGM: odpověď po akci nad relací ⇒ ⛔ token, hlavičky,
      // zrcadlo, přesměrování ani lastError.
      if (!plati()) return _prihlaseniZahozeno();
      if (_ucetSeZmenil(generace)) {
        _log('⛔ Login: účet se mezitím změnil — nic se nenastaví');
        lastError = chybaZmenaUctu;
        return VysledekPrihlaseniCgm.selhalo;
      }
      final data = response.data;
      if (data == null) {
        _log('❌ Login: null response');
        lastError = 'Null response';
        return VysledekPrihlaseniCgm.selhalo;
      }

      // Check for redirect (some regions redirect to different API)
      final redirect = data['data']?['redirect'] as bool?;
      final region = data['data']?['region'] as String?;
      if (redirect == true && region != null) {
        _log('Redirect to region: $region');
        _dio.options.baseUrl = 'https://api-$region.libreview.io';
        // Retry login on redirected region
        // ⭐ B8-CGM: TATÁŽ epocha ⇒ i přesměrovaný pokus se po akci zahodí.
        return prihlasit(
          email,
          password,
          generace: generace,
          epocha: zachycena,
          priVypadkuSite: priVypadkuSite,
        );
      }

      // Extract auth token
      final authTicket = data['data']?['authTicket'];
      if (authTicket == null) {
        _log('❌ Login: no authTicket in response');
        lastError = 'No auth ticket';
        return VysledekPrihlaseniCgm.selhalo;
      }

      _authToken = authTicket['token'] as String?;
      if (_authToken == null) {
        _log('❌ Login: no token in authTicket');
        lastError = 'No token';
        return VysledekPrihlaseniCgm.selhalo;
      }
      _loginEmail = email;

      // M84+M85: Extract userId → account-id + login-id headers
      _userId = data['data']?['user']?['id']?.toString();
      if (_userId != null && _userId!.isNotEmpty) {
        _accountId = sha256.convert(utf8.encode(_userId!)).toString();
        _log('UserId: $_userId');
        _log('Account-ID (SHA256): $_accountId');
      } else {
        _log('⚠️ No userId in response');
      }

      // Set auth headers for subsequent requests
      _dio.options.headers['authorization'] = 'Bearer $_authToken';
      if (_accountId != null) {
        _dio.options.headers['account-id'] = _accountId;
      }
      if (_loginEmail != null) {
        _dio.options.headers['login-id'] = _loginEmail;
      }

      _log('✅ Login successful');
      _log('Auth headers set: authorization, account-id, login-id');
      lastError = null;

      // M154: Mirror LLU credentials to SharedPreferences for background sync.
      // Background isolate can't access flutter_secure_storage or GetIt.
      // ⭐ B8-CGM: hodnoty TOHOTO přihlášení (pole služby může mezitím
      // přepsat novější relace) + epocha před KAŽDÝM zápisem zrcadla.
      final token = _authToken!;
      final accountId = _accountId;
      final baseUrl = _dio.options.baseUrl;
      try {
        final prefs = await SharedPreferences.getInstance();
        if (!plati()) return _prihlaseniZahozeno();
        // ⭐ VINT-01: ⛔ zrcadlo do úložiště NOVÉHO účtu.
        if (_ucetSeZmenil(generace)) {
          lastError = chybaZmenaUctu;
          return VysledekPrihlaseniCgm.selhalo;
        }
        await prefs.setString('bg_llu_auth_token', token);
        // 2026-08-16 (llu_http_400): zrcadli i `account-id`. Background isolate
        // ho bez tohohle neměl a Abbott mu každý /graph odmítal HTTP 400 —
        // tichá díra v nočních alarmech, dokud majitel jel na Libre.
        if (accountId != null && accountId.isNotEmpty) {
          if (!plati()) return _prihlaseniZahozeno();
          await prefs.setString(
            BackgroundCgmService.prefLluAccountIdKey,
            accountId,
          );
        }
        if (baseUrl.contains('api-')) {
          // Region-specific base URL (e.g. api-eu.libreview.io)
          final regionHost = Uri.parse(baseUrl).host;
          if (!plati()) return _prihlaseniZahozeno();
          await prefs.setString('bg_llu_region', regionHost);
        }
      } catch (e) {
        debugPrint('[LLU] Mirror to SharedPrefs error: $e');
      }

      return VysledekPrihlaseniCgm.ok;
    } on DioException catch (e) {
      // B8-CGM: chyba zastaralého přihlášení ⛔ do UI nového účtu.
      if (!plati()) return _prihlaseniZahozeno();
      final msg = e.response?.statusCode != null
          ? 'HTTP ${e.response!.statusCode}'
          : e.message ?? 'Network error';
      _log('❌ Login failed: $msg');
      lastError = msg;
      // ⭐ Z-5: spojení se vůbec nenavázalo ⇒ Abbott o pokusu neví.
      if (e.type == DioExceptionType.connectionError ||
          e.type == DioExceptionType.connectionTimeout) {
        priVypadkuSite?.call();
      }
      return VysledekPrihlaseniCgm.selhalo;
    } catch (e) {
      if (!plati()) return _prihlaseniZahozeno();
      _log('❌ Login error: $e');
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

  // ── Connections ─────────────────────────────────────────────

  /// Fetch sensor connections (patients).
  ///
  /// ⭐ INT01 (Q16 B, 25. 9. 2026): do té doby se tu bral VŽDY PRVNÍ člověk
  /// v seznamu (`connections[0]`) a jeho ID se zrcadlilo i pro pozadí. Účet,
  /// který sleduje víc lidí, tak mohl do alarmů i do dávky pustit CIZÍ
  /// glykémii. Majitel: *„je to celé postavené na tom, že jeden LibreLinkUp
  /// účet = jeden člověk, ale pokud to umíme řešit → řešme to"*.
  ///
  /// Teď (čistá logika v [pickLluConnection]):
  ///  * [patientId] (výslovná volba uživatele) ⇒ jen ten; v účtu není ⇒
  ///    [LluPatientStatus.notFound], nic se neuloží;
  ///  * jinak uložený člověk ([useStoredChoice]) ⇒ jen ten, i když je
  ///    v seznamu druhý; ze seznamu zmizel ⇒ [LluPatientStatus.missing]:
  ///    data se NEBEROU, uložené ID se ⛔ NEPŘEPÍŠE a appka to řekne
  ///    (liveness Libre = neživý ⇒ červený banner, detail Libre);
  ///  * nic uloženého: 1 člověk ⇒ ten; víc lidí ⇒
  ///    [LluPatientStatus.selectionRequired], nic se nehádá ani neukládá.
  ///
  /// Vrací `true`, když je vybraný člověk a dá se stahovat.
  /// [patientOptions] obsahuje vždy CELÝ seznam.
  ///
  /// ⭐ VINT-01: [generace] jako u [login] — po změně účtu se ⛔ nic
  /// neukládá (zvolený člověk, zrcadlo pro pozadí).
  Future<bool> fetchConnections({
    String? patientId,
    bool useStoredChoice = true,
    int? generace,
  }) async {
    if (!isLoggedIn) {
      _log('❌ Not logged in');
      return false;
    }
    // ⭐ B8-CGM: epocha relace PŘED `await` — odpověď po akci nad relací
    // (přepnutí účtu, nové připojení, odpojení) ⛔ nezapíše člověka do
    // paměti ani do zrcadla `bg_llu_patient_id` / potvrzené volby.
    final epocha = _epocha.hodnota;
    bool zahozeno() {
      if (_epocha.plati(epocha)) return false;
      _log('⏭️ Connections zahozeny: relace se mezitím změnila');
      return true;
    }

    _log('Fetching connections...');
    _log('URL: ${_dio.options.baseUrl}/llu/connections');

    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/llu/connections',
      );

      _log('Connections HTTP ${response.statusCode}');
      if (zahozeno()) return false;
      if (_ucetSeZmenil(generace)) {
        lastError = chybaZmenaUctu;
        return false;
      }

      final data = response.data;
      final rawConnections = data?['data'] as List<dynamic>?;
      final connections = <Map<String, dynamic>>[
        for (final c in rawConnections ?? const <dynamic>[])
          if (c is Map<String, dynamic>) c,
      ];
      patientOptions = <LluPatientOption>[
        for (final c in connections)
          if ((c['patientId']?.toString() ?? '').isNotEmpty)
            LluPatientOption.fromConnection(c),
      ];
      if (connections.isEmpty) {
        _log('❌ No connections found');
        _log('Response: ${jsonEncode(data)}');
        lastError = 'No connections';
        patientStatus = LluPatientStatus.noConnections;
        patientConfirmationNeeded = false;
        return false;
      }

      SharedPreferences? prefs;
      try {
        prefs = await SharedPreferences.getInstance();
      } catch (_) {
        prefs = null;
      }
      if (zahozeno()) return false;
      if (_ucetSeZmenil(generace)) {
        lastError = chybaZmenaUctu;
        return false;
      }
      String? stored;
      if (useStoredChoice) {
        stored = _patientId;
        if (stored == null || stored.isEmpty) {
          stored = prefs?.getString(prefBgPatientId);
        }
      }

      final pick = pickLluConnection(
        connections,
        explicitPatientId: patientId,
        storedPatientId: stored,
      );
      patientStatus = pick.status;
      _log('✅ Found ${connections.length} connection(s) → ${pick.status.name}');

      if (pick.status == LluPatientStatus.selectionRequired) {
        // ⛔ Nehádej. Nic neukládej. Volající (UI) nabídne výběr.
        _patientId = null;
        patientConfirmationNeeded = false;
        lastError = l10nBezKontextu().lluSelectionRequiredError;
        return false;
      }
      if (pick.status == LluPatientStatus.notFound) {
        // Výslovně zvolený člověk v účtu není — nic se nemění ani neukládá.
        lastError = l10nBezKontextu().lluPatientNotFoundError;
        return false;
      }
      if (pick.status == LluPatientStatus.missing) {
        // ⛔ Uložený člověk zmizel ⇒ data se NEBEROU a ⛔ NEPŘEPÍŠE se jiným.
        // Uložené ID zůstává (vrátí-li se, stahuje se zase jen on).
        _patientId = null;
        patientConfirmationNeeded = false;
        lastError = l10nBezKontextu().lluPatientMissingError;
        _log('⛔ Uložený člověk ($stored) v účtu chybí — data se neberou');
        try {
          await prefs?.setBool(CgmSourceRegistry.prefLluPatientMissingKey, true);
        } catch (_) {}
        return false;
      }

      final first = pick.connection!;
      _patientId = first['patientId']?.toString();
      final firstName = first['firstName'] ?? '';
      final lastName = first['lastName'] ?? '';

      _log('  Patient: $firstName $lastName (ID: $_patientId)');

      // M154: Mirror patientId for background sync (jen ZVOLENÝ člověk).
      final vybrany = _patientId;
      if (vybrany != null) {
        try {
          final p = prefs ?? await SharedPreferences.getInstance();
          // ⭐ B8-CGM: před každým zápisem zrcadla.
          if (zahozeno()) return false;
          await p.setString(prefBgPatientId, vybrany);
          if (zahozeno()) return false;
          await p.remove(CgmSourceRegistry.prefLluPatientMissingKey);
          // Potvrzeno = výslovná volba, nebo účet s jediným člověkem.
          if (patientId != null || connections.length == 1) {
            if (zahozeno()) return false;
            await p.setString(prefPatientConfirmedId, vybrany);
          }
          if (zahozeno()) return false;
          patientConfirmationNeeded = connections.length > 1 &&
              p.getString(prefPatientConfirmedId) != vybrany;
        } catch (_) {}
      }
      // ⭐ B8-CGM: ⛔ senzor ani glykémie zastaralé odpovědi (stream,
      // lastReading) do nové relace.
      if (zahozeno()) return false;

      // M92: Extract sensor info
      final sensor = first['sensor'] as Map<String, dynamic>?;
      if (sensor != null) {
        final sn = sensor['sn'] as String? ??
            first['sensor']?['s'] as String? ?? '';
        final activationTs = sensor['a'] as int?;
        final lifetimeVal = sensor['w'] as int?;
        final productType = sensor['pt'] as int?;
        sensorInfo = LluSensorInfo(
          serialNumber: sn,
          activatedAt: activationTs != null
              ? DateTime.fromMillisecondsSinceEpoch(activationTs * 1000)
              : null,
          lifetimeDays: lifetimeVal ?? 14,
          productType: productType ?? 0,
        );
        _log('  Sensor: sn=$sn, a=$activationTs, w=$lifetimeVal, pt=$productType');
      }

      // Also extract current glucose if available
      final glucoseMeasurement =
          first['glucoseMeasurement'] as Map<String, dynamic>?;
      if (glucoseMeasurement != null) {
        _parseGlucoseMeasurement(glucoseMeasurement);
      }

      lastError = null;
      return true;
    } on DioException catch (e) {
      // B8-CGM: chyba zastaralého dotazu ⛔ do UI nové relace.
      if (zahozeno()) return false;
      final status = e.response?.statusCode;
      _log('❌ Connections failed: HTTP $status — ${e.message}');
      // M85: Log response body for 403 debugging
      if (status == 403 || status == 401) {
        _log('Response body: ${e.response?.data}');
        _log('Sent headers: ${_dio.options.headers.keys.join(', ')}');
      }
      lastError = 'HTTP $status';
      return false;
    } catch (e) {
      if (zahozeno()) return false;
      _log('❌ Connections error: $e');
      lastError = '$e';
      return false;
    }
  }

  // ── Glucose Data ────────────────────────────────────────────

  /// Fetch current glucose reading from LibreLinkUp API.
  ///
  /// Returns the reading or null on failure.
  ///
  /// [generation] (M12): generace účtu zachycená PŘED fetchem. Změnila-li se
  /// mezitím, čtení se zahodí (⛔ do streamu ani do [lastReading]).
  Future<GlucoseReading?> fetchCurrentGlucose({int? generation}) async {
    if (!isLoggedIn || !isConnected) {
      _log('❌ Not connected (login=$isLoggedIn, '
          'connected=$isConnected)');
      return null;
    }

    // AUD8-006: kanonická zóna i pro přímé volání (debug/connect flow).
    await _refreshCanonicalTz();

    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/llu/connections/$_patientId/graph',
      );

      final data = response.data?['data'] as Map<String, dynamic>?;
      if (data == null) {
        _log('❌ Graph: null data');
        return null;
      }

      // Current glucose from connection
      final connection = data['connection'] as Map<String, dynamic>?;
      final glucoseMeasurement =
          connection?['glucoseMeasurement'] as Map<String, dynamic>?;

      if (glucoseMeasurement != null) {
        return _parseGlucoseMeasurement(
          glucoseMeasurement,
          generation: generation,
        );
      }

      _log('❌ No glucoseMeasurement in response');
      return null;
    } on DioException catch (e) {
      if (e.response?.statusCode == 401) {
        _log('⚠️ Token expired — re-login needed');
        _authToken = null;
        lastError = 'Token expired';
      } else {
        _log('❌ Glucose fetch failed: ${e.message}');
        lastError = '${e.message}';
      }
      return null;
    } catch (e) {
      _log('❌ Glucose error: $e');
      lastError = '$e';
      return null;
    }
  }

  /// Parse glucose measurement from API response.
  ///
  /// M87: GlucoseUnits determines which field to use:
  ///   0 = mmol/L → use Value directly
  ///   1 = mg/dL  → use ValueInMgPerDl, convert to mmol/L
  GlucoseReading? _parseGlucoseMeasurement(
    Map<String, dynamic> measurement, {
    int? generation,
  }) {
    try {
      final parsedValue = LibreLinkUpGlucoseParser.parse(measurement);
      if (parsedValue == null) {
        _log('Invalid or unit-ambiguous glucose measurement');
        return null;
      }
      final valueMmol = parsedValue.valueMmol;
      final valueMgdl = parsedValue.valueMgdl;

      // Trend arrow: 1=↓↓, 2=↓, 3=→, 4=↑, 5=↑↑
      final trendArrow = measurement['TrendArrow'] as int? ?? 0;

      // Timestamp — Abbott format: "M/d/yyyy h:mm:ss a"
      final tsStr = measurement['Timestamp'] as String?;
      if (tsStr == null) return null;
      final timestamp = _parseAbbottTimestamp(tsStr);
      if (timestamp == null || timestamp.isAfter(DateTime.now())) return null;

      final reading = GlucoseReading(
        timestamp: timestamp,
        value: valueMmol,
      );

      // M12: účet se mezi fetchem a zpracováním změnil ⇒ cizí čtení zahoď.
      if (generation != null && !AccountScope.isCurrent(generation)) {
        _log('⏸️ generace účtu se změnila — čtení zahozeno');
        return null;
      }

      lastReading = reading;
      _glucoseController.add(reading);

      final trendSymbol = _trendSymbol(trendArrow);
      _log('Glucose: ${valueMmol.toStringAsFixed(2)} mmol/L '
          '(${valueMgdl.toStringAsFixed(0)} mg/dL) '
          '$trendSymbol');

      return reading;
    } catch (e) {
      _log('❌ Parse error: $e');
      return null;
    }
  }

  /// Parse Abbott timestamp format: "M/d/yyyy h:mm:ss a" (US locale).
  /// Example: "3/27/2026 3:29:17 PM"
  ///
  /// AUD8-006 (2026-07-31): logika se přesunula do sdíleného
  /// [LibreAbbottTimestamp] (společného s background isolátem) a nástěnný čas
  /// se nově lokalizuje **kanonickou zónou serveru** ([_canonicalTz]).
  /// `null` ⇒ zóna zařízení = původní chování.
  DateTime? _parseAbbottTimestamp(String ts) =>
      LibreAbbottTimestamp.parse(ts, zoneName: _canonicalTz);

  // ── Historical Data ─────────────────────────────────────────

  /// M88: Fetch graph data from LLU and save to local DB.
  /// Deduplicates by timestamp — skips already-existing readings.
  /// Returns the number of new readings saved.
  ///
  /// AUDIT-FIX 2026-06 v2 / ROADMAP: backfill delší historie přes LLU
  /// prozkoumán (audit §4.4 „jen ~3 h"). LLU API nenabízí delší kontinuální
  /// CGM okno než /graph (~12 h, po dedupe méně): /llu/connections/{id}/logbook
  /// vrací jen diskrétní logbook eventy (skeny/alarmy), ne 5min křivku,
  /// a žádný stránkovatelný historický endpoint není veřejně známý.
  /// Plný backfill → roadmapa (LibreView export / Juggluco cesta A, audit §6.3).
  /// Mitigace zde: častější úspěšný background fetch (WorkManager pojistka +
  /// auto re-login) drží díry kratší než okno /graph, takže se zacelí.
  Future<int> fetchAndSaveHistory() async {
    final dao = _glucoseDao;
    if (!isLoggedIn || !isConnected || dao == null) {
      _log('fetchAndSaveHistory: skip (login=$isLoggedIn, '
          'connected=$isConnected, dao=${_glucoseDao != null})');
      return 0;
    }

    // AUD7-001 (audit Codex #7) write-guard: nezapisuj CGM historii bez platné
    // GlucoBite session (např. po odhlášení / během přepnutí účtu). `isLoggedIn`
    // výše je jen LLU-cloud login, ne GlucoBite účet.
    if (!await AccountSession.hasActiveSession()) {
      _log('⏸️ write-guard: bez GlucoBite session — history sync přeskočen');
      return 0;
    }

    // M12 (V1-B): generace účtu PŘED fetchem; ověřuje se před KAŽDÝM
    // insertem. Přepnutí účtu uprostřed ⇒ zbytek se nezapíše.
    final generace = AccountScope.currentGeneration;

    // AUD8-006: kanonická zóna pro NAIVNÍ Abbott timestampy (server = profil).
    await _refreshCanonicalTz();

    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/llu/connections/$_patientId/graph',
      );

      final data = response.data?['data'] as Map<String, dynamic>?;
      if (data == null) {
        _log('fetchAndSaveHistory: null data');
        return 0;
      }

      // Parse current glucose from connection
      final connection = data['connection'] as Map<String, dynamic>?;
      final glucoseMeasurement =
          connection?['glucoseMeasurement'] as Map<String, dynamic>?;
      // ⭐ MCG01 (Q2h ✅, V2a-M4 25. 9. 2026): aktuální bod = JEN to, co
      // parser vrátil z TÉTO odpovědi (hodnota + čas z téhož platného
      // `glucoseMeasurement`). Dřív se návratová hodnota zahodila a níž se
      // ukládalo `lastReading!.value` (klidně 14,0 z 18:00) s časem nové
      // odpovědi (19:30) ⇒ „14,0 v 19:30“ do korekce i alarmů.
      final current = glucoseMeasurement != null
          ? _parseGlucoseMeasurement(glucoseMeasurement, generation: generace)
          : null;

      // Parse graphData array
      final graphData = data['graphData'] as List<dynamic>?;
      if (graphData == null || graphData.isEmpty) {
        _log('fetchAndSaveHistory: no graphData');
        return 0;
      }

      final glucoseUnits = glucoseMeasurement?['GlucoseUnits'];
      if (glucoseUnits is! num) {
        _log('fetchAndSaveHistory: missing GlucoseUnits');
        return 0;
      }

      var saved = 0;
      for (final item in graphData) {
        if (item is! Map<String, dynamic>) continue;

        final tsStr = item['Timestamp'] as String?;
        if (tsStr == null) continue;
        final timestamp = _parseAbbottTimestamp(tsStr);
        if (timestamp == null || timestamp.isAfter(DateTime.now())) continue;

        // Deduplicate by timestamp
        final exists = await dao.existsByTimestamp(timestamp);
        if (exists) continue;

        // M12: ⛔ účet se změnil ⇒ zbytek historie se nezapíše.
        if (!AccountScope.isCurrent(generace)) {
          _log('⏸️ fetchAndSaveHistory: účet se změnil — zbytek zahozen');
          return saved;
        }

        final parsedValue = LibreLinkUpGlucoseParser.parse({
          ...item,
          'GlucoseUnits': item['GlucoseUnits'] ?? glucoseUnits,
        });
        if (parsedValue == null) continue;
        final valueMmol = parsedValue.valueMmol;

        final now = DateTime.now();
        // C2 fix (audit 2026-07): DETERMINISTICKÝ localUuid = idempotency_key
        // z epoch sekund měření (SyncService push posílá idempotency_key =
        // localUuid). MUSÍ sedět s BackgroundCgmService ('libre_api_<epoch>')
        // → server dedupne background i foreground kopii TÉHOŽ Libre bodu.
        // existsByTimestamp výše drží lokální dedup; try/catch pojistí kolizi
        // unique(localUuid) při souběhu (mirror DexcomShareService) — NEshodí.
        final idemKey =
            'libre_api_${timestamp.millisecondsSinceEpoch ~/ 1000}';
        try {
          await dao.insertReading(
            GlucoseReadingsTableCompanion(
              localUuid: Value(idemKey),
              userId: Value(_activeUserId()),
              value: Value(valueMmol),
              timestamp: Value(timestamp),
              source: const Value('libre_api'),
              syncStatus: const Value('pending'),
              createdAtLocal: Value(now),
              updatedAtLocal: Value(now),
            ),
          );
          saved++;
        } catch (e) {
          _log('⚠️ Insert $idemKey přeskočen (dup?): $e');
        }
      }

      // Also save current reading if not already in graph.
      // ⭐ MCG01: hodnota i čas z TÉHOŽ platného čtení [current]; ⛔ nikdy
      // `lastReading` (předchozí hodnota) jako náhrada. Neplatná / chybějící
      // hodnota ⇒ aktuální bod se neuloží (chybějící údaj = neznalost, DK11).
      if (current != null) {
        final curTimestamp = current.timestamp;
        final curExists = await dao.existsByTimestamp(curTimestamp);
        if (!curExists && AccountScope.isCurrent(generace)) {
          final now = DateTime.now();
          // C2 fix: deterministický localUuid = idempotency_key (viz výše).
          final idemKey =
              'libre_api_${curTimestamp.millisecondsSinceEpoch ~/ 1000}';
          try {
            await dao.insertReading(
              GlucoseReadingsTableCompanion(
                localUuid: Value(idemKey),
                // M12: user_id aktivního účtu (AccountScope, V1-B).
                userId: Value(_activeUserId()),
                value: Value(current.value),
                timestamp: Value(curTimestamp),
                source: const Value('libre_api'),
                syncStatus: const Value('pending'),
                createdAtLocal: Value(now),
                updatedAtLocal: Value(now),
              ),
            );
            saved++;
          } catch (e) {
            _log('⚠️ Insert $idemKey přeskočen (dup?): $e');
          }
        }
      }

      _log('fetchAndSaveHistory: saved $saved new readings '
          '(graphData: ${graphData.length} items)');
      return saved;
    } on DioException catch (e) {
      _log('fetchAndSaveHistory failed: ${e.message}');
      return 0;
    } catch (e) {
      _log('fetchAndSaveHistory error: $e');
      return 0;
    }
  }

  /// M88: Check DB and fetch history if data is stale (> 15 min old).
  Future<void> syncHistoryIfNeeded() async {
    final dao = _glucoseDao;
    if (dao == null) return;

    final lastDbReading = await dao.getLastReading();
    final lastTimestamp = lastDbReading?.timestamp
        ?? DateTime.now().subtract(const Duration(hours: 24));

    if (lastTimestamp.isBefore(
        DateTime.now().subtract(const Duration(minutes: 15)),)) {
      if (isLoggedIn && isConnected) {
        await fetchAndSaveHistory();
      }
    }
  }

  static String _trendSymbol(int arrow) => switch (arrow) {
        1 => '↓↓',
        2 => '↓',
        3 => '→',
        4 => '↑',
        5 => '↑↑',
        _ => '?',
      };

  // ── Polling ─────────────────────────────────────────────────

  /// Start polling glucose every 60 seconds.
  /// M88: Also saves readings to local DB on each poll.
  void startPolling() {
    if (_pollTimer != null) return;

    // AUD7-001: povol write-guardu zápis PŘED prvním (okamžitým) fetchem.
    _pollingActive = true;
    _log('Starting polling (60s interval)...');

    // Fetch immediately + save to DB
    _pollAndSave();

    _pollTimer = Timer.periodic(
      const Duration(seconds: 60),
      (_) => _pollAndSave(),
    );
  }

  // AUDIT-FIX 2026-06 v2: pokus o tiché obnovení LLU session z uložených
  // credentials (audit §4.4 — „token expirace nezotaví automaticky").
  // Cooldown 10 min, aby se při neplatném hesle nespamoval Abbott login.
  Future<bool> _tryAutoRelogin() async {
    final provider = credentialsProvider;
    if (provider == null) return false;
    // ⭐ Z-1: běží explicitní připojení ⇒ ⛔ přihlašovat staré údaje.
    // PŘED odkladem — vynechaný tik ⛔ není pokus (další za 60 s).
    if (_pripojeniBezi > 0) {
      _log('Auto re-login vynechán: právě běží připojení účtu');
      return false;
    }
    // ⭐ B8-CGM: epocha relace PŘED prvním `await` (čtení údajů
    // i přihlášení) — akce nad relací mezitím ⇒ výsledek se zahodí.
    final epocha = _epocha.hodnota;
    final now = DateTime.now();
    if (_lastAutoReloginAttempt != null &&
        now.difference(_lastAutoReloginAttempt!) <
            const Duration(minutes: 10)) {
      return false;
    }
    final predchoziPokus = _lastAutoReloginAttempt;
    _lastAutoReloginAttempt = now;
    // ⭐ B8-CGM: zahozený pokus ⛔ není pokus nové relace ⇒ vrátit odklad
    // na předchozí hodnotu (jinak by nový účet čekal 10 min na re-login).
    // Jen pokud ho mezitím nepřepsal novější pokus.
    bool zahodit() {
      if (_lastAutoReloginAttempt == now) {
        _lastAutoReloginAttempt = predchoziPokus;
      }
      return false;
    }

    try {
      final creds = await provider();
      if (!_epocha.plati(epocha)) return zahodit();
      if (creds == null) return false;
      _log('Auto re-login po expiraci tokenu…');
      var vypadekSite = false;
      final vysledek = await prihlasit(
        creds.$1,
        creds.$2,
        epocha: epocha,
        priVypadkuSite: () {
          vypadekSite = true;
        },
      );
      if (vysledek == VysledekPrihlaseniCgm.zahozeno) return zahodit();
      if (vysledek == VysledekPrihlaseniCgm.selhalo && vypadekSite) {
        // ⭐ Z-5 (Libre, rozhodnutí majitele 1. 10. 2026: „pokud je
        // bezpečná, udělat taky"): požadavek se k Abbottu nedostal ⇒
        // ⛔ 10min odklad (dřív až 10 min bez dat po krátkém výpadku sítě).
        // Limit Abbottu (429) to nezatíží; další pokus = další tik (60 s).
        _log('Auto re-login: spojení se nenavázalo — bez odkladu, další tik');
        return zahodit();
      }
      final ok = vysledek == VysledekPrihlaseniCgm.ok;
      if (ok && _patientId == null && _epocha.plati(epocha)) {
        // fetchConnections si epochu hlídá i samo (zachytí ji na začátku).
        await fetchConnections();
      }
      // Akce nad relací během dotazu na člověka ⇒ tenhle tik ⛔ nepokračuje.
      if (!_epocha.plati(epocha)) return false;
      return ok && isConnected;
    } catch (e) {
      _log('Auto re-login error: $e');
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

  int _activeUserId() => activeCgmUserId(_accountScope);

  Future<void> _pollAndSave() async {
    // ⭐ M12 (V1-B, 25. 9. 2026): generace účtu se zachytí PŘED čímkoli, co
    // čeká na síť, a ověřuje se před zápisem, před streamem i před alarmem.
    // Dřív hlídal jen `_pollingActive` + token JEDNOU před zápisem — přepnutí
    // účtu mezi fetchem a insertem (nový login = nový token) tím prošlo.
    final generace = AccountScope.currentGeneration;
    bool porad() => _pollingActive && AccountScope.isCurrent(generace);

    // AUD8-006: kanonická zóna pro NAIVNÍ Abbott timestampy (server = profil).
    // PŘED fetchem, ať ji `_parseGlucoseMeasurement` už vidí.
    await _refreshCanonicalTz();

    // AUDIT-FIX 2026-06 v2: při expirovaném tokenu (401 nuluje _authToken
    // ve fetchCurrentGlucose) zkus tichý re-login místo čekání na uživatele.
    if (!isLoggedIn) {
      final ok = await _tryAutoRelogin();
      if (!ok) return;
    }

    // ⭐ INT01 (Q16 B): přihlášeno, ale bez člověka (uložený zmizel / čeká
    // se na výběr) ⇒ jednou za 5 min znovu ověř seznam. Vrátí-li se uložený
    // člověk, stahuje se zase jen on. ⛔ Nikdy se nepřebere jiný člověk.
    if (!isConnected) {
      final now = DateTime.now();
      final last = _lastPatientRecheck;
      if (last == null || now.difference(last) >= const Duration(minutes: 5)) {
        _lastPatientRecheck = now;
        await fetchConnections();
      }
      if (!isConnected) return;
    }

    // Předchozí čtení (v paměti) — jen jako doplněk řady pro trend, když
    // v DB ještě nic není. Trend sám počítá [ForegroundCgmAlarm] (M04).
    final prevReading = lastReading;

    var reading = await fetchCurrentGlucose(generation: generace);

    // 401 mohl přijít až teď — fetchCurrentGlucose nuluje token a nastaví
    // lastError='Token expired'. Jeden retry po úspěšném re-loginu.
    if (reading == null && !isLoggedIn) {
      if (await _tryAutoRelogin()) {
        reading = await fetchCurrentGlucose(generation: generace);
      }
    }

    final dao = _glucoseDao;
    if (reading == null || dao == null) return;

    // AUD7-001 (audit Codex #7) write-guard: mezi fetchem a zápisem mohl
    // proběhnout logout / přepnutí účtu (stopPolling → _pollingActive=false,
    // AuthStorage token smazán). In-flight tick pollera účtu A pak NESMÍ
    // zapsat CGM (jinak by se objevil pod účtem B) ani spustit alarm.
    // + M12: generace účtu (V1-C) — chytí i nový login mezi fetchem a zápisem.
    if (!porad() || !await AccountSession.hasActiveSession()) {
      _log('⏸️ write-guard: poller zastaven / účet se změnil — čtení zahozeno');
      return;
    }
    final exists = await dao.existsByTimestamp(reading.timestamp);
    if (!exists) {
      // M12: ověř znovu těsně před insertem (existsByTimestamp je await).
      if (!porad()) {
        _log('⏸️ write-guard: účet se změnil — čtení zahozeno');
        return;
      }
      final now = DateTime.now();
      // C2 fix: deterministický localUuid = idempotency_key (viz výše).
      final idemKey =
          '${sourceValue}_${reading.timestamp.millisecondsSinceEpoch ~/ 1000}';
      try {
        await dao.insertReading(
          GlucoseReadingsTableCompanion(
            localUuid: Value(idemKey),
            // M12: user_id aktivního účtu (dřív natvrdo 1).
            userId: Value(_activeUserId()),
            value: Value(reading.value),
            timestamp: Value(reading.timestamp),
            source: const Value(sourceValue),
            syncStatus: const Value('pending'),
            createdAtLocal: Value(now),
            updatedAtLocal: Value(now),
          ),
        );
      } catch (e) {
        _log('⚠️ Insert $idemKey přeskočen (dup?): $e');
      }
    }

    // M92+M131: prahy + trendové notifikace.
    // 🔁 V1-B (25. 9. 2026) — M04 + K2-1:
    //  * trend už se NEPOČÍTÁ ze dvou bodů (`(v − prev) / dtMinutes`), ale
    //    sjednocenou metodou „3 proti 3" (`trendRateForAlarm`) z řady TÉHOŽ
    //    zdroje — stejně jako pozadí (`_bgSyncCGM`). Dřív popředí a pozadí
    //    o témž poklesu tvrdily různou kategorii (M04).
    //  * alarm jen když Libre je zdroj, podle kterého se alarmuje
    //    (`CgmSourceSelector.selectForAlarm` = výběr obrazovky). Majitel
    //    (K2-1): *„pokud mám data ze dvou CGM → beru ten s prioritou na
    //    všechno včetně alarmů"*. ⚠️ Vědomý důsledek (DK2/K3-1): prioritní
    //    Dexcom 5,5 + Libre 3,2 ⇒ Libre poller NEALARMUJE.
    //  * ⭐ DK5: je-li Libre jediný zdroj s daty (nebo prioritní mlčí
    //    > 15 min), výběr je Libre ⇒ alarmuje jako dřív.
    try {
      final decision = await ForegroundCgmAlarm.evaluate(
        pollerSourceId: alarmSourceId,
        pollerSourceValue: sourceValue,
        readingValue: reading.value,
        readingTimestamp: reading.timestamp,
        inMemoryRows: <CgmRowLike>[
          if (prevReading != null)
            CgmRowLike(
              source: sourceValue,
              value: prevReading.value,
              timestamp: prevReading.timestamp,
            ),
        ],
        dao: dao,
      );
      // M12: ⛔ alarm účtu A se nesmí ozvat pod účtem B.
      if (!porad()) {
        _log('⏸️ alarm: účet se změnil — nevyhodnocuji');
        return;
      }
      if (!decision.drives) {
        _log('alarm: hlídá se podle ${decision.selection.label ?? '?'} '
            '(priorita, K2-1) — Libre nealarmuje');
        return;
      }
      await alarmSink(
        reading.value,
        trendMmolPerMin: decision.trend,
        readingTimestamp: reading.timestamp,
        sourceId: alarmSourceId,
      );
    } catch (_) {
      // Notification failure should not break polling
    }
  }

  /// Stop polling. Idempotentní — opakované volání je bezpečné (`?.cancel()`).
  void stopPolling() {
    // AUD7-001: shoď příznak PŘED zrušením timeru, ať case-in-flight tick
    // uvidí `_pollingActive == false` i kdyby závodil se zrušením.
    _pollingActive = false;
    _pollTimer?.cancel();
    _pollTimer = null;
    _log('Polling stopped');
  }

  // ── connect / disconnect (provisioning obou cest) ────────────

  /// Připojí LibreLinkUp účet a provisní OBĚ cesty (mirror [DexcomShareService.
  /// connect]): ověří creds přihlášením, načte connection (patientId), spustí
  /// real-time poller NA TELEFONU a ZÁROVEŇ pošle creds na server
  /// (POST /api/v1/libre/connect) → rozjede serverovou 24/7 záložní cestu.
  /// JEDNO přihlášení v UI tak provisní telefon i server (plná redundance).
  /// Obě cesty sdílí `idempotency_key = libre_api_<epoch>` → server duplicity
  /// zahodí, telefonní a serverová kopie TÉHOŽ čtení se NEzdvojí.
  ///
  /// ODLIŠNOSTI od Dexcomu (opodstatněné strukturou LLU):
  ///   • po [login] volá [fetchConnections] (LLU potřebuje patientId; Dexcom
  ///     má `isLoggedIn == isConnected`),
  ///   • creds do secure storage NEUKLÁDÁ zde — persistenci drží volající
  ///     (SettingsCubit.lluLogin přes UserSettingsService), stejně jako dnes.
  ///
  /// [region] = LLU host (login mohl přesměrovat na regionální API); default
  /// dopočítá z aktuálního base URL (fallback `api-eu.libreview.io`).
  ///
  /// Vrací true, pokud telefonní cesta (login + connection) uspěla. Server push
  /// je best-effort — jeho selhání NESHODÍ telefonní real-time cestu.
  /// Podrobný výsledek (výběr člověka) vrací [connectWithResult].
  Future<bool> connect(
    String email,
    String password, {
    String? region,
    String? patientId,
  }) async =>
      (await connectWithResult(
        email,
        password,
        region: region,
        patientId: patientId,
      ))
          .ok;

  /// ⭐ INT01 + NEW06 (Q16 B): připojení s výběrem člověka.
  ///
  /// Při připojení se VŽDY rozhoduje znovu (uložená volba se nepoužije —
  /// uživatel právě připojuje účet): 1 člověk ⇒ ten; víc lidí a
  /// [patientId] == `null` ⇒ [LluConnectOutcome.selectionRequired] +
  /// seznam, ⛔ nic se neuloží, poller se nespustí a na server nic nejde.
  /// Volající (UI) ukáže výběr a zavolá tohle znovu s [patientId].
  /// Na server jde vždy i `patient_id` (kontrakt V1-G1).
  ///
  /// ⭐ Z-1: po celou dobu připojení drží [_pripojeniBezi] ⇒ auto re-login
  /// starými údaji se mezitím nespustí (snížení ve `finally`).
  Future<LluConnectResult> connectWithResult(
    String email,
    String password, {
    String? region,
    String? patientId,
  }) async {
    _pripojeniBezi++;
    try {
      return await _pripojit(
        email,
        password,
        region: region,
        patientId: patientId,
      );
    } finally {
      _pripojeniBezi--;
    }
  }

  Future<LluConnectResult> _pripojit(
    String email,
    String password, {
    required String? region,
    required String? patientId,
  }) async {
    // ⭐ VINT-01 (audit 2026-09-27, rozhodnutí 28. 9. — Q-C1 A): generace
    // účtu zachycená na začátku; kontrola po KAŽDÉM `await` (před uložením
    // session / člověka, před spuštěním polleru, po POSTu na server).
    // Dřív: připojuješ Libre → mezitím odhlášení a přihlášení jiného účtu ⇒
    // Libre prvního člověka se „přilepilo" k novému účtu (poller, zrcadlo
    // pro pozadí i serverová 24/7 záloha) ⇒ cizí glykémie v grafu, reportu,
    // kalkulačce i alarmech.
    //
    // ⭐ B8-CGM: připojení začíná NOVOU epochu relace ⇒ rozběhnuté starší
    // přihlášení (auto re-login, start aplikace) se zahodí. Předběhne-li
    // tohle připojení novější akce (přepnutí účtu, další připojení,
    // odpojení), ⛔ na relaci nesahá (dřív `_prerusenoZmenouUctu` →
    // `logout()` smazal token a zastavil poller NOVÉ relace).
    final epocha = _epocha.nova();
    final generace = AccountScope.currentGeneration;
    final vysledek = await prihlasit(
      email,
      password,
      generace: generace,
      epocha: epocha,
    );
    if (vysledek == VysledekPrihlaseniCgm.zahozeno) {
      return _connectPredbehnut();
    }
    if (_ucetSeZmenil(generace)) return _prerusenoZmenouUctu();
    if (vysledek != VysledekPrihlaseniCgm.ok) {
      _log('❌ connect: přihlášení k LibreLinkUp selhalo');
      return LluConnectResult(
        outcome: LluConnectOutcome.loginFailed,
        message: lastError,
      );
    }

    final hasConn = await fetchConnections(
      patientId: patientId,
      useStoredChoice: false,
      generace: generace,
    );
    // ⭐ B8-CGM: mezitím novější akce nad relací ⇒ ⛔ poller ani server.
    if (!_epocha.plati(epocha)) return _connectPredbehnut();
    if (_ucetSeZmenil(generace)) return _prerusenoZmenouUctu();
    if (!hasConn) {
      final outcome = switch (patientStatus) {
        LluPatientStatus.selectionRequired =>
          LluConnectOutcome.selectionRequired,
        LluPatientStatus.notFound => LluConnectOutcome.patientNotFound,
        LluPatientStatus.noConnections => LluConnectOutcome.noConnections,
        _ => LluConnectOutcome.error,
      };
      _log('❌ connect: ${outcome.name}');
      return LluConnectResult(
        outcome: outcome,
        patients: patientOptions,
        message: lastError,
      );
    }

    // Rozjeď real-time poller (primární cesta pro alarmy).
    startPolling();

    // ZÁROVEŇ pošli creds na server → serverová 24/7 záloha.
    // ⭐ VINT-01: POST vázaný na generaci (AuthInterceptor ho po přepnutí
    // účtu ⛔ nepustí s tokenem nového účtu).
    await _pushCredentialsToServer(
      email,
      password,
      region ?? _currentRegionHost(),
      patientId: _patientId,
      generace: generace,
    );
    // ⭐ B8-CGM: novější akce během POSTu ⇒ ⛔ „připojeno" (volající by
    // jinak uložil údaje tohohle, už předběhnutého připojení).
    if (!_epocha.plati(epocha)) return _connectPredbehnut();
    if (_ucetSeZmenil(generace)) {
      // ⛔ Poller se tu NEzastavuje: při skutečném přepnutí ho zastavil úklid
      // účtu (AuthRepositoryImpl), při novém přihlášení TÉHOŽ účtu má běžet
      // dál (GlucoBite nesmí zůstat bez CGM). Jen se to poctivě řekne.
      _log('⛔ connect: účet se změnil během odesílání na server');
      return const LluConnectResult(
        outcome: LluConnectOutcome.accountChanged,
        message: chybaZmenaUctu,
      );
    }

    return LluConnectResult(
      outcome: LluConnectOutcome.connected,
      patients: patientOptions,
      serverError: lastServerPushError,
    );
  }

  /// Odpojí LibreLinkUp na TELEFONU i na SERVERU — volá se JEN při explicitním
  /// odpojení uživatelem (mirror [DexcomShareService.disconnect]). Zastaví
  /// poller + vyčistí in-memory stav ([logout]) a odpojí serverovou zálohu
  /// (DELETE /api/v1/libre/disconnect). Lokální creds v secure storage maže
  /// volající (SettingsCubit.lluLogout přes UserSettingsService), stejně jako
  /// dnes. POZOR: [clearCredentials] (logout/přepnutí účtu) server ZÁMĚRNĚ
  /// NEODPOJUJE — serverová 24/7 záloha přežije přepnutí účtu (mirror Dexcom).
  ///
  /// 🔁 MCG02 (V1-B, 25. 9. 2026): uklidí i zrcadlo `bg_llu_*` (dřív jen
  /// [clearCredentials]) — jinak background isolate stahoval dál a liveness
  /// tvrdila „Libre živý". Vrací `true`, když se odpojil i SERVER; `false` ⇒
  /// UI řekne „Na serveru se nepodařilo odpojit" (+ [retryServerDisconnect]).
  Future<bool> disconnect() async {
    logout();
    await _clearLocalMirror();
    final serverOk = await _deleteCredentialsFromServer();
    _log(serverOk
        ? 'Odpojeno (telefon + server)'
        : 'Odpojeno na telefonu, server se NEPODAŘILO odpojit',);
    return serverOk;
  }

  /// MCG02: „Zkusit znovu" po neúspěšném serverovém odpojení.
  Future<bool> retryServerDisconnect() => _deleteCredentialsFromServer();

  /// Server push creds — rozjede serverovou 24/7 LLU zálohu. Best-effort:
  /// chyba serveru nesmí shodit telefonní real-time cestu. NIKDY neloguj heslo.
  ///
  /// INT01: posílá i `patient_id` zvoleného člověka. Chyby výběru člověka
  /// se rozlišují podle `body.error` (⛔ ne podle HTTP kódu — 422 vrací
  /// i validace), viz kontrakt V1-G1; kód se uloží do [lastServerPushError].
  Future<void> _pushCredentialsToServer(
    String email,
    String password,
    String region, {
    String? patientId,
    int? generace,
  }) async {
    lastServerPushError = null;
    final dio = serverDio;
    if (dio == null) return;
    // ⭐ VINT-01: účet se změnil ještě před odesláním ⇒ ⛔ neposílat.
    if (_ucetSeZmenil(generace)) {
      lastServerPushError = chybaZmenaUctu;
      return;
    }
    try {
      await dio.post<dynamic>(
        ApiConstants.libreConnectPath,
        data: <String, dynamic>{
          'email': email,
          'password': password,
          'region': region,
          if (patientId != null && patientId.isNotEmpty)
            'patient_id': patientId,
        },
        options: generace == null
            ? null
            : GeneraceUctuPozadavku.oznacit(generace),
      );
      _log('✅ Server push OK — 24/7 záloha aktivní');
    } on DioException catch (e) {
      final code = lluServerErrorCode(e.response?.data);
      lastServerPushError = code ?? 'HTTP ${e.response?.statusCode}';
      _log('⚠️ Server push selhal (HTTP ${e.response?.statusCode}'
          '${code != null ? ', $code' : ''}) — telefonní cesta běží dál');
    } catch (_) {
      lastServerPushError = 'error';
      _log('⚠️ Server push chyba — telefonní cesta běží dál');
    }
  }

  /// Odpojí serverovou zálohu (DELETE). Volá [disconnect] a
  /// [retryServerDisconnect]. MCG02: vrací `true` = server odpojen (nebo
  /// server není nastavený — není co odpojit), `false` = selhalo.
  Future<bool> _deleteCredentialsFromServer() async {
    final dio = serverDio;
    if (dio == null) return true;
    try {
      await dio.delete<dynamic>(ApiConstants.libreDisconnectPath);
      _log('✅ Server odpojen');
      return true;
    } on DioException catch (e) {
      _log('⚠️ Server disconnect selhal (HTTP ${e.response?.statusCode})');
      return false;
    } catch (_) {
      _log('⚠️ Server disconnect chyba');
      return false;
    }
  }

  /// INT01: stav výběru člověka NA SERVERU (`GET /libre/status`, pole
  /// `patient_status` z V1-G1): `ok` / `patient_missing` /
  /// `patient_selection_required` / `null` (neověřeno, nebo server
  /// nedostupný). Best-effort, nikdy nehází.
  Future<String?> fetchServerPatientStatus() async {
    final dio = serverDio;
    if (dio == null) return null;
    try {
      final resp = await dio.get<dynamic>(ApiConstants.libreStatusPath);
      final data = resp.data;
      if (data is Map && data['patient_status'] is String) {
        return data['patient_status'] as String;
      }
      return null;
    } catch (_) {
      return null;
    }
  }

  /// LLU „region" pro server = HOST aktuálního base URL. [login] může
  /// přesměrovat na regionální API (např. `api-us.libreview.io`), takže host
  /// bereme AŽ po loginu. Fallback `api-eu.libreview.io` (viz [_baseUrlEu]).
  String _currentRegionHost() {
    try {
      final host = Uri.parse(_dio.options.baseUrl).host;
      return host.isEmpty ? 'api-eu.libreview.io' : host;
    } catch (_) {
      return 'api-eu.libreview.io';
    }
  }

  // ── Cleanup ─────────────────────────────────────────────────

  /// ⭐ VINT-01: strojový kód „účet se během připojování změnil" (UI ho
  /// přeloží na `cgmConnectAccountChanged`).
  static const String chybaZmenaUctu = 'account_changed';

  /// `true` = [generace] je zadaná a účet se od ní změnil.
  static bool _ucetSeZmenil(int? generace) =>
      generace != null && !AccountScope.isCurrent(generace);

  /// ⭐ VINT-01: připojení přerušené změnou účtu ⇒ zahodit JEN stav v paměti
  /// této služby (token, hlavičky, poller). ⛔ Nesahat na úložiště — to už
  /// patří novému účtu (úklid při přepnutí udělal `AuthRepositoryImpl`).
  LluConnectResult _prerusenoZmenouUctu() {
    _log('⛔ connect: účet se mezitím změnil — připojení zahozeno');
    logout();
    lastError = chybaZmenaUctu;
    return const LluConnectResult(
      outcome: LluConnectOutcome.accountChanged,
      message: chybaZmenaUctu,
    );
  }

  /// ⭐ B8-CGM: připojení předběhla novější akce nad relací ⇒ ⛔ nesahat na
  /// token, hlavičky, poller ani [lastError] (patří té novější akci).
  /// Volajícímu (UI) se řekne totéž co při změně účtu: „připoj znovu".
  LluConnectResult _connectPredbehnut() {
    _log('⏭️ connect: mezitím novější akce nad relací — připojení zahozeno');
    return const LluConnectResult(
      outcome: LluConnectOutcome.accountChanged,
      message: chybaZmenaUctu,
    );
  }

  /// ⭐ VINT-01 (start aplikace): automatické přihlášení doběhlo, ale údaje
  /// LibreLinkUp mezitím zmizely z úložiště (odhlášení / přepnutí účtu) ⇒
  /// zahodit stav v paměti A zrcadlo `bg_llu_*`, které [login] právě
  /// zapsal. ⛔ Údaje (secure storage) se nemažou — nejsou tam.
  Future<void> zahoditPoZmizelychUdajich() async {
    _log('⛔ start: údaje LibreLinkUp mezitím zmizely — přihlášení zahozeno');
    logout();
    await _clearLocalMirror();
  }

  /// Logout and clear all state.
  ///
  /// ⭐ B8-CGM: nová epocha relace ⇒ rozběhnuté přihlášení (auto re-login,
  /// start) se po odpovědi ZAHODÍ. Kryje [clearCredentials] (přepnutí
  /// účtu), [disconnect], přerušené připojení i [zahoditPoZmizelychUdajich].
  void logout() {
    _epocha.nova();
    stopPolling();
    _authToken = null;
    _accountId = null;
    _userId = null;
    _loginEmail = null;
    _patientId = null;
    lastReading = null;
    lastError = null;
    _dio.options.headers.remove('authorization');
    _dio.options.headers.remove('account-id');
    _dio.options.headers.remove('login-id');
    _log('Logged out');
  }

  /// AUD7-001-residual (audit Codex #7): ÚPLNÉ smazání LLU přihlašovacích údajů
  /// při logout/přepnutí účtu. Bez toho creds přežijí (email/heslo v secure
  /// storage + zrcadlo bg_llu_* v SharedPreferences) a injection.dart je na
  /// PŘÍŠTÍM startu auto-nastartuje bez ohledu na účet → cross-restart
  /// kontaminace CGM. Maže:
  ///   • in-memory stav + zastaví poller ([logout]),
  ///   • bg_llu_* SharedPreferences zrcadlo (auth token / region / patient id —
  ///     čte je background isolate při refreshi),
  ///   • email + heslo v secure storage přes [credentialsCleaner].
  /// best-effort — dílčí selhání NESMÍ shodit logout/switch.
  Future<void> clearCredentials() async {
    logout();
    await _clearLocalMirror();
    try {
      await credentialsCleaner?.call();
    } catch (e) {
      _log('clearCredentials: secure storage cleanup error: $e');
    }
  }

  /// Smaže zrcadlo `bg_llu_*` (token / region / zvolený člověk / account-id)
  /// + stav výběru člověka. Sdílí [clearCredentials] (logout/přepnutí účtu)
  /// i [disconnect] (MCG02). Best-effort, nikdy nehází.
  Future<void> _clearLocalMirror() async {
    patientOptions = const <LluPatientOption>[];
    patientStatus = LluPatientStatus.unknown;
    patientConfirmationNeeded = false;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(prefBgAuthToken);
      await prefs.remove(prefBgRegion);
      await prefs.remove(prefBgPatientId);
      await prefs.remove(BackgroundCgmService.prefLluAccountIdKey);
      await prefs.remove(prefPatientConfirmedId);
      await prefs.remove(CgmSourceRegistry.prefLluPatientMissingKey);
    } catch (e) {
      _log('LLU úklid zrcadla (SharedPrefs) selhal: $e');
    }
  }

  /// Release resources.
  void dispose() {
    stopPolling();
    _glucoseController.close();
    _logController.close();
  }
}

/// M92: Sensor info from LLU connections response.
class LluSensorInfo {
  const LluSensorInfo({
    required this.serialNumber,
    this.activatedAt,
    this.lifetimeDays = 14,
    this.productType = 0,
  });

  final String serialNumber;
  final DateTime? activatedAt;

  /// Surové pole `w` z API. ⚠️ NEPOUŽÍVÁ SE jako životnost — mobil ho
  /// pozoroval jako 60 (minuty warm-upu, ne dny) a server ho taky ignoruje
  /// (`LIBRE_SENSOR_LIFETIME_DAYS` v `services/cgm_ingest_guard.py`).
  /// Držíme ho jen kvůli diagnostice.
  final int lifetimeDays;

  /// Product type: 3 = Libre 2 Plus, etc.
  final int productType;

  /// Klíč modelu do sdíleného katalogu životností.
  ///
  /// Neznámý `productType` schválně padá na kratší (14denní) variantu:
  /// podstřelený odhad pošle člověka měnit senzor o den dřív, přestřelený ho
  /// nechá bez senzoru.
  String get sensorTypeKey => switch (productType) {
        3 => 'libre2plus',
        4 => 'libre3',
        _ => 'libre3',
      };

  /// Životnost podle modelu — ⚠️ JEDNA pravda se zbytkem appky
  /// ([SensorSessionService.defaultDurationDays]). Dřív tu bylo natvrdo 14 dní
  /// pro všechno, takže detail Libre ukazoval u **Libre 2 Plus (15 dní)**
  /// expiraci o CELÝ DEN dřív než karta životnosti senzoru.
  int get modelLifetimeDays =>
      SensorSessionService.defaultDurationFor(sensorTypeKey);

  /// Computed expiry date.
  DateTime? get expiresAt {
    if (activatedAt == null) return null;
    return activatedAt!.add(Duration(days: modelLifetimeDays));
  }

  /// Remaining time until expiry.
  Duration? get remaining {
    final exp = expiresAt;
    if (exp == null) return null;
    final r = exp.difference(DateTime.now());
    return r.isNegative ? Duration.zero : r;
  }

  /// Sensor model name from productType.
  String get modelName => switch (productType) {
        3 => 'FreeStyle Libre 2 Plus',
        4 => 'FreeStyle Libre 3',
        _ => 'FreeStyle Libre',
      };
}

// ═══════════════════════════════════════════════════════════════════════════
// ⭐ INT01 / NEW06 (Q16 B, V1-B 25. 9. 2026) — KOHO LLU ÚČET SLEDUJE
// ═══════════════════════════════════════════════════════════════════════════

/// Stav výběru člověka v LLU účtu (viz [LibreLinkUpService.fetchConnections]).
enum LluPatientStatus {
  /// Ještě se neověřovalo.
  unknown,

  /// Vybraný člověk je v účtu, stahuje se jen on.
  ok,

  /// Účet sleduje víc lidí a nic není vybráno ⇒ ⛔ nehádat, zeptat se.
  selectionRequired,

  /// Uložený člověk v účtu už NENÍ ⇒ data se neberou, appka to řekne.
  missing,

  /// Výslovně zvolený člověk v účtu není (nic se neuložilo).
  notFound,

  /// Účet nesleduje nikoho.
  noConnections,
}

/// Jeden člověk sledovaný LLU účtem (pro výběr „koho sledovat").
@immutable
class LluPatientOption {
  const LluPatientOption({
    required this.patientId,
    required this.initials,
    this.displayName = '',
  });

  /// Z položky `/llu/connections`.
  factory LluPatientOption.fromConnection(Map<String, dynamic> c) {
    final first = (c['firstName']?.toString() ?? '').trim();
    final last = (c['lastName']?.toString() ?? '').trim();
    return LluPatientOption(
      patientId: c['patientId']?.toString() ?? '',
      initials: lluInitials(first, last),
      displayName: [first, last].where((s) => s.isNotEmpty).join(' '),
    );
  }

  /// Z položky `patients[]` serverové odpovědi 409/422 (V1-G1).
  factory LluPatientOption.fromServer(Map<String, dynamic> p) =>
      LluPatientOption(
        patientId: p['patient_id']?.toString() ?? '',
        initials: p['initials']?.toString() ?? '?',
      );

  final String patientId;

  /// „L. Č." — stejný tvar jako server (V1-G1).
  final String initials;

  /// Celé jméno z Abbottu (jen v telefonu, ⛔ nikam se neposílá). Může být
  /// prázdné (server jména neposílá).
  final String displayName;

  /// Co ukázat ve výběru.
  String get label => displayName.isNotEmpty ? displayName : initials;
}

/// Iniciály „L. Č." (první písmeno jména a příjmení); nic ⇒ „?".
String lluInitials(String firstName, String lastName) {
  final parts = <String>[
    if (firstName.trim().isNotEmpty) '${firstName.trim()[0].toUpperCase()}.',
    if (lastName.trim().isNotEmpty) '${lastName.trim()[0].toUpperCase()}.',
  ];
  return parts.isEmpty ? '?' : parts.join(' ');
}

/// Výsledek [pickLluConnection].
@immutable
class LluPatientPick {
  const LluPatientPick(this.status, [this.connection]);

  final LluPatientStatus status;

  /// Vybraná položka `/llu/connections` (jen při [LluPatientStatus.ok]).
  final Map<String, dynamic>? connection;
}

/// ⭐ ČISTÁ logika výběru člověka (INT01, Q16 B) — bez sítě a bez prefs.
///
///  1. [explicitPatientId] (výslovná volba) ⇒ jen ten; není ⇒ `notFound`.
///  2. [storedPatientId] (uložená volba) ⇒ jen ten, v JAKÉMKOLI pořadí;
///     není ⇒ `missing` (⛔ nikdy nesáhnout po jiném člověku).
///  3. nic: 1 člověk ⇒ ten; víc ⇒ `selectionRequired`; 0 ⇒ `noConnections`.
LluPatientPick pickLluConnection(
  List<Map<String, dynamic>> connections, {
  String? explicitPatientId,
  String? storedPatientId,
}) {
  if (connections.isEmpty) {
    return const LluPatientPick(LluPatientStatus.noConnections);
  }
  Map<String, dynamic>? find(String id) {
    for (final c in connections) {
      if (c['patientId']?.toString() == id) return c;
    }
    return null;
  }

  if (explicitPatientId != null && explicitPatientId.isNotEmpty) {
    final c = find(explicitPatientId);
    return c == null
        ? const LluPatientPick(LluPatientStatus.notFound)
        : LluPatientPick(LluPatientStatus.ok, c);
  }
  if (storedPatientId != null && storedPatientId.isNotEmpty) {
    final c = find(storedPatientId);
    return c == null
        ? const LluPatientPick(LluPatientStatus.missing)
        : LluPatientPick(LluPatientStatus.ok, c);
  }
  if (connections.length == 1) {
    return LluPatientPick(LluPatientStatus.ok, connections.first);
  }
  return const LluPatientPick(LluPatientStatus.selectionRequired);
}

/// ⭐ P2 (V1-B/2 → V5-Z1, 26. 9. 2026): má se po startu appky spustit
/// poller LLU? Ano, když je člověk vybraný ([maSpojeni]) — a ⭐ i když
/// uložený člověk z účtu ZMIZEL ([LluPatientStatus.missing]): poller pak
/// jednou za 5 min znovu ověří seznam a vrátí-li se, stahuje se zase jen
/// on (INT01, Q16 B). Dřív se to ověřilo až při dalším startu appky.
/// ⛔ `selectionRequired` / `noConnections` / `notFound` ⇒ ne (nic se
/// nehádá, čeká se na volbu uživatele).
bool lluSpustitPollerPoStartu({
  required bool maSpojeni,
  required LluPatientStatus stav,
}) =>
    maSpojeni || stav == LluPatientStatus.missing;

/// Výsledek [LibreLinkUpService.connectWithResult].
/// Web 15. kolo 1.2 (25. 11. 2026): LibreLinkUp docasne omezil prihlasovani (moc pokusu) -
/// HTTP 429 / 430. Dřív se ukázalo holé „HTTP 429“.
bool jeOmezeniLlu(String? zprava) => zprava == 'HTTP 429' || zprava == 'HTTP 430';

enum LluConnectOutcome {
  connected,
  loginFailed,
  noConnections,
  selectionRequired,
  patientNotFound,
  error,

  /// ⭐ VINT-01: během připojování se změnil účet ⇒ nic se neuložilo,
  /// „Mezitím se změnil účet — připoj senzor znovu".
  accountChanged,
}

@immutable
class LluConnectResult {
  const LluConnectResult({
    required this.outcome,
    this.patients = const <LluPatientOption>[],
    this.message,
    this.serverError,
  });

  final LluConnectOutcome outcome;

  /// Celý seznam lidí v účtu (pro výběr).
  final List<LluPatientOption> patients;

  /// Text chyby pro uživatele (`lastError` služby), může být `null`.
  final String? message;

  /// Chyba serverového pushe (telefon je přesto připojený).
  final String? serverError;

  bool get ok => outcome == LluConnectOutcome.connected;

  /// UI má ukázat výběr člověka.
  bool get needsPatientChoice =>
      outcome == LluConnectOutcome.selectionRequired ||
      outcome == LluConnectOutcome.patientNotFound;
}

/// Kód chyby ze serverové odpovědi (V1-G1): handler serveru rozbalí detail do
/// kořene těla (`{"error": "LLU_MULTIPLE_PATIENTS", …}`); pro jistotu umí
/// i nerozbalený `{"detail": {"error": …}}`. ⛔ Rozlišuje se podle `error`,
/// ne podle HTTP kódu.
String? lluServerErrorCode(Object? body) {
  Object? b = body;
  if (b is String) {
    try {
      b = jsonDecode(b);
    } catch (_) {
      return null;
    }
  }
  if (b is Map) {
    final e = b['error'];
    if (e is String && e.isNotEmpty) return e;
    final d = b['detail'];
    if (d is Map) {
      final de = d['error'];
      if (de is String && de.isNotEmpty) return de;
    }
  }
  return null;
}

// ═══════════════════════════════════════════════════════════════════════════
// 🚨 ALARM Z POLLERU POPŘEDÍ — M04 + K2-1 (V1-B, 25. 9. 2026)
// ═══════════════════════════════════════════════════════════════════════════

/// Podpis [BackgroundCgmService.checkGlucoseAlarm] — kam pollery posílají
/// čtení k vyhodnocení (testy ho nahradí záznamníkem).
typedef CgmAlarmSink = Future<void> Function(
  double value, {
  double? trendMmolPerMin,
  DateTime? readingTimestamp,
  String? sourceId,
});

/// M12: `user_id` pro lokální CGM zápis — aktivní účet (ne natvrdo 1).
/// Bez DI (unit test) = 1, stejně jako fallback [AccountScope.userId].
int activeCgmUserId(AccountScope? scope) {
  if (scope != null) return scope.userId;
  try {
    final gi = GetIt.instance;
    if (gi.isRegistered<AccountScope>()) return gi<AccountScope>().userId;
  } catch (_) {
    // bez DI ⇒ fallback níž
  }
  return 1;
}

/// Rozhodnutí pro jeden bod z pollera popředí.
@immutable
class ForegroundAlarmDecision {
  const ForegroundAlarmDecision({
    required this.drives,
    required this.selection,
    this.trend,
  });

  /// Smí tenhle poller alarmovat? (`selection.drivesAlarm(<id pollera>)`)
  final bool drives;

  /// Výběr pro alarm (tentýž jako obrazovka / pozadí).
  final CgmAlarmSelection selection;

  /// Rychlost (mmol/L/min) „3 proti 3" z řady TÉHOŽ zdroje, `null` = nevíme.
  final double? trend;
}

/// ⭐ Jedno pravidlo pro alarm z popředí i z pozadí.
///
/// * výběr zdroje: [CgmSourceSelector.selectForAlarm] (V1-A) ⇒ poller
///   alarmuje, jen když je jeho zdroj ten vybraný (K2-1). Data jen z jednoho
///   senzoru ⇒ ten jeden (DK2), prioritní mlčí > 15 min ⇒ druhý (K3-1).
/// * trend: [trendRateForAlarm] (sjednocená „3 proti 3" + pojistka) z řady
///   VYBRANÉHO zdroje, nejvýš [maxTrendPoints] bodů od čteného bodu — přesně
///   jako `_bgSyncCGM` (M04).
class ForegroundCgmAlarm {
  const ForegroundCgmAlarm._();

  /// Stejný strop jako pozadí (`_bgSyncCGM`, `maxBodu = 40`).
  static const int maxTrendPoints = 40;

  /// Čistá funkce (bez I/O) — testovatelná.
  static ForegroundAlarmDecision decide({
    required String pollerSourceId,
    required String pollerSourceValue,
    required double readingValue,
    required DateTime readingTimestamp,
    Iterable<CgmRowLike> recentRows = const <CgmRowLike>[],
    CgmSourcePreference preference = CgmSourcePreference.defaults,
    DateTime? now,
  }) {
    // Právě stažený bod PRVNÍ — výběr deduplikuje razítka „první vyhrává".
    final rows = <CgmRowLike>[
      CgmRowLike(
        source: pollerSourceValue,
        value: readingValue,
        timestamp: readingTimestamp,
      ),
      ...recentRows,
    ];
    final sel = CgmSourceSelector.selectForAlarm(
      rows,
      preference: preference,
      now: now,
    );
    if (!sel.drivesAlarm(pollerSourceId)) {
      return ForegroundAlarmDecision(drives: false, selection: sel);
    }
    return ForegroundAlarmDecision(
      drives: true,
      selection: sel,
      // 🆕 O1 → c: v režimu „oba senzory" (priorita nenastavená) je vybraný
      // zdroj výběru jiný než poller ⇒ trend VÝHRADNĚ z řady pollerova
      // senzoru (`seriesFor`), ⛔ nikdy z řady druhého senzoru.
      trend: trendFromSeries(sel.seriesFor(pollerSourceId), readingTimestamp),
    );
  }

  /// Trend z řady (newest-first) počínaje bodem [anchor] — ⛔ žádný vlastní
  /// výpočet, jen [trendRateForAlarm].
  static double? trendFromSeries(List<CgmRowLike> series, DateTime anchor) {
    final start = series.indexWhere((r) => !r.timestamp.isAfter(anchor));
    if (start < 0) return null;
    final end = series.length - start > maxTrendPoints
        ? start + maxTrendPoints
        : series.length;
    if (end - start < 2) return null;
    final times = <DateTime>[];
    final vals = <double>[];
    for (var i = start; i < end; i++) {
      times.add(series[i].timestamp);
      vals.add(series[i].value);
    }
    return trendRateForAlarm(times, vals);
  }

  /// [decide] nad čerstvými řádky z DB ([GlucoseReadingDao.
  /// getRecentForArbitration], oba senzory) + body v paměti pollera +
  /// uloženou prioritou. ⭐ FAIL-OPEN (DK5): nečitelná DB / preference ⇒
  /// výběr jen z bodů pollera ⇒ poller alarmuje jako dřív.
  static Future<ForegroundAlarmDecision> evaluate({
    required String pollerSourceId,
    required String pollerSourceValue,
    required double readingValue,
    required DateTime readingTimestamp,
    Iterable<CgmRowLike> inMemoryRows = const <CgmRowLike>[],
    GlucoseReadingDao? dao,
    DateTime? now,
  }) async {
    var dbRows = <CgmRowLike>[];
    if (dao != null) {
      try {
        final rows = await dao.getRecentForArbitration();
        dbRows = <CgmRowLike>[
          for (final r in rows)
            CgmRowLike(
              source: r.source,
              value: r.value,
              timestamp: r.timestamp,
              isCalibration: r.isCalibration,
            ),
        ];
      } catch (_) {
        dbRows = <CgmRowLike>[];
      }
    }
    var preference = CgmSourcePreference.defaults;
    try {
      preference = await CgmSourcePreference.load();
    } catch (_) {
      preference = CgmSourcePreference.defaults;
    }
    return decide(
      pollerSourceId: pollerSourceId,
      pollerSourceValue: pollerSourceValue,
      readingValue: readingValue,
      readingTimestamp: readingTimestamp,
      recentRows: <CgmRowLike>[...inMemoryRows, ...dbRows],
      preference: preference,
      now: now ?? DateTime.now(),
    );
  }
}
