/// 🖊️💉 1153 (28. 10. 2026): výměna náplně pera s JINÝM typem inzulinu.
///
/// 🗣️ Majitel 25. 9. 2026 (BACKLOG „PO AUDITU" B): načtu pero → vyměním
/// náplň → v appce přehodím typ inzulinu pera → načtu pero znovu. Co se stane
/// s dávkami, které už v appce jsou? ⭐ Očekávání: **staré dávky si nechají
/// původní typ** (byly podané starým inzulinem); nový typ jen nové dávce.
///
/// ⛔ JEN TEST CHOVÁNÍ — `importPenScanDoses` se nemění (identita dávek:
/// klíč pero + minuta + jednotky, typ v něm není).
///
/// ⭐ K-RUN-1 (29. 10. 2026, majitel „za me ano"): záložní párování v okně
/// ±90 s už NEporovnává typ — stará dávka přečtená přes hranici minuty
/// (7:00:59 → 7:01:00, jiný klíč) se po přepnutí typu pera nesmí uložit
/// znovu. Dnes spadne (5 řádků) → po opravě projde (4 řádky).
library;

import 'package:drift/drift.dart' show DatabaseConnection;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart';
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/presentation/utils/pen_scan_helper.dart';
import 'package:mobile/utils/iob_calculator.dart';

const _serial = 'FAKE-PEN-1153';

DateTime _t(int h, int m, int s) => DateTime.utc(2026, 10, 28, h, m, s);

