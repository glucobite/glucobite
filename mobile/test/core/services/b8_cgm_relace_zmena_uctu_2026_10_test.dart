// ════════════════════════════════════════════════════════════════════════
// ⭐ B8-CGM (vlna B8, nález 1 — VM29-02; rozhodnutí majitele 1. 10. 2026:
// O-B8-1 A Dexcom i Libre, O-B8-2 A bez kontroly jména v tiku, O-B8-8 A
// jen automatické testy) — pozdní přihlášení k CGM cloudu ⛔ nesmí přepsat
// relaci nového účtu.
//
// ⭐ Modelová situace (rodinný telefon): Dexcom session účtu A vyprší,
// poller se znovu přihlašuje a síť visí. Mezitím se A odhlásí, přihlásí se B
// a připojí SVŮJ Dexcom. Pak dorazí odpověď přihlášení A. Dřív ⇒ session A
// v paměti ⇒ další tik B stáhl glykémii A, uložil ji pod účet B a pustil ji
// do alarmů B — až do restartu aplikace. Libre: token, hlavičky a zrcadlo
// pro pozadí A ⇒ výpadek CGM u B.
//
// Po opravě: „epocha relace" služby (mění ji jen přepnutí účtu ⇒
// clearCredentials, nové připojení, odpojení) ⇒ pozdní odpověď se zahodí
// bez vedlejších účinků a ⛔ bez odkladu dalšího pokusu.
// 🪤 Pozitivní kontroly: relogin TÉHOŽ účtu, odhlášení téhož účtu
// (jen stopPolling) a `account_id_changed` relaci NEZAHAZUJÍ (past R1).
//
//     cd mobile && flutter test test/core/services/b8_cgm_relace_zmena_uctu_2026_10_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/epocha_relace_cgm.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';

// ─── HTTP na oko (zkopírováno z cgm_pripojeni_zmena_uctu_2026_09_28_test,
//     rozšířeno: drží jen PRVNÍ požadavek na danou cestu) ───────────────────

/// Jedno „držení" odpovědi.
class _Drzeni {
  _Drzeni(this.cesta);

  final String cesta;
  bool zachyceno = false;
  final Completer<void> odeslano = Completer<void>();
  final Completer<void> pustit = Completer<void>();
}

/// HTTP na oko. [drzet] podrží odpověď na PRVNÍ následující požadavek,
/// jehož cesta obsahuje danou část, dokud ji test nepustí.
class _Http implements HttpClientAdapter {
  _Http(this.route);

  final (int, Object?) Function(RequestOptions o) route;
  final List<RequestOptions> volani = <RequestOptions>[];
  final List<_Drzeni> _drzeni = <_Drzeni>[];

