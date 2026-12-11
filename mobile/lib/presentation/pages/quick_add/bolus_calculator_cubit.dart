import 'dart:async';

import 'package:dio/dio.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart'; // B6
import 'package:mobile/core/services/app_event_logger.dart'; // F4
import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/user_settings_service.dart'; // B6
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart'; // jen informativní banner
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/data/remote/proactive_alerts_api_client.dart'; // FB-F4
import 'package:mobile/data/remote/sync_service.dart'; // GB-001
import 'package:mobile/utils/iob_calculator.dart';

final getIt = GetIt.instance;

/// M263b: State for the bolus calculator bottom sheet.
sealed class BolusCalcState {
  const BolusCalcState();
}

class BolusCalcInitial extends BolusCalcState {
  const BolusCalcInitial();
}

class BolusCalcLoading extends BolusCalcState {
  const BolusCalcLoading();
}

class BolusCalcReady extends BolusCalcState {
  final BolusSuggestionResponse suggestion;
  final double currentCgm;
  final double currentIob;
  final String currentTrend;
  final DateTime cgmTimestamp;
  final String doseFingerprint;
  final double editedDose; // user can override
  final bool sickDayDetected; // M298c: Oura sick day warning

  /// ⭐ B27.2 (M-098, 3. 10. 2026): nadpis a JEDINÝ text nemoci ze serveru
  /// (`SickDayResult.nadpis` / `.text`, záloha `kSickDayTextZaloha`).
  /// ⛔ Čistě informativní — do výpočtu dávky NEVSTUPUJE.
  final String? sickDayNadpis;
  final String? sickDayText;
  // FB-F4 (2026-07): dnešní recovery (HRV/readiness) je nízká → INFORMATIVNÍ
  // banner „zvaž opatrnější korekci, prober s lékařkou". NIKDY nemění dávku.
  final bool recoveryLow;
  final bool recoveryBannerDismissed; // uživatel banner zavřel

  /// 2026-08 (léčba hypoglykémie v gramech): před kolika MINUTAMI uživatel
  /// léčil hypoglykémii (`null` = nedávno vůbec).
  ///
  /// ⛔ ČISTĚ INFORMATIVNÍ. Do výpočtu dávky NEVSTUPUJE — záchranné sacharidy
  /// se do COB nepřičítají a `suggestion` o nich vůbec neví. Slouží jen
  /// k upozornění „současný vzestup může být z léčby hypoglykémie, zvažte,
  /// jestli korekci opravdu potřebujete" (riziko korekce reboundu).
  /// Rozbor: docs/DESIGN-lecba-hypoglykemie-2026-08-05.md.
  final int? recentRescueMinutesAgo;

  /// M25 / Q8 C (audit 2026-09-25): návrh je spočítaný z RUČNÍHO měření
  /// glukometrem (`source: 'manual'`), ne z CGM. [currentCgm] a
  /// [cgmTimestamp] pak nesou hodnotu a čas glukometru.
  ///
  /// ⭐ Majitel: *„je důležité vědět i jestli klesám/stoupám — to řekne
  /// jedině víc měření"* ⇒ karta musí výslovně říct, že **trend chybí**
  /// (do výpočtu jde trend `stable` / 0,0 — stejně jako dnes, když trend
  /// spočítat nejde; ⛔ žádná jiná změna vzorce).
  final bool zGlukometru;

  /// M27 (audit 2026-09-25): právě běží potvrzení návrhu (`confirmDose`).
  /// Karta mezitím nesmí jít zrušit ani zavřít, jinak by se dávka mohla
  /// zapsat k jinému jídlu.
  final bool potvrzuji;

  /// ⭐ B2.1 (medicínský audit 2026-10, O7): uživatel klepl „Ukázat
  /// spočtenou dávku (bez stropu)" — číslo bez stropu aktivního inzulinu je
  /// vidět. Druhé klepnutí ho zase schová. ⛔ Na předvyplněnou dávku
  /// ([editedDose]) ani na výpočet nemá vliv.
  final bool stropOdkryt;

  /// ⭐ B2.1 (NOC-OTAZKY B9): odkrytí už bylo serveru nahlášeno (zapisuje se
  /// jen PRVNÍ klepnutí).
  final bool stropOdkrytZapsan;

  /// ⭐ B10 (medicínský audit 2026-10): návrh je z KALKULAČKY KOREKCE bez
  /// jídla (`/korekce`) — stav, vysvětlení nuly a rozpad. `null` = návrh
  /// k jídlu (beze změny). ⛔ Na výpočet ani na [editedDose] nemá vliv.
  final KorekceOdpoved? korekce;

  const BolusCalcReady({
    required this.suggestion,
    required this.currentCgm,
    required this.currentIob,
    required this.currentTrend,
    required this.cgmTimestamp,
    required this.doseFingerprint,
    required this.editedDose,
    this.sickDayDetected = false,
    this.sickDayNadpis,
    this.sickDayText,
    this.recoveryLow = false,
    this.recoveryBannerDismissed = false,
    this.recentRescueMinutesAgo,
    this.zGlukometru = false,
    this.potvrzuji = false,
    this.stropOdkryt = false,
    this.stropOdkrytZapsan = false,
    this.korekce,
  });

  BolusCalcReady copyWith({
    double? editedDose,
    bool? recoveryBannerDismissed,
    bool? potvrzuji,
    bool? stropOdkryt,
    bool? stropOdkrytZapsan,
  }) =>
      BolusCalcReady(
        suggestion: suggestion,
        currentCgm: currentCgm,
        currentIob: currentIob,
        currentTrend: currentTrend,
        cgmTimestamp: cgmTimestamp,
        doseFingerprint: doseFingerprint,
        editedDose: editedDose ?? this.editedDose,
        sickDayDetected: sickDayDetected,
        sickDayNadpis: sickDayNadpis,
        sickDayText: sickDayText,
        recoveryLow: recoveryLow,
        recoveryBannerDismissed:
            recoveryBannerDismissed ?? this.recoveryBannerDismissed,
        recentRescueMinutesAgo: recentRescueMinutesAgo,
        zGlukometru: zGlukometru,
        potvrzuji: potvrzuji ?? this.potvrzuji,
        stropOdkryt: stropOdkryt ?? this.stropOdkryt,
        stropOdkrytZapsan: stropOdkrytZapsan ?? this.stropOdkrytZapsan,
        korekce: korekce,
      );
}

/// M25 / Q8 C (audit 2026-09-25): čerstvé CGM a čerstvý glukometr si
/// VÝRAZNĚ odporují (rozdíl ≥ [kBolusGlukometrRozdilMmol] nebo glukometr
/// < [kBolusGlukometrHypoMmol]). Appka ukáže obě hodnoty a nechá uživatele
/// vybrat — **bez výběru žádný návrh dávky** (`suggest` se nevolá).
class BolusCalcGlukometrKonflikt extends BolusCalcState {
  final double cgmHodnota;
  final DateTime cgmCas;
  final double glukometrHodnota;
  final DateTime glukometrCas;
  final double currentIob;

  const BolusCalcGlukometrKonflikt({
    required this.cgmHodnota,
    required this.cgmCas,
    required this.glukometrHodnota,
    required this.glukometrCas,
    required this.currentIob,
  });
}

// ─── M25 / Q8 C: glukometr ve výpočtu dávky ─────────────────────────────────

/// Hodnota `source` u ručně zadané glykémie (glukometr, prst) —
/// `manual_glucose_entry_page.dart`.
const String kZdrojGlukometr = 'manual';

/// Q8 C — práh „výrazně se liší" (rozhodl majitel: **2 mmol/l**).
const double kBolusGlukometrRozdilMmol = 2.0;

