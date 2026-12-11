/// ╔══════════════════════════════════════════════════════════════════════╗
/// ║  🔴 R1-C / RUN4-DEX (run6, 3. 11. 2026): Dexcom Share PŘÍMO          ║
/// ║  v telefonu i NA POZADÍ — „stejně jako Libre“.                        ║
/// ╚══════════════════════════════════════════════════════════════════════╝
///
/// 🗣️ Majitel: *„dej i ten dexcom aby byl stejny jako libre“* (run6) a dřív
/// *„C -> jasny proc ne proste se to bude chovat stejne jako libre“* (20. 10.).
/// Návrh: `docs/open-source-master-public-2026-10-16/R1-NAVRH-ALARMY-BEZ-SERVERU.md`
/// (varianta C, testy T1–T12).
///
/// ## Co to dělá
/// Smyčka na pozadí (`BackgroundCgmService._bgSyncCGM`, FGS i WorkManager)
/// si Dexcom Share přečte SAMA — jako LibreLinkUp. Server zůstává ZÁLOHOU
/// (`pullFromServer`) a dál čte Dexcom pro dohled a report. Výpadek NAŠEHO
/// serveru tak už nesebere alarm GlucoBite Dexcom-only uživateli.
///
/// ## ⛔ Pojistky (alarmová cesta)
/// * **Aditivní:** nemá-li telefon uložené údaje Dexcomu (nebo je nejde
///   přečíst), vrací [DexcomPozadiVysledek.bezUdaju] ⇒ smyčka jede PŘESNĚ
///   jako dřív (server). Každá chyba ⇒ kód + záloha na server, ⛔ výjimka ven.
/// * **Údaje:** jen z trezoru (`flutter_secure_storage`, tytéž klíče jako
///   `UserSettingsService`: `dexcom_username` / `dexcom_password` /
///   `dexcom_region` / `dexcom_connected`). ⛔ Do trezoru se odsud NEZAPISUJE
///   (GOTCHAS: zápis z druhého izolátu umí přepsat stav UI). ⛔ Heslo ani
///   jméno se nikdy neloguje. Session Dexcomu žije JEN v paměti izolátu.
/// * **Kam:** výhradně oficiální hosty Dexcom Share — tytéž jako popředí
///   (`DexcomShareService`) a serverový pydexcom (`ous` / `us` / `jp`).
/// * **Deduplikace:** body mají `source = 'dexcom_share'` a
///   `idempotency_key = dexcom_{epoch}` — totéž jako popředí i server ⇒
///   brána „jen novější měření" per zdroj (`checkGlucoseAlarm`) necinkne
///   tentýž bod dvakrát, ať přijde odkudkoli.
/// * **K-F9D-1 (horní mez opakování):** za jeden cyklus nejvýš
///   [DexcomPozadiKlient.maxPrihlaseniZaCyklus] přihlášení a
///   [DexcomPozadiKlient.maxCteniZaCyklus] čtení. Dexcom ODMÍTL údaje
///   (špatné heslo / zámek / 429) ⇒ odklad [DexcomOdklad] 5 → 10 → 20 →
///   30 min (strop), sdílený s popředím přes SharedPreferences. Výpadek
///   sítě ⛔ odklad nespouští (Z-5) — jen 1 pokus za cyklus (à 5 min).
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io' show IOException;

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/glukoza_jednotky.dart';
import 'package:mobile/core/constants/pref_keys.dart';

/// Údaje Dexcom Share uložené v trezoru telefonu (⛔ nikdy do logu).
@immutable
class DexcomUdajePozadi {
  const DexcomUdajePozadi({
    required this.uzivatel,
    required this.heslo,
    required this.oblast,
  });

  final String uzivatel;
  final String heslo;

  /// `ous` (výchozí, EU / mimo USA) | `us` | `jp`.
  final String oblast;

  /// Klíč session v paměti — session patří TĚMTO údajům (⛔ jiným).
  String get klicRelace => '$oblast|$uzivatel';

  @override
  String toString() => 'DexcomUdajePozadi(oblast: $oblast)'; // ⛔ údaje
}

/// Výsledek jednoho přímého čtení. [kod] `null` = úspěch ([cteni] neprázdné).
@immutable
class DexcomPozadiVysledek {
  const DexcomPozadiVysledek._({
    required this.cteni,
    this.kod,
    this.pocitatJakoChybu = true,
  });

