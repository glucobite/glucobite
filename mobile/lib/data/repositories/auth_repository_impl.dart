import 'dart:convert';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart'; // vlna „Tvůj server"
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/auth_state_notifier.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/food_photo_service.dart';
import 'package:mobile/core/services/meal_catalog_photo_sync_service.dart'; // 2026-09-23
import 'package:mobile/core/services/garmin_token_service.dart';
import 'package:mobile/core/services/karantena_db.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/meal_event_photo_service.dart';
import 'package:mobile/core/services/syai/syai_do_db.dart'
    show prevedFrontuSyaiPredPrepnutim; // ZK-4
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/services/vynucene_odhlaseni.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
// W-5 (2026-09): jen kvůli `WearableIntentCache.instance.clear()` — singleton
// cache záměrů u wearables žije v tomhle widget souboru (bez DI, schválně).
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

/// ⭐ Vlna „Tvůj server" (Q3 + d, O-1, 27. 10. 2026): přihlášení JINÉHO
/// účtu nebo k JINÉMU serveru bylo odmítnuto, protože v telefonu leží
/// neodeslané záznamy předchozího účtu.
///
/// ⭐ Vyhazuje se PŘED uložením tokenu nového účtu ⇒ token B ⛔ uložen,
/// refresh ⛔ zrcadlen, ⛔ `sync()`, ⛔ pollery, ⛔ `setAuthenticated`,
/// ⛔ nic smazáno. `LoginPage` ukáže větu DK11 (⛔ obecná chyba přihlášení).
class NeodeslaneZaznamyException implements Exception {
  const NeodeslaneZaznamyException({
    required this.pocet,
    required this.puvodniServer,
    required this.jinyServer,
  });

  /// Co leží neodeslané (podle druhu).
  final PocetNeodeslanych pocet;

  /// Server, ke kterému neodeslané záznamy patří (`null` = neznámý).
  final String? puvodniServer;

  /// `true` = cíl je jiný SERVER, `false` = jiný účet na stejném serveru.
  final bool jinyServer;

  @override
  String toString() => 'NeodeslaneZaznamyException('
      '${pocet.blokujici} neodeslanych, jinyServer=$jinyServer)';
}

/// ⭐ Q3 / O-1: je přihlášení [noveId] k [cilovyServer] PŘEPNUTÍ účtu?
///
/// * [ulozeneId] `null` = první běh izolace účtů ⇒ ⛔ přepnutí (jako dnes);
/// * [ulozenyServer] `null` = před migrací (1.36) ⇒ bere se stejný server;
/// * jiné id NEBO jiný server ⇒ přepnutí.
/// Čistá funkce — testovatelná bez DI.
bool jePrepnutiUctu({
  required int? ulozeneId,
  required String? ulozenyServer,
  required int noveId,
  required String? cilovyServer,
}) {
  if (ulozeneId == null) return false;
  if (ulozeneId != noveId) return true;
  if (ulozenyServer == null || cilovyServer == null) return false;
  return ulozenyServer != cilovyServer;
}

class AuthRepositoryImpl implements AuthRepository {
  AuthRepositoryImpl({
    required AuthApi authApi,
    required AuthStorage authStorage,
    required PersistCookieJar cookieJar,
    // AUDIT-FIX 2026-06 #5: volitelný, aby existující testy nepadaly.
    AuthStateNotifier? authStateNotifier,
    // P-01 (Codex audit 2026-07): izolace účtů (wipe-on-switch). Volitelné, ať
    // existující unit testy AuthRepositoryImpl nemusí registrovat DI — když
    // chybí, reconcile se tiše přeskočí (produkce je injektuje z injection.dart).
    AccountScope? accountScope,
    AppDatabase? database,
    UserSettingsService? userSettings,
  })  : _authApi = authApi,
        _authStorage = authStorage,
        _cookieJar = cookieJar,
        _authStateNotifier = authStateNotifier,
        _accountScope = accountScope,
        _database = database,
        _userSettings = userSettings;

  final AuthApi _authApi;
  final AuthStorage _authStorage;
  final PersistCookieJar _cookieJar;
  final AuthStateNotifier? _authStateNotifier;
  final AccountScope? _accountScope;
  final AppDatabase? _database;
  final UserSettingsService? _userSettings;

  static const _autoLoginWindow = Duration(days: 7);

  /// 🔐 ZK-4 (Zkušebna Z, 27. 10. 2026, DK11): poslední [tryAutoLogin]
  /// skončil DOČASNÝM selháním obnovy (síť / server, ⛔ ne odmítnutí 401/403)
  /// — přihlášení se NEODHLÁSILO, data zůstala. Přihlašovací stránka podle
  /// toho řekne PROČ formulář vidíte (dřív bez věty, když v telefonu chyběl
  /// access token). Jen informace pro UI; ⛔ nic nemaže ani neblokuje.
  static bool _obnovaDocasneSelhala = false;

  /// Viz [_obnovaDocasneSelhala].
  static bool get posledniObnovaDocasneSelhala => _obnovaDocasneSelhala;

  @visibleForTesting
  static void resetObnovaDocasneSelhalaProTest() =>
      _obnovaDocasneSelhala = false;

