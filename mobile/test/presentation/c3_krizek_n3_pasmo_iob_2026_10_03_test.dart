import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/utils/upozorneni_korekce.dart';
import 'package:mobile/presentation/widgets/upozorneni_korekce_box.dart';

/// ⭐ C3 = K-PN3 (kontrola po nasazení 2. 10. 2026; noc 3. 10.) — křížek rad
/// ke korekci na Přehledu: schovaná rada N3 („ještě ti působí X U") se ukáže
/// znovu po NOVÉ velké dávce (aktivní inzulin vystoupá do vyššího pásma po
/// 1 U). Pokles aktivního inzulinu ji neobnoví.
///
/// Dnes spadne: N3 měla klíč jen `n3` ⇒ po schování a nové dávce (0,6 U →
/// 4,2 U) zůstala schovaná, dokud aktivní inzulin úplně nevyprchal.
/// N2 (pokles): skrytí se zapomene, když pokles skončí (pojistka).
UpozorneniKorekce _n3(double iob) =>
    UpozorneniKorekce(UpozorneniKorekceKod.n3, iobU: iob);

const _n2 = UpozorneniKorekce(UpozorneniKorekceKod.n2);

void main() {
  setUp(SkryteRadyKorekce.reset);

  test('schovaná N3 + nová velká dávka ⇒ rada znovu vidět_2026_10_03', () {
    SkryteRadyKorekce.skryj(<UpozorneniKorekce>[_n3(0.6)]);
    expect(SkryteRadyKorekce.viditelne(<UpozorneniKorekce>[_n3(0.6)]), isEmpty);
    final po = SkryteRadyKorekce.viditelne(<UpozorneniKorekce>[_n3(4.2)]);
    expect(po.single.kod, UpozorneniKorekceKod.n3);
  });

  test('aktivní inzulin klesá ⇒ N3 zůstane schovaná_2026_10_03', () {
    SkryteRadyKorekce.skryj(<UpozorneniKorekce>[_n3(2.4)]);
    expect(SkryteRadyKorekce.viditelne(<UpozorneniKorekce>[_n3(1.8)]), isEmpty);
    expect(SkryteRadyKorekce.viditelne(<UpozorneniKorekce>[_n3(2.9)]), isEmpty);
  });

  test('N2: pokles skončí a začne znovu ⇒ rada vidět_2026_10_03', () {
    SkryteRadyKorekce.skryj(<UpozorneniKorekce>[_n2]);
    expect(SkryteRadyKorekce.viditelne(<UpozorneniKorekce>[_n2]), isEmpty);
    SkryteRadyKorekce.viditelne(<UpozorneniKorekce>[]); // pokles skončil
    expect(SkryteRadyKorekce.viditelne(<UpozorneniKorekce>[_n2]), hasLength(1));
  });
}
