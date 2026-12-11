/// ════════════════════════════════════════════════════════════════════════
/// ⭐ Vlna „Tvůj server" (27. 10. 2026) — neodeslané záznamy: EXPORT (c1),
/// IMPORT (c2), KARANTÉNA „odeslat až na nový server" (c3), Drift v15,
/// smazání účtu s karanténou (O-3 d). Runbook §3.7, KONTROLA-RUNBOOK-VLNA-
/// OPRAVA (O-2, O-6).
///
/// Rozhodnutí majitele 26. 10. 2026 (doslova): *„export, jinak zahodit ->
/// ale musime pak umoznit i import -> to je doufam jasny ne? a teoreticky by
/// tam mohla byt i volba odeslat az na novy server"*; O-3 *„Ano, všechny
/// (a–d) (Doporučeno)"*.
///
/// „DNES SPADNE → PO OPRAVĚ PROJDE" (stav e3a717d7, M1–M4):
///   * export / import / karanténa neexistovaly (soubor se nepřeloží —
///     `neodeslane_prenos.dart` chybí);
///   * Drift `schemaVersion` = 14 ⇒ tabulka karantény není;
///   * jediná cesta ven bylo „zahodit" — export do `<temp>/exports` by
///     úklid po hodině smazal (0 kopií, O-2).
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/neodeslane_prenos.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/json_file_picker.dart';
import 'package:mobile/presentation/widgets/neodeslane_prenos_dialogy.dart';

const _serverA = 'https://a.glucobite.example';
const _serverB = 'https://b.glucobite.example';

/// Falešné „Uložit jako": vrátí, co by bylo zpětně přečteno z disku.
class _FalesneUlozeni implements UlozeniSouboruJson {
  _FalesneUlozeni(this.zpet);

  /// `bajty` → co se „přečte zpět" (`null` = zrušeno).
  final Uint8List? Function(Uint8List bajty) zpet;
  final List<Uint8List> ulozene = <Uint8List>[];

  @override
  Future<VybranySoubor?> ulozit({
    required String nazev,
    required Uint8List bajty,
  }) async {
    ulozene.add(bajty);
    final z = zpet(bajty);
    return z == null ? null : VybranySoubor(nazev: nazev, bajty: z);
  }
}

