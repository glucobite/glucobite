import 'package:dio/dio.dart';

import 'package:mobile/core/utils/upozorneni_korekce.dart'; // B9
import 'package:mobile/data/models/delayed_absorption.dart';

export 'package:mobile/data/models/delayed_absorption.dart'
    show
        DeclaredSecondRise,
        DelayedAbsorptionInfo,
        DelayedAbsorptionSource,
        DelayedAbsorptionStatus,
        MeasuredSecondRise,
        // 2026-09-02: „na čem stojí číslo druhé dávky" — potřebuje to karta
        // i dialog připomínky, ať nemůžou tvrdit každý něco jiného.
        SecondDoseBasis,
        SecondDoseExplainer,
        SecondRiseTransparency;

/// M263a: API client for Bolus Calculator endpoints.
class BolusCalculatorApiClient {
  BolusCalculatorApiClient({required this.dio});
  final Dio dio;
  static const _base = '/api/v1/bolus-calculator';

  /// POST /suggest — get dose recommendation for a meal.
  ///
  /// A1 (audit 2026-07): [currentCgmTimestamp] = čas MĚŘENÍ posledního CGM
  /// čtení (posílá se jako ISO-8601 UTC) a [cgmFresh] = je čtení dost čerstvé
  /// (≤15 min)? Backend díky nim pozná, že hodnota není náhradní/stará, a může
  /// návrh degradovat. Mobil navíc při nečerstvé/chybějící CGM suggest vůbec
  /// nevolá (viz BolusCalculatorCubit.loadSuggestion) — 6.0 fallback zrušen.
  Future<BolusSuggestionResponse> suggest({
    required int mealId,
    required double portions,
    required double currentCgm,
    required double currentIob,
    required String currentTrend,
    required double currentTrendRate,
    double? carbsGrams, // M280
    DateTime? currentCgmTimestamp, // A1: čas posledního CGM čtení
    bool? cgmFresh, // A1: je poslední CGM čtení čerstvé (≤15 min)?
    // GB-001: "ledger digest" — IOB spočtený JEN z nesynchronizovaných dávek
    // (syncStatus != 'synced') v 5h okně, počet dávek klienta za 5 h a čas
    // nejnovější dávky. Server podle nich fail-closed pozná, že mu možná
    // chybí právě píchnutá (offline) dávka.
    double? clientUnsyncedIob,
    int? clientDoseCount5h,
    DateTime? clientMaxDoseTs,
    // ⭐ B9 / B13: `local_uuid` už zapsaného jídla, ke kterému se dávka
    // počítá ⇒ server ho pro upozornění N1 nebere jako „předchozí jídlo".
    // ⛔ Do výpočtu dávky nevstupuje.
    String? mealEventLocalUuid,
    // ⭐ B6 (NOC-OTAZKY B18): krok výchozího pera rychlého inzulinu (U) pro
    // řádek „Na pero". ⛔ Do výpočtu dávky nevstupuje (zaokrouhlí se jen
    // zobrazení, na serveru). null ⇒ server bere 1,0.
    double? penStepU,
  }) async {
    final response = await dio.post<Map<String, dynamic>>(
      '$_base/suggest',
      data: {
        'meal_id': mealId,
        'portions': portions,
        'current_cgm': currentCgm,
        'current_iob': currentIob,
        'current_trend': currentTrend,
        'current_trend_rate': currentTrendRate,
        if (carbsGrams != null) 'carbs_grams': carbsGrams,
        // A1: přesné field-names dle backendu (AwareDatetime + bool).
        if (currentCgmTimestamp != null)
          'current_cgm_timestamp':
              currentCgmTimestamp.toUtc().toIso8601String(),
        if (cgmFresh != null) 'cgm_fresh': cgmFresh,
        // GB-001: posílat i nulu — explicitní 0.0 = "ledger čistý";
        // chybějící pole by server bral jako starého klienta (fallback).
        if (clientUnsyncedIob != null)
          'client_unsynced_iob': clientUnsyncedIob,
        if (clientDoseCount5h != null)
          'client_dose_count_5h': clientDoseCount5h,
        if (clientMaxDoseTs != null)
          'client_max_dose_ts': clientMaxDoseTs.toUtc().toIso8601String(),
        if (mealEventLocalUuid != null)
          'meal_event_local_uuid': mealEventLocalUuid,
        if (penStepU != null) 'pen_step_u': penStepU,
      },
      // Sprint 6 FIX-2: suggest() can be slow (MIDI matching + history).
      // Sprint 9 FIX-3: bumped 30 → 45 s while the partial-index migration
      // (0031) propagates; backend-side timing breadcrumbs now log each lap
      // so future regressions are localisable from production logs.
      options: Options(
        receiveTimeout: const Duration(seconds: 45),
        sendTimeout: const Duration(seconds: 45),
      ),
    );
    return BolusSuggestionResponse.fromJson(response.data!);
  }

  /// GET /meal-history/{mealId} — protocol history for UI card.
  Future<MealHistoryResponse> getMealHistory(int mealId) async {
    final response = await dio.get<Map<String, dynamic>>(
      '$_base/meal-history/$mealId',
    );
    return MealHistoryResponse.fromJson(response.data!);
  }

  /// POST /confirm — log actual dose taken.
  Future<void> confirmSuggestion({
    required int suggestionId,
    required double actualDose,
    int? mealEventId,
    double? currentCgm,
    DateTime? currentCgmTimestamp,
    double? currentIob,
  }) async {
    await dio.post(
      '$_base/confirm',
      data: {
        'suggestion_id': suggestionId,
        'actual_dose': actualDose,
        if (mealEventId != null) 'meal_event_id': mealEventId,
        if (currentCgm != null) 'current_cgm': currentCgm,
        if (currentCgmTimestamp != null)
          'current_cgm_timestamp':
              currentCgmTimestamp.toUtc().toIso8601String(),
        if (currentIob != null) 'current_iob': currentIob,
      },
    );
  }

  /// ⭐ B10 (medicínský audit 2026-10, kolo 10): POST /korekce — kalkulačka
  /// korekce BEZ jídla (tlačítko „Korekce" na hlavní obrazovce).
  ///
  /// Server počítá STEJNOU funkcí jako korekční část `/suggest` (sdílená
  /// `korekcni_cast`) se stejnými pojistkami. Vstupy jako u [suggest] (bez
  /// jídla). ⛔ Telefon nic nepočítá — jen pošle vstupy a zobrazí odpověď
  /// (pravidlo 0.8). Potvrzení přes [confirmSuggestion] (bez `meal_event_id`).
  Future<KorekceOdpoved> korekce({
    required double currentCgm,
    required double currentIob,
    required String currentTrend,
    required double currentTrendRate,
    DateTime? currentCgmTimestamp,
    bool? cgmFresh,
    double? clientUnsyncedIob,
    int? clientDoseCount5h,
    DateTime? clientMaxDoseTs,
    double? penStepU,
  }) async {
    final response = await dio.post<Map<String, dynamic>>(
      '$_base/korekce',
      data: {
        'current_cgm': currentCgm,
        'current_iob': currentIob,
        'current_trend': currentTrend,
        'current_trend_rate': currentTrendRate,
        if (currentCgmTimestamp != null)
          'current_cgm_timestamp':
              currentCgmTimestamp.toUtc().toIso8601String(),
        if (cgmFresh != null) 'cgm_fresh': cgmFresh,
        if (clientUnsyncedIob != null)
          'client_unsynced_iob': clientUnsyncedIob,
        if (clientDoseCount5h != null)
          'client_dose_count_5h': clientDoseCount5h,
        if (clientMaxDoseTs != null)
          'client_max_dose_ts': clientMaxDoseTs.toUtc().toIso8601String(),
        if (penStepU != null) 'pen_step_u': penStepU,
      },
      options: Options(
        receiveTimeout: const Duration(seconds: 45),
        sendTimeout: const Duration(seconds: 45),
      ),
    );
    return KorekceOdpoved.fromJson(response.data!);
  }

