// ════════════════════════════════════════════════════════════════════════
// 🔴 R1-C / RUN4-DEX (run6, 3. 11. 2026) — Dexcom Share PŘÍMO v telefonu
// i na pozadí, „stejně jako Libre" (majitel: *„dej i ten dexcom aby byl
// stejny jako libre"*). + K-F9D-1 horní mez opakování a odklad.
//
// ⭐ Modelová situace: Dexcom-only uživatel spí, NÁŠ server spadne (výpadek
// proudu u domácího serveru). Dřív: smyčka na pozadí brala Dexcom JEN ze
// serveru ⇒ žádný alarm GlucoBite. Teď: telefon si Dexcom Share přečte sám,
// server je záloha.
//
// Plán testů z návrhu `R1-NAVRH-ALARMY-BEZ-SERVERU.md` §5: T1 (klient +
// parsování), T2 (Dexcom-only bez serveru má lokální zdroj), T5 (dedup
// popředí × pozadí × server), T6 (odklad po odmítnutém hesle, sdílený
// s popředím; síť bez odkladu), T7 (přepnutí účtu ⇒ ⛔ přihlášení starými
// údaji), T10 (oblasti / hosty). ⛔ Žádný skutečný účet — HTTP je na oko.
//
// „Dnes spadne": soubor `dexcom_pozadi.dart` ani `maLokalniZdrojCgm`
// / `zapisStavDexcomuPrimo` před run6 neexistují (nepřeloží se) a popředí
// sdílený odklad nečte (test F-1 by spadl).
//
//     .\scripts\gb.ps1 mobil
// ════════════════════════════════════════════════════════════════════════
import 'dart:convert';
import 'dart:io' show SocketException;
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/dexcom_pozadi.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/presentation/pages/settings/settings_page.dart'
    show bgMonitorErrorLabel;

const _udajeA = DexcomUdajePozadi(
  uzivatel: 'pacient-a-na-oko',
  heslo: 'heslo-na-oko-A',
  oblast: 'ous',
);
const _udajeB = DexcomUdajePozadi(
  uzivatel: 'pacient-b-na-oko',
  heslo: 'heslo-na-oko-B',
  oblast: 'ous',
);

/// Dexcom Share na oko (⛔ síť). Počítá požadavky podle druhu.
class _DexcomNaOko {
  int krok1 = 0;
  int krok2 = 0;
  int cteni = 0;
  final List<Uri> uri = <Uri>[];
  final List<String> tela = <String>[];

  /// Co vrátí přihlášení (krok 2): `null` ⇒ platná session.
  http.Response? odpovedPrihlaseni;

  /// Výjimka při přihlášení (výpadek sítě).
  Object? vyjimkaPrihlaseni;

  /// Session, které Dexcom hlásí jako vypršelé.
  final Set<String> vyprsele = <String>{};

  /// Všechny nové session hned vyprší (test horní meze).
  bool vseVyprsi = false;

  /// Tělo čtení (výchozí: 2 body).
  String teloCteni = '';

  int _n = 0;

  MockClient klient() => MockClient((req) async {
        uri.add(req.url);
        tela.add(req.body);
        final p = req.url.path;
        if (p.endsWith('/General/AuthenticatePublisherAccount')) {
          krok1++;
          return http.Response('"aaaaaaaa-1111-2222-3333-444444444444"', 200);
        }
        if (p.endsWith('/General/LoginPublisherAccountById')) {
          krok2++;
          final v = vyjimkaPrihlaseni;
          if (v != null) throw v;
          final o = odpovedPrihlaseni;
          if (o != null) return o;
          _n++;
          final ses = 'bbbbbbbb-0000-0000-0000-00000000000$_n';
          if (vseVyprsi) vyprsele.add(ses);
          return http.Response('"$ses"', 200);
        }
        if (p.endsWith('/Publisher/ReadPublisherLatestGlucoseValues')) {
          cteni++;
          final ses = req.url.queryParameters['sessionId'];
          if (ses == null || vyprsele.contains(ses)) {
            return http.Response('{"Code":"SessionIdNotFound"}', 500);
          }
          return http.Response(teloCteni, 200);
        }
        return http.Response('', 404);
      });

