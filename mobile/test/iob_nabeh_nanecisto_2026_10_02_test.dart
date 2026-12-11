// ⭐ B30.2 fáze 1 (medicínský audit 2026-10, O6; 2. 10. 2026) — 🔬 odhad
// náběhu inzulinu z vlastních dat, NANEČISTO: jen zobrazení, žádné
// „Použít", chybějící údaj = „nevím" (DK11), nikdy 0.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/iob_nabeh_api_client.dart';
import 'package:mobile/presentation/pages/settings/iob_nabeh_karta.dart';

Map<String, dynamic> _json({
  String stav = 'navrh',
  int? fit = 50,
  int? od = 45,
  int? ddo = 55,
  int? navrh = 65,
  bool rucni = false,
}) =>
    <String, dynamic>{
      'insulin_subtype': 'novorapid',
      'stav': stav,
      'duvod': 'rychlejsi_nabeh',
      'dia_min': 300,
      'peak_aktualni_min': 75,
      'zdroj_nastaveni': 'migrace',
      'n_korekci': 18,
      'n_dni': 12,
      'nabeh_fit_min': fit,
      'interval_od_min': od,
      'interval_do_min': ddo,
      'navrh_min': navrh,
      'rucni_nastaveni': rucni,
      'min_korekci': 15,
      'min_dni': 10,
      'spocitano': '2026-10-02T03:00:00+00:00',
      'verze_vypoctu': 'b30.2-f1-v1',
    };

void main() {
  group('B30.2 f1 — parser odpovědi', () {
    test('odhad_se_nacte_vcetne_null_hodnot_2026_10_02', () {
      final o = IobNabehOdhad.fromJson(
        _json(stav: 'malo_dat', fit: null, od: null, ddo: null, navrh: null),
      )!;
      expect(o.stav, 'malo_dat');
      expect(o.nabehFitMin, isNull);
      expect(o.navrhMin, isNull);
      expect(o.nKorekci, 18);
    });

    test('vadna_polozka_se_preskoci_2026_10_02', () {
      final r = IobNabehOdpoved.fromJson(<String, dynamic>{
        'dostupne': true,
        'odhady': <Object?>[
          _json(),
          <String, dynamic>{'stav': 'navrh'},
          'nesmysl',
        ],
      });
      expect(r.dostupne, isTrue);
      expect(r.odhady, hasLength(1));
      expect(r.pro('novorapid')?.nabehFitMin, 50);
      expect(r.pro('fiasp'), isNull);
    });

    test('neni_objekt_je_nedostupne_2026_10_02', () {
      final r = IobNabehOdpoved.fromJson(null);
      expect(r.dostupne, isFalse);
      expect(r.odhady, isEmpty);
    });
  });

  group('B30.2 f1 — texty karty', () {
    test('navrh_jen_informace_bez_zmeny_2026_10_02', () {
      final t = textyNabehu(IobNabehOdhad.fromJson(_json()), jazyk: 'cs')
          .join('\n');
      expect(t, contains('🔬'));
      expect(t, contains('~50 min'));
      expect(t, contains('45–55'));
      expect(t, contains('75 min'));
      expect(t, contains('65 min'));
      expect(t, contains('nic nemění'));
      expect(t, contains('Výpočet dávky ani aktivního inzulinu se tím nemění.'));
    });

    test('malo_dat_rika_nevim_a_kolik_chybi_ne_nulu_2026_10_02', () {
      final t = textyNabehu(
        IobNabehOdhad.fromJson(
          _json(stav: 'malo_dat', fit: null, od: null, ddo: null, navrh: null),
        ),
        jazyk: 'cs',
      ).join('\n');
      expect(t, contains('Zatím nevím'));
      expect(t, contains('aspoň 15 z 10'));
      expect(t, isNot(contains('~0 min')));
    });

    test('chyba_nacteni_je_nevim_2026_10_02', () {
      final t = textyNabehu(null, jazyk: 'cs', chyba: true).join('\n');
      expect(t, contains('nevím'));
    });

    test('bez_odhadu_pro_inzulin_2026_10_02', () {
      final t = textyNabehu(null, jazyk: 'en').join('\n');
      expect(t, contains('No estimate'));
    });

    test('rucni_nastaveni_se_neprepise_2026_10_02', () {
      final t = textyNabehu(
        IobNabehOdhad.fromJson(_json(rucni: true)),
        jazyk: 'cs',
      ).join('\n');
      expect(t, contains('nikdy nepřepíše'));
    });
  });

  testWidgets('karta_bez_lokalizaci_a_bez_tlacitka_pouzit_2026_10_02',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: IobNabehKarta(odhad: IobNabehOdhad.fromJson(_json())),
        ),
      ),
    );
    expect(find.byKey(IobNabehKarta.kartaKey), findsOneWidget);
    expect(find.textContaining('🔬'), findsOneWidget);
    // Fáze 1: žádná akce (nabídka „Použít / Ponechat" je až fáze 2).
    expect(find.byType(FilledButton), findsNothing);
    expect(find.byType(OutlinedButton), findsNothing);
    expect(find.byType(TextButton), findsNothing);
  });
}
