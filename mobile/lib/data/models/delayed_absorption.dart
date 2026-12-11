/// Pizza efekt (druhý vzestup) — MĚŘENÍ appky vs. RUČNÍ ZADÁNÍ uživatele.
///
/// Proč to vzniklo: automatická detekce na serveru vyžaduje ≥3 vyhodnocené
/// záznamy NA JEDNO jídlo. Kdo má pizzu rozepsanou po pizzeriích (a má na to
/// právo — jiné těsto, jiná velikost), ten se toho prahu nedočká a appka mlčí,
/// i když dávno ví, že „po hodině je nutné kompenzovat znovu".
///
/// ⛔ Ruční zadání NIKDY nemění VÝŠI doporučené dávky. Smí spustit připomínku
///    a určit její ČAS. Jednotky druhé dávky ([avgSecondDose]) pocházejí
///    výhradně z naměřených dat — když měření není, je pole `null` a
///    připomínka vyjde bez čísla. Rozbor: `backend/services/delayed_absorption.py`.
library;

/// Původ hodnoty. Stejný slovník jako u `rescue_events.carbs_source`
/// (`declared` = uživatel to potvrdil / zadal) — hodnota bez kontextu lže.
class DelayedAbsorptionSource {
  DelayedAbsorptionSource._();

  /// Zadal uživatel.
  static const declared = 'declared';

  /// Spočítala aplikace z naměřených dat.
  static const detected = 'detected';

  /// Obojí a shoduje se.
  static const both = 'both';
}

/// NA ČEM stojí číslo druhé dávky (`second_dose_basis` ze serveru).
///
/// ⭐ 2026-09-02: druhá (pizza) dávka nově ŠKÁLUJE S PORCÍ stejně jako první —
/// na výslovný pokyn majitele. Do té doby to byl prostý průměr naměřených
/// druhých bolusů v U, takže dvojnásobná porce ukázala totéž číslo.
///
/// ⛔ Číslo jednotek bez kontextu LŽE (tatáž lekce jako u `carbs_source`):
/// „3 U" spočítané pro jinou porci a „3 U" pro tuhle porci nejsou zaměnitelná
/// tvrzení. Proto se `basis` musí dostat až k uživateli.
class SecondDoseBasis {
  SecondDoseBasis._();

  /// Normalizováno na porci a vynásobeno zadanou porcí. ⭐ Nejlepší stav.
  static const scaledToPortion = 'scaled_to_portion';

  /// Volající porci neřeší (detail jídla) → dosavadní průměr, beze změny.
  static const noPortionContext = 'unscaled_no_portion_context';

  /// ⛔ Chybí katalogová porce → nemá se z čeho normalizovat.
  static const noCatalogPortion = 'unscaled_no_catalog_portion';

  /// ⛔ Záznamy nenesou velikost porce → nemá se z čeho normalizovat.
  static const missingProtocolPortions = 'unscaled_missing_protocol_portions';

  /// ⛔ Přepočet selhal → platí dosavadní průměr (fail-safe).
  static const error = 'unscaled_error';

  /// ⛔ Porce je mimo rozsah, ve kterém se měřilo → číslo se NEUKÁŽE.
  static const outOfMeasuredRange = 'hidden_out_of_measured_range';

  /// ⛔ Přepočet vyšel nad absolutní pojistkou → číslo se NEUKÁŽE.
  static const aboveAbsoluteMax = 'hidden_above_absolute_max';

  /// ⛔ Přepočet vyšel prakticky na nulu → číslo se NEUKÁŽE.
  static const belowMinimum = 'hidden_below_minimum';

  /// ⭐ B8.4 (medicínský audit 2026-10, K3): přepočteno na porci, ale NAD
  /// tvou dosavadní největší druhou dávkou u tohoto jídla ⇒ číslo se UKÁŽE
  /// s upozorněním („Zvaž sám.").
  static const aboveUsualMax = 'scaled_above_usual_max';

  /// `true` = server číslo VĚDOMĚ zatajil a uživateli se má říct proč.
  static bool isHidden(String? basis) =>
      basis != null && basis.startsWith('hidden_');

