import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/data/models/health_connect_data.dart';
import 'package:mobile/domain/entities/meal_event_entity.dart';

enum DashboardStatus { loading, loaded, error }

/// #188 (2026-07): jedno „nejnovější čtení" per CGM rodina (Libre / Dexcom).
///
/// Slouží k DUÁLNÍMU zobrazení na dashboardu, když běží víc CGM zdrojů naráz
/// („bitva senzorů"). JEN ZOBRAZENÍ — newer-wins resolver, IOB i alarmy dál
/// pracují s jedním číslem ([DashboardState.currentGlucose]). `source` je
/// normalizovaný klíč rodiny ('libre' | 'dexcom' | raw fallback), ne surový
/// `glucose_reading.source` — tím se sloučí ble/nfc/libre_api do jedné „Libre"
/// hodnoty a duál naskočí jen při fakt DVOU různých čidlech.
class CgmSourceReading {
  const CgmSourceReading({
    required this.source,
    required this.value,
    required this.timestamp,
    this.trend = GlucoseTrend.unknown,
  });

  /// Normalizovaná rodina zdroje: 'libre' | 'dexcom' | (raw fallback).
  final String source;

  /// Glykémie v mmol/L (nejnovější čtení dané rodiny).
  final double value;

  /// Čas MĚŘENÍ nejnovějšího čtení (pro popisek stáří).
  final DateTime timestamp;

  /// Trend dané rodiny (počítaný z jejích posledních čtení). Jen vizuální.
  final GlucoseTrend trend;
}

class DashboardState {
  final DashboardStatus status;

  // CGM data
  final GlucoseReading? currentGlucose;
  final GlucoseTrend trend;
  final List<GlucoseReading> chartReadings; // last 3h
  final GlucoseZone zone;

  // #188 (2026-07): duální CGM — nejnovější ČERSTVÉ (v rámci staleness okna)
  // čtení per rodina zdroje (Libre / Dexcom). ≥2 prvky → dashboard ukáže OBĚ
  // hodnoty s popiskem zdroje; ≤1 → jedna hodnota jako dřív (beze změny).
  // JEN ZOBRAZENÍ — newer-wins resolver / IOB / alarmy zůstávají na jednom čísle.
  final List<CgmSourceReading> freshSourceReadings;

  // TIR (today)
  final TirResult tir;

  // Quick stats (today)
  final QuickStats stats;

  // Recent meals
  final List<MealEventEntity> recentMeals;

  // M130: Recent insulin doses (for chart markers)
  final List<InsulinDoseRow> recentDoses;

  // Status indicators
  final bool isOnline;
  final bool isSyncing;
  final bool isMockMode;
  final bool isDataStale; // CGM data > 15 min old
  // 2026-07-29: telefonní (živý) CGM zdroj NENÍ přihlášen, ale data přicházejí
  // ze serveru → dřív ÚPLNĚ neviditelné (data nebyla „stará", takže se
  // nespustil ani stale banner). Zdroj: příznak selhání auto-loginu /
  // chybějící „připojeno" flag + reset secure storage. Null = OK.
  final String? cgmSourceWarning;

  // M88: Real data source info
  final String cgmSource; // 'libre_api', 'ble', 'nfc', 'mock', ''
  final bool hasLluConnection;
  final bool hasAnyData;

  // M99: Selected display period (hours).
  final int selectedHours;

  // M114: User-configured glucose target range for chart zones.
  final double targetLow;
  final double targetHigh;

  // Termín příští kontroly u lékaře (odpočet na dashboardu). null = nevyplněno
  // → karta se skryje. Zdroj: profil (backend), mirror v UserSettingsService.
  final DateTime? nextAppointmentAt;

  // C3: vyhlazování CGM křivky (jen vizuální; raw data v DB beze změny).
  final bool cgmSmoothingEnabled;

  // M119: Insulin On Board (estimated, rapid only).
  final double iob;

  /// ⭐ B7: IOB je spočtené dnešní tabulkou, protože parametry aktivního
  /// inzulinu účtu nikdy nebyly načtené ze serveru (karta to řekne).
  final bool iobParametryNenactene;

