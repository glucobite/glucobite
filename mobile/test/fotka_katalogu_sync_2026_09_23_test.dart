/// ════════════════════════════════════════════════════════════════════════
/// Fotka položky katalogu se synchronizuje na server (23. 9. 2026)
///
/// 🗣️ Přání majitele: „když už si někdo dělá nějaký katalog, tak ať se
/// synchronizuje CELÝ kompletně, všechna data o každé položce včetně fotek."
///
/// PROČ TENHLE TEST EXISTUJE
/// Fotky ZAPSANÝCH jídel (meal_events) se nahrávaly i stahovaly. Fotky
/// POLOŽEK KATALOGU (`meals`, `FoodPhotoService`) žily ⛔ jen v telefonu ⇒
/// po odhlášení / přeinstalaci nenávratně pryč. `MealCatalogPhotoSyncService`
/// je TENTÝŽ mechanismus (fronta v prefs + upload po pushi jídla + stažení při
/// pullu), ⛔ ne druhý.
///
/// CO SE HLÍDÁ
///   A. ⭐ Fotka PŘEŽIJE odhlášení/přihlášení: telefon 1 nahraje fotku
///      (POST /meals/{serverId}/photo) → „nový telefon" (prázdná DB, prázdné
///      fotky, prázdná fronta) po pullu katalogu fotku STÁHNE
///      (GET /meals/{id}/photo) a uloží tam, kde ji čte UI.
///   B. ⭐ Selhání uploadu ⛔ NESHODÍ sync: 500 ⇒ jídlo má serverId, sync
///      doběhl, fotka zůstává ve frontě (retry); 415 ⇒ z fronty pryč, jídlo
///      i lokální fotka zůstávají.
///   C. ⭐ Offline ⇒ fronta: záměr se zapíše, ⛔ nic se neposílá, uložení
///      jídla se neblokuje; po připojení se fotka nahraje a fronta vyprázdní.
///   D. Fotka čeká, dokud jídlo nemá serverId (push jídla PŘED fotkou).
///   E. Selhání STAŽENÍ ⛔ neztratí položku: GET fotky spadne, jídlo se přesto
///      vloží do lokální DB.
///   F. Odebrání fotky ⇒ DELETE /meals/{id}/photo; pull ji mezitím ⛔ nestáhne
///      zpět. Idempotence: už stažená fotka se ⛔ nestahuje znovu.
///   G. Backfill: fotky z dob před sync (lokálně existující, bez záznamu ve
///      frontě) se jednorázově zařadí a nahrají.
///   H. Logout: `clearAll` fronty vyprázdní.
///
///     cd mobile && flutter test test/fotka_katalogu_sync_2026_09_23_test.dart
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
import 'package:mobile/core/services/meal_catalog_photo_sync_service.dart';
import 'package:mobile/core/services/meal_restore_decision_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import 'helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class FakeRequestOptions extends Fake implements RequestOptions {}

/// Minimální platná WebP hlavička („RIFF....WEBP") — server vrací WebP.
const List<int> kWebpBytes = <int>[
  0x52, 0x49, 0x46, 0x46, 0x10, 0x00, 0x00, 0x00, // RIFF + size
  0x57, 0x45, 0x42, 0x50, 0x56, 0x50, 0x38, 0x20, // WEBP VP8<sp>
  0x01, 0x02, 0x03, 0x04,
];