  /// 🔴 M28 (audit 2026-09-25, rozhodnutí Q0 A): je chyba obnovy
  /// **prokazatelné odmítnutí přihlášení** serverem?
  ///
  /// ⭐ Stejná klasifikace jako `AuthInterceptor._jeDocasnaChyba`: JEN
  /// odpověď `401`/`403` na samotné obnově. Timeout, síť, `5xx`, zrušení,
  /// chybějící odpověď = dočasné ⇒ ⛔ NIKDY kvůli tomu nemazat přihlášení
  /// ani nezastavovat monitoring (DK11 — nic nezmizí potichu).
  static bool _jeOdmitnutiPrihlaseni(DioException e) {
    final kod = e.response?.statusCode;
    return kod == 401 || kod == 403;
  }

  @override
  Future<bool> tryAutoLogin() async {
    // ⭐ M28: generace session zachycená na ZAČÁTKU. `login()` (i odhlášení)
    // ji zvýší ⇒ pozdě doběhnutý pokus pozná, že už mu session nepatří,
    // a ⛔ nesmí ji uklidit ani přepsat token. (LoginPage má na tohle
    // volání `.timeout(10 s)`, který původní Future NEzruší — pokus tedy
    // může doběhnout až po ručním přihlášení.)
    final generace = AccountScope.currentGeneration;
    _obnovaDocasneSelhala = false; // ZK-4: platí jen pro TENTO pokus

    final withinWindow =
        await _authStorage.isLoggedInWithin(_autoLoginWindow);
    if (!withinWindow) return false;

    // Try refresh — 2 attempts with 2s gap (per sekce 4.3).
    // ⭐ M28: úklid JEN když server OBA pokusy prokazatelně odmítl (401/403).
    var vsechnyOdmitnuty = true;
    for (var attempt = 0; attempt < 2; attempt++) {
      try {
        if (attempt > 0) {
          await Future<void>.delayed(const Duration(seconds: 2));
        }
        final newToken = await _authApi.refresh();
        if (!AccountScope.isCurrent(generace)) {
          // ⛔ Mezitím proběhl ruční login / odhlášení. Token z téhle
          // (staré) obnovy by přepsal novější session ⇒ zahodit.
          debugPrint('[Auth] tryAutoLogin: session se mezitím změnila '
              '-> vysledek obnovy zahazuji');
          return false;
        }
        // ⭐ Q3 / O-1: i obnova smí uložit token JEN svého účtu a serveru —
        // jinak by `_reconcileAccount` smazal neodeslané záznamy potichu.
        if (await _odmitnoutKvuliNeodeslanym(newToken) != null) {
          debugPrint('[Auth] tryAutoLogin: jiny ucet / server a neodeslane '
              'zaznamy -> token NEUKLADAM');
          return false;
        }
        await _authStorage.saveAccessToken(newToken);
        // P-01 (Codex audit 2026-07): udrž active_account_user_id čerstvé i po
        // auto-loginu. Zavírá null-first-run mezeru: stávající uživatel si id
        // uloží hned po startu appky, takže pozdější login CIZÍHO účtu už se
        // spolehlivě vyhodnotí jako přepnutí → wipe.
        await _reconcileAccount(newToken);
        // C1 (audit 2026-07): udrž zrcadlo refresh tokenu pro background isolate
        // čerstvé i po auto-loginu (pokrývá i uživatele přihlášené před tímto
        // buildem — jejich cookie v jar existuje, jen ještě není zrcadlená).
        await _mirrorRefreshTokenForBackground();
        // AUDIT-FIX 2026-06 #5: signál pro router (refreshListenable).
        _authStateNotifier?.setAuthenticated(true);
        return true;
      } on DioException catch (e) {
        if (!_jeOdmitnutiPrihlaseni(e)) {
          vsechnyOdmitnuty = false;
          debugPrint('[Auth] tryAutoLogin: obnova selhala DOCASNE '
              '(${e.type}) -> ⛔ NEODHLASUJI');
        }
        // Continue to next attempt.
      }
    }

    if (!vsechnyOdmitnuty) {
      // 🔴 M28: timeout / síť / 5xx ⇒ uživatel uvidí přihlášení, ALE
      // přihlašovací údaje, CGM napojení i monitoring na pozadí ZŮSTÁVAJÍ.
      // Až síť naskočí, obnoví session interceptor nebo další start appky.
      // ZK-4: jen když pokus pořád patří TÉTO session (pozdní pokus po
      // ručním přihlášení nesmí strašit větou o selhání).
      if (AccountScope.isCurrent(generace)) _obnovaDocasneSelhala = true;
      return false;
    }
    if (!AccountScope.isCurrent(generace)) {
      // 🔴 M28: pozdní selhání STARÉHO pokusu po novém přihlášení ⇒ ⛔ úklid
      // by odhlásil novou session a zastavil monitoring.
      debugPrint('[Auth] tryAutoLogin: session se mezitím změnila '
          '-> uklid PRESKAKUJI');
      return false;
    }

    // Server oba pokusy prokazatelně odmítl (401/403) → force full cleanup.
    await _forceCleanup();
    return false;
  }

