// ════════════════════════════════════════════════════════════════════════
// ⭐ Z-1 (revize `docs/tester1/zaznamy/REVIZE-B8-MOBIL.md` + audit
// `docs/audit-overeni-2026-10-01/`, rozhodnutí majitele 1. 10. 2026:
// „opravit") — auto re-login, který začne AŽ BĚHEM připojování jiného CGM
// účtu, ⛔ nesmí relaci vrátit na starý účet.
//
// ⭐ Modelová situace: telefon čte Dexcom účtu A. Uživatel připojuje účet B.
// Přesně během 1–2 s přihlašování B vyprší session A a tik pollera se
// potichu přihlásí ZNOVU k A — se starými údaji, ale už s NOVOU epochou
// (ta chrání jen přihlášení začatá PŘED připojením). Doběhne-li A až po B,
// telefon dál čte Dexcom A a počítá z něj alarmy, i když UI hlásí „B".
//
// Po opravě: čítač „připojení běží" ⇒ auto re-login se během připojení
// vynechá (⛔ bez 5/10min odkladu, další tik za 60 s).
// 🪤 Pojistky: neúspěšné připojení ani dvě současná připojení ⛔ nesmí
// vyřadit legitimní re-login (čítač se snižuje ve `finally`).
//
// Proti kódu PŘED opravou padají Z1-D a Z1-L; Z1-D2, Z1-D3, Z1-L2 jsou
// pojistky a procházejí i předtím.
//
//     cd mobile && flutter test test/core/services/cgm_z1_relogin_behem_pripojeni_2026_10_01_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';

// ─── HTTP na oko (zkopírováno z b8_cgm_relace_zmena_uctu_2026_10_test) ────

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

/// Počká, až tik buď pošle přihlášení (zachytí ho [d]), nebo doběhne.
Future<void> _prihlaseniNeboKonec(_Drzeni d, Future<void> tik) =>
    Future.any(<Future<void>>[d.odeslano.future, tik]);

// ─── Lokální DB na oko ───────────────────────────────────────────────────

GlucoseReadingRow _row(String source, double value, DateTime ts, int userId) =>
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
        entry.userId.value,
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

  /// Pořadí přihlášení podle účtu (`A` / `B`) — v pořadí ODPOVĚDÍ.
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

// ─── LibreLinkUp na oko: dva účty, člověk podle tokenu ───────────────────

const String _emailA = 'a@example.com';
const String _emailB = 'b@example.com';
const String _euBase = 'https://api-eu.libreview.io';

class _AbbottNaOko {
  /// Přihlášení (e-maily) v pořadí ODPOVĚDÍ.
  final List<String> prihlaseni = <String>[];

  /// `true` ⇒ přihlášení účtu B selže (401).
  bool odmitnoutB = false;

  (int, Object?) route(RequestOptions o) {
    if (o.path.endsWith('/llu/auth/login')) {
      final telo = jsonDecode(o.data as String) as Map<String, dynamic>;
      final email = telo['email'] as String;
      prihlaseni.add(email);
      final ucet = email == _emailB ? 'B' : 'A';
      if (ucet == 'B' && odmitnoutB) return (401, <String, dynamic>{});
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
    return (404, <String, dynamic>{});
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ Dexcom Share', () {
    test(
        'Z1-D ⭐ re-login A začne AŽ BĚHEM connect(B) a doběhne po B ⇒ '
        'do DB, streamu i alarmu jen glykémie B', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final dao = _FakeDao();
      final alarmy = <double>[];
      final svc = DexcomShareService(dio: _dio(http, ''), glucoseDao: dao)
        ..alarmSink = _zaznam(alarmy);

      expect(await svc.login(_dexA, 'heslo-A'), isTrue);

      // 1) Připojení B: přihlášení B visí na síti.
      final drzeniB = http.drzet('LoginPublisherAccountById');
      final pripojeniB = svc.connect(_dexB, 'heslo-B');
      await drzeniB.odeslano.future;

      // 2) AŽ TEĎ vyprší session A a tik pollera se zkusí přihlásit znovu.
      dex.vyprsele.add('sesA1');
      final drzeniA = http.drzet('LoginPublisherAccountById');
      final tik = svc.debugPollOnce();
      await _prihlaseniNeboKonec(drzeniA, tik);

      // 3) B doběhne první, A (pokud vůbec začalo) až po něm.
      drzeniB.pustit.complete();
      expect(await pripojeniB, isTrue);
      drzeniA.pustit.complete();
      await tik;
      await svc.debugPollOnce(); // další tik
      svc.stopPolling();

      // Dnes: re-login A má novou epochu ⇒ session A ⇒ 3,0 (A) do DB
      // a do hypo alarmu, i když je připojený B ⇒ SPADNE.
      expect(dex.prihlaseni, <String>['A', 'B'],
          reason: '⛔ během připojení B se nesmí přihlašovat staré A',);
      expect(dao.hodnoty, isNotEmpty);
      expect(
        dao.hodnoty,
        everyElement(closeTo(_hodnotaB, 1e-9)),
        reason: '⛔ glykémie účtu A po připojení B',
      );
      expect(alarmy, isNot(contains(closeTo(_hodnotaA, 1e-9))));
      expect(dex.cteniSession.last, startsWith('sesB'));
      expect(svc.isLoggedIn, isTrue);
    });

    test(
        'Z1-D2 🪤 NEúspěšné připojení B ⇒ re-login starého účtu funguje '
        'hned při dalším tiku (čítač se uvolnil)', () async {
      final dex = _DexcomNaOko();
      final dao = _FakeDao();
      final svc = DexcomShareService(
        dio: _dio(_Http(dex.route), ''),
        glucoseDao: dao,
      )..alarmSink = _zaznam(<double>[]);

      expect(await svc.login(_dexA, 'heslo-A'), isTrue);
      dex.odmitnout = true;
      expect(await svc.connect(_dexB, 'spatne-heslo'), isFalse);
      dex.odmitnout = false;

      dex.vyprsele.add('sesA1');
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dex.prihlaseni.last, 'A', reason: '⛔ polling A nesmí umřít');
      expect(svc.isLoggedIn, isTrue);
      expect(dao.hodnoty, <Matcher>[closeTo(_hodnotaA, 1e-9)]);
    });

