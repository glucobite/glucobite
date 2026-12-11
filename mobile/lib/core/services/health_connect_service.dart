import 'dart:async';
import 'dart:convert';
import 'dart:math' show Random;

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:health/health.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/services/health_connect_dedup.dart';
import 'package:mobile/core/services/health_connect_foreground_sync.dart';
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';
import 'package:mobile/data/models/health_connect_data.dart';
import 'package:mobile/data/models/health_data_source.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Rodina oprávnění Health Connectu, kterou SKUTEČNĚ čteme.
///
/// ⚠️ Devět Dart typů ≠ devět oprávnění. Čtyři spánkové typy
/// (`SLEEP_ASLEEP/DEEP/REM/LIGHT`) se mapují na JEDEN `SleepSessionRecord`,
/// tedy na jedno `READ_SLEEP`. Skutečná oprávnění jsou tahle šestice — a jen
/// o nich má smysl uživateli říkat „tohle ti chybí".
///
/// `READ_EXERCISE` v manifestu ⊄ tenhle seznam schválně: v dialogu ho žádáme
/// (může se hodit), ale nic z něj nečteme ⇒ jeho absence není závada.
enum HealthPermissionGroup {
  steps('android.permission.health.READ_STEPS', 'Kroky'),
  sleep('android.permission.health.READ_SLEEP', 'Spánek'),
  heartRate('android.permission.health.READ_HEART_RATE', 'Tepová frekvence'),
  restingHeartRate(
      'android.permission.health.READ_RESTING_HEART_RATE', 'Klidový tep',),
  oxygenSaturation(
      'android.permission.health.READ_OXYGEN_SATURATION', 'Saturace kyslíkem',),
  caloriesBurned(
      'android.permission.health.READ_TOTAL_CALORIES_BURNED',
      'Spálené kalorie',);

  const HealthPermissionGroup(this.androidPermission, this.label);

  /// Přesný název runtime oprávnění, jak ho vrací PackageManager.
  final String androidPermission;

  /// Jak se ta položka jmenuje v Health Connectu (ať ji uživatel najde).
  final String label;
}

/// ⭐ TŘI STAVY, ne dva.
///
/// `unknown` = „na otázku se nepodařilo odpovědět". ⛔ NIKDY se nesmí tvářit
/// jako `denied` (to by vyrábělo falešnou výzvu „udělte oprávnění") ani jako
/// `granted` (to by zase skrylo skutečný problém).
enum HealthConnectPermissionState { granted, denied, unknown }

/// Výsledek kontroly oprávnění — včetně toho, CO konkrétně chybí.
class HealthConnectPermissionStatus {
  const HealthConnectPermissionStatus({
    required this.state,
    this.granted = const <HealthPermissionGroup>{},
    this.missing = const <HealthPermissionGroup>{},
    this.diagnostic,
  });

  /// Systém odpověděl a víme přesně, co je udělené.
  factory HealthConnectPermissionStatus.fromAndroidPermissions(
      Set<String> grantedPermissionNames,) {
    final granted = <HealthPermissionGroup>{};
    final missing = <HealthPermissionGroup>{};
    for (final g in HealthPermissionGroup.values) {
      if (grantedPermissionNames.contains(g.androidPermission)) {
        granted.add(g);
      } else {
        missing.add(g);
      }
    }
    return HealthConnectPermissionStatus(
      state: missing.isEmpty
          ? HealthConnectPermissionState.granted
          : HealthConnectPermissionState.denied,
      granted: granted,
      missing: missing,
    );
  }

  /// ❔ Nevíme. [reason] je jen pro log/diagnostiku, ⛔ ne pro výzvu k akci.
  factory HealthConnectPermissionStatus.unknown(String reason) =>
      HealthConnectPermissionStatus(
        state: HealthConnectPermissionState.unknown,
        diagnostic: reason,
      );

  /// Odpověď typu „všechno / nic" (Android ≤ 13, kde per-oprávnění dotaz nemáme).
  factory HealthConnectPermissionStatus.coarse(bool all, {String? diagnostic}) =>
      all
          ? HealthConnectPermissionStatus(
              state: HealthConnectPermissionState.granted,
              granted: HealthPermissionGroup.values.toSet(),
              diagnostic: diagnostic,
            )
          : HealthConnectPermissionStatus(
              state: HealthConnectPermissionState.denied,
              missing: HealthPermissionGroup.values.toSet(),
              diagnostic: diagnostic,
            );

  final HealthConnectPermissionState state;
  final Set<HealthPermissionGroup> granted;
  final Set<HealthPermissionGroup> missing;
  final String? diagnostic;

  bool get isGranted => state == HealthConnectPermissionState.granted;
  bool get isDenied => state == HealthConnectPermissionState.denied;
  bool get isUnknown => state == HealthConnectPermissionState.unknown;

  /// Něco udělené je, něco chybí.
  bool get isPartial => isDenied && granted.isNotEmpty;

  /// ⭐ Při ❔ i při částečném udělení se data ZKUSÍ přečíst — dotaz zadarmo
  /// neublíží a plugin typy bez oprávnění sám přeskočí.
  bool get canAttemptRead => !isDenied || granted.isNotEmpty;

  /// ⛔ Výzva „udělte oprávnění" jen tehdy, když PROKAZATELNĚ nemáme nic.
  bool get shouldAskForPermissions => isDenied && granted.isEmpty;

  /// Lidský výčet chybějících položek („Klidový tep, Spálené kalorie").
  String get missingLabels =>
      missing.map((g) => g.label).join(', ');

  /// 🩺 Hodnota pro provozní tep (`hc_permissions_granted`, B2-a 2026-09-21).
  ///
  /// ⭐ TŘI STAVY, ⛔ ne dva: `true` = všech šest uděleno · `false` = systém
  /// odpověděl a něco chybí (i částečné udělení — ten typ dat nechodí a
  /// dohled má znát příčinu) · `null` = ❔ [isUnknown] — kanál neodpověděl,
  /// pojistka po pádu HC, background isolát. ⛔ `null` NENÍ `false`: reporter
  /// klíč s `null` vůbec nepošle a dohled ukáže ❔, ⛔ ne „nemá oprávnění".
  bool? get heartbeatValue => isUnknown ? null : isGranted;

  @override
  String toString() => 'HC[$state granted=${granted.length}/'
      '${HealthPermissionGroup.values.length}'
      '${diagnostic == null ? '' : ' ($diagnostic)'}]';
}

/// Co má obrazovka o Health Connectu říct. Vyčleněno z widgetů, aby to šlo
/// otestovat bez vykreslování.
enum HealthConnectNotice {
  /// Vše v pořádku — ⛔ nic neříkat.
  none,

  /// Health Connect na zařízení není.
  notInstalled,

  /// Prokazatelně 0/6 → karta s výzvou.
  noPermission,

  /// Část udělená → tichá věta „chybí: …", ⛔ žádná velká výzva.
  partial,

  /// ❔ Nevíme → „stav se nepodařilo ověřit", ⛔ ŽÁDNÁ výzva k akci.
  unknown,
}

HealthConnectNotice healthConnectNotice({
  required bool available,
  required HealthConnectPermissionStatus status,
}) {
  if (!available) return HealthConnectNotice.notInstalled;
  if (status.isUnknown) return HealthConnectNotice.unknown;
  if (status.isGranted) return HealthConnectNotice.none;
  if (status.granted.isNotEmpty) return HealthConnectNotice.partial;
  return HealthConnectNotice.noPermission;
}

/// Výsledek pokusu o udělení oprávnění.
///
/// ⚠️ `status` se čte ZNOVU ze systému, ⛔ nedělá se závěr z toho, „že něco
/// přišlo" (to byla lež na `MainActivity.kt:168`).
class HealthConnectRequestResult {
  const HealthConnectRequestResult({
    required this.status,
    required this.changed,
    required this.dialogUnavailable,
  });