  /// `true` = číslo je přepočtené NA ZADANOU porci (i nad osobním maximem).
  static bool isScaled(String? basis) =>
      basis == scaledToPortion || basis == aboveUsualMax;

  /// `true` = číslo existuje, ale ⛔ NENÍ přepočítané na zadanou porci.
  static bool isUnscaled(String? basis) =>
      basis != null && basis.startsWith('unscaled_');
}

/// Věta „NA ČEM to číslo stojí" — JEDEN zdroj pravdy pro kartu i pro dialog.
///
/// ⛔ Kdyby si každé místo skládalo text samo, dřív nebo později by jedno
/// z nich ukázalo číslo bez varování, že se nepřepočítalo (nebo naopak).
class SecondDoseExplainer {
  SecondDoseExplainer._();

  /// `2×` / `1,5×` / `0,5×` — česky, bez zbytečné desetinné nuly.
  static String multiple(double value) {
    final s = value.toStringAsFixed(value == value.roundToDouble() ? 0 : 1);
    return '${s.replaceAll('.', ',')}×';
  }

  /// Vysvětlení k číslu druhé dávky. `null` = není co dodat.
  ///
  /// [basis] je hodnota [SecondDoseBasis]; u `hidden_*` číslo NEEXISTUJE
  /// a věta říká PROČ — to je celý smysl téhle funkce.
  static String? sentence({
    required String? basis,
    int sampleCount = 0,
    double? portionMultiplier,
    List<double>? measuredRange,
  }) {
    final n = sampleCount > 0 ? sampleCount : null;
    final zN = n != null ? ' (z $n ${_records(n)})' : '';

    switch (basis) {
      case SecondDoseBasis.scaledToPortion:
      case SecondDoseBasis.aboveUsualMax:
        if (portionMultiplier == null ||
            (portionMultiplier - 1.0).abs() < 0.005) {
          return 'Podle vašich naměřených druhých dávek$zN.';
        }
        return 'Přepočteno na vaši porci (${multiple(portionMultiplier)} '
            'obvyklá porce)'
            '${n != null ? ' — z $n ${_records(n)}' : ''}.';

      // Složené závorky schválně: proměnné deklarované v `case` bez nich
      // zasahují do celého bloku `switch` a matou další větve.
      case SecondDoseBasis.outOfMeasuredRange:
        {
          final range = measuredRange != null
              ? ' Měřilo se na ${multiple(measuredRange.first)}–'
                  '${multiple(measuredRange.last)} obvyklé porce.'
              : '';
          final asked = portionMultiplier != null
              ? ' Zadali jste ${multiple(portionMultiplier)} obvyklé porce.'
              : '';
          // 1613 (28. 10. 2026): bez rodu (U3).
          return '⚠️ Číslo neukazuji — tak velkou porci zatím u tohoto jídla '
              'naměřenou nemám.$asked$range Změřte se a rozhodněte podle '
              'glykémie.';
        }

      case SecondDoseBasis.aboveAbsoluteMax:
        return '⚠️ Číslo neukazuji — přepočet na tuhle porci vyšel nezvykle '
            'vysoko. Rozhodněte podle glykémie.';

      case SecondDoseBasis.belowMinimum:
        return 'Přepočet na tuhle porci vychází prakticky na nulu.';

      case SecondDoseBasis.missingProtocolPortions:
      case SecondDoseBasis.noCatalogPortion:
        return '⚠️ Nepřepočteno na porci — u starších záznamů chybí velikost '
            'porce. Je to průměr$zN bez ohledu na velikost vaší porce.';

      case SecondDoseBasis.error:
        return '⚠️ Nepřepočteno na porci (přepočet se nepovedl) — je to '
            'průměr$zN bez ohledu na porci.';

      case SecondDoseBasis.noPortionContext:
        return 'Průměr vašich naměřených druhých dávek$zN, bez přepočtu '
            'na porci.';
    }
    return null;
  }

  /// „z 1 záznamu" vs. „z 3 záznamů" — po předložce „z" je genitiv.
  static String _records(int n) => n == 1 ? 'záznamu' : 'záznamů';

