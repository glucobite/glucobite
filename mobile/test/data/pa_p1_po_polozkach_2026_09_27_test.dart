/// ════════════════════════════════════════════════════════════════════════
/// PA-P1 (27. 9. 2026) — glykémie a dávky inzulinu PO JEDNOTLIVÝCH POLOŽKÁCH
///
/// Rozhodnutí majitele:
///   * O48 ⚖️ (V2a-7): `POST /insulin/doses/` odmítá vadnou dávku po
///     položkách (`rejected_items`), ne 422 na celý request.
///   * O138 → B („dle doporučení"): totéž u glykémií (hodnota mimo rozsah,
///     čas z budoucnosti, rozbitá položka).
///
/// Kontrakt serveru (aditivní k V5-Z2): `rejected_items[]` =
/// `{index, reason, code, permanent}`. Mobil:
///   * `permanent == true` ⇒ položku přestane posílat dokola, ⛔ NEMAŽE ji
///     a ukáže ji v ikoně „vyžaduje pozornost" (DK11),
///   * `permanent == false` / starý server bez pole ⇒ zůstává ve frontě.
///
/// ⭐ Dnes (před PA-P1) by spadlo: trvale odmítnutá glykémie i dávka se
/// posílaly znovu při každém syncu a nikde se neukázaly.
///
///     cd mobile && flutter test test/data/pa_p1_po_polozkach_2026_09_27_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:dio/dio.dart';
// 🪤 drift i flutter_test vyvážejí `isNull`/`isNotNull` — schovat driftovou.
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/pending_sync_indicator.dart';

