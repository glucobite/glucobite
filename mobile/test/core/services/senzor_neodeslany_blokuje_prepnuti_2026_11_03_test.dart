/// ════════════════════════════════════════════════════════════════════════
/// ⭐ N-4 (rozhodnutí majitele 3. 11. 2026 „6 → ano", varianta a) — senzor
/// zadaný offline krátce před přepnutím účtu se ztratil.
///
/// PŘÍČINA: životnost senzoru žije jen v SharedPreferences
/// (`sensor_sessions_v1`), záloha na server je fail-open a odložená
/// (throttle 5 min) a služba neměla žádný příznak „neodesláno". Pojistka
/// přepnutí (`pocetNeodeslanych`) senzory nepočítala ⇒ přepnutí proběhlo
/// a úklid (`AccountSwitchCleanup.prefsOsobni`) seznam smazal.
///
/// „DNES SPADNE → PO OPRAVĚ PROJDE": dnes se soubor nepřeloží
/// (`PocetNeodeslanych.senzory`, `SensorSessionService.unsentKey`,
/// `NeprenesitelneNeodeslane.senzory` neexistují) a přihlášení účtem B by
/// neodeslaný senzor účtu A nezablokovalo.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:convert';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/remote/sensor_sessions_api_client.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/json_file_picker.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';

class _MockSensorApi extends Mock implements SensorSessionsApiClient {}

class _MockAuthApi extends Mock implements AuthApi {}

class _MockAuthStorage extends Mock implements AuthStorage {}

class _MockCookieJar extends Mock implements PersistCookieJar {}

String _jwt(int sub) {
  String b64(Map<String, Object> m) =>
      base64Url.encode(utf8.encode(jsonEncode(m))).replaceAll('=', '');
  return '${b64({'alg': 'HS256'})}.${b64({'sub': '$sub'})}.podpis';
}