Widget _app(Widget domov) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: domov),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  final ted = DateTime.now().toUtc();
  final pred2h = ted.subtract(const Duration(hours: 2));
  final pred8h = ted.subtract(const Duration(hours: 8));

  Future<int> pocet(String tabulka, {String? kde}) async =>
      (await db
              .customSelect(
                'SELECT COUNT(*) AS c FROM $tabulka'
                '${kde == null ? '' : ' WHERE $kde'}',
              )
              .getSingle())
          .data['c'] as int;

  /// Po jednom neodeslaném záznamu od každého ze 7 druhů (+ 1 odeslaný).
  Future<void> naplnVsechnyDruhy(AppDatabase d, {int userId = 1}) async {
    await d.into(d.glucoseReadingsTable).insert(
          GlucoseReadingsTableCompanion.insert(
            localUuid: 'gl-1',
            userId: userId,
            value: 5.4,
            timestamp: pred2h,
            source: 'libre3',
            createdAtLocal: pred2h,
            updatedAtLocal: pred2h,
          ),
        );
    await d.into(d.glucoseReadingsTable).insert(
          GlucoseReadingsTableCompanion.insert(
            localUuid: 'gl-odeslana',
            userId: userId,
            serverId: const Value(77),
            value: 6.1,
            timestamp: pred8h,
            source: 'libre3',
            syncStatus: const Value('synced'),
            createdAtLocal: pred8h,
            updatedAtLocal: pred8h,
          ),
        );
    await d.into(d.insulinDosesTable).insert(
          InsulinDosesTableCompanion.insert(
            localUuid: 'dv-1',
            userId: userId,
            amount: 4.5,
            insulinType: 'rapid',
            insulinName: 'Fiasp',
            timestamp: pred2h,
            source: 'manual',
            idempotencyKey: 'dv-klic-1',
            mealEventId: const Value(901),
            createdAtLocal: pred2h,
            updatedAtLocal: pred2h,
          ),
        );
    await d.into(d.mealEventsTable).insert(
          MealEventsTableCompanion.insert(
            localUuid: 'je-1',
            userId: userId,
            mealId: 0,
            mealNameSnapshot: 'Oběd',
            portionValue: 1.5,
            portionUnit: 'porce',
            eventTime: pred2h,
            nutritionCarbsG: const Value(60.0),
            createdAtLocal: pred2h,
            updatedAtLocal: pred2h,
          ),
        );
    await d.syncQueueDao.enqueue(
      entityType: 'meal_event',
      entityLocalUuid: 'je-1',
      operation: 'create',
    );
    await d.into(d.rescueEventsTable).insert(
          RescueEventsTableCompanion.insert(
            userId: userId,
            timestamp: pred2h,
            carbsGrams: const Value(15.0),
            unitType: const Value('kostky'),
            amount: const Value(3.0),
            syncStatus: const Value('pending'),
            createdAtLocal: pred2h,
            updatedAtLocal: pred2h,
          ),
        );
    await d.into(d.bloodPressureTable).insert(
          BloodPressureTableCompanion.insert(
            userId: userId,
            timestamp: pred2h,
            systolic: 125,
            diastolic: 80,
            idempotencyKey: 'tl-1',
            createdAtLocal: pred2h,
            updatedAtLocal: pred2h,
          ),
        );
    await d.into(d.hba1cTable).insert(
          Hba1cTableCompanion.insert(
            userId: userId,
            measuredAt: pred2h,
            value: 48,
            idempotencyKey: 'hb-1',
            createdAtLocal: pred2h,
            updatedAtLocal: pred2h,
          ),
        );
    await d.into(d.weightTable).insert(
          WeightTableCompanion.insert(
            userId: userId,
            measuredAt: pred2h,
            value: 72.5,
            idempotencyKey: 'va-1',
            createdAtLocal: pred2h,
            updatedAtLocal: pred2h,
          ),
        );
  }

  Future<void> davka(
    String klic, {
    required DateTime kdy,
    double u = 4,
    String stav = 'pending',
  }) async {
    await db.into(db.insulinDosesTable).insert(
          InsulinDosesTableCompanion.insert(
            localUuid: 'uuid-$klic',
            userId: 1,
            amount: u,
            insulinType: 'rapid',
            insulinName: 'Fiasp',
            timestamp: kdy,
            source: 'manual',
            idempotencyKey: klic,
            syncStatus: Value(stav),
            createdAtLocal: kdy,
            updatedAtLocal: kdy,
          ),
        );
  }

  setUp(() async {
    SharedPreferences.setMockInitialValues(<String, Object>{
      AccountScope.prefKeyActiveAccountUserId: 1,
      ServerConfigKlice.activeAccountServer: _serverA,
    });
    ServerConfig.nastavProTest(_serverA);
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });

  tearDown(() async {
    ServerConfig.nastavProTest(null);
    await db.close();
  });

  const zdrojA = ZdrojNeodeslanych(server: _serverA, userId: 1);

  // ═════════════════════════════════════════════════════════════════════
  group('O-6 — Drift v14 ⇒ v15 (karanténa = samostatná tabulka)', () {
    test('drift_migrace_v14_v15_karantena_bez_ztraty_dat_2026_10_27',
        () async {
      final tmp = await Directory.systemTemp.createTemp('gb_v15');
      addTearDown(() => tmp.delete(recursive: true));
      final soubor = File('${tmp.path}/app.db');

      // DB „ve tvaru v14": aktuální schéma s daty, bez tabulky karantény.
      final seed = AppDatabase.forTesting(NativeDatabase(soubor));
      await naplnVsechnyDruhy(seed);
      Future<Map<String, int>> pocty(AppDatabase d) async => {
            for (final t in [
              'glucose_readings',
              'insulin_doses',
              'meal_events',
              'rescue_events',
              'blood_pressure_readings',
              'hba1c_readings',
              'weight_readings',
              'sync_queue',
            ])
              t: (await d
                      .customSelect('SELECT COUNT(*) AS c FROM $t')
                      .getSingle())
                  .data['c'] as int,
          };
      final predMigraci = await pocty(seed);
      final stavyPred = (await seed
              .customSelect(
                'SELECT local_uuid, sync_status FROM insulin_doses',
              )
              .get())
          .map((r) => '${r.data['local_uuid']}=${r.data['sync_status']}')
          .toList();
      await seed.customStatement('DROP TABLE $kTabulkaKaranteny');
      await seed.customStatement('PRAGMA user_version = 14');
      await seed.close();

      final novy = AppDatabase.forTesting(NativeDatabase(soubor));
      addTearDown(novy.close);
      final uv = await novy.customSelect('PRAGMA user_version').getSingle();
      expect(uv.data.values.single, 15);
      expect(novy.schemaVersion, 15);
      // ⭐ Živé tabulky beze změny (počty i stavy synchronizace).
      expect(await pocty(novy), predMigraci);
      final stavyPo = (await novy
              .customSelect(
                'SELECT local_uuid, sync_status FROM insulin_doses',
              )
              .get())
          .map((r) => '${r.data['local_uuid']}=${r.data['sync_status']}')
          .toList();
      expect(stavyPo, stavyPred);
      // Karanténa existuje a je prázdná.
      expect(
        (await novy
                .customSelect('SELECT COUNT(*) AS c FROM $kTabulkaKaranteny')
                .getSingle())
            .data['c'],
        0,
      );
    });

    test('čerstvá DB má karanténu hned (onCreate)', () async {
      expect(await pocet(kTabulkaKaranteny), 0);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('§3.7 c1 — export (trvalá kopie, limit 1 MiB)', () {
    test('sběr: 7 druhů přenositelných, fotky a úpravy jen počtem (O-3 c)',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        PocetNeodeslanych.prefFotkyJidel: jsonEncode({'je-1': '/f.jpg'}),
      });
      await naplnVsechnyDruhy(db);
      // Neodeslaná ÚPRAVA dávky, kterou starý server už zná ⇒ nepřenáší se.
      await davka('dv-uprava', kdy: pred2h, stav: 'pending_update');
      await db.customStatement(
        'UPDATE insulin_doses SET server_id = 5 WHERE idempotency_key = '
        "'dv-uprava'",
      );
      final s = await seberNeodeslane(db);
      expect(s.zaznamy.map((z) => z.druh).toSet(), kDruhyNeodeslanych.toSet());
      expect(s.zaznamy.length, 7);
      expect(s.nepreneseno.fotky, 1);
      expect(s.nepreneseno.upravy, 1);
      expect(
        s.nepreneseno.operace,
        0,
        reason: 'fronta „založit jídlo" přenášeného jídla se nepočítá',
      );
    });

    test('export_neodeslanych_overi_pocet_a_uvolni_zmenu_2026_10_27 — '
        'soubor nese verzi formátu, otisk zdroje a klíče', () async {
      await naplnVsechnyDruhy(db);
      final s = await seberNeodeslane(db);
      final soubory = sestavExport(zaznamy: s.zaznamy, zdroj: zdrojA);
      expect(soubory, hasLength(1));
      final j = jsonDecode(utf8.decode(soubory.single)) as Map;
      expect(j['format'], kFormatNeodeslanych);
      expect(j['verze'], kVerzeFormatuNeodeslanych);
      expect(j['zdroj']['server_otisk'], otiskOriginu(_serverA));
      expect(j['zdroj']['ucet_otisk'], otiskOriginu('$_serverA|1'));
      final b = parsujBalik(soubory.single);
      expect(b.zaznamy.map((z) => z.klic), containsAll(['dv-klic-1', 'gl-1']));
      expect(
        overTrvalouKopii(ulozeno: soubory.single, zpetne: soubory.single),
        isTrue,
      );
    });

    test('export_uvolni_zmenu_az_po_overeni_trvale_kopie_2026_10_27 — '
        'bez zpětného čtení / jiný obsah ⇒ NEověřeno', () async {
      await naplnVsechnyDruhy(db);
      final s = await seberNeodeslane(db);
      final soubor = sestavExport(zaznamy: s.zaznamy, zdroj: zdrojA).single;
      // Zrušené sdílení / soubor jen v mezipaměti ⇒ žádná kopie z disku.
      expect(overTrvalouKopii(ulozeno: soubor, zpetne: null), isFalse);
      // Uložilo se něco jiného (useknutý zápis).
      expect(
        overTrvalouKopii(
          ulozeno: soubor,
          zpetne: Uint8List.fromList(soubor.sublist(0, soubor.length ~/ 2)),
        ),
        isFalse,
      );
      // Jiný export (jiné id) ⇒ ne.
      final jiny = sestavExport(zaznamy: s.zaznamy, zdroj: zdrojA).single;
      expect(overTrvalouKopii(ulozeno: soubor, zpetne: jiny), isFalse);
    });

    test('export_nad_limit_rozdeli_nebo_odmitne_2026_10_27', () {
      final zaznamy = [
        for (var i = 0; i < 60; i++)
          NeodeslanyZaznam(
            druh: 'glykemie',
            klic: 'gl-$i',
            cas: pred2h.add(Duration(minutes: i)),
            data: <String, Object?>{
              'local_uuid': 'gl-$i',
              'value': 5.0,
              'timestamp': pred2h.add(Duration(minutes: i)).toIso8601String(),
              'source': 'libre3',
              'poznamka': 'x' * 100,
            },
          ),
      ];
      const limit = 3000;
      final casti = sestavExport(
        zaznamy: zaznamy,
        zdroj: zdrojA,
        limitBajtu: limit,
        exportId: 'abc',
      );
      expect(casti.length, greaterThan(1), reason: 'rozdělí na víc souborů');
      final klice = <String>[];
      for (var i = 0; i < casti.length; i++) {
        expect(casti[i].length, lessThanOrEqualTo(limit));
        final b = parsujBalik(casti[i]);
        expect(b.cast, i + 1);
        expect(b.casti, casti.length);
        klice.addAll(b.zaznamy.map((z) => z.klic));
      }
      expect(klice, [for (final z in zaznamy) z.klic], reason: 'nic nechybí');

      // Jeden záznam sám nad limit ⇒ odmítnout (⛔ nepoužitelný soubor).
      expect(
        () => sestavExport(
          zaznamy: [
            NeodeslanyZaznam(
              druh: 'jidla',
              klic: 'velke',
              cas: pred2h,
              data: <String, Object?>{'note': 'x' * 5000},
            ),
          ],
          zdroj: zdrojA,
          limitBajtu: limit,
        ),
        throwsA(isA<ExportNadLimit>()),
      );
      // Soubor nad 1 MiB se ani nepřečte.
      expect(
        () => parsujBalik(Uint8List(kLimitSouboruNeodeslanych + 1)),
        throwsA(isA<ChybaBaliku>()),
      );
    });

    testWidgets('dialog: „Uvolnit" se objeví JEN po ověřené trvalé kopii',
        (tester) async {
      final soubor = sestavExport(
        zaznamy: [
          NeodeslanyZaznam(
            druh: 'davky',
            klic: 'k1',
            cas: pred2h,
            data: const <String, Object?>{'amount': 2.0},
          ),
        ],
        zdroj: zdrojA,
      );
      var uvolneno = 0;
      Future<void> otevri(_FalesneUlozeni ulozeni) async {
        // Čistý strom — dialog z předchozího případu nesmí zůstat otevřený.
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pumpWidget(
          _app(
            Builder(
              builder: (context) => TextButton(
                onPressed: () => showDialog<bool>(
                  context: context,
                  builder: (_) => ExportNeodeslanychDialog(
              ulozeni: ulozeni,
              priprav: () async => PripravaExportu(
                soubory: soubor,
                prenositelne: const PocetNeodeslanych(
                  podleDruhu: {'davky': 1},
                  fronta: {},
                  fotky: 0,
                  telemetrie: 0,
                ),
                nepreneseno: const NeprenesitelneNeodeslane(fotky: 3),
              ),
              uvolnit: (_) async {
                uvolneno++;
                return true;
              },
                  ),
                ),
                child: const Text('export'),
              ),
            ),
          ),
        );
        await tester.tap(find.text('export'));
        await tester.pump();
        await tester.pump();
      }

      // 1) Uložení zrušeno ⇒ nic se neuvolní.
      await otevri(_FalesneUlozeni((_) => null));
      expect(find.byKey(const ValueKey('export-fotky')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('export-ulozit')));
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const ValueKey('export-uvolnit')), findsNothing);
      expect(uvolneno, 0);

      // 2) Zpětně přečteno něco jiného ⇒ neověřeno, nic se neuvolní.
      await otevri(
        _FalesneUlozeni((b) => Uint8List.fromList(utf8.encode('{}'))),
      );
      await tester.tap(find.byKey(const ValueKey('export-ulozit')));
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const ValueKey('export-uvolnit')), findsNothing);
      expect(uvolneno, 0);

      // 3) Ověřená kopie ⇒ „Uvolnit" ⇒ teprve teď.
      await otevri(_FalesneUlozeni((b) => b));
      await tester.tap(find.byKey(const ValueKey('export-ulozit')));
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const ValueKey('export-uvolnit')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('export-uvolnit')));
      await tester.pump();
      expect(uvolneno, 1);
    });

    test('uvolnění po exportu: mezitím přibylo ⇒ ⛔ smazat (stejnyPocet)',
        () async {
      await naplnVsechnyDruhy(db);
      final pred = await db.pocetNeodeslanych();
      await davka('nova', kdy: ted);
      final po = await db.pocetNeodeslanych();
      expect(stejnyPocet(pred, pred), isTrue);
      expect(stejnyPocet(pred, po), isFalse);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('§3.7 c2 — import (náhled, duplicity, idempotence)', () {
    test('import_neodeslanych_nahled_potvrzeni_bez_zdvojeni_2026_10_27 — '
        'tentýž soubor 2× ⇒ každý záznam jednou', () async {
      await naplnVsechnyDruhy(db);
      final s = await seberNeodeslane(db);
      final soubor = sestavExport(zaznamy: s.zaznamy, zdroj: zdrojA).single;
      await db.wipeAllHealthData();

      // Nový server B, účet 2 (jiný zdroj ⇒ náhled chce MOJE).
      final b = parsujBalik(soubor);
      final n1 = await pripravNahledImportu(
        db,
        zaznamy: b.zaznamy,
        zdroj: b.zdroj,
        aktualniServer: _serverB,
        aktualniUcet: 2,
      );
      expect(n1.nove, 7);
      expect(n1.ciziZdroj, isTrue);
      final v1 = await provedImport(
        db,
        nahled: n1,
        userId: 2,
        aktualniServer: _serverB,
      );
      expect(v1.vlozeno, 7);
      // Vše jako NEODESLANÉ aktuálního účtu, s původním klíčem.
      expect(
        await pocet(
          'insulin_doses',
          kde: "idempotency_key = 'dv-klic-1' "
              "AND sync_status = 'pending' AND user_id = 2",
        ),
        1,
      );
      expect(await pocet('rescue_events', kde: "sync_status = 'pending'"), 1);
      expect(await pocet('sync_queue', kde: "entity_type = 'meal_event'"), 1);
      // Vazba na serverový záznam jídla STARÉHO serveru se nepřenáší.
      expect(
        await pocet('insulin_doses', kde: 'meal_event_id IS NOT NULL'),
        0,
      );
      // ⛔ Množství / výživa beze změny.
      expect(
        await pocet(
          'meal_events',
          kde: 'nutrition_carbs_g = 60.0 AND portion_value = 1.5',
        ),
        1,
      );
      expect(await pocet('insulin_doses', kde: 'amount = 4.5'), 1);

      // Podruhé ⇒ nic nového.
      final n2 = await pripravNahledImportu(
        db,
        zaznamy: b.zaznamy,
        zdroj: b.zdroj,
        aktualniServer: _serverB,
        aktualniUcet: 2,
      );
      expect(n2.nove, 0);
      expect(n2.existujici, 7);
      final v2 = await provedImport(
        db,
        nahled: n2,
        userId: 2,
        aktualniServer: _serverB,
      );
      expect(v2.vlozeno, 0);
      for (final t in PocetNeodeslanych.tabulkyDruhu.values) {
        expect(await pocet(t), 1, reason: '$t bez zdvojení');
      }
    });

    test('import_duplicit_oznaci_moznou_duplicitu_2026_10_27 — dávka 4 U '
        'zadaná ručně o 2 min později s jiným klíčem', () async {
      final kdy = DateTime.utc(2026, 10, 27, 12);
      await davka('rucne-na-B', kdy: kdy.add(const Duration(minutes: 2)));
      final z = NeodeslanyZaznam(
        druh: 'davky',
        klic: 'z-A',
        cas: kdy,
        data: <String, Object?>{
          'local_uuid': 'uuid-z-A',
          'idempotency_key': 'z-A',
          'amount': 4.0,
          'insulin_type': 'rapid',
          'insulin_name': 'Fiasp',
          'timestamp': kdy.toIso8601String(),
          'source': 'manual',
        },
      );
      final n = await pripravNahledImportu(
        db,
        zaznamy: [z],
        zdroj: zdrojA,
        aktualniServer: _serverA,
        aktualniUcet: 1,
        ted: kdy.add(const Duration(hours: 1)),
      );
      expect(n.duplicity, 1);
      expect(n.ciziZdroj, isFalse, reason: 'stejný server i účet');
      final vynechano =
          await provedImport(db, nahled: n, userId: 1, aktualniServer: _serverA);
      expect(vynechano.vlozeno, 0);
      expect(await pocet('insulin_doses'), 1);
      final vlozeno = await provedImport(
        db,
        nahled: n,
        userId: 1,
        aktualniServer: _serverA,
        vynechatDuplicity: false,
      );
      expect(vlozeno.vlozeno, 1);
      expect(await pocet('insulin_doses'), 2);
    });

    test('import z budoucnosti / mimo rozsah ⇒ neplatný, ⛔ do DB', () async {
      final n = await pripravNahledImportu(
        db,
        zaznamy: [
          NeodeslanyZaznam(
            druh: 'glykemie',
            klic: 'budouci',
            cas: ted.add(const Duration(hours: 3)),
            data: const <String, Object?>{
              'local_uuid': 'budouci',
              'value': 5.0,
              'source': 'libre3',
            },
          ),
          NeodeslanyZaznam(
            druh: 'davky',
            klic: 'obri',
            cas: pred2h,
            data: const <String, Object?>{
              'amount': 500.0,
              'insulin_type': 'rapid',
              'insulin_name': 'Fiasp',
              'source': 'manual',
            },
          ),
        ],
        zdroj: zdrojA,
        aktualniServer: _serverA,
        aktualniUcet: 1,
      );
      expect(n.neplatne, 2);
      final v =
          await provedImport(db, nahled: n, userId: 1, aktualniServer: _serverA);
      expect(v.vlozeno, 0);
      expect(v.vyrizeneKlice, isEmpty, reason: 'neplatné nejsou vyřízené');
      expect(await pocet('glucose_readings'), 0);
    });

    test('poškozený / cizí soubor ⇒ ChybaBaliku (⛔ pád, ⛔ zápis)', () {
      Uint8List b(String s) => Uint8List.fromList(utf8.encode(s));
      expect(() => parsujBalik(b('ahoj')), throwsA(isA<ChybaBaliku>()));
      expect(
        () => parsujBalik(b('{"format":"jiny","verze":1}')),
        throwsA(isA<ChybaBaliku>()),
      );
      expect(
        () => parsujBalik(
          b('{"format":"$kFormatNeodeslanych","verze":99,'
              '"export_id":"x","zaznamy":[]}'),
        ),
        throwsA(
          isA<ChybaBaliku>().having((e) => e.kod, 'kod', 'version'),
        ),
      );
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('§3.7 c3 — karanténa „odeslat až na nový server"', () {
    Future<void> doKaranteny() async {
      await naplnVsechnyDruhy(db);
      final s = await seberNeodeslane(db);
      await presunDoKaranteny(db, sber: s, zdroj: zdrojA, cilServer: _serverB);
    }

    test('presun do karantény: živé neodeslané 0, karanténa přežije wipe '
        'i úklid', () async {
      await doKaranteny();
      expect(await pocet(kTabulkaKaranteny), 7);
      expect((await db.pocetNeodeslanych()).blokuje, isFalse);
      expect((await seberNeodeslane(db)).zaznamy, isEmpty);
      await db.wipeAllHealthData();
      await db.zahodNeodeslane();
      expect(await pocet(kTabulkaKaranteny), 7, reason: '⛔ maže ji úklid');
    });

    test('odeslat_na_novy_server_bez_potvrzeni_nic_neodesle_2026_10_27 — '
        'karanténa není v živých tabulkách (sync ji nevidí)', () async {
      await doKaranteny();
      for (final t in PocetNeodeslanych.tabulkyDruhu.values) {
        expect(
          await pocet(t, kde: "sync_status = 'pending'"),
          0,
          reason: '$t: v karanténě se ⛔ odesílá',
        );
      }
      expect(await pocet('sync_queue'), 0);
    });

    testWidgets('odeslat_na_novy_server_bez_potvrzeni_nic_neodesle_2026_10_27 '
        '— „Nepatří mně" ⇒ nic do živých, karanténa zůstává', (tester) async {
      await tester.runAsync(doKaranteny);
      await tester.runAsync(() async {
        SharedPreferences.setMockInitialValues(<String, Object>{
          AccountScope.prefKeyActiveAccountUserId: 2,
        });
        ServerConfig.nastavProTest(_serverB);
      });
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => TextButton(
              onPressed: () => nabidnoutPrenosKaranteny(context, db: db),
              child: const Text('po prihlaseni'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('po prihlaseni'));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(find.byKey(const ValueKey('karantena-otazka')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('karantena-ne')));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      await tester.runAsync(() async {
        expect(await pocet('insulin_doses'), 0);
        expect(await pocet(kTabulkaKaranteny), 7);
        final k = await nactiKarantenu(db);
        expect(k.lzePrenest(klicUctu(_serverB, 2)), isFalse,
            reason: 'po odmítnutí jen export / zahodit',);
      });
    });

    testWidgets('přenos jen po náhledu a opsání MOJE (= kód importu)',
        (tester) async {
      await tester.runAsync(doKaranteny);
      await tester.runAsync(() async {
        SharedPreferences.setMockInitialValues(<String, Object>{
          AccountScope.prefKeyActiveAccountUserId: 2,
        });
        ServerConfig.nastavProTest(_serverB);
      });
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => TextButton(
              onPressed: () => nabidnoutPrenosKaranteny(context, db: db),
              child: const Text('po prihlaseni'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('po prihlaseni'));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      await tester.tap(find.byKey(const ValueKey('karantena-ano')));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      final importovat = find.byKey(const ValueKey('nahled-importovat'));
      expect(importovat, findsOneWidget);
      expect(
        tester.widget<FilledButton>(importovat).onPressed,
        isNull,
        reason: 'bez opsání MOJE ⛔ přenos',
      );
      await tester.enterText(find.byKey(const ValueKey('nahled-moje')), 'moje');
      await tester.pump();
      await tester.ensureVisible(importovat);
      await tester.tap(importovat);
      for (var i = 0; i < 8; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      await tester.runAsync(() async {
        expect(
          await pocet('insulin_doses',
              kde: "user_id = 2 AND sync_status = 'pending'",),
          1,
        );
        expect(await pocet(kTabulkaKaranteny), 0);
      });
    });

    test('karantena_jiny_ucet_po_zmene_nic_neodesle_2026_10_27 — přenos '
        'nabídne jen PRVNÍ účet po změně serveru', () async {
      await doKaranteny();
      await db.priradKarantenuUctu(
        origin: _serverB,
        klicUctu: klicUctu(_serverB, 2),
      );
      // Druhé přihlášení jiným účtem ⇒ nezamluví si nic.
      await db.priradKarantenuUctu(
        origin: _serverB,
        klicUctu: klicUctu(_serverB, 3),
      );
      final k = await nactiKarantenu(db);
      expect(k.lzePrenest(klicUctu(_serverB, 2)), isTrue);
      expect(k.lzePrenest(klicUctu(_serverB, 3)), isFalse);
      // Jiný server (další změna) ⇒ také ne.
      expect(k.lzePrenest(klicUctu('https://c.example', 2)), isFalse);
      expect(await pocet('insulin_doses'), 0);
    });

    test('karantena_davka_mladsi_6h_varovani_na_karte_davky_2026_10_27 — '
        'pocetDavekVKaranteneMladsich (vstup pro kartu dávky, agent S)',
        () async {
      await davka('mlada', kdy: pred2h);
      await davka('stara', kdy: pred8h);
      final s = await seberNeodeslane(db);
      await presunDoKaranteny(db, sber: s, zdroj: zdrojA, cilServer: _serverB);
      expect(
        await db.pocetDavekVKaranteneMladsich(const Duration(hours: 6)),
        1,
      );
      expect(
        await db.pocetDavekVKaranteneMladsich(const Duration(hours: 12)),
        2,
      );
      // ⛔ IOB vstupy: živá tabulka dávek je prázdná (karanténa ji nemění).
      expect(await pocet('insulin_doses'), 0);
    });

    testWidgets('karantena_nezmizi_potichu_pruh_davky_2026_10_27',
        (tester) async {
      await tester.runAsync(doKaranteny);
      await tester.pumpWidget(_app(KarantenaPruh(db: db)));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(find.byKey(const ValueKey('karantena-pruh')), findsOneWidget);
      expect(
        find.byKey(const ValueKey('karantena-pruh-davky')),
        findsOneWidget,
      );
      expect(find.textContaining('IOB je nemusí obsahovat'), findsOneWidget);
      expect(
        find.byKey(const ValueKey('karantena-pruh-ulozit')),
        findsOneWidget,
      );
      expect(
        find.byKey(const ValueKey('karantena-pruh-zahodit')),
        findsOneWidget,
      );
    });

    testWidgets('bez karantény se pruh neukáže', (tester) async {
      await tester.pumpWidget(_app(KarantenaPruh(db: db)));
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(find.byKey(const ValueKey('karantena-pruh')), findsNothing);
    });

    test('slovo MOJE', () {
      expect(slovoMojeOpsano(''), isFalse);
      expect(slovoMojeOpsano('moj'), isFalse);
      expect(slovoMojeOpsano(' moje '), isTrue);
    });
  });

  // ═════════════════════════════════════════════════════════════════════
  group('O-3 (d) — smazání účtu s karanténou', () {
    testWidgets('smazani_uctu_s_karantenou_nabidne_export_2026_10_27',
        (tester) async {
      await tester.runAsync(() async {
        await davka('d', kdy: pred2h);
        final s = await seberNeodeslane(db);
        await presunDoKaranteny(
          db,
          sber: s,
          zdroj: zdrojA,
          cilServer: _serverB,
        );
      });
      bool? vysledek;
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => TextButton(
              onPressed: () async {
                vysledek = await nabidnoutExportKarantenyPredSmazanim(
                  context,
                  db: db,
                );
              },
              child: const Text('smazat ucet'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('smazat ucet'));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(find.byKey(const ValueKey('smazani-karantena')), findsOneWidget);
      expect(
        find.byKey(const ValueKey('smazani-karantena-export')),
        findsOneWidget,
      );
      await tester.tap(
        find.byKey(const ValueKey('smazani-karantena-pokracovat')),
      );
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(vysledek, isTrue);
      await tester.runAsync(() async {
        expect(await pocet(kTabulkaKaranteny), 1, reason: '⛔ potichu pryč');
      });
    });

    testWidgets('prázdná karanténa ⇒ smazání účtu beze změny (bez dialogu)',
        (tester) async {
      bool? vysledek;
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => TextButton(
              onPressed: () async {
                vysledek = await nabidnoutExportKarantenyPredSmazanim(
                  context,
                  db: db,
                );
              },
              child: const Text('smazat ucet'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('smazat ucet'));
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(find.byKey(const ValueKey('smazani-karantena')), findsNothing);
      expect(vysledek, isTrue);
    });
  });
}