import '../helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late GlucoseReadingDao glukoza;
  late InsulinDoseDao davky;
  late MockDio dio;
  late SyncService sync;

  /// Fake server: idempotency_key → odmítnutí (bez `index`; ten se doplní
  /// podle pozice v odeslaném poli).
  late Map<String, Map<String, dynamic>> odmitnout;

  /// Klíče (idempotency_key) položek v každém POSTu, podle cesty.
  late Map<String, List<List<String>>> odeslano;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    glukoza = GlucoseReadingDao(db);
    davky = InsulinDoseDao(db);
    dio = MockDio();
    final connectivity = MockConnectivityService();
    when(() => connectivity.isOnline).thenReturn(true);
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());

    odmitnout = <String, Map<String, dynamic>>{};
    odeslano = <String, List<List<String>>>{};

    // NEW-MOB-01 (Q1 B, 28. 9. 2026): zápisy syncu nesou generaci účtu
    // v `options.extra` ⇒ stuby syncu párují i `options` (N5).
    when(() => dio.post(any(), data: any(named: 'data'), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      final body = inv.namedArguments[#data] as Map<String, dynamic>;
      final polozky = ((body['readings'] ?? body['doses']) as List<dynamic>)
          .cast<Map<String, dynamic>>();
      final klice = [
        for (final p in polozky) p['idempotency_key'] as String,
      ];
      odeslano.putIfAbsent(path, () => <List<String>>[]).add(klice);
      final rejected = <Map<String, dynamic>>[
        for (var i = 0; i < klice.length; i++)
          if (odmitnout[klice[i]] != null)
            <String, dynamic>{'index': i, ...odmitnout[klice[i]]!},
      ];
      return Response<dynamic>(
        statusCode: 201,
        requestOptions: RequestOptions(path: path),
        data: <String, dynamic>{
          'accepted_count': klice.length - rejected.length,
          'duplicate_count': 0,
          'rejected_items': rejected,
          if (path == ApiConstants.insulinDosesPath) 'mutation_ack_version': 1,
        },
      );
    });

    sync = SyncService(
      dio: dio,
      db: db,
      connectivity: connectivity,
      settings: createMockUserSettingsService(),
      glucoseDao: glukoza,
      insulinDao: davky,
    );
  });

  tearDown(() async {
    sync.dispose();
    await db.close();
  });

  Future<void> vlozGlykemii(String klic, double hodnota) async {
    final now = DateTime.now();
    await glukoza.insertReading(
      GlucoseReadingsTableCompanion.insert(
        localUuid: klic,
        userId: 1,
        value: hodnota,
        timestamp: now.subtract(const Duration(minutes: 5)),
        source: 'libre_api',
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  }

  Future<void> vlozDavku(String klic, double u) async {
    final now = DateTime.now();
    await davky.insertDose(
      InsulinDosesTableCompanion.insert(
        localUuid: 'uuid-$klic',
        userId: 1,
        amount: u,
        insulinType: 'rapid',
        insulinName: 'NovoRapid',
        timestamp: now.subtract(const Duration(minutes: 10)),
        source: 'manual',
        idempotencyKey: klic,
        syncStatus: const Value('pending'),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
  }

  Future<String?> stavGlykemie(String klic) async =>
      (await glukoza.findByLocalUuid(klic))?.syncStatus;

  // ═══════════════════════════════════════════════════════════════════
  group('A. Čtení rejected_items — nový i starý server', () {
    test('starý server (jen index + reason) ⇒ kod null, trvale false', () {
      final r = SyncService.parseRejectedItemsForTest(<String, dynamic>{
        'rejected_items': <dynamic>[
          <String, dynamic>{'index': 1, 'reason': 'x'},
          <String, dynamic>{'index': 'spatne'},
        ],
      });
      expect(r.keys, <int>[1]);
      expect(r[1]!.duvod, 'x');
      expect(r[1]!.kod, isNull);
      expect(r[1]!.trvale, isFalse);
    });

    test('nový server: code + permanent; trvale jen při výslovném true', () {
      final r = SyncService.parseRejectedItemsForTest(<String, dynamic>{
        'rejected_items': <dynamic>[
          <String, dynamic>{
            'index': 0,
            'reason': 'value: Input should be less than or equal to 40',
            'code': 'out_of_range',
            'permanent': true,
          },
          <String, dynamic>{
            'index': 2,
            'code': 'future_timestamp',
            'permanent': false,
          },
          <String, dynamic>{'index': 3, 'permanent': 'true'},
        ],
      });
      expect(r[0]!.kod, 'out_of_range');
      expect(r[0]!.trvale, isTrue);
      expect(r[2]!.duvod, '');
      expect(r[2]!.trvale, isFalse);
      expect(r[3]!.trvale, isFalse, reason: 'řetězec „true" není bool');
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('B. O138 B — glykémie', () {
    test(
        '⭐ 50 mmol/l trvale odmítnuta ⇒ neposílá se dokola, ⛔ nesmazaná, '
        'vidět v ⚠; přechodná (čas napřed) čeká; ostatní odeslány', () async {
      await vlozGlykemii('g1', 6.0);
      await vlozGlykemii('g2', 50.0);
      await vlozGlykemii('g3', 7.0);
      odmitnout['g2'] = <String, dynamic>{
        'reason': 'value: Input should be less than or equal to 40',
        'code': 'out_of_range',
        'permanent': true,
      };
      odmitnout['g3'] = <String, dynamic>{
        'reason': 'timestamp: glucose timestamp cannot be more than 15 '
            'minutes in the future',
        'code': 'future_timestamp',
        'permanent': false,
      };

      await sync.pushGlucoseReadingsForTest();

      expect(await stavGlykemie('g1'), 'synced');
      expect(await stavGlykemie('g2'), GlucoseReadingDao.stavOdmitnuto);
      expect(await stavGlykemie('g3'), 'pending');
      expect(await glukoza.watchPocetOdmitnutych().first, 1);

      // Další sync: trvale odmítnutá se už NEPOSÍLÁ, přechodná ano.
      odmitnout.remove('g3'); // hodiny „zestárly"
      await sync.pushGlucoseReadingsForTest();
      expect(
        odeslano[ApiConstants.glucoseReadingsPath]!.last,
        <String>['g3'],
      );
      expect(await stavGlykemie('g3'), 'synced');

      // ⛔ Nic nezmizelo potichu — řádek je dál v telefonu.
      final g2 = await glukoza.findByLocalUuid('g2');
      expect(g2, isNotNull);
      expect(g2!.isDeleted, isFalse);
      expect(g2.value, 50.0);
    });

    test('starý server (bez permanent) ⇒ odmítnutá zůstává pending (jako dřív)',
        () async {
      await vlozGlykemii('s1', 6.0);
      await vlozGlykemii('s2', 50.0);
      odmitnout['s2'] = <String, dynamic>{'reason': 'nevim'};

      await sync.pushGlucoseReadingsForTest();

      expect(await stavGlykemie('s1'), 'synced');
      expect(await stavGlykemie('s2'), 'pending');
      expect(await glukoza.watchPocetOdmitnutych().first, 0);
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('C. O48 — dávky inzulinu (vstup IOB)', () {
    test(
        '⭐ vadná dávka (500 U) trvale odmítnuta ⇒ platné dávky potvrzeny, '
        'vadná zůstává v telefonu, neposílá se dokola a je vidět', () async {
      await vlozDavku('d1', 4.0);
      await vlozDavku('d2', 500.0);
      await vlozDavku('d3', 2.0);
      odmitnout['d2'] = <String, dynamic>{
        'reason': 'amount: Input should be less than or equal to 300',
        'code': 'out_of_range',
        'permanent': true,
      };

      final outcome = await sync.pushInsulinDosesOutcomeForTest();

      expect((await davky.findByIdempotencyKey('d1'))!.syncStatus, 'synced');
      expect((await davky.findByIdempotencyKey('d3'))!.syncStatus, 'synced');
      final d2 = (await davky.findByIdempotencyKey('d2'))!;
      expect(d2.syncStatus, InsulinDoseDao.stavOdmitnuto);
      expect(d2.isDeleted, isFalse, reason: '⛔ nic se nemaže potichu');
      expect(d2.amount, 500.0);
      expect(await davky.watchPocetNeodeslatelnych().first, 1);
      expect(
        outcome.failedDomains,
        contains('insulin'),
        reason: 'trvale odmítnutá dávka ⇒ sync není „vše OK"',
      );

      await sync.pushInsulinDosesForTest();
      expect(
        odeslano[ApiConstants.insulinDosesPath]!.length,
        1,
        reason: 'nic dalšího k odeslání — d2 se neposílá dokola',
      );
    });

    test('přechodně odmítnutá dávka (čas pár minut napřed) ⇒ čeká ve frontě',
        () async {
      await vlozDavku('p1', 3.0);
      odmitnout['p1'] = <String, dynamic>{
        'reason': 'timestamp: dose timestamp cannot be more than 2 minutes '
            'in the future',
        'code': 'future_timestamp',
        'permanent': false,
      };

      await sync.pushInsulinDosesForTest();
      expect((await davky.findByIdempotencyKey('p1'))!.syncStatus, 'pending');
      expect(await davky.watchPocetNeodeslatelnych().first, 0);

      odmitnout.clear();
      await sync.pushInsulinDosesForTest();
      expect((await davky.findByIdempotencyKey('p1'))!.syncStatus, 'synced');
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('D. Ikona „vyžaduje pozornost"', () {
    test('odmítnuté glykémie a dávky se počítají a vysvětlí', () {
      final p = SyncPozornost.z(
        const <SyncQueueRow>[],
        glykemie: 2,
        davky: 1,
      );
      expect(p.celkem, 3);
      // PA-P3a (l10n): texty z ARB, kontrola v češtině jako dřív.
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(p.popis(cs), contains('Glykémie: 2'));
      expect(p.popis(cs), contains('Dávky inzulinu: 1'));
      expect(p.odkazNaHistorii, isTrue);

      final jenGlykemie =
          SyncPozornost.z(const <SyncQueueRow>[], glykemie: 1);
      expect(jenGlykemie.celkem, 1);
      expect(jenGlykemie.odkazNaHistorii, isFalse);
      expect(SyncPozornost.z(const <SyncQueueRow>[]).celkem, 0);
    });

    test('ikona je napojená na počty z DAO', () {
      final s = File('lib/presentation/widgets/pending_sync_indicator.dart')
          .readAsStringSync();
      // U15 / B6 B (19. 10. 2026): glykémie jako klíče kvůli „Beru na
      // vědomí" (počet = nepotvrzené klíče).
      expect(s, contains('glucoseReadingDao.watchKliceOdmitnutych()'));
      expect(s, contains('insulinDoseDao.watchPocetNeodeslatelnych()'));
    });
  });
}
