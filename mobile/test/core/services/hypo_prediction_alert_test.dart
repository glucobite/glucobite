// ⛔⛔ REGRESNÍ TESTY K PROVOZNÍMU INCIDENTU 7. 9. 2026.
//
// Modelový případ: v 8:06 dorazilo při glykémii **10,0 mmol/L**:
//   „🔴 POZOR: predikce hypo **-0.2** za ~30 min! … Doporučení: **~14 g**
//    rychlých sacharidů"
// ⇒ ⛔ fyzikálně nemožné číslo a ⛔ doporučení jíst cukr člověku, který je
// vysoko. Opravu majitel výslovně schválil (citace v hlavičce
// `lib/core/services/hypo_prediction_alert.dart`).
//
// ⭐ DVĚ VĚCI, KTERÉ TYHLE TESTY HLÍDAJÍ ZÁROVEŇ — a druhá je důležitější:
//   1. ⛔ v notifikaci není vymyšlené číslo ani vymyšlená gramáž,
//   2. ⛔ **poplach se tím NESMĚL umlčet.** Umlčený užitečný poplach by byl
//      HORŠÍ chyba než ta původní (viz `docs/CLAUDE-KNOWLEDGE-GOTCHAS.md`:
//      „NEŽ ZTLUMÍŠ ‚OTRAVNÝ' POPLACH, ZEPTEJ SE, JESTLI NEMÁ PRAVDU").
//
// 🪤 Testy jsou ZÁMĚRNĚ synchronní a čistě výpočetní — ⛔ žádný `sleep`,
//    žádný timer, žádné čekání na čas. Není na co čekat.
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/hypo_prediction_alert.dart';

// Hodnoty odpovídají produkčnímu volání v `background_cgm_service.dart`
// (`PrefKeys.defaultLowThreshold` / `PrefKeys.defaultRisingThreshold`).
const double kHypo = 3.9;
const double kCarbsGate = 6.5;

HypoPredictionAlert? build({
  required double current,
  required double rate,
  double? iob,
  double hypoThreshold = kHypo,
  double carbsGate = kCarbsGate,
}) =>
    HypoPredictionAlert.build(
      current: current,
      ratePerMin: rate,
      iob: iob,
      hypoThreshold: hypoThreshold,
      carbsAdviceMaxMmol: carbsGate,
    );

/// Jakékoli záporné číslo v textu (⛔ `—` je em dash, ten se nechytá).
final negativeNumber = RegExp(r'-\s*\d');

