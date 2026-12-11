// V4-C (audit 2026-09-23): průvodce wearables, hub „Moje zdroje dat",
// dlaždice Oura / Garmin, denní přehled z náramků, maskování e-mailu LLU.
//
// Nálezy: WST02, WST03, WST04, WST05, WST06, HUB01, HUB02, HUB03, MCG03.
// ⭐ Každý test popisuje SPRÁVNÉ chování a na kódu před V4-C spadne
// (proč — viz komentář u testu a záznam `vlny/zaznamy/V4-C.md`).
//
//   cd mobile && flutter test test/presentation/pruvodce_wearables_2026_09_2x_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/data/models/wearable_daily.dart';
import 'package:mobile/data/remote/data_sources_api_client.dart';
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/garmin/garmin_pair_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/wearables_step.dart';
import 'package:mobile/presentation/widgets/oura_connection_tile.dart';
import 'package:mobile/presentation/widgets/wearable_daily_section.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';

const _garmin = 'garmin';
const _oura = 'oura';
const _hc = 'health_connect';

// ─── pomocníci ────────────────────────────────────────────────────────────

/// Seznam zdrojů přes PRODUKČNÍ parser (⛔ ne ručně sestavený).
List<DataSource> _zdroje(Map<String, String?> zamery) =>
    DataSource.listFromResponse(<String, dynamic>{
      'sources': <dynamic>[
        for (final e in zamery.entries)
          <String, dynamic>{'key': e.key, 'label': e.key, 'intent': e.value},
      ],
    });

Map<String, dynamic> _telo(Map<String, String?> zamery) => <String, dynamic>{
      'sources': <dynamic>[
        for (final e in zamery.entries)
          <String, dynamic>{'key': e.key, 'label': e.key, 'intent': e.value},
      ],
    };

Map<String, String?> _zamery(List<DataSource> list) => <String, String?>{
      for (final s in list) s.key: s.intent?.wire,
    };

Map<String, dynamic> _v(num value, String source) => <String, dynamic>{
      'value': value,
      'source': source,
      'source_label': source,
    };

WearableDailyResponse _den(Map<String, dynamic> metrics) =>
    WearableDailyResponse.fromJson(<String, dynamic>{
      'days': <dynamic>[
        <String, dynamic>{'date': '2026-09-25', 'metrics': metrics},
      ],
      'sources': const <String, dynamic>{},
      'aggregation': const <String, dynamic>{},
      'missing': const <dynamic>[],
    });

/// Server na oko: každý požadavek čeká, až ho test „pustí" (řízené pořadí
/// odpovědí).
class _OdlozenyServer implements HttpClientAdapter {
  final List<RequestOptions> pozadavky = <RequestOptions>[];
  final List<Completer<Map<String, dynamic>>> odpovedi =
      <Completer<Map<String, dynamic>>>[];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    final c = Completer<Map<String, dynamic>>();
    pozadavky.add(options);
    odpovedi.add(c);
    final body = await c.future;
    return ResponseBody.fromString(
      jsonEncode(body),
      200,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

/// Abbott na oko: login vždy 401.
class _Abbott401 implements HttpClientAdapter {
  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async =>
      ResponseBody.fromString(
        '{"status":2}',
        401,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>['application/json'],
        },
      );

  @override
  void close({bool force = false}) {}
}

/// Oura API na oko — stavy se vydávají postupně, `null` = výjimka (server
/// neodpověděl).
class _FakeOura implements OuraApiClient {
  _FakeOura(this.stavy);

  final List<OuraStatus?> stavy;
  int _i = 0;

  @override
  Future<OuraStatus> getStatus() async {
    final s = stavy[_i < stavy.length ? _i : stavy.length - 1];
    _i++;
    if (s == null) throw StateError('server neodpověděl');
    return s;
  }

  @override
  Future<OuraSyncResult> triggerSync() async =>
      const OuraSyncResult(status: 'completed');

