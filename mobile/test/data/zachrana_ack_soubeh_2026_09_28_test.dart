/// ════════════════════════════════════════════════════════════════════════
/// N5 / NEW-MOB-02 (audit 2026-09-27, rozhodnutí majitele 28. 9.) — potvrzení
/// odeslání léčby hypa (a tlaku, HbA1c, váhy) ⛔ nesmí přepsat změnu, kterou
/// člověk udělal, zatímco požadavek letěl.
///
/// ⭐ Modelová situace: hypo 3,2, zapíšeš 15 g hroznového cukru. Na slabém
/// signálu se POST odesílá desítky sekund. Mezitím v historii opravíš 15 g na
/// 25 g (nebo záznam smažeš). Pak dorazí odpověď serveru.
///
/// Dnes (před opravou): ACK bezpodmínečně zapíše `synced` ⇒ server má 15 g,
/// telefon 25 g „synchronizováno" NAVŽDY; smazaná léčba se v historii vrátí.
/// Po opravě (compare-and-set jako M19 u inzulinu): `synced` jen když řádek
/// pořád nese stav i obsah odeslaného snímku; jinak `pending_update`
/// (příště PATCH s 25 g), `deleted` zůstává (příště DELETE).
///
///     cd mobile && flutter test test/data/zachrana_ack_soubeh_2026_09_28_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import '../helpers/mock_user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockConnectivity extends Mock implements ConnectivityService {}