  /// `10,5` — česká desetinná čárka, jedno desetinné místo.
  static String units(double v) => v.toStringAsFixed(1).replaceAll('.', ',');

  /// ⭐ B8.4 bod 2 (K3): číslo je nad tvou dosavadní největší druhou dávkou
  /// u tohoto jídla. ⛔ Číslo se nemění ani neskrývá — jen upozornění.
  static String aboveUsualMaxSentence(double usualMax) =>
      '⚠️ Vyšší než vaše dosavadní druhá dávka u tohoto jídla '
      '(max. ${units(usualMax)} U). Zvažte sám/sama.';

  /// ⭐ B8.4 bod 5 (B2 „dvojí kontrola"): druhá dávka nad 40 % průměrné denní
  /// dávky. ⛔ Číslo se nemění.
  static String aboveTdd40Sentence({
    required double dose,
    required double tddAvg,
  }) =>
      '⚠️ ${units(dose)} U je víc než 40 % vaší průměrné denní dávky '
      '(${units(tddAvg)} U).';

  /// ⭐ B8.4: celá poznámka k číslu druhé dávky pro kartu i dialog —
  /// [sentence] + případně osobní maximum + 40 % denní dávky. `null` = nic.
  static String? note(DelayedAbsorptionInfo d) {
    final lines = <String>[];
    final s = sentence(
      basis: d.secondDoseBasis,
      sampleCount: d.secondDoseSampleCount,
      portionMultiplier: d.secondDosePortionMultiplier,
      measuredRange: d.secondDoseMeasuredPortionRange,
    );
    if (s != null) lines.add(s);
    final dose = d.avgSecondDose;
    final usualMax = d.secondDoseUsualMax;
    if (dose != null && d.secondDoseAboveUsualMax && usualMax != null) {
      lines.add(aboveUsualMaxSentence(usualMax));
    }
    final tdd = d.secondDoseTddAvg;
    if (dose != null && d.secondDoseAboveTdd40 && tdd != null) {
      lines.add(aboveTdd40Sentence(dose: dose, tddAvg: tdd));
    }
    return lines.isEmpty ? null : lines.join('\n');
  }
}

/// Stav „bavení se" mezi ručním zadáním a měřením.
class DelayedAbsorptionStatus {
  DelayedAbsorptionStatus._();

  static const unknown = 'unknown';

  /// Platí uživatel — data ještě nedorostla.
  static const declaredOnly = 'declared_only';

  /// Klasika: rozhoduje měření.
  static const detectedOnly = 'detected_only';

  /// Obojí a sedí si.
  static const agreement = 'agreement';

  /// Obojí říká „ano", ale časy se rozcházejí.
  static const conflictTiming = 'conflict_timing';

  /// Jeden říká „má", druhý „nemá".
  static const conflictPresence = 'conflict_presence';
}

/// Co o jídle řekl UŽIVATEL.
class DeclaredSecondRise {
  final bool? hasSecondRise;
  final int? delayMin;
  final String? source;

  const DeclaredSecondRise({this.hasSecondRise, this.delayMin, this.source});

  factory DeclaredSecondRise.fromJson(Map<String, dynamic> json) {
    return DeclaredSecondRise(
      hasSecondRise: json['has_second_rise'] as bool?,
      delayMin: json['delay_min'] as int?,
      source: json['source'] as String?,
    );
  }
}

/// Co NAMĚŘILA aplikace (zůstává čitelné, i když neplatí).
class MeasuredSecondRise {
  final bool detected;
  final int? delayMin;
  final double? avgSecondDose;
  final String? frequency;

  const MeasuredSecondRise({
    this.detected = false,
    this.delayMin,
    this.avgSecondDose,
    this.frequency,
  });

  factory MeasuredSecondRise.fromJson(Map<String, dynamic> json) {
    return MeasuredSecondRise(
      detected: json['detected'] as bool? ?? false,
      delayMin: json['delay_min'] as int?,
      avgSecondDose: (json['avg_second_dose'] as num?)?.toDouble(),
      frequency: json['frequency'] as String?,
    );
  }
}