  final HealthConnectPermissionStatus status;

  /// Přibylo aspoň jedno oprávnění oproti stavu před kliknutím.
  final bool changed;

  /// Dialog se nepodařilo vyvolat (nativní cesta selhala).
  final bool dialogUnavailable;

  /// 🔁 Android už se neptá (USER_FIXED) — dialog „proběhl", ale nezměnil nic
  /// a pořád nám něco chybí. Jediná cesta ven je nastavení Health Connectu.
  bool get systemWontAskAgain =>
      !changed && !dialogUnavailable && !status.isGranted && !status.isUnknown;
}

/// Čtení typů z Health Connectu — podpis `Health.getHealthDataFromTypes`
/// (PA-P2). Produkce = tear-off pluginu; testy podstrčí vlastní
/// ([HealthConnectService.debugTypesReader]).
typedef HcTypesReader = Future<List<HealthDataPoint>> Function({
  required List<HealthDataType> types,
  required DateTime startTime,
  required DateTime endTime,
});

/// M135: Android Health Connect service.
///
/// Reads health data from Health Connect API (universal — works with
/// Garmin Connect, Samsung Health, Fitbit, Google Fit, etc.).
/// No login needed — just permissions.
///
/// Replaces GarminDirectService (M134) which was blocked by Garmin SSO.
///
/// ─── AUD8-042 (2026-08-04): DEDUPLIKACE VÍCE ZDROJŮ ────────────────────────
///
/// Health Connect je AGREGÁTOR — čte data ze VŠECH připojených aplikací naráz
/// (Garmin Connect, Samsung Health, Fitbit, Google Fit, hodinky i telefon).
/// Když měří dva zdroje totéž, přijde tatáž fyzická aktivita DVAKRÁT.
/// Původní kód všechno prostě sečetl → kroky, kalorie i spánek byly u uživatele
/// se dvěma zdroji nafouknuté (klidně 2×). Ta čísla krmí model.
///
/// Deduplikuje se podle ČASOVÉHO PŘEKRYVU, ne podle výběru „jednoho vítězného
/// zdroje". Důvod: vybrat jeden zdroj a zbytek zahodit by ztratilo legitimní
/// data — hodinky odložené přes oběd, kdy kroky měřil jen telefon. Proto:
///
///   1. zdroje se seřadí podle pokrytí (nejdéle měřící = hlavní zařízení;
///      při shodě podle počtu záznamů, pak abecedně → deterministicky),
///   2. záznam se započítá jen tou částí svého intervalu, kterou ještě
///      NEPOKRYL zdroj s vyšší prioritou.
///
/// Takže: překryv = duplicita (zahodí se), mezera = legitimní data (počítá se).
/// Okamžité vzorky (tep, SpO2) se dedupují na přesný časový bod + typ metriky
/// — dvě různá měření ve stejný okamžik jsou jeden jev, ne dva; a server má na
/// tepu unique klíč (user_id, timestamp), takže by ten druhý stejně zahodil.
///
/// Zůstává otevřené (vědomě): per-metriku se neukládá, KTERÝ zdroj nakonec
/// vyhrál — ``dataSources`` dál nese seznam VŠECH nalezených zdrojů. Provenance
/// po jednotlivých metrikách by chtěla nové sloupce na serveru (migrace).
class HealthConnectService {
  static const String _cacheKey = 'health_connect_cache';
  static const String _cacheTimeKey = 'health_connect_cache_time';
  static const int _cacheTtlMinutes = 30;

  // ─── Pojistka: pád Health Connectu nesmí vzít s sebou alarmy ─────────────
  //
  // ⭐ 2026-09-09: PŘÍČINA ODSTRANĚNA U ZDROJE — `health` se od teď bere z
  // VENDOROVANÉHO FORKU `mobile/third_party/health/` (pubspec
  // `dependency_overrides`), kde těla `scope.launch` MAJÍ try/catch a scope má
  // CoroutineExceptionHandler. Dart teď místo pádu dostane
  // `PlatformException(HEALTH_CONNECT_NATIVE, …)`. Tři vrstvy níž ZŮSTÁVAJÍ
  // (obrana do hloubky; fork může někdo omylem zrušit — hlídá brána G6
  // v build-apk.ps1). Detail: third_party/health/README-GLUCOBITE-FORK.md.
  //
  // Původní stav (upstream `health` 13.3.1, platí pro pub.dev verzi dodnes):
  // balíček volá Health Connect z Kotlinu v `scope.launch { … }` BEZ
  // try/catch (`HealthDataOperations.kt:57–64`; upstream PR #508 je pořád
  // otevřený, 13.3.2 tenhle soubor nemění). Nativní výjimka tam neskončí jako
  // chyba — SHODÍ CELÝ PROCES. A ve stejném procesu běží monitorovací služba,
  // na které visí hypo alarm (manifest: `BackgroundService` bez `android:process`).
  //
  // ⛔ Dart `try/catch` pád procesu NEZACHYTÍ — výjimka vzniká v Kotlinu mimo
  // naše volání kanálu. Nejde to „ošetřit"; jde jenom snížit pravděpodobnost,
  // že se do toho kódu vůbec vstoupí. Tři vrstvy:
  //
  //   1. ⭐ KONTROLA OPRÁVNĚNÍ UŽ PŘES PLUGIN NEJDE. Na Androidu 14+ ji dělá
  //      náš vlastní kanál (`MainActivity.getGrantedPermissions`), celý
  //      v try/catch, a jen se ptá PackageManageru. Tím mizí přesně ta cesta,
  //      na které jsou hlášené pády (issues #72 „App crash on hasPermissions",
  //      #149). Na Androidu ≤ 13 alternativa není → plugin, ale už za pojistkou.
  //   2. ⭐ HC SE NIKDY NEVOLÁ MIMO UI ISOLATE. Nativní kanál je registrovaný
  //      jen v `MainActivity.configureFlutterEngine`, takže z monitorovacího
  //      isolate vyhodí `MissingPluginException` — a my se pak ani nedotkneme
  //      pluginu (`_uiIsolateReachable`). Dnes odtamtud HC nikdo nevolá; tohle
  //      hlídá, aby to platilo i po budoucí úpravě.
  //   3. ⭐ GUARD PO PÁDU. Před vstupem do HC se zapíše značka „jsem uvnitř"
  //      a po návratu se maže. Když ji při dalším spuštění najdeme, předchozí
  //      volání se nikdy nevrátilo (proces zemřel uvnitř). Dvakrát po sobě ⇒
  //      HC se na 6 hodin nevolá vůbec a stav je „nevíme".
  //
  // ⚠️ ČTENÍ DAT přes plugin zbývá — alternativu nemáme (parsing i dedup visí
  // na `HealthDataPoint`). Riziko je menší (čtecí cesta v pluginu try/catch MÁ,
  // `HealthDataReader.getData`; od PA-P2 vrací při chybě `PlatformException`,
  // ⛔ ne prázdný seznam — viz `_readGroup`), ⛔ ale není nulové. Úplně by ho
  // odstranil až přepis čtení do vlastního Kotlinu nad `androidx.health.connect`.
  static const String _guardInflightKey = 'hc_guard_inflight_since';
  static const String _guardStrikesKey = 'hc_guard_strikes';
  static const String _guardBreakerKey = 'hc_guard_breaker_until';

