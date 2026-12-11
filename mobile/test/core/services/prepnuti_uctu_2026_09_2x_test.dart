// V4-B (audit 2026-09-25): přepnutí účtu na sdíleném telefonu ⇒ ⛔ nic od
// předchozího člověka (připomínky, katalog léčby hypo, cache odpovědí,
// záznamy z hledání) + historie záznamů (rozsah dní, čas jídla).
//
// Nálezy: M07, M35, M36, M50, M51, M64 + PŘEDAT P3 (práh po jídle),
// V2b-5 / O62 (čas jídla v budoucnu).
//
// ⭐ Každý test popisuje SPRÁVNÉ chování. U každého je napsáno, proč by na
// kódu před V4-B spadl. (Flutter se v balíku nespouštěl — ověří majitel
// přes `gb.ps1 mobil`.)
//
// ⛔ Pojistky, které tu zůstávají zelené i dnes a hlídají, že úklid nesáhl
// dál, než smí: klíč šifrované databáze (AUD-04) a ID alarmů glykémie.
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'dart:ui' show Locale;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/bp_reminder_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/core/services/rescue_catalog_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/utils/async_cache.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/rescue_items_api_client.dart';
import 'package:mobile/domain/entities/rescue_item.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/cgm_source_priority_section.dart';
import 'package:mobile/presentation/pages/record_history/record_history_cubit.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';
import 'package:mobile/presentation/widgets/data_source_priority_section.dart';

import '../../helpers/mock_sync_service.dart';

// ─────────────────────────────────────────────────────────── podvrhy ──

class _TrezorVPameti implements FlutterSecureStorage {
  final Map<String, String> data = {};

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

/// Notifikační brána na oko — jen si zapisuje, co se rušilo.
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

  // Paralelní balík (V4-A) může rozhraní rozšířit — test se tím nerozbije.
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Serverový katalog „Čím léčím hypo" na oko; umí PODRŽET odpověď.
class _RescueApi implements RescueItemsApiClient {
  List<Map<String, dynamic>> serverItems = <Map<String, dynamic>>[];
  final List<List<Map<String, dynamic>>> puty =
      <List<Map<String, dynamic>>>[];

  Completer<void>? drzList;
  Completer<void>? drzPut;
  final Completer<void> listZavolan = Completer<void>();
  final Completer<void> putZavolan = Completer<void>();

  @override
  Future<
      ({
        List<Map<String, dynamic>> items,
        List<Map<String, dynamic>> suggestions,
      })> list() async {
    if (!listZavolan.isCompleted) listZavolan.complete();
    final c = drzList;
    if (c != null) {
      drzList = null;
      await c.future;
    }
    return (
      items: serverItems,
      suggestions: const <Map<String, dynamic>>[],
    );
  }

  @override
  Future<List<Map<String, dynamic>>> putAll(
    List<Map<String, dynamic>> items,
  ) async {
    puty.add(items);
    if (!putZavolan.isCompleted) putZavolan.complete();
    final c = drzPut;
    if (c != null) {
      drzPut = null;
      await c.future;
    }
    return const <Map<String, dynamic>>[];
  }

  @override
  Future<void> delete(String itemKey) async {}

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _MockApiClient extends Mock implements ApiClient {}

/// HTTP na oko pro hledání v Deníku — odpověď drží, dokud ji test nepustí.
class _DrzeneHttp implements HttpClientAdapter {
  _DrzeneHttp(this.telo);

