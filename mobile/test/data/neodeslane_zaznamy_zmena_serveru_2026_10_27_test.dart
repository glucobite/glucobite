/// ════════════════════════════════════════════════════════════════════════
/// ⭐ Vlna „Tvůj server" (27. 10. 2026) — pojistka neodeslaných záznamů
/// (Q3 + d, O-1, O-3) a identita účtu = SERVER + id (VV-B4, A5, A14).
///
/// Rozhodnutí majitele (doslova, runbook §2 / §3.7):
///   Q3 *„ok to dava smysl"* + nový požadavek: změna serveru ⛔ nesmí
///   proběhnout, dokud leží neodeslané záznamy; (d) *„Ano, taky"* — totéž
///   při přepnutí účtu na stejném serveru. O-3 *„Ano, všechny (a–d)"*.
///
/// „DNES SPADNE → PO OPRAVĚ PROJDE" (stav 1.36):
///   * `login()` uložil token B (`saveAccessToken`) dřív, než
///     `_reconcileAccount` poznal jiný účet, a pak neodeslaná data účtu A
///     potichu smazal (komentář „Nepokoušíme se dopushovat");
///   * identita byla jen `sub` z JWT ⇒ stejné id na JINÉM serveru = „stejný
///     účet" ⇒ data i prahy cizího člověka zůstaly;
///   * `pocetNeodeslanych()` neexistoval (fotky ve frontě nikdo nepočítal).
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/auth_api.dart';
import 'package:mobile/data/remote/auth_storage.dart';
import 'package:mobile/data/repositories/auth_repository_impl.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/server_pole_logika.dart';
import 'package:mobile/presentation/widgets/logout_confirm_dialog.dart';

class _MockAuthApi extends Mock implements AuthApi {}

class _MockAuthStorage extends Mock implements AuthStorage {}

class _MockCookieJar extends Mock implements PersistCookieJar {}

/// JWT s claimem `sub` (podpis se neověřuje — appka čte jen id).
String _jwt(int sub) {
  String b64(Map<String, Object> m) =>
      base64Url.encode(utf8.encode(jsonEncode(m))).replaceAll('=', '');
  return '${b64({'alg': 'HS256'})}.${b64({'sub': '$sub'})}.podpis';
}