  // ─── M08 (audit 2026-09-23, V4-E): SOUBĚH ≠ PÁD ──────────────────────────
  //
  // Značka „jsem uvnitř HC" byla jedna globální hodnota bez identity. Tři
  // zdravá volání, která se v UI isolate překryla (dashboard čte data,
  // foreground sync dohání včerejšek, karta kontroluje oprávnění), si ji
  // navzájem našla ⇒ dva „strike" ⇒ pojistka zavřela Health Connect na 6 h,
  // přestože nic nespadlo.
  //
  // ⭐ Nově nese značka TOKEN tohohle běhu isolate (vzniká při startu, žije
  // jen v paměti). Značka se STEJNÝM tokenem = souběh uvnitř téhož běhu,
  // ⛔ ne pád. Značka s JINÝM (nebo žádným — stará verze appky) tokenem =
  // předchozí běh zemřel uvnitř HC ⇒ strike jako dřív.
  // Počítadlo běžících volání drží značku, dokud nedoběhne POSLEDNÍ z nich.
  // ⚠️ Obě hodnoty jsou `static` ⇒ sdílí je i instance, které si vyrábí
  // dashboard (každá instance vidí tentýž běh isolate).
  static const String _guardInflightTokenKey = 'hc_guard_inflight_token';
  static String _guardProcessToken = _newGuardToken();
  static int _guardActiveCalls = 0;

  static String _newGuardToken() =>
      '${DateTime.now().microsecondsSinceEpoch}-'
      '${Random().nextInt(1 << 32)}';

  /// Test: „appka se spustila znovu" — nový token běhu, žádné běžící volání.
  @visibleForTesting
  static void debugResetGuardProcess() {
    _guardProcessToken = _newGuardToken();
    _guardActiveCalls = 0;
  }

  /// Kolik nedokončených volání po sobě znamená „Health Connect nás shazuje".
  /// Jedno samo o sobě může být i obyčejné zabití appky uživatelem.
  static const int _guardStrikeLimit = 2;
  static const Duration _guardCooldown = Duration(hours: 6);

  @visibleForTesting
  static DateTime Function() clock = DateTime.now;

  /// Test (PA-P2): místo pluginu čte tahle funkce (a `configure()` se
  /// přeskočí). `null` = produkce, čte se přes balíček `health`.
  @visibleForTesting
  static HcTypesReader? debugTypesReader;

  /// `null` = ještě nezjištěno. Cachuje se, aby se kanál nezkoušel pořád dokola.
  bool? _uiIsolateReachable;

  /// Projde jen tehdy, když jsme v isolate, kde žije `MainActivity` (UI).
  Future<bool> _isUiIsolate() async {
    final cached = _uiIsolateReachable;
    if (cached != null) return cached;
    try {
      await _nativeChannel.invokeMethod<bool>('isAvailable');
      _uiIsolateReachable = true;
    } on MissingPluginException {
      // Kanál v tomhle isolate neexistuje → Health Connect je odsud tabu.
      debugPrint('[HC] nativní kanál není v tomto isolate — HC se nevolá');
      _uiIsolateReachable = false;
    } catch (_) {
      // Kanál existuje, jen volání selhalo — to je jiná otázka.
      _uiIsolateReachable = true;
    }
    return _uiIsolateReachable!;
  }

  /// Spustí [body] jen tehdy, když je bezpečné do Health Connectu vstoupit.
  /// Jinak vrátí [blocked] s důvodem. ⛔ Nikdy nevyhazuje.
  Future<T> _guarded<T>({
    required String op,
    required Future<T> Function() body,
    required T Function(String reason) blocked,
  }) async {
    if (!await _isUiIsolate()) {
      return blocked('Health Connect se z tohoto isolate nevolá');
    }

    SharedPreferences prefs;
    try {
      prefs = await SharedPreferences.getInstance();
    } catch (e) {
      // ⭐ Bez pojistky do HC nelezeme. Stabilita > doplňkový zdroj dat.
      return blocked('pojistka nedostupná ($e)');
    }

    final nowMs = clock().millisecondsSinceEpoch;
    final breakerUntil = prefs.getInt(_guardBreakerKey) ?? 0;
    if (breakerUntil > nowMs) {
      debugPrint('[HC] $op přeskočeno — pojistka po pádu HC drží do '
          '${DateTime.fromMillisecondsSinceEpoch(breakerUntil)}');
      return blocked('po pádu Health Connectu se dočasně nezkouší znovu');
    }

    final inflight = prefs.getInt(_guardInflightKey);
    final inflightToken = prefs.getString(_guardInflightTokenKey);
    // ⭐ M08: značka z TOHOTO běhu = jiné volání právě běží (souběh), ⛔ pád
    // to není. Pád je jen značka z JINÉHO běhu (nebo bez tokenu = z verze
    // appky před M08).
    if (inflight != null && inflightToken != _guardProcessToken) {
      // Předchozí volání se nikdy nevrátilo ⇒ proces zemřel uvnitř HC.
      final strikes = (prefs.getInt(_guardStrikesKey) ?? 0) + 1;
      // ⚠️ Oba klíče se mažou BEZ await mezi nimi — souběžné volání se tak
      // nemůže vklínit mezi ně a nechat po sobě značku bez tokenu.
      await Future.wait<bool>([
        prefs.remove(_guardInflightKey),
        prefs.remove(_guardInflightTokenKey),
      ]);
      debugPrint('[HC] nedokončené volání z minula (strike $strikes)');
      if (strikes >= _guardStrikeLimit) {
        await prefs.setInt(
            _guardBreakerKey, nowMs + _guardCooldown.inMilliseconds,);
        await prefs.setInt(_guardStrikesKey, 0);
        return blocked('Health Connect opakovaně shodil appku');
      }
      await prefs.setInt(_guardStrikesKey, strikes);
    }

    _guardActiveCalls++;
    try {
      await Future.wait<bool>([
        prefs.setInt(_guardInflightKey, nowMs),
        prefs.setString(_guardInflightTokenKey, _guardProcessToken),
      ]);
      final result = await body();
      await prefs.setInt(_guardStrikesKey, 0);
      return result;
    } finally {
      _guardActiveCalls--;
      // ⭐ Značku maže až POSLEDNÍ doběhnuvší volání — kdyby ji smazalo první,
      // pád uprostřed druhého by po restartu nikdo nepoznal.
      if (_guardActiveCalls <= 0) {
        _guardActiveCalls = 0;
        await Future.wait<bool>([
          prefs.remove(_guardInflightKey),
          prefs.remove(_guardInflightTokenKey),
        ]);
      }
    }
  }

  /// Native MethodChannel for Health Connect permissions.
  /// Uses Kotlin ActivityResultLauncher for proper system dialog.
  static const _nativeChannel = MethodChannel(
      'com.glucobite.mobile/health_connect',);

  static const _storage = FlutterSecureStorage();

  /// Data types we want to read.
  static const List<HealthDataType> _types = [
    HealthDataType.STEPS,
    HealthDataType.SLEEP_ASLEEP,
    HealthDataType.SLEEP_DEEP,
    HealthDataType.SLEEP_REM,
    HealthDataType.SLEEP_LIGHT,
    HealthDataType.HEART_RATE,
    HealthDataType.RESTING_HEART_RATE,
    HealthDataType.BLOOD_OXYGEN,
    HealthDataType.TOTAL_CALORIES_BURNED,
  ];

  /// Check if Health Connect is available on this device.
  Future<bool> isAvailable() async {
    // Náš kanál — celý v try/catch na Kotlin straně, nemůže shodit proces.
    try {
      final result = await _nativeChannel.invokeMethod<bool>('isAvailable');
      debugPrint('[HC] Native isAvailable: $result');
      if (result != null) return result;
    } on MissingPluginException {
      // Nejsme v UI isolate → Health Connect je odsud tabu (viz _isUiIsolate).
      _uiIsolateReachable = false;
      return false;
    } catch (e) {
      debugPrint('[HC] Native isAvailable error: $e');
    }
    // Fallback do pluginu jen za pojistkou (viz komentář u _guarded).
    return _guarded<bool>(
      op: 'isAvailable',
      blocked: (_) => false,
      body: () async {
        try {
          final health = Health();
          await health.configure();
          final status = await health.getHealthConnectSdkStatus();
          debugPrint('[HC] Plugin SDK status: $status');
          return status == HealthConnectSdkStatus.sdkAvailable;
        } catch (e) {
          debugPrint('[HC] isAvailable error: $e');
          return false;
        }
      },
    );
  }

