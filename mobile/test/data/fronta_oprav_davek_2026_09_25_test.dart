/// ════════════════════════════════════════════════════════════════════════
/// V2a-M2 (audit 2026-09-25) — fronta oprav a mazání dávek, pizza ID
///
/// Rozhodnutí majitele:
///   * Q2a (M05 + M19): opravy dávek (množství, čas, typ, prostřik) do
///     TRVALÉ fronty; server je opravdu přepíše (kontrakt V2a-A1:
///     `POST /insulin/doses/` + `update_existing`, potvrzení jen při
///     `mutation_ack_version == 1`).
///     ⭐ Modelová situace: 8 U → oprava na 3 U v metru ⇒ oběd 60 g (ICR 10)
///     dnes ~0,4 U, po opravě ~3,9 U.
///   * Q2f (M29): swipe-mazání zrušit, mazat přes detail; smazání = tombstone
///     a odejde přes sync i bez signálu.
///   * Q12 A (FOOD05): druhá dávka pizza efektu se nesmí ptát CIZÍHO jídla;
///     nejasné staré záznamy ⇒ druhou dávku nenabízet.
///
/// Fake server níž dodržuje kontrakt V2a-A1 (bez `update_existing` se
/// množství NEMĚNÍ; starý server `mutation_ack_version` nevrací a flag
/// ignoruje).
///
///     cd mobile && flutter test test/data/fronta_oprav_davek_2026_09_25_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';
import 'dart:ui' show Locale;

import 'package:dio/dio.dart';
// 🪤 drift i flutter_test vyvážejí `isNull`/`isNotNull` — schovat driftovou.
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/pizza_effect_reminder_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/models/delayed_absorption.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';
import 'package:mobile/utils/iob_calculator.dart';

import '../helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class FakeRequestOptions extends Fake implements RequestOptions {}

