/// ════════════════════════════════════════════════════════════════════════
/// 💉 PROSTŘIK-AUTO (29. 9. 2026) — automatické rozpoznání prostřiku pera
///
/// 🗣️ Majitel 29. 9. 2026 (první zpětná vazba testera): *„chci aby aplikace
/// mela nastaveni u kazdeho pera -> ze v pripade dvou davek v rozmezi 5
/// minut, kdy prvni davka je mensi nebo rovna 2 U -> tak je počítána jako
/// prostrik pera automaticky"*. Rozhodnutí z dialogu: ⛔ výchozí VYPNUTO,
/// nastavitelné u pera (≤ 2 U, do 5 min), po označení hláška s „Vrátit"
/// a v historii „prostřik (automaticky)".
///
/// ⭐ Modelová situace (tester, NovoPen Echo Plus, Fiasp/NovoRapid): před
/// dávkou prostřik 2 U v 12:59:00, dávka 1,5 U v 12:59:40. Sken NFC načte
/// oba záznamy jako dávky ⇒ IOB počítá 3,5 U místo 1,5 U.
///
/// PROČ BY TO NA DNEŠNÍM (pre-opravném) KÓDU SPADLO
///   * `pen_auto_prime_service.dart`, `pen_auto_prime_settings.dart`,
///     `InsulinDoseDao.setIsPrimeByPenRule`, `PenAutoPrimeSection`,
///     `textProstrikuDavky` ani nové texty ARB dnes neexistují ⇒ soubor se
///     nezkompiluje.
///   * Věcně: po skenu zůstane prostřik 2 U `isPrime == false` ⇒ lokální IOB
///     (a po syncu i serverové) ho počítá jako dávku (testy B1, C1).
///
///     cd mobile && flutter test test/presentation/utils/prostrik_auto_2026_09_29_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';

import 'package:dio/dio.dart';
// 🪤 drift koliduje s flutter_test (`isNull`/`isNotNull`) i s material
// (`Column`, `Table`) ⇒ z driftu jen to, co test potřebuje.
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart' show InsulinDose;
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/pen_auto_prime_service.dart';
import 'package:mobile/core/services/pen_auto_prime_settings.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/pen_auto_prime_section.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart'
    show textProstrikuDavky;
import 'package:mobile/presentation/utils/pen_scan_helper.dart';
import 'package:mobile/utils/iob_calculator.dart';

import '../../helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class MockFlutterSecureStorage extends Mock implements FlutterSecureStorage {}

class FakeRequestOptions extends Fake implements RequestOptions {}

const _kanal = MethodChannel('com.glucobite/novopen');
const _peroA = 'FAKE-PEN-AAAA';
const _peroB = 'FAKE-PEN-BBBB';

final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

DateTime _t(int h, int m, int s) => DateTime.utc(2026, 9, 29, h, m, s);

/// Zapnuté pravidlo s výchozími hodnotami (≤ 2 U, do 5 min).
const _zapnuto = PenAutoPrimeSettings(enabled: true);

/// Paměť pera jako JSON z `NovoPenPlugin.kt` (nvplib = od nejnovější).
String _pametPera(String serial, List<(DateTime, double)> davky) {
  final serazene = [...davky]..sort((a, b) => b.$1.compareTo(a.$1));
  return jsonEncode(<String, dynamic>{
    'model': 'NovoPen Echo Plus',
    'serial': serial,
    'start_time': 0,
    'doses': [
      for (final d in serazene)
        <String, dynamic>{
          'timestamp_ms': d.$1.millisecondsSinceEpoch,
          'units': d.$2,
          'pen_serial': serial,
          'raw_dose_time': 0,
          'raw_start_time': 0,
        },
    ],
  });
}

TestDefaultBinaryMessenger get _messenger =>
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