  _Drzeni drzet(String cesta) {
    final d = _Drzeni(cesta);
    _drzeni.add(d);
    return d;
  }

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    volani.add(options);
    for (final d in _drzeni) {
      if (!d.zachyceno && options.path.contains(d.cesta)) {
        d.zachyceno = true;
        d.odeslano.complete();
        await d.pustit.future;
        break;
      }
    }
    final (status, body) = route(options);
    return ResponseBody.fromString(
      body is String ? body : jsonEncode(body),
      status,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

Dio _dio(_Http http, String baseUrl) =>
    Dio(BaseOptions(baseUrl: baseUrl))..httpClientAdapter = http;

// ─── Lokální DB na oko (zkopírováno z pollery_priorita_llu_2026_09_25) ────

GlucoseReadingRow _row(
  String source,
  double value,
  DateTime ts, {
  int userId = 1,
}) =>
    GlucoseReadingRow(
      localId: 0,
      localUuid: '$source-${ts.millisecondsSinceEpoch}',
      userId: userId,
      value: value,
      timestamp: ts,
      source: source,
      isCalibration: false,
      isDeleted: false,
      syncStatus: 'synced',
      createdAtLocal: ts,
      updatedAtLocal: ts,
    );

class _FakeDao extends Fake implements GlucoseReadingDao {
  final List<GlucoseReadingRow> rows = <GlucoseReadingRow>[];
  final List<GlucoseReadingsTableCompanion> inserted =
      <GlucoseReadingsTableCompanion>[];

  List<double> get hodnoty => <double>[
        for (final e in inserted) e.value.value,
      ];

  @override
  Future<bool> existsByTimestamp(DateTime timestamp) async =>
      rows.any((r) => r.timestamp.isAtSameMomentAs(timestamp));

  @override
  Future<bool> existsByTimestampAndSource(
    DateTime timestamp,
    String source,
  ) async =>
      rows.any(
        (r) => r.timestamp.isAtSameMomentAs(timestamp) && r.source == source,
      );

  @override
  Future<int> insertReading(GlucoseReadingsTableCompanion entry) async {
    inserted.add(entry);
    rows.add(
      _row(
        entry.source.value,
        entry.value.value,
        entry.timestamp.value,
        userId: entry.userId.value,
      ),
    );
    return inserted.length;
  }

  @override
  Future<List<GlucoseReadingRow>> getRecentForArbitration({
    Duration lookback = const Duration(minutes: 45),
    int limit = 200,
  }) async {
    final cutoff = DateTime.now().subtract(lookback);
    final out = rows.where((r) => !r.timestamp.isBefore(cutoff)).toList();
    out.sort((a, b) => b.timestamp.compareTo(a.timestamp));
    return out.take(limit).toList();
  }
}

/// Záznamník alarmu (jen hodnoty).
CgmAlarmSink _zaznam(List<double> into) => (
      double value, {
      double? trendMmolPerMin,
      DateTime? readingTimestamp,
      String? sourceId,
    }) async {
      into.add(value);
    };

/// „Teď" zaokrouhlené na celé sekundy.
DateTime _ted() => DateTime.fromMillisecondsSinceEpoch(
      (DateTime.now().millisecondsSinceEpoch ~/ 1000) * 1000,
    );

// ─── Dexcom Share na oko: dva účty, session podle účtu ───────────────────

const String _dexA = '11111111-1111-1111-1111-111111111111';
const String _dexB = '22222222-2222-2222-2222-222222222222';

/// Glykémie A = 54 mg/dL (3,0 — hypo), B = 126 mg/dL (7,0).
const double _hodnotaA = 54 / 18.0;
const double _hodnotaB = 126 / 18.0;

class _DexcomNaOko {
  _DexcomNaOko() {
    final t0 = _ted();
    _body = <String, (DateTime, int)>{
      'A': (t0.subtract(const Duration(minutes: 2)), 54),
      'B': (t0.subtract(const Duration(minutes: 1)), 126),
    };
  }

  late final Map<String, (DateTime, int)> _body;
  final Map<String, int> _pocet = <String, int>{};

  /// Pořadí přihlášení podle účtu (`A` / `B`).
  final List<String> prihlaseni = <String>[];

  /// Session, které Dexcom hlásí jako vypršelé.
  final Set<String> vyprsele = <String>{};

  /// Session, se kterými přišly dotazy na čtení.
  final List<String?> cteniSession = <String?>[];

  /// `true` ⇒ přihlášení vrátí neplatné ID (špatné údaje).
  bool odmitnout = false;

  (int, Object?) route(RequestOptions o) {
    if (o.path.contains('LoginPublisherAccountById')) {
      final telo = jsonDecode(o.data as String) as Map<String, dynamic>;
      final ucet = telo['accountId'] == _dexB ? 'B' : 'A';
      prihlaseni.add(ucet);
      if (odmitnout) return (200, '"00000000-0000-0000-0000-000000000000"');
      final n = (_pocet[ucet] ?? 0) + 1;
      _pocet[ucet] = n;
      return (200, '"ses$ucet$n"');
    }
    if (o.path.contains('ReadPublisherLatestGlucoseValues')) {
      final ses = o.queryParameters['sessionId'] as String?;
      cteniSession.add(ses);
      if (ses == null || vyprsele.contains(ses)) {
        return (500, '{"Code":"SessionIdNotFound"}');
      }
      final bod = _body[ses.substring(3, 4)]!;
      return (
        200,
        jsonEncode(<Map<String, dynamic>>[
          <String, dynamic>{
            'WT': 'Date(${bod.$1.millisecondsSinceEpoch})',
            'Value': bod.$2,
          },
        ]),
      );
    }
    return (404, '');
  }
}

/// Spuštěný scénář T1 (sdílí T1 a T2).
class _ScenarDexcom {
  _ScenarDexcom(this.dex, this.http, this.svc, this.dao, this.alarmy);

  final _DexcomNaOko dex;
  final _Http http;
  final DexcomShareService svc;
  final _FakeDao dao;
  final List<double> alarmy;
}

/// T1: re-login A drží → odhlášení A + přepnutí (clearCredentials) +
/// přihlášení B → `connect(B)` → pustit odpověď A → další tik.
Future<_ScenarDexcom> _scenarT1() async {
  final dex = _DexcomNaOko();
  final http = _Http(dex.route);
  final dao = _FakeDao();
  final alarmy = <double>[];
  final svc = DexcomShareService(dio: _dio(http, ''), glucoseDao: dao)
    ..alarmSink = _zaznam(alarmy);

  expect(await svc.login(_dexA, 'heslo-A'), isTrue);
  dex.vyprsele.add('sesA1'); // session A vyprší
  final drzeni = http.drzet('LoginPublisherAccountById');
  final tikA = svc.debugPollOnce(); // tichý re-login A — síť visí
  await drzeni.odeslano.future;

  // Odhlášení A, přepnutí účtu (úklid ⇒ clearCredentials), přihlášení B.
  AccountScope.bumpGeneration('test-logout');
  await svc.clearCredentials();
  AccountScope.bumpGeneration('test-login-B');
  expect(await svc.connect(_dexB, 'heslo-B'), isTrue);

  drzeni.pustit.complete(); // pozdní odpověď přihlášení A
  await tikA;
  await svc.debugPollOnce(); // další tik (už pod účtem B)
  return _ScenarDexcom(dex, http, svc, dao, alarmy);
}

// ─── LibreLinkUp na oko: dva účty, člověk podle tokenu ───────────────────

const String _emailA = 'a@example.com';
const String _emailB = 'b@example.com';
const String _euBase = 'https://api-eu.libreview.io';

class _AbbottNaOko {
  /// Přihlášení (e-maily) v pořadí, jak přišla.
  final List<String> prihlaseni = <String>[];

  /// `true` ⇒ přihlášení A na EU vrátí přesměrování do regionu `us`.
  bool presmerovatA = false;

  /// Kolikrát ještě vrátit 401 na graf (vypršelý token).
  int grafVyprsel = 0;

  Map<String, dynamic>? graf;

  (int, Object?) route(RequestOptions o) {
    if (o.path.endsWith('/llu/auth/login')) {
      final telo = jsonDecode(o.data as String) as Map<String, dynamic>;
      final email = telo['email'] as String;
      prihlaseni.add(email);
      final ucet = email == _emailB ? 'B' : 'A';
      if (ucet == 'A' && presmerovatA && o.baseUrl.contains('api-eu')) {
        return (
          200,
          <String, dynamic>{
            'data': <String, dynamic>{'redirect': true, 'region': 'us'},
          },
        );
      }
      return (
        200,
        <String, dynamic>{
          'data': <String, dynamic>{
            'authTicket': <String, dynamic>{'token': 'tok_$ucet'},
            'user': <String, dynamic>{'id': 'llu-user-$ucet'},
          },
        },
      );
    }
    final ucet = o.headers['authorization'] == 'Bearer tok_B' ? 'B' : 'A';
    if (o.path.endsWith('/llu/connections')) {
      return (
        200,
        <String, dynamic>{
          'data': <dynamic>[
            <String, dynamic>{
              'patientId': 'pacient-$ucet',
              'firstName': 'X',
              'lastName': ucet,
            },
          ],
        },
      );
    }
    if (o.path.endsWith('/graph')) {
      if (grafVyprsel > 0) {
        grafVyprsel--;
        return (401, <String, dynamic>{});
      }
      final g = graf;
      if (g != null) return (200, g);
    }
    return (404, <String, dynamic>{});
  }
}

Map<String, dynamic> _grafLibre(double mmol, DateTime ts) => <String, dynamic>{
      'data': <String, dynamic>{
        'connection': <String, dynamic>{
          'glucoseMeasurement': <String, dynamic>{
            'GlucoseUnits': 0,
            'Value': mmol,
            'ValueInMgPerDl': mmol * 18.0, // 18,0: majitel 27. 10. 2026
            'Timestamp': ts.toUtc().toIso8601String(),
            'TrendArrow': 3,
          },
        },
        'graphData': <dynamic>[],
      },
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ Dexcom Share', () {
    test(
        'T1 ⭐ pozdní re-login A po přepnutí účtu a připojení B ⇒ do DB, '
        'streamu i alarmu jen glykémie B', () async {
      final s = await _scenarT1();
      s.svc.stopPolling();

      // Dnes: odpověď A přepíše session ⇒ druhý tik vloží 3,0 (A) pod
      // účet B a zavolá s ní hypo alarm ⇒ SPADNE.
      expect(s.dao.hodnoty, isNotEmpty);
      expect(
        s.dao.hodnoty,
        everyElement(closeTo(_hodnotaB, 1e-9)),
        reason: '⛔ glykémie účtu A pod účtem B',
      );
      expect(s.alarmy, isNot(contains(closeTo(_hodnotaA, 1e-9))));
      expect(
        s.alarmy,
        everyElement(closeTo(_hodnotaB, 1e-9)),
        reason: '⛔ alarm B podle glykémie A',
      );
      expect(s.dex.cteniSession.last, startsWith('sesB'));
      expect(s.svc.isLoggedIn, isTrue, reason: 'relace B zůstala');
    });

    test(
        'T1b ⭐ nové připojení (bez přepnutí účtu) během re-loginu ⇒ '
        'pozdní odpověď staré relace se zahodí', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final dao = _FakeDao();
      final alarmy = <double>[];
      final svc = DexcomShareService(dio: _dio(http, ''), glucoseDao: dao)
        ..alarmSink = _zaznam(alarmy);

      expect(await svc.login(_dexA, 'heslo-A'), isTrue);
      dex.vyprsele.add('sesA1');
      final drzeni = http.drzet('LoginPublisherAccountById');
      final tik = svc.debugPollOnce();
      await drzeni.odeslano.future;
      expect(await svc.connect(_dexB, 'heslo-B'), isTrue);
      drzeni.pustit.complete();
      await tik;
      await svc.debugPollOnce();
      svc.stopPolling();

      // Dnes: session A přepíše čerstvě připojený Dexcom ⇒ SPADNE.
      expect(dao.hodnoty, everyElement(closeTo(_hodnotaB, 1e-9)));
      expect(alarmy, everyElement(closeTo(_hodnotaB, 1e-9)));
      expect(dex.cteniSession.last, startsWith('sesB'));
    });

    test(
        'T2 ⭐ zahozený re-login ⛔ není selhání ⇒ vypršení session B ⇒ '
        're-login B HNED (bez 5min odkladu)', () async {
      final s = await _scenarT1();
      final loginyB = s.dex.prihlaseni.where((u) => u == 'B').length;

      s.dex.vyprsele.add('sesB1');
      await s.svc.debugPollOnce();
      s.svc.stopPolling();

      expect(
        s.dex.prihlaseni.where((u) => u == 'B').length,
        loginyB + 1,
        reason: '⛔ B nesmí 5 min čekat kvůli zahozenému přihlášení A',
      );
      expect(s.svc.isLoggedIn, isTrue);
      expect(s.dex.cteniSession.last, 'sesB2');
    });

    test(
        'T3 ⭐ start aplikace: přihlášení drží → přepnutí účtu '
        '(clearCredentials) ⇒ zahozeno, ⛔ přihlášeno', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final svc = DexcomShareService(dio: _dio(http, ''));
      final drzeni = http.drzet('LoginPublisherAccountById');

      final epochaStartu = svc.epochaRelace; // jako injection.dart
      final beh = svc.login(_dexA, 'heslo-A');
      await drzeni.odeslano.future;
      AccountScope.bumpGeneration('test-logout');
      await svc.clearCredentials();
      drzeni.pustit.complete();
      final ok = await beh;

      // Dnes: true + session A v paměti ⇒ SPADNE.
      expect(ok, isFalse);
      expect(svc.isLoggedIn, isFalse);
      expect(svc.lastError, isNull, reason: 'zahozené ⛔ není chyba');
      // injection.dart: ⛔ banner ani poller (výsledek je zastaralý).
      expect(svc.epochaPlati(epochaStartu), isFalse);
    });