/// Q8 C — glukometr pod touto hodnotou ⇒ vždy ukázat obě hodnoty (**< 3,9**).
const double kBolusGlukometrHypoMmol = 3.9;

/// Čerstvost CGM i glukometru pro výpočet dávky (A1: 15 min).
const Duration kBolusGlykemieCerstvost = Duration(minutes: 15);

/// Ze které hodnoty uživatel v konfliktu chce počítat.
enum BolusGlykemieZdroj { cgm, glukometr }

/// Výsledek rozhodnutí „ze které glykémie počítat".
enum BolusGlykemieVerdikt {
  /// Čerstvé CGM (glukometr chybí, je starý nebo se neliší).
  cgm,

  /// CGM není čerstvé, glukometr ≤ 15 min ⇒ počítá se z glukometru.
  glukometr,

  /// Obě čerstvé a výrazně se liší ⇒ ukázat obě, nechat vybrat.
  konflikt,

  /// Nic čerstvého ⇒ „změřte/zadejte glykémii" (A1 beze změny).
  zadna,
}

/// M25 / Q8 C — čisté rozhodnutí bez DB (kvůli testům).
///
/// Schválil majitel (ODPOVEDI Q8: **C**, práh **2 mmol/l / < 3,9**):
/// * CGM > 15 min + ruční ≤ 15 min ⇒ výpočet z glukometru;
/// * čerstvé CGM i ruční, rozdíl ≥ 2,0 mmol/l nebo ruční < 3,9 ⇒ konflikt.
///
/// ⛔ Mění JEN to, které číslo vstoupí do výpočtu. Vzorec je beze změny.
abstract final class BolusGlykemieRozhodnuti {
  /// Stejná definice čerstvosti jako freshness guard A1 (celé minuty, 0–15).
  static bool jeCerstva(DateTime? cas, DateTime ted) {
    if (cas == null) return false;
    final stariMin = ted.difference(cas).inMinutes;
    return stariMin >= 0 && stariMin <= kBolusGlykemieCerstvost.inMinutes;
  }

  static BolusGlykemieVerdikt rozhodni({
    required double? cgmHodnota,
    required DateTime? cgmCas,
    required double? rucniHodnota,
    required DateTime? rucniCas,
    required DateTime ted,
  }) {
    final cgmOk = jeCerstva(cgmCas, ted);
    final rucniOk = jeCerstva(rucniCas, ted);
    if (cgmHodnota != null &&
        cgmOk &&
        rucniHodnota != null &&
        rucniOk) {
      final rozdil = (cgmHodnota - rucniHodnota).abs();
      // 1e-9: 8,1 − 6,1 v double je 1,9999999999999991 — to je pořád 2,0.
      if (rozdil >= kBolusGlukometrRozdilMmol - 1e-9 ||
          rucniHodnota < kBolusGlukometrHypoMmol) {
        return BolusGlykemieVerdikt.konflikt;
      }
      return BolusGlykemieVerdikt.cgm;
    }
    if (cgmHodnota != null && cgmOk) return BolusGlykemieVerdikt.cgm;
    if (rucniHodnota != null && rucniOk) return BolusGlykemieVerdikt.glukometr;
    return BolusGlykemieVerdikt.zadna;
  }
}

class BolusCalcNoData extends BolusCalcState {
  final String message;
  final double currentCgm;
  final double currentIob;
  final int midiCount;

  /// 2026-08-31: CO uživateli chybí, aby dávka vůbec mohla vzniknout.
  ///
  /// Server posílá strojově čitelný seznam (`missing_inputs`) s hodnotami
  /// `carbs` / `icr` / `isf` / `meal_history`. Slouží jen k tomu, aby appka
  /// nabídla SPRÁVNOU akci (otevřít pacientský profil, doplnit sacharidy) —
  /// ⛔ na výpočet dávky nemá žádný vliv, ten je celý na serveru.
  ///
  /// Prázdný seznam = starší server (pole neposílá) → UI ukáže jen text.
  final List<String> missingInputs;

  /// ⭐ U2-1 C (7. 10. 2026): počty protokolů jídla podle stavu ze serveru
  /// (proč se „Z historie" nenabízí). `null` + [historieNabidkaPoslana]
  /// `false` = starší server. ⛔ Na výpočet dávky nemá vliv.
  final HistorieNabidka? historieNabidka;
  final bool historieNabidkaPoslana;

  const BolusCalcNoData({
    required this.message,
    required this.currentCgm,
    required this.currentIob,
    required this.midiCount,
    this.missingInputs = const [],
    this.historieNabidka,
    this.historieNabidkaPoslana = false,
  });

  /// Chybí poměr inzulín:sacharidy (ICR) — vyplní se v pacientském profilu.
  bool get needsIcr => missingInputs.contains('icr');

  /// Chybí citlivost na inzulín (ISF) — také pacientský profil.
  bool get needsIsf => missingInputs.contains('isf');

  /// Chybí gramy sacharidů u jídla (katalog / položka z databáze potravin).
  bool get needsCarbs => missingInputs.contains('carbs');

  /// Vede z téhle obrazovky cesta do pacientského profilu?
  bool get canFixInProfile => needsIcr || needsIsf;
}

/// A1 (audit 2026-07): CGM není čerstvá (>15 min) nebo úplně chybí → bolus
/// kalkulačka NEDÁVÁ terapeutický návrh. Uživatel má nejdřív změřit / zadat
/// glykémii ručně. Dřív se místo toho tiše dosadilo 6.0 mmol/L a backend mohl
/// vrátit pozitivní jídelní dávku i při reálně nízké/klesající glykémii.
class BolusCalcStaleCgm extends BolusCalcState {
  final double? lastCgmValue; // poslední známá hodnota (null = žádná data)
  final int? lastReadingAgeMinutes; // stáří posledního čtení (min)
  final double currentIob;

  const BolusCalcStaleCgm({
    required this.currentIob,
    this.lastCgmValue,
    this.lastReadingAgeMinutes,
  });
}

/// GB-001 (2026-07): server si NENÍ jistý, že vidí všechny nedávné dávky —
/// lokálně jsou nesynchronizované dávky (např. píchnuté offline) nad prahem
/// a serverový IOB by mohl být menší než realita (riziko stackingu). Bolus
/// kalkulačka v tom stavu NEUKAZUJE žádné číslo (zrcadlo [BolusCalcStaleCgm]);
/// uživatel má sladit data (připojit se / počkat na sync) a přepočítat.
class BolusCalcIobUnsynced extends BolusCalcState {
  final double currentIob; // IOB z mobilu (VČETNĚ pending dávek) — jen info
  final double unsyncedIob; // IOB jen z nesynchronizovaných dávek
  final int unsyncedDoseCount; // kolik dávek čeká na sync
  final String? reason; // lokalizovaný důvod ze serveru (může být null)

  const BolusCalcIobUnsynced({
    required this.currentIob,
    required this.unsyncedIob,
    required this.unsyncedDoseCount,
    this.reason,
  });
}

/// M279: "Eat carbs instead" state — IOB too high for more insulin.
class BolusCalcEatCarbs extends BolusCalcState {
  final BolusSuggestionResponse suggestion;
  final double currentCgm;
  final double currentIob;
  final int recommendedCarbsG;
  final String reason;

  /// M25 / Q8 C: [currentCgm] je z glukometru (trend chybí).
  final bool zGlukometru;

  const BolusCalcEatCarbs({
    required this.suggestion,
    required this.currentCgm,
    required this.currentIob,
    required this.recommendedCarbsG,
    required this.reason,
    this.zGlukometru = false,
  });
}

class BolusCalcError extends BolusCalcState {
  final String message;
  const BolusCalcError(this.message);
}

