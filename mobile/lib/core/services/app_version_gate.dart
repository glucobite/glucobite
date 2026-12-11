import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:package_info_plus/package_info_plus.dart';

import 'package:mobile/core/config/server_config.dart';

/// Info o vynucené aktualizaci — naplní se JEN když má appka updatovat.
class AppUpdateInfo {
  const AppUpdateInfo({required this.updateUrl, required this.message});
  final String updateUrl;
  final String message;
}

/// ⭐ **NEBLOKUJÍCÍ** nabídka „je k dispozici verze X — Stáhnout" (24. 9. 2026).
///
/// Naplní se, když server hlásí novější `latest_version`. [updateUrl] je
/// použitelný odkaz (http/https) z `APP_UPDATE_URL`, **nebo `null`**, když
/// server žádný / rozbitý odkaz poslal.
///
/// 🗣️ Majitel 24. 9. 2026 (2. rozhodnutí): *„ten odkaz na stažení nové verze
/// → zatím tam dej jen text „odkaz k vyžádání u autora"."* ⇒ bez odkazu
/// proužek ⛔ nemlčí, ale místo tlačítka Stáhnout ukáže text. Zásada
/// projektu: *tlačítko, které nikdy nic nepotvrdí, je horší než chybějící
/// tlačítko* — proto ⛔ nikdy klikací Stáhnout bez cíle.
///
/// ⛔ Nemá nic společného s [AppUpdateInfo] / [AppVersionGate.updateRequired]:
/// tohle nikdy nic nezamkne. Čte ho `NewerVersionNotice` a `NewerVersionTile`.
class AppUpdateOffer {
  const AppUpdateOffer({required this.latestVersion, required this.updateUrl});

  /// Jádro verze ze serveru (`1.14.0`).
  final String latestVersion;

  /// Odkaz ke stažení (`APP_UPDATE_URL` v `.env` serveru — majitel ho mění
  /// bez nasazení). `null` = server odkaz neposlal (nebo je nepoužitelný)
  /// ⇒ appka ukáže „Odkaz k vyžádání u autora" místo tlačítka.
  final String? updateUrl;

  /// true = je co stáhnout ⇒ smí se ukázat tlačítko Stáhnout.
  bool get hasDownloadUrl => updateUrl != null;

  @override
  bool operator ==(Object other) =>
      other is AppUpdateOffer &&
      other.latestVersion == latestVersion &&
      other.updateUrl == updateUrl;

  @override
  int get hashCode => Object.hash(latestVersion, updateUrl);
}

/// 📣 P3 RUN9b (10. 11. 2026): „vyšla nová verze **serveru** GlucoBite X".
///
/// 🗣️ Majitel 10. 11. 2026: *„slo by nejakou notifikaci v aplikaci? protoze
/// kdo se bdue koukat denne do dohledu? … jako nejaky prouzek v apce ktery uz
/// i ted tusim tam nejak mame"* ⇒ znovu použit proužek `NewerVersionNotice`.
///
/// ⭐ Appka se to dozví **jen od vlastního serveru** (`GET
/// /api/v1/app/server-update`, za přihlášením) — ⛔ sama na GitHub nechodí.
/// Server kontroluje veřejný seznam vydání nejvýš 1× za 24 h.
class ServerReleaseOffer {
  const ServerReleaseOffer({required this.release, required this.notesUrl});

  /// Tag vydání (`v2027.01.1`).
  final String release;

  /// Poznámky k vydání (jen `https://github.com/…`), jinak `null`.
  final String? notesUrl;

  @override
  bool operator ==(Object other) =>
      other is ServerReleaseOffer &&
      other.release == release &&
      other.notesUrl == notesUrl;

  @override
  int get hashCode => Object.hash(release, notesUrl);
}

