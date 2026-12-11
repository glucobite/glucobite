/// ════════════════════════════════════════════════════════════════════════
/// V5-Z1 (26. 9. 2026) — zbytky z PREDAT (mobil).
///
///   P2    LLU poller běží i po zmizení sledovaného člověka (5min kontrola).
///   P14   přihlášení: po dočasné chybě sítě „Zkusit znovu" (bez hesla).
///   P16   neplatný formát uloženého klíče DB ⇒ nový slot (ne pád appky).
///   V4O-1 přepnutí účtu ruší i „Dochází náplň" / „Vyměň jehlu" účtu A.
///   V4O-2 katalog „Čím léčím hypo": přepnutí účtu během zápisu ⇒ zápis se
///         zahodí a ⛔ neoznačí se jako katalog nového účtu.
///   V5-E Předat 1–2  úklid exportů při smazání účtu a při startu.
///   O-V4O-1 → B  HC: den prázdný 3× ⇒ opravdu prázdný (marker jde dál).
///   O-V4O-2 → B  fronta sync: > 7 dní neodeslatelná ⇒ ⚠ „nejde odeslat",
///                V2b-8 panel s odkazem do katalogu / historie.
///
/// PROČ BY TO NA KÓDU PŘED 26. 9. SPADLO — u každé skupiny v komentáři.
/// Většina nových symbolů dnes neexistuje ⇒ soubor se nezkompiluje
/// (`lluSpustitPollerPoStartu`, `loginNabidnoutZkusitZnovu`,
/// `AccountSwitchCleanup.idPripominekPer`,
/// `RescueCatalogService.debugPoZapisuPolozek`,
/// `HealthConnectForegroundSync.prazdnyDenPokusu`,
/// `SyncQueueDao.watchVyzadujePozornost`, `SyncPozornost`).
///
///     cd mobile && flutter test test/core/services/v5_z1_zbytky_2026_09_26_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection;
import 'package:drift/native.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/db_encryption_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/health_connect_foreground_sync.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/data/models/health_connect_data.dart';
import 'package:mobile/data/remote/rescue_items_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/domain/entities/rescue_item.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/login_page.dart';
import 'package:mobile/presentation/widgets/pending_sync_indicator.dart';

/// Trezor v paměti.
class _Trezor implements FlutterSecureStorage {
  final Map<String, String> data = <String, String>{};
  final List<String> zapsaneKlice = <String>[];

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async =>
      data[key];

