/// ════════════════════════════════════════════════════════════════════════
/// 📱 „Tvůj server" (vlna Syai + R1 + server, 27. 10. 2026, VV-B1 / B2 / B3)
///
/// JEDINÝ zdroj pravdy o tom, na jaký server appka patří.
///
/// Pořadí (runbook §3.2):
///   1. uložená adresa (SharedPreferences — adresa není tajemství a musí ji
///      vidět i alarmový izolát na pozadí),
///   2. jinak výchozí z buildu `String.fromEnvironment('GB_API_BASE_URL')`
///      (`build-apk.ps1` ji předá z `glucobite.config.json`),
///   3. jinak `null` ⇒ appka ŘEKNE, že neví, kam patří (DK11) — ⛔ žádná
///      adresa natvrdo v kódu.
///
/// ⭐ Identita účtu = **normalizovaný origin + serverové user id**
/// (`bg_account_key = "origin|id"`). Jiný server ⇒ úplný úklid jako na
/// čerstvém telefonu (dělá `AuthRepositoryImpl._reconcileAccount`).
///
/// ⭐ Migrace Q2 (aktualizace z 1.36): chybí-li uložená adresa, převezme se
/// ta z buildu (= dnešní), zapíše se zrcadlo `bg_backend_url` a klíč účtu
/// z dnešního `active_account_user_id` ⇒ ⛔ odhlášení, ⛔ smazání dat.
/// Značka `server_config_migrace_v1` = stav VERZE appky (⛔ úklid účtu ji
/// nemaže, O-4).
///
/// ⛔ Nic z výpočtu dávky, IOB ani prahů alarmů se tu neřeší.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Klíče SharedPreferences „Tvého serveru" (runbook §3.3).
class ServerConfigKlice {
  ServerConfigKlice._();

  /// Uložená adresa serveru (normalizovaný origin) — hlavní izolát.
  static const String origin = 'server_config_origin';

  /// Zrcadlo adresy pro izolát na pozadí (✅ klíč existuje od 2026-06, do
  /// 1.36 ho ale nikdo nezapisoval — pozadí padalo na adresu z buildu).
  static const String bgBackendUrl = 'bg_backend_url';

  /// Klíč účtu pro izolát: `origin|userId` (K-VLNA-4). Chybí = stav 1.36.
  static const String bgAccountKey = 'bg_account_key';

  /// Origin, ke kterému patří `active_account_user_id`.
  static const String activeAccountServer = 'active_account_server';

  /// Značka „migrace Q2 proběhla" (O-4). ⛔ Nemaže se při přepnutí účtu.
  static const String migraceV1 = 'server_config_migrace_v1';

  /// = `AccountScope.prefKeyActiveAccountUserId` (opsáno — config nemá
  /// importovat služby; shodu hlídá test).
  static const String activeAccountUserId = 'active_account_user_id';
}

/// Normalizovaný origin `scheme://host[:port]` (malá písmena, bez `/` na
/// konci, bez výchozího portu) nebo `null`, když vstup není adresa serveru.
///
/// ⛔ Cesta, dotaz, fragment ani jméno/heslo v adrese se nepřijímají —
/// server je vždy kořen domény (stejně jako dnešní produkce).
String? normalizujOrigin(String? vstup) {
  if (vstup == null) return null;
  var text = vstup.trim();
  if (text.isEmpty) return null;
  while (text.endsWith('/')) {
    text = text.substring(0, text.length - 1);
  }
  final Uri uri;
  try {
    uri = Uri.parse(text);
  } catch (_) {
    return null;
  }
  final scheme = uri.scheme.toLowerCase();
  if (scheme != 'https' && scheme != 'http') return null;
  if (uri.host.isEmpty) return null;
  if (uri.userInfo.isNotEmpty) return null;
  if (uri.path.isNotEmpty && uri.path != '/') return null;
  if (uri.hasQuery || uri.hasFragment) return null;
  final host = uri.host.toLowerCase();
  final vychoziPort = scheme == 'https' ? 443 : 80;
  final port = uri.hasPort && uri.port != vychoziPort ? ':${uri.port}' : '';
  return '$scheme://$host$port';
}

