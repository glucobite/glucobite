import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/data/models/delayed_absorption.dart';

/// Pizza efekt: MĚŘENÍ vs. RUČNÍ ZADÁNÍ — parsování pohledu ze serveru
/// (2026-08-07).
///
/// Proč to testovat: příznak „druhý vzestup" může nově pocházet ze dvou
/// různých míst a UI je MUSÍ rozlišit. Kdyby se zdroj při parsování ztratil,
/// appka by u ručně zadaného jídla tvrdila „naměřeno z dat" — a to je jiné
/// tvrzení, které uživateli i lékaři říká něco jiného.
///
/// ⛔ Druhá věc, kterou tenhle soubor hlídá: [DelayedAbsorptionInfo.avgSecondDose]
///    (= počet jednotek druhé dávky) zůstává `null`, dokud ho nepodloží
///    NAMĚŘENÁ data. Ruční zadání nesmí vyrobit jednotky — bolus kalkulačka
///    je klinické jádro projektu.
void main() {
  group('DelayedAbsorptionInfo — sladěný pohled', () {
    test('ruční zadání bez dat: platí uživatel, jednotky zůstávají prázdné',
        () {
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': true,
        'suggested_notification_delay_min': 60,
        'source': 'declared',
        'status': 'declared_only',
        'needs_user_decision': false,
        'avg_second_dose': null,
        'declared': {
          'has_second_rise': true,
          'delay_min': 60,
          'source': 'declared',
        },
        'measured': {'detected': false, 'delay_min': null},
        'transparency': {
          'protocol_count': 1,
          'protocols_with_second_dose': 0,
          'protocols_needed': 2,
          'occurrences_needed': 1,
          'min_protocols': 3,
          'reason': 'insufficient_data',
        },
      });

      expect(v.detected, isTrue, reason: 'appka má fungovat hned');
      expect(v.suggestedDelayMin, 60);
      expect(v.source, DelayedAbsorptionSource.declared);
      expect(v.status, DelayedAbsorptionStatus.declaredOnly);
      expect(v.hasDeclaration, isTrue);
      expect(v.isConflict, isFalse);
      // ⛔ Jednotky se nevymýšlejí.
      expect(v.avgSecondDose, isNull);
      expect(v.measured!.avgSecondDose, isNull);
    });

    test('shoda: zdroj je „both" a měření zůstává čitelné', () {
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': true,
        'suggested_notification_delay_min': 60,
        'source': 'both',
        'status': 'agreement',
        'avg_second_dose': 2.0,
        'declared': {'has_second_rise': true, 'delay_min': 60},
        'measured': {
          'detected': true,
          'delay_min': 62,
          'avg_second_dose': 2.0,
          'frequency': '3/4',
        },
      });

      expect(v.source, DelayedAbsorptionSource.both);
      expect(v.status, DelayedAbsorptionStatus.agreement);
      expect(v.isConflict, isFalse);
      expect(v.declared!.delayMin, 60);
      expect(v.measured!.delayMin, 62, reason: 'UI má co potvrdit');
      expect(v.avgSecondDose, 2.0, reason: 'jednotky z MĚŘENÍ smí projít');
    });

    test('rozpor: výsledek zůstává uživatelův a appka si říká o rozhodnutí',
        () {
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': true,
        'suggested_notification_delay_min': 60,
        'source': 'declared',
        'status': 'conflict_timing',
        'needs_user_decision': true,
        'declared': {'has_second_rise': true, 'delay_min': 60},
        'measured': {'detected': true, 'delay_min': 120},
      });

      expect(v.isConflict, isTrue);
      expect(v.needsUserDecision, isTrue);
      // KLÍČOVÉ: nepřepsáno.
      expect(v.suggestedDelayMin, 60);
      expect(v.measured!.delayMin, 120);
    });

    test('odsouhlasený rozpor přestane otravovat, ale nezmizí', () {
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': true,
        'suggested_notification_delay_min': 60,
        'status': 'conflict_timing',
        'needs_user_decision': false,
        'declared': {'has_second_rise': true, 'delay_min': 60},
        'measured': {'detected': true, 'delay_min': 120},
      });

      expect(v.isConflict, isTrue, reason: 'stav je pořád vidět');
      expect(v.needsUserDecision, isFalse, reason: 'ale už se neptá');
    });

    test('průhlednost nese čísla, kterými jde vysvětlit mlčení', () {
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': false,
        'transparency': {
          'protocol_count': 3,
          'protocols_with_second_dose': 1,
          'protocols_needed': 0,
          'occurrences_needed': 2,
          'min_protocols': 3,
          'reason': 'no_pattern',
        },
      });

      expect(v.transparency.protocolCount, 3);
      expect(v.transparency.protocolsWithSecondDose, 1);
      expect(v.transparency.occurrencesNeeded, 2);
      expect(v.transparency.reason, 'no_pattern');
    });

    test('starší backend bez nových polí = chování jako dřív', () {
      // Odpověď v tom tvaru, jaký server posílal před 2026-08-07.
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': true,
        'frequency': '3/5',
        'avg_second_dose': 1.5,
        'suggested_notification_delay_min': 45,
      });

      expect(v.detected, isTrue);
      expect(v.frequency, '3/5');
      expect(v.avgSecondDose, 1.5);
      expect(v.suggestedDelayMin, 45);
      // Nová pole prostě chybí — nesmí to shodit ani nic předstírat.
      expect(v.source, isNull);
      expect(v.status, DelayedAbsorptionStatus.unknown);
      expect(v.needsUserDecision, isFalse);
      expect(v.hasDeclaration, isFalse);
      expect(v.declared, isNull);
      expect(v.measured, isNull);
      expect(v.transparency.protocolCount, 0);
    });

    test('prázdná odpověď nikdy nespadne', () {
      final v = DelayedAbsorptionInfo.fromJson(const {});
      expect(v.detected, isFalse);
      expect(v.status, DelayedAbsorptionStatus.unknown);
      expect(v.isConflict, isFalse);
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // NA ČEM STOJÍ ČÍSLO DRUHÉ DÁVKY (2026-09-02)
  //
  // ⭐ Druhá (pizza) dávka nově ŠKÁLUJE S PORCÍ stejně jako první — na
  //    výslovný pokyn majitele. Server posílá `second_dose_basis` a UI to
  //    MUSÍ ukázat: ⛔ číslo jednotek bez kontextu je u inzulinu horší než
  //    žádné číslo.
  // ═════════════════════════════════════════════════════════════════════════
  group('druhá dávka — kontext přepočtu', () {
    test('přepočet na porci se dopraví až do modelu', () {
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': true,
        'avg_second_dose': 4.0,
        'avg_second_dose_per_portion': 2.0,
        'second_dose_basis': 'scaled_to_portion',
        'second_dose_portion_multiplier': 2.0,
        'second_dose_measured_portion_range': [1.0, 1.0],
        'second_dose_sample_count': 3,
      });

      expect(v.avgSecondDose, 4.0);
      expect(v.avgSecondDosePerPortion, 2.0);
      expect(v.secondDoseBasis, SecondDoseBasis.scaledToPortion);
      expect(v.secondDosePortionMultiplier, 2.0);
      expect(v.secondDoseMeasuredPortionRange, [1.0, 1.0]);
      expect(v.secondDoseSampleCount, 3);
    });

    test('starší backend nová pole neposílá → nic nepředstírá', () {
      final v = DelayedAbsorptionInfo.fromJson(const {
        'detected': true,
        'avg_second_dose': 1.5,
      });
      expect(v.avgSecondDose, 1.5);
      expect(v.secondDoseBasis, isNull);
      expect(v.secondDosePortionMultiplier, isNull);
      expect(v.secondDoseMeasuredPortionRange, isNull);
      expect(v.secondDoseSampleCount, 0);
    });

    test('poškozený rozsah kartu neshodí', () {
      for (final raw in <Object?>[
        <dynamic>[1.0],
        <dynamic>['a', 'b'],
        'nesmysl',
        <dynamic>[],
        null,
      ]) {
        final Map<String, dynamic> json = {
          'second_dose_measured_portion_range': raw,
        };
        expect(
          DelayedAbsorptionInfo.fromJson(json).secondDoseMeasuredPortionRange,
          isNull,
        );
      }
    });

    test('isHidden / isUnscaled třídí důvody správně', () {
      expect(
        SecondDoseBasis.isHidden(SecondDoseBasis.outOfMeasuredRange),
        isTrue,
      );
      expect(SecondDoseBasis.isHidden(SecondDoseBasis.aboveAbsoluteMax), isTrue);
      expect(SecondDoseBasis.isHidden(SecondDoseBasis.scaledToPortion), isFalse);
      expect(SecondDoseBasis.isHidden(null), isFalse);
      expect(
        SecondDoseBasis.isUnscaled(SecondDoseBasis.noPortionContext),
        isTrue,
      );
      expect(
        SecondDoseBasis.isUnscaled(SecondDoseBasis.scaledToPortion),
        isFalse,
      );
    });
  });

  group('SecondDoseExplainer — věta „na čem to stojí"', () {
    test('formát násobku je český a bez zbytečné nuly', () {
      expect(SecondDoseExplainer.multiple(2.0), '2×');
      expect(SecondDoseExplainer.multiple(1.5), '1,5×');
      expect(SecondDoseExplainer.multiple(0.5), '0,5×');
    });

    test('přepočteno na porci: řekne násobek i počet záznamů', () {
      final s = SecondDoseExplainer.sentence(
        basis: SecondDoseBasis.scaledToPortion,
        sampleCount: 3,
        portionMultiplier: 2.0,
      );
      expect(s, contains('2×'));
      expect(s, contains('3 záznamů'));
    });

    test('porce == katalogová porce: nemluví o násobku', () {
      final s = SecondDoseExplainer.sentence(
        basis: SecondDoseBasis.scaledToPortion,
        sampleCount: 1,
        portionMultiplier: 1.0,
      );
      expect(s, contains('1 záznamu'));
      expect(s, isNot(contains('×')));
    });

    test('⛔ mimo naměřený rozsah: řekne PROČ číslo není', () {
      final s = SecondDoseExplainer.sentence(
        basis: SecondDoseBasis.outOfMeasuredRange,
        sampleCount: 3,
        portionMultiplier: 4.0,
        measuredRange: const [1.0, 1.0],
      );
      expect(s, contains('neukazuji'));
      expect(s, contains('4×'), reason: 'uživatel má vidět, co zadal');
      expect(s, contains('glykémie'), reason: 'musí říct, co má dělat místo toho');
    });

    test('⛔ nepřepočteno: varuje, že číslo na porci nesedí', () {
      for (final basis in [
        SecondDoseBasis.missingProtocolPortions,
        SecondDoseBasis.noCatalogPortion,
        SecondDoseBasis.error,
      ]) {
        final s = SecondDoseExplainer.sentence(basis: basis, sampleCount: 2);
        expect(s, contains('Nepřepočteno na porci'), reason: basis);
      }
    });

    test('neznámý / chybějící důvod nic nevymýšlí', () {
      expect(SecondDoseExplainer.sentence(basis: null), isNull);
      expect(SecondDoseExplainer.sentence(basis: 'neco_noveho'), isNull);
    });
  });
}
