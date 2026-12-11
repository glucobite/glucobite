/// ════════════════════════════════════════════════════════════════════════
/// V5-OPRAVY (26. 9. 2026) — nálezy nezávislé revize vlny V5 (mobil).
///
///   L3  fronta sync: raw UPDATE přes `customStatement` Drift streamům
///       NEohlásí ⇒ ikona „vyžaduje pozornost" se po selhání položky
///       neobnovila; hranice 7 dní se počítala jen v `initState`.
///   L4  vazby dávek (M30) drží `attempts = 0` ⇒ podmínka `attempts > 0`
///       je jako „nejde odeslat" nikdy neukázala.
///   L8  „Otevřít historii záznamů" pushovala druhou instanci kořene větve.
///   V1O-1  „Později" u výzvy k prioritnímu senzoru přežilo přepnutí účtu.
///
/// PROČ BY TO NA KÓDU PŘED OPRAVOU SPADLO — u každé skupiny v komentáři.
///
///     cd mobile && flutter test test/data/v5_opravy_2026_09_26_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:async';
import 'dart:io';

import 'package:drift/drift.dart' show DatabaseConnection;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/presentation/widgets/pending_sync_indicator.dart';

/// Přihlásí se k [SyncQueueDao.watchVyzadujePozornost], počká na PRVNÍ
/// (prázdnou) emisi, provede [zapis] a vrátí první NEprázdnou emisi.
/// ⛔ Stream, kterému zápis nikdo neohlásí, se už nepřepočítá ⇒ timeout.
Future<List<SyncQueueRow>> _poZapisu(
  SyncQueueDao dao,
  DateTime ted,
  Future<void> Function() zapis,
) async {
  final prvni = Completer<int>();
  final neprazdne = Completer<List<SyncQueueRow>>();
  final sub = dao.watchVyzadujePozornost(ted: ted).listen((r) {
    if (!prvni.isCompleted) prvni.complete(r.length);
    if (r.isNotEmpty && !neprazdne.isCompleted) neprazdne.complete(r);
  });
  try {
    expect(await prvni.future, 0, reason: 'před zápisem nic nevyžaduje pozornost');
    await zapis();
    return await neprazdne.future.timeout(const Duration(seconds: 2));
  } finally {
    await sub.cancel();
  }
}