/// M263b: Cubit that loads CGM+IOB from local Drift, calls suggest API.
class BolusCalculatorCubit extends Cubit<BolusCalcState> {
  final BolusCalculatorApiClient _api;
  final GlucoseReadingDao _glucoseDao;
  final InsulinDoseDao _insulinDao;

  BolusCalculatorCubit({
    required BolusCalculatorApiClient api,
    required GlucoseReadingDao glucoseDao,
    required InsulinDoseDao insulinDao,
  })  : _api = api,
        _glucoseDao = glucoseDao,
        _insulinDao = insulinDao,
        super(const BolusCalcInitial());

  /// M27 (audit 2026-09-25): po zavření karty (BlocProvider cubit zavře)
  /// může ještě doběhnout rozjetý `await`. Emitovat do zavřeného cubitu je
  /// `StateError` ⇒ tiše zahodit; výsledek už nikomu nepatří.
  @override
  void emit(BolusCalcState state) {
    if (isClosed) return;
    super.emit(state);
  }

  /// Poslední požadavek na návrh — kvůli přepočtu po volbě v konfliktu
  /// CGM × glukometr (Q8 C).
  ({
    int mealId,
    double portions,
    double? carbsGrams,
    String? mealEventLocalUuid,
  })? _posledniPozadavek;

  /// Q8 C: volba uživatele v konfliktu a KE KTERÉMU měření glukometrem
  /// patří.
  ///
  /// 🟠 V2a-OPRAVY (revize V2a, nález 6): klíč je JEN čas glukometru. Dřív
  /// v něm byl i čas CGM ⇒ u Libre (bod ~každou minutu) se volba zahodila
  /// s každým novým CGM bodem a konflikt vyskakoval znovu. Teď volba platí
  /// pro dané měření glukometrem po dobu jeho platnosti (15 min, jinak
  /// konflikt nevznikne); nový CGM bod ji nezruší. Zruší ji nové měření
  /// glukometrem, nebo návrat rozdílu pod práh (verdikt ≠ konflikt ⇒ při
  /// dalším konfliktu se ptá znovu). ⛔ Prahy Q8 se nemění.
  BolusGlykemieZdroj? _volbaGlykemie;
  String? _volbaKlic;

  /// ⭐ B10: poslední výpočet byl kalkulačka korekce bez jídla
  /// ([loadKorekce]) ⇒ volba v konfliktu CGM × glukometr přepočítá korekci.
  bool _rezimKorekce = false;

  static String _klicKonfliktu(DateTime glukometrCas) =>
      '${glukometrCas.microsecondsSinceEpoch}';

  /// M25 / Q8 C: uživatel v konfliktu vybral, ze které hodnoty počítat.
  /// Spustí výpočet znovu — s vybranou hodnotou.
  Future<void> vybratGlykemii(BolusGlykemieZdroj zdroj) async {
    final s = state;
    // ⭐ B10: konflikt v kalkulačce korekce ⇒ stejná volba, přepočet korekce.
    if (s is BolusCalcGlukometrKonflikt && _rezimKorekce) {
      _volbaGlykemie = zdroj;
      _volbaKlic = _klicKonfliktu(s.glukometrCas);
      await loadKorekce();
      return;
    }
    final pozadavek = _posledniPozadavek;
    if (s is! BolusCalcGlukometrKonflikt || pozadavek == null) return;
    _volbaGlykemie = zdroj;
    _volbaKlic = _klicKonfliktu(s.glukometrCas);
    _logEvent('bolus_glukometr_volba', {
      'zdroj': zdroj.name,
      'cgm': s.cgmHodnota,
      'glukometr': s.glukometrHodnota,
    });
    await loadSuggestion(
      mealId: pozadavek.mealId,
      portions: pozadavek.portions,
      carbsGrams: pozadavek.carbsGrams,
      mealEventLocalUuid: pozadavek.mealEventLocalUuid,
    );
  }

  /// ⭐ B6 (NOC-OTAZKY B18): krok „výchozího pera" — naposledy použité pero
  /// rychlého inzulinu, jinak první rychlé, jinak 1,0 U. Best-effort: při
  /// chybě `null` ⇒ server bere 1,0. ⛔ Do výpočtu dávky nevstupuje.
  Future<double?> _krokVychozihoPera() async {
    try {
      if (!getIt.isRegistered<UserSettingsService>()) return null;
      final pera = await getIt<UserSettingsService>().getPenConfigs();
      final serial = await _insulinDao.getLastRapidPenSerial();
      return krokVychozihoPera(pera, serial);
    } catch (_) {
      return null;
    }
  }