  /// ⭐ B2.1 (medicínský audit 2026-10, O7): uživatel klepl „Ukázat
  /// spočtenou dávku (bez stropu)" u stropu aktivního inzulinu. Server
  /// zapíše čas jen PRVNÍHO klepnutí (`bolus_suggestions.strop_odkryt_at`).
  /// Jen pro rozbory — dávku ani návrh nemění.
  Future<void> stropOdkryt({required int suggestionId}) async {
    await dio.post(
      '$_base/strop-odkryt',
      data: {'suggestion_id': suggestionId},
    );
  }
}

// ─── Response DTOs ──────────────────────────────────────────

class BolusSuggestionResponse {
  final int? suggestionId;
  final double? suggestedDose;
  final String confidence;
  // A1 (audit 2026-07): backend degradoval návrh, protože CGM nebyla čerstvá.
  final bool cgmStale;
  // GB-001 (2026-07): server si NENÍ jistý, že vidí všechny nedávné dávky
  // (nesynchronizovaný inzulin > práh) → UI nesmí ukázat číslo, ale stav
  // "slaď dávky a přepočítej". `serverLedgerBehind` = konkrétně "klientský
  // ledger je napřed"; `iobAuthorityReason` = lokalizovaný důvod ze serveru.
  final bool iobAuthorityUncertain;
  final String? iobAuthorityReason;
  final bool serverLedgerBehind;
  final double? midiAvg;
  final int midiCount;
  final String? message;
  /// 2026-08-31: strojově čitelné „co chybí, aby dávka mohla vzniknout"
  /// (`carbs` / `icr` / `isf` / `meal_history`). Prázdné u starších serverů
  /// i vždy, když dávka vznikla. ⛔ Nevstupuje do žádného výpočtu — jen řídí,
  /// jakou nápovědu a jaké tlačítko appka ukáže.
  final List<String> missingInputs;
  final List<String> warnings;
  // INCIDENT-TICHA-UPRAVA (2026-07-31): strukturovaný záznam „něco změnilo
  // doporučenou dávku" (strop NEBO klinická úprava, např. G4 = glykémie pod
  // 4,5 → −20 %). Do téhle verze appka pole vůbec nečetla a uživatel viděl
  // jen výsledné číslo — o 20% snížení se nedozvěděl.
  final DoseLimitedInfo? doseLimited;
  final BreakdownInfo? breakdown;
  final HistoryInfo? history;
  final DelayedAbsorptionInfo? delayedAbsorption;
  final int? preBolusMin;
  // M279: "Sněz sacharidy" fields
  final bool eatCarbsInstead;
  final int? recommendedCarbsG;
  final String? eatCarbsReason;
  /// ⭐ C05 / Q5 A (V2a-A2 → V2a-Z, 2026-09-25): návrh je PŘESNĚ 0 U =
  /// „další inzulin není potřeba" — pozitivní tvrzení, ⛔ ne „nedostatek dat"
  /// a ⛔ ne výzva k jídlu. Starší server pole neposílá ⇒ `false` (chování
  /// beze změny). Číslo dávky se tím nemění.
  final bool noMoreInsulinNeeded;
  /// Hotový text důvodu ze serveru (`reason`) — jen když
  /// [noMoreInsulinNeeded]; jinak `null`.
  final String? zeroDoseReason;
  // M280: Dual suggestion fields
  final String? primarySource; // "midi" | "icr" | "none"
  final Map<String, dynamic>? midiSuggestion;
  final Map<String, dynamic>? icrSuggestion;
  final DateTime? generatedAt;
  final DateTime? expiresAt;

  /// ⭐ NEW10–NEW12 (V2c-M, K5-1 bod 7 + K5-2): s jakým ISF návrh počítá
  /// a proč. Starší server pole neposílá ⇒ `null` ⇒ karta nic navíc
  /// neukáže. ⛔ Nevstupuje do žádného výpočtu v telefonu.
  final IsfEvidence? isfEvidence;

  /// ⭐ O30 → A (V2c-M): strop aktivního inzulinu (G2) zasáhl HLAVNÍ návrh.
  /// `null` = nezasáhl / starší server. ⛔ Nevstupuje do výpočtu v telefonu.
  final IobStrop? iobStrop;

  /// ⭐ B9 (medicínský audit 2026-10): upozornění při korekci (N1–N3) ze
  /// serveru. Starší server pole neposílá ⇒ prázdný seznam. Karta ho ukáže
  /// jen když návrh obsahuje korekci > 0 a vypínač je zapnutý.
  /// ⛔ Nevstupuje do žádného výpočtu.
  final List<UpozorneniKorekce> upozorneniKorekce;

  /// ⭐ B6 (medicínský audit 2026-10, M-014): „Na pero" ze serveru —
  /// zaokrouhlení ZOBRAZENÍ na krok pera. `null` = starší server / nic
  /// k zobrazení. ⛔ Nikdy se jím nepředvyplňuje dávka (A13) a ⛔ telefon
  /// ho nepočítá (pravidlo 0.8 — jen zobrazí).
  final NaPeroPole? naPero;

  /// ⭐ U2-1 C (7. 10. 2026): počty protokolů jídla podle stavu — PROČ se
  /// „Z historie" nenabízí (DK11). `null` = server pole neposlal
  /// ([historieNabidkaPoslana] `false`, starší server) nebo ho tentokrát
  /// nespočítal (poslal `null`). ⛔ Nevstupuje do žádného výpočtu.
  final HistorieNabidka? historieNabidka;

  /// `true` = klíč `historie_nabidka` v odpovědi byl (i s hodnotou `null`).
  final bool historieNabidkaPoslana;

