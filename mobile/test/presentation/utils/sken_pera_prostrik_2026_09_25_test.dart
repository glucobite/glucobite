/// ════════════════════════════════════════════════════════════════════════
/// 🖊️ Sken pera: prostřik a dávka v JEDNOM skenu (M09) + rušení skenu (M10)
///
/// Rozhodnutí majitele (ROZHODNUTI-FINAL.md):
///   * Q7 B — „v rámci jednoho skenu nikdy neslučovat dva záznamy pera mezi
///     sebou (dedup jen proti dřívějším skenům); hláška ‚dva stejné záznamy
///     během minuty — jeden je nejspíš prostřik, označ ho'; test opakovaného
///     skenu téže paměti."
///   * K2-6 — *„pero ukládá každou dávku zvlášť"* (a se SEKUNDAMI —
///     vyjasneni/R1.md bod 2).
///   * ⛔ M16 (konec po 5 známých záznamech) = záměr majitele — zamčeno testem.
///
/// PROČ BY TO NA DNEŠNÍM (pre-opravném) KÓDU SPADLO
///   * Klíč `novopen6_nfc_driver.dart` (dřív ř. 109-118) zaokrouhloval čas na
///     minutu ⇒ 12:00:10 2 U a 12:00:50 2 U měly STEJNÝ idempotency klíč.
///   * `pen_scan_helper.dart` (dřív ř. 279-293) vkládal dávky po jedné a druhou
///     z téhož skenu porovnával s DB, kde už ležela první (přesný klíč nebo
///     `findNearDuplicate` ±90 s bez `isPrime`) ⇒ druhá se zahodila jako
///     „duplikát" ⇒ v DB 1 řádek místo 2.
///   * `_PenScanSheetState.dispose()` rušil jen Dart timer, ⛔ nativní sken
///     (`stopNovoPenScan`) nikdy ⇒ testy skupiny C nevidí žádné volání stop.
///   (Navíc `importPenScanDoses` / `idempotencyKeysForScan` dnes neexistují ⇒
///   soubor by se ani nezkompiloval.)
///
///     cd mobile && flutter test test/presentation/utils/sken_pera_prostrik_2026_09_25_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:convert';

// 🪤 drift koliduje s flutter_test (`isNull`/`isNotNull`) i s material
// (`Column`, `Table`) ⇒ z driftu jen to, co test potřebuje.
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/utils/pen_scan_helper.dart';

import '../../helpers/mock_user_settings_service.dart';

const _kanal = MethodChannel('com.glucobite/novopen');
const _serial = 'FAKE-PEN-0001';

/// ⭐ Starý (pre-opravný) klíč přepsaný RUČNĚ podle dřívějšího kódu
/// (`novopen6_nfc_driver.dart`, M91) — nezávisle na produkční funkci, ať test
/// opravdu hlídá zpětnou kompatibilitu.
String _staryKlic(String serial, DateTime ts, double units) {
  final rounded = DateTime(ts.year, ts.month, ts.day, ts.hour, ts.minute);
  return const Uuid().v5(
    '6ba7b811-9dad-11d1-80b4-00c04fd430c8',
    '$serial:${rounded.toIso8601String()}:$units',
  );
}

DateTime _t(int h, int m, int s, [int ms = 0]) =>
    DateTime.utc(2026, 9, 25, h, m, s, ms);

/// Paměť pera jako JSON z `NovoPenPlugin.kt` (nvplib = od nejnovější).
String _pametPera(List<(DateTime, double)> davky) {
  final serazene = [...davky]..sort((a, b) => b.$1.compareTo(a.$1));
  return jsonEncode(<String, dynamic>{
    'model': 'NovoPen 6',
    'serial': _serial,
    'start_time': 0,
    'doses': [
      for (final d in serazene)
        <String, dynamic>{
          'timestamp_ms': d.$1.millisecondsSinceEpoch,
          'units': d.$2,
          'pen_serial': _serial,
          'raw_dose_time': 0,
          'raw_start_time': 0,
        },
    ],
  });
}