  /// Load suggestion for a meal. M280: optional carbs_grams.
  /// ⭐ B9 / B13: [mealEventLocalUuid] = už zapsané jídlo, ke kterému se
  /// dávka počítá (jen pro upozornění N1 na serveru; dávku nemění).
  Future<void> loadSuggestion({
    required int mealId,
    required double portions,
    double? carbsGrams,
    String? mealEventLocalUuid,
  }) async {
    _posledniPozadavek = (
      mealId: mealId,
      portions: portions,
      carbsGrams: carbsGrams,
      mealEventLocalUuid: mealEventLocalUuid,
    );
    _rezimKorekce = false; // B10
    emit(const BolusCalcLoading());

    try {
      // GB-001 (2026-07): best-effort sladění PŘED čtením vstupů. Když jsou
      // lokálně nesynchronizované dávky (offline zápis / čerstvý NFC scan),
      // zkusíme je nejdřív pushnout, aby server viděl kompletní ledger a
      // nemusel návrh degradovat. Jakékoli selhání (offline, mutex, timeout)
      // se tiše ignoruje — bezpečnostní pojistka NENÍ tady, ale na serveru
      // (fail-closed guardrail G_iob_unsynced) + defenzivní stav níže.
      try {
        final preUnsynced =
            await _insulinDao.getUnsyncedRecentForIob(); // A8: okno max DIA
        if (preUnsynced.isNotEmpty && getIt.isRegistered<SyncService>()) {
          await getIt<SyncService>()
              .sync()
              .timeout(const Duration(seconds: 10));
        }
      } catch (_) {
        // best-effort — o IOB autoritě rozhodne server
      }

      // A1 (audit 2026-07): FRESHNESS GUARD. Bolus kalkulačka NESMÍ dát
      // sebevědomou dávku, když CGM chybí nebo je stará — dřív se tiše
      // dosadilo 6.0 mmol/L a trend 'stable', takže backend mohl vrátit
      // pozitivní jídelní dávku i při reálně nízké/klesající glykémii.
      // Teď: bez ČERSTVÉHO čtení (≤15 min) suggest vůbec nevoláme a ukážeme
      // stav „změř/zadej glykémii ručně". Fallback 6.0 jako klinický vstup
      // je zrušen.
      //
      // 2026-08-25: KTERÁ hodnota se sem dosadí, rozhoduje JEDINÝ resolver
      // `CgmSourceSelector.select` (uživatelova priorita zdroje) — stejný,
      // jaký ukazuje dashboard. Dřív tu bylo `getLastReading()`, takže při
      // dvou senzorech mohla kalkulačka počítat z JINÉ hodnoty, než jakou
      // měl uživatel před očima. ⛔ JAK se z hodnoty počítá dávka, se nemění.
      //
      // 🔁 M25 / Q8 C (25. 9. 2026): vedle CGM se načte i poslední RUČNÍ
      // měření glukometrem. Které z nich vstoupí do výpočtu, rozhoduje
      // `BolusGlykemieRozhodnuti.rozhodni` (níž).
      final kandidati = await _nactiKandidaty();
      final lastReading = kandidati.cgm;
      final glukometr = kandidati.glukometr;

      // IOB potřebujeme v obou větvích (návrh i info na stale kartě).
      // ⭐ B7 / A8: okno = max(DIA) aktivních parametrů (dřív 5 h natvrdo).
      final recentDoses = await _insulinDao.getRecentForIob();
      final iob = IobCalculator.calculateIob(recentDoses);
      final doseFingerprint = _doseFingerprint(recentDoses);

      // GB-001: „ledger digest" — čte se AŽ PO best-effort syncu výše.
      // client_unsynced_iob = IOB spočtený STEJNOU matematikou jako [iob],
      // ale JEN z dávek se syncStatus != 'synced' (přesně inzulin, který
      // server možná nevidí). K tomu počet dávek v okně IOB (⭐ A8: max DIA
      // uživatele; API pole se dál jmenuje `client_dose_count_5h`) a čas
      // nejnovější dávky. Posílá se VŽDY (i nuly) — explicitní 0.0 = „ledger čistý".
      final unsyncedDoses =
          await _insulinDao.getUnsyncedRecentForIob();
      final unsyncedIob = IobCalculator.calculateIob(unsyncedDoses);
      final DateTime? maxDoseTs =
          recentDoses.isEmpty ? null : recentDoses.first.timestamp;

      final ted = DateTime.now();
      final DateTime? readingTs = lastReading?.timestamp;
      final int? ageMin =
          readingTs == null ? null : ted.difference(readingTs).inMinutes;

      // M25 / Q8 C: CGM, glukometr, konflikt, nebo nic?
      final verdikt = BolusGlykemieRozhodnuti.rozhodni(
        cgmHodnota: lastReading?.value,
        cgmCas: lastReading?.timestamp,
        rucniHodnota: glukometr?.value,
        rucniCas: glukometr?.timestamp,
        ted: ted,
      );

      // V2a-OPRAVY: konflikt pominul (rozdíl pod prahem / CGM nebo
      // glukometr už není čerstvý) ⇒ stará volba neplatí; příští konflikt
      // se ptá znovu.
      if (verdikt != BolusGlykemieVerdikt.konflikt) {
        _volbaGlykemie = null;
        _volbaKlic = null;
      }

      GlucoseReadingRow? pouzite;
      var zGlukometru = false;
      switch (verdikt) {
        case BolusGlykemieVerdikt.cgm:
          pouzite = lastReading;
        case BolusGlykemieVerdikt.glukometr:
          pouzite = glukometr;
          zGlukometru = true;
        case BolusGlykemieVerdikt.konflikt:
          // Obě hodnoty jsou tu (jinak by konflikt nevznikl).
          final cgmRow = lastReading!;
          final glukometrRow = glukometr!;
          final klic = _klicKonfliktu(glukometrRow.timestamp);
          final volba = _volbaKlic == klic ? _volbaGlykemie : null;
          if (volba == null) {
            // ⛔ Bez volby uživatele ŽÁDNÝ návrh — `suggest` se nevolá.
            _logEvent('bolus_glukometr_konflikt', {
              'meal_id': mealId,
              'cgm': cgmRow.value,
              'glukometr': glukometrRow.value,
            });
            emit(BolusCalcGlukometrKonflikt(
              cgmHodnota: cgmRow.value,
              cgmCas: cgmRow.timestamp,
              glukometrHodnota: glukometrRow.value,
              glukometrCas: glukometrRow.timestamp,
              currentIob: iob,
            ),);
            return;
          }
          zGlukometru = volba == BolusGlykemieZdroj.glukometr;
          pouzite = zGlukometru ? glukometrRow : cgmRow;
        case BolusGlykemieVerdikt.zadna:
          pouzite = null;
      }

      if (pouzite == null) {
        // Žádný fallback 6.0 → terapeutický návrh blokujeme.
        _logEvent('bolus_stale_cgm', {
          'meal_id': mealId,
          'has_reading': lastReading != null,
          'age_min': ageMin,
          'last_cgm': lastReading?.value,
        });
        emit(BolusCalcStaleCgm(
          currentIob: iob,
          lastCgmValue: lastReading?.value,
          lastReadingAgeMinutes: ageMin,
        ),);
        return;
      }

      // Čerstvá hodnota (CGM nebo glukometr) → reálné číslo (BEZ fallbacku
      // 6.0).
      final cgm = pouzite.value;
      final cgmTs = pouzite.timestamp;

      // Trend: z jednoho měření glukometrem trend NEJDE poznat (Q8 ⭐).
      // Do výpočtu jde `stable` / 0,0 — přesně to, co dnes posílá
      // `_computeTrend`, když má méně než 2 body. Karta řekne „trend chybí".
      final (String, double) trendData =
          zGlukometru ? ('stable', 0.0) : await _computeTrend();

      // ⭐ B6: krok výchozího pera pro řádek „Na pero" (jen zobrazení).
      final penStepU = await _krokVychozihoPera();

      // Call suggest API — A1: posíláme i current_cgm_timestamp + cgm_fresh.
      // GB-001: + ledger digest (unsynced IOB, počet dávek, max timestamp).
      final suggestion = await _api.suggest(
        mealId: mealId,
        portions: portions,
        currentCgm: cgm,
        currentIob: iob,
        currentTrend: trendData.$1,
        currentTrendRate: trendData.$2,
        carbsGrams: carbsGrams,
        currentCgmTimestamp: cgmTs,
        cgmFresh: true,
        clientUnsyncedIob: unsyncedIob,
        clientDoseCount5h: recentDoses.length,
        clientMaxDoseTs: maxDoseTs,
        mealEventLocalUuid: mealEventLocalUuid, // B9 / B13
        penStepU: penStepU, // B6
      );

      // A1: obranné zpracování degradované odpovědi — kdyby backend přesto
      // označil CGM jako nečerstvou (cgm_stale), ukážeme „změř ručně" místo
      // jakéhokoli čísla.
      if (suggestion.cgmStale) {
        emit(BolusCalcStaleCgm(
          currentIob: iob,
          lastCgmValue: cgm,
          lastReadingAgeMinutes: ageMin,
        ),);
        return;
      }

      // GB-001: server si není jistý IOB autoritou (nesynchronizované dávky
      // nad prahem / server ledger pozadu) → NEUKAZUJEME žádné číslo ani
      // eat-carbs gramy; uživatel má sladit data a přepočítat. Pořadí je
      // záměrné: hypo hard-block (server vrací pole neutrální) a stale CGM
      // (check výše) zůstávají NADŘAZENÉ.
      if (suggestion.iobAuthorityUncertain || suggestion.serverLedgerBehind) {
        _logEvent('bolus_iob_unsynced', {
          'meal_id': mealId,
          'iob': iob,
          'unsynced_iob': unsyncedIob,
          'unsynced_count': unsyncedDoses.length,
          'reason': suggestion.iobAuthorityReason,
        });
        emit(BolusCalcIobUnsynced(
          currentIob: iob,
          unsyncedIob: unsyncedIob,
          unsyncedDoseCount: unsyncedDoses.length,
          reason: suggestion.iobAuthorityReason,
        ),);
        return;
      }

      // M298c: Non-blocking sick day check (Oura)
      bool sickDay = false;
      String? sickDayNadpis;
      String? sickDayText;
      try {
        final ouraApi = getIt<OuraApiClient>();
        final sickDayResult = await ouraApi.getSickDayCheck();
        sickDay = sickDayResult.detected;
        if (sickDay) {
          // ⭐ B27.2: text jen ze serveru (nebo záložní konstanta).
          sickDayNadpis = sickDayResult.nadpis;
          sickDayText = sickDayResult.text;
        }
      } catch (_) {
        // Oura not connected — ignore
      }

      // FB-F4 (2026-07): Non-blocking recovery flag (HRV/readiness vs baseline).
      // Čistě INFORMATIVNÍ — když je dnes nízká recovery, kalkulačka ukáže
      // banner „zvaž opatrnější korekci, prober s lékařkou". NIKDY nemění
      // doporučenou dávku. Endpoint je volitelný → chyba se tiše ignoruje.
      bool recoveryLow = false;
      try {
        if (getIt.isRegistered<ProactiveAlertsApiClient>()) {
          final rec =
              await getIt<ProactiveAlertsApiClient>().getRecoveryStatus();
          recoveryLow = rec.isLow;
        }
      } catch (_) {
        // wearables nepřipojeny / server nedostupný — ignore
      }

      // 2026-08: nedávná LÉČBA HYPOGLYKÉMIE — jen pro informativní banner.
      //
      // ⛔ ZÁMĚRNĚ AŽ TADY A JEN JAKO ČÍSLO DO STAVU. Návrh dávky už je
      // spočítaný a tahle hodnota s ním nic nedělá: záchranné sacharidy se
      // NEPŘIČÍTAJÍ do COB ani se z nich nic neodečítá. Naměřená glykémie
      // ten cukr už obsahuje — započítat ho zvlášť by znamenalo dvojí
      // započtení a rebound smyčku (vezmu cukr → appka navrhne inzulin →
      // shodí mě → vezmu další cukr). Viz
      // docs/DESIGN-lecba-hypoglykemie-2026-08-05.md.
      final rescueMinutesAgo = await _recentRescueMinutesAgo();

      // M279: "Sněz sacharidy" state
      if (suggestion.eatCarbsInstead) {
        emit(BolusCalcEatCarbs(
          suggestion: suggestion,
          currentCgm: cgm,
          currentIob: iob,
          recommendedCarbsG: suggestion.recommendedCarbsG ?? 15,
          reason: suggestion.eatCarbsReason ?? 'Vysoky IOB.',
          zGlukometru: zGlukometru, // Q8 C: karta řekne „trend chybí"
        ),);
      } else if (suggestion.hasSuggestion) {
        emit(BolusCalcReady(
          suggestion: suggestion,
          currentCgm: cgm,
          currentIob: iob,
          currentTrend: trendData.$1,
          cgmTimestamp: cgmTs,
          doseFingerprint: doseFingerprint,
          editedDose: suggestion.suggestedDose!,
          sickDayDetected: sickDay,
          sickDayNadpis: sickDayNadpis,
          sickDayText: sickDayText,
          recoveryLow: recoveryLow, // FB-F4: informativní, nemění dávku
          // Informativní upozornění na rebound po léčbě hypo — dávku nemění.
          recentRescueMinutesAgo: rescueMinutesAgo,
          zGlukometru: zGlukometru, // Q8 C: karta řekne „trend chybí"
        ),);
        // F4: appka NABÍDLA dávku — zaznamenej rozhodovací smyčku (návrh).
        _logEvent('bolus_suggestion_shown', {
          'suggestion_id': suggestion.suggestionId,
          'meal_id': mealId,
          'portions': portions,
          'suggested_dose': suggestion.suggestedDose,
          'cgm': cgm,
          'iob': iob,
          'trend': trendData.$1,
          'z_glukometru': zGlukometru,
        });
      } else {
        // 2026-08-31: dřív tu bylo jen `?? 'Nedostatek dat.'` a plná odpověď
        // serveru klíč `message` VŮBEC neměla → nový uživatel (bez ICR i bez
        // historie) viděl dvě slova a netušil, že stačí opsat ICR/ISF od
        // diabetoložky do pacientského profilu. Server teď posílá vysvětlení
        // i strojový seznam `missing_inputs`; fallback níže platí jen pro
        // STARŠÍ backend a je taky akční, ne slepý.
        emit(BolusCalcNoData(
          message: suggestion.message ??
              'Nemám dost podkladů pro výpočet dávky. Zkontrolujte, jestli '
                  'máte v pacientském profilu vyplněné ICR (poměr '
                  'inzulín:sacharidy) a ISF (citlivost na inzulín), a jestli '
                  'má jídlo zadané sacharidy. Do té doby dávku zadejte ručně.',
          currentCgm: cgm,
          currentIob: iob,
          midiCount: suggestion.midiCount,
          missingInputs: suggestion.missingInputs,
          historieNabidka: suggestion.historieNabidka, // U2-1 C
          historieNabidkaPoslana: suggestion.historieNabidkaPoslana,
        ),);
      }
    } on DioException catch (e) {
      // Sprint 6 FIX-2: Type-specific Dio error handling for clearer UX
      debugPrint('[BolusCalc] DioException: ${e.type} ${e.message}');
      String msg;
      switch (e.type) {
        case DioExceptionType.receiveTimeout:
        case DioExceptionType.sendTimeout:
        case DioExceptionType.connectionTimeout:
          msg = 'Server neodpovedel vcas. Zkuste to prosim znovu.';
          break;
        case DioExceptionType.connectionError:
          msg = 'Nepodarilo se pripojit k serveru. Zkontrolujte sit.';
          break;
        case DioExceptionType.badResponse:
          // 2026-07-31: server u odmítnutého návrhu vrací v těle `message`
          // konkrétní AKČNÍ hlášku (např. „nedoporučuji dávku — zkontroluj
          // porci a jednotku"). Dřív se tělo zahodilo a uživateli zbylo jen
          // „Chyba serveru (422)", ze které se nedalo nic poznat.
          msg = _serverMessage(e.response?.data) ??
              'Chyba serveru (${e.response?.statusCode}). Zkuste to znovu.';
          break;
        case DioExceptionType.cancel:
          msg = 'Pozadavek byl zrusen.';
          break;
        default:
          msg = 'Chyba pripojeni: ${e.message ?? e.type.name}';
      }
      emit(BolusCalcError(msg));
    } catch (e) {
      debugPrint('[BolusCalc] Error: $e');
      emit(BolusCalcError('Chyba pri nacitani doporuceni: $e'));
    }
  }