  final Object telo;
  final Completer<void> zavolano = Completer<void>();
  final Completer<void> pustit = Completer<void>();

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (!zavolano.isCompleted) zavolano.complete();
    await pustit.future;
    return ResponseBody.fromString(
      jsonEncode(telo),
      200,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

// ──────────────────────────────────────────────────────── pomocníci ──

const RescueItem _tableta5 = RescueItem(
  itemKey: 'tableta',
  name: 'Glukózová tableta',
  unitLabel: 'tableta',
  gramsPerUnit: 5,
);

const RescueItem _tableta4 = RescueItem(
  itemKey: 'tableta',
  name: 'Glukózová tableta',
  unitLabel: 'tableta',
  gramsPerUnit: 4,
);

/// Telefon účtu A těsně před přepnutím (připomínky, práh po jídle, katalog).
Map<String, Object> _prefsUctuA() => <String, Object>{
      // ⭐ M07: připomínka dávky účtu A — „aplikuj 10 U ve 20:00"
      InsulinDoseReminderService.kEnabled: true,
      InsulinDoseReminderService.kHour: 20,
      InsulinDoseReminderService.kMinute: 0,
      InsulinDoseReminderService.kUnits: 10.0,
      InsulinDoseReminderService.kType: 'long',
      // 🔴 klepnutí na „Uložit dávku" z notifikace účtu A
      InsulinDoseReminderService.kPendingSave: true,
      // M07: tlak + pizza účtu A
      'bp_reminder_enabled': true,
      'bp_reminder_interval': 14,
      // V4-Z (V4-A M63): kotva termínu připomínky tlaku = čas zapnutí účtem A
      BpReminderService.kEnabledAtMs: 1758000000000,
      'pizza_pending_dose': 2.0,
      'pizza_pending_meal_name': 'Pizza účtu A',
      // V4-Z (V4-F2 M33): offline volba priority účtu A čeká na odeslání
      CgmPriorityServerSync.prefKeyPending: '{"user_id":1}',
      WearablePriorityServerSync.prefKeyPending: '{"user_id":1}',
      // P3: neodeslaný práh po jídle účtu A
      UserSettingsService.postMealThresholdKey: 7.5,
      UserSettingsService.postMealThresholdPendingKey: true,
      // M50: katalog léčby hypo účtu A
      'rescue_catalog_items': jsonEncode(<Map<String, dynamic>>[
        _tableta5.toJson(),
      ]),
      'rescue_catalog_owner_user_id': 1,
      'rescue_catalog_dirty': true,
      // 🖥️ značky ZAŘÍZENÍ — ⛔ musí přežít
      PrefKeys.dbKeyActiveSlot: 2,
      PrefKeys.dbKeyCreatedAt: 1750000000000,
    };

Map<String, String> _trezorUctuA() => <String, String>{
      'biometric_email': 'ucetA@example.com',
      'next_appointment_at_ms': '1790000000000',
      // 🔴🔴 klíče databáze — patří ZAŘÍZENÍ, ⛔ nikdy se nemažou
      'db_sqlcipher_key': 'klic-slot-1',
      'db_sqlcipher_key_v2': 'klic-slot-2',
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _TrezorVPameti trezor;
  late _Brana brana;

  setUp(() {
    SharedPreferences.setMockInitialValues(_prefsUctuA());
    trezor = _TrezorVPameti()..data.addAll(_trezorUctuA());
    brana = _Brana();
    PizzaEffectReminderService.gatewayOverride = brana;
    AsyncTtlCache.clear();
  });

  tearDown(() async {
    PizzaEffectReminderService.gatewayOverride = null;
    AsyncTtlCache.clear();
    await GetIt.instance.reset();
  });

  Future<SharedPreferences> prepni() async {
    await AccountSwitchCleanup.smazOsobniNastaveni(
      trezor: trezor,
      brana: brana,
    );
    return SharedPreferences.getInstance();
  }

  // ═══════════════════════════════════════════════════════════════ M07
  group('⭐ M07: připomínky účtu A po přepnutí ⛔ nepřijdou', () {
    test(
        '⭐ připomínka dávky „10 U ve 20:00" účtu A: budíky 4500 + '
        '7001–7007 zrušené a žádný klíč insulin_dose_* nezůstal', () async {
      // Dnes by spadl: `smazOsobniNastaveni` nemá parametr `brana` a
      // `insulin_dose_*` nemaže ⇒ účtu B ve 20:00 přijde „aplikuj 10 U"
      // a „Uložit dávku" mu zapíše cizí dávku (⇒ i do IOB).
      final prefs = await prepni();

      final zbyle = prefs
          .getKeys()
          .where((k) => k.startsWith('insulin_dose_'))
          .toList();
      expect(
        zbyle,
        isEmpty,
        reason: '🔴 `$zbyle` patří účtu A — hlavně '
            '`insulin_dose_pending_save` by účtu B zapsal cizí dávku.',
      );
      expect(
        brana.zruseno,
        containsAll(<int>[
          InsulinDoseReminderService.notifId,
          for (var i = 1; i <= 7; i++) 7000 + i,
        ]),
      );
    });

    test('⭐ tlak (42), kontrola u lékaře (50, 51) a pizza (30) zrušené',
        () async {
      // Dnes by spadl: fronta `ScheduledNotificationQueue` se při přepnutí
      // nečistila ⇒ účtu B přišla „kontrola za 2 dny" i „druhá dávka
      // pizzy" k jídlu účtu A.
      final prefs = await prepni();

      expect(brana.zruseno, containsAll(<int>[42, 50, 51, 30]));
      expect(
        prefs.getKeys().where(
              (k) =>
                  k.startsWith('pizza_pending_') ||
                  k.startsWith('bp_reminder_'),
            ),
        isEmpty,
        reason: 'Bez smazání nastavení by fronta připomínku tlaku pro '
            'účet B hned zase naplánovala.',
      );
    });

    test('⛔ úklid neruší NIC jiného — alarmy glykémie mají jiná ID', () async {
      // Pojistka DK5: přepnutí účtu nesmí ztišit alarm. Rušíme přesně
      // vyjmenované připomínky, nic víc.
      await prepni();
      expect(
        brana.zruseno.toSet(),
        <int>{4500, 7001, 7002, 7003, 7004, 7005, 7006, 7007, 42, 50, 51, 30},
      );
    });
  });

  // ════════════════════════════════════════════════════════ P3 / klíče
  group('PŘEDAT P3: práh kontroly po jídle', () {
    test('⭐ neodeslaný práh 7,5 účtu A se ⛔ neodešle do profilu účtu B',
        () async {
      // Dnes by spadl: `post_meal_threshold(_pending)` nebyly v
      // `prefsOsobni` ⇒ `flushPendingPostMealThreshold` by po přihlášení
      // účtu B poslal 7,5 do JEHO profilu.
      final prefs = await prepni();
      expect(prefs.getDouble(UserSettingsService.postMealThresholdKey), isNull);
      expect(
        UserSettingsService.isPostMealThresholdPending(prefs),
        isFalse,
      );
    });
  });

  // ════════════════════════════════════════════════ V4-Z (PŘEDAT V4-A/F2)
  group('V4-Z: nové osobní příznaky z V4-A a V4-F2', () {
    test('⭐ kotva připomínky tlaku účtu A (bp_reminder_enabled_at_ms) je pryč',
        () async {
      // PŘEDAT V4-A č. 4. Kryje ji prefix `bp_reminder_` (V4-B) — test
      // hlídá, že se klíč z prefixu nevymaní (přejmenování konstanty).
      // Bez úklidu by se první připomínka účtu B počítala od okamžiku, kdy
      // si ji zapnul účet A (M63).
      expect(
        BpReminderService.kEnabledAtMs,
        startsWith(AccountSwitchCleanup.kPrefixPripominkyTlaku),
      );
      final prefs = await prepni();
      expect(prefs.containsKey(BpReminderService.kEnabledAtMs), isFalse);
    });

    test('⭐ čekající volba priority účtu A (CGM i náramky) je pryč',
        () async {
      // PŘEDAT V4-F2 č. 2. Dnes by spadl: příznaky nebyly v `prefsOsobni`
      // ⇒ po přepnutí zůstaly ležet (pro účet B neplatné, ale cizí).
      final prefs = await prepni();
      expect(prefs.containsKey(CgmPriorityServerSync.prefKeyPending), isFalse);
      expect(
        prefs.containsKey(WearablePriorityServerSync.prefKeyPending),
        isFalse,
      );
    });

    test('🪤 opsaná jména klíčů sedí se službami (přejmenování nerozpojí)',
        () {
      expect(
        AccountSwitchCleanup.kCgmPriorityPendingPush,
        CgmPriorityServerSync.prefKeyPending,
      );
      expect(
        AccountSwitchCleanup.kWearablePriorityPendingPush,
        WearablePriorityServerSync.prefKeyPending,
      );
      expect(
        AccountSwitchCleanup.prefsOsobni,
        containsAll(<String>[
          CgmPriorityServerSync.prefKeyPending,
          WearablePriorityServerSync.prefKeyPending,
        ]),
      );
    });

    test('⛔ úklid příznaků nesahá na klíč DB ani na alarmová ID', () async {
      await prepni();
      expect(trezor.data['db_sqlcipher_key'], 'klic-slot-1');
      expect(trezor.data['db_sqlcipher_key_v2'], 'klic-slot-2');
      expect(
        AccountSwitchCleanup.prefsOsobni
            .where((k) => k.startsWith('db_sqlcipher_key')),
        isEmpty,
      );
      expect(
        brana.zruseno.toSet(),
        <int>{4500, 7001, 7002, 7003, 7004, 7005, 7006, 7007, 42, 50, 51, 30},
      );
    });
  });

  group('🔴🔴 ⛔ klíč šifrované databáze se NIKDY nemaže (AUD-04)', () {
    test('db_sqlcipher_key i sloty _v<n> + aktivní slot přežijí', () async {
      final prefs = await prepni();
      expect(trezor.data['db_sqlcipher_key'], 'klic-slot-1');
      expect(trezor.data['db_sqlcipher_key_v2'], 'klic-slot-2');
      expect(prefs.containsKey(PrefKeys.dbKeyActiveSlot), isTrue);
      expect(prefs.containsKey(PrefKeys.dbKeyCreatedAt), isTrue);
      expect(
        AccountSwitchCleanup.trezorOsobni
            .where((k) => k.startsWith('db_sqlcipher_key')),
        isEmpty,
      );
      // …a osobní věci z trezoru pryč jsou (úklid opravdu proběhl).
      expect(trezor.data['biometric_email'], isNull);
      expect(trezor.data['next_appointment_at_ms'], isNull);
    });
  });

  // ═══════════════════════════════════════════════════════════════ M50
  group('🔒 M50: katalog „Čím léčím hypo" účtu A po přepnutí', () {
    test('⭐ účet B ⛔ neuvidí tabletu 5 g účtu A (paměť služby)', () async {
      // Dnes by spadl: `items()` vracel `_memItems` bez kontroly vlastníka
      // ⇒ v dialogu „Léčím hypo" účtu B visela tableta účtu A.
      final scope = AccountScope();
      await scope.setActiveAccountUserId(1);
      final api = _RescueApi();
      final sluzba = RescueCatalogService(api: api, accountScope: scope);
      await sluzba.save(<RescueItem>[_tableta5]);
      expect(await sluzba.items(), hasLength(1));

      // Přepnutí jako v `_reconcileAccount`: login ⇒ nová generace,
      // úklid, nové aktivní id.
      AccountScope.bumpGeneration('test-login');
      await AccountSwitchCleanup.smazOsobniNastaveni(
        trezor: trezor,
        brana: brana,
      );
      await scope.setActiveAccountUserId(2);

      expect(await sluzba.items(), isEmpty);
      final prefs = await SharedPreferences.getInstance();
      for (final klic in RescueCatalogService.klicePrefs) {
        expect(prefs.containsKey(klic), isFalse, reason: '$klic účtu A');
      }
    });

    test('⭐ i BEZ úklidu stačí změna účtu — paměť se zahodí', () async {
      // Dnes by spadl: `_memItems` přežije; vlastníka hlídal jen `_readList`.
      final scope = AccountScope();
      await scope.setActiveAccountUserId(1);
      final sluzba = RescueCatalogService(api: _RescueApi(), accountScope: scope);
      await sluzba.save(<RescueItem>[_tableta5]);

      await scope.setActiveAccountUserId(2); // bumpne generaci

      expect(await sluzba.items(), isEmpty);
    });

    test('⭐ odpověď serveru účtu A, která dorazí PO přepnutí, se nezapíše',
        () async {
      // Dnes by spadl: `refresh` po `await _api.list()` zapsal položky
      // a `_setOwner()` je označil jako katalog NOVÉHO účtu (id 2).
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final scope = AccountScope();
      await scope.setActiveAccountUserId(1);
      final api = _RescueApi()
        ..serverItems = <Map<String, dynamic>>[_tableta5.toJson()]
        ..drzList = Completer<void>();
      final drz = api.drzList!;
      final sluzba = RescueCatalogService(api: api, accountScope: scope);

      final beh = sluzba.refresh(force: true);
      await api.listZavolan.future;
      await scope.setActiveAccountUserId(2);
      drz.complete();
      await beh;

      expect(await sluzba.items(), isEmpty);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getInt('rescue_catalog_owner_user_id'), isNot(2));
    });
  });

  // ═══════════════════════════════════════════════════════════════ M51
  group('⭐ M51: dvě rychlé úpravy katalogu ⇒ na server dojde ta druhá', () {
    test('save(5 g) → během PUT save(4 g) → druhý PUT se 4 g, dirty až pak',
        () async {
      // Dnes by spadl: druhé `pushIfDirty` se při běžícím PUT zahodilo
      // a první PUT (5 g) po dokončení bezpodmínečně shodil „dirty" ⇒
      // 4 g se na server nikdy nedostaly a další `refresh` vrátil 5 g.
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final api = _RescueApi()..drzPut = Completer<void>();
      final drz = api.drzPut!;
      final sluzba = RescueCatalogService(api: api);

      final prvni = sluzba.save(<RescueItem>[_tableta5]);
      await api.putZavolan.future;
      await sluzba.save(<RescueItem>[_tableta4]);
      drz.complete();
      await prvni;

      expect(api.puty, hasLength(2));
      expect(api.puty.last.single['grams_per_unit'], 4.0);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getBool('rescue_catalog_dirty'), isFalse);
    });

    test('⛔ bez souběhu jen jeden PUT (žádné zbytečné opakování)', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final api = _RescueApi();
      final sluzba = RescueCatalogService(api: api);
      await sluzba.save(<RescueItem>[_tableta5]);
      expect(api.puty, hasLength(1));
    });
  });