  const BolusSuggestionResponse({
    this.suggestionId,
    this.suggestedDose,
    required this.confidence,
    this.cgmStale = false,
    this.iobAuthorityUncertain = false,
    this.iobAuthorityReason,
    this.serverLedgerBehind = false,
    this.midiAvg,
    required this.midiCount,
    this.message,
    this.missingInputs = const [],
    required this.warnings,
    this.doseLimited,
    this.breakdown,
    this.history,
    this.delayedAbsorption,
    this.preBolusMin,
    this.eatCarbsInstead = false,
    this.recommendedCarbsG,
    this.eatCarbsReason,
    this.noMoreInsulinNeeded = false,
    this.zeroDoseReason,
    this.primarySource,
    this.midiSuggestion,
    this.icrSuggestion,
    this.generatedAt,
    this.expiresAt,
    this.isfEvidence,
    this.iobStrop,
    this.upozorneniKorekce = const [],
    this.naPero,
    this.historieNabidka,
    this.historieNabidkaPoslana = false,
  });

  /// ⭐ O49 (V2c-M): pod 3 podáními vyšla historie záporně („z historie by
  /// vyšlo −1 U"). Jen informace u záložky „Z historie"; o výzvě k jídlu
  /// rozhoduje server. `null` = nenastalo / starší server.
  double? get zapornaPotrebaHistorieU {
    final v = midiSuggestion?['zaporna_potreba_u'];
    return v is num ? v.toDouble() : null;
  }

  bool get hasSuggestion =>
      suggestedDose != null &&
      confidence != 'insufficient' &&
      !eatCarbsInstead &&
      generatedAt != null &&
      expiresAt != null;

  bool isExpired([DateTime? now]) =>
      expiresAt == null || !(now ?? DateTime.now()).isBefore(expiresAt!);

  factory BolusSuggestionResponse.fromJson(Map<String, dynamic> json) {
    return BolusSuggestionResponse(
      suggestionId: json['suggestion_id'] as int?,
      suggestedDose: (json['suggested_dose'] as num?)?.toDouble(),
      confidence: json['confidence'] as String? ?? 'insufficient',
      // A1: backend může signalizovat stale buď boolem cgm_stale, nebo
      // confidence == 'cgm_stale'. Obojí zachytíme.
      cgmStale: (json['cgm_stale'] as bool?) ??
          ((json['confidence'] as String?) == 'cgm_stale'),
      // GB-001: chybějící pole (starý backend) = false → chování beze změny.
      iobAuthorityUncertain: json['iob_authority_uncertain'] as bool? ?? false,
      iobAuthorityReason: json['iob_authority_reason'] as String?,
      serverLedgerBehind: json['server_ledger_behind'] as bool? ?? false,
      midiAvg: (json['midi_avg'] as num?)?.toDouble(),
      midiCount: json['midi_count'] as int? ?? 0,
      message: json['message'] as String?,
      // Starší backend pole neposílá → prázdný seznam → UI ukáže jen text.
      missingInputs: (json['missing_inputs'] as List?)
              ?.whereType<String>()
              .toList() ??
          const [],
      warnings: (json['warnings'] as List?)?.cast<String>() ?? [],
      // Starší backend pole neposílá → null → UI se chová jako dřív.
      doseLimited: json['dose_limited'] is Map<String, dynamic>
          ? DoseLimitedInfo.fromJson(
              json['dose_limited'] as Map<String, dynamic>,
            )
          : null,
      breakdown: json['breakdown'] != null
          ? BreakdownInfo.fromJson(json['breakdown'] as Map<String, dynamic>)
          : null,
      history: json['history'] != null
          ? HistoryInfo.fromJson(json['history'] as Map<String, dynamic>)
          : null,
      delayedAbsorption: json['delayed_absorption'] != null
          ? DelayedAbsorptionInfo.fromJson(
              json['delayed_absorption'] as Map<String, dynamic>,
            )
          : null,
      preBolusMin: json['pre_bolus_min'] as int?,
      eatCarbsInstead: json['eat_carbs_instead'] as bool? ?? false,
      recommendedCarbsG: json['recommended_carbs_g'] as int?,
      eatCarbsReason: json['reason'] as String?,
      // C05 / Q5 A: `reason` patří k nule JEN s příznakem (jinak je to důvod
      // „Sněz sacharidy" výš nebo nic).
      noMoreInsulinNeeded: json['no_more_insulin_needed'] as bool? ?? false,
      zeroDoseReason: (json['no_more_insulin_needed'] as bool? ?? false)
          ? json['reason'] as String?
          : null,
      primarySource: json['primary_source'] as String?,
      midiSuggestion: json['midi_suggestion'] as Map<String, dynamic>?,
      icrSuggestion: json['icr_suggestion'] as Map<String, dynamic>?,
      generatedAt: DateTime.tryParse(json['generated_at'] as String? ?? ''),
      expiresAt: DateTime.tryParse(json['expires_at'] as String? ?? ''),
      // V2c-M: nová pole jsou VOLITELNÁ — jiný tvar = jako by nepřišla.
      isfEvidence: json['isf_evidence'] is Map<String, dynamic>
          ? IsfEvidence.fromJson(json['isf_evidence'] as Map<String, dynamic>)
          : null,
      iobStrop: json['iob_strop'] is Map<String, dynamic>
          ? IobStrop.fromJson(json['iob_strop'] as Map<String, dynamic>)
          : null,
      // B9: neznámý kód / jiný tvar položky ⇒ položka se přeskočí.
      upozorneniKorekce: json['upozorneni_korekce'] is List
          ? (json['upozorneni_korekce'] as List)
              .map(UpozorneniKorekce.fromJson)
              .whereType<UpozorneniKorekce>()
              .toList()
          : const <UpozorneniKorekce>[],
      // B6: jiný tvar = jako by nepřišlo (karta řádek neukáže).
      naPero: json['na_pero'] is Map<String, dynamic>
          ? NaPeroPole.fromJson(json['na_pero'] as Map<String, dynamic>)
          : null,
      // U2-1 C: jiný tvar = jako by server pole tentokrát nespočítal.
      historieNabidka: json['historie_nabidka'] is Map<String, dynamic>
          ? HistorieNabidka.fromJson(
              json['historie_nabidka'] as Map<String, dynamic>,
            )
          : null,
      historieNabidkaPoslana: json.containsKey('historie_nabidka'),
    );
  }
}

/// ⭐ U2-1 C (7. 10. 2026): pole `historie_nabidka` z `/suggest` — počty
/// protokolů jídla podle stavu (server `services/historie_nabidky.py`).
/// Každý protokol je právě v jedné škatulce. ⛔ Jen zobrazení důvodu.
class HistorieNabidka {
  final int minPodani;
  final bool mealIdChybi;
  final int celkem;
  final int cekaNaVyhodnoceni;
  final int nelzePosoudit;
  final int neuspech;
  final int uspech;
  final int sdilenyBolus;
  final int bezVlastniDavky;
  final int pouzitelna;

  /// Kolik podání návrh opravdu započítal; `null` = návrh skončil dřív
  /// z jiného důvodu (ten říká jeho zpráva).
  final int? zapocteno;

  /// Použitelná podání mimo dnešní skupinu aktivního inzulinu; `null` =
  /// nelze říct.
  final int? jinaSkupinaIob;

