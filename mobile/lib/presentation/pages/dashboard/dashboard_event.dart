import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/models/garmin_ciq_data.dart';
import 'package:mobile/data/models/health_connect_data.dart';

abstract class DashboardEvent {}

/// Initial load — subscribe to all streams.
class DashboardStarted extends DashboardEvent {}

/// New CGM reading arrived from mock service.
class DashboardCgmUpdated extends DashboardEvent {
  final GlucoseReading reading;
  DashboardCgmUpdated(this.reading);
}

/// DB glucose readings stream updated (for chart from DB).
class DashboardDbReadingsUpdated extends DashboardEvent {
  final List<GlucoseReadingRow> rows;
  DashboardDbReadingsUpdated(this.rows);
}

/// Meal events stream emitted new data.
class DashboardMealsUpdated extends DashboardEvent {
  final List<dynamic> meals; // MealEventEntity list
  DashboardMealsUpdated(this.meals);
}

/// Sync status changed.
class DashboardSyncStatusChanged extends DashboardEvent {
  final bool isSyncing;
  DashboardSyncStatusChanged(this.isSyncing);
}

/// O-02: agregovaný výsledek posledního syncu (per-doména) dorazil — UI umí
/// varovat, že část dat neprošla / kolik položek je zablokováno.
class DashboardSyncOutcomeChanged extends DashboardEvent {
  final bool partialFailure;
  final int failedDomainCount;
  final int blockedCount;
  DashboardSyncOutcomeChanged({
    required this.partialFailure,
    required this.failedDomainCount,
    required this.blockedCount,
  });
}

/// Connectivity changed.
class DashboardConnectivityChanged extends DashboardEvent {
  final bool isOnline;
  DashboardConnectivityChanged(this.isOnline);
}

/// Manual refresh requested.
class DashboardRefreshRequested extends DashboardEvent {}

/// M99: User changed the display period (3h / 12h / 24h).
class DashboardPeriodChanged extends DashboardEvent {
  final int hours;
  DashboardPeriodChanged(this.hours);
}

/// M119: IOB data updated from insulin dose stream.
class DashboardIobUpdated extends DashboardEvent {
  final double iob;

  /// ⭐ B7: `true` = IOB spočtené dnešní tabulkou, protože parametry účtu
  /// nikdy nebyly načtené ze serveru ⇒ karta to viditelně řekne.
  final bool parametryNenactene;
  DashboardIobUpdated(this.iob, {this.parametryNenactene = false});
}

/// M130: Recent insulin doses updated (for chart markers).
class DashboardDosesUpdated extends DashboardEvent {
  final List<InsulinDoseRow> doses;
  DashboardDosesUpdated(this.doses);
}

/// M133: Settings changed (e.g. glucose targets) — reload from storage.
class DashboardSettingsUpdated extends DashboardEvent {}

/// AUD7-016: periodický „tick" pro přepočet stáří AKTUÁLNÍ CGM hodnoty
/// (isDataStale). CGM čtení může zestárnout i bez nového čtení/syncu — časovač
/// v blocu to jednou za minutu přepočítá, ať stale indikátor u hodnoty
/// „nezůstane viset" na čerstvém stavu.
class DashboardStalenessTick extends DashboardEvent {}

/// 2026-07-29: překontroluj, zda je telefonní (živý) CGM zdroj přihlášený.
/// Dřív neviditelný stav: Dexcom odhlášen → data vozí jen server (zpoždění),
/// ale nejsou „stará", takže nic nevarovalo.
class DashboardCgmSourceCheckRequested extends DashboardEvent {}

/// M139: HR timeline updated from Health Connect.
class DashboardHRTimelineUpdated extends DashboardEvent {
  final List<HRDataPoint> hrTimeline;
  DashboardHRTimelineUpdated(this.hrTimeline);
}

/// M142: Garmin CIQ data fetched from backend.
class DashboardGarminCIQUpdated extends DashboardEvent {
  final GarminCIQData? data;
  DashboardGarminCIQUpdated(this.data);
}

/// M142: Request fresh Garmin CIQ data from backend.
class DashboardGarminCIQRefreshRequested extends DashboardEvent {}

/// T1.5 (baterie): appka šla na POZADÍ → zastav síťový Garmin poll (na pozadí
/// nemá smysl tahat data pro zobrazení; sběr dat dělá widget na hodinkách přes
/// Garmin Connect nezávisle). Hypo alarmy běží v BackgroundCgmService — netýká se.
class DashboardForegroundPaused extends DashboardEvent {}

/// T1.5: appka zpět v POPŘEDÍ → jeden okamžitý Garmin refresh + obnov 5min poll.
class DashboardForegroundResumed extends DashboardEvent {}
