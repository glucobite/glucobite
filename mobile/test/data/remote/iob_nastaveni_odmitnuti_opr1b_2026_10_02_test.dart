// ════════════════════════════════════════════════════════════════════════
// 🪤 OPR-1b (2. 10. 2026, brána G5 při nasazení 1.36.0) — odmítnuté
// nastavení aktivního inzulinu (422) musí v appce ukázat KONKRÉTNÍ důvod.
//
// Server (`backend/main.py` `http_exception_handler`) balí slovníkový
// `detail` do klíče `error`: `{"error": {"kod", "zprava", "chyby"},
// "status_code": 422}`. Appka četla jen `detail` ⇒ místo „Doba působení
// … mimo meze" ukázala obecné „iob_parametry_neplatne".
//
// Proti kódu PŘED opravou padá test „tvar serveru (error)"; ostatní jsou
// pojistky (starý tvar `detail`, rozbalený tvar, prázdné tělo).
//
//     cd mobile && flutter test test/data/remote/iob_nastaveni_odmitnuti_opr1b_2026_10_02_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/iob_nastaveni_api_client.dart';

const Map<String, Object?> _obsah = <String, Object?>{
  'kod': 'iob_parametry_neplatne',
  'zprava': 'Doba působení 200 min je mimo meze 240–540 min.',
  'chyby': <Object?>[
    <String, Object?>{
      'kod': 'dia_mimo_meze',
      'insulin_subtype': 'fiasp',
      'zprava': 'Doba působení 200 min je mimo meze 240–540 min.',
    },
  ],
};

void main() {
  test('tvar serveru (error) ⇒ konkrétní důvod a kód_2026_10_02', () {
    final o = IobNastaveniApiClient.odmitnutiZOdpovedi(
      <String, Object?>{'error': _obsah, 'status_code': 422},
    );
    expect(o.kody, <String>['dia_mimo_meze']);
    expect(o.zprava, contains('mimo meze'));
    expect(o.zprava, isNot('iob_parametry_neplatne'));
  });

  test('pojistka: starý tvar (detail) dál funguje_2026_10_02', () {
    final o = IobNastaveniApiClient.odmitnutiZOdpovedi(
      <String, Object?>{'detail': _obsah},
    );
    expect(o.kody, <String>['dia_mimo_meze']);
  });

  test('pojistka: rozbalený tvar (pole přímo v těle)_2026_10_02', () {
    final o = IobNastaveniApiClient.odmitnutiZOdpovedi(
      <String, Object?>{..._obsah, 'status_code': 422},
    );
    expect(o.kody, <String>['dia_mimo_meze']);
  });

  test('pojistka: prázdné tělo ⇒ obecný kód, ne pád_2026_10_02', () {
    final o = IobNastaveniApiClient.odmitnutiZOdpovedi(null);
    expect(o.zprava, 'iob_parametry_neplatne');
    expect(o.kody, isEmpty);
  });
}