  // ⭐ B9 (medicínský audit 2026-10): vstupy upozornění při korekci.
  // `korekcniCilProfil` = `target_postmeal` z profilu (korekční cíl);
  // `null` = profil nenačten ⇒ záložní střed rozmezí (jako server
  // `_vyber_korekce`). `rychlostProUpozorneni` = `trendRateForAlarm` nad
  // řadou VYBRANÉHO senzoru (stejná funkce jako alarmy), `null` = nevíme.
  // ⛔ Jen zobrazení — do výpočtu dávky ani alarmů nevstupuje.
  final double? korekcniCilProfil;
  final double? rychlostProUpozorneni;

  // M139: Heart rate timeline for chart.
  final List<HRDataPoint> hrTimeline;

  // M142: Garmin CIQ realtime data from watch widget.
  final GarminCIQData? garminCIQ;

  // O-02 (Codex audit 2026-07): stav posledního syncu — UI umí varovat, že
  // část dat neprošla. `syncPartialFailure` = poslední běh měl ≥1 selhanou
  // doménu; `syncBlockedCount` = dead-letter položky (L-04) „vyžadují pozornost".
  final bool syncPartialFailure;
  final int syncFailedDomainCount;
  final int syncBlockedCount;

  // ── Priorita CGM zdroje (2026-08-25) ───────────────────────────────────
  //
  // `cgmDiscrepancy` != null ⇒ dva ČERSTVÉ senzory tvrdí výrazně jiné číslo
  // (práh viz `cgm_source_priority.dart`). Dashboard to napíše přímo u
  // zobrazené hodnoty — dřív appka druhý názor tiše schovala.
  final CgmDiscrepancy? cgmDiscrepancy;

  // Preferovaný zdroj nedodává čerstvá data → ukazujeme hodnotu z jiného
  // senzoru. Uživatel musí vědět, že nekouká na to, co si nastavil.
  final bool cgmPreferenceFellBack;
  final String? cgmPreferenceFellBackFrom; // popisek zdroje

  // Error
  final String? errorMessage;

  const DashboardState({
    this.status = DashboardStatus.loading,
    this.selectedHours = 3,
    this.targetLow = 3.9,
    this.targetHigh = 10.0,
    this.cgmSmoothingEnabled = true,
    this.iob = 0.0,
    this.iobParametryNenactene = false,
    this.korekcniCilProfil,
    this.rychlostProUpozorneni,
    this.hrTimeline = const [],
    this.garminCIQ,
    this.nextAppointmentAt,
    this.currentGlucose,
    this.trend = GlucoseTrend.unknown,
    this.chartReadings = const [],
    this.freshSourceReadings = const [],
    this.zone = GlucoseZone.inRange,
    this.tir = const TirResult(inRange: 0, belowRange: 0, aboveRange: 0),
    this.stats = const QuickStats(average: 0, min: 0, max: 0, count: 0),
    this.recentMeals = const [],
    this.recentDoses = const [],
    this.isOnline = true,
    this.isSyncing = false,
    this.isMockMode = false,
    this.isDataStale = false,
    this.cgmSourceWarning,
    this.cgmSource = '',
    this.hasLluConnection = false,
    this.hasAnyData = false,
    this.syncPartialFailure = false,
    this.syncFailedDomainCount = 0,
    this.syncBlockedCount = 0,
    this.cgmDiscrepancy,
    this.cgmPreferenceFellBack = false,
    this.cgmPreferenceFellBackFrom,
    this.errorMessage,
  });