void main() {
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late MockDio mockDio;
  late MockConnectivityService mockConnectivity;
  late MockUserSettingsService mockSettings;
  late Directory tmp;
  late InMemoryMealCatalogPhotoQueueStore queue;
  late InMemoryMealCatalogPhotoFiles files;
  late MealCatalogPhotoSyncService photos;
  late SyncService syncService;

  /// Fake server pro GET (JSON) — default prázdno, test přepíše svou cestu.
  late Map<String, dynamic Function(Map<String, dynamic>? query)> getResponses;

  /// Zaznamenané uploady fotek: serverMealId → počet.
  late Map<int, int> photoPosts;

  /// Zaznamenané DELETE fotek: serverMealId → počet.
  late Map<int, int> photoDeletes;

  /// Zaznamenané GET fotek (bytes): serverMealId → počet.
  late Map<int, int> photoGets;

  /// Co server odpoví na upload fotky: null = 200 OK, jinak HTTP kód chyby.
  int? photoUploadError;

  /// Co server odpoví na GET fotky: null = 200 + WebP, jinak HTTP kód chyby.
  int? photoDownloadError;

  final photoPathRe = RegExp(r'^/api/v1/meals/(\d+)/photo$');

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
    registerFallbackValue(Options());
  });

  DioException httpError(String path, int code) => DioException(
        type: DioExceptionType.badResponse,
        requestOptions: RequestOptions(path: path),
        response: Response<dynamic>(
          statusCode: code,
          requestOptions: RequestOptions(path: path),
          data: <String, dynamic>{'error': 'x', 'status_code': code},
        ),
      );

  void setupDio() {
    mockDio = MockDio();
    mockConnectivity = MockConnectivityService();
    when(() => mockConnectivity.isOnline).thenReturn(true);
    when(() => mockConnectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());

    getResponses = <String, dynamic Function(Map<String, dynamic>?)>{};
    photoPosts = <int, int>{};
    photoDeletes = <int, int>{};
    photoGets = <int, int>{};
    photoUploadError = null;
    photoDownloadError = null;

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

    // GET fotky (bytes) — `get<List<int>>(path, options: bytes)`.
    // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
    // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
    when(
      () => mockDio.get<List<int>>(any(), options: any(named: 'options')),
    ).thenAnswer((invocation) async {
      final path = invocation.positionalArguments.first as String;
      final m = photoPathRe.firstMatch(path);
      if (m == null) {
        return Response<List<int>>(
          data: <int>[],
          statusCode: 404,
          requestOptions: RequestOptions(path: path),
        );
      }
      final id = int.parse(m.group(1)!);
      photoGets[id] = (photoGets[id] ?? 0) + 1;
      final err = photoDownloadError;
      if (err != null) throw httpError(path, err);
      return Response<List<int>>(
        data: List<int>.of(kWebpBytes),
        statusCode: 200,
        requestOptions: RequestOptions(path: path),
      );
    });

    // POST — push jídla (JSON) NEBO upload fotky (FormData).
    var nextServerId = 500;
    when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((invocation) async {
      final path = invocation.positionalArguments.first as String;
      final m = photoPathRe.firstMatch(path);
      if (m != null) {
        final id = int.parse(m.group(1)!);
        photoPosts[id] = (photoPosts[id] ?? 0) + 1;
        final err = photoUploadError;
        if (err != null) throw httpError(path, err);
        return Response<dynamic>(
          statusCode: 200,
          requestOptions: RequestOptions(path: path),
          data: <String, dynamic>{'id': id, 'photo_path': '1/meals/$id.webp'},
        );
      }
      if (path == ApiConstants.mealsPath) {
        final body = invocation.namedArguments[#data] as Map<String, dynamic>;
        nextServerId++;
        return Response<dynamic>(
          statusCode: 201,
          requestOptions: RequestOptions(path: path),
          data: <String, dynamic>{'id': nextServerId, 'name': body['name']},
        );
      }
      return Response<dynamic>(
        statusCode: 200,
        requestOptions: RequestOptions(path: path),
        data: <String, dynamic>{},
      );
    });

    // DELETE fotky.
    when(() => mockDio.delete(any(), options: any(named: 'options'))).thenAnswer((invocation) async {
      final path = invocation.positionalArguments.first as String;
      final m = photoPathRe.firstMatch(path);
      if (m != null) {
        final id = int.parse(m.group(1)!);
        photoDeletes[id] = (photoDeletes[id] ?? 0) + 1;
      }
      return Response<dynamic>(
        statusCode: 204,
        requestOptions: RequestOptions(path: path),
      );
    });
  }

  /// „Telefon": čerstvá DB + čerstvé fotky + čerstvá fronta.
  void novyTelefon() {
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    queue = InMemoryMealCatalogPhotoQueueStore();
    files = InMemoryMealCatalogPhotoFiles(tmp);
    photos = MealCatalogPhotoSyncService(
      dio: mockDio,
      queue: queue,
      files: files,
    );
    mockSettings = createMockUserSettingsService();
    syncService = SyncService(
      dio: mockDio,
      db: db,
      connectivity: mockConnectivity,
      settings: mockSettings,
      glucoseDao: GlucoseReadingDao(db),
      insulinDao: InsulinDoseDao(db),
      mealRestore: MealRestoreDecisionService(
        dio: mockDio,
        db: db,
        store: InMemoryMealRestorePendingStore(),
      ),
      catalogPhotos: photos,
    );
  }

  setUp(() {
    tmp = Directory.systemTemp.createTempSync('gb_catalog_photo_');
    setupDio();
    novyTelefon();
  });

  tearDown(() async {
    syncService.dispose();
    await db.close();
    if (tmp.existsSync()) tmp.deleteSync(recursive: true);
  });

  /// Lokálně zadané jídlo (bez serverId) + lokálně vyfocená fotka (soubor
  /// v tmp), zaregistrovaná do fronty — přesně to, co udělá detail jídla.
  Future<({int localId, String path})> jidloSFotkou(String nazev) async {
    final now = DateTime(2026, 9, 23, 12);
    final localId = await db.mealDao.insertMeal(
      MealsTableCompanion.insert(
        name: nazev,
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
    final path = '${tmp.path}/food_${localId}_local.jpg';
    File(path).writeAsBytesSync(<int>[0xff, 0xd8, 0xff, 0xe0, 1, 2, 3]);
    files.paths[localId] = path;
    await photos.registerPendingUpload(localMealId: localId, path: path);
    return (localId: localId, path: path);
  }

  /// Server: katalog obsahuje jídlo s fotkou.
  void serverKatalog(List<Map<String, dynamic>> items) {
    getResponses[ApiConstants.mealsPath] = (_) => <String, dynamic>{
          'items': items,
          'total': items.length,
        };
  }

  group('A. Fotka přežije odhlášení/přihlášení', () {
    test('telefon 1 nahraje, nový telefon stáhne', () async {
      // ── telefon 1: jídlo + fotka → sync ⇒ push jídla, pak upload fotky.
      final j = await jidloSFotkou('Svíčková');
      await syncService.sync();

      final row1 = await db.mealDao.getById(j.localId);
      expect(row1!.serverId, isNotNull, reason: 'jídlo se pushnulo');
      final serverId = row1.serverId!;
      expect(photoPosts[serverId], 1, reason: 'fotka se nahrála 1×');
      expect(queue.pendingUploads, isEmpty, reason: 'po úspěchu fronta prázdná');

      // ── odhlášení: fotky + fronta + DB pryč (FoodPhotoService.clearAll,
      //    wipeAllHealthData). Server si fotku pamatuje (photo_path).
      await photos.clearAll();
      syncService.dispose();
      await db.close();
      novyTelefon();
      photoPosts = <int, int>{}; // počítáme jen to, co udělá nový telefon
      expect(await files.getPhotoPath(j.localId), isNull,
          reason: 'nový telefon nemá žádné lokální fotky',);

      // ── přihlášení: pull katalogu hlásí photo_path ⇒ stáhne se.
      serverKatalog([
        <String, dynamic>{
          'id': serverId,
          'name': 'Svíčková',
          'is_active': true,
          'default_portion_value': 1.0,
          'default_portion_unit': 'porce',
          'photo_path': '1/meals/$serverId.webp',
        },
      ]);
      await syncService.sync();

      final row2 = await db.mealDao.findByServerId(serverId);
      expect(row2, isNotNull, reason: 'položka katalogu se stáhla');
      expect(photoGets[serverId], 1, reason: 'fotka se stáhla');
      final localPath = await files.getPhotoPath(row2!.id);
      expect(localPath, isNotNull, reason: '⭐ fotka je ZPÁTKY v telefonu');
      expect(File(localPath!).readAsBytesSync(), kWebpBytes);
      expect(photoPosts[serverId], isNull,
          reason: 'stažená fotka se ⛔ nenahrává zpět na server',);
    });

    test('už stažená fotka se ⛔ nestahuje znovu (idempotence)', () async {
      serverKatalog([
        <String, dynamic>{
          'id': 600,
          'name': 'Guláš',
          'is_active': true,
          'photo_path': '1/meals/600.webp',
        },
      ]);
      await syncService.sync();
      await syncService.sync();
      await syncService.sync();
      expect(photoGets[600], 1);
    });

    test('jídlo bez photo_path ⇒ žádný GET fotky', () async {
      serverKatalog([
        <String, dynamic>{'id': 601, 'name': 'Chléb', 'is_active': true},
      ]);
      await syncService.sync();
      expect(photoGets, isEmpty);
      expect(await db.mealDao.findByServerId(601), isNotNull);
    });
  });

  group('B. Selhání uploadu ⛔ neshodí sync', () {
    test('500 ⇒ jídlo má serverId, sync doběhl, fotka čeká (retry)', () async {
      final j = await jidloSFotkou('Rizoto');
      photoUploadError = 500;

      final result = await syncService.sync();

      expect(result.error, isNull, reason: 'sync ⛔ nesmí spadnout kvůli fotce');
      final row = await db.mealDao.getById(j.localId);
      expect(row!.serverId, isNotNull, reason: 'položka je data — pushnutá');
      expect(photoPosts[row.serverId!], 1);
      expect(queue.pendingUploads.keys, contains(j.localId),
          reason: 'přechodná chyba ⇒ zůstává ve frontě',);
      expect(File(j.path).existsSync(), isTrue,
          reason: 'lokální fotka ⛔ nesmí zmizet',);

      // Server se uzdravil ⇒ příští sync nahraje a fronta se vyprázdní.
      photoUploadError = null;
      await syncService.sync();
      expect(photoPosts[row.serverId!], 2);
      expect(queue.pendingUploads, isEmpty);
    });

    test('415 (poškozený obrázek) ⇒ z fronty pryč, jídlo i fotka zůstávají',
        () async {
      final j = await jidloSFotkou('Kaše');
      photoUploadError = 415;

      final result = await syncService.sync();

      expect(result.error, isNull);
      final row = await db.mealDao.getById(j.localId);
      expect(row, isNotNull);
      expect(row!.isActive, isTrue);
      expect(row.serverId, isNotNull);
      expect(queue.pendingUploads, isEmpty,
          reason: 'trvalá chyba ⇒ neopakovat donekonečna',);
      expect(File(j.path).existsSync(), isTrue);

      // Další sync už fotku ⛔ neposílá.
      await syncService.sync();
      expect(photoPosts[row.serverId!], 1);
    });

    test('upload vyhodí NE-Dio výjimku ⇒ sync přesto doběhne', () async {
      final j = await jidloSFotkou('Polévka');
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((invocation) async {
        final path = invocation.positionalArguments.first as String;
        if (photoPathRe.hasMatch(path)) throw StateError('boom');
        return Response<dynamic>(
          statusCode: 201,
          requestOptions: RequestOptions(path: path),
          data: <String, dynamic>{'id': 900},
        );
      });

      final result = await syncService.sync();

      expect(result.error, isNull);
      expect((await db.mealDao.getById(j.localId))!.serverId, 900);
      expect(queue.pendingUploads.keys, contains(j.localId));
    });
  });

  group('C. Offline ⇒ fronta', () {
    test('offline: nic se neposílá, záměr čeká; online: nahraje se', () async {
      when(() => mockConnectivity.isOnline).thenReturn(false);
      final j = await jidloSFotkou('Palačinky');

      final offline = await syncService.sync();

      expect(offline.error, 'offline');
      expect(photoPosts, isEmpty, reason: '⛔ offline nic neposílá');
      expect(queue.pendingUploads[j.localId], j.path,
          reason: 'záměr je ve frontě',);
      expect(await db.mealDao.getById(j.localId), isNotNull,
          reason: 'uložení jídla se ⛔ neblokuje',);

      when(() => mockConnectivity.isOnline).thenReturn(true);
      await syncService.sync();

      final row = await db.mealDao.getById(j.localId);
      expect(row!.serverId, isNotNull);
      expect(photoPosts[row.serverId!], 1);
      expect(queue.pendingUploads, isEmpty);
    });
  });

  group('D. Fotka čeká na serverId', () {
    test('jídlo bez serverId, jehož push selže ⇒ fotka zůstává ve frontě',
        () async {
      final j = await jidloSFotkou('Knedlík');
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenThrow(
        DioException(
          type: DioExceptionType.connectionTimeout,
          requestOptions: RequestOptions(),
        ),
      );

      await syncService.sync();

      expect((await db.mealDao.getById(j.localId))!.serverId, isNull);
      expect(photoPosts, isEmpty, reason: 'bez serverId není kam nahrát');
      expect(queue.pendingUploads.keys, contains(j.localId));
    });

    test('processPending sám: bez serverId ⇒ nic, po serverId ⇒ upload',
        () async {
      final j = await jidloSFotkou('Buchty');
      expect(await photos.processPending(db.mealDao), 0);
      expect(photoPosts, isEmpty);

      await db.mealDao.updateByLocalId(
        j.localId,
        const MealsTableCompanion(serverId: Value(321)),
      );
      expect(await photos.processPending(db.mealDao), 1);
      expect(photoPosts[321], 1);
      expect(queue.pendingUploads, isEmpty);
    });
  });

  group('E. Selhání stažení ⛔ neztratí položku', () {
    test('GET fotky spadne ⇒ jídlo se přesto vloží', () async {
      photoDownloadError = 503;
      serverKatalog([
        <String, dynamic>{
          'id': 700,
          'name': 'Špagety',
          'is_active': true,
          'photo_path': '1/meals/700.webp',
        },
      ]);

      final result = await syncService.sync();

      expect(result.error, isNull);
      final row = await db.mealDao.findByServerId(700);
      expect(row, isNotNull, reason: 'položka je data — fotka je bonus');
      expect(row!.name, 'Špagety');
      expect(await files.getPhotoPath(row.id), isNull);

      // Server se uzdravil ⇒ příští pull fotku dotáhne.
      photoDownloadError = null;
      await syncService.sync();
      expect(await files.getPhotoPath(row.id), isNotNull);
    });
  });

  group('F. Odebrání fotky', () {
    test('DELETE odejde a pull fotku mezitím ⛔ nestáhne zpět', () async {
      final now = DateTime(2026, 9, 23, 12);
      final localId = await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Bramborák',
          serverId: const Value(800),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      // Uživatel fotku odebral (FoodPhotoService.removePhoto už proběhlo).
      await photos.registerPendingDelete(localMealId: localId);
      // Server ještě fotku má (pull by ji jinak stáhl zpět).
      serverKatalog([
        <String, dynamic>{
          'id': 800,
          'name': 'Bramborák',
          'is_active': true,
          'photo_path': '1/meals/800.webp',
        },
      ]);
      // Simulace: DELETE selže (retry) ⇒ fronta mazání zůstane a pull
      // musí fotku PŘESKOČIT.
      when(() => mockDio.delete(any(), options: any(named: 'options'))).thenThrow(
        DioException(
          type: DioExceptionType.connectionTimeout,
          requestOptions: RequestOptions(),
        ),
      );
      await syncService.sync();
      expect(queue.pendingDeletes, contains(localId));
      expect(photoGets[800], isNull, reason: 'čekající mazání ⇒ nestahovat');
      expect(await files.getPhotoPath(localId), isNull);

      // DELETE projde ⇒ fronta prázdná.
      setupDio();
      photos = MealCatalogPhotoSyncService(
        dio: mockDio,
        queue: queue,
        files: files,
      );
      expect(await photos.processPending(db.mealDao), 0);
      expect(photoDeletes[800], 1);
      expect(queue.pendingDeletes, isEmpty);
    });

    test('nová fotka ruší čekající mazání a naopak', () async {
      await photos.registerPendingDelete(localMealId: 5);
      await photos.registerPendingUpload(localMealId: 5, path: '/x.jpg');
      expect(queue.pendingDeletes, isEmpty);
      expect(queue.pendingUploads[5], '/x.jpg');
      await photos.registerPendingDelete(localMealId: 5);
      expect(queue.pendingUploads, isEmpty);
      expect(queue.pendingDeletes, {5});
    });
  });

  group('G. Backfill fotek z dob před sync', () {
    test('lokální fotka bez záznamu ve frontě se jednorázově nahraje',
        () async {
      final now = DateTime(2026, 9, 23, 12);
      final localId = await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          name: 'Lečo',
          serverId: const Value(850),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final path = '${tmp.path}/food_${localId}_old.jpg';
      File(path).writeAsBytesSync(<int>[0xff, 0xd8, 0xff, 1]);
      files.paths[localId] = path; // fotka z minulosti, fronta o ní neví
      expect(queue.pendingUploads, isEmpty);

      expect(await photos.processPending(db.mealDao), 1);
      expect(photoPosts[850], 1);

      // Podruhé už backfill neběží (flag) a fronta je prázdná ⇒ nic.
      expect(await photos.processPending(db.mealDao), 0);
      expect(photoPosts[850], 1);
    });
  });

  group('H. Logout', () {
    test('clearAll vyprázdní fronty', () async {
      await photos.registerPendingUpload(localMealId: 1, path: '/a.jpg');
      await photos.registerPendingDelete(localMealId: 2);
      await photos.clearAll();
      expect(queue.pendingUploads, isEmpty);
      expect(queue.pendingDeletes, isEmpty);
    });
  });
}
