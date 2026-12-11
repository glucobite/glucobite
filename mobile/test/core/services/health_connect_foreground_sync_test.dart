// Health Connect → server při probuzení appky do POPŘEDÍ.
//
// PROČ tenhle soubor existuje (2026-09-07):
//   * `syncDailyToServer()` volala JEDINÁ obrazovka (Garmin/Zdraví) a jen po
//     ručním stažení prstem ⇒ kdo tam nešel, neposlal z Health Connectu ⛔ nic
//     a na dohledu svítilo „Health Connect před 149,8 h".
//   * ⛔ Opravit se to NESMÍ přesunem na pozadí: nativní vrstva balíčku
//     `health` nemá try/catch, takže její chyba SHODÍ CELÝ PROCES — a v tom
//     procesu běží monitorování s HYPO ALARMEM. Proto jen popředí, proto
//     brzda, proto se z `onBackground()` časovač ruší.
//   * Den, kdy uživatel appku neotevřel, musí dojít dodatečně — jinak zůstane
//     v datech díra, kterou už nikdo nezacelí.
//
//     cd mobile && flutter test test/core/services/health_connect_foreground_sync_test.dart
import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/health_connect_foreground_sync.dart';
import 'package:mobile/data/models/health_connect_data.dart';

/// Testovací dvojník Health Connectu + serveru. ⛔ Žádný plugin, žádná síť.
class _Fake {
  _Fake({this.dayFails = const <String>{}, this.uploadFails = const <String>{}});

  /// Dny (`yyyy-MM-dd`), na kterých „Health Connect nedá data".
  final Set<String> dayFails;

  /// Dny, které „server odmítne".
  final Set<String> uploadFails;

  final List<String> fetched = <String>[];
  final List<String> uploaded = <String>[];
  final List<int> hrBatches = <int>[];

  /// Den (`yyyy-MM-dd`) prvního bodu každé PŘIJATÉ dávky řady tepu.
  final List<String> hrDays = <String>[];

  bool hrThrows = false;

  /// Dny, pro které server řadu tepu ODMÍTNE (`false`, bez výjimky).
  Set<String> hrRejectDays = const <String>{};

  /// Kolik dávek server přijme, než začne odmítat (`null` = všechny).
  int? hrAcceptBatches;

  /// Řada tepu pro daný den (výchozí: prázdná).
  List<HRDataPoint> Function(DateTime day)? hrPoints;

  List<HRDataPoint> hrFor(DateTime day) =>
      hrPoints?.call(day) ?? const <HRDataPoint>[];

  /// Když je nastaven, `fetchDay` na něj počká — tím jde spolehlivě otestovat
  /// souběh ⛔ BEZ pevného `sleep`.
  Completer<void>? gate;

  Future<HealthConnectData?> fetchDay(DateTime day) async {
    final key = _iso(day);
    fetched.add(key);
    if (gate != null) await gate!.future;
    if (dayFails.contains(key)) return null;
    return HealthConnectData(
      date: DateTime(day.year, day.month, day.day),
      steps: 1000,
      hrTimeline: hrFor(day),
    );
  }

  Future<bool> uploadDaily(HealthConnectData data) async {
    final key = _iso(data.date);
    if (uploadFails.contains(key)) return false;
    uploaded.add(key);
    return true;
  }

  Future<bool> uploadHr(List<HRDataPoint> points) async {
    if (hrThrows) throw StateError('server 500');
    final day = _iso(points.first.timestamp);
    if (hrRejectDays.contains(day)) return false;
    if (hrAcceptBatches != null && hrBatches.length >= hrAcceptBatches!) {
      return false;
    }
    hrBatches.add(points.length);
    hrDays.add(day);
    return true;
  }
}

String _iso(DateTime d) => '${d.year.toString().padLeft(4, '0')}-'
    '${d.month.toString().padLeft(2, '0')}-'
    '${d.day.toString().padLeft(2, '0')}';

