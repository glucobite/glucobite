// ════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E4 A (D3, rozhodnutí majitele 18. 10. 2026): sken pera do 30 min
// od RUČNĚ zapsané podobné dávky ⇒ dotaz „Je to tatáž dávka, kterou jste
// zapsal(a) ručně v HH:MM?". ⛔ Nic se nesloučí ani nesmaže samo.
//
// Dnes (před U14) by padlo: `dvoji_zapis_davky.dart` ani dialog neexistují;
// sken uloží dávku z pera vedle ruční a NIC neřekne (dvojí dávka v IOB).
// Po U14 projde.
// ⛔ Výpočet IOB / dávky se tu netestuje ani nemění — jen KTERÉ záznamy
// existují, a to jen výslovnou volbou.
// ════════════════════════════════════════════════════════════════════════
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart' show InsulinDose;
import 'package:mobile/core/services/dvoji_zapis_davky.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart'
    show potvrditSmazaniDavky, textDvojihoZapisu;
import 'package:mobile/presentation/utils/pen_scan_helper.dart';

final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

DateTime _t(int h, int m) => DateTime(2026, 10, 18, h, m);

InsulinDose _zPera(DateTime ts, double u, {String typ = 'rapid'}) =>
    InsulinDose(
      amount: u,
      insulinType: typ,
      insulinName: 'NovoRapid',
      timestamp: ts,
      source: 'novopen6',
      penSerial: 'FAKE-PEN-AAAA',
      idempotencyKey: 'pero-${ts.millisecondsSinceEpoch}-$u',
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  group('⭐ čisté pravidlo „podobná dávka"', () {
    bool tataz(double r, double p, {int minut = 10, String? rt, String? pt}) =>
        moznaTatazDavka(
          rucniU: r,
          rucniTyp: rt ?? 'rapid',
          rucniCas: _t(12, 0),
          peroU: p,
          peroTyp: pt ?? 'rapid',
          peroCas: _t(12, 0).add(Duration(minutes: minut)),
        );

    test('|Δ| ≤ 0,5 U a ≤ 30 min ⇒ ano', () {
      expect(tataz(4, 4), isTrue);
      expect(tataz(4, 4.5), isTrue);
      expect(tataz(4, 3.5, minut: 30), isTrue);
      expect(tataz(4, 4, minut: -30), isTrue, reason: 'pero i PŘED ručním');
    });

    test('víc než 0,5 U / 30 min / jiný typ ⇒ ne', () {
      expect(tataz(4, 4.6), isFalse);
      expect(tataz(4, 4, minut: 31), isFalse);
      expect(tataz(4, 4, rt: 'long'), isFalse);
    });

    test('typ neznámý u jedné strany ⇒ rozhoduje množství a čas', () {
      expect(tataz(4, 4, rt: ''), isTrue);
    });
  });

  group('⭐ databáze: najít / Ano / Ne / zavřeno', () {
    late AppDatabase db;
    late InsulinDoseDao dao;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dao = db.insulinDoseDao;
    });

    tearDown(() async => db.close());

    Future<void> rucni(DateTime ts, double u, {String typ = 'rapid'}) =>
        dao.insertDose(
          InsulinDosesTableCompanion.insert(
            localUuid: 'rucni-${ts.millisecondsSinceEpoch}',
            userId: 1,
            amount: u,
            insulinType: typ,
            insulinName: 'NovoRapid',
            timestamp: ts,
            source: 'manual',
            idempotencyKey: 'rucni-${ts.millisecondsSinceEpoch}',
            syncStatus: const Value('pending'),
            createdAtLocal: ts,
            updatedAtLocal: ts,
          ),
        );

    Future<InsulinDose> pero(DateTime ts, double u) async {
      final d = _zPera(ts, u);
      await dao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'uuid-${d.idempotencyKey}',
          userId: 1,
          amount: u,
          insulinType: 'rapid',
          insulinName: 'NovoRapid',
          timestamp: ts,
          source: 'novopen6',
          penSerial: Value(d.penSerial),
          idempotencyKey: d.idempotencyKey,
          syncStatus: const Value('pending'),
          createdAtLocal: ts,
          updatedAtLocal: ts,
        ),
      );
      return d;
    }

    Future<List<InsulinDoseRow>> vse() async => (await (db.select(
          db.insulinDosesTable,
        )).get())
          ..sort((a, b) => a.timestamp.compareTo(b.timestamp));

    test('ruční 4 U ve 12:00 + pero 4,5 U ve 12:20 ⇒ JEDNA dvojice', () async {
      await rucni(_t(12, 0), 4);
      await rucni(_t(9, 0), 4); // mimo okno
      final p = await pero(_t(12, 20), 4.5);
      final k = await najdiDvojiZapisy(dao: dao, noveZPera: [p]);
      expect(k, hasLength(1));
      expect(k.single.rucni.timestamp, _t(12, 0));
      expect(k.single.pero.idempotencyKey, p.idempotencyKey);
    });

    test('ruční jiné množství (> 0,5 U) ⇒ žádný dotaz', () async {
      await rucni(_t(12, 0), 4);
      final p = await pero(_t(12, 10), 5);
      expect(await najdiDvojiZapisy(dao: dao, noveZPera: [p]), isEmpty);
    });

    test('prostřik označený automaticky (vyloučený klíč) ⇒ žádný dotaz',
        () async {
      await rucni(_t(12, 0), 2);
      final p = await pero(_t(12, 1), 2);
      expect(
        await najdiDvojiZapisy(
          dao: dao,
          noveZPera: [p],
          vyloucitKlice: {p.idempotencyKey},
        ),
        isEmpty,
      );
    });

    test('„Ano, je to tatáž" + v potvrzení „Zrušit" ⇒ NIC se nezmění',
        () async {
      await rucni(_t(12, 0), 4);
      final p = await pero(_t(12, 5), 4);
      final k = (await najdiDvojiZapisy(dao: dao, noveZPera: [p])).single;
      final prefs = await SharedPreferences.getInstance();
      var dotazano = 0;
      final smazano = await provedOdpovedDvojiZapisu(
        dao: dao,
        prefs: prefs,
        kandidat: k,
        odpoved: DvojiZapisOdpoved.tataz,
        potvrditSmazani: () async {
          dotazano++;
          return false;
        },
      );
      expect(dotazano, 1, reason: 'otevře EXISTUJÍCÍ potvrzení smazání');
      expect(smazano, isFalse);
      expect((await vse()).where((x) => !x.isDeleted), hasLength(2));
    });

    test('✅ „Ano, je to tatáž" + „Smazat" ⇒ ruční smazaný EXISTUJÍCÍ cestou, '
        'pero zůstává', () async {
      await rucni(_t(12, 0), 4);
      final p = await pero(_t(12, 5), 4);
      final k = (await najdiDvojiZapisy(dao: dao, noveZPera: [p])).single;
      final prefs = await SharedPreferences.getInstance();
      final smazano = await provedOdpovedDvojiZapisu(
        dao: dao,
        prefs: prefs,
        kandidat: k,
        odpoved: DvojiZapisOdpoved.tataz,
        potvrditSmazani: () async => true,
      );
      expect(smazano, isTrue);
      final rows = await vse();
      expect(rows, hasLength(2), reason: 'tombstone — řádek zůstává do syncu');
      final r = rows.firstWhere((x) => x.source == 'manual');
      final pr = rows.firstWhere((x) => x.source == 'novopen6');
      expect(r.isDeleted, isTrue);
      expect(r.syncStatus, InsulinDoseDao.stavCekaSmazani);
      expect(pr.isDeleted, isFalse);
    });

    test('„Ne, jsou to dvě dávky" ⇒ obě zůstanou, příště se už neptá', () async {
      await rucni(_t(12, 0), 4);
      final p = await pero(_t(12, 5), 4);
      final k = (await najdiDvojiZapisy(dao: dao, noveZPera: [p])).single;
      final prefs = await SharedPreferences.getInstance();
      expect(
        await provedOdpovedDvojiZapisu(
          dao: dao,
          prefs: prefs,
          kandidat: k,
          odpoved: DvojiZapisOdpoved.dveDavky,
          potvrditSmazani: () async => fail('⛔ „Ne" nesmí nabízet smazání'),
        ),
        isFalse,
      );
      expect((await vse()).where((x) => !x.isDeleted), hasLength(2));
      final dve = DvojiZapisVolby.dveDavky(prefs);
      expect(dve, contains(k.klic));
      expect(
        await najdiDvojiZapisy(dao: dao, noveZPera: [p], dveDavky: dve),
        isEmpty,
      );
      expect(nevyreseneDvojiZapisy(await vse(), dveDavky: dve), isEmpty,
          reason: 'zodpovězená dvojice se v historii nezvýrazní',);
    });

    test('dialog zavřen bez volby ⇒ obě zůstanou a historie dvojici zvýrazní',
        () async {
      await rucni(_t(12, 0), 4);
      final p = await pero(_t(12, 5), 4);
      final k = (await najdiDvojiZapisy(dao: dao, noveZPera: [p])).single;
      final prefs = await SharedPreferences.getInstance();
      expect(
        await provedOdpovedDvojiZapisu(
          dao: dao,
          prefs: prefs,
          kandidat: k,
          odpoved: null,
          potvrditSmazani: () async => fail('⛔ zavřeno = nic se nenabízí'),
        ),
        isFalse,
      );
      final rows = await vse();
      expect(rows.where((x) => !x.isDeleted), hasLength(2));
      final zvyrazneni = nevyreseneDvojiZapisy(rows);
      expect(zvyrazneni, hasLength(2), reason: 'oba řádky dvojice');
      final rucniRow = rows.firstWhere((x) => x.source == 'manual');
      expect(
        textDvojihoZapisu(
          localId: rucniRow.localId,
          dvojiZapis: zvyrazneni,
          l10n: _cs,
        ),
        _cs.u14DvojiZapisHistorie,
      );
    });
  });

  group('⭐ dialog (UX)', () {
    final k = DvojiZapisKandidat(
      rucni: InsulinDoseRow(
        localId: 1,
        localUuid: 'rucni-1',
        userId: 1,
        amount: 4,
        insulinType: 'rapid',
        insulinName: 'NovoRapid',
        timestamp: _t(12, 0),
        source: 'manual',
        idempotencyKey: 'rucni-1',
        syncStatus: 'pending',
        createdAtLocal: _t(12, 0),
        updatedAtLocal: _t(12, 0),
        isDeleted: false,
        isPrime: false,
      ),
      pero: _zPera(_t(12, 7), 4.5),
    );

    Future<DvojiZapisOdpoved?> otevri(
      WidgetTester tester,
      Future<void> Function() akce,
    ) async {
      DvojiZapisOdpoved? vysledek;
      var hotovo = false;
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Builder(
            builder: (ctx) => Scaffold(
              body: TextButton(
                onPressed: () async {
                  vysledek = await ukazDotazDvojiZapis(ctx, k);
                  hotovo = true;
                },
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('otevřít'));
      await tester.pumpAndSettle();
      expect(
        find.text('Je to tatáž dávka jako ruční záznam v 12:00?'),
        findsOneWidget,
      );
      expect(find.textContaining('z pera: 4,5 U v 12:07'), findsOneWidget);
      await akce();
      await tester.pumpAndSettle();
      expect(hotovo, isTrue);
      return vysledek;
    }

    testWidgets('„Ano, je to tatáž" ⇒ tataz', (tester) async {
      final v = await otevri(
        tester,
        () => tester.tap(find.byKey(const Key('u14_dvoji_zapis_ano'))),
      );
      expect(v, DvojiZapisOdpoved.tataz);
    });

    testWidgets('„Ne, jsou to dvě dávky" ⇒ dveDavky', (tester) async {
      final v = await otevri(
        tester,
        () => tester.tap(find.byKey(const Key('u14_dvoji_zapis_ne'))),
      );
      expect(v, DvojiZapisOdpoved.dveDavky);
    });

    testWidgets('EXISTUJÍCÍ potvrzení smazání: „Zrušit" ⇒ false, „Smazat" ⇒ true',
        (tester) async {
      final vysledky = <bool>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (ctx) => Scaffold(
              body: TextButton(
                onPressed: () async =>
                    vysledky.add(await potvrditSmazaniDavky(ctx)),
                child: const Text('smazat?'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('smazat?'));
      await tester.pumpAndSettle();
      expect(find.text('Smazat inzulín?'), findsOneWidget);
      await tester.tap(find.text('Zrušit'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('smazat?'));
      await tester.pumpAndSettle();
      await tester.tap(
        find.byKey(const Key('potvrzeni_smazani_davky_smazat')),
      );
      await tester.pumpAndSettle();
      expect(vysledky, <bool>[false, true]);
    });

    testWidgets('klepnutí mimo dialog ⇒ null (nic se nerozhodne)',
        (tester) async {
      final v = await otevri(
        tester,
        () => tester.tapAt(const Offset(5, 5)),
      );
      expect(v, isNull);
    });
  });
}
