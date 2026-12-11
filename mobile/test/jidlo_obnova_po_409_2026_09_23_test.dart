/// ════════════════════════════════════════════════════════════════════════
/// „Obnovit dřív smazané jídlo?" — sync se ptá, ⛔ nehádá (23. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// Push jídla bez `serverId` narazí na 409 + `is_active=false`, když na
/// serveru stejný klíč existuje jako SMAZANÝ (klíč = lowercase bez
/// diakritiky ⇒ „Zmrzlina" = „zmrzlina"). Sprint 8 P1 na to reagoval tvrdým
/// smazáním lokálního řádku („tohle jsi kdysi smazal, ctím to") — což je
/// správně pro reinstal, ale ⛔ špatně pro „zadal jsem si to znovu, protože
/// to zase chci": uživateli zmizelo jídlo pod rukama. Rozhodnutí majitele:
/// **zeptat se**. Sync běží na pozadí ⇒ jen řádek ODLOŽÍ do čekárny
/// (`MealRestoreDecisionService`), otázku pokládá katalog jídel.
///
/// CO SE HLÍDÁ
///   A. 🔴 409 + `is_active=false` ⇒ lokální řádek ZŮSTANE (⛔ hardDelete)
///      a je označen „čeká na rozhodnutí".
///   B. ⭐ „Obnovit" ⇒ odejde PUT /meals/{id} `{is_active: true}` a `serverId`
///      se nalinkuje na lokální řádek; čekárna se vyprázdní.
///   C. ⭐ „Nechat smazané" ⇒ TEPRVE TEĎ hardDelete; žádný PUT.
///   D. ⛔ Dokud uživatel nerozhodl, další sync ten řádek NEPOSÍLÁ znovu
///      (žádné tlučení na server tím samým 409).
///   E. ⭐ Sync na pozadí ⛔ NIKDY nerozhoduje ani nesahá na UI: volá jen
///      `markPending`, nikdy `restore`/`keepDeleted`; a sync_service.dart
///      nemá žádný dialog/material import.
///   F. ⭐ Regrese původního záměru (Sprint 8 P1): jídlo smazané na jiném
///      zařízení a přišlé PULLem se ⛔ NEVZKŘÍSÍ samo; a odložený řádek pull
///      ani nepropojí, ani nesmaže.
///   G. Fail-safe: když „Obnovit" na serveru selže, řádek zůstává i čekárna.
///   H. ⭐ `LIMIT 100`: 150 jídel ⇒ `getAll`/`watchAll`/`watchByCategory`
///      vrátí i konec abecedy (Ž, Š, Č).
///
///     cd mobile && flutter test test/jidlo_obnova_po_409_2026_09_23_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:dio/dio.dart';
// 🪤 drift i flutter_test vyvážejí `isNull`/`isNotNull` — schovat driftovou.
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/meal_restore_decision_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import 'helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class FakeRequestOptions extends Fake implements RequestOptions {}

/// Špion: zapisuje, co na něm sync volá. Sync smí jen `markPending`.
class SpyMealRestoreService extends MealRestoreDecisionService {
  SpyMealRestoreService({
    required super.dio,
    required super.db,
    required super.store,
  });

  final calls = <String>[];

  @override
  Future<void> markPending({
    required int localId,
    required int serverId,
    required String name,
  }) {
    calls.add('markPending');
    return super.markPending(localId: localId, serverId: serverId, name: name);
  }

  @override
  Future<bool> restore(PendingMealRestore item) {
    calls.add('restore');
    return super.restore(item);
  }

  @override
  Future<void> keepDeleted(PendingMealRestore item) {
    calls.add('keepDeleted');
    return super.keepDeleted(item);
  }
}