  /// Vyvolá systémový dialog Health Connectu a pak **znovu přečte skutečný
  /// stav**.
  ///
  /// ⭐ Proč se nevěří výsledku dialogu: Android dialog VŮBEC neotevře, pokud
  /// je kterékoli žádané oprávnění „dvakrát odmítnuto" (USER_FIXED) — a přesto
  /// vrátí množinu už dřív udělených oprávnění. Původní `granted.isNotEmpty()`
  /// z toho dělalo „Oprávnění uděleno ✅", takže appka hlásila úspěch pokaždé,
  /// i když se nic nestalo, a při dalším otevření zase „Oprávnění potřeba".
  ///
  /// ⛔ Fallback na `health.requestAuthorization` je ZÁMĚRNĚ pryč: plugin má
  /// tutéž chybu („aspoň jedno = úspěch", `HealthPlugin.kt:284–296`), spouštěl
  /// druhý dialog po každém neúplném udělení a je to nechráněná nativní cesta
  /// (viz pojistka výš). Když se dialog nepodaří vyvolat, posíláme uživatele
  /// do nastavení Health Connectu — což je i oficiální doporučení Googlu.
  Future<HealthConnectRequestResult> requestPermissions() async {
    final before = await checkPermissions();

    var dialogUnavailable = false;
    try {
      debugPrint('[HC] Requesting via native channel...');
      final raw = await _nativeChannel
          .invokeMethod<List<Object?>>('requestPermissions')
          // Aktivita se může mezitím zrecyklovat a odpověď už nikdy nepřijde —
          // uživatel pak zíral na věčný spinner. Timeout = „nevíme", ne chyba.
          .timeout(const Duration(minutes: 3), onTimeout: () => null);
      if (raw == null) {
        dialogUnavailable = true;
        debugPrint('[HC] dialog nedoručil odpověď (timeout)');
      } else {
        debugPrint('[HC] dialog vrátil ${raw.length} udělených oprávnění');
      }
    } on MissingPluginException {
      _uiIsolateReachable = false;
      dialogUnavailable = true;
    } catch (e) {
      debugPrint('[HC] Native channel error: $e');
      dialogUnavailable = true;
    }

    // ⭐ Pravda se čte znovu ze systému, ne z výsledku dialogu.
    final after = await checkPermissions();
    final changed = after.granted.length > before.granted.length;
    debugPrint('[HC] request: $before → $after (změna: $changed)');

    return HealthConnectRequestResult(
      status: after,
      changed: changed,
      dialogUnavailable: dialogUnavailable,
    );
  }

  /// Open Health Connect system settings directly.
  /// User can manually grant permissions there.
  Future<void> openSettings() async {
    try {
      // Try Android intent to open Health Connect settings
      final uri = Uri.parse(
          'intent:#Intent;action=android.health.connect.action.HEALTH_HOME_SETTINGS;end',);
      if (await canLaunchUrl(uri)) {
        await launchUrl(uri);
        debugPrint('[HC] Opened Health Connect settings via intent');
      } else {
        // Fallback: open HC app directly
        final appUri = Uri.parse(
            'https://play.google.com/store/apps/details?id=com.google.android.apps.healthdata',);
        await launchUrl(appUri, mode: LaunchMode.externalApplication);
        debugPrint('[HC] Opened Health Connect Play Store page');
      }
    } catch (e) {
      debugPrint('[HC] openSettings error: $e');
    }
  }

  /// ⭐ Kontrola oprávnění se třemi stavy a výčtem toho, CO chybí.
  ///
  /// Původní verze vracela `bool` a **jakoukoli chybu vydávala za „oprávnění
  /// nemáme"** (`catch → false`, `result ?? false`). Protože se ptáme hned při
  /// startu appky (dashboard), stačila jediná přechodná chyba (plugin ještě
  /// nezaregistrovaný, `configure()` si sahá pro `device_info`) a uživatel
  /// dostal výzvu „udělte znovu oprávnění", přestože měl v Health Connectu
  /// zaškrtnuté všechno.
  ///
  /// Nově: Android 14+ → náš nativní kanál, per-oprávnění, deterministicky.
  /// Cokoli jiného než odpověď systému ⇒ ❔ `unknown`, ⛔ nikdy `denied`.
  ///
  /// 🩺 2026-09-21 (B2-a): výsledek se navíc uloží do mostu pro provozní tep
  /// (`mh_hc_permissions_granted`, viz
  /// [MonitorHeartbeatReporter.cacheHealthConnectState]). Tohle je JEDINÉ
  /// místo, které stav zjišťuje — stejný vzor jako `AlarmDndService.refresh`
  /// → `cacheDndState`. Background isolát HC kanál nemá, čte jen ten klíč.
  /// Zápis je best-effort: když selže, výsledek kontroly se vrátí stejně.
  Future<HealthConnectPermissionStatus> checkPermissions() async {
    final status = await _checkPermissionsUncached();
    try {
      final prefs = await SharedPreferences.getInstance();
      await MonitorHeartbeatReporter.cacheHealthConnectState(
        prefs,
        granted: status.heartbeatValue,
      );
    } catch (e) {
      debugPrint('[HC] most pro tep se nezapsal: $e');
    }
    return status;
  }

  Future<HealthConnectPermissionStatus> _checkPermissionsUncached() {
    return _guarded<HealthConnectPermissionStatus>(
      op: 'checkPermissions',
      blocked: HealthConnectPermissionStatus.unknown,
      body: _readPermissionStatusUnguarded,
    );
  }

  /// Samotný dotaz na oprávnění — ⚠️ BEZ pojistky, volat jen zevnitř
  /// [_guarded] (z [_checkPermissionsUncached] nebo z [_fetchDayUnguarded]).
  /// ⛔ Nikdy nevyhazuje; cokoli jiného než odpověď systému ⇒ ❔ `unknown`.
  Future<HealthConnectPermissionStatus> _readPermissionStatusUnguarded() async {
    // 1) Android 14+: PackageManager přes náš kanál. Bez pluginu, bez IPC.
    try {
      final raw = await _nativeChannel
          .invokeMethod<List<Object?>>('getGrantedPermissions');
      if (raw != null) {
        final status = HealthConnectPermissionStatus.fromAndroidPermissions(
            raw.whereType<String>().toSet(),);
        debugPrint('[HC] checkPermissions (nativně): $status');
        return status;
      }
      return HealthConnectPermissionStatus.unknown(
          'nativní kontrola vrátila prázdno',);
    } on MissingPluginException {
      _uiIsolateReachable = false;
      return HealthConnectPermissionStatus.unknown(
          'kanál není v tomto isolate',);
    } on PlatformException catch (e) {
      if (e.code != 'HC_UNSUPPORTED_SDK') {
        // ⭐ Chyba dotazu NENÍ odmítnuté oprávnění.
        debugPrint('[HC] nativní kontrola selhala: ${e.code} ${e.message}');
        return HealthConnectPermissionStatus.unknown(
            'nativní kontrola selhala (${e.code})',);
      }
      // Android ≤ 13 — per-oprávnění dotaz neexistuje, jede se pluginem.
    } catch (e) {
      return HealthConnectPermissionStatus.unknown('kontrola selhala: $e');
    }

    // 2) Android ≤ 13: jediná cesta je plugin. Odpověď je „všechno/nic“.
    try {
      final health = Health();
      await health.configure();
      final all = await health.hasPermissions(_types);
      if (all == null) {
        return HealthConnectPermissionStatus.unknown(
            'plugin neurčil stav',);
      }
      return HealthConnectPermissionStatus.coarse(
        all,
        diagnostic: 'Android ≤ 13 — neumíme říct, které konkrétně',
      );
    } catch (e) {
      debugPrint('[HC] hasPermissions error: $e');
      return HealthConnectPermissionStatus.unknown('plugin selhal: $e');
    }
  }

