import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/exact_alarm_scheduler.dart';
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart';

/// ⭐ OPR-1 bod 2 (NOC-B11-01, kontrola noční větve 2. 10. 2026) —
/// smazání nebo oprava dávky, která zrušila dnešní připomínku, zrušení vrátí.
///
/// Modelová situace: připomínka bazálu 10 U ve 22:00, ve 21:00 omylem
/// zapsáno 10 U (připomínka zrušena), ve 21:10 dávka smazána.
///
/// „Dnes spadne → po opravě projde": před OPR-1 `poZmeneDavky`,
/// `poZmeneDavkyRadkuBezpecne`, `ZruseniPripominky.idDavky` ani
/// `VysledekZmenyDavky` neexistovaly (nekompiluje se) a klíč
/// `insulin_dose_reminder_cancelled_date` po smazání zůstal ⇒ ve 22:00 nic
/// a Přehled dál „✔ Dávka 10 U zapsána…". Po opravě projde.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  const s = InsulinDoseReminderService.notifId;
  final pripominka = DateTime(2026, 10, 2, 22, 0);
  final zitra = DateTime(2026, 10, 3, 22, 0);
  final v2100 = DateTime(2026, 10, 2, 21, 0);
  final v2110 = DateTime(2026, 10, 2, 21, 10);

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  /// Připomínka zapnutá: bazál 10 U ve 22:00, budíky nasazené v 18:00.
  Future<SharedPreferences> zapnuta(_FakeGateway gw) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(InsulinDoseReminderService.kEnabled, true);
    await prefs.setInt(InsulinDoseReminderService.kHour, 22);
    await prefs.setInt(InsulinDoseReminderService.kMinute, 0);
    await prefs.setDouble(InsulinDoseReminderService.kUnits, 10);
    await prefs.setString(InsulinDoseReminderService.kType, 'long');
    await InsulinDoseReminderService.ensureAlarmArmed(
      prefs,
      gateway: gw,
      now: DateTime(2026, 10, 2, 18, 0),
    );
    expect(gw.scheduled[s], pripominka, reason: 'dnešní budík nasazený');
    return prefs;
  }

  /// Zápis 10 U bazálu ve [cas] s identitou [id] (zruší připomínku).
  Future<bool> zapis(
    SharedPreferences prefs,
    _FakeGateway gw, {
    required DateTime cas,
    required String id,
  }) =>
      InsulinDoseReminderService.poUlozeniDavky(
        prefs,
        typ: 'long',
        cas: cas,
        jednotky: 10,
        gateway: gw,
        now: cas.add(const Duration(minutes: 1)),
        idDavky: id,
      );

  DavkaProPripominku davka(String id, DateTime cas, {String typ = 'long'}) =>
      (id: id, typ: typ, pero: null, cas: cas, jednotky: 10.0);

  group('OPR-1 bod 2 — smazání / oprava dávky vrátí zrušení připomínky', () {
    test('připomínka 22:00, zápis 10 U ve 21:00, smazání ve 21:10 ⇒ klíč '
        'pryč a budík dnes 22:00_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);
      expect(gw.scheduled[s], zitra, reason: 'po zápisu série od zítřka');

      final v = await InsulinDoseReminderService.poZmeneDavky(
        prefs,
        idDavky: 'k1',
        puvodniCas: v2100,
        puvodniJednotky: 10,
        // Smazaná dávka v dnešních už není.
        nactiDnesniDavky: () async => const <DavkaProPripominku>[],
        gateway: gw,
        now: v2110,
      );

      expect(v, VysledekZmenyDavky.vraceno);
      expect(prefs.getString(InsulinDoseReminderService.kZrusenoDnes), isNull);
      expect(
        InsulinDoseReminderService.dnesniZrusena(prefs, v2110),
        isFalse,
        reason: 'řádek na Přehledu zmizí',
      );
      expect(gw.scheduled[s], pripominka, reason: 'budík zase dnes ve 22:00');
      expect(
        InsulinDoseReminderService.nextFireAt(prefs, v2110),
        pripominka,
      );
    });

    test('oprava času dávky 21:00 → 17:00 (mimo okno) ⇒ zrušení vráceno'
        '_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);

      final v = await InsulinDoseReminderService.poZmeneDavky(
        prefs,
        idDavky: 'k1',
        puvodniCas: v2100,
        puvodniJednotky: 10,
        // Opravená dávka má nový čas 17:00.
        nactiDnesniDavky: () async => <DavkaProPripominku>[
          davka('k1', DateTime(2026, 10, 2, 17, 0)),
        ],
        gateway: gw,
        now: v2110,
      );

      expect(v, VysledekZmenyDavky.vraceno);
      expect(prefs.getString(InsulinDoseReminderService.kZrusenoDnes), isNull);
      expect(gw.scheduled[s], pripominka);
    });

    test('oprava typu dávky long → rapid ⇒ zrušení vráceno_2026_10_02',
        () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);

      final v = await InsulinDoseReminderService.poZmeneDavky(
        prefs,
        idDavky: 'k1',
        puvodniCas: v2100,
        puvodniJednotky: 10,
        nactiDnesniDavky: () async => <DavkaProPripominku>[
          davka('k1', v2100, typ: 'rapid'),
        ],
        gateway: gw,
        now: v2110,
      );

      expect(v, VysledekZmenyDavky.vraceno);
      expect(gw.scheduled[s], pripominka);
    });

    test('dvě dávky v okně, smazaná jen jedna ⇒ zrušení zůstane (převede se '
        'na tu druhou)_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);
      // Druhá dávka ve 21:30 — zrušení už platí (první platí).
      expect(
        await zapis(prefs, gw, cas: DateTime(2026, 10, 2, 21, 30), id: 'k2'),
        isFalse,
      );

      final v = await InsulinDoseReminderService.poZmeneDavky(
        prefs,
        idDavky: 'k1',
        puvodniCas: v2100,
        puvodniJednotky: 10,
        nactiDnesniDavky: () async => <DavkaProPripominku>[
          davka('k2', DateTime(2026, 10, 2, 21, 30)),
        ],
        gateway: gw,
        now: DateTime(2026, 10, 2, 21, 40),
      );

      expect(v, VysledekZmenyDavky.prevedeno);
      final z = InsulinDoseReminderService.dnesniZruseni(
        prefs,
        DateTime(2026, 10, 2, 21, 40),
      );
      expect(z, isNotNull, reason: 'zrušení zůstává');
      expect(z!.idDavky, 'k2');
      expect(z.casDavky, DateTime(2026, 10, 2, 21, 30));
      expect(gw.scheduled[s], zitra, reason: 'budík dál od zítřka');
    });

    test('smazání JINÉ dávky (ne té, která rušila) ⇒ nic_2026_10_02',
        () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);

      final v = await InsulinDoseReminderService.poZmeneDavky(
        prefs,
        idDavky: 'jina',
        puvodniCas: v2100,
        puvodniJednotky: 10,
        nactiDnesniDavky: () async => const <DavkaProPripominku>[],
        gateway: gw,
        now: v2110,
      );

      expect(v, VysledekZmenyDavky.nic);
      expect(InsulinDoseReminderService.dnesniZrusena(prefs, v2110), isTrue);
      expect(gw.scheduled[s], zitra);
    });

    test('po čase připomínky (22:10) ⇒ nic se nevrací_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);

      final v = await InsulinDoseReminderService.poZmeneDavky(
        prefs,
        idDavky: 'k1',
        puvodniCas: v2100,
        puvodniJednotky: 10,
        nactiDnesniDavky: () async => const <DavkaProPripominku>[],
        gateway: gw,
        now: DateTime(2026, 10, 2, 22, 10),
      );

      expect(v, VysledekZmenyDavky.nic);
      expect(
        prefs.getString(InsulinDoseReminderService.kZrusenoDnes),
        isNotNull,
      );
    });

    test('starý záznam bez id ⇒ pozná se podle času a jednotek_2026_10_02',
        () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      // Záznam z verze před OPR-1 (bez „id").
      await prefs.setString(
        InsulinDoseReminderService.kZrusenoDnes,
        ZruseniPripominky(
          den: InsulinDoseReminderService.dayKey(v2100),
          casDavky: v2100,
          jednotky: 10,
          hodina: 22,
          minuta: 0,
          typ: 'long',
        ).doJson(),
      );
      expect(
        prefs.getString(InsulinDoseReminderService.kZrusenoDnes),
        isNot(contains('"id"')),
      );

      // Jiné jednotky ⇒ jiná dávka ⇒ nic.
      expect(
        await InsulinDoseReminderService.poZmeneDavky(
          prefs,
          idDavky: 'k1',
          puvodniCas: v2100,
          puvodniJednotky: 4,
          nactiDnesniDavky: () async => const <DavkaProPripominku>[],
          gateway: gw,
          now: v2110,
        ),
        VysledekZmenyDavky.nic,
      );
      // Shoda času (databáze ukládá na sekundy) i jednotek ⇒ vráceno.
      expect(
        await InsulinDoseReminderService.poZmeneDavky(
          prefs,
          idDavky: 'k1',
          puvodniCas: v2100.add(const Duration(milliseconds: 400)),
          puvodniJednotky: 10,
          nactiDnesniDavky: () async => const <DavkaProPripominku>[],
          gateway: gw,
          now: v2110,
        ),
        VysledekZmenyDavky.vraceno,
      );
      expect(gw.scheduled[s], pripominka);
    });

    test('bezpečný obal nikdy nehází (chyba čtení dávek)_2026_10_02',
        () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);
      await expectLater(
        InsulinDoseReminderService.poZmeneDavkyBezpecne(
          idDavky: 'k1',
          puvodniCas: v2100,
          puvodniJednotky: 10,
          nactiDnesniDavky: () async => throw StateError('DB nedostupná'),
          gateway: gw,
          now: v2110,
        ),
        completes,
      );
      // Při chybě se nic nevrací (zůstává dnešní stav).
      expect(InsulinDoseReminderService.dnesniZrusena(prefs, v2110), isTrue);
    });
  });

  group('OPR-1 bod 2 — skutečná cesta: smazání z historie (Drift)', () {
    late AppDatabase db;

    setUp(() {
      db = AppDatabase.forTesting(NativeDatabase.memory());
    });

    tearDown(() async {
      await db.close();
    });

    test('ruční smazání dávky z historie ⇒ zrušení vráceno, budík dnes'
        '_2026_10_02', () async {
      final gw = _FakeGateway();
      final prefs = await zapnuta(gw);
      final dao = db.insulinDoseDao;
      await dao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'k1',
          userId: 1,
          amount: 10,
          insulinType: 'long',
          insulinName: 'Pomalý',
          timestamp: v2100,
          source: 'manual',
          idempotencyKey: 'k1',
          createdAtLocal: v2100,
          updatedAtLocal: v2100,
        ),
      );
      expect(await zapis(prefs, gw, cas: v2100, id: 'k1'), isTrue);
      final radek = (await dao.findByIdempotencyKey('k1'))!;

      await dao.markDeletedLocally(radek.localId);
      await InsulinDoseReminderService.poZmeneDavkyRadkuBezpecne(
        dao,
        radek,
        gateway: gw,
        now: v2110,
      );

      expect(prefs.getString(InsulinDoseReminderService.kZrusenoDnes), isNull);
      expect(gw.scheduled[s], pripominka);
    });

    test('smazatDavkuZHistorie s vrácením nehází a dávku smaže (dávka mimo '
        'dnešek)_2026_10_02', () async {
      final dao = db.insulinDoseDao;
      final vcera = DateTime.now().subtract(const Duration(days: 2));
      await dao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'k-stara',
          userId: 1,
          amount: 10,
          insulinType: 'long',
          insulinName: 'Pomalý',
          timestamp: vcera,
          source: 'manual',
          idempotencyKey: 'k-stara',
          createdAtLocal: vcera,
          updatedAtLocal: vcera,
        ),
      );
      final radek = (await dao.findByIdempotencyKey('k-stara'))!;
      await smazatDavkuZHistorie(dao: dao, dose: radek);
      final po = await dao.findByIdempotencyKey('k-stara');
      expect(po!.isDeleted, isTrue, reason: 'smazání proběhlo');
    });
  });
}

class _FakeGateway implements NotificationGateway {
  _FakeGateway();

  final List<int> shown = <int>[];
  final List<int> cancelled = <int>[];
  final Map<int, DateTime> scheduled = <int, DateTime>{};

  @override
  Future<void> show(int id, NotificationSpec spec) async {
    shown.add(id);
  }

  @override
  Future<bool> scheduleExact(
    int id,
    DateTime fireAt,
    NotificationSpec spec,
  ) async {
    scheduled[id] = fireAt;
    return true;
  }

  @override
  Future<void> cancel(int id) async {
    cancelled.add(id);
    scheduled.remove(id);
  }

  @override
  Future<Set<int>?> pendingAlarmIds() async => scheduled.keys.toSet();
}