  const HistorieNabidka({
    this.minPodani = 3,
    this.mealIdChybi = false,
    this.celkem = 0,
    this.cekaNaVyhodnoceni = 0,
    this.nelzePosoudit = 0,
    this.neuspech = 0,
    this.uspech = 0,
    this.sdilenyBolus = 0,
    this.bezVlastniDavky = 0,
    this.pouzitelna = 0,
    this.zapocteno,
    this.jinaSkupinaIob,
  });

  factory HistorieNabidka.fromJson(Map<String, dynamic> json) {
    int n(String k) => _celeCislo(json[k]) ?? 0;
    final minPodani = _celeCislo(json['min_podani']);
    return HistorieNabidka(
      minPodani: (minPodani == null || minPodani <= 0) ? 3 : minPodani,
      mealIdChybi: json['meal_id_chybi'] == true,
      celkem: n('celkem'),
      cekaNaVyhodnoceni: n('ceka_na_vyhodnoceni'),
      nelzePosoudit: n('nelze_posoudit'),
      neuspech: n('neuspech'),
      uspech: n('uspech'),
      sdilenyBolus: n('sdileny_bolus'),
      bezVlastniDavky: n('bez_vlastni_davky'),
      pouzitelna: n('pouzitelna'),
      zapocteno: _celeCislo(json['zapocteno']),
      jinaSkupinaIob: _celeCislo(json['jina_skupina_iob']),
    );
  }
}

// ─── B10: kalkulačka korekce bez jídla ─────────────────────────────────────

/// ⭐ B10: stavy odpovědi `/korekce` (server `KOREKCE_STAV_*`).
abstract final class KorekceStav {
  static const String davka = 'davka';
  static const String nula = 'nula';
  static const String naStrope = 'na_strope';
  static const String hypo = 'hypo';
  static const String smesnyInzulin = 'smesny_inzulin';
  static const String nevimCgm = 'nevim_cgm';
  static const String nevimIob = 'nevim_iob';
  static const String nevimIsf = 'nevim_isf';

  /// Stavy, kdy server vrátil číslo (i 0 U) a návrh se dá ukázat.
  static const Set<String> sCislem = {davka, nula, naStrope};
}

/// ⭐ B10: odpověď `POST /bolus-calculator/korekce`.
///
/// [navrh] = tatáž DTO jako u návrhu k jídlu (stejná pole: `suggestion_id`,
/// `suggested_dose`, `breakdown`, `dose_limited`, `iob_strop`, `na_pero`,
/// `upozorneni_korekce`, …) ⇒ potvrzení i boxy fungují stejně.
class KorekceOdpoved {
  final BolusSuggestionResponse navrh;

  /// [KorekceStav] — `davka` / `nula` / `na_strope` / `hypo` / `nevim_*`…
  final String stav;

  /// Proč 0 U („Glykémie není nad korekčním cílem…" / „Aktivní inzulin už
  /// korekci pokryje."); `null` jinde.
  final String? vysvetleni;

  /// Korekce PŘED zmírněním při poklesu (G9) — rozpad na kartě.
  final double? korekceBezG9;

  /// Korekce − aktivní ± trend PŘED pojistkami (G4, G2, 30 U).
  final double? vypocet;

  const KorekceOdpoved({
    required this.navrh,
    required this.stav,
    this.vysvetleni,
    this.korekceBezG9,
    this.vypocet,
  });

  bool get maCislo =>
      KorekceStav.sCislem.contains(stav) && navrh.suggestedDose != null;

  factory KorekceOdpoved.fromJson(Map<String, dynamic> json) {
    final b = json['breakdown'];
    final breakdown = b is Map<String, dynamic> ? b : const <String, dynamic>{};
    return KorekceOdpoved(
      navrh: BolusSuggestionResponse.fromJson(json),
      // Neznámý / chybějící stav = jako by číslo nepřišlo (DK11 — nevíme).
      stav: _text(json['stav']) ?? KorekceStav.nevimIsf,
      vysvetleni: _text(json['vysvetleni']),
      korekceBezG9: _cislo(breakdown['correction_bez_g9']),
      vypocet: _cislo(breakdown['vypocet']),
    );
  }
}

/// ⭐ B10: rozpad korekce na kartě — „korekce 2.2 − aktivní 1.5 = 0.7 U",
/// s trendem „+ trend 0.5" / „− trend 0.5". Čísla ze serveru, telefon je
/// jen skládá (⛔ nic nepočítá). [slova] = (korekce, aktivní, trend).
///
/// ⭐ OPR-1 bod 6 (NOC-B10-02): rozpad končí VÝSLEDNOU dávkou. Když dávku
/// stáhl strop ([stropy] ≠ null), přidá se krok „→ strop aktivního
/// inzulinu" (G2) / „→ strop 30 U" (G_abs) a na konci „= {vysledek} U".
/// Číslo PŘED stropem aktivního inzulinu ([celkem]) se ukáže jen
/// s [ukazatPredStropem] (B2.1 — až po klepnutí „Ukázat spočtenou dávku");
/// u samotného G_abs je vidět vždy (B2.1 bod 6). Bez stropu beze změny.
String korekceRozpadText({
  required double korekce,
  required double iobOdecet,
  required double trend,
  required double celkem,
  required ({String korekce, String aktivni, String trend}) slova,
  KorekceStropyRozpadu? stropy,
  bool ukazatPredStropem = false,
}) {
  final buf = StringBuffer('${slova.korekce} ${korekce.toStringAsFixed(1)}')
    ..write(' − ${slova.aktivni} ${iobOdecet.abs().toStringAsFixed(1)}');
  if (trend.abs() >= 0.05) {
    buf.write(
      ' ${trend > 0 ? '+' : '−'} ${slova.trend} '
      '${trend.abs().toStringAsFixed(1)}',
    );
  }
  if (stropy == null || !stropy.zasah) {
    buf.write(' = ${celkem.toStringAsFixed(1)} U');
    return buf.toString();
  }
  if (!stropy.stropAktivnihoInzulinu || ukazatPredStropem) {
    buf.write(' = ${celkem.toStringAsFixed(1)} U');
  }
  if (stropy.stropAktivnihoInzulinu) {
    buf.write(' → ${stropy.slovoStropAktivni}');
  }
  if (stropy.stropAbsText != null) {
    buf.write(' → ${stropy.stropAbsText}');
  }
  buf.write(' = ${stropy.vysledek.toStringAsFixed(1)} U');
  return buf.toString();
}

/// ⭐ OPR-1 bod 6 (NOC-B10-02): které stropy stáhly dávku korekce (podle
/// `dose_limited.events`, `kind == 'cap'`) a výsledná dávka ze serveru.
/// ⛔ Jen zobrazení — telefon nic nepočítá.
class KorekceStropyRozpadu {
  /// Výsledná dávka ze serveru (`suggested_dose`).
  final double vysledek;

  /// Zasáhl strop aktivního inzulinu (G2).
  final bool stropAktivnihoInzulinu;