  const DexcomPozadiVysledek.ok(List<Map<String, dynamic>> cteni)
      : this._(cteni: cteni);

  const DexcomPozadiVysledek.chyba(String kod, {bool pocitatJakoChybu = true})
      : this._(
          cteni: const <Map<String, dynamic>>[],
          kod: kod,
          pocitatJakoChybu: pocitatJakoChybu,
        );

  /// Telefon nemá (čitelné) údaje Dexcomu ⇒ přímá cesta se nepoužije.
  static const DexcomPozadiVysledek bezUdaju = DexcomPozadiVysledek.chyba(
    DexcomPozadiKlient.kodBezUdaju,
    pocitatJakoChybu: false,
  );

  /// Body newest-first ve formátu smyčky na pozadí (`value` mmol/L,
  /// `timestamp` UTC ISO, `source`, `idempotency_key`).
  final List<Map<String, dynamic>> cteni;
  final String? kod;

  /// `false` = konfigurační stav (např. odklad), ne porucha.
  final bool pocitatJakoChybu;

  bool get uspech => kod == null && cteni.isNotEmpty;

  /// Dexcom prokazatelně ODMÍTL údaje (špatné heslo / zámek účtu).
  /// ⭐ RUN8 A17 / K6-5: HTTP 429 (příliš mnoho dotazů,
  /// [DexcomPozadiKlient.kodPrilisCasto]) ⛔ není odmítnutí údajů ⇒ ⛔
  /// banner „Dexcom není přihlášen“ ani notifikace id 41 (jen odklad).
  bool get odmitnuto =>
      kod == DexcomPozadiKlient.kodOdmitnuto ||
      kod == DexcomPozadiKlient.kodZamek;
}

/// ⭐ K-F9D-1: odklad přihlášení po ODMÍTNUTÍ údajů — sdílený popředím
/// i pozadím (oba izoláty žijí v jednom procesu ⇒ tytéž SharedPreferences).
///
/// ❔ Číslo od majitele chybí (BACKLOG K-F9D-1 „⚖️ čeká na číslo") ⇒
/// konzervativní výchozí: 5 min (= dnešní odklad popředí), pak dvojnásobek,
/// strop 30 min (Nightscout radí po zámku čekat 10–15 min). Otázka majiteli.
class DexcomOdklad {
  const DexcomOdklad._();

  /// První odklad po odmítnutí (= dnešní 5 min popředí).
  static const Duration zakladniOdklad = Duration(minutes: 5);

  /// Strop odkladu — ať se po opravě hesla nečeká déle než půl hodiny.
  static const Duration maxOdklad = Duration(minutes: 30);

  /// Délka odkladu po [pocet] odmítnutích po sobě (1 ⇒ 5 min, 2 ⇒ 10 min,
  /// 3 ⇒ 20 min, ≥ 4 ⇒ 30 min). `pocet <= 0` ⇒ žádný odklad.
  @visibleForTesting
  static Duration delka(int pocet) {
    if (pocet <= 0) return Duration.zero;
    var ms = zakladniOdklad.inMilliseconds;
    for (var i = 1; i < pocet && ms < maxOdklad.inMilliseconds; i++) {
      ms *= 2;
    }
    return Duration(
      milliseconds: ms > maxOdklad.inMilliseconds ? maxOdklad.inMilliseconds : ms,
    );
  }

  /// Běží odklad? Fail-open: chyba čtení ⇒ `false` (⛔ zablokovat CGM).
  static bool jeVOdkladu(SharedPreferences prefs, DateTime ted) {
    try {
      final at = prefs.getInt(PrefKeys.dexcomOdmitnutoAt);
      final pocet = prefs.getInt(PrefKeys.dexcomOdmitnutoPocet) ?? 0;
      if (at == null || pocet <= 0) return false;
      final konec = at + delka(pocet).inMilliseconds;
      final tedMs = ted.millisecondsSinceEpoch;
      // Hodiny šly dozadu (at v budoucnosti) ⇒ ⛔ věčný odklad: neplatí.
      if (at > tedMs) return false;
      return tedMs < konec;
    } catch (_) {
      return false;
    }
  }