/// PA-P3a: texty oprav jsou v ARB — testy běží s češtinou.
final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late InsulinDoseDao dao;
  late MockDio mockDio;
  late SyncService sync;

  /// Fake server dávek: idempotency_key → uložená dávka.
  late Map<String, Map<String, dynamic>> server;

  /// Těla všech POSTů na `/insulin/doses/`.
  late List<Map<String, dynamic>> posty;

  /// `false` = starý server (před V2a-A1): flag ignoruje, ack nevrací.
  var novyServer = true;

  /// Co se stane „během letu" POSTu (M19).
  Future<void> Function()? behemPostu;

  /// Odpovědi GET podle cesty.
  late Map<String, dynamic Function(Map<String, dynamic>? query)> getOdpovedi;

  /// Cesty všech DELETE.
  late List<String> delety;

  /// Chování DELETE (default 204).
  late Future<Response<dynamic>> Function(String path) deleteOdpoved;

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    dao = InsulinDoseDao(db);
    mockDio = MockDio();
    final connectivity = MockConnectivityService();
    when(() => connectivity.isOnline).thenReturn(true);
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());

    server = <String, Map<String, dynamic>>{};
    posty = <Map<String, dynamic>>[];
    novyServer = true;
    behemPostu = null;
    getOdpovedi = <String, dynamic Function(Map<String, dynamic>?)>{};
    delety = <String>[];
    deleteOdpoved = (path) async => Response<dynamic>(
          statusCode: 204,
          requestOptions: RequestOptions(path: path),
        );

    // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
    // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
    when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      final body = inv.namedArguments[#data] as Map<String, dynamic>;
      posty.add(body);
      final hook = behemPostu;
      if (hook != null) await hook();
      final doses =
          (body['doses'] as List<dynamic>).cast<Map<String, dynamic>>();
      var accepted = 0;
      var duplicates = 0;
      final rejected = <Map<String, dynamic>>[];
      for (var i = 0; i < doses.length; i++) {
        final d = doses[i];
        final klic = d['idempotency_key'] as String;
        final ulozena = server[klic];
        final oprava = novyServer && d['update_existing'] == true;
        if (ulozena == null) {
          server[klic] = <String, dynamic>{...d, 'is_deleted': false};
          accepted++;
          continue;
        }
        if (oprava && ulozena['is_deleted'] == true) {
          rejected.add(<String, dynamic>{'index': i, 'reason': 'dose_deleted'});
          continue;
        }
        if (oprava) {
          ulozena['amount'] = d['amount'];
          ulozena['insulin_type'] = d['insulin_type'];
          ulozena['timestamp'] = d['timestamp'];
        }
        ulozena['is_prime'] = d['is_prime'];
        duplicates++;
      }
      return Response<dynamic>(
        statusCode: 201,
        requestOptions: RequestOptions(path: path),
        data: <String, dynamic>{
          'accepted_count': accepted,
          'duplicate_count': duplicates,
          'rejected_items': rejected,
          if (novyServer) 'mutation_ack_version': 1,
        },
      );
    });

    Future<Response<dynamic>> fakeGet(Invocation inv) async {
      final path = inv.positionalArguments.first as String;
      final query = inv.namedArguments[#queryParameters] as Map<String, dynamic>?;
      final handler = getOdpovedi[path];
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

    when(() => mockDio.delete(any(), options: any(named: 'options'))).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      delety.add(path);
      return deleteOdpoved(path);
    });

    sync = SyncService(
      dio: mockDio,
      db: db,
      connectivity: connectivity,
      settings: createMockUserSettingsService(),
      glucoseDao: GlucoseReadingDao(db),
      insulinDao: dao,
    );
  });

  tearDown(() async {
    sync.dispose();
    await db.close();
  });

  Future<InsulinDoseRow> vlozDavku({
    required String klic,
    required double u,
    required DateTime ts,
    int? serverId,
    String stav = 'synced',
    String typ = 'rapid',
  }) async {
    final now = DateTime.now();
    await dao.insertDose(
      InsulinDosesTableCompanion.insert(
        localUuid: 'uuid-$klic',
        serverId: Value(serverId),
        userId: 1,
        amount: u,
        insulinType: typ,
        insulinName: 'NovoRapid',
        timestamp: ts,
        source: 'manual',
        idempotencyKey: klic,
        syncStatus: Value(stav),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
    return (await dao.findByIdempotencyKey(klic))!;
  }

  /// Serverová kopie dávky (tvar `InsulinDoseRead` / change feed).
  Map<String, dynamic> serverovaDavka(
    int id,
    String klic,
    double u,
    DateTime ts, {
    bool deleted = false,
  }) =>
      <String, dynamic>{
        'id': id,
        'user_id': 1,
        'amount': u,
        'insulin_type': 'rapid',
        'insulin_name': 'NovoRapid',
        'timestamp': ts.toUtc().toIso8601String(),
        'source': 'manual',
        'idempotency_key': klic,
        'is_prime': false,
        'is_deleted': deleted,
      };

  /// Návrh na oběd 60 g, ICR 10 = 6 U − IOB (tak jako test V2a-A1).
  /// Dávka NovoRapid 70 min zpět má biexp frakci ~0,704.
  double navrhObed60g(double uNaServeru) =>
      60 / 10 -
      uNaServeru * IobCalculator.insulinActivityFractionBiexp(70, 300, 75);

  // ═══════════════════════════════════════════════════════════════════
  group('A. M05 / Q2a — oprava dávky z trvalé fronty', () {
    test(
        '⭐ 8 U → oprava na 3 U BEZ signálu ⇒ po připojení server opravdu 3 U; '
        'pull 8 U mezitím opravu nepřepíše; oběd 60 g ~3,9 U (dnes ~0,4 U)',
        () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 70));
      final davka = await vlozDavku(klic: 'obed-8u', u: 8, ts: ts, serverId: 501);
      server['obed-8u'] = serverovaDavka(501, 'obed-8u', 8, ts);
      expect(navrhObed60g(8), closeTo(0.4, 0.05), reason: 'kontrola modelu');

      // 1) Oprava v metru — žádná síť.
      final chyba = await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '3',
        insulinType: 'rapid',
        timestamp: davka.timestamp,
        isPrime: false,
        l10n: _cs,
      );
      expect(chyba, isNull);
      expect(posty, isEmpty, reason: 'oprava se ukládá do fronty, ne do sítě');

      // 2) Pull (change feed) mezitím vrátí serverových 8 U.
      await sync.applyInsulinChangeV2ForTest(
        serverovaDavka(501, 'obed-8u', 8, ts),
      );
      var radek = (await dao.findByIdempotencyKey('obed-8u'))!;
      expect(radek.amount, 3.0, reason: 'pull nesmí vrátit 8 U');
      expect(radek.syncStatus, InsulinDoseDao.stavCekaOprava);

      // 3) Signál je zpět ⇒ push.
      await sync.pushInsulinDosesForTest();

      final odeslano =
          (posty.single['doses'] as List<dynamic>).single as Map<String, dynamic>;
      expect(odeslano['idempotency_key'], 'obed-8u');
      expect(odeslano['amount'], 3.0);
      expect(odeslano['update_existing'], isTrue);
      expect(server['obed-8u']!['amount'], 3.0, reason: 'server přepsán');

      radek = (await dao.findByIdempotencyKey('obed-8u'))!;
      expect(radek.syncStatus, 'synced');
      expect(radek.serverId, 501, reason: 'serverId se nesmí přepsat na 0');

      // ⭐ Modelová situace.
      final naServeru = (server['obed-8u']!['amount'] as num).toDouble();
      expect(navrhObed60g(naServeru), closeTo(3.9, 0.05));
    });

    test('pull přes idempotency_key (serverId 0) neodeslanou opravu nesmaže',
        () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 70));
      final davka = await vlozDavku(klic: 'k-0', u: 8, ts: ts, serverId: 0);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '3',
        insulinType: 'rapid',
        timestamp: davka.timestamp,
        isPrime: false,
        l10n: _cs,
      );

      await sync.upsertInsulinFromServerForTest(
        serverovaDavka(501, 'k-0', 8, ts),
      );

      final radek = (await dao.findByIdempotencyKey('k-0'))!;
      expect(radek.serverId, 501, reason: 'id se naváže');
      expect(radek.amount, 3.0);
      expect(
        radek.syncStatus,
        InsulinDoseDao.stavCekaOprava,
        reason: 'dřív updateServerId přepnul opravu na synced ⇒ nikdy neodešla',
      );
    });

    test('starý server (bez mutation_ack_version) ⇒ oprava ZŮSTANE ve frontě, '
        'nová dávka se potvrdí', () async {
      novyServer = false;
      final ts = DateTime.now().subtract(const Duration(minutes: 70));
      final davka = await vlozDavku(klic: 'stara', u: 8, ts: ts, serverId: 501);
      server['stara'] = serverovaDavka(501, 'stara', 8, ts);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '3',
        insulinType: 'rapid',
        timestamp: davka.timestamp,
        isPrime: false,
        l10n: _cs,
      );
      await vlozDavku(klic: 'nova', u: 2, ts: ts, stav: 'pending');

      await sync.pushInsulinDosesForTest();

      expect(server['stara']!['amount'], 8, reason: 'starý server neopraví');
      expect(
        (await dao.findByIdempotencyKey('stara'))!.syncStatus,
        InsulinDoseDao.stavCekaOprava,
      );
      expect((await dao.findByIdempotencyKey('nova'))!.syncStatus, 'synced');
    });

    test('nesedící počty nebo index mimo rozsah ⇒ nic se nepotvrdí', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 30));
      await vlozDavku(klic: 'p1', u: 2, ts: ts, stav: 'pending');
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
        (_) async => Response<dynamic>(
          statusCode: 201,
          requestOptions: RequestOptions(),
          data: <String, dynamic>{
            'accepted_count': 0,
            'duplicate_count': 0,
            'rejected_items': <dynamic>[
              <String, dynamic>{'index': 5, 'reason': 'x'},
            ],
            'mutation_ack_version': 1,
          },
        ),
      );

      await sync.pushInsulinDosesForTest();

      expect((await dao.findByIdempotencyKey('p1'))!.syncStatus, 'pending');
    });

    test('oprava dávky, kterou server SMAZAL (dose_deleted) ⇒ smazat i lokálně',
        () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 30));
      final davka = await vlozDavku(klic: 'sm', u: 4, ts: ts, serverId: 9);
      server['sm'] = serverovaDavka(9, 'sm', 4, ts, deleted: true);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '5',
        insulinType: 'rapid',
        timestamp: davka.timestamp,
        isPrime: false,
        l10n: _cs,
      );

      await sync.pushInsulinDosesForTest();

      final radek = (await dao.findByIdempotencyKey('sm'))!;
      expect(radek.isDeleted, isTrue);
      expect(radek.syncStatus, 'synced');
    });

    test('FOOD01 (4. místo) + mez 100 U: čárka projde, nesmysl a > 100 U ne',
        () {
      expect(chybaOpravyDavky('3,5', _cs), isNull);
      expect(chybaOpravyDavky('3.5', _cs), isNull);
      expect(chybaOpravyDavky('abc', _cs), isNotNull);
      expect(chybaOpravyDavky('0', _cs), isNotNull);
      expect(chybaOpravyDavky('100,5', _cs), isNotNull);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('B. M19 — oprava během letu požadavku se neztratí', () {
    test('⭐ snímek odeslán, mezitím prostřik ⇒ ACK stav nezmění; další sync '
        'pošle is_prime=true', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 20));
      final davka = await vlozDavku(klic: 'm19', u: 2, ts: ts, serverId: 77);
      server['m19'] = serverovaDavka(77, 'm19', 2, ts);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '2,5',
        insulinType: 'rapid',
        timestamp: davka.timestamp,
        isPrime: false,
        l10n: _cs,
      );
      behemPostu = () async {
        behemPostu = null;
        await dao.setIsPrime(localId: davka.localId, isPrime: true);
      };

      await sync.pushInsulinDosesForTest();

      var radek = (await dao.findByIdempotencyKey('m19'))!;
      expect(radek.isPrime, isTrue);
      expect(
        radek.syncStatus,
        InsulinDoseDao.stavCekaOprava,
        reason: 'ACK starého snímku nesmí spolknout prostřik',
      );

      await sync.pushInsulinDosesForTest();

      final druhy =
          (posty.last['doses'] as List<dynamic>).single as Map<String, dynamic>;
      expect(druhy['is_prime'], isTrue);
      expect(server['m19']!['is_prime'], isTrue);
      radek = (await dao.findByIdempotencyKey('m19'))!;
      expect(radek.syncStatus, 'synced');
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('C. M29 / Q2f — mazání přes detail, tombstone, i offline', () {
    test('⭐ smazání ⇒ dávka zmizí z IOB (oběd 60 g: 6 U místo ~2 U) a po '
        'připojení odejde DELETE', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 1));
      final davka = await vlozDavku(klic: 'del', u: 4, ts: ts, serverId: 601);

      final predtim =
          60 / 10 - IobCalculator.calculateIob(await dao.getRecentForIob());
      expect(predtim, closeTo(2.0, 0.11));

      // Bez signálu: DELETE spadne na síti.
      deleteOdpoved = (path) async => throw DioException(
            type: DioExceptionType.connectionError,
            requestOptions: RequestOptions(path: path),
          );
      await smazatDavkuZHistorie(dao: dao, dose: davka);

      final potom =
          60 / 10 - IobCalculator.calculateIob(await dao.getRecentForIob());
      expect(potom, 6.0, reason: 'smazaná dávka nesmí žrát IOB');

      var radek = (await dao.findByIdempotencyKey('del'))!;
      expect(radek.isDeleted, isTrue);
      expect(radek.syncStatus, InsulinDoseDao.stavCekaSmazani);

      await sync.pushInsulinDosesForTest();
      radek = (await dao.findByIdempotencyKey('del'))!;
      expect(
        radek.syncStatus,
        InsulinDoseDao.stavCekaSmazani,
        reason: 'offline ⇒ smazání čeká, nic nezmizí potichu',
      );

      // Signál zpět.
      deleteOdpoved = (path) async => Response<dynamic>(
            statusCode: 204,
            requestOptions: RequestOptions(path: path),
          );
      await sync.pushInsulinDosesForTest();

      expect(delety.last, '${ApiConstants.insulinDosesPath}601');
      radek = (await dao.findByIdempotencyKey('del'))!;
      expect(radek.syncStatus, 'synced');
      expect(radek.isDeleted, isTrue);
      // V2a-M1: klíč zůstává (sken pera dávku nevzkřísí), rozsah ji nevrací.
      expect(radek.idempotencyKey, 'del');
      expect(
        await dao.getByTimeRange(
          from: ts.subtract(const Duration(minutes: 5)),
          to: DateTime.now(),
        ),
        isEmpty,
      );
    });

    test('tombstone se serverId 0 ⇒ id se dohledá přes idempotency_key',
        () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 10));
      final davka = await vlozDavku(klic: 'k0', u: 3, ts: ts, serverId: 0);
      getOdpovedi[ApiConstants.insulinDosesPath] = (_) => <String, dynamic>{
            'items': <dynamic>[serverovaDavka(777, 'k0', 3, ts)],
          };
      await smazatDavkuZHistorie(dao: dao, dose: davka);

      await sync.pushInsulinDosesForTest();

      expect(delety, <String>['${ApiConstants.insulinDosesPath}777']);
      final radek = (await dao.findByIdempotencyKey('k0'))!;
      expect(radek.serverId, 777);
      expect(radek.syncStatus, 'synced');
    });

    test('tombstone dávky, kterou server nemá ⇒ hotovo bez DELETE', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 10));
      final davka = await vlozDavku(klic: 'nic', u: 3, ts: ts, stav: 'pending');
      getOdpovedi[ApiConstants.insulinDosesPath] =
          (_) => <String, dynamic>{'items': <dynamic>[]};
      await smazatDavkuZHistorie(dao: dao, dose: davka);

      await sync.pushInsulinDosesForTest();

      expect(delety, isEmpty);
      expect(posty, isEmpty, reason: 'smazaná nová dávka se nezakládá');
      expect((await dao.findByIdempotencyKey('nic'))!.syncStatus, 'synced');
    });

    test('pull čekající smazání nevzkřísí', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 10));
      final davka = await vlozDavku(klic: 'z', u: 3, ts: ts, serverId: 601);
      await smazatDavkuZHistorie(dao: dao, dose: davka);

      await sync.applyInsulinChangeV2ForTest(serverovaDavka(601, 'z', 3, ts));
      await sync.upsertInsulinFromServerForTest(
        serverovaDavka(601, 'z', 3, ts),
      );

      final radek = (await dao.findByIdempotencyKey('z'))!;
      expect(radek.isDeleted, isTrue);
      expect(radek.syncStatus, InsulinDoseDao.stavCekaSmazani);
    });

    test('⭐ gesto odsunutí je z historie pryč (prázdné onDismissed)', () {
      final zdroj = File(
        'lib/presentation/pages/record_history/record_history_page.dart',
      ).readAsStringSync();
      expect(zdroj.contains('Dismissible('), isFalse);
      expect(zdroj.contains('onDismissed'), isFalse);
    });

    test('záznam jídla smazaný offline: pull ho nevzkřísí, sync pošle DELETE',
        () async {
      final now = DateTime.now();
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: 'me-88',
          serverId: const Value(88),
          userId: 1,
          mealId: 0,
          mealNameSnapshot: 'Oběd',
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: now,
          isDeleted: const Value(true),
          syncStatus: const Value('deleted'),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: 'me-88',
        operation: 'create',
      );

      await sync.upsertMealEventFromServerForTest(<String, dynamic>{
        'id': 88,
        'user_id': 1,
        'meal_id': 0,
        'meal_name_snapshot': 'Oběd',
        'portion_value': 1.0,
        'portion_unit': 'porce',
        'timestamp': now.toUtc().toIso8601String(),
        'is_deleted': false,
      });
      expect((await db.mealEventDao.getByLocalUuid('me-88'))!.isDeleted, isTrue);

      await sync.pushDeletedMealEventsForTest();

      expect(delety, <String>['${ApiConstants.mealEventsPath}88']);
      final radek = (await db.mealEventDao.getByLocalUuid('me-88'))!;
      expect(radek.isDeleted, isTrue);
      expect(radek.syncStatus, 'synced');
      expect(await db.syncQueueDao.getAllQueued(), isEmpty);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('D. FOOD05 / Q12 A — druhá dávka jen z VLASTNÍHO jídla', () {
    // Rýže: lokálně 1 / server 7. Pizza: lokálně 7 / server 1.
    Future<void> katalog() async {
      final now = DateTime.now();
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          id: const Value(1),
          serverId: const Value(7),
          name: 'Rýže',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          id: const Value(7),
          serverId: const Value(1),
          name: 'Pizza',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    }

    Future<MealEventRow> zaznam(String uuid, int mealId, String jmeno) async {
      final now = DateTime.now();
      await db.mealEventDao.insertEvent(
        MealEventsTableCompanion.insert(
          localUuid: uuid,
          userId: 1,
          mealId: mealId,
          mealNameSnapshot: jmeno,
          portionValue: 1.0,
          portionUnit: 'porce',
          eventTime: now,
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      return (await db.mealEventDao.getByLocalUuid(uuid))!;
    }

    test('⭐ rýže (lokálně 1) se ptá serveru na 7 ⇒ druhá dávka NE 4 U z pizzy',
        () async {
      await katalog();
      final ryze = await zaznam('uuid-ryze', 1, 'Rýže');

      final tomorrow = DateTime.now().add(const Duration(days: 1));
      final jidlo =
          DateTime(tomorrow.year, tomorrow.month, tomorrow.day, 12);
      PizzaEffectReminderService.gatewayOverride = _FakeGateway();
      PizzaEffectReminderService.serverLookupTimeout =
          const Duration(milliseconds: 200);
      addTearDown(() {
        PizzaEffectReminderService.gatewayOverride = null;
        PizzaEffectReminderService.secondDoseLookupOverride = null;
        PizzaEffectReminderService.serverLookupTimeout =
            PizzaEffectReminderService.defaultServerLookupTimeout;
      });
      await PizzaEffectReminderService.scheduleForTest(
        dose: 2.5,
        delayMin: 60,
        mealTime: jidlo,
        now: jidlo.add(const Duration(minutes: 10)),
        mealEventLocalUuid: 'uuid-ryze',
        portion: 1.0,
        source: 'detected',
      );
      final dotazy = <int>[];
      PizzaEffectReminderService.secondDoseLookupOverride = ({
        required int mealId,
        required double portion,
      }) async {
        dotazy.add(mealId);
        // Server: jídlo 1 = PIZZA (druhá dávka 4 U), jídlo 7 = rýže (nic).
        if (mealId != 1) return null;
        return DelayedAbsorptionInfo.fromJson(<String, dynamic>{
          'detected': true,
          'suggested_notification_delay_min': 60,
          'source': 'detected',
          'avg_second_dose': 4.0,
          'second_dose_basis': SecondDoseBasis.scaledToPortion,
          'second_dose_sample_count': 4,
          'second_dose_portion_multiplier': 2.0,
        });
      };

      final serverId =
          await serverMealIdProUpravuJidla(mealDao: db.mealDao, meal: ryze);
      expect(serverId, 7);
      await PizzaEffectReminderService.onMealEventEdited(
        localUuid: 'uuid-ryze',
        newEventTime: jidlo,
        newPortion: 2.0,
        mealId: serverId,
      );

      expect(dotazy, <int>[7], reason: 'dnes se ptala na 1 = pizzu');
      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getDouble('pizza_pending_dose'),
        isNull,
        reason: '⛔ ne 4 U z pizzy',
      );
    });

    test('starý záznam se serverovým meal_id (7 = rýže) ⇒ taky 7', () async {
      await katalog();
      final ryze = await zaznam('uuid-stary', 7, 'Rýže');
      expect(
        await serverMealIdProUpravuJidla(mealDao: db.mealDao, meal: ryze),
        7,
      );
    });

    test('nejasné záznamy ⇒ null ⇒ druhou dávku nenabízet', () async {
      await katalog();
      final now = DateTime.now();
      // Dvě různá jídla téhož jména, čísla křížem.
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          id: const Value(2),
          serverId: const Value(5),
          name: 'Guláš',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          id: const Value(5),
          serverId: const Value(2),
          name: 'Guláš',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      final gulas = await zaznam('uuid-gulas', 2, 'Guláš');
      expect(
        await serverMealIdProUpravuJidla(mealDao: db.mealDao, meal: gulas),
        isNull,
      );
      // Jméno nesedí ani na jeden výklad.
      final cizi = await zaznam('uuid-cizi', 1, 'Knedlíky');
      expect(
        await serverMealIdProUpravuJidla(mealDao: db.mealDao, meal: cizi),
        isNull,
      );
    });

    test('⭐ sync ukládá LOKÁLNÍ id jídla (server 7 ⇒ lokálně 1)', () async {
      await katalog();
      await sync.upsertMealEventFromServerForTest(<String, dynamic>{
        'id': 300,
        'user_id': 1,
        'meal_id': 7,
        'meal_name_snapshot': 'Rýže',
        'portion_value': 1.0,
        'portion_unit': 'porce',
        'timestamp': DateTime.now().toUtc().toIso8601String(),
        'is_deleted': false,
      });
      final radek = (await db.mealEventDao.findByServerId(300))!;
      expect(radek.mealId, 1, reason: 'dnes 7 = lokálně PIZZA');
    });

    test('jídlo ještě není v katalogu ⇒ záporná značka, po stažení se dohojí',
        () async {
      await sync.upsertMealEventFromServerForTest(<String, dynamic>{
        'id': 301,
        'user_id': 1,
        'meal_id': 42,
        'meal_name_snapshot': 'Lasagne',
        'portion_value': 1.0,
        'portion_unit': 'porce',
        'timestamp': DateTime.now().toUtc().toIso8601String(),
        'is_deleted': false,
      });
      var radek = (await db.mealEventDao.findByServerId(301))!;
      expect(radek.mealId, -42);
      expect(
        await serverMealIdProUpravuJidla(mealDao: db.mealDao, meal: radek),
        42,
      );

      final now = DateTime.now();
      final lokalniId = await db.mealDao.insertMeal(
        MealsTableCompanion.insert(
          serverId: const Value(42),
          name: 'Lasagne',
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
      expect(await sync.dohojitMealIdZaznamuForTest(), 1);
      radek = (await db.mealEventDao.findByServerId(301))!;
      expect(radek.mealId, lokalniId);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  // V2a-OPRAVY — logické nálezy nezávislé revize V2a
  // ═══════════════════════════════════════════════════════════════════
  group('E. V2a-OPRAVY', () {
    /// Fake server, který položku 0 odmítne s [duvod] (ack 1).
    void stubOdmitnuti(String duvod) {
      when(() => mockDio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
        (inv) async {
          final body = inv.namedArguments[#data] as Map<String, dynamic>;
          posty.add(body);
          final n = (body['doses'] as List<dynamic>).length;
          return Response<dynamic>(
            statusCode: 201,
            requestOptions: RequestOptions(),
            data: <String, dynamic>{
              'accepted_count': 0,
              'duplicate_count': n - 1,
              'rejected_items': <dynamic>[
                <String, dynamic>{'index': 0, 'reason': duvod},
              ],
              'mutation_ack_version': 1,
            },
          );
        },
      );
    }

    test(
        '🔴 nález 1: oprava ČASU dávky mixed ⇒ odchozí položka má '
        'insulin_type: mixed (dřív rapid ⇒ mix v IOB jako bolus)', () async {
      final ts = DateTime.now().subtract(const Duration(hours: 3));
      final davka = await vlozDavku(
        klic: 'mix',
        u: 20,
        ts: ts,
        serverId: 900,
        typ: 'mixed',
      );
      server['mix'] = <String, dynamic>{
        ...serverovaDavka(900, 'mix', 20, ts),
        'insulin_type': 'mixed',
      };

      // Editor předvyplní PŮVODNÍ typ a nabídne ho ve výběru.
      // Dnes: `dose.insulinType == 'long' ? 'long' : 'rapid'` ⇒ rapid.
      final typ = vychoziTypOpravyDavky(davka.insulinType);
      expect(typ, 'mixed');
      expect(typyOpravyDavky(davka.insulinType), contains('mixed'));

      // Uživatel posune jen čas.
      final chyba = await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '20,0',
        insulinType: typ,
        timestamp: ts.subtract(const Duration(minutes: 15)),
        isPrime: false,
        l10n: _cs,
      );
      expect(chyba, isNull);

      await sync.pushInsulinDosesForTest();

      final odeslano =
          (posty.single['doses'] as List<dynamic>).single as Map<String, dynamic>;
      expect(odeslano['update_existing'], isTrue);
      expect(odeslano['insulin_type'], 'mixed');
      expect(server['mix']!['insulin_type'], 'mixed');
      final radek = (await dao.findByIdempotencyKey('mix'))!;
      expect(radek.insulinType, 'mixed');
      expect(radek.syncStatus, 'synced');

      // Ostatní typy zůstávají; neznámý typ ⇒ rapid (jako dřív).
      expect(vychoziTypOpravyDavky('slow'), 'slow');
      expect(vychoziTypOpravyDavky('long'), 'long');
      expect(vychoziTypOpravyDavky('rapid'), 'rapid');
      expect(vychoziTypOpravyDavky('neznamy'), 'rapid');
      expect(typyOpravyDavky('rapid'), <String>['rapid', 'long']);
    });

    test(
        '🟠 nález 4: přechodně odmítnutá oprava ⇒ zůstává ve frontě a doména '
        'insulin NENÍ OK (dřív _domainOk ⇒ zelený sync)', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 40));
      final davka = await vlozDavku(klic: 'rej', u: 6, ts: ts, serverId: 11);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '4',
        insulinType: 'rapid',
        timestamp: ts,
        isPrime: false,
        l10n: _cs,
      );
      stubOdmitnuti('database is locked');

      final outcome = await sync.pushInsulinDosesOutcomeForTest();

      expect(outcome.failedDomains, contains('insulin'));
      expect(
        (await dao.findByIdempotencyKey('rej'))!.syncStatus,
        InsulinDoseDao.stavCekaOprava,
        reason: 'přechodná chyba ⇒ zkusit znovu',
      );
    });

    test('🟠 nález 4: starý server (oprava nepotvrzena) ⇒ doména NENÍ OK',
        () async {
      novyServer = false;
      final ts = DateTime.now().subtract(const Duration(minutes: 40));
      final davka = await vlozDavku(klic: 'old', u: 6, ts: ts, serverId: 12);
      server['old'] = serverovaDavka(12, 'old', 6, ts);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '4',
        insulinType: 'rapid',
        timestamp: ts,
        isPrime: false,
        l10n: _cs,
      );

      final outcome = await sync.pushInsulinDosesOutcomeForTest();

      expect(outcome.failedDomains, contains('insulin'));
      expect(
        (await dao.findByIdempotencyKey('old'))!.syncStatus,
        InsulinDoseDao.stavCekaOprava,
      );
    });

    test(
        '🟠 nález 4: TRVALE odmítnutá oprava ⇒ označena, neopakuje se, ale '
        'zůstává vidět (historie, IOB) a sync ji hlásí', () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 40));
      final davka = await vlozDavku(klic: 'big', u: 6, ts: ts, serverId: 13);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '5',
        insulinType: 'rapid',
        timestamp: ts,
        isPrime: false,
        l10n: _cs,
      );
      stubOdmitnuti('edited_amount_exceeds_100_units');

      var outcome = await sync.pushInsulinDosesOutcomeForTest();
      expect(outcome.failedDomains, contains('insulin'));
      var radek = (await dao.findByIdempotencyKey('big'))!;
      expect(radek.syncStatus, InsulinDoseDao.stavOdmitnuto);
      expect(radek.isDeleted, isFalse, reason: 'nic nezmizí potichu');
      expect(
        await dao.getByTimeRange(
          from: ts.subtract(const Duration(minutes: 1)),
          to: DateTime.now(),
        ),
        hasLength(1),
        reason: 'dávka je dál v historii',
      );

      // Další sync: už se neposílá, ale pořád se hlásí.
      final predtim = posty.length;
      outcome = await sync.pushInsulinDosesOutcomeForTest();
      expect(posty.length, predtim, reason: 'trvale odmítnuté se neopakuje');
      expect(outcome.failedDomains, contains('insulin_neodeslano'));
      expect(outcome.failedDomains, isNot(contains('insulin')));

      // Nová oprava uživatele ji vrátí do fronty.
      radek = (await dao.findByIdempotencyKey('big'))!;
      await ulozitOpravuDavky(
        dao: dao,
        dose: radek,
        amountText: '4',
        insulinType: 'rapid',
        timestamp: ts,
        isPrime: false,
        l10n: _cs,
      );
      expect(
        (await dao.findByIdempotencyKey('big'))!.syncStatus,
        InsulinDoseDao.stavCekaOprava,
      );
    });

    /// Fake `GET /insulin/doses/`: vzestupně podle času, `since` ostře „po",
    /// nejvýš `limit` položek (jako backend `list_since`).
    dynamic Function(Map<String, dynamic>?) fakeSeznam(
      List<Map<String, dynamic>> davky,
      void Function() pocitadlo,
    ) {
      return (query) {
        pocitadlo();
        final since = DateTime.parse(query!['since'] as String);
        final limit = query['limit'] as int;
        final vyber = davky
            .where(
              (d) => DateTime.parse(d['timestamp'] as String).isAfter(since),
            )
            .toList()
          ..sort(
            (a, b) => DateTime.parse(a['timestamp'] as String)
                .compareTo(DateTime.parse(b['timestamp'] as String)),
          );
        return <String, dynamic>{'items': vyber.take(limit).toList()};
      };
    }

    test(
        '🟠 nález 5: > 1440 dávek v okně ⇒ id se dohledá stránkováním a '
        'smazání odejde (dřív tombstone čekal navždy, dávka v IOB serveru)',
        () async {
      final zaklad = DateTime.now().subtract(const Duration(days: 3));
      final davky = <Map<String, dynamic>>[
        for (var i = 0; i < 1500; i++)
          serverovaDavka(
            5000 + i,
            'x$i',
            1,
            zaklad.add(Duration(minutes: i)),
          ),
      ];
      var getu = 0;
      getOdpovedi[ApiConstants.insulinDosesPath] =
          fakeSeznam(davky, () => getu++);
      // Nejnovější dávka (na 1. stránce NENÍ) je lokálně smazaná, bez id.
      final davka = await vlozDavku(
        klic: 'x1499',
        u: 1,
        ts: zaklad.add(const Duration(minutes: 1499)),
        serverId: 0,
      );
      await smazatDavkuZHistorie(dao: dao, dose: davka);

      final outcome = await sync.pushInsulinDosesOutcomeForTest();

      expect(getu, 2, reason: '1440 + zbytek');
      expect(delety, <String>['${ApiConstants.insulinDosesPath}6499']);
      final radek = (await dao.findByIdempotencyKey('x1499'))!;
      expect(radek.syncStatus, 'synced');
      expect(radek.serverId, 6499);
      expect(outcome.failedDomains, isEmpty);
    });

    test(
        '🟠 nález 5: id nejde dohledat ani stránkováním ⇒ tombstone označen, '
        'neopakuje se, doména insulin nepadá, ale sync to hlásí', () async {
      // 2000 dávek se STEJNÝM časem ⇒ stránkování se neposune.
      final cas = DateTime.now().subtract(const Duration(days: 1));
      final davky = <Map<String, dynamic>>[
        for (var i = 0; i < 2000; i++) serverovaDavka(7000 + i, 'y$i', 1, cas),
      ];
      var getu = 0;
      getOdpovedi[ApiConstants.insulinDosesPath] =
          fakeSeznam(davky, () => getu++);
      final davka = await vlozDavku(
        klic: 'ztracena',
        u: 2,
        ts: cas,
        serverId: 0,
      );
      await smazatDavkuZHistorie(dao: dao, dose: davka);

      var outcome = await sync.pushInsulinDosesOutcomeForTest();

      expect(delety, isEmpty);
      final radek = (await dao.findByIdempotencyKey('ztracena'))!;
      expect(radek.isDeleted, isTrue);
      expect(radek.syncStatus, InsulinDoseDao.stavSmazaniNedohledano);
      expect(outcome.failedDomains, isNot(contains('insulin')));
      expect(outcome.failedDomains, contains('insulin_neodeslano'));

      // Další sync ⇒ žádné další listování, ale hlášení trvá.
      final predtim = getu;
      outcome = await sync.pushInsulinDosesOutcomeForTest();
      expect(getu, predtim);
      expect(outcome.failedDomains, contains('insulin_neodeslano'));
    });

    test(
        '🟡 nález 10: ACK nepřepíše id navázané během letu požadavku na 0',
        () async {
      final ts = DateTime.now().subtract(const Duration(minutes: 30));
      final davka = await vlozDavku(klic: 'sid', u: 3, ts: ts, serverId: 0);
      await ulozitOpravuDavky(
        dao: dao,
        dose: davka,
        amountText: '2',
        insulinType: 'rapid',
        timestamp: ts,
        isPrime: false,
        l10n: _cs,
      );
      // Během letu POSTu souběžný pull naváže serverové id.
      behemPostu = () async {
        behemPostu = null;
        await dao.updateServerId('uuid-sid', 501);
      };

      await sync.pushInsulinDosesForTest();

      final radek = (await dao.findByIdempotencyKey('sid'))!;
      expect(radek.syncStatus, 'synced');
      // Dnes: markSyncedIfUnchanged zapíše `snapshot.serverId ?? 0` = 0.
      expect(radek.serverId, 501);
    });
  });
}

class _FakeGateway implements NotificationGateway {
  final Map<int, DateTime> scheduled = <int, DateTime>{};

  @override
  Future<void> show(int id, NotificationSpec spec) async {}

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    if (!fireAt.isAfter(DateTime.now())) return false;
    scheduled[id] = fireAt;
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    scheduled.remove(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
