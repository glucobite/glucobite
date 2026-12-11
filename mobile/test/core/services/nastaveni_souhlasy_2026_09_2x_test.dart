// V4-F2 (audit 2026-09-23, realizace 26. 9. 2026) — Nastavení a souhlasy
// v mobilu: priorita offline (M33), obnova nastavení (M41), heartbeat (M43),
// souhlas s pády (M57 / Q19 B), záloha dat (M66).
//
// ⭐ Každý ⭐ test na dnešním (neopraveném) kódu SPADNE — důvod je napsaný
// u testu. ⛔ Alarmová cesta nesmí být za souhlasem (DK11) a offline změna
// priority nesmí přepnout alarmy na jiný senzor (K2-1).
//
//     cd mobile && flutter test test/core/services/nastaveni_souhlasy_2026_09_2x_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/crash_reporter.dart';
import 'package:mobile/core/services/monitor_heartbeat_reporter.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/presentation/pages/cgm/cgm_source_priority_section.dart';
import 'package:mobile/presentation/widgets/data_source_priority_section.dart';

class _MockDio extends Mock implements Dio {}

class _MockSecureStorage extends Mock implements FlutterSecureStorage {}

class _MockConsentsApi extends Mock implements ConsentsApiClient {}

/// Trezor v paměti. [selhaniZapisu] = klíče, jejichž zápis „selže" (Keystore).
_MockSecureStorage _trezor(
  Map<String, String> store, {
  Set<String> selhaniZapisu = const <String>{},
}) {
  final s = _MockSecureStorage();
  when(() => s.read(key: any(named: 'key'))).thenAnswer(
    (inv) async => store[inv.namedArguments[#key] as String],
  );
  when(
    () => s.write(key: any(named: 'key'), value: any(named: 'value')),
  ).thenAnswer((inv) async {
    final key = inv.namedArguments[#key] as String;
    if (selhaniZapisu.contains(key)) throw Exception('keystore nedostupný');
    final value = inv.namedArguments[#value] as String?;
    if (value == null) {
      store.remove(key);
    } else {
      store[key] = value;
    }
  });
  when(() => s.delete(key: any(named: 'key'))).thenAnswer((inv) async {
    store.remove(inv.namedArguments[#key] as String);
  });
  return s;
}

const _libre = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'libre_linkup',
);
const _dexcom = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'dexcom_share',
);

Map<String, dynamic> _profilSPrioritou(CgmSourcePreference p) =>
    <String, dynamic>{
      'data_source_preferences': <String, dynamic>{'cgm': p.toJson()},
    };

Future<void> _offline(Map<String, dynamic> _) async {
  throw Exception('offline');
}

String _bezKomentaru(String s) => s
    .replaceAll(RegExp(r'/\*.*?\*/', dotAll: true), ' ')
    .replaceAll(RegExp(r'//[^\n]*'), ' ');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ═════════════════════════════════════════════════════════════════════
  // M33 — offline změna priority CGM se nesmí ztratit (a s ní ani alarmy)
  // ═════════════════════════════════════════════════════════════════════
  group('M33 — priorita CGM offline', () {
    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 7,
      });
    });

    test(
        '⭐ NOC: offline přepnu na Libre, server má Dexcom ⇒ po otevření s '
        'internetem zůstane Libre a hypo 3,2 z Libre alarmuje', () async {
      // Dnes by spadl: `CgmPriorityServerSync` neexistuje (kompilace).
      // Věcně: starý `_hydrate` při otevření bezpodmínečně uložil serverovou
      // (starší) volbu Dexcom ⇒ alarmy jely podle Dexcomu 5,5 ⇒ hypo 3,2
      // z Libre (prioritní podle člověka) alarm GlucoBite nespustil.
      final prefs = await SharedPreferences.getInstance();
      await _dexcom.save(prefs); // dřívější volba, je i na serveru

      // 1) Offline v Nastavení → Senzory zvolím Libre.
      final odeslano = await CgmPriorityServerSync.saveAndPush(
        prefs,
        _libre,
        put: _offline,
      );
      expect(odeslano, isFalse);
      expect(CgmPriorityServerSync.isPending(prefs), isTrue);
      expect(await CgmSourcePreference.load(prefs), _libre);

      // 2) Doma s internetem otevřu Senzory — server pořád tvrdí Dexcom.
      final poslano = <Map<String, dynamic>>[];
      final vysledek = await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: () async => _profilSPrioritou(_dexcom),
        put: (body) async => poslano.add(body),
      );

      expect(vysledek, _libre);
      expect(await CgmSourcePreference.load(prefs), _libre);
      // Lokální volba se serveru poslala znovu a příznak zmizel.
      expect(poslano, hasLength(1));
      expect(poslano.single, _profilSPrioritou(_libre));
      expect(CgmPriorityServerSync.isPending(prefs), isFalse);

      // 3) Noc, zamčený telefon: pozadí čte prioritu z úložiště (K2-1).
      final now = DateTime.utc(2026, 9, 26, 3);
      final pref = await CgmSourcePreference.load(prefs);
      final vyber = CgmSourceSelector.selectForAlarm(
        <CgmRowLike>[
          CgmRowLike(
            source: 'libre_api',
            value: 3.2,
            timestamp: now.subtract(const Duration(minutes: 2)),
          ),
          CgmRowLike(
            source: 'dexcom_share',
            value: 5.5,
            timestamp: now.subtract(const Duration(minutes: 1)),
          ),
        ],
        preference: pref,
        now: now,
      );
      expect(vyber.sourceId, 'libre_linkup');
      expect(vyber.series.first.value, 3.2);
    });

    test('pořád offline ⇒ volba i příznak zůstanou, server se ani nečte',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await CgmPriorityServerSync.saveAndPush(prefs, _libre, put: _offline);
      var cteniServeru = 0;

      final vysledek = await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: () async {
          cteniServeru++;
          return _profilSPrioritou(_dexcom);
        },
        put: _offline,
      );

      expect(vysledek, _libre);
      expect(await CgmSourcePreference.load(prefs), _libre);
      expect(CgmPriorityServerSync.isPending(prefs), isTrue);
      expect(cteniServeru, 0);
    });

    test('bez čekající volby se serverová volba převezme (napříč telefony)',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await _libre.save(prefs);

      final vysledek = await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: () async => _profilSPrioritou(_dexcom),
        put: _offline,
      );

      expect(vysledek, _dexcom);
      expect(await CgmSourcePreference.load(prefs), _dexcom);
    });

    test('příznak jiného účtu neplatí ⇒ převezme se server nového účtu',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await CgmPriorityServerSync.saveAndPush(prefs, _libre, put: _offline);
      // Přepnutí účtu (úklid by prioritu smazal; tady jen jiné id).
      await prefs.setInt(AccountScope.prefKeyActiveAccountUserId, 8);
      final poslano = <Map<String, dynamic>>[];

      final vysledek = await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: () async => _profilSPrioritou(_dexcom),
        put: (body) async => poslano.add(body),
      );

      expect(vysledek, _dexcom);
      expect(poslano, isEmpty); // ⛔ volba účtu 7 nesmí na server účtu 8
      expect(prefs.getString(CgmPriorityServerSync.prefKeyPending), isNull);
    });

    test('zvolím během čekání na server ⇒ serverová odpověď volbu nepřebije',
        () async {
      final prefs = await SharedPreferences.getInstance();
      await _dexcom.save(prefs);

      final vysledek = await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: () async {
          // Člověk mezitím ťukne na Libre (a síť zrovna nejde).
          await CgmPriorityServerSync.saveAndPush(prefs, _libre, put: _offline);
          return _profilSPrioritou(_dexcom);
        },
        put: _offline,
      );

      expect(vysledek, _libre);
      expect(await CgmSourcePreference.load(prefs), _libre);
    });

    test('dva rychlé ťuky: starší PUT doběhne pozdě ⇒ novější volba čeká dál',
        () async {
      final prefs = await SharedPreferences.getInstance();

      final ok = await CgmPriorityServerSync.saveAndPush(
        prefs,
        _dexcom,
        put: (_) async {
          // Během odesílání Dexcomu člověk zvolí Libre.
          await _libre.save(prefs);
        },
      );

      expect(ok, isTrue);
      // ⭐ Server teď může mít Dexcom (starší) ⇒ Libre musí zůstat „čeká".
      expect(CgmPriorityServerSync.isPending(prefs), isTrue);
      final poslano = <Map<String, dynamic>>[];
      await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: () async => _profilSPrioritou(_dexcom),
        put: (body) async => poslano.add(body),
      );
      expect(poslano.single, _profilSPrioritou(_libre));
      expect(await CgmSourcePreference.load(prefs), _libre);
    });
  });

  group('M33 — priorita zdrojů wearables offline', () {
    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 7,
      });
    });

    test('⭐ PUT selže ⇒ klíč čeká; příště se pošle aktuální lokální hodnota',
        () async {
      // Dnes by spadl: `WearablePriorityServerSync` neexistuje; starý
      // `_hydrate` klíč ze serveru převzal a lokální volbu přepsal.
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('health_data_source_sleep', 'garmin_ciq');

      final ok = await WearablePriorityServerSync.push(
        prefs,
        <String, String>{'sleep': 'garmin_ciq'},
        put: _offline,
      );
      expect(ok, isFalse);
      expect(WearablePriorityServerSync.pendingKeys(prefs), <String>{'sleep'});

      final poslano = <Map<String, dynamic>>[];
      final zbyva = await WearablePriorityServerSync.flushPending(
        prefs,
        put: (body) async => poslano.add(body),
      );
      expect(zbyva, isEmpty);
      expect(poslano.single, <String, dynamic>{
        'data_source_preferences': <String, String>{'sleep': 'garmin_ciq'},
      });
      expect(prefs.getString('health_data_source_sleep'), 'garmin_ciq');
    });

    test('čekající klíč jiného účtu se nepošle', () async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('health_data_source_hr', 'oura_ring');
      await WearablePriorityServerSync.push(
        prefs,
        <String, String>{'hr': 'oura_ring'},
        put: _offline,
      );
      await prefs.setInt(AccountScope.prefKeyActiveAccountUserId, 8);
      final poslano = <Map<String, dynamic>>[];

      final zbyva = await WearablePriorityServerSync.flushPending(
        prefs,
        put: (body) async => poslano.add(body),
      );

      expect(zbyva, isEmpty);
      expect(poslano, isEmpty);
      expect(
        prefs.getString(WearablePriorityServerSync.prefKeyPending),
        isNull,
      );
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // M41 — obnova typu senzoru / pera / jednotky po přeinstalaci
  // ═════════════════════════════════════════════════════════════════════
  group('M41 — obnova nastavení ze serveru', () {
    late _MockDio dio;

    void serverMa(Map<String, dynamic> s) {
      when(() => dio.get<Map<String, dynamic>>(any())).thenAnswer(
        (_) async => Response<Map<String, dynamic>>(
          requestOptions: RequestOptions(path: '/api/v1/app-settings'),
          statusCode: 200,
          data: <String, dynamic>{'settings': s},
        ),
      );
    }

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      dio = _MockDio();
    });

    test(
        '⭐ přeinstalace: prázdný trezor + server {dexcom, novopen6, mg/dL} '
        '⇒ applied = 3 a obnova OK', () async {
      // Dnes by spadl: `getSensorType()` vrací místo null výchozí hodnotu
      // ⇒ `restoreString` si myslel, že telefon hodnotu má ⇒ applied = 0,
      // senzor/pero/jednotka zůstaly výchozí — a přesto `_markOk`.
      final store = <String, String>{};
      final settings = UserSettingsService(storage: _trezor(store));
      serverMa(<String, dynamic>{
        'sensor_type': 'dexcom',
        'pen_type': 'novopen6',
        'glucose_unit': 'mg/dL',
      });
      final service = AppSettingsSyncService(dio: dio, settings: settings);

      final applied = await service.pull();

      expect(applied, 3);
      expect(await settings.getSensorType(), 'dexcom');
      expect(await settings.getPenType(), 'novopen6');
      expect(await settings.getGlucoseUnit(), 'mg/dL');
      final prefs = await SharedPreferences.getInstance();
      expect(
        AppSettingsSyncService.readStatus(prefs).state,
        AppSettingsRestoreState.ok,
      );
    });

    test('⭐ zápis do trezoru selže ⇒ úspěch se NEOHLÁSÍ (restore_incomplete)',
        () async {
      // Dnes by spadl: zápis se kvůli defaultu vůbec nezkusil a stav byl ok.
      final store = <String, String>{};
      final settings = UserSettingsService(
        storage: _trezor(store, selhaniZapisu: <String>{'sensor_type'}),
      );
      serverMa(<String, dynamic>{'sensor_type': 'dexcom'});
      final service = AppSettingsSyncService(dio: dio, settings: settings);

      await service.pull();

      final prefs = await SharedPreferences.getInstance();
      final status = AppSettingsSyncService.readStatus(prefs);
      expect(status.state, isNot(AppSettingsRestoreState.ok));
      expect(status.lastErrorCode, 'restore_incomplete');
      // ⭐ Další pokus přijde (stav není „známý dobrý").
      expect(status.isKnownGood, isFalse);
    });

    test('hodnotu, kterou telefon má, obnova nepřepíše', () async {
      final store = <String, String>{'sensor_type': 'libre3'};
      final settings = UserSettingsService(storage: _trezor(store));
      serverMa(<String, dynamic>{'sensor_type': 'dexcom'});
      final service = AppSettingsSyncService(dio: dio, settings: settings);

      final applied = await service.pull();

      expect(applied, 0);
      expect(store['sensor_type'], 'libre3');
      final prefs = await SharedPreferences.getInstance();
      expect(AppSettingsSyncService.readStatus(prefs).isKnownGood, isTrue);
    });

    test('server klíč nemá ⇒ nic se nezapíše a obnova je OK', () async {
      final store = <String, String>{};
      final settings = UserSettingsService(storage: _trezor(store));
      serverMa(<String, dynamic>{'notif_low_threshold': 3.5});
      final service = AppSettingsSyncService(dio: dio, settings: settings);

      await service.pull();

      expect(store.containsKey('sensor_type'), isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(AppSettingsSyncService.readStatus(prefs).isKnownGood, isTrue);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // M43 — vynucený tep „monitoring VYPNUT" se nesmí zahodit
  // ═════════════════════════════════════════════════════════════════════
  group('M43 — vynucený tep při souběhu', () {
    const zapnuto = MonitorHeartbeatSnapshot(monitoringEnabled: true);
    const vypnuto = MonitorHeartbeatSnapshot(monitoringEnabled: false);

    late List<Map<String, dynamic>> pozadavky;
    late Completer<void> drzPrvni;
    late Completer<void> prvniDorazil;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      pozadavky = <Map<String, dynamic>>[];
      drzPrvni = Completer<void>();
      prvniDorazil = Completer<void>();
      MonitorHeartbeatReporter.debugAccessToken = () async => 'tok';
      MonitorHeartbeatReporter.debugClient = MockClient((request) async {
        pozadavky.add(jsonDecode(request.body) as Map<String, dynamic>);
        if (pozadavky.length == 1) {
          prvniDorazil.complete();
          await drzPrvni.future; // server odpovídá pomalu
        }
        return http.Response('{}', 200);
      });
    });

    tearDown(() {
      MonitorHeartbeatReporter.debugAccessToken = null;
      MonitorHeartbeatReporter.debugClient = null;
    });

    test(
        '⭐ force ZAPNUTO běží, přijde force VYPNUTO ⇒ odejdou oba, '
        'poslední otisk = VYPNUTO', () async {
      // Dnes by spadl: `if (_sending) return;` zahodil i vynucený tep ⇒
      // 1 POST, dohled dál ukazoval „sleduje se" (+ debugClient neexistuje).
      final prefs = await SharedPreferences.getInstance();

      final prvni = MonitorHeartbeatReporter.reportIfDue(
        prefs,
        zapnuto,
        force: true,
      );
      await prvniDorazil.future;
      final druhy = MonitorHeartbeatReporter.reportIfDue(
        prefs,
        vypnuto,
        force: true,
      );
      drzPrvni.complete();
      await prvni;
      await druhy;

      expect(pozadavky, hasLength(2));
      expect(pozadavky.first['monitoring_enabled'], isTrue);
      expect(pozadavky.last['monitoring_enabled'], isFalse);
      expect(
        prefs.getString(MonitorHeartbeatReporter.prefLastFingerprint),
        MonitorHeartbeatReporter.fingerprint(vypnuto),
      );
    });

    test('vypnu a hned zase zapnu ⇒ odejde jen nejnovější stav (ne planý '
        '„vypnuto")', () async {
      final prefs = await SharedPreferences.getInstance();

      final prvni = MonitorHeartbeatReporter.reportIfDue(
        prefs,
        zapnuto,
        force: true,
      );
      await prvniDorazil.future;
      final druhy = MonitorHeartbeatReporter.reportIfDue(
        prefs,
        vypnuto,
        force: true,
      );
      final treti = MonitorHeartbeatReporter.reportIfDue(
        prefs,
        zapnuto,
        force: true,
      );
      drzPrvni.complete();
      await Future.wait(<Future<void>>[prvni, druhy, treti]);

      expect(pozadavky, hasLength(2));
      expect(pozadavky.last['monitoring_enabled'], isTrue);
      expect(
        prefs.getString(MonitorHeartbeatReporter.prefLastFingerprint),
        MonitorHeartbeatReporter.fingerprint(zapnuto),
      );
    });

    test('běžný (nevynucený) tep při souběhu se dál zahodí (baterie)',
        () async {
      final prefs = await SharedPreferences.getInstance();

      final prvni = MonitorHeartbeatReporter.reportIfDue(
        prefs,
        zapnuto,
        force: true,
      );
      await prvniDorazil.future;
      await MonitorHeartbeatReporter.reportIfDue(prefs, vypnuto);
      drzPrvni.complete();
      await prvni;

      expect(pozadavky, hasLength(1));
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // M57 / Q19 B — o hlášení pádů rozhoduje jen obrazovka Souhlasy
  // ═════════════════════════════════════════════════════════════════════
  group('M57 — souhlas s hlášením pádů', () {
    late Map<String, String> store;
    late List<http.Request> pozadavky;
    late _MockConsentsApi api;

    CrashReporter reporter({Future<void> Function()? priOdeslani}) =>
        CrashReporter(
          settings: UserSettingsService(storage: _trezor(store)),
          client: MockClient((request) async {
            pozadavky.add(request);
            if (priOdeslani != null) await priOdeslani();
            return http.Response('{}', 200);
          }),
          accessToken: () async => 'tok-7',
        );

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      store = <String, String>{};
      pozadavky = <http.Request>[];
      api = _MockConsentsApi();
      when(
        () => api.grant(
          purpose: any(named: 'purpose'),
          version: any(named: 'version'),
          locale: any(named: 'locale'),
          textHash: any(named: 'textHash'),
        ),
      ).thenAnswer((_) async {});
      when(
        () => api.revoke(
          any(),
          potvrzujiVypnutiSberu: any(named: 'potvrzujiVypnutiSberu'),
        ),
      ).thenAnswer((_) async {});
    });

    test(
        '⭐ odvolám „Hlášení chyb a pádů" v Souhlasech ⇒ další pád se '
        'NEPOŠLE ani nezafrontí', () async {
      // Dnes by spadl: `revoke` zrcadlil jen analytics_diagnostics, reporter
      // se řídil přepínačem v Nastavení ⇒ hlášení odcházela dál.
      final r = reporter();
      final repo = ConsentsRepository(
        apiClient: api,
        crashConsentMirror: r.updateConsent,
      );
      await repo.grant('crash_reports', version: '5');
      await r.recordError(StateError('pad 1'), StackTrace.current);
      expect(pozadavky, hasLength(1));

      await repo.revoke('crash_reports');
      await r.recordError(StateError('pad 2'), StackTrace.current);
      await r.flushQueue();

      expect(pozadavky, hasLength(1));
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getStringList('crash_report_queue'), isNull);
    });

    test('⭐ přihlášený ⇒ hlášení nese Bearer token (server ověří souhlas)',
        () async {
      // Dnes by spadl: `_send` posílal jen Content-Type ⇒ server bral
      // hlášení jako anonymní a souhlas nekontroloval.
      final r = reporter();
      await r.updateConsent(true);

      await r.recordError(StateError('pad'), StackTrace.current);

      expect(pozadavky.single.headers['authorization'], 'Bearer tok-7');
    });

    test(
        '⭐ stará hodnota zrušeného přepínače v Nastavení (\'true\') NENÍ '
        'souhlas', () async {
      // Dnes by spadl: `isCrashReportingEnabled` bral 'true' ⇒ poslal.
      store['crash_reporting_enabled'] = 'true';
      final r = reporter();

      await r.recordError(StateError('pad'), StackTrace.current);

      expect(pozadavky, isEmpty);
    });

    test('načtení souhlasů: server říká „odvoláno" ⇒ lokální kopie vypnuta',
        () async {
      final r = reporter();
      await r.updateConsent(true);
      when(() => api.getStates()).thenAnswer(
        (_) async => <String, dynamic>{
          'consents': <Map<String, dynamic>>[
            <String, dynamic>{'purpose': 'crash_reports', 'status': 'revoked'},
          ],
        },
      );
      final repo = ConsentsRepository(
        apiClient: api,
        crashConsentMirror: r.updateConsent,
      );

      await repo.getSnapshot();
      await r.recordError(StateError('pad'), StackTrace.current);

      expect(pozadavky, isEmpty);
    });

    test('⭐ odvolání během odesílání fronty zastaví i zbytek fronty',
        () async {
      // Dnes by spadl: `flushQueue` kontroloval souhlas jen jednou na
      // začátku ⇒ odešly všechny 3 položky.
      final polozka = jsonEncode(<String, String>{
        'app_version': 'x',
        'platform': 'android',
        'device': 'd',
        'error': 'e',
        'stack_trace': '',
        'extra': '',
      });
      SharedPreferences.setMockInitialValues(<String, Object>{
        'crash_report_queue': <String>[polozka, polozka, polozka],
      });
      late final CrashReporter r;
      r = reporter(priOdeslani: () => r.updateConsent(false));
      await r.updateConsent(true);

      await r.flushQueue();

      expect(pozadavky, hasLength(1));
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getStringList('crash_report_queue'), isNull);
    });

    test('⭐ Nastavení už přepínač hlášení pádů nemá (Q19 B)', () {
      // Dnes by spadl: settings_page.dart má `_CrashReportingTile`
      // s `l10n.settingsCrashReporting` a `cubit.setCrashReportingEnabled`.
      final f = File('lib/presentation/pages/settings/settings_page.dart');
      expect(f.existsSync(), isTrue, reason: 'měřidlo je slepé');
      final kod = _bezKomentaru(f.readAsStringSync());
      expect(kod, contains('_BiometricAuthTile')); // pozitivní kontrola
      expect(kod, isNot(contains('settingsCrashReporting')));
      expect(kod, isNot(contains('setCrashReportingEnabled')));
    });

    test('⛔ alarmová cesta na souhlasu s pády nezávisí (DK11)', () {
      final f = File('lib/core/services/background_cgm_service.dart');
      expect(f.existsSync(), isTrue, reason: 'měřidlo je slepé');
      final kod = _bezKomentaru(f.readAsStringSync());
      expect(kod, contains('selectForAlarm')); // pozitivní kontrola
      expect(kod, isNot(contains('isCrashReportingEnabled')));
      expect(kod, isNot(contains('crash_reports')));
      expect(kod, isNot(contains('CrashReporter')));
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  // M66 — nic se nezálohuje ani nepřenáší na nový telefon
  // ═════════════════════════════════════════════════════════════════════
  group('M66 — data_extraction_rules.xml', () {
    test('⭐ cloud-backup i device-transfer vylučují všechny domény', () {
      // Dnes by spadl: vyloučené bylo jen `sharedpref` ⇒ přenos telefonu
      // mohl přenést zašifrovanou databázi bez klíče.
      final f = File('android/app/src/main/res/xml/data_extraction_rules.xml');
      expect(f.existsSync(), isTrue, reason: 'měřidlo je slepé');
      final xml = f
          .readAsStringSync()
          .replaceAll(RegExp(r'<!--.*?-->', dotAll: true), ' ');
      for (final blok in <String>['cloud-backup', 'device-transfer']) {
        final m =
            RegExp('<$blok>(.*?)</$blok>', dotAll: true).firstMatch(xml);
        expect(m, isNotNull, reason: 'chybí <$blok>');
        final obsah = m!.group(1)!;
        for (final domena in <String>[
          'root',
          'file',
          'database',
          'sharedpref',
          'external',
        ]) {
          expect(
            obsah,
            contains('<exclude domain="$domena" path="." />'),
            reason: '<$blok> nevylučuje $domena',
          );
        }
        expect(obsah, isNot(contains('<include')));
      }
    });

    test('manifest dál odkazuje na pravidla a má allowBackup=false', () {
      final manifest =
          File('android/app/src/main/AndroidManifest.xml').readAsStringSync();
      expect(manifest, contains('android:allowBackup="false"'));
      expect(
        manifest,
        contains('android:dataExtractionRules="@xml/data_extraction_rules"'),
      );
    });
  });
}