  // ═══════════════════════════════════════════════════════════════ M64
  group('🔒 M64: cache odpovědí serveru po přepnutí účtu', () {
    test('⭐ léčby hypo účtu A z cache ⛔ nedostane účet B (generace)',
        () async {
      // Dnes by spadl: klíč `rescue:list:…` účet nezná a TTL 30 s ⇒
      // druhé volání vrátilo odpověď účtu A bez HTTP.
      var volani = 0;
      Future<String> nacti(String kdo) async {
        volani++;
        return kdo;
      }

      const klic = 'rescue:list:-:-';
      const ttl = Duration(seconds: 30);
      expect(await AsyncTtlCache.run(klic, ttl, () => nacti('A')), 'A');
      AccountScope.bumpGeneration('test-prepnuti');
      expect(await AsyncTtlCache.run(klic, ttl, () => nacti('B')), 'B');
      expect(volani, 2);
    });

    test('⭐ úklid při přepnutí cache vyprázdní (AsyncTtlCache.clear)',
        () async {
      var volani = 0;
      Future<int> nacti() async => ++volani;

      const klic = 'oura:latest';
      const ttl = Duration(minutes: 5);
      await AsyncTtlCache.run(klic, ttl, nacti);
      await prepni();
      await AsyncTtlCache.run(klic, ttl, nacti);
      expect(volani, 2);
    });

    test('⛔ bez přepnutí cache dál funguje (1 požadavek)', () async {
      var volani = 0;
      Future<int> nacti() async => ++volani;
      const klic = 'proactive:recovery';
      const ttl = Duration(minutes: 5);
      await AsyncTtlCache.run(klic, ttl, nacti);
      await AsyncTtlCache.run(klic, ttl, nacti);
      expect(volani, 1);
    });
  });

