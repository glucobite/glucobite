/// ════════════════════════════════════════════════════════════════════════
/// V4-F1 (audit 2026-09-23) — sync a místní DB.
///
///   * M11 — migrace Driftu ze staré DB (v1–v4) padala na „duplicate column
///     name: is_prime" ⇒ DB se neotevřela ⇒ appka bez dat a bez alarmů.
///     ⭐ Modelová situace: telefon s appkou z jara 2026 (DB v4) přeskočí
///     aktualizace a nainstaluje dnešní APK.
///   * M65 — výpadek serveru (NUC) na pár hodin: 3 syncy × 3 pokusy = 9
///     ⇒ nové jídlo natrvalo v dead-letter, na server se už nikdy nedostane.
///   * M20 — ztracená odpověď na `POST /rescue/log` ⇒ druhý POST ⇒ 2× 15 g.
///     ⭐ Modelová situace: hypo 3,2, 15 g hroznového cukru, síť vypadne
///     těsně po odeslání.
///
///     cd mobile && flutter test test/data/sync_fronta_2026_09_2x_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import '../helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class FakeRequestOptions extends Fake implements RequestOptions {}

/// Sloupce, které přidávají kroky `onUpgrade` (tabulka → sloupce).
const Map<String, List<String>> kPridaneSloupce = {
  'insulin_doses': [
    'is_prime',
    'insulin_subtype',
    'meal_event_id',
    'bolus_suggestion_id',
  ],
  'meals': ['carbs_grams'],
  'rescue_events': [
    'carbs_grams',
    'carbs_source',
    'carb_type',
    'rescue_item_key',
  ],
};