  /// Ostatní metody test nepotřebuje.
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Nech doběhnout rozjeté asynchronní kroky, dokud [hotovo] neplatí
/// (nejvýš 50 kol).
Future<void> _dokud(bool Function() hotovo) async {
  for (var i = 0; i < 50 && !hotovo(); i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

const _zdravaOura = OuraStatus(
  connected: true,
  expiresAt: '2026-10-01T00:00:00Z',
  grantedScopes: <String>['daily', 'heartrate', 'spo2'],
  spo2Authorized: true,
  needsReconnect: false,
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    WearableIntentCache.instance.debugSet(null);
  });

  // ─── WST02 ───────────────────────────────────────────────────────────────
  group('WST02 — výchozí stav ještě nepřišel', () {
    test('⭐ zaškrtnu jen Garmin ⇒ odejde JEN Garmin (Oura/HC se nepřepíšou)',
        () {
      // Nový telefon, GET ještě neodpověděl (baseline {}), uživatel klepne
      // na Garmin. 🪤 Dnes: Oura i Health Connect odejdou jako `dont_use`.
      final out = WearablesStepLogic.changesToSend(
        keys: const <String>[_garmin, _oura, _hc],
        baseline: const <String, String?>{},
        checked: const <String>{_garmin},
        none: false,
        touched: true,
        baselineKnown: false,
        touchedKeys: const <String>{_garmin},
      );
      expect(out, <String, String>{_garmin: 'use'});
    });

    test('„Nic z toho" je výslovný výrok ⇒ platí i bez výchozího stavu', () {
      final out = WearablesStepLogic.changesToSend(
        keys: const <String>[_garmin, _oura],
        baseline: const <String, String?>{},
        checked: const <String>{},
        none: true,
        touched: true,
        baselineKnown: false,
      );
      expect(out, <String, String>{_garmin: 'dont_use', _oura: 'dont_use'});
    });

    test('pojistka: se ZNÁMÝM výchozím stavem platí dosavadní pravidlo', () {
      // „nezaškrtnuté = nemám" — uživatel skutečný stav viděl.
      final out = WearablesStepLogic.changesToSend(
        keys: const <String>[_garmin, _oura],
        baseline: const <String, String?>{},
        checked: const <String>{_garmin},
        none: false,
        touched: true,
        touchedKeys: const <String>{_garmin},
      );
      expect(out, <String, String>{_garmin: 'use', _oura: 'dont_use'});
    });
  });

  // ─── WST03 ───────────────────────────────────────────────────────────────
  group('WST03 — odškrtnout a hned zase zaškrtnout během ukládání', () {
    test('⭐ po potvrzení prvního PUT odejde druhý PUT `use`', () async {
      // Stav kroku zjednodušeně: výchozí stav + zaškrtnutí Garminu.
      var baseline = <String, String?>{_garmin: 'use'};
      var checked = <String>{};
      Map<String, String> rozdil() => WearablesStepLogic.changesToSend(
            keys: const <String>[_garmin],
            baseline: baseline,
            checked: checked,
            none: false,
            touched: true,
          );

      final odeslano = <Map<String, String>>[];
      final cekajici = <Completer<bool>>[];
      final saver = WearablesSaveSerializer(
        computeChanges: rozdil,
        send: (changes) {
          odeslano.add(Map<String, String>.of(changes));
          final c = Completer<bool>();
          cekajici.add(c);
          return c.future.then((ok) {
            if (ok) baseline = <String, String?>{...baseline, ...changes};
            return ok;
          });
        },
      );

      // 1) odškrtnout ⇒ PUT dont_use (čeká na síť)
      final prvni = saver.run();
      await Future<void>.delayed(Duration.zero);
      expect(
        odeslano,
        <Map<String, String>>[
          <String, String>{_garmin: 'dont_use'},
        ],
      );

      // 2) zase zaškrtnout ⇒ debounce zavolá uložení znovu, zatímco PUT čeká
      checked = <String>{_garmin};
      await saver.run();
      expect(odeslano, hasLength(1), reason: 'souběžný PUT se nespouští');

      // 3) server potvrdí dont_use ⇒ rozdíl se dopočítá ⇒ PUT use
      cekajici.first.complete(true);
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(Duration.zero);
      expect(odeslano, hasLength(2));
      expect(odeslano.last, <String, String>{_garmin: 'use'});
      cekajici.last.complete(true);
      await prvni;
      expect(baseline[_garmin], 'use', reason: 'server i UI: zaškrtnuto');
    });

    test('server změnu nepřijal (stejný rozdíl znovu) ⇒ žádná smyčka', () async {
      var pocet = 0;
      final saver = WearablesSaveSerializer(
        computeChanges: () => const <String, String>{_oura: 'use'},
        send: (_) async {
          pocet++;
          return true;
        },
      );
      await saver.run();
      expect(pocet, 1);
    });
  });

  // ─── WST04 ───────────────────────────────────────────────────────────────
  group('WST04 — odhlášení během čekajícího uložení', () {
    test('⭐ odpověď z doby před clear() se NEZAPÍŠE (další účet nic nezdědí)',
        () async {
      final cache = WearableIntentCache.instance;
      // PUT startuje ⇒ zachytí generaci.
      final generace = cache.generation;
      // …mezitím odhlášení / přepnutí účtu.
      await cache.clear();
      // …a teprve teď dorazí odpověď PUT účtu A.
      final zapsano = await cache.applyResponse(
        _telo(<String, String?>{_garmin: 'dont_use'}),
        generation: generace,
      );
      expect(zapsano, isFalse);
      expect(cache.hasCache, isFalse);
      expect(cache.isDontUse(_garmin), isFalse,
          reason: 'účet B nesmí přijít o kartu Garminu kvůli účtu A',);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(PrefKeys.dataSourceIntentsCache), isNull);
    });

    test('stejný účet ⇒ zapíše se normálně', () async {
      final cache = WearableIntentCache.instance;
      final zapsano = await cache.applyResponse(
        _telo(<String, String?>{_oura: 'pause'}),
        generation: cache.generation,
      );
      expect(zapsano, isTrue);
      expect(cache.isPaused(_oura), isTrue);
    });
  });

