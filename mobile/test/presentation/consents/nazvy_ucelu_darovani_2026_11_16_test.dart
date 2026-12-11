// 16. 11. 2026: „Souhlasy se změnily“ ukazovaly technické klíče darování.
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/models/consent_info.dart';

void main() {
  test('darování má lidský název (žádný technický klíč)_2026_11_16', () {
    expect(kNazvyUcelu['data_donation'], 'Darování dat pro výzkum');
    expect(
      kNazvyUcelu['data_donation_cycle'],
      'Darování údajů o cyklu a těhotenství',
    );
    for (final n in kNazvyUcelu.values) {
      expect(n.contains('_'), isFalse, reason: n);
    }
  });
}