  /// Hotový text kroku tvrdého stropu („strop 30 U"); `null` = nezasáhl.
  final String? stropAbsText;

  /// Text kroku G2 („strop aktivního inzulinu").
  final String slovoStropAktivni;

  const KorekceStropyRozpadu({
    required this.vysledek,
    required this.slovoStropAktivni,
    this.stropAktivnihoInzulinu = false,
    this.stropAbsText,
  });

  bool get zasah => stropAktivnihoInzulinu || stropAbsText != null;

  /// Z odpovědi serveru. Bez zásahu stropu ⇒ `null` (rozpad beze změny).
  /// [slovoStropAbs] dostane strop v U jako text („30").
  static KorekceStropyRozpadu? zOdpovedi(
    BolusSuggestionResponse navrh, {
    required String slovoStropAktivni,
    required String Function(String cap) slovoStropAbs,
  }) {
    final vysledek = navrh.suggestedDose;
    if (vysledek == null) return null;
    final capy = (navrh.doseLimited?.events ?? const <DoseLimitEvent>[])
        .where((e) => e.kind == 'cap')
        .toList();
    final g2 = navrh.iobStrop != null ||
        capy.any((e) => e.guardrail == 'G2_kombiob_limit');
    DoseLimitEvent? abs;
    for (final e in capy) {
      if (e.guardrail == 'G_abs_cap') abs = e;
    }
    final absCap = abs?.toU;
    final String? absText = abs == null
        ? null
        : slovoStropAbs(
            absCap == null
                ? '?'
                : (absCap == absCap.roundToDouble()
                    ? absCap.toStringAsFixed(0)
                    : absCap.toStringAsFixed(1)),
          );
    if (!g2 && absText == null) return null;
    return KorekceStropyRozpadu(
      vysledek: vysledek,
      slovoStropAktivni: slovoStropAktivni,
      stropAktivnihoInzulinu: g2,
      stropAbsText: absText,
    );
  }
}

// ─── B6: „Na pero" (jen zobrazení serverové hodnoty) ───────────────────────

/// ⭐ B6: pole `na_pero` z odpovědi `/suggest` — pro hlavní návrh a pro
/// obě záložky („Z historie" / „Z gramů").
class NaPeroPole {
  final double? krokU;
  final NaPero? navrh;
  final NaPero? zHistorie;
  final NaPero? zGramu;

  const NaPeroPole({this.krokU, this.navrh, this.zHistorie, this.zGramu});

  factory NaPeroPole.fromJson(Map<String, dynamic> json) => NaPeroPole(
        krokU: _cislo(json['krok_u']),
        navrh: NaPero.fromJson(json['navrh']),
        zHistorie: NaPero.fromJson(json['z_historie']),
        zGramu: NaPero.fromJson(json['z_gramu']),
      );

  /// Řádek k záložce (`'midi'` / `'icr'`).
  NaPero? proZalozku(String? zalozka) => switch (zalozka) {
        'midi' => zHistorie,
        'icr' => zGramu,
        _ => navrh,
      };
}

/// ⭐ B6: jeden řádek „Na pero" (hotové texty ze serveru).
class NaPero {
  /// Přesná dávka, ke které řádek patří (U).
  final double celkemU;

  /// `nula` | `mene_nez_krok` | `davka`.
  final String stav;

  /// Hodnota na pero; `null` ve stavu `mene_nez_krok`.
  final double? davkaU;
  final bool dolu;

  /// „Na pero: 6 U" / „Méně než 1 U — …" / „Na pero: 0 U — …".
  final String text;

  /// Malým písmem: „zaokrouhleno dolů — glykémie klesá"; jinak null.
  final String? poznamka;

  const NaPero({
    required this.celkemU,
    required this.stav,
    required this.text,
    this.davkaU,
    this.dolu = false,
    this.poznamka,
  });

  /// Chybí-li číslo nebo text, vrátí `null` (řádek se neukáže).
  static NaPero? fromJson(dynamic json) {
    if (json is! Map<String, dynamic>) return null;
    final celkem = _cislo(json['celkem_u']);
    final text = _text(json['text']);
    if (celkem == null || text == null) return null;
    return NaPero(
      celkemU: celkem,
      stav: _text(json['stav']) ?? 'davka',
      davkaU: _cislo(json['davka_u']),
      dolu: json['dolu'] == true,
      text: text,
      poznamka: _text(json['poznamka']),
    );
  }

  /// Ukázat řádek u zobrazené dávky [zobrazenaDavka]?
  ///
  /// Jen když zobrazená (upravitelná) dávka je pořád TA, ke které server
  /// „na pero" spočítal — po ruční úpravě by řádek mluvil o jiném čísle.
  /// Přesnou nulu (|x| < 0,05) řádek neopakuje — tu už vysvětluje text
  /// „0 U — další inzulin není potřeba" / „na stropu" u čísla.
  bool patriK(double zobrazenaDavka) =>
      (zobrazenaDavka - celkemU).abs() < 0.05 && celkemU.abs() >= 0.05;
}

// ─── V2c-M: ISF na kartě (NEW10–NEW12) + strop aktivního inzulinu (O30 A) ───

double? _cislo(dynamic v) => v is num ? v.toDouble() : null;

int? _celeCislo(dynamic v) => v is num ? v.toInt() : null;

String? _text(dynamic v) =>
    (v is String && v.trim().isNotEmpty) ? v.trim() : null;

/// ISF pro text: 1–2 desetinná místa, česky s čárkou (3,0 · 1,7 · 1,68).
/// Stejné pravidlo jako server (`_isf_txt`), jen pro náhradní texty.
String formatIsfCs(double hodnota) {
  var s = hodnota.toStringAsFixed(2);
  if (s.endsWith('0')) s = s.substring(0, s.length - 1);
  return s.replaceAll('.', ',');
}

/// Blok dne ze serveru (`noc` / `rano` / `odpoledne` / `vecer`) česky.
String nazevBlokuCs(String? blok) => switch (blok) {
      'noc' => 'noc',
      'rano' => 'ráno',
      'odpoledne' => 'odpoledne',
      'vecer' => 'večer',
      _ => blok ?? '',
    };

/// ⭐ NEW10 (K5-1 bod 7): `isf_evidence` z odpovědi `suggest` (kontrakt V2c-B).
class IsfEvidence {
  /// Použitý ISF (`null` = žádný ⇒ korekce se nepočítá).
  final double? hodnota;

  /// `blok` | `den` | `rucni` | `rule_100` | `null`.
  final String? zdroj;

  /// Blok dne TEĎ (místní čas pacienta).
  final String? blok;
  final int? pocetKorekci;
  final String? duvod;

  /// Hotový text ze serveru („ISF 1,68 (večer, z 7 korekcí)").
  final String? text;

  final IsfManualNesouhlas? nesouhlas;
  final IsfZmenaTydne? zmenaTydne;

