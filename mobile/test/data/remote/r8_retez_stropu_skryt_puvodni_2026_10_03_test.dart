import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/bolus_calculator_api_client.dart';

/// ⭐ R8 (OPR-2, K1, 3. 10. 2026) — při řetězu stropů G1 + G2 se v boxu
/// „Dávku srazil bezpečnostní strop" ⛔ neukáže přeškrtnuté „z X U" (číslo
/// před stropy), dokud uživatel neklepne „Ukázat spočtenou dávku" — stejně
/// jako u samotného stropu aktivního inzulinu (B2.1).
///
/// Dnes spadne: `stropAktivnihoInzulinuVRetezu` neexistuje a karta skrývala
/// „z X U" jen u SAMOTNÉHO G2 (`jenStropAktivnihoInzulinu`). Modelová situace:
/// výpočet 50 U, G1 30 U, G2 (IOB 5, TDD 40) 11 U.
Map<String, dynamic> _event(String g, double z, double na) =>
    <String, dynamic>{'guardrail': g, 'kind': 'cap', 'from_u': z, 'to_u': na};

Map<String, dynamic> _dl(List<Map<String, dynamic>> events) =>
    <String, dynamic>{
      'limited': true,
      'adjusted': false,
      'warned': false,
      'changed': true,
      'severity': 'critical',
      'original_dose': 50.0,
      'final_dose': 11.0,
      'events': events,
      'message': 'x',
    };

void main() {
  test('G1 + G2 ⇒ strop aktivního inzulinu v řetězu_2026_10_03', () {
    final dl = DoseLimitedInfo.fromJson(
      _dl(<Map<String, dynamic>>[
        _event('G1_max_dose_cap', 50, 30),
        _event('G2_kombiob_limit', 30, 11),
      ]),
    );
    expect(dl.stropAktivnihoInzulinuVRetezu, isTrue);
    expect(dl.jenStropAktivnihoInzulinu, isFalse); // dnešní getter beze změny
  });

  test('samotný G1 ⇒ ne (číslo „z X U" zůstává vidět)_2026_10_03', () {
    final dl = DoseLimitedInfo.fromJson(
      _dl(<Map<String, dynamic>>[
        _event('G1_max_dose_cap', 50, 30),
      ]),
    );
    expect(dl.stropAktivnihoInzulinuVRetezu, isFalse);
  });

  test('karta skrývá „z X U" podle řetězu, ne jen samotného G2_2026_10_03',
      () {
    final src = File('lib/presentation/widgets/meal_insight_card.dart')
        .readAsStringSync();
    expect(
      src,
      contains('skrytPuvodni: s.doseLimited!.stropAktivnihoInzulinuVRetezu'),
    );
  });
}
