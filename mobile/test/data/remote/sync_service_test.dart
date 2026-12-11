import 'dart:async';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import '../../helpers/mock_user_settings_service.dart';

// --- Mocks ---

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class FakeRequestOptions extends Fake implements RequestOptions {}

void main() {
  late AppDatabase db;
  late MockDio mockDio;
  late MockConnectivityService mockConnectivity;
  late SyncService syncService;

  /// Mini „fake server" pro GET. Jeden `sync()` cyklus dnes sahá na DESÍTKY
  /// pull endpointů (v2 change-feed, jídla, katalog, kategorie, glukóza,
  /// inzulín, rescue, TK, HbA1c, váha…). Dřív měl každý test jediný plošný
  /// stub `mockDio.get(any())`, takže STEJNOU odpověď dostaly všechny domény
  /// naráz — jakmile se do syncu přidala další doména, počty pulled/callCount
  /// přestaly odpovídat. Teď je default „prázdná odpověď" a test si přepíše
  /// JEN tu cestu, kterou zkoumá.
  late Map<String, dynamic Function(Map<String, dynamic>? query)> getResponses;

  /// Sdílený mock nastavení. Držíme referenci (dřív to byla lokálka v setUp),
  /// protože testy v2 change-feedu potřebují číst/ověřovat KURZOR
  /// (`getSyncPullV2Cursor` / `setSyncPullV2Cursor` / `clearSyncPullV2Cursor`)
  /// — bez toho nejde otestovat přírůstkový pull ani reset po HTTP 400.
  late MockUserSettingsService mockSettings;

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
  });

  setUp(() {
    db = AppDatabase.forTesting(NativeDatabase.memory());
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

    // Dvě podoby GET volání v SyncService: s `queryParameters` i bez nich
    // (např. `_pullCategories`). Obě vedou na stejnou odpověď.
    when(() => mockDio.get(any())).thenAnswer(fakeGet);
    when(
      () => mockDio.get(
        any(),
        queryParameters: any(named: 'queryParameters'),
      ),
    ).thenAnswer(fakeGet);

    // Defaulty pro VŠECHNY metody UserSettingsService žijí ve sdíleném
    // helperu — přidání metody do služby už nerozbije tenhle soubor.
    mockSettings = createMockUserSettingsService();

    syncService = SyncService(
      dio: mockDio,
      db: db,
      connectivity: mockConnectivity,
      settings: mockSettings,
      glucoseDao: GlucoseReadingDao(db),
      insulinDao: InsulinDoseDao(db),
    );
  });

  tearDown(() async {
    syncService.dispose();
    await db.close();
  });

  /// Helper: insert a pending meal event + sync queue item.
  Future<String> insertPendingEvent({
    String uuid = 'test-uuid-1',
    int mealId = 1,
  }) async {
    final now = DateTime.now();
    await db.transaction(() async {
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: uuid,
          userId: 1,
          mealId: mealId,
          mealNameSnapshot: 'Test Meal',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: now,
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: uuid,
        operation: 'create',
      );
    });
    return uuid;
  }

  group('SyncService', () {
    test('push success — marks event synced and removes from queue', () async {
      final uuid = await insertPendingEvent();

      // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
      // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer(
        (_) async => Response(
          data: {'id': 42},
          statusCode: 201,
          requestOptions: RequestOptions(),
        ),
      );

      // Pull vrací prázdno = default „fake serveru" ze setUp.

      final result = await syncService.sync();

      expect(result.pushed, 1);
      expect(result.skipped, false);

      // Verify event is now synced
      final event = await db.mealEventDao.getByLocalUuid(uuid);
      expect(event!.syncStatus, 'synced');
      expect(event.serverId, 42);

      // Verify queue is empty
      final pending = await db.syncQueueDao.getPending();
      expect(pending, isEmpty);
    });

    test(
      'push failure — retries with exponential backoff, max 3 attempts',
      () async {
        await insertPendingEvent();

        var callCount = 0;
        when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
            .thenAnswer((_) async {
          callCount++;
          throw DioException(
            type: DioExceptionType.connectionTimeout,
            requestOptions: RequestOptions(),
            message: 'timeout',
          );
        });

        // Pull vrací prázdno = default „fake serveru" ze setUp.

        final result = await syncService.sync();

        // Should have tried 3 times
        expect(callCount, 3);
        expect(result.pushed, 0);

        // Položka MUSÍ ve frontě zůstat i po neúspěchu — jinak by se data
        // tiše ztratila (pravidlo projektu „ukládáme VŠE").
        //
        // ⚠️ Ptát se MUSÍME přes getAllQueued(), NE getPending():
        // getPending() aplikuje per-položkový exponenciální backoff (viz
        // SyncQueueDao) — položka, která PRÁVĚ selhala, se z něj dočasně
        // vyřadí, dokud neuplyne okno. Není smazaná, jen není „připravená
        // k odeslání". Starý test se ptal getPending() a prázdný výsledek
        // vypadal jako ztráta dat, přitom šlo o korektní backoff.
        final queued = await db.syncQueueDao.getAllQueued();
        expect(queued, hasLength(1));
        expect(queued.first.attempts, 3);

        // A protože 3 < maxSyncAttempts (8), NENÍ to dead-letter — položka
        // se po uplynutí backoffu sama vrátí do fronty.
        expect(await db.syncQueueDao.countDead(), 0);
      },
    );

    test('mutex — concurrent sync returns skipped', () async {
      await insertPendingEvent();

      // Make push slow enough to test concurrency
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
        (_) async {
          await Future<void>.delayed(const Duration(milliseconds: 100));
          return Response(
            data: {'id': 1},
            statusCode: 201,
            requestOptions: RequestOptions(),
          );
        },
      );

      // Start first sync and immediately start second
      final first = syncService.sync();
      final second = syncService.sync();

      final results = await Future.wait([first, second]);

      // One should succeed, one should be skipped
      final skipped = results.where((r) => r.skipped).length;
      expect(skipped, 1);
    });

    test('push 409 duplicate — treats as success', () async {
      final uuid = await insertPendingEvent();

      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenThrow(
        DioException(
          type: DioExceptionType.badResponse,
          response: Response(
            data: {'id': 99, 'detail': 'duplicate'},
            statusCode: 409,
            requestOptions: RequestOptions(),
          ),
          requestOptions: RequestOptions(),
        ),
      );

      final result = await syncService.sync();

      expect(result.pushed, 1);

      // Event should be marked synced with server ID from 409 response
      final event = await db.mealEventDao.getByLocalUuid(uuid);
      expect(event!.syncStatus, 'synced');
      expect(event.serverId, 99);

      // Queue should be empty
      final pending = await db.syncQueueDao.getPending();
      expect(pending, isEmpty);
    });

    test('pull — updates existing local events from server data', () async {
      // Create a synced event locally
      final now = DateTime.now();
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'pull-test-uuid',
          serverId: const Value(10),
          userId: 1,
          mealId: 1,
          mealNameSnapshot: 'Old Name',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: now,
          syncStatus: const Value('synced'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );

      // Nic k pushnutí; server vrací update JEN na endpointu meal-events
      // (ostatní domény zůstávají na defaultní prázdné odpovědi).
      getResponses[ApiConstants.mealEventsPath] = (_) => <dynamic>[
            {
              'id': 10,
              'user_id': 1,
              'meal_id': 1,
              'meal_name_snapshot': 'Updated Name',
              'portion_value': 2.0,
              'portion_unit': 'porce',
              'event_time': now.toUtc().toIso8601String(),
              'note': 'server note',
              'is_deleted': false,
            },
          ];

      final result = await syncService.sync();

      expect(result.pulled, 1);

      // Verify local event was updated (server wins)
      final event = await db.mealEventDao.getByLocalUuid('pull-test-uuid');
      expect(event!.mealNameSnapshot, 'Updated Name');
      expect(event.portionValue, 2.0);
      expect(event.note, 'server note');
    });

    // Pozn. (2026-08-04): dřív se tenhle test tvářil, že meal-events stránkuje
    // přes `next_cursor`. Produkce ani backend to tak nedělají — endpoint
    // `/api/v1/meal-events/` vrací `PaginatedResponse` (`items` + `total`) a
    // klient jede po stránkách, dokud `pulled < total`. Test teď ověřuje
    // SKUTEČNÝ kontrakt (jinak by hlídal neexistující chování).
    test('pull — projde všechny stránky (items + total)', () async {
      // Create synced events for page 1 and page 2
      final now = DateTime.now();
      for (var i = 1; i <= 2; i++) {
        await db.mealEventDao.insertEvent(
          MealEventsTableCompanion.insert(
            localUuid: 'page-uuid-$i',
            serverId: Value(i),
            userId: 1,
            mealId: 1,
            mealNameSnapshot: 'Meal $i',
            portionValue: 1.0,
            portionUnit: 'porce',
            eventTime: now,
            syncStatus: const Value('synced'),
            createdAtLocal: now,
            updatedAtLocal: now,
          ),
        );
      }

      var callCount = 0;
      getResponses[ApiConstants.mealEventsPath] = (query) {
        callCount++;
        final page = query?['page'] as int? ?? 1;
        return <String, dynamic>{
          'items': [
            {
              'id': page,
              'meal_name_snapshot': 'Page$page',
              'event_time': now.toUtc().toIso8601String(),
            },
          ],
          'total': 2,
          'page': page,
          'page_size': 100,
        };
      };

      final result = await syncService.sync();

      expect(result.pulled, 2);
      // Dvě stránky = dvě volání PRÁVĚ na endpoint meal-events (ostatní
      // domény jedou na prázdném defaultu a do počtu nezasahují).
      expect(callCount, 2);
    });

    test('offline — sync returns error without making requests', () async {
      when(() => mockConnectivity.isOnline).thenReturn(false);

      final result = await syncService.sync();

      expect(result.error, 'offline');
      expect(result.pushed, 0);
      expect(result.pulled, 0);
      verifyNever(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')));
    });

    test('syncingStream emits true/false around sync cycle', () async {
      final states = <bool>[];
      final sub = syncService.syncingStream.listen(states.add);

      await syncService.sync();
      await Future<void>.delayed(const Duration(milliseconds: 50));

      await sub.cancel();
      expect(states, [true, false]);
    });

    test('lastSyncStream emits timestamp after successful sync', () async {
      DateTime? lastSync;
      final sub = syncService.lastSyncStream.listen((t) => lastSync = t);

      expect(syncService.lastSyncTime, null);

      await syncService.sync();
      await Future<void>.delayed(const Duration(milliseconds: 50));

      await sub.cancel();
      expect(lastSync, isA<DateTime>());
      expect(syncService.lastSyncTime, isA<DateTime>());
    });

    test('connectivity restored triggers sync', () async {
      final connectivityController = StreamController<bool>.broadcast();

      when(() => mockConnectivity.onConnectivityChanged)
          .thenAnswer((_) => connectivityController.stream);
      when(() => mockConnectivity.isOnline).thenReturn(true);

      final localMockSettings = createMockUserSettingsService();

      final localSync = SyncService(
        dio: mockDio,
        db: db,
        connectivity: mockConnectivity,
        settings: localMockSettings,
        glucoseDao: GlucoseReadingDao(db),
        insulinDao: InsulinDoseDao(db),
      );
      localSync.startListening();

      // Simulate connectivity restored
      connectivityController.add(true);

      // Wait for sync to complete
      await Future<void>.delayed(const Duration(milliseconds: 200));

      // Verify GET was called (pull phase of sync)
      verify(
        () => mockDio.get(
          any(),
          queryParameters: any(named: 'queryParameters'),
        ),
      ).called(greaterThan(0));

      localSync.dispose();
      await connectivityController.close();
    });

    test(
      'push — orphaned queue item (entity deleted) is cleaned up',
      () async {
        // Add only a sync queue item without corresponding event
        await db.syncQueueDao.enqueue(
          entityType: 'meal_event',
          entityLocalUuid: 'deleted-uuid',
          operation: 'create',
        );

        final result = await syncService.sync();

        expect(result.pushed, 0);

        // Queue should be cleaned up
        final pending = await db.syncQueueDao.getPending();
        expect(pending, isEmpty);
      },
    );

    test('push multiple items — partial success', () async {
      await insertPendingEvent(uuid: 'success-uuid', mealId: 1);
      await insertPendingEvent(uuid: 'fail-uuid', mealId: 2);

      var callIndex = 0;
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
        (_) async {
          callIndex++;
          if (callIndex <= 1) {
            // First item succeeds
            return Response(
              data: {'id': 100},
              statusCode: 201,
              requestOptions: RequestOptions(),
            );
          }
          // Second item fails all 3 retries
          throw DioException(
            type: DioExceptionType.connectionTimeout,
            requestOptions: RequestOptions(),
            message: 'timeout',
          );
        },
      );

      final result = await syncService.sync();

      // 1 pushed, 1 failed
      expect(result.pushed, 1);

      // First event should be synced
      final successEvent =
          await db.mealEventDao.getByLocalUuid('success-uuid');
      expect(successEvent!.syncStatus, 'synced');

      // Second event should still be pending
      final failEvent = await db.mealEventDao.getByLocalUuid('fail-uuid');
      expect(failEvent!.syncStatus, 'pending');

      // Neúspěšná položka MUSÍ ve frontě zůstat (viz komentář u testu
      // s exponenciálním backoffem výše — getPending() ji po čerstvém
      // neúspěchu dočasně přeskočí, getAllQueued() ukáže skutečný stav).
      final queued = await db.syncQueueDao.getAllQueued();
      expect(queued, hasLength(1));
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  // v2 change-feed (GB-012 / M3-003) — cesta „nový telefon = stejná data".
  //
  // PROČ (2026-08-05): tenhle feed BĚŽÍ NA PRODUKCI a vozí záchranné
  // sacharidy, krevní tlak, HbA1c, váhu a stav náplně pera — a neměl jediný
  // test. Když selže, projeví se to tam, kde to nejhůř uvidíš: uživatel si
  // přenese appku na nový telefon a TIŠE mu chybí kus zdravotní historie
  // (nebo mu naopak zůstane viset záznam, který jinde smazal). Nic se
  // nerozsvítí.
  //
  // Každý test níž odpovídá na otázku „jak by se ta chyba projevila u
  // pacienta, kdyby test neexistoval?".
  // ══════════════════════════════════════════════════════════════════════
  group('SyncService — v2 change-feed', () {
    // Vedlejší domény (tlak/HbA1c/váha/rescue) NEMAJÍ ve feedu `user_id`
    // (viz backend schemas/sync.py) → lokální zápis si ho bere z AccountScope.
    setUp(() {
      if (!GetIt.instance.isRegistered<AccountScope>()) {
        GetIt.instance.registerSingleton<AccountScope>(AccountScope());
      }
    });

    tearDown(() async {
      await GetIt.instance.reset();
    });

    const ts = '2026-08-01T06:00:00.000Z';
    final tsDate = DateTime.parse(ts);

    /// Jedna stránka odpovědi `/api/v1/sync/pull/v2` — přesně v tom tvaru,
    /// který posílá backend (viz schemas/sync.py::SyncChangeFeedResponse).
    Map<String, dynamic> feedPage({
      List<dynamic> meals = const <dynamic>[],
      List<dynamic> glucose = const <dynamic>[],
      List<dynamic> insulin = const <dynamic>[],
      List<dynamic> bp = const <dynamic>[],
      List<dynamic> hba1c = const <dynamic>[],
      List<dynamic> weight = const <dynamic>[],
      List<dynamic> rescue = const <dynamic>[],
      String? nextCursor = 'kurzor-1',
      bool hasMore = false,
    }) {
      return <String, dynamic>{
        'meal_events': meals,
        'glucose_readings': glucose,
        'insulin_doses': insulin,
        'blood_pressure': bp,
        'hba1c_readings': hba1c,
        'weight_readings': weight,
        'rescue_events': rescue,
        'server_time': ts,
        'next_cursor': nextCursor,
        'has_more': hasMore,
      };
    }

    Map<String, dynamic> mealItem(int id, {bool deleted = false}) =>
        <String, dynamic>{
          'id': id,
          'user_id': 1,
          'meal_id': 0,
          'meal_name_snapshot': 'Oběd $id',
          'portion_value': 1.0,
          'portion_unit': 'porce',
          'timestamp': ts,
          'deleted_at': deleted ? ts : null,
        };

    Map<String, dynamic> glucoseItem(int id, {bool deleted = false}) =>
        <String, dynamic>{
          'id': id,
          'user_id': 1,
          'value': 5.6,
          'timestamp': ts,
          'source': 'mock',
          'idempotency_key': 'gl-$id',
          'is_calibration': false,
          'is_deleted': deleted,
        };

    Map<String, dynamic> insulinItem(
      int id, {
      bool deleted = false,
      String? idempotencyKey,
    }) =>
        <String, dynamic>{
          'id': id,
          'user_id': 1,
          'amount': 4.0,
          'insulin_type': 'rapid',
          'insulin_name': 'NovoRapid',
          'timestamp': ts,
          'source': 'manual',
          'idempotency_key': idempotencyKey ?? 'in-$id',
          'is_prime': false,
          'is_deleted': deleted,
        };

    Map<String, dynamic> bpItem(int id, {bool deleted = false}) =>
        <String, dynamic>{
          'id': id,
          'timestamp': ts,
          'systolic': 125,
          'diastolic': 78,
          'pulse': 64,
          'idempotency_key': 'bp-$id',
          'is_deleted': deleted,
          'updated_at': ts,
        };

    Map<String, dynamic> hba1cItem(int id, {bool deleted = false}) =>
        <String, dynamic>{
          'id': id,
          'measured_at': ts,
          'value': 6.8,
          'idempotency_key': 'hb-$id',
          'is_deleted': deleted,
          'updated_at': ts,
        };

    Map<String, dynamic> weightItem(int id, {bool deleted = false}) =>
        <String, dynamic>{
          'id': id,
          'measured_at': ts,
          'value': 82.5,
          'idempotency_key': 'we-$id',
          'is_deleted': deleted,
          'updated_at': ts,
        };

    Map<String, dynamic> rescueItem(int id, {bool deleted = false}) =>
        <String, dynamic>{
          'id': id,
          'timestamp': ts,
          'unit_type': 'kostky',
          'amount': 2.0,
          'hypo_event_id': null,
          'is_deleted': deleted,
          'updated_at': ts,
        };

    DioException feedHttpError(int status) => DioException(
          type: DioExceptionType.badResponse,
          requestOptions: RequestOptions(path: ApiConstants.syncPullV2Path),
          response: Response<dynamic>(
            statusCode: status,
            requestOptions: RequestOptions(path: ApiConstants.syncPullV2Path),
          ),
        );

    // ── 1) ČISTÝ NOVÝ TELEFON ─────────────────────────────────────────
    test('nový telefon: prázdný kurzor stáhne historii VŠECH streamů',
        () async {
      // Kdyby tenhle test neexistoval: uživatel přenese appku, přihlásí se —
      // a tiše mu chybí historie tlaku / HbA1c / váhy / záchranných
      // sacharidů, protože klient zapomněl poslat `streams=` nebo poslal
      // kurzor „od teď".
      Map<String, dynamic>? firstQuery;
      var calls = 0;
      getResponses[ApiConstants.syncPullV2Path] = (query) {
        calls++;
        if (calls == 1) firstQuery = query;
        return feedPage(
          meals: <dynamic>[mealItem(11)],
          glucose: <dynamic>[glucoseItem(21)],
          insulin: <dynamic>[insulinItem(31)],
          bp: <dynamic>[bpItem(41)],
          hba1c: <dynamic>[hba1cItem(51)],
          weight: <dynamic>[weightItem(61)],
          rescue: <dynamic>[rescueItem(71)],
        );
      };

      await syncService.sync();

      expect(calls, 1);
      expect(firstQuery, isNotNull);
      // ŽÁDNÝ kurzor = server streamuje od úplného začátku.
      expect(firstQuery!.containsKey('cursor'), isFalse);
      // Nevyžádaný stream server ANI NEČTE → tlak/HbA1c/váha/rescue by na
      // novém telefonu tiše chyběly.
      final streams = firstQuery!['streams'] as String;
      for (final s in const <String>[
        'blood_pressure',
        'hba1c_readings',
        'weight_readings',
        'rescue_events',
      ]) {
        expect(streams, contains(s), reason: 'chybí stream $s');
      }

      expect(await db.mealEventDao.findByServerId(11), isNotNull);
      expect(await db.glucoseReadingDao.findByServerId(21), isNotNull);
      expect(await db.insulinDoseDao.findByServerId(31), isNotNull);
      expect(await db.bloodPressureDao.findByServerId(41), isNotNull);
      expect(await db.hba1cDao.findByServerId(51), isNotNull);
      expect(await db.weightDao.findByServerId(61), isNotNull);
      expect(await db.rescueEventDao.findByServerId(71), isNotNull);
    });

    // ── 2) STRÁNKOVÁNÍ ────────────────────────────────────────────────
    test('stránkování: víc stránek se poskládá celé a kurzor jde po nich',
        () async {
      // Kdyby tenhle test neexistoval: u uživatele s velkou historií
      // (desítky tisíc CGM hodnot) by se stáhla první stránka a zbytek by se
      // tiše ztratil — appka by přitom hlásila „synchronizováno".
      final cursors = <String?>[];
      getResponses[ApiConstants.syncPullV2Path] = (query) {
        cursors.add(query?['cursor'] as String?);
        if (cursors.length == 1) {
          return feedPage(
            glucose: <dynamic>[glucoseItem(101)],
            nextCursor: 'kurzor-A',
            hasMore: true,
          );
        }
        return feedPage(
          glucose: <dynamic>[glucoseItem(102)],
          nextCursor: 'kurzor-B',
        );
      };

      await syncService.sync();

      // Druhá stránka MUSÍ jít s kurzorem z první (doslova, beze změny).
      expect(cursors, <String?>[null, 'kurzor-A']);
      expect(await db.glucoseReadingDao.findByServerId(101), isNotNull);
      expect(await db.glucoseReadingDao.findByServerId(102), isNotNull);
      // Kurzor se ukládá AŽ po zpracované stránce (crash-safety).
      verify(() => mockSettings.setSyncPullV2Cursor('kurzor-A')).called(1);
      verify(() => mockSettings.setSyncPullV2Cursor('kurzor-B')).called(1);
    });

    test('has_more bez next_cursor: sync se nezacyklí a NEhlásí plný úspěch',
        () async {
      // Kdyby tenhle test neexistoval: vadná odpověď serveru by roztočila
      // nekonečnou smyčku pullů (vybitá baterie, žádná data) — nebo by se
      // useknutá historie vydávala za kompletní.
      var calls = 0;
      getResponses[ApiConstants.syncPullV2Path] = (_) {
        calls++;
        return feedPage(
          glucose: <dynamic>[glucoseItem(601)],
          nextCursor: null,
          hasMore: true,
        );
      };

      final result = await syncService.sync();

      expect(calls, 1);
      expect(result.fullSuccess, isFalse);
      expect(result.outcome!.failedDomains, contains('change_feed'));
      verifyNever(() => mockSettings.setLastFullSync(any()));
    });

    // ── 3) PŘÍRŮSTKOVÝ PULL ───────────────────────────────────────────
    test('přírůstkový pull: jede od uloženého kurzoru a replay nic nezdvojí',
        () async {
      // Kdyby tenhle test neexistoval: buď by se historie donekonečna
      // duplikovala (dvakrát započítaný inzulín → špatné IOB a doporučený
      // bolus), nebo by se klient pořád ptal od nuly.
      when(() => mockSettings.getSyncPullV2Cursor())
          .thenAnswer((_) async => 'ulozeny-kurzor');
      final cursors = <String?>[];
      getResponses[ApiConstants.syncPullV2Path] = (query) {
        cursors.add(query?['cursor'] as String?);
        return feedPage(
          glucose: <dynamic>[glucoseItem(201)],
          insulin: <dynamic>[insulinItem(202)],
          bp: <dynamic>[bpItem(203)],
          rescue: <dynamic>[rescueItem(204)],
          nextCursor: 'ulozeny-kurzor',
        );
      };

      await syncService.sync();
      // Druhý cyklus dostane TUTÉŽ stránku (pád před uložením kurzoru nebo
      // prostý překryv) — nesmí vzniknout duplikát.
      await syncService.sync();

      expect(cursors, <String?>['ulozeny-kurzor', 'ulozeny-kurzor']);
      expect(await db.select(db.glucoseReadingsTable).get(), hasLength(1));
      expect(await db.select(db.insulinDosesTable).get(), hasLength(1));
      expect(await db.select(db.bloodPressureTable).get(), hasLength(1));
      expect(await db.select(db.rescueEventsTable).get(), hasLength(1));
    });

    // ── 4) TOMBSTONES ─────────────────────────────────────────────────
    test('tombstone: smazaný záznam zmizí i lokálně a nevrátí se', () async {
      // Kdyby tenhle test neexistoval: záznam smazaný na jiném zařízení by
      // na tomhle telefonu zůstal navěky — smazaná dávka inzulínu by dál
      // žrala IOB a zkreslovala doporučení bolusu.
      final now = DateTime.now();
      await db.glucoseReadingDao.insertReading(
        GlucoseReadingsTableCompanion.insert(
          localUuid: 'gl-301',
          serverId: const Value(301),
          userId: 1,
          value: 5.5,
          timestamp: tsDate,
          source: 'mock',
          syncStatus: const Value('synced'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.insulinDoseDao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'in-302',
          serverId: const Value(302),
          userId: 1,
          amount: 4.0,
          insulinType: 'rapid',
          insulinName: 'NovoRapid',
          timestamp: tsDate,
          source: 'manual',
          idempotencyKey: 'in-302',
          syncStatus: const Value('synced'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.bloodPressureDao.insertReading(
        BloodPressureTableCompanion.insert(
          serverId: const Value(303),
          userId: 1,
          timestamp: tsDate,
          systolic: 125,
          diastolic: 78,
          idempotencyKey: 'bp-303',
          syncStatus: const Value('synced'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.hba1cDao.insertReading(
        Hba1cTableCompanion.insert(
          serverId: const Value(304),
          userId: 1,
          measuredAt: tsDate,
          value: 6.8,
          idempotencyKey: 'hb-304',
          syncStatus: const Value('synced'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.weightDao.insertReading(
        WeightTableCompanion.insert(
          serverId: const Value(305),
          userId: 1,
          measuredAt: tsDate,
          value: 82.5,
          idempotencyKey: 'we-305',
          syncStatus: const Value('synced'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.rescueEventDao.insertRescue(
        RescueEventsTableCompanion.insert(
          serverId: const Value(306),
          userId: 1,
          timestamp: tsDate,
          syncStatus: const Value('synced'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );

      var pageNo = 0;
      getResponses[ApiConstants.syncPullV2Path] = (_) {
        pageNo++;
        if (pageNo == 1) {
          return feedPage(
            glucose: <dynamic>[glucoseItem(301, deleted: true)],
            insulin: <dynamic>[insulinItem(302, deleted: true)],
            bp: <dynamic>[bpItem(303, deleted: true)],
            hba1c: <dynamic>[hba1cItem(304, deleted: true)],
            weight: <dynamic>[weightItem(305, deleted: true)],
            rescue: <dynamic>[rescueItem(306, deleted: true)],
          );
        }
        return feedPage(); // další cyklus: server už nic neposílá
      };

      await syncService.sync();

      // Glukóza/inzulín = SOFT delete (řádek zůstává, ale je vyřazený ze
      // všech čtení — IOB, deník, statistiky).
      expect(
        (await db.glucoseReadingDao.findByServerId(301))!.isDeleted,
        isTrue,
      );
      expect(
        (await db.insulinDoseDao.findByServerId(302))!.isDeleted,
        isTrue,
      );
      // Vedlejší domény nemají lokálně `isDeleted` → server-tombstone = řádek
      // fyzicky pryč.
      expect(await db.bloodPressureDao.findByServerId(303), isNull);
      expect(await db.hba1cDao.findByServerId(304), isNull);
      expect(await db.weightDao.findByServerId(305), isNull);
      expect(await db.rescueEventDao.findByServerId(306), isNull);

      // Další cyklus (včetně legacy okénkových pullů) je NESMÍ vzkřísit.
      await syncService.sync();
      expect(
        (await db.glucoseReadingDao.findByServerId(301))!.isDeleted,
        isTrue,
      );
      expect(await db.bloodPressureDao.findByServerId(303), isNull);
      expect(await db.hba1cDao.findByServerId(304), isNull);
      expect(await db.rescueEventDao.findByServerId(306), isNull);
    });

    test(
      'tombstone dávky bez serverId se spáruje přes idempotency_key '
      '(jinak by smazaná dávka dál žrala IOB)',
      () async {
        // Batch push nevrací per-položkové id → dávka chvíli žije se
        // serverId=0. Když v tom okně dorazí její tombstone, musí se najít
        // přes idempotency_key. Jinak zůstane AKTIVNÍ v IOB → kalkulačka
        // doporučí menší bolus, než je potřeba.
        final now = DateTime.now();
        await db.insulinDoseDao.insertDose(
          InsulinDosesTableCompanion.insert(
            localUuid: 'in-777',
            serverId: const Value(0),
            userId: 1,
            amount: 6.0,
            insulinType: 'rapid',
            insulinName: 'NovoRapid',
            timestamp: tsDate,
            source: 'novopen6',
            idempotencyKey: 'ikey-777',
            syncStatus: const Value('synced'),
            createdAtLocal: now,
            updatedAtLocal: now,
          ),
        );

        getResponses[ApiConstants.syncPullV2Path] = (_) => feedPage(
              insulin: <dynamic>[
                insulinItem(777, deleted: true, idempotencyKey: 'ikey-777'),
              ],
            );

        await syncService.sync();

        final row = await db.insulinDoseDao.findByServerId(777);
        expect(
          row,
          isNotNull,
          reason: 'tombstone měl řádek spárovat přes idempotency_key',
        );
        expect(
          row!.isDeleted,
          isTrue,
          reason: 'smazaná dávka zůstala aktivní → počítá se do IOB',
        );
      },
    );

    // ── 5) RESET KURZORU PŘI HTTP 400 ─────────────────────────────────
    test('rozbitý kurzor (400): reset na nulu, data dojedou, žádná smyčka',
        () async {
      // Kdyby tenhle test neexistoval: appka by se buď zasekla v nekonečném
      // resetu, nebo by po jedné chybě přestala historii stahovat úplně —
      // a uživatel by to nepoznal.
      when(() => mockSettings.getSyncPullV2Cursor())
          .thenAnswer((_) async => 'rozbity-kurzor');
      final cursors = <String?>[];
      getResponses[ApiConstants.syncPullV2Path] = (query) {
        final c = query?['cursor'] as String?;
        cursors.add(c);
        if (c != null) throw feedHttpError(400);
        return feedPage(
          glucose: <dynamic>[glucoseItem(401)],
          bp: <dynamic>[bpItem(402)],
          nextCursor: 'novy-kurzor',
        );
      };

      await syncService.sync();

      // Přesně dva pokusy: s rozbitým kurzorem a pak od nuly.
      expect(cursors, <String?>['rozbity-kurzor', null]);
      verify(() => mockSettings.clearSyncPullV2Cursor()).called(1);
      expect(await db.glucoseReadingDao.findByServerId(401), isNotNull);
      expect(await db.bloodPressureDao.findByServerId(402), isNotNull);
    });

    test('400 i bez kurzoru: jeden pokus, žádné zacyklení', () async {
      // Kdyby tenhle test neexistoval: server, který vrací 400 vždycky, by
      // klienta poslal do nekonečné smyčky „reset → 400 → reset".
      var calls = 0;
      getResponses[ApiConstants.syncPullV2Path] = (_) {
        calls++;
        throw feedHttpError(400);
      };

      final result = await syncService.sync();

      expect(calls, 1);
      expect(result.skipped, isFalse);
      expect(result.fullSuccess, isFalse);
      expect(result.outcome!.failedDomains, contains('change_feed'));
    });

    // ── 6) FEED NEDOSTUPNÝ → FAIL-OPEN ────────────────────────────────
    test('404 (server bez v2): sync jede dál po staré cestě, ale NEtvrdí, '
        'že má kompletní historii', () async {
      // Kdyby tenhle test neexistoval: buď by se celý sync (a s ním glukóza
      // a alarmy) položil kvůli chybějícímu endpointu, nebo — hůř — by se
      // useknutá legacy data (90 dní, bez tombstones) vydávala za kompletní
      // historii.
      var v2Calls = 0;
      getResponses[ApiConstants.syncPullV2Path] = (_) {
        v2Calls++;
        throw feedHttpError(404);
      };
      getResponses[ApiConstants.mealEventsPath] = (_) => <dynamic>[
            <String, dynamic>{
              'id': 501,
              'user_id': 1,
              'meal_id': 0,
              'meal_name_snapshot': 'Legacy oběd',
              'portion_value': 1.0,
              'portion_unit': 'porce',
              'timestamp': ts,
              'is_deleted': false,
            },
          ];

      final result = await syncService.sync();

      expect(v2Calls, 1);
      expect(result.error, isNull, reason: 'sync se nesmí položit');
      // Stará cesta pořád doručuje data → uživatel appku dál používá.
      expect(await db.mealEventDao.findByServerId(501), isNotNull);
      // Ale „mám kompletní historii" NEPLATÍ.
      expect(syncService.serverSupportsChangeFeedV2, isFalse);
      expect(result.fullSuccess, isFalse);
      verifyNever(() => mockSettings.setLastFullSync(any()));
    });

    test('nesmyslná odpověď (HTML captive portálu) se nevydává za úspěch',
        () async {
      // Hotelová/veřejná Wi-Fi vrátí na GET přihlašovací stránku s HTTP 200.
      // Kdyby to prošlo jako OK, appka by si posunula značku „kompletní
      // historie" nad daty, která nikdy nedorazila.
      getResponses[ApiConstants.syncPullV2Path] =
          (_) => '<html>Prihlaste se do Wi-Fi</html>';

      final result = await syncService.sync();

      expect(syncService.serverSupportsChangeFeedV2, isFalse);
      expect(result.fullSuccess, isFalse);
      expect(result.outcome!.failedDomains, contains('change_feed'));
      verifyNever(() => mockSettings.setLastFullSync(any()));
    });
  });

  // ── push jídla: kategorie se posílá SERVEROVÝM id ────────────────────────
  //
  // Bug „den 1" (2026-08-31): posílalo se LOKÁLNÍ Drift id kategorie. Server
  // podle `meal_service.py` cizí/neexistující `category_id` TIŠE zahodí na
  // None (nevrací chybu), takže kategorie přiřazená v appce se na serveru buď
  // ztratila, nebo se u víc uživatelů trefila do cizí kategorie se stejným id.
  group('SyncService — push jídla mapuje kategorii na server_id', () {
    Future<Map<String, dynamic>> capturePostedMeal() async {
      final captured = <Map<String, dynamic>>[];
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
        (inv) async {
          final data = inv.namedArguments[#data];
          if (data is Map<String, dynamic>) captured.add(data);
          return Response<dynamic>(
            data: {'id': 777},
            statusCode: 201,
            requestOptions: RequestOptions(),
          );
        },
      );
      await syncService.sync();
      final meals = captured
          .where((d) => d.containsKey('default_portion_unit'))
          .toList();
      expect(meals, isNotEmpty, reason: 'jídlo se vůbec nepushlo');
      return meals.first;
    }

    Future<int> insertLocalCategory({int? serverId}) async {
      final now = DateTime.now();
      return db.mealCategoryDao.insertCategory(
        MealCategoriesTableCompanion.insert(
          serverId: Value(serverId),
          name: 'Snídaně',
          nameNormalized: 'snidane',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    }

    Future<void> insertLocalMeal(int categoryLocalId) async {
      final now = DateTime.now();
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Rohlík',
          categoryId: Value(categoryLocalId),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    }

    test('kategorie se server_id → pošle se server_id, ne lokální', () async {
      // Lokální id vyjde z autoincrementu (1), serverové je schválně jiné.
      final localId = await insertLocalCategory(serverId: 9042);
      await insertLocalMeal(localId);

      final posted = await capturePostedMeal();

      expect(posted['category_id'], 9042);
      expect(posted['category_id'], isNot(localId));
    });

    test('kategorie bez server_id → radši null než cizí číslo', () async {
      final localId = await insertLocalCategory();
      await insertLocalMeal(localId);

      final posted = await capturePostedMeal();

      expect(posted['category_id'], isNull);
    });

    test('jídlo bez kategorie pošle null (beze změny chování)', () async {
      final now = DateTime.now();
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Rohlík',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );

      final posted = await capturePostedMeal();

      expect(posted['category_id'], isNull);
    });
  });
}
