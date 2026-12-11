/// ════════════════════════════════════════════════════════════════════════
/// 💡 RUN6-IOB-BOLUS (3. 11. 2026) — „poslední bolus před X h Y min" pod IOB.
///
/// Majitel 1. 11.: pod číslem IOB informace, kdy byl píchnutý poslední bolus
/// (jako ciferník hodinek). Stejný výběr jako `last_bolus_ago_s`
/// (backend `_newest_dose_age_seconds(insulin_type="rapid")`): jen rychlý
/// inzulin, ⛔ smazané, ⛔ prostřik, ⛔ v budoucnu. DK11: nic ⇒ „nevíme".
///
/// Dnes (před opravou) řádek ani dotaz neexistují ⇒ test nejde přeložit.
/// ⛔ Jen zobrazení — IOB ani výpočet dávky se nemění.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/posledni_bolus_radek.dart';

final DateTime _ted = DateTime.utc(2026, 11, 3, 12);

InsulinDoseRow _davka(
  int id,
  DateTime t, {
  String typ = 'rapid',
  bool prostrik = false,
  bool smazana = false,
}) {
  return InsulinDoseRow(
    localId: id,
    localUuid: 'uuid-$id',
    userId: 1,
    amount: 4,
    insulinType: typ,
    insulinName: 'NovoRapid',
    timestamp: t,
    source: 'manual',
    idempotencyKey: 'idem-$id',
    isPrime: prostrik,
    isDeleted: smazana,
    syncStatus: 'synced',
    createdAtLocal: t,
    updatedAtLocal: t,
  );
}

Future<void> _pumpRadek(
  WidgetTester tester,
  Stream<List<InsulinDoseRow>> Function() zdroj,
) async {
  await tester.pumpWidget(
    MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(
        body: PosledniBolusRadek(zdroj: zdroj, ted: () => _ted),
      ),
    ),
  );
  await tester.pump();
  await tester.pump();
}

String _textRadku(WidgetTester tester) =>
    tester.widget<Text>(find.byKey(PosledniBolusRadek.klic)).data!;

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));

  group('RUN6-IOB-BOLUS text', () {
    test('posledni_bolus_format_jako_cifernik_2026_11_03', () {
      String t(Duration d) => textPoslednihoBolusu(cs, _ted.subtract(d), _ted);
      expect(t(const Duration(seconds: 30)), 'Poslední bolus: právě teď');
      expect(t(const Duration(minutes: 20)), 'Poslední bolus před 20 min');
      expect(
        t(const Duration(hours: 2, minutes: 15)),
        'Poslední bolus před 2 h 15 min',
      );
      expect(t(const Duration(hours: 25)), 'Poslední bolus před 1 dnem');
      expect(t(const Duration(days: 3, hours: 1)), 'Poslední bolus před 3 dny');
    });

    test('zadny_bolus_rekne_nevime_ne_nula_2026_11_03', () {
      final text = textPoslednihoBolusu(cs, null, _ted);
      expect(text, contains('nevíme'));
      expect(text, isNot(contains('0 min')));
    });

    test('vyber_jako_last_bolus_ago_s_2026_11_03', () {
      final davky = [
        // od nejnovější (jako dotaz)
        _davka(1, _ted.add(const Duration(minutes: 10))), // v budoucnu
        _davka(2, _ted.subtract(const Duration(minutes: 5)), prostrik: true),
        _davka(3, _ted.subtract(const Duration(minutes: 8)), smazana: true),
        _davka(4, _ted.subtract(const Duration(minutes: 9)), typ: 'long'),
        _davka(5, _ted.subtract(const Duration(minutes: 40))),
      ];
      expect(
        casPoslednihoBolusu(davky, _ted),
        _ted.subtract(const Duration(minutes: 40)),
      );
      expect(casPoslednihoBolusu(davky.take(4).toList(), _ted), isNull);
    });
  });

  group('RUN6-IOB-BOLUS řádek', () {
    testWidgets('radek_ukaze_cas_posledniho_bolusu_2026_11_03',
        (tester) async {
      await _pumpRadek(
        tester,
        () => Stream.value([
          _davka(1, _ted.subtract(const Duration(hours: 1, minutes: 5))),
        ]),
      );
      expect(_textRadku(tester), 'Poslední bolus před 1 h 5 min');
    });

    testWidgets('radek_bez_davek_rekne_nevime_2026_11_03', (tester) async {
      await _pumpRadek(tester, () => Stream.value(const <InsulinDoseRow>[]));
      expect(_textRadku(tester), cs.posledniBolusZadnyZaznam);
    });

    testWidgets('radek_chyba_cteni_rekne_nevime_2026_11_03', (tester) async {
      await _pumpRadek(
        tester,
        () => Stream<List<InsulinDoseRow>>.error(StateError('db')),
      );
      expect(_textRadku(tester), cs.posledniBolusNelzeNacist);
    });
  });

  group('RUN6-IOB-BOLUS dotaz', () {
    late AppDatabase db;
    late InsulinDoseDao dao;

    setUp(() {
      db = AppDatabase.forTesting(
        DatabaseConnection(
          NativeDatabase.memory(),
          closeStreamsSynchronously: true,
        ),
      );
      dao = InsulinDoseDao(db);
    });

    tearDown(() => db.close());

    Future<void> vloz(
      String klic,
      DateTime ts, {
      String typ = 'rapid',
      bool prostrik = false,
      bool smazana = false,
    }) =>
        dao.insertDose(
          InsulinDosesTableCompanion.insert(
            localUuid: 'uuid-$klic',
            userId: 1,
            amount: 3,
            insulinType: typ,
            insulinName: 'NovoRapid',
            timestamp: ts,
            source: 'manual',
            idempotencyKey: klic,
            isPrime: Value(prostrik),
            isDeleted: Value(smazana),
            createdAtLocal: ts,
            updatedAtLocal: ts,
          ),
        );

    test('dotaz_vynecha_prostrik_smazane_a_dlouhy_2026_11_03', () async {
      await vloz('a', _ted.subtract(const Duration(hours: 3)));
      await vloz('b', _ted.subtract(const Duration(hours: 1)), prostrik: true);
      await vloz('c', _ted.subtract(const Duration(hours: 1)), smazana: true);
      await vloz('d', _ted.subtract(const Duration(minutes: 30)), typ: 'long');
      final radky = await dao.watchPosledniRychleDavky().first;
      expect(radky.map((r) => r.localUuid), ['uuid-a']);
      expect(
        casPoslednihoBolusu(radky, _ted)!.isAtSameMomentAs(
          _ted.subtract(const Duration(hours: 3)),
        ),
        isTrue,
      );
    });
  });
}