  const IsfEvidence({
    this.hodnota,
    this.zdroj,
    this.blok,
    this.pocetKorekci,
    this.duvod,
    this.text,
    this.nesouhlas,
    this.zmenaTydne,
  });

  factory IsfEvidence.fromJson(Map<String, dynamic> json) => IsfEvidence(
        hodnota: _cislo(json['hodnota']),
        zdroj: _text(json['zdroj']),
        blok: _text(json['blok']),
        pocetKorekci: _celeCislo(json['pocet_korekci']),
        duvod: _text(json['duvod']),
        text: _text(json['text']),
        nesouhlas: json['isf_manual_nesouhlas'] is Map<String, dynamic>
            ? IsfManualNesouhlas.fromJson(
                json['isf_manual_nesouhlas'] as Map<String, dynamic>,
              )
            : null,
        zmenaTydne: json['isf_zmena_tydne'] is Map<String, dynamic>
            ? IsfZmenaTydne.fromJson(
                json['isf_zmena_tydne'] as Map<String, dynamic>,
              )
            : null,
      );

  /// Text pro kartu: ze serveru, jinak složený z polí. `null` = nic.
  /// // TODO l10n (náhradní text)
  String? get popis {
    if (text != null) return text;
    final h = hodnota;
    if (h == null) {
      return zdroj == null && duvod == 'bez_isf'
          ? 'ISF není k dispozici — korekce na glykémii se nepočítá'
          : null;
    }
    final isf = formatIsfCs(h);
    switch (zdroj) {
      case 'blok':
        return 'ISF $isf (${nazevBlokuCs(blok)}'
            '${pocetKorekci != null ? ', z $pocetKorekci korekcí' : ''})';
      case 'den':
        return 'ISF $isf (celodenní'
            '${pocetKorekci != null ? ', z $pocetKorekci korekcí' : ''})';
      case 'rucni':
        return 'ISF $isf (ruční)';
      case 'rule_100':
        return 'ISF $isf (100 ÷ denní dávka — vlastní zatím není)';
      default:
        return 'ISF $isf';
    }
  }
}

/// ⭐ NEW11 (K5-2): ruční × vypočtený celodenní ISF se liší o > 25 %.
class IsfManualNesouhlas {
  final double rucni;
  final double vypocteny;
  final double? rozdilPct;
  final int? pocetKorekci;

  /// `false` = uživatel dal „nechat" a nic se nepohnulo o > 25 %.
  final bool zobrazitDialog;

  /// Klíč v `data_source_preferences` pro volbu „nechat".
  final String nechatKlic;
  final String? text;

  const IsfManualNesouhlas({
    required this.rucni,
    required this.vypocteny,
    this.rozdilPct,
    this.pocetKorekci,
    this.zobrazitDialog = false,
    this.nechatKlic = kIsfNechatKlic,
    this.text,
  });

  /// Chybí-li čísla, vrátí `null` (dialog bez čísel nedává smysl).
  static IsfManualNesouhlas? fromJson(Map<String, dynamic> json) {
    final rucni = _cislo(json['rucni']);
    final vypocteny = _cislo(json['vypocteny']);
    if (rucni == null || vypocteny == null) return null;
    return IsfManualNesouhlas(
      rucni: rucni,
      vypocteny: vypocteny,
      rozdilPct: _cislo(json['rozdil_pct']),
      pocetKorekci: _celeCislo(json['pocet_korekci']),
      zobrazitDialog: json['zobrazit_dialog'] == true,
      nechatKlic: _text(json['nechat_klic']) ?? kIsfNechatKlic,
      text: _text(json['text']),
    );
  }

  /// Text dialogu: ze serveru, jinak složený. // TODO l10n (náhradní text)
  String get popis =>
      text ??
      'Zadali jste ISF ${formatIsfCs(rucni)}, z historie'
          '${pocetKorekci != null ? ' ($pocetKorekci korekcí)' : ''} '
          'vychází ${formatIsfCs(vypocteny)}. Smazat ruční, upravit, '
          'nebo nechat?';
}

/// Výchozí klíč volby „nechat" (V2c-B `ISF_NECHAT_PREF_KEY`).
const String kIsfNechatKlic = 'isf_nesouhlas_nechat';

/// ⭐ NEW12 (K5-2): použitý ISF se za týden změnil o > 25 % (jen informace).
class IsfZmenaTydne {
  final double? predtim;
  final double? ted;
  final double? zmenaPct;
  final String? blok;
  final String? text;

  const IsfZmenaTydne({
    this.predtim,
    this.ted,
    this.zmenaPct,
    this.blok,
    this.text,
  });

  factory IsfZmenaTydne.fromJson(Map<String, dynamic> json) => IsfZmenaTydne(
        predtim: _cislo(json['predtim']),
        ted: _cislo(json['ted']),
        zmenaPct: _cislo(json['zmena_pct']),
        blok: _text(json['blok']),
        text: _text(json['text']),
      );

  /// Text pro kartu. `null` = nic. // TODO l10n (náhradní text)
  String? get popis {
    if (text != null) return text;
    final a = predtim;
    final b = ted;
    if (a == null || b == null) return null;
    final pct = zmenaPct;
    return 'ISF pro ${nazevBlokuCs(blok)} se za týden změnil '
        'z ${formatIsfCs(a)} na ${formatIsfCs(b)}'
        '${pct != null ? ' (${pct > 0 ? '+' : ''}${pct.round()} %)' : ''}.';
  }
}

/// ⭐ O30 → A: strop aktivního inzulinu G2 (IOB + dávka ≤ 40 % denní dávky)
/// zasáhl hlavní návrh (kontrakt V2c-B `iob_strop`).
class IobStrop {
  final double? iob;
  final double? davkaBezStropu;
  final double? davkaSeStropem;
  final double? stropU;

  /// `true` ⇒ návrh je 0 U „aktivní inzulin je na stropu" (⛔ ne výzva
  /// k jídlu, ⛔ ne „další inzulin není potřeba").
  final bool naStrope;
  final String? text;
  final String? reason;

  /// ⭐ B2.1: text po klepnutí „Ukázat spočtenou dávku" (s číslem bez
  /// stropu). Starší server ho neposílá ⇒ náhradní [textOdkryti].
  final String? textOdkrytiServer;

  const IobStrop({
    this.iob,
    this.davkaBezStropu,
    this.davkaSeStropem,
    this.stropU,
    this.naStrope = false,
    this.text,
    this.reason,
    this.textOdkrytiServer,
  });

  factory IobStrop.fromJson(Map<String, dynamic> json) => IobStrop(
        iob: _cislo(json['iob']),
        davkaBezStropu: _cislo(json['davka_bez_stropu']),
        davkaSeStropem: _cislo(json['davka_se_stropem']),
        stropU: _cislo(json['strop_u']),
        naStrope: json['na_strope'] == true,
        text: _text(json['text']),
        reason: _text(json['reason']),
        textOdkrytiServer: _text(json['text_odkryti']),
      );