  /// ⚠️ Smí se z Health Connectu ZKUSIT číst?
  ///
  /// ⛔ NENÍ to „máme oprávnění" — při ❔ „nevíme" vrací `true` schválně:
  /// dotaz na data zadarmo neublíží (plugin typy bez oprávnění sám přeskočí)
  /// a je lepší přinést data než na základě nejistoty mlčet. Pro rozhodování
  /// o tom, co ukázat uživateli, se používá [checkPermissions].
  Future<bool> hasPermissions() async =>
      (await checkPermissions()).canAttemptRead;

  /// M138a: Fetch today's health data with correct time ranges per type.
  ///
  /// ⚠️ Tohle je JEDINÉ místo, kde se pořád vstupuje do nativní části balíčku
  /// `health` — proto jde přes pojistku (viz komentář u `_guarded`). Když je
  /// pojistka zavřená, vrátí se poslední známá data z cache, ⛔ do Health
  /// Connectu se nesahá.
  Future<HealthConnectData?> fetchTodayData() async {
    final fresh = await _guarded<HealthConnectData?>(
      op: 'fetchTodayData',
      blocked: (reason) {
        debugPrint('[HC] fetchTodayData přeskočeno: $reason');
        return null;
      },
      body: () => _fetchDayUnguarded(_startOfToday(), isToday: true),
    );
    return fresh ?? await getCachedData();
  }

  /// Začátek DNEŠNÍHO dne v lokální zóně. Přes [clock], ať jde testovat.
  DateTime _startOfToday() {
    final now = clock();
    return DateTime(now.year, now.month, now.day);
  }

  /// ⭐ Načte JEDEN KONKRÉTNÍ (už uzavřený) DEN — 00:00 až 24:00 lokálně.
  ///
  /// PROČ to existuje (2026-09-07): [fetchTodayData] umí VÝHRADNĚ dnešek, takže
  /// den, kdy uživatel appku neotevřel, na server nikdy nedorazil a v datech
  /// zůstala díra. Doplňování mezer potřebuje umět říct „a teď mi dej pátek".
  ///
  /// ⛔ CACHE SE TÝKÁ VÝHRADNĚ DNEŠKA. U minulého dne se ani nečte (vrátila by
  /// dnešek jako včerejšek), ani nezapisuje (přepsala by dnešek starým dnem).
  /// Když se den načíst nepodaří, vrací `null` — ⛔ NIKDY náhradní data.
  ///
  /// Datum v budoucnosti nebo dnešek → chová se jako [fetchTodayData].
  Future<HealthConnectData?> fetchDayData(DateTime day) async {
    final dayStart = DateTime(day.year, day.month, day.day);
    if (!dayStart.isBefore(_startOfToday())) return fetchTodayData();
    return _guarded<HealthConnectData?>(
      op: 'fetchDayData',
      blocked: (reason) {
        debugPrint('[HC] fetchDayData($dayStart) přeskočeno: $reason');
        return null;
      },
      body: () => _fetchDayUnguarded(dayStart, isToday: false),
    );
  }

  /// [dayStart] = půlnoc požadovaného dne v lokální zóně.
  /// [isToday] rozhoduje o dvou věcech, a jen o nich: kde okno končí (teď vs.
  /// půlnoc) a jestli se sahá na cache.
  Future<HealthConnectData?> _fetchDayUnguarded(
    DateTime dayStart, {
    required bool isToday,
  }) async {
    try {
      final HcTypesReader read;
      final testReader = debugTypesReader;
      if (testReader != null) {
        read = testReader;
      } else {
        final health = Health();
        await health.configure();
        read = health.getHealthDataFromTypes;
      }

      final startOfDay = dayStart;
      // U dneška končíme TEĎ (data dál neexistují), u uzavřeného dne o půlnoci.
      // ⚠️ Kalendářní `DateTime(...)`, ⛔ ne `+24 h` — kvůli letnímu času.
      final now = isToday
          ? clock()
          : DateTime(dayStart.year, dayStart.month, dayStart.day + 1);
      // Sleep window: předchozí den 18:00 → tento den 14:00
      final sleepStart =
          DateTime(dayStart.year, dayStart.month, dayStart.day - 1, 18);
      final sleepEnd = DateTime(dayStart.year, dayStart.month, dayStart.day, 14);

      debugPrint('[HC] Fetching data — steps/hr/spo2/cal: $startOfDay→$now, '
          'sleep: $sleepStart→$sleepEnd');

      // Fetch each type group with correct time range.
      //
      // ⭐ PA-P2 (27. 9. 2026): SELHÁNÍ ČTENÍ ≠ PRÁZDNÁ DATA. Každá skupina
      // se čte ZVLÁŠŤ a její selhání (fork vrací `PlatformException`, ⛔ ne
      // prázdný seznam) se zapíše do [failed] — hodnoty té skupiny zůstanou
      // `null` (neznámo), ostatní skupiny dne platí. Klidový tep je od tepu
      // oddělený, ať jeho selhání nevezme s sebou řadu tepu (počet nativních
      // volání je stejný — plugin volá nativní čtení po jednom typu).
      final failed = <HcReadGroup>{};
      final stepsRaw = await _readGroup(
        read, HcReadGroup.steps, failed,
        from: startOfDay, to: now,
        types: const [HealthDataType.STEPS],
      );
      final sleepRaw = await _readGroup(
        read, HcReadGroup.sleep, failed,
        from: sleepStart, to: sleepEnd,
        types: const [
          HealthDataType.SLEEP_ASLEEP, HealthDataType.SLEEP_DEEP,
          HealthDataType.SLEEP_REM, HealthDataType.SLEEP_LIGHT,
        ],
      );
      final heartRateRaw = await _readGroup(
        read, HcReadGroup.heartRate, failed,
        from: startOfDay, to: now,
        types: const [HealthDataType.HEART_RATE],
      );
      final restingRaw = await _readGroup(
        read, HcReadGroup.restingHeartRate, failed,
        from: startOfDay, to: now,
        types: const [HealthDataType.RESTING_HEART_RATE],
      );
      final hrRaw = <HealthDataPoint>[...heartRateRaw, ...restingRaw];
      final spo2Raw = await _readGroup(
        read, HcReadGroup.spo2, failed,
        from: startOfDay, to: now,
        types: const [HealthDataType.BLOOD_OXYGEN],
      );
      final calRaw = await _readGroup(
        read, HcReadGroup.calories, failed,
        from: startOfDay, to: now,
        types: const [HealthDataType.TOTAL_CALORIES_BURNED],
      );

      // Selhalo úplně všechno ⇒ den se nepřečetl vůbec — stejně jako dřív
      // při výjimce: minulý den `null` (doplňování se zastaví), dnešek cache.
      if (failed.length == HcReadGroup.values.length) {
        debugPrint('[HC] fetch ($dayStart): selhalo čtení všech skupin');
        return isToday ? await getCachedData() : null;
      }

      // Dedup each group — plugin umí zahodit jen BITOVĚ shodné záznamy
      // (stejný typ, čas, hodnota I zdroj). Tatáž aktivita ze dvou aplikací
      // tímhle NEPROJDE — na to je až AUD8-042 dedup níž.
      final dedup = Health();
      final steps = dedup.removeDuplicates(stepsRaw);
      final sleep = dedup.removeDuplicates(sleepRaw);
      final spo2 = _dedupInstantPoints(dedup.removeDuplicates(spo2Raw));
      final cal = dedup.removeDuplicates(calRaw);

      // AUD8-042: tep je okamžitý vzorek → dedup na (typ, přesný čas). Musí se
      // to stát TEĎ, ještě před stavbou timeline: server má na tepu unique klíč
      // (user_id, timestamp), takže duplicitní bod by stejně zahodil — jen by
      // o tom nikdo nevěděl a průměr HR by byl vychýlený k častějšímu zdroji.
      final hr = _dedupInstantPoints(dedup.removeDuplicates(hrRaw));

      debugPrint('[HC] Records: steps=${steps.length} sleep=${sleep.length} '
          'hr=${hr.length} (raw ${hrRaw.length}) spo2=${spo2.length} '
          'cal=${cal.length}');

      // M139: Build HR timeline from deduplicated points
      final hrTimeline = hr
          .where((p) => p.type == HealthDataType.HEART_RATE)
          .map((p) => HRDataPoint(
                timestamp: p.dateFrom,
                heartRate:
                    (p.value as NumericHealthValue).numericValue.toInt(),
                source: p.sourceName,
              ),)
          .toList()
        ..sort((a, b) => a.timestamp.compareTo(b.timestamp));
      debugPrint('[HC] HR timeline: ${hrTimeline.length} points');

      // M145b: Load data source preferences for filtering
      final prefs = await SharedPreferences.getInstance();

      // ⭐ M13 (V4-E): „0 kroků" smí odejít jen tehdy, když READ_STEPS
      // PROKAZATELNĚ máme. Plugin typ bez oprávnění tiše vrátí prázdný seznam
      // (HealthDataReader.kt, `authorizedTypeMap`) — a s tepem jako „svědkem"
      // z toho dřív byla naměřená nula, která na serveru přepsala Garmin.
      // Jsme uvnitř pojistky (volá nás jen `_guarded`) ⇒ bez druhé pojistky.
      final stepsPermission = await _readPermissionStatusUnguarded();
      final stepsReadGranted =
          stepsPermission.granted.contains(HealthPermissionGroup.steps);

      final data = parseData(
        steps: steps, sleep: sleep, hr: hr, spo2: spo2, cal: cal,
        date: startOfDay, hrTimeline: hrTimeline, prefs: prefs,
        stepsReadGranted: stepsReadGranted,
        readFailed: failed,
      );
      // ⛔ Cache = VÝHRADNĚ dnešek (viz fetchDayData).
      if (isToday) await _saveCache(data);
      return data;
    } catch (e) {
      debugPrint('[HC] fetch ($dayStart) error: $e');
      // U minulého dne ⛔ NEVRACET cache — to je dnešek a volající by ho uložil
      // pod cizí datum.
      return isToday ? await getCachedData() : null;
    }
  }