  /// Popředí: [jeVOdkladu] s čerstvými prefs. Fail-open (⛔ výjimka ven).
  static Future<bool> jeVOdkladuTed() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      return jeVOdkladu(prefs, DateTime.now());
    } catch (_) {
      return false;
    }
  }

  /// Dexcom ODMÍTL údaje ⇒ počítadlo + 1, čas teď.
  static Future<void> zaznamenejOdmitnuti(
    SharedPreferences prefs,
    DateTime ted,
  ) async {
    try {
      final pocet = (prefs.getInt(PrefKeys.dexcomOdmitnutoPocet) ?? 0) + 1;
      await prefs.setInt(PrefKeys.dexcomOdmitnutoPocet, pocet);
      await prefs.setInt(
        PrefKeys.dexcomOdmitnutoAt,
        ted.millisecondsSinceEpoch,
      );
    } catch (_) {}
  }

  /// Přihlášení prošlo (kdekoli) ⇒ odklad pryč.
  static Future<void> vynuluj(SharedPreferences prefs) async {
    try {
      if (prefs.getInt(PrefKeys.dexcomOdmitnutoPocet) != null) {
        await prefs.remove(PrefKeys.dexcomOdmitnutoPocet);
      }
      if (prefs.getInt(PrefKeys.dexcomOdmitnutoAt) != null) {
        await prefs.remove(PrefKeys.dexcomOdmitnutoAt);
      }
    } catch (_) {}
  }

  /// Popředí: [vynuluj] bez předaných prefs. Fail-open.
  static Future<void> vynulujTed() async {
    try {
      await vynuluj(await SharedPreferences.getInstance());
    } catch (_) {}
  }
}

/// Klient Dexcom Share pro izolát na pozadí (čisté `http`, ⛔ GetIt / Dio /
/// Drift). Session drží staticky — statiky jsou per izolát (FGS má svou,
/// WorkManager svou), takže se izoláty navzájem nepletou.
class DexcomPozadiKlient {
  const DexcomPozadiKlient._();

  // ── Kódy chyb (do `bg_last_error_code`, popisky `bgMonitorErrorLabel`) ──
  static const String kodBezUdaju = 'dexcom_bez_udaju';
  static const String kodOdmitnuto = 'dexcom_odmitnuto';
  static const String kodZamek = 'dexcom_zamek';

  /// ⭐ RUN8 A17 / K6-5 (5. 11. 2026): HTTP 429 — Dexcom teď odmítá příliš
  /// mnoho dotazů. Dřív [kodZamek] ⇒ rozsvítil „Dexcom není přihlášen“,
  /// i když údaje platí. Odklad přihlášení zůstává (viz [spustitOdklad]).
  static const String kodPrilisCasto = 'dexcom_429';
  static const String kodOdklad = 'dexcom_odklad';
  static const String kodSit = 'dexcom_sit';
  static const String kodBezDat = 'dexcom_no_data';
  static const String kodParse = 'dexcom_parse';
  static const String kodUcetZmenen = 'dexcom_ucet_zmenen';
  static const String kodRelace = 'dexcom_relace';
  static const String kodVyjimka = 'dexcom_exception';

  /// Prefix HTTP chyb (`dexcom_http_503`).
  static const String prefixHttp = 'dexcom_http_';

  /// Zdroj v datech — ⛔ NIKDY nepřejmenovat (registr, brána alarmu, server).
  static const String zdroj = 'dexcom_share';

  // ── K-F9D-1: horní meze za jeden cyklus (à 5 min) ──
  /// Nejvýš jedno přihlášení (= 2 požadavky) za cyklus.
  static const int maxPrihlaseniZaCyklus = 1;

  /// Nejvýš dvě čtení za cyklus (druhé jen po vypršelé session).
  static const int maxCteniZaCyklus = 2;

  /// Časový limit jednoho požadavku (cyklus nesmí viset — lease 120 s).
  static const Duration limitPozadavku = Duration(seconds: 10);

  /// Okno čtení: hodina / 12 bodů (Dexcom à 5 min) — stačí na trend
  /// (≤ 15 min), predikci (3 čerstvé body) i ztrátu signálu. ⛔ Celých 24 h
  /// à 5 min jako popředí (zbytečně těžké).
  static const int oknoMinut = 60;
  static const int maxBodu = 12;