  /// Výrazné vysvětlení stropu: ze serveru, jinak složené z čísel.
  ///
  /// ⭐ B2.1 (O7, kolo 9): ⛔ BEZ čísla „bez stropu" — to je jen za
  /// tlačítkem ([textOdkryti]). // TODO l10n (náhradní text)
  String get varovani {
    if (text != null) return text!;
    final i = iob;
    final cap = davkaSeStropem;
    final s = stropU;
    final zacatek = naStrope
        ? '🛑 0 U — aktivní inzulin je na stropu.'
        : '🛑 Strop aktivního inzulinu'
            '${cap != null ? ': ${cap.toStringAsFixed(1)} U' : ''}.';
    return '$zacatek'
        '${i != null ? ' Ještě vám působí ${i.toStringAsFixed(1)} U inzulinu.' : ''}'
        ' Appka nenavrhne víc, než aby aktivní inzulin a nová dávka dohromady '
        'byly nejvýš 40 % vaší denní dávky'
        '${s != null ? ' (${s.toStringAsFixed(1)} U)' : ''}.'
        ' Chrání vás to před ‚dávkou na dávku‘, po které často přijde hypo. '
        'Pokud víte, že potřebujete víc (např. velké jídlo), rozhodujete vy.';
  }

  /// ⭐ B2.1: text po klepnutí — číslo bez stropu + upozornění, že nemusí
  /// být správné. `null`, když číslo bez stropu chybí (tlačítko se neukáže).
  /// // TODO l10n (náhradní text; server posílá `text_odkryti`)
  String? get textOdkryti {
    if (textOdkrytiServer != null) return textOdkrytiServer;
    final bez = davkaBezStropu;
    if (bez == null) return null;
    final cap = davkaSeStropem ?? 0.0;
    return 'Bez stropu appka spočítala ${bez.toStringAsFixed(1)} U. '
        '⚠️ Toto číslo nemusí být správné — aktivní inzulin je vysoký a část '
        'ho ještě dopůsobí. Navržená dávka zůstává ${cap.toStringAsFixed(1)} U.';
  }

  /// Text u čísla při [naStrope]. // TODO l10n (náhradní text)
  String get duvodNuly => reason ?? kIobNaStropeText;
}

/// O30 A: náhradní text „0 U na stropu" (server ho posílá v `reason`).
/// // TODO l10n
const String kIobNaStropeText = '0 U — aktivní inzulin je na stropu.';

/// INCIDENT-TICHA-UPRAVA (2026-07-31): „co změnilo doporučenou dávku".
///
/// Server rozlišuje DVA stupně (`severity`):
///  * `critical` — zasáhl bezpečnostní STROP (G1/G2/absolutní). Výsledné číslo
///    není výpočet, ale poslední pojistka — typicky příznak chybného vstupu.
///  * `notice` — dávku změnila klinická ÚPRAVA (dnes G4: glykémie pod
///    4,5 mmol/L → −20 %). Výpočet funguje správně, ale uživatel MUSÍ vědět,
///    že dostal jiné číslo, než by vyšlo ze samotného jídla, a proč.
///
/// `none` = dávkou nic nehnulo (běžný případ) → UI nic nepřidává.
///
/// ⭐ B2 (medicínský audit 2026-10, „dvojí kontrola"): třetí stupeň
/// `warning` — dávka je nad 40 % průměrné denní dávky. Dávka se ⛔ NEMĚNÍ,
/// ale box je stejně výrazný (oranžový, „zkontroluj porci a jednotku").
class DoseLimitedInfo {
  final bool limited; // zasáhl STROP
  final bool adjusted; // zasáhla klinická úprava
  final bool warned; // ⭐ B2: upozornění 40 % TDD (dávka beze změny)
  final String severity; // 'critical' | 'warning' | 'notice' | 'none'
  final double? originalDose; // dávka PŘED zásahy
  final double? finalDose; // dávka PO zásazích
  final String? message; // hotová česká/anglická hláška ze serveru
  final List<DoseLimitEvent> events;

  const DoseLimitedInfo({
    this.limited = false,
    this.adjusted = false,
    this.warned = false,
    this.severity = 'none',
    this.originalDose,
    this.finalDose,
    this.message,
    this.events = const [],
  });

  /// Má se box ukázat? (zásah dávku změnil NEBO upozornění 40 % TDD)
  bool get changed => severity != 'none';

  /// ⭐ B2.1: dávku stáhl JEN strop aktivního inzulinu (G2) ⇒ číslo bez
  /// stropu se ukáže až po klepnutí „Ukázat spočtenou dávku".
  bool get jenStropAktivnihoInzulinu {
    final capy = events.where((e) => e.kind == 'cap').toList();
    return capy.isNotEmpty &&
        capy.every((e) => e.guardrail == 'G2_kombiob_limit');
  }

  /// ⭐ R8 (OPR-2, K1, 3. 10. 2026): v řetězu stropů zasáhl i strop
  /// aktivního inzulinu (G2) — samotný nebo s G1 / G_abs ⇒ přeškrtnuté
  /// „z X U" (číslo před stropy) se ukáže až po klepnutí „Ukázat spočtenou
  /// dávku", stejně jako u samotného G2 (B2.1).
  bool get stropAktivnihoInzulinuVRetezu => events
      .any((e) => e.kind == 'cap' && e.guardrail == 'G2_kombiob_limit');

  factory DoseLimitedInfo.fromJson(Map<String, dynamic> json) {
    final limited = json['limited'] as bool? ?? false;
    final adjusted = json['adjusted'] as bool? ?? false;
    return DoseLimitedInfo(
      limited: limited,
      adjusted: adjusted,
      warned: json['warned'] as bool? ?? false,
      // Backend před 2026-07-31 `severity` neposílal — odvodíme ji, ať se
      // informace neztratí ani proti staršímu serveru.
      severity: json['severity'] as String? ??
          (limited ? 'critical' : (adjusted ? 'notice' : 'none')),
      originalDose: (json['original_dose'] as num?)?.toDouble(),
      finalDose: (json['final_dose'] as num?)?.toDouble(),
      message: json['message'] is String ? json['message'] as String : null,
      events: (json['events'] as List?)
              ?.whereType<Map<String, dynamic>>()
              .map(DoseLimitEvent.fromJson)
              .toList() ??
          const [],
    );
  }
}

/// Jeden zásah do dávky (auditní stopa: který guardrail, z čeho na co).
class DoseLimitEvent {
  final String guardrail;
  final String kind; // 'cap' | 'adjustment' | 'floor' | 'warning' (B2)
  final double? fromU;
  final double? toU;

  const DoseLimitEvent({
    required this.guardrail,
    required this.kind,
    this.fromU,
    this.toU,
  });

  factory DoseLimitEvent.fromJson(Map<String, dynamic> json) => DoseLimitEvent(
        guardrail: json['guardrail'] as String? ?? '',
        kind: json['kind'] as String? ?? '',
        fromU: (json['from_u'] as num?)?.toDouble(),
        toU: (json['to_u'] as num?)?.toDouble(),
      );
}