  @override
  Future<void> login({
    required String email,
    required String password,
  }) async {
    // ⭐ M28 (V1-C): nová session = nová generace. Rozběhnutý auto-login
    // (nebo cokoli jiného vázaného na předchozí session) ji po doběhnutí
    // nepozná jako svou a ⛔ nic neuklidí ani nezapíše.
    AccountScope.bumpGeneration('login');
    final accessToken = await _authApi.login(
      email: email,
      password: password,
    );
    // ⭐ Q3 + d / O-1 (vlna „Tvůj server", 27. 10. 2026): JINÝ účet nebo
    // JINÝ server a v telefonu leží neodeslané záznamy ⇒ odmítnout PŘED
    // uložením tokenu nového účtu (⛔ až v `_reconcileAccount` — to už by
    // token B ležel v úložišti a sync by mohl odeslat záznamy účtu A pod B).
    final odmitnuti = await _odmitnoutKvuliNeodeslanym(accessToken);
    if (odmitnuti != null) {
      // Refresh cookie nového účtu z jar pryč (⛔ zrcadlit, ⛔ obnovit).
      try {
        await _cookieJar.deleteAll();
      } catch (_) {}
      AccountScope.bumpGeneration('login_odmitnut_neodeslane');
      throw odmitnuti;
    }
    await _authStorage.saveAccessToken(accessToken);
    // P-01 (Codex audit 2026-07): izolace účtů na sdíleném telefonu. Zjisti
    // serverové user_id z JWT a při PŘEPNUTÍ účtu smaž lokální zdravotní data
    // předchozího účtu. Běží PŘED prvním pullem (login_page spouští
    // SyncService.sync() až po návratu z login()).
    await _reconcileAccount(accessToken);
    // C1 (audit 2026-07): zrcadli refresh cookie pro background isolate.
    await _mirrorRefreshTokenForBackground();
    // AUDIT-FIX 2026-06 #5: signál pro router (refreshListenable).
    _authStateNotifier?.setAuthenticated(true);
    // B7+ (2026-07): pokud byl monitoring na pozadí před odhlášením zapnutý,
    // zase ho zapni (logout ho kvůli bezpečnosti vypnul). Nová session = nový
    // token → bezpečné. best-effort, ať to uživatel nemusí ručně obnovovat.
    // 🔴 AUD-03 zbytek: TEPRVE TEĎ je vynucené odhlášení vyřešené — člověk
    // se opravdu přihlásil. ⛔ Uklidit příznak dřív by znamenalo zamlčet mu,
    // že alarmy stojí. ⚠️ Běží PŘED `reenableIfWasEnabled()` schválně:
    // notifikace má zmizet ve chvíli, kdy se monitoring vrací.
    try {
      await VynuceneOdhlaseni.vyreseno();
    } catch (_) {}
    // 🔴 U9 (incident 16. 10. 2026): token je uložený ⇒ červený pruh
    // „Aplikace není přihlášená k serveru…" ⛔ nesmí čekat na další cyklus
    // pozadí (až 5 min) — zmizí hned po přihlášení. Kdyby token na pozadí
    // dál nešel použít, smyčka si příznak zapíše znovu (zdroj pravdy zůstává
    // u ní); ⛔ alarmová logika beze změny.
    try {
      await BackgroundCgmService.priPrihlaseniZhasniChybejiciToken();
    } catch (_) {}
    try {
      await BackgroundCgmService.reenableIfWasEnabled();
    } catch (_) {}
    // 2026-08-31: PRVNÍ přihlášení (nový tester / nový telefon) — uživatel
    // o monitoringu nikdy nerozhodl, takže mu ho zapneme sami. Tohle je
    // správné místo: token je uložený teprve teď, takže služba nestartuje
    // dřív, než má co číst a kam posílat.
    // ⛔ Kdo si monitoring VYPNUL, tomu se nic nezapne — klíč existuje
    // a `enableByDefaultIfUndecided` se ho ani nedotkne.
    // Pořadí je záměrné: `reenableIfWasEnabled` výše řeší obnovu po odhlášení
    // a klíč zapíše, takže tenhle krok pak nemá co dělat.
    try {
      await BackgroundCgmService.enableByDefaultIfUndecided();
    } catch (_) {}
  }

  /// C1/GB-017: vytáhni refresh_token cookie z cookie jar a ulož ji přes
  /// AuthStorage do Keystore-backed secure storage, ať ji background isolate umí
  /// použít na POST /auth/refresh. Refresh token je HttpOnly cookie nastavená
  /// serverem při loginu — z Dartu je čitelná přes cookie jar. Server ji při
  /// /auth/refresh znovu nenastavuje (nerotuje), takže hodnota drží přes celé
  /// období; zrcadlíme při loginu i po refreshi pro jistotu. best-effort:
  /// když cookie chybí / jar selže, background refresh prostě nepojede a
  /// foreground (cookie jar) funguje dál — žádný crash.
  Future<void> _mirrorRefreshTokenForBackground() async {
    try {
      final origin = ServerConfig.origin;
      if (origin == null) return; // appka neví, kam patří (DK11 jinde)
      final List<Cookie> cookies =
          await _cookieJar.loadForRequest(Uri.parse(origin));
      for (final c in cookies) {
        if (c.name == 'refresh_token' && c.value.isNotEmpty) {
          await _authStorage.saveBackgroundRefreshToken(c.value);
          return;
        }
      }
    } catch (_) {
      // Bez zrcadla poběží jen foreground refresh — akceptovatelné.
    }
  }