  /// ⭐ B10 (medicínský audit 2026-10, kolo 10 „O9 ano"): KALKULAČKA KOREKCE
  /// BEZ JÍDLA (tlačítko „Korekce" na hlavní obrazovce).
  ///
  /// Vstupy se čtou PŘESNĚ jako u [loadSuggestion] (best-effort sync, výběr
  /// glykémie podle priority senzoru + glukometr Q8 C, IOB + ledger digest
  /// GB-001, krok pera B6) a trend STEJNOU funkcí [_computeTrend]
  /// (NOC-OTAZKY B17 — shoda se `/suggest`; ⛔ `_computeTrend` se nemění,
  /// A12). Výpočet je celý na serveru (`/korekce`, sdílená `korekcni_cast`).
  ///
  /// Stavy: číslo (i 0 U) ⇒ [BolusCalcReady] s [BolusCalcReady.korekce];
  /// stará CGM ⇒ [BolusCalcStaleCgm]; nejistý aktivní inzulin ⇒
  /// [BolusCalcIobUnsynced]; hypo ⇒ [BolusCalcEatCarbs]; jinak
  /// [BolusCalcNoData] s důvodem ze serveru (DK11 — nic potichu).
  Future<void> loadKorekce() async {
    _rezimKorekce = true;
    _posledniPozadavek = null;
    emit(const BolusCalcLoading());
    try {
      // GB-001: best-effort sladění dávek před čtením vstupů (jako u jídla).
      try {
        final preUnsynced =
            await _insulinDao.getUnsyncedRecentForIob(); // A8: okno max DIA
        if (preUnsynced.isNotEmpty && getIt.isRegistered<SyncService>()) {
          await getIt<SyncService>()
              .sync()
              .timeout(const Duration(seconds: 10));
        }
      } catch (_) {
        // best-effort — o IOB autoritě rozhodne server
      }

      final kandidati = await _nactiKandidaty();
      final lastReading = kandidati.cgm;
      final glukometr = kandidati.glukometr;
      // ⭐ B7 / A8: okno = max(DIA) aktivních parametrů (dřív 5 h natvrdo).
      final recentDoses = await _insulinDao.getRecentForIob();
      final iob = IobCalculator.calculateIob(recentDoses);
      final doseFingerprint = _doseFingerprint(recentDoses);
      final unsyncedDoses =
          await _insulinDao.getUnsyncedRecentForIob();
      final unsyncedIob = IobCalculator.calculateIob(unsyncedDoses);
      final DateTime? maxDoseTs =
          recentDoses.isEmpty ? null : recentDoses.first.timestamp;

      final ted = DateTime.now();
      final DateTime? readingTs = lastReading?.timestamp;
      final int? ageMin =
          readingTs == null ? null : ted.difference(readingTs).inMinutes;
      final verdikt = BolusGlykemieRozhodnuti.rozhodni(
        cgmHodnota: lastReading?.value,
        cgmCas: lastReading?.timestamp,
        rucniHodnota: glukometr?.value,
        rucniCas: glukometr?.timestamp,
        ted: ted,
      );
      if (verdikt != BolusGlykemieVerdikt.konflikt) {
        _volbaGlykemie = null;
        _volbaKlic = null;
      }

      GlucoseReadingRow? pouzite;
      var zGlukometru = false;
      switch (verdikt) {
        case BolusGlykemieVerdikt.cgm:
          pouzite = lastReading;
        case BolusGlykemieVerdikt.glukometr:
          pouzite = glukometr;
          zGlukometru = true;
        case BolusGlykemieVerdikt.konflikt:
          final cgmRow = lastReading!;
          final glukometrRow = glukometr!;
          final klic = _klicKonfliktu(glukometrRow.timestamp);
          final volba = _volbaKlic == klic ? _volbaGlykemie : null;
          if (volba == null) {
            // ⛔ Bez volby uživatele ŽÁDNÝ návrh (Q8 C, jako u jídla).
            emit(BolusCalcGlukometrKonflikt(
              cgmHodnota: cgmRow.value,
              cgmCas: cgmRow.timestamp,
              glukometrHodnota: glukometrRow.value,
              glukometrCas: glukometrRow.timestamp,
              currentIob: iob,
            ),);
            return;
          }
          zGlukometru = volba == BolusGlykemieZdroj.glukometr;
          pouzite = zGlukometru ? glukometrRow : cgmRow;
        case BolusGlykemieVerdikt.zadna:
          pouzite = null;
      }

      if (pouzite == null) {
        // A1: bez čerstvé glykémie korekci nepočítáme (DK11 — „nevím").
        _logEvent('korekce_stale_cgm', {
          'has_reading': lastReading != null,
          'age_min': ageMin,
        });
        emit(BolusCalcStaleCgm(
          currentIob: iob,
          lastCgmValue: lastReading?.value,
          lastReadingAgeMinutes: ageMin,
        ),);
        return;
      }

      final cgm = pouzite.value;
      final cgmTs = pouzite.timestamp;
      // B17: trend STEJNOU funkcí jako kalkulačka k jídlu (shoda se /suggest).
      final (String, double) trendData =
          zGlukometru ? ('stable', 0.0) : await _computeTrend();
      final penStepU = await _krokVychozihoPera();

      final odp = await _api.korekce(
        currentCgm: cgm,
        currentIob: iob,
        currentTrend: trendData.$1,
        currentTrendRate: trendData.$2,
        currentCgmTimestamp: cgmTs,
        cgmFresh: true,
        clientUnsyncedIob: unsyncedIob,
        clientDoseCount5h: recentDoses.length,
        clientMaxDoseTs: maxDoseTs,
        penStepU: penStepU,
      );
      final navrh = odp.navrh;

      if (odp.stav == KorekceStav.nevimCgm || navrh.cgmStale) {
        emit(BolusCalcStaleCgm(
          currentIob: iob,
          lastCgmValue: cgm,
          lastReadingAgeMinutes: ageMin,
        ),);
        return;
      }
      if (odp.stav == KorekceStav.nevimIob ||
          navrh.iobAuthorityUncertain ||
          navrh.serverLedgerBehind) {
        emit(BolusCalcIobUnsynced(
          currentIob: iob,
          unsyncedIob: unsyncedIob,
          unsyncedDoseCount: unsyncedDoses.length,
          reason: navrh.iobAuthorityReason,
        ),);
        return;
      }
      if (odp.stav == KorekceStav.hypo || navrh.eatCarbsInstead) {
        emit(BolusCalcEatCarbs(
          suggestion: navrh,
          currentCgm: cgm,
          currentIob: iob,
          recommendedCarbsG: navrh.recommendedCarbsG ?? 15,
          reason: navrh.message ?? navrh.eatCarbsReason ?? '',
          zGlukometru: zGlukometru,
        ),);
        return;
      }
      if (odp.maCislo && navrh.generatedAt != null && navrh.expiresAt != null) {
        // ⭐ OPR-1 bod 1 (NOC-B10-01): nedávná léčba hypa — jen pro
        // informativní box na stránce Korekce (jako u jídla). ⛔ Návrh je už
        // spočítaný a tahle hodnota s ním nic nedělá (fail-open, null = nic).
        final rescueMinutesAgo = await _recentRescueMinutesAgo();
        if (isClosed) return;
        emit(BolusCalcReady(
          suggestion: navrh,
          currentCgm: cgm,
          currentIob: iob,
          currentTrend: trendData.$1,
          cgmTimestamp: cgmTs,
          doseFingerprint: doseFingerprint,
          // ⛔ Předvyplněná je PŘESNÁ dávka ze serveru (ne „na pero", A13).
          editedDose: navrh.suggestedDose!,
          zGlukometru: zGlukometru,
          korekce: odp,
          // Informativní upozornění na rebound po léčbě hypa — dávku nemění.
          recentRescueMinutesAgo: rescueMinutesAgo,
        ),);
        _logEvent('korekce_navrh_shown', {
          'suggestion_id': navrh.suggestionId,
          'stav': odp.stav,
          'suggested_dose': navrh.suggestedDose,
          'cgm': cgm,
          'iob': iob,
          'trend': trendData.$1,
          'z_glukometru': zGlukometru,
        });
        return;
      }
      // Směsný inzulin / chybí ISF / neznámý stav ⇒ důvod ze serveru.
      emit(BolusCalcNoData(
        message: navrh.message ?? l10nBezKontextu().korekceNoServerResult,
        currentCgm: cgm,
        currentIob: iob,
        midiCount: 0,
        missingInputs: navrh.missingInputs,
      ),);
    } on DioException catch (e) {
      debugPrint('[Korekce] DioException: ${e.type} ${e.message}');
      emit(BolusCalcError(
        _serverMessage(e.response?.data) ??
            l10nBezKontextu().korekceCalcFailed(e.type.name),
      ),);
    } catch (e) {
      debugPrint('[Korekce] Error: $e');
      emit(BolusCalcError('Chyba při výpočtu korekce: $e'));
    }
  }