final DateTime kCas = DateTime.utc(2026, 3, 1, 12);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
  });

  // ─── M11: migrace Driftu ze všech předchozích verzí ─────────────────────
  group('⭐ M11 migrace Driftu', () {
    late Directory tmp;
    late File dbFile;

    setUp(() async {
      tmp = await Directory.systemTemp.createTemp('gb_v4f1_mig');
      dbFile = File('${tmp.path}/app.db');
    });

    tearDown(() async {
      if (await tmp.exists()) await tmp.delete(recursive: true);
    });

    /// Postaví DB „ve tvaru verze [verze]": aktuální schéma, v něm data,
    /// a pak se odebere všechno, co přidaly kroky `onUpgrade` od [verze]
    /// výš. Nakonec `user_version = verze`. Data zůstanou ve sloupcích,
    /// které ve staré verzi existovaly.
    Future<void> postavStarouDb(int verze) async {
      final seed = AppDatabase.forTesting(NativeDatabase(dbFile));
      await seed.customStatement('SELECT 1');

      await seed.into(seed.mealsTable).insert(
            MealsTableCompanion.insert(
              name: 'Knedlík',
              createdAtLocal: kCas,
              updatedAtLocal: kCas,
            ),
          );
      await seed.into(seed.insulinDosesTable).insert(
            InsulinDosesTableCompanion.insert(
              localUuid: 'davka-stara',
              userId: 1,
              amount: 4.0,
              insulinType: 'rapid',
              insulinName: 'Fiasp',
              timestamp: kCas,
              source: 'manual',
              idempotencyKey: 'davka-stara',
              syncStatus: const Value('synced'),
              createdAtLocal: kCas,
              updatedAtLocal: kCas,
            ),
          );
      await seed.into(seed.rescueEventsTable).insert(
            RescueEventsTableCompanion.insert(
              serverId: const Value(901),
              userId: 1,
              timestamp: kCas,
              unitType: const Value('kostky'),
              amount: const Value(2.0),
              createdAtLocal: kCas,
              updatedAtLocal: kCas,
            ),
          );

      Future<void> sloupec(String t, String c) =>
          seed.customStatement('ALTER TABLE $t DROP COLUMN $c');
      Future<void> tabulka(String t) =>
          seed.customStatement('DROP TABLE IF EXISTS $t');

      if (verze < 13 && verze >= 5) {
        for (final c in kPridaneSloupce['rescue_events']!) {
          await sloupec('rescue_events', c);
        }
      }
      if (verze < 11) {
        await tabulka('app_event_logs');
        if (verze >= 2) await sloupec('insulin_doses', 'bolus_suggestion_id');
      }
      if (verze < 10) {
        await tabulka('hba1c_readings');
        await tabulka('weight_readings');
      }
      if (verze < 9 && verze >= 2) {
        await sloupec('insulin_doses', 'meal_event_id');
      }
      if (verze < 8) await tabulka('public_foods_cache');
      if (verze < 7) await tabulka('blood_pressure_readings');
      if (verze < 6) await sloupec('meals', 'carbs_grams');
      if (verze < 5) await tabulka('rescue_events');
      if (verze < 4 && verze >= 2) {
        await sloupec('insulin_doses', 'insulin_subtype');
      }
      if (verze < 3 && verze >= 2) await sloupec('insulin_doses', 'is_prime');
      if (verze < 2) {
        await tabulka('glucose_readings');
        await tabulka('insulin_doses');
      }
      await seed.customStatement('PRAGMA user_version = $verze');
      await seed.close();
    }

    Future<Set<String>> sloupceTabulky(AppDatabase db, String t) async {
      final radky = await db.customSelect('PRAGMA table_info("$t")').get();
      return {for (final r in radky) r.data['name'] as String};
    }

    for (var verze = 1; verze <= 12; verze++) {
      test(
          'upgrade v$verze → v13 nespadne, data zůstanou, nové sloupce '
          'fungují${verze <= 4 ? ' (⭐ dnes spadne: duplicate column)' : ''}',
          () async {
        await postavStarouDb(verze);

        // Otevření = onUpgrade. Dnes pro v1–v4: SqliteException
        // „duplicate column name" (createTable už sloupec vytvořil).
        final db = AppDatabase.forTesting(NativeDatabase(dbFile));
        await db.customStatement('SELECT 1');

        final uv = await db.customSelect('PRAGMA user_version').getSingle();
        expect(uv.data.values.single, db.schemaVersion);

        for (final e in kPridaneSloupce.entries) {
          expect(
            await sloupceTabulky(db, e.key),
            containsAll(e.value),
            reason: 'po upgradu z v$verze chybí sloupce v ${e.key}',
          );
        }

        // Data, která ve staré verzi existovala, zůstala.
        final jidla = await db.select(db.mealsTable).get();
        expect(jidla.single.name, 'Knedlík');
        if (verze >= 2) {
          final davky = await db.select(db.insulinDosesTable).get();
          expect(davky.single.amount, 4.0);
          expect(davky.single.isPrime, isFalse);
        }
        if (verze >= 5) {
          final zachrany = await db.select(db.rescueEventsTable).get();
          expect(zachrany.single.unitType, 'kostky');
          expect(zachrany.single.amount, 2.0);
          expect(zachrany.single.syncStatus, 'synced');
          expect(zachrany.single.carbsGrams, isNull);
        }

        // Nový záznam se všemi sloupci jde uložit.
        await db.into(db.insulinDosesTable).insert(
              InsulinDosesTableCompanion.insert(
                localUuid: 'davka-nova',
                userId: 1,
                amount: 2.0,
                insulinType: 'rapid',
                insulinName: 'Fiasp',
                timestamp: kCas,
                source: 'novopen6',
                idempotencyKey: 'davka-nova',
                insulinSubtype: const Value('rapid_ultra'),
                mealEventId: const Value(5),
                bolusSuggestionId: const Value(7),
                isPrime: const Value(true),
                createdAtLocal: kCas,
                updatedAtLocal: kCas,
              ),
            );
        final nova = await (db.select(db.insulinDosesTable)
              ..where((t) => t.localUuid.equals('davka-nova')))
            .getSingle();
        expect(nova.isPrime, isTrue);
        expect(nova.mealEventId, 5);
        expect(nova.bolusSuggestionId, 7);
        await db.close();
      });
    }

    test(
        '⭐ sloupec už existuje (napůl doběhlý upgrade v12 → v13) ⇒ '
        'migrace nespadne', () async {
      // DB má user_version 12, ale sloupce v13 v rescue_events UŽ jsou.
      // Dnes: addColumn(carbs_grams) ⇒ „duplicate column name".
      final seed = AppDatabase.forTesting(NativeDatabase(dbFile));
      await seed.customStatement('SELECT 1');
      await seed.customStatement('PRAGMA user_version = 12');
      await seed.close();

      final db = AppDatabase.forTesting(NativeDatabase(dbFile));
      await db.customStatement('SELECT 1');
      expect(
        await sloupceTabulky(db, 'rescue_events'),
        containsAll(kPridaneSloupce['rescue_events']!),
      );
      await db.close();
    });
  });

  // ─── M65 + M20: fronta sync a léčba hypa ────────────────────────────────
  group('fronta sync a záchrana', () {
    late AppDatabase db;
    late MockDio mockDio;
    late SyncService sync;
    late List<Map<String, dynamic>> postyZachrany;

    Response<dynamic> odpoved(String path, int kod, [Object? data]) =>
        Response<dynamic>(
          statusCode: kod,
          requestOptions: RequestOptions(path: path),
          data: data,
        );

    DioException chyba(String path, int kod) => DioException(
          requestOptions: RequestOptions(path: path),
          response: odpoved(path, kod),
          type: DioExceptionType.badResponse,
          message: 'This exception was thrown because the response has a '
              'status code of $kod and RequestOptions.validateStatus was '
              'configured to throw for this status code.',
        );

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      SharedPreferences.resetStatic();
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      mockDio = MockDio();
      postyZachrany = [];
      final connectivity = MockConnectivityService();
      when(() => connectivity.isOnline).thenReturn(true);
      when(() => connectivity.onConnectivityChanged)
          .thenAnswer((_) => const Stream<bool>.empty());
      sync = SyncService(
        dio: mockDio,
        db: db,
        connectivity: connectivity,
        settings: createMockUserSettingsService(),
        glucoseDao: GlucoseReadingDao(db),
        insulinDao: InsulinDoseDao(db),
      );
    });

    tearDown(() async {
      sync.dispose();
      await db.close();
    });

    Future<SyncQueueRow> zaradit({
      String typ = 'meal_event',
      int pokusy = 0,
      String? chybaText,
    }) async {
      final id = await db.syncQueueDao.enqueue(
        entityType: typ,
        entityLocalUuid: 'uuid-$typ-$pokusy-${chybaText.hashCode}',
        operation: 'create',
      );
      await db.customStatement(
        'UPDATE sync_queue SET attempts = ?, last_error = ? WHERE id = ?',
        [pokusy, chybaText, id],
      );
      return (await db.syncQueueDao.getAllQueued())
          .firstWhere((r) => r.id == id);
    }

    Future<SyncQueueRow> radek(int id) async =>
        (await db.syncQueueDao.getAllQueued()).firstWhere((r) => r.id == id);

    // ── M65 ───────────────────────────────────────────────────────────────

    test('M65: 9× výpadek ⇒ položka zůstane ve frontě (ne dead-letter)',
        () async {
      final z = await zaradit();
      for (var i = 0; i < 9; i++) {
        await db.syncQueueDao.zaznamenatVypadek(id: z.id, error: 'HTTP 503');
      }
      final r = await radek(z.id);
      expect(r.attempts, SyncQueueDao.maxSyncAttempts - 1);
      expect(await db.syncQueueDao.countDead(), 0);

      // Po uplynutí backoffu (≤ 16 min) je zase připravená k odeslání.
      await db.customStatement(
        'UPDATE sync_queue SET last_attempt = ? WHERE id = ?',
        [
          DateTime.now()
                  .subtract(const Duration(hours: 1))
                  .millisecondsSinceEpoch ~/
              1000,
          z.id,
        ],
      );
      expect(
        (await db.syncQueueDao.getPending()).map((p) => p.id),
        contains(z.id),
      );
    });

    test(
        '⭐ M65: výpadek serveru přes 3 syncy, pak 201 ⇒ fronta prázdná '
        '(dnes: dead-letter, jídlo se nikdy neodešle)', () async {
      // Dva syncy výpadku už proběhly (6 pokusů), třetí právě běží.
      final z = await zaradit(pokusy: 6);
      var kod = 503;
      // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
      // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        if (kod != 201) throw chyba(path, kod);
        return odpoved(path, 201, <String, dynamic>{'id': 1});
      });

      final ok1 = await sync.pushWithRetryForTest(
        path: '/api/v1/meal-events/',
        data: const <String, dynamic>{},
        queueItem: z,
      );
      expect(ok1, isFalse);
      // Dnes: markAttempt 3× ⇒ 9 ≥ 8 ⇒ countDead 1, getPending ji vynechá.
      expect(await db.syncQueueDao.countDead(), 0);
      expect((await radek(z.id)).attempts, SyncQueueDao.maxSyncAttempts - 1);

      // Server je zpátky.
      kod = 201;
      final ok2 = await sync.pushWithRetryForTest(
        path: '/api/v1/meal-events/',
        data: const <String, dynamic>{},
        queueItem: await radek(z.id),
      );
      expect(ok2, isTrue);
      expect(await db.syncQueueDao.getAllQueued(), isEmpty);
    });

    test('M65: 422 ⇒ trvale odmítnuto (dead-letter) jako dřív', () async {
      final z = await zaradit();
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((inv) async {
        throw chyba(inv.positionalArguments.first as String, 422);
      });
      await sync.pushWithRetryForTest(
        path: '/api/v1/meal-events/',
        data: const <String, dynamic>{},
        queueItem: z,
      );
      expect(await db.syncQueueDao.countDead(), 1);
      expect((await radek(z.id)).lastError, startsWith('HTTP 422 (permanent)'));
    });

    test('M65: opožděný výpadek ⛔ nepřepíše už zapsaný dead-letter', () async {
      final z = await zaradit();
      await db.syncQueueDao.markDeadLetter(id: z.id, error: 'HTTP 422 x');
      await db.syncQueueDao.zaznamenatVypadek(id: z.id, error: 'HTTP 503');
      final r = await radek(z.id);
      expect(r.attempts, SyncQueueDao.maxSyncAttempts);
      expect(r.lastError, 'HTTP 422 x');
    });

    test(
        '⭐ M65: oběti výpadku ze starší verze se vrátí do fronty, '
        'trvalé chyby ⛔ ne (idempotentně)', () async {
      const dio503 = 'DioExceptionType.badResponse: This exception was thrown '
          'because the response has a status code of 503 and '
          'RequestOptions.validateStatus was configured to throw.';
      const dio403 = 'DioExceptionType.badResponse: This exception was thrown '
          'because the response has a status code of 403 and '
          'RequestOptions.validateStatus was configured to throw.';
      final timeout = await zaradit(
        pokusy: 9,
        chybaText: 'DioExceptionType.connectionTimeout: timeout body=null',
      );
      final s503 = await zaradit(pokusy: 9, chybaText: dio503);
      final s403 = await zaradit(pokusy: 8, chybaText: dio403);
      final s422 = await zaradit(
        pokusy: 8,
        chybaText: 'HTTP 422 (permanent): {detail: x}',
      );
      final vazba = await zaradit(
        typ: InsulinDoseDao.frontaVazbaDavky,
        pokusy: 9,
        chybaText: 'DioExceptionType.connectionError: x',
      );
      final rozdil = await zaradit(
        typ: SyncService.frontaRozdilKatalogu,
        pokusy: 8,
        chybaText: '{"carbs_grams": 20}',
      );

      await sync.vratitObetiVypadkuForTest();

      expect((await radek(timeout.id)).attempts, lessThan(8));
      expect((await radek(s503.id)).attempts, lessThan(8));
      expect((await radek(s403.id)).attempts, 8);
      expect((await radek(s422.id)).attempts, 8);
      expect((await radek(vazba.id)).attempts, 9);
      expect((await radek(rozdil.id)).attempts, 8);
      expect((await radek(rozdil.id)).lastError, '{"carbs_grams": 20}');

      // Druhý běh nic nemění.
      expect(
        await db.syncQueueDao.vratitObetiVypadku(
          vynechatTypy: const [
            InsulinDoseDao.frontaVazbaDavky,
            SyncService.frontaRozdilKatalogu,
          ],
        ),
        0,
      );
    });

    // ── M20 ───────────────────────────────────────────────────────────────

    Future<RescueEventRow> vlozZachranu({
      String stav = 'pending',
      int? serverId,
      String? note = 'noc',
    }) async {
      final id = await db.rescueEventDao.insertRescue(
        RescueEventsTableCompanion.insert(
          serverId: Value(serverId),
          userId: 1,
          timestamp: kCas,
          unitType: const Value('tableta'),
          amount: const Value(3.0),
          note: Value(note),
          carbsGrams: const Value(15.0),
          carbsSource: const Value('declared'),
          carbType: const Value('glucose'),
          syncStatus: Value(stav),
          createdAtLocal: kCas,
          updatedAtLocal: kCas,
        ),
      );
      return (await db.rescueEventDao.findByLocalId(id))!;
    }

    void serverZachrany(Map<String, dynamic> Function(Map<String, dynamic>) f) {
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
          .thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        final body = Map<String, dynamic>.from(
          inv.namedArguments[#data] as Map<dynamic, dynamic>,
        );
        postyZachrany.add(body);
        return odpoved(path, 200, f(body));
      });
    }

    test('M20: klíč je stabilní pro řádek a různý pro různé řádky', () async {
      final a = await vlozZachranu();
      final b = await vlozZachranu();
      final znovu = (await db.rescueEventDao.findByLocalId(a.localId))!;
      expect(SyncService.klicZachrany(a), SyncService.klicZachrany(znovu));
      expect(SyncService.klicZachrany(a), isNot(SyncService.klicZachrany(b)));
      expect(SyncService.klicZachrany(a).length, lessThanOrEqualTo(100));
    });

    test('⭐ M20: POST /rescue/log nese idempotency_key řádku', () async {
      final ev = await vlozZachranu();
      serverZachrany((_) => <String, dynamic>{'id': 55});
      await sync.pushRescueEventsForTest();
      // Dnes: tělo klíč nemá ⇒ server při opakování založí druhý záznam.
      expect(postyZachrany.single['idempotency_key'],
          SyncService.klicZachrany(ev),);
      final r = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      expect(r.serverId, 55);
      expect(r.syncStatus, 'synced');
    });

    test(
        '⭐ M20: server vrátil dřívější záznam (replay) ⇒ lokální verze se '
        'dorovná PATCHem, ⛔ nic se neztratí', () async {
      final ev = await vlozZachranu(note: 'noc, pak ještě džus');
      serverZachrany(
        (_) => <String, dynamic>{'id': 55, 'idempotent_replay': true},
      );
      await sync.pushRescueEventsForTest();
      final r = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      expect(r.serverId, 55);
      expect(r.syncStatus, 'pending_update');
    });

    test(
        '⭐ M20: pull přinesl serverovou kopii dřív než odpověď na POST ⇒ '
        'v telefonu zůstane JEDEN záznam', () async {
      // Kopie z v2 feedu (bez klíče) — dnes vedle lokálního řádku navždy.
      await vlozZachranu(stav: 'synced', serverId: 55);
      final ev = await vlozZachranu();
      serverZachrany(
        (_) => <String, dynamic>{'id': 55, 'idempotent_replay': true},
      );
      await sync.pushRescueEventsForTest();
      final vse = await db.select(db.rescueEventsTable).get();
      expect(vse, hasLength(1), reason: '2× 15 g ⇒ v deníku 30 g');
      expect(vse.single.localId, ev.localId);
      expect(vse.single.serverId, 55);
    });

    test(
        '⭐ M20: pull se serverovým klíčem se spáruje s lokálním řádkem '
        '(⛔ druhá kopie nevznikne)', () async {
      final ev = await vlozZachranu();
      // Dnes: serverId 77 lokálně není ⇒ insert DRUHÉHO řádku.
      await sync.upsertRescueFromServerForTest(<String, dynamic>{
        'id': 77,
        'timestamp': kCas.toIso8601String(),
        'unit_type': 'tableta',
        'amount': 3.0,
        'note': 'noc',
        'idempotency_key': SyncService.klicZachrany(ev),
      });
      final vse = await db.select(db.rescueEventsTable).get();
      expect(vse, hasLength(1));
      expect(vse.single.serverId, 77);
      expect(vse.single.syncStatus, 'pending_update');
    });

    test('M20: cizí / nesedící klíč se ⛔ nespáruje', () async {
      final ev = await vlozZachranu();
      final klic = SyncService.klicZachrany(ev);
      // Jiný čas založení ⇒ jiný řádek (např. po reinstalaci stejné id).
      final cizi = klic.replaceFirst(RegExp(r':\d+$'), ':1');
      if (!GetIt.instance.isRegistered<AccountScope>()) {
        GetIt.instance.registerSingleton<AccountScope>(AccountScope());
      }
      // Nespárováno ⇒ běžný insert serverového záznamu (jako dřív).
      await sync.upsertRescueFromServerForTest(<String, dynamic>{
        'id': 78,
        'timestamp': kCas.toIso8601String(),
        'idempotency_key': cizi,
      });
      final r = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      expect(r.serverId, isNull);
      expect(r.syncStatus, 'pending');
      expect(await db.select(db.rescueEventsTable).get(), hasLength(2));
    });
  });
}