  /// ⭐ PA-P2: přečte JEDNU skupinu typů. Selhání (výjimka z nativní vrstvy,
  /// typicky `PlatformException(HEALTH_CONNECT_NATIVE)`) ⇒ skupina do
  /// [failed] a prázdný seznam, ⛔ ale ten prázdný seznam NENÍ „nic nebylo" —
  /// `parseData` podle [failed] nechá hodnoty `null` (neznámo), ⛔ nikdy 0.
  /// ⛔ Nikdy nevyhazuje.
  Future<List<HealthDataPoint>> _readGroup(
    HcTypesReader read,
    HcReadGroup group,
    Set<HcReadGroup> failed, {
    required DateTime from,
    required DateTime to,
    required List<HealthDataType> types,
  }) async {
    try {
      return await read(types: types, startTime: from, endTime: to);
    } catch (e) {
      debugPrint('[HC] čtení ${group.name} selhalo ⇒ neznámo, ⛔ ne 0: $e');
      failed.add(group);
      return const <HealthDataPoint>[];
    }
  }

  /// M138a+M145b: Parse fetched data with correct sleep logic + source filtering.
  ///
  /// ⚠️ 18. 9. 2026 ZVEŘEJNĚNO POUZE KVŮLI TESTŮM (`@visibleForTesting`).
  /// Produkční kód ji volá z jediného místa — `_fetchDayUnguarded` výš. Bez
  /// toho se ⭐ „nula kroků je naměřená hodnota" nedá ověřit jinak než živým
  /// Health Connectem na telefonu, a přesně proto ta větev vyšla v 1.9.0+15
  /// ⛔ bez jediného testu. Chování metody se ⛔ NEMĚNÍ.
  @visibleForTesting
  HealthConnectData parseData({
    required List<HealthDataPoint> steps,
    required List<HealthDataPoint> sleep,
    required List<HealthDataPoint> hr,
    required List<HealthDataPoint> spo2,
    required List<HealthDataPoint> cal,
    required DateTime date,
    List<HRDataPoint> hrTimeline = const [],
    SharedPreferences? prefs,
    // ⚠️ Výchozí `true` jen kvůli starším testům „nuly kroků" (volají parser
    // bez oprávnění). Produkce (`_fetchDayUnguarded`) ho předává VŽDY
    // výslovně podle skutečného stavu READ_STEPS.
    bool stepsReadGranted = true,
    // ⭐ PA-P2: skupiny, jejichž čtení SELHALO (ne „nic nebylo"). Výsledek
    // je nese dál (`hcReadFailures`), foreground sync podle nich drží marker.
    Set<HcReadGroup> readFailed = const <HcReadGroup>{},
  }) {
    final sources = <String>{};
    void addSources(List<HealthDataPoint> pts) {
      for (final p in pts) {
        if (p.sourceName.isNotEmpty) sources.add(p.sourceName);
      }
    }
    addSources(steps);
    addSources(sleep);
    addSources(hr);

    // ─── Steps: SUM today (M145b: skip if Garmin CIQ preferred) ───
    // AUD8-042: NE prostý součet přes všechny zdroje — sečte se jen ta část
    // každého záznamu, kterou nepokryl zdroj s vyšší prioritou.
    final stepsSource = HealthDataSource.fromKey(
        prefs?.getString(HealthDataSourceKeys.steps),);
    int totalSteps = 0;
    // ⭐⛔ NULA KROKŮ JE NAMĚŘENÁ HODNOTA, ⛔ NE CHYBĚJÍCÍ ÚDAJ (18. 9. 2026)
    //
    // Do téhle opravy se dole vracelo `totalSteps > 0 ? totalSteps : null`,
    // takže nula ⛔ NIKDY NEOPUSTILA TELEFON. Den v posteli (chřipka,
    // hospitalizace) — klinicky nejzajímavější den v období — se na server
    // nedostal vůbec a v lékařské sestavě pak prostě chyběl.
    //
    // ⚠️ PROČ TO NENÍ JEN `totalSteps` BEZ PODMÍNKY. Nula tu vzniká ze DVOU
    // úplně různých důvodů a splést je = poslat na server lež:
    //   a) uživatel má pro kroky preferovaný Garmin CIQ ⇒ Health Connect se
    //      vůbec NEČETL. ⛔ To není měření, to je „neptali jsme se" → null
    //      (a backendový COALESCE upsert pak nepřemaže, co už uložil Garmin).
    //   b) HC se četl a nic nenašel ⇒ taky neznalost, ne nehybnost.
    //
    // ⭐ SVĚDEK — stejná úvaha jako `_ZERO_WITNESS` na serveru: nula je
    // měření jen tehdy, když ten den Health Connect vůbec nějaká data MĚL.
    // Svědčí jakýkoli záznam dne: krokové záznamy (mohou po deduplikaci
    // překryvů dát 0) nebo tepové vzorky (⇒ zařízení bylo nasazené).
    // ⚠️ Svědek musí být ze STEJNÉHO zdroje — proto jen HC záznamy,
    // ⛔ nikdy ne „Garmin ten den něco poslal".
    // ⭐ M13 (V4-E): a svědek platí jen při PROKÁZANÉM oprávnění ke krokům.
    // Bez READ_STEPS vrátí plugin kroky prázdné vždycky — tep pak nedokazuje
    // nehybnost, jen to, že kroky číst nesmíme ⇒ `null` („nevíme").
    // ⭐ PA-P2: a hlavně jen tehdy, když se kroky PŘEČETLY. Selhané čtení
    // kroků (výjimka v HC) s tepem, který prošel, dřív dalo „0 kroků" jako
    // měření — teď `null` bez ohledu na svědka.
    final stepsReadFailedNow = readFailed.contains(HcReadGroup.steps);
    final bool hcStepsMeasured = stepsSource != HealthDataSource.garminCiq &&
        stepsReadGranted &&
        !stepsReadFailedNow &&
        (steps.isNotEmpty || hr.isNotEmpty || hrTimeline.isNotEmpty);
    if (stepsSource != HealthDataSource.garminCiq) {
      totalSteps = _sumWithoutOverlap(steps);
      debugPrint('[HC] Steps: HC → $totalSteps '
          '(${steps.length} záznamů, ${_sourceNames(steps).length} zdrojů, '
          'nula je měření: $hcStepsMeasured)');
    } else {
      debugPrint('[HC] Steps: Garmin CIQ preferred → skip HC');
    }

    // ─── Sleep ───
    //
    // ⭐ INT14 (audit 2026-09-23, V4-E): CELKOVÝ SPÁNEK = SJEDNOCENÍ VŠECH
    // spánkových intervalů (obecný spánek SLEEP_ASLEEP + fáze LIGHT/DEEP/REM),
    // ⛔ NE délka nejdelšího SLEEP_ASLEEP.
    //
    // Proč: fork `health` vrací SLEEP_ASLEEP jen z fází typu 2 („spí, fáze
    // neznámá"), ⛔ ne celou relaci (tu dává jen SLEEP_SESSION, kterou se
    // neptáme). Zdroj, který zapíše 23:00–23:30 jako obecný spánek a zbytek
    // noci jako LIGHT/DEEP/REM do 07:00, dřív dal „noc = 30 min" a fáze mimo
    // okno ±30 min kolem té půlhodiny zmizely. Teď: 8 h.
    //
    // ⚠️ Sjednocení = překryv se počítá jednou (dva zdroje o téže noci ani
    // obecný spánek nad fázemi nic nezdvojí). Bdění (AWAKE) se nečte vůbec,
    // takže do součtu nevstoupí. Okno je to, na co se ptá `_fetchDayUnguarded`
    // (předchozí den 18:00 → 14:00) — stejně jako dřív ve větvi „jen fáze".
    int deepSeconds = 0, remSeconds = 0, lightSeconds = 0;
    int totalSleepSeconds = 0;

    // AUD8-042: fáze spánku se sčítají přes JEDNU sdílenou mapu pokrytí.
    // Když Garmin řekne o půlnoční půlhodině „DEEP" a Samsung o téže půlhodině
    // „LIGHT", je to jedna a tatáž spaná půlhodina — druhý záznam přidá 0.
    // Fáze z JEDNOHO zdroje se navzájem nepřekrývají, takže tenhle mechanismus
    // uvnitř jednoho zdroje nic neubere.
    // ⚠️ Jen FÁZE. SLEEP_ASLEEP (klidně i z druhého zdroje) může pokrývat celou
    // noc — kdyby si sáhl do mapy fází, vynuloval by všechny fáze.
    final phaseCoverage = IntervalCoverage();
    final phasesOnly = sleep.where((s) => _isSleepPhase(s.type)).toList();
    for (final s in _bySourcePriority(phasesOnly)) {
      final dur = phaseCoverage.claimSeconds(s.dateFrom, s.dateTo);
      if (dur <= 0) continue;
      if (s.type == HealthDataType.SLEEP_DEEP) {
        deepSeconds += dur;
      } else if (s.type == HealthDataType.SLEEP_REM) {
        remSeconds += dur;
      } else if (s.type == HealthDataType.SLEEP_LIGHT) {
        lightSeconds += dur;
      }
    }

    // Celkový spánek: VLASTNÍ mapa pokrytí přes obecný spánek i fáze.
    final totalCoverage = IntervalCoverage();
    var hasGenericSleep = false;
    for (final s in sleep) {
      final isGeneric = s.type == HealthDataType.SLEEP_ASLEEP;
      if (!isGeneric && !_isSleepPhase(s.type)) continue;
      if (isGeneric) hasGenericSleep = true;
      totalSleepSeconds += totalCoverage.claimSeconds(s.dateFrom, s.dateTo);
    }
    debugPrint('[HC] Sleep result: '
        'total=${totalSleepSeconds}s '
        '(${totalSleepSeconds ~/ 3600}h${(totalSleepSeconds % 3600) ~/ 60}min) '
        'deep=${deepSeconds}s rem=${remSeconds}s light=${lightSeconds}s '
        'obecnySpanek=$hasGenericSleep');

    // ─── Heart rate: averages (M145b: skip if Garmin CIQ preferred) ───
    final hrSource = HealthDataSource.fromKey(
        prefs?.getString(HealthDataSourceKeys.heartRate),);
    int? restingHr;
    int? avgHr;
    if (hrSource != HealthDataSource.garminCiq) {
      final hrValues = <num>[];
      final restingHrValues = <num>[];
      for (final h in hr) {
        final v = (h.value as NumericHealthValue).numericValue;
        if (h.type == HealthDataType.RESTING_HEART_RATE) {
          restingHrValues.add(v);
        } else {
          hrValues.add(v);
        }
      }
      restingHr = restingHrValues.isEmpty ? null
          : (restingHrValues.reduce((a, b) => a + b) / restingHrValues.length).round();
      avgHr = hrValues.isEmpty ? null
          : (hrValues.reduce((a, b) => a + b) / hrValues.length).round();
      debugPrint('[HC] HR: HC → resting=$restingHr avg=$avgHr');
    } else {
      debugPrint('[HC] HR: Garmin CIQ preferred → skip HC');
    }

    // ─── SpO2: average ───
    final spo2Values = spo2
        .map((s) => (s.value as NumericHealthValue).numericValue)
        .toList();
    final avgSpo2 = spo2Values.isEmpty ? null
        : spo2Values.reduce((a, b) => a + b) / spo2Values.length;
    debugPrint('[HC] SpO2: avg=$avgSpo2');

    // ─── Calories: SUM (M145b: skip if Garmin CIQ preferred) ───
    // AUD8-042: stejná logika jako u kroků — překryv dvou zdrojů = jedna
    // spálená kalorie, ne dvě.
    final calSource = HealthDataSource.fromKey(
        prefs?.getString(HealthDataSourceKeys.calories),);
    int totalCalories = 0;
    if (calSource != HealthDataSource.garminCiq) {
      totalCalories = _sumWithoutOverlap(cal);
      debugPrint('[HC] Calories: HC → $totalCalories '
          '(${cal.length} záznamů, ${_sourceNames(cal).length} zdrojů)');
    } else {
      debugPrint('[HC] Calories: Garmin CIQ preferred → skip HC');
    }

    final result = HealthConnectData(
      date: date,
      // ⭐ 0 projde na server, pokud je doložená (viz `hcStepsMeasured` výš).
      // ⭐ PA-P2: selhané čtení kroků = `null` (neznámo), ⛔ nikdy číslo.
      steps: stepsReadFailedNow
          ? null
          : (totalSteps > 0 ? totalSteps : (hcStepsMeasured ? 0 : null)),
      restingHeartRate: restingHr,
      avgHeartRate: avgHr,
      avgSpo2: avgSpo2,
      // ⛔⛔ KALORIE TUHLE OPRAVU ZÁMĚRNĚ NEDĚDÍ. 0 kcal za den je fyzicky
      // nemožná (bazální metabolismus běží i ve spánku) ⇒ nula v kaloriích
      // JE chybějící údaj a musí zůstat `null`. ⛔ Nesjednocovat s kroky —
      // totéž je napsané u `_ZERO_IS_REAL` v `wearable_source_priority.py`.
      calories: totalCalories > 0 ? totalCalories : null,
      sleepDurationSeconds: totalSleepSeconds > 0 ? totalSleepSeconds : null,
      deepSleepSeconds: deepSeconds > 0 ? deepSeconds : null,
      remSleepSeconds: remSeconds > 0 ? remSeconds : null,
      lightSleepSeconds: lightSeconds > 0 ? lightSeconds : null,
      dataSources: sources.toList(),
      hrTimeline: hrTimeline,
    );
    if (readFailed.isNotEmpty) {
      debugPrint('[HC] neúplný den $date — selhalo čtení: '
          '${readFailed.map((g) => g.name).join(', ')} (hodnoty null)');
    }
    return hcWithReadFailures(result, readFailed);
  }