const _server = 'https://a.glucobite.example';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late _MockSensorApi sensorApi;
  late AccountScope scope;
  late SensorSessionService svc;

  setUpAll(() {
    registerFallbackValue(Uri.parse(_server));
    registerFallbackValue(Duration.zero);
  });

  setUp(() async {
    FlutterSecureStorage.setMockInitialValues(<String, String>{});
    SharedPreferences.setMockInitialValues(<String, Object>{
      AccountScope.prefKeyActiveAccountUserId: 1,
      ServerConfigKlice.activeAccountServer: _server,
    });
    ServerConfig.nastavProTest(_server);
    db = AppDatabase.forTesting(NativeDatabase.memory());
    scope = AccountScope();
    await scope.load();
    sensorApi = _MockSensorApi();
    when(() => sensorApi.delete(any())).thenAnswer((_) async {});
    svc = SensorSessionService(api: sensorApi, accountScope: scope);
  });

  tearDown(() async {
    ServerConfig.nastavProTest(null);
    await db.close();
  });

  Future<PocetNeodeslanych> pocet() async =>
      db.pocetNeodeslanych(prefs: await SharedPreferences.getInstance());

  Future<void> pridejSenzorOffline() async {
    when(() => sensorApi.putAll(any())).thenThrow(Exception('offline'));
    await svc.addSensor(
      startedAt: DateTime.now().subtract(const Duration(hours: 1)),
      durationDays: 14,
      sensorType: 'libre3',
    );
    await svc.push(force: true); // doběhne i ta z addSensor (sériová fronta)
  }

  test('senzor_offline_blokuje_prepnuti_uctu_2026_11_03', () async {
    await pridejSenzorOffline();
    expect(await svc.maNeodeslane(), isTrue);

    final p = await pocet();
    expect(p.senzory, 1);
    expect(p.blokuje, isTrue);
    expect(p.popisCs(), contains('1 změna senzoru'));

    // Přihlášení účtem B na stejném serveru ⇒ ODMÍTNUTO (stejně jako jídlo).
    final authApi = _MockAuthApi();
    final storage = _MockAuthStorage();
    final jar = _MockCookieJar();
    when(() => storage.saveAccessToken(any())).thenAnswer((_) async {});
    when(() => storage.clearAll()).thenAnswer((_) async {});
    when(() => jar.deleteAll()).thenAnswer((_) async {});
    when(() => jar.loadForRequest(any())).thenAnswer((_) async => <Cookie>[]);
    when(() => authApi.login(email: 'b@example.com', password: 'p'))
        .thenAnswer((_) async => _jwt(2));
    final repo = AuthRepositoryImpl(
      authApi: authApi,
      authStorage: storage,
      cookieJar: jar,
      accountScope: scope,
      database: db,
    );
    await expectLater(
      repo.login(email: 'b@example.com', password: 'p'),
      throwsA(
        isA<NeodeslaneZaznamyException>()
            .having((e) => e.pocet.senzory, 'senzory', 1),
      ),
    );
    verifyNever(() => storage.saveAccessToken(any()));
    // Senzor účtu A zůstal v telefonu (úklid neproběhl).
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString(SensorSessionService.storageKey), isNotNull);
  });

  test('senzor_po_uspesnem_odeslani_neblokuje_2026_11_03', () async {
    await pridejSenzorOffline();
    expect((await pocet()).blokuje, isTrue);

    // Síť je zpět ⇒ běžný (nevynucený) sync cyklus: neodeslaná změna
    // obchází 5min throttle a po potvrzení serveru příznak zmizí.
    when(() => sensorApi.putAll(any()))
        .thenAnswer((_) async => <Map<String, dynamic>>[]);
    await svc.push();
    expect(await svc.maNeodeslane(), isFalse);
    expect((await pocet()).senzory, 0);
    expect((await pocet()).blokuje, isFalse);
  });

  test('zmena_senzoru_behem_letu_put_priznak_zustane_2026_11_03', () async {
    final let = Completer<List<Map<String, dynamic>>>();
    when(() => sensorApi.putAll(any())).thenAnswer((_) => let.future);
    final s = await svc.addSensor(
      startedAt: DateTime.now().subtract(const Duration(hours: 1)),
      durationDays: 14,
    );
    await Future<void>.delayed(Duration.zero);
    verify(() => sensorApi.putAll(any())).called(1);
    // Změna během letu PUT (ten nese starou verzi bez úpravy).
    await svc.updateSession(s.id, durationDays: 10);
    let.complete(<Map<String, dynamic>>[]);
    // Doběhne jen první PUT (sériová fronta) — ten příznak odepsat NESMÍ.
    await svc.odeslatCekajiciSmazani();
    expect(await svc.maNeodeslane(), isTrue,
        reason: 'úprava zadaná během letu PUT ještě na serveru není',);
    expect((await pocet()).blokuje, isTrue);

    // Další odeslání (už s úpravou) ⇒ teprve teď je vše na serveru.
    await svc.push(force: true);
    verify(() => sensorApi.putAll(any())).called(1);
    expect(await svc.maNeodeslane(), isFalse);
  });

  test('zahozeni_neodeslanych_maze_priznak_senzoru_2026_11_03', () async {
    await pridejSenzorOffline();
    await db.zahodNeodeslane(prefs: await SharedPreferences.getInstance());
    expect(await svc.maNeodeslane(), isFalse);
    expect((await pocet()).blokuje, isFalse);
  });

  test('prazdny_seznam_senzoru_neblokuje_2026_11_03', () async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(SensorSessionService.unsentKey, '1');
    expect(PocetNeodeslanych.senzoryZPrefs(prefs), 0);
    await prefs.setString(SensorSessionService.storageKey, '[]');
    expect(PocetNeodeslanych.senzoryZPrefs(prefs), 0);
    await prefs.setString(SensorSessionService.storageKey, 'poskozeno');
    expect(PocetNeodeslanych.senzoryZPrefs(prefs), 1,
        reason: 'nečitelný seznam ⇒ radši blokovat (DK11)',);
  });

  test('klice_senzoru_shodne_a_v_uklidu_2026_11_03', () {
    expect(PocetNeodeslanych.prefSenzory, SensorSessionService.unsentKey);
    expect(PocetNeodeslanych.prefSenzoryList, SensorSessionService.storageKey);
    expect(
      AccountSwitchCleanup.prefsOsobni,
      contains(SensorSessionService.unsentKey),
    );
  });

  test('sber_neodeslanych_rika_senzor_nepreneseno_2026_11_03', () async {
    await pridejSenzorOffline();
    final sber =
        await seberNeodeslane(db, prefs: await SharedPreferences.getInstance());
    expect(sber.nepreneseno.senzory, 1);
    expect(sber.nepreneseno.blokujici, 1);
    expect(
      NeprenesitelneNeodeslane.fromJson(sber.nepreneseno.toJson()).senzory,
      1,
    );
  });

  testWidgets('export_dialog_vysvetli_senzor_2026_11_03', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: ExportNeodeslanychDialog(
            ulozeni: const KanalUlozeniSouboruJson(),
            priprav: () async => const PripravaExportu(
              soubory: [],
              prenositelne: PocetNeodeslanych.nic,
              nepreneseno: NeprenesitelneNeodeslane(senzory: 1),
            ),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const ValueKey('export-senzory')), findsOneWidget);
  });
}