    test(
        'Z1-D3 🪤 dvě současná připojení ⇒ po doběhnutí obou se vypršelá '
        'session znovu přihlásí (čítač ⛔ nezůstane viset)', () async {
      final dex = _DexcomNaOko();
      final http = _Http(dex.route);
      final svc = DexcomShareService(dio: _dio(http, ''), glucoseDao: _FakeDao())
        ..alarmSink = _zaznam(<double>[]);

      final drzeni = http.drzet('LoginPublisherAccountById');
      final prvni = svc.connect(_dexB, 'heslo-B');
      await drzeni.odeslano.future;
      expect(await svc.connect(_dexB, 'heslo-B'), isTrue); // druhé předběhne
      drzeni.pustit.complete();
      expect(await prvni, isFalse, reason: 'předběhnuté připojení');

      final loginyB = dex.prihlaseni.where((u) => u == 'B').length;
      dex.vyprsele.add('sesB1');
      await svc.debugPollOnce();
      svc.stopPolling();

      // `greaterThan`, ⛔ ne `loginyB + 1`: `connect` spouští `startPolling()`,
      // jehož první tik běží souběžně (bez `await`) a po vypršení sesB1 se
      // může přihlásit taky (naměřeno 4 místo 3, 1. 10. 2026). Pojistka
      // tvrdí jen to podstatné: čítač nezůstal viset ⇒ re-login PROBĚHL.
      expect(
        dex.prihlaseni.where((u) => u == 'B').length,
        greaterThan(loginyB),
        reason: '⛔ čítač „připojení běží" zůstal viset ⇒ CGM bez re-loginu',
      );
      expect(svc.isLoggedIn, isTrue);
      expect(dex.cteniSession.last, startsWith('sesB'));
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ LibreLinkUp', () {
    test(
        'Z1-L ⭐ re-login A (údaje z úložiště) začne AŽ BĚHEM připojení B '
        'a doběhne po B ⇒ token, hlavičky i zrcadlo patří B', () async {
      final abbott = _AbbottNaOko();
      final http = _Http(abbott.route);
      final dio = _dio(http, _euBase);
      // SettingsCubit ukládá údaje B až PO připojení ⇒ v úložišti je A.
      final svc = LibreLinkUpService(dio: dio)
        ..alarmSink = _zaznam(<double>[])
        ..credentialsProvider = () async => (_emailA, 'heslo-A');

      final drzeniB = http.drzet('/llu/auth/login');
      final pripojeniB = svc.connectWithResult(_emailB, 'heslo-B');
      await drzeniB.odeslano.future;

      final drzeniA = http.drzet('/llu/auth/login');
      final tik = svc.debugPollOnce(); // bez tokenu ⇒ tichý re-login
      await _prihlaseniNeboKonec(drzeniA, tik);

      drzeniB.pustit.complete();
      expect((await pripojeniB).ok, isTrue);
      drzeniA.pustit.complete();
      await tik;
      svc.stopPolling();

      // Dnes: re-login A s novou epochou ⇒ tok_A ⇒ SPADNE.
      final prefs = await SharedPreferences.getInstance();
      expect(abbott.prihlaseni, <String>[_emailB],
          reason: '⛔ během připojení B se nesmí přihlašovat staré A',);
      expect(dio.options.headers['authorization'], 'Bearer tok_B');
      expect(prefs.getString(LibreLinkUpService.prefBgAuthToken), 'tok_B');
      expect(svc.isLoggedIn, isTrue);
    });

    test(
        'Z1-L2 🪤 NEúspěšné připojení B ⇒ další tik se přihlásí uloženými '
        'údaji hned (⛔ bez 10min odkladu)', () async {
      final abbott = _AbbottNaOko()..odmitnoutB = true;
      final dio = _dio(_Http(abbott.route), _euBase);
      final svc = LibreLinkUpService(dio: dio)
        ..alarmSink = _zaznam(<double>[])
        ..credentialsProvider = () async => (_emailA, 'heslo-A');

      expect((await svc.connectWithResult(_emailB, 'spatne')).ok, isFalse);
      await svc.debugPollOnce();
      svc.stopPolling();

      expect(abbott.prihlaseni, <String>[_emailB, _emailA]);
      expect(dio.options.headers['authorization'], 'Bearer tok_A');
      expect(svc.isLoggedIn, isTrue);
    });
  });
}