  // ══════════════════════════════════════════════════════════ M35, M36
  group('Historie záznamů (M35, M36)', () {
    late AppDatabase db;

    setUp(() {
      db = AppDatabase.forTesting(NativeDatabase.memory());
    });

    tearDown(() async {
      await db.close();
    });

    RecordHistoryCubit cubitS(Dio dio) {
      final api = _MockApiClient();
      when(() => api.dio).thenReturn(dio);
      return RecordHistoryCubit(
        insulinDao: db.insulinDoseDao,
        mealEventDao: db.mealEventDao,
        rescueDao: db.rescueEventDao,
        bpDao: db.bloodPressureDao,
        hba1cDao: db.hba1cDao,
        weightDao: db.weightDao,
        syncService: createMockSyncService(),
        apiClient: api,
      );
    }

    Map<String, dynamic> jidloZeServeru({int? userId}) => <String, dynamic>{
          'id': 9001,
          if (userId != null) 'user_id': userId,
          'meal_id': 5,
          'meal_name_snapshot': 'Pizza účtu A',
          'portion_value': 1.0,
          'portion_unit': 'ks',
          'timestamp': '2026-09-20T12:00:00',
        };

    // Cubit volá `loadData()` sám (konstruktor, filtry) bez await ⇒ před
    // zavřením nechat doběhnout, ať `emit` po `close` neshodí test.
    Future<void> ustal() =>
        Future<void>.delayed(const Duration(milliseconds: 50));

    Dio dioS(_DrzeneHttp http) =>
        Dio(BaseOptions(baseUrl: 'https://test.local'))
          ..httpClientAdapter = http;

    test(
        '🔒 M35: hledání účtu A doběhne až po zavření + přepnutí ⇒ '
        '0 vložených řádků', () async {
      // Dnes by spadl: `_searchServer` po `await dio.get` vkládal bez
      // kontroly účtu i zavření (isClosed hlídal jen následný loadData).
      final http = _DrzeneHttp(<Object>[jidloZeServeru(userId: 1)]);
      final cubit = cubitS(dioS(http));
      await ustal();

      final beh = cubit.searchServerForTest('pizza');
      await http.zavolano.future;
      AccountScope.bumpGeneration('test-prepnuti');
      await cubit.close();
      http.pustit.complete();
      await beh;

      expect(await db.mealEventDao.findByServerId(9001), isNull);
    });

    test('🔒 M35: přepnutí účtu během hledání (obrazovka otevřená) ⇒ nic',
        () async {
      final http = _DrzeneHttp(<Object>[jidloZeServeru(userId: 1)]);
      final cubit = cubitS(dioS(http));
      await ustal();

      final beh = cubit.searchServerForTest('pizza');
      await http.zavolano.future;
      AccountScope.bumpGeneration('test-prepnuti');
      http.pustit.complete();
      await beh;

      expect(await db.mealEventDao.findByServerId(9001), isNull);
      await ustal();
      await cubit.close();
    });

    test('🔒 M35: řádek s cizím user_id se nevloží; bez user_id = aktivní účet',
        () async {
      // Dnes by spadl: `userId: serverData['user_id'] ?? 1` ⇒ cizí řádek
      // se vložil a řádek bez `user_id` dostal natvrdo účet 1.
      final scope = AccountScope();
      await scope.setActiveAccountUserId(2);
      GetIt.instance.registerSingleton<AccountScope>(scope);

      final cizi = _DrzeneHttp(<Object>[jidloZeServeru(userId: 1)]);
      final c1 = cubitS(dioS(cizi));
      await ustal();
      final b1 = c1.searchServerForTest('pizza');
      cizi.pustit.complete();
      await b1;
      expect(await db.mealEventDao.findByServerId(9001), isNull);
      await ustal();
      await c1.close();

      final bezId = _DrzeneHttp(<Object>[jidloZeServeru()]);
      final c2 = cubitS(dioS(bezId));
      await ustal();
      final b2 = c2.searchServerForTest('pizza');
      bezId.pustit.complete();
      await b2;
      final radek = await db.mealEventDao.findByServerId(9001);
      expect(radek, isNotNull);
      expect(radek!.userId, 2);
      await ustal();
      await c2.close();
    });

    test('⭐ M36: rozsah 20.–21. 9. obsahuje oběd 21. 9. ve 12:00', () async {
      // Dnes by spadl: kalendář vrací konec jako PŮLNOC 21. 9. a cubit ho
      // bral beze změny ⇒ celý 21. 9. v historii chyběl.
      final ted = DateTime.now();
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'obed-21-9',
          userId: 1,
          mealId: 0,
          mealNameSnapshot: 'Oběd',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: DateTime(2026, 9, 21, 12),
          syncStatus: const Value('synced'),
          createdAtLocal: ted,
          updatedAtLocal: ted,
        ),
      );
      final cubit = cubitS(Dio());
      await ustal();
      cubit.setCustomRange(DateTime(2026, 9, 20), DateTime(2026, 9, 21));
      await ustal();

      expect(
        cubit.state.items.map((i) => i.mealEvent?.localUuid),
        contains('obed-21-9'),
      );
      expect(cubit.state.dateTo, DateTime(2026, 9, 21, 23, 59, 59, 999));
      await ustal();
      await cubit.close();
    });

