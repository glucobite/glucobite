// RUN8 B8-M (majitel 5. 11. 2026, rozhodnutí 8a): výchozí interval
// darování dat = 1 DEN — sjednoceno s kódem serveru (migrace 0109,
// `server_default 1`). Dřív appka měla `kDonationDefaultInterval = 7`.
//
// „Dnes spadne": `kDonationDefaultInterval` = 7 ⇒ stav bez intervalu
// ze serveru vede na 7 dní a průvodce startuje na 7.
// ⛔ Povolené volby 1 / 7 / 30 se NEMĚNÍ; uložený interval stávajícího
// dárce se nepřepisuje.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/donation_models.dart';

void main() {
  test('výchozí interval = 1 den (jako server)_2026_11_05', () {
    expect(kDonationDefaultInterval, 1);
    expect(kDonationWizardInterval, kDonationDefaultInterval);
  });

  test('povolené volby zůstávají 1 / 7 / 30_2026_11_05', () {
    expect(kDonationIntervals, <int>[1, 7, 30]);
  });

  test('server interval neuvedl ⇒ 1 den; uložený 7 / 30 zůstává_2026_11_05',
      () {
    expect(DonationStatus.fromJson(<String, Object?>{}).vychoziInterval, 1);
    for (final ulozeny in <int>[1, 7, 30]) {
      final s = DonationStatus.fromJson(<String, Object?>{
        'settings': <String, Object?>{'interval_days': ulozeny},
      });
      expect(s.vychoziInterval, ulozeny);
    }
  });

  test('průvodce předvybírá výchozí interval (1 den)_2026_11_05', () {
    final zdroj = File(
      'lib/presentation/pages/darovani/darovani_pruvodce_page.dart',
    ).readAsStringSync();
    expect(zdroj, contains('int _interval = kDonationDefaultInterval;'));
  });
}