  int get pozadavku => uri.length;
}

/// Dva body Dexcomu: 3,0 mmol/L (54 mg/dL) před 1 min a 3,5 před 6 min.
String _dvaBody(DateTime ted) {
  final a = ted.subtract(const Duration(minutes: 1)).millisecondsSinceEpoch;
  final b = ted.subtract(const Duration(minutes: 6)).millisecondsSinceEpoch;
  return jsonEncode(<Map<String, Object>>[
    <String, Object>{'WT': 'Date($b)', 'Value': 63, 'Trend': 'Flat'},
    <String, Object>{'WT': 'Date($a)', 'Value': 54, 'Trend': 'SingleDown'},
  ]);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late SharedPreferences prefs;
  late DateTime ted;

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    prefs = await SharedPreferences.getInstance();
    ted = DateTime.utc(2026, 11, 3, 3, 0);
    DexcomPozadiKlient.debugZapomenRelaci();
  });

  Future<DexcomPozadiVysledek> nacti(
    _DexcomNaOko dex, {
    DexcomUdajePozadi udaje = _udajeA,
    Future<bool> Function()? smiPrihlasit,
  }) =>
      DexcomPozadiKlient.nacti(
        udaje: udaje,
        prefs: prefs,
        klient: dex.klient(),
        smiPrihlasit: smiPrihlasit,
        hodiny: () => ted,
      );

  group('T1 parsování odpovědi Share (stejná pravidla jako popředí)', () {
    test('T1-1 dva body mg/dL ⇒ mmol/L, UTC čas, dexcom_{epoch}, newest-first',
        () {
      final out = DexcomPozadiKlient.parsujCteni(_dvaBody(ted), ted: ted)!;
      expect(out, hasLength(2));
      final epoch =
          ted.subtract(const Duration(minutes: 1)).millisecondsSinceEpoch ~/
              1000;
      expect(out.first['value'], closeTo(3.0, 1e-9));
      expect(out.first['source'], 'dexcom_share');
      expect(out.first['idempotency_key'], 'dexcom_$epoch');
      expect(
        DateTime.parse(out.first['timestamp'] as String),
        DateTime.fromMillisecondsSinceEpoch(epoch * 1000, isUtc: true),
      );
      expect(out.last['value'], closeTo(3.5, 1e-9));
    });

    test('T1-2 rozbitá odpověď ⇒ null (kód), ⛔ výjimka; prázdná ⇒ []', () {
      expect(DexcomPozadiKlient.parsujCteni('<html>', ted: ted), isNull);
      expect(DexcomPozadiKlient.parsujCteni('{"a":1}', ted: ted), isNull);
      expect(DexcomPozadiKlient.parsujCteni('', ted: ted), isEmpty);
      expect(DexcomPozadiKlient.parsujCteni('[]', ted: ted), isEmpty);
    });

    test('T1-3 neplatné hodnoty a body > 15 min v budoucnosti se zahodí', () {
      final budouci =
          ted.add(const Duration(minutes: 20)).millisecondsSinceEpoch;
      final ok = ted.millisecondsSinceEpoch;
      final telo = jsonEncode(<Map<String, Object>>[
        <String, Object>{'WT': 'Date($ok)', 'Value': 0},
        <String, Object>{'WT': 'Date($ok)', 'Value': 9000},
        <String, Object>{'WT': 'nesmysl', 'Value': 100},
        <String, Object>{'WT': 'Date($budouci)', 'Value': 100},
        <String, Object>{'WT': '/Date($ok+0000)/', 'Value': 90},
      ]);
      final out = DexcomPozadiKlient.parsujCteni(telo, ted: ted)!;
      expect(out, hasLength(1));
      expect(out.single['value'], closeTo(5.0, 1e-9));
    });
  });

  group('T10 oblasti ⇒ oficiální hosty Dexcom Share (shodné s popředím)', () {
    test('ous / us / jp / neznámá ⇒ ous', () {
      expect(DexcomPozadiKlient.hostProOblast('ous'),
          'https://shareous1.dexcom.com',);
      expect(DexcomPozadiKlient.hostProOblast('us'),
          'https://share2.dexcom.com',);
      expect(DexcomPozadiKlient.hostProOblast('jp'),
          'https://share.dexcom.jp',);
      expect(DexcomPozadiKlient.hostProOblast('xx'),
          'https://shareous1.dexcom.com',);
      expect(DexcomPozadiKlient.hostProOblast(null),
          'https://shareous1.dexcom.com',);
    });
  });

  group('T1 / T2 přímé čtení na pozadí', () {
    test('T2-1 přihlášení + čtení ⇒ 2 body, jen hosty Dexcomu, krátké okno',
        () async {
      final dex = _DexcomNaOko()..teloCteni = _dvaBody(ted);
      final v = await nacti(dex);
      expect(v.uspech, isTrue);
      expect(v.cteni.first['value'], closeTo(3.0, 1e-9));
      expect(dex.krok1, 1);
      expect(dex.krok2, 1);
      expect(dex.cteni, 1);
      for (final u in dex.uri) {
        expect(u.host, 'shareous1.dexcom.com',
            reason: '⛔ údaje nikam jinam než na Dexcom Share',);
        expect(u.scheme, 'https');
      }
      final cteniUri = dex.uri.last;
      expect(cteniUri.queryParameters['minutes'], '60');
      expect(cteniUri.queryParameters['maxCount'], '12');
      // applicationId shodné s popředím / pydexcom.
      expect(dex.tela.first,
          contains('d89443d2-327c-4a6f-89e5-496bbb0317db'),);
    });

    test('T2-2 další cyklus použije session z paměti (⛔ nové přihlášení)',
        () async {
      final dex = _DexcomNaOko()..teloCteni = _dvaBody(ted);
      await nacti(dex);
      final v = await nacti(dex);
      expect(v.uspech, isTrue);
      expect(dex.krok2, 1, reason: 'session se drží (méně přihlášení)');
      expect(dex.cteni, 2);
    });

    test('T2-3 vypršelá session ⇒ JEDNO přihlášení + jedno čtení navíc',
        () async {
      final dex = _DexcomNaOko()..teloCteni = _dvaBody(ted);
      await nacti(dex);
      dex.vyprsele.add('bbbbbbbb-0000-0000-0000-000000000001');
      final v = await nacti(dex);
      expect(v.uspech, isTrue);
      expect(dex.krok2, 2);
      expect(dex.cteni, 3);
    });

    test(
        'T2-4 K-F9D-1 horní mez: session hned zase neplatná ⇒ konec cyklu '
        '(≤ 1 přihlášení, ≤ 2 čtení, ⛔ smyčka)', () async {
      final dex = _DexcomNaOko()
        ..teloCteni = _dvaBody(ted)
        ..vseVyprsi = true;
      final v = await nacti(dex);
      expect(v.uspech, isFalse);
      expect(v.kod, DexcomPozadiKlient.kodRelace);
      expect(dex.krok2, DexcomPozadiKlient.maxPrihlaseniZaCyklus);
      expect(dex.cteni, lessThanOrEqualTo(DexcomPozadiKlient.maxCteniZaCyklus));
      expect(dex.pozadavku, lessThanOrEqualTo(4));
    });

    test('T2-5 prázdná odpověď ⇒ dexcom_no_data (⛔ stará hodnota jako nová)',
        () async {
      final dex = _DexcomNaOko()..teloCteni = '[]';
      final v = await nacti(dex);
      expect(v.uspech, isFalse);
      expect(v.kod, DexcomPozadiKlient.kodBezDat);
      expect(v.cteni, isEmpty);
    });

    test('T2-6 výpadek Dexcomu HTTP 503 ⇒ kód, ⛔ výjimka ven', () async {
      final dex = _DexcomNaOko()
        ..odpovedPrihlaseni = http.Response('Service Unavailable', 503);
      final v = await nacti(dex);
      expect(v.kod, 'dexcom_http_503');
      expect(prefs.getInt(PrefKeys.dexcomOdmitnutoPocet), isNull,
          reason: 'výpadek Dexcomu ⛔ není špatné heslo ⇒ ⛔ odklad',);
    });

    test('T2-7 Dexcom-only bez NAŠEHO serveru má lokální zdroj (dřív ⛔)', () {
      expect(
        BackgroundCgmService.maLokalniZdrojCgm(
          libre: false,
          syai: false,
          dexcomPrimo: true,
        ),
        isTrue,
      );
      expect(
        BackgroundCgmService.maLokalniZdrojCgm(
          libre: false,
          syai: false,
          dexcomPrimo: false,
        ),
        isFalse,
        reason: 'bez údajů Dexcomu v telefonu jako dřív (konec bez serveru)',
      );
    });
  });

  group('T6 odklad po odmítnutí (K-F9D-1), síť bez odkladu (Z-5)', () {
    test('T6-1 délka odkladu 5 → 10 → 20 → 30 min (strop)', () {
      expect(DexcomOdklad.delka(0), Duration.zero);
      expect(DexcomOdklad.delka(1), const Duration(minutes: 5));
      expect(DexcomOdklad.delka(2), const Duration(minutes: 10));
      expect(DexcomOdklad.delka(3), const Duration(minutes: 20));
      expect(DexcomOdklad.delka(4), const Duration(minutes: 30));
      expect(DexcomOdklad.delka(50), DexcomOdklad.maxOdklad);
    });

    test('T6-2 klasifikace odmítnutí (kódy Dexcomu)', () {
      expect(
        DexcomPozadiKlient.klasifikujOdmitnuti(
          500,
          '{"Code":"AccountPasswordInvalid"}',
        ),
        DexcomPozadiKlient.kodOdmitnuto,
      );
      expect(
        DexcomPozadiKlient.klasifikujOdmitnuti(
          500,
          '{"Code":"SSO_AuthenticateMaxAttemptsExceeded"}',
        ),
        DexcomPozadiKlient.kodZamek,
      );
      // ⭐ RUN8 A17 / K6-5: 429 má vlastní kód (⛔ „není přihlášen“).
      expect(DexcomPozadiKlient.klasifikujOdmitnuti(429, ''),
          DexcomPozadiKlient.kodPrilisCasto,);
      expect(DexcomPozadiKlient.klasifikujOdmitnuti(503, 'Gateway'), isNull);
      expect(DexcomPozadiKlient.klasifikujOdmitnuti(504, ''), isNull);
    });

    test(
        'T6-3 ⭐ odmítnuté heslo ⇒ další cyklus ⛔ přihlášení (odklad), '
        'po odkladu zase pokus, druhé odmítnutí ⇒ 10 min', () async {
      final dex = _DexcomNaOko()
        ..odpovedPrihlaseni =
            http.Response('"00000000-0000-0000-0000-000000000000"', 200);
      final v1 = await nacti(dex);
      expect(v1.kod, DexcomPozadiKlient.kodOdmitnuto);
      expect(v1.odmitnuto, isTrue);
      final po1 = dex.pozadavku;

      ted = ted.add(const Duration(minutes: 4));
      final v2 = await nacti(dex);
      expect(v2.kod, DexcomPozadiKlient.kodOdklad);
      expect(v2.pocitatJakoChybu, isFalse);
      expect(dex.pozadavku, po1, reason: '⛔ dotaz na Dexcom během odkladu');

      ted = ted.add(const Duration(minutes: 2)); // 6 min po odmítnutí
      final v3 = await nacti(dex);
      expect(v3.kod, DexcomPozadiKlient.kodOdmitnuto);
      expect(dex.pozadavku, greaterThan(po1));
      expect(prefs.getInt(PrefKeys.dexcomOdmitnutoPocet), 2);

      ted = ted.add(const Duration(minutes: 9)); // < 10 min
      final po3 = dex.pozadavku;
      expect((await nacti(dex)).kod, DexcomPozadiKlient.kodOdklad);
      expect(dex.pozadavku, po3);
    });

    test('T6-4 výpadek sítě ⇒ dexcom_sit, ⛔ odklad (další cyklus zkusí hned)',
        () async {
      final dex = _DexcomNaOko()
        ..vyjimkaPrihlaseni = const SocketException('síť na oko je dole');
      final v = await nacti(dex);
      expect(v.kod, DexcomPozadiKlient.kodSit);
      expect(DexcomOdklad.jeVOdkladu(prefs, ted), isFalse);
      dex.vyjimkaPrihlaseni = null;
      dex.teloCteni = _dvaBody(ted);
      ted = ted.add(const Duration(minutes: 5));
      expect((await nacti(dex)).uspech, isTrue);
    });

    test('T6-5 úspěšné přihlášení odklad vynuluje', () async {
      await DexcomOdklad.zaznamenejOdmitnuti(
        prefs,
        ted.subtract(const Duration(hours: 2)),
      );
      final dex = _DexcomNaOko()..teloCteni = _dvaBody(ted);
      expect((await nacti(dex)).uspech, isTrue);
      expect(prefs.getInt(PrefKeys.dexcomOdmitnutoPocet), isNull);
      expect(prefs.getInt(PrefKeys.dexcomOdmitnutoAt), isNull);
    });

    test('T6-6 hodiny dozadu (čas odmítnutí v budoucnosti) ⇒ ⛔ věčný odklad',
        () async {
      await DexcomOdklad.zaznamenejOdmitnuti(
        prefs,
        ted.add(const Duration(days: 1)),
      );
      expect(DexcomOdklad.jeVOdkladu(prefs, ted), isFalse);
    });
  });

  group('T7 izolace účtů', () {
    test('T7-1 účet se změnil ⇒ ⛔ přihlášení starými údaji, ⛔ dotaz',
        () async {
      final dex = _DexcomNaOko()..teloCteni = _dvaBody(ted);
      final v = await nacti(dex, smiPrihlasit: () async => false);
      expect(v.kod, DexcomPozadiKlient.kodUcetZmenen);
      expect(dex.pozadavku, 0);
    });

    test('T7-2 session účtu A se ⛔ použije pro údaje B', () async {
      final dex = _DexcomNaOko()..teloCteni = _dvaBody(ted);
      await nacti(dex);
      expect(DexcomPozadiKlient.debugMaRelaci(_udajeA), isTrue);
      await nacti(dex, udaje: _udajeB);
      expect(dex.krok2, 2, reason: 'B se musí přihlásit vlastními údaji');
      expect(DexcomPozadiKlient.debugMaRelaci(_udajeA), isFalse);
      expect(DexcomPozadiKlient.debugMaRelaci(_udajeB), isTrue);
    });

    test('T7-3 údaje z trezoru: jen připojený Dexcom, chyba ⇒ null', () async {
      final trezor = <String, String>{
        'dexcom_connected': 'true',
        'dexcom_username': 'jmeno-na-oko',
        'dexcom_password': 'heslo-na-oko',
      };
      final u = await DexcomPozadiKlient.nactiUdaje(
        cti: (k) async => trezor[k],
      );
      expect(u, isNotNull);
      expect(u!.oblast, 'ous', reason: 'chybí oblast ⇒ výchozí ous');
      expect(u.toString(), isNot(contains('heslo-na-oko')),
          reason: '⛔ údaje do logu',);

      trezor['dexcom_connected'] = 'false';
      expect(
        await DexcomPozadiKlient.nactiUdaje(cti: (k) async => trezor[k]),
        isNull,
      );
      expect(
        await DexcomPozadiKlient.nactiUdaje(
          cti: (k) async => throw Exception('trezor na oko nejde číst'),
        ),
        isNull,
        reason: 'nečitelný trezor ⇒ jako dřív (server)',
      );
    });
  });

  group('T5 dedup: tentýž bod z telefonu i ze serveru ⇒ 1 alarm', () {
    test('přímé body Dexcomu jdou do TÉŽE brány jako popředí a server',
        () async {
      final primo = DexcomPozadiKlient.parsujCteni(_dvaBody(ted), ted: ted)!;
      final vyber = BackgroundCgmService.selectAlarmSeries(
        primo,
        preference: CgmSourcePreference.defaults,
        now: ted,
      );
      expect(vyber.sourceId, DexcomShareService.alarmSourceId);
      final ts = vyber.series.first.timestamp;

      // Pozadí přímo ⇒ projde.
      expect(
        await BackgroundCgmService.acceptAlarmReading(
          prefs,
          sourceId: vyber.sourceId,
          readingTimestamp: ts,
          now: ted,
        ),
        isTrue,
      );
      // Tentýž bod ze serveru / z popředí (stejný zdroj) ⇒ ⛔ druhý alarm.
      expect(
        await BackgroundCgmService.acceptAlarmReading(
          prefs,
          sourceId: DexcomShareService.alarmSourceId,
          readingTimestamp: ts,
          now: ted,
        ),
        isFalse,
      );
      // Novější bod ⇒ další vyhodnocení.
      expect(
        await BackgroundCgmService.acceptAlarmReading(
          prefs,
          sourceId: DexcomShareService.alarmSourceId,
          readingTimestamp: ts.add(const Duration(minutes: 5)),
          now: ted.add(const Duration(minutes: 6)),
        ),
        isTrue,
      );
    });
  });

  group('DK11 stav přímé cesty je vidět', () {
    test('odmítnuté heslo ⇒ příznak „Dexcom není přihlášen" (banner, id 41)',
        () async {
      await BackgroundCgmService.zapisStavDexcomuPrimo(
        prefs,
        const DexcomPozadiVysledek.chyba(DexcomPozadiKlient.kodOdmitnuto),
        ted: ted,
      );
      expect(prefs.getInt(PrefKeys.dexcomLoginFailedAt),
          ted.millisecondsSinceEpoch,);
    });

    test('výpadek sítě ⇒ ⛔ tvrdit „špatné heslo"', () async {
      await BackgroundCgmService.zapisStavDexcomuPrimo(
        prefs,
        const DexcomPozadiVysledek.chyba(DexcomPozadiKlient.kodSit),
        ted: ted,
      );
      expect(prefs.getInt(PrefKeys.dexcomLoginFailedAt), isNull);
    });

    test('úspěch ⇒ zhasne příznak a kód dexcom_*, ⛔ cizí kód (token)',
        () async {
      await prefs.setInt(PrefKeys.dexcomLoginFailedAt, 1);
      await prefs.setString('bg_last_error_code', 'dexcom_odmitnuto');
      final ok = DexcomPozadiVysledek.ok(
        DexcomPozadiKlient.parsujCteni(_dvaBody(ted), ted: ted)!,
      );
      await BackgroundCgmService.zapisStavDexcomuPrimo(prefs, ok, ted: ted);
      expect(prefs.getInt(PrefKeys.dexcomLoginFailedAt), isNull);
      expect(prefs.getString('bg_last_error_code'), isNull);

      await prefs.setString('bg_last_error_code', 'no_backend_token');
      await BackgroundCgmService.zapisStavDexcomuPrimo(prefs, ok, ted: ted);
      expect(prefs.getString('bg_last_error_code'), 'no_backend_token');
    });

    test('každý kód přímé cesty má lidský popis (⛔ holý kód)', () {
      for (final kod in <String>[
        DexcomPozadiKlient.kodOdmitnuto,
        DexcomPozadiKlient.kodZamek,
        DexcomPozadiKlient.kodPrilisCasto, // RUN8 A17
        DexcomPozadiKlient.kodOdklad,
        DexcomPozadiKlient.kodSit,
        DexcomPozadiKlient.kodBezDat,
        DexcomPozadiKlient.kodRelace,
        DexcomPozadiKlient.kodParse,
        DexcomPozadiKlient.kodVyjimka,
        DexcomPozadiKlient.kodUcetZmenen,
        'dexcom_http_503',
      ]) {
        final text = bgMonitorErrorLabel(kod);
        expect(text, isNot(kod), reason: kod);
        expect(text.toLowerCase(), contains('dexcom'), reason: kod);
      }
    });
  });

  group('F popředí sdílí odklad s pozadím (T6)', () {
    test(
        'F-1 ⭐ pozadí zaznamenalo odmítnuté heslo ⇒ popředí se ⛔ '
        'přihlašuje (dřív: další pokus hned)', () async {
      final dex = _DioDexcom();
      final svc = DexcomShareService(dio: Dio()..httpClientAdapter = dex);
      expect(await svc.login('uzivatel-na-oko', 'heslo-na-oko'), isTrue);
      final pokusy = dex.pokusyLogin;
      dex.vyprsele.add('sesA1');
      await DexcomOdklad.zaznamenejOdmitnuti(prefs, DateTime.now());

      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dex.pokusyLogin, pokusy,
          reason: '3 čtenáři téhož účtu ⇒ společný odklad (zámek účtu)',);
    });

    test('F-2 bez odkladu se popředí po vypršení session přihlásí jako dřív',
        () async {
      final dex = _DioDexcom();
      final svc = DexcomShareService(dio: Dio()..httpClientAdapter = dex);
      expect(await svc.login('uzivatel-na-oko', 'heslo-na-oko'), isTrue);
      final pokusy = dex.pokusyLogin;
      dex.vyprsele.add('sesA1');

      await svc.debugPollOnce();
      svc.stopPolling();

      expect(dex.pokusyLogin, greaterThan(pokusy));
      expect(svc.isLoggedIn, isTrue);
    });

    test('F-3 úspěšné ruční připojení odklad pozadí vynuluje', () async {
      await DexcomOdklad.zaznamenejOdmitnuti(prefs, DateTime.now());
      final dex = _DioDexcom();
      final svc = DexcomShareService(dio: Dio()..httpClientAdapter = dex);
      expect(await svc.connect('uzivatel-na-oko', 'heslo-na-oko'), isTrue);
      svc.stopPolling();
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(Duration.zero);
      expect(prefs.getInt(PrefKeys.dexcomOdmitnutoPocet), isNull);
    });
  });
}

/// Dexcom na oko pro popředí (Dio) — vzor `dexcom_z5_…_test.dart`.
class _DioDexcom implements HttpClientAdapter {
  int pokusyLogin = 0;
  final Set<String> vyprsele = <String>{};
  int _n = 0;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (options.path.contains('AuthenticatePublisherAccount')) {
      return _odpoved(200, '"aaaaaaaa-1111-2222-3333-444444444444"');
    }
    if (options.path.contains('LoginPublisherAccountById')) {
      pokusyLogin++;
      _n++;
      return _odpoved(200, '"sesA$_n"');
    }
    if (options.path.contains('ReadPublisherLatestGlucoseValues')) {
      final ses = options.queryParameters['sessionId'] as String?;
      if (ses == null || vyprsele.contains(ses)) {
        return _odpoved(500, '{"Code":"SessionIdNotFound"}');
      }
      return _odpoved(200, '[]');
    }
    return _odpoved(404, '');
  }

  ResponseBody _odpoved(int status, String telo) => ResponseBody.fromString(
        telo,
        status,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>['application/json'],
        },
      );

  @override
  void close({bool force = false}) {}
}
