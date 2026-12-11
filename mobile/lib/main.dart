import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
// P-04 (2026-07): cache naposledy odeslané locale do profilu.
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/app.dart';
import 'package:mobile/core/router/app_router.dart'; // VV-R1 B odkaz
import 'package:mobile/core/router/prichozi_odkaz.dart'; // VV-R1 B
import 'package:mobile/core/services/account_switch_cleanup.dart'; // M59
import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/crash_reporter.dart';
// Diagnostická telemetrie (2026-08): kontext zařízení (model / OS / verze APK).
import 'package:mobile/core/services/device_context.dart';
import 'package:mobile/core/services/diagnostics_service.dart';
// Diagnostická telemetrie (2026-08): sběr chyb + dávkové odeslání na server.
import 'package:mobile/core/services/error_telemetry.dart';
import 'package:mobile/core/services/iob_parametry_service.dart'; // B7
import 'package:mobile/core/services/karantena_db.dart';
import 'package:mobile/core/services/secure_storage_recovery.dart';
// P-04 (2026-07) + 23. 9. 2026: zóna zařízení → profil (start i návrat
// do popředí). N7 fix: nastaví `tz.local` PŘED plánováním notifikací.
import 'package:mobile/core/services/timezone_sync_service.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
// P-04 (2026-07): sync OS timezone do profilu (per-user tz na serveru).
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/core/utils/jazyk_profilu.dart'; // RUN8 B1
import 'package:mobile/core/theme/semantic_colors.dart';

/// P-04 (2026-07) + N7 fix: detekce IANA zóny zařízení (otisk offsetu) a
/// sync do profilu na serveru žily do 23. 9. 2026 tady v `main.dart` a běžely
/// JEN PŘI STARTU appky. Od 23. 9. je to v `TimezoneSyncService`
/// (`core/services/timezone_sync_service.dart`) a volá se i při návratu
/// appky do popředí (`MainScaffold`) — po přeletu se zóna srovná bez
/// restartu. Chování při startu je beze změny; ⛔ `flutter_timezone` se
/// nepřidává (KGP past), detekce je táž.
///
/// Fail-safe: detekce selže ⇒ do profilu se NIC neposílá ⇒ server zůstane na
/// výchozí Europe/Prague.
void _initLocalTimeZone() => TimezoneSyncService.instance.initAtStartup();

/// P-04 (2026-07): pošli IANA zónu zařízení do profilu na serveru. PUT se
/// posílá JEN když se detekovaná zóna liší od naposledy úspěšně odeslané
/// (SharedPreferences) → žádný request navíc při každém startu. Best-effort:
/// jakékoli selhání se jen zaloguje, start appky ani sync nesmí ovlivnit.
Future<void> _syncTimezoneToProfile() async {
  final outcome = await TimezoneSyncService.instance.syncAtStartup();
  debugPrint('[main] timezone sync at startup: ${outcome.name}');
}

/// Locale sync (2026-07): serverem podporované hodnoty profil-locale jsou
/// v `core/utils/jazyk_profilu.dart` (⭐ RUN8 B1: slovenština ⇒ čeština,
/// ostatní jazyky mimo cs / en ⇒ 'en'). Analogie P-04 timezone syncu.

/// Locale sync (2026-07): zjisti základní jazykový kód OS ('cs' z 'cs_CZ' /
/// 'cs-CZ'). Primárně Flutter-resolved OS locale, fallback `Platform.localeName`.
/// null = nezjištěno (do profilu se pak NIC neposílá).
String? _detectOsLocaleBase() {
  try {
    var code = WidgetsBinding.instance.platformDispatcher.locale.languageCode;
    if (code.isEmpty) code = Platform.localeName;
    code = code.split(RegExp('[_-]')).first.trim().toLowerCase();
    return code.isEmpty ? null : code;
  } catch (e) {
    debugPrint('[main] OS locale detect failed: $e');
    return null;
  }
}