/// Force-update brána (2026-07). Server v `.env` drží minimální podporovanou
/// verzi; appka si ji ověří (GET /api/v1/version-info) a když běží POD ní,
/// zobrazí blokující výzvu k aktualizaci.
///
/// ⚠️ **FAIL-OPEN:** jakákoli chyba (offline, timeout, parse) = NEBLOKUJE.
/// Blokujeme JEN když server explicitně řekne, že jsme pod minimem. Diabetik se
/// VŽDY musí dostat do appky (alarmy!) — nikdy ho nezamknout kvůli výpadku sítě.
class AppVersionGate {
  AppVersionGate._();
  static final AppVersionGate instance = AppVersionGate._();

  /// Aktuální verze appky ("1.0.0"). Prázdné, dokud se nenačte z package info.
  static String currentVersion = '';
  static String currentBuild = '';

  /// != null → appka je zablokovaná výzvou k aktualizaci (poslouchá app.dart).
  final ValueNotifier<AppUpdateInfo?> updateRequired =
      ValueNotifier<AppUpdateInfo?>(null);

  /// ⭐ **NEBLOKUJÍCÍ** informace „na serveru je novější verze" (číslo verze,
  /// např. `1.0.2`). Vedle [updateRequired], ⛔ **NIKDY místo něj.**
  ///
  /// Závazné rozhodnutí majitele (2026-09-02, `docs/prirucka/40-*.md`, 0.1):
  /// nekompatibilita = **VAROVAT, NIKDY NEBLOKOVAT**. Alarm nesmí zmlknout
  /// kvůli číslu verze. Tenhle notifier proto čte **jediné** místo —
  /// obrazovka Nastavení — a vykreslí z něj jeden řádek. ⛔ Žádný dialog,
  /// žádný banner přes obsah, žádná notifikace (kanál notifikací je vyhrazený
  /// alarmům), nic na dashboardu.
  ///
  /// 🗣️ **Doplněno 24. 9. 2026** (rozhodnutí majitele): vedle tohohle řádku
  /// existuje i zavíratelný proužek při spuštění s tlačítkem Stáhnout —
  /// viz [updateOffer]. ⛔ Notifikace ani blokace to pořád není.
  ///
  /// ⭐ **Fail-open:** dokud se nepodaří verzi ověřit, zůstane `null`
  /// a appka se chová úplně stejně jako předtím — řádek se prostě nezobrazí.
  final ValueNotifier<String?> newerAvailable = ValueNotifier<String?>(null);

  /// ⭐ „Je k dispozici verze X" + odkaz **Stáhnout** — rozhodnutí majitele
  /// 24. 9. 2026 (*„pojďme vzít tu notifikaci o nové verzi"*): appka při
  /// spuštění **nevtíravě** oznámí novou verzi a nabídne stažení, protože
  /// distribuce APK je ruční.
  ///
  /// ⛔⛔ Pořád platí 0.1: **NIKDY NEBLOKUJE.** Je to proužek, který jde
  /// zavřít; po zavření se ⛔ nevrací při každém spuštění (`NewerVersionNotice`
  /// drží odstup). ⛔ Není to FCM push ani notifikace — jen dotaz při startu.
  ///
  /// ⭐ **Fail-open:** `null`, dokud server neřekne novější verzi. Bez odkazu
  /// (`APP_UPDATE_URL` prázdné) se nabídka naplní s `updateUrl == null`
  /// a proužek ukáže „Odkaz k vyžádání u autora" místo tlačítka.
  final ValueNotifier<AppUpdateOffer?> updateOffer =
      ValueNotifier<AppUpdateOffer?>(null);

  /// 📣 P3: vyšla nová verze serveru (⛔ neblokuje, ⛔ notifikace — kanál
  /// notifikací je vyhrazený alarmům). Čte ho `NewerVersionNotice`.
  /// Fail-open: `null`, dokud server výslovně neřekne `newer_available: true`.
  final ValueNotifier<ServerReleaseOffer?> serverRelease =
      ValueNotifier<ServerReleaseOffer?>(null);