    test('⭐ M36: po hledání se vrátí VLASTNÍ rozsah (ne „od r. 2000")',
        () async {
      // Dnes by spadl: `setSearching(false)` s vlastním rozsahem nechal
      // rozsah hledání (2000 → dnes) ⇒ výběr se ztratil a kalendář se
      // otevřel s počátkem mimo své meze.
      final cubit = cubitS(Dio());
      cubit.setCustomRange(DateTime(2026, 9, 1), DateTime(2026, 9, 3));
      cubit.setSearching(true);
      expect(cubit.state.dateFrom, DateTime(2000));
      cubit.setSearching(false);

      expect(cubit.state.dateFrom, DateTime(2026, 9, 1));
      expect(cubit.state.dateTo, DateTime(2026, 9, 3, 23, 59, 59, 999));
      expect(cubit.state.presetDays, 0);
      await ustal();
      await cubit.close();
    });

    test('⭐ M36: čip „Dnes" v 0:30 = od dnešní půlnoci (ne včerejší večer)',
        () {
      // Dnes by spadl: „Dnes" = posledních 24 h ⇒ v 0:30 ukázal i
      // včerejší večeři.
      final r = rozsahPresetu(1, DateTime(2026, 9, 26, 0, 30));
      expect(r.od, DateTime(2026, 9, 26));
      expect(r.doKdy, DateTime(2026, 9, 26, 23, 59, 59, 999));
      // „7 dní" zůstává klouzavých 7×24 h.
      expect(
        rozsahPresetu(7, DateTime(2026, 9, 26, 10)).od,
        DateTime(2026, 9, 19, 10),
      );
    });