    test(
        'T3b ⭐ zahozená CHYBA přihlášení ⛔ do lastError (UI nového účtu) '
        'a prihlasit vrací „zahozeno"', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final svc = DexcomShareService(dio: _dio(http, ''));
      final drzeni = http.drzet('LoginPublisherAccountById');

      final beh = svc.prihlasit(_dexA, 'spatne-heslo');
      await drzeni.odeslano.future;
      await svc.clearCredentials();
      dex.odmitnout = true; // pozdní odpověď = špatné údaje
      drzeni.pustit.complete();

      expect(await beh, VysledekPrihlaseniCgm.zahozeno);
      expect(svc.lastError, isNull);
    });

    test(
        'T3c injection.dart: startovní blok Dexcom zachytí epochu PŘED '
        'přihlášením a zahozené ⛔ zapíše jako selhání (banner)', () {
      final s = File('lib/injection.dart').readAsStringSync();
      final epocha =
          s.indexOf('final epochaStartuDex = dexcomService.epochaRelace');
      final login = s.indexOf('dexcomService.login(dexUser');
      final vetev = s.indexOf(
        '!ok && !dexcomService.epochaPlati(epochaStartuDex)',
      );
      final banner = s.indexOf('PrefKeys.dexcomLoginFailedAt,');
      final poller = s.indexOf('dexcomService.startPolling()');
      expect(epocha, greaterThan(0));
      expect(epocha, lessThan(login));
      expect(vetev, greaterThan(login));
      expect(vetev, lessThan(poller));
      expect(vetev, lessThan(banner));
    });

    test(
        'T6 ⭐ připojení A předběhnuté přepnutím a připojením B ⇒ ⛔ nezastaví '
        'poller ani nesmaže relaci B', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final svc = DexcomShareService(dio: _dio(http, ''), glucoseDao: _FakeDao())
        ..alarmSink = _zaznam(<double>[]);
      final drzeni = http.drzet('LoginPublisherAccountById');

      final pripojeniA = svc.connect(_dexA, 'heslo-A');
      await drzeni.odeslano.future;
      AccountScope.bumpGeneration('test-logout');
      await svc.clearCredentials();
      AccountScope.bumpGeneration('test-login-B');
      expect(await svc.connect(_dexB, 'heslo-B'), isTrue);
      drzeni.pustit.complete();
      final okA = await pripojeniA;
      final bezi = svc.isPolling;
      final prihlasen = svc.isLoggedIn;
      svc.stopPolling();

      // Dnes: session A ⇒ VINT-01 `_prerusenoZmenouUctu` ⇒ zastaví poller
      // a smaže session B ⇒ B bez CGM ⇒ SPADNE.
      expect(okA, isFalse);
      expect(bezi, isTrue, reason: '⛔ CGM účtu B se nesmí zastavit');
      expect(prihlasen, isTrue);
    });

    // ── Pozitivní kontroly (projdou dnes i po opravě) ──────────────────
    test('P1 relogin TÉHOŽ účtu po vypršení ⇒ body se vloží a alarm zazní',
        () async {
      final dex = _DexcomNaOko();
      final dao = _FakeDao();
      final alarmy = <double>[];
      final svc = DexcomShareService(
        dio: _dio(_Http(dex.route), ''),
        glucoseDao: dao,
      )..alarmSink = _zaznam(alarmy);

      expect(await svc.login(_dexA, 'heslo-A'), isTrue);
      dex.vyprsele.add('sesA1');
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dex.prihlaseni, <String>['A', 'A']);
      expect(dao.hodnoty, <Matcher>[closeTo(_hodnotaA, 1e-9)]);
      expect(alarmy, <Matcher>[closeTo(_hodnotaA, 1e-9)]);
    });

    test(
        'P1b špatné údaje BEZ akce nad relací ⇒ „selhalo" + lastError '
        '(červený banner v injection.dart zůstává)', () async {
      final dex = _DexcomNaOko()..odmitnout = true;
      final svc = DexcomShareService(dio: _dio(_Http(dex.route), ''));
      final epochaStartu = svc.epochaRelace;

      final v = await svc.prihlasit(_dexA, 'spatne-heslo');

      expect(v, VysledekPrihlaseniCgm.selhalo);
      expect(svc.lastError, 'Bad credentials');
      expect(
        svc.epochaPlati(epochaStartu),
        isTrue,
        reason: 'jen akce nad relací dělá výsledek zastaralým',
      );
    });

    test(
        'P2 🪤 odhlášení TÉHOŽ účtu během re-loginu (jen stopPolling, '
        'bez clearCredentials) ⇒ relace z re-loginu zůstane', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final dao = _FakeDao();
      final alarmy = <double>[];
      final svc = DexcomShareService(dio: _dio(http, ''), glucoseDao: dao)
        ..alarmSink = _zaznam(alarmy);

      expect(await svc.login(_dexA, 'heslo-A'), isTrue);
      dex.vyprsele.add('sesA1');
      final drzeni = http.drzet('LoginPublisherAccountById');
      final tik = svc.debugPollOnce();
      await drzeni.odeslano.future;
      svc.stopPolling(); // #190: odhlášení zastaví poller, údaje drží
      AccountScope.bumpGeneration('test-logout');
      drzeni.pustit.complete();
      await tik;
      final prihlasenPoReloginu = svc.isLoggedIn;

      AccountScope.bumpGeneration('test-login-stejny-ucet');
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(prihlasenPoReloginu, isTrue, reason: '⛔ správná relace zahozena');
      expect(dex.prihlaseni, <String>['A', 'A'], reason: 'bez dalšího loginu');
      expect(dao.hodnoty, <Matcher>[closeTo(_hodnotaA, 1e-9)]);
      expect(alarmy, <Matcher>[closeTo(_hodnotaA, 1e-9)]);
    });

    test(
        'P3 🪤 account_id_changed během re-loginu téhož účtu (past R1) ⇒ '
        'relace zůstane a další tik zapíše', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final dao = _FakeDao();
      final alarmy = <double>[];
      final svc = DexcomShareService(dio: _dio(http, ''), glucoseDao: dao)
        ..alarmSink = _zaznam(alarmy);

      expect(await svc.login(_dexA, 'heslo-A'), isTrue);
      dex.vyprsele.add('sesA1');
      final drzeni = http.drzet('LoginPublisherAccountById');
      final tik = svc.debugPollOnce();
      await drzeni.odeslano.future;
      AccountScope.bumpGeneration('account_id_changed');
      drzeni.pustit.complete();
      await tik;
      final prihlasen = svc.isLoggedIn;
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(prihlasen, isTrue);
      expect(dex.prihlaseni, <String>['A', 'A']);
      expect(dao.hodnoty, <Matcher>[closeTo(_hodnotaA, 1e-9)]);
      expect(alarmy, <Matcher>[closeTo(_hodnotaA, 1e-9)]);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ LibreLinkUp', () {
    test(
        'T4 ⭐ auto re-login A drží → přepnutí účtu → připojení B → pustit A '
        '⇒ token, hlavičky i zrcadlo pro pozadí patří B', () async {
      final abbott = _AbbottNaOko();
      final http = _Http(abbott.route);
      final dio = _dio(http, _euBase);
      final svc = LibreLinkUpService(dio: dio)
        ..alarmSink = _zaznam(<double>[])
        ..credentialsProvider = () async => (_emailA, 'heslo-A');
      final drzeni = http.drzet('/llu/auth/login');

      final tik = svc.debugPollOnce(); // bez tokenu ⇒ tichý re-login A
      await drzeni.odeslano.future;
      AccountScope.bumpGeneration('test-logout');
      await svc.clearCredentials();
      AccountScope.bumpGeneration('test-login-B');
      final r = await svc.connectWithResult(_emailB, 'heslo-B');
      expect(r.ok, isTrue);
      drzeni.pustit.complete();
      await tik;
      svc.stopPolling();

      // Dnes: tok_A v paměti, v hlavičkách i v zrcadle pro pozadí ⇒ SPADNE.
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(LibreLinkUpService.prefBgAuthToken), 'tok_B');
      expect(dio.options.headers['authorization'], 'Bearer tok_B');
      expect(dio.options.headers['login-id'], _emailB);
      expect(
        prefs.getString(LibreLinkUpService.prefBgPatientId),
        'pacient-B',
      );
      expect(svc.isLoggedIn, isTrue);
    });

    test(
        'T4b ⭐ auto re-login A drží → jen přepnutí účtu (clearCredentials) '
        '⇒ nic se nezapíše', () async {
      final abbott = _AbbottNaOko();
      final http = _Http(abbott.route);
      final dio = _dio(http, _euBase);
      final svc = LibreLinkUpService(dio: dio)
        ..alarmSink = _zaznam(<double>[])
        ..credentialsProvider = () async => (_emailA, 'heslo-A');
      final drzeni = http.drzet('/llu/auth/login');

      final tik = svc.debugPollOnce();
      await drzeni.odeslano.future;
      AccountScope.bumpGeneration('test-logout');
      await svc.clearCredentials();
      drzeni.pustit.complete();
      await tik;
      svc.stopPolling();

      // Dnes: token A + zrcadlo zapsané do „uklizené" služby ⇒ SPADNE.
      final prefs = await SharedPreferences.getInstance();
      expect(svc.isLoggedIn, isFalse);
      expect(prefs.getString(LibreLinkUpService.prefBgAuthToken), isNull);
      expect(dio.options.headers.containsKey('authorization'), isFalse);
      expect(svc.lastError, isNull);
    });

    test(
        'T4c ⭐ zahozený re-login ⛔ spotřebuje 10min odklad ⇒ účet B se '
        'přihlásí hned při dalším tiku', () async {
      final abbott = _AbbottNaOko();
      final http = _Http(abbott.route);
      final dio = _dio(http, _euBase);
      var udaje = (_emailA, 'heslo-A');
      final svc = LibreLinkUpService(dio: dio)
        ..alarmSink = _zaznam(<double>[])
        ..credentialsProvider = () async => udaje;
      final drzeni = http.drzet('/llu/auth/login');

      final tik = svc.debugPollOnce();
      await drzeni.odeslano.future;
      AccountScope.bumpGeneration('test-logout');
      await svc.clearCredentials();
      AccountScope.bumpGeneration('test-login-B');
      udaje = (_emailB, 'heslo-B'); // B uložil své údaje (bez connect)
      drzeni.pustit.complete();
      await tik;

      await svc.debugPollOnce(); // další tik
      svc.stopPolling();

      // Dnes: token A v paměti ⇒ re-login B se nekoná ⇒ SPADNE.
      expect(abbott.prihlaseni, <String>[_emailA, _emailB]);
      expect(dio.options.headers['authorization'], 'Bearer tok_B');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(LibreLinkUpService.prefBgAuthToken), 'tok_B');
    });

    test(
        'T5 ⭐ odpověď A = přesměrování regionu, drží → připojení B ⇒ '
        '⛔ adresa regionu A ani další přihlášení A', () async {
      final abbott = _AbbottNaOko()..presmerovatA = true;
      final http = _Http(abbott.route);
      final dio = _dio(http, _euBase);
      final svc = LibreLinkUpService(dio: dio)..alarmSink = _zaznam(<double>[]);
      final drzeni = http.drzet('/llu/auth/login');

      final a = svc.login(_emailA, 'heslo-A');
      await drzeni.odeslano.future;
      final r = await svc.connectWithResult(_emailB, 'heslo-B');
      expect(r.ok, isTrue);
      drzeni.pustit.complete();
      final okA = await a;
      svc.stopPolling();

      // Dnes: baseUrl ⇒ api-us + rekurzivní login A ⇒ token A ⇒ SPADNE.
      expect(okA, isFalse);
      expect(dio.options.baseUrl, _euBase);
      expect(abbott.prihlaseni.where((e) => e == _emailA), hasLength(1));
      expect(dio.options.headers['authorization'], 'Bearer tok_B');
    });

    test(
        'T7 ⭐ připojení A předběhnuté přepnutím a připojením B ⇒ ⛔ odhlášení '
        'ani zastavení polleru B', () async {
      final abbott = _AbbottNaOko();
      final http = _Http(abbott.route);
      final dio = _dio(http, _euBase);
      final svc = LibreLinkUpService(dio: dio)..alarmSink = _zaznam(<double>[]);
      final drzeni = http.drzet('/llu/auth/login');

      final pripojeniA = svc.connectWithResult(_emailA, 'heslo-A');
      await drzeni.odeslano.future;
      AccountScope.bumpGeneration('test-logout');
      await svc.clearCredentials();
      AccountScope.bumpGeneration('test-login-B');
      expect((await svc.connectWithResult(_emailB, 'heslo-B')).ok, isTrue);
      drzeni.pustit.complete();
      final rA = await pripojeniA;
      final bezi = svc.isPolling;
      final prihlasen = svc.isLoggedIn;
      svc.stopPolling();

      // Dnes: VINT-01 `_prerusenoZmenouUctu` ⇒ logout() ⇒ token i poller
      // účtu B pryč ⇒ SPADNE.
      expect(rA.outcome, LluConnectOutcome.accountChanged);
      expect(bezi, isTrue, reason: '⛔ CGM účtu B se nesmí zastavit');
      expect(prihlasen, isTrue);
      expect(dio.options.headers['authorization'], 'Bearer tok_B');
    });

    test('P4 401 na grafu ⇒ re-login TÝMIŽ údaji ⇒ poller pokračuje a zapíše',
        () async {
      final abbott = _AbbottNaOko()
        ..graf = _grafLibre(
          6.2,
          _ted().subtract(const Duration(minutes: 1)),
        );
      final dao = _FakeDao();
      final svc = LibreLinkUpService(
        dio: _dio(_Http(abbott.route), _euBase),
        glucoseDao: dao,
      )
        ..alarmSink = _zaznam(<double>[])
        ..credentialsProvider = () async => (_emailA, 'heslo-A');

      expect(await svc.login(_emailA, 'heslo-A'), isTrue);
      expect(await svc.fetchConnections(), isTrue);
      abbott.grafVyprsel = 1;
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(abbott.prihlaseni, <String>[_emailA, _emailA]);
      expect(dao.hodnoty, <double>[6.2]);
      expect(svc.isLoggedIn, isTrue);
    });
  });
}