  /// P-01 (Codex audit 2026-07): jádro izolace účtů na sdíleném telefonu.
  ///
  /// Po každém úspěšném získání access tokenu (login i auto-login) zjistí
  /// SERVEROVÉ user_id z JWT claimu `sub` a porovná ho s posledním uloženým
  /// (`active_account_user_id`):
  ///   • uložené == null  → PRVNÍ běh téhle featury → NEWIPUJE (chráníme
  ///     stávajícího jediného uživatele — majitel, server je SSOT), jen uloží
  ///     aktuální id;
  ///   • uložené == nové  → stejný účet → nic nemaže;
  ///   • uložené != nové  → PŘEPNUTÍ účtu → WIPE všech lokálních zdravotních
  ///     tabulek + sync_queue + pull kurzorů, PAK uloží nové id.
  ///
  /// best-effort: když id z JWT nejde přečíst (mock token v testu) nebo nejsou
  /// k dispozici závislosti (unit test bez DI), tiše přeskočí — token je i tak
  /// uložený a login/auto-login nespadne.
  Future<void> _reconcileAccount(String accessToken) async {
    final newId = _userIdFromJwt(accessToken);
    if (newId == null) return; // JWT nedekódovatelný (např. mock token v testu)

    final scope = _accountScope ??
        (GetIt.instance.isRegistered<AccountScope>()
            ? GetIt.instance<AccountScope>()
            : null);
    if (scope == null) return; // bez scope (unit test bez DI) neřešíme

    final storedId = await scope.getStoredAccountUserId();
    // ⭐ Vlna „Tvůj server" (Q3, VV-B4): identita = SERVER + id. Stejné id
    // na jiném serveru je jiný člověk ⇒ úklid jako na čerstvém telefonu.
    final cilovyServer = ServerConfig.origin;
    String? ulozenyServer;
    try {
      ulozenyServer = ServerConfig.ulozenyServerUctu(
        await SharedPreferences.getInstance(),
      );
    } catch (_) {}
    if (jePrepnutiUctu(
      ulozeneId: storedId,
      ulozenyServer: ulozenyServer,
      noveId: newId,
      cilovyServer: cilovyServer,
    )) {
      // PŘEPNUTÍ ÚČTU (nebo serveru) → smaž lokální data předchozího účtu,
      // ať B nevidí A. ⭐ Neodeslané záznamy sem NEDOJDOU: přihlášení je
      // odmítnuto už před uložením tokenu ([_odmitnoutKvuliNeodeslanym]).

      // AUD7-001 (audit Codex #7): PŘED wipem atomicky zastav VŠECHNY
      // account-bound pollery (background CGM + LLU + Dexcom). Jinak by
      // in-flight tick pollera účtu A mohl HNED po wipe vložit CGM do (teď už)
      // DB účtu B (ovlivní alarmy, grafy, report, bolus). Write-guard v
      // pollerech je druhá pojistka; tohle je primární deterministické zastavení.
      // ⭐ AUD-03: přepnutí účtu = vědomé přihlášení; nový `login()` hned
      // poté zavolá `reenableIfWasEnabled()` a pojistku zase ozbrojí.
      await _stopAllAccountPollers(vypnulUzivatel: true);

      // AUD7-001-residual (audit Codex #7): smaž i CGM přihlašovací údaje (LLU +
      // Dexcom). Pollery jsou už zastavené (výše), ALE creds by jinak zůstaly v
      // secure storage + bg_llu_* SharedPreferences zrcadle → injection.dart by
      // je na PŘÍŠTÍM startu auto-nastartoval pod účtem B (cross-restart
      // kontaminace). Součást téže account-switch transakce vedle wipe.
      //
      // AUD8-009: čistí se JEN lokální cesta. Serverová 24/7 Dexcom connection
      // účtu A běží dál a odsud ji zrušit NELZE (token už patří účtu B — viz
      // docstring `_clearCgmCredentials`). Uživatel ji uvidí a vypne v
      // `DexcomConnectionTile`, jakmile se pod svým účtem přihlásí.
      await _clearCgmCredentials();

      final db = _database ??
          (GetIt.instance.isRegistered<AppDatabase>()
              ? GetIt.instance<AppDatabase>()
              : null);
      if (db != null) {
        await db.wipeAllHealthData();
      }
      final settings = _userSettings ??
          (GetIt.instance.isRegistered<UserSettingsService>()
              ? GetIt.instance<UserSettingsService>()
              : null);
      if (settings != null) {
        await settings.clearSyncCursors();
      }

      // AUD7-002 (audit Codex #7): wipeAllHealthData maže jen DB tabulky —
      // lokální fotky (soubory + SharedPreferences mapování) by jinak zůstaly
      // dalšímu účtu. Smaž je jako součást téže account-switch transakce.
      await _clearLocalPhotos();

      // W-5 (audit 2026-09): cache záměrů u wearables
      // (`data_source_intents_cache` + paměť singletonu) patří účtu A —
      // jinak by účet B zdědil jeho `dont_use` a přišel o Garmin kartu.
      // 🔴 Fail-open: selhání úklidu NIKDY neshodí přihlášení.
      try {
        await WearableIntentCache.instance.clear();
      } catch (_) {}

      // 🔴 AUD-02 (14. 9. 2026): až sem se mazala data, fotky, CGM creds
      // a kurzory — ⛔ ale ANI JEDNO NASTAVENÍ. Účtu B tedy zůstávaly
      // viset hodnoty účtu A, mimo jiné **hypo a hyper práh**, brána stáří
      // měření a — nejhorší — `bgcgm_prev_alarm_value_<zdroj>`
      // a `cgm_last_alarm_ts_<zdroj>`, tedy **naměřená hodnota a čas
      // předchozího člověka**. První měření účtu B se pak porovnalo s cizí
      // základnou a časová brána ho mohlo zahodit jako „starší".
      //
      // ⭐⭐ Pravidlo: *přepnutí účtu má telefon uvést do stavu ČERSTVÉHO
      // TELEFONU pro účet B* — ⛔ ne do nějakého zvlášť vymyšleného stavu.
      // Ten stav appka umí (zástupky, `pullIfNeverRestored`, průvodce,
      // banner „nastavení se ještě neobnovilo"); tohle do něj jen vrátí.
      //
      // ⚠️ Pořadí: MUSÍ běžet dřív, než `login()` zavolá
      // `reenableIfWasEnabled()` / `enableByDefaultIfUndecided()` —
      // ⛔ jinak by se monitoring rozběhl s prahy účtu A.
      // 🔴 Fail-open: `smazOsobniNastaveni` nikdy nevyhazuje.
      await AccountSwitchCleanup.smazOsobniNastaveni();
    }
    await scope.setActiveAccountUserId(newId);
    // ⭐ VV-B4 / K-VLNA-4: klíč účtu pro izolát (`origin|id`) — přepisuje
    // se (⛔ smazat a později zapsat).
    if (cilovyServer != null) {
      try {
        await ServerConfig.zapisUcet(origin: cilovyServer, userId: newId);
      } catch (e) {
        debugPrint('[Auth] zapis klice uctu selhal: $e');
      }
    }
  }