/// Zkušební / ladicí adresa (⛔ v release, runbook §3.2 N2).
bool jeZkusebniOrigin(String origin) {
  final uri = Uri.tryParse(origin);
  if (uri == null) return true;
  if (uri.scheme != 'https') return true;
  const zkusebniHosty = {'10.0.2.2', 'localhost', '127.0.0.1'};
  return zkusebniHosty.contains(uri.host);
}

/// Smí si člověk tuhle adresu vybrat v poli „Server"? Release jen `https`
/// (⛔ zkušební adresy); ladicí build navíc zkušební server v emulátoru.
bool jePovolenyUzivatelskyOrigin(String origin, {bool ladici = kDebugMode}) {
  if (!jeZkusebniOrigin(origin)) return true;
  return ladici && origin == 'http://10.0.2.2:18765';
}

/// Klíč účtu pro izolát (`origin|id`).
String klicUctu(String origin, int userId) => '$origin|$userId';

/// Klíč „server bez přihlášeného účtu" (po změně serveru, před přihlášením).
String klicServeruBezUctu(String origin) => '$origin|';

/// Otisk originu do diagnostiky / evidence (⛔ doména do logu, N7).
String otiskOriginu(String origin) =>
    sha256.convert(utf8.encode(origin)).toString().substring(0, 12);

/// 🔴 K-VLNA-3 / K-VLNA-4: změnil se účet během vstupu izolátu?
///
/// ⭐ Klíč na ZAČÁTKU chyběl ⇒ starý stav (1.36, appka po aktualizaci ještě
/// neotevřená) ⇒ `false` = chovej se přesně jako dnes (čti, zapisuj,
/// ALARMUJ). ⛔ „Klíč chybí ⇒ ticho" by po aktualizaci umlčelo alarmy.
bool ucetSeBehemVstupuZmenil({
  required String? naZacatku,
  required String? ted,
}) =>
    naZacatku != null && naZacatku != ted;

/// Výsledek migrace Q2.
enum VysledekMigraceServeru {
  /// Značka už existuje ⇒ nic se nedělalo.
  uzProbehla,

  /// Klíče zapsány (nebo už seděly) a značka zapsána.
  provedena,

  /// Izolát bez `active_account_user_id` ⇒ nic nezapsáno, chovej se jako 1.36.
  izolatBezUctu,

  /// Build nemá adresu a žádná není uložená ⇒ ⛔ nic, DK11 pruh.
  bezAdresy,
}

/// Moduly ze `GET /api/v1/version-info` (VV-B10, aditivní). Starší server
/// pole `modules` nemá ⇒ [VersionInfoModuly.neznamo] ⇒ appka jako dnes.
@immutable
class VersionInfoModuly {
  const VersionInfoModuly(this._hodnoty);

  static const VersionInfoModuly neznamo = VersionInfoModuly(null);

  final Map<String, bool>? _hodnoty;

  /// Server poslal seznam modulů?
  bool get znamo => _hodnoty != null;

  /// `null` = server o modulu nic neřekl (⛔ hádat), jinak jeho hodnota.
  bool? modul(String nazev) => _hodnoty?[nazev];

  /// Registrace v appce (VV-B11). `null` = starší server ⇒ jako dnes.
  bool? get registrace => modul('registration');

  /// ⭐ VV-R1 B (29. 10. 2026): pozvánky „člen domácnosti" + první účet na
  /// prázdném serveru = správce. `null` = starší server (⛔ pozvánky).
  bool? get pozvankyDomacnosti => modul('household_invites');

  /// ⭐ VV-S7 (29. 10. 2026): Oura je na serveru nastavená (OAuth klíče
  /// správce). `false` ⇒ appka řekne proč připojení nejde; `null` = starší
  /// server ⇒ jako dřív.
  bool? get oura => modul('oura');