  // ─── Server sync ────────────────────────────────────────────────

  /// ⭐ N19: má den aspoň jednu naměřenou hodnotu? (stejná pole jako
  /// `hcDayHasAnyMeasurement` ve foreground sync, ⛔ 0 je hodnota.)
  static bool denMaNejakouHodnotu(HealthConnectData d) =>
      d.steps != null ||
      d.restingHeartRate != null ||
      d.avgHeartRate != null ||
      d.avgSpo2 != null ||
      d.calories != null ||
      d.sleepDurationSeconds != null ||
      d.deepSleepSeconds != null ||
      d.remSleepSeconds != null ||
      d.lightSleepSeconds != null ||
      d.hrTimeline.isNotEmpty;

  /// M138b: Sync daily HC data to backend (non-blocking).
  ///
  /// 🟡 RUN5-NAL N19 (31. 10. 2026, DK11): den bez jediné hodnoty se
  /// ⛔ neposílá (vrací `false` = „neodesláno"; nic se nezahazuje — není co).
  Future<bool> syncDailyToServer(HealthConnectData data, Dio backendDio) async {
    if (!denMaNejakouHodnotu(data)) {
      debugPrint('[HC] Daily sync: den bez hodnot ⇒ neodesláno');
      return false;
    }
    try {
      final dateStr =
          '${data.date.year}-'
          '${data.date.month.toString().padLeft(2, '0')}-'
          '${data.date.day.toString().padLeft(2, '0')}';

      await backendDio.post(
        '/api/v1/health-connect/daily',
        data: {
          'date': dateStr,
          'steps': data.steps,
          'sleep_duration_seconds': data.sleepDurationSeconds,
          'sleep_deep_seconds': data.deepSleepSeconds,
          'sleep_rem_seconds': data.remSleepSeconds,
          'sleep_light_seconds': data.lightSleepSeconds,
          'resting_heart_rate': data.restingHeartRate,
          'avg_heart_rate': data.avgHeartRate,
          'avg_spo2': data.avgSpo2,
          'calories': data.calories,
          'data_sources': data.dataSources.join(','),
          'source': 'health_connect',
        },
      );
      debugPrint('[HC] Daily sync to server: OK');
      return true;
    } catch (e) {
      debugPrint('[HC] Daily sync to server failed: $e');
      return false;
    }
  }