const _serverA = 'https://a.glucobite.example';
const _serverB = 'https://b.glucobite.example';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late _MockAuthApi api;
  late _MockAuthStorage storage;
  late _MockCookieJar jar;
  late AccountScope scope;
  late AuthRepositoryImpl repo;

  Future<void> jidlo(String uuid, {required String stav}) async {
    final ted = DateTime(2026, 10, 27, 12);
    await db.mealEventDao.insertEvent(
      MealEventsTableCompanion.insert(
        localUuid: uuid,
        userId: 1,
        mealId: 0,
        mealNameSnapshot: 'Oběd',
        portionValue: 1.0,
        portionUnit: 'porce',
        eventTime: ted,
        syncStatus: Value(stav),
        createdAtLocal: ted,
        updatedAtLocal: ted,
      ),
    );
  }

  Future<int> pocetJidel() async =>
      (await db.customSelect('SELECT COUNT(*) AS c FROM meal_events')
              .getSingle())
          .data['c'] as int;

  setUp(() async {
    FlutterSecureStorage.setMockInitialValues(<String, String>{});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    api = _MockAuthApi();
    storage = _MockAuthStorage();
    jar = _MockCookieJar();
    when(() => storage.saveAccessToken(any())).thenAnswer((_) async {});
    when(() => storage.clearAll()).thenAnswer((_) async {});
    when(() => jar.deleteAll()).thenAnswer((_) async {});
    when(() => jar.loadForRequest(any())).thenAnswer((_) async => <Cookie>[]);
    ServerConfig.nastavProTest(_serverA);
  });

  setUpAll(() {
    registerFallbackValue(Uri.parse(_serverA));
    registerFallbackValue(Duration.zero);
  });

  tearDown(() async {
    ServerConfig.nastavProTest(null);
    await db.close();
  });

  Future<void> pripravUcet({
    required int ulozeneId,
    String? ulozenyServer,
  }) async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      AccountScope.prefKeyActiveAccountUserId: ulozeneId,
      if (ulozenyServer != null)
        ServerConfigKlice.activeAccountServer: ulozenyServer,
    });
    scope = AccountScope();
    await scope.load();
    repo = AuthRepositoryImpl(
      authApi: api,
      authStorage: storage,
      cookieJar: jar,
      accountScope: scope,
      database: db,
    );
  }

  group('O-3 — pocetNeodeslanych: všechny zdroje', () {
    test('pocet_neodeslanych_vsechny_zdroje_2026_10_27 — fotka ve frontě '
        'blokuje, telemetrie zvlášť a neblokuje', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PocetNeodeslanych.prefFotkyJidel: jsonEncode({'uuid-1': '/f.jpg'}),
      });
      await jidlo('j-pending', stav: 'pending');
      await jidlo('j-synced', stav: 'synced');
      await db.customStatement(
        'INSERT INTO sync_queue (entity_type, entity_local_uuid, operation, '
        "created_at, attempts) VALUES ('insulin_link', 'd1', 'link', 0, 0)",
      );
      final prefs = await SharedPreferences.getInstance();
      final p = await db.pocetNeodeslanych(prefs: prefs);
      expect(p.podleDruhu['jidla'], 1);
      expect(p.fronta['insulin_link'], 1);
      expect(p.fotky, 1);
      expect(p.telemetrie, 0);
      expect(p.blokujici, 3);
      expect(p.blokuje, isTrue);
      expect(p.popisCs(), contains('1 fotka'));
    });

    test('telemetrie sama nic neblokuje (O-3 b)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      await db.customStatement(
        'INSERT INTO app_event_logs (event_type, event_ts, idempotency_key, '
        'sync_status, created_at_local, updated_at_local) '
        "VALUES ('x', 0, 'k1', 'pending', 0, 0)",
      );
      final p = await db.pocetNeodeslanych(
        prefs: await SharedPreferences.getInstance(),
      );
      expect(p.telemetrie, 1);
      expect(p.blokuje, isFalse);
    });
  });

  group('O-1 / Q3 + d — přihlášení jiného účtu nebo serveru', () {
    test('odmitnuti_jiny_ucet_token_neulozen_nic_neodeslano_2026_10_27',
        () async {
      // 1 neodeslané jídlo účtu A, přihlášení účtem B na stejném serveru.
      await pripravUcet(ulozeneId: 1, ulozenyServer: _serverA);
      await jidlo('jidlo-A', stav: 'pending');
      when(() => api.login(email: 'b@example.com', password: 'p'))
          .thenAnswer((_) async => _jwt(2));

      await expectLater(
        repo.login(email: 'b@example.com', password: 'p'),
        throwsA(
          isA<NeodeslaneZaznamyException>()
              .having((e) => e.jinyServer, 'jinyServer', isFalse),
        ),
      );
      verifyNever(() => storage.saveAccessToken(any()));
      verifyNever(() => storage.saveBackgroundRefreshToken(any()));
      expect(await pocetJidel(), 1);
      final p = await db.pocetNeodeslanych(
        prefs: await SharedPreferences.getInstance(),
      );
      expect(p.podleDruhu['jidla'], 1);
      expect(await scope.getStoredAccountUserId(), 1);
    });

    test('neodeslany_zaznam_prepnuti_uctu_stejny_server_odmitnuto_2026_10_27 '
        '— ani obnova (auto-login) token cizího účtu neuloží', () async {
      await pripravUcet(ulozeneId: 1, ulozenyServer: _serverA);
      await jidlo('jidlo-A', stav: 'pending');
      when(() => storage.isLoggedInWithin(any())).thenAnswer((_) async => true);
      when(() => api.refresh()).thenAnswer((_) async => _jwt(2));

      expect(await repo.tryAutoLogin(), isFalse);
      verifyNever(() => storage.saveAccessToken(any()));
      expect(await pocetJidel(), 1);
    });

    test('stejné id, JINÝ server + neodeslané ⇒ odmítnuto (jinyServer)',
        () async {
      await pripravUcet(ulozeneId: 1, ulozenyServer: _serverA);
      await jidlo('jidlo-A', stav: 'pending');
      ServerConfig.nastavProTest(_serverB);
      when(() => api.login(email: 'a@example.com', password: 'p'))
          .thenAnswer((_) async => _jwt(1));

      await expectLater(
        repo.login(email: 'a@example.com', password: 'p'),
        throwsA(
          isA<NeodeslaneZaznamyException>()
              .having((e) => e.jinyServer, 'jinyServer', isTrue)
              .having((e) => e.puvodniServer, 'puvodniServer', _serverA),
        ),
      );
      verifyNever(() => storage.saveAccessToken(any()));
      expect(await pocetJidel(), 1);
    });

    test('zmena_serveru_stejne_id_smaze_data_2026_10_27 (audit B4) — '
        'bez neodeslaných ⇒ úklid jako čerstvý telefon', () async {
      await pripravUcet(ulozeneId: 1, ulozenyServer: _serverA);
      await jidlo('jidlo-A-synced', stav: 'synced');
      ServerConfig.nastavProTest(_serverB);
      when(() => api.login(email: 'a@example.com', password: 'p'))
          .thenAnswer((_) async => _jwt(1));

      await repo.login(email: 'a@example.com', password: 'p');

      expect(await pocetJidel(), 0, reason: 'data serveru A pryč');
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getString(ServerConfigKlice.bgAccountKey),
        '$_serverB|1',
      );
      expect(prefs.getString(ServerConfigKlice.activeAccountServer), _serverB);
    });

    test('aktualizace_z_1_36_bez_wipu_2026_10_27 (Q2) — chybí uložený server '
        '⇒ stejný účet, data zůstanou', () async {
      await pripravUcet(ulozeneId: 1);
      await jidlo('jidlo-synced', stav: 'synced');
      await jidlo('jidlo-pending', stav: 'pending');
      when(() => api.login(email: 'a@example.com', password: 'p'))
          .thenAnswer((_) async => _jwt(1));

      await repo.login(email: 'a@example.com', password: 'p');

      expect(await pocetJidel(), 2);
      verify(() => storage.saveAccessToken(any())).called(1);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(ServerConfigKlice.bgAccountKey), '$_serverA|1');
    });

    test('jePrepnutiUctu — čistá pravidla identity server + id', () {
      bool f(int? u, String? us, int n, String? c) => jePrepnutiUctu(
            ulozeneId: u,
            ulozenyServer: us,
            noveId: n,
            cilovyServer: c,
          );
      expect(f(null, null, 5, _serverA), isFalse, reason: 'první běh');
      expect(f(1, _serverA, 1, _serverA), isFalse);
      expect(f(1, null, 1, _serverA), isFalse, reason: 'před migrací');
      expect(f(1, _serverA, 2, _serverA), isTrue);
      expect(f(1, _serverA, 1, _serverB), isTrue);
    });
  });

  group('§3.7 — změna serveru a zahození', () {
    test('neodeslany_zaznam_zmena_serveru_odmitnuta_nic_nesmazano_2026_10_27',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ServerConfigKlice.origin: _serverA,
      });
      final prefs = await SharedPreferences.getInstance();
      await jidlo('jidlo-A', stav: 'pending');
      var overovano = false;
      final v = await zmenServer(
        _serverB,
        pocitej: () => db.pocetNeodeslanych(prefs: prefs),
        over: (o) async {
          overovano = true;
          return (stav: OvereniServeru.ok, moduly: VersionInfoModuly.neznamo);
        },
        prefs: prefs,
      );
      expect(v.stav, StavZmenyServeru.neodeslane);
      expect(v.pocet?.podleDruhu['jidla'], 1);
      expect(overovano, isFalse, reason: 'pojistka PŘED sítí');
      expect(prefs.getString(ServerConfigKlice.origin), _serverA);
      expect(ServerConfig.origin, _serverA);
      expect(await pocetJidel(), 1);
    });

    test('bez neodeslaných: ověření ⇒ uložení + zrcadlo izolátu', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      final v = await zmenServer(
        '$_serverB/',
        pocitej: () async => PocetNeodeslanych.nic,
        over: (o) async =>
            (stav: OvereniServeru.ok, moduly: VersionInfoModuly.neznamo),
        prefs: prefs,
      );
      expect(v.stav, StavZmenyServeru.ok);
      expect(prefs.getString(ServerConfigKlice.bgBackendUrl), _serverB);
      expect(prefs.getString(ServerConfigKlice.bgAccountKey), '$_serverB|');
    });

    test('na adrese neběží GlucoBite ⇒ nic se neuloží', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      final v = await zmenServer(
        _serverB,
        pocitej: () async => PocetNeodeslanych.nic,
        over: (o) async => (
          stav: OvereniServeru.neniGlucoBite,
          moduly: VersionInfoModuly.neznamo,
        ),
        prefs: prefs,
      );
      expect(v.stav, StavZmenyServeru.neniGlucoBite);
      expect(prefs.getString(ServerConfigKlice.origin), isNull);
    });

    test('zahodit_neodeslane_jen_po_opsani_slova_2026_10_27', () async {
      expect(slovoZahoditOpsano(''), isFalse);
      expect(slovoZahoditOpsano('zahod'), isFalse);
      expect(slovoZahoditOpsano(' zahodit '), isTrue);
      SharedPreferences.setMockInitialValues(<String, Object>{
        PocetNeodeslanych.prefFotkyJidel: jsonEncode({'u': '/f.jpg'}),
      });
      final prefs = await SharedPreferences.getInstance();
      await jidlo('pending', stav: 'pending');
      await jidlo('synced', stav: 'synced');
      final zahozeno = await db.zahodNeodeslane(prefs: prefs);
      expect(zahozeno.blokujici, 2);
      expect(await pocetJidel(), 1, reason: 'odeslané zůstává');
      expect((await db.pocetNeodeslanych(prefs: prefs)).blokuje, isFalse);
    });

    test('VV-B11: registrace podle serveru, starší server jako dřív', () {
      expect(
        ukazatRegistraci(flagBuildu: true, registraceNaServeru: null),
        isTrue,
      );
      expect(
        ukazatRegistraci(flagBuildu: true, registraceNaServeru: false),
        isFalse,
      );
      expect(
        ukazatRegistraci(flagBuildu: false, registraceNaServeru: true),
        isFalse,
      );
    });
  });

  group('§3.7 (a) — dialog odhlášení', () {
    testWidgets('odhlaseni_s_neodeslanymi_nabidne_odeslani_2026_10_27',
        (tester) async {
      var volano = 0;
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: LogoutConfirmDialog(
              neodeslane: const PocetNeodeslanych(
                podleDruhu: {'jidla': 2},
                fronta: {},
                fotky: 0,
                telemetrie: 0,
              ),
              odeslat: () async {
                volano++;
                return (pocet: PocetNeodeslanych.nic, chyba: null);
              },
            ),
          ),
        ),
      );
      expect(find.byKey(const ValueKey('logout-neodeslane')), findsOneWidget);
      expect(find.textContaining('2 jídla'), findsOneWidget);
      final tlacitko = find.byKey(const ValueKey('logout-nejdriv-odeslat'));
      await tester.ensureVisible(tlacitko);
      await tester.pump();
      await tester.tap(tlacitko);
      await tester.pump();
      await tester.pump();
      expect(volano, 1);
      expect(
        find.byKey(const ValueKey('logout-odeslani-zprava')),
        findsOneWidget,
      );
      expect(find.byKey(const ValueKey('logout-neodeslane')), findsNothing);
    });

    testWidgets('bez neodeslaných vypadá dialog jako dřív', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: LogoutConfirmDialog()),
        ),
      );
      expect(find.byKey(const ValueKey('logout-neodeslane')), findsNothing);
      expect(
        find.byKey(const ValueKey('logout-nejdriv-odeslat')),
        findsNothing,
      );
    });
  });
}