TestDefaultBinaryMessenger get _messenger =>
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  // ──────────────────────────────────────────────────────────────────────
  group('A — klíč dávky z pera', () {
    test('1. výskyt má ⭐ STARÝ klíč (zpětná kompatibilita)', () {
      final ts = _t(12, 0, 10);
      expect(
        NovoPen6NfcDriver.idempotencyKeyFor(
          penSerial: _serial,
          timestamp: ts,
          units: 2,
        ),
        _staryKlic(_serial, ts, 2),
        reason: 'jiný klíč u 1. výskytu ⇒ dávky naskenované před opravou by '
            'se při dalším skenu zdvojily (hlavně na serveru, unique klíč)',
      );
    });

    test('prostřik a dávka 2 U v jedné minutě ⇒ RŮZNÉ klíče; re-sken ⇒ stejné',
        () {
      final sken1 = NovoPen6NfcDriver.idempotencyKeysForScan([
        (penSerial: _serial, timestamp: _t(12, 0, 50), units: 2.0),
        (penSerial: _serial, timestamp: _t(12, 0, 10), units: 2.0),
      ]);
      expect(sken1[0], isNot(sken1[1]));
      // starší (prostřik 12:00:10) má starý klíč, novější rozlišený
      expect(sken1[1], _staryKlic(_serial, _t(12, 0, 10), 2));

      // re-sken téže paměti s jitterem +1,5 s ⇒ tytéž klíče
      final sken2 = NovoPen6NfcDriver.idempotencyKeysForScan([
        (penSerial: _serial, timestamp: _t(12, 0, 51, 500), units: 2.0),
        (penSerial: _serial, timestamp: _t(12, 0, 11, 500), units: 2.0),
      ]);
      expect(sken2, sken1);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('B — import skenu do DB (in-memory Drift)', () {
    late AppDatabase db;
    late String odpovedPera;

    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      odpovedPera = _pametPera(const []);
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        if (call.method == 'startNovoPenScan') return odpovedPera;
        return null;
      });
    });

    tearDown(() async {
      _messenger.setMockMethodCallHandler(_kanal, null);
      await db.close();
    });

    /// Celá cesta: nativní JSON → driver (klíče) → import (dedup) → DB.
    Future<PenScanImportResult> naskenuj(
      List<(DateTime, double)> pamet,
    ) async {
      odpovedPera = _pametPera(pamet);
      final davky = await NovoPen6NfcDriver().readDoses();
      expect(davky, hasLength(pamet.length), reason: 'driver nic nezahodí');
      return importPenScanDoses(
        dao: db.insulinDoseDao,
        doses: davky,
        userId: 1,
      );
    }

    Future<List<InsulinDoseRow>> radky() => db.insulinDoseDao.getByTimeRange(
          from: DateTime.utc(2026, 9, 24),
          to: DateTime.utc(2026, 9, 26),
        );

    Future<void> vlozStaryRadek(
      DateTime ts,
      double units, {
      bool smazano = false,
      bool prostrik = false,
    }) async {
      await db.insulinDoseDao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'stary-${ts.millisecondsSinceEpoch}-$units',
          userId: 1,
          amount: units,
          insulinType: 'rapid',
          insulinName: 'NovoRapid',
          timestamp: ts,
          source: 'novopen6',
          penSerial: const Value(_serial),
          idempotencyKey: _staryKlic(_serial, ts, units),
          isDeleted: Value(smazano),
          isPrime: Value(prostrik),
          syncStatus: const Value('synced'),
          createdAtLocal: ts,
          updatedAtLocal: ts,
        ),
      );
    }

    test('⭐ M09: [12:00:10 2 U, 12:00:50 2 U] ⇒ DVA řádky + hláška', () async {
      final r = await naskenuj([(_t(12, 0, 10), 2), (_t(12, 0, 50), 2)]);

      expect(r.newCount, 2,
          reason: 'dnes: stejný minutový klíč / near-dup ±90 s proti řádku '
              'z TÉHOŽ skenu ⇒ druhý záznam zahozen',);
      expect(await radky(), hasLength(2));
      expect(r.showPrimeHint, isTrue,
          reason: 'Q7 B: „dva stejné záznamy během minuty — jeden je nejspíš '
              'prostřik, označ ho"',);
      // PA-P3a: hláška se přesunula z konstanty do ARB (`penScanPrimeHint`).
      expect(
        lookupAppLocalizations(const Locale('cs')).penScanPrimeHint,
        contains('prostřik'),
      );
    });

    test('⭐ M09: re-sken téže paměti s jitterem 1–2 s ⇒ nic nového', () async {
      await naskenuj([(_t(12, 0, 10), 2), (_t(12, 0, 50), 2)]);

      final r2 =
          await naskenuj([(_t(12, 0, 11, 500), 2), (_t(12, 0, 51, 500), 2)]);
      expect(r2.newCount, 0, reason: '⭐ opakovaný sken nesmí nic zdvojit');
      expect(r2.dupCount, 2);

      final r3 = await naskenuj([(_t(12, 0, 8), 2), (_t(12, 0, 48), 2)]);
      expect(r3.newCount, 0, reason: 'jitter i opačným směrem');
      expect(await radky(), hasLength(2));
    });

    test('⭐ M09: jitter přes hranici minuty ⇒ nic nového', () async {
      await naskenuj([(_t(12, 0, 10), 2), (_t(12, 0, 59), 2)]);
      // +2 s ⇒ druhý záznam je 12:01:01 (jiná minuta = jiný klíč)
      final r2 = await naskenuj([(_t(12, 0, 12), 2), (_t(12, 1, 1), 2)]);
      expect(r2.newCount, 0);
      expect(await radky(), hasLength(2));
    });

    test('⭐ K2-6 (bezpečný test z R1): dva prostřiky 2 U do 30 s ⇒ 2 záznamy',
        () async {
      final r = await naskenuj([(_t(7, 15, 3), 2), (_t(7, 15, 29), 2)]);
      expect(r.newCount, 2);
      expect(await radky(), hasLength(2));
    });

    test('⭐ zpětná kompatibilita: dávky uložené STARÝM klíčem se nezdvojí',
        () async {
      // DB před opravou: dávky naskenované starým kódem (starý klíč).
      await vlozStaryRadek(_t(7, 30, 20), 8);
      await vlozStaryRadek(_t(12, 0, 50), 2);
      await vlozStaryRadek(_t(18, 45, 5), 5);

      // Nový kód, re-sken téže paměti (jitter +1 s).
      final r = await naskenuj([
        (_t(7, 30, 21), 8),
        (_t(12, 0, 51), 2),
        (_t(18, 45, 6), 5),
      ]);
      expect(r.newCount, 0, reason: 'změna klíče nesmí zdvojit staré dávky');
      expect(await radky(), hasLength(3));
    });

    test(
        'starý kód prostřik „spolkl" ⇒ re-sken ho vrátí jako řádek '
        '(nic nezmizí potichu), re-sken podruhé už nic', () async {
      // Starý kód uložil jen novější z dvojice (12:00:50) se starým klíčem.
      await vlozStaryRadek(_t(12, 0, 50), 2);

      final r = await naskenuj([(_t(12, 0, 10), 2), (_t(12, 0, 51), 2)]);
      expect(r.newCount, 1, reason: 'spolknutý prostřik 12:00:10 se doplní');
      expect(r.showPrimeHint, isTrue);
      expect(await radky(), hasLength(2));

      final r2 = await naskenuj([(_t(12, 0, 11), 2), (_t(12, 0, 52), 2)]);
      expect(r2.newCount, 0);
      expect(await radky(), hasLength(2));
    });

    test('přírůstkový sken: prostřik z dřívějška + nová dávka 2 U ⇒ uloží se',
        () async {
      // 1. sken hned po prostřiku
      await naskenuj([(_t(12, 0, 10), 2)]);
      // 2. sken po dávce 40 s později (paměť obsahuje oba — overlap 5 min)
      final r = await naskenuj([(_t(12, 0, 11), 2), (_t(12, 0, 51), 2)]);
      expect(r.newCount, 1,
          reason: 'dnes: findNearDuplicate ±90 s najde prostřik ⇒ dávka se '
              'zahodí',);
      expect(r.showPrimeHint, isTrue);
      expect(await radky(), hasLength(2));
    });

    test('prostřik už označený (isPrime) ⇒ nová dávka bez hlášky', () async {
      await vlozStaryRadek(_t(12, 0, 10), 2, prostrik: true);
      final r = await naskenuj([(_t(12, 0, 11), 2), (_t(12, 0, 51), 2)]);
      expect(r.newCount, 1);
      expect(r.showPrimeHint, isFalse);
    });

    test('smazaná dávka (tombstone) se re-skenem NEvzkřísí', () async {
      await vlozStaryRadek(_t(9, 0, 30), 4, smazano: true);
      final r = await naskenuj([(_t(9, 0, 30), 4)]);
      expect(r.newCount, 0);
      expect(r.dupCount, 1);
    });

    test('různé množství do minuty ⇒ 2 řádky bez hlášky (jako dřív)', () async {
      final r = await naskenuj([(_t(12, 0, 10), 2), (_t(12, 0, 40), 6)]);
      expect(r.newCount, 2);
      expect(r.showPrimeHint, isFalse);
    });

    test('⛔ M16 (záměr): po 5 známých za sebou se skončí', () async {
      // 5 nejnovějších dávek už v DB (starý klíč), 6. (nejstarší) chybí.
      for (var h = 13; h <= 17; h++) {
        await vlozStaryRadek(_t(h, 0, 0), 3);
      }
      final r = await naskenuj([
        (_t(8, 0, 0), 7), // nejstarší, v DB není
        for (var h = 13; h <= 17; h++) (_t(h, 0, 0), 3),
      ]);
      expect(r.dupCount, 5);
      expect(r.newCount, 0,
          reason: '⛔ M16 neměnit: „čtení celé paměti trvá hrozně dlouho"',);
    });
  });

  // ──────────────────────────────────────────────────────────────────────
  group('C — M10: nativní sken se ruší', () {
    late List<String> volani;
    Completer<String?>? probihajici;

    setUp(() {
      volani = [];
      probihajici = null;
      // 🩺 Balík P: globální pauza mezi čteními se mezi testy nuluje.
      PenScanGate.reset();
      final settings = createMockUserSettingsService();
      when(() => settings.getPenConfigs()).thenAnswer(
        (_) async => const [
          PenConfig(penId: _serial, name: 'Rychlé', insulinType: 'rapid'),
        ],
      );
      GetIt.instance.registerSingleton<UserSettingsService>(settings);

      // Napodobení NovoPenPlugin.kt: druhý start při běžícím ⇒
      // ALREADY_SCANNING; stop ⇒ běžící start skončí SCAN_CANCELLED.
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        volani.add(call.method);
        if (call.method == 'startNovoPenScan') {
          if (probihajici != null) {
            throw PlatformException(code: 'ALREADY_SCANNING');
          }
          final c = Completer<String?>();
          probihajici = c;
          return c.future;
        }
        if (call.method == 'stopNovoPenScan') {
          final c = probihajici;
          probihajici = null;
          c?.completeError(PlatformException(code: 'SCAN_CANCELLED'));
        }
        return null;
      });
    });

    tearDown(() async {
      _messenger.setMockMethodCallHandler(_kanal, null);
      await GetIt.instance.reset();
    });

    Future<void> otevriSken(WidgetTester tester) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Builder(
            builder: (context) => Scaffold(
              body: ElevatedButton(
                onPressed: () => showPenScanSheet(context),
                child: const Text('sken'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('sken'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 500));
      await tester.pump();
    }

    testWidgets('zavření sheetu během čtení ⇒ stopNovoPenScan', (tester) async {
      await otevriSken(tester);
      expect(volani, contains('startNovoPenScan'));
      expect(volani, isNot(contains('stopNovoPenScan')));

      Navigator.of(tester.element(find.byType(LinearProgressIndicator))).pop();
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));

      expect(volani, contains('stopNovoPenScan'),
          reason: 'dnes dispose() ruší jen Dart timer — nativní čtení běží dál',);
    });

    // 🩺 Balík P (incident 29. 9. 2026): dřív po 45 s stop + za 2 s SAMO nový
    // čtení (smyčka dokud je sheet otevřený). Teď: limit 90 s jen na
    // přiložení pera, pak jen tlačítko „Zkusit znovu" — ⛔ nic samo.
    testWidgets('timeout 90 s bez pera ⇒ stop, ⛔ žádný automatický nový start',
        (tester) async {
      await otevriSken(tester);
      expect(volani, ['startNovoPenScan']);

      await tester.pump(const Duration(seconds: 45));
      await tester.pump();
      expect(volani, ['startNovoPenScan'],
          reason: 'dnes po 45 s stop + automatický nový start',);

      await tester.pump(const Duration(seconds: 45));
      await tester.pump();
      expect(volani, ['startNovoPenScan', 'stopNovoPenScan']);

      await tester.pump(const Duration(seconds: 10));
      await tester.pump();
      expect(volani, ['startNovoPenScan', 'stopNovoPenScan'],
          reason: '⛔ po timeoutu se nové čtení samo nespouští',);
      expect(find.byKey(const ValueKey<String>('pen_scan_retry')), findsOneWidget);

      Navigator.of(
        tester.element(find.byKey(const ValueKey<String>('pen_scan_retry'))),
      ).pop();
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
    });
  });
}