  /// M139: Sync HR timeline points to backend (non-blocking).
  Future<bool> syncHRTimelineToServer(
      List<HRDataPoint> points, Dio backendDio,) async {
    if (points.isEmpty) return true;
    try {
      final today = DateTime.now();
      final dateStr =
          '${today.year}-'
          '${today.month.toString().padLeft(2, '0')}-'
          '${today.day.toString().padLeft(2, '0')}';

      await backendDio.post(
        '/api/v1/health-connect/heart-rate-batch',
        data: {
          'date': dateStr,
          'points': points
              .map((p) => p.toJson())
              .toList(),
        },
      );
      debugPrint('[HC] HR timeline synced: ${points.length} points');
      return true;
    } catch (e) {
      debugPrint('[HC] HR timeline sync failed: $e');
      return false;
    }
  }

  // ─── Cache ───────────────────────────────────────────────────────

  Future<HealthConnectData?> getCachedData() async {
    final cacheStr = await _storage.read(key: _cacheKey);
    final timeStr = await _storage.read(key: _cacheTimeKey);
    if (cacheStr == null || timeStr == null) return null;

    final cacheTime = DateTime.tryParse(timeStr);
    if (cacheTime == null) return null;
    if (DateTime.now().difference(cacheTime).inMinutes > _cacheTtlMinutes) {
      return null;
    }

    try {
      return HealthConnectData.fromJson(
          jsonDecode(cacheStr) as Map<String, dynamic>,);
    } catch (_) {
      return null;
    }
  }

  Future<void> _saveCache(HealthConnectData data) async {
    await _storage.write(
        key: _cacheKey, value: jsonEncode(data.toJson()),);
    await _storage.write(
        key: _cacheTimeKey, value: DateTime.now().toIso8601String(),);
  }
}

// ─── AUD8-042: most mezi `health` balíčkem a čistou dedup logikou ────────────
//
// Vlastní pravidlo (překryv = duplicita, mezera = legitimní data) i jeho
// zdůvodnění žijí v `health_connect_dedup.dart` — schválně bez závislosti na
// balíčku `health`, aby šlo testovat bez zařízení a bez Health Connectu.

/// Převede body z Health Connectu na vstup dedup logiky. `tag` drží původní
/// bod, aby se dal po deduplikaci vrátit zpátky.
List<SourceSample> _toSamples(List<HealthDataPoint> points) {
  final out = <SourceSample>[];
  for (final p in points) {
    final value = p.value;
    out.add(SourceSample(
      source: p.sourceName,
      from: p.dateFrom,
      to: p.dateTo,
      value: value is NumericHealthValue
          ? value.numericValue.toDouble()
          : 0.0,
      metric: p.type.toString(),
      tag: p,
    ),);
  }
  return out;
}

bool _isSleepPhase(HealthDataType type) =>
    type == HealthDataType.SLEEP_DEEP ||
    type == HealthDataType.SLEEP_REM ||
    type == HealthDataType.SLEEP_LIGHT;

Set<String> _sourceNames(List<HealthDataPoint> points) =>
    points.map((p) => p.sourceName).where((n) => n.isNotEmpty).toSet();

/// Body seřazené podle priority zdroje (viz `orderBySourcePriority`).
List<HealthDataPoint> _bySourcePriority(List<HealthDataPoint> points) =>
    orderBySourcePriority(_toSamples(points))
        .map((s) => s.tag! as HealthDataPoint)
        .toList();

/// Součet bez dvojího započtení překrývajících se intervalů.
int _sumWithoutOverlap(List<HealthDataPoint> points) =>
    sumWithoutOverlap(_toSamples(points));

/// Dedup okamžitých vzorků (tep, SpO2) na (typ metriky, přesný čas).
List<HealthDataPoint> _dedupInstantPoints(List<HealthDataPoint> points) =>
    dedupInstant(_toSamples(points))
        .map((s) => s.tag! as HealthDataPoint)
        .toList();