/// Locale sync (2026-07): pošli OS jazyk uživatele do profilu na serveru.
///
/// Server podle `user_profiles.locale` lokalizuje reporty/alerty. Posílá se jen
/// serverem podporovaná hodnota (cs/en); slovenština → 'cs' (RUN8 B1),
/// jiný nepodporovaný OS jazyk → 'en'. PUT jde
/// JEN při změně oproti naposledy úspěšně odeslané hodnotě (SharedPreferences,
/// klíč `profile_locale_synced`) → žádný request navíc při každém startu.
/// Best-effort: jakékoli selhání se jen zaloguje, běh appky neovlivní.
Future<void> _syncLocaleToProfile() async {
  try {
    final base = _detectOsLocaleBase();
    if (base == null) return; // detekce selhala → neposílat
    // ⭐ RUN8 B1 (5. 11. 2026, majitel „B1 a“): sk ⇒ cs (dřív sk ⇒ en).
    final localeToSend = jazykProfiluProServer(base);
    final prefs = await SharedPreferences.getInstance();
    const syncedKey = 'profile_locale_synced';
    if (prefs.getString(syncedKey) == localeToSend) return; // beze změny → nic
    final updated =
        await getIt<ProfileRepository>().updateProfile({'locale': localeToSend});
    // Server vrací uloženou hodnotu v poli `locale` — potvrzení zápisu.
    // (Starší backend bez tohoto pole ho ignoruje → nepotvrdí → retry příště.)
    if (updated['locale'] == localeToSend) {
      await prefs.setString(syncedKey, localeToSend);
      debugPrint('[main] profile locale synced: $localeToSend');
    }
  } catch (e) {
    debugPrint('[main] ⚠️ profile locale sync failed (non-critical): $e');
  }
}

/// Diagnostická telemetrie (2026-08): obnov cache souhlasu a odešli frontu.
///
/// POŘADÍ JE PODSTATNÉ: nejdřív se ze serveru načte aktuální stav souhlasů
/// (`ConsentsRepository.getGrantedMap` mimo jiné zrcadlí `analytics_diagnostics`
/// do SharedPreferences, odkud ho čte i background isolát) a TEPRVE POTOM se
/// zkusí odeslat nasbírané chyby. Bez toho by po odvolání souhlasu na jiném
/// zařízení mohla appka poslat dávku navíc.
///
/// Když načtení souhlasů selže (offline, server mimo), cache se nezmění —
/// a protože [ErrorTelemetry] je fail-closed, případný neznámý stav znamená
/// „neodesílat". Celé je to best-effort; start appky to nesmí ovlivnit.
Future<void> _refreshDiagnosticsConsentAndFlush() async {
  try {
    await getIt<ConsentsRepository>().getGrantedMap();
  } catch (e) {
    debugPrint('[main] diag consent refresh failed (non-critical): $e');
  }
  try {
    await ErrorTelemetry.instance.flush();
  } catch (e) {
    debugPrint('[main] error telemetry flush failed (non-critical): $e');
  }
}

/// E6 (2026-08): přidá licenci zabaleného fontu (SIL OFL 1.1) do standardní
/// obrazovky „Licence" (`showLicensePage`). OFL vyžaduje, aby licence putovala
/// s fontem — soubor je v `assets/fonts/OFL.txt` a načte se AŽ při otevření
/// licencí (LicenseRegistry je líný), takže start appky nezdržuje.
void _registerBundledFontLicense() {
  LicenseRegistry.addLicense(() async* {
    final license = await rootBundle.loadString('assets/fonts/OFL.txt');
    yield LicenseEntryWithLineBreaks(const ['Hanken Grotesk'], license);
  });
}