  /// ⭐ Q3 + d / O-1: čistá kontrola nad `userId` z JWT V PAMĚTI + cílovým
  /// serverem, PŘED uložením tokenu. Vrací výjimku k vyhození, nebo `null`
  /// (= smí se pokračovat). JWT nečitelný / bez DI ⇒ `null` (jako dnes).
  /// ⛔ Nic nemaže, nic nezapisuje.
  Future<NeodeslaneZaznamyException?> _odmitnoutKvuliNeodeslanym(
    String accessToken,
  ) async {
    final newId = _userIdFromJwt(accessToken);
    if (newId == null) return null;
    final scope = _accountScope ??
        (GetIt.instance.isRegistered<AccountScope>()
            ? GetIt.instance<AccountScope>()
            : null);
    if (scope == null) return null;
    final db = _database ??
        (GetIt.instance.isRegistered<AppDatabase>()
            ? GetIt.instance<AppDatabase>()
            : null);
    if (db == null) return null;
    final storedId = await scope.getStoredAccountUserId();
    String? ulozenyServer;
    SharedPreferences? prefs;
    try {
      prefs = await SharedPreferences.getInstance();
      ulozenyServer = ServerConfig.ulozenyServerUctu(prefs);
    } catch (_) {}
    final cilovyServer = ServerConfig.origin;
    if (!jePrepnutiUctu(
      ulozeneId: storedId,
      ulozenyServer: ulozenyServer,
      noveId: newId,
      cilovyServer: cilovyServer,
    )) {
      return null;
    }
    final jinyServer = ulozenyServer != null &&
        cilovyServer != null &&
        ulozenyServer != cilovyServer;
    // ⭐ „Nikdy o žádná data nepřijít" (ZK-4, 27. 10. 2026): fronta Syai
    // (soubor mimo DB) NEJDŘÍV do DB jako neodeslané glykémie účtu A ⇒
    // pojistka níž je započte a export / karanténa je ponesou. Převod selže
    // ⇒ ⛔ pokračovat (úklid by frontu smazal): odmítnout s počtem Syai.
    final syaiVDb = await prevedFrontuSyaiPredPrepnutim(db: db, prefs: prefs);
    PocetNeodeslanych pocet;
    try {
      pocet = await db.pocetNeodeslanych(prefs: prefs);
      if (!syaiVDb && pocet.syaiFronta == 0) {
        pocet = PocetNeodeslanych(
          podleDruhu: pocet.podleDruhu,
          fronta: pocet.fronta,
          fotky: pocet.fotky,
          telemetrie: pocet.telemetrie,
          syaiFronta: 1,
          senzory: pocet.senzory, // N-4
        );
      }
    } catch (e) {
      // ⛔ Nevíme, kolik toho leží ⇒ radši odmítnout (DK11: chybějící ≠ 0).
      debugPrint('[Auth] pocet neodeslanych selhal: $e');
      pocet = const PocetNeodeslanych(
        podleDruhu: <String, int>{},
        fronta: <String, int>{'?': 1},
        fotky: 0,
        telemetrie: 0,
      );
    }
    if (!pocet.blokuje) return null;
    return NeodeslaneZaznamyException(
      pocet: pocet,
      puvodniServer: ulozenyServer ?? cilovyServer,
      jinyServer: jinyServer,
    );
  }