  DashboardState copyWith({
    DashboardStatus? status,
    GlucoseReading? currentGlucose,
    GlucoseTrend? trend,
    List<GlucoseReading>? chartReadings,
    List<CgmSourceReading>? freshSourceReadings,
    GlucoseZone? zone,
    TirResult? tir,
    QuickStats? stats,
    List<MealEventEntity>? recentMeals,
    List<InsulinDoseRow>? recentDoses,
    bool? isOnline,
    bool? isSyncing,
    bool? isMockMode,
    bool? isDataStale,
    // 2026-07-29: `clearCgmSourceWarning: true` warning ZRUŠÍ (nullable pole
    // nejde přes `?? this.` vynulovat).
    String? cgmSourceWarning,
    bool clearCgmSourceWarning = false,
    String? cgmSource,
    bool? hasLluConnection,
    bool? hasAnyData,
    int? selectedHours,
    double? targetLow,
    double? targetHigh,
    bool? cgmSmoothingEnabled,
    double? iob,
    bool? iobParametryNenactene,
    double? korekcniCilProfil,
    bool clearKorekcniCilProfil = false,
    double? rychlostProUpozorneni,
    bool clearRychlostProUpozorneni = false,
    List<HRDataPoint>? hrTimeline,
    GarminCIQData? garminCIQ,
    DateTime? nextAppointmentAt,
    bool? syncPartialFailure,
    int? syncFailedDomainCount,
    int? syncBlockedCount,
    // Rozpor/fallback jsou nullable a musí jít VYNULOVAT (senzory se zas
    // shodly / preferovaný zdroj se probral) → `clear*` příznaky, stejný vzor
    // jako `clearCgmSourceWarning`.
    CgmDiscrepancy? cgmDiscrepancy,
    bool clearCgmDiscrepancy = false,
    bool? cgmPreferenceFellBack,
    String? cgmPreferenceFellBackFrom,
    String? errorMessage,
  }) {
    return DashboardState(
      status: status ?? this.status,
      currentGlucose: currentGlucose ?? this.currentGlucose,
      trend: trend ?? this.trend,
      chartReadings: chartReadings ?? this.chartReadings,
      freshSourceReadings: freshSourceReadings ?? this.freshSourceReadings,
      zone: zone ?? this.zone,
      tir: tir ?? this.tir,
      stats: stats ?? this.stats,
      recentMeals: recentMeals ?? this.recentMeals,
      recentDoses: recentDoses ?? this.recentDoses,
      isOnline: isOnline ?? this.isOnline,
      isSyncing: isSyncing ?? this.isSyncing,
      isMockMode: isMockMode ?? this.isMockMode,
      isDataStale: isDataStale ?? this.isDataStale,
      cgmSourceWarning: clearCgmSourceWarning
          ? null
          : (cgmSourceWarning ?? this.cgmSourceWarning),
      cgmSource: cgmSource ?? this.cgmSource,
      hasLluConnection: hasLluConnection ?? this.hasLluConnection,
      hasAnyData: hasAnyData ?? this.hasAnyData,
      selectedHours: selectedHours ?? this.selectedHours,
      targetLow: targetLow ?? this.targetLow,
      targetHigh: targetHigh ?? this.targetHigh,
      cgmSmoothingEnabled: cgmSmoothingEnabled ?? this.cgmSmoothingEnabled,
      iob: iob ?? this.iob,
      iobParametryNenactene:
          iobParametryNenactene ?? this.iobParametryNenactene,
      korekcniCilProfil: clearKorekcniCilProfil
          ? null
          : (korekcniCilProfil ?? this.korekcniCilProfil),
      rychlostProUpozorneni: clearRychlostProUpozorneni
          ? null
          : (rychlostProUpozorneni ?? this.rychlostProUpozorneni),
      hrTimeline: hrTimeline ?? this.hrTimeline,
      garminCIQ: garminCIQ ?? this.garminCIQ,
      nextAppointmentAt: nextAppointmentAt ?? this.nextAppointmentAt,
      syncPartialFailure: syncPartialFailure ?? this.syncPartialFailure,
      syncFailedDomainCount:
          syncFailedDomainCount ?? this.syncFailedDomainCount,
      syncBlockedCount: syncBlockedCount ?? this.syncBlockedCount,
      cgmDiscrepancy: clearCgmDiscrepancy
          ? null
          : (cgmDiscrepancy ?? this.cgmDiscrepancy),
      cgmPreferenceFellBack:
          cgmPreferenceFellBack ?? this.cgmPreferenceFellBack,
      // Příznak a popisek jsou pár — kdo posílá jeden, posílá i druhý (klidně
      // `null`, když se preferovaný zdroj probral).
      cgmPreferenceFellBackFrom: cgmPreferenceFellBack != null
          ? cgmPreferenceFellBackFrom
          : (cgmPreferenceFellBackFrom ?? this.cgmPreferenceFellBackFrom),
      errorMessage: errorMessage,
    );
  }
}
