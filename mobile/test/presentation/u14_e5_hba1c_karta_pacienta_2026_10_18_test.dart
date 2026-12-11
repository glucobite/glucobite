// ════════════════════════════════════════════════════════════════════════
// ⭐ U14 / E5 A (B15, rozhodnutí majitele 18. 10. 2026): Karta pacienta
// ukáže nejnovější HbA1c z OBOU úložišť (laboratorní hodnoty Karty pacienta
// i HbA1c z Pacientského profilu) s datem a zdrojem; žádná ⇒ „—" + důvod.
//
// Dnes (před U14) by padlo: `nejnovejsi_hba1c.dart` neexistuje a karta
// HbA1c zapsané v profilu vůbec neukáže (zkušebna U11: „karta prázdná").
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/labs/nejnovejsi_hba1c.dart';

final AppLocalizations _cs = lookupAppLocalizations(const Locale('cs'));

Hba1cRow _profil(double v, DateTime d) => Hba1cRow(
      localId: 1,
      userId: 1,
      measuredAt: d,
      value: v,
      idempotencyKey: 'h-1',
      syncStatus: 'synced',
      createdAtLocal: d,
      updatedAtLocal: d,
    );

Map<String, dynamic> _lab(String code, double v, String unit, DateTime d) =>
    <String, dynamic>{
      'id': 1,
      'test_code': code,
      'value': v,
      'unit': unit,
      'taken_at': d.toIso8601String(),
    };

void main() {
  test('jen profil (zkušebna B15) ⇒ ukáže HbA1c z profilu', () {
    final h = nejnovejsiHba1c(
      labs: const <Map<String, dynamic>>[],
      profil: _profil(6.8, DateTime(2026, 9, 12, 12)),
    )!;
    expect(h.zdroj, ZdrojHba1c.profil);
    expect(textNejnovejsihoHba1c(h, _cs),
        '6,8 % · 12. 9. 2026 · z Pacientského profilu',);
  });

  test('karta novější než profil ⇒ karta (jiné markery se ignorují)', () {
    final h = nejnovejsiHba1c(
      labs: [
        _lab('ldl', 2.1, 'mmol/L', DateTime(2026, 10, 15, 12)),
        _lab('hba1c', 7.1, '%', DateTime(2026, 10, 1, 12)),
        _lab('hba1c', 7.4, '%', DateTime(2026, 6, 1, 12)),
      ],
      profil: _profil(6.8, DateTime(2026, 9, 12, 12)),
    )!;
    expect(h.zdroj, ZdrojHba1c.kartaPacienta);
    expect(h.hodnota, 7.1);
    expect(textNejnovejsihoHba1c(h, _cs),
        '7,1 % · 1. 10. 2026 · z Karty pacienta',);
  });

  test('profil novější ⇒ profil; shoda dne ⇒ karta', () {
    final novejsiProfil = nejnovejsiHba1c(
      labs: [_lab('hba1c', 7.1, '%', DateTime(2026, 10, 1, 12))],
      profil: _profil(6.5, DateTime(2026, 10, 10, 8)),
    )!;
    expect(novejsiProfil.zdroj, ZdrojHba1c.profil);
    final shoda = nejnovejsiHba1c(
      labs: [_lab('hba1c', 7.1, '%', DateTime(2026, 10, 10, 12))],
      profil: _profil(6.5, DateTime(2026, 10, 10, 18)),
    )!;
    expect(shoda.zdroj, ZdrojHba1c.kartaPacienta);
  });

  test('jednotka se nepřepočítává (mmol/mol zůstává)', () {
    final h = nejnovejsiHba1c(
      labs: [_lab('hba1c', 53, 'mmol/mol', DateTime(2026, 10, 1, 12))],
    )!;
    expect(textNejnovejsihoHba1c(h, _cs), startsWith('53 mmol/mol · '));
  });

  test('DK11: nikde nic ⇒ „—" + důvod, ⛔ ne 0', () {
    final h = nejnovejsiHba1c(labs: const <Map<String, dynamic>>[]);
    expect(h, isNull);
    final t = textNejnovejsihoHba1c(h, _cs);
    expect(t, startsWith('—'));
    expect(t, contains('Zatím žádná hodnota HbA1c'));
    expect(t, isNot(contains('0 %')));
  });

  testWidgets('karta: profil nešel přečíst ⇒ „—" a vysvětlení, ⛔ ne „ani v '
      'profilu"', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        locale: Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: NejnovejsiHba1cKarta(hba1c: null, profilNedostupny: true),
        ),
      ),
    );
    expect(find.text('HbA1c — nejnovější hodnota'), findsOneWidget);
    expect(find.text('—'), findsOneWidget);
    expect(find.text(_cs.u14Hba1cProfilNedostupny), findsOneWidget);
    expect(find.textContaining('ani v Pacientském profilu'), findsNothing);
  });
}