  /// 📣 P3: zeptej se VLASTNÍHO serveru (přihlášený [dio]), jestli vyšla nová
  /// verze serveru. Fail-open: chyba / starší server (404) ⇒ nic.
  Future<void> checkServerRelease(Dio dio) async {
    try {
      final res =
          await dio.get<Map<String, dynamic>>('/api/v1/app/server-update');
      final data = res.data;
      if (data == null) return;
      applyServerUpdate(data);
    } catch (e) {
      debugPrint('[VersionGate] server-update fail-open: $e');
    }
  }

  /// Vyhodnoť odpověď `/app/server-update` (bez sítě kvůli testům).
  @visibleForTesting
  void applyServerUpdate(Map<String, dynamic> data) {
    try {
      final release = data['latest_release'];
      if (data['newer_available'] != true ||
          release is! String ||
          release.trim().isEmpty ||
          release.length > 40) {
        serverRelease.value = null;
        return;
      }
      final url = downloadUrlOrNull(data['release_url']);
      serverRelease.value = ServerReleaseOffer(
        release: release.trim(),
        notesUrl:
            url != null && url.startsWith('https://github.com/') ? url : null,
      );
    } catch (e) {
      debugPrint('[VersionGate] server-update parse fail-open: $e');
      serverRelease.value = null;
    }
  }

  /// Načti verzi z package info (pro X-App-Version hlavičku i porovnání).
  Future<void> loadCurrentVersion() async {
    try {
      final info = await PackageInfo.fromPlatform();
      currentVersion = info.version;
      currentBuild = info.buildNumber;
    } catch (e) {
      debugPrint('[VersionGate] loadCurrentVersion selhalo: $e');
    }
  }

  /// Zeptej se serveru; když jsme pod minimem, nastav updateRequired. Fail-open.
  Future<void> checkAtStartup() async {
    try {
      if (currentVersion.isEmpty) await loadCurrentVersion();
      if (currentVersion.isEmpty) return; // verzi neznáme → neblokuj
      // ⭐ „Tvůj server": appka neví, kam patří ⇒ neptat se nikoho (DK11
      // řeší přihlašovací obrazovka), ⛔ adresa natvrdo.
      final origin = ServerConfig.origin;
      if (origin == null) return;
      final dio = Dio(
        BaseOptions(
          baseUrl: origin,
          connectTimeout: const Duration(seconds: 6),
          receiveTimeout: const Duration(seconds: 6),
        ),
      );
      final res = await dio.get<Map<String, dynamic>>('/api/v1/version-info');
      final data = res.data;
      if (data == null) return;
      applyVersionInfo(data);
    } catch (e) {
      debugPrint('[VersionGate] checkAtStartup fail-open: $e');
    }
  }