PenPrimeCandidate _k(
  int id,
  DateTime ts,
  double u, {
  bool isNew = true,
  bool isPrime = false,
}) =>
    PenPrimeCandidate(
      localId: id,
      localUuid: 'uuid-$id',
      timestamp: ts,
      amount: u,
      isPrime: isPrime,
      isNew: isNew,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
  });

  // ══════════════════════════════════════════════════════════════════════
  group('A — pravidlo (bez DB)', () {
    test('vypnuto (výchozí stav pera) ⇒ nic se neoznačí', () {
      expect(PenAutoPrimeSettings.off.enabled, isFalse);
      final ids = findAutoPrimeIds(
        doses: [_k(1, _t(12, 59, 0), 2), _k(2, _t(12, 59, 40), 1.5)],
        settings: PenAutoPrimeSettings.off,
      );
      expect(ids, isEmpty);
    });

    test('⭐ zapnuto: 2 U + 1,5 U po 40 s ⇒ první je prostřik', () {
      final ids = findAutoPrimeIds(
        doses: [_k(1, _t(12, 59, 0), 2), _k(2, _t(12, 59, 40), 1.5)],
        settings: _zapnuto,
      );
      expect(ids, {1});
    });

    test('2,5 U (nad stropem 2 U) ⇒ ne', () {
      final ids = findAutoPrimeIds(
        doses: [_k(1, _t(12, 59, 0), 2.5), _k(2, _t(12, 59, 40), 4)],
        settings: _zapnuto,
      );
      expect(ids, isEmpty);
    });

    test('další dávka po 6 min ⇒ ne; přesně po 5 min ⇒ ano', () {
      expect(
        findAutoPrimeIds(
          doses: [_k(1, _t(12, 0, 0), 2), _k(2, _t(12, 6, 0), 4)],
          settings: _zapnuto,
        ),
        isEmpty,
      );
      expect(
        findAutoPrimeIds(
          doses: [_k(1, _t(12, 0, 0), 2), _k(2, _t(12, 5, 0), 4)],
          settings: _zapnuto,
        ),
        {1},
      );
    });

    test('⛔ poslední záznam, za kterým nic nenásleduje ⇒ ne', () {
      expect(
        findAutoPrimeIds(doses: [_k(1, _t(12, 0, 0), 2)], settings: _zapnuto),
        isEmpty,
      );
      // I druhý (malý) záznam dvojice zůstává dávkou.
      expect(
        findAutoPrimeIds(
          doses: [_k(1, _t(12, 0, 0), 2), _k(2, _t(12, 0, 40), 1)],
          settings: _zapnuto,
        ),
        {1},
      );
    });

    test('prostřik, prostřik (bublina), dávka ⇒ oba první', () {
      final ids = findAutoPrimeIds(
        doses: [
          _k(1, _t(12, 0, 0), 2),
          _k(2, _t(12, 0, 30), 2),
          _k(3, _t(12, 1, 10), 6),
        ],
        settings: _zapnuto,
      );
      expect(ids, {1, 2});
    });

    test('stará dvojice (oba z dřívějších skenů) ani vrácená dávka ⇒ ne', () {
      expect(
        findAutoPrimeIds(
          doses: [
            _k(1, _t(12, 0, 0), 2, isNew: false),
            _k(2, _t(12, 0, 40), 4, isNew: false),
          ],
          settings: _zapnuto,
        ),
        isEmpty,
        reason: 'zapnutí pravidla nesmí přeznačit starou historii',
      );
      expect(
        findAutoPrimeIds(
          doses: [_k(1, _t(12, 0, 0), 2), _k(2, _t(12, 0, 40), 4)],
          settings: _zapnuto,
          revertedUuids: {'uuid-1'},
        ),
        isEmpty,
        reason: '„Vrátit" = už nikdy znovu neoznačit',
      );
    });

    test('„čekající": starý malý záznam + NOVÁ dávka do okna ⇒ ano', () {
      final ids = findAutoPrimeIds(
        doses: [
          _k(1, _t(12, 0, 0), 2, isNew: false),
          _k(2, _t(12, 0, 40), 4),
        ],
        settings: _zapnuto,
      );
      expect(ids, {1});
    });

    test('vlastní nastavení 1 U / 3 min', () {
      const s = PenAutoPrimeSettings(
        enabled: true,
        maxPrimeU: 1,
        windowMinutes: 3,
      );
      expect(
        findAutoPrimeIds(
          doses: [_k(1, _t(12, 0, 0), 1.5), _k(2, _t(12, 0, 40), 4)],
          settings: s,
        ),
        isEmpty,
      );
      expect(
        findAutoPrimeIds(
          doses: [_k(1, _t(12, 0, 0), 1), _k(2, _t(12, 2, 0), 4)],
          settings: s,
        ),
        {1},
      );
      expect(
        findAutoPrimeIds(
          doses: [_k(1, _t(12, 0, 0), 1), _k(2, _t(12, 4, 0), 4)],
          settings: s,
        ),
        isEmpty,
      );
    });

    test('meze nastavení: 0,5–4 U po 0,5, 1–10 min; JSON tolerantní', () {
      expect(PenAutoPrimeSettings.clampMaxPrimeU(0.1), 0.5);
      expect(PenAutoPrimeSettings.clampMaxPrimeU(9), 4.0);
      expect(PenAutoPrimeSettings.clampMaxPrimeU(1.3), 1.5);
      expect(PenAutoPrimeSettings.clampWindowMinutes(0), 1);
      expect(PenAutoPrimeSettings.clampWindowMinutes(60), 10);
      expect(
        PenAutoPrimeSettings.fromJson(const <String, dynamic>{}),
        PenAutoPrimeSettings.off,
      );
      const s = PenAutoPrimeSettings(
        enabled: true,
        maxPrimeU: 1.5,
        windowMinutes: 3,
      );
      expect(PenAutoPrimeSettings.fromJson(s.toJson()), s);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('B — sken pera → import → pravidlo (in-memory Drift)', () {
    late AppDatabase db;
    late InsulinDoseDao dao;
    late String odpovedPera;
    late Map<String, PenAutoPrimeSettings> nastaveni;
    late Map<String, String> znacky;
    late MockUserSettingsService settings;

    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dao = db.insulinDoseDao;
      odpovedPera = _pametPera(_peroA, const []);
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        if (call.method == 'startNovoPenScan') return odpovedPera;
        return null;
      });
      nastaveni = <String, PenAutoPrimeSettings>{};
      znacky = <String, String>{};
      settings = createMockUserSettingsService();
      when(() => settings.getPenAutoPrimeSettings(any())).thenAnswer(
        (inv) async =>
            nastaveni[inv.positionalArguments.first as String] ??
            PenAutoPrimeSettings.off,
      );
      when(() => settings.getPenAutoPrimeMarks())
          .thenAnswer((_) async => Map<String, String>.of(znacky));
      when(() => settings.setPenAutoPrimeMark(any(), any())).thenAnswer((inv) async {
        final uuid = inv.positionalArguments[0] as String;
        final stav = inv.positionalArguments[1] as String?;
        if (stav == null) {
          znacky.remove(uuid);
        } else {
          znacky[uuid] = stav;
        }
      });
    });

    tearDown(() async {
      _messenger.setMockMethodCallHandler(_kanal, null);
      await db.close();
    });

    /// Celá cesta jako `_PenScanSheetState._startScan`: nativní JSON →
    /// driver → import (dedup) → pravidlo prostřiku.
    Future<({PenScanImportResult import_, List<AutoPrimeMarked> auto})>
        naskenuj(String serial, List<(DateTime, double)> pamet) async {
      odpovedPera = _pametPera(serial, pamet);
      final davky = await NovoPen6NfcDriver().readDoses();
      final imported = await importPenScanDoses(
        dao: dao,
        doses: davky,
        userId: 1,
      );
      final auto = await applyAutoPrimeAfterScan(
        dao: dao,
        settings: settings,
        inserted: imported.inserted,
      );
      return (import_: imported, auto: auto);
    }

    Future<List<InsulinDoseRow>> radky() async {
      final r = await dao.getByTimeRange(
        from: DateTime.utc(2026, 9, 28),
        to: DateTime.utc(2026, 9, 30),
      );
      return r..sort((a, b) => a.timestamp.compareTo(b.timestamp));
    }

    Future<void> vlozRucniDavku(DateTime ts, double u) async {
      await dao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'rucni-${ts.millisecondsSinceEpoch}',
          userId: 1,
          amount: u,
          insulinType: 'rapid',
          insulinName: 'NovoRapid',
          timestamp: ts,
          source: 'manual',
          idempotencyKey: 'rucni-${ts.millisecondsSinceEpoch}',
          syncStatus: const Value('pending'),
          createdAtLocal: ts,
          updatedAtLocal: ts,
        ),
      );
    }

    final po10min = _t(13, 9, 40);

    test('⭐ tester: 2 U + 1,5 U, pero ZAPNUTO ⇒ prostřik mimo IOB', () async {
      nastaveni[_peroA] = _zapnuto;
      final r = await naskenuj(_peroA, [(_t(12, 59, 0), 2), (_t(12, 59, 40), 1.5)]);

      final rows = await radky();
      expect(rows, hasLength(2), reason: 'nic nezmizí (DK11)');
      expect(rows[0].amount, 2.0);
      expect(rows[0].isPrime, isTrue,
          reason: 'dnes: prostřik zůstane dávkou ⇒ IOB 3,5 U místo 1,5 U',);
      expect(rows[0].syncStatus, 'pending',
          reason: 'nová dávka odejde rovnou s is_prime (ne jako oprava)',);
      expect(rows[1].isPrime, isFalse);

      expect(r.auto, hasLength(1));
      expect(r.auto.single.localUuid, rows[0].localUuid);
      expect(r.auto.single.fromEarlierScan, isFalse);
      expect(znacky[rows[0].localUuid], PenAutoPrimeMark.auto);

      // IOB = jen dávka 1,5 U.
      expect(
        IobCalculator.calculateIob(rows, now: po10min),
        IobCalculator.calculateIob([rows[1]], now: po10min),
      );
      expect(
        IobCalculator.calculateIob(rows, now: po10min),
        lessThan(
          IobCalculator.calculateIob(
            [rows[0].copyWith(isPrime: false), rows[1]],
            now: po10min,
          ),
        ),
      );

      // Historie: „prostřik (automaticky)".
      expect(
        textProstrikuDavky(dose: rows[0], znackyProstriku: znacky, l10n: _cs),
        'prostřik (automaticky)',
      );
      expect(
        textProstrikuDavky(dose: rows[1], znackyProstriku: znacky, l10n: _cs),
        isNull,
      );
    });

    test('vypnuto (výchozí) ⇒ nic se neoznačí — chování jako dřív', () async {
      final r = await naskenuj(_peroA, [(_t(12, 59, 0), 2), (_t(12, 59, 40), 1.5)]);
      expect(r.auto, isEmpty);
      expect((await radky()).where((d) => d.isPrime), isEmpty);
      expect(znacky, isEmpty);
    });

    test('jiné pero ⇒ ne (ani jako prostřik, ani jako následující dávka)',
        () async {
      nastaveni[_peroA] = _zapnuto;
      nastaveni[_peroB] = _zapnuto;
      await naskenuj(_peroA, [(_t(12, 0, 0), 2)]);
      final r = await naskenuj(_peroB, [(_t(12, 0, 40), 4)]);
      expect(r.auto, isEmpty);
      expect((await radky()).where((d) => d.isPrime), isEmpty);
    });

    test('ruční dávka ⇒ ne (neoznačí se, ani nepočítá jako následující)',
        () async {
      nastaveni[_peroA] = _zapnuto;
      await vlozRucniDavku(_t(11, 0, 0), 2);
      await naskenuj(_peroA, [(_t(11, 0, 40), 4)]);
      await vlozRucniDavku(_t(12, 0, 30), 4);
      final r = await naskenuj(_peroA, [(_t(11, 0, 40), 4), (_t(12, 0, 0), 2)]);
      expect(r.auto, isEmpty);
      expect((await radky()).where((d) => d.isPrime), isEmpty);
    });

    test(
        '⭐ „čekající": prostřik byl posledním záznamem skenu 1, dávka až ve '
        'skenu 2 ⇒ označí se při skenu 2 (odeslaný řádek jako oprava)',
        () async {
      nastaveni[_peroA] = _zapnuto;
      final r1 = await naskenuj(_peroA, [(_t(12, 0, 0), 2)]);
      expect(r1.auto, isEmpty, reason: '⛔ zatím nic nenásleduje');
      var rows = await radky();
      expect(rows.single.isPrime, isFalse);
      // Mezitím odešel na server.
      await dao.markSynced(localUuid: rows.single.localUuid, serverId: 77);

      // Sken 2: paměť obsahuje oba (jitter +1 s u starého záznamu).
      final r2 = await naskenuj(_peroA, [(_t(12, 0, 1), 2), (_t(12, 0, 40), 4)]);
      expect(r2.import_.newCount, 1);
      expect(r2.auto, hasLength(1));
      expect(r2.auto.single.fromEarlierScan, isTrue);
      rows = await radky();
      expect(rows[0].isPrime, isTrue);
      expect(rows[0].syncStatus, InsulinDoseDao.stavCekaOprava);
      expect(rows[1].isPrime, isFalse);
    });

    test('⭐ „Vrátit" ⇒ dávka zpět v IOB; ani další sken ji znovu neoznačí',
        () async {
      nastaveni[_peroA] = _zapnuto;
      final r = await naskenuj(_peroA, [(_t(12, 59, 0), 2), (_t(12, 59, 40), 1.5)]);
      final ok = await undoAutoPrime(
        dao: dao,
        settings: settings,
        mark: r.auto.single,
      );
      expect(ok, isTrue);
      var rows = await radky();
      expect(rows[0].isPrime, isFalse);
      expect(
        IobCalculator.calculateIob(rows, now: po10min),
        greaterThan(IobCalculator.calculateIob([rows[1]], now: po10min)),
        reason: 'vrácená dávka se znovu počítá do IOB',
      );
      expect(znacky[rows[0].localUuid], PenAutoPrimeMark.reverted);

      // Re-sken téže paměti + nová pozdější dávka (mimo okno 1,5 U — jinak
      // by podle pravidla majitele „malá dávka + další do 5 min" označila
      // i 1,5 U; viz riziko v PROSTRIK-AUTO.md).
      final r2 = await naskenuj(_peroA, [
        (_t(12, 59, 1), 2),
        (_t(12, 59, 41), 1.5),
        (_t(13, 30, 0), 3),
      ]);
      expect(r2.auto, isEmpty, reason: 'uživatel řekl „není to prostřik"');
      rows = await radky();
      expect(rows.where((d) => d.isPrime), isEmpty);
    });

    test('M09 zůstává: dva stejné do minuty ⇒ hláška i pravidlo', () async {
      nastaveni[_peroA] = _zapnuto;
      final r = await naskenuj(_peroA, [(_t(7, 15, 3), 2), (_t(7, 15, 40), 2)]);
      expect(r.import_.newCount, 2);
      expect(r.import_.showPrimeHint, isTrue, reason: 'detekce M09 beze změny');
      expect(r.auto, hasLength(1));
      final rows = await radky();
      expect(rows[0].isPrime, isTrue);
      expect(rows[1].isPrime, isFalse);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('C — sync posílá is_prime', () {
    late AppDatabase db;
    late InsulinDoseDao dao;
    late MockDio mockDio;
    late SyncService sync;
    late Map<String, Map<String, dynamic>> server;
    late List<Map<String, dynamic>> posty;
    late MockUserSettingsService settings;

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

      // Fake server podle kontraktu V2a-A1 (`backend/services/insulin_service.py`):
      // nová dávka se uloží i s is_prime; u existující se is_prime přepíše vždy.
      when(
        () => mockDio.post(
          any(),
          data: any(named: 'data'),
          options: any(named: 'options'),
        ),
      ).thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        final body = inv.namedArguments[#data] as Map<String, dynamic>;
        posty.add(body);
        final doses =
            (body['doses'] as List<dynamic>).cast<Map<String, dynamic>>();
        var accepted = 0;
        var duplicates = 0;
        for (final d in doses) {
          final klic = d['idempotency_key'] as String;
          final ulozena = server[klic];
          if (ulozena == null) {
            server[klic] = <String, dynamic>{...d};
            accepted++;
            continue;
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
            'rejected_items': const <dynamic>[],
            'mutation_ack_version': 1,
          },
        );
      });
      when(
        () => mockDio.delete(any(), options: any(named: 'options')),
      ).thenAnswer(
        (inv) async => Response<dynamic>(
          statusCode: 204,
          requestOptions:
              RequestOptions(path: inv.positionalArguments.first as String),
        ),
      );

      settings = createMockUserSettingsService();
      when(() => settings.getPenAutoPrimeSettings(any()))
          .thenAnswer((_) async => _zapnuto);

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

    Future<void> vlozZPera(String klic, DateTime ts, double u) async {
      await dao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'uuid-$klic',
          userId: 1,
          amount: u,
          insulinType: 'rapid',
          insulinName: 'NovoRapid',
          timestamp: ts,
          source: 'novopen6',
          penSerial: const Value(_peroA),
          idempotencyKey: klic,
          syncStatus: const Value('pending'),
          createdAtLocal: ts,
          updatedAtLocal: ts,
        ),
      );
    }

    InsulinDose davka(String klic, DateTime ts, double u) => InsulinDose(
          amount: u,
          insulinType: 'rapid',
          insulinName: 'NovoRapid',
          timestamp: ts,
          source: 'novopen6',
          penSerial: _peroA,
          idempotencyKey: klic,
        );

    Map<String, dynamic> odeslano(int post, String klic) =>
        (posty[post]['doses'] as List<dynamic>)
            .cast<Map<String, dynamic>>()
            .singleWhere((d) => d['idempotency_key'] == klic);

    test('⭐ nová dávka označená pravidlem ⇒ první push nese is_prime=true',
        () async {
      await vlozZPera('prostrik', _t(12, 59, 0), 2);
      await vlozZPera('davka', _t(12, 59, 40), 1.5);
      final auto = await applyAutoPrimeAfterScan(
        dao: dao,
        settings: settings,
        inserted: [
          davka('prostrik', _t(12, 59, 0), 2),
          davka('davka', _t(12, 59, 40), 1.5),
        ],
      );
      expect(auto, hasLength(1));

      await sync.pushInsulinDosesForTest();
      final p = odeslano(0, 'prostrik');
      expect(p['is_prime'], isTrue,
          reason: 'dnes: is_prime=false ⇒ server počítá prostřik do IOB',);
      expect(p['update_existing'], isFalse);
      expect(odeslano(0, 'davka')['is_prime'], isFalse);
      expect(server['prostrik']!['is_prime'], isTrue);
      expect((await dao.findByIdempotencyKey('prostrik'))!.syncStatus, 'synced');
    });

    test('odeslaný záznam z dřívějška ⇒ oprava is_prime; „Vrátit" ⇒ false',
        () async {
      await vlozZPera('prostrik', _t(12, 0, 0), 2);
      await sync.pushInsulinDosesForTest(); // sken 1 odešel
      expect(server['prostrik']!['is_prime'], isFalse);

      await vlozZPera('davka', _t(12, 0, 40), 4);
      final auto = await applyAutoPrimeAfterScan(
        dao: dao,
        settings: settings,
        inserted: [davka('davka', _t(12, 0, 40), 4)],
      );
      expect(auto.single.fromEarlierScan, isTrue);

      await sync.pushInsulinDosesForTest();
      final oprava = odeslano(1, 'prostrik');
      expect(oprava['is_prime'], isTrue);
      expect(oprava['update_existing'], isTrue);
      expect(server['prostrik']!['is_prime'], isTrue);

      await undoAutoPrime(dao: dao, settings: settings, mark: auto.single);
      await sync.pushInsulinDosesForTest();
      expect(odeslano(2, 'prostrik')['is_prime'], isFalse);
      expect(server['prostrik']!['is_prime'], isFalse,
          reason: '„Vrátit" ⇒ server dávku zase počítá do IOB',);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('D — uložení nastavení per pero (secure storage)', () {
    late Map<String, String> trezor;
    late UserSettingsService service;

    setUp(() {
      trezor = <String, String>{};
      final storage = MockFlutterSecureStorage();
      when(() => storage.read(key: any(named: 'key')))
          .thenAnswer((inv) async => trezor[inv.namedArguments[#key] as String]);
      when(
        () => storage.write(
          key: any(named: 'key'),
          value: any(named: 'value'),
        ),
      ).thenAnswer((inv) async {
        final k = inv.namedArguments[#key] as String;
        final v = inv.namedArguments[#value] as String?;
        if (v == null) {
          trezor.remove(k);
        } else {
          trezor[k] = v;
        }
      });
      when(() => storage.delete(key: any(named: 'key'))).thenAnswer((inv) async {
        trezor.remove(inv.namedArguments[#key]);
      });
      service = UserSettingsService(storage: storage);
    });

    test('⛔ výchozí = vypnuto; uloží se jen pro dané pero', () async {
      expect(await service.getPenAutoPrimeSettings(_peroA), PenAutoPrimeSettings.off);
      await service.setPenAutoPrimeSettings(_peroA, _zapnuto);
      expect(await service.getPenAutoPrimeSettings(_peroA), _zapnuto);
      expect(await service.getPenAutoPrimeSettings(_peroB), PenAutoPrimeSettings.off);
      expect(trezor.containsKey('pen_configs'), isFalse,
          reason: 'PenConfig (záloha na server) se nemění',);
    });

    test('smazání pera zapomene i nastavení prostřiku', () async {
      await service.setPenConfigs(const [
        PenConfig(penId: _peroA, name: 'Fiasp', insulinType: 'rapid'),
      ]);
      await service.setPenAutoPrimeSettings(_peroA, _zapnuto);
      await service.removePenConfig(_peroA);
      expect(await service.getPenAutoPrimeSettings(_peroA), PenAutoPrimeSettings.off);
    });

    test('poškozený záznam ⇒ vypnuto (bezpečný směr)', () async {
      trezor['pen_auto_prime'] = '{nesmysl';
      expect(await service.getPenAutoPrimeSettings(_peroA), PenAutoPrimeSettings.off);
    });

    test('značky dávek: nejvýš 500, nejstarší pryč', () async {
      for (var i = 0; i < PenAutoPrimeMark.maxEntries + 3; i++) {
        await service.setPenAutoPrimeMark('u$i', PenAutoPrimeMark.auto);
      }
      final z = await service.getPenAutoPrimeMarks();
      expect(z, hasLength(PenAutoPrimeMark.maxEntries));
      expect(z.containsKey('u0'), isFalse);
      expect(z['u${PenAutoPrimeMark.maxEntries + 2}'], PenAutoPrimeMark.auto);
      await service.setPenAutoPrimeMark('u502', null);
      expect((await service.getPenAutoPrimeMarks()).containsKey('u502'), isFalse);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('E — UI: přepínač u pera a hláška s „Vrátit"', () {
    Widget app(Widget child) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: SingleChildScrollView(child: child)),
        );

    testWidgets('sekce pera: vypnuto ⇒ zapnout ⇒ 2 U / 5 min, +/−',
        (tester) async {
      var hodnota = PenAutoPrimeSettings.off;
      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) => app(
            PenAutoPrimeSection(
              value: hodnota,
              onChanged: (v) => setState(() => hodnota = v),
            ),
          ),
        ),
      );
      expect(find.text('Automaticky rozpoznat prostřik'), findsOneWidget);
      expect(find.byKey(const Key('pen_auto_prime_max_value')), findsNothing);

      await tester.tap(find.byKey(const Key('pen_auto_prime_switch')));
      await tester.pumpAndSettle();
      expect(hodnota.enabled, isTrue);
      expect(find.text('2 U'), findsOneWidget);
      expect(find.text('5 min'), findsOneWidget);

      await tester.tap(find.byKey(const Key('pen_auto_prime_max_plus')));
      await tester.pumpAndSettle();
      expect(hodnota.maxPrimeU, 2.5);
      expect(find.text('2,5 U'), findsOneWidget);

      await tester.tap(find.byKey(const Key('pen_auto_prime_window_minus')));
      await tester.pumpAndSettle();
      expect(hodnota.windowMinutes, 4);
      expect(find.text('4 min'), findsOneWidget);
    });

    testWidgets('sekce pera: na mezi 4 U je + zakázané', (tester) async {
      await tester.pumpWidget(
        app(
          PenAutoPrimeSection(
            value: const PenAutoPrimeSettings(enabled: true, maxPrimeU: 4),
            onChanged: (_) {},
          ),
        ),
      );
      final plus = tester.widget<IconButton>(
        find.byKey(const Key('pen_auto_prime_max_plus')),
      );
      expect(plus.onPressed, isNull);
    });

    testWidgets('hláška po skenu: text + tlačítko „Vrátit"', (tester) async {
      await tester.pumpWidget(app(const SizedBox.shrink()));
      final messenger = tester.state<ScaffoldMessengerState>(
        find.byType(ScaffoldMessenger),
      );
      showAutoPrimeSnackBar(
        messenger: messenger,
        l10n: _cs,
        languageCode: 'cs',
        marks: [
          AutoPrimeMarked(
            localId: 1,
            localUuid: 'uuid-1',
            idempotencyKey: 'k1',
            amount: 2,
            timestamp: DateTime(2026, 9, 29, 12, 59),
            penSerial: _peroA,
            fromEarlierScan: false,
          ),
        ],
      );
      await tester.pump();
      expect(
        find.text('První záznam (2 U, 12:59) označen jako prostřik.'),
        findsOneWidget,
      );
      expect(find.text('Vrátit'), findsOneWidget);
      // Úklid: bez toho by po testu visel časovač SnackBaru.
      messenger.removeCurrentSnackBar();
      await tester.pumpAndSettle();
    });

    test('formát množství: 2 / 1,5 (cs) / 1.5 (en)', () {
      expect(formatAutoPrimeUnits(2, 'cs'), '2');
      expect(formatAutoPrimeUnits(1.5, 'cs'), '1,5');
      expect(formatAutoPrimeUnits(1.5, 'sk'), '1,5');
      expect(formatAutoPrimeUnits(1.5, 'en'), '1.5');
    });
  });
}