  /// User edits the dose.
  void updateDose(double dose) {
    final s = state;
    if (s is BolusCalcReady) {
      emit(s.copyWith(editedDose: dose));
    }
  }

  /// ⭐ B2.1 (medicínský audit 2026-10, O7): „Ukázat / Schovat spočtenou
  /// dávku (bez stropu)". Jen přepne viditelnost čísla — ⛔ předvyplněná
  /// dávka ([BolusCalcReady.editedDose]) se NEMĚNÍ a nic se nepotvrzuje.
  /// První odkrytí se nahlásí serveru (jen pro rozbory, NOC-OTAZKY B9);
  /// chyba sítě nic nezablokuje (číslo se ukáže i tak).
  Future<void> prepnoutStropOdkryt() async {
    final s = state;
    if (s is! BolusCalcReady) return;
    final odkryt = !s.stropOdkryt;
    final zapsat = odkryt &&
        !s.stropOdkrytZapsan &&
        s.suggestion.suggestionId != null;
    emit(
      s.copyWith(
        stropOdkryt: odkryt,
        stropOdkrytZapsan: s.stropOdkrytZapsan || zapsat,
      ),
    );
    if (!zapsat) return;
    try {
      await _api.stropOdkryt(suggestionId: s.suggestion.suggestionId!);
    } catch (e) {
      debugPrint('[BolusCalc] odkrytí stropu se nezapsalo: $e');
    }
  }