void main() {
  group('⛔ provozní případ 7. 9. 2026 (10,0 mmol/L, -0,33/min)', () {
    // Starý kód: 10.0 + (-0.33 * 30) = 0.1 → titulek „-0.2"/„0.1"
    //            a (3.9 - 0.1) / 0.3 ≈ 13 → clamp → **14 g**.
    final alert = build(current: 10, rate: -0.33, iob: 2)!;

    test('⭐ poplach POŘÁD dorazí — ⛔ neumlčeli jsme ho', () {
      expect(
        build(current: 10, rate: -0.33, iob: 2),
        isNotNull,
        reason: 'prudký pokles je užitečné varování, ruší se jen fabulace',
      );
    });

    test('⛔ žádné číslo predikce se neukáže', () {
      expect(alert.shownPrediction, isNull);
      expect(alert.title, isNot(contains('0.1')));
      expect(alert.title, isNot(contains('0,1')));
      expect(alert.title, matches(RegExp(r'^[^0-9]*$')));
    });

    test('⛔ nikde v textu není záporné číslo', () {
      expect(alert.title, isNot(matches(negativeNumber)));
      expect(alert.body, isNot(matches(negativeNumber)));
    });

    test('⛔ žádná gramáž — ani těch původních 14 g', () {
      expect(alert.carbsGrams, isNull);
      expect(alert.body, isNot(contains('14')));
      expect(alert.body, isNot(contains('rychlých sacharidů')));
    });

    test('⭐ důvod je vysoká glykémie (10,0 > 6,5), ne nespolehlivý odhad', () {
      expect(alert.suppressReason, 'high_glucose');
    });

    test('⭐ titulek varuje slovy a je naléhavý', () {
      expect(alert.urgent, isTrue);
      expect(alert.title, contains('prudký pokles'));
      expect(alert.body, contains('Aktuálně: 10,0 mmol/L'));
      expect(alert.body, contains('IOB: 2,0 U'));
      // ⭐ Naměřená rychlost SMÍ zaznít — na rozdíl od predikce z ní odvozené.
      expect(alert.body, contains('0,33 mmol/L/min'));
    });

    test('⭐ surová predikce se DÁL loguje (kvůli zpětnému vyhodnocení)', () {
      expect(alert.rawPrediction, closeTo(0.1, 0.001));
      expect(alert.shownPrediction, isNull);
    });
  });

  group('⭐ protipól: skutečná hrozící hypo se NESMÍ umlčet', () {
    final alert = build(current: 5.2, rate: -0.05, iob: 1.5)!;

    test('dorazí i s číslem i s gramáží (jako dřív)', () {
      expect(alert.shownPrediction, isNotNull);
      expect(alert.shownPrediction!, closeTo(3.7, 0.001));
      expect(alert.carbsGrams, isNotNull);
      expect(alert.suppressReason, isNull);
      expect(
        alert.title,
        contains(
          alert.shownPrediction!.toStringAsFixed(1).replaceAll('.', ','),
        ),
      );
      expect(alert.body, contains('rychlých sacharidů'));
    });

    test('mírný pokles = ⛔ NENÍ „červený" titulek', () {
      expect(alert.urgent, isFalse);
      expect(alert.title, contains('CGM klesá'));
    });
  });

  group('podlaha zobrazitelnosti (2,2 mmol/L = dolní mez senzorů)', () {
    test('⭐ konstanta je 2,2 — dolní mez Dexcomu i Libre', () {
      expect(HypoPredictionAlert.minPlausibleMmol, 2.2);
    });

    test('predikce nad podlahou → číslo SE ukáže', () {
      // 6.0 − 0.125×30 = 2.25
      final a = build(current: 6, rate: -0.125)!;
      expect(a.shownPrediction, isNotNull);
      expect(a.carbsGrams, isNotNull);
      expect(a.urgent, isTrue, reason: 'pod 3,0 je titulek červený');
    });

    test('⛔ predikce pod podlahou → číslo ANI gramáž, i při nízké glykémii',
        () {
      // 6.0 − 0.15×30 ≈ 1.5 ⇒ starý kód by řekl „~8 g" z nesmyslného čísla.
      final a = build(current: 6, rate: -0.15)!;
      expect(a.shownPrediction, isNull);
      expect(a.carbsGrams, isNull);
      expect(a.suppressReason, 'unreliable_prediction');
      expect(a.urgent, isTrue);
      expect(a.body, contains('Změřte se'));
    });
  });

  group('mez pro doporučení sacharidů', () {
    test('⛔ nad mezí: číslo se ukáže, gramáž NE', () {
      // 8.0 − 0.15×30 ≈ 3.5 → zobrazitelné, ale 8,0 > 6,5.
      final a = build(current: 8, rate: -0.15)!;
      expect(a.shownPrediction, isNotNull);
      expect(a.carbsGrams, isNull);
      expect(a.suppressReason, 'high_glucose');
      expect(a.body, contains('6,5 mmol/L'));
    });

    test('⭐ mez je UŽIVATELOVA — vyšší práh ⇒ gramáž zase je', () {
      final a = build(current: 8, rate: -0.15, carbsGate: 9)!;
      expect(a.carbsGrams, isNotNull);
      expect(a.suppressReason, isNull);
    });

    test('⭐ hranice je ostrá: přesně na prahu se gramáž JEŠTĚ ukáže', () {
      final a = build(current: 6.5, rate: -0.1)!;
      expect(a.suppressReason, isNot('high_glucose'));
    });
  });

  test('⛔ gramáž už nemůže vyskočit — v zobrazitelném okně vyjde 5–6 g', () {
    // Starý strop `clamp(5, 40)` byl dosažitelný VÝHRADNĚ přes vymyšlené
    // číslo (40 g by potřebovalo predikci −8,1 mmol/L). Tenhle test to
    // uzavírá: v celém legálním rozsahu predikce vyjde 5 nebo 6 g.
    for (var target = 2.2; target < kHypo; target += 0.05) {
      // rate −0.05/min ⇒ pokles o 1,5 za 30 min; drží `current` pod mezí 6,5.
      final a = build(current: target + 1.5, rate: -0.05)!;
      expect(a.carbsGrams, isNotNull, reason: 'predikce ${a.rawPrediction}');
      expect(a.carbsGrams, inInclusiveRange(5, 6),
          reason: 'predikce ${a.rawPrediction} → ${a.carbsGrams} g',);
    }
  });

  group('kdy se NEHLÁSÍ nic', () {
    test('predikce nad mezí hypoglykémie', () {
      expect(build(current: 6, rate: -0.02), isNull);
    });

    test('stoupající trend', () {
      expect(build(current: 5, rate: 0.1), isNull);
    });

    test('⭐ rozbitá data (NaN) mlčí — ⛔ nikdy „predikce NaN"', () {
      expect(build(current: double.nan, rate: -0.3), isNull);
      expect(build(current: 6, rate: double.nan), isNull);
    });

    test('⭐ mez hypo je parametr, ne zadrátované číslo', () {
      // Přísnější mez 3,0: predikce 3,5 už není „hypo".
      expect(build(current: 5, rate: -0.05, hypoThreshold: 3), isNull);
      expect(build(current: 5, rate: -0.05), isNotNull);
    });
  });

  test('IOB se do textu dostane, jen když ho známe', () {
    expect(build(current: 5.2, rate: -0.05, iob: 2.4)!.body, contains('IOB'));
    expect(build(current: 5.2, rate: -0.05)!.body, isNot(contains('IOB')));
  });
}