  // ── Konstanty Dexcom Share — SHODNÉ s `DexcomShareService` a pydexcom ──
  static const String _hostOus = 'https://shareous1.dexcom.com';
  static const String _hostUs = 'https://share2.dexcom.com';
  static const String _hostJp = 'https://share.dexcom.jp';
  static const String _basePath = '/ShareWebServices/Services';
  static const String _applicationId = 'd89443d2-327c-4a6f-89e5-496bbb0317db';
  static const String _invalidId = '00000000-0000-0000-0000-000000000000';
  static const Map<String, String> _hlavicky = <String, String>{
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    'User-Agent': 'Dexcom Share/3.0.2.11 CFNetwork/672.0.2 Darwin/14.0.0',
  };
  static final RegExp _accountIdRe = RegExp(
    r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-'
    r'[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
  );

  // ── Session v paměti izolátu (⛔ prefs, ⛔ trezor) ──
  static String? _session;
  static String? _sessionKlic;

  /// Testy: zapomeň session (simulace nového izolátu).
  @visibleForTesting
  static void debugZapomenRelaci() {
    _session = null;
    _sessionKlic = null;
  }

  /// Testy: je v paměti session pro tyto údaje?
  @visibleForTesting
  static bool debugMaRelaci(DexcomUdajePozadi udaje) =>
      _session != null && _sessionKlic == udaje.klicRelace;

  /// Host podle oblasti (T10). Neznámá / prázdná ⇒ `ous` (shodně s popředím).
  @visibleForTesting
  static String hostProOblast(String? oblast) => switch (oblast) {
        'us' => _hostUs,
        'jp' => _hostJp,
        _ => _hostOus,
      };

  /// Načte údaje z trezoru. `null` = Dexcom v telefonu není připojený nebo
  /// trezor nejde přečíst (⇒ smyčka jede jako dřív, přes server).
  /// [cti] = seam pro testy (výchozí `FlutterSecureStorage`).
  static Future<DexcomUdajePozadi?> nactiUdaje({
    Future<String?> Function(String klic)? cti,
  }) async {
    final read = cti ??
        (String klic) => const FlutterSecureStorage().read(key: klic);
    try {
      if (await read('dexcom_connected') != 'true') return null;
      final u = await read('dexcom_username');
      final p = await read('dexcom_password');
      if (u == null || u.isEmpty || p == null || p.isEmpty) return null;
      final r = await read('dexcom_region');
      return DexcomUdajePozadi(
        uzivatel: u,
        heslo: p,
        oblast: (r == null || r.isEmpty) ? 'ous' : r,
      );
    } catch (e) {
      debugPrint('[BGS] Dexcom primo: trezor nejde precist '
          '(${e.runtimeType}) -> server');
      return null;
    }
  }

  /// Jedno přímé čtení Dexcom Share. ⛔ Nikdy nehází.
  ///
  /// [smiPrihlasit] — zavolá se těsně před přihlášením; `false` (účet se
  /// mezitím změnil, A3) ⇒ ⛔ přihlášení starými údaji (T7).
  static Future<DexcomPozadiVysledek> nacti({
    required DexcomUdajePozadi udaje,
    required SharedPreferences prefs,
    required http.Client klient,
    Future<bool> Function()? smiPrihlasit,
    DateTime Function()? hodiny,
  }) async {
    final ted = hodiny ?? DateTime.now;
    try {
      // Session patří jiným údajům (přepnutí účtu, změna hesla) ⇒ pryč.
      if (_sessionKlic != udaje.klicRelace) {
        _session = null;
        _sessionKlic = null;
      }
      var prihlaseni = 0;
      var cteni = 0;
      final base = hostProOblast(udaje.oblast) + _basePath;

      Future<DexcomPozadiVysledek?> prihlas() async {
        if (prihlaseni >= maxPrihlaseniZaCyklus) return null;
        if (DexcomOdklad.jeVOdkladu(prefs, ted())) {
          return const DexcomPozadiVysledek.chyba(
            kodOdklad,
            pocitatJakoChybu: false,
          );
        }
        if (smiPrihlasit != null && !await smiPrihlasit()) {
          return const DexcomPozadiVysledek.chyba(
            kodUcetZmenen,
            pocitatJakoChybu: false,
          );
        }
        prihlaseni++;
        final v = await _prihlasit(klient, base, udaje);
        if (v.session != null) {
          _session = v.session;
          _sessionKlic = udaje.klicRelace;
          await DexcomOdklad.vynuluj(prefs);
          return null; // přihlášeno
        }
        if (spustitOdklad(v.kod)) {
          await DexcomOdklad.zaznamenejOdmitnuti(prefs, ted());
        }
        return DexcomPozadiVysledek.chyba(v.kod ?? kodVyjimka);
      }

      if (_session == null) {
        final chyba = await prihlas();
        if (chyba != null) return chyba;
      }

      while (cteni < maxCteniZaCyklus) {
        cteni++;
        final r = await _precist(klient, base, _session!, ted());
        if (r.vysledek != null) return r.vysledek!;
        // Session vypršela ⇒ zapomenout, JEDNO přihlášení, jedno čtení.
        _session = null;
        _sessionKlic = null;
        final chyba = await prihlas();
        if (chyba != null) return chyba;
        if (_session == null) break; // mez přihlášení vyčerpána
      }
      // K-F9D-1: meze cyklu vyčerpány (session hned zase neplatná) ⇒ konec,
      // další pokus až příští cyklus (⛔ smyčka dotazů na Dexcom).
      return const DexcomPozadiVysledek.chyba(kodRelace);
    } catch (e) {
      debugPrint('[BGS] Dexcom primo vyjimka: ${e.runtimeType}');
      return DexcomPozadiVysledek.chyba(_kodVyjimky(e));
    }
  }