  /// P-01: vytáhne serverové user_id z JWT access tokenu (claim `sub`, který
  /// server plní jako `str(user.id)`). Dekóduje jen payload (base64url) —
  /// podpis NEověřujeme (token vydal server po ověření hesla a čteme z něj jen
  /// id pro lokální rozhodnutí). Vrací null při jakékoli chybě.
  int? _userIdFromJwt(String token) {
    try {
      final parts = token.split('.');
      if (parts.length != 3) return null;
      var payload = parts[1].replaceAll('-', '+').replaceAll('_', '/');
      switch (payload.length % 4) {
        case 2:
          payload += '==';
          break;
        case 3:
          payload += '=';
          break;
      }
      final decoded = utf8.decode(base64.decode(payload));
      final map = jsonDecode(decoded) as Map<String, dynamic>;
      final sub = map['sub'];
      if (sub is int) return sub;
      if (sub is String) return int.tryParse(sub);
      return null;
    } catch (_) {
      return null;
    }
  }

  @override
  Future<void> logout() async {
    try {
      final token = await _authStorage.getAccessToken();
      if (token != null) {
        await _authApi.logout(token);
      }
    } on DioException {
      // Server unreachable — continue with local cleanup.
    }
    // ⭐ AUD-03: tohle je ODHLÁŠENÍ NA PŘÁNÍ uživatele ⇒ pojistku mrtvého
    // muže smíme sundat. ⛔ `forceLogout()` níž ji naopak NECHÁVÁ.
    await _forceCleanup(vypnulUzivatel: true);
  }

  /// AUDIT-FIX 2026-06 #5: Lokální logout BEZ síťového volání.
  /// Volá ho AuthInterceptor po finálním selhání refreshe — volání
  /// `_authApi.logout()` zevnitř `onError` QueuedInterceptoru by se
  /// zařadilo do téže fronty a deadlocklo celou request pipeline.
  @override
  Future<void> forceLogout() async {
    // 🔴 AUD-03 (14. 9. 2026): ZÁMĚRNĚ BEZ `vypnulUzivatel: true`.
    // Sem se chodí, když **selhala obnova přihlášení** — a to se stane
    // i při obyčejném výpadku sítě. ⇒ Uživatel o monitoring nepřišel
    // dobrovolně, takže pojistka mrtvého muže **musí zůstat ozbrojená**
    // a za 45 min mu říct, že se alarmy nevyhodnocují.
    await _forceCleanup();
    // 🔴 AUD-03 zbytek (16. 9. 2026): pojistka to řekne až za 45 minut a
    // ⛔ neřekne PROČ. Tohle se ozve HNED a ukáže cestu zpátky.
    // ⭐ Rozhodnutí majitele: ⛔ žádný tichý pokus o přihlášení — sem se
    // chodí, až když obnova 2× dostala 401/403, takže by stejně neprošel.
    // ⚠️ Best-effort: běžíme uvnitř `onError` QueuedInterceptoru.
    try {
      await VynuceneOdhlaseni.nastalo();
    } catch (_) {}
  }

  /// D-04 (2026-08-31): úklid PO NEVRATNÉM SMAZÁNÍ ÚČTU (`DELETE
  /// /api/v1/account`). Kombinuje úklid „přepnutí účtu" (zastavení pollerů,
  /// smazání CGM creds, wipe DB, sync kurzory, fotky) s běžným odhlášením.
  ///
  /// Proč nestačí [forceLogout]: ten fotky a tokeny sice smaže, ale lokální
  /// Drift DB ZÁMĚRNĚ ponechává (same-user logout→login má data zachovat) a
  /// stejně tak CGM přihlašovací údaje (#190). Po smazání účtu ale žádné
  /// „znovupřihlášení téhož uživatele" neexistuje — všechno lokální by zůstalo
  /// ležet v telefonu, i když uživatel právě požádal o výmaz.
  ///
  /// Každý krok je best-effort a idempotentní; poslední (a nevynechatelný) krok
  /// je [_forceCleanup], aby uživatel skončil odhlášený i při dílčím selhání.
  @override
  Future<void> purgeLocalAccountData() async {
    try {
      // ⭐ AUD-03: smazání účtu je vědomý krok uživatele.
      await _stopAllAccountPollers(vypnulUzivatel: true);
    } catch (_) {}
    try {
      await _clearCgmCredentials();
    } catch (_) {}
    try {
      final db = _database ??
          (GetIt.instance.isRegistered<AppDatabase>()
              ? GetIt.instance<AppDatabase>()
              : null);
      await db?.wipeAllHealthData();
    } catch (_) {}
    try {
      final settings = _userSettings ??
          (GetIt.instance.isRegistered<UserSettingsService>()
              ? GetIt.instance<UserSettingsService>()
              : null);
      await settings?.clearSyncCursors();
    } catch (_) {}
    // 🔴 AUD-04 / rozhodnutí majitele 16. 9. 2026: odložená nečitelná
    // databáze (`*.necitelna-<ms>.bak`) je POSLEDNÍ kopie dat, ke které se
    // ztratil klíč — a `wipeAllHealthData()` o ní neví, protože leží mimo
    // Drift, jako samostatný soubor.
    //
    // ⭐ TADY se smazat SMÍ i před uplynutím lhůty: člověk právě nechal
    // nevratně smazat účet i se vším na serveru. Nechat mu v telefonu
    // šifrovaný pozůstatek jeho zdravotních dat by bylo porušení toho, oč
    // požádal. ⛔ Jinde ⛔ NIKDY — viz `KarantenaDb.smazNaZadostUzivatele`.
    try {
      await KarantenaDb.smazNaZadostUzivatele(duvod: 'smazání účtu uživatelem');
    } catch (_) {}
    // ⭐ M59 (V5-E Předat 1 → V5-Z1): exporty osobních dat v mezipaměti
    // (`<temp>/exports/`) patří smazanému účtu ⇒ pryč všechny, ne až za 1 h.
    // `smazExporty` nikdy nevyhazuje (fail-open), odhlášení nezdrží chyba disku.
    await AccountSwitchCleanup.smazExporty();
    await _forceCleanup();
  }

