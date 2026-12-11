/// ════════════════════════════════════════════════════════════════════════
/// 🩸 RUN8 B11 (5. 11. 2026, majitel „udělej rovnou v run8“) — RUČNÍ
/// glykémie v Deníku: ÚPRAVA hodnoty a SMAZÁNÍ (s potvrzením).
///
/// CO SE HLÍDÁ
///   A. DAO: upravit / smazat jde JEN ruční záznam (⛔ CGM ze senzoru,
///      ⛔ kalibrace); úprava ⇒ `pending_update`, smazání ⇒ `isDeleted`
///      + `deleted` (fronta, i offline); smazaná hodnota zmizí z Deníku
///      i z fronty založení; potvrzení odeslání „compare-and-set“ (úprava
///      během letu zůstane čekat); `markSynced` z odeslání založení ⛔
///      nepřepíše čekající úpravu / smazání (souběh).
///   B. Čtení hodnoty z textu (čárka i tečka, 1 desetinné místo, 1–25).
///   C. Sync: PATCH / DELETE na `/glucose/readings/manual/{klíč}`;
///      404 ⇒ server záznam nezná ⇒ zpět na založení (POST s novou
///      hodnotou); 409 smazáno jinde ⇒ smazání přijmout (DK11 log);
///      DELETE 404 = hotovo.
///   D. Deník: ťuknutí na ruční glykémii ⇒ „Upravit hodnotu“ / „Smazat“;
///      smazání až po potvrzení v dialogu; úprava uloží novou hodnotu.
///
/// „Dnes spadne“: DAO metody `upravitRucni` / `smazatRucni`, funkce
/// `hodnotaRucniGlykemieZTextu`, `pushRucniGlykemieZmenyForTest` ani
/// nabídka v Deníku neexistují ⇒ soubor se nepřeloží.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:dio/dio.dart';
// 🪤 drift i flutter_test vyvážejí `isNull`/`isNotNull` — schovat driftovou.
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';

import '../helpers/mock_user_settings_service.dart';

class _MockDio extends Mock implements Dio {}

class _MockConnectivity extends Mock implements ConnectivityService {}