  /// Vyhodnoť odpověď `/version-info`. Vytaženo z [checkAtStartup] jen proto,
  /// aby to šlo otestovat bez sítě — chování je beze změny.
  ///
  /// 🪤 **Past, kvůli které je pořadí ZÁVAZNÉ:** `latest_version` se čte
  /// **NAD** předčasným `return` u `min_supported_version`. Kdyby se
  /// `MIN_SUPPORTED_APP_VERSION` na serveru nastavil na prázdno — což je stav,
  /// který příručka doporučuje jako **nejbezpečnější** — skončila by metoda
  /// dřív a varování o novější verzi by se ⛔ nikdy nespustilo. Vypadalo by
  /// to, že server nic nevrací.
  @visibleForTesting
  void applyVersionInfo(Map<String, dynamic> data) {
    // ── 0) VV-B10 / B11: moduly serveru (aditivní; starší server je nemá ⇒
    // `neznamo` ⇒ appka jako dnes). Vlastní try — ⛔ nesmí shodit 1) ani 2).
    try {
      ServerConfig.moduly.value = VersionInfoModuly.zJson(data);
    } catch (_) {}
    // ── 1) NEBLOKUJÍCÍ větev (musí být první, viz past výše) ──────────────
    try {
      final latest = (data['latest_version'] as String?) ?? '';
      // ⭐ Jen když jsme POD ní. `isBelow` usekává `+build` i `-dev`, takže
      // `1.0.1+2` vs. `1.0.1` = nejsme pod ní → nic se nezobrazí.
      // ⛔ Chyba parsování → `isBelow` vrací false → taky nic (fail-open).
      // ⭐ Vlastní verzi neznáme → ⛔ netvrdit nic (jinak by `_parse('')`
      // vyrobilo 0.0.0 a appka by hlásila „jsi starý" úplně vždycky).
      final newer = currentVersion.isNotEmpty &&
          latest.isNotEmpty &&
          isBelow(currentVersion, latest);
      newerAvailable.value = newer ? latest : null;
      // ⭐ 24. 9. 2026: nabídka ke stažení. Odkaz jen POUŽITELNÝ (http/https);
      // `update_url` špatného typu / prázdný / ne-http ⇒ `updateUrl == null`
      // ⇒ proužek ukáže „Odkaz k vyžádání u autora" místo tlačítka Stáhnout.
      final url = downloadUrlOrNull(data['update_url']);
      updateOffer.value =
          newer ? AppUpdateOffer(latestVersion: latest, updateUrl: url) : null;
    } catch (e) {
      // ⛔ Kosmetický řádek nesmí nikdy shodit vyhodnocení blokující větve
      // (ani obráceně) — proto vlastní try/catch.
      debugPrint('[VersionGate] latest_version fail-open: $e');
      updateOffer.value = null;
    }

    // ── 2) BLOKUJÍCÍ větev — ⛔ beze změny oproti stavu před 2026-09-02 ────
    final minV = (data['min_supported_version'] as String?) ?? '';
    if (minV.isEmpty) return;
    if (isBelow(currentVersion, minV)) {
      updateRequired.value = AppUpdateInfo(
        updateUrl: (data['update_url'] as String?) ?? '',
        message: (data['message'] as String?) ?? '',
      );
    }
  }

  /// Volá interceptor při HTTP 426 (server odmítl starou verzi za běhu).
  void markRequiredFrom426(Map<String, dynamic>? body) {
    updateRequired.value = AppUpdateInfo(
      updateUrl: (body?['update_url'] as String?) ?? '',
      message: (body?['message'] as String?) ?? '',
    );
  }

  /// `update_url` ze serveru → použitelný odkaz, nebo `null`.
  ///
  /// ⭐ Jen `http`/`https` s hostitelem — cokoli jiného (prázdno, špatný typ,
  /// `file://`, `javascript:`) je `null` ⇒ tlačítko Stáhnout se ⛔ neukáže
  /// (místo něj text „Odkaz k vyžádání u autora"). ⛔ Nikdy nevyhazuje.
  @visibleForTesting
  static String? downloadUrlOrNull(Object? raw) {
    if (raw is! String) return null;
    final text = raw.trim();
    if (text.isEmpty) return null;
    final uri = Uri.tryParse(text);
    if (uri == null) return null;
    if (uri.scheme != 'http' && uri.scheme != 'https') return null;
    if (uri.host.isEmpty) return null;
    return text;
  }

  /// true, když [current] < [min] (semver X.Y.Z). Chyba parsování → false
  /// (radši neblokovat).
  static bool isBelow(String current, String min) {
    try {
      final c = _parse(current);
      final m = _parse(min);
      for (var i = 0; i < 3; i++) {
        if (c[i] < m[i]) return true;
        if (c[i] > m[i]) return false;
      }
      return false;
    } catch (_) {
      return false;
    }
  }

  static List<int> _parse(String v) {
    // Vezmi jen jádro před '+' (build) a '-' (pre-release), doplň na 3 čísla.
    final core = v.split('+').first.split('-').first.trim();
    final parts = core.split('.');
    final out = <int>[0, 0, 0];
    for (var i = 0; i < 3 && i < parts.length; i++) {
      out[i] = int.tryParse(parts[i].replaceAll(RegExp(r'[^0-9]'), '')) ?? 0;
    }
    return out;
  }
}
