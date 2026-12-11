/// ════════════════════════════════════════════════════════════════════════
/// 🩺 Balík P — čtení NFC pera po incidentu NovoPen Echo Plus (29. 9. 2026)
///
/// Podklad: `docs/tester1/INCIDENT-PERO-ECHO-PLUS-2026-09-29.md` (kap. 3–5),
/// majitel zvolil B + C, 🗣️ *„to zrychleni musime zachovat"*.
/// Protokol pera (RLRQ/RLRE, ABRT, záznamy bez velikosti, rychlost) testují
/// JVM testy `android/app/src/test/.../NovoPenSessionTest.kt`; tady je Dart.
///
/// PROČ BY TO NA DNEŠNÍM (pre-opravném) KÓDU SPADLO
///   * A/B: `unknown_doses`, `PenUnknownDoseStore`, `PenReadLog`,
///     `PenScanGate`, `PenModel`, `detectModel` ani nové texty ARB neexistují
///     ⇒ soubor se nezkompiluje. Věcně: dávka „bez velikosti" dnes TIŠE
///     zmizí a přenos jen s ní skončí „Žádné nové dávky" (C1).
///   * C2: po 45 s se běžící přenos zrušil a za 2 s začal nový.
///   * D: ruční zápis šel jen po 1 U (1 → „+" → 2 U).
///   * E: Echo Plus v průvodci „Podpora připravována", driver vracel `[]`.
///   * F: automatický prostřik nešlo zapnout v průvodci přidáním pera.
///
///     cd mobile && flutter test test/presentation/utils/pero_nfc_balik_p_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:convert';

// 🪤 drift koliduje s flutter_test (`isNull`/`isNotNull`) i s material.
import 'package:drift/drift.dart' show DatabaseConnection, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/drivers/sensor_registry.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/diagnostics_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/pen_auto_prime_service.dart';
import 'package:mobile/core/services/pen_auto_prime_settings.dart';
import 'package:mobile/core/services/pen_read_log.dart';
import 'package:mobile/core/services/pen_unknown_dose_store.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/add_pen_wizard_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/pen_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_cubit.dart';
import 'package:mobile/presentation/utils/pen_scan_helper.dart';
import 'package:mobile/presentation/widgets/pen_unknown_iob_warning.dart';

import '../../helpers/mock_user_settings_service.dart';

class _MockStorage extends Mock implements FlutterSecureStorage {}

class _MockCartridge extends Mock implements InsulinCartridgeService {}

class _MockReminder extends Mock implements InsulinCartridgeReminderService {}

class _MockDoseDao extends Mock implements InsulinDoseDao {}

class _MockSync extends Mock implements SyncService {}

class _MockProfileRepository extends Mock implements ProfileRepository {}

class _MockAppSettingsNotifier extends Mock implements AppSettingsNotifier {}

const _kanal = MethodChannel('com.glucobite/novopen');
const _serial = 'FAKE-PEN-P001';

final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

TestDefaultBinaryMessenger get _messenger =>
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