  static VersionInfoModuly zJson(Object? data) {
    if (data is! Map) return neznamo;
    final m = data['modules'];
    if (m is! Map) return neznamo;
    final out = <String, bool>{};
    for (final e in m.entries) {
      final k = e.key;
      final v = e.value;
      if (k is String && v is bool) out[k] = v;
    }
    return VersionInfoModuly(Map.unmodifiable(out));
  }
}

/// Výsledek ověření adresy serveru (`GET /api/v1/version-info`).
enum OvereniServeru {
  /// Běží tam GlucoBite server (JSON s `min_supported_version`).
  ok,

  /// Adresa odpověděla, ale není to GlucoBite server.
  neniGlucoBite,

  /// Nedovolali jsme se (síť, certifikát, timeout).
  nedostupny,
}

/// Rozhodne podle těla `version-info`, jestli jde o GlucoBite server.
/// Pole `min_supported_version` vrací každý server (✅ `version_info.py`).
@visibleForTesting
bool jeOdpovedGlucoBite(Object? data) =>
    data is Map && data['min_supported_version'] is String;

/// 📱 Konfigurace serveru (statická — čte ji i kód bez DI a izolát).
class ServerConfig {
  ServerConfig._();

  /// Výchozí adresa z buildu (⛔ jinde v `lib/` se `GB_API_BASE_URL` nečte,
  /// hlídá test N5).
  static const String _zBuildu = String.fromEnvironment('GB_API_BASE_URL');

  /// Normalizovaná výchozí adresa z buildu, nebo `null`.
  static String? get vychoziZBuildu => normalizujOrigin(_zBuildu);

  static String? _origin;

  /// Adresa serveru v HLAVNÍM izolátu (po [nacti]); `null` = appka neví.
  static String? get origin => _origin;

  /// Tikne při každé změně adresy (UI „Server", Dio).
  static final ValueNotifier<String?> zmena = ValueNotifier<String?>(null);

  static final List<Dio> _dio = <Dio>[];

  /// Základ pro Dio (`''` = appka neví ⇒ požadavek selže, ⛔ cizí server).
  static String get baseUrlProDio => _origin ?? '';

  /// Připoj Dio — adresa se mu přepíše při každé změně (jedno místo).
  static void pripojDio(Dio dio) {
    if (!_dio.contains(dio)) _dio.add(dio);
    dio.options.baseUrl = baseUrlProDio;
  }

  static void _nastavVPameti(String? origin) {
    _origin = origin;
    for (final d in _dio) {
      d.options.baseUrl = baseUrlProDio;
    }
    zmena.value = origin;
  }

  /// Jen pro testy: nastav adresu v paměti bez zápisu.
  @visibleForTesting
  static void nastavProTest(String? origin) => _nastavVPameti(origin);

  /// Start appky (hlavní izolát): migrace Q2 + načtení adresy do paměti.
  /// ⭐ Volá se PŘED vytvořením Dio a před prvním `_reconcileAccount`.
  /// ⛔ Nikdy nehází.
  static Future<VysledekMigraceServeru> nacti({
    SharedPreferences? prefs,
  }) async {
    try {
      final p = prefs ?? await SharedPreferences.getInstance();
      final vysledek = await migrujPokudTreba(p, zIzolatu: false);
      _nastavVPameti(normalizujOrigin(p.getString(ServerConfigKlice.origin)));
      return vysledek;
    } catch (e) {
      debugPrint('[ServerConfig] nacti selhalo: $e');
      _nastavVPameti(vychoziZBuildu);
      return VysledekMigraceServeru.bezAdresy;
    }
  }