  @override
  Future<bool> get isAuthenticated async {
    final token = await _authStorage.getAccessToken();
    return token != null;
  }

  /// 🔴 [vypnulUzivatel] (AUD-03) — viz [_stopAllAccountPollers].
  /// ⚠️ Výchozí `false` je ZÁMĚR: kdo to nevyplní, dostane **bezpečnější**
  /// variantu (pojistka zůstane). ⛔ Opačný default by tichý pád vrátil.
  Future<void> _forceCleanup({bool vypnulUzivatel = false}) async {
    // ⭐ M28/M42 (V1-C): odhlášení končí session ⇒ nová generace HNED na
    // začátku, ať rozběhnuté požadavky (pull nastavení…) vědí, že jejich
    // výsledek už nikomu nepatří.
    AccountScope.bumpGeneration('logout');
    // AUD7-001 (audit Codex #7): PŘED smazáním tokenů atomicky zastav VŠECHNY
    // account-bound pollery (background CGM + LLU + Dexcom). LLU/Dexcom mají
    // vlastní 60s Timer.periodic a zapisují CGM s natvrdo userId=1 — kdyby
    // běžely dál, tick účtu A by po následném přihlášení účtu B vložil CGM do
    // DB účtu B. Zastavit se musí PŘED smazáním tokenu (aby write-guard i tak
    // odmítl in-flight tick) — proto je tenhle blok první.
    await _stopAllAccountPollers(vypnulUzivatel: vypnulUzivatel);

    // #190 (2026-07): CGM přihlašovací údaje (LLU + Dexcom) při LOGOUTU
    // ZÁMĚRNĚ NEMAŽEME. Same-user logout→login má CGM napojení ZACHOVAT, ať
    // uživatel po znovupřihlášení nemusí Libre/Dexcom ručně připojovat. Pollery
    // jsou zastavené výše (_stopAllAccountPollers) — na dalším startu appky je
    // injection.dart znovu nastartuje z uložených creds a background monitoring
    // obnoví login() přes reenableIfWasEnabled(). Creds se mažou VÝHRADNĚ při
    // PŘEPNUTÍ účtu (_reconcileAccount → _clearCgmCredentials), kde by jinak
    // účet B zdědil CGM napojení účtu A. (Dřív AUD7-001-residual mazal creds i
    // zde na logoutu — vědomě vráceno zpět; izolace účtů drží switch cesta.)

    await _authStorage.clearAll();
    await _cookieJar.deleteAll();

    // AUD7-002 (audit Codex #7): smaž i lokální fotky jídel (soubory +
    // SharedPreferences mapování). DB tabulky řeší wipe na switch cestě, ale
    // fotografie leží mimo DB v plaintextu — bez tohoto úklidu by je viděl další
    // uživatel. best-effort.
    await _clearLocalPhotos();

    // B4 (audit 2026-07): smaž Garmin device token (365denní JWT vázaný na
    // účet) — jinak by po přepnutí účtu zůstal platný pro starý účet. Přes
    // GetIt, protože GarminTokenService se registruje až po authRepo;
    // best-effort (v testech nemusí být registrován).
    try {
      await GetIt.instance<GarminTokenService>().clearToken();
    } catch (_) {}

    // W-5 (audit 2026-09): smaž cache záměrů u wearables (prefs + paměť
    // singletonu) — je vázaná na účet a další přihlášený by ji zdědil.
    // Bez cache = fail-open (karty jako dnes). 🔴 Selhání nesmí shodit logout.
    try {
      await WearableIntentCache.instance.clear();
    } catch (_) {}

    // AUDIT-FIX 2026-06 #5: router se přes refreshListenable okamžitě
    // přehodnotí → redirect na /login bez nutnosti navigační události.
    _authStateNotifier?.setAuthenticated(false);
  }

