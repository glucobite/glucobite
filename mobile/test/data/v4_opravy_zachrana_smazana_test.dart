/// ════════════════════════════════════════════════════════════════════════
/// V4-OPRAVY (revize V4, nález 3) — replay SMAZANÉHO záznamu léčby hypa.
///
/// ⭐ Modelová situace: hypo 3,2, v telefonu zapíšeš 15 g hroznového cukru.
/// POST projde, odpověď se ztratí. Mezitím záznam smažeš na webu. Telefon
/// pošle POST znovu se stejným klíčem ⇒ server vrátí PŮVODNÍ (smazaný)
/// záznam jako replay.
///
/// Dnes (V4-F1): řádek se přepne na `pending_update`, PATCH na smazaný
/// záznam dostane 404 ⇒ generický catch ⇒ řádek visí NAVŽDY, sync léčby je
/// trvale „částečný" a na serveru smazaný záznam je v telefonu dál vidět.
///
/// Po opravě: replay s `is_deleted: true` NEBO PATCH 404 s přesným textem
/// routeru ⇒ řádek se ukončí jako „smazaný na serveru" (stejně jako
/// tombstone z v2 feedu) a do historie notifikací se zapíše informace
/// (DK11 — nic nezmizí potichu). ⛔ 404 z proxy se nemaže.
///
///     cd mobile && flutter test test/data/v4_opravy_zachrana_smazana_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';

import '../helpers/mock_user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockConnectivity extends Mock implements ConnectivityService {}

class _FakeRequestOptions extends Fake implements RequestOptions {}

final DateTime _kCas = DateTime.utc(2026, 9, 26, 3, 10);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  setUpAll(() {
    registerFallbackValue(_FakeRequestOptions());
  });

  late AppDatabase db;
  late _MockDio dio;
  late SyncService sync;
  late int patche;

  Response<dynamic> odpoved(String path, int kod, [Object? data]) =>
      Response<dynamic>(
        statusCode: kod,
        requestOptions: RequestOptions(path: path),
        data: data,
      );

  DioException chyba404(String path, Object? data) => DioException(
        requestOptions: RequestOptions(path: path),
        response: odpoved(path, 404, data),
        type: DioExceptionType.badResponse,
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
    dio = _MockDio();
    patche = 0;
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
        note: const Value('noc'),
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

  void patchOdpovi(Object? Function() f) {
    // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
    // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
    when(() => dio.patch(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      patche++;
      final path = inv.positionalArguments.first as String;
      final r = f();
      if (r is DioException) throw r;
      return odpoved(path, 200, r);
    });
  }

  test(
      '⭐ replay SMAZANÉHO záznamu (is_deleted) ⇒ řádek ukončen, ⛔ žádný '
      'PATCH, informace v historii', () async {
    final ev = await vlozZachranu();
    when(() => dio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
      (_) async => odpoved('/api/v1/rescue/log', 200, <String, dynamic>{
        'id': 55,
        'idempotent_replay': true,
        'is_deleted': true,
      }),
    );
    patchOdpovi(
      () => chyba404(
        '/api/v1/rescue/55',
        <String, dynamic>{'error': 'Rescue event not found'},
      ),
    );

    await sync.pushRescueEventsForTest();
    // Dnes: řádek `pending_update` se serverId 55 ⇒ další sync PATCH ⇒ 404
    // ⇒ navždy. Po opravě: pryč (jako tombstone z feedu).
    expect(await db.rescueEventDao.findByLocalId(ev.localId), isNull);
    await sync.pushRescueEventsForTest(); // druhý sync: nic nevisí
    expect(patche, 0);
    expect(await db.rescueEventDao.getPending(), isEmpty);

    final historie = await NotificationCenter.load();
    expect(
      historie.where((h) => h.title.contains('smazán')),
      hasLength(1),
      reason: 'DK11: nic nezmizí potichu',
    );
  });

  test(
      '⭐ čekající úprava a PATCH 404 „Rescue event not found" ⇒ řádek '
      'ukončen (dřív visel navždy)', () async {
    final ev = await vlozZachranu(stav: 'pending_update', serverId: 56);
    patchOdpovi(
      () => chyba404(
        '/api/v1/rescue/56',
        <String, dynamic>{
          'error': 'Rescue event not found',
          'status_code': 404,
        },
      ),
    );

    await sync.pushRescueEventsForTest();
    // Dnes: generický catch ⇒ řádek zůstane `pending_update`.
    expect(await db.rescueEventDao.findByLocalId(ev.localId), isNull);
    await sync.pushRescueEventsForTest();
    expect(patche, 1, reason: 'podruhé už se nic neposílá');
  });

  test('⛔ 404 z proxy (bez textu routeru) se NEMAŽE — zkouší se dál',
      () async {
    final ev = await vlozZachranu(stav: 'pending_update', serverId: 57);
    patchOdpovi(() => chyba404('/api/v1/rescue/57', '<html>Not Found</html>'));

    await sync.pushRescueEventsForTest();
    final r = await db.rescueEventDao.findByLocalId(ev.localId);
    expect(r, isNotNull);
    expect(r!.syncStatus, 'pending_update');
  });

  test('regrese: běžný replay (nesmazaný) ⇒ pending_update jako dřív',
      () async {
    final ev = await vlozZachranu();
    when(() => dio.post(any(), data: any(named: 'data'), options: any(named: 'options'))).thenAnswer(
      (_) async => odpoved('/api/v1/rescue/log', 200, <String, dynamic>{
        'id': 58,
        'idempotent_replay': true,
        'is_deleted': false,
      }),
    );
    await sync.pushRescueEventsForTest();
    final r = (await db.rescueEventDao.findByLocalId(ev.localId))!;
    expect(r.serverId, 58);
    expect(r.syncStatus, 'pending_update');
  });

  test('rozpoznání „na serveru už není" jen podle přesné odpovědi routeru',
      () {
    expect(
      SyncService.jeZachranaNaServeruPryc(
        chyba404('/x', <String, dynamic>{'error': 'Rescue event not found'}),
      ),
      isTrue,
    );
    expect(
      SyncService.jeZachranaNaServeruPryc(
        chyba404('/x', <String, dynamic>{'detail': 'Rescue event not found'}),
      ),
      isTrue,
    );
    expect(
      SyncService.jeZachranaNaServeruPryc(
        chyba404('/x', <String, dynamic>{'error': 'Not Found'}),
      ),
      isFalse,
    );
    expect(SyncService.jeZachranaNaServeruPryc(chyba404('/x', null)), isFalse);
  });
}