  static String _kodVyjimky(Object e) {
    if (e is TimeoutException || e is IOException || e is http.ClientException) {
      return kodSit;
    }
    if (e is FormatException || e is TypeError) return kodParse;
    return kodVyjimka;
  }

  /// Spustí kód odklad přihlášení (K-F9D-1)? Špatné heslo, zámek účtu
  /// a ⭐ 429 ano (beze změny proti run6); síť a ostatní ⛔ (Z-5).
  static bool spustitOdklad(String? kod) =>
      kod == kodOdmitnuto || kod == kodZamek || kod == kodPrilisCasto;

  /// Odmítnutí údajů v těle chyby (kódy Dexcomu, viz pydexcom `errors.py`).
  /// ⭐ RUN8 A17: 429 ⇒ [kodPrilisCasto] (dřív [kodZamek]).
  @visibleForTesting
  static String? klasifikujOdmitnuti(int status, String telo) {
    if (status == 429) return kodPrilisCasto;
    final b = telo.toLowerCase();
    if (b.contains('maxattempts')) return kodZamek;
    if (b.contains('passwordinvalid') ||
        b.contains('accountnotfound') ||
        b.contains('cannot authenticate')) {
      return kodOdmitnuto;
    }
    return null;
  }

  static String? _unquote(String raw) {
    var s = raw.trim();
    if (s.length >= 2 && s.startsWith('"') && s.endsWith('"')) {
      s = s.substring(1, s.length - 1);
    }
    s = s.trim();
    return s.isEmpty ? null : s;
  }

  static Future<({String? session, String? kod})> _prihlasit(
    http.Client klient,
    String base,
    DexcomUdajePozadi udaje,
  ) async {
    try {
      String? accountId;
      if (_accountIdRe.hasMatch(udaje.uzivatel)) {
        accountId = udaje.uzivatel; // Account ID (G7) ⇒ krok 1 se přeskočí
      } else {
        final r1 = await klient
            .post(
              Uri.parse('$base/General/AuthenticatePublisherAccount'),
              headers: _hlavicky,
              body: jsonEncode(<String, String>{
                'accountName': udaje.uzivatel,
                'password': udaje.heslo,
                'applicationId': _applicationId,
              }),
            )
            .timeout(limitPozadavku);
        if (r1.statusCode != 200) {
          return (
            session: null,
            kod: klasifikujOdmitnuti(r1.statusCode, r1.body) ??
                '$prefixHttp${r1.statusCode}',
          );
        }
        accountId = _unquote(r1.body);
      }
      if (accountId == null || accountId == _invalidId) {
        return (session: null, kod: kodOdmitnuto);
      }
      final r2 = await klient
          .post(
            Uri.parse('$base/General/LoginPublisherAccountById'),
            headers: _hlavicky,
            body: jsonEncode(<String, String>{
              'accountId': accountId,
              'password': udaje.heslo,
              'applicationId': _applicationId,
            }),
          )
          .timeout(limitPozadavku);
      if (r2.statusCode != 200) {
        return (
          session: null,
          kod: klasifikujOdmitnuti(r2.statusCode, r2.body) ??
              '$prefixHttp${r2.statusCode}',
        );
      }
      final session = _unquote(r2.body);
      if (session == null || session == _invalidId) {
        return (session: null, kod: kodOdmitnuto);
      }
      return (session: session, kod: null);
    } catch (e) {
      // ⛔ `$e` do logu (mohl by nést URL / tělo) — jen typ.
      debugPrint('[BGS] Dexcom primo login: ${e.runtimeType}');
      return (session: null, kod: _kodVyjimky(e));
    }
  }