final DateTime _kCas = DateTime.utc(2026, 9, 28, 3, 10);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late _MockDio dio;
  late SyncService sync;

  // Řízený server: POST / PATCH drží odpověď, dokud ji test nepustí.
  late Completer<Response<dynamic>> drzenaOdpoved;
  late Completer<void> pozadavekOdeslan;
  late List<Map<String, dynamic>> posty;
  late List<Map<String, dynamic>> patche;
  late List<String> delety;

  Response<dynamic> odpoved(String path, int kod, [Object? data]) =>
      Response<dynamic>(
        statusCode: kod,
        requestOptions: RequestOptions(path: path),
        data: data,
      );

  Future<Response<dynamic>> drzet() {
    if (!pozadavekOdeslan.isCompleted) pozadavekOdeslan.complete();
    return drzenaOdpoved.future;
  }

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    dio = _MockDio();
    drzenaOdpoved = Completer<Response<dynamic>>();
    pozadavekOdeslan = Completer<void>();
    posty = <Map<String, dynamic>>[];
    patche = <Map<String, dynamic>>[];
    delety = <String>[];

    when(
      () => dio.post(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) {
      posty.add(
        Map<String, dynamic>.from(inv.namedArguments[#data] as Map),
      );
      return drzet();
    });
    when(
      () => dio.patch(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) {
      patche.add(
        Map<String, dynamic>.from(inv.namedArguments[#data] as Map),
      );
      return drzet();
    });
    when(() => dio.delete(any(), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      delety.add(path);
      return odpoved(path, 204);
    });

    final connectivity = _MockConnectivity();
    when(() => connectivity.isOnline).thenReturn(true);
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());
    sync = SyncService(
      dio: dio,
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

  /// Další kolo: nový řízený server, který odpoví hned.
  void dalsiKoloOdpoviHned(Object? data) {
    drzenaOdpoved = Completer<Response<dynamic>>()
      ..complete(odpoved('/x', 200, data));
    pozadavekOdeslan = Completer<void>();
  }

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ léčba hypa — ACK během souběžné úpravy / smazání', () {
    Future<RescueEventRow> vlozZachranu({
      String stav = 'pending',
      int? serverId,
    }) async {
      final id = await db.rescueEventDao.insertRescue(
        RescueEventsTableCompanion.insert(
          serverId: Value(serverId),
          userId: 1,
          timestamp: _kCas,
          unitType: const Value('tableta'),
          amount: const Value(3.0),
          carbsGrams: const Value(15.0),
          carbsSource: const Value('declared'),
          carbType: const Value('glucose'),
          syncStatus: Value(stav),
          createdAtLocal: _kCas,
          updatedAtLocal: _kCas,
        ),
      );
      return (await db.rescueEventDao.findByLocalId(id))!;
    }

    /// Stejný zápis jako `RecordHistoryCubit.updateRescue` (bez widgetu).
    Future<void> opravitNa25g(RescueEventRow ev) async {
      final row = await db.rescueEventDao.findByLocalId(ev.localId);
      await db.rescueEventDao.updateByLocalId(
        ev.localId,
        RescueEventsTableCompanion(
          amount: const Value(5.0),
          carbsGrams: const Value(25.0),
          syncStatus:
              Value(row?.serverId != null ? 'pending_update' : 'pending'),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
    }

    test(
        '⭐ edit_amount_POST: oprava 15 → 25 g během POSTu ⇒ pending_update '
        '+ serverId, příští sync pošle PATCH s 25 g', () async {
      final ev = await vlozZachranu();

      final beh = sync.pushRescueEventsForTest();
      await pozadavekOdeslan.future;
      await opravitNa25g(ev);
      drzenaOdpoved.complete(
        odpoved('/api/v1/rescue/log', 201, <String, dynamic>{'id': 70}),
      );
      await beh;

      final po = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      // Dnes: `synced` (updateByLocalId bez podmínky) ⇒ SPADNE.
      expect(po.syncStatus, 'pending_update');
      expect(po.serverId, 70);
      expect(po.carbsGrams, 25.0, reason: 'oprava zůstala v telefonu');

      dalsiKoloOdpoviHned(<String, dynamic>{'id': 70});
      await sync.pushRescueEventsForTest();
      expect(patche, hasLength(1));
      expect(patche.single['carbs_grams'], 25.0);
      expect(
        (await db.rescueEventDao.findByLocalId(ev.localId))!.syncStatus,
        'synced',
      );
    });

    test(
        '⭐ delete_POST: smazání během POSTu ⇒ zůstane deleted + serverId, '
        'příští sync pošle DELETE (dřív se záznam v historii vrátil)',
        () async {
      final ev = await vlozZachranu();

      final beh = sync.pushRescueEventsForTest();
      await pozadavekOdeslan.future;
      await db.rescueEventDao.markDeleted(ev.localId);
      drzenaOdpoved.complete(
        odpoved('/api/v1/rescue/log', 201, <String, dynamic>{'id': 71}),
      );
      await beh;

      final po = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      // Dnes: `synced` ⇒ záznam znovu v historii ⇒ SPADNE.
      expect(po.syncStatus, 'deleted');
      expect(po.serverId, 71);

      await sync.pushRescueEventsForTest();
      expect(delety, <String>['/api/v1/rescue/71']);
      expect(await db.rescueEventDao.findByLocalId(ev.localId), isNull);
    });

    test('⭐ edit_amount_PATCH: oprava během PATCHe ⇒ zůstane pending_update',
        () async {
      final ev = await vlozZachranu(stav: 'pending_update', serverId: 56);

      final beh = sync.pushRescueEventsForTest();
      await pozadavekOdeslan.future;
      await opravitNa25g(ev);
      drzenaOdpoved.complete(odpoved('/api/v1/rescue/56', 200));
      await beh;

      // Dnes: `synced` ⇒ 25 g se nikdy neodešle ⇒ SPADNE.
      final po = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      expect(po.syncStatus, 'pending_update');
      expect(po.serverId, 56);

      dalsiKoloOdpoviHned(null);
      await sync.pushRescueEventsForTest();
      expect(patche, hasLength(2));
      expect(patche.last['carbs_grams'], 25.0);
    });

    test('⭐ delete_PATCH: smazání během PATCHe ⇒ zůstane deleted', () async {
      final ev = await vlozZachranu(stav: 'pending_update', serverId: 57);

      final beh = sync.pushRescueEventsForTest();
      await pozadavekOdeslan.future;
      await db.rescueEventDao.markDeleted(ev.localId);
      drzenaOdpoved.complete(odpoved('/api/v1/rescue/57', 200));
      await beh;

      // Dnes: `synced` ⇒ SPADNE.
      expect(
        (await db.rescueEventDao.findByLocalId(ev.localId))!.syncStatus,
        'deleted',
      );
      await sync.pushRescueEventsForTest();
      expect(delety, <String>['/api/v1/rescue/57']);
    });

    test('regrese: bez souběhu ⇒ synced + serverId (jako dřív)', () async {
      final ev = await vlozZachranu();
      drzenaOdpoved.complete(
        odpoved('/api/v1/rescue/log', 201, <String, dynamic>{'id': 72}),
      );

      await sync.pushRescueEventsForTest();

      final po = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      expect(po.syncStatus, 'synced');
      expect(po.serverId, 72);
      expect(posty, hasLength(1));
    });

    test('regrese: replay (server vrátil dřívější stav) ⇒ pending_update',
        () async {
      final ev = await vlozZachranu();
      drzenaOdpoved.complete(
        odpoved('/api/v1/rescue/log', 200, <String, dynamic>{
          'id': 73,
          'idempotent_replay': true,
          'is_deleted': false,
        }),
      );

      await sync.pushRescueEventsForTest();

      final po = (await db.rescueEventDao.findByLocalId(ev.localId))!;
      expect(po.syncStatus, 'pending_update');
      expect(po.serverId, 73);
    });

    test(
        'regrese: poznámka doplněná během POSTu („Přidat poznámku") ⇒ '
        'pending_update (dřívější noteChanged)', () async {
      final ev = await vlozZachranu();

      final beh = sync.pushRescueEventsForTest();
      await pozadavekOdeslan.future;
      await db.rescueEventDao.updateByLocalId(
        ev.localId,
        const RescueEventsTableCompanion(note: Value('po sportu')),
      );
      drzenaOdpoved.complete(
        odpoved('/api/v1/rescue/log', 201, <String, dynamic>{'id': 74}),
      );
      await beh;

      expect(
        (await db.rescueEventDao.findByLocalId(ev.localId))!.syncStatus,
        'pending_update',
      );
    });

    test('⛔ serverId navázané mezitím pullem se nepřepíše', () async {
      final ev = await vlozZachranu();

      final beh = sync.pushRescueEventsForTest();
      await pozadavekOdeslan.future;
      await db.rescueEventDao.updateByLocalId(
        ev.localId,
        const RescueEventsTableCompanion(serverId: Value(80)),
      );
      drzenaOdpoved.complete(
        odpoved('/api/v1/rescue/log', 201, <String, dynamic>{'id': 81}),
      );
      await beh;

      expect((await db.rescueEventDao.findByLocalId(ev.localId))!.serverId, 80);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('⭐ sourozenci — tlak, HbA1c, váha (stejná vada, stejná oprava)', () {
    test('tlak: oprava 150/95 během POSTu ⇒ pending_update + serverId',
        () async {
      final id = await db.bloodPressureDao.insertReading(
        BloodPressureTableCompanion.insert(
          userId: 1,
          timestamp: _kCas,
          systolic: 140,
          diastolic: 90,
          idempotencyKey: 'bp-n5-1',
          syncStatus: const Value('pending'),
          createdAtLocal: _kCas,
          updatedAtLocal: _kCas,
        ),
      );

      final beh = sync.pushBloodPressureForTest();
      await pozadavekOdeslan.future;
      await db.bloodPressureDao.updateByLocalId(
        id,
        BloodPressureTableCompanion(
          systolic: const Value(150),
          diastolic: const Value(95),
          syncStatus: const Value('pending'),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      drzenaOdpoved.complete(
        odpoved('/api/v1/blood-pressure/', 201, <String, dynamic>{'id': 90}),
      );
      await beh;

      final po = (await db.bloodPressureDao.getPending())
          .where((r) => r.localId == id)
          .single;
      // Dnes: `synced` ⇒ řádek by v getPending() vůbec nebyl ⇒ SPADNE.
      expect(po.syncStatus, 'pending_update');
      expect(po.serverId, 90);
      expect(po.systolic, 150);
    });

    test('HbA1c: smazání během POSTu ⇒ zůstane deleted + serverId', () async {
      final id = await db.hba1cDao.insertReading(
        Hba1cTableCompanion.insert(
          userId: 1,
          measuredAt: _kCas,
          value: 6.8,
          idempotencyKey: 'hba1c-n5-1',
          syncStatus: const Value('pending'),
          createdAtLocal: _kCas,
          updatedAtLocal: _kCas,
        ),
      );

      final beh = sync.pushHba1cForTest();
      await pozadavekOdeslan.future;
      await db.hba1cDao.markDeleted(id);
      drzenaOdpoved.complete(
        odpoved('/api/v1/hba1c/', 201, <String, dynamic>{'id': 91}),
      );
      await beh;

      final po =
          (await db.hba1cDao.getPending()).where((r) => r.localId == id).single;
      // Dnes: `synced` ⇒ smazání ztraceno ⇒ SPADNE.
      expect(po.syncStatus, 'deleted');
      expect(po.serverId, 91);

      await sync.pushHba1cForTest();
      expect(delety, <String>['/api/v1/hba1c/91']);
    });

    test('váha: oprava během PATCHe ⇒ zůstane pending_update', () async {
      final id = await db.weightDao.insertReading(
        WeightTableCompanion.insert(
          serverId: const Value(92),
          userId: 1,
          measuredAt: _kCas,
          value: 80.0,
          idempotencyKey: 'w-n5-1',
          syncStatus: const Value('pending_update'),
          createdAtLocal: _kCas,
          updatedAtLocal: _kCas,
        ),
      );

      final beh = sync.pushWeightForTest();
      await pozadavekOdeslan.future;
      await db.weightDao.updateByLocalId(
        id,
        WeightTableCompanion(
          value: const Value(79.5),
          syncStatus: const Value('pending_update'),
          updatedAtLocal: Value(DateTime.now()),
        ),
      );
      drzenaOdpoved.complete(odpoved('/api/v1/weight/92', 200));
      await beh;

      final po =
          (await db.weightDao.getPending()).where((r) => r.localId == id).single;
      // Dnes: `synced` ⇒ 79,5 kg se neodešle ⇒ SPADNE.
      expect(po.syncStatus, 'pending_update');
      expect(po.value, 79.5);
    });

    test('regrese: tlak bez souběhu ⇒ synced', () async {
      await db.bloodPressureDao.insertReading(
        BloodPressureTableCompanion.insert(
          userId: 1,
          timestamp: _kCas,
          systolic: 120,
          diastolic: 80,
          pulse: const Value(70),
          idempotencyKey: 'bp-n5-2',
          syncStatus: const Value('pending'),
          createdAtLocal: _kCas,
          updatedAtLocal: _kCas,
        ),
      );
      drzenaOdpoved.complete(
        odpoved('/api/v1/blood-pressure/', 201, <String, dynamic>{'id': 93}),
      );

      await sync.pushBloodPressureForTest();

      expect(await db.bloodPressureDao.getPending(), isEmpty);
      expect(posty, hasLength(1));
    });
  });
}