  /// FB-F4: uživatel zavřel recovery banner (jen skryje banner, na dávku ani
  /// návrh nemá žádný vliv).
  void dismissRecoveryBanner() {
    final s = state;
    if (s is BolusCalcReady) {
      emit(s.copyWith(recoveryBannerDismissed: true));
    }
  }

  /// Confirm dose — log to server.
  Future<BolusSuggestionResponse?> confirmDose() async {
    final s = state;
    if (s is! BolusCalcReady || s.suggestion.suggestionId == null) return null;
    // M27: druhé ťuknutí během běžícího potvrzení nic nespustí.
    if (s.potvrzuji) return null;
    try {
      // M27: po dobu potvrzení karta nejde zrušit ani zavřít (viz karta).
      emit(s.copyWith(potvrzuji: true));
      if (s.suggestion.isExpired()) {
        emit(
          const BolusCalcError(
            'Návrh vypršel. Načtěte aktuální data a vypočítejte jej znovu.',
          ),
        );
        return null;
      }

      // 2026-08-25: revalidace MUSÍ číst přes TÝŽ resolver jako `loadSuggestion`
      // (viz tam). Kdyby jeden bral preferovaný zdroj a druhý „nejnovější",
      // porovnávaly by se hodnoty ze dvou různých senzorů a dávka by při
      // aktivní preferenci šla potvrdit jen náhodou.
      //
      // M25 / Q8 C: návrh z glukometru se ověřuje proti poslednímu RUČNÍMU
      // měření, návrh z CGM proti CGM (jako dřív).
      final kandidati = await _nactiKandidaty();
      final latestReading =
          s.zGlukometru ? kandidati.glukometr : kandidati.cgm;
      final latestDoses = await _insulinDao.getRecentForIob(); // A8
      final latestIob = IobCalculator.calculateIob(latestDoses);
      final inputsChanged = latestReading == null ||
          latestReading.timestamp.millisecondsSinceEpoch !=
              s.cgmTimestamp.millisecondsSinceEpoch ||
          (latestReading.value - s.currentCgm).abs() > 0.001 ||
          _doseFingerprint(latestDoses) != s.doseFingerprint ||
          (latestIob - s.currentIob).abs() > 0.3;
      if (inputsChanged) {
        emit(
          const BolusCalcError(
            'CGM, IOB nebo dávky se změnily. Vypočítejte nový návrh.',
          ),
        );
        return null;
      }

      await _api.confirmSuggestion(
        suggestionId: s.suggestion.suggestionId!,
        actualDose: s.editedDose,
        currentCgm: latestReading.value,
        currentCgmTimestamp: latestReading.timestamp,
        currentIob: latestIob,
      );

      // M27: karta se mezitím zavřela (cubit zavřel BlocProvider) ⇒ výsledek
      // nikomu nepatří. Nic dál — hlavně žádné `onConfirm` k jinému jídlu.
      if (isClosed) return null;

      // F4: log only a successfully revalidated acceptance.
      final suggested = s.suggestion.suggestedDose ?? s.editedDose;
      final actual = s.editedDose;
      final overrideDelta =
          double.parse((actual - suggested).toStringAsFixed(2));
      _logEvent('bolus_suggestion_confirmed', {
        'suggestion_id': s.suggestion.suggestionId,
        'suggested_dose': suggested,
        'actual_dose': actual,
        'override_delta': overrideDelta,
        'overridden': overrideDelta.abs() > 0.01,
      });
      return s.suggestion;
    } on DioException catch (e) {
      debugPrint('[BolusCalc] Confirm error: $e');
      emit(
        const BolusCalcError(
          'Návrh už není platný. Načtěte aktuální data a zkuste to znovu.',
        ),
      );
      return null;
    } catch (e) {
      debugPrint('[BolusCalc] Confirm revalidation error: $e');
      emit(
        const BolusCalcError(
          'Návrh nelze bezpečně ověřit. Zkuste nový výpočet.',
        ),
      );
      return null;
    }
  }

  /// Vytáhne lidsky čitelnou hlášku z těla CHYBOVÉ odpovědi.
  ///
  /// `data` NEMUSÍ být mapa: Dio podle content-type (a podle toho, jestli se
  /// JSON vůbec podařilo naparsovat) vrací i `String`, `List` nebo `null` —
  /// slepé `data['message']` by v takovém případě spadlo a chybu překrylo
  /// jinou chybou. Kontrolujeme proto typ na každém kroku.
  ///
  /// Pořadí: `message` (naše doména) → FastAPI `detail` (string i objekt).
  static String? _serverMessage(dynamic data) {
    if (data is! Map) return null;

    String? pick(dynamic value) {
      if (value is String && value.trim().isNotEmpty) return value.trim();
      return null;
    }

    final direct = pick(data['message']);
    if (direct != null) return direct;

    final dynamic detail = data['detail'];
    final detailText = pick(detail);
    if (detailText != null) return detailText;
    if (detail is Map) {
      final nested = pick(detail['message']) ?? pick(detail['reason']);
      if (nested != null) return nested;
    }
    return null;
  }

  /// Kolik minut uplynulo od poslední LÉČBY HYPOGLYKÉMIE (`null` = žádná
  /// v okně [_rescueDisclaimerWindow]).
  ///
  /// ⛔ POUZE PRO ZOBRAZENÍ. Hodnota se nikde nepoužije k výpočtu ani ke
  /// gatingu návrhu — je to vstup do informativního banneru, nic víc.
  /// Guard přes GetIt + try/catch: chybějící DAO ani chyba čtení nesmí
  /// zablokovat bolus kalkulačku (fail-open, banner se prostě nezobrazí).
  Future<int?> _recentRescueMinutesAgo() async {
    try {
      if (!getIt.isRegistered<RescueEventDao>()) return null;
      final now = DateTime.now();
      final row = await getIt<RescueEventDao>()
          .getLatestSince(now.subtract(_rescueDisclaimerWindow));
      if (row == null) return null;
      final minutes = now.difference(row.timestamp).inMinutes;
      // Záznam z budoucnosti (posunuté hodiny) → banner neukazuj.
      if (minutes < 0) return null;
      return minutes;
    } catch (e) {
      debugPrint('[BolusCalc] rescue lookup failed (ignoruji): $e');
      return null;
    }
  }

  /// Okno, ve kterém dává upozornění na rebound smysl. Rescue sacharidy
  /// (glukóza i sacharóza) se vstřebají řádově do desítek minut; po dvou
  /// hodinách už vzestup na ně svádět nelze.
  static const _rescueDisclaimerWindow = Duration(hours: 2);

  static String _doseFingerprint(List<InsulinDoseRow> doses) {
    final parts = doses.map(
      (dose) =>
          '${dose.localUuid}|${dose.amount}|${dose.insulinType}|${dose.insulinName}|'
          '${dose.insulinSubtype ?? ''}|${dose.timestamp.microsecondsSinceEpoch}|'
          '${dose.isPrime}',
    ).toList()
      ..sort();
    return parts.join(';');
  }