  /// `vysledek == null` ⇒ session vypršela (re-login).
  static Future<({DexcomPozadiVysledek? vysledek})> _precist(
    http.Client klient,
    String base,
    String session,
    DateTime ted,
  ) async {
    final uri = Uri.parse(
      '$base/Publisher/ReadPublisherLatestGlucoseValues',
    ).replace(
      queryParameters: <String, String>{
        'sessionId': session,
        'minutes': '$oknoMinut',
        'maxCount': '$maxBodu',
      },
    );
    final resp = await klient
        .post(uri, headers: _hlavicky, body: '{}')
        .timeout(limitPozadavku);
    if (resp.statusCode != 200) {
      if (_jeChybaRelace(resp.statusCode, resp.body)) {
        return (vysledek: null);
      }
      return (
        vysledek: DexcomPozadiVysledek.chyba(
          '$prefixHttp${resp.statusCode}',
        ),
      );
    }
    final cteni = parsujCteni(resp.body, ted: ted);
    if (cteni == null) {
      return (vysledek: const DexcomPozadiVysledek.chyba(kodParse));
    }
    if (cteni.isEmpty) {
      return (vysledek: const DexcomPozadiVysledek.chyba(kodBezDat));
    }
    return (vysledek: DexcomPozadiVysledek.ok(cteni));
  }

  /// Stejná detekce vypršelé session jako popředí (`_isSessionError`).
  static bool _jeChybaRelace(int status, String body) {
    if (status == 401) return true;
    if (status == 500 && body.trim().isEmpty) return true;
    final b = body.toLowerCase();
    return b.contains('sessionidnotfound') ||
        b.contains('sessionnotvalid') ||
        b.contains('invalidsession') ||
        b.contains('sessionid');
  }

  /// Parsování odpovědi Share (T1) — STEJNÁ pravidla jako popředí:
  /// mg/dL / [kMgdlNaMmol], platný rozsah 0,5–40 mmol/L, `WT` = epoch ms UTC,
  /// klíč `dexcom_{epochSekundy}`. `null` = rozbitá odpověď (⛔ výjimka).
  /// Body víc než 15 min v budoucnosti se zahodí (stejná mez jako server).
  @visibleForTesting
  static List<Map<String, dynamic>>? parsujCteni(
    String telo, {
    required DateTime ted,
  }) {
    if (telo.trim().isEmpty) return <Map<String, dynamic>>[];
    final Object? decoded;
    try {
      decoded = jsonDecode(telo);
    } catch (_) {
      return null;
    }
    if (decoded is! List) return null;
    final mez = ted.add(const Duration(minutes: 15));
    final podleEpochy = <int, Map<String, dynamic>>{};
    for (final e in decoded) {
      if (e is! Map) continue;
      final hodnota = e['Value'];
      if (hodnota is! num) continue;
      final mgdl = hodnota.toInt();
      if (mgdl <= 0) continue;
      final mmol = mgdl / kMgdlNaMmol;
      if (mmol < 0.5 || mmol > 40.0) continue;
      final ms = _parseWtMillis(e['WT']?.toString());
      if (ms == null) continue;
      final epoch = ms ~/ 1000;
      final ts = DateTime.fromMillisecondsSinceEpoch(epoch * 1000, isUtc: true);
      if (ts.isAfter(mez)) continue;
      podleEpochy[epoch] = <String, dynamic>{
        'value': mmol,
        'timestamp': ts.toIso8601String(),
        'source': zdroj,
        'idempotency_key': 'dexcom_$epoch',
      };
    }
    final klice = podleEpochy.keys.toList()..sort((a, b) => b.compareTo(a));
    return <Map<String, dynamic>>[for (final k in klice) podleEpochy[k]!];
  }

  static int? _parseWtMillis(String? wt) {
    if (wt == null) return null;
    final m = RegExp(r'Date\((-?\d+)').firstMatch(wt);
    if (m != null) return int.tryParse(m.group(1)!);
    return int.tryParse(wt.trim());
  }
}