void main() {
  late AppDatabase db;

  setUp(() {
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
  });

  tearDown(() async {
    await db.close();
  });

  Future<int> polozka(String uuid, {String typ = 'meal_event'}) =>
      db.syncQueueDao.enqueue(
        entityType: typ,
        entityLocalUuid: uuid,
        operation: 'create',
      );

  // ───────────────────────────────────────────────────────────────── L3
  // Dnes by spadlo: `markAttempt` / `zaznamenatVypadek` / `markDeadLetter`
  // / `zaznamenatPrechodnouChybu` psaly přes `customStatement` ⇒ Drift
  // stream nepřepočítal ⇒ `_poZapisu` skončí TimeoutException.
  group('L3 — zápis selhání obnoví stream „vyžaduje pozornost"', () {
    final zaTyden = DateTime.now().add(const Duration(days: 8));

    test('markAttempt', () async {
      final id = await polozka('l3-a');
      final r = await _poZapisu(
        db.syncQueueDao,
        zaTyden,
        () => db.syncQueueDao.markAttempt(id: id, error: 'HTTP 403'),
      );
      expect(r.single.entityLocalUuid, 'l3-a');
    });

    test('zaznamenatVypadek', () async {
      final id = await polozka('l3-b');
      final r = await _poZapisu(
        db.syncQueueDao,
        zaTyden,
        () => db.syncQueueDao.zaznamenatVypadek(id: id, error: 'HTTP 503'),
      );
      expect(SyncPozornost.z(r).nejdeOdeslat, 1);
    });

    test('markDeadLetter', () async {
      final id = await polozka('l3-c');
      final r = await _poZapisu(
        // hranice nehraje roli — dead-letter se ukáže hned
        db.syncQueueDao,
        DateTime.now(),
        () => db.syncQueueDao.markDeadLetter(id: id, error: 'HTTP 422'),
      );
      expect(r.single.attempts, SyncQueueDao.maxSyncAttempts);
    });

    test('ikona zakládá stream znovu (časovač + návrat do popředí)', () {
      // Dnes by spadlo: `obnovaHranice` neexistuje (nekompiluje se)
      // a stream se zakládal jen v `initState`.
      expect(
        SyncPozornostIkona.obnovaHranice,
        lessThanOrEqualTo(const Duration(hours: 1)),
      );
      final s = File('lib/presentation/widgets/pending_sync_indicator.dart')
          .readAsStringSync();
      expect(s, contains('AppLifecycleState.resumed'));
      expect(s, contains('Timer.periodic('));
    });
  });

  // ───────────────────────────────────────────────────────────────── L4
  // Dnes by spadlo: podmínka `attempts > 0` ⇒ vazba s `attempts = 0`
  // se nevrátí (`isEmpty`), resp. `_poZapisu` skončí timeoutem.
  group('L4 — vazba dávky (attempts = 0) se ukáže jako „nejde odeslat"', () {
    test('přechodná chyba > 7 dní ⇒ ⚠ nejde odeslat (⛔ nesmazaná)',
        () async {
      final dao = db.syncQueueDao;
      final id = await polozka('vazba-1', typ: 'insulin_dose_link');
      final zaTyden = DateTime.now().add(const Duration(days: 8));
      final r = await _poZapisu(
        dao,
        zaTyden,
        () => dao.zaznamenatPrechodnouChybu(id: id, error: 'HTTP 503'),
      );
      expect(r.single.attempts, 0, reason: 'M30: vazba se do pokusů nepočítá');
      expect(SyncPozornost.z(r).nejdeOdeslat, 1);

      // Po 1 dni ještě ne — a nic se nemaže.
      final zitra = DateTime.now().add(const Duration(days: 1));
      expect(await dao.watchVyzadujePozornost(ted: zitra).first, isEmpty);
      expect(
        (await dao.getAllQueued()).map((q) => q.entityLocalUuid),
        contains('vazba-1'),
      );
    });

    test('položka bez pokusu (čerstvě zařazená) se neukáže', () async {
      await polozka('nova');
      final zaTyden = DateTime.now().add(const Duration(days: 8));
      expect(
        await db.syncQueueDao.watchVyzadujePozornost(ted: zaTyden).first,
        isEmpty,
      );
    });
  });

  // ───────────────────────────────────────────────────────────────── L8
  group('L8 — historie záznamů = kořen větve ⇒ goNamed', () {
    test('odkaz na Deník přepíná větev, katalog se pushuje', () {
      // Dnes by spadlo: `jdi` volalo pro obě cesty `context.pushNamed`.
      final s = File('lib/presentation/widgets/pending_sync_indicator.dart')
          .readAsStringSync();
      expect(s, contains("if (route == 'record-history')"));
      expect(s, contains('context.goNamed(route);'));
      expect(s, contains("jdi('record-history')"));
      expect(s, contains("jdi('meals-catalog')"));
    });
  });

  // ─────────────────────────────────────────────────────────────── V1O-1
  group('V1O-1 — „Později" výzvy k prioritnímu senzoru je osobní', () {
    test('klíč odložení je v úklidu při přepnutí účtu', () {
      // Dnes by spadlo: `prefsOsobni` klíč `cgm_priority_prompt_snooze_until`
      // neobsahoval ⇒ účet B zdědil „Později" účtu A (až 24 h jen řádek).
      expect(
        AccountSwitchCleanup.prefsOsobni,
        contains(CgmPriorityPrompt.prefSnoozeUntilKey),
      );
      expect(
        AccountSwitchCleanup.prefsZarizeni,
        isNot(contains(CgmPriorityPrompt.prefSnoozeUntilKey)),
      );
    });
  });
}