    test('M36: kalendář dostane počáteční rozsah vždy uvnitř svých mezí', () {
      final ted = DateTime(2026, 9, 26, 10);
      final prvni = ted.subtract(const Duration(days: 365));
      final r = pocatecniRozsahKalendare(
        od: DateTime(2000),
        doKdy: DateTime(2026, 9, 26, 23, 59, 59, 999),
        firstDate: prvni,
        lastDate: ted,
      );
      expect(r, isNotNull);
      expect(r!.start, DateTime(prvni.year, prvni.month, prvni.day));
      expect(r.end, DateTime(2026, 9, 26));
      expect(
        pocatecniRozsahKalendare(
          od: DateTime(2000),
          doKdy: DateTime(2001),
          firstDate: prvni,
          lastDate: ted,
        ),
        isNull,
      );
    });
  });

  // ═════════════════════════════════════════════════════════ V2b-5 / O62
  group('V2b-5 / O62: čas jídla v budoucnu', () {
    test('⭐ +10 min ⇒ hláška (server by úpravu odmítl 422 a visela by)', () {
      final ted = DateTime(2026, 9, 26, 12);
      expect(
        chybaCasuJidla(
          ted.add(const Duration(minutes: 10)),
          lookupAppLocalizations(const Locale('cs')),
          now: ted,
        ),
        isNotNull,
      );
    });

    test('+4 min i minulost ⇒ v pořádku', () {
      final ted = DateTime(2026, 9, 26, 12);
      expect(
        chybaCasuJidla(
          ted.add(const Duration(minutes: 4)),
          lookupAppLocalizations(const Locale('cs')),
          now: ted,
        ),
        isNull,
      );
      expect(
        chybaCasuJidla(
          ted.subtract(const Duration(hours: 3)),
          lookupAppLocalizations(const Locale('cs')),
          now: ted,
        ),
        isNull,
      );
    });
  });
}