  /// AUD7-001 (audit Codex #7): atomicky zastav VŠECHNY account-bound pollery.
  ///
  /// Volá se z logout/force-logout (`_forceCleanup`) i z přepnutí účtu
  /// (`_reconcileAccount`) — VŽDY PŘED smazáním tokenu / wipe DB. Zastavuje:
  ///   • BackgroundCgmService (foreground service + 5min/60s timery +
  ///     WorkManager pojistka) — `rememberEnabledAndStop` zapamatuje stav pro
  ///     re-enable po loginu TÉHOŽ uživatele;
  ///   • LibreLinkUpService (foreground 60s Timer.periodic, zápis userId=1);
  ///   • DexcomShareService (foreground 60s Timer.periodic, zápis userId=1).
  ///
  /// Každé zastavení je idempotentní (`Timer?.cancel()`, `stopService` je
  /// no-op při už zastavené službě) a best-effort: v unit testech bez DI
  /// (`isRegistered == false`) nebo bez Flutter bindingu selže tiše — chyba
  /// NESMÍ shodit logout/switch.
  ///
  /// 🔴 [vypnulUzivatel] (AUD-03, 14. 9. 2026) — rozhoduje JEN o tom, jestli
  /// se sundá **pojistka mrtvého muže**. ⛔ Na zastavení pollerů nemá vliv.
  /// ⭐ `true` = člověk to chtěl (Odhlásit, smazání účtu, přepnutí účtu)
  /// ⭐ `false` = stalo se to samo (vynucené odhlášení po selhání obnovy)
  ///             ⇒ pojistka **zůstane ozbrojená** a za 45 min to řekne.
  Future<void> _stopAllAccountPollers({bool vypnulUzivatel = false}) async {
    try {
      await BackgroundCgmService.rememberEnabledAndStop(
        vypnulUzivatel: vypnulUzivatel,
      );
    } catch (_) {}
    try {
      if (GetIt.instance.isRegistered<LibreLinkUpService>()) {
        GetIt.instance<LibreLinkUpService>().stopPolling();
      }
    } catch (_) {}
    try {
      if (GetIt.instance.isRegistered<DexcomShareService>()) {
        GetIt.instance<DexcomShareService>().stopPolling();
      }
    } catch (_) {}
  }

  /// AUD7-001-residual (audit Codex #7) + #190 (2026-07): smaž CGM přihlašovací
  /// údaje (LLU + Dexcom) VÝHRADNĚ při PŘEPNUTÍ účtu (`_reconcileAccount`, jiný
  /// user_id) — vedle stop pollerů + wipe. Při běžném LOGOUTU (`_forceCleanup`)
  /// se ZÁMĚRNĚ NEVOLÁ: same-user logout→login má CGM napojení zachovat.
  ///
  /// `clearCredentials()` každé služby:
  ///   • LLU: zastaví poller, vynuluje in-memory stav, smaže bg_llu_*
  ///     SharedPreferences zrcadlo (auth token/region/patient) + email/heslo ze
  ///     secure storage;
  ///   • Dexcom: zastaví poller, vynuluje in-memory stav, smaže creds ze secure
  ///     storage + shodí „dexcom connected" flag (LOKÁLNĚ).
  ///
  /// AUD8-009 (audit #8, 2026-07) — serverová 24/7 Dexcom connection:
  /// Ta se odsud ZÁMĚRNĚ NERUŠÍ, a nejde o opomenutí. `DELETE
  /// /api/v1/dexcom/disconnect` pracuje s účtem, kterým je klient PRÁVĚ
  /// přihlášený; sem se dostaneme AŽ POTÉ, co `login()` uložil token NOVÉHO
  /// účtu (B). Automatické volání by tedy zrušilo napojení účtu B — cizí data,
  /// horší chyba než ta, kterou řešíme. Token účtu A už v tu chvíli k dispozici
  /// není (běžná cesta je logout → login, kde ho `_forceCleanup` smazal) a při
  /// LOGOUTU se creds drží schválně (#190, same-user logout→login).
  ///
  /// Náprava proto stojí na PRAVDĚ + akci pro toho, komu connection patří:
  /// `DexcomConnectionTile` se po přihlášení ptá serveru
  /// (`GET /api/v1/dexcom/status`), a když server pro tenhle účet dál stahuje,
  /// řekne to nahlas a nabídne „Zastavit na serveru"
  /// (`DexcomShareService.stopServerConnection`). Uživatel A tak svoje serverové
  /// stahování vidí i vypne, jakmile se kdekoli přihlásí — a switch samotný
  /// zůstává fail-open (nezávisí na dostupnosti serveru).
  ///
  /// Tím se uzavře auto-start injection.dart na PŘÍŠTÍM startu (LLU gate =
  /// přítomnost email/hesla, Dexcom gate = connected flag) → žádná
  /// cross-restart kontaminace. best-effort přes GetIt: v unit testech bez DI
  /// (`isRegistered == false`) selže tiše — chyba NESMÍ shodit logout/switch.
  Future<void> _clearCgmCredentials() async {
    try {
      if (GetIt.instance.isRegistered<LibreLinkUpService>()) {
        await GetIt.instance<LibreLinkUpService>().clearCredentials();
      }
    } catch (_) {}
    try {
      if (GetIt.instance.isRegistered<DexcomShareService>()) {
        await GetIt.instance<DexcomShareService>().clearCredentials();
      }
    } catch (_) {}
  }

  /// AUD7-002 (audit Codex #7): smaž lokální fotky jídel obou úložišť (soubory
  /// + SharedPreferences mapování). best-effort — dílčí selhání nesmí shodit
  /// logout/switch; obě metody jsou idempotentní.
  Future<void> _clearLocalPhotos() async {
    try {
      await MealEventPhotoService.clearAll();
    } catch (_) {}
    try {
      await FoodPhotoService.clearAll();
    } catch (_) {}
    // 2026-09-23: i fronty uploadu/mazání fotek katalogu — jinak by se po
    // přihlášení účtu B pokusil nahrát fotky účtu A (lokální meals.id se
    // po wipe DB recyklují).
    try {
      if (GetIt.instance.isRegistered<MealCatalogPhotoSyncService>()) {
        await GetIt.instance<MealCatalogPhotoSyncService>().clearAll();
      }
    } catch (_) {}
  }
}