/// PRŮHLEDNOST — proč appka (ne)mluví.
///
/// Dřív se uživatel nedozvěděl, PROČ mu appka nic nenabízí. Data pro to
/// existovala, jen se nikam nedostala.
class SecondRiseTransparency {
  /// Kolik vyhodnocených záznamů jídlo má.
  final int protocolCount;

  /// U kolika z nich byla druhá dávka.
  final int protocolsWithSecondDose;

  /// Kolik ZÁZNAMŮ ještě chybí do automatické detekce (0 = je jich dost).
  final int protocolsNeeded;

  /// Kolik z nich musí mít druhý vzestup, aby se vzorec potvrdil.
  final int occurrencesNeeded;

  /// Minimální počet záznamů pro automatickou detekci.
  final int minProtocols;

  /// `insufficient_data` · `no_pattern` · `pattern_detected`
  final String? reason;

  const SecondRiseTransparency({
    this.protocolCount = 0,
    this.protocolsWithSecondDose = 0,
    this.protocolsNeeded = 0,
    this.occurrencesNeeded = 0,
    this.minProtocols = 3,
    this.reason,
  });

  factory SecondRiseTransparency.fromJson(Map<String, dynamic> json) {
    return SecondRiseTransparency(
      protocolCount: json['protocol_count'] as int? ?? 0,
      protocolsWithSecondDose: json['protocols_with_second_dose'] as int? ?? 0,
      protocolsNeeded: json['protocols_needed'] as int? ?? 0,
      occurrencesNeeded: json['occurrences_needed'] as int? ?? 0,
      minProtocols: json['min_protocols'] as int? ?? 3,
      reason: json['reason'] as String?,
    );
  }
}

/// Sladěný pohled na pizza efekt jednoho jídla.
///
/// [detected] a [suggestedDelayMin] jsou VÝSLEDNÉ hodnoty (ruční zadání má
/// přednost); původní naměřená čísla zůstávají v [measured].
class DelayedAbsorptionInfo {
  final bool detected;
  final String? frequency;

  /// ⛔ Jen z NAMĚŘENÝCH dat. Ruční zadání sem nikdy nesahá.
  final double? avgSecondDose;
  final int? suggestedDelayMin;

  /// `declared` · `detected` · `both` — musí být vidět všude, kde se pizza
  /// efekt zobrazuje, jinak by UI tvrdilo „naměřeno" i tam, kde to jen někdo
  /// napsal.
  final String? source;
  final String status;

  // ── NA ČEM stojí [avgSecondDose] (2026-09-02) ───────────────────────────
  // ⛔ Číslo u inzulinu bez kontextu je horší než žádné číslo.

  /// Hodnota [SecondDoseBasis]. `null` = starší backend / žádná druhá dávka.
  final String? secondDoseBasis;

  /// Kolik U vychází na JEDNU katalogovou porci (před vynásobením porcí).
  final double? avgSecondDosePerPortion;

  /// Kolikrát katalogovou porci uživatel zadal (1.0 = přesně porce).
  final double? secondDosePortionMultiplier;

  /// `[min, max]` poměrů porce/katalogová porce, ve kterých se MĚŘILO.
  /// Mimo tenhle rozsah (× bezpečnostní faktor) server číslo neukáže.
  final List<double>? secondDoseMeasuredPortionRange;

  /// Z kolika naměřených druhých dávek průměr vznikl.
  final int secondDoseSampleCount;

  // ── ⭐ B8.4 (medicínský audit 2026-10) — jen informace, ⛔ číslo nemění ──

  /// Tvoje dosavadní největší druhá dávka u jídla (přepočtená na porci).
  final double? secondDoseUsualMax;

  /// `true` = [avgSecondDose] je nad [secondDoseUsualMax].
  final bool secondDoseAboveUsualMax;

  /// Průměrná denní dávka (TDD), ze které se počítá 40 %; `null` = neznámá.
  final double? secondDoseTddAvg;

  /// `true` = [avgSecondDose] je víc než 40 % [secondDoseTddAvg].
  final bool secondDoseAboveTdd40;

