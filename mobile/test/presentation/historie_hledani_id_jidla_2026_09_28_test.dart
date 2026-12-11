/// ════════════════════════════════════════════════════════════════════════
/// N5 / NEW-MOB-05 (audit 2026-09-27, rozhodnutí majitele 28. 9. — Q5 A) —
/// hledání v historii ⛔ nesmí zaměnit katalogové jídlo.
///
/// ⭐ Modelová situace: v katalogu máš „Pizza" (lokální id 7, na serveru 99).
/// Hledáním v historii dovezeš starý záznam (> 180 dní) jídla, které má na
/// serveru id 7 („Guláš") a v telefonu v katalogu není.
///
/// Dnes: uloží se `meal_id = 7` (serverové číslo jako lokální PK) ⇒ záznam
/// „patří" Pizze: druhá (pizza) dávka pro jiné jídlo, cizí výskyty i fotka.
/// Po opravě: stejný převod jako sync — jídlo v katalogu ⇒ jeho lokální PK,
/// jinak záporná značka (-7), kterou sync po stažení katalogu srovná.
///
///     cd mobile && flutter test test/presentation/historie_hledani_id_jidla_2026_09_28_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/presentation/pages/record_history/record_history_cubit.dart';

import '../helpers/mock_sync_service.dart';

class _MockApiClient extends Mock implements ApiClient {}

/// HTTP na oko: vrátí výsledky hledání.
class _Hledani implements HttpClientAdapter {
  _Hledani(this.vysledky);

  final List<Object> vysledky;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    return ResponseBody.fromString(
      jsonEncode(vysledky),
      200,
      headers: <String, List<String>>{
        Headers.contentTypeHeader: <String>['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;

  setUp(() async {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    // Katalog: „Pizza" má LOKÁLNÍ id 7 a SERVEROVÉ id 99.
    final ted = DateTime.utc(2026, 9, 28);
    await db.mealDao.insertMeal(
      MealsTableCompanion.insert(
        id: const Value(7),
        serverId: const Value(99),
        name: 'Pizza',
        createdAtLocal: ted,
        updatedAtLocal: ted,
      ),
    );
  });

  tearDown(() async {
    await db.close();
  });

  RecordHistoryCubit cubitS(List<Object> vysledky, {bool sKatalogem = true}) {
    final api = _MockApiClient();
    when(() => api.dio).thenReturn(
      Dio(BaseOptions(baseUrl: 'https://test.local'))
        ..httpClientAdapter = _Hledani(vysledky),
    );
    return RecordHistoryCubit(
      insulinDao: db.insulinDoseDao,
      mealEventDao: db.mealEventDao,
      rescueDao: db.rescueEventDao,
      bpDao: db.bloodPressureDao,
      hba1cDao: db.hba1cDao,
      weightDao: db.weightDao,
      syncService: createMockSyncService(),
      apiClient: api,
      mealDao: sKatalogem ? db.mealDao : null,
    );
  }

  Map<String, dynamic> zaznam(int id, {Object? mealId, String jmeno = 'X'}) =>
      <String, dynamic>{
        'id': id,
        'meal_id': mealId,
        'meal_name_snapshot': jmeno,
        'portion_value': 1.0,
        'portion_unit': 'ks',
        'timestamp': '2025-12-24T18:00:00',
      };

  // Cubit volá `loadData()` sám (konstruktor) bez await ⇒ nechat doběhnout.
  Future<void> ustal() =>
      Future<void>.delayed(const Duration(milliseconds: 50));

  Future<int?> ulozeneMealId(RecordHistoryCubit cubit, int serverId) async {
    await ustal();
    await cubit.searchServerForTest('gulas');
    final radek = await db.mealEventDao.findByServerId(serverId);
    await ustal();
    await cubit.close();
    return radek?.mealId;
  }

  test(
      '⭐ jídlo MIMO katalog (server 7) ⇒ záporná značka -7, ⛔ ne lokální '
      'Pizza 7', () async {
    final cubit = cubitS(<Object>[zaznam(5001, mealId: 7, jmeno: 'Guláš')]);
    // Dnes: 7 (= lokální PK Pizzy) ⇒ SPADNE.
    expect(await ulozeneMealId(cubit, 5001), -7);
  });

  test('⭐ jídlo V katalogu (server 99) ⇒ jeho lokální PK 7', () async {
    final cubit = cubitS(<Object>[zaznam(5002, mealId: 99, jmeno: 'Pizza')]);
    // Dnes: 99 (lokální PK neexistujícího jídla) ⇒ SPADNE.
    expect(await ulozeneMealId(cubit, 5002), 7);
  });

  test('regrese: bez meal_id ⇒ 0 (jídlo bez katalogu)', () async {
    final cubit = cubitS(<Object>[zaznam(5003)]);
    expect(await ulozeneMealId(cubit, 5003), 0);
  });

  test('⛔ bez katalogu v cubitu ⇒ značka, nikdy kladné serverové číslo',
      () async {
    final cubit = cubitS(
      <Object>[zaznam(5004, mealId: 99)],
      sKatalogem: false,
    );
    expect(await ulozeneMealId(cubit, 5004), -99);
  });
}