  @override
  Future<void> write({
    required String key,
    required String? value,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    zapsaneKlice.add(key);
    if (value == null) {
      data.remove(key);
    } else {
      data[key] = value;
    }
  }

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    data.remove(key);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Notifikační brána — jen zapisuje, co se rušilo.
class _Brana implements NotificationGateway {
  final List<int> zruseno = <int>[];

  @override
  Future<void> cancel(int id) async {
    zruseno.add(id);
  }

  @override
  Future<void> show(int id, NotificationSpec spec) async {}

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async =>
      false;

  @override
  Future<Set<int>?> pendingAlarmIds() async => <int>{};

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Serverový katalog léčby hypa na oko.
class _RescueApi implements RescueItemsApiClient {
  List<Map<String, dynamic>> serverItems = <Map<String, dynamic>>[];

  @override
  Future<
      ({
        List<Map<String, dynamic>> items,
        List<Map<String, dynamic>> suggestions,
      })> list() async =>
      (
        items: serverItems,
        suggestions: const <Map<String, dynamic>>[],
      );

  @override
  Future<List<Map<String, dynamic>>> putAll(
    List<Map<String, dynamic>> items,
  ) async =>
      const <Map<String, dynamic>>[];

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

const RescueItem _tableta = RescueItem(
  itemKey: 'tableta',
  name: 'Glukózová tableta',
  unitLabel: 'tableta',
  gramsPerUnit: 5,
);

String _iso(DateTime d) => '${d.year.toString().padLeft(4, '0')}-'
    '${d.month.toString().padLeft(2, '0')}-'
    '${d.day.toString().padLeft(2, '0')}';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.resetStatic();
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  // ───────────────────────────────────────────────────────────────── P2
  group('P2 — LLU poller po startu i při zmizelém člověku', () {
    test('missing ⇒ poller běží (5min kontrola), výběr/nic ⇒ ne', () {
      expect(
        lluSpustitPollerPoStartu(
          maSpojeni: true,
          stav: LluPatientStatus.ok,
        ),
        isTrue,
      );
      // ⭐ Dřív `if (hasConn)` ⇒ zmizelý člověk se znovu ověřil až při
      // dalším startu appky.
      expect(
        lluSpustitPollerPoStartu(
          maSpojeni: false,
          stav: LluPatientStatus.missing,
        ),
        isTrue,
      );
      for (final s in <LluPatientStatus>[
        LluPatientStatus.selectionRequired,
        LluPatientStatus.noConnections,
        LluPatientStatus.notFound,
        LluPatientStatus.unknown,
      ]) {
        expect(
          lluSpustitPollerPoStartu(maSpojeni: false, stav: s),
          isFalse,
          reason: s.name,
        );
      }
    });

    test('injection.dart rozhoduje přes lluSpustitPollerPoStartu', () {
      final s = File('lib/injection.dart').readAsStringSync();
      expect(s, contains('lluSpustitPollerPoStartu('));
      expect(s, contains('stav: lluService.patientStatus'));
    });
  });

  // ──────────────────────────────────────────────────────────────── P14
  group('P14 — „Zkusit znovu" po dočasné chybě přihlášení', () {
    test('rozhodnutí: jen když přihlášení zůstalo a neodhlásil server', () {
      expect(
        loginNabidnoutZkusitZnovu(
          autoLoginOk: false,
          prihlaseniZustalo: true,
          vynuceneOdhlaseni: false,
        ),
        isTrue,
      );
      // Server odhlásil (AUD-03) ⇒ vlastní karta, ⛔ žádné „zkusit znovu".
      expect(
        loginNabidnoutZkusitZnovu(
          autoLoginOk: false,
          prihlaseniZustalo: true,
          vynuceneOdhlaseni: true,
        ),
        isFalse,
      );
      // Přihlášení uklizené (401/403) ⇒ jen formulář.
      expect(
        loginNabidnoutZkusitZnovu(
          autoLoginOk: false,
          prihlaseniZustalo: false,
          vynuceneOdhlaseni: false,
        ),
        isFalse,
      );
      expect(
        loginNabidnoutZkusitZnovu(
          autoLoginOk: true,
          prihlaseniZustalo: true,
          vynuceneOdhlaseni: false,
        ),
        isFalse,
      );
    });

    test('obrazovka má tlačítko, které znovu zkusí automatické přihlášení', () {
      final s = File('lib/presentation/pages/auth/login_page.dart')
          .readAsStringSync();
      // PA-P3a (l10n): text tlačítka je v ARB pod `loginRetry`.
      expect(s, contains('label: Text(l10n.loginRetry)'));
      final arbCs = jsonDecode(File('lib/l10n/app_cs.arb').readAsStringSync())
          as Map<String, dynamic>;
      expect(arbCs['loginRetry'], 'Zkusit znovu');
      expect(s, contains('onPressed: _zkousimZnovu ? null : _zkusitZnovu'));
      final i = s.indexOf('Future<void> _zkusitZnovu()');
      expect(i, greaterThan(0));
      expect(s.substring(i, i + 900), contains('_autoLoginSLimitem(authRepo)'));
    });
  });

  // ──────────────────────────────────────────────────────────────── P16
  group('P16 — neplatný formát klíče DB ⇒ nový slot, ⛔ žádný pád', () {
    test('slot 1 nečitelný formát ⇒ klíč do slotu 2, slot 1 BEZE ZMĚNY',
        () async {
      // Dnes: `throw FormatException` ⇒ DB se neotevře ⇒ appka bez alarmů.
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.dbKeyCreatedAt: 1750000000000,
      });
      final trezor = _Trezor()..data['db_sqlcipher_key'] = 'tohle-neni-klic';
      final sluzba = DbEncryptionService(
        storage: trezor,
        pauzaMeziPokusy: Duration.zero,
      );

      final klic = await sluzba.getOrCreateKeyHex();

      expect(klic, matches(RegExp(r'^[0-9a-f]{64}$')));
      expect(trezor.data['db_sqlcipher_key'], 'tohle-neni-klic',
          reason: '⛔ nečitelná hodnota se nepřepisuje ani nemaže',);
      expect(trezor.zapsaneKlice, isNot(contains('db_sqlcipher_key')));
      expect(trezor.data['db_sqlcipher_key_v2'], klic);
      expect(sluzba.klicBylZtracen, isTrue,
          reason: 'stará DB ⇒ karanténa, ⛔ ne smazání',);

      // Další start: klíč z nového slotu, nic se nezapisuje.
      final zapisuPred = trezor.zapsaneKlice.length;
      final znovu = DbEncryptionService(
        storage: trezor,
        pauzaMeziPokusy: Duration.zero,
      );
      expect(await znovu.getOrCreateKeyHex(), klic);
      expect(trezor.zapsaneKlice.length, zapisuPred);
      expect(znovu.klicBylZtracen, isFalse);
    });
  });

  // ─────────────────────────────────────────────────────────────── V4O-1
  group('V4O-1 — přepnutí účtu ruší náplň a jehlu účtu A', () {
    final pera = jsonEncode(<Map<String, Object?>>[
      <String, Object?>{'penId': 'pero-rapid', 'name': 'Fiasp'},
      <String, Object?>{'penId': 'pero-basal', 'name': 'Tresiba'},
    ]);

    test('ID se počítají stejně jako v InsulinCartridgeReminderService', () {
      final ids = AccountSwitchCleanup.idPripominekPer(pera);
      expect(
        ids,
        containsAll(<int>[
          InsulinCartridgeReminderService.notifIdFor('pero-rapid'),
          InsulinCartridgeReminderService.notifIdForNeedle('pero-rapid'),
          InsulinCartridgeReminderService.notifIdFor('pero-basal'),
          InsulinCartridgeReminderService.notifIdForNeedle('pero-basal'),
        ]),
      );
      // Nečitelné / prázdné ⇒ nic, ⛔ nevyhazuje.
      expect(AccountSwitchCleanup.idPripominekPer(null), isEmpty);
      expect(AccountSwitchCleanup.idPripominekPer(''), isEmpty);
      expect(AccountSwitchCleanup.idPripominekPer('{rozbite'), isEmpty);
    });

    test('smazOsobniNastaveni zruší připomínky per účtu A (před smazáním '
        'trezoru)', () async {
      // Dnes: `_zrusPripominkyUctu` ID 4000+/5000+ neznal ⇒ „Dochází
      // náplň" účtu A přišla i účtu B.
      final trezor = _Trezor()..data['pen_configs'] = pera;
      final brana = _Brana();
      PizzaEffectReminderService.gatewayOverride = brana;
      addTearDown(() => PizzaEffectReminderService.gatewayOverride = null);

      await AccountSwitchCleanup.smazOsobniNastaveni(
        trezor: trezor,
        brana: brana,
      );

      expect(
        brana.zruseno,
        containsAll(<int>[
          InsulinCartridgeReminderService.notifIdFor('pero-rapid'),
          InsulinCartridgeReminderService.notifIdForNeedle('pero-basal'),
        ]),
      );
      expect(trezor.data.containsKey('pen_configs'), isFalse,
          reason: 'trezor účtu A se dál uklízí',);
    });
  });

  // ─────────────────────────────────────────────────────────────── V4O-2
  group('V4O-2 — katalog hypa: přepnutí účtu během zápisu', () {
    tearDown(() => RescueCatalogService.debugPoZapisuPolozek = null);

    test('⭐ účet se přepne mezi zápisem a _setOwner ⇒ zápis A zahozen, '
        'vlastník ⛔ není B', () async {
      final scope = AccountScope();
      await scope.setActiveAccountUserId(1);
      final api = _RescueApi()
        ..serverItems = <Map<String, dynamic>>[_tableta.toJson()];
      final sluzba = RescueCatalogService(api: api, accountScope: scope);
      RescueCatalogService.debugPoZapisuPolozek = () async {
        await scope.setActiveAccountUserId(2);
      };

      final ok = await sluzba.refresh(force: true);

      expect(ok, isFalse);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('rescue_catalog_owner_user_id'), isNot(2));
      expect(prefs.getString('rescue_catalog_items'), isNull);
      expect(await sluzba.items(), isEmpty,
          reason: 'účet B ⛔ nesmí vidět, čím léčí hypo účet A',);
    });

    test('bez přepnutí se katalog uloží a označí vlastníkem (pojistka)',
        () async {
      final scope = AccountScope();
      await scope.setActiveAccountUserId(1);
      final api = _RescueApi()
        ..serverItems = <Map<String, dynamic>>[_tableta.toJson()];
      final sluzba = RescueCatalogService(api: api, accountScope: scope);

      expect(await sluzba.refresh(force: true), isTrue);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('rescue_catalog_owner_user_id'), 1);
      expect(await sluzba.items(), hasLength(1));
    });
  });

  // ───────────────────────────────────────────────────────── V5-E Předat
  group('V5-E Předat 1–2 — úklid exportů', () {
    test('smazání účtu (purgeLocalAccountData) maže všechny exporty', () {
      final s = File('lib/data/repositories/auth_repository_impl.dart')
          .readAsStringSync();
      final i = s.indexOf('Future<void> purgeLocalAccountData()');
      expect(i, greaterThan(0));
      final j = s.indexOf('await _forceCleanup();', i);
      expect(j, greaterThan(i));
      expect(
        s.substring(i, j),
        contains('await AccountSwitchCleanup.smazExporty();'),
      );
    });

    test('start appky uklidí exporty starší než lhůta', () {
      final s = File('lib/main.dart').readAsStringSync();
      expect(s, contains('AccountSwitchCleanup.smazExporty('));
      expect(s, contains('starsiNez: AccountSwitchCleanup.exportyLhuta'));
    });
  });

  // ───────────────────────────────────────────────────────────── O-V4O-1
  group('O-V4O-1 → B — HC den prázdný 3× ⇒ opravdu prázdný', () {
    test('⭐ D-3 prázdný: 1.–2. doplnění marker drží, 3. ho pustí dál',
        () async {
      // Dnes: marker na D-4 napořád (do vypadnutí z 7denního okna) a každé
      // doplnění čte znovu celý týden.
      var now = DateTime(2026, 9, 7, 10);
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.hcBackfilledThroughDay: '2026-09-03',
      });
      const prazdny = '2026-09-04';
      final sync = HealthConnectForegroundSync(
        fetchDay: (day) async {
          final d = DateTime(day.year, day.month, day.day);
          if (_iso(d) == prazdny) return HealthConnectData(date: d);
          return HealthConnectData(date: d, steps: 1000);
        },
        uploadDaily: (_) async => true,
        uploadHr: (_) async => true,
        clock: () => now,
      );
      final prefs = await SharedPreferences.getInstance();

      await sync.maybeSync();
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-03');
      now = now.add(const Duration(hours: 6, minutes: 1));
      await sync.maybeSync();
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-03',
          reason: '2 prázdné pokusy — pořád může jít o selhané čtení',);

      now = now.add(const Duration(hours: 6, minutes: 1));
      await sync.maybeSync();
      expect(
        HealthConnectForegroundSync.prazdnyDenPokusu,
        3,
      );
      expect(prefs.getString(PrefKeys.hcBackfilledThroughDay), '2026-09-06',
          reason: '3. prázdné čtení ⇒ den je opravdu prázdný, marker jde dál',);
    });

    test('den, který mezitím data dostal, se počítadla zbaví', () async {
      var now = DateTime(2026, 9, 7, 10);
      SharedPreferences.setMockInitialValues(<String, Object>{
        PrefKeys.hcBackfilledThroughDay: '2026-09-03',
      });
      var prazdny = true;
      final nahrano = <String>[];
      final sync = HealthConnectForegroundSync(
        fetchDay: (day) async {
          final d = DateTime(day.year, day.month, day.day);
          if (prazdny && _iso(d) == '2026-09-04') {
            return HealthConnectData(date: d);
          }
          return HealthConnectData(date: d, steps: 500);
        },
        uploadDaily: (data) async {
          nahrano.add(_iso(data.date));
          return true;
        },
        uploadHr: (_) async => true,
        clock: () => now,
      );
      final prefs = await SharedPreferences.getInstance();

      await sync.maybeSync();
      expect(
        prefs.getString(PrefKeys.hcEmptyDayAttempts),
        contains('"2026-09-04"'),
      );

      prazdny = false;
      now = now.add(const Duration(hours: 6, minutes: 1));
      await sync.maybeSync();
      expect(nahrano, contains('2026-09-04'));
      expect(prefs.getString(PrefKeys.hcEmptyDayAttempts), isNull);
    });
  });

  // ───────────────────────────────────────────────── O-V4O-2 + V2b-8
  group('O-V4O-2 → B + V2b-8 — fronta: co vyžaduje pozornost', () {
    late AppDatabase db;

    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
    });

    tearDown(() async {
      await db.close();
    });

    test('⭐ položka odmítaná > 7 dní ⇒ „nejde odeslat" (⛔ nesmazaná)',
        () async {
      // Dnes: taková položka se zkoušela navždy a appka o ní mlčela.
      final dao = db.syncQueueDao;
      final jidlo = await dao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'jidlo-500',
        operation: 'create',
      );
      await dao.markAttempt(id: jidlo, error: 'HTTP 500');
      final rozdil = await dao.enqueue(
        entityType: SyncService.frontaRozdilKatalogu,
        entityLocalUuid: '7',
        operation: 'update',
      );
      await dao.markDeadLetter(id: rozdil, error: '{}');
      final cerstva = await dao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'nova',
        operation: 'create',
      );
      expect(cerstva, isPositive);

      final zaTyden = DateTime.now().add(const Duration(days: 8));
      final radky = await dao.watchVyzadujePozornost(ted: zaTyden).first;
      final p = SyncPozornost.z(radky);
      expect(p.nejdeOdeslat, 1);
      expect(p.katalog, 1);
      expect(p.historie, 0);
      // PA-P3a (l10n): texty z ARB, kontrola v češtině jako dřív.
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(p.popis(cs), contains('Nejde odeslat'));
      expect(p.popis(cs), contains('Nic se nemaže'));

      // Po 1 dni ještě ne (jen dead-letter rozdíl katalogu).
      final zitra = DateTime.now().add(const Duration(days: 1));
      final brzy =
          SyncPozornost.z(await dao.watchVyzadujePozornost(ted: zitra).first);
      expect(brzy.nejdeOdeslat, 0);
      expect(brzy.katalog, 1);

      // ⛔ Nic se nemaže — položka je dál ve frontě a zkouší se.
      expect(
        (await dao.getAllQueued()).map((r) => r.entityLocalUuid),
        containsAll(<String>['jidlo-500', 'nova']),
      );
      expect(SyncQueueDao.nejdeOdeslatPo, const Duration(days: 7));
    });

    test('V2b-8: panel odkazuje do katalogu i historie (ne jen sync)', () {
      final s = File('lib/presentation/widgets/pending_sync_indicator.dart')
          .readAsStringSync();
      expect(s, contains("jdi('meals-catalog')"));
      expect(s, contains("jdi('record-history')"));
      final d = File('lib/presentation/pages/dashboard/dashboard_page.dart')
          .readAsStringSync();
      expect(d, contains('const SyncPozornostIkona()'));
    });
  });
}