class BreakdownInfo {
  final double? mealDose;
  final double? correction;
  final double? iobAdjustment;
  final double? trendAdjustment;
  final List<String> guardrails;
  final double? targetCgm;    // M311b: target used for correction
  final double? isf;           // M311b: ISF value used
  final String? isfSource;     // M311b: "manual" / "computed" / "rule_100"
  // Sprint 7 FIX-4: matched vs free IOB split
  final double? iobTotal;
  final double? iobMatched;
  final double? iobFree;
  // ⭐ B3 (medicínský audit 2026-10, M-003/M-004): nový základ „Z historie"
  // NANEČISTO — jen šedý informační řádek. ⛔ Dávku ani předvyplnění nemění.
  // null = starý server / nelze spočítat.
  final HistorieNovyZaklad? historieNovyZaklad;

  const BreakdownInfo({
    this.mealDose,
    this.correction,
    this.iobAdjustment,
    this.trendAdjustment,
    this.guardrails = const [],
    this.targetCgm,
    this.isf,
    this.isfSource,
    this.iobTotal,
    this.iobMatched,
    this.iobFree,
    this.historieNovyZaklad,
  });

  factory BreakdownInfo.fromJson(Map<String, dynamic> json) {
    return BreakdownInfo(
      mealDose: (json['meal_dose'] as num?)?.toDouble(),
      correction: (json['correction'] as num?)?.toDouble(),
      iobAdjustment: (json['iob_adjustment'] as num?)?.toDouble(),
      trendAdjustment: (json['trend_adjustment'] as num?)?.toDouble(),
      guardrails: (json['guardrails_applied'] as List?)?.cast<String>() ?? [],
      targetCgm: (json['target_cgm'] as num?)?.toDouble(),
      isf: (json['isf'] as num?)?.toDouble(),
      isfSource: json['isf_source'] as String?,
      iobTotal: (json['iob_total'] as num?)?.toDouble(),
      iobMatched: (json['iob_matched'] as num?)?.toDouble(),
      iobFree: (json['iob_free'] as num?)?.toDouble(),
      historieNovyZaklad: json['historie_novy_zaklad'] is Map<String, dynamic>
          ? HistorieNovyZaklad.fromJson(
              json['historie_novy_zaklad'] as Map<String, dynamic>,
            )
          : null,
    );
  }
}

/// ⭐ B3 (medicínský audit 2026-10): `breakdown.historie_novy_zaklad` —
/// medián části „jídlo" (bez korekce a aktivního inzulinu z historie),
/// spočítaný NANEČISTO. ⛔ Jen informace — do dávky nevstupuje (B4 🟡).
class HistorieNovyZaklad {
  /// Základ za katalogovou porci (U); null = všechna jídla vyřazena.
  final double? zakladU;

  /// Jídlo za DNEŠNÍ porci (základ × násobek porce), U.
  final double? davkaJidloU;
  final int pocet;
  final int vyrazeno;
  final int bezRozpadu;

  const HistorieNovyZaklad({
    this.zakladU,
    this.davkaJidloU,
    this.pocet = 0,
    this.vyrazeno = 0,
    this.bezRozpadu = 0,
  });

  factory HistorieNovyZaklad.fromJson(Map<String, dynamic> json) =>
      HistorieNovyZaklad(
        zakladU: (json['zaklad_u'] as num?)?.toDouble(),
        davkaJidloU: (json['davka_jidlo_u'] as num?)?.toDouble(),
        pocet: (json['pocet'] as num?)?.toInt() ?? 0,
        vyrazeno: (json['vyrazeno'] as num?)?.toInt() ?? 0,
        bezRozpadu: (json['bez_rozpadu'] as num?)?.toInt() ?? 0,
      );
}

class HistoryInfo {
  final int totalOccurrences;
  final int successful;
  final double? avgPeak;
  final int? avgPeakTimeMin;

  /// ⭐ O52 → b (V2c-M): úspěšné / VYHODNOCENÉ. `null` = nevyhodnoceno
  /// (jen „nelze posoudit") — ⛔ ne 0 %.
  final double? successRatePct;
  final double tarRatePct;

  /// O52: kolik jídel šlo vyhodnotit / kolik „nelze posoudit" (DK11).
  /// `null` = starší server pole neposílá.
  final int? evaluated;
  final int? nelzePosoudit;

  const HistoryInfo({
    this.totalOccurrences = 0,
    this.successful = 0,
    this.avgPeak,
    this.avgPeakTimeMin,
    this.successRatePct,
    this.tarRatePct = 0,
    this.evaluated,
    this.nelzePosoudit,
  });

  /// O52: úspěšnost se nedá říct (nic vyhodnoceného) ⇒ „nevyhodnoceno".
  bool get nevyhodnoceno =>
      successRatePct == null || (evaluated != null && evaluated! <= 0);

  factory HistoryInfo.fromJson(Map<String, dynamic> json) {
    return HistoryInfo(
      totalOccurrences: json['total_occurrences'] as int? ?? 0,
      successful: json['successful'] as int? ?? 0,
      avgPeak: (json['avg_peak'] as num?)?.toDouble(),
      avgPeakTimeMin: json['avg_peak_time_min'] as int?,
      // ⭐ O52: null ze serveru = nevyhodnoceno (dřív `?? 0` ⇒ „0 %").
      successRatePct: _cislo(json['success_rate_pct']),
      tarRatePct: (json['tar_rate_pct'] as num?)?.toDouble() ?? 0,
      evaluated: _celeCislo(json['evaluated']),
      nelzePosoudit: _celeCislo(json['nelze_posoudit']),
    );
  }
}

// `DelayedAbsorptionInfo` se 2026-08-07 přestěhoval do
// `data/models/delayed_absorption.dart` — používá ho i detail jídla, nejen
// návrh dávky, a přibyl mu ZDROJ (zadal uživatel / naměřila appka) plus
// průhlednost („proč appka mlčí"). Re-export drží stávající importy funkční.

class MealHistoryResponse {
  final int mealId;
  final int totalProtocols;
  final int successfulCount;

  /// ⭐ O52 (V2c-M): `null` = nevyhodnoceno (⛔ ne 0 %).
  final double? successRatePct;
  final int? evaluated;
  final int? nelzePosoudit;

  const MealHistoryResponse({
    required this.mealId,
    this.totalProtocols = 0,
    this.successfulCount = 0,
    this.successRatePct,
    this.evaluated,
    this.nelzePosoudit,
  });

  factory MealHistoryResponse.fromJson(Map<String, dynamic> json) {
    return MealHistoryResponse(
      mealId: json['meal_id'] as int? ?? 0,
      totalProtocols: json['total_protocols'] as int? ?? 0,
      successfulCount: json['successful_count'] as int? ?? 0,
      successRatePct: _cislo(json['success_rate_pct']),
      evaluated: _celeCislo(json['evaluated']),
      nelzePosoudit: _celeCislo(json['nelze_posoudit']),
    );
  }
}