Future<void> _vloz(
  AppDatabase db,
  String uuid,
  double hodnota, {
  String zdroj = 'manual',
  String sync = 'synced',
  bool kalibrace = false,
  DateTime? kdy,
}) {
  final t = kdy ?? DateTime.now().subtract(const Duration(minutes: 30));
  return db.glucoseReadingDao.insertReading(
    GlucoseReadingsTableCompanion.insert(
      localUuid: uuid,
      userId: 1,
      value: hodnota,
      timestamp: t,
      source: zdroj,
      isCalibration: Value(kalibrace),
      syncStatus: Value(sync),
      createdAtLocal: t,
      updatedAtLocal: t,
    ),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ──────────────────────────────────────────────────────────────────────
  group('A — DAO', () {
    late AppDatabase db;
    late GlucoseReadingDao dao;
    setUp(() {
      db = AppDatabase.forTesting(NativeDatabase.memory());
      dao = db.glucoseReadingDao;
    });
    tearDown(() => db.close());

    test('b11_uprava_rucni_hodnoty_jde_do_fronty_2026_11_05', () async {
      await _vloz(db, 'r', 6.2);
      expect(await dao.upravitRucni(localUuid: 'r', hodnota: 7.4), isTrue);
      final r = await dao.findByLocalUuid('r');
      expect(r!.value, 7.4);
      expect(r.syncStatus, GlucoseReadingDao.stavCekaOprava);
      expect(r.isDeleted, isFalse);
    });

    test('b11_cgm_ani_kalibraci_upravit_ani_smazat_nejde_2026_11_05', () async {
      await _vloz(db, 'cgm', 9.9, zdroj: 'libre3');
      await _vloz(db, 'dex', 9.8, zdroj: 'dexcom_share');
      await _vloz(db, 'kal', 7.5, kalibrace: true);
      for (final k in ['cgm', 'dex', 'kal']) {
        expect(await dao.upravitRucni(localUuid: k, hodnota: 5.0), isFalse);
        expect(await dao.smazatRucni(k), isFalse);
        final r = await dao.findByLocalUuid(k);
        expect(r!.isDeleted, isFalse, reason: k);
        expect(r.syncStatus, 'synced', reason: k);
      }
    });

    test('b11_uprava_odmitnute_hodnoty_ji_posle_znovu_jako_novou_2026_11_05',
        () async {
      await _vloz(db, 'odm', 6.2, sync: GlucoseReadingDao.stavOdmitnuto);
      expect(await dao.upravitRucni(localUuid: 'odm', hodnota: 6.0), isTrue);
      expect((await dao.findByLocalUuid('odm'))!.syncStatus, 'pending');
    });

    test('b11_smazani_zmizi_z_deniku_a_ceka_na_odeslani_2026_11_05', () async {
      await _vloz(db, 'r', 6.2);
      await _vloz(db, 'nova', 5.0, sync: 'pending');
      expect(await dao.smazatRucni('r'), isTrue);
      expect(await dao.smazatRucni('nova'), isTrue);
      final r = await dao.findByLocalUuid('r');
      expect(r!.isDeleted, isTrue);
      expect(r.syncStatus, GlucoseReadingDao.stavCekaSmazani);
      final ted = DateTime.now();
      final denik = await dao.getManualByTimeRange(
        from: ted.subtract(const Duration(days: 1)),
        to: ted,
      );
      expect(denik, isEmpty, reason: 'smazaná ⛔ v Deníku');
      expect(await dao.getPending(), isEmpty,
          reason: 'smazaná neodeslaná se ⛔ založí na serveru',);
      expect(
        (await dao.getRucniCekajiciSmazani()).map((e) => e.localUuid).toSet(),
        {'r', 'nova'},
      );
    });

    test('b11_odeslani_zalozeni_neprepise_cekajici_upravu_2026_11_05',
        () async {
      // Souběh: POST založení v letu, mezitím úprava / smazání.
      await _vloz(db, 'u', 6.2, sync: 'pending');
      await _vloz(db, 's', 6.2, sync: 'pending');
      await dao.upravitRucni(localUuid: 'u', hodnota: 8.0);
      await dao.smazatRucni('s');
      await dao.markSynced(localUuid: 'u', serverId: 0);
      await dao.markSynced(localUuid: 's', serverId: 0);
      expect((await dao.findByLocalUuid('u'))!.syncStatus,
          GlucoseReadingDao.stavCekaOprava,);
      expect((await dao.findByLocalUuid('s'))!.syncStatus,
          GlucoseReadingDao.stavCekaSmazani,);
    });

    test('b11_potvrzeni_upravy_jen_kdyz_se_mezitim_nezmenila_2026_11_05',
        () async {
      await _vloz(db, 'r', 6.2);
      await dao.upravitRucni(localUuid: 'r', hodnota: 7.0);
      final odeslano = (await dao.findByLocalUuid('r'))!;
      await dao.upravitRucni(localUuid: 'r', hodnota: 7.5); // během letu
      expect(await dao.potvrditOdeslaniUpravy(odeslano), isFalse);
      expect((await dao.findByLocalUuid('r'))!.syncStatus,
          GlucoseReadingDao.stavCekaOprava,);
      final ted = (await dao.findByLocalUuid('r'))!;
      expect(await dao.potvrditOdeslaniUpravy(ted), isTrue);
      expect((await dao.findByLocalUuid('r'))!.syncStatus, 'synced');
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('B — hodnota z textu', () {
    test('b11_cteni_hodnoty_2026_11_05', () {
      expect(hodnotaRucniGlykemieZTextu('6,2'), 6.2);
      expect(hodnotaRucniGlykemieZTextu(' 6.2 '), 6.2);
      expect(hodnotaRucniGlykemieZTextu('6,24'), 6.2);
      expect(hodnotaRucniGlykemieZTextu('25'), 25.0);
      expect(hodnotaRucniGlykemieZTextu('1'), 1.0);
      expect(hodnotaRucniGlykemieZTextu('0,9'), isNull);
      expect(hodnotaRucniGlykemieZTextu('25,1'), isNull);
      expect(hodnotaRucniGlykemieZTextu(''), isNull);
      expect(hodnotaRucniGlykemieZTextu('abc'), isNull);
      expect(hodnotaRucniGlykemieZTextu('NaN'), isNull);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('C — sync', () {
    late AppDatabase db;
    late GlucoseReadingDao dao;
    late _MockDio dio;
    late SyncService sync;
    late List<String> volani;
    late Map<String, int> odpovedPatch;
    late Map<String, int> odpovedDelete;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      SharedPreferences.resetStatic();
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dao = GlucoseReadingDao(db);
      dio = _MockDio();
      volani = <String>[];
      odpovedPatch = <String, int>{};
      odpovedDelete = <String, int>{};
      final conn = _MockConnectivity();
      when(() => conn.isOnline).thenReturn(true);
      when(() => conn.onConnectivityChanged)
          .thenAnswer((_) => const Stream<bool>.empty());

      Future<Response<dynamic>> odpoved(String path, int kod) async {
        if (kod >= 400) {
          throw DioException(
            requestOptions: RequestOptions(path: path),
            response: Response<dynamic>(
              statusCode: kod,
              requestOptions: RequestOptions(path: path),
              data: <String, dynamic>{
                'detail': kod == 409 ? 'reading_deleted' : 'x',
              },
            ),
            type: DioExceptionType.badResponse,
          );
        }
        return Response<dynamic>(
          statusCode: kod,
          requestOptions: RequestOptions(path: path),
          data: <String, dynamic>{},
        );
      }

      when(() => dio.patch<dynamic>(any(),
              data: any(named: 'data'), options: any(named: 'options'),),)
          .thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        final data = inv.namedArguments[#data] as Map<String, dynamic>;
        volani.add('PATCH $path ${data['value']}');
        final klic = path.split('/').where((s) => s.isNotEmpty).last;
        return odpoved(path, odpovedPatch[klic] ?? 200);
      });
      when(() => dio.delete<dynamic>(any(), options: any(named: 'options')))
          .thenAnswer((inv) async {
        final path = inv.positionalArguments.first as String;
        volani.add('DELETE $path');
        final klic = path.split('/').where((s) => s.isNotEmpty).last;
        return odpoved(path, odpovedDelete[klic] ?? 204);
      });

      sync = SyncService(
        dio: dio,
        db: db,
        connectivity: conn,
        settings: createMockUserSettingsService(),
        glucoseDao: dao,
        insulinDao: InsulinDoseDao(db),
      );
    });

    tearDown(() async {
      sync.dispose();
      await db.close();
    });

    test('b11_uprava_a_smazani_odejdou_na_server_2026_11_05', () async {
      await _vloz(db, 'u1', 6.2);
      await _vloz(db, 's1', 5.1);
      await dao.upravitRucni(localUuid: 'u1', hodnota: 7.4);
      await dao.smazatRucni('s1');
      await sync.pushRucniGlykemieZmenyForTest();
      expect(volani, containsAll(<String>[
        'PATCH /api/v1/glucose/readings/manual/u1 7.4',
        'DELETE /api/v1/glucose/readings/manual/s1',
      ]),);
      expect((await dao.findByLocalUuid('u1'))!.syncStatus, 'synced');
      final s = (await dao.findByLocalUuid('s1'))!;
      expect(s.syncStatus, 'synced');
      expect(s.isDeleted, isTrue, reason: 'smazaná zůstává smazaná');
    });

    test('b11_server_zaznam_nezna_upravena_se_posle_jako_nova_2026_11_05',
        () async {
      await _vloz(db, 'u2', 6.2, sync: 'pending');
      await dao.upravitRucni(localUuid: 'u2', hodnota: 7.0);
      odpovedPatch['u2'] = 404;
      await sync.pushRucniGlykemieZmenyForTest();
      final r = (await dao.findByLocalUuid('u2'))!;
      expect(r.syncStatus, 'pending', reason: 'příště POST s 7,0');
      expect(r.value, 7.0);
    });

    test('b11_uprava_smazaneho_jinde_prijme_smazani_2026_11_05', () async {
      await _vloz(db, 'u3', 6.2);
      await dao.upravitRucni(localUuid: 'u3', hodnota: 7.0);
      odpovedPatch['u3'] = 409;
      await sync.pushRucniGlykemieZmenyForTest();
      final r = (await dao.findByLocalUuid('u3'))!;
      expect(r.isDeleted, isTrue);
      expect(r.syncStatus, 'synced');
    });

    test('b11_smazani_ktere_server_nezna_je_hotove_2026_11_05', () async {
      await _vloz(db, 's2', 6.2, sync: 'pending');
      await dao.smazatRucni('s2');
      odpovedDelete['s2'] = 404;
      await sync.pushRucniGlykemieZmenyForTest();
      expect((await dao.findByLocalUuid('s2'))!.syncStatus, 'synced');
    });

    test('b11_bez_spojeni_zustava_ve_fronte_2026_11_05', () async {
      await _vloz(db, 'u4', 6.2);
      await dao.upravitRucni(localUuid: 'u4', hodnota: 7.0);
      when(() => dio.patch<dynamic>(any(),
              data: any(named: 'data'), options: any(named: 'options'),),)
          .thenThrow(DioException(
        requestOptions: RequestOptions(path: '/x'),
        type: DioExceptionType.connectionError,
      ),);
      await sync.pushRucniGlykemieZmenyForTest();
      expect((await dao.findByLocalUuid('u4'))!.syncStatus,
          GlucoseReadingDao.stavCekaOprava,);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('D — Deník', () {
    late AppDatabase db;

    setUp(() async {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      final gi = GetIt.instance;
      await gi.reset();
      gi.registerSingleton<GlucoseReadingDao>(GlucoseReadingDao(db));
      await _vloz(db, 'r', 6.2);
    });

    tearDown(() async {
      await GetIt.instance.reset();
      await db.close();
    });

    Future<void> pumpni(WidgetTester tester) async {
      for (var i = 0; i < 10; i++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 5)),
        );
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    Future<GlucoseReadingRow> radek() async =>
        (await db.glucoseReadingDao.findByLocalUuid('r'))!;

    Future<void> otevri(WidgetTester tester, {VoidCallback? onZmena}) async {
      final r = await tester.runAsync(radek);
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: RucniGlykemieDlazdice(reading: r!, onZmeneno: onZmena),
          ),
        ),
      );
      await tester.pump();
    }

    testWidgets('b11_tuknuti_nabidne_upravu_a_smazani_2026_11_05',
        (tester) async {
      await otevri(tester);
      await tester.tap(find.text('6,2 mmol/L'));
      await pumpni(tester);
      expect(find.byKey(const ValueKey('rucni-glykemie-upravit')),
          findsOneWidget,);
      expect(find.byKey(const ValueKey('rucni-glykemie-smazat')),
          findsOneWidget,);
    });

    testWidgets('b11_smazani_jen_po_potvrzeni_2026_11_05', (tester) async {
      var zmeneno = 0;
      await otevri(tester, onZmena: () => zmeneno++);
      await tester.tap(find.text('6,2 mmol/L'));
      await pumpni(tester);
      await tester.tap(find.byKey(const ValueKey('rucni-glykemie-smazat')));
      await pumpni(tester);
      expect(find.byType(AlertDialog), findsOneWidget);
      // Zrušit ⇒ nic se nesmaže.
      await tester.tap(find.byKey(const ValueKey('rucni-glykemie-smazat-zpet')));
      await pumpni(tester);
      expect((await tester.runAsync(radek))!.isDeleted, isFalse);
      expect(zmeneno, 0);
      // Znovu a potvrdit ⇒ smazáno.
      await tester.tap(find.text('6,2 mmol/L'));
      await pumpni(tester);
      await tester.tap(find.byKey(const ValueKey('rucni-glykemie-smazat')));
      await pumpni(tester);
      await tester
          .tap(find.byKey(const ValueKey('rucni-glykemie-smazat-potvrdit')));
      await pumpni(tester);
      final r = (await tester.runAsync(radek))!;
      expect(r.isDeleted, isTrue);
      expect(r.syncStatus, GlucoseReadingDao.stavCekaSmazani);
      expect(zmeneno, 1);
    });

    testWidgets('b11_uprava_ulozi_novou_hodnotu_2026_11_05', (tester) async {
      var zmeneno = 0;
      await otevri(tester, onZmena: () => zmeneno++);
      await tester.tap(find.text('6,2 mmol/L'));
      await pumpni(tester);
      await tester.tap(find.byKey(const ValueKey('rucni-glykemie-upravit')));
      await pumpni(tester);
      await tester.enterText(
        find.byKey(const ValueKey('rucni-glykemie-hodnota')),
        '7,4',
      );
      await tester.tap(find.byKey(const ValueKey('rucni-glykemie-ulozit')));
      await pumpni(tester);
      final r = (await tester.runAsync(radek))!;
      expect(r.value, 7.4);
      expect(r.syncStatus, GlucoseReadingDao.stavCekaOprava);
      expect(zmeneno, 1);
    });

    testWidgets('b11_neplatna_hodnota_se_neulozi_a_rekne_proc_2026_11_05',
        (tester) async {
      await otevri(tester);
      await tester.tap(find.text('6,2 mmol/L'));
      await pumpni(tester);
      await tester.tap(find.byKey(const ValueKey('rucni-glykemie-upravit')));
      await pumpni(tester);
      await tester.enterText(
        find.byKey(const ValueKey('rucni-glykemie-hodnota')),
        '40',
      );
      await tester.tap(find.byKey(const ValueKey('rucni-glykemie-ulozit')));
      await pumpni(tester);
      expect(find.byKey(const ValueKey('rucni-glykemie-chyba')), findsOneWidget);
      expect((await tester.runAsync(radek))!.value, 6.2);
    });
  });
}