  /// F4: fire-and-forget zápis do generického app-event logu (guard přes GetIt,
  /// nikdy nesmí shodit UI). AppEventLogger žije jen v hlavním isolatu.
  void _logEvent(String type, Map<String, dynamic> payload) {
    try {
      if (getIt.isRegistered<AppEventLogger>()) {
        unawaited(getIt<AppEventLogger>().log(type, payload: payload));
      }
    } catch (_) {
      // ignore
    }
  }

  /// „Aktuální glykémie" pro kalkulačku — JEDINÝ resolver v celé appce.
  ///
  /// Vrací původní DB řádek (kvůli `timestamp` použitému jako součást
  /// idempotence návrhu), ale VYBRANÝ podle uživatelovy priority zdroje.
  /// `null` = v okně nedorazilo žádné senzorové čtení → volající ukáže
  /// „změř/zadej ručně" (freshness guard A1 beze změny).
  ///
  /// ⛔ NEMĚNÍ matematiku dávky — jen to, které číslo do ní vstoupí.
  ///
  /// 🔁 M25 / Q8 C (25. 9. 2026): ruční měření glukometrem (`manual`) sem
  /// NEPATŘÍ — dřív se k němu šlo oklikou přes `getLastReading()` a počítalo
  /// se s ním jako s CGM (i s „trendem"). Teď ho vrací zvlášť
  /// [_nactiKandidaty] a o jeho použití rozhoduje `BolusGlykemieRozhodnuti`.
  Future<GlucoseReadingRow?> _resolveCurrentReading(
    List<GlucoseReadingRow> rows,
  ) async {
    // V2c-M (V2a-5): zdroj z MINULÉHO výpočtu nesmí přežít do dalšího —
    // trend by se jinak filtroval podle senzoru, který teď nevybral nikdo.
    _lastResolvedSourceId = null;
    if (rows.isEmpty) return null;
    final preference = await CgmSourcePreference.load();
    final chosen = CgmSourceSelector.select(
      rows
          .map((r) => CgmRowLike(
                source: r.source,
                value: r.value,
                timestamp: r.timestamp,
                isCalibration: r.isCalibration,
              ),)
          .toList(),
      preference: preference,
    ).chosen;
    if (chosen == null) {
      // Neznámý zdroj v okně → chovej se jako dřív (nejnovější řádek), jen
      // bez ručního měření glukometrem (Q8 C, řeší se zvlášť).
      // ⭐ O82 → b (V2c-OPRAVY, majitel 26. 9. 2026 „otazky V2c dle
      // doporuceni"): ⛔ ani kalibrace z prstu — stejné pravidlo jako výběr
      // senzoru (`CgmSourceSelector.candidates`) a trend
      // ([jeRadekCgmProTrend]). Dřív se čerstvá kalibrace 6,5 vzala jako
      // „CGM" i se senzorovým trendem.
      for (final r in rows) {
        if (jeRadekCgmProTrend(r)) return r; // rows: od nejnovějšího
      }
      final posledni = await _glucoseDao.getLastReading();
      if (posledni == null || !jeRadekCgmProTrend(posledni)) return null;
      return posledni;
    }
    _lastResolvedSourceId = chosen.sourceId;
    for (final r in rows) {
      if (r.timestamp == chosen.timestamp && r.source == chosen.rawSource) {
        return r;
      }
    }
    return null;
  }

  /// M25 / Q8 C: CGM (přes resolver priority) + poslední ruční měření
  /// glukometrem z okna arbitráže. Jeden dotaz do DB pro obojí.
  Future<({GlucoseReadingRow? cgm, GlucoseReadingRow? glukometr})>
      _nactiKandidaty() async {
    final rows = await _glucoseDao.getRecentForArbitration();
    GlucoseReadingRow? glukometr;
    for (final r in rows) {
      if (r.source != kZdrojGlukometr || r.isCalibration) continue;
      if (glukometr == null || r.timestamp.isAfter(glukometr.timestamp)) {
        glukometr = r;
      }
    }
    final cgm = await _resolveCurrentReading(rows);
    return (cgm: cgm, glukometr: glukometr);
  }

  /// Zdroj, ze kterého pochází naposledy vyřešená „aktuální glykémie".
  /// Trend se počítá z řady TÉHOŽ senzoru (viz [_computeTrend]).
  String? _lastResolvedSourceId;

  /// ⭐ V2a-5 / O34 (V2c-M): patří řádek do trendu, když zdroj CGM neznáme?
  /// Jen průběžné měření senzoru — ⛔ ruční glukometr (`manual`), ⛔ kalibrace.
  /// ⭐ O82 b (V2c-OPRAVY): totéž pravidlo i pro „aktuální glykémii"
  /// neregistrovaného zdroje (`_resolveCurrentReading`).
  static bool jeRadekCgmProTrend(GlucoseReadingRow r) =>
      r.source != kZdrojGlukometr && !r.isCalibration;

  /// ⭐ NEW11 (V2c-M): přepočítat návrh se stejným jídlem a porcí (po úpravě
  /// profilu z dialogu „ruční × vypočtený ISF"). Bez předchozího požadavku
  /// nic nedělá. ⛔ Vzorec ani vstupy se nemění — jen nový dotaz na server.
  Future<void> prepocitat() async {
    final pozadavek = _posledniPozadavek;
    if (pozadavek == null || isClosed) return;
    final s = state;
    // M27: během potvrzování se návrh nemění.
    if (s is BolusCalcReady && s.potvrzuji) return;
    await loadSuggestion(
      mealId: pozadavek.mealId,
      portions: pozadavek.portions,
      carbsGrams: pozadavek.carbsGrams,
      mealEventLocalUuid: pozadavek.mealEventLocalUuid,
    );
  }

  /// Compute CGM trend from last 4 readings.
  Future<(String, double)> _computeTrend() async {
    try {
      final all = await _glucoseDao.getByTimeRange(
        from: DateTime.now().subtract(const Duration(minutes: 25)),
        to: DateTime.now(),
      );
      // 2026-08-25: trend JEN z řady TÉHOŽ zdroje, ze kterého je zvolená
      // aktuální hodnota. Dřív se do jedné řady míchal Libre (~1/min) i Dexcom
      // (~1/5 min) → „rate" počítala rozdíl MEZI SENZORY dělený časem, což je
      // fyzikální nesmysl a posílalo se to jako `current_trend_rate` do návrhu
      // dávky. Když zdroj neznáme, chová se to jako dřív (fail-open).
      //
      // ⭐ V2a-5 / O34 (V2c-M): když zdroj NEZNÁME (CGM z neregistrovaného
      // zdroje), berou se do trendu jen řádky CGM — ⛔ bez ručních měření
      // glukometrem (`manual`) a ⛔ bez kalibrací. Dřív šly do řady i ony,
      // takže jedno měření z prstu vyrobilo „trend" (rozdíl prst × senzor
      // dělený časem) a ten šel do návrhu dávky jako `current_trend_rate`.
      final readings = _lastResolvedSourceId == null
          ? all.where(jeRadekCgmProTrend).toList()
          : all
              .where((r) =>
                  CgmSourceRegistry.forSourceValue(r.source)?.id ==
                  _lastResolvedSourceId,)
              .toList();
      if (readings.length < 2) return ('stable', 0.0);

      final first = readings.first;
      final last = readings.last;
      final dtMin =
          last.timestamp.difference(first.timestamp).inMinutes.toDouble();
      if (dtMin <= 0) return ('stable', 0.0);

      final rate = (last.value - first.value) / dtMin;
      final trend = rate > 0.03
          ? 'rising'
          : rate < -0.03
              ? 'falling'
              : 'stable';
      return (trend, rate);
    } catch (_) {
      return ('stable', 0.0);
    }
  }
}