/// [n] bodů tepu v daném dni, po minutě od půlnoci (⛔ nikdy přes půlnoc —
/// 24 h po minutě je 1440, delší řady se skládají po sekundách).
List<HRDataPoint> _hr(DateTime day, int n) => List<HRDataPoint>.generate(
      n,
      (i) => HRDataPoint(
        timestamp: DateTime(day.year, day.month, day.day)
            .add(Duration(seconds: n <= 1440 ? i * 60 : i * 10)),
        heartRate: 60 + i % 40,
      ),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late DateTime now;

  HealthConnectForegroundSync build(_Fake fake) => HealthConnectForegroundSync(
        fetchDay: fake.fetchDay,
        uploadDaily: fake.uploadDaily,
        uploadHr: fake.uploadHr,
        clock: () => now,
      );

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    now = DateTime(2026, 9, 7, 10, 0);
  });

  // ────────────────────────── dnešek při probuzení ──────────────────────────

  group('dnešek', () {
    test('⭐ probuzení do popředí pošle dnešek na server', () async {
      final fake = _Fake();
      final sync = build(fake);

      expect(await sync.maybeSync(), HcSyncOutcome.synced);

      expect(fake.fetched, contains('2026-09-07'));
      expect(fake.uploaded, contains('2026-09-07'));
    });

    test('⛔ druhé probuzení do 20 minut se do Health Connectu vůbec nepodívá',
        () async {
      // Kdyby brzda nebyla, každé přepnutí okna (notifikace, fotoaparát) by
      // protočilo ⚠️ tu rizikovou nativní cestu.
      final fake = _Fake();
      final sync = build(fake);

      await sync.maybeSync();
      final afterFirst = fake.fetched.length;

      now = now.add(const Duration(minutes: 19));
      expect(await sync.maybeSync(), HcSyncOutcome.throttled);

      expect(fake.fetched.length, afterFirst,
          reason: 'brzda musí zabránit i ČTENÍ, nejen odeslání',);
    });

    test('po 20 minutách se pošle znovu', () async {
      final fake = _Fake();
      final sync = build(fake);

      await sync.maybeSync();
      now = now.add(const Duration(minutes: 20));

      expect(await sync.maybeSync(), HcSyncOutcome.synced);
      expect(fake.uploaded.where((d) => d == '2026-09-07').length, 2);
    });

    test('⭐ `force` brzdu obejde (ruční stažení prstem)', () async {
      final fake = _Fake();
      final sync = build(fake);

      await sync.maybeSync();
      expect(await sync.maybeSync(force: true), HcSyncOutcome.synced);
    });

    test('⛔ server odmítl → brzda se NEPOSUNE a příště se to zkusí znovu',
        () async {
      final fake = _Fake(uploadFails: {'2026-09-07'});
      final sync = build(fake);

      expect(await sync.maybeSync(), HcSyncOutcome.uploadFailed);

      // Hned další probuzení (bez čekání) to zkusí znovu — neúspěch se
      // ⛔ nesmí tvářit jako „hotovo, 20 minut klid".
      expect(await sync.maybeSync(), HcSyncOutcome.uploadFailed);
      expect(fake.fetched.length, 2);
    });

    test('⛔ Health Connect nedal data → brzda se NEPOSUNE', () async {
      final fake = _Fake(dayFails: {'2026-09-07'});
      final sync = build(fake);

      expect(await sync.maybeSync(), HcSyncOutcome.noData);
      expect(await sync.maybeSync(), HcSyncOutcome.noData);
      expect(fake.uploaded, isEmpty);
    });

    test('razítko z BUDOUCNOSTI (přenastavené hodiny) brzdu nezamkne napořád',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_fg_last_sync_at':
            DateTime(2027, 1, 1).millisecondsSinceEpoch,
      });
      final fake = _Fake();

      expect(await build(fake).maybeSync(), HcSyncOutcome.synced);
    });
  });

  // ──────────────────────────── řada tepu ───────────────────────────────────

  group('řada tepu', () {
    test('prázdná řada se ⛔ neposílá', () async {
      final fake = _Fake();
      await build(fake).maybeSync();
      expect(fake.hrBatches, isEmpty);
    });

    test('⭐ selhání řady tepu NESMÍ shodit denní souhrn', () async {
      final fake = _Fake()
        ..hrThrows = true
        ..gate = null;
      final sync = HealthConnectForegroundSync(
        fetchDay: (day) async {
          fake.fetched.add(_iso(day));
          return HealthConnectData(
            date: DateTime(day.year, day.month, day.day),
            steps: 1000,
            hrTimeline: [
              HRDataPoint(timestamp: day.add(const Duration(hours: 8)),
                  heartRate: 60,),
            ],
          );
        },
        uploadDaily: fake.uploadDaily,
        uploadHr: fake.uploadHr,
        clock: () => now,
      );

      expect(await sync.maybeSync(), HcSyncOutcome.synced);
      expect(fake.uploaded, contains('2026-09-07'),
          reason: 'denní souhrn je to podstatné, tep je bonus',);
    });
  });

  // ─────────── řada tepu za minulé dny + stránkování (2026-09-23) ───────────
  //
  // Do 23. 9. se řada posílala JEN za dnešek: po dni bez otevření appky se
  // souhrn doplnil, ale v grafu tepu zůstala díra napořád.

  group('řada tepu — minulé dny a stránkování', () {
    test('strop dávky = strop serverového schématu (HRBatchCreate.points)', () {
      // backend/schemas/health_connect.py: `points: List[HRPoint] = Field(max_length=2000)`.
      // Větší dávka vrátí 422 a neuloží se z ní NIC.
      expect(HealthConnectForegroundSync.defaultHrBatchSize, 2000);
    });

    test('⭐ řada tepu se pošle i za každý doplněný den', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-04',
      });
      final fake = _Fake()..hrPoints = (day) => _hr(day, 100);

      await build(fake).maybeSync();

      expect(fake.uploaded,
          ['2026-09-07', '2026-09-04', '2026-09-05', '2026-09-06'],);
      expect(fake.hrDays, ['2026-09-07', '2026-09-04', '2026-09-05', '2026-09-06'],
          reason: 'každý den, který dostal souhrn, dostal i řadu tepu',);
    });

    test('⭐ den s víc než 2000 body jde po dávkách, nic se neztratí', () async {
      final fake = _Fake()
        ..hrPoints = (day) => _iso(day) == '2026-09-07' ? _hr(day, 4500) : const <HRDataPoint>[];

      await build(fake).maybeSync();

      expect(fake.hrBatches, [2000, 2000, 500]);
      expect(fake.hrDays, ['2026-09-07', '2026-09-07', '2026-09-07']);
    });

    test('menší dávka (parametr) stránkuje stejně', () async {
      final fake = _Fake()
        ..hrPoints = (day) => _iso(day) == '2026-09-07' ? _hr(day, 250) : const <HRDataPoint>[];
      final sync = HealthConnectForegroundSync(
        fetchDay: fake.fetchDay,
        uploadDaily: fake.uploadDaily,
        uploadHr: fake.uploadHr,
        clock: () => now,
        hrBatchSize: 100,
      );

      await sync.maybeSync();

      expect(fake.hrBatches, [100, 100, 50]);
    });

    test('⛔ po odmítnuté dávce se zbytek řady NEPOSÍLÁ (server zrovna nebere)',
        () async {
      final fake = _Fake()
        ..hrAcceptBatches = 1
        // 🚤 LAMBDA MUSI BYT POSLEDNI V KASKADE. `..hrPoints = (day) => X`
        //    a hned pod tim `..neco` Dart precte jako kaskadu na VYSLEDKU te
        //    lambdy (tady na `const <HRDataPoint>[]`) — ne na `_Fake`.
        //    Chyba: „The setter … isn't defined for the type List<HRDataPoint>“.
        ..hrPoints = (day) =>
            _iso(day) == '2026-09-07' ? _hr(day, 4500) : const <HRDataPoint>[];

      expect(await build(fake).maybeSync(), HcSyncOutcome.synced,
          reason: 'souhrn odešel, řada je bonus',);
      expect(fake.hrBatches, [2000],
          reason: 'druhá dávka odmítnuta ⇒ třetí se už nezkouší',);
    });

    test('⭐ selhání řady tepu za doplněný den NESMÍ zastavit doplňování '
        'ani shodit souhrn', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-04',
      });
      final fake = _Fake()
        ..hrRejectDays = {'2026-09-05'}
        ..hrPoints = (day) => _hr(day, 100);

      expect(await build(fake).maybeSync(), HcSyncOutcome.synced);

      expect(fake.uploaded,
          ['2026-09-07', '2026-09-04', '2026-09-05', '2026-09-06'],
          reason: 'souhrny všech dnů odešly bez ohledu na řadu tepu',);
      expect(fake.hrDays, ['2026-09-07', '2026-09-04', '2026-09-06'],
          reason: 'jen řada 5. 9. chybí, ostatní dny se poslaly',);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('hc_backfilled_through_day'), '2026-09-06',
          reason: 'marker patří souhrnům, řada tepu ho nedrží',);
    });

    test('⭐ výjimka z řady tepu při doplňování — souhrny a marker jedou dál',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-05',
      });
      final fake = _Fake()
        ..hrThrows = true
        ..hrPoints = (day) => _hr(day, 100);

      expect(await build(fake).maybeSync(), HcSyncOutcome.synced);
      expect(fake.uploaded, ['2026-09-07', '2026-09-05', '2026-09-06']);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('hc_backfilled_through_day'), '2026-09-06');
    });

    test('⛔ doplnění se dál zastaví na dni, který Health Connect nedal — '
        'řada tepu za pozdější dny se ⛔ neposílá a marker stojí', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-04',
      });
      final fake = _Fake(dayFails: {'2026-09-05'})
        ..hrPoints = (day) => _hr(day, 100);

      await build(fake).maybeSync();

      expect(fake.hrDays, ['2026-09-07', '2026-09-04'],
          reason: 'za 6. 9. se nic neposlalo — smyčka skončila na 5. 9.',);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('hc_backfilled_through_day'), '2026-09-04');
    });
  });

  // ─────────────────────── doplnění zameškaných dnů ─────────────────────────

  group('doplnění mezer', () {
    test('⭐ čerstvá instalace doplní 7 uzavřených dnů + dnešek', () async {
      final fake = _Fake();

      await build(fake).maybeSync();

      expect(fake.uploaded, [
        '2026-09-07', // dnešek jde první
        '2026-08-31',
        '2026-09-01',
        '2026-09-02',
        '2026-09-03',
        '2026-09-04',
        '2026-09-05',
        '2026-09-06',
      ]);
    });

    test('⛔ dál než 7 dní se nechodí, i když je marker prehistorický',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-01-01',
      });
      final fake = _Fake();

      await build(fake).maybeSync();

      final backfilled = fake.uploaded.where((d) => d != '2026-09-07').toList();
      expect(backfilled.length, 7);
      expect(backfilled.first, '2026-08-31');
    });

    test('⭐ poslední doplněný den se pošle ZNOVU (Garmin dopisuje spánek ráno)',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-06',
      });
      final fake = _Fake();

      await build(fake).maybeSync();

      expect(fake.uploaded, ['2026-09-07', '2026-09-06'],
          reason: 'včerejšek po půlnoci ještě není hotový',);
    });

    test('dva dny bez otevření appky se doplní', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-04',
      });
      final fake = _Fake();

      await build(fake).maybeSync();

      expect(fake.uploaded,
          ['2026-09-07', '2026-09-04', '2026-09-05', '2026-09-06'],);
    });

    test('⛔ doplnění se zastaví na dni, který Health Connect nedal — '
        'a marker se neposune přes něj', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-04',
      });
      final fake = _Fake(dayFails: {'2026-09-05'});

      await build(fake).maybeSync();

      expect(fake.uploaded, ['2026-09-07', '2026-09-04']);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('hc_backfilled_through_day'), '2026-09-04');
    });

    test('doplnění má VLASTNÍ, pomalejší brzdu (6 h) — dnešek jede dál',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_backfilled_through_day': '2026-09-06',
      });
      final fake = _Fake();
      final sync = build(fake);

      await sync.maybeSync(); // dnešek + doplnění
      now = now.add(const Duration(minutes: 30));
      await sync.maybeSync(); // jen dnešek

      expect(fake.uploaded.where((d) => d == '2026-09-07').length, 2);
      expect(fake.uploaded.where((d) => d == '2026-09-06').length, 1,
          reason: 'doplnění se do 6 h ⛔ neopakuje',);

      now = now.add(const Duration(hours: 6));
      await sync.maybeSync();
      expect(fake.uploaded.where((d) => d == '2026-09-06').length, 2);
    });

    test('⛔ dnešek se do markeru doplněných dnů NEZAPISUJE '
        '(ještě neskončil)', () async {
      final fake = _Fake();
      await build(fake).maybeSync();

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('hc_backfilled_through_day'), '2026-09-06');
    });
  });

  // ──────────────── ⛔ popředí, souběh, úklid časovače ───────────────────────

  group('životní cyklus', () {
    // ⚠️ Tyhle dva testy jsou o ČASOVAČI, ⛔ ne o syncu. Brzda se schválně
    // předvyplní „právě proběhlo" ⇒ `onForeground()` skončí na `throttled`
    // a ⛔ nenechá po sobě běžet nic, co by se propsalo do dalšího testu.
    void seedThrottled() {
      SharedPreferences.setMockInitialValues(<String, Object>{
        'hc_fg_last_sync_at': now.millisecondsSinceEpoch,
        'hc_last_backfill_at': now.millisecondsSinceEpoch,
      });
    }

    test('⭐ onBackground zruší časovač — ⛔ z pozadí se HC nevolá', () {
      seedThrottled();
      final sync = build(_Fake());

      sync.onForeground();
      expect(sync.isPolling, isTrue);

      sync.onBackground();
      expect(sync.isPolling, isFalse);

      sync.dispose();
    });

    test('opakované onForeground nenasadí druhý časovač', () {
      seedThrottled();
      final sync = build(_Fake());
      sync.onForeground();
      sync.onForeground();
      expect(sync.isPolling, isTrue);
      sync.dispose();
    });

    test('⛔ souběžné volání se nespustí dvakrát', () async {
      // 🪤 Čeká se na PODMÍNKU (completer), ⛔ ne na pevný `sleep`.
      final fake = _Fake()..gate = Completer<void>();
      final sync = build(fake);

      final first = sync.maybeSync();
      // Nech první běh doběhnout až k bráně.
      await _until(() => fake.fetched.isNotEmpty);

      expect(await sync.maybeSync(), HcSyncOutcome.alreadyRunning);

      fake.gate!.complete();
      expect(await first, HcSyncOutcome.synced);
    });
  });
}

/// Počká na splnění [condition] s časovým stropem. ⛔ Žádný pevný `sleep`.
Future<void> _until(
  bool Function() condition, {
  Duration timeout = const Duration(seconds: 5),
}) async {
  final deadline = DateTime.now().add(timeout);
  while (!condition()) {
    if (DateTime.now().isAfter(deadline)) {
      throw StateError('podmínka nenastala do $timeout');
    }
    await Future<void>.delayed(Duration.zero);
  }
}