/// Úložiště secure storage nad mapou (sdílené testem).
_MockStorage _storageNad(Map<String, String> trezor) {
  final storage = _MockStorage();
  when(() => storage.read(key: any(named: 'key')))
      .thenAnswer((inv) async => trezor[inv.namedArguments[#key] as String]);
  when(
    () => storage.write(key: any(named: 'key'), value: any(named: 'value')),
  ).thenAnswer((inv) async {
    final k = inv.namedArguments[#key] as String;
    final v = inv.namedArguments[#value] as String?;
    if (v == null) {
      trezor.remove(k);
    } else {
      trezor[k] = v;
    }
  });
  return storage;
}

/// JSON z `NovoPenPlugin.kt` (formát po balíku P).
String _odpovedPera({
  List<(DateTime, double)> doses = const [],
  List<DateTime> unknown = const [],
  String model = 'Novo Nordisk A/S NovoPen',
  Map<String, Object?> readLog = const {
    'phase': 'done',
    'end_reason': 'watermark',
    'exchanges': 12,
    'transceives': 40,
    'batches': 1,
    'duration_ms': 1200,
    'valid_count': 1,
    'unknown_count': 1,
    'release_sent': true,
    'release_confirmed': true,
    'released_by_pen': false,
    'model': 'Novo Nordisk A/S NovoPen',
  },
}) =>
    jsonEncode(<String, Object?>{
      'model': model,
      'serial': _serial,
      'start_time': 0,
      'doses': [
        for (final d in doses)
          <String, Object?>{
            'timestamp_ms': d.$1.millisecondsSinceEpoch,
            'units': d.$2,
            'pen_serial': _serial,
            'raw_dose_time': 0,
            'raw_start_time': 0,
          },
      ],
      'unknown_doses': [
        for (final t in unknown)
          <String, Object?>{
            'timestamp_ms': t.millisecondsSinceEpoch,
            'pen_serial': _serial,
          },
      ],
      'read_log': readLog,
    });

Widget _app(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  setUpAll(() {
    registerFallbackValue(InsulinDosesTableCompanion.insert(
      localUuid: 'f',
      userId: 1,
      amount: 1,
      insulinType: 'rapid',
      insulinName: 'x',
      timestamp: DateTime.utc(2026),
      source: 'manual',
      idempotencyKey: 'f',
      createdAtLocal: DateTime.utc(2026),
      updatedAtLocal: DateTime.utc(2026),
    ),);
  });

  late Map<String, String> trezor;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    trezor = <String, String>{};
    PenUnknownDoseStore.storageOverride = _storageNad(trezor);
    PenScanGate.reset();
  });

  tearDown(() async {
    PenUnknownDoseStore.storageOverride = null;
    PenScanGate.reset();
    _messenger.setMockMethodCallHandler(_kanal, null);
    _messenger.setMockMethodCallHandler(SystemChannels.platform, null);
    await GetIt.instance.reset();
  });

  // ══════════════════════════════════════════════════════════════════════
  group('A — driver: dávky bez velikosti + trvalý log čtení', () {
    test('⭐ unknown_doses se předají (čas ano, jednotky ne); log bez jednotek',
        () async {
      final ted = DateTime.now().toUtc();
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        if (call.method == 'startNovoPenScan') {
          return _odpovedPera(
            doses: [(ted.subtract(const Duration(minutes: 30)), 2)],
            unknown: [ted.subtract(const Duration(minutes: 10))],
          );
        }
        return null;
      });
      final driver = NovoPen6NfcDriver(logSource: 'sheet');
      final davky = await driver.readDoses();

      expect(davky, hasLength(1));
      final scan = driver.lastScanResult!;
      expect(scan.unknownSizeDoses, hasLength(1),
          reason: 'dnes: záznam bez velikosti tiše zmizí',);
      expect(scan.unknownSizeDoses.single.penSerial, _serial);
      expect(scan.model, 'Novo Nordisk A/S NovoPen');

      final log = await PenReadLog.entries();
      expect(log, hasLength(1));
      expect(log.single['outcome'], 'success');
      expect(log.single['source'], 'sheet');
      expect(log.single['end_reason'], 'watermark');
      expect(log.single['unknown_count'], 1);
      expect(log.single['release_sent'], isTrue);
      expect(log.single.containsKey('units'), isFalse);
      expect(log.single['serial'], isNot(contains(_serial)),
          reason: 'sériové číslo jen jako otisk',);

      // „Přežije restart": je v SharedPreferences, ne v RAM.
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getStringList(PenReadLog.prefsKey), hasLength(1));
      // ⭐ V diagnostickém exportu.
      final report =
          await DiagnosticsService(settings: createMockUserSettingsService())
              .gatherReport();
      expect(report, contains('--- NFC čtení pera'));
      expect(report, contains('konec=watermark'));
      expect(report, contains('bez_velikosti=1'));
    });

    test('chyba PEN_ENDED: čistá chyba s kódem + fáze v logu', () async {
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        throw PlatformException(
          code: 'PEN_ENDED',
          message: 'Pen session ended: released_by_pen',
          details: <String, Object?>{
            'phase': 'config',
            'end_reason': 'released_by_pen',
            'rlre_sent': true,
          },
        );
      });
      final driver = NovoPen6NfcDriver();
      expect(await driver.readDoses(), isEmpty);
      expect(driver.lastScanResult!.errorCode, 'PEN_ENDED');
      final log = await PenReadLog.entries();
      expect(log.single['outcome'], 'error');
      expect(log.single['code'], 'PEN_ENDED');
      expect(log.single['phase'], 'config');
      expect(log.single['rlre_sent'], isTrue);
    });

    test('zrušení kvůli limitu ⇒ log „timeout" (ne „cancel")', () async {
      Completer<String?>? bezi;
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        if (call.method == 'startNovoPenScan') {
          bezi = Completer<String?>();
          return bezi!.future;
        }
        if (call.method == 'stopNovoPenScan') {
          bezi?.completeError(PlatformException(code: 'SCAN_CANCELLED'));
        }
        return null;
      });
      final driver = NovoPen6NfcDriver();
      final cteni = driver.readDoses();
      for (var i = 0; i < 50 && bezi == null; i++) {
        await Future<void>.delayed(Duration.zero);
      }
      await driver.cancelScan(reason: 'timeout');
      await cteni;
      final log = await PenReadLog.entries();
      expect(log.single['outcome'], 'timeout');
    });

    test('log drží nejvýš 50 čtení', () async {
      for (var i = 0; i < PenReadLog.maxEntries + 5; i++) {
        await PenReadLog.append(source: 't', outcome: 'success');
      }
      expect(await PenReadLog.entries(), hasLength(PenReadLog.maxEntries));
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('B — úložiště dávek neznámé velikosti', () {
    final ted = DateTime.utc(2026, 9, 29, 19, 30);

    test('uloží, nezdvojí (±90 s), vyřešenou nevzkřísí, starou neuloží',
        () async {
      final store = PenUnknownDoseStore();
      final r1 = await store.addFromScan([
        (penSerial: _serial, timestamp: DateTime.utc(2026, 9, 29, 18, 49)),
        (penSerial: _serial, timestamp: DateTime.utc(2026, 9, 29, 18, 53)),
        (penSerial: _serial, timestamp: DateTime.utc(2026, 9, 1, 8)),
      ], now: ted,);
      expect(r1.added, hasLength(2));
      expect(r1.tooOld, 1);

      // Opakovaný sken téže paměti (jitter o sekundy).
      final r2 = await store.addFromScan([
        (penSerial: _serial, timestamp: DateTime.utc(2026, 9, 29, 18, 49, 20)),
      ], now: ted,);
      expect(r2.added, isEmpty);
      expect(r2.alreadyKnown, 1);

      final otevrene = await store.open(penSerial: _serial);
      expect(otevrene, hasLength(2));
      await store.markResolved(otevrene.first.id, now: ted);
      await store.markDismissed(otevrene.last.id, now: ted);
      expect(await store.open(), isEmpty);

      final r3 = await store.addFromScan([
        (penSerial: _serial, timestamp: DateTime.utc(2026, 9, 29, 18, 53)),
      ], now: ted,);
      expect(r3.added, isEmpty, reason: 'vyřešené se re-skenem nevzkřísí');
    });

    test('okno pro varování u IOB: jen otevřené a mladší 6 h', () async {
      final store = PenUnknownDoseStore();
      await store.addFromScan([
        (penSerial: _serial, timestamp: ted.subtract(const Duration(hours: 2))),
        (penSerial: _serial, timestamp: ted.subtract(const Duration(hours: 7))),
      ], now: ted,);
      final v = await store.openWithin(kIobWarningWindow, now: ted);
      expect(v, hasLength(1));
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('C — skenovací sheet', () {
    late AppDatabase db;
    late MockUserSettingsService settings;
    late List<String> volani;
    late List<MethodCall> platforma;

    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      volani = <String>[];
      platforma = <MethodCall>[];
      settings = createMockUserSettingsService();
      when(() => settings.getPenConfigs()).thenAnswer(
        (_) async => const [
          PenConfig(penId: _serial, name: 'Fiasp', insulinType: 'rapid'),
        ],
      );
      GetIt.instance
        ..registerSingleton<UserSettingsService>(settings)
        ..registerSingleton<InsulinDoseDao>(db.insulinDoseDao)
        ..registerSingleton<AccountScope>(AccountScope())
        ..registerSingleton<InsulinCartridgeService>(_MockCartridge())
        ..registerSingleton<InsulinCartridgeReminderService>(_MockReminder());
      _messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        platforma.add(call);
        return null;
      });
    });

    tearDown(() async {
      await db.close();
    });

    Future<void> otevri(WidgetTester tester) async {
      await tester.pumpWidget(
        _app(
          Builder(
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
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
    }

    testWidgets(
        '⭐ C1: přenos JEN s dávkou bez velikosti ⇒ ne „nic nového", viditelný '
        'záznam „doplň", ⛔ žádná dávka 0 U, vibrace', (tester) async {
      final ted = DateTime.now().toUtc();
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        volani.add(call.method);
        if (call.method == 'startNovoPenScan') {
          return _odpovedPera(unknown: [ted.subtract(const Duration(minutes: 5))]);
        }
        return null;
      });
      await otevri(tester);

      expect(find.text(_cs.addPenScanNoDoses), findsNothing,
          reason: 'dnes: „Žádné nové dávky"',);
      expect(find.text(_cs.penReadNoKnownSizeDoses), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('pen_unknown_block')),
          findsOneWidget,);

      final rows = await tester.runAsync(
        () => db.insulinDoseDao.getByTimeRange(
          from: ted.subtract(const Duration(days: 1)),
          to: ted.add(const Duration(days: 1)),
        ),
      );
      expect(rows, isEmpty, reason: '⛔ nepočítat jako 0 U (žádný řádek)');
      final otevrene =
          await tester.runAsync(() => PenUnknownDoseStore().open());
      expect(otevrene, hasLength(1));

      // T1-20: krátká vibrace po úspěšném načtení.
      expect(
        platforma.where(
          (c) =>
              c.method == 'HapticFeedback.vibrate' &&
              c.arguments == 'HapticFeedbackType.mediumImpact',
        ),
        isNotEmpty,
      );
    });

    testWidgets('⭐ C2: běžící přenos se limitem ⛔ neutne (ani po 120 s)',
        (tester) async {
      final vysledek = Completer<String?>();
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        volani.add(call.method);
        if (call.method == 'startNovoPenScan') return vysledek.future;
        return null;
      });
      await otevri(tester);
      expect(volani, ['startNovoPenScan']);

      // Kotlin → Dart: pero přiloženo, běží přenos.
      await _messenger.handlePlatformMessage(
        _kanal.name,
        const StandardMethodCodec()
            .encodeMethodCall(const MethodCall('onNovoPenTransferStarted')),
        (_) {},
      );
      await tester.pump();
      expect(find.text(_cs.penReadTransferring), findsOneWidget);

      await tester.pump(const Duration(seconds: 120));
      await tester.pump();
      expect(volani, ['startNovoPenScan'],
          reason: 'dnes: po 45 s stop uprostřed přenosu + nový start',);

      vysledek.complete(_odpovedPera());
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      expect(find.text(_cs.addPenScanNoDoses), findsOneWidget);
    });

    testWidgets('⭐ C3: po chybě jen „Zkusit znovu" až po pauze 5 s, nic samo',
        (tester) async {
      var hodiny = DateTime(2026, 9, 29, 20);
      PenScanGate.now = () => hodiny;
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        volani.add(call.method);
        if (call.method == 'startNovoPenScan') {
          throw PlatformException(code: 'SCAN_ERROR', message: 'Tag was lost.');
        }
        return null;
      });
      await otevri(tester);
      expect(find.text(_cs.penScanTagLost), findsOneWidget);
      final retry = find.byKey(const ValueKey<String>('pen_scan_retry'));
      expect(tester.widget<OutlinedButton>(retry).onPressed, isNull);
      expect(find.text(_cs.penReadRetryIn(5)), findsOneWidget);

      hodiny = hodiny.add(const Duration(seconds: 5));
      await tester.pump(const Duration(seconds: 1));
      expect(tester.widget<OutlinedButton>(retry).onPressed, isNotNull);

      await tester.pump(const Duration(seconds: 60));
      expect(volani.where((m) => m == 'startNovoPenScan'), hasLength(1),
          reason: '⛔ žádné automatické opakování',);
      // T1-20: chyba = jiný vzorec vibrace.
      expect(
        platforma.where(
          (c) =>
              c.method == 'HapticFeedback.vibrate' && c.arguments == null,
        ),
        isNotEmpty,
      );

      await tester.tap(retry);
      await tester.pump();
      expect(volani.where((m) => m == 'startNovoPenScan'), hasLength(2));
    });

    test('PenScanGate: nikdy souběžně, pauza 5 s', () {
      var t = DateTime(2026, 9, 29, 20);
      PenScanGate.now = () => t;
      expect(PenScanGate.tryBegin(), isTrue);
      expect(PenScanGate.tryBegin(), isFalse, reason: 'souběžně ne');
      PenScanGate.end();
      expect(PenScanGate.tryBegin(), isFalse, reason: 'pauza');
      t = t.add(const Duration(seconds: 4));
      expect(PenScanGate.tryBegin(), isFalse);
      t = t.add(const Duration(seconds: 1));
      expect(PenScanGate.tryBegin(), isTrue);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('D — O10: ruční zápis po 0,5 U (výpočet beze změny)', () {
    late _MockDoseDao dao;

    setUp(() {
      dao = _MockDoseDao();
      final sync = _MockSync();
      final cartridge = _MockCartridge();
      when(() => dao.getRecentForIob(hoursBack: any(named: 'hoursBack')))
          .thenAnswer((_) async => <InsulinDoseRow>[]);
      when(() => dao.findByIdempotencyKey(any())).thenAnswer((_) async => null);
      when(() => dao.insertDose(any())).thenAnswer((_) async => 1);
      when(() => sync.sync()).thenAnswer((_) async => const SyncResult());
      when(
        () => cartridge.onDoseRecorded(
          penSerial: any(named: 'penSerial'),
          amountU: any(named: 'amountU'),
          insulinType: any(named: 'insulinType'),
          resetNeedle: any(named: 'resetNeedle'),
        ),
      ).thenAnswer((_) async => null);
      GetIt.instance
        ..registerSingleton<InsulinDoseDao>(dao)
        ..registerSingleton<SyncService>(sync)
        ..registerSingleton<InsulinCartridgeService>(cartridge)
        ..registerSingleton<AccountScope>(AccountScope())
        ..registerSingleton<UserSettingsService>(createMockUserSettingsService());
    });

    Future<void> otevriZapis(WidgetTester tester, Widget page) async {
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => Scaffold(
              body: ElevatedButton(
                onPressed: () => Navigator.of(context).push<void>(
                  MaterialPageRoute<void>(builder: (_) => page),
                ),
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('otevřít'));
      await tester.pumpAndSettle();
    }

    Future<void> uloz(WidgetTester tester) async {
      final ulozit = find.byKey(const ValueKey<String>('insulin_entry_save'));
      await tester.ensureVisible(ulozit);
      await tester.pumpAndSettle();
      await tester.tap(ulozit);
      await tester.pumpAndSettle();
    }

    testWidgets('⭐ 1 U → „+" → 1,5 U a do DB jde 1.5', (tester) async {
      await otevriZapis(tester, const InsulinEntryPage());
      expect(find.text('1 U'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey<String>('insulin_entry_plus')));
      await tester.pump();
      expect(find.text('1,5 U'), findsOneWidget, reason: 'dnes: 2 U');
      await uloz(tester);
      final c = verify(() => dao.insertDose(captureAny()))
          .captured
          .single as InsulinDosesTableCompanion;
      expect(c.amount.value, 1.5);
    });

    testWidgets('nejméně 0,5 U', (tester) async {
      await otevriZapis(tester, const InsulinEntryPage());
      await tester.tap(find.byKey(const ValueKey<String>('insulin_entry_minus')));
      await tester.pump();
      expect(find.text('0,5 U'), findsOneWidget);
      final minus = tester.widget<IconButton>(
        find.byKey(const ValueKey<String>('insulin_entry_minus')),
      );
      expect(minus.onPressed, isNull);
    });

    testWidgets(
        '⭐ doplnění dávky bez velikosti: čas z pera, záznam vyřešen, ⛔ bez '
        'vazby na čekající návrh bolusu', (tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'pending_bolus_suggestion_id': 77,
        'pending_bolus_suggestion_ts': DateTime.now().millisecondsSinceEpoch,
      });
      final store = PenUnknownDoseStore();
      final cas = DateTime.now().subtract(const Duration(hours: 1)).toUtc();
      final r = await tester.runAsync(
        () => store.addFromScan([(penSerial: _serial, timestamp: cas)]),
      );
      final id = r!.added.single.id;

      await otevriZapis(
        tester,
        InsulinEntryPage(
          initialTime: cas,
          unknownDoseId: id,
          unknownDoseStore: store,
        ),
      );
      await tester.tap(find.byKey(const ValueKey<String>('insulin_entry_plus')));
      await tester.pump();
      await uloz(tester);

      final c = verify(() => dao.insertDose(captureAny()))
          .captured
          .single as InsulinDosesTableCompanion;
      expect(c.amount.value, 1.5);
      expect(c.timestamp.value.isAtSameMomentAs(cas), isTrue,
          reason: 'čas z pera',);
      expect(c.bolusSuggestionId.value, isNull,
          reason: 'zpětná dávka se ⛔ neváže na čekající návrh',);
      final otevrene = await tester.runAsync(() => store.open());
      expect(otevrene, isEmpty);
    });

    test('formát množství', () {
      expect(InsulinEntryPage.formatUnits(2, 'cs'), '2');
      expect(InsulinEntryPage.formatUnits(1.5, 'cs'), '1,5');
      expect(InsulinEntryPage.formatUnits(1.5, 'en'), '1.5');
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('E — O9 Echo Plus + model pera', () {
    test('⭐ PenRegistry: Echo Plus čte týž NFC driver (1,5 U projde)',
        () async {
      _messenger.setMockMethodCallHandler(_kanal, (call) async {
        if (call.method == 'startNovoPenScan') {
          return _odpovedPera(
            doses: [(DateTime.utc(2026, 9, 29, 12), 1.5)],
            model: 'NovoPen Echo Plus',
          );
        }
        return null;
      });
      final driver = PenRegistry.getDriver(type: PenType.novoPenEchoPlus);
      final davky = await driver.readDoses();
      expect(davky.map((d) => d.amount), [1.5], reason: 'dnes: []');
    });

    test('detectModel: „echo" nebo půljednotky = Echo Plus', () {
      expect(
        NovoPen6NfcDriver.detectModel(rawModel: 'NovoPen Echo Plus'),
        PenModel.echoPlus,
      );
      expect(
        NovoPen6NfcDriver.detectModel(rawModel: 'Novo Nordisk A/S NovoPen', units: [2, 1.5]),
        PenModel.echoPlus,
      );
      expect(
        NovoPen6NfcDriver.detectModel(rawModel: 'Novo Nordisk A/S NovoPen', units: [2, 3]),
        isNull,
      );
      expect(
        NovoPen6NfcDriver.detectModel(rawModel: 'NovoPen 6'),
        PenModel.novoPen6,
      );
    });

    test('⭐ model se uloží k peru (bez migrace), pořadí per zůstane, Echo se '
        'nepřepíše', () async {
      final settings = createMockUserSettingsService();
      var ulozeno = <PenConfig>[
        const PenConfig(penId: 'A', name: 'Fiasp', insulinType: 'rapid'),
        const PenConfig(penId: _serial, name: 'Echo', insulinType: 'rapid'),
      ];
      when(() => settings.getPenConfigs()).thenAnswer((_) async => ulozeno);
      when(() => settings.setPenConfigs(any())).thenAnswer((inv) async {
        ulozeno = List<PenConfig>.from(
          inv.positionalArguments.single as List<PenConfig>,
        );
      });

      final m = await updatePenModelAfterScan(
        settings: settings,
        serial: _serial,
        rawModel: 'Novo Nordisk A/S NovoPen',
        units: const [2, 1.5],
      );
      expect(m, PenModel.echoPlus);
      expect(ulozeno.map((p) => p.penId), ['A', _serial]);
      expect(ulozeno[1].isEchoPlus, isTrue);
      expect(ulozeno[1].modelRaw, 'Novo Nordisk A/S NovoPen');
      // JSON: model přežije uložení / načtení.
      expect(PenConfig.fromJson(ulozeno[1].toJson()).model, PenModel.echoPlus);

      // Další sken jen s celými jednotkami ⇒ Echo Plus zůstává.
      final m2 = await updatePenModelAfterScan(
        settings: settings,
        serial: _serial,
        rawModel: 'Novo Nordisk A/S NovoPen',
        units: const [2, 3],
      );
      expect(m2, PenModel.echoPlus);
    });

    test('starý JSON pera bez modelu ⇒ model null (výchozí = dnešní chování)',
        () {
      final p = PenConfig.fromJson(const <String, dynamic>{
        'penId': 'X',
        'name': 'N',
        'insulinType': 'rapid',
      });
      expect(p.model, isNull);
      expect(p.toJson().containsKey('model'), isFalse);
    });

    testWidgets('⭐ průvodce v2: Echo Plus jde zvolit + upozornění',
        (tester) async {
      final settings = createMockUserSettingsService();
      GetIt.instance.registerSingleton<UserSettingsService>(settings);
      final profile = _MockProfileRepository();
      when(() => profile.getProfile()).thenAnswer((_) async => null);
      final cubit = WizardCubit(
        settingsService: settings,
        appSettingsNotifier: _MockAppSettingsNotifier(),
        lluService: LibreLinkUpService(),
        profileRepository: profile,
        sendHeartbeatNow: () async {},
      );
      addTearDown(cubit.close);
      await tester.pumpWidget(
        _app(
          Scaffold(
            body: SingleChildScrollView(
              child: BlocProvider<WizardCubit>.value(
                value: cubit,
                child: Builder(builder: (ctx) => const PenStep().build(ctx)),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final echo = find.widgetWithText(ListTile, 'NovoPen Echo Plus');
      expect(tester.widget<ListTile>(echo).enabled, isTrue,
          reason: 'dnes: „Podpora připravována" (enabled: false)',);
      await tester.tap(echo);
      await tester.pumpAndSettle();
      expect(cubit.state.penType, kPenTypeEchoPlus);
      expect(
        find.byKey(const ValueKey<String>('wizard_pen_echo_plus_warning')),
        findsOneWidget,
      );
      expect(find.text(_cs.penReadEchoPlusWarning), findsOneWidget);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('F — O11: prostřik v průvodci přidáním pera', () {
    late AppDatabase db;
    late InsulinDoseDao dao;
    late MockUserSettingsService settings;
    late Map<String, PenAutoPrimeSettings> pravidla;

    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dao = db.insulinDoseDao;
      pravidla = <String, PenAutoPrimeSettings>{};
      settings = createMockUserSettingsService();
      when(() => settings.setPenAutoPrimeSettings(any(), any()))
          .thenAnswer((inv) async {
        pravidla[inv.positionalArguments[0] as String] =
            inv.positionalArguments[1] as PenAutoPrimeSettings;
      });
      when(() => settings.getPenAutoPrimeSettings(any())).thenAnswer(
        (inv) async =>
            pravidla[inv.positionalArguments.first as String] ??
            PenAutoPrimeSettings.off,
      );
    });

    tearDown(() async => db.close());

    Future<List<InsulinDose>> prvniImport() async {
      final davky = <InsulinDose>[
        for (final (i, t, u) in [
          (1, DateTime.utc(2026, 9, 29, 12), 2.0),
          (2, DateTime.utc(2026, 9, 29, 12, 2), 4.0),
        ])
          InsulinDose(
            amount: u,
            insulinType: 'rapid',
            insulinName: 'Fiasp',
            timestamp: t,
            source: 'novopen6',
            penSerial: _serial,
            idempotencyKey: 'k$i',
          ),
      ];
      final r = await importPenScanDoses(dao: dao, doses: davky, userId: 1);
      return r.inserted;
    }

    Future<List<InsulinDoseRow>> radky() async => (await dao.getByTimeRange(
          from: DateTime.utc(2026, 9, 28),
          to: DateTime.utc(2026, 9, 30),
        ))
          ..sort((a, b) => a.timestamp.compareTo(b.timestamp));

    test('⛔ výchozí vypnuto ⇒ první import beze změny', () async {
      final inserted = await prvniImport();
      final marks = await applyAutoPrimeForFirstImport(
        dao: dao,
        settings: settings,
        penSerial: _serial,
        rule: PenAutoPrimeSettings.off,
        inserted: inserted,
      );
      expect(marks, isEmpty);
      expect((await radky()).where((r) => r.isPrime), isEmpty);
      expect(pravidla, isEmpty);
    });

    test('⭐ zapnuto v průvodci: 2 U + 4 U do 5 min ⇒ 2 U prostřik; „Vrátit" '
        'vrátí celé načtení', () async {
      final inserted = await prvniImport();
      final marks = await applyAutoPrimeForFirstImport(
        dao: dao,
        settings: settings,
        penSerial: _serial,
        rule: const PenAutoPrimeSettings(enabled: true),
        inserted: inserted,
      );
      expect(marks, hasLength(1));
      var rows = await radky();
      expect(rows[0].amount, 2.0);
      expect(rows[0].isPrime, isTrue);
      expect(rows[1].isPrime, isFalse);
      expect(pravidla[_serial]?.enabled, isTrue,
          reason: 'pravidlo se uloží k peru',);

      final vraceno = await undoWholeAutoPrimeImport(
        marks,
        undo: (m) => undoAutoPrime(dao: dao, settings: settings, mark: m),
      );
      expect(vraceno, 1);
      rows = await radky();
      expect(rows.where((r) => r.isPrime), isEmpty);
    });
  });

  // ══════════════════════════════════════════════════════════════════════
  group('G — varování u návrhu dávky / IOB (jen zobrazení)', () {
    final ted = DateTime.utc(2026, 9, 29, 20);

    testWidgets('otevřená dávka bez velikosti < 6 h ⇒ varování', (tester) async {
      final store = PenUnknownDoseStore();
      await tester.runAsync(
        () => store.addFromScan(
          [(penSerial: _serial, timestamp: ted.subtract(const Duration(hours: 2)))],
          now: ted,
        ),
      );
      await tester.pumpWidget(
        _app(Scaffold(body: PenUnknownIobWarning(store: store, now: () => ted))),
      );
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 50));
      });
      await tester.pump();
      expect(
        find.byKey(const ValueKey<String>('pen_unknown_iob_warning')),
        findsOneWidget,
      );
      expect(find.text(_cs.penReadIobUnknownWarning(6)), findsOneWidget);
    });

    testWidgets('bez otevřené dávky (nebo starší) ⇒ nic (dnešní chování)',
        (tester) async {
      final store = PenUnknownDoseStore();
      await tester.runAsync(
        () => store.addFromScan(
          [(penSerial: _serial, timestamp: ted.subtract(const Duration(hours: 7)))],
          now: ted,
        ),
      );
      await tester.pumpWidget(
        _app(Scaffold(body: PenUnknownIobWarning(store: store, now: () => ted))),
      );
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 50));
      });
      await tester.pump();
      expect(
        find.byKey(const ValueKey<String>('pen_unknown_iob_warning')),
        findsNothing,
      );
    });
  });
}