  /// ⭐ Migrace Q2 / O-4 — jen ZÁPIS CHYBĚJÍCÍCH klíčů, ⛔ mazání, ⛔ úklid.
  /// Idempotentní; se značkou nedělá nic.
  ///
  /// [zIzolatu] = volá izolát na pozadí: bez `active_account_user_id` NIC
  /// nezapíše (UI migraci dokončí) a vrátí [VysledekMigraceServeru.izolatBezUctu].
  static Future<VysledekMigraceServeru> migrujPokudTreba(
    SharedPreferences prefs, {
    required bool zIzolatu,
    String? zBuildu,
  }) async {
    if (prefs.getBool(ServerConfigKlice.migraceV1) ?? false) {
      return VysledekMigraceServeru.uzProbehla;
    }
    final userId = prefs.getInt(ServerConfigKlice.activeAccountUserId);
    if (zIzolatu && userId == null) {
      return VysledekMigraceServeru.izolatBezUctu;
    }
    final ulozeny =
        normalizujOrigin(prefs.getString(ServerConfigKlice.origin)) ??
            normalizujOrigin(prefs.getString(ServerConfigKlice.bgBackendUrl));
    final cil = ulozeny ?? normalizujOrigin(zBuildu ?? _zBuildu);
    if (cil == null) {
      // ⛔ odhlášení, ⛔ mazání — jen DK11 pruh (appka neví, kam patří).
      return VysledekMigraceServeru.bezAdresy;
    }
    if (prefs.getString(ServerConfigKlice.origin) == null) {
      await prefs.setString(ServerConfigKlice.origin, cil);
    }
    if (normalizujOrigin(prefs.getString(ServerConfigKlice.bgBackendUrl)) ==
        null) {
      await prefs.setString(ServerConfigKlice.bgBackendUrl, cil);
    }
    if (userId != null) {
      if (prefs.getString(ServerConfigKlice.bgAccountKey) == null) {
        await prefs.setString(
          ServerConfigKlice.bgAccountKey,
          klicUctu(cil, userId),
        );
      }
      if (prefs.getString(ServerConfigKlice.activeAccountServer) == null) {
        await prefs.setString(ServerConfigKlice.activeAccountServer, cil);
      }
    }
    // ⭐ O-4: značka ve STEJNÉM kroku jako klíče.
    await prefs.setBool(ServerConfigKlice.migraceV1, true);
    debugPrint('[ServerConfig] migrace Q2 hotova '
        '(${zIzolatu ? 'izolat' : 'hlavni'}, otisk ${otiskOriginu(cil)})');
    return VysledekMigraceServeru.provedena;
  }

  /// 🔴 Adresa pro izolát na pozadí (a kód mimo Dio).
  ///
  /// * bez značky a bez účtu ⇒ adresa z buildu (= chování 1.36);
  /// * bez značky s účtem ⇒ migrace Q2 a její adresa;
  /// * se značkou ⇒ JEN zrcadlo `bg_backend_url`; prázdné ⇒ `null`
  ///   (kód `no_server_configured`), ⛔ pád na adresu z buildu (O-4 —
  ///   po změně serveru by šel token na cizí server).
  static Future<String?> adresaProIzolat(
    SharedPreferences prefs, {
    String? zBuildu,
  }) async {
    try {
      final v = await migrujPokudTreba(
        prefs,
        zIzolatu: true,
        zBuildu: zBuildu,
      );
      if (v == VysledekMigraceServeru.izolatBezUctu ||
          v == VysledekMigraceServeru.bezAdresy) {
        return normalizujOrigin(zBuildu ?? _zBuildu);
      }
    } catch (e) {
      debugPrint('[ServerConfig] migrace v izolatu selhala: $e');
    }
    return normalizujOrigin(prefs.getString(ServerConfigKlice.bgBackendUrl));
  }

  /// Adresa pro odesílání mimo Dio (hlášení chyb, telemetrie, tep).
  /// Hlavní izolát = paměť; jinak (izolát) [adresaProIzolat].
  static Future<String?> adresaProOdeslani() async {
    final o = _origin;
    if (o != null) return o;
    try {
      final prefs = await SharedPreferences.getInstance();
      return adresaProIzolat(prefs);
    } catch (_) {
      return null;
    }
  }