void main() {
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late MockDio mockDio;
  late MockConnectivityService mockConnectivity;
  late MockUserSettingsService mockSettings;
  late InMemoryMealRestorePendingStore store;
  late SpyMealRestoreService restoreService;
  late SyncService syncService;

  /// Fake server pro GET — default prázdno, test přepíše jen svou cestu.
  late Map<String, dynamic Function(Map<String, dynamic>? query)> getResponses;

  /// Počet POSTů na /meals/ (push jídel).
  var mealPosts = 0;

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
  });

  setUp(() {
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    mockDio = MockDio();
    mockConnectivity = MockConnectivityService();
    when(() => mockConnectivity.isOnline).thenReturn(true);
    when(() => mockConnectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());

    getResponses = <String, dynamic Function(Map<String, dynamic>?)>{};
    Future<Response<dynamic>> fakeGet(Invocation invocation) async {
      final path = invocation.positionalArguments.first as String;
      final query =
          invocation.namedArguments[#queryParameters] as Map<String, dynamic>?;
      final handler = getResponses[path];
      return Response<dynamic>(
        data: handler != null ? handler(query) : <dynamic>[],
        statusCode: 200,
        requestOptions: RequestOptions(path: path),
      );
    }

    when(() => mockDio.get(any())).thenAnswer(fakeGet);
    when(
      () => mockDio.get(any(), queryParameters: any(named: 'queryParameters')),
    ).thenAnswer(fakeGet);

    mealPosts = 0;
    mockSettings = createMockUserSettingsService();
    store = InMemoryMealRestorePendingStore();
    restoreService =
        SpyMealRestoreService(dio: mockDio, db: db, store: store);

    syncService = SyncService(
      dio: mockDio,
      db: db,
      connectivity: mockConnectivity,
      settings: mockSettings,
      glucoseDao: GlucoseReadingDao(db),
      insulinDao: InsulinDoseDao(db),
      mealRestore: restoreService,
    );
  });

  tearDown(() async {
    syncService.dispose();
    restoreService.dispose();
    await db.close();
  });

  /// Lokálně vytvořené jídlo bez `serverId` (uživatel si ho zadal znovu).
  Future<int> vlozLokalniJidlo(String nazev, {int? categoryId}) {
    final now = DateTime(2026, 9, 23, 12);
    return db.mealDao.insertMeal(
      MealsTableCompanion.insert(
        name: nazev,
        categoryId: Value(categoryId),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  }

  /// Server: „klíč už existuje, ale je SMAZANÝ".
  ///
  /// 🪤🪤 23. 9. 2026 — TAHLE FIXTURA POSÍLALA TVAR, KTERÝ ⛔ NIKDY NECHODIL.
  ///
  /// Měla `{'detail': {...}}`. Jenže server má v `main.py:609` vlastní
  /// handler: `HTTPException` s detailem **bez** klíče `error` zabalí do
  /// `{'error': <detail>, 'status_code': N}`. A `MealService.create` posílá
  /// detail s klíčem `message` ⇒ po drátě chodí:
  ///
  ///     {'error': {'message': …, 'id': N, 'is_active': false},
  ///      'status_code': 409}
  ///
  /// ⇒ Testy byly zelené **na fikci**. Skutečný klient `is_active` ⛔ nikdy
  /// nepřečetl a celá větev „ctím dřívější smazání" se ⛔ nespustila.
  ///
  /// ⭐⭐ *Fixtura, kterou nikdo neporovnal se skutečnou odpovědí, netestuje
  /// server — testuje vlastní představu o něm.*
  ///
  /// ⇒ `tvar` teď umí obojí a testy jedou přes **oba**. Výchozí je
  /// `'error'` = to, co server opravdu vrací.
  void serverOdpovida409Smazane({
    int serverId = 77,
    String name = 'zmrzlina',
    String tvar = 'error',
  }) {
    assert(
      tvar == 'error' || tvar == 'detail' || tvar == 'plochy',
      '⛔ neznámý tvar odpovědi: $tvar',
    );
    // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
    // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
    when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((invocation) async {
      final path = invocation.positionalArguments.first as String;
      if (path == ApiConstants.mealsPath) mealPosts++;
      final vnitrek = <String, dynamic>{
        'message': 'MEAL_KEY_DUPLICATE',
        'id': serverId,
        'name': name,
        'is_active': false,
      };
      final telo = switch (tvar) {
        // ⭐ Skutečnost: `main.py:609` zabalí detail do `error`.
        'error' => <String, dynamic>{'error': vnitrek, 'status_code': 409},
        // Starší servery / holý FastAPI tvar.
        'detail' => <String, dynamic>{'detail': vnitrek},
        // Kdyby detail někdy nesl klíč `error` (handler ho rozbalí naplocho).
        _ => <String, dynamic>{...vnitrek, 'status_code': 409},
      };
      throw DioException(
        type: DioExceptionType.badResponse,
        requestOptions: RequestOptions(path: path),
        response: Response<dynamic>(
          statusCode: 409,
          requestOptions: RequestOptions(path: path),
          data: telo,
        ),
      );
    });
  }

  void serverPutObnoviOk({int serverId = 77}) {
    when(() => mockDio.put(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
      (_) async => Response<dynamic>(
        statusCode: 200,
        requestOptions: RequestOptions(),
        data: <String, dynamic>{'id': serverId, 'is_active': true},
      ),
    );
  }

  group('A. 409 + is_active=false ⇒ řádek zůstává, čeká na rozhodnutí', () {
    test('lokální řádek se ⛔ NESMAŽE a je v čekárně', () async {
      final localId = await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();

      await syncService.sync();

      final row = await db.mealDao.getById(localId);
      expect(row, isNotNull, reason: 'Sync nesmí mazat — jen odložit');
      expect(row!.isActive, isTrue);
      expect(row.serverId, isNull,
          reason: 'Bez rozhodnutí se na smazané serverové jídlo nelinkuje',);

      final pending = await restoreService.pending();
      expect(pending, hasLength(1));
      expect(pending.single.localId, localId);
      expect(pending.single.serverId, 77);
      expect(pending.single.name, 'Zmrzlina');
      expect(await restoreService.pendingLocalIds(), {localId});
    });

    test('opakovaný 409 téhož řádku čekárnu nezdvojí (idempotence)', () async {
      final localId = await vlozLokalniJidlo('Zmrzlina');
      await restoreService.markPending(
          localId: localId, serverId: 77, name: 'Zmrzlina',);
      await restoreService.markPending(
          localId: localId, serverId: 77, name: 'Zmrzlina',);
      expect(store.items, hasLength(1));
    });
  });

  group('B. „Obnovit"', () {
    test('odejde PUT is_active=true a serverId se nalinkuje', () async {
      final localId = await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();
      await syncService.sync();
      serverPutObnoviOk();

      final item = (await restoreService.pending()).single;
      final ok = await restoreService.restore(item);

      expect(ok, isTrue);
      verify(
        () => mockDio.put(
          '${ApiConstants.mealsPath}77',
          data: <String, dynamic>{'is_active': true},
          options: any(named: 'options'),
        ),
      ).called(1);

      final row = await db.mealDao.getById(localId);
      expect(row, isNotNull);
      expect(row!.serverId, 77);
      expect(row.isActive, isTrue);
      expect(await restoreService.pending(), isEmpty);
      expect(await restoreService.pendingLocalIds(), isEmpty);
    });

    test('G. když PUT selže, řádek i čekárna ZŮSTÁVAJÍ (fail-safe)', () async {
      final localId = await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();
      await syncService.sync();
      when(() => mockDio.put(any(), data: any(named: 'data'), options: any(named: 'options'))).thenThrow(
        DioException(
          type: DioExceptionType.connectionTimeout,
          requestOptions: RequestOptions(),
        ),
      );

      final item = (await restoreService.pending()).single;
      final ok = await restoreService.restore(item);

      expect(ok, isFalse);
      final row = await db.mealDao.getById(localId);
      expect(row, isNotNull);
      expect(row!.serverId, isNull);
      expect(await restoreService.pending(), hasLength(1),
          reason: 'Zeptáme se příště — ⛔ nemazat',);
    });
  });

  group('C. „Nechat smazané"', () {
    test('teprve TEĎ hardDelete; žádný PUT', () async {
      final localId = await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();
      await syncService.sync();
      expect(await db.mealDao.getById(localId), isNotNull);

      final item = (await restoreService.pending()).single;
      await restoreService.keepDeleted(item);

      expect(await db.mealDao.getById(localId), isNull,
          reason: 'Tvrdé smazání = dnešní chování Sprint 8 P1, ale až po volbě',);
      expect(await restoreService.pending(), isEmpty);
      verifyNever(() => mockDio.put(any(), data: any(named: 'data'), options: any(named: 'options')));
    });
  });

  group('D. Bez rozhodnutí se řádek znovu neposílá', () {
    test('druhý a třetí sync: POST /meals/ pro ten řádek už neodejde',
        () async {
      await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();

      await syncService.sync();
      expect(mealPosts, 1);

      await syncService.sync();
      await syncService.sync();
      expect(mealPosts, 1, reason: '⛔ žádné tlučení na server tím samým 409');
      expect(await restoreService.pending(), hasLength(1));
    });

    test('po rozhodnutí „Obnovit" se řádek neposílá (už má serverId)',
        () async {
      await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();
      await syncService.sync();
      serverPutObnoviOk();
      await restoreService.restore((await restoreService.pending()).single);

      await syncService.sync();
      expect(mealPosts, 1);
    });
  });

  group('E. Sync na pozadí nerozhoduje a nesahá na UI', () {
    test('sync volá jen markPending — nikdy restore/keepDeleted', () async {
      await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();

      await syncService.sync();
      await syncService.sync();

      expect(restoreService.calls, ['markPending']);
      expect(restoreService.calls, isNot(contains('restore')));
      expect(restoreService.calls, isNot(contains('keepDeleted')));
    });

    test('sync_service.dart ani služba čekárny nemají dialog/material',
        () async {
      // Testy běží z `mobile/`; kdyby ne, hlídač se přeskočí (ne padne).
      final syncSrc = File('lib/data/remote/sync_service.dart');
      final svcSrc =
          File('lib/core/services/meal_restore_decision_service.dart');
      if (!syncSrc.existsSync() || !svcSrc.existsSync()) return;
      for (final f in [syncSrc, svcSrc]) {
        final src = f.readAsStringSync();
        expect(src.contains('showDialog'), isFalse, reason: f.path);
        expect(src.contains('package:flutter/material.dart'), isFalse,
            reason: f.path,);
        expect(src.contains('BuildContext'), isFalse, reason: f.path);
      }
    });
  });

  group('F. Regrese Sprint 8 P1 — pull smazané jídlo nevzkřísí', () {
    test('jídlo smazané jinde (is_active=false v pullu) se lokálně zneaktivní',
        () async {
      final now = DateTime(2026, 9, 23, 12);
      final localId = await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Palačinky',
          serverId: const Value(55),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      getResponses[ApiConstants.mealsPath] = (_) => <String, dynamic>{
            'results': [
              <String, dynamic>{
                'id': 55,
                'name': 'Palačinky',
                'is_active': false,
                'default_portion_value': 1.0,
                'default_portion_unit': 'ks',
              },
            ],
            'total': 1,
          };

      await syncService.sync();

      final row = await db.mealDao.getById(localId);
      expect(row, isNotNull);
      expect(row!.isActive, isFalse);
      expect(await db.mealDao.getAll(), isEmpty);
    });

    test('neznámé smazané jídlo z pullu se ⛔ nevkládá', () async {
      getResponses[ApiConstants.mealsPath] = (_) => <String, dynamic>{
            'results': [
              <String, dynamic>{'id': 56, 'name': 'Řízek', 'is_active': false},
            ],
            'total': 1,
          };
      await syncService.sync();
      expect(await db.mealDao.findByServerId(56), isNull);
    });

    test('odložený řádek pull ani nepropojí, ani nesmaže', () async {
      final localId = await vlozLokalniJidlo('Zmrzlina');
      serverOdpovida409Smazane();
      // Server smazané jídlo v /meals/ schovává (typický stav) — ale i kdyby
      // ho poslal, lokální řádek bez serverId se nesmí tiše propojit.
      getResponses[ApiConstants.mealsPath] = (_) => <String, dynamic>{
            'results': [
              <String, dynamic>{'id': 77, 'name': 'zmrzlina', 'is_active': false},
            ],
            'total': 1,
          };

      await syncService.sync();
      await syncService.sync();

      final row = await db.mealDao.getById(localId);
      expect(row, isNotNull);
      expect(row!.isActive, isTrue);
      expect(row.serverId, isNull);
      expect(await restoreService.pending(), hasLength(1));
    });
  });

  group('H. LIMIT 100 — konec abecedy se neořezává', () {
    test('150 jídel: getAll/watchAll/watchByCategory vrátí všechna', () async {
      for (var i = 1; i <= 147; i++) {
        await vlozLokalniJidlo('Jídlo ${i.toString().padLeft(3, '0')}',
            categoryId: 9,);
      }
      await vlozLokalniJidlo('Čočka', categoryId: 9);
      await vlozLokalniJidlo('Šunka', categoryId: 9);
      await vlozLokalniJidlo('Žemle', categoryId: 9);

      final all = await db.mealDao.getAll();
      expect(all, hasLength(150));
      final names = all.map((m) => m.name).toSet();
      expect(names, containsAll(['Čočka', 'Šunka', 'Žemle']));

      final watched = await db.mealDao.watchAll().first;
      expect(watched, hasLength(150));
      expect(watched.map((m) => m.name), contains('Žemle'));

      final byCat = await db.mealDao.watchByCategory(9).first;
      expect(byCat, hasLength(150));
      expect(byCat.map((m) => m.name), contains('Žemle'));

      // Explicitní limit dál funguje (kdo ho chce, předá ho).
      expect(await db.mealDao.getAll(limit: 10), hasLength(10));
    });

    test('sync push jídel neuřízne jídla nad 100 (getAll bez limitu)',
        () async {
      for (var i = 1; i <= 120; i++) {
        await vlozLokalniJidlo('Jídlo ${i.toString().padLeft(3, '0')}');
      }
      var nextId = 1000;
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((invocation) async {
        final path = invocation.positionalArguments.first as String;
        if (path == ApiConstants.mealsPath) mealPosts++;
        return Response<dynamic>(
          statusCode: 201,
          requestOptions: RequestOptions(path: path),
          data: <String, dynamic>{'id': nextId++},
        );
      });

      await syncService.sync();

      expect(mealPosts, 120);
      final all = await db.mealDao.getAll();
      expect(all.where((m) => m.serverId == null), isEmpty);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  // 🚤🚤 I. TVAR ODPOVEDI 409 — vsechny tri, jmenovite
  //
  // Do 23. 9. 2026 testy jely na `{'detail': {...}}`. Ten tvar po dratu
  // ⛔ NIKDY NECHODIL: `main.py:609` detail zabali do `error`.
  // ⇒ Testy byly zelene, klient `is_active` ⛔ nikdy neprecetl a vetev
  //   „ctu drivejsi smazani“ se ⛔ nespustila.
  //
  // ⭐⭐ Tvar odpovedi je SMLOUVA. Kdo si ji jen pamatuje, jiz ji nezna.
  //
  // ⇒ Tenhle oddil jede pres VSECHNY tri tvary. Kdyz nekdy rozbalovac
  //   v `sync_service.dart` zjednodusi na jeden, tyhle testy spadnou.
  // ══════════════════════════════════════════════════════════════════════
  group('🚤 I. Rozbalovac 409 rozumi vsem trem tvarum tela', () {
    for (final tvar in const ['error', 'detail', 'plochy']) {
      test('tvar \'$tvar\': `is_active=false` se PRECTE a radek se ⛔ nesmaze',
          () async {
        final localId = await vlozLokalniJidlo('Zmrzlina');
        serverOdpovida409Smazane(serverId: 77, tvar: tvar);

        await syncService.sync();

        final radky = await db.mealDao.getAll();
        expect(
          radky.where((m) => m.id == localId),
          isNotEmpty,
          reason: '⛔ Radek zmizel. Pri tvaru \'$tvar\' se `is_active` '
              'nepodarilo precist ⇒ stara vetev ho tvrde smazala.',
        );
        expect(
          (await restoreService.pendingLocalIds()),
          contains(localId),
          reason: '⛔ Radek neni v cekarne ⇒ uzivatel se ⛔ nikdy '
              'nedozvi, ze se ma rozhodnout. Tvar: \'$tvar\'.',
        );
      });
    }

    test('⭐ fail-safe: kdyz `is_active` v tele CHYBI, radek se ⛔ NEMAZE',
        () async {
      final localId = await vlozLokalniJidlo('Zmrzlina');
      // 409 bez `is_active` — stary server, nebo jiny duvod konfliktu.
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((invocation) async {
        final path = invocation.positionalArguments.first as String;
        throw DioException(
          type: DioExceptionType.badResponse,
          requestOptions: RequestOptions(path: path),
          response: Response<dynamic>(
            statusCode: 409,
            requestOptions: RequestOptions(path: path),
            data: <String, dynamic>{
              'error': <String, dynamic>{'message': 'X', 'id': 77},
              'status_code': 409,
            },
          ),
        );
      });

      await syncService.sync();

      expect(
        (await db.mealDao.getAll()).where((m) => m.id == localId),
        isNotEmpty,
        reason: '⭐⭐ Nemazat smi byt vysledek nejistoty. Smazat nikdy. '
            'Kdyz nevime, jestli je jidlo na serveru smazane, ⛔ nesmime '
            'hadat — a uz vubec ne hadat ve prospech mazani.',
      );
    });
  });
}