/// M93: Robust startup with global error handling.
void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  _registerBundledFontLicense();

  // Diagnostika (2026-07): zrcadli VŠECHNY debugPrint logy (vč. `[DB]`
  // SQLCipher, `[BackgroundCGM]`, `[main]`…) do in-memory ring bufferu, aby je
  // uživatel mohl exportovat/sdílet bez připojení telefonu k PC/adb (viz
  // DiagnosticsService + DiagnosticsPage). Override jen deleguje na původní
  // implementaci — konzole tedy funguje beze změny. Best-effort: obaleno
  // try/catch, aby zachytávání logů NIKDY neshodilo start. `add()` je uvnitř
  // také try/catch a NIKDY nevolá debugPrint (žádná rekurze).
  try {
    final originalDebugPrint = debugPrint;
    debugPrint = (String? message, {int? wrapWidth}) {
      if (message != null) {
        DiagnosticsService.instance.add(message);
      }
      originalDebugPrint(message, wrapWidth: wrapWidth);
    };
  } catch (_) {
    // Zachytávání logů je volitelné — případné selhání ignoruj.
  }

  // N7 fix (2026-06-17): inicializuj časové pásmo PŘED čímkoli, co plánuje
  // notifikace přes zonedSchedule (BackgroundCgmService.initialize volá
  // dose/pizza reminder reschedule). Best-effort — nesmí shodit start.
  _initLocalTimeZone();

  // Global Flutter error handler — log instead of crash
  FlutterError.onError = (FlutterErrorDetails details) {
    debugPrint('╔══ Flutter Error ══════════════════════════');
    debugPrint('║ ${details.exception}');
    debugPrint('║ ${details.stack?.toString().split('\n').take(5).join('\n║ ')}');
    debugPrint('╚══════════════════════════════════════════');
    // O-03 (Codex audit 2026-07): odešli na crash-report endpoint. Respektuje
    // consent přepínač + sanitizuje payload (uvnitř CrashReporter); při
    // vypnutém souhlasu je to no-op. Best-effort, nesmí shodit handler.
    unawaited(CrashReporter.instance.recordFlutterError(details));
    // Diagnostická telemetrie (2026-08): zapiš chybu do fronty (BEZ sítě —
    // odesílá se dávkově později). Consent-gated + redigované uvnitř;
    // bez souhlasu se NIC neodešle. Best-effort, nesmí shodit handler.
    unawaited(ErrorTelemetry.instance.recordFlutterError(details));
    FlutterError.presentError(details);
  };

  // Diagnostická telemetrie (2026-08): záchytná síť pro chyby, které projdou
  // MIMO Flutter framework i mimo naši zónu (platform channels, callbacky
  // z engine). Vracíme `false` = „nezpracováno" → dosavadní chování
  // frameworku (výpis chyby) zůstává PŘESNĚ stejné, jen se navíc zaznamená.
  try {
    WidgetsBinding.instance.platformDispatcher.onError = (error, stack) {
      debugPrint('╔══ PlatformDispatcher Error ═══════════════');
      debugPrint('║ $error');
      debugPrint('╚══════════════════════════════════════════');
      unawaited(ErrorTelemetry.instance
          .recordUncaught(error, stack, source: 'platform_dispatcher'),);
      return false;
    };
  } catch (_) {
    // Zachytávání je volitelné — případné selhání nesmí zdržet start.
  }

  // Edge-to-edge: let content draw behind system bars.
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
  SystemChrome.setSystemUIOverlayStyle(
    const SystemUiOverlayStyle(
      statusBarColor: Colors.transparent,
      systemNavigationBarColor: Colors.transparent,
      systemNavigationBarDividerColor: Colors.transparent,
    ),
  );

  // M288: Detect corrupted secure storage BEFORE any reads.
  // BadPaddingException after backup restore / OS update.
  //
  // 🔴🔴 AUD-04 (14. 9. 2026): tady stálo `storage.deleteAll()`. To ⛔ není
  // „smaž auth klíče" — trezor sdílí i šifrovací klíč databáze, přihlášení
  // k Dexcomu/LLU, prahy alarmů a spárování senzoru Libre 3. Jedna korupce
  // trezoru tedy znamenala ztrátu dat I nočních alarmů, tiše.
  // ⇒ Přesunuto do `SecureStorageRecovery`, které uklízí **stupňovaně**
  // a zapisuje trvalý příznak DŘÍV, než na cokoli sáhne. Podrobnosti
  // a pravidlo jsou v hlavičce toho souboru.
  try {
    await SecureStorageRecovery().zkontrolujAObnov();
  } catch (e) {
    debugPrint('[main] SecureStorage health check error: $e');
  }

  // DI container init — MUST succeed or app cannot run
  try {
    await configureDependencies();
    debugPrint('[main] DI configured ✅');
    // Force-update: načti verzi appky (pro X-App-Version hlavičku). Best-effort.
    await AppVersionGate.instance.loadCurrentVersion();
  } catch (e, stack) {
    debugPrint('[main] ❌ DI init FAILED: $e');
    debugPrint('[main] Stack: $stack');
    // Run minimal error app if DI fails completely
    runApp(
      MaterialApp(
        home: Scaffold(
          body: Center(
            child: Text(
              'Init error: $e',
              style: const TextStyle(color: SemanticColors.chybaStartu),
            ),
          ),
        ),
      ),
    );
    return;
  }

  // ⭐ B7 (medicínský audit 2026-10): parametry aktivního inzulinu účtu
  // z cache — PŘED prvním výpočtem IOB (dashboard, kalkulačka). Jen čtení
  // SharedPreferences, bez sítě; cache jiného účtu se nepoužije. Nikdy
  // nevyhazuje. Bez cache se počítá dnešní tabulkou a appka to říká.
  await IobParametryService.instance.nactiZCache();

  // Diagnostická telemetrie (2026-08): zjisti kontext zařízení (model telefonu,
  // verze systému, verze APK) JEDNOU a ulož do cache, ze které si ho přečte
  // i background isolát. Fire&forget — start appky to nesmí zdržet a
  // `prime()` nikdy nevyhazuje. Bez tohohle by chyby dorazily bez odpovědi na
  // „na jakém telefonu / od které verze".
  unawaited(DeviceContext.instance.prime());

  // ⏱️ Karanténa nečitelné databáze (AUD-04): úklid po 30 dnech.
  // Rozhodnutí majitele 16. 9. 2026 — ⛔ žádná obrazovka, soubor se smaže sám.
  //
  // ⚠️ Fire&forget ZÁMĚRNĚ: je to úklid místa, ⛔ ne nic, na co by se mělo
  // čekat. A `uklidPoLhute` nikdy nevyhazuje — ⛔ start appky (a tím alarmy)
  // na něm stát nesmí.
  //
  // 🔴 Smaže JEN to, u čeho **prokazatelně** uplynula lhůta. Každá nejistota
  // (nečitelné razítko, divné hodiny, nedávno zapsaný soubor) = nechat ležet.
  // Viz `KarantenaDb.vyhodnot`.
  unawaited(KarantenaDb.uklidPoLhute());

  // ⭐ M59 (V5-E Předat 2 → V5-Z1): exporty osobních dat starší než 1 h
  // (`<temp>/exports/`) se uklidí i při startu, ne až při dalším exportu.
  // Čerstvý export se nechá (sdílení ho může ještě číst). Nikdy nevyhazuje.
  unawaited(
    AccountSwitchCleanup.smazExporty(
      starsiNez: AccountSwitchCleanup.exportyLhuta,
    ),
  );

  // Background CGM service — non-critical, degrade gracefully
  try {
    await BackgroundCgmService.initialize();
    debugPrint('[main] BackgroundCgmService initialized ✅');
  } catch (e, stack) {
    debugPrint('[main] ⚠️ BackgroundCgmService init failed (non-critical): $e');
    debugPrint('[main] Stack: $stack');
    // App continues without background monitoring
  }

  // Run app inside guarded zone to catch all uncaught errors
  runZonedGuarded(
    () {
      // 🔗 VV-R1 B (29. 10. 2026): odkaz pozvánky `glucobite://register?…`
      // za běhu appky. ⭐ PŘED runApp ⇒ observer je před routerem a odkaz
      // dostane první (jiné odkazy nechá routeru). ⛔ Server se tu nemění.
      WidgetsBinding.instance.addObserver(
        PrichoziOdkazObserver((cesta) => AppRouter.router.go(cesta)),
      );
      runApp(const GlucoBiteApp());

      // Force-update: zeptej se serveru na min. podporovanou verzi. Fail-open
      // (chyba/offline neblokuje) — app.dart zobrazí blok jen když jsme pod ní.
      unawaited(AppVersionGate.instance.checkAtStartup());

      // O-03 (Codex audit 2026-07): zkus odeslat crash reporty, které dřív
      // spadly do offline fronty (bez sítě). Bez souhlasu je to no-op (fronta
      // se jen zahodí). Endpoint je bez auth → nečeká na login.
      unawaited(CrashReporter.instance.flushQueue());

      // M101: Wait for auth token before initial sync (max 15 attempts × 1s).
      Future.microtask(() async {
        for (var i = 1; i <= 15; i++) {
          await Future<void>.delayed(const Duration(seconds: 1));
          try {
            final isAuth = await getIt<AuthRepository>().isAuthenticated;
            if (isAuth) {
              debugPrint('[main] Auth ready at ${i}s — starting sync');
              // P-04: pošli OS timezone do profilu (best-effort, fire&forget —
              // uvnitř se posílá jen při změně oproti poslednímu úspěchu).
              unawaited(_syncTimezoneToProfile());
              // Locale sync (2026-07): pošli OS jazyk do profilu (best-effort,
              // fire&forget — uvnitř se posílá jen při změně oproti poslednímu
              // úspěchu). Server pak lokalizuje report/alerty dle profilu.
              unawaited(_syncLocaleToProfile());
              // ⭐ B7: parametry aktivního inzulinu ze serveru (best-effort;
              // chyba ⇒ zůstane cache / dnešní tabulka s upozorněním).
              unawaited(IobParametryService.instance.obnovKdyzTreba());
              // 📣 P3 RUN9b: vyšla nová verze serveru? Jen od VLASTNÍHO
              // serveru (za přihlášením), ⛔ appka na GitHub nechodí.
              // Fail-open, jen proužek (`NewerVersionNotice`).
              unawaited(AppVersionGate.instance
                  .checkServerRelease(getIt<ApiClient>().dio),);
              // Diagnostická telemetrie (2026-08): obnov stav souhlasu
              // `analytics_diagnostics` a teprve pak zkus odeslat frontu
              // chyb. Fire&forget — sync ani start to nesmí zdržet.
              unawaited(_refreshDiagnosticsConsentAndFlush());
              final result = await getIt<SyncService>().sync();
              debugPrint('[main] Initial sync result: $result');
              return;
            }
            debugPrint('[main] No auth token at ${i}s');
          } catch (e) {
            debugPrint('[main] ⚠️ Sync check error at ${i}s: $e');
          }
        }
        debugPrint('[main] ⚠️ Gave up waiting for auth after 15s');
      });
    },
    (Object error, StackTrace stack) {
      debugPrint('╔══ Uncaught Error ═════════════════════════');
      debugPrint('║ $error');
      debugPrint('║ ${stack.toString().split('\n').take(5).join('\n║ ')}');
      debugPrint('╚══════════════════════════════════════════');
      // O-03 (Codex audit 2026-07): odešli neodchycenou zone chybu (consent-
      // gated + sanitizováno uvnitř CrashReporter). Best-effort.
      unawaited(CrashReporter.instance.recordZoneError(error, stack));
      // Diagnostická telemetrie (2026-08): totéž do fronty chyb (odešle se
      // dávkově, jen se souhlasem `analytics_diagnostics`).
      unawaited(ErrorTelemetry.instance.recordUncaught(error, stack));
    },
  );
}