  /// Klíč účtu, jak ho právě vidí izolát (`null` = stav 1.36).
  static String? klicUctuIzolatu(SharedPreferences prefs) =>
      prefs.getString(ServerConfigKlice.bgAccountKey);

  /// Ulož adresu (po ověření) + zrcadlo izolátu + klíč „server bez účtu".
  /// ⚠️ Pojistku neodeslaných záznamů (Q3) musí volající ověřit PŘEDEM —
  /// viz `ZmenaServeru` v `server_pole_logika.dart`.
  /// ⭐ Úklid klíčy PŘEPISUJE (⛔ „smazat a později zapsat", O-4).
  static Future<void> ulozOrigin(
    String origin, {
    SharedPreferences? prefs,
  }) async {
    final normalizovany = normalizujOrigin(origin);
    if (normalizovany == null) {
      throw ArgumentError.value(origin, 'origin', 'neplatna adresa serveru');
    }
    final p = prefs ?? await SharedPreferences.getInstance();
    await p.setString(ServerConfigKlice.origin, normalizovany);
    await p.setString(ServerConfigKlice.bgBackendUrl, normalizovany);
    final stary = p.getString(ServerConfigKlice.bgAccountKey);
    if (stary == null || !stary.startsWith('$normalizovany|')) {
      await p.setString(
        ServerConfigKlice.bgAccountKey,
        klicServeruBezUctu(normalizovany),
      );
    }
    await p.setBool(ServerConfigKlice.migraceV1, true);
    _nastavVPameti(normalizovany);
  }

  /// Po úspěšném přihlášení: účet patří k [origin] (klíč izolátu).
  static Future<void> zapisUcet({
    required String origin,
    required int userId,
    SharedPreferences? prefs,
  }) async {
    final p = prefs ?? await SharedPreferences.getInstance();
    await p.setString(ServerConfigKlice.activeAccountServer, origin);
    await p.setString(ServerConfigKlice.bgAccountKey, klicUctu(origin, userId));
    if (normalizujOrigin(p.getString(ServerConfigKlice.bgBackendUrl)) !=
        origin) {
      await p.setString(ServerConfigKlice.bgBackendUrl, origin);
    }
  }

  /// Origin, ke kterému patří uložené `active_account_user_id`
  /// (`null` = před migrací ⇒ volající bere „stejný server").
  static String? ulozenyServerUctu(SharedPreferences prefs) =>
      normalizujOrigin(prefs.getString(ServerConfigKlice.activeAccountServer));

  /// Moduly z posledního `version-info` (VV-B10 / B11).
  static final ValueNotifier<VersionInfoModuly> moduly =
      ValueNotifier<VersionInfoModuly>(VersionInfoModuly.neznamo);

  /// Ověř, že na [origin] běží GlucoBite server. [dio] jen pro testy.
  static Future<({OvereniServeru stav, VersionInfoModuly moduly})> overServer(
    String origin, {
    Dio? dio,
  }) async {
    final klient = dio ??
        Dio(
          BaseOptions(
            connectTimeout: const Duration(seconds: 8),
            receiveTimeout: const Duration(seconds: 8),
          ),
        );
    try {
      final res = await klient.get<Object?>('$origin/api/v1/version-info');
      final data = res.data;
      if (!jeOdpovedGlucoBite(data)) {
        return (
          stav: OvereniServeru.neniGlucoBite,
          moduly: VersionInfoModuly.neznamo,
        );
      }
      return (stav: OvereniServeru.ok, moduly: VersionInfoModuly.zJson(data));
    } on DioException catch (e) {
      if (e.response != null) {
        return (
          stav: OvereniServeru.neniGlucoBite,
          moduly: VersionInfoModuly.neznamo,
        );
      }
      return (
        stav: OvereniServeru.nedostupny,
        moduly: VersionInfoModuly.neznamo,
      );
    } catch (_) {
      return (
        stav: OvereniServeru.nedostupny,
        moduly: VersionInfoModuly.neznamo,
      );
    }
  }
}