  // ─── WST05 ───────────────────────────────────────────────────────────────
  group('WST05 — SpO₂: průměr z Oury, počet z Garminu', () {
    test('⭐ k Oura průměru se NEPŘIPÍŠE Garmin počet; počet má vlastní řádek',
        () {
      final view = WearableDailyView.fromResponse(
        _den(<String, dynamic>{
          'spo2_avg': _v(96.0, 'oura'),
          'spo2_measurements': _v(1, 'garmin'),
        }),
      );
      final rows = view.groups.expand((g) => g.rows).toList();
      final avg = rows.firstWhere((r) => r.metricKey == 'spo2_avg');
      // 🪤 Dnes: „Počet měření: 1" — jako by Oura průměr vznikl z 1 měření.
      expect(avg.note, isNot(contains('Počet měření')));
      expect(avg.note, contains('Oura'));
      final count = rows.firstWhere((r) => r.metricKey == 'spo2_measurements');
      expect(count.source, 'garmin');
      expect(count.valueText, '1');
    });

    test('pojistka: stejný zdroj ⇒ počet dál u průměru', () {
      final view = WearableDailyView.fromResponse(
        _den(<String, dynamic>{
          'spo2_avg': _v(94.0, 'garmin'),
          'spo2_measurements': _v(128, 'garmin'),
        }),
      );
      final rows = view.groups.expand((g) => g.rows).toList();
      expect(
        rows.firstWhere((r) => r.metricKey == 'spo2_avg').note,
        contains('128'),
      );
      expect(
        rows.map((r) => r.metricKey),
        isNot(contains('spo2_measurements')),
      );
    });
  });

  // ─── WST06 ───────────────────────────────────────────────────────────────
  group('WST06 — popisek dne přes změnu času', () {
    test('⭐ 29. 3. (jarní změna času) viděno 30. 3. ⇒ „včera", ne „dnes"', () {
      // 🪤 Dnes: místní půlnoci 29. 3. → 30. 3. jsou od sebe 23 h (v zóně
      // se změnou času, např. Europe/Prague) ⇒ inDays 0 ⇒ „dnes".
      // ⚠️ Spadne jen na stroji v zóně se změnou času (majitel: Praha);
      // v UTC prošel i dřív.
      expect(
        formatWearableDayLabel(
          lookupAppLocalizations(const Locale('cs')),
          DateTime(2026, 3, 29),
          now: DateTime(2026, 3, 30, 8),
        ),
        'včera',
      );
    });

    test('23:59 vs 00:01 ⇒ rozdíl jeden den', () {
      expect(
        formatWearableDayLabel(
          lookupAppLocalizations(const Locale('cs')),
          DateTime(2026, 9, 25, 23, 59),
          now: DateTime(2026, 9, 26, 0, 1),
        ),
        'včera',
      );
    });

    test('podzimní změna času (25 h) ⇒ pořád „včera"', () {
      expect(
        formatWearableDayLabel(
          lookupAppLocalizations(const Locale('cs')),
          DateTime(2026, 10, 25),
          now: DateTime(2026, 10, 26, 8),
        ),
        'včera',
      );
    });
  });