  /// `true` = ruční zadání a měření se rozešly a uživatel se k tomu ještě
  /// nevyjádřil. UI se má zeptat — NEPŘEPISOVAT.
  final bool needsUserDecision;

  final DeclaredSecondRise? declared;
  final MeasuredSecondRise? measured;
  final SecondRiseTransparency transparency;

  const DelayedAbsorptionInfo({
    this.detected = false,
    this.frequency,
    this.avgSecondDose,
    this.suggestedDelayMin,
    this.source,
    this.status = DelayedAbsorptionStatus.unknown,
    this.needsUserDecision = false,
    this.declared,
    this.measured,
    this.transparency = const SecondRiseTransparency(),
    this.secondDoseBasis,
    this.avgSecondDosePerPortion,
    this.secondDosePortionMultiplier,
    this.secondDoseMeasuredPortionRange,
    this.secondDoseSampleCount = 0,
    this.secondDoseUsualMax,
    this.secondDoseAboveUsualMax = false,
    this.secondDoseTddAvg,
    this.secondDoseAboveTdd40 = false,
  });

  bool get isConflict =>
      status == DelayedAbsorptionStatus.conflictTiming ||
      status == DelayedAbsorptionStatus.conflictPresence;

  /// Řekl uživatel u tohoto jídla vůbec něco?
  bool get hasDeclaration => declared?.hasSecondRise != null;

  factory DelayedAbsorptionInfo.fromJson(Map<String, dynamic> json) {
    return DelayedAbsorptionInfo(
      detected: json['detected'] as bool? ?? false,
      frequency: json['frequency'] as String?,
      avgSecondDose: (json['avg_second_dose'] as num?)?.toDouble(),
      suggestedDelayMin: json['suggested_notification_delay_min'] as int?,
      // Starší backend nová pole neposílá → chování zůstává jako dřív.
      source: json['source'] as String?,
      status: json['status'] as String? ?? DelayedAbsorptionStatus.unknown,
      needsUserDecision: json['needs_user_decision'] as bool? ?? false,
      declared: json['declared'] is Map<String, dynamic>
          ? DeclaredSecondRise.fromJson(json['declared'] as Map<String, dynamic>)
          : null,
      measured: json['measured'] is Map<String, dynamic>
          ? MeasuredSecondRise.fromJson(json['measured'] as Map<String, dynamic>)
          : null,
      transparency: json['transparency'] is Map<String, dynamic>
          ? SecondRiseTransparency.fromJson(
              json['transparency'] as Map<String, dynamic>,
            )
          : const SecondRiseTransparency(),
      // Starší backend tahle pole neposílá → `null` / 0 = chová se jako dřív.
      secondDoseBasis: json['second_dose_basis'] as String?,
      avgSecondDosePerPortion:
          (json['avg_second_dose_per_portion'] as num?)?.toDouble(),
      secondDosePortionMultiplier:
          (json['second_dose_portion_multiplier'] as num?)?.toDouble(),
      secondDoseMeasuredPortionRange: _range(
        json['second_dose_measured_portion_range'],
      ),
      secondDoseSampleCount: json['second_dose_sample_count'] as int? ?? 0,
      // ⭐ B8.4: starší server pole neposílá ⇒ `null` / `false` (jako dřív).
      secondDoseUsualMax: (json['second_dose_usual_max'] as num?)?.toDouble(),
      secondDoseAboveUsualMax:
          json['second_dose_above_usual_max'] as bool? ?? false,
      secondDoseTddAvg: (json['second_dose_tdd_avg'] as num?)?.toDouble(),
      secondDoseAboveTdd40: json['second_dose_above_tdd40'] as bool? ?? false,
    );
  }

  /// `[min, max]` — obranné čtení, ať poškozená odpověď neshodí kartu.
  static List<double>? _range(Object? raw) {
    if (raw is! List || raw.length != 2) return null;
    final parsed = raw.whereType<num>().map((e) => e.toDouble()).toList();
    return parsed.length == 2 ? parsed : null;
  }
}
