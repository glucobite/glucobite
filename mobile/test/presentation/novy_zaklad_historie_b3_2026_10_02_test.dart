import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/data/remote/bolus_calculator_api_client.dart';

/// ⭐ B3 (medicínský audit 2026-10, M-003 + M-004, 2. 10. 2026): nový
/// základ „Z historie" NANEČISTO. Server posílá
/// `breakdown.historie_novy_zaklad` (medián části „jídlo" bez korekce
/// a aktivního inzulinu z historie); karta ho ukáže jen jako šedý řádek.
/// ⛔ Dávka ani předvyplnění se nemění (B4 až po souhlasu majitele).
///
/// PŘED ZMĚNOU PADAJÍ (dnes spadne → po opravě projde): třída
/// `HistorieNovyZaklad`, pole `BreakdownInfo.historieNovyZaklad`
/// a `MealInsightCard.textNovyZaklad` neexistovaly (kompilace).
///
///     cd mobile && flutter test test/presentation/novy_zaklad_historie_b3_2026_10_02_test.dart
void main() {
  group('B3 nový základ nanečisto', () {
    test('breakdown načte historie_novy_zaklad_2026_10_02', () {
      final b = BreakdownInfo.fromJson(const <String, dynamic>{
        'meal_dose': 6.0,
        'historie_novy_zaklad': <String, dynamic>{
          'zaklad_u': 5.0,
          'davka_jidlo_u': 7.5,
          'pocet': 5,
          'vyrazeno': 1,
          'bez_rozpadu': 2,
          'nanecisto': true,
        },
      });
      final z = b.historieNovyZaklad!;
      expect(z.zakladU, 5.0);
      expect(z.davkaJidloU, 7.5);
      expect(z.pocet, 5);
      expect(z.vyrazeno, 1);
      expect(z.bezRozpadu, 2);
      // dávka k jídlu (rozpis) se nemění
      expect(b.mealDose, 6.0);
    });

    test('starý server bez pole ⇒ null, žádná chyba_2026_10_02', () {
      final b = BreakdownInfo.fromJson(const <String, dynamic>{
        'meal_dose': 6.0,
      });
      expect(b.historieNovyZaklad, isNull);
      final b2 = BreakdownInfo.fromJson(const <String, dynamic>{
        'historie_novy_zaklad': null,
      });
      expect(b2.historieNovyZaklad, isNull);
    });

    // 🟡 C2 = K-PN2 (noc 3. 10. 2026; změna existujícího testu k potvrzení):
    // testy „text šedého řádku za dnešní porci" a „bez čísla se řádek
    // neukáže" (funkce `MealInsightCard.textNovyZaklad`) nahrazeny — šedý
    // řádek se z karty dávky schoval (majitel 2. 10.: ano). Načtení pole ze
    // serveru (testy výš) zůstává — číslo je pro dotaz 8.
    test('karta dávky šedý řádek nanečisto neukazuje_2026_10_03', () {
      final src = File('lib/presentation/widgets/meal_insight_card.dart')
          .readAsStringSync();
      expect(src, isNot(contains('bolus_historie_novy_zaklad')));
      expect(src, isNot(contains('textNovyZaklad(')));
      expect(src, isNot(contains("'Zkušebně — nový výpočet")));
    });
  });
}