  // ─── HUB01 ───────────────────────────────────────────────────────────────
  group('HUB01 — ověření připojení Oury po OAuth', () {
    const mrtva = OuraStatus(
      connected: true,
      expiresAt: '2026-09-01T00:00:00Z',
      grantedScopes: <String>['daily', 'spo2'],
      spo2Authorized: true,
      needsReconnect: true,
    );

    test('⭐ server hlásí connected + needs_reconnect ⇒ NEpotvrzeno', () {
      expect(ouraPripojeniPotvrzeno(pred: mrtva, ted: mrtva), isFalse);
      expect(ouraPripojeniPotvrzeno(pred: null, ted: mrtva), isFalse);
    });

    test('mrtvé spojení ožilo (nový token) ⇒ potvrzeno', () {
      expect(ouraPripojeniPotvrzeno(pred: mrtva, ted: _zdravaOura), isTrue);
    });

    test('„Znovu udělit SpO2": starý stav beze změny ⇒ NEpotvrzeno', () {
      const bezSpo2 = OuraStatus(
        connected: true,
        expiresAt: '2026-09-30T00:00:00Z',
        grantedScopes: <String>['daily'],
        spo2Authorized: false,
        needsReconnect: false,
      );
      // 🪤 Dnes stačilo `connected` ⇒ „potvrzeno" hned první, starý stav.
      expect(ouraPripojeniPotvrzeno(pred: bezSpo2, ted: bezSpo2), isFalse);
      expect(ouraPripojeniPotvrzeno(pred: bezSpo2, ted: _zdravaOura), isTrue);
    });

    test('dosud nepřipojeno ⇒ stačí zdravé připojení', () {
      expect(ouraPripojeniPotvrzeno(pred: null, ted: _zdravaOura), isTrue);
      expect(
        ouraPripojeniPotvrzeno(pred: null, ted: const OuraStatus()),
        isFalse,
      );
    });

    testWidgets('⭐ GET selže po zdravém stavu ⇒ vidět „stav neznámý"',
        (tester) async {
      final getIt = GetIt.instance;
      if (getIt.isRegistered<OuraApiClient>()) {
        getIt.unregister<OuraApiClient>();
      }
      getIt.registerSingleton<OuraApiClient>(
        _FakeOura(<OuraStatus?>[_zdravaOura, null]),
      );
      addTearDown(() {
        if (getIt.isRegistered<OuraApiClient>()) {
          getIt.unregister<OuraApiClient>();
        }
      });

      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(child: OuraConnectionTile()),
          ),
        ),
      );
      await tester.pump();
      expect(find.text('✅ Připojeno'), findsOneWidget);
      expect(find.textContaining('nepodařilo zjistit'), findsNothing);

      // Sync ⇒ po něm se stav načítá znovu ⇒ server neodpoví.
      await tester.tap(find.text('Synchronizovat'));
      await tester.pump();
      await tester.pump();

      // 🪤 Dnes: připojená větev ukáže dál jen staré zelené „✅ Připojeno".
      expect(find.textContaining('nepodařilo zjistit'), findsOneWidget);

      // Doběhnout SnackBar (časovač), ať v testu nic nevisí.
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
    });
  });

  // ─── HUB02 ───────────────────────────────────────────────────────────────
  group('HUB02 — dvě rychlé změny v hubu, odpovědi přeházené', () {
    test('⭐ UI: odpověď B před A ⇒ výsledek pause/pause', () {
      // A = Garmin → pause (odesláno první), B = Oura → pause (druhé).
      // Optimistický stav po obou klepnutích:
      var ui = _zdroje(<String, String?>{_garmin: 'pause', _oura: 'pause'});
      // Server zpracoval A, pak B. Odpověď B (novější pravda) dorazí první…
      ui = DataSourcesApiClient.mergeResponseForKeys(
        ui,
        _zdroje(<String, String?>{_garmin: 'pause', _oura: 'pause'}),
        const <String>{_oura},
      );
      // …odpověď A (Oura v ní ještě `use`) dorazí POSLEDNÍ.
      ui = DataSourcesApiClient.mergeResponseForKeys(
        ui,
        _zdroje(<String, String?>{_garmin: 'pause', _oura: 'use'}),
        const <String>{_garmin},
      );
      // 🪤 Dnes: `_sources = list` ⇒ Oura zpátky na `use`.
      expect(_zamery(ui), <String, String?>{_garmin: 'pause', _oura: 'pause'});
    });

    test('⭐ cache klienta: pozdní odpověď A nepřepíše Ouru', () async {
      final server = _OdlozenyServer();
      final dio = Dio(BaseOptions(baseUrl: 'https://test.invalid'))
        ..httpClientAdapter = server;
      final api = DataSourcesApiClient(dio: dio);

      final a = api.setIntents(const <String, String>{_garmin: 'pause'});
      await _dokud(() => server.odpovedi.length == 1);
      final b = api.setIntents(const <String, String>{_oura: 'pause'});
      await _dokud(() => server.odpovedi.length == 2);
      expect(server.odpovedi, hasLength(2));

      // Nejdřív odpověď B, pak (pozdní, starší) odpověď A.
      server.odpovedi[1]
          .complete(_telo(<String, String?>{_garmin: 'pause', _oura: 'pause'}));
      await b;
      server.odpovedi[0]
          .complete(_telo(<String, String?>{_garmin: 'pause', _oura: 'use'}));
      await a;

      final prefs = await SharedPreferences.getInstance();
      // 🪤 Dnes: celý seznam z A ⇒ `oura: use`.
      expect(
        DataSourcesApiClient.readCachedIntents(prefs),
        <String, String>{_garmin: 'pause', _oura: 'pause'},
      );
    });
  });

  // ─── HUB03 ───────────────────────────────────────────────────────────────
  group('HUB03 — hodinky se jen ozvaly, data neposlaly', () {
    test('⭐ text říká „ozvalo se", ne „poslalo data"', () {
      final now = DateTime(2026, 9, 26, 12);
      final text = garminPosledniKontaktText(
        now.subtract(const Duration(minutes: 4)),
        now,
      );
      expect(text, 'Naposledy se ozvalo před 4 min');
      expect(text, isNot(contains('poslalo data')));
      expect(garminPosledniKontaktText(null, now), 'Zatím se neozvalo');
      expect(
        garminPosledniKontaktText(now, now),
        'Naposledy se ozvalo právě teď',
      );
    });
  });

  // ─── MCG03 ───────────────────────────────────────────────────────────────
  group('MCG03 — maskování e-mailu LibreLinkUp', () {
    test('⭐ krátký, prázdný i bez „@" se zamaskuje bez pádu', () {
      expect(maskLluEmail('a@example.com'), '***@e***.com');
      expect(maskLluEmail('a@b'), '***@b***');
      expect(maskLluEmail(''), '(prázdný e-mail)');
      expect(maskLluEmail('bez-zavinace'), '***');
      expect(maskLluEmail('jana.novakova@example.com'), 'ja***@e***.com');
    });

    test('⭐ e-mail není NIKDY celý (ani jeho část před „@" u krátkých)', () {
      for (final e in <String>[
        'ab@example.com',
        'abc@example.org',
        'jana.dvorakova@example.net',
        'x@y',
      ]) {
        final m = maskLluEmail(e);
        expect(m, isNot(contains(e)), reason: e);
        expect(m, isNot(startsWith(e.split('@').first)), reason: e);
      }
    });

    test('⭐ přihlášení s „a@example.com" nespadne — vrátí false', () async {
      // Formulář se tak už netočí donekonečna (volající dostane výsledek).
      final svc = LibreLinkUpService(
        dio: Dio(BaseOptions(baseUrl: 'https://api-eu.libreview.io'))
          ..httpClientAdapter = _Abbott401(),
      );
      // 🪤 Dnes: `replaceRange(2, 1, …)` ⇒ RangeError dřív, než začne try.
      final ok = await svc.login('a@example.com', 'heslo-na-oko');
      expect(ok, isFalse);
      expect(svc.logHistory.join('\n'), isNot(contains('a@example.com')));
    });

    test('text bez „@" ⇒ taky jen false, e-mail v logu není', () async {
      final svc = LibreLinkUpService(
        dio: Dio(BaseOptions(baseUrl: 'https://api-eu.libreview.io'))
          ..httpClientAdapter = _Abbott401(),
      );
      final ok = await svc.login('bez-zavinace', 'heslo-na-oko');
      expect(ok, isFalse);
      expect(svc.logHistory.join('\n'), isNot(contains('bez-zavinace')));
    });
  });
}