InsulinDose _davka(
  DateTime ts,
  double u, {
  required String typ,
  required String jmeno,
  String? podtyp,
}) =>
    InsulinDose(
      amount: u,
      insulinType: typ,
      insulinName: jmeno,
      insulinSubtype: podtyp,
      timestamp: ts,
      source: 'novopen6',
      penSerial: _serial,
      idempotencyKey: NovoPen6NfcDriver.idempotencyKeyFor(
        penSerial: _serial,
        timestamp: ts,
        units: u,
      ),
    );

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
  tearDown(() => db.close());

  Future<PenScanImportResult> naskenuj(List<InsulinDose> d) =>
      importPenScanDoses(dao: db.insulinDoseDao, doses: d, userId: 1);

  Future<List<InsulinDoseRow>> radky() => db.insulinDoseDao.getByTimeRange(
        from: DateTime.utc(2026, 10, 27),
        to: DateTime.utc(2026, 10, 29),
      );

  final pred = [(_t(7, 0, 10), 4.0), (_t(12, 5, 30), 6.0), (_t(18, 40, 5), 5.0)];

  test('vymena_naplne_novorapid_na_fiasp_stare_davky_si_nechaji_typ_2026_10_28',
      () async {
    // 1) Sken PŘED výměnou (NovoRapid).
    final r1 = await naskenuj([
      for (final p in pred)
        _davka(p.$1, p.$2, typ: 'rapid', jmeno: 'NovoRapid', podtyp: 'novorapid'),
    ]);
    expect(r1.newCount, 3);

    // 2) Výměna náplně, pero přepnuté na Fiasp. 3) Sken: paměť pera vrací
    // STARÉ dávky (s jitterem 1 s) + jednu NOVOU — vše už s typem Fiasp.
    final r2 = await naskenuj([
      _davka(_t(20, 15, 0), 3, typ: 'rapid', jmeno: 'Fiasp', podtyp: 'fiasp'),
      for (final p in pred)
        _davka(
          p.$1.add(const Duration(seconds: 1)),
          p.$2,
          typ: 'rapid',
          jmeno: 'Fiasp',
          podtyp: 'fiasp',
        ),
    ]);
    expect(r2.newCount, 1, reason: 'jen dávka po výměně je nová');
    expect(r2.dupCount, 3, reason: 'staré dávky se poznají jako známé');

    final vse = await radky();
    expect(vse, hasLength(4), reason: '⛔ žádné zdvojení starých dávek');
    for (final r in vse) {
      if (r.timestamp.isAtSameMomentAs(_t(20, 15, 0))) {
        expect(r.insulinName, 'Fiasp');
        expect(r.insulinSubtype, 'fiasp');
      } else {
        expect(r.insulinName, 'NovoRapid', reason: '⭐ starý typ zůstává');
        expect(r.insulinSubtype, 'novorapid');
      }
    }
  });

  test('vymena_naplne_rychly_na_bazal_presny_klic_typ_nemeni_2026_10_28',
      () async {
    await naskenuj([
      for (final p in pred)
        _davka(p.$1, p.$2, typ: 'rapid', jmeno: 'NovoRapid'),
    ]);
    // Pero přepnuté na bazál; stará paměť se přečte se stejnou minutou
    // (stejný klíč pero + minuta + U) ⇒ známé dávky, typ se jim NEpřepíše.
    final r2 = await naskenuj([
      _davka(_t(21, 0, 0), 10, typ: 'long', jmeno: 'Tresiba'),
      for (final p in pred) _davka(p.$1, p.$2, typ: 'long', jmeno: 'Tresiba'),
    ]);
    expect(r2.newCount, 1);
    final vse = await radky();
    expect(vse, hasLength(4));
    expect(
      vse.where((r) => r.insulinType == 'rapid').length,
      3,
      reason: '⭐ staré dávky dál rychlý inzulin (IOB je dál počítá)',
    );
    expect(vse.where((r) => r.insulinType == 'long').single.amount, 10);
  });

  // ⭐ K-RUN-1: první stará dávka těsně před koncem minuty — v novém skenu
  // (jitter +1 s) spadne do DALŠÍ minuty ⇒ jiný klíč; ostatní stejná minuta.
  final hranice = [(_t(7, 0, 59), 4.0), (_t(12, 5, 30), 6.0), (_t(18, 40, 5), 5.0)];

  test('k_run_1_rychly_na_bazal_pres_hranici_minuty_bez_zdvojeni_2026_10_29',
      () async {
    await naskenuj([
      for (final p in hranice)
        _davka(p.$1, p.$2, typ: 'rapid', jmeno: 'NovoRapid', podtyp: 'novorapid'),
    ]);
    final iobPred = IobCalculator.calculateIobPresne(
      await radky(),
      now: _t(7, 30, 0),
    );

    // Pero přepnuté na bazál; paměť vrací staré dávky (+1 s) + jednu novou.
    final r2 = await naskenuj([
      _davka(_t(21, 0, 0), 10, typ: 'long', jmeno: 'Tresiba'),
      for (final p in hranice)
        _davka(
          p.$1.add(const Duration(seconds: 1)),
          p.$2,
          typ: 'long',
          jmeno: 'Tresiba',
        ),
    ]);
    expect(r2.newCount, 1, reason: 'jen nová bazální dávka');
    expect(r2.dupCount, 3);

    final vse = await radky();
    expect(vse, hasLength(4), reason: '⛔ stará dávka se nesmí uložit znovu');
    final rychle = vse.where((r) => r.insulinType == 'rapid').toList();
    expect(rychle, hasLength(3), reason: '⭐ staré dávky si nechají typ');
    expect(rychle.map((r) => r.insulinName).toSet(), {'NovoRapid'});
    expect(
      rychle.any((r) => r.timestamp.isAtSameMomentAs(_t(7, 0, 59))),
      isTrue,
      reason: 'původní řádek 7:00:59 zůstává beze změny',
    );
    expect(vse.where((r) => r.insulinType == 'long').single.amount, 10);
    expect(
      IobCalculator.calculateIobPresne(vse, now: _t(7, 30, 0)),
      iobPred,
      reason: 'IOB (rychlý) nezdvojený',
    );
  });

  test('k_run_1_bazal_na_rychly_pres_hranici_minuty_iob_nezdvojeny_2026_10_29',
      () async {
    await naskenuj([
      for (final p in hranice) _davka(p.$1, p.$2, typ: 'long', jmeno: 'Tresiba'),
    ]);

    // Pero přepnuté na rychlý; stará paměť (+1 s) + jedna nová rychlá dávka.
    final r2 = await naskenuj([
      _davka(_t(7, 20, 0), 2, typ: 'rapid', jmeno: 'NovoRapid', podtyp: 'novorapid'),
      for (final p in hranice)
        _davka(
          p.$1.add(const Duration(seconds: 1)),
          p.$2,
          typ: 'rapid',
          jmeno: 'NovoRapid',
          podtyp: 'novorapid',
        ),
    ]);
    expect(r2.newCount, 1, reason: 'jen nová rychlá dávka 7:20');

    final vse = await radky();
    expect(vse, hasLength(4), reason: '⛔ bazál se nesmí uložit znovu jako rychlý');
    expect(
      vse.where((r) => r.insulinType == 'long'),
      hasLength(3),
      reason: '⭐ staré dávky dál bazál',
    );
    final rychla = vse.where((r) => r.insulinType == 'rapid').single;
    expect(rychla.amount, 2);
    expect(rychla.timestamp.isAtSameMomentAs(_t(7, 20, 0)), isTrue);

    // IOB = jen nová rychlá dávka (bazál 4 U z 7:00 se do IOB nepočítá).
    final jenNova =
        vse.where((r) => r.timestamp.isAtSameMomentAs(_t(7, 20, 0))).toList();
    expect(
      IobCalculator.calculateIobPresne(vse, now: _t(7, 30, 0)),
      IobCalculator.calculateIobPresne(jenNova, now: _t(7, 30, 0)),
      reason: 'IOB nezdvojený o přečtenou bazální dávku',
    );
  });
}
